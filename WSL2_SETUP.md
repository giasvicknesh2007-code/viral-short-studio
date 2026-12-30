# NEXORA Universal Video Creation Studio — Windows + WSL2 Setup Guide

Complete installation and launch guide for Intel i5 11th Gen, 16 GB RAM, 256 GB NVMe SSD (CPU-only, Windows + WSL2 Ubuntu).

## 1. Extract the Transfer Package (Inside WSL2 Ubuntu)

Copy `nexora_studio_wsl2_package.zip` into your WSL2 home folder (e.g. `~/projects/`), then unzip:

```bash
mkdir -p ~/projects/nexora-studio
unzip nexora_studio_wsl2_package.zip -d ~/projects/nexora-studio
cd ~/projects/nexora-studio
```

> All existing source files (`make_short.py`, `render_batch.py`, `scenes/`, `stories/`, `output/audio/`, `fonts/`) are preserved untouched alongside the NEXORA platform (`app.py`, `nexora/`, `docs/`, `tests/`).

## 2. Install System Dependencies (Ubuntu / WSL2)

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip ffmpeg fonts-dejavu-core unzip
ffmpeg -version | head -n 1
ffprobe -version | head -n 1
```

## 3. Create a Python Virtual Environment & Install Packages

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-nexora.txt
```

If you also want to use the legacy `make_short.py` neural TTS script:

```bash
pip install -r requirements.txt
```

## 4. Verify Installation (Optional Automated Tests)

```bash
python -m pytest -v tests/test_nexora.py tests/test_animation_studio.py
```

Expected: `6 passed` (tests SQLite WAL schema, channel isolation, non-destructive storage, 1080×1920 Shorts & 1920×1080 Long-form FFmpeg renders, OpenToonz `.tnz`, Krita `.kra` versioning, Blender 5.3.1 script AST, ZIP backups, scene cache hits, and approval gates).

## 5. Launch NEXORA Dashboard

```bash
source .venv/bin/activate
streamlit run app.py --server.port 8501
```

WSL2 automatically forwards `http://localhost:8501` to your **Windows Chrome / Edge browser**.

> If you need to bind to all local interfaces inside WSL2:
> ```bash
> streamlit run app.py --server.address 0.0.0.0 --server.port 8501
> ```

## 6. Optional Local Tools (Detected Automatically)

None of these are mandatory; NEXORA degrades gracefully when any tool is offline or uninstalled:

- **Ollama + Qwen2.5 1.5B** (script drafting):
  ```bash
  ollama pull qwen2.5:1.5b
  ```
  Default URL inside NEXORA: `http://127.0.0.1:11434` (editable under **Dashboard → Hardware & Local Integration Settings**).
- **Blender 5.3.1** (optional 2D/3D title cards & FX scripts):
  Set **Blender Binary Path** in Dashboard settings if running the Windows executable from WSL2 (e.g., `/mnt/c/Program Files/Blender Foundation/Blender 5.3/blender.exe`).
- **OpenToonz** (2D frame-by-frame animation):
  Open generated `.tnz` files from `nexora_data/animation/series/.../opentoonz/scenes/`.
- **Krita** (character designs & multi-layer backgrounds):
  Save `.kra` source files and export PNG layers directly into Character Studio / Background Studio.
- **Kdenlive** (manual timeline editing):
  Open generated `.kdenlive` MLT XML files from `nexora_data/channels/<channel_uid>/kdenlive/`.
- **Audacity** (voice cleanup & mastering):
  Open generated `.lof` track lists and `_labels.txt` markers from `nexora_data/channels/<channel_uid>/audacity/`.

## 7. Hardware Tuning Tips (16 GB RAM / CPU-Only)

- Keep **Max FFmpeg CPU Threads** set to `2`–`4` in Dashboard settings so Windows remains responsive.
- Use `veryfast` or `ultrafast` x264 preset for previews; switch to `faster`/`medium` only for final approved renders.
- NEXORA creates `nexora_data/` on first launch (SQLite WAL DB + isolated channel & animation folders) and never overwrites source drawings or imported assets.
- Automatic uploading/publishing is permanently disabled — every final export requires explicit human approval.
