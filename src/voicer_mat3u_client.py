"""Voicer mat3u Client — прокси к ElevenLabs через voicer.mat3u.com.

Отличия от voicer_client.py (csv666):
- Bearer auth (а не api-key header)
- Один сервер https://voicer.mat3u.com (без failover)
- Нет /templates endpoint — голоса хардкодятся в KNOWN_VOICES
- Есть /retry endpoint для blocked_chunks

API: https://voicer.mat3u.com/openapi.json
"""

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from log_utils import log_call

# MP3-валидацию берём из yoyo_client (CLAUDE.md: «одна функция = один файл»)
from yoyo_client import _validate_mp3

logger = logging.getLogger("goldwork.voicer_mat3u")


BASE_URL = "https://voicer.mat3u.com"

# API лимит: макс 5 одновременных TTS задач (как voicer/yoyo)
MAX_CONCURRENT = 5

# Таймауты (D-10)
_TIMEOUT_CREATE = (10, 90)  # (connect, read) секунд
_TIMEOUT_STATUS = 30
_TIMEOUT_DOWNLOAD = (10, 90)
_POLL_INTERVAL = 2.0  # секунд между polls
_POLL_MAX_ATTEMPTS = 180  # ~6 минут потолок ожидания

# Default voice settings (ElevenLabs native nested format — D-16, RESEARCH §1.3)
DEFAULT_VOICE_SETTINGS = {
    "stability": 0.5,
    "similarity_boost": 0.75,
    "style": 0.0,
    "speed": 1.0,
    "use_speaker_boost": True,
}

# Захардкоженный список голосов — D-18, RESEARCH §2.
# API voicer.mat3u не имеет endpoint листинга; voice_id — raw ElevenLabs.
KNOWN_VOICES = [
    # ——— RU (русский язык, показываются первыми — D-18, D-20a) ———
    {
        "id": "AB9XsbSA4eLG12t2myjN",
        "label": "🇷🇺 Мужской — Диктор (глубокий)",
        "lang": "ru",
        "gender": "m",
    },
    {
        "id": "21m00Tcm4TlvDq8ikWAM",
        "label": "🇷🇺 Женский — Rachel (дружелюбный)",
        "lang": "ru",
        "gender": "f",
    },
    {
        "id": "EXAVITQu4vr4xnSDxMaL",
        "label": "🇷🇺 Женский — Bella (молодой)",
        "lang": "ru",
        "gender": "f",
    },
    {
        "id": "pNInz6obpgDQGcFmaJgB",
        "label": "🇷🇺 Мужской — Adam (низкий)",
        "lang": "ru",
        "gender": "m",
    },
    # ——— EN (английский язык) ———
    {
        "id": "ErXwobaYiN019PkySvjV",
        "label": "🇬🇧 Мужской — Antoni (уверенный)",
        "lang": "en",
        "gender": "m",
    },
    {
        "id": "TxGEqnHWrfWFTfGW9XjX",
        "label": "🇬🇧 Мужской — Josh (молодой)",
        "lang": "en",
        "gender": "m",
    },
    {
        "id": "TX3LPaxmHKxFdv7VOQHJ",
        "label": "🇬🇧 Мужской — Liam (рассказчик)",
        "lang": "en",
        "gender": "m",
    },
    {
        "id": "XB0fDUnXU5powFXDhCwa",
        "label": "🇬🇧 Женский — Charlotte (спокойный)",
        "lang": "en",
        "gender": "f",
    },
]


class VoicerMat3uContentPolicyError(RuntimeError):
    """Часть чанков заблокирована content-policy (blocked_chunks != null)."""

    def __init__(self, message: str, blocked_chunks=None):
        super().__init__(message)
        self.blocked_chunks = blocked_chunks or []


class VoicerMat3uQuotaExceededError(RuntimeError):
    """Квота символов исчерпана (remaining_characters <= 0 при subscription_type=characters).

    Определяется ДО создания задач через GET /user/stats. Retry бессмысленен.
    """


