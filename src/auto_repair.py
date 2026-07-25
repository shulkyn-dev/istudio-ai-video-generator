"""
GoldWork Studio — Auto-Repair Module
Автоматическая установка отсутствующих зависимостей.

Работает в двух режимах:
  1) startup_auto_repair() — при запуске, если selftest нашёл проблемы
  2) safe_import(name, pip_name) — обёртка: import → если нет → pip install → retry import

Устанавливает пакеты в DATA_DIR/site-packages (не в системный Python),
поэтому работает даже в Nuitka-билде для pure Python пакетов.
"""

import importlib
import logging
import os
import shutil
import subprocess
import sys

from log_utils import log_call

logger = logging.getLogger("goldwork.repair")

# Path for runtime-installed packages (set by main_webview.py)
_RUNTIME_SITE = None


@log_call
def _download_with_ssl_fallback(url: str, dest: str) -> None:
    """Скачать файл по URL с автоматическим fallback при SSL-ошибках.

    В PyInstaller/Nuitka билдах certifi может быть неактуальным,
    поэтому при SSL-ошибке повторяем запрос без верификации.
    """
    import ssl
    import urllib.request

    try:
        urllib.request.urlretrieve(url, dest)
    except (ssl.SSLError, ssl.SSLCertVerificationError, urllib.error.URLError) as ssl_err:
        logger.warning(f"SSL error downloading {url}: {ssl_err}, retrying without verification")
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
        with opener.open(url, timeout=120) as resp, open(dest, "wb") as out:
            shutil.copyfileobj(resp, out)


@log_call
def _add_dll_directories(site_dir: str) -> None:
    """Добавить site-packages и его подпапки в DLL search path (Windows only).

    На Windows 3.8+ DLL ищутся ТОЛЬКО в системных путях + os.add_dll_directory().
    Пакеты с нативным кодом (ctranslate2, tokenizers) содержат .dll файлы
    в своих подпапках — без этого import падает с DLL not found.

    Robust against legacy directories left over by previous installs (Defender
    quarantine, partial uninstalls etc.): if a child path errors out we delete
    it so it stops haunting the next start.
    """
    if sys.platform != "win32":
        return

    def _add_or_purge(path: str) -> None:
        try:
            os.add_dll_directory(path)
        except Exception:
            logger.debug("auto-repair: add_dll_directory(%s) failed; purging", path, exc_info=True)
            try:
                shutil.rmtree(path, ignore_errors=True)
            except Exception:
                pass

    try:
        os.add_dll_directory(site_dir)
    except (OSError, AttributeError):
        return  # os.add_dll_directory not available (Python < 3.8) or site_dir gone

    try:
        entries = list(os.scandir(site_dir))
    except Exception:
        logger.debug("auto-repair: scandir(%s) failed", site_dir, exc_info=True)
        return

    for entry in entries:
        try:
            if not entry.is_dir():
                continue
        except Exception:
            continue
        _add_or_purge(entry.path)
        try:
            sub_entries = list(os.scandir(entry.path))
        except Exception:
            continue
        for sub in sub_entries:
            try:
                if sub.is_dir():
                    _add_or_purge(sub.path)
            except Exception:
                continue


@log_call
def _get_runtime_site():
    """Get runtime site-packages directory."""
    global _RUNTIME_SITE
    if _RUNTIME_SITE:
        return _RUNTIME_SITE

    if sys.platform == "darwin":
        data_dir = os.path.join(
            os.path.expanduser("~"), "Library", "Application Support", "GoldWorkStudio"
        )
    else:
        data_dir = os.path.join(os.path.expanduser("~"), "AppData", "Local", "GoldWorkStudio")
    _RUNTIME_SITE = os.path.join(data_dir, "site-packages")
    os.makedirs(_RUNTIME_SITE, exist_ok=True)

    if _RUNTIME_SITE not in sys.path:
        sys.path.insert(0, _RUNTIME_SITE)

    # Добавляем DLL search paths для уже установленных пакетов с нативным кодом
    _add_dll_directories(_RUNTIME_SITE)

    return _RUNTIME_SITE


@log_call
def _find_pip():
    """Find pip command. Returns list like ['python', '-m', 'pip'] or ['pip3'].

    Tests each candidate with --version before accepting (avoids Windows Store
    'py' stub that returns exit code 49 instead of running Python).
    """

    @log_call
    def _test(cmd):
        try:
            r = subprocess.run(cmd + ["--version"], capture_output=True, text=True, timeout=10)
            return r.returncode == 0
        except Exception:
            return False

    if sys.platform == "win32":
        # Try python -m pip first (python3/python before py to avoid Store stub)
        for candidate in ["python3", "python", "py"]:
            if shutil.which(candidate):
                cmd = [candidate, "-m", "pip"]
                if _test(cmd):
                    return cmd
        for candidate in ["pip3", "pip"]:
            if shutil.which(candidate):
                cmd = [candidate]
                if _test(cmd):
                    return cmd
    else:
        # Try python3 -m pip first — Homebrew/pyenv Python has newer pip
        # than macOS system pip3 (which can be ancient, e.g. 21.2.4)
        for candidate in ["python3", "python"]:
            if shutil.which(candidate):
                cmd = [candidate, "-m", "pip"]
                if _test(cmd):
                    return cmd
        for candidate in ["pip3", "pip"]:
            if shutil.which(candidate):
                cmd = [candidate]
                if _test(cmd):
                    return cmd

    # Fallback: use sys.executable -m pip — BUT NEVER in frozen builds!
    # In Nuitka --onefile / PyInstaller, sys.executable = the app .exe itself.
    # Running "GoldWork_Studio.exe -m pip" re-launches the ENTIRE application,
    # causing an infinite fork bomb (each instance spawns another via auto_repair).
    _is_frozen = (
        getattr(sys, "frozen", False)  # PyInstaller
        or getattr(sys, "_MEIPASS", None) is not None  # PyInstaller onefile
        or "__compiled__" in dir()  # Nuitka (compiled module)
        or os.path.basename(sys.executable).lower().startswith("goldwork")  # safety net
    )
    if not _is_frozen:
        cmd = [sys.executable, "-m", "pip"]
        if _test(cmd):
            return cmd
    else:
        # Frozen build: try to find a standalone pip in PATH (safe, won't re-launch app)
        for candidate in ["pip3", "pip", "python3", "python"]:
            full = shutil.which(candidate)
            if full:
                # Make sure it's NOT our own executable (avoid fork bomb)
                if os.path.realpath(full) == os.path.realpath(sys.executable):
                    continue
                if candidate in ("python3", "python"):
                    cmd = [full, "-m", "pip"]
                else:
                    cmd = [full]
                if _test(cmd):
                    return cmd
        logger.warning("Frozen build: no external pip found in PATH")

    return None


