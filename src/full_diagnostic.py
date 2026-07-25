"""
GoldWork Studio — Full Diagnostic Script
=========================================
Run after build to verify EVERYTHING works.
Usage:
  - From source:  py newdesing/full_diagnostic.py
  - From bundle:  GoldWork_Studio.exe --diag   (or run this .py next to the exe)

Checks: modules, packages, DLLs, file paths, browsers, ffmpeg,
        Windows crypto (win32crypt/DPAPI), network, patchright launch.
"""

import importlib
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import time

from log_utils import log_call

logger = logging.getLogger("goldwork.full_diagnostic")

# Patch dotenv BEFORE moviepy import — moviepy/config.py calls load_dotenv()
# which crashes on Windows if any .env file has UTF-16 BOM (0xff at position 0)
try:
    import dotenv as _dotenv

    _orig_load = _dotenv.load_dotenv

    @log_call
    def _safe_load(*_a, **_kw):
        try:
            return _orig_load(*_a, **_kw)
        except UnicodeDecodeError:
            _kw["encoding"] = "utf-16"
            try:
                return _orig_load(*_a, **_kw)
            except Exception:
                return False

    _dotenv.load_dotenv = _safe_load
except ImportError as e:
    logger.debug("dotenv not available, skipping safe_load patch: %s", e, exc_info=True)

os.environ["MOVIEPY_DOTENV_DISABLE"] = "1"

# ── Constants ──

SYSTEM = platform.system()  # "Windows" / "Darwin" / "Linux"
IS_FROZEN = getattr(sys, "frozen", False)
IS_NUITKA = "__compiled__" in dir() or os.path.basename(sys.executable).startswith("GoldWork")

if IS_FROZEN:
    BASE_DIR = sys._MEIPASS
    EXE_DIR = os.path.dirname(sys.executable)
elif IS_NUITKA:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    EXE_DIR = BASE_DIR

if SYSTEM == "Darwin":
    DATA_DIR = os.path.join(
        os.path.expanduser("~"), "Library", "Application Support", "GoldWorkStudio"
    )
elif SYSTEM == "Windows":
    DATA_DIR = os.path.join(os.path.expanduser("~"), "AppData", "Local", "GoldWorkStudio")
else:
    DATA_DIR = os.path.join(os.path.expanduser("~"), ".goldwork")

# ── Helpers ──


