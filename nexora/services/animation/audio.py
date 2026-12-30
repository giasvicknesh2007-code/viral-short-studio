"""Audio Studio: dialogue, footsteps, impacts, cartoon SFX, music, and frame-accurate sync."""

from __future__ import annotations

import io
import math
import struct
import wave
from pathlib import Path
from typing import Any, Optional

from nexora.config import ANIM_AUDIO_CATEGORIES, DEFAULT_SAMPLE_RATE
from nexora.db import db_session, log_history, utc_now
from nexora.services.animation.series import get_episode
from nexora.services.media import probe_media_file
from nexora.storage import save_bytes_nondestructive


def add_anim_audio_track(
    episode_id: int,
    category: str,
    label: str,
    filename: str,
    data: bytes,
    start_frame: int = 0,
    volume: float = 1.0,
    scene_id: Optional[int] = None,
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    if category not in ANIM_AUDIO_CATEGORIES:
        raise ValueError(f"Unsupported audio category: {category}")
    ep = get_episode(episode_id, db_path=db_path)
    if not ep:
        raise ValueError("Episode not found.")
    audio_dir = Path(ep["folder_path"]) / "audio" / category
    audio_dir.mkdir(parents=True, exist_ok=True)
    saved_path, digest, _dedup = save_bytes_nondestructive(audio_dir, filename, data)
    meta = probe_media_file(saved_path)
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_audio_tracks (
                episode_id, scene_id, category, label, file_path, sha256,
                start_frame, duration_sec, volume, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(episode_id),
                scene_id,
                category,
                (label or Path(filename).stem).strip(),
                str(saved_path),
                digest,
                max(0, int(start_frame)),
                float(meta.get("duration_sec") or 0.0),
                float(max(0.0, min(2.0, volume))),
                notes.strip(),
                now,
            ),
        )
        tid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM anim_audio_tracks WHERE id = ?", (tid,)).fetchone()
    log_history("audio_studio", "audio_added", f"Added {category} '{label}' at frame {start_frame}", db_path=db_path)
    return dict(row)


def list_anim_audio_tracks(episode_id: int, scene_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    if scene_id is not None:
        sql = "SELECT * FROM anim_audio_tracks WHERE episode_id = ? AND scene_id = ? ORDER BY start_frame ASC, id ASC"
        params = (int(episode_id), int(scene_id))
    else:
        sql = "SELECT * FROM anim_audio_tracks WHERE episode_id = ? ORDER BY start_frame ASC, id ASC"
        params = (int(episode_id),)
    with db_session(db_path) as conn:
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    for r in rows:
        r["exists_on_disk"] = Path(r["file_path"]).exists()
    return rows


def update_audio_sync(track_id: int, start_frame: int, volume: float, db_path: Optional[Path] = None) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            "UPDATE anim_audio_tracks SET start_frame = ?, volume = ? WHERE id = ?",
            (max(0, int(start_frame)), float(max(0.0, min(2.0, volume))), int(track_id)),
        )


def synthesize_cartoon_sfx(sfx_kind: str = "boing", sample_rate: int = DEFAULT_SAMPLE_RATE) -> bytes:
    """Offline cartoon slapstick sound-effect synthesizer (zero external dependencies)."""
    sr = sample_rate
    kind = sfx_kind.lower()
    if kind == "boing":
        dur = 0.55
        n = int(sr * dur)
        samples = [
            0.65 * math.exp(-3.2 * (i / sr)) * math.sin(2 * math.pi * (180 + 140 * math.sin(2 * math.pi * 11 * (i / sr))) * (i / sr))
            for i in range(n)
        ]
    elif kind == "bonk":
        dur = 0.25
        n = int(sr * dur)
        samples = [
            0.85 * math.exp(-16 * (i / sr)) * math.sin(2 * math.pi * (320 - 180 * (i / n)) * (i / sr))
            for i in range(n)
        ]
    elif kind == "footstep":
        dur = 0.14
        n = int(sr * dur)
        samples = [
            0.55 * math.exp(-28 * (i / sr)) * math.sin(2 * math.pi * (145 - 60 * (i / n)) * (i / sr))
            for i in range(n)
        ]
    elif kind == "whoosh":
        dur = 0.40
        n = int(sr * dur)
        samples = [
            0.45 * math.sin(math.pi * (i / n)) * math.sin(2 * math.pi * (240 + 480 * (i / n)) * (i / sr))
            for i in range(n)
        ]
    elif kind == "pop":
        dur = 0.12
        n = int(sr * dur)
        samples = [
            0.75 * math.exp(-22 * (i / sr)) * math.sin(2 * math.pi * (300 + 520 * (i / n)) * (i / sr))
            for i in range(n)
        ]
    elif kind == "slide_whistle":
        dur = 0.70
        n = int(sr * dur)
        samples = [
            0.45 * math.sin(math.pi * (i / n)) * math.sin(2 * math.pi * (420 + 920 * (i / n)) * (i / sr))
            for i in range(n)
        ]
    else:  # cheerful short music sting
        dur = 2.5
        n = int(sr * dur)
        samples = [
            0.22 * (
                math.sin(2 * math.pi * 261.63 * (i / sr))
                + 0.6 * math.sin(2 * math.pi * 329.63 * (i / sr))
                + 0.5 * math.sin(2 * math.pi * 392.00 * (i / sr))
            )
            * (1.0 - 0.15 * (i / n))
            for i in range(n)
        ]

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for s in samples:
            v = max(-32767, min(32767, int(s * 32767)))
            frames += struct.pack("<h", v)
        wf.writeframes(bytes(frames))
    return buf.getvalue()
