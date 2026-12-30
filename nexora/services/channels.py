"""Unlimited Channel Manager, Branding Manager, and Character Identity Refs."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Optional

from nexora.config import FORMAT_PRESETS, SUPPORTED_FPS
from nexora.db import db_session, log_history, utc_now
from nexora.storage import (
    dir_size_bytes,
    ensure_channel_dirs,
    get_channel_subdir,
    save_bytes_nondestructive,
    slugify,
)


def _generate_channel_uid(name: str) -> str:
    prefix = slugify(name, "ch")[:18]
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def create_channel(
    name: str,
    language: str = "en",
    niche: str = "",
    handle: str = "",
    description: str = "",
    default_format: str = "shorts",
    shorts_width: int = 1080,
    shorts_height: int = 1920,
    long_width: int = 1920,
    long_height: int = 1080,
    default_fps: int = 30,
    default_duration_shorts: float = 35.0,
    default_duration_long: float = 300.0,
    voice_preference: str = "",
    channel_uid: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Create an isolated YouTube channel profile with its own folder tree and branding record."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Channel name is required.")
    if default_format not in FORMAT_PRESETS:
        raise ValueError(f"Unsupported format: {default_format}")
    if default_fps not in SUPPORTED_FPS:
        raise ValueError(f"FPS must be one of {SUPPORTED_FPS}")
    if shorts_width <= 0 or shorts_height <= 0 or long_width <= 0 or long_height <= 0:
        raise ValueError("Resolutions must be positive integers.")

    uid = slugify(channel_uid, "") if channel_uid else _generate_channel_uid(clean_name)
    if not uid:
        uid = _generate_channel_uid(clean_name)
    folder_path = ensure_channel_dirs(uid)
    now = utc_now()

    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO channels (
                channel_uid, name, handle, language, niche, description, default_format,
                shorts_width, shorts_height, long_width, long_height, default_fps,
                default_duration_shorts, default_duration_long, voice_preference,
                folder_path, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                uid,
                clean_name,
                (handle or "").strip(),
                (language or "en").strip(),
                (niche or "").strip(),
                (description or "").strip(),
                default_format,
                int(shorts_width),
                int(shorts_height),
                int(long_width),
                int(long_height),
                int(default_fps),
                float(max(5.0, default_duration_shorts)),
                float(max(15.0, default_duration_long)),
                (voice_preference or "").strip(),
                str(folder_path),
                now,
                now,
            ),
        )
        channel_id = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO channel_branding (channel_id, updated_at) VALUES (?, ?)",
            (channel_id, now),
        )

    log_history(
        module="channels",
        action="channel_created",
        details=f"Created channel '{clean_name}' ({uid})",
        channel_id=channel_id,
        db_path=db_path,
    )
    return get_channel(channel_id, db_path=db_path)  # type: ignore[return-value]


def list_channels(include_archived: bool = False, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "" if include_archived else "WHERE c.status = 'active'"
    sql = f"""
        SELECT
            c.*,
            b.primary_color, b.secondary_color, b.accent_color, b.background_color,
            b.font_family, b.logo_path, b.banner_path, b.watermark_path,
            b.caption_style, b.caption_position, b.watermark_opacity,
            (SELECT COUNT(*) FROM projects p WHERE p.channel_id = c.id) AS project_count,
            (SELECT COUNT(*) FROM projects p WHERE p.channel_id = c.id AND p.format_type = 'shorts') AS shorts_count,
            (SELECT COUNT(*) FROM projects p WHERE p.channel_id = c.id AND p.format_type = 'long_form') AS long_count,
            (SELECT COUNT(*) FROM media_assets m WHERE m.channel_id = c.id) AS media_count,
            (SELECT COUNT(*) FROM scripts s WHERE s.channel_id = c.id) AS script_count,
            (SELECT COUNT(*) FROM character_refs cr WHERE cr.channel_id = c.id) AS character_count
        FROM channels c
        LEFT JOIN channel_branding b ON b.channel_id = c.id
        {where}
        ORDER BY c.id DESC
    """
    with db_session(db_path) as conn:
        rows = conn.execute(sql).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["disk_usage_mb"] = round(dir_size_bytes(item["folder_path"]) / (1024**2), 2)
            results.append(item)
        return results


def get_channel(channel_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT c.*,
                   b.primary_color, b.secondary_color, b.accent_color, b.background_color,
                   b.font_family, b.logo_path, b.banner_path, b.watermark_path,
                   b.intro_path, b.outro_path, b.caption_style, b.caption_position,
                   b.tone_guidelines, b.watermark_opacity
            FROM channels c
            LEFT JOIN channel_branding b ON b.channel_id = c.id
            WHERE c.id = ?
            """,
            (int(channel_id),),
        ).fetchone()
        return dict(row) if row else None


