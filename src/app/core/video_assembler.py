import logging
import os
import re
import shutil
import subprocess
import sys
import textwrap

import dotenv

logger = logging.getLogger("goldwork.assembler")


def _srt_has_entries(path: str) -> bool:
    """Return True if SRT file exists and contains at least one subtitle entry."""
    if not path or not os.path.exists(path):
        return False
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            content = f.read(512)
        return "-->" in content
    except OSError:
        return False


def _ffmpeg_escape_path(path: str) -> str:
    """Escape path for FFmpeg subtitle/ass filter argument.

    FFmpeg filter parser treats ':', ''', '\\', '[', ']', ';', ',' and spaces
    as special characters. They must be backslash-escaped inside the filter
    string, AND forward slashes must be used on all platforms.
    """
    p = os.path.abspath(path).replace("\\", "/")
    # Order matters: escape backslash-replacement first, then the rest
    for ch in ("'", ":", "[", "]", ";", ",", " "):
        p = p.replace(ch, f"\\{ch}")
    return p


# --- PATCH DOTENV for UTF-16 BOM support ---
# Fixes "UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff"
_original_load_dotenv = dotenv.load_dotenv


def _safe_load_dotenv(*args, **kwargs):
    try:
        return _original_load_dotenv(*args, **kwargs)
    except UnicodeDecodeError:
        logger.warning(".env encoding issue detected, retrying with UTF-16")
        kwargs["encoding"] = "utf-16"
        return _original_load_dotenv(*args, **kwargs)


dotenv.load_dotenv = _safe_load_dotenv
# -------------------------------------------

# Workaround for MoviePy dotenv issue - set before importing moviepy
os.environ["MOVIEPY_DOTENV_DISABLE"] = "1"


# --- Helper: hide console window on Windows for all subprocess calls ---
def _win_startupinfo():
    """Return STARTUPINFO that hides the console window on Windows, None on other OS."""
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        return si
    return None


# --- PATCH MoviePy tools.subprocess_call for Windows encoding ---
# moviepy/tools.py:46 does `err.decode("utf8")` which crashes on Windows
# if ffmpeg stderr contains non-UTF-8 bytes (BOM, CP1251, etc.)
try:
    import subprocess as _sp

    import moviepy.tools as _mt
    import proglog as _pg

    def _safe_subprocess_call(cmd, logger="bar"):
        logger = _pg.default_bar_logger(logger)
        logger(message="MoviePy - Running:\n>>> " + " ".join(cmd))
        popen_params = _mt.cross_platform_popen_params(
            {"stdout": _sp.DEVNULL, "stderr": _sp.PIPE, "stdin": _sp.DEVNULL}
        )
        popen_params["startupinfo"] = _win_startupinfo()
        proc = _sp.Popen(cmd, **popen_params)
        out, err = proc.communicate()
        proc.stderr.close()
        if proc.returncode:
            logger(message="MoviePy - Command returned an error")
            raise OSError(err.decode("utf-8", errors="replace"))
        else:
            logger(message="MoviePy - Command successful")
        del proc

    _mt.subprocess_call = _safe_subprocess_call
except ImportError:
    logger.debug("moviepy.tools not available, skipping subprocess_call patch")


def parse_srt(srt_path):
    """Parse SRT/VTT file and return list of (start_sec, end_sec, text) tuples."""
    entries = []
    if not os.path.exists(srt_path):
        return entries

    content = open(srt_path, encoding="utf-8").read()
    # Convert VTT to SRT-like format if needed
    content = re.sub(r"^WEBVTT.*?\n", "", content, flags=re.MULTILINE)

    # Regex to find SRT entries: "1\n00:00:00,000 --> 00:00:01,500\nText"
    pattern = r"(\d+)\s*\n(\d{1,2}:\d{2}:\d{2}[,．.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,．.]\d{1,3})\s*\n([\s\S]*?)(?=\n\n|\n\d+\s*\n|$)"
    matches = re.findall(pattern, content, re.MULTILINE)

    def time_to_sec(tstr):
        # Handle formats like "00:00:01,500" or "00:00:01.500"
        tstr = tstr.replace("，", ",").replace("．", ".")
        if "," in tstr:
            main, millis = tstr.split(",")
        elif "." in tstr:
            main, millis = tstr.split(".")
        else:
            main, millis = tstr, "0"
        parts = main.split(":")
        if len(parts) == 3:
            h, m, s = parts
        else:
            h, m, s = 0, parts[0], parts[1]
        return float(h) * 3600 + float(m) * 60 + float(s) + float(millis.ljust(3, "0")[:3]) / 1000

    for match in matches:
        idx, start_str, end_str, text = match
        start = time_to_sec(start_str)
        end = time_to_sec(end_str)
        text = text.strip().replace("\n", " ")
        entries.append((start, end, text))

    return entries


