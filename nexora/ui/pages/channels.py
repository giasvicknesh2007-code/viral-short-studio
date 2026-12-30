"""Modules 2 & 3: Unlimited Channel Manager & Channel Branding Manager."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from nexora.config import SUPPORTED_FPS
from nexora.services.channels import (
    add_character_ref,
    create_channel,
    delete_character_ref,
    list_channels,
    list_character_refs,
    save_branding_asset,
    update_branding,
    update_channel,
)
from nexora.ui.components import render_channel_card, render_hero, select_channel_widget


def render_channels_page() -> None:
    render_hero(
        "Channels & Branding Manager",
        "Create unlimited YouTube channels with isolated media folders, branding kits, character identity references, and independent histories.",
    )

    tab_manage, tab_brand, tab_chars = st.tabs(
        ["Unlimited Channel Manager", "Branding Kit & Visual Identity", "Character Identity References"]
    )

    with tab_manage:
        c_create, c_list = st.columns([1.0, 1.25])
        with c_create:
            st.markdown("#### Create New Channel")
            with st.form("create_channel_form", clear_on_submit=True):
                name = st.text_input("Channel Name *", placeholder="e.g., Daily Science Lab")
                handle = st.text_input("Handle (optional)", placeholder="@yourchannel")
                col1, col2 = st.columns(2)
                with col1:
                    language = st.text_input("Language Code", value="en", help="e.g., en, ta, hi, es, fr")
                    default_format = st.selectbox("Default Format", ["shorts", "long_form"], format_func=lambda x: "Shorts (9:16)" if x == "shorts" else "Long-form (16:9)")
                    default_fps = st.selectbox("Default Frame Rate", list(SUPPORTED_FPS), index=2)
                with col2:
                    niche = st.text_input("Niche / Topic", placeholder="e.g., Tech explainers, History")
                    shorts_dur = st.number_input("Default Shorts Duration (s)", 10.0, 180.0, 35.0, step=5.0)
                    long_dur = st.number_input("Default Long-form Duration (s)", 30.0, 14400.0, 300.0, step=30.0)
                col_r1, col_r2 = st.columns(2)
                with col_r1:
                    sw = st.number_input("Shorts Width", 360, 2160, 1080, step=2)
                    lw = st.number_input("Long-form Width", 640, 3840, 1920, step=2)
                with col_r2:
                    sh = st.number_input("Shorts Height", 640, 3840, 1920, step=2)
                    lh = st.number_input("Long-form Height", 360, 2160, 1080, step=2)
                voice_pref = st.text_input("Voice Preference (optional)", placeholder="e.g., local WAV narrator / en-US voice")
                description = st.text_area("Channel Description / Positioning", height=80)
                if st.form_submit_button("Create Isolated Channel", type="primary"):
                    try:
                        created = create_channel(
                            name=name,
                            handle=handle,
                            language=language,
                            niche=niche,
                            description=description,
                            default_format=default_format,
                            shorts_width=int(sw),
                            shorts_height=int(sh),
                            long_width=int(lw),
                            long_height=int(lh),
                            default_fps=int(default_fps),
                            default_duration_shorts=float(shorts_dur),
                            default_duration_long=float(long_dur),
                            voice_preference=voice_pref,
                        )
                        st.session_state["nexora_selected_channel_id"] = created["id"]
                        st.success(f"Channel **{created['name']}** created with isolated folder `{created['folder_path']}`.")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))

        with c_list:
            show_arch = st.checkbox("Include archived channels", value=False)
            channels = list_channels(include_archived=show_arch)
            st.markdown(f"#### Channels ({len(channels)})")
            if not channels:
                st.info("No channels created yet. Use the form on the left to add one or more channels.")
            for ch in channels:
                render_channel_card(ch)
                with st.expander(f"Edit / Folder: {ch['name']}"):
                    st.caption(f"Isolated folder: `{ch['folder_path']}`")
                    with st.form(f"edit_ch_{ch['id']}"):
                        new_name = st.text_input("Name", value=ch["name"])
                        e1, e2 = st.columns(2)
                        with e1:
                            new_lang = st.text_input("Language", value=ch["language"])
                            new_fps = st.selectbox("FPS", list(SUPPORTED_FPS), index=list(SUPPORTED_FPS).index(ch["default_fps"]) if ch["default_fps"] in SUPPORTED_FPS else 2)
                        with e2:
                            new_niche = st.text_input("Niche", value=ch["niche"])
                            new_status = st.selectbox("Status", ["active", "archived"], index=0 if ch["status"] == "active" else 1)
                        new_desc = st.text_area("Description", value=ch.get("description") or "", height=70)
                        if st.form_submit_button("Save Channel Updates"):
                            update_channel(
                                ch["id"],
                                name=new_name,
                                language=new_lang,
                                niche=new_niche,
                                default_fps=int(new_fps),
                                status=new_status,
                                description=new_desc,
                            )
                            st.success("Channel updated.")
                            st.rerun()

    with tab_brand:
        ch = select_channel_widget("Select Channel to Brand", key="brand_ch")
        if ch:
            st.caption(f"Branding assets are saved non-destructively inside `{ch['folder_path']}/branding/`.")
            b1, b2 = st.columns(2)
            with b1:
                with st.form(f"brand_colors_{ch['id']}"):
                    st.markdown("##### Palette, Typography & Captions")
                    p_col = st.color_picker("Primary Color", ch.get("primary_color") or "#6366F1")
                    s_col = st.color_picker("Secondary Color", ch.get("secondary_color") or "#22D3EE")
                    a_col = st.color_picker("Accent Color", ch.get("accent_color") or "#F59E0B")
                    bg_col = st.color_picker("Background Color", ch.get("background_color") or "#0F172A")
                    font = st.text_input("Font Family", value=ch.get("font_family") or "Poppins-ExtraBold")
                    cap_style = st.selectbox(
                        "Caption Style",
                        ["bold_popup", "clean_boxed", "minimal_lower"],
                        index=["bold_popup", "clean_boxed", "minimal_lower"].index(ch.get("caption_style") or "bold_popup")
                        if (ch.get("caption_style") in ("bold_popup", "clean_boxed", "minimal_lower"))
                        else 0,
                    )
                    cap_pos = st.selectbox("Caption Position", ["bottom", "center", "top"], index=["bottom", "center", "top"].index(ch.get("caption_position") or "bottom"))
                    wm_op = st.slider("Watermark Opacity", 0.1, 1.0, float(ch.get("watermark_opacity") or 0.75), 0.05)
                    tone = st.text_area("Editorial & Tone Guidelines", value=ch.get("tone_guidelines") or "", height=80)
                    if st.form_submit_button("Save Branding Profile", type="primary"):
                        update_branding(
                            ch["id"],
                            primary_color=p_col,
                            secondary_color=s_col,
                            accent_color=a_col,
                            background_color=bg_col,
                            font_family=font,
                            caption_style=cap_style,
                            caption_position=cap_pos,
                            watermark_opacity=wm_op,
                            tone_guidelines=tone,
                        )
                        st.success("Branding profile saved.")
                        st.rerun()

            with b2:
                st.markdown("##### Logo, Banner, Watermark, Intro & Outro")
                for slot, label, types in [
                    ("logo", "Channel Logo", ["png", "jpg", "jpeg", "webp"]),
                    ("banner", "Channel Banner", ["png", "jpg", "jpeg", "webp"]),
                    ("watermark", "Video Watermark (PNG)", ["png", "webp"]),
                    ("intro", "Intro Clip", ["mp4", "mov", "mkv"]),
                    ("outro", "Outro Clip", ["mp4", "mov", "mkv"]),
                ]:
                    current = ch.get(f"{slot}_path") or ""
                    if current and Path(current).exists():
                        st.caption(f"Current {label}: `{Path(current).name}`")
                        if slot in ("logo", "banner", "watermark"):
                            st.image(current, width=140 if slot != "banner" else 300)
                    uploaded = st.file_uploader(f"Upload {label}", type=types, key=f"up_{slot}_{ch['id']}")
                    if uploaded is not None and st.button(f"Save {label}", key=f"btn_{slot}_{ch['id']}"):
                        saved = save_branding_asset(ch["id"], slot, uploaded.name, uploaded.getvalue())
                        st.success(f"Saved {label} non-destructively: `{saved.name}`")
                        st.rerun()

    with tab_chars:
        ch = select_channel_widget("Select Channel for Characters", key="char_ch")
        if ch:
            left, right = st.columns([1.0, 1.2])
            with left:
                st.markdown("#### Add Character Identity Reference")
                with st.form(f"char_form_{ch['id']}", clear_on_submit=True):
                    cname = st.text_input("Character Name *")
                    crole = st.text_input("Role", placeholder="Host, Narrator, Mascot...")
                    cdesc = st.text_area("Appearance & Personality", height=70)
                    canchor = st.text_area("Consistent Visual Prompt Anchor", placeholder="Exact clothes, hair, lighting, art style...", height=70)
                    cvoice = st.text_input("Voice / Delivery Notes")
                    cimg = st.file_uploader("Reference Image (optional)", type=["png", "jpg", "jpeg", "webp"])
                    if st.form_submit_button("Save Character Reference", type="primary"):
                        try:
                            add_character_ref(
                                ch["id"],
                                name=cname,
                                role=crole,
                                description=cdesc,
                                visual_anchor=canchor,
                                voice_notes=cvoice,
                                image_filename=cimg.name if cimg else None,
                                image_bytes=cimg.getvalue() if cimg else None,
                            )
                            st.success(f"Saved character '{cname}'.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

            with right:
                refs = list_character_refs(ch["id"])
                st.markdown(f"#### Saved Characters ({len(refs)})")
                if not refs:
                    st.caption("No character identity references registered for this channel yet.")
                for ref in refs:
                    with st.container(border=True):
                        c1, c2 = st.columns([1, 2.2])
                        with c1:
                            p = ref.get("reference_image_path") or ""
                            if p and Path(p).exists():
                                st.image(p, use_container_width=True)
                            else:
                                st.caption("No reference image")
                        with c2:
                            st.markdown(f"**{ref['name']}** — *{ref['role'] or 'Character'}*")
                            if ref["description"]:
                                st.write(ref["description"])
                            if ref["visual_anchor"]:
                                st.code(ref["visual_anchor"], language="text")
                            if ref["voice_notes"]:
                                st.caption(f"Voice: {ref['voice_notes']}")
                            if st.button("Remove entry (keep file)", key=f"del_char_{ref['id']}"):
                                delete_character_ref(ref["id"])
                                st.rerun()