@log_call
def _ensure_embedded_python() -> list[str] | None:
    """Скачать и закешировать embedded Python для pip-операций во frozen-билдах.

    Windows: Python embeddable package с python.org (~11MB zip).
    macOS: Поиск системного python3 по известным путям + ensurepip.

    Результат кешируется в GoldWorkStudio/embedded-python/.
    Возвращает pip-команду вида ['/path/to/python', '-m', 'pip'] или None.
    """
    import zipfile

    # Определяем директорию для embedded python
    if sys.platform == "darwin":
        data_dir = os.path.join(
            os.path.expanduser("~"),
            "Library",
            "Application Support",
            "GoldWorkStudio",
            "embedded-python",
        )
    else:
        data_dir = os.path.join(
            os.path.expanduser("~"),
            "AppData",
            "Local",
            "GoldWorkStudio",
            "embedded-python",
        )

    python_exe_name = "python.exe" if sys.platform == "win32" else "python3"
    python_exe = os.path.join(data_dir, python_exe_name)

    @log_call
    def _test_pip(cmd: list[str]) -> bool:
        """Проверить что pip-команда работает."""
        try:
            r = subprocess.run(cmd + ["--version"], capture_output=True, text=True, timeout=15)
            return r.returncode == 0
        except Exception:
            return False

    # --- Проверяем кеш: если уже скачан и работает ---
    if os.path.isfile(python_exe):
        # Проверяем что закешированная версия совпадает с билдом
        try:
            r = subprocess.run(
                [python_exe, "-c", "import sys; print(sys.version_info[1])"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            cached_minor = int(r.stdout.strip()) if r.returncode == 0 else -1
        except Exception:
            cached_minor = -1

        build_minor = sys.version_info[1]
        if cached_minor == build_minor:
            pip_cmd = [python_exe, "-m", "pip"]
            if _test_pip(pip_cmd):
                logger.info(f"Embedded Python 3.{cached_minor} already cached: {python_exe}")
                return pip_cmd
            else:
                logger.warning("Embedded Python cached but pip broken, re-downloading...")
                shutil.rmtree(data_dir, ignore_errors=True)
        else:
            # Версия не совпадает — удаляем старый кеш (например 3.11 при билде 3.12)
            logger.warning(
                f"Embedded Python 3.{cached_minor} cached but build is 3.{build_minor}, "
                "re-downloading matching version..."
            )
            shutil.rmtree(data_dir, ignore_errors=True)

    # --- macOS: ищем системный python3 с СОВПАДАЮЩЕЙ версией, иначе скачиваем ---
    if sys.platform == "darwin":
        import platform as _plat
        import tarfile

        build_minor = sys.version_info[1]

        # 1. Проверяем системный python3 — версия ДОЛЖНА совпадать с билдом
        mac_python_paths = [
            "/opt/homebrew/bin/python3",  # Homebrew Apple Silicon
            "/usr/local/bin/python3",  # Homebrew Intel
            "/usr/bin/python3",  # Xcode Command Line Tools
        ]
        for py_path in mac_python_paths:
            if not os.path.isfile(py_path):
                continue
            # Проверяем версию — несовпадающая версия даст ABI mismatch
            try:
                r = subprocess.run(
                    [py_path, "-c", "import sys; print(sys.version_info[1])"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                py_minor = int(r.stdout.strip()) if r.returncode == 0 else -1
            except Exception:
                py_minor = -1

            if py_minor != build_minor:
                logger.info(
                    f"System {py_path} is 3.{py_minor}, build needs 3.{build_minor} — skipping"
                )
                continue

            pip_cmd = [py_path, "-m", "pip"]
            if _test_pip(pip_cmd):
                logger.info(f"Found matching system python3.{build_minor} with pip: {py_path}")
                return pip_cmd
            # python3 есть, но pip нет — пробуем ensurepip
            logger.info(f"python3 found at {py_path} but no pip — trying ensurepip...")
            try:
                r = subprocess.run(
                    [py_path, "-m", "ensurepip", "--default-pip"],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if r.returncode == 0 and _test_pip(pip_cmd):
                    logger.info(f"ensurepip succeeded for {py_path}")
                    return pip_cmd
            except Exception as e:
                logger.debug(f"ensurepip failed for {py_path}: {e}")

        # 2. Нет подходящего системного python3 — скачиваем standalone Python
        #    (python-build-standalone install_only builds, ~30MB compressed)
        #    Repo moved: indygreg → astral-sh (2025+)
        _MAC_STANDALONE = {
            11: ("3.11.12", "20250409"),
            12: ("3.12.10", "20250409"),
            13: ("3.13.3", "20250409"),
            14: ("3.14.3", "20260325"),
        }
        info = _MAC_STANDALONE.get(build_minor)
        if not info:
            logger.error(
                f"No standalone Python URL for macOS 3.{build_minor}. "
                f"Known: {list(_MAC_STANDALONE.keys())}"
            )
            return None

        version, tag = info
        machine = _plat.machine()
        arch = "aarch64" if machine == "arm64" else "x86_64"
        # Try astral-sh first (new home), fallback to indygreg (old home)
        url = (
            f"https://github.com/astral-sh/python-build-standalone/releases/download/"
            f"{tag}/cpython-{version}+{tag}-{arch}-apple-darwin-install_only.tar.gz"
        )

        os.makedirs(data_dir, exist_ok=True)
        tar_path = os.path.join(data_dir, "python-standalone.tar.gz")

        # Fallback URL: old repo (indygreg) for older tags
        url_fallback = (
            f"https://github.com/indygreg/python-build-standalone/releases/download/"
            f"{tag}/cpython-{version}+{tag}-{arch}-apple-darwin-install_only.tar.gz"
        )

        try:
            logger.info(f"Downloading standalone Python {version} for macOS ({machine})...")
            try:
                _download_with_ssl_fallback(url, tar_path)
            except Exception as dl_err:
                logger.warning(f"Primary URL failed: {dl_err}, trying fallback...")
                _download_with_ssl_fallback(url_fallback, tar_path)

            logger.info("Extracting standalone Python...")
            with tarfile.open(tar_path, "r:gz") as tf:
                tf.extractall(data_dir, filter="data")

            try:
                os.remove(tar_path)
            except OSError:
                logger.debug("auto-repair file operation failed", exc_info=True)

            # Убираем macOS quarantine-атрибут (Gatekeeper блокирует неподписанные бинарники)
            python_dir = os.path.join(data_dir, "python")
            subprocess.run(
                ["xattr", "-dr", "com.apple.quarantine", python_dir],
                capture_output=True,
                timeout=30,
            )

            # install_only builds extract to python/bin/python3
            standalone_bin = os.path.join(python_dir, "bin", "python3")
            if not os.path.isfile(standalone_bin):
                logger.error(f"Standalone Python extracted but {standalone_bin} not found")
                shutil.rmtree(data_dir, ignore_errors=True)
                return None

            os.chmod(standalone_bin, 0o755)

            # Symlink для кеширования (data_dir/python3 → python/bin/python3)
            if not os.path.exists(python_exe):
                try:
                    os.symlink(standalone_bin, python_exe)
                except OSError:
                    logger.debug("auto-repair file operation failed", exc_info=True)

            # Убедимся что pip работает
            pip_cmd = [standalone_bin, "-m", "pip"]
            if not _test_pip(pip_cmd):
                logger.info("pip not found in standalone Python — bootstrapping with ensurepip...")
                r = subprocess.run(
                    [standalone_bin, "-m", "ensurepip", "--default-pip"],
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if r.returncode != 0 or not _test_pip(pip_cmd):
                    logger.error(f"Cannot bootstrap pip in standalone Python: {r.stderr[-300:]}")
                    shutil.rmtree(data_dir, ignore_errors=True)
                    return None

            logger.info(f"Standalone Python {version} ready: {standalone_bin}")
            return pip_cmd

        except Exception as e:
            logger.error(f"Standalone Python download failed: {e}")
            shutil.rmtree(data_dir, ignore_errors=True)
            return None

    # --- Windows: скачиваем embedded Python ---
    # КРИТИЧНО: версия embedded Python ДОЛЖНА совпадать с версией в билде (sys.version_info),
    # иначе pip скачает wheels с неправильным ABI (cp311 вместо cp312) и import упадёт.
    # Маппинг: minor version → последний известный patch на python.org
    _EMBED_VERSIONS = {
        11: "3.11.9",
        12: "3.12.10",
        13: "3.13.3",
        14: "3.14.3",
    }
    build_minor = sys.version_info[1]
    embed_version = _EMBED_VERSIONS.get(build_minor)
    if not embed_version:
        logger.error(
            f"No embedded Python URL for build version 3.{build_minor}. "
            f"Known: {list(_EMBED_VERSIONS.keys())}"
        )
        return None

    embed_url = (
        f"https://www.python.org/ftp/python/{embed_version}/python-{embed_version}-embed-amd64.zip"
    )
    get_pip_url = "https://bootstrap.pypa.io/get-pip.py"
    pth_tag = f"python3{build_minor}"  # python311, python312, python313

    os.makedirs(data_dir, exist_ok=True)
    zip_path = os.path.join(data_dir, "python-embed.zip")
    get_pip_path = os.path.join(data_dir, "get-pip.py")

    try:
        # 1. Скачиваем embedded Python zip (~11MB)
        logger.info(f"Downloading embedded Python {embed_version} for Windows...")
        _download_with_ssl_fallback(embed_url, zip_path)

        # 2. Распаковываем
        logger.info("Extracting embedded Python...")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(data_dir)

        # Удаляем архив
        try:
            os.remove(zip_path)
        except OSError:
            logger.debug("auto-repair file operation failed", exc_info=True)

        # 3. CRITICAL: раскомментировать "import site" в pythonXYZ._pth
        # Без этого pip не может найти свои пакеты
        pth_file = os.path.join(data_dir, f"{pth_tag}._pth")
        if os.path.isfile(pth_file):
            try:
                with open(pth_file, encoding="utf-8") as f:
                    content = f.read()
                new_content = content.replace("#import site", "import site")
                with open(pth_file, "w", encoding="utf-8") as f:
                    f.write(new_content)
                logger.info(f"Enabled 'import site' in {pth_tag}._pth")
            except Exception as e:
                logger.warning(f"Could not edit {pth_tag}._pth: {e}")
        else:
            # Попробовать найти любой .pth файл (на случай нестандартного имени)
            for f in os.listdir(data_dir):
                if f.endswith("._pth"):
                    pth_file = os.path.join(data_dir, f)
                    try:
                        with open(pth_file, encoding="utf-8") as fh:
                            content = fh.read()
                        new_content = content.replace("#import site", "import site")
                        with open(pth_file, "w", encoding="utf-8") as fh:
                            fh.write(new_content)
                        logger.info(f"Enabled 'import site' in {f}")
                    except Exception as e:
                        logger.warning(f"Could not edit {f}: {e}")
                    break

        # 4. Скачиваем и запускаем get-pip.py
        logger.info("Installing pip via get-pip.py...")
        _download_with_ssl_fallback(get_pip_url, get_pip_path)

        r = subprocess.run(
            [python_exe, get_pip_path, "--no-warn-script-location"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if r.returncode != 0:
            logger.error(f"get-pip.py failed: {r.stderr[-500:]}")
            shutil.rmtree(data_dir, ignore_errors=True)
            return None

        # Удаляем get-pip.py
        try:
            os.remove(get_pip_path)
        except OSError:
            logger.debug("auto-repair file operation failed", exc_info=True)

        # 5. Проверяем что pip работает
        pip_cmd = [python_exe, "-m", "pip"]
        if _test_pip(pip_cmd):
            logger.info(f"Embedded Python {embed_version} ready: {python_exe}")
            return pip_cmd

        logger.error("Embedded Python installed but pip --version fails")
        shutil.rmtree(data_dir, ignore_errors=True)
        return None

    except Exception as e:
        logger.error(f"Embedded Python setup failed: {e}")
        shutil.rmtree(data_dir, ignore_errors=True)
        return None


@log_call
def _cleanup_wrong_abi_files(site_dir: str, build_minor: int) -> None:
    """Удалить .pyd/.so файлы с неправильным ABI из site-packages.

    Если ранее была установка через pip от Python другой версии,
    в site-packages могут остаться .pyd файлы с тегом cp311 при билде cp312.
    Python не подхватит их, но лучше почистить для избежания конфликтов.
    """
    if not os.path.isdir(site_dir):
        return

    correct_tag = f"cp3{build_minor}"  # cp312, cp313...
    wrong_count = 0
    for root, _dirs, files in os.walk(site_dir):
        for fname in files:
            if not (fname.endswith(".pyd") or ".cpython-" in fname):
                continue
            # Файлы вида: _ctranslate2.cp311-win_amd64.pyd
            if ".cp3" in fname and correct_tag not in fname:
                fpath = os.path.join(root, fname)
                try:
                    os.remove(fpath)
                    wrong_count += 1
                except OSError:
                    logger.debug("auto-repair file operation failed", exc_info=True)
    if wrong_count:
        logger.info(f"Cleaned {wrong_count} .pyd files with wrong ABI from {site_dir}")


@log_call
def _is_frozen_build() -> bool:
    """Определить, запущены ли мы внутри Nuitka/PyInstaller билда."""
    return (
        getattr(sys, "frozen", False)
        or getattr(sys, "_MEIPASS", None) is not None
        or "__compiled__" in dir()
        or os.path.basename(sys.executable).lower().startswith("goldwork")
    )


@log_call
def _get_target_python_version() -> str | None:
    """Получить --python-version флаг для pip в frozen-билде.

    В Nuitka/PyInstaller sys.version_info отражает версию Python при компиляции.
    Если pip запущен из ДРУГОГО Python (системного или embedded), он скачает
    wheels для СВОЕЙ версии, а не для версии приложения. --python-version
    заставляет pip скачать wheels с правильным ABI (cp312, cp313 и т.д.).
    """
    if not _is_frozen_build():
        return None
    major, minor = sys.version_info[:2]
    return f"{major}.{minor}"


# Последняя причина неудачи pip_install — для пробрасывания в UI
_last_pip_error: str = ""


@log_call
def pip_install(packages: list[str], quiet: bool = True) -> bool:
    """
    Install packages to runtime site-packages.
    Returns True if successful.

    В frozen-билдах автоматически добавляет --python-version чтобы pip скачивал
    wheels с правильным ABI (совпадающим с версией Python в билде).

    Tries --only-binary=:all: first (fast, no compilation), falls back
    to --prefer-binary if that fails.  Timeout 600s for heavy packages
    like numpy that may need source compilation.
    """
    global _last_pip_error
    _last_pip_error = ""

    # На macOS frozen builds — сразу embedded Python (системный pip обычно
    # от Python 3.9 с pip 21.x, ABI не совпадает с билдом 3.12)
    if _is_frozen_build() and sys.platform == "darwin":
        pip_cmd = _ensure_embedded_python()
        if not pip_cmd:
            pip_cmd = _find_pip()  # fallback к системному pip
    else:
        pip_cmd = _find_pip()

    if not pip_cmd:
        logger.warning("System pip not found — trying embedded Python fallback...")
        pip_cmd = _ensure_embedded_python()
        if not pip_cmd:
            _last_pip_error = (
                "pip не найден. На этом компьютере нет Python. "
                "Установите Python 3.12 с python.org и перезапустите приложение."
            )
            logger.error(
                "pip not found and embedded Python fallback failed — cannot auto-install packages"
            )
            return False
        logger.info(f"Using embedded Python pip: {pip_cmd}")

    site = _get_runtime_site()

    # В frozen-билде pip может быть от ДРУГОГО Python — нужен --python-version
    # чтобы скачать wheels с правильным ABI (cp312 вместо cp311 и т.д.)
    target_ver = _get_target_python_version()
    version_flags = [f"--python-version={target_ver}"] if target_ver else []
    if target_ver:
        # Очистка старых .pyd с неправильным ABI (например cp311 при билде cp312)
        _cleanup_wrong_abi_files(site, sys.version_info[1])
    if target_ver:
        logger.info(f"Frozen build detected, forcing --python-version={target_ver}")

    @log_call
    def _run_pip(extra_flags: list[str], label: str, use_version_flags: bool = True) -> bool:
        global _last_pip_error
        vf = version_flags if use_version_flags else []
        cmd = pip_cmd + ["install", "--target", site, "--upgrade"] + vf + extra_flags
        if quiet:
            cmd.append("-q")
        cmd.extend(packages)
        try:
            logger.info(f"Auto-installing ({label}): {packages} → {site}")
            logger.info(f"pip cmd: {' '.join(cmd)}")
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=600,
            )
            if result.returncode == 0:
                logger.info(f"Auto-install OK ({label}): {packages}")
                importlib.invalidate_caches()
                # Обновляем DLL search paths для новых нативных пакетов
                _add_dll_directories(site)
                return True
            else:
                stderr_tail = result.stderr[-500:] if result.stderr else ""
                stdout_tail = result.stdout[-500:] if result.stdout else ""
                _last_pip_error = stderr_tail or stdout_tail or "pip вернул ошибку без деталей"
                logger.warning(f"Auto-install FAILED ({label}): {stderr_tail}")
                return False
        except subprocess.TimeoutExpired:
            _last_pip_error = "Таймаут 600с — проверьте интернет-соединение"
            logger.error(f"Auto-install TIMEOUT ({label}, 600s): {packages}")
            return False
        except Exception as e:
            _last_pip_error = str(e)
            logger.error(f"Auto-install exception ({label}): {e}")
            return False

    # Attempt 1: binary-only (fastest, no compilation)
    if _run_pip(["--only-binary=:all:"], "binary-only"):
        return True

    # Attempt 2: prefer binary, allow source as fallback
    # --python-version несовместим с --prefer-binary (pip требует --only-binary
    # или --no-deps при --python-version), поэтому убираем version_flags
    if _run_pip(["--prefer-binary"], "prefer-binary", use_version_flags=False):
        return True

    return False


@log_call
def safe_import(import_name: str, pip_name: str | None = None):
    """
    Import a module. If ImportError — auto-install via pip and retry.
    Returns the module or raises ImportError if install also failed.

    Usage:
        requests = safe_import("requests")
        yt_dlp = safe_import("yt_dlp", "yt-dlp")
    """
    try:
        return importlib.import_module(import_name)
    except ImportError:
        logger.debug("auto-repair file operation failed", exc_info=True)

    # Try to install
    pkg = pip_name or import_name
    logger.warning(f"Module '{import_name}' not found — auto-installing '{pkg}'...")

    if pip_install([pkg]):
        try:
            return importlib.import_module(import_name)
        except ImportError as e:
            import platform

            machine = platform.machine()
            if machine in ("arm64", "aarch64"):
                hint = "На Apple Silicon попробуйте установить Python 3.12 с python.org."
            else:
                hint = "Возможная причина: несовместимый процессор (нужен AVX2 для ctranslate2)."
            raise ImportError(f"Пакет {pkg} установлен, но не загружается: {e}. {hint}") from e

    # pip_install failed — use the detailed reason
    detail = _last_pip_error or "неизвестная ошибка"
    raise ImportError(f"Не удалось установить {pkg}: {detail}")


@log_call
def _evict_from_frozen_importer(prefix: str) -> int:
    """Remove modules matching *prefix* from PyInstaller's FrozenImporter toc.

    PyInstaller registers a FrozenImporter on sys.meta_path that intercepts
    imports BEFORE any sys.path-based finder.  It serves .py files from the
    PYZ archive — if a file (e.g. numpy.__config__) is missing in the archive,
    the import fails even though a working copy exists on disk or in
    runtime site-packages.

    By evicting the entries, Python falls through to the standard PathFinder
    which respects sys.path (where runtime site-packages is first).

    Returns number of evicted entries.
    """
    evicted = 0
    for finder in sys.meta_path:
        toc = getattr(finder, "toc", None)
        if toc is None:
            continue
        if isinstance(toc, dict):
            keys = [k for k in toc if k == prefix or k.startswith(prefix + ".")]
            for k in keys:
                del toc[k]
            evicted += len(keys)
        elif isinstance(toc, set):
            keys = {k for k in toc if k == prefix or k.startswith(prefix + ".")}
            toc -= keys
            evicted += len(keys)
    return evicted


@log_call
def fix_numpy_source_dir():
    """
    Fix numpy 'source directory' error in PyInstaller/Nuitka bundles.

    ROOT CAUSE: numpy's __init__.py tries to import __config__.py. If it
    fails, numpy raises "you should not try to import numpy from its source
    directory". In PyInstaller, __config__.py may be missing from the PYZ
    archive or from the on-disk numpy directory.

    Strategy (DO NOT evict from FrozenImporter — it breaks numpy!):
    1. Remove dist-info/licenses/ shadow dirs that confuse namespace resolution
    2. Clean sys.path of shadow namespace paths
    3. Create __config__.py and _distributor_init.py on disk if missing
    4. Remove source-tree markers (conftest.py, _build_utils, setup.py)
    5. Clear cached broken modules and verify import
    6. Only as LAST resort: evict from FrozenImporter + pip install
    """
    if not (getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None)):
        return  # Only needed in bundled app

    # DO NOT evict numpy from FrozenImporter here!
    # FrozenImporter has the COMPLETE numpy (all .py from PYZ archive).
    # Evicting forces fallback to on-disk files which are incomplete.

    search_roots = []

    if sys.platform == "darwin":
        exe_dir = os.path.dirname(sys.executable)
        app_contents = os.path.dirname(exe_dir)
        search_roots.append(os.path.join(app_contents, "Frameworks"))
        search_roots.append(os.path.join(app_contents, "Resources"))
    else:
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        search_roots.append(base)

    # --- Step 1: Remove dist-info/licenses/ shadow dirs ---
    # numpy 2.4+ has licenses/numpy/ inside dist-info which Python may
    # discover as a namespace package, shadowing the real numpy.
    for root in search_roots:
        if not os.path.isdir(root):
            continue
        try:
            for entry in os.listdir(root):
                if entry.startswith("numpy") and entry.endswith(".dist-info"):
                    licenses_dir = os.path.join(root, entry, "licenses")
                    if os.path.isdir(licenses_dir):
                        shutil.rmtree(licenses_dir, ignore_errors=True)
                        if not os.path.isdir(licenses_dir):
                            logger.info(f"numpy fix: removed {licenses_dir}")
        except OSError as e:
            logger.debug(f"numpy fix: error scanning {root}: {e}")

    # --- Step 2: Clean sys.path of shadow namespace paths ---
    original_len = len(sys.path)
    sys.path[:] = [
        p
        for p in sys.path
        if not any(
            marker in p.replace("\\", "/") for marker in ("dist-info/licenses", "/licenses/numpy")
        )
    ]
    removed_count = original_len - len(sys.path)
    if removed_count:
        logger.info(f"numpy fix: removed {removed_count} shadow paths from sys.path")

    importlib.invalidate_caches()

    # --- Step 3: Fix __config__.py on disk ---
    # Even if FrozenImporter serves numpy, it may look for __config__.py on disk
    numpy_dir = None
    for root in search_roots:
        candidate = os.path.join(root, "numpy")
        if os.path.isdir(candidate):
            numpy_dir = candidate
            break

    if numpy_dir:
        config_path = os.path.join(numpy_dir, "__config__.py")
        if not os.path.isfile(config_path):
            try:
                minimal_config = (
                    '"""Minimal __config__.py for bundled numpy."""\n'
                    "def show(mode='stdout'):\n"
                    '    return "numpy bundled in GoldWork Studio"\n'
                )
                with open(config_path, "w", encoding="utf-8") as f:
                    f.write(minimal_config)
                logger.info(f"numpy fix: created __config__.py at {config_path}")
            except OSError:
                logger.debug("auto-repair file operation failed", exc_info=True)

        distrib_path = os.path.join(numpy_dir, "_distributor_init.py")
        if not os.path.isfile(distrib_path):
            try:
                with open(distrib_path, "w", encoding="utf-8") as f:
                    f.write('"""Distributor init — bundled numpy."""\n')
            except OSError:
                logger.debug("auto-repair file operation failed", exc_info=True)

        # --- Step 4: Remove source-tree markers ---
        for marker in ["conftest.py"]:
            marker_path = os.path.join(numpy_dir, marker)
            if os.path.isfile(marker_path):
                try:
                    os.remove(marker_path)
                except OSError:
                    logger.debug("auto-repair file operation failed", exc_info=True)
        build_utils = os.path.join(numpy_dir, "_build_utils")
        if os.path.isdir(build_utils):
            shutil.rmtree(build_utils, ignore_errors=True)

        for root in search_roots:
            setup_py = os.path.join(root, "setup.py")
            if os.path.isfile(setup_py):
                try:
                    os.remove(setup_py)
                except OSError:
                    logger.debug("auto-repair file operation failed", exc_info=True)

    # --- Step 5: Remove pip-installed stale copies of bundled packages ---
    # All packages below are shipped in the frozen build. If older auto_repair
    # versions (or the "Установить всё" button) pip-installed them into the
    # runtime site-packages, those copies shadow the bundled ones via
    # sys.path[0] and break imports (ABI mismatch, broken dist-info, etc.).
    # Wipe them on every startup so bundled always wins.
    site = _get_runtime_site()
    _cleaned = False
    for pkg_prefix in (
        # Original three (numpy stack)
        "numpy",
        "moviepy",
        "imageio",
        # Whisper stack (bundled since commit 55721eb, 2026-04-09)
        "faster_whisper",
        "ctranslate2",
        "huggingface_hub",
        "tokenizers",
        # YouTube tooling
        "youtube_transcript_api",
        "yt_dlp",
        # HTTP stack
        "requests",
        "httpx",
        "httpcore",
        "aiohttp",
        "urllib3",
        "anyio",
        "h11",
        # Imaging / media
        "PIL",
        "Pillow",
        # TTS
        "edge_tts",
        "gtts",
        # Browser automation
        "playwright",
        "patchright",
        "browserforge",
        # Misc heavy deps that historically broke
        "cryptography",
        "psutil",
    ):
        pkg_dir = os.path.join(site, pkg_prefix)
        if os.path.isdir(pkg_dir):
            logger.info(f"numpy fix: removing stale {pkg_prefix} from runtime site-packages")
            shutil.rmtree(pkg_dir, ignore_errors=True)
            _cleaned = True
        # Also remove dist-info
        try:
            for entry in os.listdir(site):
                if entry.startswith(pkg_prefix) and entry.endswith(".dist-info"):
                    shutil.rmtree(os.path.join(site, entry), ignore_errors=True)
                    _cleaned = True
        except OSError:
            logger.debug("auto-repair file operation failed", exc_info=True)
    if _cleaned:
        importlib.invalidate_caches()

    # --- Step 6: Clear cached broken modules and verify ---
    for mod_name in list(sys.modules.keys()):
        if mod_name == "numpy" or mod_name.startswith("numpy."):
            del sys.modules[mod_name]
    importlib.invalidate_caches()

    try:
        importlib.import_module("numpy")
        logger.info("numpy fix: import numpy OK (FrozenImporter)")
        return  # Success — no need for eviction or pip install
    except Exception as e:
        logger.warning(f"numpy fix: FrozenImporter failed — {e}")

    # --- Step 6: LAST RESORT — evict + pip install ---
    # Only if FrozenImporter can't serve numpy (broken PYZ archive).
    # After eviction, on-disk numpy must be complete (collect_all in spec).
    logger.info("numpy fix: trying eviction as last resort...")
    evicted = _evict_from_frozen_importer("numpy")
    if evicted:
        logger.info(f"numpy fix: evicted {evicted} numpy entries from FrozenImporter")

    # Ensure runtime site-packages is first in sys.path
    site = _get_runtime_site()
    if site in sys.path:
        sys.path.remove(site)
    sys.path.insert(0, site)

    for mod_name in list(sys.modules.keys()):
        if mod_name == "numpy" or mod_name.startswith("numpy."):
            del sys.modules[mod_name]
    importlib.invalidate_caches()

    try:
        importlib.import_module("numpy")
        logger.info("numpy fix: import numpy OK after eviction")
    except Exception as e:
        logger.warning(f"numpy fix: eviction failed too — {e}, trying pip install...")
        pip_install(["numpy"], quiet=False)
        for mod_name in list(sys.modules.keys()):
            if mod_name == "numpy" or mod_name.startswith("numpy."):
                del sys.modules[mod_name]
        importlib.invalidate_caches()
        try:
            importlib.import_module("numpy")
            logger.info("numpy fix: import numpy OK after pip install")
        except Exception as e2:
            logger.error(f"numpy fix: FAILED completely — {e2}")


def _get_repair_stamp_path() -> str:
    """Путь к файлу-метке последнего запуска auto_repair (cooldown)."""
    data_dir = os.path.join(
        os.path.expanduser("~"), "AppData", "Local", "GoldWorkStudio"
    ) if sys.platform != "darwin" else os.path.join(
        os.path.expanduser("~"), "Library", "Application Support", "GoldWorkStudio"
    )
    return os.path.join(data_dir, ".repair_last_run")


def _should_run_repair() -> bool:
    """Возвращает True если со времени последней проверки прошло > 24 часов."""
    import time
    try:
        stamp = _get_repair_stamp_path()
        if os.path.exists(stamp):
            with open(stamp) as f:
                last_run = float(f.read().strip())
            if time.time() - last_run < 86400:  # 24 hours
                return False
    except Exception:
        pass
    return True


def _mark_repair_ran():
    """Записываем время последнего запуска auto_repair."""
    import time
    try:
        stamp = _get_repair_stamp_path()
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        with open(stamp, "w") as f:
            f.write(str(time.time()))
    except Exception:
        pass


@log_call
def startup_auto_repair():
    """
    Run at startup: check all dependencies, auto-install what's missing.
    Returns dict with repair results.

    Оптимизация: запускается не чаще одного раза в 24 часа.
    Раньше запускался при КАЖДОМ старте, добавляя 7–11 секунд задержки.
    Первый запуск (или если нашлись проблемы) всё равно выполняется полностью.
    """
    # Cooldown: пропускаем если недавно уже запускались
    if not _should_run_repair():
        logger.info("Auto-repair skipped (ran within last 24 hours, all dependencies OK)")
        return {"checked": 0, "already_ok": 0, "repaired": 0, "failed": [], "skipped": True}

    # Fix numpy source directory issue before anything else
    try:
        fix_numpy_source_dir()
    except Exception as e:
        logger.debug(f"numpy fix skipped: {e}")

    results = {"checked": 0, "already_ok": 0, "repaired": 0, "failed": []}

    try:
        from selftest import PYTHON_PACKAGES, WINDOWS_PACKAGES, check_python_package
    except ImportError:
        logger.warning("selftest module not found — skipping auto-repair")
        return results

    packages = list(PYTHON_PACKAGES)
    if sys.platform == "win32":
        packages.extend(WINDOWS_PACKAGES)

    # Collect missing packages
    missing = []
    for pip_name, import_name, severity in packages:
        results["checked"] += 1
        ok, _info = check_python_package(import_name)
        if ok:
            results["already_ok"] += 1
        else:
            missing.append((pip_name, import_name, severity))

    if not missing:
        logger.info(f"Auto-repair: all {results['checked']} packages OK")
    else:
        # DO NOT evict packages from FrozenImporter here!
        # Bundled packages (numpy, moviepy, imageio) may fail import due to
        # missing __config__.py etc, but they ARE in the PYZ archive.
        # Evicting them destroys the only working import mechanism.
        # Packages that truly need pip install are simply not in the archive.

        # Try to install all missing at once (faster than one by one)
        pip_names = list(dict.fromkeys(m[0] for m in missing))  # unique, preserve order
        logger.warning(f"Auto-repair: {len(pip_names)} packages missing, installing: {pip_names}")

        if pip_install(pip_names, quiet=False):
            # Clear failed import caches before re-checking
            # (Python caches "module not found" results in sys.modules and finders)
            for _pip, imp_name, _sev in missing:
                if imp_name in sys.modules:
                    del sys.modules[imp_name]
                # Also clear submodules (e.g. numpy.core, moviepy.editor)
                top_pkg = imp_name.split(".")[0]
                for mod_name in list(sys.modules.keys()):
                    if mod_name == top_pkg or mod_name.startswith(top_pkg + "."):
                        del sys.modules[mod_name]
            importlib.invalidate_caches()

            # Re-add runtime site-packages to sys.path (ensure it's first)
            site = _get_runtime_site()
            if site in sys.path:
                sys.path.remove(site)
            sys.path.insert(0, site)

            # Verify what was actually fixed
            for pip_name, import_name, severity in missing:
                ok, _info = check_python_package(import_name)
                if ok:
                    results["repaired"] += 1
                    logger.info(f"  REPAIRED: {import_name}")
                else:
                    results["failed"].append(pip_name)
                    logger.error(f"  STILL MISSING: {import_name} (severity: {severity})")
        else:
            results["failed"] = pip_names

    # ALWAYS check ffmpeg/ffprobe and browsers (not just when pip packages are missing)
    try:
        _ensure_ffmpeg()
        # Verify ffmpeg is actually usable after repair
        if not shutil.which("ffmpeg"):
            results.setdefault("warnings", []).append("ffmpeg: not found in PATH after auto-repair")
    except Exception as e:
        logger.warning(f"FFmpeg auto-install failed: {e}")
        results.setdefault("warnings", []).append(f"ffmpeg: {e}")

    # Also install Playwright browsers if missing
    try:
        from selftest import check_playwright_browsers

        ok, _info = check_playwright_browsers()
        if not ok:
            logger.warning("Auto-repair: installing Chromium...")
            _install_browsers()
            # Verify after install
            ok2, _ = check_playwright_browsers()
            if ok2:
                logger.info("Auto-repair: Chromium installed successfully")
            else:
                logger.warning("Auto-repair: Chromium install may have failed")
                results.setdefault("warnings", []).append("chromium: install may have failed")
    except Exception as e:
        logger.warning(f"Browser auto-install failed: {e}")
        results.setdefault("warnings", []).append(f"chromium: {e}")

    # Записываем метку времени чтобы следующий запуск пропустил проверку (cooldown 24h)
    # Исключение: если что-то не починилось — НЕ пишем метку, чтобы при
    # следующем старте снова попытаться исправить.
    if not results.get("failed"):
        _mark_repair_ran()
    else:
        logger.warning("Auto-repair: some packages still missing — cooldown NOT set, will retry next launch")

    return results


@log_call
def _verify_ffmpeg_binary(ffmpeg_path: str) -> bool:
    """Check that ffmpeg binary is a valid executable by running 'ffmpeg -version'."""
    try:
        import subprocess as _sp

        kwargs = {}
        if sys.platform == "win32":
            si = _sp.STARTUPINFO()
            si.dwFlags |= _sp.STARTF_USESHOWWINDOW
            kwargs["startupinfo"] = si
        result = _sp.run(
            [ffmpeg_path, "-version"],
            capture_output=True,
            timeout=10,
            **kwargs,
        )
        return result.returncode == 0
    except Exception:
        return False


@log_call
def _ensure_ffmpeg():
    """Ensure ffmpeg and ffprobe are available on PATH.

    Strategy:
    0. Check bundled ffmpeg in .app (macOS PyInstaller)
    1. Check if ffmpeg/ffprobe already on PATH — done
    2. Try imageio_ffmpeg bundled binary — add its dir to PATH
    3. Download ffmpeg static build to GoldWorkStudio data dir
    """
    import zipfile

    ffmpeg_ok = shutil.which("ffmpeg")
    ffprobe_ok = shutil.which("ffprobe")
    if ffmpeg_ok and ffprobe_ok:
        return

    # Step 0: macOS — check bundled ffmpeg dir in .app Contents/Frameworks/ffmpeg/
    if sys.platform == "darwin" and (
        getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None)
    ):
        exe_dir = os.path.dirname(sys.executable)
        app_contents = os.path.dirname(exe_dir)
        bundled_ffmpeg_dir = os.path.join(app_contents, "Frameworks", "ffmpeg")
        if os.path.isdir(bundled_ffmpeg_dir):
            # Ensure +x permissions (may be lost during .pkg install)
            for binary_name in ("ffmpeg", "ffprobe"):
                binary_path = os.path.join(bundled_ffmpeg_dir, binary_name)
                if os.path.isfile(binary_path):
                    try:
                        os.chmod(binary_path, 0o755)
                    except OSError:
                        logger.debug("auto-repair file operation failed", exc_info=True)
            # Add to PATH
            if bundled_ffmpeg_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = bundled_ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
                logger.info(f"Bundled ffmpeg dir added to PATH: {bundled_ffmpeg_dir}")
            # Check again
            if shutil.which("ffmpeg") and shutil.which("ffprobe"):
                logger.info("FFmpeg found in bundled .app directory")
                return

    # Step 1: Try imageio_ffmpeg (bundled in Nuitka build)
    # Note: imageio_ffmpeg may have a versioned name (e.g. ffmpeg-win64-v4.2.2.exe)
    # and never bundles ffprobe. We create properly named copies in our data dir.
    try:
        import imageio_ffmpeg

        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        ffmpeg_dir = os.path.dirname(ffmpeg_path)
        if ffmpeg_dir and ffmpeg_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

        # If binary has non-standard name, create a properly named copy in data dir
        ffmpeg_basename = os.path.basename(ffmpeg_path)
        expected_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
        if ffmpeg_basename != expected_name and os.path.isfile(ffmpeg_path):
            if sys.platform == "win32":
                data_dir = os.path.join(
                    os.environ.get("LOCALAPPDATA", ""), "GoldWorkStudio", "ffmpeg"
                )
            else:
                data_dir = os.path.join(
                    os.path.expanduser("~"),
                    "Library",
                    "Application Support",
                    "GoldWorkStudio",
                    "ffmpeg",
                )
            os.makedirs(data_dir, exist_ok=True)
            proper_ffmpeg = os.path.join(data_dir, expected_name)
            if not os.path.isfile(proper_ffmpeg):
                try:
                    shutil.copy2(ffmpeg_path, proper_ffmpeg)
                    if sys.platform != "win32":
                        os.chmod(proper_ffmpeg, 0o755)
                    logger.info(f"Created {expected_name} copy from imageio_ffmpeg")
                except Exception as copy_err:
                    logger.warning(f"Could not copy imageio_ffmpeg binary: {copy_err}")
            if data_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = data_dir + os.pathsep + os.environ.get("PATH", "")

        # Check again
        if shutil.which("ffmpeg") and shutil.which("ffprobe"):
            logger.info("FFmpeg found via imageio_ffmpeg")
            return
    except Exception:
        logger.debug("auto-repair file operation failed", exc_info=True)

    # Step 2: Download static ffmpeg+ffprobe
    if sys.platform == "win32":
        data_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "GoldWorkStudio", "ffmpeg")
        ffmpeg_name, ffprobe_name = "ffmpeg.exe", "ffprobe.exe"
        url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
        archive_ext = "zip"
    elif sys.platform == "darwin":
        data_dir = os.path.join(
            os.path.expanduser("~"),
            "Library",
            "Application Support",
            "GoldWorkStudio",
            "ffmpeg",
        )
        ffmpeg_name, ffprobe_name = "ffmpeg", "ffprobe"
        # evermeet.cx builds — universal macOS static binaries
        url = "https://evermeet.cx/ffmpeg/getrelease/zip"
        archive_ext = "zip"
    else:
        return  # Linux — users install via package manager

    ffmpeg_exe = os.path.join(data_dir, ffmpeg_name)
    ffprobe_exe = os.path.join(data_dir, ffprobe_name)

    # Already downloaded? Verify binaries actually work (not corrupted / wrong arch)
    if os.path.isfile(ffmpeg_exe) and os.path.isfile(ffprobe_exe):
        if _verify_ffmpeg_binary(ffmpeg_exe):
            if data_dir not in os.environ.get("PATH", ""):
                os.environ["PATH"] = data_dir + os.pathsep + os.environ.get("PATH", "")
            logger.info(f"FFmpeg found in {data_dir}")
            return
        else:
            # Corrupted binaries — delete and re-download
            logger.warning("FFmpeg binaries exist but are corrupted, removing for re-download")
            for f in (ffmpeg_exe, ffprobe_exe):
                try:
                    os.remove(f)
                except OSError:
                    logger.debug("auto-repair file operation failed", exc_info=True)

    # Download
    logger.warning(f"FFmpeg not found — downloading static build for {sys.platform}...")
    os.makedirs(data_dir, exist_ok=True)

    archive_path = os.path.join(data_dir, f"ffmpeg.{archive_ext}")

    try:
        _download_with_ssl_fallback(url, archive_path)

        # Extract ffmpeg and ffprobe binaries
        with zipfile.ZipFile(archive_path, "r") as zf:
            for member in zf.namelist():
                basename = os.path.basename(member)
                if basename in (ffmpeg_name, ffprobe_name):
                    with (
                        zf.open(member) as src,
                        open(os.path.join(data_dir, basename), "wb") as dst,
                    ):
                        shutil.copyfileobj(src, dst)

        # Make executable on macOS
        if sys.platform == "darwin":
            for f in (ffmpeg_exe, ffprobe_exe):
                if os.path.isfile(f):
                    os.chmod(f, 0o755)

        # Cleanup archive
        try:
            os.remove(archive_path)
        except OSError:
            logger.debug("auto-repair file operation failed", exc_info=True)

        # Also try to download ffprobe separately on Mac (evermeet has separate archives)
        if sys.platform == "darwin" and not os.path.isfile(ffprobe_exe):
            try:
                ffprobe_url = "https://evermeet.cx/ffmpeg/getrelease/ffprobe/zip"
                ffprobe_zip = os.path.join(data_dir, "ffprobe.zip")
                _download_with_ssl_fallback(ffprobe_url, ffprobe_zip)
                with zipfile.ZipFile(ffprobe_zip, "r") as zf:
                    for member in zf.namelist():
                        if os.path.basename(member) == "ffprobe":
                            with (
                                zf.open(member) as src,
                                open(ffprobe_exe, "wb") as dst,
                            ):
                                shutil.copyfileobj(src, dst)
                            os.chmod(ffprobe_exe, 0o755)
                os.remove(ffprobe_zip)
            except Exception as e2:
                logger.warning(f"FFprobe separate download failed: {e2}")

        # Add to PATH
        if data_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = data_dir + os.pathsep + os.environ.get("PATH", "")

        if os.path.isfile(ffmpeg_exe) and os.path.isfile(ffprobe_exe):
            # Verify extracted binary is valid
            if _verify_ffmpeg_binary(ffmpeg_exe):
                logger.info(f"FFmpeg downloaded and installed to {data_dir}")
            else:
                logger.error("FFmpeg downloaded but binary is corrupted (wrong arch?)")
                for f in (ffmpeg_exe, ffprobe_exe):
                    try:
                        os.remove(f)
                    except OSError:
                        logger.debug("auto-repair file operation failed", exc_info=True)
        else:
            logger.error("FFmpeg download completed but some binaries not found")
    except Exception as e:
        logger.error(f"FFmpeg download failed: {e}")
        # Cleanup archive AND any partially extracted binaries
        for f in (archive_path, ffmpeg_exe, ffprobe_exe):
            try:
                os.remove(f)
            except OSError:
                logger.debug("auto-repair file operation failed", exc_info=True)


@log_call
def _find_driver_node_and_cli(mod_name):
    """Find node binary and cli.js for a browser driver module.

    Checks the module's own driver dir first, then falls back to
    PLAYWRIGHT_NODEJS_PATH env var (set at startup from whichever package has node).

    Returns (node_path, cli_path) or (None, None).
    """
    node_name = "node.exe" if sys.platform == "win32" else "node"
    try:
        mod = __import__(mod_name)
        driver_dir = os.path.join(os.path.dirname(mod.__file__), "driver")
        node = os.path.join(driver_dir, node_name)
        cli = os.path.join(driver_dir, "package", "cli.js")

        if os.path.isfile(node) and os.path.isfile(cli):
            return node, cli

        # Module's own node missing — try PLAYWRIGHT_NODEJS_PATH with this module's cli
        env_node = os.environ.get("PLAYWRIGHT_NODEJS_PATH", "")
        if env_node and os.path.isfile(env_node) and os.path.isfile(cli):
            return env_node, cli

        # Try to find cli from the other package
        for other_mod_name in ("patchright", "playwright"):
            try:
                other_mod = __import__(other_mod_name)
                other_dir = os.path.join(os.path.dirname(other_mod.__file__), "driver")
                other_node = os.path.join(other_dir, node_name)
                other_cli = os.path.join(other_dir, "package", "cli.js")
                if os.path.isfile(other_node) and os.path.isfile(other_cli):
                    return other_node, other_cli
            except ImportError:
                continue
    except ImportError:
        logger.debug("auto-repair file operation failed", exc_info=True)
    return None, None


@log_call
def install_chromium_via_driver(mod_name="patchright"):
    """Install Chromium using bundled driver node binary (works in frozen PyInstaller builds).

    Returns (success: bool, error_msg: str).
    """
    try:
        node, cli = _find_driver_node_and_cli(mod_name)
        if not node:
            return False, f"Driver node not found for {mod_name}"
        if not cli:
            return False, f"Driver cli.js not found for {mod_name}"

        env = os.environ.copy()
        # Keep PLAYWRIGHT_BROWSERS_PATH if set (frozen builds set it to a specific location).
        # If not set, browsers will go to the default system location which is also checked.

        r = subprocess.run(
            [node, cli, "install", "chromium"],
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
            encoding="utf-8",
            errors="replace",
        )
        if r.returncode == 0:
            return True, ""
        return False, (r.stderr or r.stdout or "unknown error")[:300]
    except ImportError:
        return False, f"{mod_name} not available"
    except Exception as e:
        return False, str(e)[:300]


@log_call
def _is_frozen_build() -> bool:
    """Check if running inside a frozen/bundled build (PyInstaller, Nuitka, etc.)."""
    return (
        getattr(sys, "frozen", False)
        or getattr(sys, "_MEIPASS", None) is not None
        or "__compiled__" in dir()
    )


@log_call
def _extract_pw_browsers_tar() -> bool:
    """Extract pw-browsers.tar.gz if it exists but pw-browsers/ directory does not.

    On macOS, the .pkg postinstall normally does this, but if the .app is run
    directly (e.g. from a ZIP), the tar needs to be extracted at runtime.
    """
    if not _is_frozen_build():
        return False

    import tarfile

    exe_dir = os.path.dirname(sys.executable)
    if sys.platform == "darwin":
        app_contents = os.path.dirname(exe_dir)
        search_dirs = [
            os.path.join(app_contents, "Frameworks"),
            os.path.join(app_contents, "Resources"),
        ]
    else:
        search_dirs = [exe_dir]

    for search_dir in search_dirs:
        tar_path = os.path.join(search_dir, "pw-browsers.tar.gz")
        pw_dir = os.path.join(search_dir, "pw-browsers")
        if os.path.isfile(tar_path) and not os.path.isdir(pw_dir):
            try:
                logger.info(f"Extracting pw-browsers.tar.gz from {tar_path}")
                with tarfile.open(tar_path, "r:gz") as tf:
                    tf.extractall(path=search_dir)
                # Make chromium executable
                if os.path.isdir(pw_dir):
                    for root, _dirs, files in os.walk(pw_dir):
                        for fname in files:
                            fp = os.path.join(root, fname)
                            try:
                                os.chmod(fp, os.stat(fp).st_mode | 0o111)
                            except OSError:
                                logger.debug("auto-repair file operation failed", exc_info=True)
                logger.info(f"pw-browsers extracted successfully to {pw_dir}")
                # Remove tar to save space
                try:
                    os.remove(tar_path)
                except OSError:
                    logger.debug("auto-repair file operation failed", exc_info=True)
                return True
            except Exception as e:
                logger.warning(f"Failed to extract pw-browsers.tar.gz: {e}")
    return False


@log_call
def _check_bundled_chromium() -> bool:
    """Check if chromium is already bundled alongside the frozen executable."""
    if not _is_frozen_build():
        return False

    # First: try extracting tar if pw-browsers dir doesn't exist
    _extract_pw_browsers_tar()

    # Check PLAYWRIGHT_BROWSERS_PATH if set
    browsers_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
    if browsers_path and os.path.isdir(browsers_path):
        # Look for any chromium directory inside
        try:
            for entry in os.listdir(browsers_path):
                if "chromium" in entry.lower() and os.path.isdir(
                    os.path.join(browsers_path, entry)
                ):
                    logger.info(f"Bundled chromium found at {os.path.join(browsers_path, entry)}")
                    return True
        except OSError:
            logger.debug("auto-repair file operation failed", exc_info=True)

    # Check common bundled locations relative to executable
    exe_dir = os.path.dirname(sys.executable)
    if sys.platform == "darwin":
        app_contents = os.path.dirname(exe_dir)
        candidates = [
            os.path.join(app_contents, "Frameworks", "pw-browsers"),
            os.path.join(app_contents, "Resources", "pw-browsers"),
        ]
    else:
        candidates = [
            os.path.join(exe_dir, "pw-browsers"),
        ]

    for cand in candidates:
        if os.path.isdir(cand):
            try:
                for entry in os.listdir(cand):
                    if "chromium" in entry.lower():
                        logger.info(f"Bundled chromium found at {os.path.join(cand, entry)}")
                        return True
            except OSError:
                logger.debug("auto-repair file operation failed", exc_info=True)

    return False


@log_call
def _install_browsers():
    """Install Playwright/Patchright Chromium browsers.

    In frozen builds: first check for bundled chromium, skip playwright install
    if the driver module cannot be imported (avoids subprocess failures).
    """
    # In frozen builds, prefer bundled chromium — don't try to install
    if _is_frozen_build():
        if _check_bundled_chromium():
            logger.info("Frozen build: using bundled chromium, skipping install")
            return
        logger.info("Frozen build: no bundled chromium found, attempting driver install")

    installed = False
    errors = []
    for mod_name in ["patchright", "playwright"]:
        # Check if the module is actually importable before trying driver install
        try:
            __import__(mod_name)
        except ImportError:
            logger.debug(f"Chromium install: {mod_name} not importable, skipping")
            errors.append(f"{mod_name}: not importable")
            continue

        ok, err = install_chromium_via_driver(mod_name)
        if ok:
            logger.info(f"Chromium installed via {mod_name} driver")
            installed = True
            break
        elif err:
            logger.warning(f"Chromium install via {mod_name} driver failed: {err}")
            errors.append(f"{mod_name}: {err}")

    if not installed and errors:
        logger.error(f"All chromium install attempts failed: {'; '.join(errors)}")