def convert_srt_to_ass(
    srt_path,
    output_ass_path,
    style_mode="default",
    custom_settings=None,
    target_w=1920,
    target_h=1080,
    word_timestamps=None,
    accent=False,
):
    """
    Convert SRT file to ASS format with embedded styles.
    This allows FFmpeg to use subtitles WITHOUT requiring libass force_style support.

    Supports:
    - Custom font, size, colors, outline, shadow, alignment, margins
    - Pop-words mode: each word shown separately with accent color for key words
    - Uppercase mode
    - Accent color for pop-word highlighting via ASS override tags

    Args:
        srt_path: Path to input SRT file
        output_ass_path: Path to output ASS file
        style_mode: "default" or "viral" for different styling (used if custom_settings is None)
        custom_settings: Dict with custom subtitle settings (overrides style_mode)
    """
    # Parse SRT entries
    entries = parse_srt(srt_path)

    if not entries:
        logger.warning("No subtitle entries found in %s", srt_path)
        return False

    # Helper to convert hex color to ASS format (&HAABBGGRR)
    def hex_to_ass_color(hex_color):
        """Convert #RRGGBB to &H00BBGGRR (ASS format with alpha)"""
        hex_color = hex_color.lstrip("#")
        if len(hex_color) == 6:
            r, g, b = hex_color[0:2], hex_color[2:4], hex_color[4:6]
            return f"&H00{b}{g}{r}".upper()
        return "&H00FFFFFF"  # Default white

    # Check for pop-words and accent color settings
    use_pop_words = False
    use_uppercase = True  # Default uppercase for subtitles
    accent_ass_color = None

    if custom_settings:
        use_pop_words = custom_settings.get("pop_words", False)
        use_uppercase = custom_settings.get("uppercase", True)
        accent_hex = custom_settings.get("accent_color", "#FFD700")
        accent_ass_color = hex_to_ass_color(accent_hex)

    # Define ASS styles
    if custom_settings:
        # Use custom settings from Subtitle Studio
        font_name = custom_settings.get("font_name", "Impact")
        font_size = custom_settings.get("font_size", 84)
        bold = -1 if custom_settings.get("bold", True) else 0
        italic = -1 if custom_settings.get("italic", False) else 0

        primary_color = hex_to_ass_color(custom_settings.get("primary_color", "#FFFFFF"))
        outline_color = hex_to_ass_color(custom_settings.get("outline_color", "#000000"))
        shadow_color = hex_to_ass_color(custom_settings.get("shadow_color", "#000000"))

        outline_size = custom_settings.get("outline_size", 5)
        shadow_size = custom_settings.get("shadow_size", 0)
        alignment = custom_settings.get("alignment", 2)
        margin_v = custom_settings.get("margin_v", 140)
        margin_l = custom_settings.get("margin_l", 10)
        margin_r = custom_settings.get("margin_r", 10)

        style_def = (
            f"Style: Default,{font_name},{font_size},{primary_color},&H000000FF,{outline_color},{shadow_color},"
            f"{bold},{italic},0,0,100,100,0,0,1,{outline_size},{shadow_size},{alignment},{margin_l},{margin_r},{margin_v},1"
        )
    elif style_mode == "viral":
        # VIRAL STYLE: Yellow Impact font with bold outline (HUGE SIZE FOR VIRAL SHORTS)
        style_def = (
            "Style: Default,Impact,88,&H00FFFF,&H000000FF,&H00000000,&H00000000,"
            "1,0,0,0,100,100,0,0,1,6,1,2,10,10,150,1"
        )
    else:
        # DEFAULT STYLE: White Impact font with outline (LARGE SIZE)
        style_def = (
            "Style: Default,Impact,84,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
            "1,0,0,0,100,100,0,0,1,5,1,2,10,10,140,1"
        )

    # accent_ass_color is needed for karaoke highlight (D-06)
    # No separate Karaoke style needed — we use \c overrides on Default style

    # Build word_timestamps lookup for fast access
    wt_lookup = {}
    if word_timestamps:
        for wt in word_timestamps:
            wt_lookup[wt["sub_idx"]] = wt["words"]

    # Build ASS file content
    ass_content = f"""[Script Info]
Title: Generated Subtitles
ScriptType: v4.00+
WrapStyle: 0
PlayResX: {target_w}
PlayResY: {target_h}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{style_def}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    # Convert entries to ASS format
    def sec_to_ass_time(seconds):
        """Convert seconds to ASS timestamp format (H:MM:SS.CC)"""
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        cs = int((seconds - int(seconds)) * 100)  # centiseconds
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    def is_accent_word(word):
        """Determine if a word should be highlighted with accent color.
        Highlights: long words (5+ chars), numbers, words with ! or ?, capitalized words."""
        clean = re.sub(r"[^\w]", "", word)
        if not clean:
            return False
        if len(clean) >= 5:
            return True
        if any(c.isdigit() for c in clean):
            return True
        if word.endswith("!") or word.endswith("?"):
            return True
        # If original has uppercase (before our uppercase transform) - it was emphasized
        if clean[0].isupper() and len(clean) > 1:
            return True
        return False

    entry_idx = 0
    for ei, (start, end, text) in enumerate(entries):
        entry_idx += 1
        start_time = sec_to_ass_time(start)
        # Hold text until next entry starts (no gap between phrases)
        next_start = entries[ei + 1][0] if ei + 1 < len(entries) else end
        hold_end = max(end, next_start)
        hold_end_time = sec_to_ass_time(hold_end)

        # Karaoke mode: highlight ONLY the current word, others stay white (D-06)
        if accent and entry_idx in wt_lookup:
            words_data = wt_lookup[entry_idx]
            # Clean words for display
            display_words = []
            for w in words_data:
                wt_text = w["word"].upper() if use_uppercase else w["word"]
                for ch in ".,;:!?":
                    wt_text = wt_text.replace(ch, "")
                display_words.append({"text": wt_text, "start": w["start"], "end": w["end"]})

            # Generate continuous dialogue: text always visible, highlight moves word-by-word
            _karaoke_accent = accent_ass_color or "&H0000D7FF"
            all_white = " ".join(f"{{\\c{primary_color}&}}{dw['text']}" for dw in display_words)

            # Fill timeline: entry_start → first_word → ... → last_word → next_entry_start
            prev_end = start  # SRT entry start time

            for wi, dw in enumerate(display_words):
                # Gap before this word: show all white
                if dw["start"] > prev_end + 0.01:
                    ass_content += f"Dialogue: 0,{sec_to_ass_time(prev_end)},{sec_to_ass_time(dw['start'])},Default,,0,0,0,,{all_white}\n"

                # This word highlighted
                parts = []
                for wj, dw2 in enumerate(display_words):
                    if wj == wi:
                        parts.append(f"{{\\c{_karaoke_accent}&}}{dw2['text']}")
                    else:
                        parts.append(f"{{\\c{primary_color}&}}{dw2['text']}")
                ass_content += f"Dialogue: 0,{sec_to_ass_time(dw['start'])},{sec_to_ass_time(dw['end'])},Default,,0,0,0,,{' '.join(parts)}\n"
                prev_end = dw["end"]

            # Hold after last word until NEXT entry starts: all white (no disappearing)
            if hold_end > prev_end + 0.01:
                ass_content += f"Dialogue: 0,{sec_to_ass_time(prev_end)},{hold_end_time},Default,,0,0,0,,{all_white}\n"

        elif use_pop_words and accent_ass_color:
            # Legacy heuristic accent for non-karaoke pop words (no Whisper timestamps)
            logger.info("Pop-words mode: accent color %s", accent_ass_color)
            # Clean and split text into words
            text = text.replace("\\N", " ").replace("\n", " ")
            for ch in ".,;:!?":
                text = text.replace(ch, "")
            words = text.split()
            if not words:
                continue

            duration = end - start
            word_dur = duration / len(words)

            for w_idx, word in enumerate(words):
                w_start = start + w_idx * word_dur
                w_end = w_start + word_dur

                w_start_time = sec_to_ass_time(w_start)
                w_end_time = sec_to_ass_time(w_end)

                display_word = word.upper() if use_uppercase else word

                # Apply accent color via ASS override tag for key words
                if is_accent_word(word):
                    # {\c&HBBGGRR&} changes primary color for this word
                    display_word = f"{{\\c{accent_ass_color}&}}{display_word}{{\\r}}"

                ass_content += (
                    f"Dialogue: 0,{w_start_time},{w_end_time},Default,,0,0,0,,{display_word}\n"
                )

        else:
            # Standard mode: one entry per subtitle line
            # Remove punctuation (periods, commas, semicolons)
            for ch in ".,;:!?":
                text = text.replace(ch, "")
            # Escape special characters in text
            text = text.replace("\n", "\\N")  # ASS uses \N for line breaks
            if use_uppercase:
                text = text.upper()
            ass_content += f"Dialogue: 0,{start_time},{hold_end_time},Default,,0,0,0,,{text}\n"

    # Write ASS file
    try:
        with open(output_ass_path, "w", encoding="utf-8") as f:
            f.write(ass_content)
        logger.info(
            "ASS file written: %s (pop_words=%s, uppercase=%s)",
            output_ass_path,
            use_pop_words,
            use_uppercase,
        )
        return True
    except Exception as e:
        logger.warning("Error writing ASS file %s: %s", output_ass_path, e)
        return False


def _resolve_tool(tool: str = "ffmpeg") -> str:
    """Find ffmpeg or ffprobe binary via multi-tier resolution.

    Search order:
    1. System PATH (shutil.which)
    2. macOS: bundled ffmpeg dir in .app (Contents/Frameworks/ffmpeg/)
    3. GoldWorkStudio data dir (auto_repair downloads here)
    4. imageio_ffmpeg bundled binary (check ffprobe next to it)
    5. macOS: Homebrew common paths
    6. Hardcoded common Windows paths (legacy fallback)
    7. For ffprobe: try constructing path from resolved ffmpeg location
    """
    ext = ".exe" if sys.platform == "win32" else ""

    # 1. System PATH
    path = shutil.which(tool)
    if path:
        return path

    # 2. macOS: bundled ffmpeg in .app
    if sys.platform == "darwin" and (
        getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None)
    ):
        exe_dir = os.path.dirname(sys.executable)
        bundled = os.path.join(os.path.dirname(exe_dir), "Frameworks", "ffmpeg", tool)
        if os.path.isfile(bundled):
            return bundled

    # 3. GoldWorkStudio data dir
    if sys.platform == "win32":
        data_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "GoldWorkStudio", "ffmpeg")
        candidate = os.path.join(data_dir, tool + ext)
    elif sys.platform == "darwin":
        data_dir = os.path.join(
            os.path.expanduser("~"), "Library", "Application Support", "GoldWorkStudio", "ffmpeg"
        )
        candidate = os.path.join(data_dir, tool)
    else:
        candidate = ""
    if candidate and os.path.isfile(candidate):
        return candidate

    # 4. imageio_ffmpeg bundled binary
    try:
        import imageio_ffmpeg

        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        if ffmpeg_exe and os.path.isfile(ffmpeg_exe):
            if tool == "ffmpeg":
                return ffmpeg_exe
            # For ffprobe: check same directory as imageio_ffmpeg's ffmpeg
            ffmpeg_dir = os.path.dirname(ffmpeg_exe)
            probe_candidate = os.path.join(ffmpeg_dir, "ffprobe" + ext)
            if os.path.isfile(probe_candidate):
                return probe_candidate
    except Exception as e:
        logger.debug("imageio_ffmpeg lookup failed: %s", e)

    # 5. macOS: common Homebrew paths
    if sys.platform == "darwin":
        for brew_path in [
            f"/opt/homebrew/bin/{tool}",
            f"/usr/local/bin/{tool}",
        ]:
            if os.path.isfile(brew_path):
                return brew_path

    # 6. Hardcoded Windows paths (legacy)
    if sys.platform == "win32":
        for p in [
            rf"C:\ffmpeg\bin\{tool}.exe",
            rf"C:\Program Files\ffmpeg\bin\{tool}.exe",
            rf"C:\Program Files (x86)\ffmpeg\bin\{tool}.exe",
            os.path.expanduser(rf"~\ffmpeg\bin\{tool}.exe"),
        ]:
            if os.path.exists(p):
                return p

    # 7. For ffprobe: try constructing path from resolved ffmpeg location
    if tool == "ffprobe":
        ffmpeg_path = _resolve_tool("ffmpeg")
        if ffmpeg_path and ffmpeg_path != "ffmpeg":
            ffmpeg_dir = os.path.dirname(ffmpeg_path)
            probe_candidate = os.path.join(ffmpeg_dir, "ffprobe" + ext)
            if os.path.isfile(probe_candidate):
                return probe_candidate

    return tool  # fallback — let subprocess try PATH


def check_ffmpeg():
    """Check if FFmpeg is available."""
    return _resolve_tool("ffmpeg") != "ffmpeg"


def _find_ffmpeg_exe():
    """Find FFmpeg executable path."""
    return _resolve_tool("ffmpeg")


def _test_encoder(ffmpeg_exe, encoder):
    """Test if an encoder actually works by encoding a tiny synthetic clip."""
    try:
        cmd = [
            ffmpeg_exe,
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=64x64:d=0.1:r=1",
            "-c:v",
            encoder,
            "-f",
            "null",
            "-",
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=10,
        )
        return res.returncode == 0
    except Exception:
        return False


def detect_gpu_encoder():
    """Detect available GPU encoder for FFmpeg.
    Tests each candidate with a real encode to verify it works."""
    ffmpeg_exe = _find_ffmpeg_exe()

    try:
        result = subprocess.run(
            [ffmpeg_exe, "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=5,
        )
        encoders = result.stdout + result.stderr

        # Priority: NVENC (NVIDIA) > VideoToolbox (Mac) > AMF (AMD) > QSV (Intel)
        candidates = []
        if "h264_nvenc" in encoders:
            candidates.append("h264_nvenc")
        if "h264_videotoolbox" in encoders:
            candidates.append("h264_videotoolbox")
        if "h264_amf" in encoders:
            candidates.append("h264_amf")
        if "h264_qsv" in encoders:
            candidates.append("h264_qsv")

        for enc in candidates:
            if _test_encoder(ffmpeg_exe, enc):
                logger.info("GPU encoder verified: %s", enc)
                return enc
            else:
                logger.warning("GPU encoder %s listed but FAILED test encode — skipping", enc)

    except Exception as e:
        logger.warning("GPU encoder detection failed: %s", e)

    return None  # Fallback to libx264


def get_system_font():
    """Get system font path for subtitles (cross-platform)."""
    import platform

    system = platform.system()

    if system == "Windows":
        candidates = [
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]
    elif system == "Darwin":  # Mac
        candidates = [
            "/System/Library/Fonts/Helvetica.ttc",
            "/System/Library/Fonts/SFNSText.ttf",
            "/Library/Fonts/Arial.ttf",
        ]
    else:  # Linux
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        ]

    for font in candidates:
        if os.path.exists(font):
            return font
    return None


# ═══════════════════════════════════════════════════
#  FFMPEG / FFPROBE PATH HELPERS (module-level)
# ═══════════════════════════════════════════════════


def get_ffmpeg_path() -> str:
    """Return path to FFmpeg executable (module-level convenience)."""
    return _find_ffmpeg_exe()


def get_ffprobe_path() -> str:
    """Return path to FFprobe executable."""
    return _resolve_tool("ffprobe")


def _get_duration_via_ffmpeg(filepath: str) -> float | None:
    """Get media duration using ffmpeg -i (fallback when ffprobe is missing).

    ffmpeg prints duration to stderr when given -i without an output file.
    Returns duration in seconds, or None on failure.
    """
    ffmpeg_exe = _find_ffmpeg_exe()
    try:
        result = subprocess.run(
            [ffmpeg_exe, "-i", filepath],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=15,
        )
        # ffmpeg -i prints info to stderr; look for "Duration: HH:MM:SS.ss"
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+)\.(\d+)", result.stderr)
        if match:
            hours = int(match.group(1))
            minutes = int(match.group(2))
            seconds = int(match.group(3))
            centiseconds = int(match.group(4))
            return hours * 3600 + minutes * 60 + seconds + centiseconds / 100.0
    except Exception as e:
        logger.debug("ffmpeg duration probe failed for %s: %s", filepath, e)
    return None


# ═══════════════════════════════════════════════════
#  MUSIC QUEUE — prepare / concat / crossfade
# ═══════════════════════════════════════════════════


def _get_audio_duration(filepath: str) -> float:
    """Get audio file duration in seconds via ffprobe, with ffmpeg -i fallback."""
    cmd = [
        get_ffprobe_path(),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        filepath,
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=10
        )
        if result.returncode == 0:
            val = float(result.stdout.strip())
            if val > 0:
                return val
    except Exception as e:
        logger.debug("ffprobe audio duration failed for %s: %s", filepath, e)

    # Fallback: ffmpeg -i
    dur = _get_duration_via_ffmpeg(filepath)
    if dur is not None and dur > 0:
        return dur
    return 0.0


def prepare_music_track(
    music_tracks: list,
    total_duration: float,
    output_dir: str,
    crossfade_sec: float = 1.5,
    fade_in_sec: float = 1.5,
    fade_out_sec: float = 1.5,
) -> str | None:
    """
    Concatenate music tracks with crossfade, loop if needed, trim to total_duration.
    Returns path to temp mixed audio file, or None on failure.
    """
    if not music_tracks or total_duration <= 0:
        return None

    # Get durations
    track_durations = []
    valid_tracks = []
    for t in music_tracks:
        if not os.path.exists(t):
            logger.warning("Music track not found, skipping: %s", t)
            continue
        dur = _get_audio_duration(t)
        if dur <= 0:
            logger.warning("Cannot read duration for music track, skipping: %s", t)
            continue
        track_durations.append(dur)
        valid_tracks.append(t)

    if not valid_tracks:
        return None

    # Single track — use stream_loop with fade in/out only
    if len(valid_tracks) == 1:
        output_path = os.path.join(output_dir, "music_prepared.mp3")
        fade_out_start = max(0, total_duration - fade_out_sec)
        cmd = [
            get_ffmpeg_path(),
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            valid_tracks[0],
            "-af",
            (
                f"aresample=44100,"
                f"atrim=0:{total_duration:.3f},"
                f"afade=t=in:d={fade_in_sec:.3f},"
                f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_sec:.3f}"
            ),
            "-t",
            str(total_duration),
            output_path,
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=120, check=True)
            logger.info("Single music track prepared: %s", output_path)
            return output_path
        except Exception as e:
            logger.warning("Error preparing single music track: %s", e)
            return None

    # Multiple tracks — build chain with crossfade
    min_dur = min(track_durations)
    effective_cf = min(crossfade_sec, min_dur / 3, 1.5)
    if effective_cf < 0.1:
        effective_cf = 0

    # Build full playlist (loop until we cover total_duration)
    MAX_PLAYLIST_ITEMS = 200
    playlist = []
    accumulated = 0
    while accumulated < total_duration + effective_cf:
        for i, t in enumerate(valid_tracks):
            playlist.append(t)
            if len(playlist) == 1:
                accumulated += track_durations[i]
            else:
                accumulated += track_durations[i] - effective_cf
            if accumulated >= total_duration + effective_cf:
                break
            if len(playlist) >= MAX_PLAYLIST_ITEMS:
                break
        if len(playlist) >= MAX_PLAYLIST_ITEMS:
            break

    # Build FFmpeg command — block-based for large playlists
    output_path = os.path.join(output_dir, "music_prepared.mp3")

    if len(playlist) <= 8:
        result = _concat_with_crossfade(
            playlist, effective_cf, total_duration, fade_in_sec, fade_out_sec, output_path
        )
    else:
        block_size = 5
        block_files = []
        for b_start in range(0, len(playlist), block_size):
            block = playlist[b_start : b_start + block_size]
            block_out = os.path.join(output_dir, f"music_block_{b_start}.mp3")
            _concat_with_crossfade(block, effective_cf, 0, 0, 0, block_out)
            if os.path.exists(block_out):
                block_files.append(block_out)
        if not block_files:
            return None
        result = _concat_with_crossfade(
            block_files, effective_cf, total_duration, fade_in_sec, fade_out_sec, output_path
        )
        for bf in block_files:
            try:
                os.remove(bf)
            except OSError:
                pass

    return result


def _concat_with_crossfade(
    tracks: list,
    crossfade_sec: float,
    total_duration: float,
    fade_in_sec: float,
    fade_out_sec: float,
    output_path: str,
) -> str | None:
    """
    Concatenate tracks with acrossfade, optionally trim and apply fade in/out.
    Returns output_path on success, None on failure.
    """
    if len(tracks) == 1:
        cmd = [get_ffmpeg_path(), "-y", "-i", tracks[0]]
        if total_duration > 0:
            cmd.extend(["-t", str(total_duration)])
        cmd.extend(["-af", "aresample=44100", output_path])
        try:
            subprocess.run(cmd, capture_output=True, timeout=120, check=True)
            return output_path
        except Exception as e:
            logger.warning("Single track concat failed for %s: %s", output_path, e)
            return None

    # If crossfade is disabled, go straight to simple concat
    if crossfade_sec <= 0:
        return _simple_concat_fallback(
            tracks, total_duration, fade_in_sec, fade_out_sec, output_path
        )

    cmd = [get_ffmpeg_path(), "-y"]
    for t in tracks:
        cmd.extend(["-i", t])

    filters = []
    for i in range(len(tracks)):
        filters.append(f"[{i}:a]aresample=44100[a{i}]")

    prev = "a0"
    for i in range(1, len(tracks)):
        out_label = f"cf{i}"
        filters.append(f"[{prev}][a{i}]acrossfade=d={crossfade_sec}:c1=tri:c2=tri[{out_label}]")
        prev = out_label

    final_filters = []
    if total_duration > 0:
        final_filters.append(f"atrim=0:{total_duration:.3f}")
    if fade_in_sec > 0 and total_duration > 0:
        final_filters.append(f"afade=t=in:d={fade_in_sec:.3f}")
    if fade_out_sec > 0 and total_duration > 0:
        fade_out_start = max(0, total_duration - fade_out_sec)
        final_filters.append(f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_sec:.3f}")

    if final_filters:
        filters.append(f"[{prev}]{','.join(final_filters)}[out]")
        map_label = "[out]"
    else:
        map_label = f"[{prev}]"

    cmd.extend(["-filter_complex", ";".join(filters)])
    cmd.extend(["-map", map_label, output_path])

    try:
        subprocess.run(cmd, capture_output=True, timeout=300, check=True)
        logger.info("Concatenated %d tracks -> %s", len(tracks), output_path)
        return output_path
    except subprocess.CalledProcessError as e:
        logger.warning("acrossfade failed, trying simple concat fallback: %s", e)
        return _simple_concat_fallback(
            tracks, total_duration, fade_in_sec, fade_out_sec, output_path
        )
    except Exception as e:
        logger.warning("Music concat error: %s", e)
        return None


def _simple_concat_fallback(
    tracks: list,
    total_duration: float,
    fade_in_sec: float,
    fade_out_sec: float,
    output_path: str,
) -> str | None:
    """Fallback: concat demuxer without crossfade."""
    concat_file = output_path + ".concat.txt"
    try:
        with open(concat_file, "w", encoding="utf-8") as f:
            for t in tracks:
                safe_path = t.replace("'", "'\\''")
                f.write(f"file '{safe_path}'\n")

        af_parts = ["aresample=44100"]
        if total_duration > 0:
            af_parts.append(f"atrim=0:{total_duration}")
        if fade_in_sec > 0 and total_duration > 0:
            af_parts.append(f"afade=t=in:d={fade_in_sec}")
        if fade_out_sec > 0 and total_duration > 0:
            fade_out_start = max(0, total_duration - fade_out_sec)
            af_parts.append(f"afade=t=out:st={fade_out_start}:d={fade_out_sec}")

        cmd = [
            get_ffmpeg_path(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            concat_file,
            "-af",
            ",".join(af_parts),
        ]
        if total_duration > 0:
            cmd.extend(["-t", str(total_duration)])
        cmd.append(output_path)

        subprocess.run(cmd, capture_output=True, timeout=300, check=True)
        logger.info("Fallback concat: %d tracks -> %s", len(tracks), output_path)
        return output_path
    except Exception as e:
        logger.warning("Fallback concat failed: %s", e)
        return None
    finally:
        try:
            os.remove(concat_file)
        except OSError:
            pass


# ═══════════════════════════════════════════════════
#  VIDEO QUALITY PRESETS
# ═══════════════════════════════════════════════════

QUALITY_PRESETS = {
    "fast": {
        "label": "Быстрый (превью)",
        "crf": 28,
        "preset_cpu": "ultrafast",
        "preset_nvenc": "p1",
        "bitrate": "2M",
        "maxrate": "3M",
        "fps": 30,
        "resolution": (1920, 1080),
        "audio_bitrate": "128k",
    },
    "standard": {
        "label": "Стандарт",
        "crf": 23,
        "preset_cpu": "medium",
        "preset_nvenc": "p4",
        "bitrate": "5M",
        "maxrate": "8M",
        "fps": 30,
        "resolution": (1920, 1080),
        "audio_bitrate": "192k",
    },
    "high": {
        "label": "Высокое (YouTube)",
        "crf": 18,
        "preset_cpu": "slow",
        "preset_nvenc": "p5",
        "bitrate": "10M",
        "maxrate": "15M",
        "fps": 60,
        "resolution": (1920, 1080),
        "audio_bitrate": "256k",
    },
    "ultra": {
        "label": "Ультра (максимум)",
        "crf": 15,
        "preset_cpu": "slower",
        "preset_nvenc": "p7",
        "bitrate": "20M",
        "maxrate": "30M",
        "fps": 60,
        "resolution": (1920, 1080),
        "audio_bitrate": "320k",
    },
}


class VideoAssembler:
    def __init__(self, output_dir):
        self.output_dir = output_dir
        self.has_ffmpeg = check_ffmpeg()

        # Determine FFmpeg / FFprobe paths
        self.ffmpeg_exe = _find_ffmpeg_exe()
        self.ffprobe_exe = get_ffprobe_path()
        logger.info("FFmpeg path: %s", self.ffmpeg_exe)
        logger.info("FFprobe path: %s", self.ffprobe_exe)

        self.gpu_encoder = detect_gpu_encoder()
        self._user_codec = None
        if self.gpu_encoder:
            logger.info("GPU encoder detected: %s", self.gpu_encoder)

    def set_codec(self, codec):
        """Set user-preferred codec. 'auto' = use detected GPU encoder."""
        if codec and codec != "auto":
            self._user_codec = codec
        else:
            self._user_codec = None

    @property
    def active_encoder(self):
        """Return the active encoder: user-selected or auto-detected."""
        return self._user_codec or self.gpu_encoder or "libx264"

    def _get_quality(self, quality_key=None):
        """Get quality preset dict by key."""
        return QUALITY_PRESETS.get(quality_key, QUALITY_PRESETS["standard"])

    def _enc_args(self, quality_key=None):
        """
        Return encoder args list: ['-c:v', encoder, '-preset', preset, '-crf', crf, ...]
        Uses GPU encoder if available, otherwise CPU.
        """
        q = self._get_quality(quality_key)
        enc = self.active_encoder
        args = ["-c:v", enc]

        if enc == "h264_nvenc":
            args += [
                "-preset",
                q["preset_nvenc"],
                "-cq",
                str(q["crf"]),
                "-b:v",
                q["bitrate"],
                "-maxrate",
                q["maxrate"],
                "-bufsize",
                str(int(q["maxrate"].replace("M", "")) * 2) + "M",
            ]
        elif enc == "libx264":
            args += ["-preset", q["preset_cpu"], "-crf", str(q["crf"])]
        elif enc == "h264_amf":
            args += [
                "-quality",
                "balanced",
                "-rc",
                "cqp",
                "-qp_i",
                str(q["crf"]),
                "-qp_p",
                str(q["crf"] + 2),
                "-b:v",
                q["bitrate"],
            ]
        elif enc == "h264_qsv":
            args += ["-preset", "medium", "-global_quality", str(q["crf"]), "-b:v", q["bitrate"]]
        else:
            args += ["-preset", "medium"]

        return args

    def _probe_has_audio(self, file_path):
        """Check if video file has an audio stream."""
        try:
            cmd = [self.ffmpeg_exe, "-i", file_path]
            # FFmpeg prints info to stderr
            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            # Look for "Stream #0:1... Audio:" or similar. Usually Stream #x:y ... Audio:
            if "Audio:" in res.stderr:
                return True
        except Exception as e:
            logger.debug("Audio probe failed for %s: %s", file_path, e)
        return False

    def create_video(
        self,
        image_paths,
        audio_path,
        output_filename="final_video.mp4",
        text_for_subtitles=None,
        srt_path=None,
        bg_music_path=None,
        bg_music_vol=0.1,
        bg_music_tracks=None,
        image_durations=None,
        aspect_ratio="16:9",
        ken_burns=True,
        fade_transitions=True,
        cinematic_lut=False,
        normalize_audio=False,
    ):
        """
        Create video from images with optional effects:
        - Ken Burns zoom (FFmpeg zoompan)
        - Fade transitions between clips
        - Cinematic LUT color grading
        - Audio normalization
        """

        logger.info("Starting assembly...")
        logger.info("Images: %d, Audio: %s", len(image_paths), audio_path)
        logger.info(
            "Effects: Ken Burns=%s, Fade=%s, LUT=%s, Normalize=%s",
            ken_burns,
            fade_transitions,
            cinematic_lut,
            normalize_audio,
        )
        logger.info("FFmpeg available: %s, GPU: %s", self.has_ffmpeg, self.gpu_encoder)

        # Determine dimensions
        if "9:16" in aspect_ratio:
            target_w, target_h = 1080, 1920
        else:
            target_w, target_h = 1920, 1080

        # Try FFmpeg-based assembly first (better quality)
        if self.has_ffmpeg and ken_burns:
            try:
                logger.info("Using FFmpeg for smooth Ken Burns zoom...")
                return self._assemble_with_ffmpeg(
                    image_paths,
                    audio_path,
                    output_filename,
                    image_durations,
                    target_w,
                    target_h,
                    srt_path,
                    bg_music_path,
                    bg_music_vol,
                    ken_burns,
                    fade_transitions,
                    cinematic_lut,
                    normalize_audio,
                    bg_music_tracks=bg_music_tracks,
                )
            except Exception as e:
                logger.warning("FFmpeg assembly failed: %s", e)
                logger.warning(
                    "Falling back to MoviePy (Low Quality/Jerky). Please install/update FFmpeg for better results."
                )
        else:
            logger.warning("FFmpeg not available or Ken Burns disabled, using MoviePy")

        # Fallback to MoviePy
        return self._assemble_with_moviepy(
            image_paths,
            audio_path,
            output_filename,
            image_durations,
            target_w,
            target_h,
            text_for_subtitles,
            srt_path,
            bg_music_path,
            bg_music_vol,
            bg_music_tracks=bg_music_tracks,
        )

    def assemble_video_scenes(
        self,
        scenes,
        output_filename="veo_video.mp4",
        bg_music_path=None,
        bg_music_vol=0.1,
        bg_music_tracks=None,
        srt_path=None,
        cinematic_lut=False,
        dual_audio_tracks=False,
        quality_key=None,
        subtitle_settings=None,
        progress_callback=None,
        aspect_ratio="16:9",
        log_callback=None,
        word_timestamps=None,
        accent=False,
    ):
        """
        Assemble video from a list of scenes.
        Each scene is a dict: {'video': path, 'audio': path}

        Args:
            dual_audio_tracks: If True, output video with 2 separate audio streams:
                               Track 1 = original video sounds, Track 2 = TTS voiceover.
                               If False (default), mix video audio (15%) + TTS into one track.

        Logic:
        1. Match video length to audio length (Loop if video < audio).
        2. Mix Scene Audio (Veo) with TTS Audio (or keep separate if dual_audio_tracks).
        3. Concatenate scenes.
        4. Add Background Music.
        5. Add Subtitles (Burn-in).
        """
        q = self._get_quality(quality_key)
        enc_args = self._enc_args(quality_key)
        target_fps = str(q["fps"])
        target_audio_br = q["audio_bitrate"]
        # Determine target resolution from aspect ratio
        if "9:16" in aspect_ratio:
            target_w, target_h = 1080, 1920
        else:
            target_w, target_h = 1920, 1080
        logger.info(
            "Assembling %d Veo scenes... (dual_audio=%s, quality=%s, res=%dx%d)",
            len(scenes),
            dual_audio_tracks,
            quality_key or "standard",
            target_w,
            target_h,
        )

        def _log(msg, level="info"):
            if log_callback:
                log_callback(f"   {msg}", level if level != "info" else None)
            if level == "warning":
                logger.warning(msg)
            else:
                logger.info(msg)

        _log(f"Encoder: {self.active_encoder}, ffmpeg: {self.ffmpeg_exe}")

        out_path = os.path.join(self.output_dir, output_filename)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)

        temp_dir = os.path.join(os.path.dirname(out_path), "temp_veo")
        os.makedirs(temp_dir, exist_ok=True)

        processed_clips = []

        # Helper to get duration — uses self.ffprobe_exe with ffmpeg -i fallback
        ffprobe_exe = self.ffprobe_exe

        def get_duration(path):
            if not path or not os.path.exists(path):
                return 0.0
            cmd = [
                ffprobe_exe,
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
                    cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
                )
                if res.returncode == 0:
                    val = float(res.stdout.strip())
                    if val > 0:
                        return val
            except Exception as e:
                logger.debug("ffprobe duration failed for %s: %s", path, e)
            # Fallback: ffmpeg -i
            dur = _get_duration_via_ffmpeg(path)
            if dur is not None and dur > 0:
                return dur
            logger.warning("get_duration failed for %s", path)
            return 0.0

        total_scenes = len(scenes)
        _scenes_with_audio = 0
        _scenes_without_audio = 0

        # === DEBUG: Scene inputs manifest ===
        # Пишет детальный отчёт кто из сцен получил какой видео/аудио файл.
        # Используется для диагностики багов типа "одна TTS-дорожка для нескольких сцен".
        import hashlib as _hashlib

        _debug_manifest_path = os.path.join(os.path.dirname(out_path), "_debug_scene_inputs.txt")
        _debug_manifest_lines = [
            "# GoldWork Assembly Debug Manifest",
            f"# Total scenes: {total_scenes}",
            f"# Output: {out_path}",
            "# Format: scene_idx | video | video_md5 | video_dur | audio | audio_md5 | audio_dur",
            "",
        ]

        def _md5_file(path, max_bytes=10_000_000):
            if not path or not os.path.exists(path):
                return "MISSING"
            try:
                h = _hashlib.md5()
                with open(path, "rb") as fh:
                    h.update(fh.read(max_bytes))
                return h.hexdigest()[:16]
            except Exception:
                return "ERROR"

        for i, scene in enumerate(scenes):
            video_path = scene.get("video")
            audio_path = scene.get("audio")  # TTS
            image_path = scene.get("image")  # Image-only scene (VEO failed)
            # --- DEBUG: record inputs for this scene ---
            _dbg_vid = video_path or image_path or "NONE"
            _dbg_vid_md5 = _md5_file(_dbg_vid)
            _dbg_vid_dur = get_duration(video_path) if video_path else 0.0
            _dbg_aud_md5 = _md5_file(audio_path) if audio_path else "NONE"
            _dbg_aud_dur = get_duration(audio_path) if audio_path else 0.0
            _dbg_vid_name = os.path.basename(_dbg_vid) if _dbg_vid != "NONE" else "NONE"
            _dbg_aud_name = os.path.basename(audio_path) if audio_path else "NONE"
            _debug_manifest_lines.append(
                f"scene_{i + 1:03d} | {_dbg_vid_name} | {_dbg_vid_md5} | {_dbg_vid_dur:.3f}s"
                f" | {_dbg_aud_name} | {_dbg_aud_md5} | {_dbg_aud_dur:.3f}s"
            )
            logger.info(
                "[DEBUG-MANIFEST] scene %d: vid=%s (md5=%s, %.2fs) aud=%s (md5=%s, %.2fs)",
                i + 1,
                _dbg_vid_name,
                _dbg_vid_md5,
                _dbg_vid_dur,
                _dbg_aud_name,
                _dbg_aud_md5,
                _dbg_aud_dur,
            )
            # Валидация: битое аудио (<1KB) = нет аудио
            if audio_path and (
                not os.path.exists(audio_path) or os.path.getsize(audio_path) < 1024
            ):
                _size = os.path.getsize(audio_path) if os.path.exists(audio_path) else 0
                _log(
                    f"Scene {i + 1}: Audio dropped (size={_size}B, exists={os.path.exists(audio_path)}): "
                    f"{os.path.basename(audio_path)}",
                    "warning",
                )
                audio_path = None

            # === Image-only scene (no VEO video) ===
            # Render inline with SINGLE ffmpeg pass to avoid A/V PTS drift
            # that happens with temp_imgclip + normalize + trim (3 passes).
            if not video_path and image_path:
                if progress_callback:
                    pct = int((i / total_scenes) * 60)
                    progress_callback(pct, f"Сцена {i + 1}/{total_scenes} (слайд)...")
                clip_out = os.path.join(temp_dir, f"scene_{i:03d}.mp4")
                ok = self._render_image_scene_inline(
                    image_path=image_path,
                    audio_path=audio_path,
                    clip_out=clip_out,
                    target_w=target_w,
                    target_h=target_h,
                    target_fps=target_fps,
                    target_audio_br=target_audio_br,
                    enc_args=enc_args,
                    ken_burns=scene.get("ken_burns", True),
                    fade=scene.get("fade", False),
                )
                if ok:
                    clip_dur = get_duration(clip_out)
                    if clip_dur >= 0.5:
                        processed_clips.append(os.path.abspath(clip_out))
                        if audio_path:
                            _scenes_with_audio += 1
                        else:
                            _scenes_without_audio += 1
                        logger.info("Scene %d: OK (image inline, dur=%.2fs)", i + 1, clip_dur)
                    else:
                        _log(
                            f"Scene {i + 1}: inline image clip too short "
                            f"({clip_dur:.2f}s), skipping",
                            "warning",
                        )
                else:
                    _log(
                        f"Scene {i + 1}: failed to render image scene inline",
                        "warning",
                    )
                continue

            if not video_path:
                continue

            if progress_callback:
                pct = int((i / total_scenes) * 60)
                progress_callback(pct, f"Сцена {i + 1}/{total_scenes}...")

            # If no TTS, use video duration. If TTS, match video to TTS.
            tts_dur = get_duration(audio_path) if audio_path else 0
            # Если ffprobe/ffmpeg не смогли прочитать длительность аудио
            if audio_path and tts_dur == 0:
                _aud_size = os.path.getsize(audio_path) if os.path.exists(audio_path) else 0
                if _aud_size >= 10240:
                    # Файл >10KB — скорее всего валидный, ffprobe просто не справился.
                    # Пробуем использовать с оценочной длительностью (~128kbps MP3)
                    tts_dur = max(1.0, _aud_size / 16000)  # ~128kbps/8
                    _log(
                        f"Scene {i + 1}: ffprobe failed but audio looks valid "
                        f"({_aud_size // 1024}KB), estimated duration={tts_dur:.1f}s",
                        "warning",
                    )
                else:
                    _log(
                        f"Scene {i + 1}: Audio unreadable (duration=0, size={_aud_size}B), "
                        f"ignoring: {os.path.basename(audio_path)}",
                        "warning",
                    )
                    audio_path = None

            if audio_path:
                _scenes_with_audio += 1
            else:
                _scenes_without_audio += 1
            vid_dur = get_duration(video_path)

            if tts_dur == 0 and vid_dur == 0:
                _log(f"Scene {i + 1}: skipped (zero duration for both video and audio)", "warning")
                continue

            if tts_dur == 0:
                tts_dur = vid_dur

            target_dur = tts_dur

            logger.debug("Scene %d: Vid=%.2fs, TTS=%.2fs", i + 1, vid_dur, target_dur)

            if target_dur <= 0.1:
                logger.info("Skipping Scene %d: Duration too short", i + 1)
                continue

            clip_out = os.path.join(temp_dir, f"scene_{i:03d}.mp4")

            # === ШАГ 0: Нормализация Grok-видео ===
            # Приводим к target_w x target_h, h264, yuv420p, 30fps
            # СОХРАНЯЕМ оригинальный звук видео (для фоновой атмосферы)
            normalized_video = os.path.join(temp_dir, f"norm_{i:03d}.mp4")
            normalize_cmd = [
                self.ffmpeg_exe,
                "-y",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "warning",
                "-i",
                video_path,
                "-vf",
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black",
                *enc_args,
                "-pix_fmt",
                "yuv420p",
                "-r",
                target_fps,
                "-c:a",
                "aac",
                "-ar",
                "44100",  # Нормализация sample rate (VEO может быть 48kHz)
                "-b:a",
                "128k",  # Сохраняем аудио видео
                normalized_video,
            ]

            norm_res = subprocess.run(
                normalize_cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if norm_res.returncode == 0 and os.path.exists(normalized_video):
                norm_dur = get_duration(normalized_video)
                norm_size = os.path.getsize(normalized_video) // 1024
                logger.info(
                    "Scene %d: Video normalized (dur=%.2fs, %dKB)", i + 1, norm_dur, norm_size
                )
                work_video = normalized_video
                vid_dur = norm_dur  # Обновляем длительность после нормализации
            else:
                _err = norm_res.stderr[:200] if norm_res.stderr else "unknown error"
                logger.warning("Scene %d: GPU normalization failed: %s", i + 1, _err)
                # CPU fallback for normalization
                _cpu_norm_cmd = [
                    self.ffmpeg_exe,
                    "-y",
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "warning",
                    "-i",
                    video_path,
                    "-vf",
                    f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    str(q["crf"]),
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    target_fps,
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-b:a",
                    "128k",
                    normalized_video,
                ]
                norm_res2 = subprocess.run(
                    _cpu_norm_cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
                )
                if norm_res2.returncode == 0 and os.path.exists(normalized_video):
                    norm_dur = get_duration(normalized_video)
                    norm_size = os.path.getsize(normalized_video) // 1024
                    logger.info(
                        "Scene %d: Video normalized with CPU (dur=%.2fs, %dKB)",
                        i + 1,
                        norm_dur,
                        norm_size,
                    )
                    work_video = normalized_video
                    vid_dur = norm_dur
                else:
                    _err2 = norm_res2.stderr[:300] if norm_res2.stderr else "unknown error"
                    _log(
                        f"Scene {i + 1}: normalization failed (GPU+CPU): {_err2}",
                        "warning",
                    )
                    work_video = video_path

            # Проверяем есть ли аудио-дорожка в видео (для микширования)
            has_vid_audio = False
            try:
                probe_cmd = [
                    ffprobe_exe,
                    "-v",
                    "error",
                    "-select_streams",
                    "a",
                    "-show_entries",
                    "stream=codec_type",
                    "-of",
                    "csv=p=0",
                    work_video,
                ]
                probe_res = subprocess.run(
                    probe_cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
                )
                has_vid_audio = "audio" in probe_res.stdout.lower()
            except Exception as e:
                logger.debug("Audio probe for scene %d failed: %s", i + 1, e)

            if has_vid_audio:
                logger.debug("Scene %d: Video has audio track (will mix at 15%%)", i + 1)
            else:
                logger.debug("Scene %d: No audio in video (TTS only)", i + 1)

            # === ШАГ 1: Создаём клип с ЗАМЕДЛЕНИЕМ (не зацикливанием!) ===
            # Если TTS длиннее видео — замедляем видео до нужной длины
            # Если TTS короче видео — просто обрезаем

            if audio_path:
                # Рассчитываем коэффициент замедления
                if vid_dur > 0 and target_dur > vid_dur:
                    # TTS длиннее видео — нужно замедление
                    speed_factor = vid_dur / target_dur  # например 6/9 = 0.667
                    min_speed = 0.60  # Минимальная скорость (ниже — freeze)

                    if speed_factor >= min_speed:
                        pts_factor = target_dur / vid_dur
                        vf_filter = f"setpts={pts_factor:.4f}*PTS"
                        logger.debug(
                            "Scene %d: Slow-mo %.2fx (%.1fs -> %.1fs)",
                            i + 1,
                            speed_factor,
                            vid_dur,
                            target_dur,
                        )
                    else:
                        # Slow-mo max 0.60x + freeze на последнем кадре
                        pts_factor = 1.0 / min_speed  # 2.0
                        freeze_dur = max(0.1, target_dur - vid_dur * pts_factor)
                        vf_filter = f"setpts={pts_factor:.4f}*PTS,tpad=stop_mode=clone:stop_duration={freeze_dur:.2f}"
                        speed_factor = min_speed  # Для atempo ниже
                        logger.debug(
                            "Scene %d: Slow-mo 0.60x + freeze %.1fs (%.1fs -> %.1fs)",
                            i + 1,
                            freeze_dur,
                            vid_dur,
                            target_dur,
                        )

                    # Строим filter_complex динамически
                    if has_vid_audio:
                        # atempo должен быть в диапазоне 0.5-100.0
                        atempo_val = max(0.5, min(speed_factor, 100.0))
                        if dual_audio_tracks:
                            # TWO TRACKS: video audio (Track 1) + TTS (Track 2) — separate
                            fc = f"[0:v]{vf_filter}[v_slow];[0:a]atempo={atempo_val:.4f}[vid_audio]"
                            map_audio = ["[vid_audio]", "1:a"]
                        else:
                            fc = (
                                f"[0:v]{vf_filter}[v_slow];"
                                f"[0:a]atempo={atempo_val:.4f},volume=0.15[vid_audio];"
                                f"[1:a]volume=1.0[tts];"
                                f"[vid_audio][tts]amix=inputs=2:duration=longest:normalize=0[a_mix]"
                            )
                            map_audio = ["[a_mix]"]
                    else:
                        if dual_audio_tracks:
                            # No video audio — generate silent Track 1 + TTS Track 2
                            # anullsrc needs duration limit, -t handles this
                            fc = (
                                f"[0:v]{vf_filter}[v_slow];"
                                f"anullsrc=r=44100:cl=stereo,atrim=duration={target_dur:.2f}[silence]"
                            )
                            map_audio = ["[silence]", "1:a"]
                        else:
                            fc = f"[0:v]{vf_filter}[v_slow]"
                            map_audio = ["1:a"]

                    cmd = [
                        self.ffmpeg_exe,
                        "-y",
                        "-nostdin",
                        "-hide_banner",
                        "-loglevel",
                        "warning",
                        "-i",
                        work_video,
                        "-i",
                        audio_path,
                        "-filter_complex",
                        fc,
                        "-map",
                        "[v_slow]",
                    ]
                    for ma in map_audio:
                        cmd.extend(["-map", ma])
                    cmd.extend(
                        [
                            "-t",
                            str(target_dur),
                            *enc_args,
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            "-b:a",
                            target_audio_br,
                            clip_out,
                        ]
                    )
                else:
                    # TTS короче или равно видео — просто обрезаем
                    logger.debug("Scene %d: Trim (%.1fs -> %.1fs)", i + 1, vid_dur, target_dur)

                    if has_vid_audio:
                        if dual_audio_tracks:
                            # TWO TRACKS: keep video audio (first stream only) + TTS separate
                            cmd = [
                                self.ffmpeg_exe,
                                "-y",
                                "-nostdin",
                                "-hide_banner",
                                "-loglevel",
                                "warning",
                                "-i",
                                work_video,
                                "-i",
                                audio_path,
                                "-map",
                                "0:v",
                                "-map",
                                "0:a:0",
                                "-map",
                                "1:a",
                                "-t",
                                str(target_dur),
                                *enc_args,
                                "-pix_fmt",
                                "yuv420p",
                                "-r",
                                target_fps,
                                "-c:a",
                                "aac",
                                "-ar",
                                "44100",
                                "-b:a",
                                target_audio_br,
                                clip_out,
                            ]
                        else:
                            fc = (
                                "[0:a]volume=0.15[vid_audio];"
                                "[1:a]volume=1.0[tts];"
                                "[vid_audio][tts]amix=inputs=2:duration=longest:normalize=0[a_mix]"
                            )
                            cmd = [
                                self.ffmpeg_exe,
                                "-y",
                                "-nostdin",
                                "-hide_banner",
                                "-loglevel",
                                "warning",
                                "-i",
                                work_video,
                                "-i",
                                audio_path,
                                "-filter_complex",
                                fc,
                                "-map",
                                "0:v",
                                "-map",
                                "[a_mix]",
                                "-t",
                                str(target_dur),
                                *enc_args,
                                "-pix_fmt",
                                "yuv420p",
                                "-r",
                                target_fps,
                                "-c:a",
                                "aac",
                                "-ar",
                                "44100",
                                "-b:a",
                                target_audio_br,
                                clip_out,
                            ]
                    else:
                        if dual_audio_tracks:
                            # No video audio — generate silent Track 1 + TTS Track 2
                            fc = f"anullsrc=r=44100:cl=stereo,atrim=duration={target_dur:.2f}[silence]"
                            cmd = [
                                self.ffmpeg_exe,
                                "-y",
                                "-nostdin",
                                "-hide_banner",
                                "-loglevel",
                                "warning",
                                "-i",
                                work_video,
                                "-i",
                                audio_path,
                                "-filter_complex",
                                fc,
                                "-map",
                                "0:v",
                                "-map",
                                "[silence]",
                                "-map",
                                "1:a",
                                "-t",
                                str(target_dur),
                                *enc_args,
                                "-pix_fmt",
                                "yuv420p",
                                "-r",
                                target_fps,
                                "-c:a",
                                "aac",
                                "-ar",
                                "44100",
                                "-b:a",
                                target_audio_br,
                                clip_out,
                            ]
                        else:
                            cmd = [
                                self.ffmpeg_exe,
                                "-y",
                                "-nostdin",
                                "-hide_banner",
                                "-loglevel",
                                "warning",
                                "-i",
                                work_video,
                                "-i",
                                audio_path,
                                "-map",
                                "0:v",
                                "-map",
                                "1:a",
                                "-t",
                                str(target_dur),
                                *enc_args,
                                "-pix_fmt",
                                "yuv420p",
                                "-r",
                                target_fps,
                                "-c:a",
                                "aac",
                                "-ar",
                                "44100",
                                "-b:a",
                                target_audio_br,
                                clip_out,
                            ]
            else:
                # Без TTS — просто видео с оригинальным звуком
                if dual_audio_tracks:
                    # No TTS but we need 2 audio tracks for consistency
                    # Track 1 = video audio, Track 2 = silence (placeholder for TTS)
                    fc = f"anullsrc=r=44100:cl=stereo,atrim=duration={target_dur:.2f}[silence]"
                    if has_vid_audio:
                        cmd = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-hide_banner",
                            "-loglevel",
                            "warning",
                            "-i",
                            work_video,
                            "-filter_complex",
                            fc,
                            "-map",
                            "0:v",
                            "-map",
                            "0:a:0",
                            "-map",
                            "[silence]",
                            "-t",
                            str(target_dur),
                            *enc_args,
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            clip_out,
                        ]
                    else:
                        fc2 = f"anullsrc=r=44100:cl=stereo,atrim=duration={target_dur:.2f}[s1];anullsrc=r=44100:cl=stereo,atrim=duration={target_dur:.2f}[s2]"
                        cmd = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-hide_banner",
                            "-loglevel",
                            "warning",
                            "-i",
                            work_video,
                            "-filter_complex",
                            fc2,
                            "-map",
                            "0:v",
                            "-map",
                            "[s1]",
                            "-map",
                            "[s2]",
                            "-t",
                            str(target_dur),
                            *enc_args,
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            clip_out,
                        ]
                else:
                    if has_vid_audio:
                        cmd = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-hide_banner",
                            "-loglevel",
                            "warning",
                            "-i",
                            work_video,
                            "-t",
                            str(target_dur),
                            *enc_args,
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            clip_out,
                        ]
                    else:
                        # No audio in video — add silent track for concat consistency
                        cmd = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-hide_banner",
                            "-loglevel",
                            "warning",
                            "-f",
                            "lavfi",
                            "-i",
                            "anullsrc=r=44100:cl=stereo",
                            "-i",
                            work_video,
                            "-map",
                            "1:v",
                            "-map",
                            "0:a",
                            "-t",
                            str(target_dur),
                            *enc_args,
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            "-b:a",
                            target_audio_br,
                            clip_out,
                        ]

            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if res.returncode != 0:
                _err = res.stderr[:500] if res.stderr else "unknown error"
                # Фильтруем известные FFmpeg warnings которые НЕ являются ошибками
                _FFMPEG_KNOWN_WARNINGS = [
                    "Estimating duration from bitrate",
                    "this may be inaccurate",
                    "deprecated pixel format used",
                    "discarding ID3 tags",
                ]
                _is_only_warning = res.stderr and all(
                    line.strip() == "" or any(w in line for w in _FFMPEG_KNOWN_WARNINGS)
                    for line in res.stderr.strip().splitlines()
                )
                if _is_only_warning and os.path.isfile(clip_out) and os.path.getsize(clip_out) > 0:
                    # Это только warnings, не ошибки — файл создан успешно
                    logger.info("FFmpeg warning (non-fatal) scene %d: %s", i + 1, _err[:200])
                    # Переходим в success path (как если бы returncode == 0)
                    clip_dur = get_duration(clip_out)
                    clip_size = os.path.getsize(clip_out) // 1024
                    logger.info(
                        "Scene %d: OK (with warning, clip_dur=%.2fs, %dKB)",
                        i + 1,
                        clip_dur,
                        clip_size,
                    )
                    if clip_dur >= 0.5:
                        processed_clips.append(os.path.abspath(clip_out))
                    else:
                        logger.warning(
                            "Scene %d: Clip too short (%.2fs)! Skipping.", i + 1, clip_dur
                        )
                    continue

                _log(f"Scene {i + 1}: ffmpeg error: {_err[:300]}", "warning")
                # Fallback: простая версия без микширования аудио
                # ВАЖНО: используем libx264 (CPU), т.к. GPU encoder мог быть причиной ошибки
                _cpu_enc = ["-c:v", "libx264", "-preset", "medium", "-crf", str(q["crf"])]
                if audio_path:
                    _log(f"Scene {i + 1}: retrying simple mode (libx264, TTS only)...")
                    if dual_audio_tracks:
                        # Fallback with 2 audio tracks: silent Track 1 + TTS Track 2
                        fc_fb = (
                            f"anullsrc=r=44100:cl=stereo,atrim=duration={target_dur:.2f}[silence]"
                        )
                        cmd_fallback = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-loglevel",
                            "warning",
                            "-i",
                            work_video,
                            "-i",
                            audio_path,
                            "-filter_complex",
                            fc_fb,
                            "-map",
                            "0:v",
                            "-map",
                            "[silence]",
                            "-map",
                            "1:a",
                            "-t",
                            str(target_dur),
                            *_cpu_enc,
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            "-b:a",
                            target_audio_br,
                            clip_out,
                        ]
                    else:
                        cmd_fallback = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-loglevel",
                            "warning",
                            "-i",
                            work_video,
                            "-i",
                            audio_path,
                            "-map",
                            "0:v",
                            "-map",
                            "1:a",
                            "-t",
                            str(target_dur),
                            *_cpu_enc,
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            "-b:a",
                            target_audio_br,
                            clip_out,
                        ]
                    res2 = subprocess.run(
                        cmd_fallback,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="ignore",
                    )
                    if res2.returncode == 0 and os.path.exists(clip_out):
                        processed_clips.append(os.path.abspath(clip_out))
                        _log(f"Scene {i + 1}: OK (fallback, TTS only)")
                        continue
                    else:
                        _fb_err = res2.stderr[:300] if res2.stderr else "unknown"
                        _log(f"Scene {i + 1}: fallback also failed: {_fb_err}", "warning")

                        # 3rd fallback: simplest possible — just video + TTS, no filters
                        _log(
                            f"Scene {i + 1}: trying ultra-simple fallback (video + TTS, no filters)..."
                        )
                        cmd_ultra = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-loglevel",
                            "warning",
                            "-i",
                            work_video,
                            "-i",
                            audio_path,
                            "-map",
                            "0:v",
                            "-map",
                            "1:a",
                            "-t",
                            str(target_dur),
                            "-c:v",
                            "libx264",
                            "-preset",
                            "fast",
                            "-crf",
                            "23",
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            "-b:a",
                            target_audio_br,
                            "-shortest",
                            clip_out,
                        ]
                        res_ultra = subprocess.run(
                            cmd_ultra,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="ignore",
                        )
                        if res_ultra.returncode == 0 and os.path.exists(clip_out):
                            processed_clips.append(os.path.abspath(clip_out))
                            _log(f"Scene {i + 1}: OK (ultra-simple fallback, video+TTS)")
                            continue
                        else:
                            _fb_err = res_ultra.stderr[:300] if res_ultra.stderr else "unknown"
                            _log(
                                f"Scene {i + 1}: ultra-simple fallback also failed: {_fb_err}",
                                "warning",
                            )

                        # Final fallback: silent audio (concat requires consistent streams)
                        _log(f"Scene {i + 1}: all audio fallbacks failed, adding silent track...")
                        _silent_fc = (
                            f"anullsrc=r=44100:cl=stereo,atrim=duration={target_dur:.2f}[silence]"
                        )
                        cmd_no_audio = [
                            self.ffmpeg_exe,
                            "-y",
                            "-nostdin",
                            "-loglevel",
                            "warning",
                            "-f",
                            "lavfi",
                            "-i",
                            "anullsrc=r=44100:cl=stereo",
                            "-i",
                            work_video,
                            "-map",
                            "1:v",
                            "-map",
                            "0:a",
                            "-t",
                            str(target_dur),
                            "-c:v",
                            "libx264",
                            "-preset",
                            "fast",
                            "-crf",
                            "23",
                            "-pix_fmt",
                            "yuv420p",
                            "-r",
                            target_fps,
                            "-c:a",
                            "aac",
                            "-ar",
                            "44100",
                            "-b:a",
                            target_audio_br,
                            clip_out,
                        ]
                        res_na = subprocess.run(
                            cmd_no_audio,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="ignore",
                        )
                        if res_na.returncode == 0 and os.path.exists(clip_out):
                            processed_clips.append(os.path.abspath(clip_out))
                            _log(f"Scene {i + 1}: OK (no audio, last resort)", "warning")
                            continue

                else:
                    # No audio — add silent track for concat consistency
                    _log(f"Scene {i + 1}: retrying with silent audio (libx264)...")
                    cmd_fallback_noaudio = [
                        self.ffmpeg_exe,
                        "-y",
                        "-nostdin",
                        "-loglevel",
                        "warning",
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=r=44100:cl=stereo",
                        "-i",
                        work_video,
                        "-map",
                        "1:v",
                        "-map",
                        "0:a",
                        "-t",
                        str(target_dur),
                        *_cpu_enc,
                        "-pix_fmt",
                        "yuv420p",
                        "-r",
                        target_fps,
                        "-c:a",
                        "aac",
                        "-ar",
                        "44100",
                        "-b:a",
                        target_audio_br,
                        clip_out,
                    ]
                    res3 = subprocess.run(
                        cmd_fallback_noaudio,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="ignore",
                    )
                    if res3.returncode == 0 and os.path.exists(clip_out):
                        processed_clips.append(os.path.abspath(clip_out))
                        _log(f"Scene {i + 1}: OK (CPU fallback, no audio)")
                        continue
                    else:
                        _fb_err = res3.stderr[:300] if res3.stderr else "unknown"
                        _log(f"Scene {i + 1}: CPU fallback also failed: {_fb_err}", "warning")
            else:
                # Проверяем что клип реально создался с правильной длительностью
                clip_dur = get_duration(clip_out)
                clip_size = os.path.getsize(clip_out) // 1024 if os.path.exists(clip_out) else 0
                logger.info("Scene %d: OK (clip_dur=%.2fs, %dKB)", i + 1, clip_dur, clip_size)

                if clip_dur < 0.5:
                    logger.warning("Scene %d: Clip too short (%.2fs)! Skipping.", i + 1, clip_dur)
                    continue

                processed_clips.append(os.path.abspath(clip_out))

        # Audio summary
        if _scenes_without_audio > 0:
            _log(
                f"⚠️ Audio status: {_scenes_with_audio}/{total_scenes} scenes have audio, "
                f"{_scenes_without_audio} WITHOUT audio",
                "warning",
            )
        else:
            _log(f"Audio status: all {_scenes_with_audio} scenes have audio")

        # === DEBUG: Write scene inputs manifest + duplicate detection ===
        try:
            # Detect duplicate audio md5s (multiple scenes sharing same TTS)
            _aud_md5_seen = {}  # md5 -> [scene_idx, ...]
            _vid_md5_seen = {}
            for line in _debug_manifest_lines[5:]:
                parts = [p.strip() for p in line.split("|")]
                if len(parts) < 7:
                    continue
                sc, vid, vmd5, vdur, aud, amd5, adur = parts
                if vmd5 not in ("NONE", "MISSING", "ERROR"):
                    _vid_md5_seen.setdefault(vmd5, []).append(sc)
                if amd5 not in ("NONE", "MISSING", "ERROR"):
                    _aud_md5_seen.setdefault(amd5, []).append(sc)

            _debug_manifest_lines.append("")
            _debug_manifest_lines.append("# --- Duplicate detection ---")
            _dup_vid = {m: s for m, s in _vid_md5_seen.items() if len(s) > 1}
            _dup_aud = {m: s for m, s in _aud_md5_seen.items() if len(s) > 1}
            if _dup_vid:
                _debug_manifest_lines.append(f"# DUPLICATE VIDEOS: {len(_dup_vid)} md5 collisions")
                for md5, sc_list in _dup_vid.items():
                    _debug_manifest_lines.append(f"#   video md5 {md5}: {', '.join(sc_list)}")
                _log(
                    f"🚨 DEBUG: Found {len(_dup_vid)} duplicate video files across scenes!",
                    "warning",
                )
            if _dup_aud:
                _debug_manifest_lines.append(f"# DUPLICATE AUDIOS: {len(_dup_aud)} md5 collisions")
                for md5, sc_list in _dup_aud.items():
                    _debug_manifest_lines.append(f"#   audio md5 {md5}: {', '.join(sc_list)}")
                _log(
                    f"🚨 DEBUG: Found {len(_dup_aud)} duplicate TTS files across scenes!",
                    "warning",
                )
            if not _dup_vid and not _dup_aud:
                _debug_manifest_lines.append("# No duplicates detected in inputs")

            with open(_debug_manifest_path, "w", encoding="utf-8") as _fdbg:
                _fdbg.write("\n".join(_debug_manifest_lines))
            _log(f"📝 DEBUG manifest written: {_debug_manifest_path}")
        except Exception as _dbg_err:
            logger.warning("Failed to write debug manifest: %s", _dbg_err)

        # Pre-concat: ensure ALL clips have an audio stream (concat demuxer requires it)
        _fixed_clips = []
        for _ci, _cp in enumerate(processed_clips):
            try:
                _probe = subprocess.run(
                    [
                        ffprobe_exe,
                        "-v",
                        "error",
                        "-select_streams",
                        "a",
                        "-show_entries",
                        "stream=codec_type",
                        "-of",
                        "csv=p=0",
                        _cp,
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                )
                if "audio" not in _probe.stdout.lower():
                    # Clip has no audio — add silent track
                    _cp_dur = get_duration(_cp)
                    _cp_fixed = _cp.replace(".mp4", "_afix.mp4")
                    _fix_cmd = [
                        self.ffmpeg_exe,
                        "-y",
                        "-nostdin",
                        "-hide_banner",
                        "-loglevel",
                        "warning",
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=r=44100:cl=stereo",
                        "-i",
                        _cp,
                        "-map",
                        "1:v",
                        "-map",
                        "0:a",
                        "-t",
                        str(_cp_dur),
                        "-c:v",
                        "copy",
                        "-c:a",
                        "aac",
                        "-ar",
                        "44100",
                        "-b:a",
                        target_audio_br,
                        _cp_fixed,
                    ]
                    _fix_res = subprocess.run(
                        _fix_cmd,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="ignore",
                    )
                    if _fix_res.returncode == 0 and os.path.exists(_cp_fixed):
                        _log(
                            f"Clip {_ci + 1}: added silent audio track for concat consistency",
                            "warning",
                        )
                        _fixed_clips.append(os.path.abspath(_cp_fixed))
                    else:
                        _fixed_clips.append(_cp)  # keep original, hope for the best
                else:
                    _fixed_clips.append(_cp)
            except Exception:
                _fixed_clips.append(_cp)
        processed_clips = _fixed_clips

        # Concat Step
        if not processed_clips:
            _log(
                f"No video clips processed out of {total_scenes} scenes — all ffmpeg commands failed",
                "warning",
            )
            return None

        if progress_callback:
            progress_callback(62, "Склейка клипов...")

        concat_out = os.path.join(temp_dir, "concat_veo.mp4")
        self._simple_concat(processed_clips, concat_out, dual_audio_tracks=dual_audio_tracks)

        # Проверяем конкат
        if os.path.exists(concat_out):
            concat_size = os.path.getsize(concat_out) // 1024
            concat_dur = get_duration(concat_out)
            logger.info(
                "Concat: %dKB, %.2fs, %d clips", concat_size, concat_dur, len(processed_clips)
            )
        else:
            logger.warning("Concat file NOT created!")

        if progress_callback:
            progress_callback(70, "Финальная обработка...")

        # Add BG Music & Subtitles
        # We can reuse the logic from create_video but the inputs are different (already concatenated video)
        # Or just run a final pass.

        if srt_path and os.path.exists(srt_path):
            run_cwd = os.path.dirname(srt_path)
        else:
            run_cwd = os.path.dirname(out_path)

        logger.debug("CWD: %s", run_cwd)
        logger.debug("Concat File: %s (Exists: %s)", concat_out, os.path.exists(concat_out))
        if srt_path:
            logger.debug("SRT File: %s (Exists: %s)", srt_path, os.path.exists(srt_path))

        if not os.path.exists(concat_out):
            raise FileNotFoundError(f"Concatenated video missing: {concat_out}")

        # Use ABSOLUTE paths for FFmpeg to avoid [WinError 2] with relative paths
        input_video_arg = os.path.abspath(concat_out).replace("\\", "/")
        output_video_arg = os.path.abspath(out_path).replace("\\", "/")

        # Ensure output directory exists
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

        # Resolve music tracks queue -> single prepared file
        if bg_music_tracks and len(bg_music_tracks) > 0:
            _total_dur = sum(scene.get("duration", 5) for scene in scenes)
            _temp_dir = os.path.dirname(out_path)
            _prepared = prepare_music_track(bg_music_tracks, _total_dur, _temp_dir)
            if _prepared:
                bg_music_path = _prepared

        final_cmd_inputs = ["-i", input_video_arg]
        filter_complex = ""

        if dual_audio_tracks:
            # === DUAL AUDIO TRACKS MODE ===
            # Preserve both audio streams through final pass
            logger.info("Dual Audio Tracks mode: preserving 2 streams")

            # Add Subtitles & LUT to video filter
            vf_chain = "null"
            if _srt_has_entries(srt_path):
                if subtitle_settings:
                    # Convert SRT to ASS with custom styles (pop_words, accent, etc.)
                    ass_path = srt_path.replace(".srt", ".ass")
                    convert_srt_to_ass(
                        srt_path,
                        ass_path,
                        custom_settings=subtitle_settings,
                        target_w=target_w,
                        target_h=target_h,
                        word_timestamps=word_timestamps,
                        accent=accent,
                    )
                    ass_abs = _ffmpeg_escape_path(ass_path)
                    vf_chain += f",ass={ass_abs}"
                else:
                    srt_abs = _ffmpeg_escape_path(srt_path)
                    subtitle_style = "FontName=Arial,FontSize=18,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,BackColour=&H80000000,BorderStyle=4,Outline=1,Shadow=0,MarginV=25,Alignment=2"
                    vf_chain += f",subtitles={srt_abs}:force_style='{subtitle_style}'"
            if cinematic_lut:
                lut_path = os.path.join(os.path.dirname(__file__), "luts", "cinematic.cube")
                if os.path.exists(lut_path):
                    safe_lut = lut_path.replace("\\", "/").replace(":", r"\:")
                    vf_chain += f",lut3d='{safe_lut}'"

            # Build command preserving both audio tracks
            final_cmd = [self.ffmpeg_exe, "-y", "-nostdin", "-loglevel", "error", *final_cmd_inputs]

            if bg_music_path and os.path.exists(bg_music_path):
                logger.info("Music: mixing with Track 2 (TTS) only")
                bg_music_abs = os.path.abspath(bg_music_path).replace("\\", "/")
                if bg_music_tracks and len(bg_music_tracks) > 0:
                    final_cmd.extend(["-i", bg_music_abs])
                else:
                    final_cmd.extend(["-stream_loop", "-1", "-i", bg_music_abs])
                # Mix music with Track 2 (TTS), keep Track 1 (video audio) clean
                fc = "[0:a:1][1:a]amix=inputs=2:duration=first:dropout_transition=2[tts_mix]"
                if vf_chain != "null":
                    fc = f"[0:v]{vf_chain}[v_fin];" + fc
                    final_cmd.extend(
                        [
                            "-filter_complex",
                            fc,
                            "-map",
                            "[v_fin]",
                            "-map",
                            "0:a:0",
                            "-map",
                            "[tts_mix]",
                        ]
                    )
                else:
                    final_cmd.extend(
                        ["-filter_complex", fc, "-map", "0:v", "-map", "0:a:0", "-map", "[tts_mix]"]
                    )
            else:
                # No music — just copy both audio tracks
                if vf_chain != "null":
                    final_cmd.extend(
                        ["-vf", vf_chain, "-map", "0:v", "-map", "0:a:0", "-map", "0:a:1"]
                    )
                else:
                    final_cmd.extend(["-map", "0:v", "-map", "0:a:0", "-map", "0:a:1"])

            # Add metadata labels for audio tracks
            final_cmd.extend(
                [
                    "-metadata:s:a:0",
                    "title=Video Sounds",
                    "-metadata:s:a:1",
                    "title=Voiceover (TTS)",
                    *enc_args,
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    output_video_arg,
                ]
            )
        else:
            # === STANDARD SINGLE TRACK MODE (original behavior) ===
            if bg_music_path:
                logger.info("Music: %s (Exists: %s)", bg_music_path, os.path.exists(bg_music_path))
                bg_music_abs = os.path.abspath(bg_music_path).replace("\\", "/")
                if bg_music_tracks and len(bg_music_tracks) > 0:
                    final_cmd_inputs.extend(["-i", bg_music_abs])
                else:
                    final_cmd_inputs.extend(["-stream_loop", "-1", "-i", bg_music_abs])
                vol = bg_music_vol
                filter_complex += (
                    f"[1:a]volume={vol}[mus];[0:a][mus]amix=inputs=2:duration=first[a_fin];"
                )
                map_a = "[a_fin]"
            else:
                map_a = "0:a"

            # Add Subtitles
            vf_chain = "null"

            if _srt_has_entries(srt_path):
                if subtitle_settings:
                    # Convert SRT to ASS with custom styles (pop_words, accent, etc.)
                    ass_path = srt_path.replace(".srt", ".ass")
                    convert_srt_to_ass(
                        srt_path,
                        ass_path,
                        custom_settings=subtitle_settings,
                        target_w=target_w,
                        target_h=target_h,
                        word_timestamps=word_timestamps,
                        accent=accent,
                    )
                    ass_abs = _ffmpeg_escape_path(ass_path)
                    vf_chain += f",ass={ass_abs}"
                else:
                    srt_abs = _ffmpeg_escape_path(srt_path)
                    subtitle_style = "FontName=Arial,FontSize=18,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,BackColour=&H80000000,BorderStyle=4,Outline=1,Shadow=0,MarginV=25,Alignment=2"
                    vf_chain += f",subtitles={srt_abs}:force_style='{subtitle_style}'"

            # Add LUT
            if cinematic_lut:
                lut_path = os.path.join(os.path.dirname(__file__), "luts", "cinematic.cube")
                if os.path.exists(lut_path):
                    safe_lut = lut_path.replace("\\", "/").replace(":", r"\:")
                    vf_chain += f",lut3d='{safe_lut}'"

            final_cmd = [self.ffmpeg_exe, "-y", "-nostdin", "-loglevel", "error", *final_cmd_inputs]

            if filter_complex or vf_chain != "null":
                if filter_complex and vf_chain != "null":
                    final_cmd.extend(
                        [
                            "-filter_complex",
                            f"{filter_complex}[0:v]{vf_chain}[v_fin]",
                            "-map",
                            "[v_fin]",
                            "-map",
                            map_a,
                        ]
                    )
                elif filter_complex:
                    final_cmd.extend(
                        ["-filter_complex", filter_complex, "-map", "0:v", "-map", map_a]
                    )
                else:
                    final_cmd.extend(["-vf", vf_chain, "-map", "0:v", "-map", "0:a"])
            else:
                final_cmd.extend(["-c", "copy"])

            if filter_complex or vf_chain != "null":
                final_cmd.extend([*enc_args, "-c:a", "aac", "-ar", "44100"])

            final_cmd.append(output_video_arg)

        if progress_callback:
            progress_callback(85, "Финальный рендер...")

        logger.debug("Running FFmpeg command: %s", final_cmd)
        _final_ok = False
        try:
            result = subprocess.run(
                final_cmd,
                check=True,
                cwd=run_cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
            if result.stderr:
                logger.debug("FFmpeg warnings: %s", result.stderr[:500])
            _final_ok = True
        except subprocess.CalledProcessError as e:
            _err_msg = e.stderr[:500] if e.stderr else str(e)
            logger.warning("FFmpeg final step failed: %s", _err_msg)

            # Fallback: retry WITHOUT subtitles (ASS/SRT burn can crash FFmpeg on some Windows setups)
            _has_subs = vf_chain != "null" and ("ass=" in vf_chain or "subtitles=" in vf_chain)
            if _has_subs:
                logger.info("Retrying final render WITHOUT subtitles (ASS crash fallback)...")
                if _log:
                    _log("⚠️ Субтитры вызвали краш FFmpeg, рендер без субтитров...")
                try:
                    # Simple command: just copy/re-encode concat without subtitle filters
                    _nosub_cmd = [
                        self.ffmpeg_exe,
                        "-y",
                        "-nostdin",
                        "-loglevel",
                        "error",
                        "-i",
                        input_video_arg,
                    ]
                    if bg_music_path and os.path.exists(bg_music_path):
                        bg_music_abs = os.path.abspath(bg_music_path).replace("\\", "/")
                        _nosub_cmd.extend(["-stream_loop", "-1", "-i", bg_music_abs])
                        vol = bg_music_vol
                        _nosub_cmd.extend(
                            [
                                "-filter_complex",
                                f"[1:a]volume={vol}[mus];[0:a][mus]amix=inputs=2:duration=first[a_fin]",
                                "-map",
                                "0:v",
                                "-map",
                                "[a_fin]",
                            ]
                        )
                    else:
                        _nosub_cmd.extend(["-map", "0:v", "-map", "0:a"])
                    _nosub_cmd.extend([*enc_args, "-c:a", "aac", "-ar", "44100", output_video_arg])
                    logger.debug("Fallback (no subs) command: %s", _nosub_cmd)
                    subprocess.run(
                        _nosub_cmd,
                        check=True,
                        cwd=run_cwd,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="ignore",
                    )
                    logger.info("Fallback render WITHOUT subtitles succeeded")
                    if _log:
                        _log("✅ Видео собрано без субтитров (FFmpeg ASS crash)")
                    _final_ok = True

                    # Try to burn subtitles as a second pass on the output
                    if _srt_has_entries(srt_path):
                        _with_subs = output_video_arg.replace(".mp4", "_with_subs.mp4")
                        try:
                            _srt_abs = _ffmpeg_escape_path(srt_path)
                            _sub_style = "FontName=Arial,FontSize=18,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,BackColour=&H80000000,BorderStyle=4,Outline=1,Shadow=0,MarginV=25,Alignment=2"
                            _sub_cmd = [
                                self.ffmpeg_exe,
                                "-y",
                                "-nostdin",
                                "-loglevel",
                                "error",
                                "-i",
                                output_video_arg,
                                "-vf",
                                f"subtitles={_srt_abs}:force_style='{_sub_style}'",
                                "-map",
                                "0:v",
                                "-map",
                                "0:a",
                                *enc_args,
                                "-c:a",
                                "copy",
                                _with_subs,
                            ]
                            subprocess.run(
                                _sub_cmd,
                                check=True,
                                cwd=run_cwd,
                                capture_output=True,
                                text=True,
                                encoding="utf-8",
                                errors="ignore",
                            )
                            # Replace output with subtitled version
                            os.replace(_with_subs, os.path.abspath(out_path))
                            logger.info("Second-pass SRT subtitles burned successfully")
                            if _log:
                                _log("✅ Субтитры добавлены вторым проходом (SRT)")
                        except Exception as sub_err:
                            logger.warning("Second-pass subtitle burn failed: %s", sub_err)
                            if _log:
                                _log("⚠️ Субтитры не удалось наложить, видео без субтитров")
                except subprocess.CalledProcessError as e2:
                    logger.warning(
                        "Fallback (no subs) also failed: %s",
                        e2.stderr[:300] if e2.stderr else str(e2),
                    )

        # If all render attempts failed, copy concat as final output
        if not _final_ok:
            if os.path.exists(concat_out):
                logger.warning("All render attempts failed, copying raw concat as output")
                if _log:
                    _log("⚠️ Рендер не удался, используем склейку без обработки")
                shutil.copy2(concat_out, out_path)
            else:
                raise RuntimeError("FFmpeg final render failed and no concat file available")

        if progress_callback:
            progress_callback(98, "Финализация...")

        # DEBUG: keep temp_dir so individual scene clips can be inspected for loop diagnosis.
        # TODO: remove this debug retention after bug is fixed.
        _log(f"🔍 DEBUG: temp_veo preserved at {temp_dir}")
        # try:
        #     shutil.rmtree(temp_dir)
        # except Exception as e:
        #     logger.debug("Temp dir cleanup failed: %s", e)

        # Cleanup prepared music temp file
        if bg_music_tracks and bg_music_path and "music_prepared" in bg_music_path:
            try:
                os.remove(bg_music_path)
                logger.debug("Cleaned up temp music: %s", bg_music_path)
            except OSError:
                pass

        return out_path

    def _assemble_with_ffmpeg(
        self,
        image_paths,
        audio_path,
        output_filename,
        image_durations,
        target_w,
        target_h,
        srt_path,
        bg_music_path,
        bg_music_vol,
        ken_burns,
        fade_transitions,
        cinematic_lut,
        normalize_audio,
        bg_music_tracks=None,
    ):
        """Internal FFmpeg assembly logic."""
        out_path = os.path.join(self.output_dir, output_filename)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)

        temp_dir = os.path.join(os.path.dirname(out_path), "temp_ffmpeg")
        os.makedirs(temp_dir, exist_ok=True)

        # Calculate durations
        if not image_durations or len(image_durations) != len(image_paths):
            if not image_paths:
                logger.warning("No images provided for assembly!")
                return None

            from moviepy import AudioFileClip

            try:
                ac = AudioFileClip(audio_path)
                total_dur = ac.duration
                ac.close()
            except Exception as e:
                logger.warning(
                    "Failed to get audio duration from %s, using fallback 30s: %s", audio_path, e
                )
                total_dur = 30  # fallback

            avg_dur = total_dur / len(image_paths)
            image_durations = [avg_dur] * len(image_paths)

        # Step 1: Create individual Ken Burns clips for each image
        clip_paths = []
        fps = 60
        fade_dur = 0.5 if fade_transitions else 0

        for i, (img_path, dur) in enumerate(zip(image_paths, image_durations, strict=False)):
            clip_out = os.path.join(temp_dir, f"clip_{i:03d}.mp4")
            frames = int(dur * fps)

            # Force path if shutil.which fails
            # (handled in __init__ as self.ffmpeg_exe)

            if ken_burns:
                # STABLE Ken Burns:
                # 1. Crop to target aspect ratio FIRST
                # 2. Then Apply Zoompan
                # This prevents jitter due to coordinate rounding on large images

                # Filter chain:
                # [0:v] scale=-2:1080*1.5, crop=w=1920:h=1080, zoompan... [out]
                # Actually simpler: standard scale+crop pad, then zoompan

                # Padded input size for zoompan to avoid "shaking"
                # We scale input to be slightly larger than target to allow zoom without pixelation

                zoom_filter = (
                    f"scale={target_w}*4:{target_h}*4:force_original_aspect_ratio=increase,"  # 4x upscale for ultra-smooth subpixel zoom
                    f"crop={target_w}*4:{target_h}*4,"  # accurate crop
                    f"zoompan=z='min(zoom+0.0005,1.15)':d={frames}:"
                    f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"s={target_w}x{target_h}:fps={fps}"
                )
            else:
                zoom_filter = f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2"

            # Use GPU encoder if available, otherwise libx264 with ultrafast preset
            encoder = self.active_encoder
            encoder_opts = []
            if encoder == "libx264":
                encoder_opts = ["-preset", "ultrafast"]
            elif encoder == "h264_nvenc":
                encoder_opts = ["-preset", "p1"]  # Fastest NVENC preset

            cmd = [
                self.ffmpeg_exe,
                "-y",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-loop",
                "1",
                "-i",
                img_path,
                "-vf",
                zoom_filter,
                "-t",
                str(dur),
                "-c:v",
                encoder,
                *encoder_opts,
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(fps),
                clip_out,
            ]

            logger.info("Running FFmpeg for clip %d... (Ken Burns=%s)", i + 1, ken_burns)

            result = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if result.returncode != 0:
                logger.warning("Clip %d error: %s", i, result.stderr[:200])
                raise Exception("FFmpeg clip creation failed")

            clip_paths.append(clip_out)
            logger.info("Created clip %d/%d", i + 1, len(image_paths))

        # Step 2: Concatenate clips (with or without fade)
        concat_path = os.path.join(temp_dir, "concat_video.mp4")

        if fade_transitions and len(clip_paths) > 1:
            # Use xfade for smooth transitions
            " ".join([f'-i "{p}"' for p in clip_paths])

            # Build xfade filter chain
            current_offset = image_durations[0] - fade_dur
            filter_complex = (
                f"[0:v][1:v]xfade=transition=fade:duration={fade_dur}:offset={current_offset}[v01]"
            )

            for i in range(2, len(clip_paths)):
                current_offset += image_durations[i - 1] - fade_dur
                prev_label = f"v{i - 2:02d}{i - 1:02d}" if i > 2 else "v01"
                new_label = f"v{i - 1:02d}{i:02d}"
                filter_complex += f";[{prev_label}][{i}:v]xfade=transition=fade:duration={fade_dur}:offset={current_offset}[{new_label}]"

            final_label = (
                f"v{len(clip_paths) - 2:02d}{len(clip_paths) - 1:02d}"
                if len(clip_paths) > 2
                else "v01"
            )

            # Build command as list (safe, no shell=True)
            cmd = [self.ffmpeg_exe, "-y", "-nostdin", "-hide_banner", "-loglevel", "error"]
            for p in clip_paths:
                cmd += ["-i", p]
            cmd += [
                "-filter_complex",
                filter_complex,
                "-map",
                f"[{final_label}]",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                concat_path,
            ]

            result = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if result.returncode != 0:
                logger.warning("Fade concat failed: %s", result.stderr[:300])
                # Fallback to simple concat
                self._simple_concat(clip_paths, concat_path)
        else:
            self._simple_concat(clip_paths, concat_path)

        logger.info("Video concatenated")

        # Step 3: Process audio (normalization if enabled)
        processed_audio = audio_path
        if normalize_audio:
            normalized_audio = os.path.join(temp_dir, "normalized_audio.mp3")
            cmd = [
                self.ffmpeg_exe,
                "-y",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                audio_path,
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-ar",
                "44100",
                normalized_audio,
            ]
            result = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if result.returncode == 0:
                processed_audio = normalized_audio
                logger.info("Audio normalized")

        # Resolve music tracks queue -> single prepared file
        if bg_music_tracks and len(bg_music_tracks) > 0:
            _total_dur = sum(image_durations)
            _prepared = prepare_music_track(bg_music_tracks, _total_dur, temp_dir)
            if _prepared:
                bg_music_path = _prepared

        # Step 4: Mix audio with background music
        if bg_music_path and os.path.exists(bg_music_path):
            mixed_audio = os.path.join(temp_dir, "mixed_audio.mp3")
            vol = float(bg_music_vol) if bg_music_vol else 0.1

            # Get video duration via ffprobe (with ffmpeg -i fallback)
            video_dur = 0.0
            try:
                probe_cmd = [
                    self.ffprobe_exe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    concat_path,
                ]
                result = subprocess.run(
                    probe_cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
                )
                if result.returncode == 0:
                    video_dur = float(result.stdout.strip())
            except Exception as e:
                logger.debug("ffprobe duration for concat failed: %s", e)
            if video_dur <= 0:
                dur = _get_duration_via_ffmpeg(concat_path)
                video_dur = dur if dur and dur > 0 else sum(image_durations)

            _music_input = (
                ["-i", bg_music_path]
                if bg_music_tracks and len(bg_music_tracks) > 0
                else ["-stream_loop", "-1", "-i", bg_music_path]
            )
            cmd = [
                self.ffmpeg_exe,
                "-y",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                processed_audio,
                *_music_input,
                "-filter_complex",
                f"[1:a]volume={vol}[music];[0:a][music]amix=inputs=2:duration=first:dropout_transition=2",
                "-t",
                str(video_dur),
                mixed_audio,
            ]
            result = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if result.returncode == 0:
                processed_audio = mixed_audio
                logger.info("Background music mixed (vol=%s)", vol)
            else:
                logger.warning("Music mix failed: %s", result.stderr[:200])

        # Step 5: Combine video + audio + subtitles
        subtitle_filter = ""
        if _srt_has_entries(srt_path):
            # Escape path for FFmpeg
            safe_srt = _ffmpeg_escape_path(srt_path)
            # Improved subtitle style:
            # - Smaller font (18)
            # - Semi-transparent black background box (BorderStyle=4)
            # - White text with black outline
            # - Centered at bottom with good margin
            subtitle_style = (
                "FontName=Arial,"
                "FontSize=18,"
                "PrimaryColour=&HFFFFFF,"
                "OutlineColour=&H000000,"
                "BackColour=&H80000000,"  # Semi-transparent black
                "BorderStyle=4,"  # Box around text
                "Outline=1,"
                "Shadow=0,"
                "MarginV=25,"
                "Alignment=2"  # Center bottom
            )
            subtitle_filter = f",subtitles={safe_srt}:force_style='{subtitle_style}'"

        # Apply LUT if enabled
        lut_filter = ""
        if cinematic_lut:
            lut_path = os.path.join(os.path.dirname(__file__), "luts", "cinematic.cube")
            if os.path.exists(lut_path):
                # FFmpeg on Windows handles colons in filter params poorly.
                # Must escape colon (C:) and spaces
                safe_lut = lut_path.replace("\\", "/").replace(":", r"\:")
                lut_filter = f",lut3d='{safe_lut}'"
                logger.info("Applying cinematic LUT: %s", lut_path)

        video_filter = f"null{lut_filter}{subtitle_filter}"

        # Use GPU encoder for final output
        encoder = self.active_encoder
        encoder_opts = []
        if encoder == "libx264":
            encoder_opts = ["-preset", "ultrafast"]
        elif encoder == "h264_nvenc":
            encoder_opts = ["-preset", "p1", "-b:v", "8M"]

        cmd = [
            self.ffmpeg_exe,
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            concat_path,
            "-i",
            processed_audio,
            "-vf",
            video_filter,
            "-c:v",
            encoder,
            *encoder_opts,
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-shortest",
            out_path,
        ]

        logger.info("Final merge with %s...", encoder)

        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
        )
        if result.returncode != 0:
            logger.warning("Final merge error: %s", result.stderr[:300])
            raise Exception("FFmpeg final merge failed")

        # Cleanup temp files
        try:
            shutil.rmtree(temp_dir)
        except Exception as e:
            logger.debug("Temp dir cleanup failed: %s", e)

        logger.info("Video created: %s", out_path)

        # Cleanup prepared music temp file
        if bg_music_tracks and bg_music_path and "music_prepared" in bg_music_path:
            try:
                os.remove(bg_music_path)
                logger.debug("Cleaned up temp music: %s", bg_music_path)
            except OSError:
                pass

        return out_path

    def _simple_concat(self, clip_paths, output_path, dual_audio_tracks=False):
        """Simple concatenation without transitions.

        Uses video copy + audio re-encode to 44100Hz AAC for consistent audio
        across clips (prevents stuttering from mismatched sample rates at boundaries).
        """
        list_file = os.path.join(os.path.dirname(output_path), "concat_list.txt")
        temp_dir = os.path.dirname(output_path)

        logger.info("Concat: %d clips -> %s", len(clip_paths), os.path.basename(output_path))

        with open(list_file, "w", encoding="utf-8") as f:
            for p in clip_paths:
                # Use relative path to avoid unicode issues in absolute paths
                try:
                    rel_p = os.path.relpath(p, temp_dir)
                    f.write(f"file '{rel_p}'\n")
                except ValueError:
                    f.write(f"file '{p}'\n")

        # Explicit stream mapping for dual audio tracks
        # Without this, FFmpeg concat only picks 1 audio stream by default
        map_args = []
        if dual_audio_tracks:
            map_args = ["-map", "0:v", "-map", "0:a:0", "-map", "0:a:1"]
            logger.debug("Concat: mapping 2 audio streams for dual track mode")

        # Попытка 1: -c copy (video + audio) — без перекодирования, без PTS drift.
        # Все клипы уже нормализованы до AAC 44100Hz в per-scene шаге (нормализация
        # видео + audio re-encode на 44100Hz в scene processing).
        # КРИТИЧНО: audio re-encode при concat вызывает накопительный PTS drift
        # между video (timestamps copied) и audio (timestamps regenerated encoder-ом).
        # После ~60 сек (8-10 клипов) drift достигает ~0.2с и аудио начинает "троить".
        cmd = [
            self.ffmpeg_exe,
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "warning",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            list_file,
            *map_args,
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            output_path,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if res.returncode != 0:
            logger.warning("Concat -c copy failed: %s", res.stderr[:300])
            logger.info("Retrying concat with audio re-encode...")

            # Попытка 2: video copy + audio re-encode (для разных sample rate/codec)
            cmd_areencode = [
                self.ffmpeg_exe,
                "-y",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "warning",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                list_file,
                *map_args,
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-ar",
                "44100",
                "-b:a",
                "192k",
                "-avoid_negative_ts",
                "make_zero",
                output_path,
            ]
            res2 = subprocess.run(
                cmd_areencode, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if res2.returncode != 0:
                logger.warning("Concat video-copy+audio-reencode failed: %s", res2.stderr[:300])
                logger.info("Retrying concat with full re-encode...")

                # Попытка 3: полное перекодирование (медленнее, но надёжнее)
                _senc = self.active_encoder
                _preset_map = {
                    "h264_nvenc": ["-preset", "p4"],
                    "hevc_nvenc": ["-preset", "p4"],
                    "libx264": ["-preset", "fast"],
                    "libx265": ["-preset", "medium"],
                    "libvpx-vp9": ["-cpu-used", "4"],
                    "libaom-av1": ["-cpu-used", "4"],
                }
                _senc_opts = _preset_map.get(_senc, [])
                cmd_reencode = [
                    self.ffmpeg_exe,
                    "-y",
                    "-nostdin",
                    "-hide_banner",
                    "-loglevel",
                    "warning",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    list_file,
                    *map_args,
                    "-c:v",
                    _senc,
                    *_senc_opts,
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    "30",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-b:a",
                    "192k",
                    "-avoid_negative_ts",
                    "make_zero",
                    output_path,
                ]
                res3 = subprocess.run(
                    cmd_reencode, capture_output=True, text=True, encoding="utf-8", errors="ignore"
                )
                if res3.returncode != 0:
                    logger.warning("Concat full re-encode also failed: %s", res3.stderr[:300])

        try:
            os.remove(list_file)
        except Exception:
            logger.debug("Failed to remove concat list file: %s", list_file)

    def _assemble_with_moviepy(
        self,
        image_paths,
        audio_path,
        output_filename,
        image_durations,
        target_w,
        target_h,
        text_for_subtitles,
        srt_path,
        bg_music_path,
        bg_music_vol,
        bg_music_tracks=None,
    ):
        """Fallback MoviePy assembly (Compatible with v1 and v2)."""

        # --- Compatibility Helpers ---
        def apply_duration(clip, duration):
            if hasattr(clip, "with_duration"):
                return clip.with_duration(duration)
            if hasattr(clip, "set_duration"):
                clip.set_duration(duration)
                return clip
            return clip

        def apply_fps(clip, fps):
            if hasattr(clip, "with_fps"):
                return clip.with_fps(fps)
            if hasattr(clip, "set_fps"):
                clip.set_fps(fps)
                return clip
            return clip

        def apply_start(clip, t):
            if hasattr(clip, "with_start"):
                return clip.with_start(t)
            if hasattr(clip, "set_start"):
                clip.set_start(t)
                return clip
            return clip

        def apply_position(clip, pos):
            if hasattr(clip, "with_position"):
                return clip.with_position(pos)
            if hasattr(clip, "set_position"):
                clip.set_position(pos)
                return clip
            return clip

        def safe_resize(clip, height=None, width=None, zoom_func=None):
            # v2 uses .resized(), v1 uses .resize()
            if hasattr(clip, "resized"):
                if zoom_func:
                    return clip.resized(zoom_func)
                if height and width:
                    return clip.resized(width=width, height=height)
                if height:
                    return clip.resized(height=height)
                if width:
                    return clip.resized(width=width)
            else:
                if zoom_func:
                    return clip.resize(zoom_func)
                if height and width:
                    return clip.resize(width=width, height=height)
                if height:
                    return clip.resize(height=height)
                if width:
                    return clip.resize(width=width)
            return clip

        def safe_crop(clip, w, h, x_center, y_center):
            if hasattr(clip, "cropped"):
                return clip.cropped(width=w, height=h, x_center=x_center, y_center=y_center)
            return clip.crop(width=w, height=h, x_center=x_center, y_center=y_center)

        def safe_subclip(clip, t_start, t_end):
            if hasattr(clip, "subclipped"):
                return clip.subclipped(t_start, t_end)
            return clip.subclip(t_start, t_end)

        def safe_volume(clip, vol):
            try:
                if hasattr(clip, "with_volume_scaled"):
                    return clip.with_volume_scaled(vol)
                return clip.volumex(vol)
            except Exception as e:
                logger.debug("safe_volume failed: %s", e)
                return clip

        def safe_set_audio(video, audio):
            if hasattr(video, "with_audio"):
                return video.with_audio(audio)
            # v1 set_audio modifies in place or returns copy? usually returns copy in v1.0.3 but let's try both
            res = video.set_audio(audio)
            return res if res else video

        # --- End Helpers ---

        try:
            try:
                from moviepy import (
                    AudioFileClip,
                    CompositeAudioClip,
                    CompositeVideoClip,
                    ImageClip,
                    concatenate_videoclips,
                )
            except ImportError:
                from moviepy.editor import (
                    AudioFileClip,
                    CompositeAudioClip,
                    CompositeVideoClip,
                    ImageClip,
                    concatenate_videoclips,
                )

            import numpy as np
            from PIL import Image, ImageDraw, ImageFont

            if isinstance(audio_path, list):
                audio_path = audio_path[0] if audio_path else None

            if not image_paths:
                raise ValueError("No images provided")
            if not audio_path or not os.path.exists(audio_path):
                raise ValueError(f"Audio file missing: {audio_path}")

            audio_clip = AudioFileClip(audio_path)
            total_duration = audio_clip.duration

            if image_durations and len(image_durations) == len(image_paths):
                durations = image_durations
            else:
                avg_dur = max(total_duration / len(image_paths), 2.0)
                durations = [avg_dur] * len(image_paths)

            clips = []

            for idx, img_path in enumerate(image_paths):
                this_dur = durations[idx]

                img_clip = ImageClip(img_path)
                img_clip = apply_duration(img_clip, this_dur)
                img_clip = apply_fps(img_clip, 30)

                # Resize
                img_clip = safe_resize(img_clip, height=target_h)
                if img_clip.w < target_w:
                    img_clip = safe_resize(img_clip, width=target_w)

                # Crop
                img_clip = safe_crop(img_clip, target_w, target_h, img_clip.w / 2, img_clip.h / 2)

                # Zoom
                def make_zoom(t, _dur=this_dur):
                    return 1.0 + (0.08 * t / _dur)

                img_clip = safe_resize(img_clip, zoom_func=make_zoom)

                clips.append(img_clip)

            video = concatenate_videoclips(clips, method="compose")

            # Subtitles
            subtitle_entries = []
            if _srt_has_entries(srt_path):
                subtitle_entries = parse_srt(srt_path)

            if subtitle_entries:
                font_path = get_system_font()
                try:
                    font = (
                        ImageFont.truetype(font_path, 52) if font_path else ImageFont.load_default()
                    )
                except Exception as e:
                    logger.debug("Failed to load font %s, using default: %s", font_path, e)
                    font = ImageFont.load_default()

                subtitle_clips = []
                for start, end, text in subtitle_entries:
                    duration = end - start
                    if duration <= 0:
                        continue

                    max_chars = 45
                    lines = textwrap.wrap(text, width=max_chars)

                    dummy_img = Image.new("RGBA", (1, 1))
                    draw = ImageDraw.Draw(dummy_img)
                    line_heights = []
                    line_widths = []
                    for line in lines:
                        bbox = draw.textbbox((0, 0), line, font=font)
                        line_widths.append(bbox[2] - bbox[0])
                        line_heights.append(bbox[3] - bbox[1])

                    padding = 20
                    text_width = max(line_widths) if line_widths else 100
                    text_height = sum(line_heights) + (len(lines) - 1) * 10 if line_heights else 50

                    img_width = text_width + padding * 2
                    img_height = text_height + padding * 2

                    sub_img = Image.new("RGBA", (img_width, img_height), (0, 0, 0, 180))
                    draw = ImageDraw.Draw(sub_img)

                    y_offset = padding
                    for i, line in enumerate(lines):
                        x_offset = (img_width - line_widths[i]) // 2
                        draw.text((x_offset, y_offset), line, font=font, fill=(255, 255, 255, 255))
                        y_offset += line_heights[i] + 10

                    sub_array = np.array(sub_img)

                    sub_clip = ImageClip(sub_array)
                    sub_clip = apply_duration(sub_clip, duration)
                    sub_clip = apply_start(sub_clip, start)
                    sub_clip = apply_position(sub_clip, ("center", target_h - img_height - 50))

                    subtitle_clips.append(sub_clip)

                if subtitle_clips:
                    video = CompositeVideoClip([video] + subtitle_clips)

            # Resolve music tracks queue -> single prepared file
            if bg_music_tracks and len(bg_music_tracks) > 0:
                _prepared = prepare_music_track(bg_music_tracks, total_duration, self.output_dir)
                if _prepared:
                    bg_music_path = _prepared

            # Audio
            bg_audio_final = None
            if bg_music_path and os.path.exists(bg_music_path):
                try:
                    bg_music = AudioFileClip(bg_music_path)
                    if (
                        hasattr(bg_music, "duration")
                        and bg_music.duration
                        and bg_music.duration < total_duration
                    ):
                        # Loop not easy in MoviePy robustly without fx. Skip complex loop for now or repeat list
                        pass

                    bg_music = safe_subclip(bg_music, 0, total_duration)
                    bg_music = safe_volume(bg_music, float(bg_music_vol))
                    bg_music = apply_duration(bg_music, total_duration)

                    bg_audio_final = CompositeAudioClip([audio_clip, bg_music])
                except Exception as e:
                    logger.warning("BG Music Error: %s", e)
                    bg_audio_final = audio_clip
            else:
                bg_audio_final = audio_clip

            video = safe_set_audio(video, bg_audio_final)

            out_path = os.path.join(self.output_dir, output_filename)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)

            video.write_videofile(out_path, fps=24, codec="libx264", audio_codec="aac", logger=None)

            logger.info("Video created (MoviePy): %s", out_path)

            # Cleanup prepared music temp file
            if bg_music_tracks and bg_music_path and "music_prepared" in bg_music_path:
                try:
                    os.remove(bg_music_path)
                    logger.debug("Cleaned up temp music: %s", bg_music_path)
                except OSError:
                    pass

            return out_path

        except Exception as e:
            logger.warning("MoviePy Error: %s", e, exc_info=True)
            raise e

    # --- NEW SYNC METHODS ---

    def get_audio_duration(self, path):
        """Get exact duration of audio file using ffprobe, with ffmpeg -i fallback."""
        try:
            cmd = [
                self.ffprobe_exe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                path,
            ]
            startupinfo = None
            if os.name == "nt":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                startupinfo=startupinfo,
                timeout=10,
            )
            if result.returncode == 0:
                val = float(result.stdout.strip())
                if val > 0:
                    return val
        except Exception as e:
            logger.debug("ffprobe get_audio_duration failed for %s: %s", path, e)

        # Fallback: ffmpeg -i
        dur = _get_duration_via_ffmpeg(path)
        if dur is not None and dur > 0:
            return dur

        logger.warning("get_audio_duration failed for %s, using fallback 5.0s", path)
        return 5.0  # Fallback

    def _render_image_scene_inline(
        self,
        image_path,
        audio_path,
        clip_out,
        target_w,
        target_h,
        target_fps,
        target_audio_br,
        enc_args,
        ken_burns=True,
        fade=False,
    ):
        """Render an image+audio scene to MP4 in a SINGLE ffmpeg pass.

        Used by assemble_video_scenes when a scene has no video clip (VEO
        animation failed). Produces output with EXACTLY the same video/audio
        params as VEO scene clips, so concat is seamless and A/V PTS don't drift.

        Returns True on success.
        """
        _has_audio = (
            audio_path and os.path.exists(audio_path) and os.path.getsize(audio_path) >= 1024
        )
        if _has_audio:
            _test_dur = _get_duration_via_ffmpeg(audio_path)
            if _test_dur is None or _test_dur <= 0:
                logger.warning(
                    "Image scene: audio unreadable, skipping audio: %s",
                    os.path.basename(audio_path),
                )
                _has_audio = False

        if _has_audio:
            duration = self.get_audio_duration(audio_path) or 5.0
        else:
            duration = 5.0
        if duration <= 0.5:
            duration = 5.0

        fps = int(target_fps) if isinstance(target_fps, str) else int(target_fps)

        if ken_burns:
            ss_w, ss_h = target_w * 4, target_h * 4
            zp_w, zp_h = target_w * 2, target_h * 2
            vf = (
                f"scale={ss_w}:{ss_h}:force_original_aspect_ratio=increase,"
                f"crop={ss_w}:{ss_h},"
                f"zoompan=z='min(zoom+0.0005,1.15)':d={int(duration * fps) + fps}:"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={zp_w}x{zp_h}:fps={fps},"
                f"scale={target_w}:{target_h}"
            )
        else:
            vf = (
                f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h}"
            )

        if fade and duration > 1.2:
            vf += f",fade=t=in:st=0:d=0.5,fade=t=out:st={duration - 0.5:.2f}:d=0.5"

        def _build_cmd(video_encoder_args, extra_video_opts=None):
            cmd = [
                self.ffmpeg_exe,
                "-y",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "warning",
                "-loop",
                "1",
                "-i",
                image_path,
            ]
            if _has_audio:
                cmd.extend(["-i", audio_path])
            else:
                cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"])
            cmd.extend(
                [
                    "-vf",
                    vf,
                    "-map",
                    "0:v",
                    "-map",
                    "1:a",
                    *video_encoder_args,
                ]
            )
            if extra_video_opts:
                cmd.extend(extra_video_opts)
            cmd.extend(
                [
                    "-pix_fmt",
                    "yuv420p",
                    "-r",
                    str(fps),
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",  # force stereo (mono edge-tts → stereo concat)
                    "-b:a",
                    target_audio_br,
                    "-avoid_negative_ts",
                    "make_zero",
                    "-t",
                    f"{duration:.3f}",
                    "-shortest",
                    clip_out,
                ]
            )
            return cmd

        # Try active encoder first (may be GPU)
        extra = ["-tune", "stillimage"] if self.active_encoder == "libx264" else None
        cmd = _build_cmd(enc_args, extra)
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore"
            )
            if (
                res.returncode == 0
                and os.path.exists(clip_out)
                and os.path.getsize(clip_out) > 1024
            ):
                logger.info(
                    "Image scene rendered inline: %s (dur=%.2fs)",
                    os.path.basename(clip_out),
                    duration,
                )
                return True
            logger.warning(
                "Image scene inline render failed (%s): %s",
                self.active_encoder,
                (res.stderr or "")[:300],
            )
        except Exception as e:
            logger.warning("Image scene inline render exception: %s", e)

        # CPU fallback with libx264 + tune stillimage
        if self.active_encoder != "libx264":
            cpu_args = ["-c:v", "libx264", "-preset", "medium", "-crf", "20"]
            cmd_cpu = _build_cmd(cpu_args, ["-tune", "stillimage"])
            try:
                res2 = subprocess.run(
                    cmd_cpu,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                )
                if (
                    res2.returncode == 0
                    and os.path.exists(clip_out)
                    and os.path.getsize(clip_out) > 1024
                ):
                    logger.info(
                        "Image scene rendered inline (CPU fallback): %s",
                        os.path.basename(clip_out),
                    )
                    return True
                logger.warning(
                    "Image scene inline CPU fallback failed: %s",
                    (res2.stderr or "")[:300],
                )
            except Exception as e:
                logger.warning("Image scene CPU fallback exception: %s", e)

        return False

    def create_scene_clip(
        self,
        image_path,
        audio_path,
        output_path,
        ken_burns=True,
        fade=False,
        quality_key=None,
        aspect_ratio="16:9",
        no_audio_duration=5.0,
    ):
        """Create a single sync clip: Image + Audio + Optional Effects.
        If audio_path is None, creates a silent clip of no_audio_duration seconds."""
        _has_audio = (
            audio_path
            and os.path.exists(audio_path)
            and os.path.getsize(audio_path) >= 1024  # <1KB = битый файл
        )
        # Доп. проверка: ffprobe/ffmpeg должен уметь прочитать файл (защита от битых MP3)
        if _has_audio:
            _test_dur = _get_duration_via_ffmpeg(audio_path)
            if _test_dur is None or _test_dur <= 0:
                logger.warning(
                    "Audio unreadable (corrupt MP3?), skipping: %s",
                    os.path.basename(audio_path),
                )
                _has_audio = False
        duration = self.get_audio_duration(audio_path) if _has_audio else no_audio_duration
        q = self._get_quality(quality_key)
        fps = q["fps"]
        # Determine target resolution from aspect ratio
        if "9:16" in aspect_ratio:
            target_w, target_h = 1080, 1920
        else:
            target_w, target_h = 1920, 1080

        # Super-sampling dimensions (4x target for smooth zoom, 2x for zoompan output)
        ss_w, ss_h = target_w * 4, target_h * 4
        zp_w, zp_h = target_w * 2, target_h * 2
        if ken_burns:
            # SUPER-SAMPLING PIPELINE (The "Glassy Smooth" Fix)
            # 1. Scale Input to 4x target
            # 2. Zoompan outputs 2x target - This averaging reduces aliasing
            # 3. Final Scale to target resolution
            vf_effect = (
                f"scale={ss_w}:{ss_h}:force_original_aspect_ratio=increase,"
                f"crop={ss_w}:{ss_h},"
                f"zoompan=z='min(zoom+0.0005,1.15)':d={int(duration * fps) + fps}:"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={zp_w}x{zp_h}:fps={fps},"
                f"scale={target_w}:{target_h}"
            )
        else:
            # Static Image (Downscale directly to target resolution)
            vf_effect = f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h}"

        vf = vf_effect  # Base is now included in effect chain logic

        # Fade Effect (Dip to Black)
        if fade:
            # Fade IN (0.5s) and Fade OUT (0.5s)
            vf += f",fade=t=in:st=0:d=0.5,fade=t=out:st={duration - 0.5}:d=0.5"

        enc_args = self._enc_args(quality_key)

        cmd = [
            self.ffmpeg_exe,
            "-y",
            "-loop",
            "1",
            "-i",
            image_path,
        ]
        if _has_audio:
            cmd.extend(["-i", audio_path])
        else:
            # Generate silent audio track (duration limited by -t below)
            cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"])

        cmd.extend(["-vf", vf, *enc_args])

        # Add stillimage tuning for libx264 only
        if self.active_encoder == "libx264":
            cmd.extend(["-tune", "stillimage"])

        cmd.extend(
            [
                "-c:a",
                "aac",
                "-ar",
                "44100",
                "-ac",
                "2",  # force stereo: edge-tts is mono, must match stereo concat
                "-b:a",
                q["audio_bitrate"],
                "-shortest",
                "-t",
                str(duration),
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(fps),
                output_path,
            ]
        )

        startupinfo = None
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        try:
            logger.debug("Running [%s] command: %s", quality_key or "standard", " ".join(cmd))
            subprocess.run(cmd, startupinfo=startupinfo, check=True)
        except subprocess.CalledProcessError as e:
            # Fallback for ANY error (ancient ffmpeg, driver issue, etc)
            logger.warning("Encoder failed: %s", e)

            if self.active_encoder != "libx264":
                logger.info("Retrying with CPU (libx264)...")
                # Rebuild command for CPU
                cmd = [
                    self.ffmpeg_exe,
                    "-y",
                    "-loop",
                    "1",
                    "-i",
                    image_path,
                ]
                if _has_audio:
                    cmd.extend(["-i", audio_path])
                else:
                    cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"])
                cmd.extend(
                    [
                        "-vf",
                        vf,
                        "-c:v",
                        "libx264",
                        "-preset",
                        q["preset_cpu"],
                        "-crf",
                        str(q["crf"]),
                        "-tune",
                        "stillimage",
                        "-c:a",
                        "aac",
                        "-ar",
                        "44100",
                        "-ac",
                        "2",  # force stereo (mono edge-tts → stereo concat)
                        "-b:a",
                        q["audio_bitrate"],
                        "-shortest",
                        "-t",
                        str(duration),
                        "-pix_fmt",
                        "yuv420p",
                        "-r",
                        str(fps),
                        output_path,
                    ]
                )
                logger.debug("Running Fallback CPU command: %s", " ".join(cmd))
                subprocess.run(cmd, startupinfo=startupinfo, check=True)
            else:
                raise e  # Already tried CPU, fail for real

    def smart_split_audio(self, audio_path, num_scenes, output_dir):
        """
        Split a single long audio file into `num_scenes` chunks based on silence using Adaptive Param Search.
        Guarantees exact number of chunks or merges/splits to fit.
        """
        try:
            from pydub import AudioSegment, silence
        except ImportError:
            return [audio_path] * num_scenes  # Fallback if no pydub

        try:
            logger.info("Smart Splitting Audio (%d scenes)...", num_scenes)
            audio = AudioSegment.from_file(audio_path)

            # Param Grid: (min_silence_len_ms, silence_thresh_dB)
            # We try stricter first, then looser.
            attempts = [
                (1000, -40),  # Standard
                (700, -35),  # Sensitive
                (500, -30),  # Very Sensitive
                (250, -25),  # Desperate
            ]

            best_chunks = []

            for attempt_idx, (min_len, thresh) in enumerate(attempts):
                chunks = silence.split_on_silence(
                    audio, min_silence_len=min_len, silence_thresh=thresh, keep_silence=200
                )
                logger.debug(
                    "Attempt %d (%dms, %ddB): Found %d segments",
                    attempt_idx + 1,
                    min_len,
                    thresh,
                    len(chunks),
                )

                if len(chunks) == num_scenes:
                    best_chunks = chunks
                    logger.debug("Perfect match for audio split!")
                    break

                # If we have at least enough chunks, we can merge.
                # If we have too few, we must try looser settings to find MORE splits.
                if len(chunks) >= num_scenes:
                    best_chunks = chunks
                    # We prefer slightly more chunks than needed (can merge) over too few (can't create info)
                    if len(chunks) < (len(best_chunks) if best_chunks else 999):
                        best_chunks = chunks
                    # But if we found exact match, we broke above.

            # Use best attempt
            chunks = best_chunks if best_chunks else [audio]

            # ---------------------------------------------------------
            # FORCED RECONCILIATION
            # ---------------------------------------------------------

            # Case 1: Too FEW chunks despite best efforts -> Force Split by Duration
            if len(chunks) < num_scenes:
                logger.warning(
                    "Still too few chunks (%d vs %d). Forcing duration split.",
                    len(chunks),
                    num_scenes,
                )
                chunks = []
                chunk_len = len(audio) / num_scenes
                for i in range(num_scenes):
                    start = i * chunk_len
                    end = (i + 1) * chunk_len
                    chunks.append(audio[start:end])

            # Case 2: Too MANY chunks -> Merge smallest
            elif len(chunks) > num_scenes:
                logger.warning(
                    "Too many chunks (%d vs %d). Merging extras.", len(chunks), num_scenes
                )
                # Simple merge: append extras to the last one (or merge short ones?)
                # Simplest for narration: merge last ones.
                # Or re-join and split by duration? No, silence split is semantically better.
                while len(chunks) > num_scenes:
                    # Merge the two shortest adjacent chunks? No, just merge last two.
                    chunks[-2] = chunks[-2] + chunks[-1]
                    chunks.pop()

            # Save
            final_files = []
            for i, chunk in enumerate(chunks):
                p = os.path.join(output_dir, f"split_{i}.mp3")
                chunk.export(p, format="mp3")
                final_files.append(p)

            return final_files

        except Exception as e:
            logger.warning("Split Error: %s", e, exc_info=True)
            return [audio_path] * num_scenes  # Fallback

    def assemble_sync_video(
        self,
        image_paths,
        audio_paths,
        output_path,
        srt_path=None,
        ken_burns=True,
        fade_transitions=False,
        bg_music_path=None,
        bg_music_vol=0.1,
        bg_music_tracks=None,
        subs_style="default",
        subtitle_settings=None,
        quality_key=None,
        progress_callback=None,
        aspect_ratio="16:9",
        word_timestamps=None,
        accent=False,
    ):
        """Assemble video by creating synced clips for each image-audio pair.
        If audio_paths is None, creates silent 5-second clips per image."""
        _no_tts = audio_paths is None or len(audio_paths) == 0
        if _no_tts:
            audio_paths = [None] * len(image_paths)
        elif len(image_paths) != len(audio_paths):
            logger.warning("Count mismatch Img=%d Audio=%d", len(image_paths), len(audio_paths))
            m = min(len(image_paths), len(audio_paths))
            image_paths = image_paths[:m]
            audio_paths = audio_paths[:m]

        temp_dir = os.path.join(self.output_dir, "temp_clips")
        os.makedirs(temp_dir, exist_ok=True)

        clip_paths = []
        try:
            # 1. Create individual clips
            total_scenes = len(image_paths)
            for i, (img, aud) in enumerate(zip(image_paths, audio_paths, strict=False)):
                clip_out = os.path.join(temp_dir, f"scene_{i}.mp4")
                logger.info(
                    "Processing scene %d/%d%s...",
                    i + 1,
                    total_scenes,
                    "  (no audio)" if not aud else "",
                )
                if progress_callback:
                    pct = int((i / total_scenes) * 60)
                    progress_callback(pct, f"Сцена {i + 1}/{total_scenes}...")
                try:
                    self.create_scene_clip(
                        img,
                        aud,
                        clip_out,
                        ken_burns=ken_burns,
                        fade=fade_transitions,
                        quality_key=quality_key,
                        aspect_ratio=aspect_ratio,
                    )
                    # Validate clip: must exist and be > 1KB
                    if os.path.isfile(clip_out) and os.path.getsize(clip_out) > 1024:
                        clip_paths.append(clip_out)
                    else:
                        logger.warning(
                            "Clip %d: file missing or too small (%s bytes), skipping",
                            i,
                            os.path.getsize(clip_out) if os.path.isfile(clip_out) else "N/A",
                        )
                except Exception as e:
                    logger.warning("Error creating clip %d: %s", i, e)

            if not clip_paths:
                raise RuntimeError("No valid clips created — cannot assemble video")

            logger.info("Valid clips: %d / %d", len(clip_paths), total_scenes)

            # 2. Concat
            concat_list = os.path.join(temp_dir, "concat.txt")
            with open(concat_list, "w", encoding="utf-8") as f:
                for p in clip_paths:
                    # Write with ACTUAL newline \n, not escaped \\n
                    f.write(f"file '{p.replace(os.sep, '/')}'\n")

            logger.info("Concatenating %d clips...", len(clip_paths))
            if progress_callback:
                progress_callback(62, "Склейка клипов...")

            startupinfo = None
            if os.name == "nt":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            # Try 1: -c copy (video + audio) — без перекодирования, без PTS drift.
            # Клипы уже нормализованы до AAC 44100Hz в per-scene шаге.
            cmd = [
                self.ffmpeg_exe,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                concat_list,
                "-c",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
                output_path,
            ]

            res = subprocess.run(
                cmd,
                startupinfo=startupinfo,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
            )
            if res.returncode != 0:
                logger.warning(
                    "Concat -c copy failed (rc=%s): %s", res.returncode, res.stderr[:500]
                )
                # Try 2: video copy + audio re-encode (handles mismatched sample rates)
                logger.info("Retrying concat with audio re-encode...")
                if progress_callback:
                    progress_callback(63, "Перекодирование клипов...")

                _enc = self.active_encoder
                _preset_map = {
                    "h264_nvenc": ["-preset", "p4"],
                    "hevc_nvenc": ["-preset", "p4"],
                }
                _preset = _preset_map.get(_enc, ["-preset", "medium"])

                cmd2 = [
                    self.ffmpeg_exe,
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    concat_list,
                    "-c:v",
                    _enc,
                    *_preset,
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-ar",
                    "44100",
                    "-b:a",
                    "192k",
                    "-avoid_negative_ts",
                    "make_zero",
                    output_path,
                ]
                res2 = subprocess.run(
                    cmd2,
                    startupinfo=startupinfo,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                )
                if res2.returncode != 0:
                    logger.error(
                        "Concat re-encode also failed (rc=%s): %s",
                        res2.returncode,
                        res2.stderr[:500],
                    )
                    raise subprocess.CalledProcessError(
                        res2.returncode, cmd2, res2.stdout, res2.stderr
                    )

            logger.info("Sync assembly complete (base): %s", output_path)

            if progress_callback:
                progress_callback(70, "Склейка завершена")

            # Resolve music tracks queue -> single prepared file
            if bg_music_tracks and len(bg_music_tracks) > 0:
                _vid_dur = _get_audio_duration(output_path)
                _prepared = prepare_music_track(
                    bg_music_tracks, _vid_dur, os.path.dirname(output_path)
                )
                if _prepared:
                    bg_music_path = _prepared

            # 2.5 Mix Background Music (Optional)
            if bg_music_path and os.path.exists(bg_music_path):
                if progress_callback:
                    progress_callback(72, "Наложение музыки...")
                logger.info("Mixing background music: %s (Vol: %s)", bg_music_path, bg_music_vol)

                temp_nomusic = output_path + "_nomusic.mp4"
                # Retry move — on Windows FFmpeg may still hold the file handle
                for _attempt in range(10):
                    try:
                        shutil.move(output_path, temp_nomusic)
                        break
                    except PermissionError:
                        if _attempt < 9:
                            import time as _t

                            _t.sleep(1)
                        else:
                            raise

                vol = float(bg_music_vol) if bg_music_vol else 0.1

                # Get video duration first to limit music
                video_dur = 0.0
                try:
                    probe_cmd = [
                        self.ffprobe_exe,
                        "-v",
                        "error",
                        "-show_entries",
                        "format=duration",
                        "-of",
                        "default=noprint_wrappers=1:nokey=1",
                        temp_nomusic,
                    ]
                    res = subprocess.run(
                        probe_cmd,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="ignore",
                        startupinfo=startupinfo,
                    )
                    if res.returncode == 0:
                        video_dur = float(res.stdout.strip())
                except Exception as e:
                    logger.debug("ffprobe duration for music mix failed: %s", e)
                if video_dur <= 0:
                    dur = _get_duration_via_ffmpeg(temp_nomusic)
                    video_dur = dur if dur and dur > 0 else 600  # Fallback

                _music_input = (
                    ["-i", bg_music_path]
                    if bg_music_tracks and len(bg_music_tracks) > 0
                    else ["-stream_loop", "-1", "-i", bg_music_path]
                )
                cmd_mix = [
                    self.ffmpeg_exe,
                    "-y",
                    "-i",
                    temp_nomusic,
                    *_music_input,
                    "-filter_complex",
                    f"[1:a]volume={vol}[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2",
                    "-c:v",
                    "copy",  # Copy video stream, re-encode audio
                    "-t",
                    str(video_dur),
                    output_path,
                ]

                logger.debug("Music Mix Command: %s", " ".join(cmd_mix))
                try:
                    subprocess.run(cmd_mix, startupinfo=startupinfo, check=True)
                    try:
                        os.remove(temp_nomusic)
                    except Exception:
                        pass
                except subprocess.CalledProcessError as _mix_err:
                    logger.warning("Music mixing failed: %s", _mix_err)
                    logger.info("Continuing without music...")
                    # Restore video without music
                    if os.path.exists(temp_nomusic):
                        shutil.move(temp_nomusic, output_path)

            # 3. Burn Subtitles (Optional)
            if _srt_has_entries(srt_path):
                if progress_callback:
                    progress_callback(85, "Вшивка субтитров...")
                logger.info("Adding subtitles from %s...", srt_path)

                # We need a temp file for the input to avoid overwrite conflict
                temp_in = output_path + "_temp.mp4"
                # Retry move — on Windows FFmpeg may still hold the file handle
                for _attempt in range(10):
                    try:
                        shutil.move(output_path, temp_in)
                        break
                    except PermissionError:
                        if _attempt < 9:
                            import time as _t

                            _t.sleep(1)
                        else:
                            raise

                output_dir = os.path.dirname(os.path.abspath(output_path))

                # Convert SRT to ASS format with embedded styles (no force_style needed!)
                # This works WITHOUT libass support in FFmpeg
                local_ass_name = "temp_subs.ass"
                local_ass_path = os.path.join(output_dir, local_ass_name)

                # Use custom settings if provided, otherwise use style mode
                # Determine target resolution from aspect ratio
                _ar_w = 1080 if "9:16" in aspect_ratio else 1920
                _ar_h = 1920 if "9:16" in aspect_ratio else 1080
                conversion_success = convert_srt_to_ass(
                    srt_path,
                    local_ass_path,
                    subs_style,
                    custom_settings=subtitle_settings,
                    target_w=_ar_w,
                    target_h=_ar_h,
                    word_timestamps=word_timestamps,
                    accent=accent,
                )

                if conversion_success:
                    # Use abspath for inputs because we are changing CWD
                    abs_temp_in = os.path.abspath(temp_in)
                    abs_output_path = os.path.abspath(output_path)

                    # Simple subtitles filter - ASS file contains all styling!
                    # No force_style needed, no libass required
                    _esc_ass = _ffmpeg_escape_path(local_ass_path)
                    subtitle_filter_str = f"subtitles={_esc_ass}"

                    _sub_enc_args = self._enc_args(quality_key)
                    cmd_subs = [
                        self.ffmpeg_exe,
                        "-y",
                        "-i",
                        abs_temp_in,
                        "-vf",
                        subtitle_filter_str,
                        *_sub_enc_args,
                        "-c:a",
                        "copy",
                        abs_output_path,
                    ]

                    logger.info("Burning ASS subtitles (no force_style needed)...")

                    try:
                        # Run with CWD set to output directory so filename-only works
                        subprocess.run(
                            cmd_subs, startupinfo=startupinfo, check=True, cwd=output_dir
                        )
                        logger.info("Subtitles added successfully!")

                        # Clean temp files
                        try:
                            os.remove(temp_in)
                            if os.path.exists(local_ass_path):
                                os.remove(local_ass_path)
                        except Exception:
                            pass

                    except subprocess.CalledProcessError as e:
                        # FALLBACK: If subtitle burning fails, restore video without subtitles
                        logger.warning("Subtitle burning failed: %s", e)
                        logger.info("Continuing without subtitles...")

                        # Restore original video
                        if os.path.exists(temp_in):
                            shutil.move(temp_in, output_path)

                        # Clean up
                        try:
                            if os.path.exists(local_ass_path):
                                os.remove(local_ass_path)
                        except Exception:
                            pass
                else:
                    # Conversion failed, restore video without subtitles
                    logger.warning("SRT to ASS conversion failed")
                    logger.info("Continuing without subtitles...")
                    if os.path.exists(temp_in):
                        shutil.move(temp_in, output_path)

            if progress_callback:
                progress_callback(98, "Финализация...")
            logger.info("Final Video Ready: %s", output_path)

            # Cleanup prepared music temp file
            if bg_music_tracks and bg_music_path and "music_prepared" in bg_music_path:
                try:
                    os.remove(bg_music_path)
                    logger.debug("Cleaned up temp music: %s", bg_music_path)
                except OSError:
                    pass

        except Exception as e:
            logger.warning("Assembly Error: %s", e)
            raise
        finally:
            try:
                shutil.rmtree(temp_dir)
            except Exception as e:
                logger.debug("Temp dir cleanup failed: %s", e)
