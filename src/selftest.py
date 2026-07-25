"""
GoldWork Studio — Self-Test Module
Проверяет ВСЕ зависимости: Python-пакеты, CLI-инструменты, data-файлы.
Используется:
  1) При запуске приложения (startup health check)
  2) Из кнопки "Проверить" в настройках
  3) После билда — запуском: python selftest.py
"""

import importlib
import logging
import os
import shutil
import sys

from log_utils import log_call

logger = logging.getLogger("goldwork.selftest")

# ── Все Python-пакеты, которые РЕАЛЬНО используются в рантайме ──
# Формат: (pip-имя, import-имя, критичность)
#   critical = без него пайплайн не работает
#   optional = программа запустится, но часть функций будет недоступна
PYTHON_PACKAGES = [
    # Core UI
    ("pywebview", "webview", "critical"),
    # HTTP clients
    ("requests", "requests", "critical"),
    ("httpx", "httpx", "critical"),
    ("aiohttp", "aiohttp", "critical"),
    # Google
    ("google-auth", "google.auth", "critical"),
    ("google-auth", "google.oauth2", "critical"),
    # Media
    ("Pillow", "PIL", "critical"),
    ("moviepy", "moviepy", "critical"),
    ("pydub", "pydub", "critical"),
    ("numpy", "numpy", "critical"),
    ("imageio", "imageio", "critical"),
    ("imageio-ffmpeg", "imageio_ffmpeg", "critical"),
    # TTS
    ("edge-tts", "edge_tts", "critical"),
    ("gTTS", "gtts", "optional"),
    # YouTube
    ("yt-dlp", "yt_dlp", "critical"),
    ("youtube-transcript-api", "youtube_transcript_api", "critical"),
    # Browser automation
    ("playwright", "playwright", "critical"),
    ("patchright", "patchright", "critical"),
    ("browserforge", "browserforge", "critical"),
    ("apify-fingerprint-datapoints", "apify_fingerprint_datapoints", "critical"),
    # Crypto & Auth
    ("cryptography", "cryptography", "critical"),
    # System
    ("psutil", "psutil", "critical"),
    ("python-dotenv", "dotenv", "critical"),
    # HTTP internals (транзитивные, но Nuitka может пропустить)
    ("httpcore", "httpcore", "critical"),
    ("h11", "h11", "critical"),
    ("anyio", "anyio", "critical"),
    ("sniffio", "sniffio", "critical"),
    ("socksio", "socksio", "critical"),
    ("certifi", "certifi", "critical"),
    ("charset-normalizer", "charset_normalizer", "critical"),
    ("urllib3", "urllib3", "critical"),
    ("tqdm", "tqdm", "optional"),
    ("proglog", "proglog", "optional"),
    ("decorator", "decorator", "optional"),
    ("typing-extensions", "typing_extensions", "optional"),
    ("bottle", "bottle", "optional"),
]

# Windows-only пакеты
WINDOWS_PACKAGES = [
    ("wmi", "wmi", "optional"),
    ("pythonnet", "clr", "optional"),
    ("clr-loader", "clr_loader", "optional"),
]

# Внутренние модули проекта (newdesing/)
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
    # app/core/ — подхватываются через sys.path, Nuitka может пропустить
    "api_client",
    "video_assembler",
]

# CLI-инструменты
CLI_TOOLS = [
    ("ffmpeg", "critical"),
    ("ffprobe", "critical"),
]

# Data-файлы (относительно BASE_DIR)
DATA_FILES = [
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
def check_python_package(import_name: str) -> tuple[bool, str]:
    """Проверить что Python-пакет импортируется."""
    try:
        mod = importlib.import_module(import_name)
        version = getattr(mod, "__version__", getattr(mod, "VERSION", "?"))
        return True, str(version)
    except ImportError as e:
        return False, str(e)
    except Exception as e:
        return False, f"import error: {e}"


@log_call
def check_cli_tool(name: str) -> tuple[bool, str | None]:
    """Проверить что CLI-инструмент доступен."""
    path = shutil.which(name)
    if path:
        return True, path

    # Fallback 0: macOS bundled ffmpeg in .app (Contents/Frameworks/ffmpeg/)
    if name in ("ffmpeg", "ffprobe") and sys.platform == "darwin":
        if getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None):
            exe_dir = os.path.dirname(sys.executable)
            bundled = os.path.join(os.path.dirname(exe_dir), "Frameworks", "ffmpeg", name)
            if os.path.isfile(bundled):
                return True, bundled

    # Fallback 1: GoldWorkStudio data dir (auto_repair downloads here)
    if name in ("ffmpeg", "ffprobe"):
        if sys.platform == "win32":
            data_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "GoldWorkStudio", "ffmpeg")
            candidate = os.path.join(data_dir, name + ".exe")
        elif sys.platform == "darwin":
            data_dir = os.path.join(
                os.path.expanduser("~"),
                "Library",
                "Application Support",
                "GoldWorkStudio",
                "ffmpeg",
            )
            candidate = os.path.join(data_dir, name)
        else:
            candidate = ""
        if candidate and os.path.isfile(candidate):
            return True, candidate

    # Fallback 2: imageio_ffmpeg для ffmpeg/ffprobe
    if name in ("ffmpeg", "ffprobe"):
        try:
            import imageio_ffmpeg

            ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
            if name == "ffprobe":
                # Replace only the BASENAME, not the directory name
                # (avoids turning "imageio_ffmpeg/ffmpeg.exe" into "imageio_ffprobe/ffprobe.exe")
                ffmpeg_dir = os.path.dirname(ffmpeg_path)
                ffmpeg_basename = os.path.basename(ffmpeg_path)
                probe_basename = ffmpeg_basename.replace("ffmpeg", "ffprobe")
                candidate = os.path.join(ffmpeg_dir, probe_basename)
                if os.path.isfile(candidate):
                    return True, candidate
                return False, None
            return True, ffmpeg_path
        except Exception as e:
            logger.debug("imageio_ffmpeg fallback for %s failed: %s", name, e, exc_info=True)
    return False, None


