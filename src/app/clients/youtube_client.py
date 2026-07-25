"""
YouTube Client - Extracts transcripts from YouTube videos
Supports youtube_transcript_api with yt-dlp fallback for blocked IPs.
Both methods support cookies.txt for authentication bypass.
Also provides video download (first minute) and frame extraction for clone wizard.
"""

import http.cookiejar
import logging
import os
import re
import subprocess
import sys
import tempfile

import requests

logger = logging.getLogger("goldwork.youtube_client")

# Try to import the API
try:
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import (
        IpBlocked,
        NoTranscriptFound,
        RequestBlocked,
        TranscriptsDisabled,
    )

    HAS_YT_API = True
except ImportError:
    HAS_YT_API = False
    TranscriptsDisabled = None
    NoTranscriptFound = None
    IpBlocked = None
    RequestBlocked = None

# Try to import yt-dlp Python library
try:
    import yt_dlp

    HAS_YTDLP = True
except ImportError:
    HAS_YTDLP = False


def _resolve_ffmpeg_dir() -> str | None:
    """Find directory containing ffmpeg (and ideally ffprobe).

    Search order:
    1. shutil.which("ffmpeg") — system PATH
    2. GoldWorkStudio data dir (downloaded by auto_repair)
    3. imageio_ffmpeg bundled binary
    Returns directory path or None.
    """
    import shutil

    # 1. System PATH
    path = shutil.which("ffmpeg")
    if path:
        return os.path.dirname(path)

    # 2. GoldWorkStudio data dir (auto_repair downloads here)
    if sys.platform == "win32":
        data_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "GoldWorkStudio", "ffmpeg")
        candidate = os.path.join(data_dir, "ffmpeg.exe")
    elif sys.platform == "darwin":
        data_dir = os.path.join(
            os.path.expanduser("~"),
            "Library",
            "Application Support",
            "GoldWorkStudio",
            "ffmpeg",
        )
        candidate = os.path.join(data_dir, "ffmpeg")
    else:
        data_dir = ""
        candidate = ""
    if candidate and os.path.isfile(candidate):
        return data_dir

    # 3. imageio_ffmpeg (may have versioned binary name)
    try:
        import imageio_ffmpeg

        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        if ffmpeg_exe and os.path.isfile(ffmpeg_exe):
            return os.path.dirname(ffmpeg_exe)
    except Exception:
        pass

    return None


def _resolve_ffmpeg_exe(tool: str = "ffmpeg") -> str:
    """Resolve path to ffmpeg or ffprobe binary.

    Args:
        tool: "ffmpeg" or "ffprobe"

    Returns:
        Full path to binary, or just the tool name as fallback (for PATH lookup).

    Search order:
    1. System PATH (shutil.which)
    2. macOS .app bundle: Contents/Frameworks/ffmpeg/
    3. GoldWorkStudio data dir (auto_repair downloads here)
    4. imageio_ffmpeg bundled binary (check ffprobe next to it)
    5. macOS Homebrew common paths
    """
    import shutil

    ext = ".exe" if sys.platform == "win32" else ""

    # 1. System PATH
    path = shutil.which(tool)
    if path:
        return path

    # 2. macOS: bundled ffmpeg in .app (Contents/Frameworks/ffmpeg/)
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
            os.path.expanduser("~"),
            "Library",
            "Application Support",
            "GoldWorkStudio",
            "ffmpeg",
        )
        candidate = os.path.join(data_dir, tool)
    else:
        candidate = ""
    if candidate and os.path.isfile(candidate):
        return candidate

    # 4. imageio_ffmpeg — has ffmpeg binary, check for ffprobe next to it
    try:
        import imageio_ffmpeg

        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        if ffmpeg_exe and os.path.isfile(ffmpeg_exe):
            if tool == "ffmpeg":
                return ffmpeg_exe
            # For ffprobe: check same directory
            ffmpeg_dir = os.path.dirname(ffmpeg_exe)
            probe_candidate = os.path.join(ffmpeg_dir, "ffprobe" + ext)
            if os.path.isfile(probe_candidate):
                return probe_candidate
    except Exception:
        pass

    # 5. macOS: common Homebrew paths
    if sys.platform == "darwin":
        for brew_path in [
            f"/opt/homebrew/bin/{tool}",
            f"/usr/local/bin/{tool}",
        ]:
            if os.path.isfile(brew_path):
                return brew_path

    # 6. For ffprobe: try constructing path from resolved ffmpeg location
    if tool == "ffprobe":
        ffmpeg_path = _resolve_ffmpeg_exe("ffmpeg")
        if ffmpeg_path and ffmpeg_path != "ffmpeg":
            ffmpeg_dir = os.path.dirname(ffmpeg_path)
            probe_candidate = os.path.join(ffmpeg_dir, "ffprobe" + ext)
            if os.path.isfile(probe_candidate):
                return probe_candidate

    return tool  # fallback — let subprocess try PATH


