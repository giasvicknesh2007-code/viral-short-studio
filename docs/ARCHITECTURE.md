# NEXORA Universal Video Creation Studio — Architecture

Local-first, offline-capable YouTube video production platform engineered for
CPU-only hardware (Intel i5 11th Gen, 16 GB RAM, 256 GB NVMe SSD, Windows + WSL2 Ubuntu).

## Guiding Principles

- **Zero hardcoded channels**: Every channel gets a unique UUID/slug, branding kit,
  character identity references, isolated media directories, and separate project history.
- **Non-destructive asset handling**: Uploaded/imported files are copied with content-hash
  deduplication or versioned filenames (`stem__v2.ext`). Existing assets are never overwritten.
- **Human-in-the-loop publishing**: Automated assembly and rendering stop at **Preview & Approval**.
  Final export requires explicit user approval. **No automatic uploading or publishing exists.**
- **16 GB RAM / CPU-only optimization**:
  - Single-worker sequential FFmpeg render queue (no parallel video encodes).
  - Bounded `libx264` thread count (`NEXORA_FFMPEG_THREADS`, default `2` on WSL2 / `min(4, cpu)`).
  - Streaming FFmpeg concat/filter pipelines instead of holding raw frames in RAM.
  - Lightweight dark Streamlit UI with lazy media loading and SQLite WAL mode.
- **Optional external tools**: Ollama (`qwen2.5:1.5b`), Blender (`5.3.1`), Kdenlive, Audacity,
  and `edge-tts` are detected dynamically. Missing tools degrade gracefully without crashing.

## Directory Layout

```text
app.py                         # Streamlit dashboard (all 18 studio modules)
nexora/
├── config.py                  # Paths, presets, hardware limits, binary detection
├── db.py                      # SQLite schema, WAL setup, migrations, transactions
├── storage.py                 # Safe non-destructive per-channel asset storage
├── services/
│   ├── channels.py            # Channels, branding, character identity refs
│   ├── scripts.py             # Stories, scripts, scene breakdowns, imports
│   ├── media.py               # Media library, image & audio managers, ffprobe
│   ├── subtitles.py           # SRT / VTT / ASS generation, sync, editing
│   ├── projects.py            # Shorts (9:16) & Long-form (16:9) projects & sync
│   ├── render_engine.py       # FFmpeg validation, assembly, captions, mastering
│   ├── render_queue.py        # Sequential render queue & job history
│   ├── qc.py                  # Automated technical quality control checks
│   ├── export_manager.py      # Approval-gated export bundles & production history
│   └── integrations.py        # Ollama, Blender 5.3.1, Kdenlive MLT, Audacity LOF/Labels
└── ui/
    ├── theme.py               # Dark studio CSS
    ├── components.py          # Shared cards, badges, previews
    └── pages/                 # Modular pages for all 18 studio modules
nexora_data/                   # Persistent SQLite DB + isolated channel media trees
docs/ARCHITECTURE.md
tests/test_nexora.py
```

## Video Format Presets

| Preset | Aspect | Resolution | Video Codec | Audio Codec | Default FPS | Loudness |
|--------|--------|------------|-------------|-------------|-------------|----------|
| Shorts | 9:16   | 1080x1920  | H.264 MP4   | AAC 48 kHz  | 30          | -14 LUFS |
| Long-form | 16:9 | 1920x1080 | H.264 MP4   | AAC 48 kHz  | 30          | -14 LUFS |

Duration, frame rate (`24`, `25`, `30`, `60`), CRF quality, and `libx264` preset
(`ultrafast`, `superfast`, `veryfast`, `faster`, `fast`, `medium`) are configurable per project.

## Semi-Automatic Workflow

```mermaid
flowchart LR
    A["Channel & Branding"] --> B["Script (Import / Local AI)"]
    B --> C["Scene Breakdown"]
    C --> D["Media & Audio Assets"]
    D --> E["Sync & Subtitles"]
    E --> F["Assemble / Kdenlive XML"]
    F --> G["FFmpeg Render Queue"]
    G --> H["Automated QC"]
    H --> I["Preview & Human Approval"]
    I --> J["Final Export Bundle"]
```

## Database Schema (SQLite WAL)

1. `channels` — Unlimited channels with unique `channel_uid`, language, niche, format preferences, resolution, FPS, and isolated folder root.
2. `channel_branding` — Color palette, typography, logo/banner/watermark paths, intro/outro paths, lower-third style, caption style.
3. `character_refs` — Reusable character identity references per channel (name, description, prompt anchor, reference image path).
4. `scripts` — Stories/scripts per channel (title, body, language, format type, source: manual/import/ollama/blender).
5. `scenes` — Ordered scene breakdowns linked to a script or project (narration, visual prompt, duration, camera motion, transition, mood, SFX cue, linked image/audio media IDs).
6. `media_assets` — Non-destructive indexed assets per channel (`image`, `audio_voice`, `audio_music`, `audio_sfx`, `video`, `blender_render`, `logo`, `character_ref`) with resolution, duration, SHA-256 hash, sample rate, channels.
7. `subtitles` — SRT/VTT/ASS subtitle tracks per project with JSON cue list, language, style preset, and burned-in/sidecar file paths.
8. `projects` — Shorts (`9:16`) and Long-form (`16:9`) projects with format specs, duration targets, timeline config, approval status (`draft`, `ready`, `rendering`, `qc_pending`, `approved`, `rejected`, `exported`).
9. `project_scenes` — Ordered timeline binding between projects and scenes/media/timings/audio levels/camera directions.
10. `render_jobs` — Sequential render queue jobs with FFmpeg command, progress %, status, output path, log text, elapsed time, and QC summary JSON.
11. `qc_reports` — Per-render automated technical verification checks (stream codecs, resolution, FPS, duration, audio loudness, silence, black frames, file integrity).
12. `approvals` — Explicit human review decisions (reviewer note, approved/rejected, checklist flags, timestamp).
13. `exports` — Approval-gated export packages (video path, subtitle path, thumbnail path, metadata JSON, manifest path).
14. `production_history` — Immutable chronological audit log across every module and channel.
15. `app_settings` — Local editable studio configuration (Ollama URL/model, Blender path, Kdenlive/Audacity hints, thread cap).
