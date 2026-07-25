"""Shared SRT subtitle generation utility.

Used by both main pipeline and clone wizard.
Supports local Whisper transcription for word-level timestamps.
"""

import logging
import os
import subprocess
import threading

logger = logging.getLogger(__name__)

# --- Language mapping (UI name → Whisper ISO code) ---
_LANG_MAP = {
    "Русский": "ru",
    "English": "en",
    "Español": "es",
    "Français": "fr",
    "Deutsch": "de",
    "Italiano": "it",
    "Português": "pt",
    "Nederlands": "nl",
    "Polski": "pl",
    "Čeština": "cs",
    "Українська": "uk",
    "Türkçe": "tr",
    "العربية": "ar",
    "हिंदी": "hi",
    "中文": "zh",
    "日本語": "ja",
    "한국어": "ko",
    "Tiếng Việt": "vi",
    "ไทย": "th",
    "Bahasa Indonesia": "id",
    "Filipino": "tl",
    "Svenska": "sv",
    "Norsk": "no",
    "Dansk": "da",
    "Suomi": "fi",
    "Română": "ro",
    "Magyar": "hu",
    "Български": "bg",
    "Ελληνικά": "el",
}


def lang_to_whisper_code(language_name):
    """Convert UI language name to Whisper ISO code. E.g. 'English' → 'en'.

    Returns None if language is unknown — Whisper will auto-detect.
    """
    if not language_name:
        return None  # auto-detect
    # Already an ISO code (2-letter)
    if len(language_name) <= 3 and language_name.isascii():
        return language_name.lower()
    return _LANG_MAP.get(language_name)  # None if not found → auto-detect


# --- Local Whisper (faster-whisper) ---
# Singleton: model loads once, reused across calls.
# faster-whisper is bundled in the build — no runtime install needed.
# Model "small" (~250MB) downloads from HuggingFace on first use.
_whisper_model = None
_whisper_lock = threading.Lock()

# Public flag for callers to display error messages
last_whisper_error = ""


def _get_whisper_model(model_size="small"):
    """Get or create singleton WhisperModel. Thread-safe."""
    global _whisper_model
    if _whisper_model is not None:
        return _whisper_model
    with _whisper_lock:
        if _whisper_model is not None:
            return _whisper_model
        from faster_whisper import WhisperModel

        logger.info("Loading Whisper model '%s'...", model_size)
        _whisper_model = WhisperModel(
            model_size,
            device="cpu",
            compute_type="auto",
        )
        logger.info("Whisper model loaded successfully")
        return _whisper_model


def is_whisper_available():
    """Check if faster-whisper can be imported. Returns True/False."""
    try:
        import faster_whisper  # noqa: F401

        return True
    except ImportError:
        return False


def ensure_whisper(log_fn=None):
    """Compatibility wrapper — faster-whisper is now bundled in the build.

    Returns True if whisper is available, False otherwise.
    Kept for backward compatibility with main_webview.py and clone_api.py.
    """
    global last_whisper_error
    last_whisper_error = ""

    if not is_whisper_available():
        last_whisper_error = (
            "faster-whisper не найден в сборке. "
            "Переустановите приложение или обратитесь в поддержку."
        )
        if log_fn:
            log_fn(last_whisper_error)
        return False

    # Try loading the model (downloads ~250MB on first use)
    try:
        if log_fn:
            log_fn("Загружаем модель Whisper (~250MB при первом запуске)...")
        _get_whisper_model()
        return True
    except Exception as e:
        last_whisper_error = f"Ошибка загрузки модели Whisper: {e}"
        logger.exception("Whisper model load failed")
        if log_fn:
            log_fn(last_whisper_error)
        return False


def determine_whisper_source(whisper_enabled, audio_paths, veo_video_map, tts_disabled):
    """Determine Whisper transcription source based on priority.

    Priority: TTS audio > VEO video > fallback.

    Args:
        whisper_enabled: bool -- user toggle
        audio_paths: list of TTS audio file paths (may be empty)
        veo_video_map: dict {scene_idx: video_path} (may be empty)
        tts_disabled: bool -- whether TTS is disabled in pipeline

    Returns:
        tuple: ('tts', audio_paths) or ('veo', veo_paths) or ('fallback', None)
    """
    if not whisper_enabled:
        return ("fallback", None)
    if not tts_disabled and audio_paths:
        return ("tts", list(audio_paths))
    if veo_video_map:
        veo_files = [veo_video_map[k] for k in sorted(veo_video_map.keys())]
        return ("veo", veo_files)
    return ("fallback", None)


