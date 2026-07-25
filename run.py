"""
run.py — Dev launcher for IStudio
===================================
Boots IStudio (our own build) using modified source from src/ with the
installed _internal/ as a fallback for compiled modules and HTML assets.

Import priority:
  1. src/           — our modified .py files (highest priority)
  2. src/app/bots   — flat-import alias for bots
  3. src/app/clients
  4. src/app/core
  5. _internal/     — installed .py + .pyd files (goldwork_client, hwid, etc.)
  6. _internal/app/bots, clients, core — fallback
  7. PYZ importer   — compiled-only modules from PYZ.pyz_extracted (e.g. pipeline_orchestrator)

Usage (Python 3.12 required):
    py -V:Astral/CPython3.12.12 run.py
"""

import os
import sys
import marshal
import types
import importlib.util
import importlib.abc

# ── Paths ──────────────────────────────────────────────────────────────────────

_HERE         = os.path.dirname(os.path.abspath(__file__))
SRC_DIR       = os.path.join(_HERE, "src")
FRONTEND_DIR  = os.path.join(SRC_DIR, "frontend")   # our editable HTML/JS/CSS copy
INTERNAL_DIR  = os.path.join(_HERE, "_internal")     # local copy — editable, no C: dependency
PYZ_DIR       = os.path.join(_HERE, "GoldWork_Studio_copy.exe_extracted", "PYZ.pyz_extracted")
MAIN_PYC      = os.path.join(_HERE, "GoldWork_Studio_copy.exe_extracted", "main_webview.pyc")

# Sanity check
for _name, _path in [("SRC_DIR", SRC_DIR), ("FRONTEND_DIR", FRONTEND_DIR),
                      ("INTERNAL_DIR", INTERNAL_DIR),
                      ("PYZ_DIR", PYZ_DIR), ("MAIN_PYC", MAIN_PYC)]:
    if not os.path.exists(_path):
        print(f"[run.py] ERROR: {_name} not found: {_path}")
        sys.exit(1)

# ── PYC importer (for compiled-only modules in PYZ.pyz_extracted) ─────────────

