# 🎬 IStudio — AI Video Generation Desktop App

A real, working Windows desktop application for **automated video content production** —
built for creators and agencies publishing to **YouTube, TikTok and other short/long-form
video platforms**. Takes a topic or script idea in, and produces a fully assembled,
subtitled, platform-ready video out — end to end, with a queue for producing many videos
back to back.

Pipeline: **script → AI voiceover → word-level subtitles → visuals → assembled video →
thumbnail → platform metadata (title/description/tags)**.

> **Note:** this repository contains the core application (UI, video assembly, subtitle
> generation, official-API integrations, presets). A separate internal module that
> automated several AI services' *web interfaces* via browser sessions is intentionally
> **not included** — it relied on session-based access rather than official APIs, so
> it's kept out of the public repo.

## What it does

- **Script → voiceover**: text-to-speech via OpenAI TTS, Microsoft Edge TTS, Google TTS
  (gTTS), plus ElevenLabs access through documented reseller APIs
  (`voicer_client.py`, `voicer_mat3u_client.py`, `yoyo_client.py`)
- **Subtitles**: local **Whisper** transcription for word-level timestamps, auto-generated
  SRT files, karaoke-style word-by-word subtitle rendering (`srt_generator.py`)
- **Visuals**: AI image/video generation via **Runware**, plus an image-to-video workflow
  through **ComfyUI** (`workflows/i2v_workflow_comfy.py`)
- **Video assembly**: stitches voiceover, visuals and subtitles into a final render via
  **ffmpeg**, with multi-tier ffmpeg/ffprobe binary resolution across Windows/macOS
  (`video_assembler.py`)
- **Thumbnails & platform metadata**: cover generation plus title/description/tag
  optimization through the **YouTube Data API** (`clients/youtube_client.py`)
- **Batch queue**: produce multiple videos back to back from saved project/script presets
- **Self-healing runtime**: `auto_repair.py` installs missing dependencies into a local
  `site-packages` folder at runtime — works even inside a frozen/Nuitka desktop build;
  `selftest.py` / `full_diagnostic.py` verify the entire dependency chain (Python
  packages, CLI tools, ffmpeg, DLLs, Windows crypto) both at startup and post-build
- **Portable data mode**: `local_data_patch.py` redirects all app data reads/writes to a
  local `user_data/` folder next to the executable instead of the Windows user profile —
  makes the whole install self-contained and movable

## Stack

**Backend:** `Python 3.12` — all application logic, video pipeline, AI service clients.
**Desktop UI:** `customtkinter` (native window chrome) + an embedded HTML/CSS/JavaScript
front-end rendered via `pywebview` (browser JS running inside a native window — no
Node.js runtime, no server involved).
**Media:** `ffmpeg` (video assembly), local `Whisper` (speech-to-text for subtitle timing).
**Integrations:** OpenAI · Microsoft Edge TTS · Google TTS · ElevenLabs (via reseller
APIs) · Runware · ComfyUI · YouTube Data API.
**Packaging:** built as a standalone Windows desktop app (PyInstaller/Nuitka), with a
self-repair layer so missing dependencies get installed at runtime instead of crashing.

## Structure

```
istudio-ai-video-generator/
  run.py                       # entry point
  src/
    app/
      core/                    # main window, video assembly, subtitles, checkpoints
      clients/                 # official-API clients: OpenAI, Runware, YouTube, TTS
      workflows/                # multi-step generation workflows (e.g. image-to-video)
    auto_repair.py             # runtime dependency self-repair
    full_diagnostic.py         # post-build health check
    local_data_patch.py        # portable (non-AppData) storage mode
    selftest.py                # startup dependency verification
    voicer_client.py           # ElevenLabs reseller client (csv666)
    voicer_mat3u_client.py     # ElevenLabs reseller client (mat3u)
    yoyo_client.py             # ElevenLabs reseller client (YO-YO Voices)
    frontend/                   # HTML/CSS/JS UI (timeline editor, clone window, presets)
```

## Running locally

```bash
pip install -r requirements.txt   # see src/app/clients and src/*_client.py for which
                                   # API keys each client expects via .env
python run.py
```

Requires `ffmpeg` on PATH for video assembly, and API keys (via `.env`) for whichever
generation services you want to use — the app degrades gracefully if some are missing.
