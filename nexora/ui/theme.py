"""Dark studio theme CSS for NEXORA Universal Video Creation Studio."""

from __future__ import annotations

import streamlit as st

STUDIO_CSS = """
<style>
:root {
    --nx-bg: #090D16;
    --nx-surface: #111827;
    --nx-surface-2: #161F33;
    --nx-border: #1F2A44;
    --nx-text: #F1F5F9;
    --nx-muted: #94A3B8;
    --nx-accent: #6366F1;
    --nx-cyan: #22D3EE;
    --nx-green: #10B981;
    --nx-amber: #F59E0B;
    --nx-red: #EF4444;
}

.stApp {
    background: radial-gradient(circle at 12% 0%, #111936 0%, #090D16 42%, #070A12 100%);
    color: var(--nx-text);
}

[data-testid="stSidebar"] {
    background: #0C1220;
    border-right: 1px solid var(--nx-border);
}

header[data-testid="stHeader"] {
    background: #090D16 !important;
    border-bottom: 1px solid rgba(31, 42, 68, 0.55);
}

[data-testid="stSidebar"] label,
[data-testid="stSidebar"] [data-testid="stRadio"] p {
    color: #E2E8F0 !important;
    font-weight: 500;
}

.nx-brand {
    padding: 0.75rem 0.6rem 0.9rem 0.6rem;
    border-bottom: 1px solid var(--nx-border);
    margin-bottom: 0.75rem;
}
.nx-brand-title {
    font-size: 1.32rem;
    font-weight: 800;
    letter-spacing: 0.14em;
    background: linear-gradient(90deg, #E2E8F0 0%, #818CF8 55%, #22D3EE 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    line-height: 1.2;
}
.nx-brand-sub {
    font-size: 0.72rem;
    color: var(--nx-muted);
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin-top: 0.2rem;
}

.nx-hero {
    background: linear-gradient(135deg, rgba(99, 102, 241, 0.16) 0%, rgba(17, 24, 39, 0.92) 55%, rgba(34, 211, 238, 0.10) 100%);
    border: 1px solid var(--nx-border);
    border-radius: 14px;
    padding: 1.2rem 1.4rem;
    margin-bottom: 1.1rem;
}
.nx-hero h1 {
    font-size: 1.55rem;
    margin: 0 0 0.25rem 0;
    font-weight: 800;
    color: var(--nx-text);
}
.nx-hero p {
    margin: 0;
    color: var(--nx-muted);
    font-size: 0.9rem;
}

.nx-kpi {
    background: var(--nx-surface);
    border: 1px solid var(--nx-border);
    border-radius: 12px;
    padding: 0.95rem 1.05rem;
    margin-bottom: 0.5rem;
    min-height: 112px;
}
.nx-kpi-label {
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--nx-muted);
    margin-bottom: 0.3rem;
}
.nx-kpi-value {
    font-size: 1.55rem;
    font-weight: 800;
    color: var(--nx-text);
    line-height: 1.1;
}
.nx-kpi-sub {
    font-size: 0.74rem;
    color: var(--nx-cyan);
    margin-top: 0.25rem;
}

.nx-card {
    background: var(--nx-surface);
    border: 1px solid var(--nx-border);
    border-radius: 12px;
    padding: 1rem 1.1rem;
    margin-bottom: 0.75rem;
    transition: border-color 0.15s ease;
}
.nx-card:hover {
    border-color: rgba(99, 102, 241, 0.6);
}
.nx-card-title {
    font-size: 1.02rem;
    font-weight: 700;
    color: var(--nx-text);
    margin-bottom: 0.25rem;
}
.nx-card-meta {
    font-size: 0.8rem;
    color: var(--nx-muted);
    line-height: 1.45;
}

.nx-badge {
    display: inline-block;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    margin-right: 0.3rem;
    border: 1px solid transparent;
}
.nx-badge-green { background: rgba(16,185,129,0.16); color: #34D399; border-color: rgba(16,185,129,0.35); }
.nx-badge-amber { background: rgba(245,158,11,0.16); color: #FBBF24; border-color: rgba(245,158,11,0.35); }
.nx-badge-red { background: rgba(239,68,68,0.16); color: #F87171; border-color: rgba(239,68,68,0.35); }
.nx-badge-indigo { background: rgba(99,102,241,0.18); color: #A5B4FC; border-color: rgba(99,102,241,0.4); }
.nx-badge-cyan { background: rgba(34,211,238,0.14); color: #67E8F9; border-color: rgba(34,211,238,0.35); }
.nx-badge-slate { background: rgba(148,163,184,0.14); color: #CBD5E1; border-color: rgba(148,163,184,0.28); }

.nx-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.25rem 0.65rem;
    border-radius: 8px;
    font-size: 0.74rem;
    font-weight: 600;
    margin: 0.15rem 0.25rem 0.15rem 0;
    background: var(--nx-surface-2);
    border: 1px solid var(--nx-border);
    color: var(--nx-text);
}

.nx-swatch {
    display: inline-block;
    width: 14px;
    height: 14px;
    border-radius: 4px;
    border: 1px solid rgba(255,255,255,0.25);
    vertical-align: middle;
    margin-right: 4px;
}

div[data-testid="stMetric"] {
    background: var(--nx-surface);
    border: 1px solid var(--nx-border);
    border-radius: 12px;
    padding: 0.7rem 0.9rem;
}

div.stButton > button[kind="primary"] {
    background: linear-gradient(90deg, #6366F1 0%, #4F46E5 100%);
    border: 1px solid #818CF8;
    color: #FFFFFF;
    font-weight: 600;
}
div.stButton > button {
    border-radius: 8px;
}

.nx-footer-note {
    font-size: 0.73rem;
    color: var(--nx-muted);
    margin-top: 0.6rem;
    border-top: 1px solid var(--nx-border);
    padding-top: 0.6rem;
}
</style>
"""


def inject_theme() -> None:
    st.markdown(STUDIO_CSS, unsafe_allow_html=True)
