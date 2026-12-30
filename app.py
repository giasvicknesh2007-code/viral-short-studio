"""NEXORA Universal Video Creation Studio — Local-First Streamlit Dashboard."""

from __future__ import annotations

import streamlit as st

from nexora.db import init_db
from nexora.ui.pages.animation_studio import render_animation_studio_page
from nexora.ui.pages.channels import render_channels_page
from nexora.ui.pages.dashboard import render_dashboard_page
from nexora.ui.pages.exports import render_exports_page
from nexora.ui.pages.media import render_media_page
from nexora.ui.pages.production import render_production_page
from nexora.ui.pages.projects import render_projects_page
from nexora.ui.pages.quality import render_quality_page
from nexora.ui.pages.scripts import render_scripts_page
from nexora.ui.pages.subtitles import render_subtitles_page
from nexora.ui.theme import inject_theme

st.set_page_config(
    page_title="NEXORA — Universal Video Creation Studio",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Initialize SQLite schema & persistent folders on startup (idempotent)
init_db()
inject_theme()

NAV_ITEMS = [
    ("Dashboard", "📊 Dashboard"),
    ("Channels", "📺 Channels & Branding"),
    ("Scripts", "📝 Scripts & Scenes"),
    ("Media", "🗂️ Media, Images & Audio"),
    ("Subtitles", "💬 Subtitle Manager"),
    ("Shorts", "📱 Shorts Projects (9:16)"),
    ("LongForm", "🖥️ Long-form Projects (16:9)"),
    ("Animation", "🎨 2D Animation Studio"),
    ("Production", "⚙️ Render & Assembly"),
    ("Quality", "✅ QC & Approval"),
    ("Exports", "📦 Exports & History"),
]

with st.sidebar:
    st.markdown(
        """
        <div class="nx-brand">
            <div class="nx-brand-title">NEXORA</div>
            <div class="nx-brand-sub">Universal Video Studio • Local</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    selected_key = st.radio(
        "Studio Modules",
        options=[k for k, _ in NAV_ITEMS],
        format_func=lambda k: dict(NAV_ITEMS)[k],
        label_visibility="collapsed",
    )
    st.markdown(
        """
        <div class="nx-footer-note">
            <b>Local-First Mode</b><br/>
            SQLite WAL &bull; CPU-only x264<br/>
            No paid APIs &bull; No auto-upload<br/>
            25 studio modules active
        </div>
        """,
        unsafe_allow_html=True,
    )

PAGE_ROUTER = {
    "Dashboard": render_dashboard_page,
    "Channels": render_channels_page,
    "Scripts": render_scripts_page,
    "Media": render_media_page,
    "Subtitles": render_subtitles_page,
    "Shorts": lambda: render_projects_page("shorts"),
    "LongForm": lambda: render_projects_page("long_form"),
    "Animation": render_animation_studio_page,
    "Production": render_production_page,
    "Quality": render_quality_page,
    "Exports": render_exports_page,
}

PAGE_ROUTER[selected_key]()