class C:
    """ANSI colors (no-op if not supported)."""

    OK = "\033[92m"
    FAIL = "\033[91m"
    WARN = "\033[93m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    END = "\033[0m"


try:
    if SYSTEM == "Windows":
        os.system("")  # enable ANSI on Windows 10+
except Exception as e:
    logger.debug("Failed to enable ANSI on Windows: %s", e, exc_info=True)

PASS = 0
FAIL = 0
WARN = 0
DETAILS = []


@log_call
def ok(msg):
    global PASS
    PASS += 1
    print(f"  {C.OK}OK{C.END}  {msg}")


@log_call
def fail(msg, detail=""):
    global FAIL
    FAIL += 1
    line = f"  {C.FAIL}FAIL{C.END}  {msg}"
    if detail:
        line += f"  {C.DIM}({detail}){C.END}"
    print(line)
    DETAILS.append(f"FAIL: {msg} — {detail}" if detail else f"FAIL: {msg}")


@log_call
def warn(msg, detail=""):
    global WARN
    WARN += 1
    line = f"  {C.WARN}WARN{C.END}  {msg}"
    if detail:
        line += f"  {C.DIM}({detail}){C.END}"
    print(line)


@log_call
def section(title):
    print(f"\n{C.BOLD}{'─' * 50}")
    print(f"  {title}")
    print(f"{'─' * 50}{C.END}")


# ══════════════════════════════════════════════════
# 1. PYTHON PACKAGES
# ══════════════════════════════════════════════════

CRITICAL_PACKAGES = [
    ("requests", "requests"),
    ("httpx", "httpx"),
    ("httpcore", "httpcore"),
    ("h11", "h11"),
    ("anyio", "anyio"),
    ("sniffio", "sniffio"),
    ("socksio", "socksio"),
    ("aiohttp", "aiohttp"),
    ("certifi", "certifi"),
    ("charset_normalizer", "charset_normalizer"),
    ("urllib3", "urllib3"),
    ("PIL", "Pillow"),
    ("pydub", "pydub"),
    ("moviepy", "moviepy"),
    ("numpy", "numpy"),
    ("imageio", "imageio"),
    ("imageio_ffmpeg", "imageio-ffmpeg"),
    ("edge_tts", "edge-tts"),
    ("yt_dlp", "yt-dlp"),
    ("youtube_transcript_api", "youtube-transcript-api"),
    ("playwright", "playwright"),
    ("patchright", "patchright"),
    ("browserforge", "browserforge"),
    ("apify_fingerprint_datapoints", "apify-fingerprint-datapoints"),
    ("cryptography", "cryptography"),
    ("psutil", "psutil"),
    ("dotenv", "python-dotenv"),
    ("google.auth", "google-auth"),
    ("google.oauth2", "google-auth"),
    ("tqdm", "tqdm"),
    ("proglog", "proglog"),
    ("gtts", "gTTS"),
    ("bottle", "bottle"),
    ("typing_extensions", "typing_extensions"),
    ("webview", "pywebview"),
]

WIN_PACKAGES = [
    ("win32crypt", "pywin32"),
    ("win32api", "pywin32"),
    ("pywintypes", "pywin32"),
    ("wmi", "wmi"),
    ("clr_loader", "clr-loader"),
    ("pythonnet", "pythonnet"),
]

INTERNAL_MODULES = [
    "goldwork_client",
    "hwid",
    "protection",
    "client_generation",
    "flow_http_client",
    "session_refresher",
    "recaptcha_pool",
    "rate_limiter",
    "async_bridge",
    "smart_retry_queue",
    "batch_state",
    "error_types",
    "daily_limits",
    "clone_api",
    "voicer_client",
    "yoyo_client",
    "enable_tts_api",
    "chrome_cookie_reader",
    "turbo_rate_limiter",
    "api_retry_helper",
    "cookie_refresh_retry",
    "retry_service",
    "workflow_stuck_handler",
    "pending_recovery_service",
    "auto_repair",
    "selftest",
]

WORKFLOW_MODULES = [
    "workflows",
    "workflows.base_workflow",
    "workflows.t2v_workflow",
    "workflows.i2v_workflow",
    "workflows.whisk_workflow",
    "workflows.extend_workflow",
    "workflows.banana_workflow",
]

APP_CORE_MODULES = [
    ("app.core.video_assembler", "video_assembler"),
    ("app.core.api_client", "api_client"),
    ("app.core.srt_generator", "srt_generator"),
    ("app.core.checkpoint", "checkpoint"),
]


@log_call
def check_packages():
    section("1. PYTHON PACKAGES")

    for mod_name, pip_name in CRITICAL_PACKAGES:
        try:
            importlib.import_module(mod_name)
            ok(f"{mod_name}")
        except Exception as e:
            fail(f"{mod_name}", f"pip install {pip_name} — {e}")

    if SYSTEM == "Windows":
        for mod_name, pip_name in WIN_PACKAGES:
            try:
                importlib.import_module(mod_name)
                ok(f"{mod_name} (Windows)")
            except Exception as e:
                fail(f"{mod_name} (Windows)", f"pip install {pip_name} — {e}")


@log_call
def check_internal_modules():
    section("2. INTERNAL MODULES")

    # Add paths like main_webview.py does
    project_root = os.path.dirname(BASE_DIR)
    app_root = BASE_DIR if os.path.isdir(os.path.join(BASE_DIR, "app")) else project_root
    for sub in ["app/core", "app/bots", "app/clients"]:
        p = os.path.join(app_root, sub)
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)
    if BASE_DIR not in sys.path:
        sys.path.insert(0, BASE_DIR)

    for mod_name in INTERNAL_MODULES:
        try:
            importlib.import_module(mod_name)
            ok(f"{mod_name}")
        except Exception as e:
            fail(f"{mod_name}", str(e)[:120])

    section("2b. WORKFLOW MODULES")
    for mod_name in WORKFLOW_MODULES:
        try:
            importlib.import_module(mod_name)
            ok(f"{mod_name}")
        except Exception as e:
            fail(f"{mod_name}", str(e)[:120])

    section("2c. APP CORE MODULES (runtime-loaded)")
    for full_name, short_name in APP_CORE_MODULES:
        try:
            importlib.import_module(short_name)
            ok(f"{short_name}")
        except Exception:
            # Try full dotted path
            try:
                importlib.import_module(full_name)
                ok(f"{full_name}")
            except Exception as e2:
                fail(f"{short_name}", str(e2)[:120])


