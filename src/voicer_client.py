"""
Voicer API Client — прокси к ElevenLabs через API-ключ.
Primary URL: https://voiceapi.csv666.ru
Backup URL:  https://voiceapiru.csv666.ru (if primary is blocked)
Авторизация: X-API-Key header
"""

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from log_utils import log_call

logger = logging.getLogger("goldwork.voicer")


class VoicerContentPolicyError(RuntimeError):
    """Текст отклонён Voicer API из-за нарушения политики контента."""

    pass


class VoicerPaymentRequiredError(RuntimeError):
    """Баланс Voicer API исчерпан (402 Payment Required). Retry бессмысленен."""

    pass


PRIMARY_URL = "https://voiceapi.csv666.ru"
BACKUP_URL = "https://voiceapiru.csv666.ru"

# API лимит: макс 5 одновременных TTS задач
MAX_CONCURRENT = 5


class VoicerAPIClient:
    @log_call(skip_args=["api_key"])
    def __init__(self, api_key: str):
        self._api_key = api_key
        self._headers = {"X-API-Key": api_key}
        self._session = requests.Session()
        self._session.headers.update(self._headers)
        self._session.trust_env = False
        self._base_url = self._detect_url()
        self._failover_done = False  # для wait_for_result — один failover за сессию poll

    @log_call
    def _failover(self):
        """Переключить на другой URL после timeout"""
        other = BACKUP_URL if self._base_url == PRIMARY_URL else PRIMARY_URL
        logger.warning(f"Voicer: failover {self._base_url} → {other}")
        self._base_url = other

    @log_call
    def _detect_url(self) -> str:
        """Гонка двух URL — берём тот что ответил первым"""

        @log_call
        def _check(url):
            try:
                start = time.time()
                r = self._session.get(f"{url}/balance", timeout=(5, 8))
                r.raise_for_status()
                return url, time.time() - start
            except Exception:
                return None, 999

        with ThreadPoolExecutor(max_workers=2) as ex:
            futures = {ex.submit(_check, u): u for u in [PRIMARY_URL, BACKUP_URL]}
            for f in as_completed(futures):
                try:
                    url, elapsed = f.result()
                except Exception:
                    continue
                if url:
                    logger.info(f"Voicer: using {url} ({elapsed:.1f}s)")
                    return url

        logger.error("Voicer: both URLs failed, defaulting to primary")
        return PRIMARY_URL

    @log_call
    def _make_session(self) -> requests.Session:
        """Создать отдельную сессию для потока"""
        s = requests.Session()
        s.headers.update(self._headers)
        s.trust_env = False
        return s

    @log_call
    def get_balance(self) -> dict:
        """GET /balance — баланс аккаунта"""
        r = self._session.get(f"{self._base_url}/balance", timeout=10)
        r.raise_for_status()
        return r.json()

    @log_call
    def get_templates(self) -> list:
        """GET /templates — список шаблонов голосов"""
        r = self._session.get(f"{self._base_url}/templates", timeout=10)
        r.raise_for_status()
        return r.json()

    @log_call
    def _find_recent_task(self, session: requests.Session):
        """После ReadTimeout на POST — проверить не создалась ли задача"""
        try:
            r = session.get(f"{self._base_url}/tasks", params={"limit": 5}, timeout=(5, 15))
            r.raise_for_status()
            data = r.json()
            tasks = data.get("tasks", data) if isinstance(data, dict) else data
            for t in tasks:
                if isinstance(t, dict) and t.get("status") in ("waiting", "processing"):
                    return t.get("id") or t.get("task_id")
        except Exception as e:
            logger.warning(f"Voicer _find_recent_task failed: {e}")
        return None

    @log_call
    def create_task(
        self,
        text: str,
        template_uuid: str = None,
        session: requests.Session = None,
        batch_mode: bool = False,
    ) -> int:
        """POST /tasks — создать задачу на озвучку, вернуть task_id.

        Args:
            batch_mode: If True, skip _find_recent_task on timeout.
                        In batch mode multiple workers run concurrently,
                        so _find_recent_task can pick up another worker's task
                        causing scene audio cross-contamination (wrong narration).
        """
        s = session or self._session
        payload = {"text": text}
        if template_uuid:
            payload["template_uuid"] = template_uuid

        max_attempts = 2
        for attempt in range(max_attempts):
            try:
                start = time.time()
                r = s.post(f"{self._base_url}/tasks", json=payload, timeout=(10, 90))
                elapsed = time.time() - start
                logger.info(
                    f"Voicer create_task responded in {elapsed:.1f}s, status={r.status_code}"
                )
            except requests.exceptions.ReadTimeout:
                elapsed = time.time() - start
                logger.warning(
                    f"Voicer create_task timeout after {elapsed:.1f}s (attempt {attempt + 1}/{max_attempts})"
                )
                # В batch режиме НЕ ищем задачу через GET /tasks — при 5 параллельных
                # воркерах _find_recent_task может вернуть чужую задачу, и сцена N
                # получит озвучку сцены M ("троение" аудио).
                # В одиночном режиме безопасно — только одна задача.
                if not batch_mode:
                    found_id = self._find_recent_task(s)
                    if found_id:
                        logger.info(f"Voicer: found existing task {found_id} after timeout")
                        return found_id
                if attempt == 0:
                    self._failover()  # переключить URL на следующий attempt
                    time.sleep(2)
                    continue
                raise
            except requests.exceptions.ConnectionError as e:
                logger.warning(
                    f"Voicer create_task connection error (attempt {attempt + 1}/{max_attempts}): {e}"
                )
                if attempt == 0:
                    self._failover()
                    time.sleep(2)
                    continue
                raise

            if r.status_code == 402:
                raise VoicerPaymentRequiredError(
                    "Баланс Voicer API исчерпан (402). Пополните баланс."
                )
            if r.status_code == 429 and attempt < max_attempts - 1:
                time.sleep(3)
                continue
            r.raise_for_status()
            break

        data = r.json()
        task_id = data.get("task_id")
        if task_id is None:
            raise ValueError(f"Voicer API не вернул task_id: {data}")
        return task_id

    @log_call
    def wait_for_result(
        self, task_id: int, timeout: int = 180, session: requests.Session = None, stop_check=None
    ) -> str:
        """Поллинг GET /tasks/{id}/status каждые 2 сек до ending/error/error_handled"""
        s = session or self._session
        start = time.time()
        consecutive_timeouts = 0
        failover_done_poll = False
        last_logged_status = None
        while time.time() - start < timeout:
            if stop_check and stop_check():
                logger.info(f"Voicer poll task {task_id}: stopped by user")
                raise InterruptedError(f"Voicer task {task_id} stopped by user")
            try:
                r = s.get(f"{self._base_url}/tasks/{task_id}/status", timeout=30)
                r.raise_for_status()
                consecutive_timeouts = 0  # сброс при успехе
            except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectionError) as e:
                consecutive_timeouts += 1
                logger.warning(f"Voicer poll task {task_id} timeout ({consecutive_timeouts}x): {e}")
                if consecutive_timeouts >= 3 and not failover_done_poll:
                    self._failover()
                    failover_done_poll = True
                    consecutive_timeouts = 0
                time.sleep(3)
                continue
            data = r.json()
            status = data.get("status", "")
            status_label = data.get("status_label", "")

            # Логируем смену статуса
            if status != last_logged_status:
                logger.info(
                    f"Voicer task {task_id}: status={status}"
                    + (f" ({status_label})" if status_label else "")
                )
                last_logged_status = status

            if status in ("ending", "ending_processed"):
                return status
            if status == "error":
                raise RuntimeError(
                    f"Voicer task {task_id} failed: {data.get('error', status_label or 'unknown')}"
                )
            if status == "error_handled":
                # Контент отклонён, символы возвращены на баланс
                detail = status_label or data.get("error", "контент нарушает политику")
                logger.warning(f"Voicer task {task_id}: content policy error — {detail}")
                raise VoicerContentPolicyError(f"Voicer task {task_id}: {detail}")
            time.sleep(2)
        raise TimeoutError(f"Voicer task {task_id} timed out after {timeout}s")

    @log_call
    def download_result(
        self, task_id: int, save_path: str, session: requests.Session = None
    ) -> str:
        """GET /tasks/{id}/result — скачать MP3.

        Стратегия: 3 попытки на текущий URL, потом failover + ещё 3 попытки.
        """
        max_attempts = 3
        urls_to_try = [self._base_url]
        other_url = BACKUP_URL if self._base_url == PRIMARY_URL else PRIMARY_URL
        urls_to_try.append(other_url)

        for url_idx, base_url in enumerate(urls_to_try):
            for attempt in range(max_attempts):
                try:
                    dl_session = self._make_session()
                    r = dl_session.get(
                        f"{base_url}/tasks/{task_id}/result",
                        timeout=(10, 90),
                    )
                    # API возвращает 202 если результат ещё не готов
                    if r.status_code == 202:
                        logger.warning(
                            f"Voicer download task {task_id}: 202 not ready "
                            f"(attempt {attempt + 1}/{max_attempts}, url={base_url})"
                        )
                        if attempt < max_attempts - 1:
                            time.sleep(5)
                            continue
                        # Последняя попытка на этом URL — пробуем следующий
                        break
                    r.raise_for_status()
                    # Проверяем content-type — должен быть audio, не JSON/HTML
                    ct = r.headers.get("content-type", "")
                    if "json" in ct or "html" in ct:
                        body = r.text[:200] if hasattr(r, "text") else ""
                        raise RuntimeError(
                            f"Voicer task {task_id}: получен {ct} вместо audio ({body})"
                        )
                    data = r.content
                    if not data:
                        raise RuntimeError(f"Voicer task {task_id}: пустое тело ответа (0 bytes)")
                    os.makedirs(os.path.dirname(save_path), exist_ok=True)
                    with open(save_path, "wb") as f:
                        f.write(data)
                    logger.info(
                        f"Voicer task {task_id}: downloaded {len(data)} bytes → {save_path}"
                    )
                    # Если скачали через backup — переключить base_url для будущих запросов
                    if url_idx > 0:
                        self._base_url = base_url
                    return save_path
                except (
                    requests.exceptions.ReadTimeout,
                    requests.exceptions.ConnectionError,
                ) as e:
                    logger.warning(
                        f"Voicer download task {task_id} attempt {attempt + 1}/{max_attempts} "
                        f"failed (url={base_url}): {e}"
                    )
                    if attempt < max_attempts - 1:
                        time.sleep(3)
                        continue
                    # Последняя попытка на этом URL — пробуем следующий
                    if url_idx < len(urls_to_try) - 1:
                        logger.warning(
                            f"Voicer download task {task_id}: failover → {urls_to_try[url_idx + 1]}"
                        )
                    break

        raise requests.exceptions.ReadTimeout(
            f"Voicer download task {task_id}: все попытки исчерпаны на обоих URL"
        )

    @log_call
    def generate_one(
        self,
        text: str,
        save_path: str,
        template_uuid: str = None,
        timeout: int = 180,
        stop_check=None,
    ) -> str:
        """Создать задачу + дождаться + скачать.

        Args:
            timeout: max wait для wait_for_result (сек). Default 180с подходит
                для коротких per-scene фрагментов. Для unified (длинный текст,
                синтез на стороне Voicer = минуты) caller обязан передать
                бОльший timeout, иначе wait_for_result выкинет TimeoutError
                ДО реального завершения задачи на сервере.
            stop_check: callable() -> bool — прервать ожидание (Stop из UI).
        """
        logger.info(
            "Voicer TTS: requesting for text (%d chars), endpoint=%s, timeout=%ds",
            len(text),
            self._base_url,
            timeout,
        )
        task_id = self.create_task(text, template_uuid)
        self.wait_for_result(task_id, timeout=timeout, stop_check=stop_check)
        path = self.download_result(task_id, save_path)
        size = os.path.getsize(path) if os.path.isfile(path) else 0
        logger.info("Voicer TTS: audio received (%d bytes) -> %s", size, path)
        return path

    @log_call
    def _create_task_with_backoff(
        self,
        text: str,
        template_uuid: str = None,
        session: requests.Session = None,
        max_retries: int = 12,
        batch_mode: bool = False,
    ) -> int:
        """create_task с backoff при 429 (лимит одновременных задач).

        Ждём пока слот освободится, повторяя запрос с нарастающей задержкой.
        """
        for attempt in range(max_retries):
            try:
                return self.create_task(text, template_uuid, session=session, batch_mode=batch_mode)
            except VoicerPaymentRequiredError:
                raise  # 402 — не ретраим, пробрасываем сразу
            except requests.exceptions.HTTPError as e:
                if e.response is not None and e.response.status_code == 429:
                    if attempt < max_retries - 1:
                        wait = min(5 + attempt * 3, 30)  # 5, 8, 11, 14 ... 30s
                        logger.info(
                            f"Voicer 429: слот занят, повтор через {wait}с "
                            f"(попытка {attempt + 1}/{max_retries})"
                        )
                        time.sleep(wait)
                        continue
                raise
        raise RuntimeError(f"Voicer: не удалось создать задачу после {max_retries} попыток (429)")

    @log_call
    def generate_batch(
        self,
        texts: list,
        save_dir: str,
        template_uuid: str = None,
        on_progress=None,
        stop_check=None,
        on_error=None,
        text_rewriter=None,
        indices: list = None,
    ) -> list:
        """Генерация сцен: каждый воркер создаёт→ждёт→скачивает по одной задаче.

        Макс. MAX_CONCURRENT (5) воркеров = макс. 5 одновременных задач на API.
        Файлы: voicer_{idx}.mp3

        Args:
            text_rewriter: Optional callback(idx, text) -> rewritten_text.
                           Вызывается при VoicerContentPolicyError для перегенерации текста.
            indices: Опциональный список реальных индексов сцен (len == len(texts)).
                     Если задан — файлы сохраняются как voicer_{indices[i]}.mp3,
                     иначе как voicer_{i}.mp3. Нужно для частичной догенерации
                     только недостающих сцен (см. pipeline_orchestrator).
        """
        if indices is not None and len(indices) != len(texts):
            raise ValueError(f"Voicer: len(indices)={len(indices)} != len(texts)={len(texts)}")
        # Preflight check — быстро проверить доступность API, failover при ошибке
        try:
            self._session.get(f"{self._base_url}/balance", timeout=(5, 10))
            logger.info("Voicer API preflight OK")
        except Exception as e:
            logger.warning(f"Voicer preflight failed on {self._base_url}: {e}, trying failover")
            self._failover()
            try:
                self._session.get(f"{self._base_url}/balance", timeout=(5, 10))
                logger.info(f"Voicer API preflight OK after failover to {self._base_url}")
            except Exception as e2:
                logger.error(f"Voicer API preflight failed on both URLs: {e2}")
                raise ConnectionError(f"Voicer API недоступен: {e2}") from e2

        total = len(texts)
        results = [None] * total
        done_count = 0
        lock = threading.Lock()
        # Shared flag: set on fatal 402 Payment Required — stops all workers
        fatal_error = threading.Event()

        @log_call
        def _process_one(idx: int, text: str) -> tuple:
            """Один воркер: создать задачу → дождаться → скачать."""
            file_idx = indices[idx] if indices is not None else idx
            save_path = os.path.join(save_dir, f"voicer_{file_idx}.mp3")
            sess = self._make_session()
            try:
                if fatal_error.is_set() or (stop_check and stop_check()):
                    return idx, None, "stopped"

                # Создаём задачу с backoff при 429
                # batch_mode=True — НЕ использовать _find_recent_task при таймауте,
                # чтобы не подхватить чужую задачу из параллельного воркера
                task_id = self._create_task_with_backoff(
                    text, template_uuid, session=sess, batch_mode=True
                )
                logger.info(f"Voicer batch: created task {task_id} for item {idx}")

                if fatal_error.is_set() or (stop_check and stop_check()):
                    return idx, None, "stopped"

                self.wait_for_result(task_id, session=sess, stop_check=stop_check)

                if fatal_error.is_set() or (stop_check and stop_check()):
                    return idx, None, "stopped"

                self.download_result(task_id, save_path, session=sess)
                return idx, save_path, "ok"

            except VoicerPaymentRequiredError as e:
                # 402 — баланс исчерпан, останавливаем ВСЕ воркеры
                fatal_error.set()
                logger.error("Voicer batch: FATAL 402 Payment Required — stopping all workers")
                if on_error:
                    on_error(idx, str(e))
                return idx, None, "fatal"

            except VoicerContentPolicyError as e:
                logger.warning(f"Voicer batch item {idx}: content policy error — {e}")
                # Перегенерируем текст через callback и повторяем один раз
                if text_rewriter and idx < len(texts):
                    try:
                        rewritten = text_rewriter(idx, texts[idx])
                        if rewritten and rewritten != texts[idx]:
                            logger.info(f"Voicer batch item {idx}: retrying with rewritten text")
                            new_task_id = self._create_task_with_backoff(
                                rewritten,
                                template_uuid,
                                session=sess,
                                batch_mode=True,
                            )
                            sess2 = self._make_session()
                            self.wait_for_result(new_task_id, session=sess2, stop_check=stop_check)
                            self.download_result(new_task_id, save_path, session=sess2)
                            return idx, save_path, "ok"
                    except Exception as retry_err:
                        logger.error(
                            f"Voicer batch item {idx}: rewrite retry also failed: {retry_err}"
                        )
                if on_error:
                    on_error(idx, f"Контент отклонён: {e}")
                return idx, None, "error"

            except Exception as e:
                logger.error(f"Voicer batch item {idx} failed: {e}")
                if on_error:
                    on_error(idx, str(e))
                return idx, None, "error"

        # Собираем задания (пропускаем пустые тексты)
        work_items = []
        for idx, text in enumerate(texts):
            if not text or not text.strip():
                logger.warning(f"Voicer batch item {idx}: empty text, skipping")
                continue
            work_items.append((idx, text))

        if not work_items:
            logger.warning("Voicer batch: no texts to process")
            return results

        # Запускаем воркеры: каждый создаёт→ждёт→скачивает (макс 5 параллельно)
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENT) as executor:
            futures = {}
            for idx, text in work_items:
                if fatal_error.is_set() or (stop_check and stop_check()):
                    logger.info("Voicer batch: stopped (fatal/user)")
                    break
                f = executor.submit(_process_one, idx, text)
                futures[f] = idx

            for future in as_completed(futures):
                try:
                    idx, path, status = future.result()
                except Exception as e:
                    idx = futures[future]
                    logger.error(f"Voicer batch item {idx}: worker error: {e}")
                    path, status = None, "error"
                if status in ("stopped", "fatal"):
                    logger.info(f"Voicer batch item {idx}: {status}")
                    continue
                results[idx] = path
                with lock:
                    done_count += 1
                    if on_progress:
                        suffix = " (ошибка)" if status == "error" else ""
                        on_progress(done_count, total, f"Voicer: {done_count}/{total}{suffix}")

        if fatal_error.is_set():
            logger.error("Voicer batch: прервано — баланс API исчерпан (402)")

        return results
