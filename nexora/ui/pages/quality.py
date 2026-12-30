"""Modules 15 & 16: Quality Control (QC) & Preview / Human Approval Gate."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from nexora.services.export_manager import get_latest_approval, record_approval
from nexora.services.qc import get_latest_qc, list_qc_reports, run_qc_on_render
from nexora.services.render_queue import list_render_jobs
from nexora.ui.components import badge_html, format_bytes, render_hero, status_tone


def render_quality_page() -> None:
    render_hero(
        "Quality Control & Human Approval",
        "Inspect automated FFprobe checks, preview rendered video output inline, and record explicit approval before final export is unlocked.",
    )
    tab_review, tab_qc = st.tabs(["Preview & Approval Controls", "Automated QC Reports"])

    completed = list_render_jobs(status="completed", limit=40)

    with tab_review:
        if not completed:
            st.info("No completed renders yet. Run a render from **Render & Assembly** first.")
        else:
            sel = st.selectbox(
                "Select Completed Render to Preview",
                options=completed,
                format_func=lambda j: f"#{j['id']} [{j['job_type']}] {j['project_title']} — {j['channel_name']} (QC: {j.get('qc_status') or 'pending'})",
            )
            p_col, r_col = st.columns([1.15, 1.0])
            with p_col:
                out_p = sel.get("output_path") or ""
                if out_p and Path(out_p).exists():
                    st.video(out_p)
                    st.caption(
                        f"File: `{Path(out_p).name}` • {sel['width']}×{sel['height']} @ {sel['fps']}fps • "
                        f"{float(sel['duration_sec']):.2f}s • {format_bytes(int(sel['file_size_bytes'] or 0))}"
                    )
                else:
                    st.error("Rendered video file is missing on disk.")
                thumb_p = sel.get("thumbnail_path") or ""
                if thumb_p and Path(thumb_p).exists():
                    with st.expander("Preview Extracted Thumbnail"):
                        st.image(thumb_p, width=320)

            with r_col:
                st.markdown("#### Automated QC Summary")
                qc = get_latest_qc(sel["id"])
                if not qc:
                    if st.button("Run Quality Control Now", type="primary"):
                        qc = run_qc_on_render(sel["id"])
                        st.rerun()
                else:
                    st.markdown(
                        badge_html(f"QC: {qc['overall_status']}", status_tone(qc["overall_status"])) + f" {qc['summary']}",
                        unsafe_allow_html=True,
                    )
                    for chk in qc["checks"]:
                        icon = "✅" if chk["status"] == "pass" else ("⚠️" if chk["status"] == "warn" else "❌")
                        st.caption(f"{icon} **{chk['check']}** — {chk['detail']}")
                    if st.button("Re-run QC"):
                        run_qc_on_render(sel["id"])
                        st.rerun()

                st.divider()
                st.markdown("#### Human Approval Decision")
                prev_app = get_latest_approval(sel["project_id"], render_job_id=sel["id"])
                if prev_app:
                    st.markdown(
                        badge_html(prev_app["decision"], status_tone(prev_app["decision"]))
                        + f" by **{prev_app['reviewer']}** on `{prev_app['created_at'][:19]}`",
                        unsafe_allow_html=True,
                    )
                with st.form(f"approval_form_{sel['id']}"):
                    reviewer = st.text_input("Reviewer Name", value="local_user")
                    c_vis = st.checkbox("Visual framing & branding verified", value=True)
                    c_aud = st.checkbox("Audio clarity, sync & levels verified", value=True)
                    c_sub = st.checkbox("Subtitles / spelling verified", value=True)
                    c_pol = st.checkbox("Ready for manual YouTube upload (no auto-publish)", value=True)
                    notes = st.text_area("Review Notes", height=70)
                    col_a, col_c, col_r = st.columns(3)
                    with col_a:
                        approve_btn = st.form_submit_button("✅ Approve", type="primary")
                    with col_c:
                        changes_btn = st.form_submit_button("✏️ Request Changes")
                    with col_r:
                        reject_btn = st.form_submit_button("❌ Reject")
                    checklist = {"visual": c_vis, "audio": c_aud, "subtitles": c_sub, "manual_upload": c_pol}
                    if approve_btn:
                        record_approval(sel["id"], "approved", reviewer=reviewer, checklist=checklist, notes=notes)
                        st.success("Render approved! Final Export is now unlocked in **Exports & History**.")
                        st.rerun()
                    elif changes_btn:
                        record_approval(sel["id"], "changes_requested", reviewer=reviewer, checklist=checklist, notes=notes)
                        st.warning("Marked as changes requested.")
                        st.rerun()
                    elif reject_btn:
                        record_approval(sel["id"], "rejected", reviewer=reviewer, checklist=checklist, notes=notes)
                        st.error("Render rejected. Export remains locked.")
                        st.rerun()

    with tab_qc:
        reports = list_qc_reports(limit=40)
        if not reports:
            st.caption("No QC reports generated yet.")
        for rep in reports:
            with st.expander(f"Render #{rep['render_job_id']} — {rep['project_title']} • {rep['overall_status'].upper()} ({rep['summary']})"):
                for chk in rep["checks"]:
                    icon = "✅" if chk["status"] == "pass" else ("⚠️" if chk["status"] == "warn" else "❌")
                    st.write(f"{icon} **{chk['check']}**: {chk['detail']}")