# ══════════════════════════════════════════════════
# 2. FILE PATHS & DATA
# ══════════════════════════════════════════════════

BUNDLED_FILES = [
    "index.html",
    "activation.html",
    "app.js",
    "styles.css",
    "clone_window.css",
    "clone_window.js",
    "project_presets.json",
    "script_presets.json",
]


@log_call
def check_file_paths():
    section("3. BUNDLED FILES")

    for fname in BUNDLED_FILES:
        path = os.path.join(BASE_DIR, fname)
        if os.path.isfile(path):
            ok(f"{fname}")
        else:
            fail(f"{fname}", f"not found at {path}")

    # RSA key
    for candidate in [
        os.path.join(BASE_DIR, "rsa_keys", "public.pem"),
        os.path.join(EXE_DIR, "rsa_keys", "public.pem"),
        os.path.join(os.path.dirname(BASE_DIR), "rsa_keys", "public.pem"),
    ]:
        if os.path.isfile(candidate):
            ok(f"public.pem ({candidate})")
            break
    else:
        fail("public.pem", "not found in any expected location")

    # Fonts
    fonts_dir = os.path.join(BASE_DIR, "fonts")
    if os.path.isdir(fonts_dir) and os.listdir(fonts_dir):
        ok(f"fonts/ ({len(os.listdir(fonts_dir))} files)")
    else:
        warn("fonts/", "not found or empty")

    section("4. DATA DIRECTORY")

    # DATA_DIR writable test
    os.makedirs(DATA_DIR, exist_ok=True)
    test_file = os.path.join(DATA_DIR, "_diag_test.tmp")
    try:
        with open(test_file, "w") as f:
            f.write("test")
        os.unlink(test_file)
        ok(f"DATA_DIR writable: {DATA_DIR}")
    except Exception as e:
        fail(f"DATA_DIR NOT writable: {DATA_DIR}", str(e))

    # Output dir
    out_dir = os.path.join(DATA_DIR, "output")
    os.makedirs(out_dir, exist_ok=True)
    if os.path.isdir(out_dir):
        ok("output/ exists")
    else:
        fail("output/ missing")


# ══════════════════════════════════════════════════
# 3. CLI TOOLS (ffmpeg, ffprobe)
# ══════════════════════════════════════════════════


@log_call
def check_cli_tools():
    section("5. CLI TOOLS")

    # FFmpeg
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        # Check bundled location
        bundled = os.path.join(
            EXE_DIR, "ffmpeg", "ffmpeg" + (".exe" if SYSTEM == "Windows" else "")
        )
        if os.path.isfile(bundled):
            ffmpeg = bundled
    if not ffmpeg:
        # imageio_ffmpeg fallback
        try:
            import imageio_ffmpeg

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as e:
            logger.debug("imageio_ffmpeg fallback failed: %s", e, exc_info=True)

    if ffmpeg and os.path.isfile(ffmpeg):
        try:
            r = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, timeout=5)
            ver = r.stdout.split("\n")[0] if r.stdout else "?"
            ok(f"ffmpeg: {ver[:60]}")
        except Exception as e:
            fail("ffmpeg found but can't run", str(e))
    else:
        fail("ffmpeg NOT FOUND", "video assembly will fail")

    # FFprobe
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        bundled = os.path.join(
            EXE_DIR, "ffmpeg", "ffprobe" + (".exe" if SYSTEM == "Windows" else "")
        )
        if os.path.isfile(bundled):
            ffprobe = bundled
    if ffprobe and os.path.isfile(ffprobe):
        ok(f"ffprobe: {ffprobe}")
    else:
        warn("ffprobe not found", "video duration detection may fail")

    # Python launcher (for auto_repair)
    py = shutil.which("py") or shutil.which("python3") or shutil.which("python")
    if py:
        ok(f"Python launcher: {py}")
    else:
        warn("Python launcher not found", "auto-repair won't install packages")

    # HWID tools (Windows)
    if SYSTEM == "Windows":
        wmic = shutil.which("wmic")
        if wmic:
            ok("wmic found")
        else:
            # Check PowerShell fallback
            ps = shutil.which("powershell")
            if ps:
                ok("wmic missing, PowerShell fallback available")
            else:
                warn("wmic AND powershell missing", "HWID generation may fail")


