# 🎬 IStudio — AI Video Generation Desktop App

A Windows desktop application that automates the full pipeline of AI-generated video
content: script → voiceover → subtitles → thumbnail → assembled video → YouTube-ready
metadata. Built with `customtkinter` for the UI and a modular backend that wires
together several AI services behind a single queue-based workflow.

> **Note:** this repository contains the core application (UI, video assembly,
> subtitle generation, official-API clients, presets). A separate internal module that
> automated several AI services' web interfaces via browser sessions is intentionally
> **not included** — it relied on session-based access rather than official APIs, so
> it's kept out of the public repo.

## What it does

- **Script → voiceover**: TTS via OpenAI, Edge TTS, gTTS, and a couple of ElevenLabs
  reseller integrations (documented API-key auth, see `src/voicer_client.py` /
  `src/yoyo_client.py`)
- **Subtitles**: automatic SRT generation and word-level subtitle rendering
  (`src/app/core/srt_generator.py`)
- **Video assembly**: stitches voiceover, visuals and subtitles into a final render
  (`src/app/core/video_assembler.py`, ffmpeg-based)
- **Thumbnails & SEO**: cover generation and YouTube metadata optimization
  (`src/app/clients/youtube_client.py`)
- **Image/video generation clients**: Runware, ComfyUI image-to-video workflow
  (`src/app/workflows/i2v_workflow_comfy.py`)
- **Batch queue**: generate multiple videos back to back from saved presets
  (`src/frontend/project_presets.json`, `script_presets.json`)
- **Self-healing runtime**: `auto_repair.py` installs missing dependencies into a local
  `site-packages` folder at runtime (works even inside a frozen/Nuitka build);
  `selftest.py` / `full_diagnostic.py` verify the whole dependency chain (Python
  packages, CLI tools, ffmpeg, DLLs, crypto) both at startup and post-build
- **Portable data mode**: `local_data_patch.py` redirects all AppData reads/writes to a
  local `user_data/` folder next to the executable, instead of the Windows user profile

## Stack

`Python 3.12` · `customtkinter` (desktop UI) · `ffmpeg` (video assembly) · `requests` ·
`python-dotenv` · OpenAI / Edge TTS / gTTS / Runware / YouTube Data API clients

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
