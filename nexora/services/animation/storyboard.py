"""Storyboard Studio: scenes, shot numbering, camera angles, action/comedy beats, dialogue & SFX cues."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

from nexora.config import ANIMATION_STAGES, CAMERA_ANGLES, find_default_font
from nexora.db import db_session, log_history, utc_now
from nexora.services.animation.series import get_episode
from nexora.storage import save_bytes_nondestructive, slugify


def create_anim_scene(
    episode_id: int,
    scene_number: int,
    shot_number: str = "1A",
    title: str = "",
    camera_angle: str = "wide_shot",
    camera_move: str = "static",
    action_description: str = "",
    comedy_beat: str = "",
    dialogue: str = "",
    sound_cues: str = "",
    duration_frames: int = 72,
    fps: Optional[int] = None,
    background_id: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    ep = get_episode(episode_id, db_path=db_path)
    if not ep:
        raise ValueError("Episode not found.")
    angle = camera_angle if camera_angle in CAMERA_ANGLES else "wide_shot"
    scene_fps = int(fps or ep["animation_fps"])
    seq_dir = Path(ep["folder_path"]) / "sequences" / f"sc_{int(scene_number):03d}_{slugify(shot_number, 'shot')}"
    seq_dir.mkdir(parents=True, exist_ok=True)
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_scenes (
                episode_id, scene_number, shot_number, title, camera_angle, camera_move,
                action_description, comedy_beat, dialogue, sound_cues, duration_frames, fps,
                background_id, sequence_dir, stage, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'storyboard', ?, ?)
            """,
            (
                int(episode_id),
                int(scene_number),
                (shot_number or f"{scene_number}A").strip(),
                (title or f"Scene {scene_number} Shot {shot_number}").strip(),
                angle,
                camera_move.strip(),
                action_description.strip(),
                comedy_beat.strip(),
                dialogue.strip(),
                sound_cues.strip(),
                max(1, int(duration_frames)),
                scene_fps,
                background_id,
                str(seq_dir),
                now,
                now,
            ),
        )
        sid = int(cur.lastrowid)
    log_history("storyboard_studio", "scene_created", f"Created scene {scene_number} ({shot_number}) in EP{ep['episode_number']:03d}", channel_id=ep.get("channel_id"), db_path=db_path)
    return get_anim_scene(sid, db_path=db_path)  # type: ignore[return-value]


def get_anim_scene(scene_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT sc.*, b.name AS background_name, b.bg_layer_path, b.mg_layer_path, b.fg_layer_path, b.fx_layer_path,
                   e.title AS episode_title, e.episode_number, e.series_id, e.width AS ep_width, e.height AS ep_height,
                   e.animation_fps AS ep_anim_fps, e.export_fps AS ep_export_fps, e.folder_path AS ep_folder
            FROM anim_scenes sc
            LEFT JOIN anim_backgrounds b ON b.id = sc.background_id
            JOIN anim_episodes e ON e.id = sc.episode_id
            WHERE sc.id = ?
            """,
            (int(scene_id),),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["duration_sec"] = round(int(item["duration_frames"]) / max(1, int(item["fps"])), 2)
    return item


def list_anim_scenes(episode_id: int, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sc.*, b.name AS background_name,
                       (SELECT COUNT(*) FROM anim_scene_characters asc2 WHERE asc2.scene_id = sc.id) AS cast_count
                FROM anim_scenes sc
                LEFT JOIN anim_backgrounds b ON b.id = sc.background_id
                WHERE sc.episode_id = ?
                ORDER BY sc.scene_number ASC, sc.shot_number ASC, sc.id ASC
                """,
                (int(episode_id),),
            ).fetchall()
        ]
    for r in rows:
        r["duration_sec"] = round(int(r["duration_frames"]) / max(1, int(r["fps"])), 2)
    return rows


