"""Story & Script Manager and Scene Breakdown Manager."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from nexora.config import CAMERA_MOTIONS, FORMAT_PRESETS, TRANSITIONS
from nexora.db import db_session, log_history, utc_now
from nexora.services.channels import get_channel
from nexora.storage import get_channel_subdir, slugify, write_text_versioned


def create_script(
    channel_id: int,
    title: str,
    body: str,
    format_type: str = "shorts",
    language: str = "en",
    source: str = "manual",
    hook: str = "",
    cta: str = "",
    summary: str = "",
    target_duration_sec: float = 35.0,
    status: str = "draft",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("Script title is required.")
    if format_type not in FORMAT_PRESETS:
        raise ValueError("Invalid format_type.")
    ch = get_channel(channel_id, db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")

    full_text = "\n".join(x.strip() for x in (hook, body, cta) if x and x.strip())
    words = len(full_text.split())
    now = utc_now()

    scripts_dir = get_channel_subdir(ch["channel_uid"], "scripts")
    saved_md = write_text_versioned(
        scripts_dir,
        f"{slugify(clean_title, 'script')}.md",
        f"# {clean_title}\n\n{full_text}\n",
    )

    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO scripts (
                channel_id, title, format_type, language, source, hook, body, cta, summary,
                target_duration_sec, word_count, status, source_file_path, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(channel_id),
                clean_title,
                format_type,
                (language or ch["language"]).strip(),
                source.strip(),
                hook.strip(),
                body.strip(),
                cta.strip(),
                summary.strip(),
                float(max(5.0, target_duration_sec)),
                words,
                status if status in ("draft", "ready", "archived") else "draft",
                str(saved_md),
                now,
                now,
            ),
        )
        script_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM scripts WHERE id = ?", (script_id,)).fetchone()

    log_history(
        module="scripts",
        action="script_created",
        details=f"Created script '{clean_title}' ({words} words, source={source})",
        channel_id=channel_id,
        db_path=db_path,
    )
    return dict(row)


def import_script_file(
    channel_id: int,
    filename: str,
    raw_bytes: bytes,
    format_type: str = "shorts",
    language: str = "en",
    db_path: Optional[Path] = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Import .txt, .md, or legacy story .json into a script (and scenes if JSON has beats)."""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    ext = Path(filename).suffix.lower()
    if ext == ".json":
        payload = json.loads(text)
        title = payload.get("title") or Path(filename).stem
        beats = payload.get("beats", [])
        body_lines = [b.get("text", "").strip() for b in beats if b.get("text", "").strip()]
        script = create_script(
            channel_id=channel_id,
            title=title,
            body="\n\n".join(body_lines) or text,
            format_type=format_type,
            language=language,
            source="import_json",
            target_duration_sec=max(15.0, len(body_lines) * 3.8),
            db_path=db_path,
        )
        created_scenes = []
        for idx, beat in enumerate(beats, start=1):
            narration = beat.get("text", "").strip()
            dur = max(2.0, round(len(narration.split()) / 2.5 + float(beat.get("pause_after", 0.25)), 2))
            cam = beat.get("camera", "zoom_in")
            cam_map = {
                "push": "zoom_in",
                "flicker_push": "zoom_in",
                "dread_zoom": "dread_zoom",
                "peek_right": "pan_right",
                "sway": "pan_left",
                "knock_shake": "dread_zoom",
                "smash_jitter": "zoom_in",
                "smash_cut": "static",
                "punch_twist": "zoom_in",
            }
            created_scenes.append(
                add_scene(
                    channel_id=channel_id,
                    script_id=script["id"],
                    scene_order=idx,
                    title=f"Scene {idx:02d}",
                    narration=narration,
                    visual_prompt=f"Visual for beat {idx}: {narration[:140]}",
                    duration_sec=dur,
                    camera_motion=cam_map.get(cam, "zoom_in"),
                    mood=beat.get("style", "neutral"),
                    sfx_cue=beat.get("sfx", ""),
                    db_path=db_path,
                )
            )
        return script, created_scenes

    # TXT / MD import
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    title = Path(filename).stem.replace("_", " ").title()
    body = text
    if lines and lines[0].startswith("#"):
        title = lines[0].lstrip("#").strip() or title
        body = "\n".join(lines[1:]).strip()
    script = create_script(
        channel_id=channel_id,
        title=title,
        body=body,
        format_type=format_type,
        language=language,
        source="import_text",
        target_duration_sec=max(10.0, round(len(body.split()) / 2.4, 1)),
        db_path=db_path,
    )
    return script, []