class _PycDirectoryImporter(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """
    Imports Python 3.12 .pyc files directly from a directory.
    Used for modules that only exist as bytecode (e.g. pipeline_orchestrator,
    certifi, account_pool_manager) but not as plain .py source files.

    Inserted BEFORE PathFinder so it wins over namespace-package detection
    when a data-only folder (e.g. _internal/certifi/) lacks __init__.py.
    Skips stdlib and built-in modules to avoid shadowing them.
    """
    # Modules Python provides natively — never shadow these
    _STDLIB = sys.stdlib_module_names  # frozenset, available since Python 3.10

    def __init__(self, directory: str):
        self._dir = directory

    def find_spec(self, fullname, path, target=None):
        # Never shadow stdlib or built-in modules
        top = fullname.split(".")[0]
        if top in self._STDLIB:
            return None
        if top in sys.builtin_module_names:
            return None

        parts = fullname.split(".")

        # Regular module: fullname.pyc
        module_file = os.path.join(self._dir, *parts) + ".pyc"
        if os.path.exists(module_file):
            return importlib.util.spec_from_loader(fullname, self, origin=module_file)

        # Package: fullname/__init__.pyc
        pkg_init = os.path.join(self._dir, *parts, "__init__.pyc")
        if os.path.exists(pkg_init):
            spec = importlib.util.spec_from_loader(
                fullname, self, origin=pkg_init, is_package=True
            )
            _pyc_pkg_dir = os.path.join(self._dir, *parts)
            _locs = [_pyc_pkg_dir]
            # Also include _internal/<pkg>/ so .pyd extension modules are found
            # (e.g. PIL/_imaging.cp312-win_amd64.pyd lives in _internal/PIL/, not PYZ)
            _internal_pkg_dir = os.path.join(INTERNAL_DIR, *parts)
            if os.path.isdir(_internal_pkg_dir):
                _locs.append(_internal_pkg_dir)
            spec.submodule_search_locations = _locs
            return spec

        return None

    def create_module(self, spec):
        return None  # use default module creation

    def exec_module(self, module):
        origin = module.__spec__.origin
        # Guarantee __file__ and __cached__ are in the module dict.
        # Python's import machinery usually does this, but custom loaders can
        # miss it when spec.has_location isn't fully propagated.
        if origin and "__file__" not in module.__dict__:
            module.__dict__["__file__"] = origin
        with open(origin, "rb") as fh:
            data = fh.read()
        # Python 3.12 .pyc header is 16 bytes: magic(4) + flags(4) + ts(4) + size(4)
        code = marshal.loads(data[16:])
        exec(code, module.__dict__)


# ── Pre-load packages that have data-only folders in _internal/ ───────────────
# _internal/certifi/ is a data folder (cacert.pem) with no __init__.py.
# Python's PathFinder sees it as a namespace package and creates an empty module.
# We fix this by manually loading certifi from PYZ BEFORE _internal/ hits sys.path.

def _preload_from_pyc(pkg_name: str, pkg_dir: str) -> None:
    """
    Force-load a package (and its direct submodules) from .pyc files into
    sys.modules so PathFinder never gets a chance to create a namespace package.

    Sets a minimal spec so that code like ``certifi.__spec__.name`` doesn't crash.
    """

    def _make_spec(name: str, origin: str, search_locs=None):
        """Create a minimal ModuleSpec so __spec__.name etc. work."""
        spec = importlib.util.spec_from_loader(
            name,
            loader=None,   # sourceless, no loader needed for the spec object itself
            origin=origin,
            is_package=(search_locs is not None),
        )
        if search_locs is not None:
            spec.submodule_search_locations = search_locs
        return spec

    def _exec_pyc(mod: types.ModuleType, pyc_path: str) -> None:
        with open(pyc_path, "rb") as _fh:
            _raw = _fh.read()
        exec(marshal.loads(_raw[16:]), mod.__dict__)

    # 1. Load every direct submodule .pyc first so relative imports in __init__ work
    if os.path.isdir(pkg_dir):
        for _entry in sorted(os.listdir(pkg_dir)):
            if _entry.endswith(".pyc") and _entry != "__init__.pyc":
                _sub_name = _entry[:-4]
                _full_sub = f"{pkg_name}.{_sub_name}"
                if _full_sub in sys.modules:
                    continue
                _sub_file = os.path.join(pkg_dir, _entry)
                _sub_mod = types.ModuleType(_full_sub)
                _sub_mod.__name__    = _full_sub
                _sub_mod.__package__ = pkg_name
                _sub_mod.__loader__  = None
                _sub_mod.__file__    = _sub_file
                _sub_mod.__spec__    = _make_spec(_full_sub, _sub_file)
                sys.modules[_full_sub] = _sub_mod
                _exec_pyc(_sub_mod, _sub_file)

    # 2. Load __init__.pyc
    _init_pyc = os.path.join(pkg_dir, "__init__.pyc")
    if not os.path.exists(_init_pyc):
        return
    _pkg_mod = types.ModuleType(pkg_name)
    _pkg_mod.__name__    = pkg_name
    _pkg_mod.__package__ = pkg_name
    _pkg_mod.__loader__  = None
    _pkg_mod.__file__    = _init_pyc
    _pkg_mod.__path__    = [pkg_dir]
    _pkg_mod.__spec__    = _make_spec(pkg_name, _init_pyc, search_locs=[pkg_dir])
    sys.modules[pkg_name] = _pkg_mod
    _exec_pyc(_pkg_mod, _init_pyc)


# ── Synthetic certifi stub ────────────────────────────────────────────────────
# The PYZ certifi.core.where() uses importlib.resources.files("certifi") which
# fails with any fake or patched spec (even after patching the function).
# The _internal/certifi/ folder is data-only (cacert.pem, no __init__.py) so
# PathFinder makes it a namespace package with no code.
#
# Fix: inject a minimal synthetic certifi + certifi.core into sys.modules BEFORE
# any other code runs.  where() simply returns the hard-coded cacert.pem path.
# All callers work: `certifi.where()`, `from certifi import where`, and
# `from certifi.core import where` all resolve through sys.modules first.
_CACERT_PEM = os.path.join(INTERNAL_DIR, "certifi", "cacert.pem")

def _certifi_where(_p=_CACERT_PEM):
    return _p

def _certifi_contents():
    return ["cacert.pem"]

_certifi_core_stub = types.ModuleType("certifi.core")
_certifi_core_stub.__name__    = "certifi.core"
_certifi_core_stub.__package__ = "certifi"
_certifi_core_stub.__loader__  = None
_certifi_core_stub.__file__    = os.path.join(INTERNAL_DIR, "certifi", "core.py")
_certifi_core_stub.__spec__    = importlib.util.spec_from_loader(
    "certifi.core", loader=None
)
_certifi_core_stub.where       = _certifi_where
_certifi_core_stub.contents    = _certifi_contents
sys.modules["certifi.core"]    = _certifi_core_stub

_certifi_pkg_stub = types.ModuleType("certifi")
_certifi_pkg_stub.__name__     = "certifi"
_certifi_pkg_stub.__package__  = "certifi"
_certifi_pkg_stub.__loader__   = None
_certifi_pkg_stub.__path__     = [os.path.join(INTERNAL_DIR, "certifi")]
_certifi_pkg_stub.__file__     = os.path.join(INTERNAL_DIR, "certifi", "__init__.py")
_certifi_pkg_stub.__spec__     = importlib.util.spec_from_loader(
    "certifi", loader=None, is_package=True
)
_certifi_pkg_stub.where        = _certifi_where
_certifi_pkg_stub.contents     = _certifi_contents
_certifi_pkg_stub.core         = _certifi_core_stub
sys.modules["certifi"]         = _certifi_pkg_stub

del _certifi_core_stub, _certifi_pkg_stub, _certifi_where, _certifi_contents


# ── Pre-load PIL from PYZ (before PathFinder creates a namespace package) ──────
# Problem: _internal/PIL/ has .pyd C-extensions but NO __init__.pyc.
# PathFinder sees _internal/PIL/ first → creates namespace package → PIL.__init__
# never runs → `__version__` missing → ImportError → thumbnails silently broken.
# Fix: inject PIL into sys.modules from PYZ *before* _internal/ hits sys.path,
# with __path__ including _internal/PIL/ so C extensions (.pyd) are still found.
_PIL_PYZ_DIR      = os.path.join(PYZ_DIR, "PIL")
_PIL_INTERNAL_DIR = os.path.join(INTERNAL_DIR, "PIL")

if os.path.exists(os.path.join(_PIL_PYZ_DIR, "__init__.pyc")) and "PIL" not in sys.modules:
    # Pre-load PIL._version so __init__.pyc can do `from ._version import __version__`
    _pv_pyc = os.path.join(_PIL_PYZ_DIR, "_version.pyc")
    if os.path.exists(_pv_pyc):
        _pv = types.ModuleType("PIL._version")
        _pv.__name__ = "PIL._version"; _pv.__package__ = "PIL"
        _pv.__file__ = _pv_pyc; _pv.__loader__ = None
        sys.modules["PIL._version"] = _pv
        with open(_pv_pyc, "rb") as _fh:
            exec(marshal.loads(_fh.read()[16:]), _pv.__dict__)
        del _pv, _pv_pyc
    # Build PIL package: __path__ = [PYZ/PIL, _internal/PIL] so both .pyc and .pyd load
    _pil_path = [_PIL_PYZ_DIR]
    if os.path.isdir(_PIL_INTERNAL_DIR):
        _pil_path.append(_PIL_INTERNAL_DIR)
    _pil_mod = types.ModuleType("PIL")
    _pil_mod.__name__    = "PIL"
    _pil_mod.__package__ = "PIL"
    _pil_mod.__loader__  = None
    _pil_mod.__path__    = _pil_path
    _pil_mod.__file__    = os.path.join(_PIL_PYZ_DIR, "__init__.pyc")
    _pil_mod.__spec__    = importlib.util.spec_from_loader("PIL", loader=None, is_package=True)
    if _pil_mod.__spec__:
        _pil_mod.__spec__.submodule_search_locations = list(_pil_path)
    sys.modules["PIL"] = _pil_mod
    with open(_pil_mod.__file__, "rb") as _fh:
        exec(marshal.loads(_fh.read()[16:]), _pil_mod.__dict__)
    del _pil_mod, _pil_path

del _PIL_PYZ_DIR, _PIL_INTERNAL_DIR


# ── sys.path setup ─────────────────────────────────────────────────────────────

# 1. Our modified source — must be first so it shadows _internal/
sys.path.insert(0, SRC_DIR)
sys.path.insert(1, os.path.join(SRC_DIR, "app", "bots"))
sys.path.insert(2, os.path.join(SRC_DIR, "app", "clients"))
sys.path.insert(3, os.path.join(SRC_DIR, "app", "core"))

# 2. Installed app — .py and .pyd files (goldwork_client, hwid, protection, clone_api)
# Insert at position 4 (right after our src dirs) so _internal/ packages like
# certifi, webview, etc. take precedence over the system Python's site-packages.
_insert_pos = 4
for _sub in ("", "app/bots", "app/clients", "app/core"):
    _p = os.path.join(INTERNAL_DIR, _sub.replace("/", os.sep)) if _sub else INTERNAL_DIR
    if _p not in sys.path:
        sys.path.insert(_insert_pos, _p)
        _insert_pos += 1

# 3. PYZ extracted modules — append AFTER PathFinder.
#    certifi is already in sys.modules (pre-loaded above), so it no longer needs
#    to be intercepted early.  All other compiled-only modules (pipeline_orchestrator,
#    account_manager, …) have NO source in _internal/, so PathFinder naturally misses
#    them and our importer picks them up as a last resort.
#    Packages with source in _internal/ (webview, PIL, numpy, …) are found by
#    PathFinder first — we don't shadow them.
sys.meta_path.append(_PycDirectoryImporter(PYZ_DIR))


# ── Pre-load proxy_tools (required by _internal/webview/__init__.py line 24) ──
# proxy_tools has no source in _internal/ — it's compiled-only in PYZ.
# We must load it into sys.modules BEFORE PathFinder picks up _internal/webview/,
# otherwise webview/__init__.py crashes with ModuleNotFoundError on first import.
_proxy_tools_pyc = os.path.join(PYZ_DIR, "proxy_tools.pyc")
if os.path.exists(_proxy_tools_pyc):
    _pt_mod = types.ModuleType("proxy_tools")
    _pt_mod.__name__    = "proxy_tools"
    _pt_mod.__package__ = ""
    _pt_mod.__loader__  = None
    _pt_mod.__file__    = _proxy_tools_pyc
    _pt_mod.__spec__    = importlib.util.spec_from_loader(
        "proxy_tools", loader=None, origin=_proxy_tools_pyc
    )
    sys.modules["proxy_tools"] = _pt_mod
    with open(_proxy_tools_pyc, "rb") as _fh:
        _raw = _fh.read()
    exec(marshal.loads(_raw[16:]), _pt_mod.__dict__)
    del _pt_mod, _raw, _fh
del _proxy_tools_pyc


# ── Dev-mode patches ───────────────────────────────────────────────────────────
# Stub out startup_auto_repair so it doesn't try to pip-install into the
# shared GoldWorkStudio/site-packages folder (which is locked by the running
# installed app and causes a PermissionError + 60-second hang).
try:
    import auto_repair as _ar
    _ar.startup_auto_repair = lambda: {"skipped": True, "reason": "dev_mode"}
except Exception:
    pass  # auto_repair not yet importable — main_webview will import it later


# ── Timing override — BATCH_SIZE=1 to reduce reCAPTCHA rate limits ─────────────
def _patch_timing():
    try:
        import timing_config as _tc
        for _mode, _vals in {
            "TURBO":  dict(POLL_INTERVAL_MS=10000, STAGGER_DELAY_MS=5000,  BATCH_SIZE=1, COOLDOWN_S=40,  RETRY_429_COOLDOWN_S=40),
            "NORMAL": dict(POLL_INTERVAL_MS=4000,  STAGGER_DELAY_MS=15000, BATCH_SIZE=1, COOLDOWN_S=60,  RETRY_429_COOLDOWN_S=60),
            "SAFE":   dict(POLL_INTERVAL_MS=5000,  STAGGER_DELAY_MS=30000, BATCH_SIZE=1, COOLDOWN_S=120, RETRY_429_COOLDOWN_S=120),
        }.items():
            _cfg = getattr(_tc, _mode, None)
            if _cfg is None:
                continue
            for _k, _v in _vals.items():
                if hasattr(_cfg, _k):
                    setattr(_cfg, _k, _v)
        print("[run.py] timing_config patched — BATCH_SIZE=1 for all modes")
    except Exception as _e:
        print(f"[run.py] timing patch skipped: {_e}")

_patch_timing()
del _patch_timing


# ── Account diagnostics — readable log ────────────────────────────────────────
import datetime as _dt
_DIAG_LOG = os.path.join(_HERE, "run_diagnostics.log")

def _diag(msg):
    ts = _dt.datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] [ACC] {msg}"
    print(line)
    try:
        with open(_DIAG_LOG, "a", encoding="utf-8") as _f:
            _f.write(line + "\n")
    except Exception:
        pass

