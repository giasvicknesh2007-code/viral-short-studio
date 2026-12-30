"""Sequential single-worker SQLite Render Queue (16GB RAM safe, no background daemons)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from nexora.config import DEFAULT_FFMPEG_THREADS
from nexora.db import db_session, get_setting, log_history, utc_now
from nexora.services.projects import get_project, update_project
from nexora.services.qc import run_qc_on_render
from nexora.services.render_engine import render_project


def enqueue_render_job(
    project_id: int,
    job_type: str = "full_render",
    width: Optional[int] = None,
    height: Optional[int] = None,
    fps: Optional[int] = None,
    x264_preset: Optional[str] = None,
    crf: Optional[int] = None,
    threads: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    proj = get_project(project_id, db_path=db_path)
    if not proj:
        raise ValueError("Project not found.")
    if job_type not in ("preview", "full_render", "thumbnail"):
        raise ValueError("Invalid job_type.")
    now = utc_now()
    w = int(width or proj["width"])
    h = int(height or proj["height"])
    if job_type == "preview" and width is None and height is None:
        w = max(360, w // 2)
        h = max(360, h // 2)
    f = int(fps or proj["fps"])
    preset = x264_preset or ("ultrafast" if job_type == "preview" else proj["x264_preset"])
    crf_val = int(crf if crf is not None else (28 if job_type == "preview" else proj["crf"]))
    th = max(1, min(4, int(threads or get_setting("ffmpeg_threads", str(DEFAULT_FFMPEG_THREADS), db_path=db_path))))

    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO render_jobs (
                channel_id, project_id, job_type, status, progress_pct,
                width, height, fps, x264_preset, crf, threads, created_at
            ) VALUES (?, ?, ?, 'queued', 0.0, ?, ?, ?, ?, ?, ?, ?)
            """,
            (proj["channel_id"], int(project_id), job_type, w, h, f, preset, crf_val, th, now),
        )
        job_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM render_jobs WHERE id = ?", (job_id,)).fetchone()

    update_project(project_id, db_path=db_path, status="ready_to_render")
    log_history(
        module="render_queue",
        action="job_queued",
        details=f"Queued {job_type} job #{job_id} ({w}x{h} @ {f}fps, preset={preset})",
        channel_id=proj["channel_id"],
        project_id=project_id,
        db_path=db_path,
    )
    return dict(row)


def list_render_jobs(
    channel_id: Optional[int] = None,
    project_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 100,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if channel_id is not None:
        clauses.append("rj.channel_id = ?")
        params.append(int(channel_id))
    if project_id is not None:
        clauses.append("rj.project_id = ?")
        params.append(int(project_id))
    if status:
        clauses.append("rj.status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    sql = f"""
        SELECT rj.*, p.title AS project_title, p.format_type, c.name AS channel_name,
               (SELECT qr.overall_status FROM qc_reports qr WHERE qr.render_job_id = rj.id ORDER BY qr.id DESC LIMIT 1) AS qc_status
        FROM render_jobs rj
        JOIN projects p ON p.id = rj.project_id
        JOIN channels c ON c.id = rj.channel_id
        {where}
        ORDER BY rj.id DESC
        LIMIT ?
    """
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def get_render_job(job_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT rj.*, p.title AS project_title, p.format_type, c.name AS channel_name
            FROM render_jobs rj
            JOIN projects p ON p.id = rj.project_id
            JOIN channels c ON c.id = rj.channel_id
            WHERE rj.id = ?
            """,
            (int(job_id),),
        ).fetchone()
        return dict(row) if row else None


def cancel_render_job(job_id: int, db_path: Optional[Path] = None) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            "UPDATE render_jobs SET status = 'canceled', finished_at = ? WHERE id = ? AND status = 'queued'",
            (utc_now(), int(job_id)),
        )


def process_render_job(
    job_id: int,
    allow_missing_media_slate: bool = True,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Execute one render job synchronously and run automated Quality Control immediately after."""
    job = get_render_job(job_id, db_path=db_path)
    if not job:
        raise ValueError(f"Render job {job_id} not found.")
    if job["status"] not in ("queued", "failed"):
        raise ValueError(f"Job #{job_id} cannot run in status '{job['status']}'.")

    with db_session(db_path) as conn:
        conn.execute(
            "UPDATE render_jobs SET status = 'running', progress_pct = 2.0, started_at = ?, error_message = '' WHERE id = ?",
            (utc_now(), int(job_id)),
        )
    update_project(job["project_id"], db_path=db_path, status="rendering")

    def _cb(pct: float, msg: str) -> None:
        with db_session(db_path) as conn:
            conn.execute("UPDATE render_jobs SET progress_pct = ? WHERE id = ?", (round(pct, 1), int(job_id)))
        if progress_cb:
            progress_cb(pct, msg)

    try:
        result = render_project(
            project_id=job["project_id"],
            job_type=job["job_type"],
            width_override=job["width"],
            height_override=job["height"],
            fps_override=job["fps"],
            preset_override=job["x264_preset"],
            crf_override=job["crf"],
            threads_override=job["threads"],
            allow_missing_media_slate=allow_missing_media_slate,
            progress_cb=_cb,
            db_path=db_path,
        )
        with db_session(db_path) as conn:
            conn.execute(
                """
                UPDATE render_jobs
                SET status = 'completed', progress_pct = 100.0,
                    output_path = ?, thumbnail_path = ?, ffmpeg_command = ?, log_text = ?,
                    duration_sec = ?, file_size_bytes = ?, elapsed_sec = ?, finished_at = ?
                WHERE id = ?
                """,
                (
                    result["output_path"],
                    result["thumbnail_path"],
                    result["ffmpeg_command"],
                    result["log_text"],
                    result["duration_sec"],
                    result["file_size_bytes"],
                    result["elapsed_sec"],
                    utc_now(),
                    int(job_id),
                ),
            )

        qc = run_qc_on_render(job_id, db_path=db_path)
        new_status = "qc_failed" if qc["overall_status"] == "fail" else "awaiting_approval"
        update_project(
            job["project_id"],
            db_path=db_path,
            status=new_status,
            latest_render_path=result["output_path"],
        )
        log_history(
            module="render_queue",
            action="job_completed",
            details=f"Completed job #{job_id} in {result['elapsed_sec']}s ({result['duration_sec']}s video, QC={qc['overall_status']})",
            channel_id=job["channel_id"],
            project_id=job["project_id"],
            db_path=db_path,
        )
        return get_render_job(job_id, db_path=db_path) or {}
    except Exception as exc:
        with db_session(db_path) as conn:
            conn.execute(
                "UPDATE render_jobs SET status = 'failed', error_message = ?, finished_at = ? WHERE id = ?",
                (str(exc)[:1000], utc_now(), int(job_id)),
            )
        update_project(job["project_id"], db_path=db_path, status="in_progress")
        log_history(
            module="render_queue",
            action="job_failed",
            details=f"Job #{job_id} failed: {exc}",
            channel_id=job["channel_id"],
            project_id=job["project_id"],
            db_path=db_path,
        )
        raise


def run_next_queued_job(
    progress_cb: Optional[Callable[[float, str], None]] = None,
    db_path: Optional[Path] = None,
) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT id FROM render_jobs WHERE status = 'queued' ORDER BY id ASC LIMIT 1").fetchone()
    if not row:
        return None
    return process_render_job(int(row["id"]), progress_cb=progress_cb, db_path=db_path)
