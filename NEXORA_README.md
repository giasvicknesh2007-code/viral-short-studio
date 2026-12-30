# NEXORA Universal Video Creation Studio

Local-first YouTube video production platform built for CPU-only hardware
(Intel i5 11th Gen, 16 GB RAM, 256 GB NVMe SSD, Windows + WSL2 Ubuntu).

## Quick Start

1. Install FFmpeg (Ubuntu/WSL2):
   ```bash
   sudo apt-get update && sudo apt-get install -y ffmpeg
   ```
2. Install NEXORA Python dependencies:
   ```bash
   pip install -r requirements-nexora.txt
   ```
3. Launch the dark-themed studio dashboard:
   ```bash
   streamlit run app.py
   ```

## Included Studio Modules (18)

1. Dashboard
2. Unlimited Channel Manager
3. Channel Branding Manager (palette, logo, banner, watermark, intro/outro, character identity references)
4. Story & Script Manager (manual, TXT/MD/JSON import, optional Ollama Qwen2.5 1.5B)
5. Scene Breakdown Manager
6. Media Library
7. Image Asset Manager (+ offline storyboard slate generator)
8. Voice & Audio Manager (FFprobe metadata + Audacity-compatible WAV workflow)
9. Subtitle Manager (SRT / VTT / ASS generation, import, timing editor)
10. Shorts Project Manager (1080×1920, 9:16, H.264 MP4, AAC)
11. Long-form Project Manager (1920×1080, 16:9, H.264 MP4, AAC)
12. Video Assembly Engine
13. FFmpeg Render Engine
14. Sequential Render Queue (single-worker, 16 GB RAM safe)
15. Automated Quality Control (codec, resolution, FPS, aspect, loudness)
16. Preview and Human Approval Gate
17. Final Export Manager (approval-locked, manual upload only)
18. Production History (filterable audit log + CSV export)

## Optional Local Integrations

- **Ollama (`qwen2.5:1.5b`)**: Detected automatically at `http://127.0.0.1:11434`. Falls back to local script templates when offline.
- **Kdenlive**: Export `.kdenlive` MLT XML timelines with linked scene visuals and audio tracks.
- **Audacity**: Export `.lof` multi-track lists and `_labels.txt` timing cue markers.
- **Blender 5.3.1**: Generate CPU-friendly headless `.py` scripts for 3D animated title cards.

## Safety Guarantees

- Zero hardcoded channel names.
- Existing repository files (`make_short.py`, `scenes/`, `stories/`, `output/`, `fonts/`) remain completely untouched.
- Uploaded/imported assets are saved non-destructively (SHA-256 deduplicated or versioned `__v2` filenames).
- Automatic publishing/uploading is disabled — every export requires explicit human approval.

## Running Tests

```bash
pytest -v tests/test_nexora.py
```