_diag("IStudio started — diagnostics active → " + _DIAG_LOG)

def _patch_account_diagnostics():
    try:
        from turbo_rate_limiter import TurboRateLimiter as _TRL
        _orig_trigger = _TRL.trigger_rate_limit
        _orig_clear   = _TRL.clear_rate_limit

        def _trigger(self, account_id, error_message, cooldown_seconds):
            _orig_trigger(self, account_id, error_message, cooldown_seconds)
            _diag(f"⚠️  Account {account_id} LIMITED — {error_message} | cooldown {cooldown_seconds}s")

        def _clear(self, account_id):
            _orig_clear(self, account_id)
            _diag(f"✅  Account {account_id} recovered (rate limit cleared)")

        _TRL.trigger_rate_limit = _trigger
        _TRL.clear_rate_limit   = _clear
        print("[run.py] TurboRateLimiter diagnostics patched")
    except Exception as _e:
        print(f"[run.py] diagnostics patch skipped: {_e}")

_patch_account_diagnostics()
del _patch_account_diagnostics


# ── Topic-folder naming — use topic name instead of Video_timestamp ────────────
def _patch_topic_folder():
    try:
        import os as _os2
        from pipeline_orchestrator import PipelineOrchestrator as _PO
        _orig_run = _PO._run_pipeline

        def _patched_run(self, data, *args, **kwargs):
            # If saved project_dir was deleted, clear it so a fresh folder is made
            _saved = data.get("project_dir", "")
            if _saved and not _os2.path.isdir(_saved):
                data.pop("project_dir", None)
                print(f"[run.py] stale project_dir removed: {_saved!r}")
                _saved = ""
            if not _saved:
                # Build new folder name from topic
                _topic  = (data.get("topic") or data.get("prompt") or "").strip()
                _topic  = "".join(c for c in _topic if c.isalnum() or c in " _-")[:60].strip()
                if _topic:
                    import time as _time
                    _base = _os2.path.join(
                        _os2.path.expanduser("~"), "AppData", "Local",
                        "GoldWorkStudio", "output"
                    )
                    _os2.makedirs(_base, exist_ok=True)
                    _folder = _os2.path.join(_base, _topic)
                    # Avoid collision: append suffix if needed
                    _candidate = _folder
                    _n = 1
                    while _os2.path.exists(_candidate):
                        _candidate = f"{_folder}_{_n}"
                        _n += 1
                    _os2.makedirs(_candidate, exist_ok=True)
                    data["project_dir"] = _candidate
                    print(f"[run.py] project_dir → {_candidate!r}")
            return _orig_run(self, data, *args, **kwargs)

        _PO._run_pipeline = _patched_run
        print("[run.py] PipelineOrchestrator topic-folder patch applied")
    except Exception as _e:
        print(f"[run.py] topic-folder patch skipped: {_e}")

