"""Episode Manager: unlimited original 2D cartoon series, episodes, assignments, and progress."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Optional

from nexora.config import ANIMATION_EXPORT_FPS_OPTIONS, ANIMATION_FORMAT_PRESETS
from nexora.db import db_session, log_history, utc_now
from nexora.services.animation.storage import ensure_episode_dirs, ensure_series_dirs
from nexora.storage import slugify


def create_series(
    title: str,
    channel_id: Optional[int] = None,
    genre: str = "Slapstick Comedy",
    logline: str = "",
    style_bible: str = "",
    default_width: int = 1920,
    default_height: int = 1080,
    default_fps: int = 24,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("Series title is required.")
    series_uid = f"{slugify(clean_title, 'series')[:18]}_{uuid.uuid4().hex[:8]}"
    folder = ensure_series_dirs(series_uid)
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_series (
                series_uid, channel_id, title, genre, logline, style_bible,
                default_width, default_height, default_fps, folder_path, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                series_uid,
                channel_id,
                clean_title,
                genre.strip(),
                logline.strip(),
                style_bible.strip(),
                int(default_width),
                int(default_height),
                int(default_fps),
                str(folder),
                now,
                now,
            ),
        )
        sid = int(cur.lastrowid)
    log_history("animation_series", "series_created", f"Created cartoon series '{clean_title}'", channel_id=channel_id, db_path=db_path)
    return get_series(sid, db_path=db_path)  # type: ignore[return-value]


def list_series(include_archived: bool = False, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "" if include_archived else "WHERE s.status = 'active'"
    sql = f"""
        SELECT s.*, c.name AS channel_name,
               (SELECT COUNT(*) FROM anim_episodes e WHERE e.series_id = s.id) AS episode_count,
               (SELECT COUNT(*) FROM anim_characters ch WHERE ch.series_id = s.id) AS character_count,
               (SELECT COUNT(*) FROM anim_backgrounds bg WHERE bg.series_id = s.id) AS background_count,
               (SELECT COUNT(*) FROM anim_cycles cy WHERE cy.series_id = s.id) AS cycle_count
        FROM anim_series s
        LEFT JOIN channels c ON c.id = s.channel_id
        {where}
        ORDER BY s.id DESC
    """
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute(sql).fetchall()]


def get_series(series_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM anim_series WHERE id = ?", (int(series_id),)).fetchone()
        return dict(row) if row else None


def create_episode(
    series_id: int,
    episode_number: int,
    title: str,
    format_type: str = "horizontal_episode",
    animation_fps: int = 24,
    export_fps: int = 24,
    synopsis: str = "",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    series = get_series(series_id, db_path=db_path)
    if not series:
        raise ValueError("Animation series not found.")
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("Episode title is required.")
    if format_type not in ANIMATION_FORMAT_PRESETS:
        raise ValueError(f"Unsupported animation format: {format_type}")
    if int(animation_fps) not in ANIMATION_EXPORT_FPS_OPTIONS:
        raise ValueError(f"animation_fps must be one of {ANIMATION_EXPORT_FPS_OPTIONS}")
    if int(export_fps) not in ANIMATION_EXPORT_FPS_OPTIONS:
        raise ValueError(f"export_fps must be one of {ANIMATION_EXPORT_FPS_OPTIONS}")

    preset = ANIMATION_FORMAT_PRESETS[format_type]
    folder = ensure_episode_dirs(series["folder_path"], int(episode_number), clean_title)
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_episodes (
                series_id, episode_number, title, format_type, width, height,
                animation_fps, export_fps, synopsis, status, folder_path, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planning', ?, ?, ?, ?)
            """,
            (
                int(series_id),
                int(episode_number),
                clean_title,
                format_type,
                preset["width"],
                preset["height"],
                int(animation_fps),
                int(export_fps),
                synopsis.strip(),
                str(folder),
                notes.strip(),
                now,
                now,
            ),
        )
        ep_id = int(cur.lastrowid)
    log_history(
        "animation_episodes",
        "episode_created",
        f"Created EP{int(episode_number):03d} '{clean_title}' ({preset['width']}x{preset['height']} @ {animation_fps}/{export_fps}fps)",
        channel_id=series.get("channel_id"),
        db_path=db_path,
    )
    return get_episode(ep_id, db_path=db_path)  # type: ignore[return-value]