def _get_duration_via_ffmpeg(video_path: str) -> float | None:
    """Get video duration using ffmpeg -i (fallback when ffprobe is missing).

    ffmpeg prints duration to stderr when given -i without an output file.
    Returns duration in seconds, or None on failure.
    """
    ffmpeg_exe = _resolve_ffmpeg_exe("ffmpeg")
    try:
        result = subprocess.run(
            [ffmpeg_exe, "-i", video_path],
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
    except Exception as exc:
        logger.debug("_get_duration_via_ffmpeg failed: %s", exc)
    return None


def _find_ytdlp_exe():
    """Find yt-dlp executable. Checks PATH, common locations, Python -m fallback."""
    import shutil

    # 1. System PATH
    found = shutil.which("yt-dlp")
    if found:
        return [found]

    # 2. Common install locations
    common = []
    if sys.platform == "darwin":
        common = [
            os.path.expanduser("~/Library/Python/3.11/bin/yt-dlp"),
            os.path.expanduser("~/Library/Python/3.12/bin/yt-dlp"),
            os.path.expanduser("~/Library/Python/3.13/bin/yt-dlp"),
            os.path.expanduser("~/Library/Python/3.14/bin/yt-dlp"),
            "/usr/local/bin/yt-dlp",
            "/opt/homebrew/bin/yt-dlp",
        ]
    else:
        # Windows
        for py_dir in [
            os.path.expanduser("~\\AppData\\Local\\Programs\\Python"),
            os.path.expanduser("~\\AppData\\Roaming\\Python"),
        ]:
            if os.path.isdir(py_dir):
                for d in os.listdir(py_dir):
                    common.append(os.path.join(py_dir, d, "Scripts", "yt-dlp.exe"))
        local_bin = os.path.expanduser("~\\.local\\bin\\yt-dlp.exe")
        common.append(local_bin)

    for p in common:
        if os.path.isfile(p):
            return [p]

    # 3. Try system Python -m yt_dlp (not bundled Python)
    for py in ["python3", "python"]:
        py_path = shutil.which(py)
        if py_path:
            try:
                r = subprocess.run(
                    [py_path, "-m", "yt_dlp", "--version"],
                    capture_output=True,
                    timeout=5,
                )
                if r.returncode == 0:
                    return [py_path, "-m", "yt_dlp"]
            except Exception:
                pass

    return None


class YouTubeClient:
    """Client for fetching YouTube video transcripts"""

    def __init__(self, proxy_url=None, cookies_path=None):
        self.proxy_url = proxy_url
        self.cookies_path = cookies_path

        # Auto-detect cookies file if not specified
        if not self.cookies_path:
            self._auto_detect_cookies()

        if self.cookies_path:
            print(f"   🍪 YouTube cookies: {self.cookies_path}")

    def _auto_detect_cookies(self):
        """Try to find cookies.txt in common locations"""

        candidates = []

        # DATA_DIR/youtube_cookies.txt (cross-platform)
        if sys.platform == "darwin":
            data_dir = os.path.join(
                os.path.expanduser("~"),
                "Library",
                "Application Support",
                "GoldWorkStudio",
            )
        else:
            data_dir = os.path.join(os.path.expanduser("~"), "AppData", "Local", "GoldWorkStudio")
        candidates.append(os.path.join(data_dir, "youtube_cookies.txt"))

        # Next to the executable / script
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates.append(os.path.join(script_dir, "youtube_cookies.txt"))

        # User home
        candidates.append(os.path.join(os.path.expanduser("~"), "youtube_cookies.txt"))

        for path in candidates:
            if os.path.isfile(path):
                self.cookies_path = path
                return

    def _export_chrome_youtube_cookies(self) -> str | None:
        """Export YouTube cookies from Chrome profiles to a temp Netscape cookies.txt.

        Uses chrome_cookie_reader to read cookies from the user's Chrome browser.
        Returns path to temp cookies file, or None if no cookies found.
        """
        try:
            import platform
            import shutil
            import sqlite3

            from chrome_cookie_reader import (
                _decrypt_value,
                _get_chrome_key_macos,
                _get_chrome_key_windows,
                _list_chrome_profiles,
            )

            system = platform.system()
            key = None
            if system == "Darwin":
                key = _get_chrome_key_macos()
            elif system == "Windows":
                key = _get_chrome_key_windows()

            profile_dbs = _list_chrome_profiles()
            if not profile_dbs:
                return None

            youtube_domains = [".youtube.com", ".google.com", ".googlevideo.com"]
            cookies_lines = ["# Netscape HTTP Cookie File\n"]

            for db_path in profile_dbs:
                tmp_db = tempfile.mktemp(suffix=".db")
                try:
                    shutil.copy2(db_path, tmp_db)
                    conn = sqlite3.connect(tmp_db)
                    cursor = conn.cursor()

                    domain_conditions = " OR ".join(
                        f"host_key LIKE '%{d}'" for d in youtube_domains
                    )
                    cursor.execute(
                        f"SELECT host_key, name, encrypted_value, value, path, is_secure, expires_utc "
                        f"FROM cookies WHERE {domain_conditions}"
                    )

                    for (
                        host_key,
                        name,
                        encrypted_value,
                        plain_value,
                        path,
                        is_secure,
                        expires_utc,
                    ) in cursor.fetchall():
                        value = _decrypt_value(encrypted_value, plain_value, system, key)
                        if not value:
                            continue
                        secure = "TRUE" if is_secure else "FALSE"
                        include_subdomains = "TRUE" if host_key.startswith(".") else "FALSE"
                        expiry = (
                            str(int(expires_utc / 1_000_000 - 11644473600)) if expires_utc else "0"
                        )
                        cookies_lines.append(
                            f"{host_key}\t{include_subdomains}\t{path}\t{secure}\t{expiry}\t{name}\t{value}\n"
                        )

                    conn.close()
                except Exception as e:
                    logger.debug("Failed to read cookies from %s: %s", db_path, e)
                finally:
                    try:
                        os.unlink(tmp_db)
                    except OSError:
                        pass

                if len(cookies_lines) > 1:
                    break  # Got cookies from first profile, enough

            if len(cookies_lines) <= 1:
                return None

            # Write to temp file
            fd, tmp_cookie_path = tempfile.mkstemp(suffix="_yt_cookies.txt", prefix="goldwork_")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.writelines(cookies_lines)

            logger.info(
                "Exported %d YouTube cookies from Chrome to %s",
                len(cookies_lines) - 1,
                tmp_cookie_path,
            )
            print(f"   🍪 Экспортировано {len(cookies_lines) - 1} куки YouTube из Chrome")
            return tmp_cookie_path

        except ImportError:
            logger.debug("chrome_cookie_reader not available for cookie export")
            return None
        except Exception as e:
            logger.warning("Failed to export Chrome YouTube cookies: %s", e)
            return None

    def _load_cookies_session(self):
        """Create requests.Session with cookies loaded from cookies.txt (Netscape format)"""
        if not self.cookies_path or not os.path.isfile(self.cookies_path):
            return None

        try:
            cj = http.cookiejar.MozillaCookieJar(self.cookies_path)
            cj.load(ignore_discard=True, ignore_expires=True)

            session = requests.Session()
            session.cookies = cj
            return session
        except Exception as e:
            print(f"   ⚠️ Ошибка загрузки cookies: {e}")
            return None

    def extract_video_id(self, url):
        """Extract video ID from various YouTube URL formats.

        Rejects playlist, channel, and user profile URLs to avoid
        false-positive matches on non-video pages.
        """
        # Reject non-video YouTube pages that may contain 11-char IDs
        if re.search(r"/playlist\?|/channel/|/@", url):
            return None

        patterns = [
            r"(?:v=|/)([0-9A-Za-z_-]{11}).*",
            r"(?:embed/)([0-9A-Za-z_-]{11})",
            r"(?:youtu\.be/)([0-9A-Za-z_-]{11})",
        ]
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        return None

    def get_transcript(self, url, language_codes=None):
        """
        Get transcript from YouTube video.
        Tries youtube_transcript_api first, then falls back to yt-dlp.
        Returns: (transcript_text, language_code) or (None, error_message)
        """
        if language_codes is None:
            language_codes = ["ru", "en"]
        # Attempt 1: youtube_transcript_api
        text, result = self._try_yt_api(url, language_codes)
        if text:
            return text, result

        api_error = result

        # Attempt 2: yt-dlp fallback (всегда пробуем — yt-dlp может достать авто-субтитры
        # даже когда youtube_transcript_api считает их отключёнными)
        logger.info("youtube_transcript_api не сработал (%s), пробуем yt-dlp...", api_error)
        text2, result2 = self._try_ytdlp(url, language_codes)
        if text2:
            return text2, result2

        # Attempt 3: yt-dlp CLI fallback (subtitleslangs=all для авто-субтитров)
        if api_error == "subtitles_disabled":
            logger.info("yt-dlp lib не сработал, пробуем CLI с --write-auto-sub...")
            text3, result3 = self._try_ytdlp_cli(url, language_codes)
            if text3:
                return text3, result3
            return None, (
                "Субтитры отключены для этого видео и авто-субтитры недоступны. "
                "Попробуйте видео с включёнными субтитрами."
            )

        if api_error == "ip_blocked":
            return None, (
                "YouTube заблокировал запрос с вашего IP. Смените VPN/прокси и попробуйте снова."
            )

        return None, f"Все методы не сработали. API: {api_error}. yt-dlp: {result2}"

    def _try_yt_api(self, url, language_codes):
        """Try fetching transcript via youtube_transcript_api"""
        if not HAS_YT_API:
            return None, "youtube-transcript-api not installed"

        video_id = self.extract_video_id(url)
        if not video_id:
            return None, "Invalid YouTube URL"

        try:
            # Build API instance — with cookies session if available
            cookies_session = self._load_cookies_session()
            if cookies_session:
                api = YouTubeTranscriptApi(http_client=cookies_session)
                method_label = "youtube_transcript_api (с cookies)"
            else:
                api = YouTubeTranscriptApi()
                method_label = "youtube_transcript_api"

            transcript = None
            used_lang = None

            # Try all requested languages at once first (API picks best match)
            try:
                transcript = api.fetch(video_id, languages=language_codes)
                used_lang = language_codes[0]
            except TranscriptsDisabled:
                logger.info("[YouTubeClient] Субтитры отключены для видео %s", video_id)
                return None, "subtitles_disabled"
            except (IpBlocked, RequestBlocked) as e:
                logger.warning("[YouTubeClient] IP/запрос заблокирован: %s", e)
                return None, "ip_blocked"
            except NoTranscriptFound:
                logger.info(
                    "[YouTubeClient] Транскрипт (%s) недоступен, пробую по одному...",
                    language_codes,
                )
                transcript = None
            except Exception as e:
                logger.info("[YouTubeClient] Транскрипт (%s) ошибка: %s", language_codes, e)
                transcript = None

            # Try each language individually
            if not transcript:
                for lang in language_codes:
                    try:
                        transcript = api.fetch(video_id, languages=[lang])
                        used_lang = lang
                        break
                    except TranscriptsDisabled:
                        return None, "subtitles_disabled"
                    except (IpBlocked, RequestBlocked):
                        return None, "ip_blocked"
                    except NoTranscriptFound:
                        logger.info("[YouTubeClient] Транскрипт (%s) недоступен", lang)
                        continue
                    except Exception as e:
                        logger.info("[YouTubeClient] Транскрипт (%s) недоступен: %s", lang, e)
                        continue

            # Fallback: list available transcripts and find best match
            if not transcript:
                try:
                    transcript_list = api.list(video_id)

                    # Try find_transcript with requested languages (searches both manual + auto)
                    try:
                        found = transcript_list.find_transcript(language_codes)
                        transcript = found.fetch()
                        used_lang = getattr(found, "language_code", "auto")
                        logger.info(
                            "[YouTubeClient] Fallback find_transcript: получен (%s)", used_lang
                        )
                    except Exception:
                        # Last resort: iterate ALL available transcripts
                        for t in transcript_list:
                            try:
                                transcript = t.fetch()
                                used_lang = getattr(t, "language_code", "auto")
                                logger.info(
                                    "[YouTubeClient] Fallback iterate: получен (%s)", used_lang
                                )
                                break
                            except Exception:
                                continue
                except TranscriptsDisabled:
                    return None, "subtitles_disabled"
                except (IpBlocked, RequestBlocked):
                    return None, "ip_blocked"
                except Exception as e:
                    return None, f"No transcript: {str(e)}"

            if not transcript:
                return None, "No transcript available"

            # Combine text from all entries
            if hasattr(transcript, "snippets"):
                full_text = " ".join([s.text for s in transcript.snippets])
            elif isinstance(transcript, list):
                full_text = " ".join([entry.get("text", "") for entry in transcript])
            else:
                full_text = str(transcript)

            print(f"   ✅ Транскрипт получен через {method_label}")
            return full_text, used_lang

        except Exception as e:
            return None, f"Error: {str(e)}"

    def _try_ytdlp(self, url, language_codes):
        """Fallback: extract subtitles via yt-dlp Python library"""
        if not HAS_YTDLP:
            return None, "yt-dlp not installed (pip install yt-dlp)"

        video_id = self.extract_video_id(url)
        if not video_id:
            return None, "Invalid URL"

        ydl_opts = {
            "writeautomaticsub": True,
            "writesubtitles": True,
            "subtitleslangs": language_codes,
            "skip_download": True,
            "quiet": True,
            "no_warnings": True,
        }

        # Add cookies
        if self.cookies_path and os.path.isfile(self.cookies_path):
            ydl_opts["cookiefile"] = self.cookies_path
            print(f"   🍪 yt-dlp: используем cookies из {self.cookies_path}")
        # Add proxy
        if self.proxy_url:
            ydl_opts["proxy"] = self.proxy_url

        video_url = f"https://www.youtube.com/watch?v={video_id}"

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_url, download=False)
        except Exception as e:
            error_msg = str(e)[:300]
            # Bot block — retry with Chrome cookies
            if self._is_bot_block(error_msg) and not self.cookies_path:
                print("   ⚠️ YouTube требует авторизацию — пробую куки из Chrome...")
                chrome_cookies = self._export_chrome_youtube_cookies()
                if chrome_cookies:
                    try:
                        ydl_opts["cookiefile"] = chrome_cookies
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl2:
                            info = ydl2.extract_info(video_url, download=False)
                    except Exception as e2:
                        return None, f"yt-dlp extract_info error (с куками): {str(e2)[:300]}"
                    finally:
                        try:
                            os.unlink(chrome_cookies)
                        except OSError:
                            pass
                else:
                    return None, f"yt-dlp extract_info error: {error_msg}"
            else:
                return None, f"yt-dlp extract_info error: {error_msg}"

        if not info:
            return None, "yt-dlp: no info returned"

        # Try to get subtitles from the info dict
        # Priority: manual subtitles > automatic captions
        subs_dict = info.get("subtitles", {})
        auto_dict = info.get("automatic_captions", {})

        # Find best subtitle track
        chosen_lang = None
        chosen_subs = None
        is_auto = False

        # First try manual subtitles in preferred languages
        for lang in language_codes:
            if lang in subs_dict:
                chosen_lang = lang
                chosen_subs = subs_dict[lang]
                break

        # Then try automatic captions
        if not chosen_subs:
            for lang in language_codes:
                if lang in auto_dict:
                    chosen_lang = lang
                    chosen_subs = auto_dict[lang]
                    is_auto = True
                    break

        # Last resort: any available subtitle
        if not chosen_subs:
            if subs_dict:
                chosen_lang = next(iter(subs_dict))
                chosen_subs = subs_dict[chosen_lang]
            elif auto_dict:
                chosen_lang = next(iter(auto_dict))
                chosen_subs = auto_dict[chosen_lang]
                is_auto = True

        if not chosen_subs:
            return None, "yt-dlp: no subtitles found"

        # Find json3 or srv1 format for parsing
        sub_url = None
        sub_format = None
        for fmt in chosen_subs:
            ext = fmt.get("ext", "")
            if ext == "json3":
                sub_url = fmt.get("url")
                sub_format = "json3"
                break
            elif ext in ("srv1", "srv2", "srv3"):
                sub_url = fmt.get("url")
                sub_format = ext
                break
            elif ext == "vtt":
                sub_url = fmt.get("url")
                sub_format = "vtt"

        if not sub_url:
            return None, "yt-dlp: no parseable subtitle format found"

        # Download and parse subtitle content
        try:
            session = self._load_cookies_session() or requests.Session()
            resp = session.get(sub_url, timeout=30)
            resp.raise_for_status()
        except Exception as e:
            return None, f"yt-dlp: failed to download subs: {str(e)[:200]}"

        texts = []

        if sub_format == "json3":
            try:
                data = resp.json()
                for event in data.get("events", []):
                    for seg in event.get("segs", []):
                        t = seg.get("utf8", "").strip()
                        if t and t != "\n":
                            texts.append(t)
            except Exception as e:
                return None, f"yt-dlp: json3 parse error: {e}"

        elif sub_format in ("srv1", "srv2", "srv3"):
            # XML format — extract text from <text> tags
            try:
                import xml.etree.ElementTree as ET

                root = ET.fromstring(resp.text)
                for elem in root.iter("text"):
                    t = (elem.text or "").strip()
                    if t:
                        texts.append(t)
            except Exception as e:
                return None, f"yt-dlp: XML parse error: {e}"

        elif sub_format == "vtt":
            # WebVTT — extract text lines (skip timestamps)
            for line in resp.text.splitlines():
                line = line.strip()
                if (
                    line
                    and not line.startswith("WEBVTT")
                    and "-->" not in line
                    and not line.isdigit()
                ):
                    # Remove VTT tags
                    clean = re.sub(r"<[^>]+>", "", line).strip()
                    if clean:
                        texts.append(clean)

        if not texts:
            return None, "yt-dlp: subtitle content is empty"

        full_text = " ".join(texts)
        auto_label = " (авто)" if is_auto else ""
        print(f"   ✅ yt-dlp: получено {len(texts)} сегментов ({chosen_lang}{auto_label})")
        return full_text, chosen_lang

    def _try_ytdlp_cli(self, url, language_codes):
        """Last-resort fallback: yt-dlp CLI with --write-auto-sub to get auto-generated subs."""
        ytdlp = _find_ytdlp_exe()
        if not ytdlp:
            return None, "yt-dlp CLI not found. Install: pip install yt-dlp"

        video_id = self.extract_video_id(url)
        if not video_id:
            return None, "Invalid URL"

        video_url = f"https://www.youtube.com/watch?v={video_id}"
        langs = ",".join(language_codes)

        with tempfile.TemporaryDirectory(prefix="ytdlp_subs_") as tmpdir:
            cmd = [
                *ytdlp,
                "--write-auto-sub",
                "--write-sub",
                "--sub-langs",
                f"{langs}",
                "--sub-format",
                "json3/srv1/vtt/best",
                "--skip-download",
                "--no-warnings",
                "-o",
                os.path.join(tmpdir, "%(id)s.%(ext)s"),
                video_url,
            ]

            if self.cookies_path and os.path.isfile(self.cookies_path):
                cmd.extend(["--cookies", self.cookies_path])
            if self.proxy_url:
                cmd.extend(["--proxy", self.proxy_url])

            try:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    timeout=60,
                )
            except FileNotFoundError:
                return None, "yt-dlp CLI not found"
            except subprocess.TimeoutExpired:
                return None, "yt-dlp CLI timeout"

            # Bot block — retry with Chrome cookies
            if (
                result.returncode != 0
                and self._is_bot_block(result.stderr or "")
                and not self.cookies_path
            ):
                print("   ⚠️ YouTube требует авторизацию (CLI) — пробую куки из Chrome...")
                chrome_cookies = self._export_chrome_youtube_cookies()
                if chrome_cookies:
                    try:
                        retry_cmd = cmd[:-1]  # remove URL (last arg before we re-add)
                        # Remove URL which is already in cmd — rebuild with cookies
                        retry_cmd = [
                            *ytdlp,
                            "--write-auto-sub",
                            "--write-sub",
                            "--sub-langs",
                            f"{langs}",
                            "--sub-format",
                            "json3/srv1/vtt/best",
                            "--skip-download",
                            "--no-warnings",
                            "-o",
                            os.path.join(tmpdir, "%(id)s.%(ext)s"),
                            "--cookies",
                            chrome_cookies,
                            video_url,
                        ]
                        if self.proxy_url:
                            retry_cmd.insert(-1, "--proxy")
                            retry_cmd.insert(-1, self.proxy_url)
                        result = subprocess.run(
                            retry_cmd,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="ignore",
                            timeout=60,
                        )
                    except (FileNotFoundError, subprocess.TimeoutExpired):
                        pass
                    finally:
                        try:
                            os.unlink(chrome_cookies)
                        except OSError:
                            pass

            if result.returncode != 0:
                return None, f"yt-dlp CLI exit {result.returncode}"

            # Find downloaded subtitle files
            import glob as _glob

            sub_files = _glob.glob(os.path.join(tmpdir, f"{video_id}.*"))
            # Filter out non-subtitle files
            sub_files = [
                f
                for f in sub_files
                if any(
                    f.endswith(ext) for ext in (".json3", ".srv1", ".srv2", ".srv3", ".vtt", ".srt")
                )
            ]

            if not sub_files:
                return None, "yt-dlp CLI: no subtitle files downloaded"

            # Parse the first subtitle file found
            sub_file = sub_files[0]
            texts = []

            if sub_file.endswith(".json3"):
                try:
                    import json

                    with open(sub_file, encoding="utf-8") as f:
                        data = json.load(f)
                    for event in data.get("events", []):
                        for seg in event.get("segs", []):
                            t = seg.get("utf8", "").strip()
                            if t and t != "\n":
                                texts.append(t)
                except Exception as e:
                    return None, f"yt-dlp CLI: json3 parse error: {e}"
            elif sub_file.endswith(".vtt") or sub_file.endswith(".srt"):
                with open(sub_file, encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if (
                            line
                            and not line.startswith("WEBVTT")
                            and "-->" not in line
                            and not line.isdigit()
                        ):
                            clean = re.sub(r"<[^>]+>", "", line).strip()
                            if clean:
                                texts.append(clean)
            else:
                # XML-based (srv1/srv2/srv3)
                try:
                    import xml.etree.ElementTree as ET

                    tree = ET.parse(sub_file)
                    root = tree.getroot()
                    for elem in root.iter("text"):
                        t = (elem.text or "").strip()
                        if t:
                            texts.append(t)
                except Exception as e:
                    return None, f"yt-dlp CLI: XML parse error: {e}"

            if not texts:
                return None, "yt-dlp CLI: subtitle file empty"

            # Detect language from filename
            detected_lang = "auto"
            for lang in language_codes:
                if f".{lang}." in sub_file:
                    detected_lang = lang
                    break

            full_text = " ".join(texts)
            logger.info("yt-dlp CLI: получено %d сегментов (%s)", len(texts), detected_lang)
            return full_text, detected_lang

    # ------------------------------------------------------------------
    # New methods: Shorts detection, video download, frame extraction
    # ------------------------------------------------------------------

    def is_shorts_url(self, url: str) -> bool:
        """Check if URL is a YouTube Shorts link (/shorts/ pattern).

        Pure string check, no API calls.
        Matches: youtube.com/shorts/..., m.youtube.com/shorts/...
        """
        if not url:
            return False
        return bool(re.search(r"https?://(?:www\.|m\.)?youtube\.com/shorts/", url))

    _BOT_CHECK_MARKERS = ["Sign in to confirm", "confirm you're not a bot", "bot detection"]

    def _is_bot_block(self, stderr: str) -> bool:
        """Check if yt-dlp error is a YouTube bot/sign-in block."""
        return any(m in stderr for m in self._BOT_CHECK_MARKERS)

    def _resolve_ffmpeg_or_repair(self) -> str | None:
        """Find ffmpeg dir, auto-repair if missing.

        Always verifies that the returned dir contains a standard-named ffmpeg
        binary (not just a versioned imageio_ffmpeg one that yt-dlp can't find).
        """
        import shutil as _sh

        ffmpeg_dir = _resolve_ffmpeg_dir()

        # Verify the dir actually contains a standard-named ffmpeg binary
        if ffmpeg_dir:
            expected = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
            if os.path.isfile(os.path.join(ffmpeg_dir, expected)):
                return ffmpeg_dir
            # imageio_ffmpeg returned a dir with versioned binary — need repair
            logger.info(
                "[YouTubeClient] ffmpeg dir found (%s) but no standard binary, running repair...",
                ffmpeg_dir,
            )

        # Auto-repair: download/copy ffmpeg with standard name
        try:
            from auto_repair import _ensure_ffmpeg

            _ensure_ffmpeg()
        except Exception as e:
            logger.warning("[YouTubeClient] _ensure_ffmpeg failed: %s", e)

        # Re-check (also picks up PATH changes from _ensure_ffmpeg)
        if _sh.which("ffmpeg"):
            return os.path.dirname(_sh.which("ffmpeg"))
        return _resolve_ffmpeg_dir()

    def _download_via_python_api(
        self, url: str, output_path: str, cookies_override: str | None = None
    ):
        """Download video using yt_dlp Python API (no CLI needed)."""
        if not HAS_YTDLP:
            raise RuntimeError(
                "yt-dlp not found. Install it: pip install yt-dlp\n"
                "Or use the 'Install Dependencies' button in Settings."
            )

        cookies = cookies_override or self.cookies_path

        ffmpeg_dir = self._resolve_ffmpeg_or_repair()

        ydl_opts = {
            "format": "worst",
            "outtmpl": output_path,
            "download_ranges": yt_dlp.utils.download_range_func(None, [[0, 60]]),
            "force_keyframes_at_cuts": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "overwrites": True,  # Force overwrite (prevents ffmpeg code 183)
            "nocheckcertificate": True,  # Bypass SSL verification issues
            "socket_timeout": 30,
        }

        if ffmpeg_dir:
            ydl_opts["ffmpeg_location"] = ffmpeg_dir
        else:
            # No ffmpeg — can't do partial download, download full video instead
            print(
                "   [YouTubeClient] FFmpeg не найден — скачиваю видео целиком. "
                "Установите FFmpeg через кнопку 'Установить всё' в настройках."
            )
            ydl_opts.pop("download_ranges", None)
            ydl_opts.pop("force_keyframes_at_cuts", None)
            # Also need ffmpeg-less format to avoid merge requirement
            ydl_opts["format"] = "worst[ext=mp4]/worst"

        if self.proxy_url:
            ydl_opts["proxy"] = self.proxy_url
        if cookies and os.path.isfile(cookies):
            ydl_opts["cookiefile"] = cookies

        print(f"   [YouTubeClient] Downloading first 60s: {url}")

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
        except Exception as e:
            err_str = str(e)
            err_lower = err_str.lower()
            # ffmpeg exited with non-zero code (183, 1, etc.) — partial download
            # failed due to incompatible ffmpeg build. Retry without download_ranges.
            if "download_ranges" in ydl_opts and (
                "ffmpeg" in err_lower
                or "exited with code" in err_lower
                or "Postprocessing" in err_str
            ):
                print(
                    f"   [YouTubeClient] Partial download failed ({err_str[:80]}), "
                    "retrying full download..."
                )
                self._cleanup_partial_download(output_path)
                ydl_opts.pop("download_ranges", None)
                ydl_opts.pop("force_keyframes_at_cuts", None)
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([url])
            elif any(kw in err_lower for kw in ("ssl", "eof", "connection", "timeout", "network")):
                # SSL / network error — retry once with relaxed settings
                print(f"   [YouTubeClient] Network/SSL error ({err_str[:80]}), retrying...")
                self._cleanup_partial_download(output_path)
                ydl_opts.pop("download_ranges", None)
                ydl_opts.pop("force_keyframes_at_cuts", None)
                ydl_opts["format"] = "worst[ext=mp4]/worst"
                ydl_opts["retries"] = 3
                ydl_opts["fragment_retries"] = 3
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([url])
            else:
                raise

    def download_first_minute(self, url: str, output_dir: str) -> str:
        """Download first 60 seconds of a YouTube video using yt-dlp Python API.

        If YouTube blocks with "Sign in to confirm you're not a bot",
        automatically retries with cookies exported from Chrome browser.

        Args:
            url: YouTube video URL.
            output_dir: Directory where temp_video.mp4 will be saved.

        Returns:
            Absolute path to the downloaded video file.

        Raises:
            RuntimeError: If yt-dlp fails or the output file is not created.
        """
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, "temp_video.mp4")

        # Clean up any leftover from previous attempts (fixes ffmpeg code 183 "file exists")
        self._cleanup_partial_download(output_path)

        try:
            self._download_via_python_api(url, output_path, cookies_override=None)
        except Exception as first_err:
            first_error = str(first_err)
            # If bot-blocked — retry with Chrome cookies
            if self._is_bot_block(first_error) and not self.cookies_path:
                print("   ⚠️ YouTube требует авторизацию — пробую куки из Chrome...")
                chrome_cookies = self._export_chrome_youtube_cookies()
                if chrome_cookies:
                    try:
                        self._cleanup_partial_download(output_path)
                        self._download_via_python_api(
                            url, output_path, cookies_override=chrome_cookies
                        )
                    except Exception as retry_err:
                        self._cleanup_partial_download(output_path)
                        raise RuntimeError(
                            f"yt-dlp download failed (retry): {retry_err}"
                        ) from retry_err
                    finally:
                        try:
                            os.unlink(chrome_cookies)
                        except OSError:
                            pass
                else:
                    self._cleanup_partial_download(output_path)
                    raise RuntimeError(
                        "YouTube заблокировал запрос с вашего IP. "
                        "Смените VPN/прокси и попробуйте снова."
                    ) from first_err
            else:
                self._cleanup_partial_download(output_path)
                raise

        if not os.path.isfile(output_path):
            raise RuntimeError(
                f"yt-dlp completed but output file not found at {output_path}. "
                "Video may be too short or unavailable."
            )

        size_kb = os.path.getsize(output_path) // 1024
        logger.info("download_first_minute: downloaded %s (%d KB)", output_path, size_kb)

        # If file is longer than target 60s — trim.
        # Previous check by file size (>5MB) was unreliable: "worst" quality
        # full videos can be < 5MB, skipping trim entirely.
        try:
            actual_duration = self._get_video_duration(output_path)
            if actual_duration > 65:  # 5s tolerance
                logger.info(
                    "download_first_minute: duration %.1fs > 60s, trimming",
                    actual_duration,
                )
                self._trim_to_duration(output_path, 60)
        except Exception as e:
            logger.warning("download_first_minute: duration check failed: %s", e)

        return output_path

    def _trim_to_duration(self, video_path: str, max_seconds: int):
        """Trim video to max_seconds using ffmpeg (in-place, copy codec)."""
        ffmpeg_exe = _resolve_ffmpeg_exe("ffmpeg")
        trimmed_path = video_path + ".trimmed.mp4"
        cmd = [
            ffmpeg_exe,
            "-y",
            "-i",
            video_path,
            "-t",
            str(max_seconds),
            "-c",
            "copy",  # no re-encoding = fast
            trimmed_path,
        ]
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=30,
            )
            if result.returncode == 0 and os.path.isfile(trimmed_path):
                os.replace(trimmed_path, video_path)
                new_size = os.path.getsize(video_path) // 1024
                logger.info("_trim_to_duration: trimmed to %ds (%d KB)", max_seconds, new_size)
            else:
                # Log actual error from ffmpeg (last lines of stderr)
                if result.stderr:
                    tail = [ln for ln in result.stderr.strip().splitlines() if ln.strip()][-3:]
                    logger.warning("_trim_to_duration FAILED: %s", " | ".join(tail))
                try:
                    os.unlink(trimmed_path)
                except OSError:
                    pass
        except Exception as e:
            logger.warning("_trim_to_duration FAILED (non-fatal): %s", e)
            try:
                os.unlink(trimmed_path)
            except OSError:
                pass

    def extract_frames(self, video_path: str, count: int = 3) -> list[str]:
        """Extract N evenly distributed frames from a video using FFmpeg.

        Args:
            video_path: Path to the source video file.
            count: Number of frames to extract (default 3).

        Returns:
            List of paths to extracted JPEG frame files.

        Raises:
            FileNotFoundError: If video_path does not exist.
            RuntimeError: If ffprobe or ffmpeg fails.
        """
        if not os.path.isfile(video_path):
            raise FileNotFoundError(f"Video file not found: {video_path}")

        video_dir = os.path.dirname(video_path)

        # Step 1: Get video duration via ffprobe
        duration = self._get_video_duration(video_path)

        # Step 2: Calculate evenly distributed timestamps
        # Avoid very start (0) and very end -- distribute within the middle
        timestamps = []
        for i in range(count):
            # Evenly space timestamps: e.g. for count=3 and dur=60: 15, 30, 45
            t = duration * (i + 1) / (count + 1)
            timestamps.append(t)

        # Step 3: Extract each frame
        frame_paths = []
        for i, ts in enumerate(timestamps, start=1):
            frame_name = f"frame_{i:03d}.jpg"
            frame_path = os.path.join(video_dir, frame_name)

            cmd = [
                _resolve_ffmpeg_exe("ffmpeg"),
                "-y",  # Overwrite
                "-ss",
                f"{ts:.2f}",
                "-i",
                video_path,
                "-frames:v",
                "1",
                "-q:v",
                "2",
                frame_path,
            ]

            try:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    timeout=30,
                )
            except FileNotFoundError as err:
                raise RuntimeError("ffmpeg not found. Install FFmpeg to extract frames.") from err
            except subprocess.TimeoutExpired:
                logger.warning("extract_frames: timeout at %.2fs, skipping", ts)
                continue

            if result.returncode != 0:
                # FFmpeg writes banner (version/copyright) at the start of stderr;
                # the actual error is in the last few lines.
                if result.stderr:
                    stderr_lines = result.stderr.strip().splitlines()
                    tail = [ln for ln in stderr_lines if ln.strip()][-5:]
                    error_detail = "\n".join(tail)[:500]
                else:
                    error_detail = "unknown error"
                logger.warning("extract_frames: failed at %.2fs: %s", ts, error_detail)
                continue  # Skip failed frame, try next timestamp

            if not os.path.isfile(frame_path):
                logger.warning("extract_frames: frame file missing after ffmpeg at %.2fs", ts)
                continue

            frame_paths.append(frame_path)

        if not frame_paths:
            raise RuntimeError(
                f"Could not extract any frames from {video_path}. "
                "The video may be corrupted or in an unsupported format."
            )

        logger.info(
            "extract_frames: extracted %d/%d frames from %s", len(frame_paths), count, video_path
        )
        return frame_paths

    def _get_video_duration(self, video_path: str) -> float:
        """Get video duration in seconds using ffprobe, with ffmpeg -i fallback.

        Raises:
            RuntimeError: If both ffprobe and ffmpeg fail or return invalid data.
        """
        ffprobe_exe = _resolve_ffmpeg_exe("ffprobe")
        cmd = [
            ffprobe_exe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            video_path,
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=15,
            )
            if result.returncode == 0:
                duration = float(result.stdout.strip())
                if duration > 0:
                    return duration
        except (FileNotFoundError, ValueError, TypeError, subprocess.TimeoutExpired):
            pass

        # Fallback: use ffmpeg -i to extract duration from stderr
        logger.debug("ffprobe failed or missing, trying ffmpeg -i fallback for %s", video_path)
        duration = _get_duration_via_ffmpeg(video_path)
        if duration is not None and duration > 0:
            return duration

        raise RuntimeError(
            f"Could not get video duration for {video_path}. "
            "Neither ffprobe nor ffmpeg -i succeeded. Install FFmpeg."
        )

    @staticmethod
    def _cleanup_partial_download(path: str) -> None:
        """Remove partial download file if it exists."""
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


def get_video_dimensions(video_path: str) -> tuple[int, int]:
    """Определение размеров видео через ffprobe.

    Returns: (width, height) tuple.
    Raises: RuntimeError if ffprobe fails.
    """
    ffprobe_exe = _resolve_ffmpeg_exe("ffprobe")
    cmd = [
        ffprobe_exe,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=s=x:p=0",
        video_path,
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=15,
        )
        if result.returncode == 0:
            parts = result.stdout.strip().split("x")
            if len(parts) == 2:
                return int(parts[0]), int(parts[1])
    except (FileNotFoundError, ValueError, TypeError, subprocess.TimeoutExpired):
        pass
    raise RuntimeError(f"Could not get video dimensions for {video_path}")


if __name__ == "__main__":
    # Quick test
    client = YouTubeClient()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    text, lang = client.get_transcript(url)
    if text:
        print(f"Language: {lang}")
        print(f"Text (first 500 chars): {text[:500]}")
    else:
        print(f"Error: {lang}")