def list_scripts(channel_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "WHERE s.channel_id = ?" if channel_id is not None else ""
    params = (int(channel_id),) if channel_id is not None else ()
    sql = f"""
        SELECT s.*, c.name AS channel_name,
               (SELECT COUNT(*) FROM scenes sc WHERE sc.script_id = s.id AND sc.project_id IS NULL) AS scene_count
        FROM scripts s
        JOIN channels c ON c.id = s.channel_id
        {where}
        ORDER BY s.id DESC
    """
    with db_session(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def get_script(script_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM scripts WHERE id = ?", (int(script_id),)).fetchone()
        return dict(row) if row else None


def update_script(script_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {"title", "format_type", "language", "hook", "body", "cta", "summary", "target_duration_sec", "status"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    current = get_script(script_id, db_path=db_path)
    if not current:
        raise ValueError("Script not found.")
    hook = updates.get("hook", current["hook"])
    body = updates.get("body", current["body"])
    cta = updates.get("cta", current["cta"])
    updates["word_count"] = len("\n".join(x for x in (hook, body, cta) if x).split())
    updates["updated_at"] = utc_now()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE scripts SET {set_clause} WHERE id = ?", [*updates.values(), int(script_id)])
    return get_script(script_id, db_path=db_path)  # type: ignore[return-value]


def add_scene(
    channel_id: int,
    title: str,
    narration: str = "",
    visual_prompt: str = "",
    on_screen_text: str = "",
    duration_sec: float = 4.0,
    camera_motion: str = "zoom_in",
    transition: str = "cut",
    mood: str = "neutral",
    sfx_cue: str = "",
    script_id: Optional[int] = None,
    project_id: Optional[int] = None,
    scene_order: Optional[int] = None,
    image_media_id: Optional[int] = None,
    audio_media_id: Optional[int] = None,
    video_media_id: Optional[int] = None,
    audio_volume: float = 1.0,
    pause_after_sec: float = 0.15,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    if camera_motion not in CAMERA_MOTIONS:
        camera_motion = "zoom_in"
    if transition not in TRANSITIONS:
        transition = "cut"
    now = utc_now()
    with db_session(db_path) as conn:
        if scene_order is None:
            if project_id is not None:
                row = conn.execute(
                    "SELECT COALESCE(MAX(scene_order), 0) AS mx FROM scenes WHERE project_id = ?",
                    (int(project_id),),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COALESCE(MAX(scene_order), 0) AS mx FROM scenes WHERE script_id = ? AND project_id IS NULL",
                    (script_id,),
                ).fetchone()
            scene_order = int(row["mx"]) + 1 if row else 1
        cur = conn.execute(
            """
            INSERT INTO scenes (
                channel_id, script_id, project_id, scene_order, title, narration, visual_prompt,
                on_screen_text, duration_sec, start_sec, camera_motion, transition, mood,
                sfx_cue, image_media_id, audio_media_id, video_media_id,
                audio_volume, pause_after_sec, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(channel_id),
                int(script_id) if script_id is not None else None,
                int(project_id) if project_id is not None else None,
                int(scene_order),
                (title or f"Scene {scene_order:02d}").strip(),
                narration.strip(),
                visual_prompt.strip(),
                on_screen_text.strip(),
                float(max(0.5, duration_sec)),
                camera_motion,
                transition,
                mood.strip(),
                sfx_cue.strip(),
                image_media_id,
                audio_media_id,
                video_media_id,
                float(max(0.0, min(2.0, audio_volume))),
                float(max(0.0, min(5.0, pause_after_sec))),
                now,
                now,
            ),
        )
        scene_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
    if project_id is not None:
        recalculate_scene_timings(project_id=project_id, db_path=db_path)
    return dict(row)


def list_scenes(
    script_id: Optional[int] = None,
    project_id: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    if project_id is not None:
        sql = """
            SELECT sc.*,
                   im.title AS image_title, im.file_path AS image_path,
                   am.title AS audio_title, am.file_path AS audio_path, am.duration_sec AS audio_duration,
                   vm.title AS video_title, vm.file_path AS video_path
            FROM scenes sc
            LEFT JOIN media_assets im ON im.id = sc.image_media_id
            LEFT JOIN media_assets am ON am.id = sc.audio_media_id
            LEFT JOIN media_assets vm ON vm.id = sc.video_media_id
            WHERE sc.project_id = ?
            ORDER BY sc.scene_order ASC, sc.id ASC
        """
        params = (int(project_id),)
    elif script_id is not None:
        sql = """
            SELECT sc.*,
                   im.title AS image_title, im.file_path AS image_path,
                   am.title AS audio_title, am.file_path AS audio_path, am.duration_sec AS audio_duration,
                   vm.title AS video_title, vm.file_path AS video_path
            FROM scenes sc
            LEFT JOIN media_assets im ON im.id = sc.image_media_id
            LEFT JOIN media_assets am ON am.id = sc.audio_media_id
            LEFT JOIN media_assets vm ON vm.id = sc.video_media_id
            WHERE sc.script_id = ? AND sc.project_id IS NULL
            ORDER BY sc.scene_order ASC, sc.id ASC
        """
        params = (int(script_id),)
    else:
        return []
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def update_scene(scene_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {
        "scene_order",
        "title",
        "narration",
        "visual_prompt",
        "on_screen_text",
        "duration_sec",
        "camera_motion",
        "transition",
        "mood",
        "sfx_cue",
        "image_media_id",
        "audio_media_id",
        "video_media_id",
        "audio_volume",
        "pause_after_sec",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        with db_session(db_path) as conn:
            row = conn.execute("SELECT * FROM scenes WHERE id = ?", (int(scene_id),)).fetchone()
            return dict(row) if row else {}
    updates["updated_at"] = utc_now()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE scenes SET {set_clause} WHERE id = ?", [*updates.values(), int(scene_id)])
        row = conn.execute("SELECT * FROM scenes WHERE id = ?", (int(scene_id),)).fetchone()
    if row and row["project_id"] is not None:
        recalculate_scene_timings(project_id=int(row["project_id"]), db_path=db_path)
    return dict(row) if row else {}


def delete_scene(scene_id: int, db_path: Optional[Path] = None) -> None:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT project_id FROM scenes WHERE id = ?", (int(scene_id),)).fetchone()
        conn.execute("DELETE FROM scenes WHERE id = ?", (int(scene_id),))
    if row and row["project_id"] is not None:
        recalculate_scene_timings(project_id=int(row["project_id"]), db_path=db_path)


def recalculate_scene_timings(project_id: int, db_path: Optional[Path] = None) -> float:
    """Compute cumulative start_sec across ordered scenes and update project actual_duration_sec."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT id, duration_sec, pause_after_sec FROM scenes WHERE project_id = ? ORDER BY scene_order ASC, id ASC",
            (int(project_id),),
        ).fetchall()
        cursor = 0.0
        for r in rows:
            conn.execute("UPDATE scenes SET start_sec = ? WHERE id = ?", (round(cursor, 3), r["id"]))
            cursor += max(0.5, float(r["duration_sec"])) + max(0.0, float(r["pause_after_sec"]))
        total = round(cursor, 3)
        conn.execute(
            "UPDATE projects SET actual_duration_sec = ?, updated_at = ? WHERE id = ?",
            (total, utc_now(), int(project_id)),
        )
        return total


def generate_scene_breakdown_from_script(
    script_id: int,
    project_id: Optional[int] = None,
    max_words_per_scene: int = 18,
    replace_existing: bool = False,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """Deterministically break a script into timed scenes without requiring an LLM."""
    script = get_script(script_id, db_path=db_path)
    if not script:
        raise ValueError("Script not found.")

    parts = [p.strip() for p in (script["hook"], script["body"], script["cta"]) if p and p.strip()]
    raw_text = "\n\n".join(parts)
    if not raw_text:
        raise ValueError("Script body is empty.")

    # Split on paragraphs then sentences
    sentences: list[str] = []
    for para in re.split(r"\n{2,}", raw_text):
        for sent in re.split(r"(?<=[.!?])\s+|\n+", para.strip()):
            sent = sent.strip()
            if not sent:
                continue
            words = sent.split()
            if len(words) <= max_words_per_scene:
                sentences.append(sent)
            else:
                for i in range(0, len(words), max_words_per_scene):
                    chunk = " ".join(words[i : i + max_words_per_scene]).strip()
                    if chunk:
                        sentences.append(chunk)

    if replace_existing:
        with db_session(db_path) as conn:
            if project_id is not None:
                conn.execute("DELETE FROM scenes WHERE project_id = ?", (int(project_id),))
            else:
                conn.execute("DELETE FROM scenes WHERE script_id = ? AND project_id IS NULL", (int(script_id),))

    created: list[dict[str, Any]] = []
    motions = ("zoom_in", "pan_right", "zoom_out", "pan_left", "dread_zoom")
    for idx, line in enumerate(sentences, start=1):
        word_count = len(line.split())
        dur = round(max(2.5, min(12.0, word_count / 2.45 + 0.8)), 2)
        created.append(
            add_scene(
                channel_id=script["channel_id"],
                script_id=script_id,
                project_id=project_id,
                scene_order=idx,
                title=f"Scene {idx:02d}",
                narration=line,
                visual_prompt=f"{line[:120]} — cinematic framing, high contrast, clean composition",
                on_screen_text=line[:48] + ("…" if len(line) > 48 else ""),
                duration_sec=dur,
                camera_motion=motions[(idx - 1) % len(motions)],
                transition="fade" if idx > 1 and idx % 4 == 0 else "cut",
                mood="engaging",
                db_path=db_path,
            )
        )

    log_history(
        module="scenes",
        action="breakdown_generated",
        details=f"Generated {len(created)} scenes from script '{script['title']}'",
        channel_id=script["channel_id"],
        project_id=project_id,
        db_path=db_path,
    )
    return created
