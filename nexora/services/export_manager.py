"""Preview/Approval Gate and Final Export Manager (NO automatic uploading/publishing)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Optional

from nexora.db import db_session, log_history, utc_now
from nexora.services.channels import get_channel
from nexora.services.projects import get_project, update_project
from nexora.services.render_queue import get_render_job
from nexora.services.subtitles import get_latest_subtitle
from nexora.storage import get_channel_subdir, sha256_file, slugify, unique_destination


def record_approval(
    render_job_id: int,
    decision: str,
    reviewer: str = "local_user",
    checklist: Optional[dict[str, bool]] = None,
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Record explicit human approval/rejection decision for a rendered video."""
    if decision not in ("approved", "rejected", "changes_requested"):
        raise ValueError("Decision must be approved, rejected, or changes_requested.")
    job = get_render_job(render_job_id, db_path=db_path)
    if not job or job["status"] != "completed":
        raise ValueError("Only completed render jobs can be reviewed.")

    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO approvals (
                channel_id, project_id, render_job_id, decision, reviewer, checklist_json, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job["channel_id"],
                job["project_id"],
                int(render_job_id),
                decision,
                (reviewer or "local_user").strip(),
                json.dumps(checklist or {}, ensure_ascii=False),
                notes.strip(),
                now,
            ),
        )
        approval_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()

    if decision == "approved":
        update_project(job["project_id"], db_path=db_path, status="approved", approved_render_id=render_job_id)
    else:
        update_project(job["project_id"], db_path=db_path, status="changes_requested")

    log_history(
        module="approval",
        action=f"render_{decision}",
        details=f"Render #{render_job_id} marked '{decision}' by {reviewer}. {notes}".strip(),
        channel_id=job["channel_id"],
        project_id=job["project_id"],
        db_path=db_path,
    )
    return dict(row)


def get_latest_approval(project_id: int, render_job_id: Optional[int] = None, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    if render_job_id is not None:
        sql = "SELECT * FROM approvals WHERE project_id = ? AND render_job_id = ? ORDER BY id DESC LIMIT 1"
        params = (int(project_id), int(render_job_id))
    else:
        sql = "SELECT * FROM approvals WHERE project_id = ? ORDER BY id DESC LIMIT 1"
        params = (int(project_id),)
    with db_session(db_path) as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def export_approved_project(
    project_id: int,
    render_job_id: Optional[int] = None,
    yt_title: str = "",
    yt_description: str = "",
    yt_tags: str = "",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Create a final local export package ONLY after explicit human approval.

    Never uploads or publishes anywhere.
    """
    proj = get_project(project_id, db_path=db_path)
    if not proj:
        raise ValueError("Project not found.")
    ch = get_channel(proj["channel_id"], db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")

    target_job_id = render_job_id or proj.get("approved_render_id")
    if not target_job_id:
        raise PermissionError("Export blocked: explicit human approval is required before final export.")

    approval = get_latest_approval(project_id, render_job_id=int(target_job_id), db_path=db_path)
    if not approval or approval["decision"] != "approved":
        raise PermissionError("Export blocked: this render does not have an approved review decision.")

    job = get_render_job(int(target_job_id), db_path=db_path)
    if not job or not job["output_path"] or not Path(job["output_path"]).exists():
        raise FileNotFoundError("Approved render output file is missing on disk.")

    exports_root = get_channel_subdir(ch["channel_uid"], "exports")
    bundle_name = slugify(f"{proj['title']}_{proj['format_type']}_export", "export")
    bundle_dir = unique_destination(exports_root, bundle_name)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    # Copy video non-destructively
    src_video = Path(job["output_path"])
    dst_video = bundle_dir / f"{bundle_name}.mp4"
    shutil.copy2(src_video, dst_video)

    # Copy thumbnail if available
    dst_thumb = ""
    if job.get("thumbnail_path") and Path(job["thumbnail_path"]).exists():
        t_out = bundle_dir / f"{bundle_name}_thumbnail.jpg"
        shutil.copy2(job["thumbnail_path"], t_out)
        dst_thumb = str(t_out)

    # Copy subtitles if available
    dst_sub = ""
    sub = get_latest_subtitle(project_id, db_path=db_path)
    if sub and sub.get("srt_path") and Path(sub["srt_path"]).exists():
        s_out = bundle_dir / f"{bundle_name}.srt"
        shutil.copy2(sub["srt_path"], s_out)
        dst_sub = str(s_out)

    # Copy Kdenlive project XML if generated
    dst_kden = ""
    if proj.get("kdenlive_project_path") and Path(proj["kdenlive_project_path"]).exists():
        k_out = bundle_dir / f"{bundle_name}.kdenlive"
        shutil.copy2(proj["kdenlive_project_path"], k_out)
        dst_kden = str(k_out)

    metadata = {
        "channel_uid": ch["channel_uid"],
        "channel_name": ch["name"],
        "language": ch["language"],
        "format_type": proj["format_type"],
        "title": yt_title.strip() or proj["title"],
        "description": yt_description.strip(),
        "tags": [t.strip() for t in yt_tags.split(",") if t.strip()],
        "resolution": f"{job['width']}x{job['height']}",
        "fps": job["fps"],
        "duration_sec": job["duration_sec"],
        "auto_upload": False,
        "approved_by": approval["reviewer"],
        "approved_at": approval["created_at"],
    }
    meta_path = bundle_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "project_id": project_id,
        "render_job_id": int(target_job_id),
        "approval_id": approval["id"],
        "exported_at": utc_now(),
        "auto_publish": False,
        "files": {
            "video": {"path": dst_video.name, "sha256": sha256_file(dst_video), "bytes": dst_video.stat().st_size},
            "thumbnail": Path(dst_thumb).name if dst_thumb else "",
            "subtitles": Path(dst_sub).name if dst_sub else "",
            "kdenlive": Path(dst_kden).name if dst_kden else "",
            "metadata": meta_path.name,
        },
    }
    manifest_path = bundle_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO exports (
                channel_id, project_id, render_job_id, approval_id, export_dir,
                video_path, subtitle_path, thumbnail_path, metadata_path,
                kdenlive_path, manifest_path, file_size_bytes, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                proj["channel_id"],
                int(project_id),
                int(target_job_id),
                int(approval["id"]),
                str(bundle_dir),
                str(dst_video),
                dst_sub,
                dst_thumb,
                str(meta_path),
                dst_kden,
                str(manifest_path),
                dst_video.stat().st_size,
                notes.strip(),
                utc_now(),
            ),
        )
        export_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM exports WHERE id = ?", (export_id,)).fetchone()

    update_project(project_id, db_path=db_path, status="exported")
    log_history(
        module="exports",
        action="final_export_created",
        details=f"Exported approved bundle to {bundle_dir} (manual upload only)",
        channel_id=proj["channel_id"],
        project_id=project_id,
        db_path=db_path,
    )
    return dict(row)


def list_exports(channel_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "WHERE e.channel_id = ?" if channel_id is not None else ""
    params = (int(channel_id),) if channel_id is not None else ()
    sql = f"""
        SELECT e.*, p.title AS project_title, p.format_type, c.name AS channel_name, a.reviewer
        FROM exports e
        JOIN projects p ON p.id = e.project_id
        JOIN channels c ON c.id = e.channel_id
        JOIN approvals a ON a.id = e.approval_id
        {where}
        ORDER BY e.id DESC
    """
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