def update_anim_scene(scene_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {
        "scene_number",
        "shot_number",
        "title",
        "camera_angle",
        "camera_move",
        "action_description",
        "comedy_beat",
        "dialogue",
        "sound_cues",
        "duration_frames",
        "fps",
        "background_id",
        "storyboard_image_path",
        "opentoonz_scene_path",
        "krita_file_path",
        "blender_fx_script_path",
        "stage",
        "render_cache_path",
        "render_cache_hash",
        "last_rendered_at",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if "stage" in updates and updates["stage"] not in ANIMATION_STAGES:
        raise ValueError(f"Invalid stage: {updates['stage']}")
    if not updates:
        return get_anim_scene(scene_id, db_path=db_path) or {}
    updates["updated_at"] = utc_now()
    clause = ", ".join(f"{k} = ?" for k in updates)
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE anim_scenes SET {clause} WHERE id = ?", [*updates.values(), int(scene_id)])
    return get_anim_scene(scene_id, db_path=db_path) or {}


def assign_character_to_scene(scene_id: int, character_id: int, expression: str = "neutral", action_note: str = "", db_path: Optional[Path] = None) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO anim_scene_characters (scene_id, character_id, expression, action_note)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(scene_id, character_id) DO UPDATE
            SET expression = excluded.expression, action_note = excluded.action_note
            """,
            (int(scene_id), int(character_id), expression.strip(), action_note.strip()),
        )


def list_scene_characters(scene_id: int, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        return [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.id, c.name, c.role, sc.expression, sc.action_note
                FROM anim_scene_characters sc
                JOIN anim_characters c ON c.id = sc.character_id
                WHERE sc.scene_id = ?
                ORDER BY c.name ASC
                """,
                (int(scene_id),),
            ).fetchall()
        ]


def save_storyboard_image(scene_id: int, filename: str, data: bytes, db_path: Optional[Path] = None) -> Path:
    sc = get_anim_scene(scene_id, db_path=db_path)
    if not sc:
        raise ValueError("Scene not found.")
    sb_dir = Path(sc["ep_folder"]) / "storyboards"
    saved_path, _digest, _dedup = save_bytes_nondestructive(sb_dir, f"sc{sc['scene_number']:03d}_{slugify(sc['shot_number'])}_{filename}", data)
    update_anim_scene(scene_id, storyboard_image_path=str(saved_path), db_path=db_path)
    return saved_path


def generate_storyboard_panel(scene_id: int, db_path: Optional[Path] = None) -> Path:
    """Create a clean animatic storyboard panel PNG with shot metadata and action text."""
    sc = get_anim_scene(scene_id, db_path=db_path)
    if not sc:
        raise ValueError("Scene not found.")
    w, h = int(sc["ep_width"]), int(sc["ep_height"])
    img = Image.new("RGB", (w, h), "#FAF9F6")
    draw = ImageDraw.Draw(img)
    font_path = find_default_font()
    f_hdr = ImageFont.truetype(font_path, max(24, h // 32)) if font_path else ImageFont.load_default()
    f_body = ImageFont.truetype(font_path, max(20, h // 42)) if font_path else ImageFont.load_default()

    # Frame border & safe guides
    pad = max(24, min(w, h) // 24)
    draw.rectangle([pad, pad, w - pad, h - pad], outline="#0F172A", width=6)
    draw.rectangle([pad, pad, w - pad, pad + int(h * 0.1)], fill="#0F172A")
    draw.text((pad + 20, pad + 18), f"SC {sc['scene_number']:02d} • SHOT {sc['shot_number']} • {sc['camera_angle'].upper()}", fill="#F8FAFC", font=f_hdr)

    # Rule-of-thirds lines
    for frac in (1 / 3, 2 / 3):
        draw.line([(int(w * frac), pad + int(h * 0.1)), (int(w * frac), h - pad)], fill="#E2E8F0", width=2)
        draw.line([(pad, int(h * frac)), (w - pad, int(h * frac))], fill="#E2E8F0", width=2)

    # Action description
    y = int(h * 0.34)
    for label, val in [("ACTION", sc.get("action_description")), ("GAG / BEAT", sc.get("comedy_beat")), ("DIALOGUE", sc.get("dialogue")), ("SFX", sc.get("sound_cues"))]:
        if val:
            txt = f"{label}: {val[:90]}"
            draw.text((pad + 36, y), txt, fill="#1E293B", font=f_body)
            y += max(36, h // 22)

    draw.text((pad + 24, h - pad - max(36, h // 22)), f"{sc['duration_frames']} frames @ {sc['fps']}fps ({sc['duration_sec']:.2f}s) • Move: {sc['camera_move']}", fill="#475569", font=f_body)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return save_storyboard_image(scene_id, "panel.png", buf.getvalue(), db_path=db_path)
