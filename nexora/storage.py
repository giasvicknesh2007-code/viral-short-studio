"""Non-destructive local file storage helpers for NEXORA."""

from __future__ import annotations

import hashlib
import re
import shutil
from pathlib import Path
from typing import BinaryIO, Union

from nexora.config import CHANNEL_SUBFOLDERS, CHANNELS_ROOT, ensure_base_dirs


def slugify(value: str, fallback: str = "item") -> str:
    """Create a filesystem-safe lowercase slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", (value or "").strip().lower()).strip("_")
    return cleaned[:48] or fallback


def sanitize_filename(name: str, fallback: str = "asset") -> str:
    """Strip unsafe path characters while keeping extension intact."""
    p = Path(name or fallback)
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", p.stem).strip("._-") or fallback
    ext = re.sub(r"[^a-zA-Z0-9.]+", "", p.suffix).lower()
    return f"{stem[:80]}{ext[:12]}"


def ensure_channel_dirs(channel_uid: str) -> Path:
    """Create isolated media and project subdirectories for a single channel."""
    ensure_base_dirs()
    root = (CHANNELS_ROOT / sanitize_filename(channel_uid, "channel")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for sub in CHANNEL_SUBFOLDERS:
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def get_channel_subdir(channel_uid: str, subdir: str) -> Path:
    if subdir not in CHANNEL_SUBFOLDERS:
        raise ValueError(f"Unsupported channel subfolder: {subdir}")
    root = ensure_channel_dirs(channel_uid)
    return root / subdir


def sha256_file(path: Union[str, Path]) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def unique_destination(directory: Path, filename: str) -> Path:
    """Return a non-existing path inside directory, never overwriting user assets."""
    directory.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename)
    candidate = directory / safe_name
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    counter = 2
    while True:
        alt = directory / f"{stem}__v{counter}{suffix}"
        if not alt.exists():
            return alt
        counter += 1


def save_bytes_nondestructive(directory: Path, filename: str, data: bytes) -> tuple[Path, str, bool]:
    """Save bytes without overwriting any existing file.

    Returns ``(saved_path, sha256_hex, deduplicated)``.
    If an identical file (same SHA-256) already exists in ``directory``,
    returns its path without duplicating disk usage.
    """
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    safe_name = sanitize_filename(filename)
    candidate = directory / safe_name
    if candidate.exists() and candidate.is_file() and sha256_file(candidate) == digest:
        return candidate.resolve(), digest, True
    dest = unique_destination(directory, safe_name)
    with open(dest, "wb") as f:
        f.write(data)
    return dest.resolve(), digest, False


def copy_file_nondestructive(src: Union[str, Path], directory: Path, target_name: str | None = None) -> tuple[Path, str, bool]:
    """Copy a local file into ``directory`` without modifying the source or overwriting targets."""
    src_path = Path(src).expanduser().resolve()
    if not src_path.exists() or not src_path.is_file():
        raise FileNotFoundError(f"Source file not found: {src_path}")
    directory.mkdir(parents=True, exist_ok=True)
    digest = sha256_file(src_path)
    name = sanitize_filename(target_name or src_path.name)
    candidate = directory / name
    if candidate.exists() and candidate.is_file() and sha256_file(candidate) == digest:
        return candidate.resolve(), digest, True
    dest = unique_destination(directory, name)
    shutil.copy2(src_path, dest)
    return dest.resolve(), digest, False


def save_stream_nondestructive(directory: Path, filename: str, stream: BinaryIO) -> tuple[Path, str, bool]:
    return save_bytes_nondestructive(directory, filename, stream.read())


def write_text_versioned(directory: Path, filename: str, content: str) -> Path:
    """Write a generated text file (script, SRT, XML, manifest) without clobbering existing files."""
    dest = unique_destination(directory, filename)
    dest.write_text(content, encoding="utf-8")
    return dest.resolve()


def dir_size_bytes(path: Union[str, Path]) -> int:
    root = Path(path)
    if not root.exists():
        return 0
    total = 0
    for item in root.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total
