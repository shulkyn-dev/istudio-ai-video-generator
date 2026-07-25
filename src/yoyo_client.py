"""
YO-YO Voices API Client — ElevenLabs TTS через YO-YO Service.
Base URL: https://yo-yo-service.com
Авторизация: X-API-Key header
API keys выдаются через Telegram-бота.
"""

import logging
import os
import shutil  # noqa: E402 — used in _validate_mp3
import subprocess  # noqa: E402 — used in _validate_mp3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from log_utils import log_call

logger = logging.getLogger("goldwork.yoyo")

BASE_URL = "https://yo-yo-service.com"

# API лимит: макс 5 одновременных TTS задач
MAX_CONCURRENT = 5


def _validate_mp3(path: str) -> bool:
    """Проверить что MP3 файл реально читается ffprobe.

    Возвращает True если файл валиден (ffprobe может прочитать duration > 0).
    """
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        # ffprobe не найден — пропускаем проверку, не ломаем flow
        return True
    try:
        res = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0:
            logger.warning(
                "MP3 validation failed (rc=%d): %s — %s", res.returncode, path, res.stderr[:200]
            )
            return False
        dur = float(res.stdout.strip())
        if dur <= 0:
            logger.warning("MP3 validation failed (duration=0): %s", path)
            return False
        return True
    except (ValueError, subprocess.TimeoutExpired) as e:
        logger.warning("MP3 validation error for %s: %s", path, e)
        return False
    except FileNotFoundError:
        # ffprobe бинарник не найден в runtime — пропускаем
        return True


class YoyoContentPolicyError(RuntimeError):
    """Текст отклонён YO-YO API из-за нарушения политики контента ElevenLabs."""

    pass


class YoyoPaymentRequiredError(RuntimeError):
    """Баланс YO-YO API исчерпан (402 Payment Required). Retry бессмысленен."""

    pass


