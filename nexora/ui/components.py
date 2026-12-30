"""Reusable NEXORA Streamlit UI components."""

from __future__ import annotations

import html
from typing import Any, Optional

import streamlit as st

from nexora.services.channels import list_channels
from nexora.services.projects import list_projects


def render_hero(title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="nx-hero">
            <h1>{html.escape(title)}</h1>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi(label: str, value: Any, sub: str = "") -> None:
    sub_html = f'<div class="nx-kpi-sub">{html.escape(sub)}</div>' if sub else ""
    st.markdown(
        f"""
        <div class="nx-kpi">
            <div class="nx-kpi-label">{html.escape(str(label))}</div>
            <div class="nx-kpi-value">{html.escape(str(value))}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def badge_html(text: str, tone: str = "slate") -> str:
    allowed = {"green", "amber", "red", "indigo", "cyan", "slate"}
    cls = tone if tone in allowed else "slate"
    return f'<span class="nx-badge nx-badge-{cls}">{html.escape(text.replace("_", " "))}</span>'


def status_tone(status: str) -> str:
    s = (status or "").lower()
    if s in ("pass", "completed", "approved", "exported", "online", "active"):
        return "green"
    if s in ("warn", "awaiting_approval", "ready_to_render", "queued", "rendering", "in_progress"):
        return "amber"
    if s in ("fail", "failed", "qc_failed", "rejected", "changes_requested"):
        return "red"
    if s in ("shorts",):
        return "cyan"
    if s in ("long_form",):
        return "indigo"
    return "slate"


def render_channel_card(ch: dict[str, Any]) -> None:
    primary = ch.get("primary_color") or "#6366F1"
    secondary = ch.get("secondary_color") or "#22D3EE"
    accent = ch.get("accent_color") or "#F59E0B"
    lang = ch.get("language") or "en"
    niche = ch.get("niche") or "General"
    fmt = "Shorts" if ch.get("default_format") == "shorts" else "Long-form"
    swatches = (
        f'<span class="nx-swatch" style="background:{html.escape(primary)}"></span>'
        f'<span class="nx-swatch" style="background:{html.escape(secondary)}"></span>'
        f'<span class="nx-swatch" style="background:{html.escape(accent)}"></span>'
    )
    st.markdown(
        f"""
        <div class="nx-card" style="border-left: 3px solid {html.escape(primary)};">
            <div class="nx-card-title">{html.escape(ch['name'])}</div>
            <div style="margin-bottom:0.4rem;">
                {badge_html(lang.upper(), 'indigo')}
                {badge_html(niche, 'cyan')}
                {badge_html(fmt, 'slate')}
            </div>
            <div class="nx-card-meta">
                ID: <code>{html.escape(ch['channel_uid'])}</code><br/>
                Projects: <b>{ch.get('project_count', 0)}</b> ({ch.get('shorts_count', 0)} Shorts / {ch.get('long_count', 0)} Long) &bull;
                Media: <b>{ch.get('media_count', 0)}</b> &bull;
                Scripts: <b>{ch.get('script_count', 0)}</b><br/>
                Brand Palette: {swatches} &bull; {ch.get('default_fps', 30)} fps &bull; {ch.get('disk_usage_mb', 0):.1f} MB
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_project_card(proj: dict[str, Any]) -> None:
    fmt = proj.get("format_type", "shorts")
    fmt_label = "9:16 SHORTS" if fmt == "shorts" else "16:9 LONG-FORM"
    st.markdown(
        f"""
        <div class="nx-card">
            <div class="nx-card-title">{html.escape(proj['title'])}</div>
            <div style="margin-bottom:0.4rem;">
                {badge_html(fmt_label, status_tone(fmt))}
                {badge_html(proj.get('status', 'draft'), status_tone(proj.get('status', 'draft')))}
            </div>
            <div class="nx-card-meta">
                Channel: <b>{html.escape(proj.get('channel_name', ''))}</b> &bull;
                {proj['width']}x{proj['height']} @ {proj['fps']}fps<br/>
                Scenes: <b>{proj.get('scene_count', 0)}</b> &bull;
                Timeline: <b>{float(proj.get('actual_duration_sec', 0)):.1f}s</b> / {float(proj.get('target_duration_sec', 0)):.0f}s &bull;
                Renders: <b>{proj.get('render_count', 0)}</b>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def select_channel_widget(label: str = "Active Channel", key: str = "active_channel_id", include_all: bool = False) -> Optional[dict[str, Any]]:
    channels = list_channels()
    if not channels:
        st.info("No channels yet. Create your first channel in **Channels & Branding**.")
        return None
    options: list[Optional[dict[str, Any]]] = ([None] + channels) if include_all else channels

    def _fmt(item: Optional[dict[str, Any]]) -> str:
        if item is None:
            return "All Channels"
        return f"{item['name']} ({item['language'].upper()} • {item['niche'] or 'General'})"

    default_idx = 0
    saved_id = st.session_state.get("nexora_selected_channel_id")
    if saved_id is not None and not include_all:
        for i, ch in enumerate(options):
            if ch and ch["id"] == saved_id:
                default_idx = i
                break

    chosen = st.selectbox(label, options=options, index=default_idx, format_func=_fmt, key=key)
    if chosen is not None:
        st.session_state["nexora_selected_channel_id"] = chosen["id"]
    return chosen


def select_project_widget(
    channel_id: Optional[int] = None,
    format_type: Optional[str] = None,
    label: str = "Project",
    key: str = "select_project",
) -> Optional[dict[str, Any]]:
    projects = list_projects(channel_id=channel_id, format_type=format_type)
    if not projects:
        st.info("No matching projects yet. Create one in **Shorts Projects** or **Long-form Projects**.")
        return None

    def _fmt(p: dict[str, Any]) -> str:
        tag = "9:16" if p["format_type"] == "shorts" else "16:9"
        return f"[{tag}] {p['title']} — {p['channel_name']} ({p['status']})"

    return st.selectbox(label, options=projects, format_func=_fmt, key=key)


def format_bytes(size: int) -> str:
    if size <= 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}" if unit != "B" else f"{size} B"
        size /= 1024
    return f"{size:.2f} TB"
