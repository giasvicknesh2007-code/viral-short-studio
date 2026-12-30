"""Hardware-aware configuration and local tool discovery for NEXORA."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = Path(os.environ.get("NEXORA_DATA_DIR", str(REPO_ROOT / "nexora_data"))).resolve()
DB_PATH = Path(os.environ.get("NEXORA_DB_PATH", str(DATA_ROOT / "nexora.db"))).resolve()
CHANNELS_ROOT = DATA_ROOT / "channels"
TEMP_ROOT = DATA_ROOT / "temp"
LOGS_ROOT = DATA_ROOT / "logs"

# Hardware constraints: Intel i5 11th Gen, 16GB RAM, 256GB NVMe, no GPU
CPU_COUNT = os.cpu_count() or 4
DEFAULT_FFMPEG_THREADS = max(1, min(4, int(os.environ.get("NEXORA_FFMPEG_THREADS", str(min(2, CPU_COUNT))))))
DEFAULT_SAMPLE_RATE = 48000
DEFAULT_TARGET_LUFS = -14.0
DEFAULT_X264_PRESET = "veryfast"
DEFAULT_CRF = 22
MAX_UPLOAD_MB = 512

# Optional external local integrations
DEFAULT_OLLAMA_URL = os.environ.get("NEXORA_OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_OLLAMA_MODEL = os.environ.get("NEXORA_OLLAMA_MODEL", "qwen2.5:1.5b")
DEFAULT_BLENDER_BIN = os.environ.get("NEXORA_BLENDER_BIN", "blender")
DEFAULT_KDENLIVE_BIN = os.environ.get("NEXORA_KDENLIVE_BIN", "kdenlive")
DEFAULT_AUDACITY_BIN = os.environ.get("NEXORA_AUDACITY_BIN", "audacity")

CHANNEL_SUBFOLDERS = (
    "branding",
    "characters",
    "images",
    "audio",
    "music",
    "sfx",
    "scripts",
    "subtitles",
    "blender",
    "kdenlive",
    "audacity",
    "previews",
    "renders",
    "exports",
)

ANIMATION_ROOT = DATA_ROOT / "animation"
ANIMATION_SERIES_ROOT = ANIMATION_ROOT / "series"
DEFAULT_OPENTOONZ_BIN = os.environ.get("NEXORA_OPENTOONZ_BIN", "opentoonz")
DEFAULT_KRITA_BIN = os.environ.get("NEXORA_KRITA_BIN", "krita")
ANIMATION_FPS_DEFAULT = 24
ANIMATION_EXPORT_FPS_OPTIONS = (24, 30)
ANIMATION_FORMAT_PRESETS: Dict[str, dict] = {
    "horizontal_episode": {
        "label": "Horizontal Episode (1920x1080, 16:9)",
        "width": 1920,
        "height": 1080,
        "aspect_ratio": "16:9",
        "fps": 24,
    },
    "vertical_short": {
        "label": "Vertical Short (1080x1920, 9:16)",
        "width": 1080,
        "height": 1920,
        "aspect_ratio": "9:16",
        "fps": 24,
    },
}
ANIMATION_STAGES = (
    "storyboard",
    "layout",
    "rough_keys",
    "inbetweens",
    "cleanup_color",
    "composited",
    "approved",
)
CAMERA_ANGLES = (
    "establishing_wide",
    "wide_shot",
    "medium_shot",
    "close_up",
    "extreme_close_up",
    "over_shoulder",
    "low_angle",
    "high_angle",
    "dutch_angle",
    "tracking_side",
)
CYCLE_TYPES = (
    "walk",
    "run",
    "jump",
    "fall",
    "sneak",
    "take_react",
    "expression",
    "lip_sync",
    "slapstick_hit",
    "custom",
)
LIPSYNC_SHAPES = ("REST", "AI", "O", "E", "U", "MBP", "FV", "L", "WQ", "TH")
ANIM_AUDIO_CATEGORIES = ("dialogue", "footsteps", "impact", "cartoon_sfx", "music", "ambience")

FORMAT_PRESETS: Dict[str, dict] = {
    "shorts": {
        "label": "YouTube Shorts (9:16)",
        "width": 1080,
        "height": 1920,
        "aspect_ratio": "9:16",
        "fps": 30,
        "default_duration_sec": 35.0,
        "max_duration_sec": 180.0,
        "video_codec": "libx264",
        "audio_codec": "aac",
        "audio_bitrate": "192k",
        "video_bitrate": "6M",
        "pixel_format": "yuv420p",
    },
    "long_form": {
        "label": "Long-form Video (16:9)",
        "width": 1920,
        "height": 1080,
        "aspect_ratio": "16:9",
        "fps": 30,
        "default_duration_sec": 300.0,
        "max_duration_sec": 14400.0,
        "video_codec": "libx264",
        "audio_codec": "aac",
        "audio_bitrate": "192k",
        "video_bitrate": "8M",
        "pixel_format": "yuv420p",
    },
}

SUPPORTED_FPS = (24, 25, 30, 50, 60)
X264_PRESETS = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium")
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
SUBTITLE_EXTENSIONS = {".srt", ".vtt", ".ass"}
CAMERA_MOTIONS = (
    "static",
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "pan_up",
    "pan_down",
    "dread_zoom",
)
TRANSITIONS = ("cut", "fade", "fadeblack")
PROJECT_STATUSES = (
    "draft",
    "in_progress",
    "ready_to_render",
    "rendering",
    "qc_pending",
    "qc_failed",
    "awaiting_approval",
    "approved",
    "changes_requested",
    "exported",
)


@dataclass(frozen=True)
class ToolStatus:
    name: str
    available: bool
    path: Optional[str]
    version: str
    detail: str = ""


def ensure_base_dirs() -> None:
    """Create persistent NEXORA directories if missing."""
    for path in (DATA_ROOT, CHANNELS_ROOT, ANIMATION_ROOT, ANIMATION_SERIES_ROOT, TEMP_ROOT, LOGS_ROOT):
        path.mkdir(parents=True, exist_ok=True)


def _first_line_version(binary: str, args: list[str]) -> str:
    try:
        res = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        text = (res.stdout or res.stderr or "").strip()
        return text.splitlines()[0][:100] if text else "detected"
    except Exception:
        return "detected"


def detect_tool(name: str, binary: str, version_args: Optional[list[str]] = None) -> ToolStatus:
    found = shutil.which(binary)
    if not found:
        if os.path.isabs(binary) and os.path.exists(binary):
            found = binary
        else:
            return ToolStatus(name=name, available=False, path=None, version="Not installed")
    ver = _first_line_version(found, version_args or ["--version"])
    return ToolStatus(name=name, available=True, path=found, version=ver)


def find_default_font() -> Optional[str]:
    """Locate a reliable bold TTF font for captions and overlays."""
    candidates = [
        REPO_ROOT / "fonts" / "Poppins-ExtraBold.ttf",
        REPO_ROOT / "fonts" / "HindMadurai-Bold.ttf",
        REPO_ROOT / "fonts" / "NotoSansTamil-Bold.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def find_font_for_language(language: str = "en") -> Optional[str]:
    """Pick a suitable bold font matching the channel/project language."""
    lang = (language or "en").lower()
    if lang.startswith("ta"):
        for name in ("HindMadurai-Bold.ttf", "NotoSansTamil-Bold.ttf"):
            p = REPO_ROOT / "fonts" / name
            if p.exists():
                return str(p)
    return find_default_font()


def get_system_tools(
    ollama_url: str = DEFAULT_OLLAMA_URL,
    blender_bin: str = DEFAULT_BLENDER_BIN,
    opentoonz_bin: str = DEFAULT_OPENTOONZ_BIN,
    krita_bin: str = DEFAULT_KRITA_BIN,
) -> Dict[str, ToolStatus]:
    """Inspect availability of local production tools without hanging."""
    tools = {
        "ffmpeg": detect_tool("FFmpeg", "ffmpeg", ["-version"]),
        "ffprobe": detect_tool("FFprobe", "ffprobe", ["-version"]),
        "opentoonz": detect_tool("OpenToonz", opentoonz_bin, ["--version"]),
        "krita": detect_tool("Krita", krita_bin, ["--version"]),
        "blender": detect_tool("Blender", blender_bin, ["--version"]),
        "kdenlive": detect_tool("Kdenlive", DEFAULT_KDENLIVE_BIN, ["--version"]),
        "audacity": detect_tool("Audacity", DEFAULT_AUDACITY_BIN, ["--version"]),
        "ollama_cli": detect_tool("Ollama CLI", "ollama", ["--version"]),
    }
    # Check Ollama HTTP API quickly
    ollama_ok = False
    ollama_detail = "Offline (optional)"
    try:
        import requests

        resp = requests.get(f"{ollama_url.rstrip('/')}/api/tags", timeout=1.2)
        if resp.status_code == 200:
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            ollama_ok = True
            ollama_detail = ", ".join(models[:5]) if models else "Running (no models pulled)"
    except Exception:
        pass
    tools["ollama"] = ToolStatus(
        name="Ollama API",
        available=ollama_ok,
        path=ollama_url,
        version="Online" if ollama_ok else "Offline",
        detail=ollama_detail,
    )
    return tools


def get_disk_and_memory_info() -> Dict[str, float]:
    """Return free disk (GB) and memory info (GB) using stdlib only."""
    ensure_base_dirs()
    usage = shutil.disk_usage(str(DATA_ROOT))
    info = {
        "disk_total_gb": round(usage.total / (1024**3), 1),
        "disk_free_gb": round(usage.free / (1024**3), 1),
        "disk_used_pct": round((usage.used / usage.total) * 100, 1) if usage.total else 0.0,
        "ram_total_gb": 0.0,
        "ram_available_gb": 0.0,
        "cpu_count": float(CPU_COUNT),
    }
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            vals = {}
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[0].endswith(":"):
                    vals[parts[0][:-1]] = int(parts[1])
            info["ram_total_gb"] = round(vals.get("MemTotal", 0) / (1024**2), 1)
            info["ram_available_gb"] = round(vals.get("MemAvailable", 0) / (1024**2), 1)
        except Exception:
            pass
    return info
