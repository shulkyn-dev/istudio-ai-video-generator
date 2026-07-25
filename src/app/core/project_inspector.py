"""
Project Inspector — визуальный инспектор ассетов проекта.
Позволяет просматривать, удалять и переделывать отдельные элементы.
"""
import os
import customtkinter as ctk
from tkinter import messagebox
from PIL import Image, ImageTk

try:
    from checkpoint import PipelineCheckpoint
except ImportError:
    from app.core.checkpoint import PipelineCheckpoint


# --- THEME (совпадает с main.py) ---
COLOR_BG = "#0A0A0A"
COLOR_CARD_BG = "#121212"
COLOR_INPUT_BG = "#1A1A1A"
COLOR_ACCENT_GOLD = "#D4AF37"
COLOR_GOLD_HOVER = "#F5C842"
COLOR_TEXT_MAIN = "#FFFFFF"
COLOR_TEXT_SEC = "#8A8A8A"
COLOR_BORDER = "#2A2A2A"
COLOR_DANGER = "#DC2626"
COLOR_SUCCESS = "#10B981"
COLOR_WARNING = "#F59E0B"


def _format_size(size_bytes):
    """Форматирование размера файла."""
    if size_bytes == 0:
        return "0 B"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.1f} MB"


class ProjectInspector(ctk.CTkToplevel):
    """
    Окно инспектора проекта.
    Показывает все ассеты (аудио, фото, видео) для каждой сцены.
    Позволяет удалять и отмечать для перегенерации.
    """
    
    def __init__(self, parent, project_dir, on_redo_callback=None, on_assemble_callback=None, on_resume_callback=None):
        """
        Args:
            parent: Родительское окно
            project_dir: Путь к папке проекта
            on_redo_callback: callback(project_dir, redo_images=[], redo_videos=[], redo_audio=[])
            on_assemble_callback: callback(project_dir)
            on_resume_callback: callback(project_dir, resume_from_stage)
        """
        super().__init__(parent)
        
        self.project_dir = project_dir
        self.on_redo_callback = on_redo_callback
        self.on_assemble_callback = on_assemble_callback
        self.on_resume_callback = on_resume_callback
        
        # Чекбоксы: {scene_idx: {'image': BooleanVar, 'video': BooleanVar, 'audio': BooleanVar}}
        self.redo_vars = {}
        self.scene_frames = []
        self.thumbnails = []  # Keep references to prevent GC
        
        self.title(f"🔍 Project Inspector — {os.path.basename(project_dir)}")
        self.geometry("950x700")
        self.configure(fg_color=COLOR_BG)
        
        # Center on parent
        self.transient(parent)
        self.grab_set()
        
        self._build_ui()
        self._scan_and_display()
    
    def _build_ui(self):
        """Построить интерфейс."""
        # === HEADER ===
        header = ctk.CTkFrame(self, fg_color=COLOR_CARD_BG, corner_radius=0, height=60)
        header.pack(fill="x", padx=0, pady=0)
        header.pack_propagate(False)
        
        ctk.CTkLabel(
            header, text="🔍 Project Inspector",
            font=("SF Pro Display", 20, "bold"),
            text_color=COLOR_ACCENT_GOLD
        ).pack(side="left", padx=20, pady=10)
        
        # Stage badge
        stage = PipelineCheckpoint.detect_stage(self.project_dir)
        stage_text = {
            'script_done': '📝 Script',
            'audio_done': '🔊 Audio',
            'images_done': '🖼️ Images', 
            'video_done': '🎬 Video',
            'complete': '✅ Complete',
        }.get(stage, '❓ Unknown')
        
        ctk.CTkLabel(
            header, text=f"Стадия: {stage_text}",
            font=("SF Pro Text", 13),
            text_color=COLOR_TEXT_SEC
        ).pack(side="right", padx=20)
        
        # === SCROLL AREA ===
        self.scroll_frame = ctk.CTkScrollableFrame(
            self, fg_color=COLOR_BG,
            scrollbar_button_color=COLOR_BORDER,
            scrollbar_button_hover_color=COLOR_ACCENT_GOLD
        )
        self.scroll_frame.pack(fill="both", expand=True, padx=10, pady=(5, 0))
        
        # === FOOTER (кнопки) ===
        footer = ctk.CTkFrame(self, fg_color=COLOR_CARD_BG, corner_radius=0, height=70)
        footer.pack(fill="x", padx=0, pady=0, side="bottom")
        footer.pack_propagate(False)
        
        # Selection info
        self.selection_label = ctk.CTkLabel(
            footer, text="Выбрано: 0 элементов",
            font=("SF Pro Text", 12),
            text_color=COLOR_TEXT_SEC
        )
        self.selection_label.pack(side="left", padx=20)
        
        # Buttons
        btn_frame = ctk.CTkFrame(footer, fg_color="transparent")
        btn_frame.pack(side="right", padx=15, pady=10)
        
        # Кнопка "Продолжить пайплайн"
        ctk.CTkButton(
            btn_frame, text="▶️ Продолжить",
            font=("SF Pro Text", 13, "bold"),
            fg_color="#1E40AF", hover_color="#2563EB",
            width=150, height=38,
            command=self._on_resume
        ).pack(side="left", padx=5)
        
        # Кнопка "Переделать"
        ctk.CTkButton(
            btn_frame, text="🔄 Переделать выбранное",
            font=("SF Pro Text", 13, "bold"),
            fg_color=COLOR_WARNING, hover_color="#D97706",
            text_color="#000000",
            width=200, height=38,
            command=self._on_redo
        ).pack(side="left", padx=5)
        
        # Кнопка "Собрать видео"
        ctk.CTkButton(
            btn_frame, text="🎬 Собрать Final.mp4",
            font=("SF Pro Text", 13, "bold"),
            fg_color=COLOR_ACCENT_GOLD, hover_color=COLOR_GOLD_HOVER,
            text_color="#000000",
            width=180, height=38,
            command=self._on_assemble
        ).pack(side="left", padx=5)
    
    def _scan_and_display(self):
        """Сканировать и отобразить ассеты."""
        assets = PipelineCheckpoint.scan_assets(self.project_dir)
        scenes = assets.get('scenes', [])
        
        if not scenes:
            ctk.CTkLabel(
                self.scroll_frame,
                text="📭 Нет ассетов. Проект пустой или checkpoint.json отсутствует.",
                font=("SF Pro Text", 14),
                text_color=COLOR_TEXT_SEC
            ).pack(pady=40)
            return
        
        # Summary bar
        total_audio = sum(1 for s in scenes if s['audio'])
        total_images = sum(1 for s in scenes if s['image'])
        total_videos = sum(1 for s in scenes if s['video'])
        total = len(scenes)
        
        summary = ctk.CTkFrame(self.scroll_frame, fg_color=COLOR_CARD_BG, corner_radius=8, height=45)
        summary.pack(fill="x", padx=5, pady=(5, 10))
        summary.pack_propagate(False)
        
        ctk.CTkLabel(
            summary,
            text=f"📊  {total} сцен  |  🔊 {total_audio}/{total} аудио  |  🖼️ {total_images}/{total} фото  |  🎬 {total_videos}/{total} видео",
            font=("SF Pro Text", 13, "bold"),
            text_color=COLOR_TEXT_MAIN
        ).pack(padx=15, pady=10)
        
        # Scene cards
        for scene in scenes:
            self._create_scene_card(scene)
    
    def _create_scene_card(self, scene):
        """Создать карточку сцены."""
        idx = scene['index']
        
        card = ctk.CTkFrame(
            self.scroll_frame,
            fg_color=COLOR_CARD_BG,
            corner_radius=10,
            border_width=1,
            border_color=COLOR_BORDER
        )
        card.pack(fill="x", padx=5, pady=4)
        
        # Main row
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=8)
        
        # === LEFT: Thumbnail ===
        thumb_frame = ctk.CTkFrame(row, fg_color=COLOR_INPUT_BG, width=80, height=60, corner_radius=6)
        thumb_frame.pack(side="left", padx=(0, 10))
        thumb_frame.pack_propagate(False)
        
        if scene['image']:
            try:
                img = Image.open(scene['image'])
                img.thumbnail((76, 56))
                photo = ctk.CTkImage(light_image=img, size=(76, 56))
                lbl = ctk.CTkLabel(thumb_frame, image=photo, text="")
                lbl.pack(expand=True)
                self.thumbnails.append(photo)  # Prevent GC
            except Exception:
                ctk.CTkLabel(
                    thumb_frame, text="🖼️",
                    font=("SF Pro Text", 20),
                    text_color=COLOR_SUCCESS
                ).pack(expand=True)
        else:
            ctk.CTkLabel(
                thumb_frame, text="❌",
                font=("SF Pro Text", 20),
                text_color=COLOR_DANGER
            ).pack(expand=True)
        
        # === CENTER: Info ===
        info_frame = ctk.CTkFrame(row, fg_color="transparent")
        info_frame.pack(side="left", fill="x", expand=True, padx=5)
        
        # Scene title
        narration = scene.get('narration', f'Сцена {idx+1}')
        display_text = narration[:60] + "..." if len(narration) > 60 else narration
        ctk.CTkLabel(
            info_frame,
            text=f"Сцена {idx+1}: {display_text}",
            font=("SF Pro Text", 12, "bold"),
            text_color=COLOR_TEXT_MAIN,
            anchor="w"
        ).pack(anchor="w")
        
        # Status line
        status_parts = []
        
        # Audio status
        if scene['audio']:
            status_parts.append(f"🔊 audio ✅ ({_format_size(scene['audio_size'])})")
        else:
            status_parts.append("🔊 audio ❌")
        
        # Image status
        if scene['image']:
            status_parts.append(f"🖼️ image ✅ ({_format_size(scene['image_size'])})")
        else:
            status_parts.append("🖼️ image ❌")
        
        # Video status
        if scene['video']:
            status_parts.append(f"🎬 video ✅ ({_format_size(scene['video_size'])})")
        else:
            status_parts.append("🎬 video ❌")
        
        ctk.CTkLabel(
            info_frame,
            text="  |  ".join(status_parts),
            font=("SF Pro Text", 11),
            text_color=COLOR_TEXT_SEC,
            anchor="w"
        ).pack(anchor="w", pady=(2, 0))
        
        # === RIGHT: Checkboxes ===
        check_frame = ctk.CTkFrame(row, fg_color="transparent")
        check_frame.pack(side="right", padx=(10, 0))
        
        self.redo_vars[idx] = {}
        
        # Image checkbox
        img_var = ctk.BooleanVar(value=not bool(scene['image']))  # Auto-check if missing
        self.redo_vars[idx]['image'] = img_var
        ctk.CTkCheckBox(
            check_frame, text="Фото",
            font=("SF Pro Text", 11),
            variable=img_var,
            fg_color=COLOR_WARNING,
            hover_color="#D97706",
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_SEC,
            width=70,
            command=self._update_selection_count
        ).pack(side="left", padx=3)
        
        # Video checkbox
        vid_var = ctk.BooleanVar(value=not bool(scene['video']))  # Auto-check if missing
        self.redo_vars[idx]['video'] = vid_var
        ctk.CTkCheckBox(
            check_frame, text="Видео",
            font=("SF Pro Text", 11),
            variable=vid_var,
            fg_color=COLOR_WARNING,
            hover_color="#D97706",
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_SEC,
            width=75,
            command=self._update_selection_count
        ).pack(side="left", padx=3)
        
        # Audio checkbox
        aud_var = ctk.BooleanVar(value=not bool(scene['audio']))  # Auto-check if missing
        self.redo_vars[idx]['audio'] = aud_var
        ctk.CTkCheckBox(
            check_frame, text="Аудио",
            font=("SF Pro Text", 11),
            variable=aud_var,
            fg_color=COLOR_WARNING,
            hover_color="#D97706",
            border_color=COLOR_BORDER,
            text_color=COLOR_TEXT_SEC,
            width=75,
            command=self._update_selection_count
        ).pack(side="left", padx=3)
        
        # Delete button
        ctk.CTkButton(
            check_frame, text="🗑️",
            font=("SF Pro Text", 14),
            fg_color=COLOR_DANGER,
            hover_color="#B91C1C",
            width=35, height=30,
            command=lambda i=idx: self._delete_scene_assets(i)
        ).pack(side="left", padx=(8, 0))
        
        self.scene_frames.append(card)
        self._update_selection_count()
    
    def _update_selection_count(self):
        """Обновить счётчик выбранных элементов."""
        count = 0
        for idx, vars_dict in self.redo_vars.items():
            for var_name, var in vars_dict.items():
                if var.get():
                    count += 1
        
        self.selection_label.configure(text=f"Выбрано для переделки: {count} элементов")
    
    def _delete_scene_assets(self, scene_idx):
        """Удалить все ассеты сцены."""
        assets = PipelineCheckpoint.scan_assets(self.project_dir)
        scene = assets['scenes'][scene_idx] if scene_idx < len(assets['scenes']) else None
        
        if not scene:
            return
        
        deleted = []
        if scene['image']:
            PipelineCheckpoint.delete_asset(scene['image'])
            deleted.append('image')
        if scene['video']:
            PipelineCheckpoint.delete_asset(scene['video'])
            deleted.append('video')
        if scene['audio']:
            PipelineCheckpoint.delete_asset(scene['audio'])
            deleted.append('audio')
        
        if deleted:
            messagebox.showinfo(
                "Удалено",
                f"Сцена {scene_idx+1}: удалено {', '.join(deleted)}\n"
                f"Отметьте чекбоксы и нажмите 'Переделать' для перегенерации."
            )
            # Refresh display
            self._refresh()
    
    def _refresh(self):
        """Пересканировать и обновить отображение."""
        for frame in self.scene_frames:
            frame.destroy()
        self.scene_frames.clear()
        self.redo_vars.clear()
        self.thumbnails.clear()
        
        # Clear scroll frame
        for widget in self.scroll_frame.winfo_children():
            widget.destroy()
        
        self._scan_and_display()
    
    def _get_selected_items(self):
        """Получить списки выбранных элементов для redo."""
        redo_images = []
        redo_videos = []
        redo_audio = []
        
        assets = PipelineCheckpoint.scan_assets(self.project_dir)
        
        for idx, vars_dict in self.redo_vars.items():
            if idx >= len(assets['scenes']):
                continue
            scene = assets['scenes'][idx]
            
            if vars_dict.get('image') and vars_dict['image'].get():
                # Удалить файл если существует, чтобы pipeline перегенерировал
                if scene['image']:
                    PipelineCheckpoint.delete_asset(scene['image'])
                redo_images.append(idx)
            
            if vars_dict.get('video') and vars_dict['video'].get():
                if scene['video']:
                    PipelineCheckpoint.delete_asset(scene['video'])
                redo_videos.append(idx)
            
            if vars_dict.get('audio') and vars_dict['audio'].get():
                if scene['audio']:
                    PipelineCheckpoint.delete_asset(scene['audio'])
                redo_audio.append(idx)
        
        return redo_images, redo_videos, redo_audio
    
    def _on_redo(self):
        """Обработчик кнопки 'Переделать выбранное'."""
        redo_images, redo_videos, redo_audio = self._get_selected_items()
        
        total = len(redo_images) + len(redo_videos) + len(redo_audio)
        if total == 0:
            messagebox.showwarning("Ничего не выбрано", "Отметьте чекбоксами элементы для переделки.")
            return
        
        confirm = messagebox.askyesno(
            "Подтвердить переделку",
            f"Переделать:\n"
            f"  🖼️ {len(redo_images)} фото\n"
            f"  🎬 {len(redo_videos)} видео\n"
            f"  🔊 {len(redo_audio)} аудио\n\n"
            f"Выбранные файлы будут удалены и перегенерированы.\n"
            f"Продолжить?"
        )
        
        if not confirm:
            return
        
        if self.on_redo_callback:
            self.destroy()
            self.on_redo_callback(
                self.project_dir,
                redo_images=redo_images,
                redo_videos=redo_videos,
                redo_audio=redo_audio
            )
        else:
            messagebox.showinfo(
                "Файлы удалены",
                f"Удалены файлы для {total} элементов.\n"
                f"Нажмите '▶️ Продолжить' чтобы перегенерировать."
            )
            self._refresh()
    
    def _on_assemble(self):
        """Обработчик кнопки 'Собрать Final'."""
        if self.on_assemble_callback:
            self.destroy()
            self.on_assemble_callback(self.project_dir)
        else:
            messagebox.showinfo("Info", "Callback для сборки не задан.")
    
    def _on_resume(self):
        """Обработчик кнопки 'Продолжить'."""
        stage = PipelineCheckpoint.detect_stage(self.project_dir)
        
        if stage == 'complete':
            messagebox.showinfo("Готово", "Проект уже завершён! Final.mp4 существует.")
            return
        
        if self.on_resume_callback:
            self.destroy()
            self.on_resume_callback(self.project_dir, stage)
        else:
            messagebox.showinfo("Info", "Callback для resume не задан.")
