"""Media Library, Image Asset Manager, and Voice/Audio Manager with ffprobe metadata."""

from __future__ import annotations

import json
import mimetypes
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional, Union

from PIL import Image

from nexora.config import AUDIO_EXTENSIONS, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from nexora.db import db_session, log_history, utc_now
from nexora.services.channels import get_channel
from nexora.storage import copy_file_nondestructive, get_channel_subdir, save_bytes_nondestructive

ASSET_SUBFOLDER_MAP = {
    "image": "images",
    "audio_voice": "audio",
    "audio_music": "music",
    "audio_sfx": "sfx",
    "video": "renders",
    "blender_render": "blender",
    "logo": "branding",
    "character_ref": "characters",
    "other": "images",
}


def infer_asset_type(filename: str, fallback: str = "other") -> str:
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in AUDIO_EXTENSIONS:
        return "audio_voice"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    return fallback


def probe_media_file(file_path: Union[str, Path]) -> dict[str, Any]:
    """Extract resolution, duration, sample rate, channels, and codec safely."""
    path = Path(file_path)
    meta: dict[str, Any] = {
        "file_size_bytes": path.stat().st_size if path.exists() else 0,
        "mime_type": mimetypes.guess_type(str(path))[0] or "application/octet-stream",
        "width": 0,
        "height": 0,
        "duration_sec": 0.0,
        "sample_rate": 0,
        "audio_channels": 0,
        "codec": "",
    }
    if not path.exists():
        return meta

    ext = path.suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        try:
            with Image.open(path) as img:
                meta["width"], meta["height"] = img.size
                meta["codec"] = (img.format or ext.lstrip(".")).lower()
        except Exception:
            pass
        return meta

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return meta
    try:
        res = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            payload = json.loads(res.stdout)
            fmt = payload.get("format", {})
            meta["duration_sec"] = round(float(fmt.get("duration", 0.0) or 0.0), 3)
            for stream in payload.get("streams", []):
                ctype = stream.get("codec_type")
                if ctype == "video" and not meta["width"]:
                    meta["width"] = int(stream.get("width", 0) or 0)
                    meta["height"] = int(stream.get("height", 0) or 0)
                    meta["codec"] = stream.get("codec_name", "")
                elif ctype == "audio" and not meta["sample_rate"]:
                    meta["sample_rate"] = int(stream.get("sample_rate", 0) or 0)
                    meta["audio_channels"] = int(stream.get("channels", 0) or 0)
                    if not meta["codec"]:
                        meta["codec"] = stream.get("codec_name", "")
    except Exception:
        pass
    return meta


def _register_media_row(
    channel_id: int,
    asset_type: str,
    saved_path: Path,
    original_filename: str,
    digest: str,
    title: str = "",
    tags: str = "",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    with db_session(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM media_assets WHERE file_path = ?",
            (str(saved_path),),
        ).fetchone()
        if existing:
            return dict(existing)

    meta = probe_media_file(saved_path)
    clean_title = (title or Path(original_filename).stem).strip() or saved_path.stem
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO media_assets (
                channel_id, asset_type, title, original_filename, file_path, sha256,
                mime_type, file_size_bytes, width, height, duration_sec,
                sample_rate, audio_channels, codec, tags, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(channel_id),
                asset_type,
                clean_title,
                original_filename,
                str(saved_path),
                digest,
                meta["mime_type"],
                meta["file_size_bytes"],
                meta["width"],
                meta["height"],
                meta["duration_sec"],
                meta["sample_rate"],
                meta["audio_channels"],
                meta["codec"],
                tags.strip(),
                notes.strip(),
                now,
            ),
        )
        asset_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()

    log_history(
        module="media",
        action="asset_imported",
        details=f"Imported {asset_type}: {original_filename}",
        channel_id=channel_id,
        db_path=db_path,
    )
    return dict(row)


