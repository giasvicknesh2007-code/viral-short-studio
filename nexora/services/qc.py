"""Automated Quality Control (QC) checks via FFprobe & FFmpeg volumedetect."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

from nexora.db import db_session, log_history, utc_now


def _eval_fps(raw: str) -> float:
    if not raw or raw == "0/0":
        return 0.0
    if "/" in raw:
        a, b = raw.split("/", 1)
        return round(float(a) / max(1.0, float(b)), 2)
    return round(float(raw), 2)


def run_qc_on_render(render_job_id: int, db_path: Optional[Path] = None) -> dict[str, Any]:
    """Run automated technical quality checks on a completed render job."""
    with db_session(db_path) as conn:
        job = conn.execute(
            """
            SELECT rj.*, p.format_type, p.width AS target_w, p.height AS target_h,
                   p.fps AS target_fps, p.target_duration_sec
            FROM render_jobs rj
            JOIN projects p ON p.id = rj.project_id
            WHERE rj.id = ?
            """,
            (int(render_job_id),),
        ).fetchone()
    if not job:
        raise ValueError("Render job not found.")

    out_path = Path(job["output_path"])
    checks: list[dict[str, str]] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append({"check": name, "status": status, "detail": detail})

    if not out_path.exists():
        add("File Integrity", "fail", f"Render file missing: {out_path}")
        return _save_qc(dict(job), checks, db_path=db_path)

    size_mb = out_path.stat().st_size / (1024**2)
    if out_path.stat().st_size < 1024:
        add("File Integrity", "fail", f"File is unexpectedly small ({out_path.stat().st_size} bytes)")
    else:
        add("File Integrity", "pass", f"Valid file size: {size_mb:.2f} MB")

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        add("FFprobe Inspection", "warn", "ffprobe unavailable; stream inspection skipped.")
        return _save_qc(dict(job), checks, db_path=db_path)

    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(out_path)],
        capture_output=True, text=True, check=False,
    )
    if probe.returncode != 0 or not probe.stdout.strip():
        add("FFprobe Inspection", "fail", "Unable to parse container metadata.")
        return _save_qc(dict(job), checks, db_path=db_path)

    meta = json.loads(probe.stdout)
    streams = meta.get("streams", [])
    fmt = meta.get("format", {})
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if not v_stream:
        add("Video Stream", "fail", "No video stream found.")
    else:
        vcodec = v_stream.get("codec_name", "")
        pix_fmt = v_stream.get("pix_fmt", "")
        vw = int(v_stream.get("width", 0))
        vh = int(v_stream.get("height", 0))
        fps = _eval_fps(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "0/1")

        add("Video Codec", "pass" if vcodec == "h264" else "warn", f"Detected codec: {vcodec} (expected h264)")
        add("Pixel Format", "pass" if pix_fmt == "yuv420p" else "warn", f"Detected pix_fmt: {pix_fmt} (expected yuv420p)")

        expected_w = int(job["width"])
        expected_h = int(job["height"])
        add(
            "Resolution",
            "pass" if vw == expected_w and vh == expected_h else "fail",
            f"Actual {vw}x{vh} vs job target {expected_w}x{expected_h}",
        )
        # Aspect ratio check for YouTube Shorts vs Long-form
        ratio = vw / max(1, vh)
        if job["format_type"] == "shorts":
            add("Aspect Ratio (9:16)", "pass" if abs(ratio - (9 / 16)) < 0.05 else "warn", f"Aspect ratio {ratio:.3f}")
        else:
            add("Aspect Ratio (16:9)", "pass" if abs(ratio - (16 / 9)) < 0.05 else "warn", f"Aspect ratio {ratio:.3f}")

        target_fps = float(job["fps"])
        add("Frame Rate", "pass" if abs(fps - target_fps) <= 0.5 else "warn", f"Actual {fps} fps vs target {target_fps} fps")

    if not a_stream:
        add("Audio Stream", "fail", "No audio stream detected.")
    else:
        acodec = a_stream.get("codec_name", "")
        sr = int(a_stream.get("sample_rate", 0))
        add("Audio Codec", "pass" if acodec == "aac" else "warn", f"Detected codec: {acodec} (expected aac)")
        add("Audio Sample Rate", "pass" if sr in (44100, 48000) else "warn", f"Sample rate: {sr} Hz")

    dur = float(fmt.get("duration", 0.0) or 0.0)
    if dur < 0.5:
        add("Duration", "fail", f"Video duration too short: {dur:.2f}s")
    elif job["format_type"] == "shorts" and dur > 180.0:
        add("Duration", "warn", f"Shorts duration {dur:.1f}s exceeds 180s YouTube limit.")
    else:
        add("Duration", "pass", f"Total duration: {dur:.2f}s")

    # Audio loudness peak check
    if a_stream and shutil.which("ffmpeg"):
        vd = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", str(out_path), "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, check=False,
        )
        m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", vd.stderr or "")
        m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vd.stderr or "")
        if m_mean and m_max:
            mean_db = float(m_mean.group(1))
            max_db = float(m_max.group(1))
            if mean_db < -60.0:
                add("Audio Level", "warn", f"Track appears silent (mean {mean_db:.1f} dB, peak {max_db:.1f} dB).")
            elif max_db > -0.1:
                add("Audio Level", "warn", f"Near clipping peak {max_db:.1f} dB (mean {mean_db:.1f} dB).")
            else:
                add("Audio Level", "pass", f"Healthy loudness (mean {mean_db:.1f} dB, peak {max_db:.1f} dB).")

    return _save_qc(dict(job), checks, db_path=db_path)


def _save_qc(job: dict[str, Any], checks: list[dict[str, str]], db_path: Optional[Path] = None) -> dict[str, Any]:
    statuses = {c["status"] for c in checks}
    overall = "fail" if "fail" in statuses else ("warn" if "warn" in statuses else "pass")
    passes = sum(1 for c in checks if c["status"] == "pass")
    warns = sum(1 for c in checks if c["status"] == "warn")
    fails = sum(1 for c in checks if c["status"] == "fail")
    summary = f"{passes} passed, {warns} warnings, {fails} failed"

    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO qc_reports (channel_id, project_id, render_job_id, overall_status, checks_json, summary, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job["channel_id"],
                job["project_id"],
                job["id"],
                overall,
                json.dumps(checks, ensure_ascii=False),
                summary,
                utc_now(),
            ),
        )
        qc_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM qc_reports WHERE id = ?", (qc_id,)).fetchone()

    log_history(
        module="quality_control",
        action="qc_completed",
        details=f"QC {overall.upper()} on render #{job['id']}: {summary}",
        channel_id=job["channel_id"],
        project_id=job["project_id"],
        db_path=db_path,
    )
    item = dict(row)
    item["checks"] = checks
    return item


def get_latest_qc(render_job_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM qc_reports WHERE render_job_id = ? ORDER BY id DESC LIMIT 1",
            (int(render_job_id),),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["checks"] = json.loads(item["checks_json"])
    return item


def list_qc_reports(channel_id: Optional[int] = None, limit: int = 50, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "WHERE q.channel_id = ?" if channel_id is not None else ""
    params: list[Any] = [int(channel_id), limit] if channel_id is not None else [limit]
    sql = f"""
        SELECT q.*, p.title AS project_title, c.name AS channel_name, rj.output_path, rj.job_type
        FROM qc_reports q
        JOIN projects p ON p.id = q.project_id
        JOIN channels c ON c.id = q.channel_id
        JOIN render_jobs rj ON rj.id = q.render_job_id
        {where}
        ORDER BY q.id DESC
        LIMIT ?
    """
    with db_session(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["checks"] = json.loads(item["checks_json"])
        out.append(item)
    return out