def list_episodes(series_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "WHERE e.series_id = ?" if series_id is not None else ""
    params = (int(series_id),) if series_id is not None else ()
    sql = f"""
        SELECT e.*, s.title AS series_title, s.channel_id,
               (SELECT COUNT(*) FROM anim_scenes sc WHERE sc.episode_id = e.id) AS scene_count,
               (SELECT COUNT(*) FROM anim_scenes sc WHERE sc.episode_id = e.id AND sc.stage IN ('composited', 'approved')) AS scenes_done,
               (SELECT COALESCE(SUM(sc.duration_frames), 0) FROM anim_scenes sc WHERE sc.episode_id = e.id) AS total_frames,
               (SELECT COUNT(*) FROM anim_episode_characters ec WHERE ec.episode_id = e.id) AS character_count,
               (SELECT COUNT(*) FROM anim_audio_tracks at WHERE at.episode_id = e.id) AS audio_count
        FROM anim_episodes e
        JOIN anim_series s ON s.id = e.series_id
        {where}
        ORDER BY e.series_id DESC, e.episode_number ASC
    """
    with db_session(db_path) as conn:
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    for r in rows:
        total = int(r["scene_count"] or 0)
        done = int(r["scenes_done"] or 0)
        r["progress_pct"] = round((done / total) * 100.0, 1) if total else 0.0
        r["duration_sec"] = round((int(r["total_frames"] or 0)) / max(1, int(r["animation_fps"])), 2)
    return rows


def get_episode(episode_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT e.*, s.title AS series_title, s.folder_path AS series_folder, s.channel_id
            FROM anim_episodes e
            JOIN anim_series s ON s.id = e.series_id
            WHERE e.id = ?
            """,
            (int(episode_id),),
        ).fetchone()
        return dict(row) if row else None


def update_episode(episode_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {"title", "format_type", "width", "height", "animation_fps", "export_fps", "synopsis", "status", "latest_render_path", "approved_render_id", "notes"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_episode(episode_id, db_path=db_path) or {}
    updates["updated_at"] = utc_now()
    clause = ", ".join(f"{k} = ?" for k in updates)
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE anim_episodes SET {clause} WHERE id = ?", [*updates.values(), int(episode_id)])
    return get_episode(episode_id, db_path=db_path) or {}


def assign_character_to_episode(
    episode_id: int,
    character_id: int,
    episode_role: str = "",
    continuity_notes: str = "",
    db_path: Optional[Path] = None,
) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO anim_episode_characters (episode_id, character_id, episode_role, continuity_notes)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(episode_id, character_id) DO UPDATE
            SET episode_role = excluded.episode_role, continuity_notes = excluded.continuity_notes
            """,
            (int(episode_id), int(character_id), episode_role.strip(), continuity_notes.strip()),
        )


def list_episode_characters(episode_id: int, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT c.*, ec.episode_role, ec.continuity_notes AS ep_continuity_notes
            FROM anim_episode_characters ec
            JOIN anim_characters c ON c.id = ec.character_id
            WHERE ec.episode_id = ?
            ORDER BY c.name ASC
            """,
            (int(episode_id),),
        ).fetchall()
        return [dict(r) for r in rows]


def remove_character_from_episode(episode_id: int, character_id: int, db_path: Optional[Path] = None) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            "DELETE FROM anim_episode_characters WHERE episode_id = ? AND character_id = ?",
            (int(episode_id), int(character_id)),
        )