def transcribe_audio_local(audio_path, language=None):
    """Transcribe audio file with faster-whisper, returning word-level timestamps.

    Args:
        audio_path: path to audio file (mp3, wav, etc.)
        language: ISO code ("ru", "en", etc.) or None for auto-detect

    Returns:
        list of dicts: [{"word": "hello", "start": 0.0, "end": 0.42}, ...]
        Empty list on failure.
    """
    if not audio_path or not os.path.exists(audio_path):
        logger.warning("transcribe_audio_local: file not found: %s", audio_path)
        return []

    lang_code = lang_to_whisper_code(language) if language else None

    try:
        model = _get_whisper_model()
        transcribe_kwargs = {
            "word_timestamps": True,
            "vad_filter": True,
        }
        if lang_code:
            transcribe_kwargs["language"] = lang_code
        segments, info = model.transcribe(audio_path, **transcribe_kwargs)

        words = []
        for segment in segments:
            if segment.words:
                for w in segment.words:
                    words.append(
                        {
                            "word": w.word.strip(),
                            "start": w.start,
                            "end": w.end,
                        }
                    )

        logger.info(
            "Transcribed %s: %d words (lang=%s, prob=%.2f)",
            os.path.basename(audio_path),
            len(words),
            getattr(info, "language", "?"),
            getattr(info, "language_probability", 0),
        )

        # Retry without VAD filter if first attempt returned nothing
        if not words:
            logger.info("VAD filter returned 0 words, retrying without vad_filter...")
            transcribe_kwargs["vad_filter"] = False
            segments2, info2 = model.transcribe(audio_path, **transcribe_kwargs)
            for segment in segments2:
                if segment.words:
                    for w in segment.words:
                        words.append(
                            {
                                "word": w.word.strip(),
                                "start": w.start,
                                "end": w.end,
                            }
                        )
            logger.info("Retry without VAD: %d words", len(words))

        return words

    except Exception as e:
        logger.exception("transcribe_audio_local failed: %s", e)
        return []


def _write_grouped_words(f, words, sub_idx, words_per_line, time_offset=0.0):
    """Write words grouped by words_per_line to SRT file.

    Args:
        f: file handle
        words: list of Word objects (with .word, .start, .end)
        sub_idx: current subtitle index
        words_per_line: how many words per subtitle entry
        time_offset: time offset for multi-video concatenation

    Returns:
        updated sub_idx
    """
    for i in range(0, len(words), words_per_line):
        group = words[i : i + words_per_line]
        text = " ".join(w.word.strip() for w in group).upper()
        start = group[0].start + time_offset
        end = group[-1].end + time_offset
        sub_idx += 1
        f.write(f"{sub_idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{text}\n\n")
    return sub_idx


def _srt_from_words(words, output_path, pop_words, words_per_line, time_offset=0.0):
    """Write SRT from word dicts (subprocess-compatible format).

    Returns (sub_idx, last_end) for chaining multiple files.
    """
    sub_idx = 0
    with open(output_path, "w", encoding="utf-8") as f:
        if pop_words and words:
            for i in range(0, len(words), words_per_line):
                group = words[i : i + words_per_line]
                text = " ".join(w["word"].strip() for w in group).upper()
                start = group[0]["start"] + time_offset
                end = group[-1]["end"] + time_offset
                sub_idx += 1
                f.write(f"{sub_idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{text}\n\n")
        elif words:
            # Sentence-level fallback: join all words as one entry
            text = " ".join(w["word"].strip() for w in words).upper()
            start = words[0]["start"] + time_offset
            end = words[-1]["end"] + time_offset
            sub_idx += 1
            f.write(f"{sub_idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{text}\n\n")
    return sub_idx