@log_call
def check_playwright_browsers() -> tuple[bool, str]:
    """Проверить что Chromium браузер установлен для Playwright/Patchright.

    Checks not just that a chromium-XXXX directory exists, but that
    the actual chrome binary is present inside it.
    """
    pw_paths = []
    if getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None):
        # Bundled app
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        pw_paths.append(os.path.join(base, "pw-browsers"))
        # macOS .app bundle
        if sys.platform == "darwin":
            app_contents = os.path.dirname(os.path.dirname(sys.executable))
            pw_paths.append(os.path.join(app_contents, "Frameworks", "pw-browsers"))

    # Env variable
    env_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env_path:
        pw_paths.append(env_path)

    # Default locations
    if sys.platform == "darwin":
        pw_paths.append(os.path.expanduser("~/Library/Caches/ms-playwright"))
    elif sys.platform == "win32":
        pw_paths.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright"))

    # Chrome binary names per platform
    if sys.platform == "win32":
        chrome_names = ["chrome.exe"]
    elif sys.platform == "darwin":
        # Patchright/Playwright may install as "Chromium.app" or "Google Chrome for Testing.app"
        chrome_names = ["Chromium.app", "Google Chrome for Testing.app"]
    else:
        chrome_names = ["chrome", "chromium"]

    for p in pw_paths:
        if not os.path.isdir(p):
            continue
        for item in os.listdir(p):
            if "chromium" not in item.lower():
                continue
            chromium_dir = os.path.join(p, item)
            if not os.path.isdir(chromium_dir):
                continue
            # Walk into chromium dir to find actual chrome binary
            for root, _dirs, files in os.walk(chromium_dir):
                for fname in files:
                    if fname in chrome_names:
                        return True, os.path.join(root, fname)
                # macOS: check for .app directories (Chromium.app or Google Chrome for Testing.app)
                if sys.platform == "darwin":
                    for d in _dirs:
                        if d in chrome_names:
                            return True, os.path.join(root, d)

    return False, "Chromium not found in: " + ", ".join(pw_paths)


@log_call
def check_data_file(base_dir: str, filename: str) -> tuple[bool, str]:
    """Проверить что data-файл присутствует."""
    path = os.path.join(base_dir, filename)
    if os.path.isfile(path):
        size = os.path.getsize(path)
        return True, f"{size} bytes"
    return False, "not found"