_patch_topic_folder()
del _patch_topic_folder


# ── Load and run main_webview ──────────────────────────────────────────────────

def _load_main_webview():
    """
    Load main_webview.pyc and execute it as __main__.

    We set __file__ to src/frontend/main_webview.py so that:
      BASE_DIR = dirname(abspath(__file__)) = FRONTEND_DIR

    This makes the webview serve index.html and all JS/CSS from our editable
    src/frontend/ copy rather than the read-only _internal/ folder.
    Python imports are NOT affected (they use sys.path, not __file__).
    """
    with open(MAIN_PYC, "rb") as fh:
        raw = fh.read()

    code = marshal.loads(raw[16:])  # skip 16-byte header

    # Build a module with __file__ pointing into src/frontend/
    # so BASE_DIR = dirname(abspath(__file__)) = FRONTEND_DIR
    module = types.ModuleType("__main__")
    module.__file__     = os.path.join(FRONTEND_DIR, "main_webview.py")
    module.__spec__     = None
    module.__package__  = ""
    module.__loader__   = None
    module.__builtins__ = __builtins__

    # Register as __main__ before exec so any if __name__ == "__main__" check works
    sys.modules["__main__"] = module

    print("[run.py] IStudio — loading main_webview.pyc …")
    print(f"[run.py] BASE_DIR (assets): {FRONTEND_DIR}")
    print(f"[run.py] SRC_DIR (our code): {SRC_DIR}")

    exec(code, module.__dict__)
    # main_webview.py ends with:  if __name__ == '__main__': main()
    # so main() is called automatically via the exec above.