def update_channel(channel_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {
        "name",
        "handle",
        "language",
        "niche",
        "description",
        "default_format",
        "shorts_width",
        "shorts_height",
        "long_width",
        "long_height",
        "default_fps",
        "default_duration_shorts",
        "default_duration_long",
        "voice_preference",
        "status",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        existing = get_channel(channel_id, db_path=db_path)
        if not existing:
            raise ValueError(f"Channel {channel_id} not found.")
        return existing
    if "name" in updates and not str(updates["name"]).strip():
        raise ValueError("Channel name cannot be empty.")
    if "default_format" in updates and updates["default_format"] not in FORMAT_PRESETS:
        raise ValueError("Invalid default_format.")
    if "default_fps" in updates and int(updates["default_fps"]) not in SUPPORTED_FPS:
        raise ValueError(f"FPS must be one of {SUPPORTED_FPS}")
    updates["updated_at"] = utc_now()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    params = [*updates.values(), int(channel_id)]
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE channels SET {set_clause} WHERE id = ?", params)
    log_history(
        module="channels",
        action="channel_updated",
        details=f"Updated fields: {', '.join(k for k in updates if k != 'updated_at')}",
        channel_id=channel_id,
        db_path=db_path,
    )
    updated = get_channel(channel_id, db_path=db_path)
    if not updated:
        raise ValueError(f"Channel {channel_id} not found.")
    return updated


def update_branding(channel_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {
        "primary_color",
        "secondary_color",
        "accent_color",
        "background_color",
        "font_family",
        "logo_path",
        "banner_path",
        "watermark_path",
        "intro_path",
        "outro_path",
        "caption_style",
        "caption_position",
        "tone_guidelines",
        "watermark_opacity",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_branding(channel_id, db_path=db_path)
    updates["updated_at"] = utc_now()
    with db_session(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO channel_branding (channel_id, updated_at) VALUES (?, ?)",
            (int(channel_id), updates["updated_at"]),
        )
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE channel_branding SET {set_clause} WHERE channel_id = ?",
            [*updates.values(), int(channel_id)],
        )
    log_history(
        module="branding",
        action="branding_updated",
        details=f"Updated branding: {', '.join(k for k in updates if k != 'updated_at')}",
        channel_id=channel_id,
        db_path=db_path,
    )
    return get_branding(channel_id, db_path=db_path)


def get_branding(channel_id: int, db_path: Optional[Path] = None) -> dict[str, Any]:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM channel_branding WHERE channel_id = ?", (int(channel_id),)).fetchone()
        return dict(row) if row else {}


def save_branding_asset(
    channel_id: int,
    slot: str,
    filename: str,
    data: bytes,
    db_path: Optional[Path] = None,
) -> Path:
    """Save logo, banner, watermark, intro, or outro non-destructively inside channel branding folder."""
    slot_map = {
        "logo": "logo_path",
        "banner": "banner_path",
        "watermark": "watermark_path",
        "intro": "intro_path",
        "outro": "outro_path",
    }
    if slot not in slot_map:
        raise ValueError(f"Unsupported branding slot: {slot}")
    ch = get_channel(channel_id, db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    branding_dir = get_channel_subdir(ch["channel_uid"], "branding")
    saved_path, _digest, _dedup = save_bytes_nondestructive(branding_dir, f"{slot}_{filename}", data)
    update_branding(channel_id, db_path=db_path, **{slot_map[slot]: str(saved_path)})
    return saved_path


def add_character_ref(
    channel_id: int,
    name: str,
    role: str = "",
    description: str = "",
    visual_anchor: str = "",
    voice_notes: str = "",
    image_filename: Optional[str] = None,
    image_bytes: Optional[bytes] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Character name is required.")
    ch = get_channel(channel_id, db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    ref_path = ""
    if image_filename and image_bytes:
        char_dir = get_channel_subdir(ch["channel_uid"], "characters")
        saved, _digest, _dedup = save_bytes_nondestructive(char_dir, image_filename, image_bytes)
        ref_path = str(saved)
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO character_refs (
                channel_id, name, role, description, visual_anchor, voice_notes,
                reference_image_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (int(channel_id), clean_name, role.strip(), description.strip(), visual_anchor.strip(), voice_notes.strip(), ref_path, now),
        )
        char_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM character_refs WHERE id = ?", (char_id,)).fetchone()
    log_history(
        module="branding",
        action="character_ref_added",
        details=f"Added character reference '{clean_name}'",
        channel_id=channel_id,
        db_path=db_path,
    )
    return dict(row)


def list_character_refs(channel_id: int, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM character_refs WHERE channel_id = ? ORDER BY id DESC",
            (int(channel_id),),
        ).fetchall()
        return [dict(r) for r in rows]


def delete_character_ref(char_id: int, db_path: Optional[Path] = None) -> None:
    """Remove character reference record while keeping the image file safe on disk."""
    with db_session(db_path) as conn:
        conn.execute("DELETE FROM character_refs WHERE id = ?", (int(char_id),))