def generate_srt_from_video(
    video_path, output_path, pop_words=True, language=None, words_per_line=2
):
    """Transcribe video/audio file with Whisper and generate SRT.

    Works with any media file — mp4, mp3, wav, etc.
    Whisper extracts audio from video automatically.

    Args:
        video_path: path to video or audio file
        output_path: where to write the .srt file
        pop_words: if True, word-level (grouped by words_per_line); if False, sentence-level
        language: ISO code or None for auto-detect
        words_per_line: how many words per subtitle (1-4, default 2)

    Returns:
        output_path on success, None on failure
    """
    if not video_path or not os.path.exists(video_path):
        logger.warning("generate_srt_from_video: file not found: %s", video_path)
        return None

    try:
        model = _get_whisper_model()
        transcribe_kwargs = {"word_timestamps": True, "vad_filter": True}
        if language:
            code = lang_to_whisper_code(language)
            if code:
                transcribe_kwargs["language"] = code
        segments, _info = model.transcribe(video_path, **transcribe_kwargs)

        with open(output_path, "w", encoding="utf-8") as f:
            sub_idx = 0

            for segment in segments:
                if pop_words and segment.words:
                    sub_idx = _write_grouped_words(f, segment.words, sub_idx, words_per_line)
                else:
                    text = segment.text.strip()
                    if text:
                        sub_idx += 1
                        f.write(
                            f"{sub_idx}\n"
                            f"{_fmt_srt_time(segment.start)} --> {_fmt_srt_time(segment.end)}\n"
                            f"{text.upper()}\n\n"
                        )

        logger.info(
            "SRT from video: %s → %s (%d entries, pop_words=%s)",
            os.path.basename(video_path),
            os.path.basename(output_path),
            sub_idx,
            pop_words,
        )
        return output_path if sub_idx > 0 else None

    except Exception as e:
        logger.exception("generate_srt_from_video failed: %s", e)
        return None


def generate_srt_from_videos(
    video_paths, output_path, pop_words=True, language=None, words_per_line=2
):
    """Transcribe multiple video files and generate a single SRT with correct time offsets.

    Args:
        video_paths: list of video file paths (in playback order)
        output_path: where to write the .srt file
        pop_words: if True, word-level (grouped by words_per_line); if False, sentence-level
        language: ISO code or None for auto-detect
        words_per_line: how many words per subtitle (1-4, default 2)

    Returns:
        output_path on success, None on failure
    """
    if not video_paths:
        return None

    # Single file — delegate
    if len(video_paths) == 1:
        return generate_srt_from_video(
            video_paths[0], output_path, pop_words, language, words_per_line
        )

    try:
        model = _get_whisper_model()
        transcribe_kwargs = {"word_timestamps": True, "vad_filter": True}
        if language:
            code = lang_to_whisper_code(language)
            if code:
                transcribe_kwargs["language"] = code

        with open(output_path, "w", encoding="utf-8") as f:
            sub_idx = 0
            time_offset = 0.0

            for vpath in video_paths:
                if not os.path.exists(vpath):
                    logger.warning("Skipping missing video: %s", vpath)
                    continue

                segments, info = model.transcribe(vpath, **transcribe_kwargs)

                last_end = 0.0
                for segment in segments:
                    last_end = segment.end
                    if pop_words and segment.words:
                        sub_idx = _write_grouped_words(
                            f, segment.words, sub_idx, words_per_line, time_offset
                        )
                    else:
                        text = segment.text.strip()
                        if text:
                            sub_idx += 1
                            f.write(
                                f"{sub_idx}\n"
                                f"{_fmt_srt_time(segment.start + time_offset)} --> "
                                f"{_fmt_srt_time(segment.end + time_offset)}\n"
                                f"{text.upper()}\n\n"
                            )

                # Offset by video duration; fallback to last segment end
                duration = info.duration if info.duration else last_end
                time_offset += duration

        logger.info(
            "SRT from %d videos: %s (%d entries, pop_words=%s)",
            len(video_paths),
            os.path.basename(output_path),
            sub_idx,
            pop_words,
        )
        return output_path if sub_idx > 0 else None

    except Exception as e:
        logger.exception("generate_srt_from_videos failed: %s", e)
        return None


def get_audio_duration(path, ffprobe_exe=None):
    """Get audio file duration in seconds using ffprobe."""
    if not path or not os.path.exists(path):
        return 0.0
    exe = ffprobe_exe or "ffprobe"
    cmd = [
        exe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        path,
    ]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        return float(res.stdout.strip()) if res.returncode == 0 else 0.0
    except Exception as e:
        logger.warning("get_audio_duration error for %s: %s", path, e)
        return 0.0


