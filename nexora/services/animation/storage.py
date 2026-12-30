"""Isolated non-destructive folder helpers for NEXORA 2D Animation Studio."""

from __future__ import annotations

from pathlib import Path

from nexora import config
from nexora.storage import sanitize_filename, slugify


def ensure_series_dirs(series_uid: str) -> Path:
    config.ensure_base_dirs()
    root = (config.ANIMATION_SERIES_ROOT / sanitize_filename(series_uid, "series")).resolve()
    for sub in ("characters", "backgrounds", "episodes", "cycles", "backups", "shared_audio"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def ensure_character_dirs(series_folder: str | Path, char_name: str) -> Path:
    root = Path(series_folder).resolve() / "characters" / slugify(char_name, "character")
    for sub in ("views", "expressions", "poses", "props", "krita", "refs"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def ensure_background_dirs(series_folder: str | Path, bg_name: str) -> Path:
    root = Path(series_folder).resolve() / "backgrounds" / slugify(bg_name, "background")
    for sub in ("layers", "krita"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def ensure_episode_dirs(series_folder: str | Path, episode_number: int, title: str) -> Path:
    ep_slug = f"ep_{int(episode_number):03d}_{slugify(title, 'episode')[:32]}"
    root = Path(series_folder).resolve() / "episodes" / ep_slug
    for sub in (
        "storyboards",
        "opentoonz/scenes",
        "opentoonz/drawings",
        "opentoonz/inputs",
        "opentoonz/extras",
        "opentoonz/outputs",
        "opentoonz/palettes",
        "opentoonz/sandbox",
        "krita",
        "blender_fx",
        "sequences",
        "audio",
        "scene_renders",
        "episode_renders",
        "backups",
    ):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root
