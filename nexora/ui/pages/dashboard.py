"""Module 1: Studio Dashboard — overview, KPIs, channel/project cards, render queue & system health."""

from __future__ import annotations

import streamlit as st

from nexora.config import (
    DEFAULT_CRF,
    DEFAULT_FFMPEG_THREADS,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    DEFAULT_X264_PRESET,
    X264_PRESETS,
    get_disk_and_memory_info,
    get_system_tools,
)
from nexora.db import get_setting, list_history, set_setting
from nexora.services.channels import list_channels
from nexora.services.export_manager import list_exports
from nexora.services.media import list_media
from nexora.services.projects import list_projects
from nexora.services.render_queue import list_render_jobs
from nexora.ui.components import (
    badge_html,
    format_bytes,
    render_channel_card,
    render_hero,
    render_kpi,
    render_project_card,
    status_tone,
)


def render_dashboard_page() -> None:
    render_hero(
        "NEXORA Production Control Room",
        "Local-first universal YouTube studio • Unlimited isolated channels • Shorts (9:16) & Long-form (16:9) • Human-approved exports only.",
    )

    channels = list_channels()
    projects = list_projects()
    media = list_media()
    jobs = list_render_jobs(limit=20)
    exports = list_exports()
    hw = get_disk_and_memory_info()

    queued = sum(1 for j in jobs if j["status"] == "queued")
    awaiting = sum(1 for p in projects if p["status"] == "awaiting_approval")

    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        render_kpi("Channels", len(channels), "Isolated profiles")
    with k2:
        shorts_n = sum(1 for p in projects if p["format_type"] == "shorts")
        long_n = sum(1 for p in projects if p["format_type"] == "long_form")
        render_kpi("Projects", len(projects), f"{shorts_n} Shorts • {long_n} Long-form")
    with k3:
        render_kpi("Media Assets", len(media), "Non-destructive vault")
    with k4:
        render_kpi("Render Queue", queued, f"{awaiting} awaiting approval")
    with k5:
        render_kpi("Exports", len(exports), "Manual upload only")

    st.markdown("#### Workstation & Local Toolchain")
    ollama_url = get_setting("ollama_url", DEFAULT_OLLAMA_URL)
    blender_bin = get_setting("blender_bin", "blender")
    tools = get_system_tools(ollama_url=ollama_url, blender_bin=blender_bin)

    import re

    pills = []
    for key in ("ffmpeg", "ffprobe", "opentoonz", "krita", "blender", "kdenlive", "audacity", "ollama"):
        t = tools[key]
        dot = "🟢" if t.available else "⚪"
        if t.available:
            m = re.search(r"version\s+([\w.\-]+)", t.version)
            ver = m.group(1) if m else t.version.split("Copyright")[0].strip()[:24]
        else:
            ver = "Optional / Offline"
        pills.append(f'<span class="nx-pill">{dot} <b>{t.name}</b>: {ver}</span>')
    pills.append(
        f'<span class="nx-pill">💾 Disk Free: <b>{hw["disk_free_gb"]} GB</b> / {hw["disk_total_gb"]} GB</span>'
    )
    pills.append(
        f'<span class="nx-pill">🧠 RAM Avail: <b>{hw["ram_available_gb"]} GB</b> / {hw["ram_total_gb"]} GB ({int(hw["cpu_count"])} vCPU)</span>'
    )
    st.markdown("".join(pills), unsafe_allow_html=True)

    st.divider()
    left, right = st.columns([1.15, 1.0])

    with left:
        st.markdown("#### Active Channels")
        if not channels:
            st.info(
                "Start by creating your first YouTube channel profile in **Channels & Branding**. "
                "NEXORA keeps every channel's branding, scripts, media, renders, and history completely isolated."
            )
        else:
            for ch in channels[:6]:
                render_channel_card(ch)

        st.markdown("#### Recent Projects")
        if not projects:
            st.caption("No video projects yet. Create a Short (9:16) or Long-form (16:9) project from the sidebar.")
        else:
            for proj in projects[:5]:
                render_project_card(proj)

    with right:
        st.markdown("#### Render Queue & Progress")
        if not jobs:
            st.caption("No render jobs have been queued yet.")
        else:
            for job in jobs[:6]:
                st.markdown(
                    f"""
                    <div class="nx-card">
                        <div class="nx-card-title">#{job['id']} &bull; {job['project_title']}</div>
                        <div style="margin-bottom:0.35rem;">
                            {badge_html(job['status'], status_tone(job['status']))}
                            {badge_html(job['job_type'], 'indigo')}
                            {badge_html('QC: ' + (job.get('qc_status') or 'pending'), status_tone(job.get('qc_status') or 'slate'))}
                        </div>
                        <div class="nx-card-meta">
                            {job['channel_name']} &bull; {job['width']}x{job['height']} @ {job['fps']}fps &bull;
                            {format_bytes(int(job.get('file_size_bytes') or 0))} &bull; {float(job.get('elapsed_sec') or 0):.1f}s
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.progress(min(1.0, max(0.0, float(job.get("progress_pct", 0.0)) / 100.0)))

        st.markdown("#### Recent Activity")
        events = list_history(limit=8)
        if not events:
            st.caption("Activity log will appear here as you create channels, scripts, media, and renders.")
        else:
            for ev in events:
                st.caption(f"`{ev['created_at'][11:19]}` **{ev['module']}** · {ev['action']} — {ev['details']}")

    with st.expander("Hardware & Local Integration Settings (16 GB RAM CPU-only)", expanded=False):
        with st.form("studio_settings_form"):
            c1, c2, c3 = st.columns(3)
            with c1:
                new_ollama_url = st.text_input("Ollama API URL", value=get_setting("ollama_url", DEFAULT_OLLAMA_URL))
                new_ollama_model = st.text_input("Ollama Model", value=get_setting("ollama_model", DEFAULT_OLLAMA_MODEL))
            with c2:
                new_blender = st.text_input("Blender Binary Path", value=get_setting("blender_bin", "blender"))
                new_threads = st.number_input(
                    "Max FFmpeg CPU Threads",
                    min_value=1,
                    max_value=4,
                    value=int(get_setting("ffmpeg_threads", str(DEFAULT_FFMPEG_THREADS))),
                )
            with c3:
                cur_preset = get_setting("default_x264_preset", DEFAULT_X264_PRESET)
                preset_idx = X264_PRESETS.index(cur_preset) if cur_preset in X264_PRESETS else 2
                new_preset = st.selectbox("Default x264 Preset", X264_PRESETS, index=preset_idx)
                new_crf = st.slider("Default CRF Quality (lower = sharper)", 16, 30, int(get_setting("default_crf", str(DEFAULT_CRF))))
            st.caption("Safety lock: Automatic publishing/uploading is permanently disabled in NEXORA.")
            if st.form_submit_button("Save Local Settings", type="primary"):
                set_setting("ollama_url", new_ollama_url.strip())
                set_setting("ollama_model", new_ollama_model.strip())
                set_setting("blender_bin", new_blender.strip())
                set_setting("ffmpeg_threads", str(int(new_threads)))
                set_setting("default_x264_preset", new_preset)
                set_setting("default_crf", str(int(new_crf)))
                st.success("Studio settings saved to SQLite.")
                st.rerun()
