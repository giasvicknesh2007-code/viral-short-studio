"""Animation Studio: frame sequences, keyframe/in-between cycles, walk/run/jump/fall, and lip-sync cues."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from nexora.config import CYCLE_TYPES, LIPSYNC_SHAPES
from nexora.db import db_session, log_history, utc_now
from nexora.services.animation.storyboard import get_anim_scene
from nexora.storage import save_bytes_nondestructive, slugify


def create_animation_cycle(
    series_id: int,
    name: str,
    cycle_type: str = "walk",
    exposure: str = "on_2s",
    fps: int = 24,
    total_frames: int = 16,
    keyframes: Optional[list[int]] = None,
    inbetween_count: int = 0,
    character_id: Optional[int] = None,
    scene_id: Optional[int] = None,
    opentoonz_level_path: str = "",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Cycle name is required.")
    ctype = cycle_type if cycle_type in CYCLE_TYPES else "custom"
    exp = exposure if exposure in ("on_1s", "on_2s", "on_3s") else "on_2s"
    default_keys = {
        "walk": [1, 5, 9, 13],
        "run": [1, 4, 7, 10],
        "jump": [1, 3, 6, 10, 14],
        "fall": [1, 3, 5, 8],
        "sneak": [1, 7, 13, 19],
        "take_react": [1, 2, 5, 9],
    }
    kf = keyframes if keyframes is not None else default_keys.get(ctype, [1, max(2, total_frames // 2), total_frames])
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_cycles (
                series_id, character_id, scene_id, name, cycle_type, exposure, fps, total_frames,
                keyframes_json, inbetween_count, opentoonz_level_path, status, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?, ?)
            """,
            (
                int(series_id),
                character_id,
                scene_id,
                clean_name,
                ctype,
                exp,
                int(fps),
                max(1, int(total_frames)),
                json.dumps(sorted(set(int(k) for k in kf))),
                max(0, int(inbetween_count)),
                opentoonz_level_path.strip(),
                notes.strip(),
                now,
                now,
            ),
        )
        cid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM anim_cycles WHERE id = ?", (cid,)).fetchone()
    log_history("animation_studio", "cycle_created", f"Created {ctype} cycle '{clean_name}' ({exp}, {total_frames}f)", db_path=db_path)
    item = dict(row)
    item["keyframes"] = json.loads(item["keyframes_json"])
    return item


def list_animation_cycles(series_id: Optional[int] = None, scene_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if series_id is not None:
        clauses.append("cy.series_id = ?")
        params.append(int(series_id))
    if scene_id is not None:
        clauses.append("cy.scene_id = ?")
        params.append(int(scene_id))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT cy.*, ch.name AS character_name, sc.shot_number
        FROM anim_cycles cy
        LEFT JOIN anim_characters ch ON ch.id = cy.character_id
        LEFT JOIN anim_scenes sc ON sc.id = cy.scene_id
        {where}
        ORDER BY cy.id DESC
    """
    with db_session(db_path) as conn:
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    for r in rows:
        try:
            r["keyframes"] = json.loads(r["keyframes_json"])
        except Exception:
            r["keyframes"] = []
    return rows


def update_cycle_status(cycle_id: int, status: str, inbetween_count: Optional[int] = None, db_path: Optional[Path] = None) -> None:
    if status not in ("planned", "rough", "inbetweens", "cleanup", "done"):
        raise ValueError("Invalid cycle status.")
    with db_session(db_path) as conn:
        if inbetween_count is not None:
            conn.execute(
                "UPDATE anim_cycles SET status = ?, inbetween_count = ?, updated_at = ? WHERE id = ?",
                (status, max(0, int(inbetween_count)), utc_now(), int(cycle_id)),
            )
        else:
            conn.execute(
                "UPDATE anim_cycles SET status = ?, updated_at = ? WHERE id = ?",
                (status, utc_now(), int(cycle_id)),
            )


def import_sequence_frames(scene_id: int, files: list[tuple[str, bytes]], db_path: Optional[Path] = None) -> list[str]:
    """Import PNG animation frames non-destructively into the scene's image sequence folder."""
    sc = get_anim_scene(scene_id, db_path=db_path)
    if not sc:
        raise ValueError("Scene not found.")
    seq_dir = Path(sc["sequence_dir"])
    seq_dir.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    for fname, data in sorted(files, key=lambda x: x[0]):
        p, _digest, _dedup = save_bytes_nondestructive(seq_dir, fname, data)
        saved.append(str(p))
    log_history("animation_studio", "sequence_imported", f"Imported {len(saved)} frame(s) into SC{sc['scene_number']:02d} {sc['shot_number']}", db_path=db_path)
    return saved


def list_sequence_frames(scene_id: int, db_path: Optional[Path] = None) -> list[Path]:
    sc = get_anim_scene(scene_id, db_path=db_path)
    if not sc or not sc.get("sequence_dir"):
        return []
    seq_dir = Path(sc["sequence_dir"])
    if not seq_dir.exists():
        return []
    return sorted(p for p in seq_dir.iterdir() if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))


def add_lipsync_cue(
    scene_id: int,
    frame_start: int,
    frame_end: int,
    mouth_shape: str = "REST",
    syllable: str = "",
    character_id: Optional[int] = None,
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    shape = mouth_shape.upper() if mouth_shape.upper() in LIPSYNC_SHAPES else "REST"
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_lipsync_cues (scene_id, character_id, frame_start, frame_end, mouth_shape, syllable, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (int(scene_id), character_id, max(1, int(frame_start)), max(int(frame_start), int(frame_end)), shape, syllable.strip(), notes.strip(), utc_now()),
        )
        lid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM anim_lipsync_cues WHERE id = ?", (lid,)).fetchone()
    return dict(row)


def list_lipsync_cues(scene_id: int, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        return [
            dict(r)
            for r in conn.execute(
                """
                SELECT l.*, c.name AS character_name
                FROM anim_lipsync_cues l
                LEFT JOIN anim_characters c ON c.id = l.character_id
                WHERE l.scene_id = ?
                ORDER BY l.frame_start ASC, l.id ASC
                """,
                (int(scene_id),),
            ).fetchall()
        ]


def auto_generate_lipsync_from_dialogue(scene_id: int, character_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    """Heuristic Preston-Blair style mouth shape timing sheet directly from scene dialogue."""
    sc = get_anim_scene(scene_id, db_path=db_path)
    if not sc:
        raise ValueError("Scene not found.")
    text = (sc.get("dialogue") or "").strip()
    if not text:
        return []
    tokens = re.findall(r"[A-Za-z]+", text.upper())
    total_f = max(4, int(sc["duration_frames"]))
    step = max(2, total_f // max(1, len(tokens) * 2))

    def _shape(ch: str) -> str:
        if ch in "MBP":
            return "MBP"
        if ch in "FV":
            return "FV"
        if ch in "O":
            return "O"
        if ch in "U":
            return "U"
        if ch in "EI":
            return "E"
        if ch in "A":
            return "AI"
        if ch in "L":
            return "L"
        if ch in "WQ":
            return "WQ"
        return "REST"

    created = []
    f = 1
    for word in tokens:
        if f >= total_f:
            break
        key_chars = [word[0], word[len(word) // 2]] if len(word) > 2 else [word[0]]
        for kc in key_chars:
            f_end = min(total_f, f + step - 1)
            created.append(add_lipsync_cue(scene_id, f, f_end, _shape(kc), syllable=word[:6], character_id=character_id, db_path=db_path))
            f = f_end + 1
            if f > total_f:
                break
    return created