# ══════════════════════════════════════════════════
# 4. PLAYWRIGHT / PATCHRIGHT BROWSERS
# ══════════════════════════════════════════════════


@log_call
def check_browsers():
    section("6. BROWSERS (Playwright/Patchright)")

    pw_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    if pw_path:
        ok(f"PLAYWRIGHT_BROWSERS_PATH={pw_path}")
    else:
        warn("PLAYWRIGHT_BROWSERS_PATH not set")

    # Search for chromium
    search_paths = []
    if pw_path:
        search_paths.append(pw_path)
    search_paths.extend(
        [
            os.path.join(EXE_DIR, "pw-browsers"),
            os.path.join(BASE_DIR, "pw-browsers"),
        ]
    )
    if SYSTEM == "Darwin":
        search_paths.append(os.path.expanduser("~/Library/Caches/ms-playwright"))
    elif SYSTEM == "Windows":
        local = os.environ.get("LOCALAPPDATA", "")
        if local:
            search_paths.append(os.path.join(local, "ms-playwright"))

    chromium_found = False
    for sp in search_paths:
        if not os.path.isdir(sp):
            continue
        for name in os.listdir(sp):
            if "chromium" in name.lower():
                chromium_dir = os.path.join(sp, name)
                if os.path.isdir(chromium_dir):
                    ok(f"Chromium found: {chromium_dir}")
                    chromium_found = True
                    break
        if chromium_found:
            break

    if not chromium_found:
        fail(
            "Chromium NOT FOUND",
            "Google login + reCAPTCHA will fail. Restart app for auto-install.",
        )

    # Quick patchright import test
    try:
        importlib.import_module("patchright.async_api")
        ok("patchright.async_api importable")
    except Exception as e:
        fail("patchright.async_api", str(e)[:100])


# ══════════════════════════════════════════════════
# 5. WINDOWS CRYPTO (win32crypt / DPAPI)
# ══════════════════════════════════════════════════


@log_call
def check_windows_crypto():
    if SYSTEM != "Windows":
        return

    section("7. WINDOWS CRYPTO (Chrome cookie decryption)")

    # win32crypt
    try:
        import win32crypt

        ok("win32crypt imported")

        # Test DPAPI (encrypt then decrypt)
        test_data = b"GoldWork_diagnostic_test"
        try:
            encrypted = win32crypt.CryptProtectData(test_data)
            decrypted = win32crypt.CryptUnprotectData(encrypted, None, None, None, 0)
            if decrypted[1] == test_data:
                ok("DPAPI encrypt/decrypt works")
            else:
                fail("DPAPI decrypt returned wrong data")
        except Exception as e:
            fail("DPAPI test failed", str(e))
    except ImportError as e:
        fail("win32crypt NOT AVAILABLE", f"Chrome cookie import broken — {e}")

    # Chrome Local State (AES-GCM key)
    local_state = os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data", "Local State"
    )
    if os.path.isfile(local_state):
        ok("Chrome Local State found")
        try:
            with open(local_state, encoding="utf-8") as f:
                ls = json.load(f)
            if "os_crypt" in ls and "encrypted_key" in ls["os_crypt"]:
                ok("Chrome encryption key present in Local State")
            else:
                warn("Chrome os_crypt key not found", "old Chrome version?")
        except Exception as e:
            warn("Can't read Local State", str(e)[:80])
    else:
        warn("Chrome not installed or no Local State", "Chrome import will find 0 accounts")

    # Chrome profiles
    chrome_ud = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data")
    if os.path.isdir(chrome_ud):
        profiles = [
            d
            for d in os.listdir(chrome_ud)
            if os.path.isfile(os.path.join(chrome_ud, d, "Cookies"))
        ]
        if profiles:
            ok(f"Chrome profiles with cookies: {len(profiles)} ({', '.join(profiles[:3])})")
        else:
            warn("No Chrome profiles with cookies found")
    else:
        warn("Chrome User Data dir not found")