def _fmt_srt_time(seconds):
    """Format seconds as SRT timestamp: HH:MM:SS,mmm"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds - int(seconds)) * 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def generate_srt_from_scenes(
    scenes,
    audio_paths,
    output_path,
    ffprobe_exe=None,
    pop_words=False,
    use_whisper=True,
    words_per_line=2,
    language=None,
):
    """Generate SRT file from scenes and their audio files.

    Args:
        scenes: list of dicts with 'narration' key
        audio_paths: list of audio file paths (same order as scenes)
        output_path: where to write the .srt file
        ffprobe_exe: path to ffprobe binary (None = use system ffprobe)
        pop_words: if True, generate word-level SRT (grouped by words_per_line)
        use_whisper: if True, use local Whisper for accurate word timestamps
        words_per_line: how many words per subtitle entry (1-4, default 2)
        language: ISO language code for Whisper or None for auto-detect

    Returns:
        tuple (output_path, word_timestamps) on success, (None, None) on failure.
        word_timestamps is a list of dicts with sub_idx and words list,
        or None if Whisper was not used.
    """
    try:
        count = min(len(scenes), len(audio_paths))
        whisper_ok = use_whisper and pop_words and is_whisper_available()
        all_word_timestamps = []

        with open(output_path, "w", encoding="utf-8") as f:
            current_time = 0.0
            sub_idx = 0

            for i in range(count):
                narration = scenes[i].get("narration", "").replace("\n", " ").strip()

                duration = get_audio_duration(audio_paths[i], ffprobe_exe)
                if duration <= 0:
                    current_time += max(duration, 0)
                    continue

                # If narration is empty but Whisper is available, transcribe directly
                if not narration and not (pop_words and whisper_ok):
                    current_time += duration
                    continue

                start_sec = current_time
                end_sec = current_time + duration

                if pop_words and whisper_ok:
                    # Word-level with REAL timestamps from Whisper
                    words = transcribe_audio_local(audio_paths[i], language=language)
                    if words:
                        for j in range(0, len(words), words_per_line):
                            group = words[j : j + words_per_line]
                            text = " ".join(w["word"].strip() for w in group).upper()
                            start = group[0]["start"] + current_time
                            end = group[-1]["end"] + current_time
                            sub_idx += 1
                            f.write(
                                f"{sub_idx}\n"
                                f"{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n"
                                f"{text}\n\n"
                            )
                            all_word_timestamps.append(
                                {
                                    "sub_idx": sub_idx,
                                    "words": [
                                        {
                                            "word": w["word"].strip(),
                                            "start": w["start"] + current_time,
                                            "end": w["end"] + current_time,
                                        }
                                        for w in group
                                    ],
                                }
                            )
                    else:
                        # Whisper failed for this file -- fallback to even distribution
                        words_text = narration.split()
                        if words_text:
                            dur_per_word = duration / len(words_text)
                            for w_i, word in enumerate(words_text):
                                ws = start_sec + w_i * dur_per_word
                                we = ws + dur_per_word
                                sub_idx += 1
                                f.write(
                                    f"{sub_idx}\n"
                                    f"{_fmt_srt_time(ws)} --> {_fmt_srt_time(we)}\n"
                                    f"{word.upper()}\n\n"
                                )
                elif pop_words:
                    # Word-level: split narration into words, distribute evenly (fallback)
                    words = narration.split()
                    if words:
                        dur_per_word = duration / len(words)
                        for w_i, word in enumerate(words):
                            ws = start_sec + w_i * dur_per_word
                            we = ws + dur_per_word
                            sub_idx += 1
                            f.write(
                                f"{sub_idx}\n"
                                f"{_fmt_srt_time(ws)} --> {_fmt_srt_time(we)}\n"
                                f"{word.upper()}\n\n"
                            )
                else:
                    # Sentence-level: one subtitle per scene
                    sub_idx += 1
                    f.write(
                        f"{sub_idx}\n"
                        f"{_fmt_srt_time(start_sec)} --> {_fmt_srt_time(end_sec)}\n"
                        f"{narration.upper()}\n\n"
                    )

                current_time += duration

        logger.info("SRT generated: %s (%d entries, whisper=%s)", output_path, sub_idx, whisper_ok)
        return (output_path, all_word_timestamps if all_word_timestamps else None)

    except Exception as e:
        logger.exception("SRT generation error: %s", e)
        return (None, None)
