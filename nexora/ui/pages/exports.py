"""Modules 17 & 18: Approval-Gated Export Manager & Production History."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from nexora.db import list_history
from nexora.services.channels import list_channels
from nexora.services.export_manager import export_approved_project, list_exports
from nexora.services.projects import list_projects
from nexora.ui.components import badge_html, format_bytes, render_hero


def render_exports_page() -> None:
    render_hero(
        "Export Manager & Production History",
        "Create final local YouTube release bundles ONLY for human-approved renders. NEXORA never uploads or publishes automatically.",
    )
    tab_export, tab_history = st.tabs(["Final Export Manager", "Production History"])

    with tab_export:
        approved_projects = list_projects(status="approved")
        left, right = st.columns([1.05, 1.2])
        with left:
            st.markdown("#### Package Approved Project")
            if not approved_projects:
                st.info(
                    "No approved projects ready for export. "
                    "Review and explicitly approve a completed render in **QC & Approval** to unlock final export."
                )
            else:
                sel = st.selectbox(
                    "Approved Project",
                    options=approved_projects,
                    format_func=lambda p: f"{p['title']} — {p['channel_name']} ({p['format_type']})",
                )
                with st.form("export_bundle_form"):
                    yt_title = st.text_input("YouTube Title", value=sel["title"])
                    yt_desc = st.text_area("YouTube Description (manual paste)", height=110)
                    yt_tags = st.text_input("Tags (comma-separated)", placeholder="topic, tutorial, guide")
                    notes = st.text_input("Export Notes (optional)")
                    st.caption("Creates a self-contained local folder with MP4, thumbnail, SRT, Kdenlive XML (if exported), metadata JSON, and SHA-256 manifest.")
                    if st.form_submit_button("Create Final Export Bundle", type="primary"):
                        try:
                            exp = export_approved_project(
                                project_id=sel["id"],
                                yt_title=yt_title,
                                yt_description=yt_desc,
                                yt_tags=yt_tags,
                                notes=notes,
                            )
                            st.success(f"Export bundle created at `{exp['export_dir']}` (manual upload only).")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

        with right:
            exports = list_exports()
            st.markdown(f"#### Completed Local Exports ({len(exports)})")
            if not exports:
                st.caption("No export bundles created yet.")
            for exp in exports:
                with st.container(border=True):
                    st.markdown(f"**{exp['project_title']}** — {exp['channel_name']}")
                    st.markdown(
                        badge_html("exported", "green") + badge_html(exp["format_type"], "indigo") + badge_html("manual upload", "slate"),
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"Folder: `{exp['export_dir']}`\n"
                        f"Size: {format_bytes(int(exp['file_size_bytes'] or 0))} • Approved by: **{exp['reviewer']}** • {exp['created_at'][:19]}"
                    )
                    vp = exp.get("video_path") or ""
                    if vp and Path(vp).exists():
                        with open(vp, "rb") as vf:
                            st.download_button(
                                "Download Final MP4",
                                data=vf.read(),
                                file_name=Path(vp).name,
                                mime="video/mp4",
                                key=f"dl_exp_mp4_{exp['id']}",
                            )

    with tab_history:
        channels = list_channels(include_archived=True)
        ch_opts = [None] + channels
        f1, f2, f3 = st.columns([1.2, 1.0, 0.8])
        with f1:
            sel_ch = st.selectbox("Filter Channel", ch_opts, format_func=lambda c: "All Channels" if c is None else c["name"])
        with f2:
            mod = st.selectbox(
                "Filter Module",
                ["all", "channels", "branding", "scripts", "scenes", "media", "subtitles", "projects", "assembly", "render_queue", "quality_control", "approval", "exports", "kdenlive", "audacity", "blender"],
            )
        with f3:
            limit = st.number_input("Max Rows", 20, 500, 100, step=20)
        events = list_history(
            channel_id=sel_ch["id"] if sel_ch else None,
            module=None if mod == "all" else mod,
            limit=int(limit),
        )
        if not events:
            st.caption("No history records matching the current filter.")
        else:
            df = pd.DataFrame(
                [
                    {
                        "Timestamp": e["created_at"],
                        "Channel": e.get("channel_name") or "—",
                        "Project": e.get("project_title") or "—",
                        "Module": e["module"],
                        "Action": e["action"],
                        "Details": e["details"],
                    }
                    for e in events
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.download_button(
                "Export History CSV",
                data=df.to_csv(index=False),
                file_name="nexora_production_history.csv",
                mime="text/csv",
            )
