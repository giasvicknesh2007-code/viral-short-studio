"""Shorts (9:16) and Long-form (16:9) Project Manager + Media Synchronization."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Optional

from nexora.config import (
    DEFAULT_CRF,
    DEFAULT_TARGET_LUFS,
    DEFAULT_X264_PRESET,
    FORMAT_PRESETS,
    PROJECT_STATUSES,
    SUPPORTED_FPS,
    X264_PRESETS,
)
from nexora.db import db_session, log_history, utc_now
from nexora.services.channels import get_channel
from nexora.services.scripts import add_scene, list_scenes, recalculate_scene_timings
from nexora.storage import slugify


def create_project(
    channel_id: int,
    title: str,
    format_type: str = "shorts",
    script_id: Optional[int] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    fps: Optional[int] = None,
    target_duration_sec: Optional[float] = None,
    x264_preset: str = DEFAULT_X264_PRESET,
    crf: int = DEFAULT_CRF,
    target_lufs: float = DEFAULT_TARGET_LUFS,
    burn_subtitles: bool = True,
    include_watermark: bool = False,
    notes: str = "",
    copy_script_scenes: bool = True,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("Project title is required.")
    if format_type not in FORMAT_PRESETS:
        raise ValueError(f"Unsupported format_type: {format_type}")
    ch = get_channel(channel_id, db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    preset = FORMAT_PRESETS[format_type]
    if width is None:
        width = ch["shorts_width"] if format_type == "shorts" else ch["long_width"]
    if height is None:
        height = ch["shorts_height"] if format_type == "shorts" else ch["long_height"]
    if fps is None:
        fps = ch["default_fps"] or preset["fps"]
    if target_duration_sec is None:
        target_duration_sec = ch["default_duration_shorts"] if format_type == "shorts" else ch["default_duration_long"]
    if int(fps) not in SUPPORTED_FPS:
        raise ValueError(f"FPS must be one of {SUPPORTED_FPS}")
    if x264_preset not in X264_PRESETS:
        x264_preset = DEFAULT_X264_PRESET

    project_uid = f"{slugify(clean_title, 'proj')[:20]}_{uuid.uuid4().hex[:8]}"
    now = utc_now()

    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO projects (
                project_uid, channel_id, script_id, title, format_type,
                width, height, fps, target_duration_sec, actual_duration_sec,
                video_codec, audio_codec, x264_preset, crf, target_lufs,
                burn_subtitles, include_watermark, status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, 'libx264', 'aac', ?, ?, ?, ?, ?, 'draft', ?, ?, ?)
            """,
            (
                project_uid,
                int(channel_id),
                int(script_id) if script_id is not None else None,
                clean_title,
                format_type,
                int(width),
                int(height),
                int(fps),
                float(max(5.0, target_duration_sec)),
                x264_preset,
                int(max(16, min(32, crf))),
                float(target_lufs),
                1 if burn_subtitles else 0,
                1 if include_watermark else 0,
                notes.strip(),
                now,
                now,
            ),
        )
        project_id = int(cur.lastrowid)

    # Clone script scenes into the project timeline if available
    if script_id is not None and copy_script_scenes:
        script_scenes = list_scenes(script_id=script_id, db_path=db_path)
        for sc in script_scenes:
            add_scene(
                channel_id=channel_id,
                script_id=script_id,
                project_id=project_id,
                scene_order=sc["scene_order"],
                title=sc["title"],
                narration=sc["narration"],
                visual_prompt=sc["visual_prompt"],
                on_screen_text=sc["on_screen_text"],
                duration_sec=sc["duration_sec"],
                camera_motion=sc["camera_motion"],
                transition=sc["transition"],
                mood=sc["mood"],
                sfx_cue=sc["sfx_cue"],
                image_media_id=sc["image_media_id"],
                audio_media_id=sc["audio_media_id"],
                video_media_id=sc["video_media_id"],
                audio_volume=sc["audio_volume"],
                pause_after_sec=sc["pause_after_sec"],
                db_path=db_path,
            )

    log_history(
        module="projects",
        action="project_created",
        details=f"Created {format_type} project '{clean_title}' ({width}x{height} @ {fps}fps)",
        channel_id=channel_id,
        project_id=project_id,
        db_path=db_path,
    )
    return get_project(project_id, db_path=db_path)  # type: ignore[return-value]


def list_projects(
    channel_id: Optional[int] = None,
    format_type: Optional[str] = None,
    status: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if channel_id is not None:
        clauses.append("p.channel_id = ?")
        params.append(int(channel_id))
    if format_type:
        clauses.append("p.format_type = ?")
        params.append(format_type)
    if status:
        clauses.append("p.status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT p.*,
               c.name AS channel_name,
               c.language AS channel_language,
               c.channel_uid AS channel_uid,
               (SELECT COUNT(*) FROM scenes sc WHERE sc.project_id = p.id) AS scene_count,
               (SELECT COUNT(*) FROM render_jobs rj WHERE rj.project_id = p.id) AS render_count,
               (SELECT COUNT(*) FROM exports ex WHERE ex.project_id = p.id) AS export_count
        FROM projects p
        JOIN channels c ON c.id = p.channel_id
        {where}
        ORDER BY p.id DESC
    """
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def get_project(project_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT p.*, c.name AS channel_name, c.language AS channel_language,
                   c.channel_uid AS channel_uid, c.folder_path AS channel_folder
            FROM projects p
            JOIN channels c ON c.id = p.channel_id
            WHERE p.id = ?
            """,
            (int(project_id),),
        ).fetchone()
        return dict(row) if row else None


def update_project(project_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {
        "title",
        "script_id",
        "width",
        "height",
        "fps",
        "target_duration_sec",
        "x264_preset",
        "crf",
        "target_lufs",
        "music_media_id",
        "music_volume",
        "burn_subtitles",
        "include_watermark",
        "status",
        "approved_render_id",
        "latest_render_path",
        "kdenlive_project_path",
        "audacity_export_path",
        "notes",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_project(project_id, db_path=db_path) or {}
    if "status" in updates and updates["status"] not in PROJECT_STATUSES:
        raise ValueError(f"Unsupported status: {updates['status']}")
    updates["updated_at"] = utc_now()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE projects SET {set_clause} WHERE id = ?", [*updates.values(), int(project_id)])
    return get_project(project_id, db_path=db_path) or {}


def sync_scene_durations_to_audio(project_id: int, db_path: Optional[Path] = None) -> dict[str, Any]:
    """Automatically synchronize each scene's duration to its attached voiceover audio length."""
    scenes = list_scenes(project_id=project_id, db_path=db_path)
    synced = 0
    with db_session(db_path) as conn:
        for sc in scenes:
            audio_dur = float(sc.get("audio_duration") or 0.0)
            if audio_dur > 0.25:
                conn.execute(
                    "UPDATE scenes SET duration_sec = ?, updated_at = ? WHERE id = ?",
                    (round(audio_dur, 3), utc_now(), sc["id"]),
                )
                synced += 1
    total = recalculate_scene_timings(project_id=project_id, db_path=db_path)
    proj = get_project(project_id, db_path=db_path)
    if proj:
        log_history(
            module="assembly",
            action="audio_sync",
            details=f"Synced {synced}/{len(scenes)} scene durations to audio (total {total:.2f}s)",
            channel_id=proj["channel_id"],
            project_id=project_id,
            db_path=db_path,
        )
    return {"synced_scenes": synced, "total_scenes": len(scenes), "total_duration_sec": total}
