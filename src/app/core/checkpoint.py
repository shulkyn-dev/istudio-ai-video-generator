"""
Pipeline Checkpoint System
Сохранение и восстановление прогресса пайплайна.
"""

import glob
import hashlib
import json
import logging
import os
import time

logger = logging.getLogger("goldwork.checkpoint")


class PipelineCheckpoint:
    """Управление чекпоинтами пайплайна."""

    STAGES = ["script_done", "audio_done", "images_done", "video_done", "complete"]
    CHECKPOINT_FILE = "checkpoint.json"

    @staticmethod
    def compute_script_hash(topic, scenes):
        # Стабильная подпись (topic + narration/prompts по сценам). Используется
        # пайплайном чтобы решить, можно ли реюзить старую папку проекта при
        # запуске «нового» видео в том же слоте — иначе старые аудио/видео
        # подхватываются под новый сценарий.
        try:
            payload = {
                "topic": (topic or "").strip(),
                "scenes": [
                    {
                        "narration": (s.get("narration") or "").strip(),
                        "visual": (s.get("visual_prompt") or "").strip(),
                        "voice": (s.get("voice_prompt") or "").strip(),
                        "video": (s.get("video_prompt") or "").strip(),
                    }
                    for s in (scenes or [])
                ],
            }
            blob = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            return hashlib.sha256(blob).hexdigest()[:16]
        except Exception:
            return ""

    @staticmethod
    def save(project_dir, stage, scenes, data, extra=None):
        """
        Сохранить checkpoint после стадии.

        Args:
            project_dir: Путь к папке проекта
            stage: Одна из STAGES
            scenes: Список сцен [{narration, visual_prompt, ...}]
            data: Настройки UI (voice, style, etc.)
            extra: Доп. данные (audio_paths, img_paths, etc.)
        """
        # Очищаем data от несериализуемых объектов
        clean_data = {}
        for k, v in data.items():
            # Skip internal resume keys — they should NOT persist in checkpoint
            if k.startswith("_resume_"):
                continue
            try:
                json.dumps(v)
                clean_data[k] = v
            except (TypeError, ValueError):
                clean_data[k] = str(v)

        checkpoint = {
            "stage": stage,
            "timestamp": time.time(),
            "timestamp_human": time.strftime("%Y-%m-%d %H:%M:%S"),
            "scenes": scenes,
            "settings": clean_data,
            "project_dir": project_dir,
            "scene_count": len(scenes) if scenes else 0,
            "script_hash": PipelineCheckpoint.compute_script_hash(
                clean_data.get("topic", ""), scenes
            ),
        }

        if extra:
            checkpoint["extra"] = extra

        path = os.path.join(project_dir, PipelineCheckpoint.CHECKPOINT_FILE)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(checkpoint, f, ensure_ascii=False, indent=2)

        # NOTE: was print() — replaced with logger.info because PyInstaller
        # --windowed sets sys.stdout=None, and print() then either raises
        # OSError or hangs forever inside pyinstaller bootloader's stdio
        # redirector when called from a non-main thread.
        logger.info("Checkpoint saved: %s (%d scenes)", stage, len(scenes) if scenes else 0)

    @staticmethod
    def load(project_dir):
        """
        Загрузить checkpoint из папки проекта.

        Returns:
            dict или None
        """
        path = os.path.join(project_dir, PipelineCheckpoint.CHECKPOINT_FILE)
        if not os.path.exists(path):
            return None

        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"   ⚠️ Checkpoint load error: {e}")
            return None

    @staticmethod
    def detect_stage(project_dir):
        """
        Авто-определить стадию по наличию файлов.
        Учитывает ПОЛНОТУ: video_done только если >= 90% видео готовы.

        Returns:
            str: stage name или None
        """
        if not os.path.exists(project_dir):
            return None

        files = os.listdir(project_dir)

        # Check Final.mp4 — must be >100KB to avoid treating corrupted/incomplete files as done
        if "Final.mp4" in files:
            final_path = os.path.join(project_dir, "Final.mp4")
            try:
                final_size = os.path.getsize(final_path)
                if final_size > 100_000:  # >100KB = likely valid
                    return "complete"
                else:
                    print(
                        f"   ⚠️ detect_stage: Final.mp4 too small"
                        f" ({final_size} bytes) — treating as incomplete"
                    )
                    # Remove corrupted Final.mp4 so assembly can restart
                    try:
                        os.remove(final_path)
                        print("   🗑️ Removed corrupted Final.mp4")
                    except Exception:
                        pass
            except Exception:
                pass

        # Определяем кол-во сцен из checkpoint (для проверки полноты)
        cp = PipelineCheckpoint.load(project_dir)
        n_scenes = 0
        if cp:
            n_scenes = cp.get("scene_count", 0)
            if not n_scenes and cp.get("scenes"):
                n_scenes = len(cp["scenes"])

        # Check videos
        vdir = os.path.join(project_dir, "videos")
        video_count = 0
        if os.path.exists(vdir):
            video_files = [
                f
                for f in os.listdir(vdir)
                if f.endswith(".mp4") and os.path.getsize(os.path.join(vdir, f)) > 1000
            ]
            video_count = len(video_files)

        # Check images
        img_files = [
            f for f in files if f.startswith("img_") and (f.endswith(".png") or f.endswith(".jpg"))
        ]
        has_images = len(img_files) > 0

        # Check audio (>=1KB, иначе битый файл)
        audio_files = [
            f
            for f in files
            if f.endswith(".mp3") and os.path.getsize(os.path.join(project_dir, f)) >= 1024
        ]
        has_audio = len(audio_files) > 0

        # video_done только если >= 90% видео готовы (от кол-ва сцен)
        if video_count > 0:
            if n_scenes > 0:
                ratio = video_count / n_scenes
                if ratio >= 0.9:
                    return "video_done"
                else:
                    # Есть видео, но не все — значит images_done (нужно догенерировать)
                    print(
                        f"   ℹ️ detect_stage: {video_count}/{n_scenes} videos ({ratio:.0%}) — not complete, stage=images_done"
                    )
                    if has_images:
                        return "images_done"
            else:
                # Нет checkpoint — fallback на старое поведение
                return "video_done"

        if has_images:
            return "images_done"
        if has_audio:
            return "audio_done"

        # Check checkpoint file for script
        if cp and cp.get("scenes"):
            return "script_done"

        return None

    @staticmethod
    def scan_assets(project_dir):
        """
        Сканировать все ассеты проекта. Возвращает dict per-scene.

        Returns:
            {
                'scene_count': int,
                'scenes': [
                    {
                        'index': 0,
                        'narration': 'text...',
                        'audio': '/path/to/s0.mp3' or None,
                        'image': '/path/to/img_0.png' or None,
                        'video': '/path/to/video_0.mp4' or None,
                        'audio_size': int,
                        'image_size': int,
                        'video_size': int,
                    },
                    ...
                ]
            }
        """
        cp = PipelineCheckpoint.load(project_dir)
        scenes_data = cp.get("scenes", []) if cp else []

        # Determine scene count from files if no checkpoint
        if not scenes_data:
            # Count from img_ or audio files
            files = os.listdir(project_dir) if os.path.exists(project_dir) else []
            img_indices = set()
            audio_indices = set()

            for f in files:
                if f.startswith("img_") and (f.endswith(".png") or f.endswith(".jpg")):
                    try:
                        idx = int(f.split("_")[1].split(".")[0])
                        img_indices.add(idx)
                    except Exception:
                        pass
                elif f.endswith(".mp3"):
                    # s0.mp3 or audio_0.mp3
                    try:
                        name = os.path.splitext(f)[0]
                        if name.startswith("s"):
                            idx = int(name[1:])
                        elif name.startswith("audio_"):
                            idx = int(name.split("_")[1])
                        else:
                            continue
                        audio_indices.add(idx)
                    except Exception:
                        pass

            all_indices = img_indices | audio_indices
            if all_indices:
                max_idx = max(all_indices)
                scenes_data = [{"scene_id": i + 1} for i in range(max_idx + 1)]

        result = {"scene_count": len(scenes_data), "project_dir": project_dir, "scenes": []}

        for i, scene in enumerate(scenes_data):
            scene_info = {
                "index": i,
                "narration": scene.get("narration", f"Сцена {i + 1}"),
                "visual_prompt": scene.get("visual_prompt", ""),
                "audio": None,
                "image": None,
                "video": None,
                "audio_size": 0,
                "image_size": 0,
                "video_size": 0,
            }

            # Find audio (>=1KB, иначе битый файл)
            for ext in [".mp3"]:
                for prefix in [f"s{i}", f"audio_{i}"]:
                    p = os.path.join(project_dir, f"{prefix}{ext}")
                    if os.path.exists(p) and os.path.getsize(p) >= 1024:
                        scene_info["audio"] = p
                        scene_info["audio_size"] = os.path.getsize(p)
                        break
                if scene_info["audio"]:
                    break
            # Also check eleven_{i+1}_*.mp3, edge_{i}_*.mp3, gtts_{i}_*.mp3
            if not scene_info["audio"]:
                for pref, idx_val in [("eleven", i + 1), ("edge", i), ("gtts", i)]:
                    pattern = os.path.join(project_dir, f"{pref}_{idx_val}_*.mp3")
                    matches = [m for m in glob.glob(pattern) if os.path.getsize(m) >= 1024]
                    if matches:
                        scene_info["audio"] = matches[0]
                        scene_info["audio_size"] = os.path.getsize(matches[0])
                        break

            # Find image
            for ext in [".png", ".jpg"]:
                p = os.path.join(project_dir, f"img_{i}{ext}")
                if os.path.exists(p):
                    scene_info["image"] = p
                    scene_info["image_size"] = os.path.getsize(p)
                    break

            # Find video
            vdir = os.path.join(project_dir, "videos")
            if os.path.exists(vdir):
                # Pattern 1: video_0.mp4
                for ext in [".mp4"]:
                    p = os.path.join(vdir, f"video_{i}{ext}")
                    if os.path.exists(p):
                        scene_info["video"] = p
                        scene_info["video_size"] = os.path.getsize(p)
                        break
                # Pattern 2: flow_*_img_{i}_*.mp4 or grok_*_img_{i}_*.mp4
                if not scene_info["video"]:
                    for vpat in [f"flow_*_img_{i}_*.mp4", f"grok_*_img_{i}_*.mp4"]:
                        matches = glob.glob(os.path.join(vdir, vpat))
                        if matches:
                            scene_info["video"] = matches[0]
                            scene_info["video_size"] = os.path.getsize(matches[0])
                            break

            result["scenes"].append(scene_info)

        return result

    @staticmethod
    def delete_asset(filepath):
        """Удалить файл ассета для перегенерации."""
        if filepath and os.path.exists(filepath):
            try:
                os.remove(filepath)
                print(f"   🗑️ Deleted: {os.path.basename(filepath)}")
                return True
            except Exception as e:
                print(f"   ⚠️ Delete failed: {e}")
                return False
        return False

    @staticmethod
    def stage_index(stage):
        """Получить числовой индекс стадии."""
        try:
            return PipelineCheckpoint.STAGES.index(stage)
        except ValueError:
            return -1

    @staticmethod
    def should_skip_stage(current_stage, resume_from):
        """Проверить нужно ли пропустить стадию при resume."""
        if not resume_from:
            return False
        return PipelineCheckpoint.stage_index(current_stage) <= PipelineCheckpoint.stage_index(
            resume_from
        )