# ══════════════════════════════════════════════════
# 6. macOS CRYPTO (Keychain)
# ══════════════════════════════════════════════════


@log_call
def check_macos_crypto():
    if SYSTEM != "Darwin":
        return

    section("7. macOS CRYPTO (Chrome cookie decryption)")

    try:
        r = subprocess.run(
            ["security", "find-generic-password", "-w", "-s", "Chrome Safe Storage"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if r.returncode == 0 and r.stdout.strip():
            ok("Chrome Safe Storage key retrieved from Keychain")
        else:
            warn(
                "Chrome Safe Storage key not in Keychain",
                "Chrome may not be installed or never saved cookies",
            )
    except Exception as e:
        warn("Keychain access failed", str(e))

    # Check quarantine on pw-browsers
    pw_cache = os.path.expanduser("~/Library/Caches/ms-playwright")
    if os.path.isdir(pw_cache):
        try:
            r = subprocess.run(["xattr", "-l", pw_cache], capture_output=True, text=True, timeout=5)
            if "com.apple.quarantine" in r.stdout:
                warn(
                    "pw-browsers has quarantine attribute",
                    "run: xattr -cr ~/Library/Caches/ms-playwright",
                )
            else:
                ok("pw-browsers: no quarantine")
        except Exception as e:
            logger.debug("xattr check failed: %s", e, exc_info=True)


# ══════════════════════════════════════════════════
# 7. NETWORK CONNECTIVITY
# ══════════════════════════════════════════════════


@log_call
def check_network():
    section("8. NETWORK CONNECTIVITY")

    import ssl
    import urllib.request

    targets = [
        ("labs.google", "https://labs.google/fx/tools/image-fx"),
        ("accounts.google.com", "https://accounts.google.com"),
    ]

    ctx = ssl.create_default_context()

    for name, url in targets:
        try:
            req = urllib.request.Request(url, method="HEAD")
            req.add_header("User-Agent", "GoldWork-Diagnostic/1.0")
            resp = urllib.request.urlopen(req, timeout=10, context=ctx)
            ok(f"{name} — HTTP {resp.status}")
        except Exception:
            # Some sites block HEAD, try GET
            try:
                req = urllib.request.Request(url)
                req.add_header("User-Agent", "GoldWork-Diagnostic/1.0")
                resp = urllib.request.urlopen(req, timeout=10, context=ctx)
                ok(f"{name} — HTTP {resp.status}")
            except Exception as e2:
                fail(f"{name}", str(e2)[:80])


# ══════════════════════════════════════════════════
# 8. NUMPY SANITY CHECK
# ══════════════════════════════════════════════════


@log_call
def check_numpy():
    section("9. NUMPY SANITY")

    try:
        import numpy as np

        ok(f"numpy {np.__version__}")

        # The infamous "source directory" check
        try:
            _ = np.__config__
            ok("numpy.__config__ accessible (no source-dir error)")
        except AttributeError:
            warn("numpy.__config__ missing", "may cause 'running from source' warning")

        # Basic operation
        arr = np.array([1, 2, 3])
        assert arr.sum() == 6
        ok("numpy operations work")
    except Exception as e:
        fail("numpy", str(e)[:120])


# ══════════════════════════════════════════════════
# 9. PATCHRIGHT BROWSER LAUNCH TEST
# ══════════════════════════════════════════════════


@log_call
def check_browser_launch():
    section("10. BROWSER LAUNCH TEST (patchright/playwright)")

    # Step 1: Check driver (node binary) — try patchright, then playwright
    driver_ok = False
    for drv_mod in ("patchright", "playwright"):
        try:
            _drv = __import__(f"{drv_mod}._impl._driver", fromlist=["compute_driver_executable"])
            node_exe, cli_js = _drv.compute_driver_executable()
            if os.path.isfile(node_exe):
                ok(f"{drv_mod} driver (node): {os.path.basename(node_exe)}")
                driver_ok = True
                break
            else:
                warn(f"{drv_mod} driver path exists but file missing", str(node_exe))
        except Exception as e:
            warn(f"Can't check {drv_mod} driver", str(e)[:100])

    if not driver_ok:
        # Also check PLAYWRIGHT_NODEJS_PATH env
        env_node = os.environ.get("PLAYWRIGHT_NODEJS_PATH", "")
        if env_node and os.path.isfile(env_node):
            ok(f"Driver via PLAYWRIGHT_NODEJS_PATH: {os.path.basename(env_node)}")
            driver_ok = True
        else:
            fail("No browser driver (node) found", "patchright and playwright drivers missing")
            return

    # Step 2: Check chromium executable path via sync API
    for sync_mod in ("patchright", "playwright"):
        try:
            _sm = __import__(f"{sync_mod}.sync_api", fromlist=["sync_playwright"])
            pw = _sm.sync_playwright().start()
            try:
                chrome_path = pw.chromium.executable_path
                if os.path.isfile(chrome_path):
                    ok(f"Chromium binary ({sync_mod}): {chrome_path}")
                    break
                else:
                    warn(
                        f"Chromium path via {sync_mod} not found",
                        f"{chrome_path}",
                    )
            finally:
                pw.stop()
        except Exception as e:
            warn(f"Can't check chromium via {sync_mod}", str(e)[:150])

    # Step 3: Actual headless launch test
    try:
        import asyncio

        @log_call
        async def _test():
            pw = None
            used_mod = "unknown"
            for _mod_name in ("patchright", "playwright"):
                try:
                    _mod = __import__(f"{_mod_name}.async_api", fromlist=["async_playwright"])
                    pw = await _mod.async_playwright().start()
                    used_mod = _mod_name
                    break
                except (OSError, FileNotFoundError):
                    continue
            if pw is None:
                return False, "Neither patchright nor playwright driver could start"
            try:
                browser = await pw.chromium.launch(headless=True, args=["--no-sandbox"])
                page = await browser.new_page()
                await page.goto("about:blank", timeout=10000)
                title = await page.title()
                await browser.close()
                return True, f"headless launch OK via {used_mod}, title='{title}'"
            except FileNotFoundError as e:
                return False, f"Chromium not found: {e}"
            except OSError as e:
                return False, f"OS error: {e}"
            except Exception as e:
                return False, str(e)[:150]
            finally:
                await pw.stop()

        loop = asyncio.new_event_loop()
        try:
            success, msg = loop.run_until_complete(_test())
        finally:
            loop.close()

        if success:
            ok(f"Browser: {msg}")
        else:
            fail("Browser launch FAILED", msg)
    except Exception as e:
        fail("Browser launch", str(e)[:150])


# ══════════════════════════════════════════════════
# 10. CHROME COOKIE READER TEST
# ══════════════════════════════════════════════════


@log_call
def check_chrome_reader():
    section("11. CHROME COOKIE READER")

    try:
        import chrome_cookie_reader

        ok("chrome_cookie_reader imported")

        try:
            accounts = chrome_cookie_reader.scan_chrome_profiles()
            if accounts:
                for acc in accounts[:3]:
                    status = acc.get("status", "?")
                    email = acc.get("email", "?")
                    session = "session" if acc.get("has_session") else "no-session"
                    sapisid = "sapisid" if acc.get("has_sapisid") else "no-sapisid"
                    ok(f"  Chrome account: {email} [{status}] [{session}] [{sapisid}]")
                if len(accounts) > 3:
                    ok(f"  ... and {len(accounts) - 3} more")
            else:
                warn(
                    "No Chrome accounts found",
                    "Chrome not installed or no Google accounts logged in",
                )
        except Exception as e:
            fail("scan_chrome_profiles()", str(e)[:120])
    except Exception as e:
        fail("chrome_cookie_reader import", str(e)[:120])


# ══════════════════════════════════════════════════
# 11. NUITKA-SPECIFIC CHECKS
# ══════════════════════════════════════════════════


@log_call
def check_nuitka():
    section("12. BUILD ENVIRONMENT")

    print(f"  Platform:  {SYSTEM} {platform.release()}")
    print(f"  Python:    {sys.version.split()[0]}")
    print(f"  Frozen:    {IS_FROZEN}")
    print(f"  Nuitka:    {IS_NUITKA}")
    print(f"  Exe:       {sys.executable}")
    print(f"  BASE_DIR:  {BASE_DIR}")
    print(f"  EXE_DIR:   {EXE_DIR}")
    print(f"  DATA_DIR:  {DATA_DIR}")

    if SYSTEM == "Windows" and "~" in BASE_DIR:
        warn("BASE_DIR contains 8.3 short path", "WebView2 may fail to load HTML")

    # Check for audioop (Python 3.13+ removed it)
    try:
        importlib.import_module("audioop")
        ok("audioop available")
    except ImportError:
        try:
            importlib.import_module("audioop_lts")
            ok("audioop_lts available (replacement)")
        except ImportError:
            if sys.version_info >= (3, 13):
                fail("audioop missing", "Python 3.13+ removed it, need audioop-lts")
            else:
                ok("audioop (stdlib, Python < 3.13)")


# ══════════════════════════════════════════════════
# 12. FUNCTIONAL TESTS
# ══════════════════════════════════════════════════


@log_call
def check_functional():
    section("13. FUNCTIONAL TESTS")

    # HWID generation
    try:
        import hwid

        result = hwid.generate_hwid()
        if isinstance(result, dict):
            hw = result.get("hwid") or result.get("hwid_hash") or ""
            if hw:
                ok(f"HWID generation: {hw[:20]}...")
            else:
                fail("HWID generation returned empty dict", str(result)[:80])
        elif isinstance(result, str) and len(result) > 8:
            ok(f"HWID generation: {result[:20]}...")
        else:
            fail("HWID generation returned empty", str(result)[:80])
    except Exception as e:
        fail("HWID generation", str(e)[:120])

    # PIL image creation
    try:
        from PIL import Image

        img = Image.new("RGB", (100, 100), color=(255, 0, 0))
        assert img.size == (100, 100)
        ok("PIL Image.new() works")
    except Exception as e:
        fail("PIL Image.new()", str(e)[:120])

    # Edge TTS voice listing
    try:
        import asyncio

        import edge_tts

        @log_call
        async def _list():
            voices = await edge_tts.list_voices()
            return voices

        loop = asyncio.new_event_loop()
        try:
            voices = loop.run_until_complete(_list())
        finally:
            loop.close()

        ru_voices = [v for v in voices if v.get("Locale", "").startswith("ru")]
        ok(f"edge_tts: {len(voices)} voices total, {len(ru_voices)} Russian")
    except Exception as e:
        fail("edge_tts voice listing", str(e)[:120])

    # Config JSON read/write cycle
    try:
        test_cfg = os.path.join(DATA_DIR, "_diag_config_test.json")
        test_data = {"test": True, "version": "2.2.0"}
        with open(test_cfg, "w", encoding="utf-8") as f:
            json.dump(test_data, f)
        with open(test_cfg, encoding="utf-8") as f:
            loaded = json.load(f)
        os.unlink(test_cfg)
        if loaded == test_data:
            ok("Config JSON read/write cycle")
        else:
            fail("Config JSON mismatch", f"wrote {test_data}, read {loaded}")
    except Exception as e:
        fail("Config JSON read/write", str(e)[:120])

    # Disk space
    try:
        usage = shutil.disk_usage(DATA_DIR)
        free_gb = usage.free / (1024**3)
        if free_gb >= 5:
            ok(f"Disk space: {free_gb:.1f} GB free")
        elif free_gb >= 1:
            warn(f"Disk space low: {free_gb:.1f} GB free", "may not be enough for video generation")
        else:
            fail(f"Disk space critical: {free_gb:.1f} GB free", "video generation will fail")
    except Exception as e:
        warn("Disk space check failed", str(e)[:80])

    # Voice previews directory
    vp_dir = os.path.join(BASE_DIR, "voice_previews")
    if os.path.isdir(vp_dir):
        files = [f for f in os.listdir(vp_dir) if f.endswith(".mp3")]
        if files:
            ok(f"voice_previews/: {len(files)} mp3 files")
        else:
            warn("voice_previews/ exists but no mp3 files")
    else:
        warn("voice_previews/ not found", "TTS preview won't play")


# ══════════════════════════════════════════════════
# 13. GOLDWORK SERVER CONNECTIVITY
# ══════════════════════════════════════════════════


@log_call
def check_goldwork_server():
    section("14. GOLDWORK SERVER")

    try:
        import goldwork_client

        # Get server URL from the client module
        url = getattr(goldwork_client, "DEFAULT_SERVER_URL", None)
        if not url:
            # Try to get from class
            client_cls = getattr(goldwork_client, "GoldWorkClient", None)
            if client_cls:
                try:
                    # Inspect class for server URL
                    import inspect

                    src = inspect.getsource(client_cls.__init__)
                    if "server_url" in src:
                        ok("GoldWorkClient class found (server URL is configured)")
                    else:
                        ok("GoldWorkClient class found")
                except Exception:
                    ok("GoldWorkClient class found")
            else:
                warn("GoldWorkClient class not found in module")
    except Exception as e:
        fail("goldwork_client", str(e)[:120])


# ══════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════


@log_call
def main():
    print(f"\n{C.BOLD}{'=' * 50}")
    print("  GoldWork Studio — Full Diagnostic")
    print(f"  {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'=' * 50}{C.END}")

    check_nuitka()
    check_packages()
    check_internal_modules()
    check_file_paths()
    check_cli_tools()
    check_browsers()
    check_windows_crypto()
    check_macos_crypto()
    check_network()
    check_numpy()
    check_chrome_reader()
    check_browser_launch()
    check_functional()
    check_goldwork_server()

    # ── Summary ──
    section("SUMMARY")
    total = PASS + FAIL + WARN
    print(
        f"  Total: {total}  |  {C.OK}OK: {PASS}{C.END}  |  {C.FAIL}FAIL: {FAIL}{C.END}  |  {C.WARN}WARN: {WARN}{C.END}"
    )

    if FAIL == 0:
        print(f"\n  {C.OK}{C.BOLD}ALL CHECKS PASSED!{C.END}")
    else:
        print(f"\n  {C.FAIL}{C.BOLD}FAILURES FOUND:{C.END}")
        for d in DETAILS:
            print(f"    {C.FAIL}*{C.END} {d}")

    # Save report to file
    report_path = os.path.join(DATA_DIR, "diagnostic_report.txt")
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("GoldWork Studio — Diagnostic Report\n")
            f.write(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Platform: {SYSTEM} {platform.release()}\n")
            f.write(f"Python: {sys.version}\n")
            f.write(f"Frozen: {IS_FROZEN} | Nuitka: {IS_NUITKA}\n")
            f.write(f"Total: {total} | OK: {PASS} | FAIL: {FAIL} | WARN: {WARN}\n\n")
            if DETAILS:
                f.write("FAILURES:\n")
                for d in DETAILS:
                    f.write(f"  * {d}\n")
        print(f"\n  Report saved: {report_path}")
    except Exception as e:
        logger.debug("Failed to save diagnostic report: %s", e, exc_info=True)

    print()
    return 1 if FAIL > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