if __name__ == "__main__":
    # ── Rebrand window title: GoldWork Studio → IStudio ────────────────────────
    # main_webview.pyc calls webview.create_window("GoldWork Studio", ...).
    # We wrap the function so our dev build shows "IStudio" in the title bar
    # and taskbar — cleanly distinguishing it from the installed original.
    import webview as _wv
    _orig_cw = _wv.create_window

    def _istudio_create_window(title, *_a, **_kw):
        if title == "GoldWork Studio":
            title = "IStudio"
        # Guard against OverflowError: WNDPROC uses c_long (32-bit) but
        # Windows passes 64-bit HWND/LPARAM → wrap width/height to 16-bit safe range
        for _dim, _fallback in (("width", 1400), ("height", 780)):
            if _dim in _kw:
                try:
                    _kw[_dim] = int(_kw[_dim]) & 0xFFFF
                except (OverflowError, ValueError, TypeError):
                    _kw[_dim] = _fallback
        return _orig_cw(title, *_a, **_kw)

    _wv.create_window = _istudio_create_window
    del _wv, _istudio_create_window   # _orig_cw stays alive as closure var

    import traceback as _tb
    _CRASH_FILE = os.path.join(_HERE, "CRASH_LOG.txt")
    try:
        _load_main_webview()
    except Exception as _crash_exc:
        _crash_msg = _tb.format_exc()
        print("\n[CRASH]\n" + _crash_msg)
        try:
            import datetime as _cdt
            with open(_CRASH_FILE, "a", encoding="utf-8") as _cf:
                _cf.write("\n" + "="*40 + "\n")
                _cf.write(f"CRASH REPORT - {_cdt.datetime.now()}\n")
                _cf.write("="*40 + "\n")
                _cf.write(_crash_msg + "\n")
        except Exception:
            pass
        raise