def import_media_bytes(
    channel_id: int,
    filename: str,
    data: bytes,
    asset_type: Optional[str] = None,
    title: str = "",
    tags: str = "",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Save uploaded bytes non-destructively into the channel's isolated folder and index it."""
    if not data:
        raise ValueError("Cannot import empty file.")
    ch = get_channel(channel_id, db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    resolved_type = asset_type or infer_asset_type(filename)
    if resolved_type not in ASSET_SUBFOLDER_MAP:
        raise ValueError(f"Unsupported asset_type: {resolved_type}")
    target_dir = get_channel_subdir(ch["channel_uid"], ASSET_SUBFOLDER_MAP[resolved_type])
    saved_path, digest, _dedup = save_bytes_nondestructive(target_dir, filename, data)
    return _register_media_row(
        channel_id=channel_id,
        asset_type=resolved_type,
        saved_path=saved_path,
        original_filename=filename,
        digest=digest,
        title=title,
        tags=tags,
        notes=notes,
        db_path=db_path,
    )


def import_media_from_path(
    channel_id: int,
    src_path: Union[str, Path],
    asset_type: Optional[str] = None,
    title: str = "",
    tags: str = "",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Copy a local file non-destructively into the channel's media folder and index it."""
    src = Path(src_path).expanduser().resolve()
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"File not found: {src}")
    ch = get_channel(channel_id, db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    resolved_type = asset_type or infer_asset_type(src.name)
    if resolved_type not in ASSET_SUBFOLDER_MAP:
        raise ValueError(f"Unsupported asset_type: {resolved_type}")
    target_dir = get_channel_subdir(ch["channel_uid"], ASSET_SUBFOLDER_MAP[resolved_type])
    saved_path, digest, _dedup = copy_file_nondestructive(src, target_dir)
    return _register_media_row(
        channel_id=channel_id,
        asset_type=resolved_type,
        saved_path=saved_path,
        original_filename=src.name,
        digest=digest,
        title=title,
        tags=tags,
        notes=notes,
        db_path=db_path,
    )


def list_media(
    channel_id: Optional[int] = None,
    asset_types: Optional[list[str]] = None,
    search: str = "",
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if channel_id is not None:
        clauses.append("m.channel_id = ?")
        params.append(int(channel_id))
    if asset_types:
        placeholders = ",".join("?" for _ in asset_types)
        clauses.append(f"m.asset_type IN ({placeholders})")
        params.extend(asset_types)
    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(m.title LIKE ? OR m.original_filename LIKE ? OR m.tags LIKE ?)")
        params.extend([like, like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT m.*, c.name AS channel_name
        FROM media_assets m
        JOIN channels c ON c.id = m.channel_id
        {where}
        ORDER BY m.id DESC
    """
    with db_session(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        results = []
        for r in rows:
            item = dict(r)
            item["exists_on_disk"] = Path(item["file_path"]).exists()
            results.append(item)
        return results


def get_media(media_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (int(media_id),)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["exists_on_disk"] = Path(item["file_path"]).exists()
        return item


def update_media_metadata(media_id: int, title: str, tags: str = "", notes: str = "", db_path: Optional[Path] = None) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            "UPDATE media_assets SET title = ?, tags = ?, notes = ? WHERE id = ?",
            (title.strip(), tags.strip(), notes.strip(), int(media_id)),
        )


def remove_media_record(media_id: int, db_path: Optional[Path] = None) -> None:
    """Unregister asset from SQLite without deleting the user's file from disk."""
    with db_session(db_path) as conn:
        row = conn.execute("SELECT channel_id, original_filename FROM media_assets WHERE id = ?", (int(media_id),)).fetchone()
        if row:
            conn.execute("DELETE FROM media_assets WHERE id = ?", (int(media_id),))
            log_history(
                module="media",
                action="asset_unlinked",
                details=f"Removed DB index for {row['original_filename']} (file kept safe on disk)",
                channel_id=row["channel_id"],
                db_path=db_path,
            )


def generate_placeholder_image(
    channel_id: int,
    title: str,
    width: int = 1080,
    height: int = 1920,
    bg_hex: str = "#111827",
    accent_hex: str = "#6366F1",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Create a clean local PNG slate/storyboard image for fast offline prototyping."""
    import io
    from PIL import ImageDraw, ImageFont
    from nexora.config import find_default_font
    from nexora.storage import slugify

    img = Image.new("RGB", (width, height), bg_hex)
    draw = ImageDraw.Draw(img)
    # Subtle geometric gradient bands
    r1, g1, b1 = int(bg_hex[1:3], 16), int(bg_hex[3:5], 16), int(bg_hex[5:7], 16)
    r2, g2, b2 = int(accent_hex[1:3], 16), int(accent_hex[3:5], 16), int(accent_hex[5:7], 16)
    step = max(4, height // 120)
    for y in range(0, height, step):
        t = y / max(1, height)
        c = (
            int(r1 * (1 - t * 0.45) + r2 * (t * 0.45)),
            int(g1 * (1 - t * 0.45) + g2 * (t * 0.45)),
            int(b1 * (1 - t * 0.45) + b2 * (t * 0.45)),
        )
        draw.rectangle([0, y, width, y + step], fill=c)

    border = max(12, width // 55)
    draw.rectangle([border, border, width - border, height - border], outline=accent_hex, width=4)

    font_path = find_default_font()
    title_size = max(36, width // 16)
    sub_size = max(20, width // 36)
    font_title = ImageFont.truetype(font_path, title_size) if font_path else ImageFont.load_default()
    font_sub = ImageFont.truetype(font_path, sub_size) if font_path else ImageFont.load_default()

    words = (title or "SCENE").split()
    lines, cur = [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if len(test) > 18 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = test
    if cur:
        lines.append(cur)

    total_h = len(lines) * (title_size + 14)
    y_pos = (height - total_h) // 2
    for line in lines[:6]:
        bbox = draw.textbbox((0, 0), line, font=font_title)
        tw = bbox[2] - bbox[0]
        draw.text(((width - tw) // 2, y_pos), line, fill="#F8FAFC", font=font_title)
        y_pos += title_size + 14

    label = f"NEXORA STORYBOARD  •  {width}x{height}"
    bbox = draw.textbbox((0, 0), label, font=font_sub)
    lw = bbox[2] - bbox[0]
    draw.text(((width - lw) // 2, height - border * 3 - sub_size), label, fill="#CBD5E1", font=font_sub)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    fname = f"card_{slugify(title, 'scene')}_{width}x{height}.png"
    return import_media_bytes(
        channel_id=channel_id,
        filename=fname,
        data=buf.getvalue(),
        asset_type="image",
        title=title,
        tags="storyboard,placeholder",
        db_path=db_path,
    )