@log_call
def run_full_check(base_dir: str | None = None) -> dict:
    """
    Полная проверка всех зависимостей.
    Возвращает dict с результатами.
    """
    if base_dir is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))

    results = {
        "python_packages": {},
        "internal_modules": {},
        "cli_tools": {},
        "data_files": {},
        "browsers": {},
        "summary": {"total": 0, "ok": 0, "fail_critical": 0, "fail_optional": 0},
    }

    # 1. Python packages
    packages = list(PYTHON_PACKAGES)
    if sys.platform == "win32":
        packages.extend(WINDOWS_PACKAGES)

    for pip_name, import_name, severity in packages:
        ok, info = check_python_package(import_name)
        results["python_packages"][import_name] = {
            "ok": ok,
            "pip_name": pip_name,
            "info": info,
            "severity": severity,
        }
        results["summary"]["total"] += 1
        if ok:
            results["summary"]["ok"] += 1
        elif severity == "critical":
            results["summary"]["fail_critical"] += 1
        else:
            results["summary"]["fail_optional"] += 1

    # 2. Internal modules
    for mod_name in INTERNAL_MODULES:
        ok, info = check_python_package(mod_name)
        results["internal_modules"][mod_name] = {"ok": ok, "info": info}
        results["summary"]["total"] += 1
        if ok:
            results["summary"]["ok"] += 1
        else:
            results["summary"]["fail_critical"] += 1

    # 3. CLI tools
    for tool_name, severity in CLI_TOOLS:
        ok, path = check_cli_tool(tool_name)
        results["cli_tools"][tool_name] = {
            "ok": ok,
            "path": path,
            "severity": severity,
        }
        results["summary"]["total"] += 1
        if ok:
            results["summary"]["ok"] += 1
        elif severity == "critical":
            results["summary"]["fail_critical"] += 1
        else:
            results["summary"]["fail_optional"] += 1

    # 4. Playwright browsers
    ok, info = check_playwright_browsers()
    results["browsers"]["chromium"] = {"ok": ok, "info": info}
    results["summary"]["total"] += 1
    if ok:
        results["summary"]["ok"] += 1
    else:
        results["summary"]["fail_critical"] += 1

    # 5. Data files
    for filename in DATA_FILES:
        ok, info = check_data_file(base_dir, filename)
        results["data_files"][filename] = {"ok": ok, "info": info}
        results["summary"]["total"] += 1
        if ok:
            results["summary"]["ok"] += 1
        else:
            results["summary"]["fail_critical"] += 1

    return results


@log_call
def get_missing_pip_packages(results: dict) -> list[str]:
    """Вернуть список pip-пакетов которые нужно установить."""
    missing = []
    for _import_name, info in results.get("python_packages", {}).items():
        if not info["ok"]:
            missing.append(info["pip_name"])
    return list(set(missing))  # уникальные


@log_call
def format_report(results: dict) -> str:
    """Отформатировать результаты в читаемый отчёт."""
    lines = []
    s = results["summary"]
    lines.append("GoldWork Studio — Self-Test Report")
    lines.append(f"Platform: {sys.platform} | Python: {sys.version.split()[0]}")
    lines.append(f"Frozen: {getattr(sys, 'frozen', False)}")
    lines.append(f"{'=' * 50}")
    lines.append(
        f"Total: {s['total']} | OK: {s['ok']} | "
        f"Critical fails: {s['fail_critical']} | Optional fails: {s['fail_optional']}"
    )
    lines.append("")

    # Python packages
    fails = [(k, v) for k, v in results["python_packages"].items() if not v["ok"]]
    if fails:
        lines.append("MISSING PYTHON PACKAGES:")
        for name, info in fails:
            sev = "[CRITICAL]" if info["severity"] == "critical" else "[optional]"
            lines.append(f"  {sev} {info['pip_name']} (import {name}): {info['info']}")
        lines.append("")

    # Internal modules
    fails = [(k, v) for k, v in results["internal_modules"].items() if not v["ok"]]
    if fails:
        lines.append("MISSING INTERNAL MODULES:")
        for name, info in fails:
            lines.append(f"  [CRITICAL] {name}: {info['info']}")
        lines.append("")

    # CLI tools
    fails = [(k, v) for k, v in results["cli_tools"].items() if not v["ok"]]
    if fails:
        lines.append("MISSING CLI TOOLS:")
        for name, info in fails:
            sev = "[CRITICAL]" if info["severity"] == "critical" else "[optional]"
            lines.append(f"  {sev} {name}")
        lines.append("")

    # Browsers
    if not results["browsers"].get("chromium", {}).get("ok"):
        lines.append("MISSING BROWSERS:")
        lines.append(f"  [CRITICAL] Chromium: {results['browsers']['chromium']['info']}")
        lines.append("")

    # Data files
    fails = [(k, v) for k, v in results["data_files"].items() if not v["ok"]]
    if fails:
        lines.append("MISSING DATA FILES:")
        for name, _info in fails:
            lines.append(f"  [CRITICAL] {name}")
        lines.append("")

    if s["fail_critical"] == 0 and s["fail_optional"] == 0:
        lines.append("ALL CHECKS PASSED!")
    elif s["fail_critical"] == 0:
        lines.append(f"OK (with {s['fail_optional']} optional warnings)")
    else:
        lines.append(f"FAILED: {s['fail_critical']} critical dependencies missing!")
        missing = get_missing_pip_packages(results)
        if missing:
            lines.append(f"\nFix: pip install {' '.join(missing)}")

    return "\n".join(lines)


# ── Standalone mode: run after build to verify ──
if __name__ == "__main__":
    # Add newdesing/ to path for internal module resolution
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    # Add app subdirs
    project_root = os.path.dirname(script_dir)
    for sub in ["app/core", "app/clients", "app/bots"]:
        p = os.path.join(project_root, sub)
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)

    results = run_full_check(script_dir)
    report = format_report(results)
    print(report)

    # Exit code for CI
    if results["summary"]["fail_critical"] > 0:
        sys.exit(1)
    sys.exit(0)