class VoicerMat3uNoSubscriptionError(RuntimeError):
    """subscription_type == 'no_subscription'. Пользователь не оформлял подписку."""


class VoicerMat3uClient:
    @log_call(skip_args=["api_key"])
    def __init__(self, api_key: str):
        if not api_key or not api_key.strip():
            raise ValueError("Voicer mat3u API key обязателен")
        self._api_key = api_key
        # D-02: Bearer auth (см. RESEARCH §1.2)
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "GoldWorkStudio/1.0 (voicer_mat3u_client)",
        }
        self._session = requests.Session()
        self._session.headers.update(self._headers)
        self._session.trust_env = False
        self._base_url = BASE_URL

    @log_call
    def get_user_stats(self) -> dict:
        """GET /api/v1/user/stats — user_id, subscription_type, remaining_characters."""
        url = f"{self._base_url}/api/v1/user/stats"
        resp = self._session.get(url, timeout=_TIMEOUT_STATUS)
        if resp.status_code == 401:
            raise ValueError("Voicer mat3u: недействительный токен (401)")
        if resp.status_code == 403:
            raise ValueError("Voicer mat3u: нет Authorization header (403)")
        resp.raise_for_status()
        return resp.json()

    @log_call
    def health_check(self) -> bool:
        """GET /health — preflight перед batch (D-11)."""
        try:
            url = f"{self._base_url}/health"
            resp = self._session.get(url, timeout=10)
            return resp.status_code == 200 and (resp.json() or {}).get("status") == "healthy"
        except Exception as e:
            logger.warning(f"Voicer mat3u health check failed: {e}")
            return False

    @log_call(skip_args=["text"])
    def create_task(
        self,
        text: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        voice_settings: dict | None = None,
    ) -> str:
        """Создать TTS-задачу. Возвращает task_id (UUID-string).

        Кодировка ошибок (RESEARCH §1.2):
        - 401 → ValueError (ключ невалиден)
        - 402 → VoicerMat3uQuotaExceededError
        - 422 → ValueError (bad payload)
        - 429 → RuntimeError (ретраим через _create_task_with_backoff)
        - 5xx → RuntimeError (ретраим)
        """
        if not text or not text.strip():
            raise ValueError("Voicer mat3u: text пустой")
        if not voice_id or not voice_id.strip():
            raise ValueError("Voicer mat3u: voice_id обязателен")

        payload = {
            "text": text,
            "voice_id": voice_id,
            "model_id": model_id,
            # D-16: nested object (ElevenLabs native)
            "voice_settings": voice_settings or DEFAULT_VOICE_SETTINGS,
            # D-13, D-14: one MP3 per scene, smart split, no auto-pause
            "split_type": "smart",
            "max_chunk_length": 1500,
            "split_output": False,
            "auto_pause_enabled": False,
        }

        url = f"{self._base_url}/api/v1/voice/synthesize"
        try:
            resp = self._session.post(url, json=payload, timeout=_TIMEOUT_CREATE)
        except requests.exceptions.Timeout as e:
            raise RuntimeError(f"Voicer mat3u: create_task timeout: {e}") from e
        except requests.exceptions.ConnectionError as e:
            raise RuntimeError(f"Voicer mat3u: connection error: {e}") from e

        if resp.status_code == 401:
            raise ValueError("Voicer mat3u: недействительный токен (401)")
        if resp.status_code == 402:
            raise VoicerMat3uQuotaExceededError("Voicer mat3u: квота символов исчерпана (402)")
        if resp.status_code == 422:
            raise ValueError(f"Voicer mat3u: bad payload (422): {resp.text[:200]}")
        if resp.status_code == 429:
            raise RuntimeError("Voicer mat3u: rate limit (429)")
        if resp.status_code >= 500:
            raise RuntimeError(
                f"Voicer mat3u: server error ({resp.status_code}): {resp.text[:200]}"
            )

        resp.raise_for_status()
        data = resp.json()
        task_id = data.get("task_id")
        if not task_id:
            raise RuntimeError(f"Voicer mat3u: create_task response missing task_id: {data}")
        logger.info(
            f"Voicer mat3u: task_id={task_id} chunks_count={data.get('chunks_count')} "
            f"estimated_time={data.get('estimated_time')}s"
        )
        return task_id

    @log_call(skip_args=["text"])
    def _create_task_with_backoff(
        self,
        text: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        voice_settings: dict | None = None,
        max_attempts: int = 6,
    ) -> str:
        """create_task с exponential backoff на 429 (D-10: min(5 + attempt*3, 30))."""
        for attempt in range(max_attempts):
            try:
                return self.create_task(text, voice_id, model_id, voice_settings)
            except RuntimeError as e:
                msg = str(e)
                if "429" in msg or "rate limit" in msg.lower():
                    wait = min(5 + attempt * 3, 30)
                    logger.warning(
                        f"Voicer mat3u: 429 rate limit, attempt {attempt + 1}/{max_attempts}, "
                        f"sleep {wait}s"
                    )
                    time.sleep(wait)
                    continue
                # 5xx — тоже ретраим с backoff
                if "server error" in msg.lower():
                    wait = min(3 + attempt * 2, 20)
                    logger.warning(
                        f"Voicer mat3u: 5xx server error, attempt {attempt + 1}/{max_attempts}, "
                        f"sleep {wait}s"
                    )
                    time.sleep(wait)
                    continue
                raise
        raise RuntimeError(f"Voicer mat3u: create_task failed after {max_attempts} attempts")

    @log_call
    def wait_for_result(self, task_id: str, stop_check=None, timeout: int | None = None) -> str:
        """Polling GET /api/v1/voice/status/{task_id} каждые _POLL_INTERVAL секунд.

        Terminal (RESEARCH §1.1):
        - status=completed → return "completed"
        - status=failed с непустым blocked_chunks → VoicerMat3uContentPolicyError
        - status=failed без blocked_chunks → RuntimeError
        - Неизвестный status → логируем и продолжаем poll, fallback по timeout
        """
        url = f"{self._base_url}/api/v1/voice/status/{task_id}"
        observed_statuses = set()

        # Caller может задать кастомный timeout (сек) — нужен для unified
        # (длинный текст синтезируется минуты). Конвертим в число попыток
        # по _POLL_INTERVAL. None → используем дефолтную константу.
        if timeout is not None:
            max_attempts = max(1, int(timeout / _POLL_INTERVAL))
        else:
            max_attempts = _POLL_MAX_ATTEMPTS

        for attempt in range(max_attempts):
            if stop_check is not None and stop_check():
                raise RuntimeError("Voicer mat3u: прервано пользователем (stop_check)")
            try:
                resp = self._session.get(url, timeout=_TIMEOUT_STATUS)
            except requests.exceptions.Timeout:
                logger.warning(f"Voicer mat3u: status poll timeout attempt {attempt}")
                time.sleep(_POLL_INTERVAL)
                continue

            if resp.status_code == 404:
                raise RuntimeError(f"Voicer mat3u: task_id {task_id} не найден (404)")
            if resp.status_code >= 500:
                logger.warning(f"Voicer mat3u: status 5xx attempt {attempt}")
                time.sleep(_POLL_INTERVAL)
                continue
            resp.raise_for_status()

            data = resp.json()
            status = (data.get("status") or "").lower()
            if status not in observed_statuses:
                observed_statuses.add(status)
                logger.info(f"Voicer mat3u: task {task_id} status={status} (new)")

            if status == "completed":
                return "completed"
            if status in ("failed", "error"):
                err_msg = data.get("error_message") or "Voicer mat3u: unknown failure"
                blocked = data.get("blocked_chunks") or []
                if blocked:
                    raise VoicerMat3uContentPolicyError(err_msg, blocked_chunks=blocked)
                raise RuntimeError(f"Voicer mat3u task {task_id} failed: {err_msg[:200]}")

            # pending / processing / неизвестные — продолжаем poll
            time.sleep(_POLL_INTERVAL)

        raise TimeoutError(
            f"Voicer mat3u: task {task_id} не завершился за "
            f"{_POLL_INTERVAL * max_attempts:.0f}с. Observed statuses: {observed_statuses}"
        )

    @log_call
    def download_result(self, task_id: str, save_path: str) -> str:
        """GET /api/v1/voice/download/{task_id} → сохранить MP3 + валидировать ffprobe."""
        url = f"{self._base_url}/api/v1/voice/download/{task_id}"
        resp = self._session.get(url, timeout=_TIMEOUT_DOWNLOAD, stream=True)
        if resp.status_code == 400:
            raise RuntimeError(f"Voicer mat3u: задача {task_id} ещё не завершена (400)")
        if resp.status_code == 404:
            raise RuntimeError(f"Voicer mat3u: task_id {task_id} не найден (404)")
        resp.raise_for_status()

        content_type = resp.headers.get("Content-Type", "")
        if "audio" not in content_type.lower() and "octet-stream" not in content_type.lower():
            logger.warning(f"Voicer mat3u: unexpected content-type {content_type}")

        os.makedirs(os.path.dirname(save_path) or ".", exist_ok=True)
        total_bytes = 0
        with open(save_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=32 * 1024):
                if chunk:
                    f.write(chunk)
                    total_bytes += len(chunk)
        logger.info(f"Voicer mat3u: downloaded {total_bytes} bytes → {save_path}")

        # MP3-валидация через ffprobe (импорт из yoyo_client)
        if not _validate_mp3(save_path):
            raise RuntimeError(f"Voicer mat3u: скачанный файл не валидный MP3: {save_path}")
        return save_path

    @log_call
    def retry_blocked_chunks(self, task_id: str, corrected_chunks: list) -> dict:
        """POST /api/v1/voice/retry/{task_id} с body {corrected_chunks:[{index,text}, ...]}.

        ВНИМАНИЕ: формат blocked_chunks в response не задокументирован в OpenAPI,
        поэтому в текущем pipeline НЕ используется (см. RESEARCH §1.4).
        Вместо этого при VoicerMat3uContentPolicyError создаётся новая задача
        с пересписанной narration. Этот метод оставлен как API-contract для
        будущего UI-инструмента ручной правки.
        """
        url = f"{self._base_url}/api/v1/voice/retry/{task_id}"
        payload = {"corrected_chunks": corrected_chunks}
        resp = self._session.post(url, json=payload, timeout=_TIMEOUT_CREATE)
        resp.raise_for_status()
        try:
            return resp.json()
        except ValueError:
            return {}

    @log_call(skip_args=["text"])
    def generate_one(
        self,
        text: str,
        save_path: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        voice_settings: dict | None = None,
        stop_check=None,
        timeout: int | None = None,
    ) -> str:
        """Полный цикл: create → wait → download для одной сцены.

        Args:
            timeout: max wait для wait_for_result (сек). None → дефолтные
                ~6 минут (_POLL_MAX_ATTEMPTS × _POLL_INTERVAL); подходит
                для per-scene. Для unified caller обязан передать большее.
        """
        task_id = self._create_task_with_backoff(text, voice_id, model_id, voice_settings)
        self.wait_for_result(task_id, stop_check=stop_check, timeout=timeout)
        return self.download_result(task_id, save_path)

    @log_call(skip_args=["items"])
    def generate_batch(
        self,
        items: list,
        save_dir: str,
        voice_id: str,
        model_id: str = "eleven_multilingual_v2",
        voice_settings: dict | None = None,
        stop_check=None,
        text_rewriter=None,
    ) -> list:
        """Batch TTS: параллельно 5 воркеров, файлы voicer_mat3u_{idx}.mp3.

        items: [{"idx": int, "text": str}, ...]
        voice_id: один на весь batch (все сцены — один голос)
        text_rewriter: callable(text) → new_text — для retry на content-policy
        Returns: [{"idx": int, "path": str, "ok": bool, "error": str|None}, ...]

        Preflight (D-11, RESEARCH §1.2):
        1. get_user_stats → проверить subscription_type + remaining_characters
        2. health_check → предупредить юзера, если сервер не отвечает
        """
        # === Preflight ===
        try:
            stats = self.get_user_stats()
        except (VoicerMat3uNoSubscriptionError, VoicerMat3uQuotaExceededError):
            raise
        except Exception as e:
            raise RuntimeError(f"Voicer mat3u: не удалось получить user/stats: {e}") from e

        sub_type = stats.get("subscription_type", "")
        if sub_type == "no_subscription":
            raise VoicerMat3uNoSubscriptionError(
                "Voicer mat3u: на ключе нет активной подписки. Оформите на voicer.mat3u.com."
            )
        if sub_type == "characters":
            remaining = stats.get("remaining_characters", 0) or 0
            if remaining <= 0:
                raise VoicerMat3uQuotaExceededError(
                    f"Voicer mat3u: квота исчерпана "
                    f"(0 из {stats.get('total_characters', '?')} символов)."
                )
            # Грубая оценка: сумма длин текстов <= remaining
            total_chars = sum(len(it.get("text", "")) for it in items)
            if total_chars > remaining:
                raise VoicerMat3uQuotaExceededError(
                    f"Voicer mat3u: остаток {remaining} символов, требуется {total_chars}."
                )

        if not self.health_check():
            logger.warning("Voicer mat3u: /health не отвечает healthy — пробуем batch всё равно")

        os.makedirs(save_dir, exist_ok=True)
        results: list = [None] * len(items)

        def _worker(slot: int, item: dict) -> dict:
            idx = item["idx"]
            text = item["text"]
            save_path = os.path.join(save_dir, f"voicer_mat3u_{idx}.mp3")
            current_text = text
            max_rewrite_attempts = 3
            for rewrite_attempt in range(max_rewrite_attempts + 1):
                if stop_check is not None and stop_check():
                    return {"idx": idx, "path": None, "ok": False, "error": "stopped"}
                try:
                    self.generate_one(
                        current_text,
                        save_path,
                        voice_id,
                        model_id,
                        voice_settings,
                        stop_check=stop_check,
                    )
                    return {"idx": idx, "path": save_path, "ok": True, "error": None}
                except VoicerMat3uContentPolicyError as e:
                    if text_rewriter and rewrite_attempt < max_rewrite_attempts:
                        logger.warning(
                            f"Voicer mat3u idx={idx}: content policy, rewrite attempt "
                            f"{rewrite_attempt + 1}/{max_rewrite_attempts}"
                        )
                        current_text = text_rewriter(current_text) or current_text
                        continue
                    return {
                        "idx": idx,
                        "path": None,
                        "ok": False,
                        "error": f"content_policy: {e}",
                    }
                except (VoicerMat3uQuotaExceededError, VoicerMat3uNoSubscriptionError):
                    # Неретраимые — пробрасываем наверх, чтобы прервать batch
                    raise
                except Exception as e:
                    return {"idx": idx, "path": None, "ok": False, "error": str(e)}

            return {"idx": idx, "path": None, "ok": False, "error": "max_rewrites exceeded"}

        with ThreadPoolExecutor(
            max_workers=MAX_CONCURRENT, thread_name_prefix="voicer-mat3u"
        ) as pool:
            futures = {pool.submit(_worker, i, it): i for i, it in enumerate(items)}
            for fut in as_completed(futures):
                slot = futures[fut]
                try:
                    results[slot] = fut.result()
                except (VoicerMat3uQuotaExceededError, VoicerMat3uNoSubscriptionError):
                    # Отменяем остаток и пробрасываем
                    for other in futures:
                        other.cancel()
                    raise
                except Exception as e:
                    results[slot] = {
                        "idx": items[slot]["idx"],
                        "path": None,
                        "ok": False,
                        "error": str(e),
                    }
        return results
