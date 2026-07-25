"""
local_data_patch.py — Патч для использования локальной папки user_data вместо AppData
======================================================================================

Этот модуль перенаправляет все обращения к AppData\Local\GoldWorkStudio
в локальную папку user_data внутри проекта.

ВАЖНО: Импортировать ПЕРВЫМ в run.py перед всеми остальными импортами!

Использование:
    import local_data_patch  # Автоматически применяет патч
"""

import os
import sys

# Определяем базовую директорию проекта
if getattr(sys, 'frozen', False):
    # Если запущен из .exe
    _PROJECT_ROOT = os.path.dirname(sys.executable)
else:
    # Если запущен через run.py
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Локальная папка для данных пользователя
LOCAL_USER_DATA = os.path.join(_PROJECT_ROOT, "user_data")

# Создаем папку если её нет
os.makedirs(LOCAL_USER_DATA, exist_ok=True)

print(f"[local_data_patch] Redirecting AppData to: {LOCAL_USER_DATA}")


# ============================================================================
# ПАТЧ 1: Переопределяем os.path.expanduser для перехвата ~
# ============================================================================

_original_expanduser = os.path.expanduser

def _patched_expanduser(path):
    """Перехватывает expanduser и заменяет пути к GoldWorkStudio."""
    expanded = _original_expanduser(path)
    
    # Windows: AppData\Local\GoldWorkStudio
    if sys.platform == "win32":
        appdata_pattern = os.path.join(
            _original_expanduser("~"), "AppData", "Local", "GoldWorkStudio"
        )
        if appdata_pattern in expanded:
            # Заменяем на локальную папку
            relative_path = expanded.replace(appdata_pattern, "").lstrip(os.sep)
            new_path = os.path.join(LOCAL_USER_DATA, relative_path) if relative_path else LOCAL_USER_DATA
            print(f"[local_data_patch] Redirected: {expanded} -> {new_path}")
            return new_path
    
    # macOS: ~/Library/Application Support/GoldWorkStudio
    elif sys.platform == "darwin":
        appdata_pattern = os.path.join(
            _original_expanduser("~"), "Library", "Application Support", "GoldWorkStudio"
        )
        if appdata_pattern in expanded:
            relative_path = expanded.replace(appdata_pattern, "").lstrip(os.sep)
            new_path = os.path.join(LOCAL_USER_DATA, relative_path) if relative_path else LOCAL_USER_DATA
            print(f"[local_data_patch] Redirected: {expanded} -> {new_path}")
            return new_path
    
    # Linux: ~/.local/share/GoldWorkStudio
    else:
        appdata_pattern = os.path.join(
            _original_expanduser("~"), ".local", "share", "GoldWorkStudio"
        )
        if appdata_pattern in expanded:
            relative_path = expanded.replace(appdata_pattern, "").lstrip(os.sep)
            new_path = os.path.join(LOCAL_USER_DATA, relative_path) if relative_path else LOCAL_USER_DATA
            print(f"[local_data_patch] Redirected: {expanded} -> {new_path}")
            return new_path
    
    return expanded

os.path.expanduser = _patched_expanduser


# ============================================================================
# ПАТЧ 2: Переопределяем os.environ.get для LOCALAPPDATA
# ============================================================================

_original_environ_get = os.environ.get

def _patched_environ_get(key, default=None):
    """Перехватывает LOCALAPPDATA и возвращает локальную папку."""
    if key == "LOCALAPPDATA" and sys.platform == "win32":
        # Возвращаем родительскую папку user_data, чтобы GoldWorkStudio добавился автоматически
        return os.path.dirname(LOCAL_USER_DATA)
    return _original_environ_get(key, default)

os.environ.get = _patched_environ_get


# ============================================================================
# ПАТЧ 3: Создаем важные подпапки
# ============================================================================

_IMPORTANT_SUBDIRS = [
    "accounts",
    "browser_profiles",
    "logs",
    "output",
    "site-packages",
    "voice_previews",
    "ffmpeg",
    "embedded-python",
]

for subdir in _IMPORTANT_SUBDIRS:
    subdir_path = os.path.join(LOCAL_USER_DATA, subdir)
    os.makedirs(subdir_path, exist_ok=True)

print(f"[local_data_patch] Created {len(_IMPORTANT_SUBDIRS)} subdirectories in user_data")


# ============================================================================
# ФУНКЦИЯ ДЛЯ КОПИРОВАНИЯ СУЩЕСТВУЮЩИХ ДАННЫХ
# ============================================================================

def copy_existing_appdata():
    """
    Копирует существующие данные из AppData в локальную папку user_data.
    Вызывайте эту функцию ОДИН РАЗ для миграции данных.
    """
    if sys.platform == "win32":
        source = os.path.join(
            _original_expanduser("~"), "AppData", "Local", "GoldWorkStudio"
        )
    elif sys.platform == "darwin":
        source = os.path.join(
            _original_expanduser("~"), "Library", "Application Support", "GoldWorkStudio"
        )
    else:
        source = os.path.join(
            _original_expanduser("~"), ".local", "share", "GoldWorkStudio"
        )
    
    if not os.path.exists(source):
        print(f"[local_data_patch] No existing AppData found at: {source}")
        return
    
    print(f"[local_data_patch] Copying data from: {source}")
    print(f"[local_data_patch] To: {LOCAL_USER_DATA}")
    
    import shutil
    copied_count = 0
    
    for item in os.listdir(source):
        src_path = os.path.join(source, item)
        dst_path = os.path.join(LOCAL_USER_DATA, item)
        
        try:
            if os.path.isdir(src_path):
                if not os.path.exists(dst_path):
                    shutil.copytree(src_path, dst_path)
                    copied_count += 1
                    print(f"  ✓ Copied folder: {item}")
            else:
                if not os.path.exists(dst_path):
                    shutil.copy2(src_path, dst_path)
                    copied_count += 1
                    print(f"  ✓ Copied file: {item}")
        except Exception as e:
            print(f"  ✗ Failed to copy {item}: {e}")
    
    print(f"[local_data_patch] Migration complete! Copied {copied_count} items.")
    print(f"[local_data_patch] You can now safely delete: {source}")


# ============================================================================
# АВТОМАТИЧЕСКАЯ МИГРАЦИЯ (опционально)
# ============================================================================

# Раскомментируйте следующую строку для автоматической миграции при первом запуске:
# if not os.path.exists(os.path.join(LOCAL_USER_DATA, "license.dat")):
#     copy_existing_appdata()


print("[local_data_patch] Patch applied successfully!")
