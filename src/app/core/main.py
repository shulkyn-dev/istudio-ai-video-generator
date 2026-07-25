import os
import sys
import traceback

# GLOBAL CRASH HANDLER
def log_crash(e):
    error_text = f"""
========================================
CRASH REPORT - {datetime.now()}
========================================
{traceback.format_exc()}
========================================
"""
    with open("CRASH_LOG.txt", "w", encoding="utf-8") as f:
        f.write(error_text)
    print(error_text)  # ВАЖНО - вывод в консоль тоже!

try:
    import json
    import threading
    import time
    import requests
    import subprocess
    from datetime import datetime
    import customtkinter as ctk
    import tkinter as tk
    from tkinter import messagebox, filedialog, Menu
    import concurrent.futures
    import logging
except Exception as e:
    log_crash(e)
    sys.exit(1)

# ============================================================
# SUPPRESS VERBOSE DEBUG LOGS FROM GOOGLE GEMINI API
# ============================================================
# The TurboRateLimiter debug logs are from google-generativeai library
# Suppress all DEBUG level logs from Google libraries
logging.basicConfig(level=logging.INFO)
logging.getLogger("google").setLevel(logging.WARNING)
logging.getLogger("google.generativeai").setLevel(logging.WARNING)
logging.getLogger("google.ai").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
# ============================================================

# Cross-platform subprocess flag (CREATE_NO_WINDOW only exists on Windows)
SUBPROCESS_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0

# Configure FFmpeg Path (cross-platform)
if sys.platform == 'win32':
    ffmpeg_path = r"C:\ffmpeg\bin"
    if os.path.exists(ffmpeg_path) and ffmpeg_path not in os.environ["PATH"]:
        os.environ["PATH"] += os.pathsep + ffmpeg_path
# On macOS/Linux: FFmpeg should be installed via Homebrew/apt and will be in PATH

# Optional Audio Library
try:
    from pydub import AudioSegment
    from pydub.silence import detect_nonsilent
    HAS_PYDUB = True
except ImportError:
    HAS_PYDUB = False

# Import Project Modules
try:
    # Clients are now in app/clients/
    import sys
    import os
    app_dir = os.path.dirname(os.path.dirname(__file__))
    clients_dir = os.path.join(app_dir, 'clients')
    bots_dir = os.path.join(app_dir, 'bots')
    core_dir = os.path.join(app_dir, 'core')
    if clients_dir not in sys.path:
        sys.path.insert(0, clients_dir)
    if bots_dir not in sys.path:
        sys.path.insert(0, bots_dir)
    if core_dir not in sys.path:
        sys.path.insert(0, core_dir)
    
    from api_client import DeAPIClient, LLMClient, VeoClient
    from openai_client import OpenAITTSClient
    from runware_client import RunwareClient
    from video_assembler import VideoAssembler
    from youtube_client import YouTubeClient
    from checkpoint import PipelineCheckpoint
    from project_inspector import ProjectInspector
    
    # Edge TTS Client
    try:
        from edge_tts_client import EdgeTTSClient
        print("✅ EdgeTTSClient loaded successfully!")
    except ImportError as edge_err:
        print(f"⚠️ EdgeTTSClient import failed: {edge_err}")
        print("   Install with: pip install edge-tts")
        EdgeTTSClient = None
    
    # Google TTS Client
    try:
        from gtts_client import GTTSClient
        print("✅ GTTSClient loaded successfully!")
    except ImportError as gtts_err:
        print(f"⚠️ GTTSClient import failed: {gtts_err}")
        print("   Install with: pip install gTTS")
        GTTSClient = None
except ImportError as e:
    print(f"Import Error: {e}")

# Import Bots - now in app/bots/
# GeminiVideoBot
try:
    from gemini_video_bot import GeminiVideoBot
except Exception as e:
    print(f"⚠️ GeminiVideoBot import failed: {e}")
    GeminiVideoBot = None

# ImageFXBot
try:
    from imagefx_bot import ImageFXBot
except Exception as e:
    print(f"⚠️ ImageFXBot import failed: {e}")
    ImageFXBot = None

# WhiskBot and WhiskBotPool
try:
    from whisk_bot import WhiskBot, WhiskBotPool
except Exception as e:
    print(f"⚠️ WhiskBot import failed: {e}")
    WhiskBot = None
    WhiskBotPool = None

# FlowBot and FlowBotPool (Google Flow - labs.google/fx/tools/flow)
try:
    from flow_bot import FlowBot, FlowBotPool
    print("✅ FlowBot loaded successfully!")
except Exception as e:
    print(f"⚠️ FlowBot import failed: {e}")
    FlowBot = None
    FlowBotPool = None

# ElevenLabsBot
try:
    from elevenlabs_bot import ElevenLabsBot
    print("✅ ElevenLabsBot loaded successfully!")
except Exception as e:
    print(f"⚠️ ElevenLabsBot import failed: {e}")
    ElevenLabsBot = None

# SmartFlowBotV2
try:
    import sys
    bots_path = os.path.join(os.path.dirname(__file__), "..", "bots")
    if bots_path not in sys.path:
        sys.path.append(bots_path)
    from smart_flow_bot_v2 import SmartFlowBotV2
except Exception as e:
    print(f"⚠️ SmartFlowBotV2 import failed: {e}")
    SmartFlowBotV2 = None

# --- CONSTANTS & THEME ---
# --- CONSTANTS & THEME ---
COLOR_BG_MAIN = "#0A0A0A"              # Глубокий черный
COLOR_BG = "#0A0A0A"
COLOR_BG_SECONDARY = "#000000"         # Чистый черный
COLOR_CARD_BG = "#121212"              # Карточки темно-серые
COLOR_INPUT_BG = "#1A1A1A"             # Инпуты
COLOR_ACCENT_GOLD = "#D4AF37"          # Золото (главный акцент)
COLOR_GOLD_HOVER = "#F5C842"           # Светлое золото при hover
COLOR_GOLD_DARK = "#B8941F"            # Темное золото
COLOR_ACCENT = COLOR_ACCENT_GOLD       # Alias for compatibility
COLOR_ACCENT_HOVER = COLOR_GOLD_HOVER
COLOR_TEXT_MAIN = "#FFFFFF"            # Белый текст
COLOR_TEXT_SEC = "#8A8A8A"             # Серый текст
COLOR_BORDER = "#2A2A2A"               # Темные границы

COLOR_DANGER = "#DC2626"               # Красный для удаления
COLOR_SUCCESS = "#10B981"              # Зеленый для консоли
COLOR_WARNING = "#F59E0B"
COLOR_PINK = "#EC4899"                 # Розовый для THUMB

FONT_HEADER = ("SF Pro Display", 24, "bold")
FONT_SUBHEADER = ("SF Pro Text", 13, "bold")
FONT_BODY = ("SF Pro Text", 12)
FONT_NORMAL = FONT_BODY

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# --- CROSS-PLATFORM UTILS ---
def get_clipboard():
    """Cross-platform clipboard read"""
    try:
        if sys.platform == 'darwin':  # macOS
            result = subprocess.run(['pbpaste'], capture_output=True, timeout=3)
            return result.stdout.decode('utf-8', errors='ignore').strip()
        elif sys.platform == 'win32':  # Windows
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", 
                 "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Get-Clipboard -Raw"],
                capture_output=True, timeout=3, creationflags=SUBPROCESS_NO_WINDOW
            )
            return result.stdout.decode('utf-8', errors='ignore').strip() if result.returncode == 0 else ""
        else:  # Linux
            result = subprocess.run(['xclip', '-selection', 'clipboard', '-o'], 
                                  capture_output=True, timeout=3)
            return result.stdout.decode('utf-8', errors='ignore').strip()
    except:
        return ""

def set_clipboard(text):
    """Cross-platform clipboard write"""
    try:
        if sys.platform == 'darwin':  # macOS
            subprocess.run(['pbcopy'], input=text.encode('utf-8'), timeout=3)
        elif sys.platform == 'win32':  # Windows
            safe_text = text.replace("'", "''")
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{safe_text}'"],
                capture_output=True, timeout=3, creationflags=SUBPROCESS_NO_WINDOW
            )
        else:  # Linux
            subprocess.run(['xclip', '-selection', 'clipboard'], 
                         input=text.encode('utf-8'), timeout=3)
    except:
        pass

def open_file(filepath):
    """Cross-platform file opener"""
    try:
        if sys.platform == 'darwin':  # macOS
            subprocess.run(['open', filepath])
        elif sys.platform == 'win32':  # Windows
            os.startfile(filepath)
        else:  # Linux
            subprocess.run(['xdg-open', filepath])
    except Exception as e:
        print(f"Cannot open file: {e}")

def reveal_in_finder(filepath):
    """Show file in Finder/Explorer"""
    try:
        if sys.platform == 'darwin':  # macOS
            subprocess.run(['open', '-R', filepath])
        elif sys.platform == 'win32':  # Windows
            subprocess.run(['explorer', '/select,', filepath])
        else:  # Linux
            folder = os.path.dirname(filepath)
            subprocess.run(['xdg-open', folder])
    except Exception as e:
        print(f"Cannot reveal file: {e}")

