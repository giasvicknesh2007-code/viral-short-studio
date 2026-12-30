"""Subtitle Manager: SRT, VTT, and ASS generation, editing, parsing, and sync."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from nexora.db import db_session, log_history, utc_now
from nexora.services.channels import get_channel
from nexora.services.scripts import list_scenes
from nexora.storage import get_channel_subdir, slugify, write_text_versioned


def format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def format_vtt_ts(seconds: float) -> str:
    return format_srt_ts(seconds).replace(",", ".")


def format_ass_ts(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360_000)
    mins, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hrs:d}:{mins:02d}:{secs:02d}.{cs:02d}"


def build_srt(cues: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, cue in enumerate(cues, start=1):
        start = format_srt_ts(float(cue["start"]))
        end = format_srt_ts(float(cue["end"]))
        text = str(cue["text"]).strip()
        if text:
            blocks.append(f"{idx}\n{start} --> {end}\n{text}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def build_vtt(cues: list[dict[str, Any]]) -> str:
    blocks = ["WEBVTT"]
    for cue in cues:
        start = format_vtt_ts(float(cue["start"]))
        end = format_vtt_ts(float(cue["end"]))
        text = str(cue["text"]).strip()
        if text:
            blocks.append(f"{start} --> {end}\n{text}")
    return "\n\n".join(blocks) + "\n"


def build_ass(
    cues: list[dict[str, Any]],
    width: int = 1080,
    height: int = 1920,
    font_name: str = "DejaVu Sans",
    font_size: int = 52,
    primary_color: str = "&H00FFFFFF",
    outline_color: str = "&H00000000",
    margin_v: Optional[int] = None,
) -> str:
    mv = margin_v if margin_v is not None else int(height * (0.14 if height > width else 0.08))
    header = "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{font_name},{font_size},{primary_color},&H0000FFFF,{outline_color},&H80000000,-1,0,0,0,100,100,0,0,1,4,2,2,48,48,{mv},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    events = []
    for cue in cues:
        start = format_ass_ts(float(cue["start"]))
        end = format_ass_ts(float(cue["end"]))
        txt = str(cue["text"]).replace("\n", "\\N").replace("{", "(").replace("}", ")")
        if txt.strip():
            events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{txt}")
    return header + "\n" + "\n".join(events) + "\n"


def _parse_ts(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(ts)


def parse_srt_or_vtt(content: str) -> list[dict[str, Any]]:
    cues: list[dict[str, Any]] = []
    cleaned = content.replace("\r\n", "\n").strip()
    cleaned = re.sub(r"^WEBVTT.*?\n\n", "", cleaned, flags=re.DOTALL)
    for block in re.split(r"\n{2,}", cleaned):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        ts_idx = 0 if "-->" in lines[0] else (1 if len(lines) > 1 and "-->" in lines[1] else -1)
        if ts_idx == -1:
            continue
        left, right = lines[ts_idx].split("-->", 1)
        end_token = right.strip().split()[0]
        text = " ".join(lines[ts_idx + 1 :]).strip()
        if text:
            cues.append(
                {
                    "start": round(_parse_ts(left), 3),
                    "end": round(_parse_ts(end_token), 3),
                    "text": text,
                }
            )
    return cues


def generate_cues_from_scenes(project_id: int, max_words_per_cue: int = 8, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    """Build synchronized caption cues directly from ordered project scenes."""
    scenes = list_scenes(project_id=project_id, db_path=db_path)
    cues: list[dict[str, Any]] = []
    cursor = 0.0
    for sc in scenes:
        dur = max(0.5, float(sc["duration_sec"]))
        pause = max(0.0, float(sc["pause_after_sec"]))
        text = (sc.get("narration") or sc.get("on_screen_text") or "").strip()
        if text:
            words = text.split()
            chunks = [
                " ".join(words[i : i + max_words_per_cue])
                for i in range(0, len(words), max_words_per_cue)
            ]
            total_chars = sum(len(c) for c in chunks) or 1
            t = cursor
            for chunk in chunks:
                span = dur * (len(chunk) / total_chars)
                cues.append(
                    {
                        "start": round(t, 3),
                        "end": round(t + max(0.35, span - 0.04), 3),
                        "text": chunk,
                    }
                )
                t += span
        cursor += dur + pause
    return cues


def save_subtitle_track(
    project_id: int,
    cues: list[dict[str, Any]],
    title: str = "Main Subtitles",
    language: str = "en",
    style_preset: str = "bold_popup",
    font_size: int = 54,
    width: int = 1080,
    height: int = 1920,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    with db_session(db_path) as conn:
        proj = conn.execute("SELECT channel_id, title, width, height FROM projects WHERE id = ?", (int(project_id),)).fetchone()
    if not proj:
        raise ValueError("Project not found.")
    ch = get_channel(proj["channel_id"], db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    width = int(proj["width"] or width)
    height = int(proj["height"] or height)

    normalized = []
    for cue in cues:
        start = max(0.0, float(cue.get("start", 0.0)))
        end = max(start + 0.15, float(cue.get("end", start + 1.5)))
        txt = str(cue.get("text", "")).strip()
        if txt:
            normalized.append({"start": round(start, 3), "end": round(end, 3), "text": txt})

    sub_dir = get_channel_subdir(ch["channel_uid"], "subtitles")
    base = slugify(f"{proj['title']}_{title}", "subtitles")
    srt_path = write_text_versioned(sub_dir, f"{base}.srt", build_srt(normalized))
    vtt_path = write_text_versioned(sub_dir, f"{base}.vtt", build_vtt(normalized))
    font_name = "Hind Madurai" if language.lower().startswith("ta") else "DejaVu Sans"
    ass_path = write_text_versioned(
        sub_dir,
        f"{base}.ass",
        build_ass(normalized, width=width, height=height, font_name=font_name, font_size=font_size),
    )

    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO subtitles (
                channel_id, project_id, title, language, style_preset, font_size,
                cues_json, srt_path, vtt_path, ass_path, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                proj["channel_id"],
                int(project_id),
                title.strip(),
                language.strip(),
                style_preset,
                int(font_size),
                json.dumps(normalized, ensure_ascii=False),
                str(srt_path),
                str(vtt_path),
                str(ass_path),
                now,
                now,
            ),
        )
        sub_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM subtitles WHERE id = ?", (sub_id,)).fetchone()

    log_history(
        module="subtitles",
        action="subtitles_saved",
        details=f"Saved {len(normalized)} cues (SRT/VTT/ASS) for '{proj['title']}'",
        channel_id=proj["channel_id"],
        project_id=project_id,
        db_path=db_path,
    )
    return dict(row)


def list_subtitles(project_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "WHERE s.project_id = ?" if project_id is not None else ""
    params = (int(project_id),) if project_id is not None else ()
    sql = f"""
        SELECT s.*, p.title AS project_title, c.name AS channel_name
        FROM subtitles s
        JOIN projects p ON p.id = s.project_id
        JOIN channels c ON c.id = s.channel_id
        {where}
        ORDER BY s.id DESC
    """
    with db_session(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        result = []
        for r in rows:
            item = dict(r)
            try:
                item["cues"] = json.loads(item["cues_json"])
            except Exception:
                item["cues"] = []
            result.append(item)
        return result


def get_latest_subtitle(project_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    items = list_subtitles(project_id=project_id, db_path=db_path)
    return items[0] if items else None