class YoyoAPIClient:
    @log_call(skip_args=["api_key"])
    def __init__(self, api_key: str):
        self._api_key = api_key
        self._headers = {"X-API-Key": api_key}
        self._session = requests.Session()
        self._session.headers.update(self._headers)
        self._session.trust_env = False
        self._base_url = BASE_URL

    @log_call
    def _make_session(self) -> requests.Session:
        """Создать отдельную сессию для потока."""
        s = requests.Session()
        s.headers.update(self._headers)
        s.trust_env = False
        return s

    @log_call
    def get_balance(self) -> dict:
        """GET /api/v1/balance — баланс аккаунта.

        Returns: {"temporary_remaining": N, "permanent_remaining": N, "total_remaining": N}
        """
        r = self._session.get(f"{self._base_url}/api/v1/balance", timeout=10)
        r.raise_for_status()
        return r.json()

    @log_call
    def get_templates(self) -> list:
        """GET /api/v1/templates — список сохранённых шаблонов голосов.

        Каждый шаблон содержит voice_id, model_id, stability, similarity, style, speed.
        """
        r = self._session.get(f"{self._base_url}/api/v1/templates", timeout=10)
        r.raise_for_status()
        data = r.json()
        return data.get("templates", [])

    @log_call
    def create_task(
        self,
        text: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        stability: float = 0.5,
        similarity_boost: float = 0.75,
        style_exaggeration: float = 0.0,
        speed: float = 1.0,
        session: requests.Session = None,
    ) -> str:
        """POST /api/v1/tts/tasks — создать задачу на озвучку, вернуть task_id (string).

        Args:
            text: Текст для озвучки (1–1,100,000 символов)
            voice_id: ElevenLabs voice ID из шаблона
            model_id: eleven_multilingual_v2 или eleven_v3
            stability/similarity_boost/style_exaggeration/speed: настройки голоса
            session: HTTP сессия для потока (batch mode)

        Returns: task_id (строка вида "api_20260321_a1b2c3d4")
        """
        s = session or self._session
        payload = {
            "text": text,
            "voice_id": voice_id,
            "model_id": model_id,
            "stability": stability,
            "similarity_boost": similarity_boost,
            "style_exaggeration": style_exaggeration,
            "speed": speed,
        }

        max_attempts = 2
        r = None
        for attempt in range(max_attempts):
            try:
                start = time.time()
                r = s.post(
                    f"{self._base_url}/api/v1/tts/tasks",
                    json=payload,
                    timeout=(10, 90),
                )
                elapsed = time.time() - start
                logger.info(
                    "YO-YO create_task responded in %.1fs, status=%d",
                    elapsed,
                    r.status_code,
                )
            except requests.exceptions.ReadTimeout:
                logger.warning(
                    "YO-YO create_task timeout (attempt %d/%d)", attempt + 1, max_attempts
                )
                if attempt < max_attempts - 1:
                    time.sleep(2)
                    continue
                raise
            except requests.exceptions.ConnectionError as e:
                logger.warning(
                    "YO-YO create_task connection error (attempt %d/%d): %s",
                    attempt + 1,
                    max_attempts,
                    e,
                )
                if attempt < max_attempts - 1:
                    time.sleep(2)
                    continue
                raise

            if r.status_code == 402:
                raise YoyoPaymentRequiredError("Баланс YO-YO API исчерпан (402). Пополните баланс.")
            if r.status_code == 400:
                data = r.json()
                error = data.get("error", "")
                msg = data.get("message", error)
                if error == "voice_unavailable":
                    raise RuntimeError("YO-YO: голос недоступен — выберите другой шаблон")
                if error in ("text_required", "voice_id_required"):
                    raise ValueError(f"YO-YO: {msg}")
                raise RuntimeError(f"YO-YO: {msg}")
            if r.status_code == 429 and attempt < max_attempts - 1:
                time.sleep(3)
                continue
            r.raise_for_status()
            break

        data = r.json()
        task_id = data.get("task_id")
        if not task_id:
            raise ValueError(f"YO-YO API не вернул task_id: {data}")
        logger.info("YO-YO: created task %s, cost=%s chars", task_id, data.get("cost", "?"))
        return task_id

    @log_call
    def wait_for_result(
        self, task_id: str, timeout: int = 300, session: requests.Session = None, stop_check=None
    ) -> str:
        """Поллинг GET /api/v1/tts/tasks/{task_id}/status каждые 3с до completed/partial/failed.

        Returns: "completed" или "partial"
        Raises: RuntimeError on failure, TimeoutError, InterruptedError on stop
        """
        s = session or self._session
        start = time.time()
        last_status = None
        consecutive_timeouts = 0

        while time.time() - start < timeout:
            if stop_check and stop_check():
                logger.info("YO-YO poll task %s: stopped by user", task_id)
                raise InterruptedError(f"YO-YO task {task_id} stopped by user")

            try:
                r = s.get(
                    f"{self._base_url}/api/v1/tts/tasks/{task_id}/status",
                    timeout=30,
                )
                r.raise_for_status()
                consecutive_timeouts = 0
            except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectionError) as e:
                consecutive_timeouts += 1
                logger.warning(
                    "YO-YO poll task %s timeout (%dx): %s", task_id, consecutive_timeouts, e
                )
                time.sleep(3)
                continue

            data = r.json()
            status = data.get("status", "")

            if status != last_status:
                chunks_info = ""
                if data.get("chunks_count"):
                    chunks_info = f" ({data.get('chunks_completed', 0)}/{data['chunks_count']})"
                logger.info("YO-YO task %s: status=%s%s", task_id, status, chunks_info)
                last_status = status

            if status in ("completed", "partial"):
                if status == "partial":
                    skipped = data.get("skipped_chunks", [])
                    if skipped:
                        logger.warning(
                            "YO-YO task %s: partial — %d chunks blocked", task_id, len(skipped)
                        )
                return status

            if status == "failed":
                error_msg = data.get("error_message", "unknown")
                if "content_against_policy" in str(error_msg) or "all_chunks_blocked" in str(
                    error_msg
                ):
                    raise YoyoContentPolicyError(f"YO-YO task {task_id}: {error_msg}")
                raise RuntimeError(f"YO-YO task {task_id} failed: {error_msg}")

            time.sleep(3)

        raise TimeoutError(f"YO-YO task {task_id} timed out after {timeout}s")

    @log_call
    def download_result(
        self, task_id: str, save_path: str, session: requests.Session = None
    ) -> str:
        """GET /api/v1/tts/tasks/{task_id}/result → presigned download_url → скачать MP3.

        Стратегия: 3 попытки получить result URL, потом скачать аудио.
        """
        s = session or self._session

        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                r = s.get(
                    f"{self._base_url}/api/v1/tts/tasks/{task_id}/result",
                    timeout=30,
                )

                # 202 — результат ещё не готов
                if r.status_code == 202:
                    logger.warning(
                        "YO-YO download task %s: 202 not ready (attempt %d/%d)",
                        task_id,
                        attempt + 1,
                        max_attempts,
                    )
                    if attempt < max_attempts - 1:
                        time.sleep(5)
                        continue
                    raise RuntimeError(
                        f"YO-YO task {task_id}: результат не готов после {max_attempts} попыток"
                    )

                if r.status_code == 410:
                    raise RuntimeError(
                        f"YO-YO task {task_id}: аудио истекло (TTL 1 час). Создайте задачу заново."
                    )

                r.raise_for_status()
                result = r.json()
                download_url = result.get("download_url")
                if not download_url:
                    raise RuntimeError(f"YO-YO task {task_id}: нет download_url в ответе")

                # Скачать аудио файл по presigned URL
                dl_session = requests.Session()
                dl_session.trust_env = False
                audio_resp = dl_session.get(download_url, timeout=60)
                audio_resp.raise_for_status()

                # Проверяем content-type — должен быть audio, не JSON/HTML
                ct = audio_resp.headers.get("content-type", "")
                if "json" in ct or "html" in ct:
                    body = audio_resp.text[:200] if hasattr(audio_resp, "text") else ""
                    raise RuntimeError(f"YO-YO task {task_id}: получен {ct} вместо audio ({body})")

                content = audio_resp.content
                if not content:
                    raise RuntimeError(f"YO-YO task {task_id}: пустое тело ответа (0 bytes)")

                os.makedirs(os.path.dirname(save_path), exist_ok=True)
                with open(save_path, "wb") as f:
                    f.write(content)

                # Валидация: проверяем что MP3 реально читается ffprobe
                if not _validate_mp3(save_path):
                    logger.warning(
                        "YO-YO task %s: downloaded file is corrupted MP3 (%d bytes), attempt %d/%d",
                        task_id,
                        len(content),
                        attempt + 1,
                        max_attempts,
                    )
                    if attempt < max_attempts - 1:
                        time.sleep(3)
                        continue
                    raise RuntimeError(
                        f"YO-YO task {task_id}: скачанный MP3 битый после {max_attempts} попыток"
                    )

                logger.info(
                    "YO-YO task %s: downloaded %d bytes → %s",
                    task_id,
                    len(content),
                    save_path,
                )
                return save_path

            except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectionError) as e:
                logger.warning(
                    "YO-YO download task %s attempt %d/%d failed: %s",
                    task_id,
                    attempt + 1,
                    max_attempts,
                    e,
                )
                if attempt < max_attempts - 1:
                    time.sleep(3)
                    continue
                raise

        raise RuntimeError(f"YO-YO download task {task_id}: все попытки исчерпаны")

    @log_call
    def generate_one(
        self,
        text: str,
        save_path: str,
        template: dict = None,
        stop_check=None,
        timeout: int = 300,
    ) -> str:
        """Создать задачу + дождаться + скачать. Convenience метод.

        Args:
            template: dict с полями voice_id, model_id, stability, similarity, style, speed
            timeout: max wait для wait_for_result (сек). Default 300с подходит
                для per-scene; caller unified-режима должен передать больше
                (синтез длинного текста на стороне YO-YO = минуты).
        """
        if not template or not template.get("voice_id"):
            raise ValueError("YO-YO: voice_id не указан (выберите шаблон в настройках)")

        voice_id = template["voice_id"]
        model_id = template.get("model_id", "eleven_multilingual_v2")
        stability = template.get("stability", 0.5)
        similarity = template.get("similarity", 0.75)
        style = template.get("style", 0.0)
        speed = template.get("speed", 1.0)

        logger.info(
            "YO-YO TTS: requesting for text (%d chars), voice=%s, timeout=%ds",
            len(text),
            voice_id[:12],
            timeout,
        )
        task_id = self.create_task(text, voice_id, model_id, stability, similarity, style, speed)
        self.wait_for_result(task_id, timeout=timeout, stop_check=stop_check)
        path = self.download_result(task_id, save_path)
        size = os.path.getsize(path) if os.path.isfile(path) else 0
        logger.info("YO-YO TTS: audio received (%d bytes) -> %s", size, path)
        return path

    @log_call
    def _create_task_with_backoff(
        self,
        text: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        stability: float = 0.5,
        similarity_boost: float = 0.75,
        style_exaggeration: float = 0.0,
        speed: float = 1.0,
        session: requests.Session = None,
        max_retries: int = 12,
    ) -> str:
        """create_task с backoff при 429 (лимит одновременных задач)."""
        for attempt in range(max_retries):
            try:
                return self.create_task(
                    text,
                    voice_id,
                    model_id,
                    stability,
                    similarity_boost,
                    style_exaggeration,
                    speed,
                    session=session,
                )
            except YoyoPaymentRequiredError:
                raise  # 402 — не ретраим
            except requests.exceptions.HTTPError as e:
                if e.response is not None and e.response.status_code == 429:
                    if attempt < max_retries - 1:
                        wait = min(5 + attempt * 3, 30)
                        logger.info(
                            "YO-YO 429: слот занят, повтор через %ds (попытка %d/%d)",
                            wait,
                            attempt + 1,
                            max_retries,
                        )
                        time.sleep(wait)
                        continue
                raise
        raise RuntimeError(f"YO-YO: не удалось создать задачу после {max_retries} попыток (429)")

    @log_call
    def generate_batch(
        self,
        texts: list,
        save_dir: str,
        template: dict = None,
        on_progress=None,
        stop_check=None,
        on_error=None,
        text_rewriter=None,
        indices: list = None,
    ) -> list:
        """Генерация сцен: каждый воркер создаёт→ждёт→скачивает по одной задаче.

        Макс. MAX_CONCURRENT (5) воркеров = макс. 5 одновременных задач на API.
        Файлы: yoyo_{idx}.mp3

        Args:
            template: dict с полями voice_id, model_id, stability, similarity, style, speed
            text_rewriter: Optional callback(idx, text) -> rewritten_text.
                           Вызывается при YoyoContentPolicyError для перегенерации текста.
            indices: Опциональный список реальных индексов сцен (len == len(texts)).
                     Если задан — файлы сохраняются как yoyo_{indices[i]}.mp3,
                     иначе как yoyo_{i}.mp3. Нужно для частичной догенерации
                     только недостающих сцен (см. pipeline_orchestrator).
        """
        if indices is not None and len(indices) != len(texts):
            raise ValueError(f"YO-YO: len(indices)={len(indices)} != len(texts)={len(texts)}")
        if not template or not template.get("voice_id"):
            raise ValueError("YO-YO: voice_id не указан (выберите шаблон в настройках)")

        voice_id = template["voice_id"]
        model_id = template.get("model_id", "eleven_multilingual_v2")
        stability = template.get("stability", 0.5)
        similarity = template.get("similarity", 0.75)
        style = template.get("style", 0.0)
        speed = template.get("speed", 1.0)

        # Preflight check — быстро проверить доступность API
        try:
            self._session.get(f"{self._base_url}/api/v1/balance", timeout=(5, 10))
            logger.info("YO-YO API preflight OK")
        except Exception as e:
            logger.error("YO-YO API preflight failed: %s", e)
            raise ConnectionError(f"YO-YO API недоступен: {e}") from e

        total = len(texts)
        results = [None] * total
        done_count = 0
        lock = threading.Lock()
        fatal_error = threading.Event()

        @log_call
        def _process_one(idx: int, text: str) -> tuple:
            """Один воркер: создать задачу → дождаться → скачать."""
            file_idx = indices[idx] if indices is not None else idx
            save_path = os.path.join(save_dir, f"yoyo_{file_idx}.mp3")
            sess = self._make_session()
            try:
                if fatal_error.is_set() or (stop_check and stop_check()):
                    return idx, None, "stopped"

                task_id = self._create_task_with_backoff(
                    text,
                    voice_id,
                    model_id,
                    stability,
                    similarity,
                    style,
                    speed,
                    session=sess,
                )
                logger.info("YO-YO batch: created task %s for item %d", task_id, idx)

                if fatal_error.is_set() or (stop_check and stop_check()):
                    return idx, None, "stopped"

                self.wait_for_result(task_id, session=sess, stop_check=stop_check)

                if fatal_error.is_set() or (stop_check and stop_check()):
                    return idx, None, "stopped"

                self.download_result(task_id, save_path, session=sess)
                return idx, save_path, "ok"

            except YoyoPaymentRequiredError as e:
                fatal_error.set()
                logger.error("YO-YO batch: FATAL 402 Payment Required — stopping all workers")
                if on_error:
                    on_error(idx, str(e))
                return idx, None, "fatal"

            except YoyoContentPolicyError as e:
                logger.warning("YO-YO batch item %d: content policy error — %s", idx, e)
                if text_rewriter and idx < len(texts):
                    try:
                        rewritten = text_rewriter(idx, texts[idx])
                        if rewritten and rewritten != texts[idx]:
                            logger.info("YO-YO batch item %d: retrying with rewritten text", idx)
                            new_sess = self._make_session()
                            new_task_id = self._create_task_with_backoff(
                                rewritten,
                                voice_id,
                                model_id,
                                stability,
                                similarity,
                                style,
                                speed,
                                session=new_sess,
                            )
                            self.wait_for_result(
                                new_task_id, session=new_sess, stop_check=stop_check
                            )
                            self.download_result(new_task_id, save_path, session=new_sess)
                            return idx, save_path, "ok"
                    except Exception as retry_err:
                        logger.error(
                            "YO-YO batch item %d: rewrite retry also failed: %s", idx, retry_err
                        )
                if on_error:
                    on_error(idx, f"Контент отклонён: {e}")
                return idx, None, "error"

            except Exception as e:
                logger.error("YO-YO batch item %d failed: %s", idx, e)
                if on_error:
                    on_error(idx, str(e))
                return idx, None, "error"

        # Собираем задания (пропускаем пустые тексты)
        work_items = []
        for idx, text in enumerate(texts):
            if not text or not text.strip():
                logger.warning("YO-YO batch item %d: empty text, skipping", idx)
                continue
            work_items.append((idx, text))

        if not work_items:
            logger.warning("YO-YO batch: no texts to process")
            return results

        # Запускаем воркеры: каждый создаёт→ждёт→скачивает (макс 5 параллельно)
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENT) as executor:
            futures = {}
            for idx, text in work_items:
                if fatal_error.is_set() or (stop_check and stop_check()):
                    logger.info("YO-YO batch: stopped (fatal/user)")
                    break
                f = executor.submit(_process_one, idx, text)
                futures[f] = idx

            for future in as_completed(futures):
                try:
                    idx, path, status = future.result()
                except Exception as e:
                    idx = futures[future]
                    logger.error("YO-YO batch item %d: worker error: %s", idx, e)
                    path, status = None, "error"
                if status in ("stopped", "fatal"):
                    logger.info("YO-YO batch item %d: %s", idx, status)
                    continue
                results[idx] = path
                with lock:
                    done_count += 1
                    if on_progress:
                        suffix = " (ошибка)" if status == "error" else ""
                        on_progress(done_count, total, f"YO-YO: {done_count}/{total}{suffix}")

        if fatal_error.is_set():
            logger.error("YO-YO batch: прервано — баланс API исчерпан (402)")

        return results