# --- SUBTITLE STUDIO WINDOW ---
class SubtitleStudioWindow:
    """Advanced subtitle customization window with live preview, font scanning & mode selector"""
    
    # Cache scanned fonts at class level (scan once per session)
    _cached_fonts = None
    
    DEFAULT_PRESETS = {
        "Default": {
            "font_name": "Impact",
            "font_size": 84,
            "bold": True,
            "italic": False,
            "primary_color": "#FFFFFF",
            "outline_color": "#000000",
            "shadow_color": "#000000",
            "outline_size": 5,
            "shadow_size": 0,
            "alignment": 2,
            "margin_v": 140,
            "margin_l": 10,
            "margin_r": 10,
            "subs_mode": "standard",
        },
        "Viral Pop": {
            "font_name": "Impact",
            "font_size": 88,
            "bold": True,
            "italic": False,
            "primary_color": "#FFFF00",
            "outline_color": "#000000",
            "shadow_color": "#000000",
            "outline_size": 6,
            "shadow_size": 1,
            "alignment": 2,
            "margin_v": 150,
            "margin_l": 10,
            "margin_r": 10,
            "subs_mode": "pop_words",
        },
        "Minimal": {
            "font_name": "Arial",
            "font_size": 48,
            "bold": False,
            "italic": False,
            "primary_color": "#FFFFFF",
            "outline_color": "#000000",
            "shadow_color": "#000000",
            "outline_size": 0,
            "shadow_size": 0,
            "alignment": 2,
            "margin_v": 100,
            "margin_l": 10,
            "margin_r": 10,
            "subs_mode": "standard",
        }
    }
    
    # Cache font-name → file-path mapping  
    _cached_font_paths = None
    
    @classmethod
    def _scan_system_fonts(cls):
        """Scan all installed system fonts using tkinter.font.families() (cached)"""
        if cls._cached_fonts is not None:
            return cls._cached_fonts
        try:
            import tkinter.font as tkfont
            raw = sorted(set(tkfont.families()), key=str.lower)
            cls._cached_fonts = [f for f in raw if f and not f.startswith("@") and len(f) > 1]
        except Exception:
            cls._cached_fonts = ["Impact", "Arial", "Times New Roman", "Courier New", "Verdana"]
        
        # Build font path cache (scan system + user font dirs)
        cls._build_font_path_cache()
        return cls._cached_fonts
    
    @classmethod
    def _build_font_path_cache(cls):
        """Build mapping of font_name(lowercase) → file_path by scanning font directories"""
        if cls._cached_font_paths is not None:
            return
        cls._cached_font_paths = {}
        if sys.platform != 'win32':
            return
        
        font_dirs = []
        # System fonts
        windir = os.environ.get('WINDIR', 'C:/Windows')
        font_dirs.append(os.path.join(windir, 'Fonts'))
        # User-installed fonts (Windows 10+)
        localapp = os.environ.get('LOCALAPPDATA', '')
        if localapp:
            font_dirs.append(os.path.join(localapp, 'Microsoft', 'Windows', 'Fonts'))
        
        for fdir in font_dirs:
            if not os.path.isdir(fdir):
                continue
            try:
                for fname in os.listdir(fdir):
                    if fname.lower().endswith(('.ttf', '.otf', '.ttc')):
                        key = fname.lower().replace(' ', '').rsplit('.', 1)[0]
                        cls._cached_font_paths[key] = os.path.join(fdir, fname)
            except Exception:
                pass
    
    @classmethod
    def _find_font_path(cls, font_name):
        """Find .ttf/.otf file path for a given font family name"""
        if cls._cached_font_paths is None:
            cls._build_font_path_cache()
        
        name = font_name.lower().replace(' ', '')
        # Exact match
        if name in cls._cached_font_paths:
            return cls._cached_font_paths[name]
        # Partial match
        for key, path in cls._cached_font_paths.items():
            if name in key or key in name:
                return path
        return None
    
    def __init__(self, parent, initial_settings=None, callback=None):
        self.parent = parent
        self.callback = callback
        self.settings = initial_settings.copy() if initial_settings else self.DEFAULT_PRESETS["Default"].copy()
        # Ensure subs_mode exists for backward compat
        if "subs_mode" not in self.settings:
            self.settings["subs_mode"] = "standard"
        
        self._preview_bg_color = "#000000"
        self._all_fonts = self._scan_system_fonts()
        
        self.window = ctk.CTkToplevel(parent)
        self.window.title("🎬 Subtitle Studio")
        self.window.geometry("950x750")
        self.window.minsize(750, 550)
        self.window.attributes("-topmost", True)
        self.window.configure(fg_color=COLOR_BG)
        
        self._build_ui()
        # Delayed preview to ensure canvas is ready
        self.window.after(150, self._update_preview)
    
    def _build_ui(self):
        """Build the split-panel UI"""
        # Header row with title + reset
        hdr = ctk.CTkFrame(self.window, fg_color="transparent")
        hdr.pack(fill="x", padx=20, pady=(15, 5))
        
        ctk.CTkLabel(hdr, text="🎬 SUBTITLE STUDIO", 
                     font=("SF Pro Display", 22, "bold"), text_color=COLOR_ACCENT_GOLD).pack(side="left")
        
        ctk.CTkButton(hdr, text="↺ Reset", width=80, height=30,
                     fg_color="#DC2626", hover_color="#B91C1C", text_color="white",
                     font=("SF Pro Text", 11, "bold"), corner_radius=8,
                     command=self._reset_to_default).pack(side="right")
        
        # Mode selector (Standard / Pop Words)
        mode_frame = ctk.CTkFrame(self.window, fg_color="transparent")
        mode_frame.pack(fill="x", padx=20, pady=(5, 10))
        
        ctk.CTkLabel(mode_frame, text="РЕЖИМ:", font=("SF Pro Text", 11, "bold"),
                    text_color=COLOR_TEXT_SEC).pack(side="left", padx=(0, 10))
        
        self.mode_var = ctk.StringVar(value=self.settings.get("subs_mode", "standard"))
        self.seg_mode = ctk.CTkSegmentedButton(
            mode_frame, values=["standard", "pop_words"],
            variable=self.mode_var,
            font=("SF Pro Text", 12, "bold"),
            fg_color=COLOR_INPUT_BG,
            selected_color=COLOR_ACCENT_GOLD,
            selected_hover_color=COLOR_GOLD_HOVER,
            unselected_color=COLOR_INPUT_BG,
            unselected_hover_color=COLOR_BORDER,
            text_color="#000000",
            command=self._on_mode_change
        )
        self.seg_mode.pack(side="left")
        
        self.lbl_mode_hint = ctk.CTkLabel(mode_frame, text="", font=("SF Pro Text", 10),
                                          text_color=COLOR_TEXT_SEC)
        self.lbl_mode_hint.pack(side="left", padx=15)
        self._update_mode_hint()
        
        # Main container (split left/right)
        main_container = ctk.CTkFrame(self.window, fg_color="transparent")
        main_container.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        
        left_panel = ctk.CTkScrollableFrame(main_container, fg_color=COLOR_CARD_BG, 
                                            border_width=1, border_color=COLOR_BORDER, width=420)
        left_panel.pack(side="left", fill="both", expand=True, padx=(0, 10))
        
        right_panel = ctk.CTkFrame(main_container, fg_color=COLOR_CARD_BG,
                                   border_width=1, border_color=COLOR_BORDER, width=420)
        right_panel.pack(side="right", fill="both", expand=True)
        
        self._build_settings_panel(left_panel)
        self._build_preview_panel(right_panel)
        
        # Bottom buttons
        btn_frame = ctk.CTkFrame(self.window, fg_color="transparent")
        btn_frame.pack(fill="x", padx=20, pady=(0, 15))
        
        ctk.CTkButton(btn_frame, text="CANCEL", width=150, height=45,
                     fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER,
                     text_color=COLOR_TEXT_MAIN, font=FONT_SUBHEADER,
                     command=self.window.destroy).pack(side="left", padx=(0, 10))
        
        ctk.CTkButton(btn_frame, text="✅ APPLY SETTINGS", width=250, height=45,
                     fg_color=COLOR_ACCENT_GOLD, hover_color=COLOR_GOLD_HOVER,
                     text_color="#000000", font=FONT_SUBHEADER,
                     command=self._apply_settings).pack(side="right")
    
    def _on_mode_change(self, value):
        """Handle mode switch"""
        self.settings["subs_mode"] = value
        self._update_mode_hint()
    
    def _update_mode_hint(self):
        mode = self.settings.get("subs_mode", "standard")
        if mode == "pop_words":
            self.lbl_mode_hint.configure(text="🔥 Пословные субтитры (каждое слово отдельно)")
        else:
            self.lbl_mode_hint.configure(text="📝 Целые предложения")
    
    def _reset_to_default(self):
        """Reset all settings to Default preset"""
        self._load_preset("Default")
    
    def _build_settings_panel(self, parent):
        """Build left settings panel with font search"""
        
        # Sample Text
        ctk.CTkLabel(parent, text="📝 SAMPLE TEXT", font=FONT_SUBHEADER, 
                    text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(15, 5))
        
        self.entry_sample = ctk.CTkEntry(parent, fg_color=COLOR_INPUT_BG, 
                                         border_width=1, border_color=COLOR_BORDER, height=35)
        self.entry_sample.pack(fill="x", padx=15, pady=(0, 10))
        self.entry_sample.insert(0, "SAMPLE TEXT")
        self.entry_sample.bind("<KeyRelease>", lambda e: self._update_preview())
        
        # --- FONT WITH SEARCH ---
        ctk.CTkLabel(parent, text="🔤 FONT", font=FONT_SUBHEADER,
                    text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(10, 5))
        
        # Search field
        search_frame = ctk.CTkFrame(parent, fg_color="transparent")
        search_frame.pack(fill="x", padx=15, pady=(0, 3))
        ctk.CTkLabel(search_frame, text="🔍", width=25).pack(side="left")
        
        self.font_search_var = ctk.StringVar()
        self.font_search_entry = ctk.CTkEntry(search_frame, placeholder_text="Search fonts...",
                                               fg_color=COLOR_INPUT_BG, border_width=1, 
                                               border_color=COLOR_BORDER, height=30,
                                               textvariable=self.font_search_var)
        self.font_search_entry.pack(side="left", fill="x", expand=True, padx=(5, 0))
        self.font_search_var.trace_add("write", lambda *a: self._filter_fonts())
        
        # Font list (scrollable)
        self.font_list_frame = ctk.CTkScrollableFrame(parent, fg_color=COLOR_INPUT_BG, height=120,
                                                       border_width=1, border_color=COLOR_BORDER)
        self.font_list_frame.pack(fill="x", padx=15, pady=(0, 5))
        
        self._font_buttons = []
        self._populate_font_list(self._all_fonts[:80])  # Show first 80 initially
        
        # Current font label
        self.lbl_current_font = ctk.CTkLabel(parent, text=f"✓ {self.settings['font_name']}", 
                                              font=("SF Pro Text", 11, "bold"),
                                              text_color=COLOR_ACCENT_GOLD)
        self.lbl_current_font.pack(anchor="w", padx=15, pady=(0, 5))
        
        # Font size
        size_frame = ctk.CTkFrame(parent, fg_color="transparent")
        size_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(size_frame, text="Size:", width=80, anchor="w",
                    text_color=COLOR_TEXT_MAIN).pack(side="left")
        
        self.slider_size = ctk.CTkSlider(size_frame, from_=20, to=120, number_of_steps=100,
                                         command=lambda v: self._on_slider_change("font_size", v))
        self.slider_size.set(self.settings["font_size"])
        self.slider_size.pack(side="left", fill="x", expand=True, padx=(0, 10))
        
        self.lbl_size = ctk.CTkLabel(size_frame, text=str(self.settings["font_size"]), 
                                     width=40, text_color=COLOR_ACCENT_GOLD)
        self.lbl_size.pack(side="left")
        
        # Bold/Italic
        style_frame = ctk.CTkFrame(parent, fg_color="transparent")
        style_frame.pack(fill="x", padx=15, pady=5)
        
        self.chk_bold = ctk.CTkCheckBox(style_frame, text="Bold", fg_color=COLOR_ACCENT_GOLD,
                                        checkmark_color="#000000",
                                        command=lambda: self._on_setting_change())
        self.chk_bold.pack(side="left", padx=(0, 20))
        if self.settings["bold"]:
            self.chk_bold.select()
        
        self.chk_italic = ctk.CTkCheckBox(style_frame, text="Italic", fg_color=COLOR_ACCENT_GOLD,
                                          checkmark_color="#000000",
                                          command=lambda: self._on_setting_change())
        self.chk_italic.pack(side="left")
        if self.settings["italic"]:
            self.chk_italic.select()
        
        # Colors
        ctk.CTkLabel(parent, text="🎨 ЦВЕТА", font=FONT_SUBHEADER,
                    text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(15, 5))
        
        self._create_color_picker(parent, "Цвет текста:", "primary_color")
        self._create_color_picker(parent, "Обводка:", "outline_color")
        self._create_color_picker(parent, "Тень:", "shadow_color")
        
        # Position & Style
        ctk.CTkLabel(parent, text="📐 ПОЗИЦИЯ И СТИЛЬ", font=FONT_SUBHEADER,
                    text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(15, 5))
        
        pos_frame = ctk.CTkFrame(parent, fg_color="transparent")
        pos_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(pos_frame, text="Позиция:", width=80, anchor="w",
                    text_color=COLOR_TEXT_MAIN).pack(side="left")
        
        self.btn_pos_top = ctk.CTkButton(pos_frame, text="⬆ Сверху", width=80, height=30,
                                         fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER,
                                         command=lambda: self._set_position(8))
        self.btn_pos_top.pack(side="left", padx=2)
        
        self.btn_pos_center = ctk.CTkButton(pos_frame, text="⬛ Центр", width=80, height=30,
                                            fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER,
                                            command=lambda: self._set_position(5))
        self.btn_pos_center.pack(side="left", padx=2)
        
        self.btn_pos_bottom = ctk.CTkButton(pos_frame, text="⬇ Снизу", width=80, height=30,
                                            fg_color=COLOR_ACCENT_GOLD, hover_color=COLOR_GOLD_HOVER,
                                            text_color="#000000",
                                            command=lambda: self._set_position(2))
        self.btn_pos_bottom.pack(side="left", padx=2)
        
        self._create_slider(parent, "📏 Отступ:", "margin_v", 0, 300)
        self._create_slider(parent, "✏️ Обводка:", "outline_size", 0, 15)
        self._create_slider(parent, "🌑 Тень:", "shadow_size", 0, 10)
        
        # Presets section — built-in + user presets
        ctk.CTkLabel(parent, text="💾 ПРЕСЕТЫ", font=FONT_SUBHEADER,
                    text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(15, 5))
        
        # Built-in presets row
        builtin_frame = ctk.CTkFrame(parent, fg_color="transparent")
        builtin_frame.pack(fill="x", padx=15, pady=(0, 5))
        
        for preset_name in self.DEFAULT_PRESETS.keys():
            ctk.CTkButton(builtin_frame, text=preset_name, height=32,
                         fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER,
                         command=lambda p=preset_name: self._load_preset(p)).pack(side="left", padx=2, expand=True, fill="x")
        
        # User presets row
        self.user_presets_frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.user_presets_frame.pack(fill="x", padx=15, pady=(0, 5))
        self._refresh_user_presets()
        
        # Save / Delete buttons
        btn_row = ctk.CTkFrame(parent, fg_color="transparent")
        btn_row.pack(fill="x", padx=15, pady=(0, 15))
        
        ctk.CTkButton(btn_row, text="💾 Сохранить пресет", height=30, width=160,
                     fg_color="#2E7D32", hover_color="#388E3C", text_color="white",
                     command=self._save_user_preset).pack(side="left", padx=2)
        
        ctk.CTkButton(btn_row, text="🗑 Удалить", height=30, width=100,
                     fg_color="#B71C1C", hover_color="#D32F2F", text_color="white",
                     command=self._delete_user_preset).pack(side="left", padx=2)
    
    def _build_preview_panel(self, parent):
        """Build right preview panel"""
        ctk.CTkLabel(parent, text="PREVIEW", font=FONT_SUBHEADER,
                    text_color=COLOR_TEXT_SEC).pack(pady=(15, 10))
        
        # Canvas for preview
        self.preview_frame = ctk.CTkFrame(parent, fg_color="#000000", 
                                         border_width=2, border_color=COLOR_BORDER)
        self.preview_frame.pack(fill="both", expand=True, padx=15, pady=(0, 15))
        
        # Use tkinter Canvas for custom drawing
        self.canvas = tk.Canvas(self.preview_frame, bg="#000000", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=2, pady=2)
        
        # Resize handler with debounce
        self._resize_job = None
        def _on_canvas_resize(event):
            if self._resize_job:
                self.canvas.after_cancel(self._resize_job)
            self._resize_job = self.canvas.after(200, self._update_preview)
        self.canvas.bind("<Configure>", _on_canvas_resize)
        
        # Aspect ratio selector
        aspect_frame = ctk.CTkFrame(parent, fg_color="transparent")
        aspect_frame.pack(fill="x", padx=15, pady=(0, 15))
        
        ctk.CTkLabel(aspect_frame, text="Video Format:", text_color=COLOR_TEXT_SEC).pack(side="left")
        
        self.combo_aspect = ctk.CTkOptionMenu(aspect_frame, values=["16:9", "9:16"],
                                              fg_color=COLOR_INPUT_BG, button_color=COLOR_BORDER,
                                              command=lambda v: self._update_preview())
        self.combo_aspect.set("9:16")
        self.combo_aspect.pack(side="left", padx=10)
        
        # Background color selector for better visibility
        bg_frame = ctk.CTkFrame(parent, fg_color="transparent")
        bg_frame.pack(fill="x", padx=15, pady=(0, 10))
        
        ctk.CTkLabel(bg_frame, text="Preview BG:", text_color=COLOR_TEXT_SEC).pack(side="left")
        
        self.combo_preview_bg = ctk.CTkOptionMenu(
            bg_frame, 
            values=["Black", "Dark Gray", "Gray", "Light Gray", "White"],
            fg_color=COLOR_INPUT_BG, 
            button_color=COLOR_BORDER,
            command=lambda v: self._on_bg_change(v)
        )
        self.combo_preview_bg.set("Black")
        self.combo_preview_bg.pack(side="left", padx=10)
        
        # Preview info label
        self.lbl_preview_info = ctk.CTkLabel(parent, text="", 
                                             font=("SF Pro Text", 10), 
                                             text_color=COLOR_TEXT_SEC)
        self.lbl_preview_info.pack(fill="x", padx=15, pady=(0, 10))
    
    def _populate_font_list(self, fonts):
        """Populate the scrollable font list with font buttons"""
        # Clear existing
        for btn in self._font_buttons:
            btn.destroy()
        self._font_buttons.clear()
        
        for font_name in fonts:
            try:
                btn = ctk.CTkButton(
                    self.font_list_frame, text=font_name, height=26,
                    fg_color="transparent", hover_color=COLOR_BORDER,
                    text_color=COLOR_TEXT_MAIN, anchor="w",
                    font=(font_name, 12),  # Render in its own typeface
                    command=lambda f=font_name: self._select_font(f)
                )
                btn.pack(fill="x", padx=2, pady=1)
                self._font_buttons.append(btn)
            except Exception:
                pass  # Skip fonts that cause rendering issues
    
    def _filter_fonts(self):
        """Filter font list based on search query (type-ahead)"""
        query = self.font_search_var.get().strip().lower()
        if not query:
            filtered = self._all_fonts[:80]
        else:
            filtered = [f for f in self._all_fonts if query in f.lower()][:60]
        self._populate_font_list(filtered)
    
    def _select_font(self, font_name):
        """Select a font from the list"""
        self.settings["font_name"] = font_name
        self.lbl_current_font.configure(text=f"✓ {font_name}")
        self._update_preview()
    
    def _create_color_picker(self, parent, label, key):
        """Create color picker row"""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=15, pady=5)
        
        ctk.CTkLabel(frame, text=label, width=100, anchor="w",
                    text_color=COLOR_TEXT_MAIN).pack(side="left")
        
        # Color preview button
        btn = ctk.CTkButton(frame, text="", width=40, height=30,
                           fg_color=self.settings[key], hover_color=self.settings[key],
                           command=lambda: self._pick_color(key, btn, entry))
        btn.pack(side="left", padx=(0, 5))
        
        # Hex entry
        entry = ctk.CTkEntry(frame, width=90, fg_color=COLOR_INPUT_BG,
                            border_width=1, border_color=COLOR_BORDER)
        entry.insert(0, self.settings[key])
        entry.pack(side="left")
        entry.bind("<KeyRelease>", lambda e: self._on_color_entry_change(key, entry, btn))
        
        # Store references
        if not hasattr(self, 'color_widgets'):
            self.color_widgets = {}
        self.color_widgets[key] = (btn, entry)
    
    def _create_slider(self, parent, label, key, min_val, max_val):
        """Create slider row"""
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=15, pady=5)
        
        ctk.CTkLabel(frame, text=label, width=80, anchor="w",
                    text_color=COLOR_TEXT_MAIN).pack(side="left")
        
        slider = ctk.CTkSlider(frame, from_=min_val, to=max_val, 
                              number_of_steps=(max_val - min_val),
                              command=lambda v: self._on_slider_change(key, v))
        slider.set(self.settings[key])
        slider.pack(side="left", fill="x", expand=True, padx=(0, 10))
        
        lbl = ctk.CTkLabel(frame, text=str(self.settings[key]), width=40,
                          text_color=COLOR_ACCENT_GOLD)
        lbl.pack(side="left")
        
        # Store reference
        if not hasattr(self, 'slider_labels'):
            self.slider_labels = {}
        self.slider_labels[key] = lbl
    
    def _pick_color(self, key, btn, entry):
        """Open color picker dialog"""
        from tkinter import colorchooser
        color = colorchooser.askcolor(initialcolor=self.settings[key])
        if color[1]:  # Returns (rgb, hex)
            hex_color = color[1].upper()
            self.settings[key] = hex_color
            btn.configure(fg_color=hex_color, hover_color=hex_color)
            entry.delete(0, "end")
            entry.insert(0, hex_color)
            self._update_preview()
    
    def _on_color_entry_change(self, key, entry, btn):
        """Handle manual hex entry"""
        hex_val = entry.get().strip()
        if len(hex_val) == 7 and hex_val[0] == '#':
            try:
                # Validate hex
                int(hex_val[1:], 16)
                self.settings[key] = hex_val.upper()
                btn.configure(fg_color=hex_val, hover_color=hex_val)
                self._update_preview()
            except ValueError:
                pass
    
    def _on_slider_change(self, key, value):
        """Handle slider change"""
        int_val = int(value)
        self.settings[key] = int_val
        if key in self.slider_labels:
            self.slider_labels[key].configure(text=str(int_val))
        if key == "font_size":
            self.lbl_size.configure(text=str(int_val))
        self._update_preview()
    
    def _on_setting_change(self):
        """Handle any setting change"""
        self.settings["bold"] = self.chk_bold.get() == 1
        self.settings["italic"] = self.chk_italic.get() == 1
        self._update_preview()
    
    def _set_position(self, alignment):
        """Set text position (ASS alignment values)"""
        self.settings["alignment"] = alignment
        
        # Update button colors
        self.btn_pos_top.configure(fg_color=COLOR_ACCENT_GOLD if alignment == 8 else COLOR_INPUT_BG,
                                   text_color="#000000" if alignment == 8 else COLOR_TEXT_MAIN)
        self.btn_pos_center.configure(fg_color=COLOR_ACCENT_GOLD if alignment == 5 else COLOR_INPUT_BG,
                                      text_color="#000000" if alignment == 5 else COLOR_TEXT_MAIN)
        self.btn_pos_bottom.configure(fg_color=COLOR_ACCENT_GOLD if alignment == 2 else COLOR_INPUT_BG,
                                      text_color="#000000" if alignment == 2 else COLOR_TEXT_MAIN)
        
        self._update_preview()
    
    # Path for user presets JSON
    PRESETS_FILE = os.path.join(os.path.dirname(__file__), "subtitle_presets.json")
    
    @classmethod
    def _load_user_presets_file(cls):
        """Load user presets from JSON file"""
        try:
            if os.path.exists(cls.PRESETS_FILE):
                with open(cls.PRESETS_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception:
            pass
        return {}
    
    @classmethod
    def _save_user_presets_file(cls, presets):
        """Save user presets to JSON file"""
        try:
            with open(cls.PRESETS_FILE, 'w', encoding='utf-8') as f:
                json.dump(presets, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error saving presets: {e}")
    
    def _refresh_user_presets(self):
        """Refresh user presets buttons from file"""
        for w in self.user_presets_frame.winfo_children():
            w.destroy()
        
        user_presets = self._load_user_presets_file()
        if not user_presets:
            return
        
        for name in user_presets.keys():
            ctk.CTkButton(self.user_presets_frame, text=f"★ {name}", height=30,
                         fg_color="#1B5E20", hover_color="#2E7D32", text_color="white",
                         command=lambda p=name: self._load_preset(p)).pack(side="left", padx=2, expand=True, fill="x")
    
    def _save_user_preset(self):
        """Save current settings as a user preset"""
        dialog = ctk.CTkInputDialog(text="Введите имя пресета:", title="💾 Сохранить пресет")
        name = dialog.get_input()
        if not name or not name.strip():
            return
        name = name.strip()
        
        # Don't overwrite built-in presets
        if name in self.DEFAULT_PRESETS:
            return
        
        user_presets = self._load_user_presets_file()
        user_presets[name] = self.settings.copy()
        self._save_user_presets_file(user_presets)
        self._refresh_user_presets()
    
    def _delete_user_preset(self):
        """Delete a user preset via selection dialog"""
        user_presets = self._load_user_presets_file()
        if not user_presets:
            return
        
        names = list(user_presets.keys())
        dialog = ctk.CTkInputDialog(
            text=f"Какой пресет удалить?\n{', '.join(names)}",
            title="🗑 Удалить пресет"
        )
        name = dialog.get_input()
        if not name or name.strip() not in user_presets:
            return
        
        del user_presets[name.strip()]
        self._save_user_presets_file(user_presets)
        self._refresh_user_presets()
    
    def _load_preset(self, preset_name):
        """Load preset settings (built-in or user)"""
        # Check built-in first, then user presets
        if preset_name in self.DEFAULT_PRESETS:
            self.settings = self.DEFAULT_PRESETS[preset_name].copy()
        else:
            user_presets = self._load_user_presets_file()
            if preset_name in user_presets:
                self.settings = user_presets[preset_name].copy()
            else:
                return
        
        # Ensure subs_mode exists
        if "subs_mode" not in self.settings:
            self.settings["subs_mode"] = "standard"
        
        # Update UI from settings
        self.lbl_current_font.configure(text=f"✓ {self.settings['font_name']}")
        self.slider_size.set(self.settings["font_size"])
        self.lbl_size.configure(text=str(self.settings["font_size"]))
        
        if self.settings["bold"]:
            self.chk_bold.select()
        else:
            self.chk_bold.deselect()
        
        if self.settings["italic"]:
            self.chk_italic.select()
        else:
            self.chk_italic.deselect()
        
        # Update color widgets
        for key, (btn, entry) in self.color_widgets.items():
            color = self.settings[key]
            btn.configure(fg_color=color, hover_color=color)
            entry.delete(0, "end")
            entry.insert(0, color)
        
        # Update sliders
        for key, lbl in self.slider_labels.items():
            if key in self.settings:
                val = self.settings[key]
                lbl.configure(text=str(val))
        
        # Update mode selector
        mode = self.settings.get("subs_mode", "standard")
        self.mode_var.set(mode)
        self._update_mode_hint()
        
        self._set_position(self.settings["alignment"])
        self._update_preview()
    
    def _on_bg_change(self, value):
        """Handle background color change"""
        bg_map = {
            "Black": "#000000",
            "Dark Gray": "#1A1A1A",
            "Gray": "#808080",
            "Light Gray": "#C0C0C0",
            "White": "#FFFFFF"
        }
        self._preview_bg_color = bg_map.get(value, "#000000")
        
        # Update canvas background too
        self.canvas.configure(bg=self._preview_bg_color)
        self.preview_frame.configure(fg_color=self._preview_bg_color)
        
        self._update_preview()
    
    def _update_preview(self):
        """Update the preview canvas with current settings"""
        try:
            from PIL import Image, ImageDraw, ImageFont, ImageTk
            
            # Get actual canvas dimensions
            self.canvas.update_idletasks()
            canvas_w = self.canvas.winfo_width()
            canvas_h = self.canvas.winfo_height()
            
            if canvas_w < 10 or canvas_h < 10:
                return
            
            # Determine base resolution and fit preview INTO canvas
            aspect = self.combo_aspect.get()
            if aspect == "9:16":
                base_w, base_h = 1080, 1920
            else:
                base_w, base_h = 1920, 1080
            
            # Fit preview within canvas while preserving aspect ratio
            pad = 10
            avail_w = canvas_w - pad * 2
            avail_h = canvas_h - pad * 2
            scale_by_w = avail_w / base_w
            scale_by_h = avail_h / base_h
            scale_factor = min(scale_by_w, scale_by_h)
            
            preview_w = max(50, int(base_w * scale_factor))
            preview_h = max(50, int(base_h * scale_factor))
            
            bg_color = getattr(self, '_preview_bg_color', '#000000')
            img = Image.new('RGB', (preview_w, preview_h), color=bg_color)
            draw = ImageDraw.Draw(img)
            
            text = self.entry_sample.get().strip() or "SAMPLE TEXT"
            
            # Scale settings
            font_size_scaled = max(8, int(self.settings["font_size"] * scale_factor))
            margin_v_scaled = int(self.settings["margin_v"] * scale_factor)
            outline_scaled = max(0, int(self.settings["outline_size"] * scale_factor))
            shadow_scaled = max(0, int(self.settings["shadow_size"] * scale_factor))
            
            # Font loading via cached path mapping
            font = None
            font_name = self.settings["font_name"]
            try:
                font_path = self._find_font_path(font_name)
                if font_path:
                    font = ImageFont.truetype(font_path, font_size_scaled)
                if font is None:
                    font = ImageFont.truetype(font_name, font_size_scaled)
            except Exception:
                pass
            if font is None:
                try:
                    fp = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts', 'impact.ttf')
                    font = ImageFont.truetype(fp, font_size_scaled) if os.path.exists(fp) else ImageFont.load_default()
                except Exception:
                    font = ImageFont.load_default()
            
            # Text bounding box
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            
            # Position
            alignment = self.settings["alignment"]
            x = (preview_w - tw) // 2
            
            if alignment == 8:      # Top
                y = margin_v_scaled
            elif alignment == 5:    # Center
                y = (preview_h - th) // 2
            else:                   # Bottom (2)
                y = preview_h - th - margin_v_scaled
            
            # Clamp to keep visible
            y = max(2, min(y, preview_h - th - 2))
            x = max(2, min(x, preview_w - tw - 2))
            
            # Shadow — offset must be beyond outline to be visible
            if shadow_scaled > 0:
                shadow_offset = max(2, outline_scaled + shadow_scaled)
                draw.text((x + shadow_offset, y + shadow_offset), text,
                         font=font, fill=self.settings["shadow_color"])
            
            # Outline
            if outline_scaled > 0:
                oc = self.settings["outline_color"]
                for dx in range(-outline_scaled, outline_scaled + 1):
                    for dy in range(-outline_scaled, outline_scaled + 1):
                        if dx != 0 or dy != 0:
                            draw.text((x + dx, y + dy), text, font=font, fill=oc)
            
            # Main text
            draw.text((x, y), text, font=font, fill=self.settings["primary_color"])
            
            # Info label
            if hasattr(self, 'lbl_preview_info'):
                self.lbl_preview_info.configure(text=f"{preview_w}x{preview_h}px (Scale: {scale_factor:.2f}x)")
            
            # Display centered on canvas
            self.preview_img = ImageTk.PhotoImage(img)
            self.canvas.delete("all")
            self.canvas.create_image(canvas_w // 2, canvas_h // 2,
                                    image=self.preview_img, anchor="center")
            
        except Exception as e:
            print(f"Preview error: {e}")
            traceback.print_exc()
    
    def _apply_settings(self):
        """Apply settings and close window"""
        if self.callback:
            self.callback(self.settings.copy())
        self.window.destroy()

# --- SCRIPT MODE WINDOW ---
class ScriptModeWindow:
    """Script Mode popup window with Auto/Custom modes, per-scene editor, presets"""
    
    # Path for storing user presets
    PRESETS_FILE = os.path.join(os.path.dirname(__file__), "script_mode_presets.json")
    
    def __init__(self, parent, initial_data=None, callback=None):
        """
        Args:
            parent: Parent window
            initial_data: Dict with current script mode data (mode, script_text, custom_scenes, etc.)
            callback: Function to call when settings are applied
        """
        self.parent = parent
        self.callback = callback
        self.data = initial_data.copy() if initial_data else {
            "mode": "auto",
            "script_text": "",
            "image_style": "",
            "animation_style": "",
            "custom_scenes": [],
            "default_whisk_style": "",
            "default_grok_style": ""
        }
        # Ensure all keys exist (backward compat)
        self.data.setdefault("mode", "auto")
        self.data.setdefault("custom_scenes", [])
        self.data.setdefault("default_whisk_style", "")
        self.data.setdefault("default_grok_style", "")
        
        self.presets = self._load_presets()
        self.scene_widgets = []  # List of scene widget dicts for Custom mode
        
        # Create window
        self.window = ctk.CTkToplevel(parent)
        self.window.title("📝 Script Mode")
        self.window.geometry("900x780")
        self.window.minsize(700, 600)
        self.window.attributes("-topmost", True)
        self.window.configure(fg_color=COLOR_BG)
        
        # Make modal and grab focus
        self.window.grab_set()
        self.window.focus_force()
        self.window.transient(parent)
        
        # Build UI
        self._build_ui()
    
    # --- Context Menu (Copy/Paste) ---
    def _add_context_menu(self, widget):
        """Add context menu (Copy/Paste) to widget"""
        menu = Menu(widget, tearoff=0)
        
        def get_tk_clipboard():
            try: return widget.clipboard_get()
            except: return ""
        
        def set_tk_clipboard(text):
            try:
                widget.clipboard_clear()
                widget.clipboard_append(text)
                widget.update()
            except: pass
        
        def paste_text(event=None):
            try:
                text = get_tk_clipboard()
                if text:
                    try:
                        if isinstance(widget, ctk.CTkEntry): widget.delete("sel.first", "sel.last")
                        else: widget.delete("sel.first", "sel.last")
                    except: pass
                    widget.insert(tk.INSERT, text)
            except: pass
            return "break"
            
        def copy_text(event=None):
            try:
                if isinstance(widget, ctk.CTkEntry): sel = widget.selection_get()
                else: sel = widget.get("sel.first", "sel.last")
                if sel: set_tk_clipboard(sel)
            except: pass
            return "break"
            
        def cut_text(event=None):
            try:
                if isinstance(widget, ctk.CTkEntry): sel = widget.selection_get()
                else: sel = widget.get("sel.first", "sel.last")
                if sel:
                    set_tk_clipboard(sel)
                    try: widget.delete("sel.first", "sel.last")
                    except: pass
            except: pass
            return "break"
            
        def select_all(event=None):
            try:
                if isinstance(widget, ctk.CTkEntry):
                    widget.select_range(0, tk.END)
                    widget.icursor(tk.END)
                else:
                    widget.tag_add("sel", "1.0", "end-1c")
                    widget.mark_set(tk.INSERT, "end-1c")
            except: pass
            return "break"

        menu.add_command(label="Paste", command=paste_text)
        menu.add_command(label="Copy", command=copy_text)
        menu.add_command(label="Cut", command=cut_text)
        menu.add_command(label="Select All", command=select_all)
        
        widget.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        
        if sys.platform == 'darwin':
            widget.bind("<Command-v>", paste_text)
            widget.bind("<Command-c>", copy_text)
            widget.bind("<Command-x>", cut_text)
            widget.bind("<Command-a>", select_all)
        else:
            widget.bind("<Control-v>", paste_text)
            widget.bind("<Control-c>", copy_text)
            widget.bind("<Control-x>", cut_text)
            widget.bind("<Control-a>", select_all)
    
    # --- Presets ---
    def _load_presets(self):
        """Load user presets from JSON file"""
        if os.path.exists(self.PRESETS_FILE):
            try:
                with open(self.PRESETS_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return {}
    
    def _save_presets(self):
        """Save user presets to JSON file"""
        try:
            with open(self.PRESETS_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.presets, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Error saving presets: {e}")
    
    # --- Main UI ---
    def _build_ui(self):
        """Build the popup UI with mode selector"""
        # Header
        ctk.CTkLabel(self.window, text="📝 SCRIPT MODE", 
                     font=("SF Pro Display", 24, "bold"), text_color=COLOR_ACCENT_GOLD).pack(pady=(15, 3))
        ctk.CTkLabel(self.window, text="Контент для Shorts/Reels/TikTok", 
                     font=("SF Pro Text", 12), text_color=COLOR_TEXT_SEC).pack(pady=(0, 10))
        
        # --- MODE SELECTOR ---
        mode_frame = ctk.CTkFrame(self.window, fg_color="transparent")
        mode_frame.pack(fill="x", padx=20, pady=(0, 5))
        
        ctk.CTkLabel(mode_frame, text="РЕЖИМ:", font=("SF Pro Text", 12, "bold"),
                     text_color=COLOR_TEXT_SEC).pack(side="left", padx=(0, 10))
        
        self.mode_var = ctk.StringVar(value=self.data.get("mode", "auto"))
        self.seg_mode = ctk.CTkSegmentedButton(
            mode_frame, values=["auto", "custom"],
            variable=self.mode_var,
            font=("SF Pro Text", 13, "bold"),
            fg_color=COLOR_INPUT_BG,
            selected_color=COLOR_ACCENT_GOLD,
            selected_hover_color=COLOR_GOLD_HOVER,
            unselected_color=COLOR_INPUT_BG,
            unselected_hover_color=COLOR_BORDER,
            text_color="#000000",
            command=self._on_mode_switch
        )
        self.seg_mode.pack(side="left")
        
        self.lbl_mode_hint = ctk.CTkLabel(mode_frame, text="", font=("SF Pro Text", 11),
                                          text_color=COLOR_TEXT_SEC)
        self.lbl_mode_hint.pack(side="left", padx=15)
        
        # --- PRESETS SECTION ---
        presets_frame = ctk.CTkFrame(self.window, fg_color=COLOR_CARD_BG, corner_radius=12)
        presets_frame.pack(fill="x", padx=20, pady=(5, 5))
        
        presets_header = ctk.CTkFrame(presets_frame, fg_color="transparent")
        presets_header.pack(fill="x", padx=10, pady=8)
        
        ctk.CTkLabel(presets_header, text="💾 Пресеты", font=("SF Pro Text", 13, "bold"), 
                     text_color=COLOR_TEXT_MAIN).pack(side="left")
        
        preset_names = list(self.presets.keys()) if self.presets else ["(нет сохранённых)"]
        self.preset_combo = ctk.CTkComboBox(presets_header, values=preset_names, width=180,
                                            fg_color=COLOR_INPUT_BG, border_color=COLOR_BORDER,
                                            button_color=COLOR_ACCENT_GOLD, button_hover_color=COLOR_GOLD_HOVER,
                                            command=self._on_preset_select)
        self.preset_combo.pack(side="left", padx=8)
        self.preset_combo.set("Выбрать пресет..." if preset_names[0] != "(нет сохранённых)" else "(нет сохранённых)")
        
        ctk.CTkButton(presets_header, text="📥", width=32, height=28,
                      fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER,
                      command=self._load_selected_preset).pack(side="left", padx=2)
        ctk.CTkButton(presets_header, text="💾", width=32, height=28,
                      fg_color=COLOR_SUCCESS, hover_color="#059669",
                      command=self._save_current_preset).pack(side="left", padx=2)
        ctk.CTkButton(presets_header, text="🗑️", width=32, height=28,
                      fg_color="#DC2626", hover_color="#B91C1C",
                      command=self._delete_selected_preset).pack(side="left", padx=2)
        
        # --- CONTENT AREA (switches between Auto and Custom) ---
        self.content_frame = ctk.CTkFrame(self.window, fg_color="transparent")
        self.content_frame.pack(fill="both", expand=True, padx=20, pady=5)
        
        # Build both panels (only one visible at a time)
        self.auto_panel = None
        self.custom_panel = None
        self._build_auto_panel()
        self._build_custom_panel()
        
        # Show correct panel
        self._on_mode_switch(self.mode_var.get())
        
        # --- BUTTONS ---
        btn_frame = ctk.CTkFrame(self.window, fg_color="transparent")
        btn_frame.pack(fill="x", padx=20, pady=(5, 15))
        
        ctk.CTkButton(btn_frame, text="❌ Отмена", width=120, height=40,
                      fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER,
                      text_color=COLOR_TEXT_MAIN, font=("SF Pro Text", 13, "bold"),
                      command=self._cancel).pack(side="left", padx=5)
        
        ctk.CTkButton(btn_frame, text="✅ Применить", width=150, height=40,
                      fg_color=COLOR_SUCCESS, hover_color="#059669",
                      text_color="white", font=("SF Pro Text", 13, "bold"),
                      command=self._apply).pack(side="right", padx=5)
    
    def _on_mode_switch(self, value):
        """Switch between Auto and Custom panels"""
        if value == "auto":
            self.lbl_mode_hint.configure(text="🤖 ChatGPT адаптирует ваш текст в сцены")
            if self.custom_panel:
                self.custom_panel.pack_forget()
            if self.auto_panel:
                self.auto_panel.pack(fill="both", expand=True)
        else:
            self.lbl_mode_hint.configure(text="✍️ Вы заполняете каждую сцену вручную")
            if self.auto_panel:
                self.auto_panel.pack_forget()
            if self.custom_panel:
                self.custom_panel.pack(fill="both", expand=True)
    
    # --- AUTO PANEL ---
    def _build_auto_panel(self):
        """Build the Auto mode panel (existing behavior)"""
        self.auto_panel = ctk.CTkScrollableFrame(self.content_frame, fg_color="transparent")
        
        # Script Text
        sf = ctk.CTkFrame(self.auto_panel, fg_color=COLOR_CARD_BG, corner_radius=12)
        sf.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(sf, text="📝 Сценарий", font=("SF Pro Text", 14, "bold"), 
                     text_color=COLOR_TEXT_MAIN).pack(anchor="w", padx=15, pady=(12, 3))
        ctk.CTkLabel(sf, text="Каждый абзац = отдельная сцена. Разделяйте пустой строкой.", 
                     font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(0, 5))
        
        self.auto_script_tb = ctk.CTkTextbox(sf, height=160, font=("SF Pro Text", 13),
                                              fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER,
                                              corner_radius=10, text_color=COLOR_TEXT_MAIN)
        self.auto_script_tb.pack(fill="x", padx=15, pady=(0, 12))
        self.auto_script_tb.insert("1.0", self.data.get("script_text", ""))
        self._add_context_menu(self.auto_script_tb)
        
        # Image Style
        isf = ctk.CTkFrame(self.auto_panel, fg_color=COLOR_CARD_BG, corner_radius=12)
        isf.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(isf, text="🎨 Стиль изображений (Wnanobanana)", font=("SF Pro Text", 14, "bold"), 
                     text_color=COLOR_TEXT_MAIN).pack(anchor="w", padx=15, pady=(12, 3))
        ctk.CTkLabel(isf, text="Добавляется к visual_prompt каждой сцены", 
                     font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(0, 5))
        
        self.auto_img_tb = ctk.CTkTextbox(isf, height=65, font=("SF Pro Text", 13),
                                           fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER,
                                           corner_radius=10, text_color=COLOR_TEXT_MAIN)
        self.auto_img_tb.pack(fill="x", padx=15, pady=(0, 12))
        img_data = self.data.get("image_style", "")
        img_hint = "Пример: Cinematic, dark moody tones, dramatic lighting, 9:16 vertical"
        if img_data and not img_data.startswith("Пример:"):
            self.auto_img_tb.insert("1.0", img_data)
        else:
            self.auto_img_tb.insert("1.0", img_hint)
            self.auto_img_tb.configure(text_color=COLOR_TEXT_SEC)
            self.auto_img_tb.bind("<FocusIn>", lambda e: self._clear_placeholder(self.auto_img_tb, img_hint))
        self._add_context_menu(self.auto_img_tb)
        
        # Animation Style
        af = ctk.CTkFrame(self.auto_panel, fg_color=COLOR_CARD_BG, corner_radius=12)
        af.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(af, text="🎬 Стиль анимации", font=("SF Pro Text", 14, "bold"), 
                     text_color=COLOR_TEXT_MAIN).pack(anchor="w", padx=15, pady=(12, 3))
        ctk.CTkLabel(af, text="Рекомендуется: NO VOICE, MUTE, ambient sounds", 
                     font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(0, 5))
        
        self.auto_anim_tb = ctk.CTkTextbox(af, height=50, font=("SF Pro Text", 13),
                                            fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER,
                                            corner_radius=10, text_color=COLOR_TEXT_MAIN)
        self.auto_anim_tb.pack(fill="x", padx=15, pady=(0, 12))
        anim_data = self.data.get("animation_style", "")
        anim_hint = "Пример: Subtle breathing motion. NO VOICE. MUTE. Ambient sounds only."
        if anim_data and not anim_data.startswith("Пример:"):
            self.auto_anim_tb.insert("1.0", anim_data)
        else:
            self.auto_anim_tb.insert("1.0", anim_hint)
            self.auto_anim_tb.configure(text_color=COLOR_TEXT_SEC)
            self.auto_anim_tb.bind("<FocusIn>", lambda e: self._clear_placeholder(self.auto_anim_tb, anim_hint))
        self._add_context_menu(self.auto_anim_tb)
    
    # --- CUSTOM PANEL (3 bulk text fields) ---
    def _build_custom_panel(self):
        """Build Custom mode panel: 3 text boxes (Script / Whisk / Grok)"""
        self.custom_panel = ctk.CTkScrollableFrame(self.content_frame, fg_color="transparent")
        
        # Live counter label
        counter_frame = ctk.CTkFrame(self.custom_panel, fg_color="transparent")
        counter_frame.pack(fill="x", pady=(0, 5))
        
        self.lbl_scene_count = ctk.CTkLabel(counter_frame, text="", 
                                             font=("SF Pro Text", 11, "bold"),
                                             text_color=COLOR_TEXT_SEC)
        self.lbl_scene_count.pack(side="right")
        
        ctk.CTkLabel(counter_frame, text="ℹ️ Абзац = 1 сцена  |  Строка Wnanobanana = 1 промпт",
                     font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC).pack(side="left")
        
        # ─── 1. СЦЕНАРИЙ ───
        sf = ctk.CTkFrame(self.custom_panel, fg_color=COLOR_CARD_BG, corner_radius=12)
        sf.pack(fill="x", pady=(0, 8))
        
        hdr1 = ctk.CTkFrame(sf, fg_color="transparent")
        hdr1.pack(fill="x", padx=15, pady=(10, 3))
        ctk.CTkLabel(hdr1, text="📝 Сценарий (озвучка)", font=("SF Pro Text", 14, "bold"),
                     text_color=COLOR_TEXT_MAIN).pack(side="left")
        self.lbl_script_count = ctk.CTkLabel(hdr1, text="0 сцен", font=("SF Pro Text", 11),
                                              text_color=COLOR_ACCENT_GOLD)
        self.lbl_script_count.pack(side="right")
        
        self.lbl_script_hint = ctk.CTkLabel(sf, text="Каждый абзац (разделённый пустой строкой) = отдельная сцена для озвучки",
                     font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC)
        self.lbl_script_hint.pack(anchor="w", padx=15, pady=(0, 5))
        
        self.custom_script_tb = ctk.CTkTextbox(sf, height=160, font=("SF Pro Text", 13),
                                                fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER,
                                                corner_radius=10, text_color=COLOR_TEXT_MAIN)
        self.custom_script_tb.pack(fill="x", padx=15, pady=(0, 12))
        self._add_context_menu(self.custom_script_tb)
        self.custom_script_tb.bind("<KeyRelease>", lambda e: self._update_custom_counts())
        
        # ─── 2. WNANOBANANA ПРОМПТЫ ───
        wf = ctk.CTkFrame(self.custom_panel, fg_color=COLOR_CARD_BG, corner_radius=12)
        wf.pack(fill="x", pady=(0, 8))
        
        hdr2 = ctk.CTkFrame(wf, fg_color="transparent")
        hdr2.pack(fill="x", padx=15, pady=(10, 3))
        ctk.CTkLabel(hdr2, text="🖼️ Промпты для Wnanobanana (изображения)", font=("SF Pro Text", 14, "bold"),
                     text_color=COLOR_TEXT_MAIN).pack(side="left")
        self.lbl_whisk_count = ctk.CTkLabel(hdr2, text="0 промптов", font=("SF Pro Text", 11),
                                             text_color=COLOR_ACCENT_GOLD)
        self.lbl_whisk_count.pack(side="right")
        
        ctk.CTkLabel(wf, text="Каждая строка = 1 изображение. Количество должно совпадать с кол-вом сцен!",
                     font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(0, 5))
        
        self.custom_whisk_tb = ctk.CTkTextbox(wf, height=140, font=("SF Pro Text", 13),
                                               fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER,
                                               corner_radius=10, text_color=COLOR_TEXT_MAIN)
        self.custom_whisk_tb.pack(fill="x", padx=15, pady=(0, 12))
        self._add_context_menu(self.custom_whisk_tb)
        self.custom_whisk_tb.bind("<KeyRelease>", lambda e: self._update_custom_counts())
        
        # ─── 3. ПРОМПТЫ ДЛЯ ВИДЕО-АНИМАЦИЙ (ОПЦИОНАЛЬНО) ───
        gf = ctk.CTkFrame(self.custom_panel, fg_color=COLOR_CARD_BG, corner_radius=12)
        gf.pack(fill="x", pady=(0, 8))
        
        hdr3 = ctk.CTkFrame(gf, fg_color="transparent")
        hdr3.pack(fill="x", padx=15, pady=(10, 3))
        ctk.CTkLabel(hdr3, text="🎬 Промпты для видео-анимаций (опционально)", font=("SF Pro Text", 14, "bold"),
                     text_color=COLOR_TEXT_MAIN).pack(side="left")
        
        self.lbl_grok_badge = ctk.CTkLabel(hdr3, text="⏭️ Пропуск", font=("SF Pro Text", 11, "bold"),
                                            text_color=COLOR_TEXT_SEC)
        self.lbl_grok_badge.pack(side="right")
        
        ctk.CTkLabel(gf, text="Оставьте пустым — видео-анимация будет пропущена. 1 строка = 1 видео.",
                     font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=15, pady=(0, 5))
        
        self.custom_grok_tb = ctk.CTkTextbox(gf, height=100, font=("SF Pro Text", 13),
                                              fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER,
                                              corner_radius=10, text_color=COLOR_TEXT_MAIN)
        self.custom_grok_tb.pack(fill="x", padx=15, pady=(0, 12))
        self._add_context_menu(self.custom_grok_tb)
        self.custom_grok_tb.bind("<KeyRelease>", lambda e: self._update_custom_counts())
        
        # Match indicator
        self.lbl_match = ctk.CTkLabel(self.custom_panel, text="", font=("SF Pro Text", 12, "bold"),
                                       text_color=COLOR_TEXT_SEC)
        self.lbl_match.pack(fill="x", pady=(0, 5))
        
        # Load existing data
        self._load_custom_data()
        self._update_custom_counts()
    
    def _load_custom_data(self):
        """Load saved custom data into the 3 text fields"""
        custom_scenes = self.data.get("custom_scenes", [])
        bulk_script = self.data.get("custom_script_bulk", "")
        bulk_whisk = self.data.get("custom_whisk_bulk", "")
        bulk_grok = self.data.get("custom_grok_bulk", "")
        
        if bulk_script:
            self.custom_script_tb.insert("1.0", bulk_script)
        elif custom_scenes:
            narrations = [sc.get("narration", "") for sc in custom_scenes]
            self.custom_script_tb.insert("1.0", "\n\n".join(narrations))
        
        if bulk_whisk:
            self.custom_whisk_tb.insert("1.0", bulk_whisk)
        elif custom_scenes:
            whisk_prompts = [sc.get("whisk_prompt", "") for sc in custom_scenes]
            self.custom_whisk_tb.insert("1.0", "\n".join(whisk_prompts))
        
        if bulk_grok:
            self.custom_grok_tb.insert("1.0", bulk_grok)
        elif custom_scenes:
            grok_prompts = [sc.get("grok_prompt", "") for sc in custom_scenes if sc.get("grok_prompt")]
            if grok_prompts:
                self.custom_grok_tb.insert("1.0", "\n".join(grok_prompts))
    
    def _parse_paragraphs(self, text):
        """Split text into paragraphs (scenes), separated by empty lines"""
        if not text.strip():
            return []
        import re
        paragraphs = re.split(r'\n\s*\n', text.strip())
        return [p.strip() for p in paragraphs if p.strip()]
    
    def _parse_lines(self, text):
        """Split text into non-empty lines"""
        if not text.strip():
            return []
        return [line.strip() for line in text.strip().split("\n") if line.strip()]
    
    def _update_custom_counts(self):
        """Update live counters and match status"""
        script_text = self.custom_script_tb.get("1.0", "end-1c")
        whisk_text = self.custom_whisk_tb.get("1.0", "end-1c")
        grok_text = self.custom_grok_tb.get("1.0", "end-1c")
        
        n_scenes = len(self._parse_paragraphs(script_text))
        n_whisk = len(self._parse_lines(whisk_text))
        n_grok = len(self._parse_lines(grok_text))
        
        self.lbl_script_count.configure(text=f"{n_scenes} сцен")
        self.lbl_whisk_count.configure(text=f"{n_whisk} промптов")
        
        if n_grok == 0:
            self.lbl_grok_badge.configure(text="⏭️ Пропуск", text_color=COLOR_TEXT_SEC)
        else:
            self.lbl_grok_badge.configure(text=f"✅ {n_grok} видео", text_color=COLOR_SUCCESS)
        
        if n_scenes == 0:
            self.lbl_match.configure(text="")
            self.lbl_scene_count.configure(text="")
        elif n_scenes == n_whisk:
            self.lbl_match.configure(text=f"✅ Совпадает: {n_scenes} сцен = {n_whisk} промптов", 
                                      text_color=COLOR_SUCCESS)
            self.lbl_scene_count.configure(text=f"✅ {n_scenes} сцен")
        else:
            self.lbl_match.configure(text=f"⚠️ Не совпадает: {n_scenes} сцен ≠ {n_whisk} промптов!", 
                                      text_color="#EAB308")
            self.lbl_scene_count.configure(text=f"⚠️ {n_scenes}≠{n_whisk}")
        
        if n_grok > 0 and n_grok != n_scenes:
            current = self.lbl_match.cget("text")
            self.lbl_match.configure(text=current + f"  |  Видео: {n_grok}≠{n_scenes}", text_color="#EAB308")
        
        # Предупреждение: при использовании Grok-видео, narration должен быть коротким
        if n_grok > 0:
            narrations = self._parse_paragraphs(script_text)
            long_scenes = []
            for idx, narr in enumerate(narrations):
                word_count = len(narr.split())
                if word_count > 12:  # >12 слов = скорее всего > 6 секунд
                    long_scenes.append(f"#{idx+1}({word_count}сл)")
            
            if long_scenes:
                warn_text = f"⚠️ Видео ~6с! Длинные сцены: {', '.join(long_scenes[:5])}"
                current = self.lbl_match.cget("text")
                self.lbl_match.configure(
                    text=current + f"\n{warn_text}" if current else warn_text,
                    text_color="#EAB308"
                )
            
            # Обновляем подсказку сценария
            self.lbl_script_hint.configure(
                text="⚠️ Видео ~6 сек! Пишите короткие фразы (5-10 слов на сцену) для синхронизации"
            )
        else:
            self.lbl_script_hint.configure(
                text="Каждый абзац (разделённый пустой строкой) = отдельная сцена для озвучки"
            )
    
    def _collect_custom_scenes(self):
        """Collect scenes from the 3 bulk text fields → list of dicts"""
        script_text = self.custom_script_tb.get("1.0", "end-1c")
        whisk_text = self.custom_whisk_tb.get("1.0", "end-1c")
        grok_text = self.custom_grok_tb.get("1.0", "end-1c")
        
        narrations = self._parse_paragraphs(script_text)
        whisk_prompts = self._parse_lines(whisk_text)
        grok_prompts = self._parse_lines(grok_text)
        
        n = max(len(narrations), len(whisk_prompts)) if narrations or whisk_prompts else 0
        scenes = []
        for i in range(n):
            scenes.append({
                "narration": narrations[i] if i < len(narrations) else "",
                "whisk_prompt": whisk_prompts[i] if i < len(whisk_prompts) else "",
                "grok_prompt": grok_prompts[i] if i < len(grok_prompts) else ""
            })
        return scenes
    
    # --- Validation ---
    def _validate_custom(self):
        """Validate Custom mode fields. Returns (ok, error_msg)"""
        script_text = self.custom_script_tb.get("1.0", "end-1c").strip()
        whisk_text = self.custom_whisk_tb.get("1.0", "end-1c").strip()
        
        if not script_text:
            self.custom_script_tb.configure(border_color="#DC2626")
            return False, "Вставьте текст сценария!"
        else:
            self.custom_script_tb.configure(border_color=COLOR_BORDER)
        
        if not whisk_text:
            self.custom_whisk_tb.configure(border_color="#DC2626")
            return False, "Вставьте промпты для Wnanobanana!"
        else:
            self.custom_whisk_tb.configure(border_color=COLOR_BORDER)
        
        narrations = self._parse_paragraphs(script_text)
        whisk_prompts = self._parse_lines(whisk_text)
        grok_prompts = self._parse_lines(self.custom_grok_tb.get("1.0", "end-1c"))
        
        if len(narrations) != len(whisk_prompts):
            resp = messagebox.askyesno(
                "⚠️ Количество не совпадает",
                f"Сцен (абзацев): {len(narrations)}\n"
                f"Wnanobanana промптов (строк): {len(whisk_prompts)}\n\n"
                f"Программа возьмёт минимум.\nПродолжить?",
                parent=self.window
            )
            if not resp:
                return False, ""
        
        if not grok_prompts:
            messagebox.showinfo("ℹ️ Без видео-анимации",
                                "Промпты пусты — видео-анимация будет пропущена.",
                                parent=self.window)
        
        return True, ""
    
    # --- Placeholder helper ---
    def _clear_placeholder(self, textbox, placeholder):
        """Clear placeholder text on focus"""
        current = textbox.get("1.0", "end-1c")
        if current == placeholder:
            textbox.delete("1.0", "end")
            textbox.configure(text_color=COLOR_TEXT_MAIN)
    
    # --- Preset handlers ---
    def _on_preset_select(self, value):
        """Handle preset selection from combo — auto-load"""
        self._load_selected_preset()
    
    def _load_selected_preset(self):
        """Load the selected preset"""
        name = self.preset_combo.get()
        if name not in self.presets:
            return
        preset = self.presets[name]
        
        # Set mode
        mode = preset.get("mode", "auto")
        self.mode_var.set(mode)
        self.seg_mode.set(mode)
        self._on_mode_switch(mode)
        
        # Fill Auto fields
        self.auto_script_tb.delete("1.0", "end")
        self.auto_script_tb.insert("1.0", preset.get("script_text", ""))
        
        self.auto_img_tb.delete("1.0", "end")
        self.auto_img_tb.insert("1.0", preset.get("image_style", ""))
        self.auto_img_tb.configure(text_color=COLOR_TEXT_MAIN)
        
        self.auto_anim_tb.delete("1.0", "end")
        self.auto_anim_tb.insert("1.0", preset.get("animation_style", ""))
        self.auto_anim_tb.configure(text_color=COLOR_TEXT_MAIN)
        
        # Fill Custom text fields (new 3-textbox format)
        self.custom_script_tb.delete("1.0", "end")
        self.custom_whisk_tb.delete("1.0", "end")
        self.custom_grok_tb.delete("1.0", "end")
        
        # Try bulk format first, then fall back to scenes
        if preset.get("custom_script_bulk"):
            self.custom_script_tb.insert("1.0", preset["custom_script_bulk"])
        elif preset.get("custom_scenes"):
            narrations = [sc.get("narration", "") for sc in preset["custom_scenes"]]
            self.custom_script_tb.insert("1.0", "\n\n".join(narrations))
        
        if preset.get("custom_whisk_bulk"):
            self.custom_whisk_tb.insert("1.0", preset["custom_whisk_bulk"])
        elif preset.get("custom_scenes"):
            prompts = [sc.get("whisk_prompt", "") for sc in preset["custom_scenes"]]
            self.custom_whisk_tb.insert("1.0", "\n".join(prompts))
        
        if preset.get("custom_grok_bulk"):
            self.custom_grok_tb.insert("1.0", preset["custom_grok_bulk"])
        elif preset.get("custom_scenes"):
            grok_p = [sc.get("grok_prompt", "") for sc in preset["custom_scenes"] if sc.get("grok_prompt")]
            if grok_p:
                self.custom_grok_tb.insert("1.0", "\n".join(grok_p))
        
        self._update_custom_counts()
        print(f"✅ Loaded preset: {name}")
    
    def _save_current_preset(self):
        """Save current settings as a new preset"""
        dialog = ctk.CTkInputDialog(text="Введите имя пресета:", title="💾 Сохранить пресет")
        name = dialog.get_input()
        
        if name and name.strip():
            name = name.strip()
            self.presets[name] = self._collect_all_data()
            self._save_presets()
            
            self.preset_combo.configure(values=list(self.presets.keys()))
            self.preset_combo.set(name)
            print(f"✅ Saved preset: {name}")
    
    def _delete_selected_preset(self):
        """Delete the selected preset"""
        name = self.preset_combo.get()
        if name in self.presets:
            del self.presets[name]
            self._save_presets()
            
            preset_names = list(self.presets.keys()) if self.presets else ["(нет сохранённых)"]
            self.preset_combo.configure(values=preset_names)
            self.preset_combo.set("Выбрать пресет...")
            print(f"🗑️ Deleted preset: {name}")
    
    # --- Data collection ---
    def _collect_all_data(self):
        """Collect all data from both panels"""
        mode = self.mode_var.get()
        
        # Auto fields
        auto_script = self.auto_script_tb.get("1.0", "end-1c").strip()
        auto_img = self.auto_img_tb.get("1.0", "end-1c").strip()
        auto_anim = self.auto_anim_tb.get("1.0", "end-1c").strip()
        
        # Clean placeholders
        if auto_img.startswith("Пример:"):
            auto_img = ""
        if auto_anim.startswith("Пример:"):
            auto_anim = ""
        
        # Custom bulk fields
        custom_script_bulk = self.custom_script_tb.get("1.0", "end-1c").strip()
        custom_whisk_bulk = self.custom_whisk_tb.get("1.0", "end-1c").strip()
        custom_grok_bulk = self.custom_grok_tb.get("1.0", "end-1c").strip()
        
        return {
            "mode": mode,
            "script_text": auto_script,
            "image_style": auto_img,
            "animation_style": auto_anim,
            "custom_scenes": self._collect_custom_scenes(),
            "custom_script_bulk": custom_script_bulk,
            "custom_whisk_bulk": custom_whisk_bulk,
            "custom_grok_bulk": custom_grok_bulk,
            "default_whisk_style": "",
            "default_grok_style": ""
        }
    
    def _cancel(self):
        """Cancel and close window"""
        self.window.destroy()
    
    def _apply(self):
        """Apply settings with validation and close window"""
        mode = self.mode_var.get()
        
        # Validate Custom mode
        if mode == "custom":
            ok, err = self._validate_custom()
            if not ok:
                messagebox.showwarning("⚠️ Заполните все поля", err, parent=self.window)
                return  # Don't close — user must fix
        
        result = self._collect_all_data()
        
        if self.callback:
            self.callback(result)
        self.window.destroy()

# --- UI COMPONENTS ---
class ProjectCardFrame(ctk.CTkFrame):
    def __init__(self, master, index, delete_callback, app, clone_youtube_callback=None):
        super().__init__(master, fg_color=COLOR_CARD_BG, corner_radius=20, border_width=1, border_color="#2A2A2A")
        self.configure(fg_color=COLOR_CARD_BG)
        self.app = app
        self.index = index
        self.delete_callback = delete_callback
        self.clone_callback = clone_youtube_callback
        self._cloned_scenes = None
        self.clone_images = []
        
        # Initialize subtitle settings with default preset
        self.subtitle_settings = SubtitleStudioWindow.DEFAULT_PRESETS["Default"].copy()
        
        # Initialize Script Mode data (extended)
        self.script_mode_data = {
            "mode": "auto",
            "script_text": "",
            "image_style": "",
            "animation_style": "",
            "custom_scenes": [],
            "custom_script_bulk": "",
            "custom_whisk_bulk": "",
            "custom_grok_bulk": "",
            "default_whisk_style": "",
            "default_grok_style": ""
        }
        self.script_mode_enabled = False
        
        self.grid_columnconfigure(1, weight=1)
        
        # Header
        self.header_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.header_frame.pack(fill="x", padx=30, pady=(10, 2))
        
        ctk.CTkLabel(self.header_frame, text=f"project #{index+1}", font=("Monospace", 12, "bold"), text_color=COLOR_ACCENT_GOLD).pack(side="left", padx=(0, 10))
        
        self.entry_topic = ctk.CTkTextbox(self.header_frame, height=40, font=("SF Pro Display", 16),
                                          fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER,
                                          corner_radius=12, text_color=COLOR_TEXT_MAIN)
        self.entry_topic.pack(side="left", fill="x", expand=True)
        self.entry_topic.insert("1.0", "Enter Video Topic or Paste Script...")
        self._add_context_menu(self.entry_topic)
        
        # AI Autofill Button
        self.btn_ai_fill = ctk.CTkButton(self.header_frame, text="✨ AI", width=60, height=40,
                                         fg_color="#8B5CF6", hover_color="#7C3AED", 
                                         text_color="white", font=("SF Pro Text", 12, "bold"),
                                         corner_radius=10, command=self._on_ai_autofill)
        self.btn_ai_fill.pack(side="left", padx=(10, 0))
        
        # AI Improve Button
        self.btn_ai_improve = ctk.CTkButton(self.header_frame, text="🔧", width=40, height=40,
                                            fg_color="#059669", hover_color="#047857", 
                                            text_color="white", font=("SF Pro Text", 14, "bold"),
                                            corner_radius=10, command=self._on_ai_improve)
        self.btn_ai_improve.pack(side="left", padx=(5, 0))
        
        self.btn_del = ctk.CTkButton(self.header_frame, text="🗑️", width=40, height=40, 
                                     fg_color="transparent", hover_color=COLOR_DANGER, 
                                     text_color=COLOR_TEXT_SEC, font=("Arial", 20),
                                     command=lambda: delete_callback(self))
        self.btn_del.pack(side="right", padx=(15, 0))
        
        self.yt_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.yt_frame.pack(fill="x", padx=20, pady=(0, 5))
        
        ctk.CTkLabel(self.yt_frame, text="📺 CLONE FROM YOUTUBE", font=FONT_SUBHEADER, text_color=COLOR_ACCENT_GOLD).pack(side="left", padx=(0, 10))
        self.entry_yt_url = ctk.CTkEntry(self.yt_frame, placeholder_text="Paste YouTube URL...", fg_color=COLOR_INPUT_BG, 
                                         border_width=1, border_color=COLOR_BORDER, width=350, height=35)
        self.entry_yt_url.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self._add_context_menu(self.entry_yt_url)
        
        self.btn_upload_screens = ctk.CTkButton(self.yt_frame, text="📁", width=40, height=35,
                                                fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER, text_color=COLOR_ACCENT,
                                                command=self._select_clone_images)
        self.btn_upload_screens.pack(side="left", padx=(0, 10))
        
        self.lbl_screen_count = ctk.CTkLabel(self.yt_frame, text="", font=("SF Pro Text", 10), text_color=COLOR_TEXT_SEC)
        self.lbl_screen_count.pack(side="left", padx=(0, 5))
        
        self.btn_clone = ctk.CTkButton(self.yt_frame, text="✨ ANALYZE VIDEO", width=180, height=50,
                                        fg_color=COLOR_ACCENT_GOLD, hover_color=COLOR_GOLD_HOVER, text_color="#000000",
                                        font=("SF Pro Display", 14, "bold"), corner_radius=12,
                                        command=self._on_clone_click)
        self.btn_clone.pack(side="right")
        
        # Settings Grid
        self.settings_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.settings_frame.pack(fill="x", padx=30, pady=(0, 5))

        # Removed redundant VIDEO SETTINGS label to save space
        
        r1 = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        r1.pack(fill="x", pady=(5, 2))
        r1.columnconfigure((0, 1, 2, 3), weight=1)
        
        _, self.combo_lang = self.create_input_group(r1, "LANGUAGE", ctk.CTkOptionMenu, values=[
            "English", "Russian", "Spanish", "Japanese", "Chinese", "German", "French", "Italian", "Portuguese", "Polish", "Turkish", "Korean", "Dutch", "Swedish", "Danish", "Arabic", "Czech", "Finnish", "Filipino", "Greek", "Hindi", "Hungarian", "Indonesian", "Malay", "Romanian", "Slovak", "Ukrainian", "Croatian", "Bulgarian"
        ], height=30)
        self.combo_lang.set("Russian")
        self.combo_lang.master.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        
        _, self.combo_voice = self.create_input_group(r1, "VOICE", ctk.CTkOptionMenu, values=["ElevenLabs", "Edge TTS", "Google TTS"], height=30)
        self.combo_voice.set("Edge TTS")
        self.combo_voice.master.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        
        _, self.entry_style = self.create_input_group(r1, "TEXT STYLE", ctk.CTkEntry, placeholder_text="e.g. Cinematic", height=30)
        self.entry_style.master.grid(row=0, column=2, sticky="ew", padx=(0, 10))
        
        _, self.combo_duration = self.create_input_group(r1, "DURATION", ctk.CTkOptionMenu, values=["10 Sec (Test)", "30 Sec", "1 Min", "3 Min", "5 Min", "10 Min", "15 Min", "Custom..."], height=30, command=self._on_duration_change)
        self.combo_duration.set("1 Min")
        self.combo_duration.master.grid(row=0, column=3, sticky="ew")
        
        r2 = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        r2.pack(fill="x")
        r2.columnconfigure((0, 1, 2), weight=1)
        
        _, self.entry_img_style = self.create_input_group(r2, "IMAGE STYLE", ctk.CTkEntry, placeholder_text="e.g. Cyberpunk", height=30)
        self.entry_img_style.master.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        
        _, self.entry_rules = self.create_input_group(r2, "CUSTOM RULES", ctk.CTkEntry, placeholder_text="Instructions...", height=30)
        self.entry_rules.master.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        
        _, self.entry_structure = self.create_input_group(r2, "STRUCTURE", ctk.CTkEntry, placeholder_text="e.g. Hook, Story, CTA", height=30)
        # Оставляем пустым - заполнится через AI или вручную
        self.entry_structure.master.grid(row=0, column=2, sticky="ew", padx=(0, 10))
        
        self.chk_subs = ctk.CTkCheckBox(r2, text="SUBTITLES", font=("SF Pro Text", 12, "bold"), fg_color=COLOR_ACCENT)
        self.chk_subs.grid(row=0, column=3, sticky="e", pady=(15, 0))
        self.chk_subs.select()

        # Tools Row
        r3 = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        r3.pack(fill="x", pady=(10, 0))
        
        self.combo_aspect = ctk.CTkOptionMenu(r3, values=["🖥️ 16:9 (YouTube)", "📱 9:16 (Shorts)"], 
                                              fg_color=COLOR_ACCENT_GOLD, button_color=COLOR_ACCENT_GOLD, button_hover_color=COLOR_GOLD_HOVER,
                                              text_color="#000000", font=("SF Pro Text", 12, "bold"))
        self.combo_aspect.pack(side="left", padx=(0, 20))
        
        self.chk_nanobanana_v2 = ctk.CTkCheckBox(r3, text="🍌 NanoBanana Pro", fg_color="#F4B400", checkmark_color="black")
        self.chk_nanobanana_v2.pack(side="left", padx=(0, 20))
        self.chk_nanobanana_v2.select()
        
        self.chk_flow = ctk.CTkCheckBox(r3, text="🎬 Veo 3.1", fg_color="#8E24AA", font=("SF Pro Text", 14, "bold"), hover_color="#AB47BC", checkmark_color="white", border_width=2, corner_radius=8, width=180, height=40)
        self.chk_flow.pack(side="left")

        self.chk_ken = ctk.CTkCheckBox(r3, text="📷 Ken Burns", fg_color=COLOR_ACCENT_GOLD, font=("SF Pro Text", 14, "bold"), hover_color=COLOR_GOLD_HOVER, checkmark_color="#000000", border_width=2, corner_radius=8, border_color=COLOR_BORDER, width=180, height=40)
        self.chk_ken.pack(side="left", padx=(20, 10))
        self.chk_ken.select()
        
        self.chk_fade = ctk.CTkCheckBox(r3, text="🕊 Fade", fg_color=COLOR_ACCENT_GOLD, font=("SF Pro Text", 14, "bold"), hover_color=COLOR_GOLD_HOVER, checkmark_color="#000000", border_width=2, corner_radius=8, width=180, height=40)
        self.chk_fade.pack(side="left", padx=(0, 10))
        self.chk_fade.select()
        
        # Script Mode Button
        self.btn_script_mode = ctk.CTkButton(r3, text="📝 Script Mode", fg_color="#6366F1", hover_color="#4F46E5",
                                              text_color="white", font=("SF Pro Text", 12, "bold"),
                                              width=130, height=35, corner_radius=10,
                                              command=self._open_script_mode)
        self.btn_script_mode.pack(side="left", padx=(15, 0))
        
        # Content Source Badge (replaces old lbl_script_status)
        self.lbl_content_source = ctk.CTkLabel(r3, text="", font=("SF Pro Text", 10, "bold"),
                                                text_color=COLOR_TEXT_SEC, corner_radius=8, height=24)
        self.lbl_content_source.pack(side="left", padx=(5, 0))

        # Row 3c: Effects & Audio
        r3c = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        r3c.pack(fill="x", pady=(5, 0))
        
        # Silence Removal
        ctk.CTkLabel(r3c, text="🔊 SILENCE REMOVAL:", font=("SF Pro Text", 11, "bold"), text_color="#8A8A8A").pack(side="left", padx=(0, 5))
        self.combo_silence = ctk.CTkOptionMenu(r3c, values=["Off", "Soft", "Balanced", "Aggressive"], width=110, height=24,
                                             fg_color=COLOR_ACCENT_GOLD, button_color=COLOR_ACCENT_GOLD, button_hover_color=COLOR_GOLD_HOVER,
                                             text_color="#000000", font=("SF Pro Text", 11, "bold"))
        self.combo_silence.pack(side="left", padx=(0, 20))
        self.combo_silence.set("Off")

        self.chk_lut = ctk.CTkCheckBox(r3c, text="🎨 CINEMATIC LUT", fg_color=COLOR_ACCENT_GOLD, font=("SF Pro Text", 12, "bold"), 
                                       hover_color=COLOR_GOLD_HOVER, checkmark_color="#000000", border_width=2, 
                                       corner_radius=8, border_color=COLOR_BORDER, height=30)
        self.chk_lut.pack(side="left", padx=(0, 20))
        
        self.chk_normalize = ctk.CTkCheckBox(r3c, text="🔊 AUDIO NORMALIZE", fg_color=COLOR_ACCENT_GOLD, font=("SF Pro Text", 12, "bold"), 
                                             hover_color=COLOR_GOLD_HOVER, checkmark_color="#000000", border_width=2, 
                                             corner_radius=8, border_color=COLOR_BORDER, height=30)
        self.chk_normalize.pack(side="left", padx=(0, 20))

        self.chk_dual_audio = ctk.CTkCheckBox(r3c, text="🔊 TWO TRACK AUDIO", fg_color="#06B6D4", font=("SF Pro Text", 12, "bold"), 
                                              hover_color="#0891B2", checkmark_color="white", border_width=2, 
                                              corner_radius=8, border_color="#155E75", height=30)
        self.chk_dual_audio.pack(side="left", padx=(0, 20))

        # Row 3d: Whisk Character & Grok Video Integration
        r3d = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        r3d.pack(fill="x", pady=(10, 0))
        
        # Video Generation Checkbox
        self.chk_generate_video = ctk.CTkCheckBox(r3d, text="🎬 Generate Video", fg_color="#10B981", 
                                                   font=("SF Pro Text", 12, "bold"), hover_color="#059669", 
                                                   checkmark_color="white", border_width=2, corner_radius=8, height=30)
        self.chk_generate_video.pack(side="left", padx=(0, 20))
        
        # Save Character Checkbox
        self.chk_save_character = ctk.CTkCheckBox(r3d, text="👤 Save Character", fg_color="#F59E0B", 
                                                   font=("SF Pro Text", 12, "bold"), hover_color="#D97706", 
                                                   checkmark_color="white", border_width=2, corner_radius=8, height=30)
        self.chk_save_character.pack(side="left", padx=(0, 20))
        
        # Character Image File Picker
        self.character_image_path = None
        
        def select_character_image():
            path = filedialog.askopenfilename(
                title="Select Character Image",
                filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.webp")]
            )
            if path:
                self.character_image_path = path
                btn_character.configure(text=f"📁 {os.path.basename(path)[:20]}", fg_color=COLOR_SUCCESS)
                self.app.safe_log(f"✅ Character image selected: {os.path.basename(path)}")
        
        btn_character = ctk.CTkButton(r3d, text="📤 Upload Character", width=150, height=30,
                                       fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER,
                                       text_color=COLOR_TEXT_MAIN, font=("SF Pro Text", 11, "bold"),
                                       border_width=1, border_color=COLOR_BORDER,
                                       command=select_character_image)
        btn_character.pack(side="left", padx=(0, 10))

        # Row 3e: SCRIPT MODE (Removed - replaced by popup button)
        # Old implementation removed to fix AttributeError


        # Row 4: Background Music
        r4 = ctk.CTkFrame(self.settings_frame, fg_color="transparent")
        r4.pack(fill="x", pady=(10, 0))
        r4.columnconfigure((0, 1), weight=1)
        
        # Scan music - now in data/music/
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        music_dir = os.path.join(project_root, "data", "music")
        music_files = ["None"]
        if os.path.exists(music_dir):
            try:
                files = [f for f in os.listdir(music_dir) if f.endswith(('.mp3', '.wav'))]
                music_files.extend(files)
            except: pass
            
        _, self.combo_music = self.create_input_group(r4, "BACKGROUND MUSIC", ctk.CTkOptionMenu, values=music_files, height=30)
        self.combo_music.master.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        
        _, self.entry_vol = self.create_input_group(r4, "MUSIC VOLUME (0.01 - 1.0)", ctk.CTkEntry, placeholder_text="0.1", height=30)
        self.entry_vol.insert(0, "0.1")
        self.entry_vol.master.grid(row=0, column=1, sticky="ew", padx=(0, 10))

        # SEO & Thumb & Subtitle buttons moved to new row/area
        ctk.CTkButton(r3c, text="🎬 SUBTITLES", width=110, height=30, fg_color="#9333EA", hover_color="#A855F7", text_color="white", font=("SF Pro Text", 11, "bold"), corner_radius=8, command=self._open_subtitle_studio).pack(side="right", padx=5)
        ctk.CTkButton(r3c, text="✨ SEO", width=80, height=30, fg_color=COLOR_ACCENT_GOLD, hover_color=COLOR_GOLD_HOVER, text_color="#000000", font=("SF Pro Text", 11, "bold"), corner_radius=8, command=self._open_seo_tool).pack(side="right", padx=5)
        ctk.CTkButton(r3c, text="🧑 AVATAR", width=90, height=30, fg_color="#10B981", hover_color="#059669", text_color="white", font=("SF Pro Text", 11, "bold"), corner_radius=8, command=self._open_avatar_tool).pack(side="right", padx=5)
        ctk.CTkButton(r3c, text="🎨 THUMBNAIL", width=100, height=30, fg_color=COLOR_PINK, hover_color="#F472B6", text_color="white", font=("SF Pro Text", 11, "bold"), corner_radius=8, command=self._open_thumbnail_tool).pack(side="right", padx=5)

    def create_input_group(self, parent, label_text, widget_class, **kwargs):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        ctk.CTkLabel(f, text=label_text.upper(), font=("SF Pro Text", 10, "bold"), text_color="#6B7280", anchor="w").pack(anchor="w", pady=(0, 2))
        if widget_class == ctk.CTkOptionMenu:
            w = widget_class(f, fg_color=COLOR_INPUT_BG, button_color=COLOR_INPUT_BG, button_hover_color="#2A2A2A",
                             text_color=COLOR_TEXT_MAIN, corner_radius=10, dropdown_fg_color=COLOR_CARD_BG, dropdown_hover_color="#2A2A2A", **kwargs)
        else:
            w = widget_class(f, fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER, 
                             corner_radius=8, text_color=COLOR_TEXT_MAIN, **kwargs)
            if widget_class == ctk.CTkEntry: self._add_context_menu(w)
        w.pack(fill="x")
        return f, w

    def _add_context_menu(self, widget):
        menu = Menu(widget, tearoff=0)
        
        # Helper to get clipboard using tkinter
        def get_tk_clipboard():
            try:
                return widget.clipboard_get()
            except:
                return ""
        
        # Helper to set clipboard using tkinter
        def set_tk_clipboard(text):
            try:
                widget.clipboard_clear()
                widget.clipboard_append(text)
                widget.update()
            except:
                pass
        
        menu.add_command(label="Paste", command=lambda: widget.insert(tk.INSERT, get_tk_clipboard()))
        menu.add_command(label="Clear", command=lambda: widget.delete(0, tk.END) if isinstance(widget, ctk.CTkEntry) else widget.delete("1.0", tk.END))
        widget.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        
        # Keyboard shortcuts for copy/paste
        def paste_text(event):
            try:
                text = get_tk_clipboard()
                if text:
                    # Delete selected text first if any
                    try:
                        if isinstance(widget, ctk.CTkEntry):
                            widget.delete("sel.first", "sel.last")
                        else:
                            widget.delete("sel.first", "sel.last")
                    except:
                        pass
                    # Insert at cursor
                    widget.insert(tk.INSERT, text)
            except Exception as e:
                print(f"Paste error: {e}")
            return "break"
        
        def copy_text(event):
            try:
                if isinstance(widget, ctk.CTkEntry):
                    sel = widget.selection_get()
                elif isinstance(widget, ctk.CTkTextbox):
                    sel = widget.get("sel.first", "sel.last")
                else:
                    sel = widget.get("sel.first", "sel.last")
                
                if sel:
                    set_tk_clipboard(sel)
            except Exception as e:
                print(f"Copy error: {e}")
            return "break"
        
        def cut_text(event):
            try:
                # Copy first
                if isinstance(widget, ctk.CTkEntry):
                    sel = widget.selection_get()
                elif isinstance(widget, ctk.CTkTextbox):
                    sel = widget.get("sel.first", "sel.last")
                else:
                    sel = widget.get("sel.first", "sel.last")
                
                if sel:
                    set_tk_clipboard(sel)
                    # Then delete
                    if isinstance(widget, ctk.CTkEntry):
                        widget.delete("sel.first", "sel.last")
                    else:
                        widget.delete("sel.first", "sel.last")
            except Exception as e:
                print(f"Cut error: {e}")
            return "break"
        
        def select_all(event):
            try:
                if isinstance(widget, ctk.CTkEntry):
                    widget.select_range(0, tk.END)
                    widget.icursor(tk.END)
                elif isinstance(widget, ctk.CTkTextbox):
                    widget.tag_add("sel", "1.0", "end-1c")
                    widget.mark_set(tk.INSERT, "end-1c")
                else:
                    widget.tag_add("sel", "1.0", "end-1c")
            except Exception as e:
                print(f"Select all error: {e}")
            return "break"
        
        # Windows/Linux bindings (lowercase only since Tkinter handles case)
        widget.bind("<Control-v>", paste_text)
        widget.bind("<Control-c>", copy_text)
        widget.bind("<Control-x>", cut_text)
        widget.bind("<Control-a>", select_all)
        
        # macOS bindings (Command key)
        if sys.platform == 'darwin':
            widget.bind("<Command-v>", paste_text)
            widget.bind("<Command-c>", copy_text)
            widget.bind("<Command-x>", cut_text)
            widget.bind("<Command-a>", select_all)

    def _on_duration_change(self, choice):
        """Handle custom duration input"""
        if choice == "Custom...":
            # Show dialog for custom duration
            dialog = ctk.CTkInputDialog(text="Enter duration in minutes (1-60):", title="Custom Duration")
            minutes = dialog.get_input()
            if minutes:
                try:
                    mins = int(minutes)
                    if 1 <= mins <= 60:
                        custom_value = f"{mins} Min"
                        # Update the combo box with custom value
                        current_values = ["10 Sec (Test)", "30 Sec", "1 Min", "3 Min", "5 Min", "10 Min", "15 Min", "Custom..."]
                        if custom_value not in current_values:
                            current_values.insert(-1, custom_value)  # Insert before "Custom..."
                        self.combo_duration.configure(values=current_values)
                        self.combo_duration.set(custom_value)
                    else:
                        messagebox.showwarning("Invalid Input", "Please enter a number between 1 and 60")
                        self.combo_duration.set("1 Min")
                except ValueError:
                    messagebox.showwarning("Invalid Input", "Please enter a valid number")
                    self.combo_duration.set("1 Min")
            else:
                # User cancelled, reset to default
                self.combo_duration.set("1 Min")

    def _select_clone_images(self):
        paths = filedialog.askopenfilenames(title="Select Screenshots", filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.webp")])
        if paths:
            self.clone_images = list(paths)
            self.lbl_screen_count.configure(text=f"{len(paths)} IMG")
            self.btn_upload_screens.configure(fg_color=COLOR_ACCENT, text_color="black")

    def _on_clone_click(self):
        url = self.entry_yt_url.get().strip()
        if self.clone_callback and url:
            self.clone_callback(self, url)
        else:
            self.entry_yt_url.configure(border_color=COLOR_DANGER)
            self.after(1000, lambda: self.entry_yt_url.configure(border_color=COLOR_BORDER))

    def _open_script_mode(self):
        """Open Script Mode popup window"""
        def on_apply(data):
            self.script_mode_data = data
            mode = data.get("mode", "auto")
            
            # Determine if script mode is enabled
            if mode == "custom":
                self.script_mode_enabled = len(data.get("custom_scenes", [])) > 0
            else:
                self.script_mode_enabled = bool(data.get("script_text", "").strip())
            
            # Update content source badge
            self._update_content_source_badge()
            
            if self.script_mode_enabled:
                if mode == "custom":
                    n = len(data.get("custom_scenes", []))
                    has_grok = any(sc.get("grok_prompt") for sc in data.get("custom_scenes", []))
                    grok_info = "+ видео" if has_grok else "без видео"
                    self.app.safe_log(f"📝 Script Mode (Кастом): {n} сцен ({grok_info})")
                else:
                    w = len(data.get('script_text', '').split())
                    self.app.safe_log(f"📝 Script Mode (Авто): сценарий применён ({w} слов)")
        
        ScriptModeWindow(self, initial_data=self.script_mode_data, callback=on_apply)
    
    def _update_content_source_badge(self):
        """Update the content source badge on the project card"""
        if self.script_mode_enabled:
            mode = self.script_mode_data.get("mode", "auto")
            if mode == "custom":
                n = len(self.script_mode_data.get("custom_scenes", []))
                has_grok = any(sc.get("grok_prompt") for sc in self.script_mode_data.get("custom_scenes", []))
                grok_tag = " 🎬" if has_grok else ""
                self.lbl_content_source.configure(text=f"✍️ Кастом · {n} сцен{grok_tag}",
                                                  fg_color="#059669", text_color="white")
                self.btn_script_mode.configure(fg_color="#059669")
            else:
                w = len(self.script_mode_data.get('script_text', '').split())
                self.lbl_content_source.configure(text=f"📝 Авто · {w} сл.",
                                                  fg_color="#6366F1", text_color="white")
                self.btn_script_mode.configure(fg_color=COLOR_SUCCESS)
        elif self._cloned_scenes:
            self.lbl_content_source.configure(text="📺 YouTube Clone",
                                              fg_color=COLOR_ACCENT_GOLD, text_color="#000000")
            self.btn_script_mode.configure(fg_color="#6366F1")
        else:
            self.lbl_content_source.configure(text="", fg_color="transparent")
            self.btn_script_mode.configure(fg_color="#6366F1")

    def fill_from_analysis(self, data):
        self.entry_topic.delete("1.0", tk.END)
        self.entry_topic.insert("1.0", data.get("topic", ""))
        self.entry_style.delete(0, tk.END)
        self.entry_style.insert(0, data.get("style", ""))
        self.entry_structure.delete(0, tk.END)
        self.entry_structure.insert(0, data.get("structure", ""))
        self.entry_img_style.delete(0, tk.END)
        self.entry_img_style.insert(0, data.get("visual_style", ""))
        self._cloned_scenes = data.get("scenes", [])
        # Update badge to show YouTube Clone
        self._update_content_source_badge()

    def get_data(self):
        return {
            "topic": self.entry_topic.get("1.0", "end-1c").strip(),
            "language": self.combo_lang.get(),
            "style": self.entry_style.get(),
            "rules": self.entry_rules.get(),
            "structure": self.entry_structure.get(),
            "voice": self.combo_voice.get(),
            "duration": self.combo_duration.get(),
            "aspect_ratio": self.combo_aspect.get(),
            "img_style": self.entry_img_style.get(),
            "use_subs": self.chk_subs.get(),
            "subtitle_settings": self.subtitle_settings,
            "music_track": self.combo_music.get(),
            "music_vol": self.entry_vol.get(),
            "remove_silence": self.combo_silence.get(),
            "ken_burns": self.chk_ken.get(),
            "fade_transitions": self.chk_fade.get(),
            "cinematic_lut": self.chk_lut.get(),
            "normalize_audio": self.chk_normalize.get(),
            "dual_audio_tracks": self.chk_dual_audio.get(),
            "use_veo": False,
            "use_nanobanana_v2": self.chk_nanobanana_v2.get(),
            "use_labs_flow": self.chk_flow.get(),
            "cloned_scenes": self._cloned_scenes,
            "generate_video": self.chk_generate_video.get(),
            "save_character": self.chk_save_character.get(),
            "character_image": self.character_image_path,
            "script_mode": self.script_mode_enabled,
            "script_mode_mode": self.script_mode_data.get("mode", "auto"),
            "script_text": self.script_mode_data.get("script_text", ""),
            "script_image_style": self.script_mode_data.get("image_style", ""),
            "script_animation_style": self.script_mode_data.get("animation_style", ""),
            "custom_scenes": self.script_mode_data.get("custom_scenes", []),
            "custom_script_bulk": self.script_mode_data.get("custom_script_bulk", ""),
            "custom_whisk_bulk": self.script_mode_data.get("custom_whisk_bulk", ""),
            "custom_grok_bulk": self.script_mode_data.get("custom_grok_bulk", ""),
            "default_whisk_style": self.script_mode_data.get("default_whisk_style", ""),
            "default_grok_style": self.script_mode_data.get("default_grok_style", "")
        }

    def _on_ai_autofill(self):
        """AI-автозаполнение всех полей на основе темы через ChatGPT браузер"""
        try:
            print("🔵 [DEBUG] Autofill button clicked!")  # DEBUG
            self.app.safe_log("🔵 Автозаполнение запущено")
            
            topic = self.entry_topic.get("1.0", "end-1c").strip()
            
            if not topic or topic == "Enter Video Topic or Paste Script...":
                self.btn_ai_fill.configure(fg_color=COLOR_DANGER)
                self.after(1000, lambda: self.btn_ai_fill.configure(fg_color="#8B5CF6"))
                return
            
            # Disable button and show loading
            self.btn_ai_fill.configure(state="disabled", text="⏳")
            self.app.safe_log(f"✨ Автозаполнение: Анализ '{topic[:30]}...'")
            
            def worker():
                import asyncio
                import re
                import json as json_mod
                
                # Import ChatGPTBot
                try:
                    import sys
                    scripts_path = os.path.join(os.path.dirname(__file__), "..", "scripts")
                    if scripts_path not in sys.path:
                        sys.path.append(scripts_path)
                    from chatgpt_bot import ChatGPTBot
                except ImportError as e:
                    self.after(0, lambda: self.app.safe_log(f"❌ Модуль не найден: {e}"))
                    self.after(0, lambda: self.btn_ai_fill.configure(state="normal", text="✨ AI"))
                    return
                
                # Build prompt
                prompt = f"""
                Ты — AI-ассистент для видео-продакшена. Проанализируй идею видео и предложи оптимальные настройки.
                
                ИДЕЯ ВИДЕО: "{topic}"
                
                ЗАДАЧА:
                1. Определи лучший язык для этой темы
                2. Подбери стиль текста
                3. Определи оптимальную длительность
                4. Подбери визуальный стиль изображений
                5. Предложи структуру видео
                6. Добавь кастомные правила
                
                ФОРМАТ ОТВЕТА (ТОЛЬКО JSON):
                {{
                    "topic": "Улучшенная формулировка темы",
                    "language": "Russian",
                    "style": "Cinematic",
                    "duration": "1 Min",
                    "img_style": "Cinematic, Photorealistic, 4K",
                    "structure": "Intro, Body, Conclusion",
                    "rules": "Правила для этой темы",
                    "aspect_ratio": "🖥️ 16:9 (YouTube)"
                }}
                """
                
                async def run_bot():
                    bot = ChatGPTBot(headless=self.app.config.get("headless_browsers", False))
                    try:
                        await bot.start()
                        self.after(0, lambda: self.app.safe_log("   🌐 Браузер открыт..."))
                        response = await bot.generate_text(prompt)
                        return response
                    finally:
                        await bot.stop()
                
                try:
                    response_text = asyncio.run(run_bot())
                    self.after(0, lambda: self.app.safe_log("   📝 Обработка ответа..."))
                    
                    # Parse JSON
                    try:
                        json_match = re.search(r"\{.*\}", response_text, re.DOTALL)
                        if json_match:
                            data = json_mod.loads(json_match.group(0))
                            self.after(0, lambda: self.fill_all_fields(data))
                            self.after(0, lambda: self.app.safe_log("✓ Автозаполнение завершено!"))
                        else:
                            self.after(0, lambda: self.app.safe_log(f"❌ No JSON found in response"))
                    except Exception as e:
                        self.after(0, lambda: self.app.safe_log(f"❌ Parse Error: {e}"))
                        
                except Exception as e:
                    err_msg = str(e)
                    self.after(0, lambda msg=err_msg: self.app.safe_log(f"❌ Ошибка автозаполнения: {msg}"))
                finally:
                    self.after(0, lambda: self.btn_ai_fill.configure(state="normal", text="✨ AI"))
            
            threading.Thread(target=worker, daemon=True).start()
            
        except Exception as e:
            print(f"❌ [ERROR] Autofill failed: {e}")
            import traceback
            traceback.print_exc()
            self.app.safe_log(f"❌ Критическая ошибка автозаполнения: {e}")

    def _on_ai_improve(self):
        """Улучшить текущие настройки через браузер"""
        try:
            print("🔵 [DEBUG] Improve button clicked!")  # DEBUG
            self.app.safe_log("🔵 Оптимизация запущена")
            
            topic = self.entry_topic.get("1.0", "end-1c").strip()
            
            if not topic or topic == "Enter Video Topic or Paste Script...":
                self.btn_ai_improve.configure(fg_color=COLOR_DANGER)
                self.after(1000, lambda: self.btn_ai_improve.configure(fg_color="#059669"))
                return
            
            # Get current values
            current = self.get_data()
            
            self.btn_ai_improve.configure(state="disabled", text="⏳")
            self.app.safe_log(f"🔧 Оптимизация настроек...")
            
            def worker():
                import asyncio
                import re
                import json as json_mod
                
                try:
                    import sys
                    scripts_path = os.path.join(os.path.dirname(__file__), "..", "scripts")
                    if scripts_path not in sys.path:
                        sys.path.append(scripts_path)
                    from chatgpt_bot import ChatGPTBot
                except ImportError as e:
                    self.after(0, lambda: self.app.safe_log(f"❌ Модуль не найден: {e}"))
                    self.after(0, lambda: self.btn_ai_improve.configure(state="normal", text="🔧"))
                    return
                
                prompt = f"""
                Ты — эксперт по видео-продакшену. Улучши текущие настройки для видео.
                
                ТЕКУЩИЕ НАСТРОЙКИ:
                - Тема: {current.get('topic', '')}
                - Стиль текста: {current.get('style', '')}
                - Длительность: {current.get('duration', '')}
                - Стиль изображений: {current.get('img_style', '')}
                - Структура: {current.get('structure', '')}
                - Правила: {current.get('rules', '')}
                
                ЗАДАЧА: Улучши каждый параметр:
                1. Сделай стиль текста более точным и вирусным
                2. Подбери лучший стиль изображений для этой темы
                3. Предложи оптимальную структуру для максимального вовлечения
                4. Добавь полезные правила для лучшего качества
                
                ФОРМАТ ОТВЕТА (ТОЛЬКО JSON):
                {{
                    "topic": "Улучшенная тема (более кликбейтная)",
                    "style": "Улучшенный стиль текста",
                    "duration": "{current.get('duration', '1 Min')}",
                    "img_style": "Улучшенный стиль изображений",
                    "structure": "Оптимизированная структура",
                    "rules": "Расширенные правила"
                }}
                """
                
                async def run_bot():
                    bot = ChatGPTBot(headless=self.app.config.get("headless_browsers", False))
                    try:
                        await bot.start()
                        self.after(0, lambda: self.app.safe_log("   🌐 Браузер открыт..."))
                        response = await bot.generate_text(prompt)
                        return response
                    finally:
                        await bot.stop()
                
                try:
                    response_text = asyncio.run(run_bot())
                    self.after(0, lambda: self.app.safe_log("   📝 Parsing improved settings..."))
                    
                    try:
                        json_match = re.search(r"\{.*\}", response_text, re.DOTALL)
                        if json_match:
                            data = json_mod.loads(json_match.group(0))
                            self.after(0, lambda: self.fill_all_fields(data))
                            self.after(0, lambda: self.app.safe_log("✓ Settings improved!"))
                        else:
                            self.after(0, lambda: self.app.safe_log(f"❌ No JSON in response"))
                    except Exception as e:
                        self.after(0, lambda: self.app.safe_log(f"❌ Parse Error: {e}"))
                        
                except Exception as e:
                    self.after(0, lambda: self.app.safe_log(f"❌ Ошибка оптимизации: {e}"))
                finally:
                    self.after(0, lambda: self.btn_ai_improve.configure(state="normal", text="🔧"))
            
            threading.Thread(target=worker, daemon=True).start()
            
        except Exception as e:
            print(f"❌ [ERROR] Improve failed: {e}")
            import traceback
            traceback.print_exc()
            self.app.safe_log(f"❌ Критическая ошибка оптимизации: {e}")

    def fill_all_fields(self, data):
        """Заполнить все поля формы из AI-ответа"""
        # Topic
        if data.get("topic"):
            self.entry_topic.delete("1.0", tk.END)
            self.entry_topic.insert("1.0", data["topic"])
        
        # Language - НЕ МЕНЯЕМ, оставляем выбор пользователя
        # (пользователь сам выбирает язык)
        
        # Style
        if data.get("style"):
            self.entry_style.delete(0, tk.END)
            self.entry_style.insert(0, data["style"])
        
        # Duration
        if data.get("duration"):
            try:
                self.combo_duration.set(data["duration"])
            except: pass
        
        # Image Style
        if data.get("img_style"):
            self.entry_img_style.delete(0, tk.END)
            self.entry_img_style.insert(0, data["img_style"])
        
        # Structure
        if data.get("structure"):
            self.entry_structure.delete(0, tk.END)
            self.entry_structure.insert(0, data["structure"])
        
        # Rules
        if data.get("rules"):
            self.entry_rules.delete(0, tk.END)
            self.entry_rules.insert(0, data["rules"])
        
        # Aspect Ratio
        if data.get("aspect_ratio"):
            try:
                self.combo_aspect.set(data["aspect_ratio"])
            except: pass
        
        # Flash success
        self.btn_ai_fill.configure(fg_color=COLOR_SUCCESS)
        self.after(1500, lambda: self.btn_ai_fill.configure(fg_color="#8B5CF6"))

    def _open_seo_tool(self):
        t = ctk.CTkToplevel(self)
        t.title("✨ AI Metadata Generator")
        t.geometry("500x650")
        t.attributes("-topmost", True)
        t.configure(fg_color=COLOR_BG)
        
        ctk.CTkLabel(t, text="GENERATE METADATA", font=("SF Pro Display", 20, "bold"), text_color=COLOR_ACCENT).pack(pady=(20, 10))
        
        # Inputs
        ctk.CTkLabel(t, text="TOPIC (From Main UI)", font=FONT_NORMAL, text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=20)
        entry_topic = ctk.CTkEntry(t, fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER)
        entry_topic.pack(fill="x", padx=20, pady=(0, 10))
        # Get current project topic if any rows exist, else empty
        if self.app.rows:
            current_topic = self.app.rows[0].entry_topic.get("1.0", "end-1c").strip()
        entry_topic.insert(0, current_topic)
        
        ctk.CTkLabel(t, text="DRAFT TITLE (Optional)", font=FONT_NORMAL, text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=20)
        entry_title = ctk.CTkEntry(t, fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER)
        entry_title.pack(fill="x", padx=20, pady=(0, 10))
        
        ctk.CTkLabel(t, text="DRAFT DESCRIPTION (Optional)", font=FONT_NORMAL, text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=20)
        entry_desc = ctk.CTkTextbox(t, height=80, fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER)
        entry_desc.pack(fill="x", padx=20, pady=(0, 20))
        
        # Output
        ctk.CTkLabel(t, text="GENERATED TITLE", font=FONT_NORMAL, text_color="#A1A1AA").pack(anchor="w", padx=20)
        out_title = ctk.CTkEntry(t, fg_color=COLOR_CARD_BG, border_width=0, text_color=COLOR_TEXT_MAIN)
        out_title.pack(fill="x", padx=20, pady=(0, 10))
        
        ctk.CTkLabel(t, text="GENERATED DESCRIPTION", font=FONT_NORMAL, text_color="#A1A1AA").pack(anchor="w", padx=20)
        out_desc = ctk.CTkTextbox(t, height=150, fg_color=COLOR_CARD_BG, border_width=0, text_color=COLOR_TEXT_MAIN)
        out_desc.pack(fill="x", padx=20, pady=(0, 10))

        def run_gen():
            topic = entry_topic.get()
            title = entry_title.get()
            desc = entry_desc.get("1.0", "end-1c")
            
            btn_gen.configure(state="disabled", text="GENERATING...")
            t.update()
            
            def thread_target():
                try:
                    res = self.app.llm.generate_metadata(topic, title, desc, "Russian") # Default to Russian for now or add combo
                    self.after(0, lambda: show_res(res))
                except Exception as e:
                    print(e)
                    self.after(0, lambda: btn_gen.configure(state="normal", text="ERROR"))

            threading.Thread(target=thread_target, daemon=True).start()
            
        def show_res(res):
            btn_gen.configure(state="normal", text="✨ GENERATE MAGIC")
            out_title.delete(0, "end")
            out_title.insert(0, res.get("title", ""))
            
            out_desc.delete("1.0", "end")
            out_desc.insert("1.0", res.get("description", ""))

        btn_gen = ctk.CTkButton(t, text="✨ GENERATE MAGIC", font=FONT_SUBHEADER,
                                fg_color=COLOR_ACCENT, hover_color=COLOR_ACCENT_HOVER, text_color="black",
                                height=40, command=run_gen)
        btn_gen.pack(fill="x", padx=20, pady=(0, 20), before=out_title) # Pack before outputs to match logical flow

    def _open_subtitle_studio(self):
        """Open subtitle customization window"""
        def on_apply(new_settings):
            self.subtitle_settings = new_settings
            print(f"Subtitle settings updated: {self.subtitle_settings}")
        
        SubtitleStudioWindow(self, initial_settings=self.subtitle_settings, callback=on_apply)

    def _open_thumbnail_tool(self):
        t = ctk.CTkToplevel(self)
        t.title("🎨 AI Thumbnail Studio (Runware)")
        t.geometry("600x750")
        t.attributes("-topmost", True)
        t.configure(fg_color=COLOR_BG)
        
        ctk.CTkLabel(t, text="THUMBNAIL STUDIO", font=("SF Pro Display", 20, "bold"), text_color="#E04F5F").pack(pady=(20, 10))
        
        # 1. Prompt
        f_prompt = ctk.CTkFrame(t, fg_color="transparent")
        f_prompt.pack(fill="x", padx=20)
        
        ctk.CTkLabel(f_prompt, text="STEP 1: TOPIC", font=FONT_SUBHEADER, text_color=COLOR_TEXT_SEC).pack(anchor="w")
        entry_topic = ctk.CTkEntry(f_prompt, placeholder_text="Topic...", fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER)
        entry_topic.pack(fill="x", pady=(5, 5))
        
        current_topic = ""
        if self.app.rows:
            current_topic = self.app.rows[0].entry_topic.get("1.0", "end-1c").strip()
        entry_topic.insert(0, current_topic)
        
        # STEP 1.5: Thumbnail Text Input (NEW)
        f_text = ctk.CTkFrame(t, fg_color="transparent")
        f_text.pack(fill="x", padx=20, pady=(10, 0))
        
        ctk.CTkLabel(f_text, text="ТЕКСТ НА ПРЕВЬЮ (опционально)", font=FONT_SUBHEADER, text_color=COLOR_TEXT_SEC).pack(anchor="w")
        entry_thumbnail_text = ctk.CTkEntry(f_text, placeholder_text="Например: КАК ЗАРАБОТАТЬ или HOW TO EARN", 
                                            fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER, height=35)
        entry_thumbnail_text.pack(fill="x", pady=(5, 0))
        ctk.CTkLabel(f_text, text="💡 Этот текст появится крупными буквами на изображении", 
                    font=("SF Pro Text", 10), text_color="#6B7280").pack(anchor="w", pady=(2, 0))

        # Ref Image
        self.thumb_ref_image = None
        def select_ref():
            path = filedialog.askopenfilename(filetypes=[("Images", "*.png;*.jpg;*.jpeg;*.webp")])
            if path:
                self.thumb_ref_image = path
                lbl_ref.configure(text=f"Ref: {os.path.basename(path)}")
        
        f_ref = ctk.CTkFrame(t, fg_color="transparent")
        f_ref.pack(fill="x", padx=20, pady=(10, 0))
        
        btn_ref = ctk.CTkButton(f_ref, text="📂 Upload Style Ref", width=150, height=35,
                               fg_color=COLOR_INPUT_BG, hover_color=COLOR_BORDER, text_color=COLOR_TEXT_MAIN,
                               command=select_ref)
        btn_ref.pack(side="left", padx=(0, 10))
        lbl_ref = ctk.CTkLabel(f_ref, text="No Reference", font=("SF Pro Text", 11), text_color="#6B7280")
        lbl_ref.pack(side="left", padx=(0, 20))
        
        # Text Language dropdown
        ctk.CTkLabel(f_ref, text="Язык:", font=("SF Pro Text", 11), text_color=COLOR_TEXT_SEC).pack(side="left", padx=(0, 5))
        combo_thumb_lang = ctk.CTkOptionMenu(f_ref, values=["Auto", "EN", "RU"], width=80, height=35,
                                              fg_color=COLOR_INPUT_BG, button_color=COLOR_BORDER)
        combo_thumb_lang.set("Auto")
        combo_thumb_lang.pack(side="left")

        # 2. Visual Prompt
        ctk.CTkLabel(t, text="STEP 2: AI ANALYSIS & PROMPT", font=FONT_SUBHEADER, text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=20, pady=(15,0))
        
        # Status label for two-phase process
        lbl_analysis_status = ctk.CTkLabel(t, text="", font=("SF Pro Text", 11), text_color="#8A8A8A")
        lbl_analysis_status.pack(anchor="w", padx=20, pady=(5, 0))
        
        entry_prompt_img = ctk.CTkTextbox(t, height=100, fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER, text_color=COLOR_TEXT_MAIN)
        entry_prompt_img.pack(fill="x", padx=20, pady=(5, 10))
        
        # Enable render button when user manually enters/edits prompt
        def on_prompt_change(event=None):
            prompt_text = entry_prompt_img.get("1.0", "end-1c").strip()
            if len(prompt_text) > 20:  # Minimum prompt length
                btn_render.configure(state="normal")
            else:
                btn_render.configure(state="disabled")
        
        entry_prompt_img.bind("<KeyRelease>", on_prompt_change)

        def run_analyze_and_remix():
            """Two-phase analysis: Analyze reference → Create style-preserving prompt"""
            topic = entry_topic.get().strip()
            if not topic:
                lbl_analysis_status.configure(text="❌ Введите тему!", text_color=COLOR_DANGER)
                return
            
            btn_analyze.configure(state="disabled", text="⏳ Анализирую...")
            lbl_analysis_status.configure(text="🔍 Фаза 1: Анализ референса...", text_color="#8A8A8A")
            t.update()
            
            selected_lang = combo_thumb_lang.get()
            thumbnail_text = entry_thumbnail_text.get().strip()
            
            def thread():
                try:
                    # Update status for phase 2
                    self.after(0, lambda: lbl_analysis_status.configure(text="🎨 Фаза 2: Создание промта с сохранением стиля...", text_color="#F5C842"))
                    
                    # Call two-phase method with thumbnail text
                    p = self.app.llm.generate_thumbnail_prompt_two_phase(
                        topic, 
                        image_path=self.thumb_ref_image, 
                        text_lang=selected_lang,
                        thumbnail_text=thumbnail_text
                    )
                    
                    # Clean the prompt from special characters
                    p_cleaned = self.app.llm.clean_prompt_for_generation(p)
                    
                    self.after(0, lambda: show_prompt(p_cleaned))
                except Exception as e:
                    error_msg = str(e)
                    self.after(0, lambda: show_error_analysis(error_msg))
                    
            threading.Thread(target=thread, daemon=True).start()
            
        def show_prompt(p):
            btn_analyze.configure(state="normal", text="✨ АНАЛИЗ И ПРОМТ")
            lbl_analysis_status.configure(text="✅ Готово! Можете отредактировать промт перед генерацией", text_color=COLOR_SUCCESS)
            entry_prompt_img.delete("1.0", "end")
            entry_prompt_img.insert("1.0", p)
            # Enable render button
            btn_render.configure(state="normal")
        
        def show_error_analysis(error_msg):
            btn_analyze.configure(state="normal", text="✨ АНАЛИЗ И ПРОМТ")
            lbl_analysis_status.configure(text=f"❌ Ошибка: {error_msg[:50]}...", text_color=COLOR_DANGER)

        btn_analyze = ctk.CTkButton(t, text="✨ АНАЛИЗ И ПРОМТ", fg_color=COLOR_ACCENT, hover_color=COLOR_GOLD_HOVER, 
                                     text_color="black", font=("SF Pro Display", 13, "bold"), height=40,
                                     command=run_analyze_and_remix)
        btn_analyze.pack(fill="x", padx=20, pady=(0, 10), before=lbl_analysis_status) # Pack before status label

        # 3. Generate
        lbl_res = ctk.CTkLabel(t, text="Ready to Render", font=FONT_NORMAL, text_color="#A1A1AA", wraplength=450)
        lbl_res.pack(side="bottom", pady=20)
        
        def run_render():
            prompt = entry_prompt_img.get("1.0", "end-1c").strip()
            if not prompt: return
            
            btn_render.configure(state="disabled", text="RENDERING 1K PNG...")
            t.update()
            
            def thread():
                try:
                    # Runware generate_thumbnail returns dict with image_url or error
                    res = self.app.runware_client.generate_thumbnail(prompt)
                    url = res.get("image_url")
                    if url:
                        self.after(0, lambda: show_success(url))
                    else:
                        err = res.get("error", "Unknown Error")
                        self.after(0, lambda: show_error(str(err)))
                except Exception as e:
                    self.after(0, lambda: show_error(str(e)))
            threading.Thread(target=thread, daemon=True).start()
        
        # Store last generated path for open button
        self.last_thumb_path = None
        
        def open_thumbnail():
            if self.last_thumb_path and os.path.exists(self.last_thumb_path):
                reveal_in_finder(self.last_thumb_path)
            
        def show_success(path):
            self.last_thumb_path = path
            btn_render.configure(state="normal", text="🎨 RENDER THUMBNAIL")
            
            # Show short filename
            filename = os.path.basename(path)
            if len(filename) > 25:
                filename = filename[:22] + "..."
            lbl_res.configure(text=f"✅ DONE! {filename}", text_color=COLOR_SUCCESS)
            
            # Show/update open button
            btn_open.configure(state="normal")
            btn_open.pack(side="bottom", fill="x", padx=20, pady=(0, 5))
            
            # Auto-open the image
            try:
                open_file(path)
            except: pass
            
        def show_error(msg):
             btn_render.configure(state="normal", text="🎨 RENDER THUMBNAIL")
             lbl_res.configure(text=f"❌ Error: {msg}", text_color=COLOR_DANGER)
             btn_open.pack_forget()

        # Flow Render Function (using SmartFlowBotV2)
        def run_flow_render():
            prompt = entry_prompt_img.get("1.0", "end-1c").strip()
            if not prompt:
                lbl_res.configure(text="❌ Сначала создайте промт", text_color=COLOR_DANGER)
                return
            
            # Clean prompt from special characters before generation
            prompt_cleaned = self.app.llm.clean_prompt_for_generation(prompt)
            
            # Add thumbnail text if specified
            thumbnail_text = entry_thumbnail_text.get().strip()
            if thumbnail_text and thumbnail_text not in prompt_cleaned:
                # Append text specification to prompt
                prompt_cleaned += f", bold text saying {thumbnail_text} in large letters"
            
            btn_render.configure(state="disabled", text="⏳ Генерирую...")
            lbl_res.configure(text="🎨 Генерация превью через Flow, пожалуйста подождите...", text_color="#F5C842")
            t.update()
            
            def flow_thread():
                import asyncio
                try:
                    import sys
                    bots_path = os.path.join(os.path.dirname(__file__), "..", "bots")
                    if bots_path not in sys.path:
                        sys.path.append(bots_path)
                    from smart_flow_bot_v2 import SmartFlowBotV2
                except ImportError as e:
                    self.after(0, lambda: show_error(f"SmartFlowBotV2 не найден: {e}"))
                    self.after(0, lambda: btn_render.configure(state="normal", text="🎨 ГЕНЕРАЦИЯ ПРЕВЬЮ"))
                    return
                
                async def run_bot():
                    # Fix: Handle self as App or Frame to prevent AttributeError
                    app_inst = self.winfo_toplevel()
                    save_dir = os.path.join(app_inst.output_dir, "thumbnails")
                    os.makedirs(save_dir, exist_ok=True)
                    
                    # Create bot with custom save directory
                    bot = SmartFlowBotV2(save_dir=save_dir, headless=self.config.get("headless_browsers", False))
                    try:
                        await bot.start()
                        self.after(0, lambda: lbl_res.configure(text="🎨 AI создает превью через Flow...", text_color="#F5C842"))
                        result = await bot.generate_image_pipeline(prompt_cleaned, "thumbnail")
                        return result
                    finally:
                        await bot.close()
                
                try:
                    result_path = asyncio.run(run_bot())
                    if result_path and os.path.exists(result_path):
                        self.after(0, lambda: show_success(result_path))
                    else:
                        self.after(0, lambda: show_error("Изображение не сгенерировано"))
                except Exception as e:
                    self.after(0, lambda: show_error(str(e)))
                finally:
                    self.after(0, lambda: btn_render.configure(state="normal", text="🎨 ГЕНЕРАЦИЯ ПРЕВЬЮ"))
            
            threading.Thread(target=flow_thread, daemon=True).start()

        # Open button (hidden initially, shown after success)
        btn_open = ctk.CTkButton(t, text="📂 Open Thumbnail in Explorer", height=35,
                                  fg_color=COLOR_SUCCESS, hover_color="#16A34A",
                                  font=("SF Pro Display", 13, "bold"),
                                  command=open_thumbnail, state="disabled")
        # Don't pack yet - will be shown after successful render

        btn_render = ctk.CTkButton(t, text="🎨 ГЕНЕРАЦИЯ ПРЕВЬЮ", height=50,
                                    fg_color="#E04F5F", hover_color="#C03545",
                                    font=("SF Pro Display", 16, "bold"),
                                    command=run_flow_render, state="disabled")
        btn_render.pack(side="bottom", fill="x", padx=20, pady=(0, 10))
        
        # Hint label
        ctk.CTkLabel(t, text="💡 Сначала нажмите 'АНАЛИЗ И ПРОМТ', затем 'ГЕНЕРАЦИЯ'", 
                    font=("SF Pro Text", 10), text_color="#6B7280").pack(side="bottom", pady=(0, 5))

    def _open_avatar_tool(self):
        """Open Avatar Studio popup - generates 1:1 avatars via Whisk with 2 variants"""
        t = ctk.CTkToplevel(self)
        t.title("🧑 AI Avatar Studio")
        t.geometry("600x650")
        t.attributes("-topmost", True)
        t.configure(fg_color=COLOR_BG)
        
        ctk.CTkLabel(t, text="🧑 AVATAR STUDIO", font=("SF Pro Display", 22, "bold"), text_color="#10B981").pack(pady=(20, 5))
        ctk.CTkLabel(t, text="Генерация аватарок 1:1 (2 варианта)", font=("SF Pro Text", 11), text_color="#6B7280").pack(pady=(0, 15))
        
        # Prompt input
        ctk.CTkLabel(t, text="ПРОМТ ДЛЯ АВАТАРКИ", font=FONT_SUBHEADER, text_color=COLOR_TEXT_SEC).pack(anchor="w", padx=20)
        
        entry_avatar_prompt = ctk.CTkTextbox(t, height=100, fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER, text_color=COLOR_TEXT_MAIN)
        entry_avatar_prompt.pack(fill="x", padx=20, pady=(5, 10))
        entry_avatar_prompt.insert("1.0", "")
        
        # Enable render button when prompt is entered
        def on_avatar_prompt_change(event=None):
            prompt_text = entry_avatar_prompt.get("1.0", "end-1c").strip()
            if len(prompt_text) > 5:
                btn_avatar_render.configure(state="normal")
            else:
                btn_avatar_render.configure(state="disabled")
        
        entry_avatar_prompt.bind("<KeyRelease>", on_avatar_prompt_change)
        
        # Results area
        f_results = ctk.CTkFrame(t, fg_color=COLOR_CARD_BG, corner_radius=15, border_width=1, border_color=COLOR_BORDER)
        f_results.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        
        ctk.CTkLabel(f_results, text="📸 РЕЗУЛЬТАТЫ", font=FONT_SUBHEADER, text_color=COLOR_TEXT_SEC).pack(pady=(10, 5))
        
        lbl_avatar_res = ctk.CTkLabel(f_results, text="Введите промт и нажмите ГЕНЕРАЦИЯ", font=FONT_NORMAL, text_color="#A1A1AA", wraplength=500)
        lbl_avatar_res.pack(pady=5)
        
        # Frame for 2 result cards (side by side)
        results_row = ctk.CTkFrame(f_results, fg_color="transparent")
        results_row.pack(fill="x", padx=10, pady=5)
        
        card1 = ctk.CTkFrame(results_row, fg_color=COLOR_INPUT_BG, corner_radius=10, width=250, height=130)
        card1.pack(side="left", expand=True, fill="both", padx=(0, 5))
        card1.pack_propagate(False)
        lbl_card1 = ctk.CTkLabel(card1, text="Аватарка 1", font=("SF Pro Text", 12), text_color="#6B7280")
        lbl_card1.pack(expand=True)
        btn_open1 = ctk.CTkButton(card1, text="📂 Открыть", height=28, fg_color="#10B981", hover_color="#059669",
                                  font=("SF Pro Text", 11, "bold"), state="disabled",
                                  command=lambda: None)
        btn_open1.pack(pady=(0, 8))
        
        card2 = ctk.CTkFrame(results_row, fg_color=COLOR_INPUT_BG, corner_radius=10, width=250, height=130)
        card2.pack(side="right", expand=True, fill="both", padx=(5, 0))
        card2.pack_propagate(False)
        lbl_card2 = ctk.CTkLabel(card2, text="Аватарка 2", font=("SF Pro Text", 12), text_color="#6B7280")
        lbl_card2.pack(expand=True)
        btn_open2 = ctk.CTkButton(card2, text="📂 Открыть", height=28, fg_color="#10B981", hover_color="#059669",
                                  font=("SF Pro Text", 11, "bold"), state="disabled",
                                  command=lambda: None)
        btn_open2.pack(pady=(0, 8))
        
        # Store paths
        self.avatar_paths = [None, None]
        
        def show_avatar_success(paths):
            btn_avatar_render.configure(state="normal", text="🧑 ГЕНЕРАЦИЯ АВАТАРОК")
            
            if len(paths) >= 1 and paths[0]:
                self.avatar_paths[0] = paths[0]
                fname1 = os.path.basename(paths[0])
                if len(fname1) > 25: fname1 = fname1[:22] + "..."
                lbl_card1.configure(text=f"✅ {fname1}", text_color=COLOR_SUCCESS)
                btn_open1.configure(state="normal", command=lambda: open_file(paths[0]))
            
            if len(paths) >= 2 and paths[1]:
                self.avatar_paths[1] = paths[1]
                fname2 = os.path.basename(paths[1])
                if len(fname2) > 25: fname2 = fname2[:22] + "..."
                lbl_card2.configure(text=f"✅ {fname2}", text_color=COLOR_SUCCESS)
                btn_open2.configure(state="normal", command=lambda: open_file(paths[1]))
            
            count = sum(1 for p in paths if p)
            lbl_avatar_res.configure(text=f"🎉 Готово! {count}/2 аватарок сгенерировано", text_color=COLOR_SUCCESS)
            
            if paths and paths[0]:
                try: open_file(paths[0])
                except: pass
        
        def show_avatar_error(msg):
            btn_avatar_render.configure(state="normal", text="🧑 ГЕНЕРАЦИЯ АВАТАРОК")
            lbl_avatar_res.configure(text=f"❌ Ошибка: {msg}", text_color=COLOR_DANGER)
        
        # Render function
        def run_avatar_render():
            prompt = entry_avatar_prompt.get("1.0", "end-1c").strip()
            if not prompt:
                lbl_avatar_res.configure(text="❌ Введите промт!", text_color=COLOR_DANGER)
                return
            
            btn_avatar_render.configure(state="disabled", text="⏳ Генерирую аватарки...")
            lbl_avatar_res.configure(text="🧑 Генерация аватарок (1:1)...", text_color="#F5C842")
            t.update()
            
            def avatar_thread():
                import asyncio
                
                # Dynamic import (same pattern as _run_whisk)
                import sys
                bots_path = os.path.join(os.path.dirname(__file__), "..", "bots")
                if bots_path not in sys.path:
                    sys.path.append(bots_path)
                from whisk_bot import WhiskBot
                
                async def run_bot():
                    app_inst = self.winfo_toplevel()
                    save_dir = os.path.join(app_inst.output_dir, "avatars")
                    os.makedirs(save_dir, exist_ok=True)
                    
                    bot = WhiskBot(
                        headless=self.config.get("headless_browsers", False),
                        save_dir=save_dir,
                        aspect_ratio="1:1"
                    )
                    try:
                        await bot.start()
                        self.after(0, lambda: lbl_avatar_res.configure(text="🧑 Генерирую аватарки...", text_color="#F5C842"))
                        result_paths = await bot.run_avatar_single(prompt, index=0)
                        return result_paths
                    finally:
                        await bot.stop()
                
                try:
                    paths = asyncio.run(run_bot())
                    if paths:
                        self.after(0, lambda: show_avatar_success(paths))
                    else:
                        self.after(0, lambda: show_avatar_error("Аватарки не сгенерированы"))
                except Exception as e:
                    self.after(0, lambda: show_avatar_error(str(e)))
            
            threading.Thread(target=avatar_thread, daemon=True).start()
        
        # Render button (bottom)
        btn_avatar_render = ctk.CTkButton(t, text="🧑 ГЕНЕРАЦИЯ АВАТАРОК", height=50,
                                          fg_color="#10B981", hover_color="#059669",
                                          text_color="white", font=("SF Pro Display", 16, "bold"),
                                          command=run_avatar_render, state="disabled")
        btn_avatar_render.pack(side="bottom", fill="x", padx=20, pady=(0, 10))
        
        ctk.CTkLabel(t, text="💡 Введите промт на английском для лучших результатов",
                    font=("SF Pro Text", 10), text_color="#6B7280").pack(side="bottom", pady=(0, 5))

class GoldWorkApp(ctk.CTk):
    def __init__(self):
        try:
            super().__init__()
            print("Initializing window...")
            self.title("GoldWork Studio Pro")
            self.geometry("1400x780")
            self.configure(fg_color=COLOR_BG_MAIN)
            
            self.output_dir = os.path.join(os.path.dirname(__file__), "output")
            os.makedirs(self.output_dir, exist_ok=True)
            self.keys_file = os.path.join(self.output_dir, "api_keys.json")
            self.log_buffer = []  # For crash logs
            
            # Init Clients
            try:
                config = self.load_config()
                self.config = config  # Store for later use
                
                self.llm = LLMClient(api_key=config.get("gemini"))
                print("✓ LLMClient loaded")
                
                self.openai_client = OpenAITTSClient(api_key=config.get("openai"))
                print("✓ OpenAITTSClient loaded")
                
                self.runware_client = RunwareClient(api_key=config.get("runware"))
                print("✓ RunwareClient loaded")
                
                self.youtube_client = YouTubeClient()
                print("✓ YouTubeClient loaded")
                
                self.assembler = VideoAssembler(self.output_dir)
                print("[VideoAssembler] [GPU] Encoder detected: h264_nvenc")
                print("✓ VideoAssembler loaded")
                
                self.veo_client = VeoClient(api_key=config.get("veo", ""))
                print("✓ VeoClient loaded")
                
            except Exception as e:
                print(f"Init Error: {e}")
                self.config = {}
                self.rows = [] 
            
            self.rows = []
            # ── Stop-pipeline infrastructure ──────────────────────────────────
            # Threading event so stop_pipeline() can signal run_pipeline() to exit
            # cooperatively between stages (each asyncio.run() boundary is a check).
            self._stop_requested = threading.Event()
            self._build_ui()
        except Exception as e:
            print(f"ERROR in __init__: {e}")
            traceback.print_exc()
            raise

    # ──────────────────────────────────────────────────────────────────────────
    # STOP PIPELINE — exposed to PyWebView API / called by .pyd stop_pipeline
    # ──────────────────────────────────────────────────────────────────────────
    def stop_pipeline(self):
        """Signal the running pipeline to stop after its current async task completes.
        Also kills child browser processes so they don't linger in the background.
        Returns JSON so pywebview can serialize the response."""
        self._stop_requested.set()
        self.safe_log("   🛑 Остановка запрошена — ждём завершения текущей задачи...")
        # Kill Playwright/Patchright browser processes that may be running
        try:
            import subprocess
            CREATION_FLAGS = 0x08000000  # CREATE_NO_WINDOW
            for proc_name in ["chrome.exe", "msedge.exe"]:
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/IM", proc_name, "/T"],
                        capture_output=True, creationflags=CREATION_FLAGS, timeout=5
                    )
                except Exception:
                    pass
        except Exception:
            pass
        return json.dumps({"ok": True, "message": "stop_requested"})

    def _should_stop(self) -> bool:
        """Returns True if stop has been requested via stop_pipeline()."""
        return self._stop_requested.is_set()

    @staticmethod
    def _run_async(coro):
        """Безопасный запуск async-корутины из синхронного контекста.

        asyncio.run() падает с RuntimeError "This event loop is already running"
        если вызывается внутри уже запущенного event loop (Python 3.10+).
        Этот метод всегда создаёт НОВЫЙ изолированный loop — работает из любого
        контекста: фоновый поток, sync-функция, вложенный вызов.
        """
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            try:
                # Корректно завершаем оставшиеся async generators
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()

    def load_config(self):
        default = {"openai": "", "runware": "", "gemini": "", "veo": "", "headless_browsers": False}
        if os.path.exists(self.keys_file):
            try:
                with open(self.keys_file, "r") as f:
                    return {**default, **json.load(f)}
            except: pass
        return default

    def _build_ui(self):
        try:
            print("Building UI...")
            # Configure Grid Weights for adaptive layout
            self.grid_rowconfigure(0, weight=0, minsize=90)      # Header - fixed
            self.grid_rowconfigure(1, weight=7, minsize=350)     # Scroll - 70% free space
            self.grid_rowconfigure(2, weight=3, minsize=150)     # Console - 30% free space
            self.grid_rowconfigure(3, weight=0, minsize=100)     # Footer - fixed
            self.grid_columnconfigure(0, weight=1)

            # Header
            self.header = ctk.CTkFrame(self, height=90, fg_color="transparent")
            self.header.grid(row=0, column=0, sticky="ew", padx=30, pady=(10, 0))
            
            header_title = ctk.CTkLabel(self.header, text="⚡ GOLDWORK STUDIO", font=("SF Pro Display", 26, "bold"), text_color=COLOR_ACCENT_GOLD)
            header_title.pack(side="left")
            
            subtitle = ctk.CTkLabel(self.header, text="AI Video Generation Suite", font=("SF Pro Text", 12), text_color=COLOR_TEXT_SEC)
            subtitle.pack(side="left", padx=(15, 0), pady=(5, 0))
            
            ctk.CTkButton(self.header, text="⚙ Settings", command=self.open_settings, fg_color="#1A1A1A", hover_color="#2A2A2A", text_color=COLOR_ACCENT_GOLD, font=("SF Pro Text", 12), corner_radius=10, height=30, width=90, border_width=1, border_color=COLOR_BORDER).pack(side="right")
            
            # Scroll Area (Adaptive)
            self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
            self.scroll.grid(row=1, column=0, sticky="nsew", padx=20, pady=(8, 0))
            
            # Log area (Adaptive)
            self.log_frame = ctk.CTkFrame(
                self, 
                fg_color=COLOR_CARD_BG,
                border_width=1,
                border_color="#2A2A2A"
            )
            self.log_frame.grid(row=2, column=0, sticky="nsew", padx=30, pady=(8, 0))
            
            console_header = ctk.CTkLabel(self.log_frame, text="📋 CONSOLE OUTPUT", font=("SF Pro Display", 13, "bold"), text_color=COLOR_ACCENT_GOLD, anchor="w")
            console_header.pack(fill="x", padx=15, pady=(5, 5))

            self.console = ctk.CTkTextbox(self.log_frame, height=120, fg_color="#000000", text_color=COLOR_ACCENT_GOLD, font=("Consolas", 11), corner_radius=12, border_width=1, border_color=COLOR_BORDER)
            self.console.pack(fill="both", expand=True, padx=15, pady=(0, 10))
            self.console.configure(state="disabled")
            
            # Actions
            self.ctrl = ctk.CTkFrame(self, height=110, fg_color="transparent")
            self.ctrl.grid(row=3, column=0, sticky="ew", padx=30, pady=(8, 15))
            
            ctk.CTkButton(self.ctrl, text="➕  NEW PROJECT", width=200, height=60, font=("SF Pro Display", 15, "bold"), fg_color="transparent", hover_color="#1A1A1A", text_color=COLOR_ACCENT_GOLD, border_width=2, border_color=COLOR_ACCENT_GOLD, corner_radius=14, command=self.add_row).pack(side="left")
            
            ctk.CTkButton(self.ctrl, text="🔄  REASSEMBLE", width=180, height=60, 
                          font=("SF Pro Display", 14, "bold"), fg_color="transparent", hover_color="#1A1A1A", 
                          text_color="#8BC34A", border_width=2, border_color="#8BC34A", 
                          corner_radius=14, command=self._start_reassemble).pack(side="left", padx=(15, 0))
            
            ctk.CTkButton(self.ctrl, text="🔍  INSPECTOR", width=160, height=60, 
                          font=("SF Pro Display", 14, "bold"), fg_color="transparent", hover_color="#1A1A1A", 
                          text_color="#60A5FA", border_width=2, border_color="#60A5FA", 
                          corner_radius=14, command=self._open_inspector).pack(side="left", padx=(15, 0))
            
            ctk.CTkButton(self.ctrl, text="▶️  RESUME", width=150, height=60, 
                          font=("SF Pro Display", 14, "bold"), fg_color="transparent", hover_color="#1A1A1A", 
                          text_color="#F59E0B", border_width=2, border_color="#F59E0B", 
                          corner_radius=14, command=self._start_resume).pack(side="left", padx=(15, 0))
            
            self.btn_start = ctk.CTkButton(self.ctrl, text="▶  GENERATE VIDEOS", width=400, height=60, 
                                           fg_color=COLOR_ACCENT_GOLD, hover_color=COLOR_GOLD_HOVER, text_color="#000000",
                                           font=("SF Pro Display", 20, "bold"), corner_radius=16, border_width=0,
                                           command=self.start_batch)
            self.btn_start.pack(side="right")
            
            self.add_row()
        except Exception as e:
            print(f"ERROR in _build_ui: {e}")
            traceback.print_exc()
            raise

    def add_row(self):
        row = ProjectCardFrame(self.scroll, len(self.rows), self.delete_row, self, self.clone_youtube)
        row.pack(fill="x", pady=15, padx=10)
        self.rows.append(row)

    def delete_row(self, row):
        row.destroy()
        if row in self.rows: self.rows.remove(row)
        for i, r in enumerate(self.rows):
            # Hacky access to label if we want to update #ID
            pass

    def save_config(self, openai="", runware="", model="", gemini="", veo="", gemini_cookie="", headless_browsers=False):
        try:
            data = {
                "openai": openai,
                "runware": runware,
                "gemini": gemini,
                "veo": veo,
                "runware_model": model,
                "gemini_cookie": gemini_cookie,
                "headless_browsers": headless_browsers
            }
            with open(self.keys_file, "w") as f:
                json.dump(data, f, indent=2)
            self.config = {**self.config, **data}
            
            # Перезагрузить клиенты с новыми ключами
            if openai:
                self.openai_client = OpenAITTSClient(api_key=openai)
                self.safe_log("✅ OpenAI client reloaded!")
            
            self.safe_log("✅ Settings saved successfully!")
        except Exception as e:
            self.safe_log(f"❌ Error saving settings: {e}")

    def open_settings(self):
        popup = ctk.CTkToplevel(self)
        popup.title("⚙ Settings")
        popup.geometry("500x800")
        popup.attributes("-topmost", True)
        popup.configure(fg_color=COLOR_BG)
        
        ctk.CTkLabel(popup, text="API CONFIGURATION", font=FONT_HEADER, text_color=COLOR_ACCENT).pack(pady=(20, 10))
        
        fields = {}
        def add_field(parent, label, key):
            f = ctk.CTkFrame(parent, fg_color="transparent")
            f.pack(fill="x", padx=20, pady=5)
            ctk.CTkLabel(f, text=label, font=FONT_NORMAL, text_color=COLOR_TEXT_SEC, width=120, anchor="w").pack(side="left")
            entry = ctk.CTkEntry(f, fg_color=COLOR_INPUT_BG, border_width=1, border_color=COLOR_BORDER)
            entry.pack(side="left", fill="x", expand=True)
            entry.insert(0, self.config.get(key, ""))
            fields[key] = entry
        
        add_field(popup, "OpenAI API Key:", "openai")
        add_field(popup, "Runware API Key:", "runware")
        add_field(popup, "Gemini API Key:", "gemini")
        add_field(popup, "Veo API Key:", "veo")
        add_field(popup, "Runware Model:", "runware_model")
        
        # Browser Settings Section
        ctk.CTkLabel(popup, text="BROWSER SETTINGS", font=FONT_HEADER, text_color=COLOR_ACCENT).pack(pady=(20, 10))
        
        browser_frame = ctk.CTkFrame(popup, fg_color="transparent")
        browser_frame.pack(fill="x", padx=20, pady=5)
        
        ctk.CTkLabel(browser_frame, text="Show Browsers:", font=FONT_NORMAL, text_color=COLOR_TEXT_SEC, width=120, anchor="w").pack(side="left")
        
        browser_toggle_var = ctk.BooleanVar(value=not self.config.get("headless_browsers", False))
        browser_toggle = ctk.CTkSwitch(
            browser_frame, 
            text="Включить отображение браузеров при работе ботов",
            font=FONT_NORMAL,
            text_color=COLOR_TEXT_SEC,
            variable=browser_toggle_var
        )
        browser_toggle.pack(side="left", fill="x", expand=True)
        
        # AI Services Login Section
        ctk.CTkLabel(popup, text="AI SERVICES LOGIN", font=FONT_HEADER, text_color=COLOR_ACCENT).pack(pady=(20, 10))
        
        login_frame = ctk.CTkFrame(popup, fg_color="transparent")
        login_frame.pack(fill="x", padx=20, pady=5)
        
        ctk.CTkButton(login_frame, text="🤖 ChatGPT Login", width=150, height=40,
                     fg_color="#10B981", hover_color="#059669", text_color="white",
                     font=("SF Pro Text", 12, "bold"), corner_radius=10,
                     command=lambda: threading.Thread(target=self._login_chatgpt, daemon=True).start()
                     ).pack(side="left", padx=5)
        
        ctk.CTkButton(login_frame, text="🎤 ElevenLabs Login", width=150, height=40,
                     fg_color="#8B5CF6", hover_color="#7C3AED", text_color="white",
                     font=("SF Pro Text", 12, "bold"), corner_radius=10,
                     command=lambda: threading.Thread(target=self._login_elevenlabs, daemon=True).start()
                     ).pack(side="left", padx=5)
        
        ctk.CTkButton(login_frame, text="🍌 Wnanobanana Login", width=150, height=40,
                     fg_color="#F97316", hover_color="#EA580C", text_color="white",
                     font=("SF Pro Text", 12, "bold"), corner_radius=10,
                     command=lambda: threading.Thread(target=self._login_whisk, daemon=True).start()
                     ).pack(side="left", padx=5)
        
        # Cache Management Section
        cache_frame = ctk.CTkFrame(popup, fg_color="transparent")
        cache_frame.pack(fill="x", padx=20, pady=(10, 0))
        
        ctk.CTkLabel(cache_frame, text="⚠️ Очистка кэша требует повторного входа", 
                    font=("SF Pro Text", 10), text_color=COLOR_TEXT_SEC).pack(side="left")
        
        def clear_cache():
            """Clear browser cache for all bots — preserves cookies & login"""
            import shutil
            
            self.safe_log("🧹 Очистка кэша браузеров (куки сохраняются)...")
            
            bots_dir = os.path.join(os.path.dirname(__file__), "..", "bots")
            
            # All Whisk and ElevenLabs profile dirs
            profile_patterns = [
                "user_data_whisk_bot", "user_data_whisk_bot_1", 
                "user_data_whisk_bot_2", "user_data_whisk_bot_3",
                "user_data_elevenlabs",
            ]
            
            # Cache subdirs to DELETE (inside profile root AND Default/)
            cache_subdirs = [
                "Cache", "Code Cache", "GPUCache", "GrShaderCache",
                "ShaderCache", "GraphiteDawnCache", "DawnGraphiteCache",
                "DawnWebGPUCache", "BrowserMetrics", "Crashpad",
                "blob_storage", "optimization_guide_model_store",
                "component_crx_cache", "extensions_crx_cache",
                "Safe Browsing", "segmentation_platform",
                # Inside Default/
                os.path.join("Default", "Cache"),
                os.path.join("Default", "Code Cache"),
                os.path.join("Default", "GPUCache"),
                os.path.join("Default", "DawnGraphiteCache"),
                os.path.join("Default", "DawnWebGPUCache"),
                os.path.join("Default", "blob_storage"),
                os.path.join("Default", "Session Storage"),
                os.path.join("Default", "VideoDecodeStats"),
                os.path.join("Default", "Feature Engagement Tracker"),
                os.path.join("Default", "Safe Browsing Network"),
                os.path.join("Default", "shared_proto_db"),
                os.path.join("Default", "IndexedDB"),
                os.path.join("Default", "Shared Dictionary"),
            ]
            
            # Files to delete (NOT cookies or login!)
            cache_files = [
                os.path.join("Default", "History"),
                os.path.join("Default", "History-journal"),
                os.path.join("Default", "Favicons"),
                os.path.join("Default", "Favicons-journal"),
                os.path.join("Default", "Top Sites"),
                os.path.join("Default", "Top Sites-journal"),
                os.path.join("Default", "Shortcuts"),
                os.path.join("Default", "Shortcuts-journal"),
                os.path.join("Default", "Network Action Predictor"),
                os.path.join("Default", "Network Action Predictor-journal"),
            ]
            
            cleared_count = 0
            for prof_name in profile_patterns:
                prof_dir = os.path.join(bots_dir, prof_name)
                if not os.path.exists(prof_dir):
                    continue
                    
                cleared_here = 0
                # Delete cache directories
                for subdir in cache_subdirs:
                    full = os.path.join(prof_dir, subdir)
                    if os.path.exists(full) and os.path.isdir(full):
                        try:
                            shutil.rmtree(full)
                            cleared_here += 1
                        except: pass
                
                # Delete cache files
                for cf in cache_files:
                    full = os.path.join(prof_dir, cf)
                    if os.path.exists(full):
                        try:
                            os.remove(full)
                            cleared_here += 1
                        except: pass
                
                if cleared_here > 0:
                    self.safe_log(f"   ✅ {prof_name}: очищено {cleared_here} элементов (куки сохранены)")
                    cleared_count += 1
            
            if cleared_count > 0:
                self.safe_log(f"✅ Кэш очищен! Куки и логин сохранены — повторный вход НЕ нужен.")
                messagebox.showinfo("Кэш очищен", 
                                  f"Очищен кэш {cleared_count} профилей.\n\n"
                                  "✅ Куки сохранены — повторный вход НЕ требуется!")
            else:
                self.safe_log("ℹ️ Кэш уже пуст или профили не найдены")
        
        ctk.CTkButton(cache_frame, text="🧹 Очистить кэш браузеров", width=200, height=35,
                     fg_color=COLOR_DANGER, hover_color="#B91C1C", text_color="white",
                     font=("SF Pro Text", 11, "bold"), corner_radius=8,
                     command=clear_cache).pack(side="right")
        
        # Browser Cookies Section
        ctk.CTkLabel(popup, text="BROWSER COOKIES", font=FONT_HEADER, text_color=COLOR_ACCENT).pack(pady=(20, 10))
        
        cookies_frame = ctk.CTkFrame(popup, fg_color="transparent")
        cookies_frame.pack(fill="x", padx=20, pady=5)
        
        # Get paths to cookie files
        bots_dir = os.path.join(os.path.dirname(__file__), "..", "bots")
        chatgpt_cookie_file = os.path.join(bots_dir, "chatgpt kuki.txt")
        elevenlabs_cookie_file = os.path.join(bots_dir, "куки evenlabs.txt")
        whisk_cookie_file = os.path.join(bots_dir, "coockeiwhisk.txt")
        
        ctk.CTkButton(cookies_frame, text="🍪 ChatGPT Cookies", width=150, height=40,
                     fg_color="#10B981", hover_color="#059669", text_color="white",
                     font=("SF Pro Text", 12, "bold"), corner_radius=10,
                     command=lambda: self._open_cookie_dialog("ChatGPT", chatgpt_cookie_file)
                     ).pack(side="left", padx=5)
        
        ctk.CTkButton(cookies_frame, text="🍪 ElevenLabs Cookies", width=150, height=40,
                     fg_color="#8B5CF6", hover_color="#7C3AED", text_color="white",
                     font=("SF Pro Text", 12, "bold"), corner_radius=10,
                     command=lambda: self._open_cookie_dialog("ElevenLabs", elevenlabs_cookie_file)
                     ).pack(side="left", padx=5)
        
        ctk.CTkButton(cookies_frame, text="🍪 Wnanobanana Cookies", width=150, height=40,
                     fg_color="#F97316", hover_color="#EA580C", text_color="white",
                     font=("SF Pro Text", 12, "bold"), corner_radius=10,
                     command=lambda: self._open_cookie_dialog("Wnanobanana", whisk_cookie_file)
                     ).pack(side="left", padx=5)
        
        # Info label
        ctk.CTkLabel(popup, text="💡 Вставьте cookies для автоматического входа в AI сервисы", 
                    font=("SF Pro Text", 10), text_color=COLOR_TEXT_SEC).pack(pady=(5, 0))
        
        def save():
            self.save_config(
                openai=fields["openai"].get(),
                runware=fields["runware"].get(),
                gemini=fields["gemini"].get(),
                veo=fields["veo"].get(),
                model=fields.get("runware_model", ctk.CTkEntry(popup)).get(),
                headless_browsers=not browser_toggle_var.get()  # Используем variable
            )
            popup.destroy()
        
        ctk.CTkButton(popup, text="💾 SAVE SETTINGS", command=save, 
                     fg_color=COLOR_ACCENT, hover_color=COLOR_ACCENT_HOVER, 
                     text_color="black", height=40, font=FONT_SUBHEADER).pack(fill="x", padx=20, pady=20)

    def _open_cookie_dialog(self, service_name, cookie_file):
        """Open dialog to paste and save cookies for a service"""
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"🍪 Вставить cookies {service_name}")
        dialog.geometry("600x500")
        dialog.attributes("-topmost", True)
        dialog.configure(fg_color=COLOR_BG)
        
        # Header
        ctk.CTkLabel(dialog, text=f"COOKIES {service_name.upper()}", 
                    font=("SF Pro Display", 20, "bold"), 
                    text_color=COLOR_ACCENT_GOLD).pack(pady=(20, 5))
        
        # Instructions
        ctk.CTkLabel(dialog, text="Вставьте cookies в формате Netscape (из расширения EditThisCookie или подобного)", 
                    font=("SF Pro Text", 11), 
                    text_color=COLOR_TEXT_SEC,
                    wraplength=550).pack(pady=(0, 10))
        
        # Text area for cookies
        cookie_textbox = ctk.CTkTextbox(dialog, height=300, 
                                       fg_color=COLOR_INPUT_BG, 
                                       border_width=1, 
                                       border_color=COLOR_BORDER,
                                       text_color=COLOR_TEXT_MAIN,
                                       font=("Consolas", 10))
        cookie_textbox.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        
        # Add context menu for paste
        menu = Menu(cookie_textbox, tearoff=0)
        menu.add_command(label="Paste", command=lambda: cookie_textbox.insert(tk.INSERT, cookie_textbox.clipboard_get()))
        menu.add_command(label="Clear", command=lambda: cookie_textbox.delete("1.0", tk.END))
        cookie_textbox.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        
        # Keyboard shortcuts
        def paste_text(event):
            try:
                text = cookie_textbox.clipboard_get()
                if text:
                    cookie_textbox.insert(tk.INSERT, text)
            except:
                pass
            return "break"
        
        cookie_textbox.bind("<Control-v>", paste_text)
        if sys.platform == 'darwin':
            cookie_textbox.bind("<Command-v>", paste_text)
        
        # Status label
        status_label = ctk.CTkLabel(dialog, text="", 
                                   font=("SF Pro Text", 11), 
                                   text_color=COLOR_TEXT_SEC)
        status_label.pack(pady=(0, 10))
        
        # Save button
        def save_cookies():
            cookie_text = cookie_textbox.get("1.0", "end-1c").strip()
            
            if not cookie_text:
                status_label.configure(text="❌ Поле пустое! Вставьте cookies.", text_color=COLOR_DANGER)
                return
            
            # Basic validation - check if it looks like Netscape format
            lines = cookie_text.split('\n')
            valid = False
            for line in lines:
                line = line.strip()
                if line and not line.startswith('#'):
                    # Check if line has tab-separated values (Netscape format)
                    if '\t' in line:
                        valid = True
                        break
            
            if not valid:
                status_label.configure(text="⚠️ Формат не похож на Netscape. Проверьте cookies.", text_color=COLOR_WARNING)
                # Allow saving anyway, just warn
            
            # Save to file
            try:
                # Ensure the directory exists
                cookie_dir = os.path.dirname(cookie_file)
                os.makedirs(cookie_dir, exist_ok=True)
                
                with open(cookie_file, 'w', encoding='utf-8') as f:
                    f.write(cookie_text)
                
                status_label.configure(text=f"✅ Cookies сохранены в {os.path.basename(cookie_file)}", 
                                     text_color=COLOR_SUCCESS)
                self.safe_log(f"✅ Cookies {service_name} сохранены!")
                
                # Close dialog after 1.5 seconds
                dialog.after(1500, dialog.destroy)
                
            except Exception as e:
                status_label.configure(text=f"❌ Ошибка сохранения: {str(e)[:50]}", 
                                     text_color=COLOR_DANGER)
                self.safe_log(f"❌ Ошибка сохранения cookies {service_name}: {e}")
        
        ctk.CTkButton(dialog, text="💾 Сохранить cookies", 
                     command=save_cookies,
                     fg_color=COLOR_ACCENT_GOLD, 
                     hover_color=COLOR_GOLD_HOVER,
                     text_color="#000000",
                     font=("SF Pro Display", 14, "bold"),
                     height=45).pack(fill="x", padx=20, pady=(0, 20))

    def _login_chatgpt(self):
        """Open ChatGPT in browser to verify/perform login"""
        import asyncio
        
        self.safe_log("🤖 Открытие AI Assistant...")
        
        async def login_flow():
            try:
                # Import ChatGPTBot
                import sys
                scripts_path = os.path.join(os.path.dirname(__file__), "..", "scripts")
                if scripts_path not in sys.path:
                    sys.path.append(scripts_path)
                from chatgpt_bot import ChatGPTBot
                
                bot = ChatGPTBot(headless=False)
                await bot.start()
                
                self.after(0, lambda: self.safe_log("   ✅ AI Assistant открыт! Войдите в аккаунт."))
                self.after(0, lambda: self.safe_log("   ℹ️  Закройте браузер когда закончите."))
                
                # Wait for user to close browser (check every 5 seconds)
                while True:
                    await asyncio.sleep(5)
                    # Check if browser is still alive
                    try:
                        if not bot.page or bot.page.is_closed():
                            break
                    except:
                        break
                
                await bot.stop()
                self.after(0, lambda: self.safe_log("   ✅ Сессия AI Assistant сохранена!"))
                
            except Exception as e:
                self.after(0, lambda: self.safe_log(f"   ❌ Ошибка входа AI Assistant: {e}"))
        
        try:
            asyncio.run(login_flow())
        except Exception as e:
            self.safe_log(f"❌ Не удалось запустить вход AI Assistant: {e}")

    def _login_elevenlabs(self):
        """Open ElevenLabs in browser to verify/perform login"""
        import asyncio
        
        self.safe_log("🎤 Открытие Voice AI...")
        
        async def login_flow():
            try:
                # Import ElevenLabsBot
                import sys
                scripts_path = os.path.join(os.path.dirname(__file__), "..", "scripts")
                if scripts_path not in sys.path:
                    sys.path.append(scripts_path)
                from elevenlabs_bot import ElevenLabsBot
                
                bot = ElevenLabsBot(headless=False)
                await bot.start()
                
                # Navigate to TTS page
                await bot.page.goto("https://elevenlabs.io/app/speech-synthesis/text-to-speech", wait_until="domcontentloaded")
                
                self.after(0, lambda: self.safe_log("   ✅ Voice AI открыт! Войдите в аккаунт."))
                self.after(0, lambda: self.safe_log("   ℹ️  Закройте браузер когда закончите."))
                
                # Wait for user to close browser
                while True:
                    await asyncio.sleep(5)
                    try:
                        if not bot.page or bot.page.is_closed():
                            break
                    except:
                        break
                
                await bot.stop()
                self.after(0, lambda: self.safe_log("   ✅ Сессия Voice AI сохранена!"))
                
            except Exception as e:
                self.after(0, lambda: self.safe_log(f"   ❌ Ошибка входа Voice AI: {e}"))
        
        try:
            asyncio.run(login_flow())
        except Exception as e:
            self.safe_log(f"❌ Не удалось запустить вход Voice AI: {e}")

    def _login_whisk(self):
        """Open Whisk in browser to verify/perform login"""
        import asyncio
        
        self.safe_log("🍌 Открытие NanoBanana Pro...")
        
        async def login_flow():
            try:
                # Import WhiskBot
                import sys
                scripts_path = os.path.join(os.path.dirname(__file__), "..", "scripts")
                if scripts_path not in sys.path:
                    sys.path.append(scripts_path)
                from whisk_bot import WhiskBot
                
                bot = WhiskBot(headless=False)
                await bot.start()
                
                # Navigate to Whisk
                await bot.page.goto("https://labs.google/fx/tools/whisk/project/", wait_until="domcontentloaded")
                
                self.after(0, lambda: self.safe_log("   ✅ NanoBanana Pro открыт! Войдите в аккаунт."))
                self.after(0, lambda: self.safe_log("   ℹ️  Закройте браузер когда закончите."))
                
                # Wait for user to close browser
                while True:
                    await asyncio.sleep(5)
                    try:
                        if not bot.page or bot.page.is_closed():
                            break
                    except:
                        break
                
                await bot.stop()
                self.after(0, lambda: self.safe_log("   ✅ Сессия NanoBanana Pro сохранена!"))
                
            except Exception as e:
                self.after(0, lambda: self.safe_log(f"   ❌ Ошибка входа NanoBanana Pro: {e}"))
        
        try:
            asyncio.run(login_flow())
        except Exception as e:
            self.safe_log(f"❌ Не удалось запустить вход NanoBanana Pro: {e}")

    def safe_log(self, msg):
        self.after(0, lambda: self._append_log(msg))

    def _append_log(self, msg):
        # Clean bot names from logs
        msg_clean = msg.replace("ElevenLabsBot", "Voice AI")
        msg_clean = msg_clean.replace("WhiskBot", "NanoBanana Pro")
        msg_clean = msg_clean.replace("ChatGPTBot", "AI Assistant")
        msg_clean = msg_clean.replace("ImageFXBot", "Image AI")
        msg_clean = msg_clean.replace("GeminiVideoBot", "Video AI")
        msg_clean = msg_clean.replace("SmartFlowBotV2", "Fnanobanana")
        msg_clean = msg_clean.replace("FlowBotPool", "Fnanobanana")
        
        # Remove technical bot references
        msg_clean = msg_clean.replace("_bot", "")
        msg_clean = msg_clean.replace("Bot", "AI")
        
        self.console.configure(state="normal")
        # Remove timestamp from logs
        self.console.insert("end", f"{msg_clean}\n")
        self.console.see("end")
        self.console.configure(state="disabled")

    def clone_youtube(self, card, url):
        def worker():
            self.safe_log(f"Анализ видео {url}...")
            
            # Get transcript
            transcript, result = self.youtube_client.get_transcript(url)
            if not transcript:
                self.safe_log(f"Ошибка: {result}")
                return
            
            # Use user-selected duration (do NOT override with YouTube video length)
            target_duration = card.combo_duration.get()
            self.safe_log(f"   🎯 Целевая длительность: {target_duration}")
            
            # Perform analysis with target duration
            analysis = self.llm.analyze_and_clone(transcript, 
                                                 target_language=card.combo_lang.get(),
                                                 target_duration=target_duration,
                                                 image_paths=card.clone_images)
            
            self.after(0, lambda: card.fill_from_analysis(analysis))
            self.safe_log("✅ Анализ завершен!")
        
        threading.Thread(target=worker, daemon=True).start()

    def start_batch(self):
        if not self.rows: return
        self.btn_start.configure(state="disabled", text="PROCESSING...")
        data = [r.get_data() for r in self.rows]
        threading.Thread(target=self._run_batch_process, args=(data,), daemon=True).start()

    def _run_batch_process(self, batch_data):
        import asyncio
        # Reset stop flag at the start of a new batch
        self._stop_requested.clear()
        for i, data in enumerate(batch_data):
            # Check before starting each project in the batch
            if self._should_stop():
                self.safe_log("   🛑 Batch остановлен пользователем.")
                break
            self.safe_log(f"Processing #{i+1}: {data['topic']}")
            try:
                self.run_pipeline(data, i+1)
                if self._should_stop():
                    self.safe_log("   🛑 Остановлено после завершения текущего проекта.")
                    break
                self.safe_log("Project Ready.")
            except Exception as e:
                self.safe_log(f"Error: {e}")
                import traceback
                traceback.print_exc()
        self._stop_requested.clear()  # Reset after batch finishes
        self.after(0, lambda: self.btn_start.configure(state="normal", text="START BATCH RENDERING"))

    def _start_reassemble(self):
        """Open folder picker and run reassembly in thread"""
        folder = filedialog.askdirectory(title="Выберите папку проекта для пересборки")
        if not folder:
            return
        
        # Get current settings from first card (if exists)
        data = {}
        if self.rows:
            try:
                data = self.rows[0].get_data()
            except:
                pass
        
        self.safe_log(f"🔄 Пересборка из: {os.path.basename(folder)}")
        threading.Thread(target=self.reassemble_from_folder, args=(folder, data), daemon=True).start()
    
    def reassemble_from_folder(self, folder_path, data=None):
        """
        Пересобрать Final.mp4 из существующей папки проекта.
        Сканирует файлы: img_*.png, audio_*.mp3/s*.mp3, videos/video_*.mp4
        Применяет текущие настройки UI (субтитры, музыка, Ken Burns и т.д.)
        """
        import glob
        import re
        
        if data is None:
            data = {}
        
        try:
            self.safe_log(f"   📂 Сканирование: {folder_path}")
            
            # === 1. Найти аудио файлы ===
            audio_patterns = [
                os.path.join(folder_path, "eleven_*.mp3"),
                os.path.join(folder_path, "audio_*.mp3"),
                os.path.join(folder_path, "s*.mp3"),
                os.path.join(folder_path, "audio_*.wav"),
                os.path.join(folder_path, "*.mp3"),  # fallback — все mp3
            ]
            audio_files = []
            for pattern in audio_patterns:
                found = sorted(glob.glob(pattern))
                if found:
                    audio_files = found
                    break
            
            if not audio_files:
                self.safe_log("   ❌ Аудио файлы не найдены! (audio_*.mp3 или s*.mp3)")
                return
            
            # Сортируем по номеру сцены в имени
            def extract_num(path):
                base = os.path.basename(path)
                # eleven_1_... → берём число после eleven_
                if base.startswith('eleven_'):
                    parts = base.split('_')
                    if len(parts) >= 2:
                        try:
                            return int(parts[1])
                        except ValueError:
                            pass
                # Для audio_0.mp3, s0.mp3 и т.д.
                nums = re.findall(r'(\d+)', base)
                return int(nums[0]) if nums else 0
            
            audio_files.sort(key=extract_num)
            self.safe_log(f"   🎤 Найдено аудио: {len(audio_files)} файлов")
            
            # === 2. Найти изображения ===
            img_patterns = [
                os.path.join(folder_path, "img_*.png"),
                os.path.join(folder_path, "img_*.jpg"),
                os.path.join(folder_path, "image_*.png"),
                os.path.join(folder_path, "*.png"),
            ]
            img_files = []
            for pattern in img_patterns:
                found = sorted(glob.glob(pattern))
                # Исключаем thumbnail и прочие служебные
                found = [f for f in found if not any(x in os.path.basename(f).lower() for x in ['thumb', 'preview', 'temp'])]
                if found:
                    img_files = found
                    break
            
            img_files.sort(key=extract_num)
            self.safe_log(f"   🖼️ Найдено изображений: {len(img_files)}")
            
            # === 3. Найти Grok-видео ===
            videos_dir = os.path.join(folder_path, "videos")
            grok_video_map = {}
            
            if os.path.exists(videos_dir):
                # Ищем все видео в папке videos/ (разные паттерны имён)
                all_videos = glob.glob(os.path.join(videos_dir, "*.mp4"))
                for vf in all_videos:
                    basename = os.path.basename(vf)
                    if os.path.getsize(vf) <= 1000:  # Минимум 1KB
                        continue
                    
                    # Паттерн 1: video_0.mp4, video_1.mp4, video_10.mp4
                    m = re.match(r'video_(\d+)\.mp4$', basename)
                    if m:
                        idx = int(m.group(1))
                        grok_video_map[idx] = vf
                        continue
                    
                    # Паттерн 2: grok_1_name_ts.mp4 (1-indexed!)
                    m = re.match(r'grok_(\d+)_', basename)
                    if m:
                        idx = int(m.group(1)) - 1  # Конвертируем в 0-indexed
                        if idx >= 0:
                            grok_video_map[idx] = vf
                        continue
                    
                    # Паттерн 3: flow_1_img_0_ts.mp4 (img index = 0-indexed)
                    m = re.match(r'flow_\d+_img_(\d+)_', basename)
                    if m:
                        idx = int(m.group(1))
                        grok_video_map[idx] = vf
                        continue
                
                self.safe_log(f"   \U0001f3ac Найдено видео: {len(grok_video_map)}")
                # Детальный лог маппинга
                if grok_video_map:
                    self.safe_log(f"   \U0001f5fa\ufe0f Video map: {sorted(grok_video_map.keys())}")
                    for idx in sorted(grok_video_map.keys()):
                        vpath = grok_video_map[idx]
                        sz = os.path.getsize(vpath) // 1024
                        self.safe_log(f"      [{idx}] {os.path.basename(vpath)} ({sz}KB)")
            else:
                self.safe_log(f"   \u2139\ufe0f Папка videos/ не найдена \u2014 сборка из фото")
            
            # === 4. Валидация ===
            if not audio_files:
                self.safe_log("   \u274c \u041a\u0420\u0418\u0422\u0418\u0427\u041d\u041e: \u041d\u0435\u0442 \u0430\u0443\u0434\u0438\u043e \u0434\u043b\u044f \u0441\u0431\u043e\u0440\u043a\u0438!")
                return
            
            if not img_files and not grok_video_map:
                self.safe_log("   \u274c \u041a\u0420\u0418\u0422\u0418\u0427\u041d\u041e: \u041d\u0435\u0442 \u043d\u0438 \u0438\u0437\u043e\u0431\u0440\u0430\u0436\u0435\u043d\u0438\u0439, \u043d\u0438 \u0432\u0438\u0434\u0435\u043e!")
                return
            
            # Кол-во сцен = кол-во аудио (НЕ ограничиваем изображениями если есть Grok-видео)
            n_scenes = len(audio_files)
            if img_files:
                img_files = img_files[:n_scenes]  # Обрезаем фото до кол-ва аудио
            audio_files = audio_files[:n_scenes]
            
            self.safe_log(f"   \U0001f4ca \u0412\u0441\u0435\u0433\u043e \u0441\u0446\u0435\u043d \u0434\u043b\u044f \u0441\u0431\u043e\u0440\u043a\u0438: {n_scenes}")
            
            # === 5. Настройки из UI ===
            kb = data.get('ken_burns', True)
            fd = data.get('fade_transitions', False)
            
            bg_music = None
            music_track = data.get('music_track', 'None')
            if music_track and music_track != "None":
                project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
                music_dir = os.path.join(project_root, "data", "music")
                music_path = os.path.join(music_dir, music_track)
                if os.path.exists(music_path):
                    bg_music = music_path
            
            vol = data.get('music_vol', 0.1)
            use_v2 = data.get('use_subs_v2', False)
            style_mode = "viral" if use_v2 else "default"
            subtitle_settings = data.get('subtitle_settings', None)
            
            # === 6. Генерация SRT (простая — по длительности аудио) ===
            srt_path = None
            if data.get('use_subs', True):
                try:
                    srt_path = os.path.join(folder_path, "subtitles.srt")
                    self.safe_log("   📝 SRT: используем существующий (если есть)")
                    if not os.path.exists(srt_path):
                        srt_path = None
                        self.safe_log("   ℹ️ SRT не найден — без субтитров")
                except:
                    srt_path = None
            
            out_path = os.path.join(folder_path, "Final.mp4")
            self.safe_log(f"   🎬 Пересборка → {out_path}")
            
            # === 7. Сборка ===
            # Создаём временный assembler с правильным output_dir
            assembler = VideoAssembler(folder_path)
            
            if grok_video_map:
                self.safe_log(f"   🎬 Режим: видео ({len(grok_video_map)}/{n_scenes} сцен)")
                
                video_scenes = []
                temp_photo_clips = []
                temp_dir = os.path.join(folder_path, "temp_reassemble")
                os.makedirs(temp_dir, exist_ok=True)
                
                for i, aud_path in enumerate(audio_files):
                    scene_video = grok_video_map.get(i)
                    
                    if scene_video and os.path.exists(scene_video):
                        video_scenes.append({'video': scene_video, 'audio': aud_path})
                        self.safe_log(f"      Scene {i+1}: 🎬 Video")
                    elif i < len(img_files) and os.path.exists(img_files[i]):
                        self.safe_log(f"      Scene {i+1}: 🖼️ Photo fallback")
                        photo_clip = os.path.join(temp_dir, f"photo_clip_{i}.mp4")
                        try:
                            assembler.create_scene_clip(
                                img_files[i], aud_path, photo_clip,
                                ken_burns=kb, fade=fd
                            )
                            video_scenes.append({'video': photo_clip, 'audio': aud_path})
                            temp_photo_clips.append(photo_clip)
                        except Exception as clip_err:
                            self.safe_log(f"      ⚠️ Photo clip error: {clip_err}")
                    else:
                        self.safe_log(f"      Scene {i+1}: ⚠️ Нет видео/фото!")
                
                if video_scenes:
                    try:
                        assembler.assemble_video_scenes(
                            video_scenes,
                            output_filename="Final.mp4",
                            bg_music_path=bg_music,
                            bg_music_vol=vol,
                            srt_path=srt_path,
                            dual_audio_tracks=data.get('dual_audio_tracks', False)
                        )
                        self.safe_log(f"   ✅ Пересборка завершена: {out_path}")
                    except Exception as veo_err:
                        self.safe_log(f"   ⚠️ Ошибка видео-сборки: {veo_err}")
                        self.safe_log("   🔄 Откат на фото-слайдшоу...")
                        assembler.assemble_sync_video(
                            img_files, audio_files, out_path,
                            srt_path=srt_path, ken_burns=kb, fade_transitions=fd,
                            bg_music_path=bg_music, bg_music_vol=vol,
                            subs_style=style_mode, subtitle_settings=subtitle_settings
                        )
                        self.safe_log(f"   ✅ Пересборка (фото): {out_path}")
                    finally:
                        import shutil
                        try:
                            shutil.rmtree(temp_dir)
                        except:
                            pass
                else:
                    self.safe_log("   ⚠️ Нет видео-сцен, сборка из фото...")
                    assembler.assemble_sync_video(
                        img_files, audio_files, out_path,
                        srt_path=srt_path, ken_burns=kb, fade_transitions=fd,
                        bg_music_path=bg_music, bg_music_vol=vol,
                        subs_style=style_mode, subtitle_settings=subtitle_settings
                    )
                    self.safe_log(f"   ✅ Пересборка (фото): {out_path}")
            else:
                # Стандартная сборка из фото
                self.safe_log(f"   🖼️ Режим: фото-слайдшоу ({n_scenes} сцен)")
                assembler.assemble_sync_video(
                    img_files, audio_files, out_path,
                    srt_path=srt_path, ken_burns=kb, fade_transitions=fd,
                    bg_music_path=bg_music, bg_music_vol=vol,
                    subs_style=style_mode, subtitle_settings=subtitle_settings
                )
                self.safe_log(f"   ✅ Пересборка завершена: {out_path}")
            
            # Открыть файл
            try:
                open_file(out_path)
            except:
                pass
                
        except Exception as e:
            self.safe_log(f"   ❌ Ошибка пересборки: {e}")
            import traceback
            traceback.print_exc()

    # === PROJECT INSPECTOR ===
    def _open_inspector(self):
        """Открыть Project Inspector для выбранной папки проекта."""
        folder = filedialog.askdirectory(title="Выберите папку проекта (Video_#_...)")
        if not folder:
            return
        
        # Verify it's a valid project folder
        if not os.path.exists(folder):
            messagebox.showwarning("Ошибка", "Папка не существует.")
            return
        
        has_assets = any(
            f.endswith(('.mp3', '.png', '.jpg', '.mp4')) or f == 'checkpoint.json'
            for f in os.listdir(folder)
        )
        if not has_assets:
            messagebox.showwarning("Неверная папка", "В папке нет ассетов проекта (аудио, фото, видео).")
            return
        
        try:
            ProjectInspector(
                self, folder,
                on_redo_callback=self._redo_selected,
                on_assemble_callback=self._reassemble_from_inspector,
                on_resume_callback=self._resume_pipeline
            )
        except Exception as e:
            self.safe_log(f"❌ Inspector Error: {e}")
            import traceback
            traceback.print_exc()
    
    def _start_resume(self):
        """Выбрать папку и продолжить пайплайн с последнего чекпоинта."""
        folder = filedialog.askdirectory(title="Выберите папку проекта для продолжения")
        if not folder:
            return
        
        cp = PipelineCheckpoint.load(folder)
        detected_stage = PipelineCheckpoint.detect_stage(folder)
        cp_stage = cp.get('stage') if cp else None
        
        if not cp and not detected_stage:
            messagebox.showwarning("Нет чекпоинта", "Checkpoint не найден и нет ассетов в папке.")
            return
        
        # Выбираем более раннюю (консервативную) стадию
        # чтобы не пропустить незавершённые этапы
        if cp_stage and detected_stage:
            cp_idx = PipelineCheckpoint.stage_index(cp_stage)
            det_idx = PipelineCheckpoint.stage_index(detected_stage)
            stage = cp_stage if cp_idx <= det_idx else detected_stage
            if cp_stage != detected_stage:
                self.safe_log(f"   ℹ️ Checkpoint: {cp_stage}, Detected: {detected_stage} → using {stage}")
        else:
            stage = detected_stage or cp_stage
        
        if stage == 'complete':
            messagebox.showinfo("Готово", "Проект уже завершён! Final.mp4 существует.\nИспользуйте Inspector для переделки.")
            return
        
        stage_labels = {
            'script_done': 'Скрипт готов → продолжить с Audio',
            'audio_done': 'Audio готово → продолжить с Images',
            'images_done': 'Images готовы → продолжить с Video',
            'video_done': 'Video готово → продолжить с Assembly',
        }
        
        msg = stage_labels.get(stage, f'Стадия: {stage}')
        confirm = messagebox.askyesno(
            "Продолжить проект",
            f"Папка: {os.path.basename(folder)}\n"
            f"Статус: {msg}\n\n"
            f"Продолжить генерацию?"
        )
        if confirm:
            self._resume_pipeline(folder, stage)
    
    def _resume_pipeline(self, project_dir, resume_from_stage):
        """Продолжить пайплайн с указанной стадии."""
        cp = PipelineCheckpoint.load(project_dir)
        
        if not cp:
            # Fallback: try to reconstruct scenes from assets
            self.safe_log("⚠️ checkpoint.json не найден, восстанавливаю из ассетов...")
            assets = PipelineCheckpoint.scan_assets(project_dir)
            if not assets.get('scenes'):
                self.safe_log("❌ Нет ассетов для восстановления! Невозможно продолжить.")
                return
            
            # Use current UI settings as fallback
            data = {}
            if self.rows:
                try:
                    data = self.rows[0].get_data()
                except:
                    pass
            
            data['_resume_from'] = resume_from_stage
            data['_resume_project_dir'] = project_dir
            # Convert scan_assets format to run_pipeline format
            converted_scenes = []
            for s in assets['scenes']:
                converted_scenes.append({
                    'scene_id': s.get('index', 0) + 1,
                    'narration': s.get('narration', f"Сцена {s.get('index', 0) + 1}"),
                    'visual_prompt': s.get('visual_prompt', ''),
                })
            data['_resume_scenes'] = converted_scenes
            self.safe_log(f"   ⚠️ Восстановлено {len(converted_scenes)} сцен (без оригинальных промптов)")
        else:
            # Normal: restore from checkpoint
            data = cp.get('settings', {})
            data['_resume_from'] = resume_from_stage
            data['_resume_project_dir'] = project_dir
            data['_resume_scenes'] = cp.get('scenes', [])
        
        self.safe_log(f"\n{'='*50}")
        self.safe_log(f"▶️ RESUME: {os.path.basename(project_dir)} — from {resume_from_stage}")
        self.safe_log(f"{'='*50}")
        
        self.btn_start.configure(state="disabled", text="RESUMING...")
        threading.Thread(target=self._run_resume_thread, args=(data,), daemon=True).start()
    
    def _run_resume_thread(self, data):
        """Thread для resume pipeline."""
        try:
            self.run_pipeline(data, 0)
            self.safe_log("✅ Resume complete!")
        except Exception as e:
            self.safe_log(f"❌ Resume error: {e}")
            import traceback
            traceback.print_exc()
        self.after(0, lambda: self.btn_start.configure(state="normal", text="▶  GENERATE VIDEOS"))
    
    def _redo_selected(self, project_dir, redo_images=None, redo_videos=None, redo_audio=None):
        """Переделать выбранные ассеты (удалить + перегенерировать)."""
        self.safe_log(f"\n{'='*50}")
        self.safe_log(f"🔄 REDO: {os.path.basename(project_dir)}")
        if redo_images:
            self.safe_log(f"   🖼️ Перегенерировать фото: сцены {[i+1 for i in redo_images]}")
        if redo_videos:
            self.safe_log(f"   🎬 Перегенерировать видео: сцены {[i+1 for i in redo_videos]}")
        if redo_audio:
            self.safe_log(f"   🔊 Перегенерировать аудио: сцены {[i+1 for i in redo_audio]}")
        self.safe_log(f"{'='*50}\n")
        
        # Определяем с какой стадии нужно начать
        # Если нужно переделать аудио — начинаем с audio
        # Если нужно только фото — начинаем с images
        # Если нужно только видео — начинаем с video
        if redo_audio:
            resume_from = 'script_done'  # Начать с audio
        elif redo_images:
            resume_from = 'audio_done'  # Начать с images
        elif redo_videos:
            resume_from = 'images_done'  # Начать с video
        else:
            return
        
        self._resume_pipeline(project_dir, resume_from)
    
    def _reassemble_from_inspector(self, project_dir):
        """Пересобрать Final.mp4 из Inspector."""
        data = {}
        if self.rows:
            try:
                data = self.rows[0].get_data()
            except:
                pass
        
        self.safe_log(f"🎬 Пересборка из Inspector: {os.path.basename(project_dir)}")
        threading.Thread(target=self.reassemble_from_folder, args=(project_dir, data), daemon=True).start()

    def run_pipeline(self, data, idx):
        topic = data.get('topic', 'Resume Project')
        img_style = data.get('img_style', 'Cinematic')
        
        # === RESUME LOGIC ===
        resume_from = data.get('_resume_from')
        resume_project_dir = data.get('_resume_project_dir')
        resume_scenes = data.get('_resume_scenes')
        
        if resume_from and resume_project_dir:
            self.safe_log(f"   ▶️ RESUME MODE: Skipping stages up to {resume_from}")
        
        # === SCRIPT MODE: Custom or Auto ===
        animation_prompt = None  # Will be set if using Script Mode
        scenes = []  # Initialize to avoid NameError
        
        # === SKIP Script generation when RESUMING ===
        if resume_from and resume_project_dir:
            # Restore scenes from checkpoint, skip all script logic
            if resume_scenes:
                scenes = resume_scenes
                self.safe_log(f"   ▶️ Restored {len(scenes)} scenes from checkpoint")
            project_dir = resume_project_dir
            self.safe_log(f"   ▶️ Using project dir: {os.path.basename(project_dir)}")
        
        elif data.get('script_mode'):
            script_mode_mode = data.get('script_mode_mode', 'auto')
            
            if script_mode_mode == 'custom':
                # === CUSTOM MODE: Use user's scenes directly, NO AI modification ===
                custom_scenes = data.get('custom_scenes', [])
                
                # Validate custom scenes
                if not custom_scenes:
                    self.safe_log("   ❌ Script Mode (Кастом): Нет сцен! Заполните сцены в Script Mode.")
                    return
                
                missing = []
                for i, cs in enumerate(custom_scenes):
                    if not cs.get('narration', '').strip():
                        missing.append(f"Сцена {i+1}: нет текста озвучки")
                    if not cs.get('whisk_prompt', '').strip():
                        missing.append(f"Сцена {i+1}: нет Wnanobanana промпта")
                
                if missing:
                    self.safe_log("   ❌ Script Mode (Кастом): Не все поля заполнены!")
                    for m in missing:
                        self.safe_log(f"      ⚠️ {m}")
                    return
                
                # Build scenes from custom data (strict — no modification)
                scenes = []
                has_any_grok = False
                for i, cs in enumerate(custom_scenes):
                    grok = cs.get('grok_prompt', '').strip()
                    if grok:
                        has_any_grok = True
                    scenes.append({
                        'scene_id': i + 1,
                        'narration': cs['narration'],
                        'visual_prompt': cs['whisk_prompt'],  # User's exact prompt
                        'grok_prompt': grok  # Empty = skip video for this scene
                    })
                
                animation_prompt = None  # Per-scene in custom mode
                self.safe_log(f"   📝 Custom Script Mode: {len(scenes)} сцен (строгий режим)")
                if not has_any_grok:
                    self.safe_log("   ⏭️ Промпты пустые — видео-анимация будет пропущена")
                
            elif data.get('script_text'):
                # === AUTO MODE: ChatGPT adapts user's raw text ===
                self.safe_log("   📝 Script Mode (Авто): Адаптация сценария через ChatGPT...")
                
                aspect_ratio = "9:16" if "9:16" in data.get('aspect_ratio', '') else "16:9"
                
                script_style = data.get('script_image_style', '').strip()
                if not script_style:
                    script_style = img_style if img_style else "Cinematic"
                
                adapted = self.llm.adapt_script(
                    raw_text=data['script_text'],
                    visual_style=script_style,
                    language=data['language'],
                    aspect_ratio=aspect_ratio,
                    animation_style=data.get('script_animation_style', '')
                )
                
                scenes = adapted.get('scenes', [])
                animation_prompt = adapted.get('animation_prompt', 'Subtle natural movement. NO VOICE. MUTE.')
                
                self.safe_log(f"   ✅ Адаптировано {len(scenes)} сцен")
                self.safe_log(f"   🎬 Animation prompt: {animation_prompt[:60]}...")
            else:
                self.safe_log("   ❌ Script Mode (Авто): Пустой текст сценария!")
                return
        else:
            # === NORMAL MODE: Generate or use cloned scenes ===
            scenes = data.get('cloned_scenes')
            if not scenes:
                self.safe_log("   📝 Генерация скрипта...")
                gen = self.llm.generate_script(
                    topic, 
                    data['rules'], 
                    data['style'], 
                    data['structure'], 
                    data['language'], 
                    target_duration=data['duration'],
                    visual_style=img_style if img_style else "Cinematic, Photorealistic"
                )
                scenes = gen.get('scenes', [])
        
        # === project_dir setup (normal flow only, resume already set above) ===
        if not (resume_from and resume_project_dir):
            self.safe_log(f"Generated {len(scenes)} scenes.")
            import re as _re
            _raw = data.get('topic', '').strip() or f"Video_{idx}"
            _safe = _re.sub(r'[\\/:*?"<>|]', '', _raw)   # strip Windows-forbidden chars
            _safe = _re.sub(r'\s+', '_', _safe)            # spaces → underscores
            _safe = _safe.strip('._')[:60] or f"Video_{idx}"
            _candidate = _safe
            _n = 2
            while os.path.exists(os.path.join(self.output_dir, _candidate)):
                _candidate = f"{_safe}_{_n}"
                _n += 1
            project_dir = os.path.join(self.output_dir, _candidate)
            os.makedirs(project_dir, exist_ok=True)
            self.safe_log(f"   📁 Project folder: {_candidate}")
        
        # 💾 CHECKPOINT: Script done
        try:
            PipelineCheckpoint.save(project_dir, 'script_done', scenes, data)
        except Exception as cp_err:
            self.safe_log(f"   ⚠️ Checkpoint save error: {cp_err}")

        # ── STOP CHECK after script stage ────────────────────────────────────
        if self._should_stop():
            self.safe_log("   🛑 Генерация остановлена пользователем (после сценария).")
            return

        # 2. Audio & Images
        audio_paths = []
        img_paths = []
        
        # === RESUME: Skip audio if already done ===
        skip_audio = False
        if resume_from and PipelineCheckpoint.stage_index(resume_from) >= PipelineCheckpoint.stage_index('audio_done'):
            # Load existing audio files — check ALL known naming patterns
            import glob
            existing_audio = []
            for s_idx in range(len(scenes)):
                found_path = None
                # Pattern 1: s0.mp3, audio_0.mp3 (direct naming)
                for prefix in [f's{s_idx}', f'audio_{s_idx}']:
                    p = os.path.join(project_dir, f'{prefix}.mp3')
                    if os.path.exists(p):
                        found_path = p
                        break
                # Pattern 2: eleven_{s_idx+1}_*.mp3 (ElevenLabs, 1-based index)
                if not found_path:
                    el_pattern = os.path.join(project_dir, f'eleven_{s_idx + 1}_*.mp3')
                    el_matches = glob.glob(el_pattern)
                    if el_matches:
                        found_path = el_matches[0]
                # Pattern 3: edge_{s_idx}_*.mp3 or gtts_{s_idx}_*.mp3
                if not found_path:
                    for pref in ['edge', 'gtts']:
                        alt_pattern = os.path.join(project_dir, f'{pref}_{s_idx}_*.mp3')
                        alt_matches = glob.glob(alt_pattern)
                        if alt_matches:
                            found_path = alt_matches[0]
                            break
                if found_path:
                    existing_audio.append(found_path)
            if existing_audio:
                audio_paths = existing_audio
                self.safe_log(f"   ▶️ SKIP Audio: {len(audio_paths)}/{len(scenes)} files already exist")
                skip_audio = True
        
        # === PARTIAL AUDIO REDO: check which files are missing ===
        audio_existing_map = {}  # {scene_idx: path} — already existing audio
        audio_missing_indices = []  # scene indices needing regeneration
        if not skip_audio and resume_from:
            import glob
            for s_idx in range(len(scenes)):
                found = False
                # Pattern 1: s0.mp3, audio_0.mp3
                for prefix in [f's{s_idx}', f'audio_{s_idx}']:
                    p = os.path.join(project_dir, f'{prefix}.mp3')
                    if os.path.exists(p) and os.path.getsize(p) > 0:
                        audio_existing_map[s_idx] = p
                        found = True
                        break
                # Pattern 2: eleven_{s_idx+1}_*.mp3 (ElevenLabs, 1-based)
                if not found:
                    el_pattern = os.path.join(project_dir, f'eleven_{s_idx + 1}_*.mp3')
                    el_matches = [f for f in glob.glob(el_pattern) if os.path.getsize(f) > 0]
                    if el_matches:
                        audio_existing_map[s_idx] = el_matches[0]
                        found = True
                # Pattern 3: edge_*/gtts_*
                if not found:
                    for pref in ['edge', 'gtts']:
                        alt_pattern = os.path.join(project_dir, f'{pref}_{s_idx}_*.mp3')
                        alt_matches = [f for f in glob.glob(alt_pattern) if os.path.getsize(f) > 0]
                        if alt_matches:
                            audio_existing_map[s_idx] = alt_matches[0]
                            found = True
                            break
                if not found:
                    audio_missing_indices.append(s_idx)
            
            if audio_existing_map and audio_missing_indices:
                self.safe_log(f"   🔊 Partial audio redo: {len(audio_missing_indices)} missing, {len(audio_existing_map)} existing")
            elif audio_existing_map and not audio_missing_indices:
                # ALL audio exists — skip entirely
                audio_paths = [audio_existing_map[i] for i in sorted(audio_existing_map.keys())]
                self.safe_log(f"   ▶️ All {len(audio_paths)} audio files exist, skipping audio generation")
                skip_audio = True
        
        # Async ElevenLabs logic inside thread
        if not skip_audio and data.get('voice') == "ElevenLabs" and ElevenLabsBot:
             import asyncio
             full_audio = None
             
             async def _gen_eleven():
                 bot = ElevenLabsBot(headless=self.config.get("headless_browsers", False), save_dir=project_dir)
                 await bot.start()
                 try:
                     # New logic: Pass a LIST of texts, one for each scene
                     scene_texts = [s.get("narration", "") for s in scenes]
                     self.safe_log(f"   🎤 Generating {len(scene_texts)} separate audio clips...")
                     
                     files = await bot.run_batch(scene_texts)
                     return files
                 except Exception as e:
                     self.safe_log(f"   ❌ Ошибка Voice AI: {e}")
                     return None
                 finally:
                     await bot.stop()

             audio_paths = self._run_async(_gen_eleven())
             
             # CRITICAL ERROR CHECK
             if not audio_paths:
                 self.safe_log("   ❌ CRITICAL: Audio Generation Failed (0 files)! Aborting pipeline.")
                 self.safe_log("   Check logs/network/cookies.")
                 return # EXIT PIPELINE
             
             if len(audio_paths) != len(scenes):
                 self.safe_log(f"   ⚠️ Warning: Generated {len(audio_paths)} clips for {len(scenes)} scenes.")
             
             self.safe_log(f"   ✅ Successfully generated {len(audio_paths)} audio clips.")
        
        # Edge TTS logic
        elif not skip_audio and data.get('voice') == "Edge TTS" and EdgeTTSClient:
             import asyncio
             
             async def _gen_edge():
                 client = EdgeTTSClient(voice="ru-RU-DmitryNeural")
                 scene_texts = [s.get("narration", "") for s in scenes]
                 self.safe_log(f"   🎤 Edge TTS: Generating {len(scene_texts)} audio clips...")
                 
                 try:
                     paths = await client.generate_batch(scene_texts, project_dir)
                     return paths
                 except Exception as e:
                     self.safe_log(f"   ❌ Edge TTS Error: {e}")
                     return None
             
             audio_paths = self._run_async(_gen_edge())
             
             # CRITICAL ERROR CHECK
             if not audio_paths:
                 self.safe_log("   ❌ CRITICAL: Edge TTS Failed! Aborting pipeline.")
                 return
             
             self.safe_log(f"   ✅ Successfully generated {len(audio_paths)} Edge TTS clips.")
        
        elif not skip_audio and data.get('voice') == "Edge TTS":
             self.safe_log("   ❌ ОШИБКА: Edge TTS не загружен!")
             self.safe_log("   Установите: pip install edge-tts")
             return
        
        # Google TTS logic
        elif not skip_audio and data.get('voice') == "Google TTS" and GTTSClient:
             import asyncio
             
             async def _gen_gtts():
                 # Определяем язык из настроек
                 lang = data.get('language', 'Russian')
                 client = GTTSClient(lang=lang)
                 scene_texts = [s.get("narration", "") for s in scenes]
                 self.safe_log(f"   🎤 Google TTS: Generating {len(scene_texts)} audio clips...")
                 
                 try:
                     paths = await client.generate_batch(scene_texts, project_dir)
                     return paths
                 except Exception as e:
                     self.safe_log(f"   ❌ Google TTS Error: {e}")
                     return None
             
             audio_paths = self._run_async(_gen_gtts())
             
             # CRITICAL ERROR CHECK
             if not audio_paths:
                 self.safe_log("   ❌ CRITICAL: Google TTS Failed! Aborting pipeline.")
                 return
             
             self.safe_log(f"   ✅ Successfully generated {len(audio_paths)} Google TTS clips.")
        
        elif not skip_audio and data.get('voice') == "Google TTS":
             self.safe_log("   ❌ ОШИБКА: Google TTS не загружен!")
             self.safe_log("   Установите: pip install gTTS")
             return
        
        elif not skip_audio:
             # Fallback: Voice AI не загружен!
             if data.get('voice') == "ElevenLabs":
                 self.safe_log("   ❌ ОШИБКА: Voice AI не загружен!")
                 self.safe_log("   Проверьте настройки голосового движка")
                 return  # Прервать пайплайн
             
             # Sequential for loop logic (для других голосов)
             for s_idx, scene in enumerate(scenes):
                 # Audio
                 a_path = os.path.join(project_dir, f"s{s_idx}.mp3")
                 if not os.path.exists(a_path): # Don't regen if exists
                    self.openai_client.generate_audio(scene.get('narration',''), voice=data.get('voice', ''), output_path=a_path)
                 audio_paths.append(a_path)
                 
                 # Image - Try to find existing or generate
                 # (Simple placeholder check for now)
                 i_path = os.path.join(project_dir, f"img_{s_idx}.png")
                 if os.path.exists(i_path):
                     img_paths.append(i_path)
        
        # 💾 CHECKPOINT: Audio done
        if audio_paths:
            try:
                PipelineCheckpoint.save(project_dir, 'audio_done', scenes, data, extra={'audio_count': len(audio_paths)})
            except Exception as cp_err:
                self.safe_log(f"   ⚠️ Checkpoint save error: {cp_err}")

        # ── STOP CHECK after audio stage ─────────────────────────────────────
        if self._should_stop():
            self.safe_log("   🛑 Генерация остановлена пользователем (после озвучки).")
            return

        # 🔍 INTEGRITY CHECK + AUTO-FIX: Audio
        import glob as _g_audio
        for _retry_audio in range(3):  # max 2 retries
            _audio_missing = []
            for _a_idx in range(len(scenes)):
                _a_found = False
                for _a_pref in [f's{_a_idx}', f'audio_{_a_idx}']:
                    if os.path.exists(os.path.join(project_dir, f'{_a_pref}.mp3')):
                        _a_found = True
                        break
                if not _a_found:
                    _el = _g_audio.glob(os.path.join(project_dir, f'eleven_{_a_idx + 1}_*.mp3'))
                    if _el: _a_found = True
                if not _a_found:
                    for _ap in ['edge', 'gtts']:
                        _alt = _g_audio.glob(os.path.join(project_dir, f'{_ap}_{_a_idx}_*.mp3'))
                        if _alt: _a_found = True; break
                if not _a_found:
                    _audio_missing.append(_a_idx)
            
            if not _audio_missing:
                self.safe_log(f"   ✅ INTEGRITY: All {len(scenes)} audio files verified")
                break
            
            if _retry_audio >= 2:
                self.safe_log(f"   ⚠️ INTEGRITY: {len(_audio_missing)} audio still missing after retries: {_audio_missing[:20]}")
                break
            
            self.safe_log(f"   🔄 INTEGRITY FIX: Regenerating {len(_audio_missing)} missing audio files (attempt {_retry_audio + 1})...")
            try:
                import edge_tts
                async def _fix_audio():
                    for _fix_idx in _audio_missing:
                        _narr = scenes[_fix_idx].get('narration', '')
                        if not _narr: continue
                        _fix_path = os.path.join(project_dir, f'audio_{_fix_idx}.mp3')
                        try:
                            _voice = 'ru-RU-DmitryNeural' if data.get('language','').lower() in ['russian','ru','русский'] else 'en-US-ChristopherNeural'
                            _comm = edge_tts.Communicate(_narr, _voice)
                            await _comm.save(_fix_path)
                            if os.path.exists(_fix_path) and os.path.getsize(_fix_path) > 0:
                                audio_paths.append(_fix_path)
                                self.safe_log(f"      ✅ Audio {_fix_idx} regenerated via Edge TTS")
                        except Exception as _ae:
                            self.safe_log(f"      ⚠️ Audio {_fix_idx} regen failed: {str(_ae)[:60]}")
                # Используем _run_async вместо asyncio.run() — избегаем
                # "This event loop is already running" (Python 3.10+)
                self._run_async(_fix_audio())
            except Exception as _audio_fix_err:
                self.safe_log(f"   ⚠️ Audio auto-fix failed: {str(_audio_fix_err)[:80]}")
                break
        
        
        # --- NANOBANANA PRO / WHISK BOT (Batch Gen) ---
        if data.get('use_nanobanana_v2'):
            missing_indices = []
            prompts_to_gen = []
            
            for s_idx, scene in enumerate(scenes):
                p_png = os.path.join(project_dir, f"img_{s_idx}.png")
                p_jpg = os.path.join(project_dir, f"img_{s_idx}.jpg")
                if not os.path.exists(p_png) and not os.path.exists(p_jpg):
                    missing_indices.append(s_idx)
                    vis = scene.get('visual_prompt') 
                    
                    # In Custom Script Mode — use exact user prompt, NO AI enhancement
                    is_custom_script = data.get('script_mode') and data.get('script_mode_mode') == 'custom'
                    
                    if not is_custom_script and (not vis or len(vis.split()) < 30):
                        # Enhance simple or missing prompt (Auto/Normal modes only)
                        narration = scene.get('narration', '')
                        simple = vis if vis else f"Cinematic shot, {narration.replace('.','')[:100]}"
                        vis = self.llm.enhance_visual_prompt(simple, img_style, narration)
                    elif not vis:
                        vis = f"Cinematic shot, scene {s_idx+1}"
                    
                    # In Script Mode (both Auto/Custom), style is already integrated.
                    # In Normal Mode, we append it to ensure consistency.
                    if data.get('script_mode'):
                        prompts_to_gen.append(vis)
                    else:
                        prompts_to_gen.append(f"{vis}, {img_style}")

            # Check for duplicates and log prompts
            unique_prompts = []
            seen_prompts = set()
            for p_idx, p in enumerate(prompts_to_gen):
                final_p = p
                if p in seen_prompts:
                    final_p = f"{p} --variant {p_idx}"
                    self.safe_log(f"⚠️ Duplicate prompt detected (Auto-fixed with variant {p_idx})")
                
                unique_prompts.append(final_p)
                seen_prompts.add(p)
                # Log first 50 chars to verify variety
                print(f"[{p_idx+1}] PROMPT: {final_p[:40]}...")

            prompts_to_gen = unique_prompts

            if prompts_to_gen:
                self.safe_log(f"   🍌 NanoBanana: Genering {len(prompts_to_gen)} images (Unique Check Passed)...")
                import asyncio
                try:
                    # Dynamic Import
                    import sys
                    scripts_path = os.path.join(os.path.dirname(__file__), "..", "scripts")
                    if scripts_path not in sys.path: sys.path.append(scripts_path)
                    from whisk_bot import WhiskBotPool
                    
                    async def _run_whisk():
                        # Определяем aspect ratio из настроек
                        aspect_ratio = "9:16" if "9:16" in data.get('aspect_ratio', '') else "16:9"
                        
                        # Use pool for parallel processing (3 browsers max)
                        pool = WhiskBotPool(
                            max_browsers=3,
                            headless=self.config.get("headless_browsers", False),
                            save_dir=project_dir,
                            character_image=data.get('character_image'),
                            aspect_ratio=aspect_ratio,
                            use_saved_character=data.get('save_character', False)
                        )
                        await pool.start_workers()
                        try:
                            # ===== ChatGPT-based Prompt Rewriter for Policy Violations =====
                            # Shared ChatGPT bot instance (created on first use, reused for all retries)
                            _chatgpt_bot = None
                            
                            async def rewriter(unsafe_prompt):
                                """Rewrite policy-violating prompt via ChatGPT."""
                                nonlocal _chatgpt_bot
                                try:
                                    # Lazy-init ChatGPT bot (one instance for entire batch)
                                    if _chatgpt_bot is None:
                                        import sys
                                        bots_dir = os.path.join(os.path.dirname(__file__), "..", "bots")
                                        if bots_dir not in sys.path:
                                            sys.path.insert(0, bots_dir)
                                        from chatgpt_bot import ChatGPTBot
                                        _chatgpt_bot = ChatGPTBot(headless=True)
                                        await _chatgpt_bot.start()
                                        self.safe_log("   🤖 ChatGPT bot started for prompt rewriting")
                                    
                                    rewrite_request = (
                                        "The following image generation prompt was rejected "
                                        "because it violates content policies (likely mentions "
                                        "a celebrity or public figure). Rewrite it to describe "
                                        "a similar scene with a GENERIC fictional character "
                                        "instead. Keep the same mood, setting, and action. "
                                        "Return ONLY the rewritten prompt, nothing else.\n\n"
                                        f"Original prompt: {unsafe_prompt}"
                                    )
                                    new_prompt = await _chatgpt_bot.generate_text(rewrite_request, timeout=60)
                                    if new_prompt and len(new_prompt.strip()) > 10:
                                        self.safe_log(f"   ✨ ChatGPT rewrote prompt: {new_prompt.strip()[:80]}...")
                                        return new_prompt.strip()
                                    else:
                                        self.safe_log("   ⚠️ ChatGPT returned empty/short response")
                                except Exception as e:
                                    self.safe_log(f"   ⚠️ ChatGPT rewrite failed: {e}")
                                return unsafe_prompt  # Fallback: return original
                            
                            paths = await pool.run_batch_parallel(prompts_to_gen, rewrite_callback=rewriter)
                            return paths
                        finally:
                            # Cleanup ChatGPT bot if it was started
                            if _chatgpt_bot is not None:
                                try:
                                    await _chatgpt_bot.stop()
                                    self.safe_log("   🤖 ChatGPT bot stopped")
                                except: pass
                            await pool.stop_workers()

                    gen_paths = self._run_async(_run_whisk())
                    
                    if gen_paths:
                        for i, g_path in enumerate(gen_paths):
                            if g_path and os.path.exists(g_path):
                                real_idx = missing_indices[i]
                                # Rename to img_{idx}.png if possible, or keep as is
                                # Try to enforce standard naming for assembly
                                target_png = os.path.join(project_dir, f"img_{real_idx}.png")
                                try:
                                    if os.path.abspath(g_path) != os.path.abspath(target_png):
                                        import shutil
                                        shutil.move(g_path, target_png)
                                    self.safe_log(f"      ✅ Image {real_idx+1} Ready")
                                except: pass
                except Exception as e:
                    self.safe_log(f"   ❌ NanoBanana Error: {e}")
        
        # --- GROK IMAGINE VIDEO GENERATION (если включена галочка) ---
        grok_video_map = {}  # {scene_index: video_path} — filled by Grok, used in assembly
        if data.get('generate_video') and data.get('use_nanobanana_v2'):
            self.safe_log("   🎬 Starting video generation...")
            import asyncio
            try:
                # Импортируем GrokImagineBotPool
                from grok_imagine_bot import GrokImagineBotPool
                
                # Собираем пути к сгенерированным изображениям И их промпты (описание сцен)
                import glob as _glob
                image_data_for_video = []
                for s_idx, scene in enumerate(scenes):
                    # === SKIP if video already exists (for resume/redo) ===
                    existing_video = os.path.join(project_dir, "videos", f"video_{s_idx}.mp4")
                    if os.path.exists(existing_video):
                        grok_video_map[s_idx] = existing_video
                        self.safe_log(f"      ⏭️ Video {s_idx+1} already exists, skipping")
                        continue
                    # Also check flow_*_img_{idx}_*.mp4 and grok_*_img_{idx}_*.mp4
                    _found_vid = None
                    for _vpat in [f'flow_*_img_{s_idx}_*.mp4', f'grok_*_img_{s_idx}_*.mp4', f'*_img_{s_idx}_*.mp4']:
                        _vmatches = _glob.glob(os.path.join(project_dir, "videos", _vpat))
                        if _vmatches:
                            _found_vid = _vmatches[0]
                            break
                    if _found_vid:
                        grok_video_map[s_idx] = _found_vid
                        self.safe_log(f"      ⏭️ Video {s_idx+1} already exists ({os.path.basename(_found_vid)}), skipping")
                        continue
                    
                    p_png = os.path.join(project_dir, f"img_{s_idx}.png")
                    p_jpg = os.path.join(project_dir, f"img_{s_idx}.jpg")
                    
                    current_path = None
                    if os.path.exists(p_png):
                        current_path = p_png
                    elif os.path.exists(p_jpg):
                        current_path = p_jpg
                    
                    if current_path:
                        # Используем описание сцены как промпт для анимации
                        # В Custom Script Mode: grok_prompt задан для каждой сцены
                        if isinstance(scene, dict) and scene.get('grok_prompt'):
                            scene_text = scene['grok_prompt']
                        elif isinstance(scene, dict) and scene.get('visual_prompt'):
                            scene_text = scene['visual_prompt']
                        elif isinstance(scene, str):
                            scene_text = scene.strip()
                        else:
                            scene_text = ""
                        image_data_for_video.append((current_path, scene_text))
                
                if image_data_for_video:
                    self.safe_log(f"   🎬 Generating {len(image_data_for_video)} videos with unique prompts...")
                    
                    async def _run_grok():
                        # Определяем aspect ratio из настроек
                        aspect_ratio = "9:16" if "9:16" in data.get('aspect_ratio', '') else "16:9"
                        
                        # Создаем пул GrokImagineBot
                        # В Custom mode animation_prompt=None, промпты per-scene через image_data
                        pool = GrokImagineBotPool(
                            max_browsers=3,
                            headless=self.config.get("headless_browsers", False),
                            save_dir=os.path.join(project_dir, "videos"),
                            aspect_ratio=aspect_ratio,
                            animation_prompt=animation_prompt  # None in Custom mode → per-scene prompts used
                        )
                        await pool.start_workers()
                        try:
                            video_paths = await pool.run_batch_parallel(image_data_for_video)
                            return video_paths
                        finally:
                            await pool.stop_workers()
                    
                    video_paths = self._run_async(_run_grok())
                    
                    if video_paths:
                        success_count = sum(1 for v in video_paths if v and os.path.exists(v))
                        self.safe_log(f"      ✅ Generated {success_count}/{len(video_paths)} videos")
                        
                        # Переименовываем видео и строим маппинг для сборки
                        # NOTE: Do NOT reset grok_video_map here — it already has existing videos from skip-check
                        for i, v_path in enumerate(video_paths):
                            if v_path and os.path.exists(v_path):
                                target_video = os.path.join(project_dir, "videos", f"video_{i}.mp4")
                                try:
                                    if os.path.abspath(v_path) != os.path.abspath(target_video):
                                        import shutil
                                        os.makedirs(os.path.dirname(target_video), exist_ok=True)
                                        shutil.move(v_path, target_video)
                                        self.safe_log(f"         Video {i+1} → video_{i}.mp4")
                                    grok_video_map[i] = target_video
                                except Exception as move_err:
                                    self.safe_log(f"         ⚠️ Failed to rename video {i}: {move_err}")
                                    # Если не переименовался, используем оригинальный путь
                                    if os.path.exists(v_path):
                                        grok_video_map[i] = v_path
                        
                        self.safe_log(f"      🎬 {len(grok_video_map)} videos ready for assembly")
                    else:
                        self.safe_log("      ⚠️ No videos generated")
                else:
                    self.safe_log("      ⚠️ No images found for video generation")
                    
            except Exception as e:
                self.safe_log(f"   ❌ Video Generation Error: {e}")
                import traceback
                traceback.print_exc()

        # --- FNANOBANANA VIDEO GENERATION ---
        flow_video_map = {}  # {scene_index: video_path} — filled by Flow, used in assembly
        if data.get('use_labs_flow') and data.get('use_nanobanana_v2'):
            self.safe_log("   🎬 Fnanobanana: Starting video generation...")
            import asyncio
            try:
                from flow_bot import FlowBotPool
                
                # Собираем пути к изображениям и промпты
                import glob as _glob
                image_data_for_flow = []
                for s_idx, scene in enumerate(scenes):
                    # === SKIP if video already exists (for resume/redo) ===
                    existing_video = os.path.join(project_dir, "videos", f"video_{s_idx}.mp4")
                    if os.path.exists(existing_video):
                        flow_video_map[s_idx] = existing_video
                        self.safe_log(f"      ⏭️ Flow Video {s_idx+1} already exists, skipping")
                        continue
                    # Also check flow_*_img_{idx}_*.mp4 and other patterns
                    _found_vid = None
                    for _vpat in [f'flow_*_img_{s_idx}_*.mp4', f'grok_*_img_{s_idx}_*.mp4', f'*_img_{s_idx}_*.mp4']:
                        _vmatches = _glob.glob(os.path.join(project_dir, "videos", _vpat))
                        if _vmatches:
                            _found_vid = _vmatches[0]
                            break
                    if _found_vid:
                        flow_video_map[s_idx] = _found_vid
                        self.safe_log(f"      ⏭️ Flow Video {s_idx+1} already exists ({os.path.basename(_found_vid)}), skipping")
                        continue
                    
                    p_png = os.path.join(project_dir, f"img_{s_idx}.png")
                    p_jpg = os.path.join(project_dir, f"img_{s_idx}.jpg")
                    
                    current_path = None
                    if os.path.exists(p_png):
                        current_path = p_png
                    elif os.path.exists(p_jpg):
                        current_path = p_jpg
                    
                    if current_path:
                        # Промпт для анимации
                        if isinstance(scene, dict) and scene.get('grok_prompt'):
                            scene_text = scene['grok_prompt']
                        elif isinstance(scene, dict) and scene.get('visual_prompt'):
                            scene_text = scene['visual_prompt']
                        elif isinstance(scene, str):
                            scene_text = scene.strip()
                        else:
                            scene_text = "animate this photo smoothly"
                        image_data_for_flow.append((current_path, scene_text))
                
                if image_data_for_flow:
                    self.safe_log(f"   🎬 Fnanobanana: Generating {len(image_data_for_flow)} videos (3 browsers)...")
                    
                    async def _run_flow():
                        aspect_ratio = "9:16" if "9:16" in data.get('aspect_ratio', '') else "16:9"
                        
                        pool = FlowBotPool(
                            max_browsers=3,
                            headless=self.config.get("headless_browsers", False),
                            save_dir=os.path.join(project_dir, "videos"),
                            aspect_ratio=aspect_ratio,
                            animation_prompt=animation_prompt
                        )
                        await pool.start_workers()
                        try:
                            video_paths = await pool.run_batch_parallel(image_data_for_flow)
                            return video_paths
                        finally:
                            await pool.stop_workers()
                    
                    video_paths = self._run_async(_run_flow())
                    
                    if video_paths:
                        success_count = sum(1 for v in video_paths if v and os.path.exists(v))
                        self.safe_log(f"      ✅ Fnanobanana: Generated {success_count}/{len(video_paths)} videos")
                        
                        # Строим маппинг и переименовываем
                        for i, v_path in enumerate(video_paths):
                            if v_path and os.path.exists(v_path):
                                target_video = os.path.join(project_dir, "videos", f"video_{i}.mp4")
                                try:
                                    if os.path.abspath(v_path) != os.path.abspath(target_video):
                                        import shutil
                                        os.makedirs(os.path.dirname(target_video), exist_ok=True)
                                        shutil.move(v_path, target_video)
                                        self.safe_log(f"         Fnanobanana Video {i+1} → video_{i}.mp4")
                                    flow_video_map[i] = target_video
                                except Exception as move_err:
                                    self.safe_log(f"         ⚠️ Failed to rename Fnanobanana video {i}: {move_err}")
                                    if os.path.exists(v_path):
                                        flow_video_map[i] = v_path
                        
                        self.safe_log(f"      🎬 {len(flow_video_map)} Fnanobanana videos ready for assembly")
                    else:
                        self.safe_log("      ⚠️ Fnanobanana: No videos generated")
                else:
                    self.safe_log("      ⚠️ Fnanobanana: No images found for video generation")
                    
            except Exception as e:
                self.safe_log(f"   ❌ Fnanobanana Error: {e}")
                import traceback
                traceback.print_exc()

        # --- MERGE Fnanobanana videos into grok_video_map ---
        if flow_video_map:
            for idx, path in flow_video_map.items():
                if idx not in grok_video_map:  # Flow fills gaps, Grok has priority
                    grok_video_map[idx] = path
            self.safe_log(f"   🔗 Combined video map: {len(grok_video_map)} scenes with video")
        
        # 💾 CHECKPOINT: Video done
        if grok_video_map:
            try:
                PipelineCheckpoint.save(project_dir, 'video_done', scenes, data, extra={'video_count': len(grok_video_map)})
            except Exception as cp_err:
                self.safe_log(f"   ⚠️ Checkpoint save error: {cp_err}")
        
        # 🔍 INTEGRITY CHECK: Video
        import glob as _g_vid
        _vid_missing = []
        _vid_dir = os.path.join(project_dir, 'videos')
        for _v_idx in range(len(scenes)):
            _v_found = False
            if os.path.exists(os.path.join(_vid_dir, f'video_{_v_idx}.mp4')):
                _v_found = True
            if not _v_found:
                for _vp in [f'flow_*_img_{_v_idx}_*.mp4', f'grok_*_img_{_v_idx}_*.mp4', f'*_img_{_v_idx}_*.mp4']:
                    if _g_vid.glob(os.path.join(_vid_dir, _vp)):
                        _v_found = True
                        break
            if not _v_found:
                _vid_missing.append(_v_idx)
        if _vid_missing:
            self.safe_log(f"   ⚠️ INTEGRITY: {len(_vid_missing)}/{len(scenes)} video files missing! Indices: {_vid_missing[:20]}")
            
            # Жёсткая проверка: если пропущено >10% видео — останавливаем pipeline
            video_enabled = data.get('use_labs_flow') or data.get('generate_video')
            missing_pct = len(_vid_missing) / len(scenes) * 100 if scenes else 0
            if video_enabled and missing_pct > 10:
                self.safe_log(f"   🛑 CRITICAL: {len(_vid_missing)}/{len(scenes)} videos missing ({missing_pct:.0f}%)!")
                self.safe_log(f"      Pipeline STOPPED — не все видео сгенерированы.")
                self.safe_log(f"      Нажмите RESUME чтобы продолжить генерацию недостающих видео.")
                # Сохраняем checkpoint чтобы resume подхватил
                try:
                    PipelineCheckpoint.save(project_dir, 'images_done', scenes, data, 
                                          extra={'video_count': len(grok_video_map), 'missing_videos': _vid_missing[:50]})
                except:
                    pass
                return
        else:
            self.safe_log(f"   ✅ INTEGRITY: All {len(scenes)} video files verified")

        # --- IMAGE GENERATION (Ensure images exist) ---
        # Allow partial check (if scenes exist)
        if scenes:
            self.safe_log("   🖼️ Verifying/Generating Images...")
            import requests # ensure requests is available
            
            # First pass: check existing images and collect jobs for generation
            images_to_generate = []  # List of (s_idx, scene, p_jpg)
            
            for s_idx, scene in enumerate(scenes):
                # Check for existing
                p_jpg = os.path.join(project_dir, f"img_{s_idx}.jpg")
                p_png = os.path.join(project_dir, f"img_{s_idx}.png")
                
                final_i_path = None
                if os.path.exists(p_jpg): final_i_path = p_jpg
                elif os.path.exists(p_png): final_i_path = p_png
                
                if final_i_path:
                    img_paths.append((s_idx, final_i_path))
                else:
                    # Need to generate
                    if self.config.get("runware"):
                        images_to_generate.append((s_idx, scene, p_jpg))
                    else:
                        self.safe_log(f"   ⚠️ Пропускаем изображение {s_idx+1}: API ключ не найден (используйте NanoBanana Pro)")
            
            # Parallel generation of missing images
            if images_to_generate:
                self.safe_log(f"   ⚡ Generating {len(images_to_generate)} images in parallel...")
                
                def generate_single_image(s_idx, scene, output_path):
                    """Generate a single image and return (index, path) or (index, None) on error"""
                    try:
                        # Use Visual Prompt or Narration
                        prompt = scene.get('visual_prompt')
                        if not prompt or len(prompt.split()) < 30:
                            # Enhance simple or missing prompt
                            narration = scene.get('narration', '')
                            simple = prompt if prompt else f"Cinematic shot, {narration.replace('.','')[:150]}"
                            prompt = self.llm.enhance_visual_prompt(simple, data.get('img_style', 'Cinematic'), narration)
                        
                        # Use Runware Client
                        res = self.runware_client.generate_image(prompt, aspect_ratio="16:9")
                        
                        if res and "image_url" in res:
                            url = res["image_url"]
                            # Download
                            with open(output_path, 'wb') as f:
                                f.write(requests.get(url).content)
                            self.safe_log(f"   ✅ Image {s_idx+1} ready")
                            return (s_idx, output_path)
                        else:
                            err = res.get("error") if res else "Unknown Error"
                            self.safe_log(f"   ❌ Image {s_idx+1} Error: {err}")
                            return (s_idx, None)
                    except Exception as e:
                        self.safe_log(f"   ❌ Image {s_idx+1} Exception: {e}")
                        return (s_idx, None)
                
                # Use ThreadPoolExecutor for parallel generation (max 4 workers)
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
                    future_to_idx = {
                        executor.submit(generate_single_image, s_idx, scene, p_jpg): s_idx 
                        for s_idx, scene, p_jpg in images_to_generate
                    }
                    
                    for future in concurrent.futures.as_completed(future_to_idx):
                        s_idx, result_path = future.result()
                        if result_path:
                            img_paths.append((s_idx, result_path))
            
            # Sort img_paths by index to maintain scene order
            img_paths.sort(key=lambda x: x[0])
            img_paths = [path for idx, path in img_paths]  # Extract just paths
        
        # 💾 CHECKPOINT: Images done
        if img_paths:
            try:
                PipelineCheckpoint.save(project_dir, 'images_done', scenes, data, extra={'image_count': len(img_paths)})
            except Exception as cp_err:
                self.safe_log(f"   ⚠️ Checkpoint save error: {cp_err}")

        # ── STOP CHECK after images stage ────────────────────────────────────
        if self._should_stop():
            self.safe_log("   🛑 Генерация остановлена пользователем (после картинок). Видео не собирается.")
            return

        # 🔍 INTEGRITY CHECK: Images
        _img_missing = []
        for _i_idx in range(len(scenes)):
            _p_png = os.path.join(project_dir, f'img_{_i_idx}.png')
            _p_jpg = os.path.join(project_dir, f'img_{_i_idx}.jpg')
            if not os.path.exists(_p_png) and not os.path.exists(_p_jpg):
                _img_missing.append(_i_idx)
        if _img_missing:
            self.safe_log(f"   🔄 INTEGRITY FIX: {len(_img_missing)} images missing, re-running Whisk for: {_img_missing[:20]}")
            # Re-trigger Whisk for missing images only
            if data.get('use_nanobanana_v2'):
                try:
                    _retry_prompts = []
                    _retry_indices = []
                    for _ri in _img_missing:
                        _scene = scenes[_ri]
                        _vis = _scene.get('visual_prompt', _scene.get('narration', ''))
                        if _vis:
                            _retry_prompts.append(_vis)
                            _retry_indices.append(_ri)
                    
                    if _retry_prompts:
                        import sys
                        bots_dir = os.path.join(os.path.dirname(__file__), "..", "bots")
                        if bots_dir not in sys.path:
                            sys.path.insert(0, bots_dir)
                        from whisk_bot import WhiskBotPool
                        
                        aspect_ratio = data.get('aspect_ratio', '16:9')
                        async def _retry_whisk():
                            pool = WhiskBotPool(
                                pool_size=min(3, len(_retry_prompts)),
                                headless=self.config.get("headless_browsers", False),
                                save_dir=project_dir,
                                character_image=data.get('character_image'),
                                aspect_ratio=aspect_ratio,
                                use_saved_character=data.get('save_character', False)
                            )
                            await pool.start_workers()
                            try:
                                return await pool.run_batch_parallel(_retry_prompts)
                            finally:
                                await pool.stop_workers()
                        
                        _retry_paths = self._run_async(_retry_whisk())
                        if _retry_paths:
                            for _rj, _rpath in enumerate(_retry_paths):
                                if _rpath and os.path.exists(_rpath):
                                    _real_ri = _retry_indices[_rj]
                                    _target = os.path.join(project_dir, f'img_{_real_ri}.png')
                                    try:
                                        if os.path.abspath(_rpath) != os.path.abspath(_target):
                                            import shutil
                                            shutil.move(_rpath, _target)
                                        img_paths.append(_target)
                                        self.safe_log(f"      ✅ Image {_real_ri} re-generated!")
                                    except: pass
                except Exception as _img_fix_err:
                    self.safe_log(f"   ⚠️ Image auto-fix failed: {str(_img_fix_err)[:80]}")
            
            # Re-verify after fix
            _img_still_missing = []
            for _i2 in range(len(scenes)):
                if not os.path.exists(os.path.join(project_dir, f'img_{_i2}.png')) and not os.path.exists(os.path.join(project_dir, f'img_{_i2}.jpg')):
                    _img_still_missing.append(_i2)
            if _img_still_missing:
                self.safe_log(f"   ⚠️ INTEGRITY: {len(_img_still_missing)} images still missing after retry: {_img_still_missing[:20]}")
            else:
                self.safe_log(f"   ✅ INTEGRITY: All {len(scenes)} image files verified after retry")
        else:
            self.safe_log(f"   ✅ INTEGRITY: All {len(scenes)} image files verified")

        # CRITICAL VALIDATION: Ensure images exist before assembly
        if not img_paths:
            self.safe_log("   🛑 CRITICAL: No images generated or found!")
            self.safe_log("      Pipeline stopped to prevent assembly crash.")
            return

        # 3. Assemble (Sync)
        out_path = f"{project_dir}/Final.mp4"
        if img_paths and audio_paths:
            self.safe_log("   🎬 Assembling Synced Video...")
            
            # GENERATE SUBS (Perfect Sync)
            settings_data = data # passed from run_batch->run_pipeline
            # We need to access UI checkbox state, but run_pipeline runs in thread.
            # However `data` in run_pipeline comes from `r.get_data()`.
            # Let's check `data['subtitles']` if available, or assume True for now if not explicit?
            # Looking at source, `get_data` captures UI state.
            
            srt_path = None
            if data.get('use_subs', True): # Default to true or check key
                 try:
                     self.safe_log("   📝 Generating Perfect SRT...")
                     srt_path = os.path.join(project_dir, "subtitles.srt")
                     
                     with open(srt_path, "w", encoding="utf-8") as f:
                         current_time = 0.0
                         global_sub_idx = 0
                         for i, (aud_path, scene) in enumerate(zip(audio_paths, scenes)):
                             duration = self.assembler.get_audio_duration(aud_path)
                             start_sec = current_time
                             end_sec = current_time + duration
                             
                             # Format HH:MM:SS,mmm
                             def fmt(s):
                                 hours = int(s // 3600)
                                 minutes = int((s % 3600) // 60)
                                 seconds = int(s % 60)
                                 millis = int((s - int(s)) * 1000)
                                 return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"
                             
                             use_v2_exact = data.get('use_subs_v2', False)
                             
                             if use_v2_exact and self.config.get("openai"):
                                 # --- WHISPER PERFECT SYNC ---
                                 try:
                                     self.safe_log(f"   🎤 Transcribing Sync: {os.path.basename(audio_paths[i])}...")
                                     w_res = self.openai_client.transcribe_audio(audio_paths[i])
                                     words = w_res.get('words', [])
                                     
                                     word_idx = 0
                                     for w in words:
                                         w_start = w['start'] + current_time
                                         w_end = w['end'] + current_time
                                         w_text = w['word'].upper().strip()
                                         
                                         f.write(f"{i+1+word_idx+global_sub_idx}\n")
                                         f.write(f"{fmt(w_start)} --> {fmt(w_end)}\n")
                                         f.write(f"{w_text}\n\n")
                                         word_idx += 1
                                     
                                     global_sub_idx += len(words)
                                     
                                 except Exception as e:
                                     self.safe_log(f"   ⚠️ Whisper Failed, falling back: {e}")
                                     # Fallback to simple
                                     ra_text = scene.get('narration', '').replace('\n', ' ').strip()
                                     text = ra_text.upper()
                                     f.write(f"{i+1+global_sub_idx}\n")
                                     f.write(f"{fmt(start_sec)} --> {fmt(end_sec)}\n")
                                     f.write(f"{text}\n\n")
                                     global_sub_idx += 1
                                     
                             elif use_v2_exact:
                                 # --- ESTIMATED LINEAR SYNC (No API Key) ---
                                 ra_text = scene.get('narration', '').replace('\n', ' ').strip()
                                 words = ra_text.split()
                                 count = len(words)
                                 if count > 0:
                                      dur_per_word = duration / count
                                      for w_i, w_word in enumerate(words):
                                          w_start = start_sec + (w_i * dur_per_word)
                                          w_end = w_start + dur_per_word
                                          w_text = w_word.upper()
                                          
                                          f.write(f"{i+1+w_i+global_sub_idx}\n")
                                          f.write(f"{fmt(w_start)} --> {fmt(w_end)}\n")
                                          f.write(f"{w_text}\n\n")
                                      global_sub_idx += count
                                 else:
                                      pass # empty
                                      
                             else:
                                 # --- STANDARD WHOLE SENTENCE ---
                                 ra_text = scene.get('narration', '').replace('\n', ' ').strip()
                                 text = ra_text.upper()
                                 
                                 f.write(f"{i+1+global_sub_idx}\n")
                                 f.write(f"{fmt(start_sec)} --> {fmt(end_sec)}\n")
                                 f.write(f"{text}\n\n")
                                 global_sub_idx += 1
                             
                             current_time += duration
                 except Exception as e:
                     self.safe_log(f"   ⚠️ SRT Gen Error: {e}")
            
            # Pass srt_path OR FLAGS
            
            # Extract flags from data (UI checkboxes)
            kb = data.get('ken_burns', True)
            fd = data.get('fade_transitions', False)
            
            # Music
            bg_music = None
            music_track = data.get('music_track', 'None')
            if music_track and music_track != "None":
                 project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
                 music_dir = os.path.join(project_root, "data", "music")
                 music_path = os.path.join(music_dir, music_track)
                 if os.path.exists(music_path):
                     bg_music = music_path

            vol = data.get('music_vol', 0.1)
            use_v2 = data.get('use_subs_v2', False)
            style_mode = "viral" if use_v2 else "default"
            subtitle_settings = data.get('subtitle_settings', None)
            
            # === GROK VIDEO ASSEMBLY ===
            # Если есть Grok-видео — используем assemble_video_scenes (видео + аудио)
            # Если нет — стандартный assemble_sync_video (фото слайдшоу)
            if grok_video_map:
                self.safe_log(f"   🎬 Using videos for assembly ({len(grok_video_map)}/{len(audio_paths)} scenes)")
                
                # Для сцен без видео — создаём clip из фото
                video_scenes = []
                temp_photo_clips = []
                temp_dir = os.path.join(project_dir, "temp_grok_clips")
                os.makedirs(temp_dir, exist_ok=True)
                
                for i, aud_path in enumerate(audio_paths):
                    scene_video = grok_video_map.get(i)
                    
                    if scene_video and os.path.exists(scene_video):
                        # Есть Grok-видео для этой сцены
                        video_scenes.append({'video': scene_video, 'audio': aud_path})
                        self.safe_log(f"      Scene {i+1}: 🎬 Video")
                    elif i < len(img_paths) and os.path.exists(img_paths[i]):
                        # Нет видео — создаём clip из фотки
                        self.safe_log(f"      Scene {i+1}: 🖼️ Photo fallback")
                        photo_clip = os.path.join(temp_dir, f"photo_clip_{i}.mp4")
                        try:
                            self.assembler.create_scene_clip(
                                img_paths[i], aud_path, photo_clip,
                                ken_burns=kb, fade=fd
                            )
                            video_scenes.append({'video': photo_clip, 'audio': aud_path})
                            temp_photo_clips.append(photo_clip)
                        except Exception as clip_err:
                            self.safe_log(f"      ⚠️ Failed to create photo clip {i}: {clip_err}")
                    else:
                        self.safe_log(f"      Scene {i+1}: ⚠️ No video or image!")
                
                if video_scenes:
                    try:
                        # Обновляем output_dir на project_dir чтобы Final.mp4 попал в правильную папку
                        self.assembler.output_dir = project_dir
                        self.assembler.assemble_video_scenes(
                            video_scenes,
                            output_filename="Final.mp4",
                            bg_music_path=bg_music,
                            bg_music_vol=vol,
                            srt_path=srt_path,
                            dual_audio_tracks=data.get('dual_audio_tracks', False)
                        )
                        self.safe_log(f"Done: {out_path}")
                    except Exception as veo_err:
                        self.safe_log(f"   ⚠️ Video assembly failed: {veo_err}, falling back to photo slideshow")
                        self.assembler.assemble_sync_video(
                            img_paths, audio_paths, out_path,
                            srt_path=srt_path, ken_burns=kb, fade_transitions=fd,
                            bg_music_path=bg_music, bg_music_vol=vol,
                            subs_style=style_mode, subtitle_settings=subtitle_settings
                        )
                        self.safe_log(f"Done (fallback): {out_path}")
                    finally:
                        # Cleanup temp photo clips
                        import shutil
                        try:
                            shutil.rmtree(temp_dir)
                        except:
                            pass
                else:
                    self.safe_log("   ⚠️ No video scenes available, falling back to photo slideshow")
                    self.assembler.assemble_sync_video(
                        img_paths, audio_paths, out_path,
                        srt_path=srt_path, ken_burns=kb, fade_transitions=fd,
                        bg_music_path=bg_music, bg_music_vol=vol,
                        subs_style=style_mode, subtitle_settings=subtitle_settings
                    )
                    self.safe_log(f"Done: {out_path}")
            else:
                # Стандартная сборка из фото (без Grok)
                self.assembler.assemble_sync_video(
                    img_paths, audio_paths, out_path,
                    srt_path=srt_path, ken_burns=kb, fade_transitions=fd,
                    bg_music_path=bg_music, bg_music_vol=vol,
                    subs_style=style_mode, subtitle_settings=subtitle_settings
                )
                self.safe_log(f"Done: {out_path}")
            # Try open
            try: open_file(out_path)
            except: pass
        else:
            self.safe_log("   ⚠️ Missing content for assembly")
            # Fallback old method if only one audio/img
            if audio_paths:
                 self.assembler.create_video(img_paths, audio_paths[0], out_path)

if __name__ == "__main__":
    try:
        print("Starting GoldWork Studio (New UI)...")
        print("Python", sys.version)
        print("-" * 50)
        app = GoldWorkApp()
        app.mainloop()
    except Exception as e:
        print("\n" + "="*50)
        print("ERROR: Application crashed!")
        print("="*50)
        print(traceback.format_exc())
        log_crash(e)
        input("Press Enter to exit...")  # Ждать нажатия чтобы увидеть ошибку
        sys.exit(1)
