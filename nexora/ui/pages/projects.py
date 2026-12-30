"""Modules 10 & 11: Shorts Project Manager (9:16) & Long-form Project Manager (16:9)."""

from __future__ import annotations

import streamlit as st

from nexora.config import CAMERA_MOTIONS, SUPPORTED_FPS, TRANSITIONS, X264_PRESETS
from nexora.services.media import list_media
from nexora.services.projects import (
    create_project,
    list_projects,
    sync_scene_durations_to_audio,
    update_project,
)
from nexora.services.scripts import (
    add_scene,
    delete_scene,
    list_scenes,
    list_scripts,
    update_scene,
)
from nexora.ui.components import render_hero, render_project_card, select_channel_widget


def render_projects_page(format_type: str = "shorts") -> None:
    is_short = format_type == "shorts"
    title = "Shorts Project Manager (9:16)" if is_short else "Long-form Project Manager (16:9)"
    subtitle = (
        "Vertical 1080×1920 H.264 MP4 + AAC Shorts with configurable duration, FPS, scene media binding, and audio sync."
        if is_short
        else "Landscape 1920×1080 H.264 MP4 + AAC Long-form videos with configurable duration, FPS, music beds, and scene timeline sync."
    )
    render_hero(title, subtitle)

    ch = select_channel_widget("Active Channel", key=f"proj_ch_{format_type}")
    if not ch:
        return

    tab_new, tab_manage, tab_timeline = st.tabs(["Create Project", f"All {('Shorts' if is_short else 'Long-form')} Projects", "Scene & Media Sync"])

    with tab_new:
        scripts = list_scripts(channel_id=ch["id"])
        script_opts: list = [None] + scripts
        default_w = ch["shorts_width"] if is_short else ch["long_width"]
        default_h = ch["shorts_height"] if is_short else ch["long_height"]
        default_dur = ch["default_duration_shorts"] if is_short else ch["default_duration_long"]

        with st.form(f"create_proj_{format_type}", clear_on_submit=True):
            ptitle = st.text_input("Project Title *", placeholder="Episode 01 — Hook & Breakdown")
            pscript = st.selectbox(
                "Link Script (optional — clones scene breakdown into project)",
                options=script_opts,
                format_func=lambda s: "None (start blank)" if s is None else f"{s['title']} ({s['scene_count']} scenes)",
            )
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                pw = st.number_input("Width", 360, 3840, int(default_w), step=2)
            with c2:
                ph = st.number_input("Height", 360, 3840, int(default_h), step=2)
            with c3:
                pfps = st.selectbox("FPS", list(SUPPORTED_FPS), index=list(SUPPORTED_FPS).index(ch["default_fps"]) if ch["default_fps"] in SUPPORTED_FPS else 2)
            with c4:
                pdur = st.number_input("Target Duration (s)", 5.0, 14400.0, float(default_dur), step=5.0)
            c5, c6, c7, c8 = st.columns(4)
            with c5:
                ppreset = st.selectbox("x264 Preset", X264_PRESETS, index=2)
            with c6:
                pcrf = st.slider("CRF Quality", 16, 30, 22)
            with c7:
                pburn = st.checkbox("Burn Subtitles", value=True)
            with c8:
                pwm = st.checkbox("Watermark Overlay", value=False)
            pnotes = st.text_area("Production Notes", height=70)
            if st.form_submit_button(f"Create {'Short' if is_short else 'Long-form'} Project", type="primary"):
                try:
                    created = create_project(
                        channel_id=ch["id"],
                        title=ptitle,
                        format_type=format_type,
                        script_id=pscript["id"] if pscript else None,
                        width=int(pw),
                        height=int(ph),
                        fps=int(pfps),
                        target_duration_sec=float(pdur),
                        x264_preset=ppreset,
                        crf=int(pcrf),
                        burn_subtitles=pburn,
                        include_watermark=pwm,
                        notes=pnotes,
                    )
                    st.session_state[f"active_proj_{format_type}"] = created["id"]
                    st.success(f"Created project **{created['title']}** ({created['width']}x{created['height']} @ {created['fps']}fps).")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with tab_manage:
        projects = list_projects(channel_id=ch["id"], format_type=format_type)
        if not projects:
            st.info(f"No {format_type.replace('_', ' ')} projects for **{ch['name']}** yet.")
        music_assets = list_media(channel_id=ch["id"], asset_types=["audio_music"])
        music_opts = [None] + music_assets

        for proj in projects:
            render_project_card(proj)
            with st.expander(f"Configure Settings: {proj['title']}"):
                with st.form(f"cfg_proj_{proj['id']}"):
                    c1, c2, c3 = st.columns(3)
                    with c1:
                        nw = st.number_input("Width", 360, 3840, int(proj["width"]), step=2)
                        nh = st.number_input("Height", 360, 3840, int(proj["height"]), step=2)
                    with c2:
                        nfps = st.selectbox("FPS", list(SUPPORTED_FPS), index=list(SUPPORTED_FPS).index(proj["fps"]) if proj["fps"] in SUPPORTED_FPS else 2)
                        ndur = st.number_input("Target Duration (s)", 5.0, 14400.0, float(proj["target_duration_sec"]), step=5.0)
                    with c3:
                        npreset = st.selectbox("x264 Preset", X264_PRESETS, index=X264_PRESETS.index(proj["x264_preset"]) if proj["x264_preset"] in X264_PRESETS else 2)
                        ncrf = st.slider("CRF", 16, 30, int(proj["crf"]))
                    cur_mus_idx = 0
                    for i, m in enumerate(music_opts):
                        if m and m["id"] == proj.get("music_media_id"):
                            cur_mus_idx = i
                            break
                    cm1, cm2, cm3, cm4 = st.columns([2, 1, 1, 1])
                    with cm1:
                        sel_mus = st.selectbox("Background Music Track", music_opts, index=cur_mus_idx, format_func=lambda m: "None" if m is None else f"{m['title']} ({m['duration_sec']:.1f}s)")
                    with cm2:
                        mvol = st.slider("Music Vol", 0.0, 1.0, float(proj.get("music_volume", 0.16)), 0.02)
                    with cm3:
                        nburn = st.checkbox("Burn Subs", value=bool(proj.get("burn_subtitles", 1)))
                    with cm4:
                        nwm = st.checkbox("Watermark", value=bool(proj.get("include_watermark", 0)))
                    if st.form_submit_button("Save Project Settings", type="primary"):
                        update_project(
                            proj["id"],
                            width=int(nw),
                            height=int(nh),
                            fps=int(nfps),
                            target_duration_sec=float(ndur),
                            x264_preset=npreset,
                            crf=int(ncrf),
                            music_media_id=sel_mus["id"] if sel_mus else None,
                            music_volume=float(mvol),
                            burn_subtitles=1 if nburn else 0,
                            include_watermark=1 if nwm else 0,
                        )
                        st.success("Updated project settings.")
                        st.rerun()

    with tab_timeline:
        projects = list_projects(channel_id=ch["id"], format_type=format_type)
        if not projects:
            st.info("Create a project first to attach images, audio clips, and sync timings.")
            return
        sel = st.selectbox(
            "Select Project Timeline",
            options=projects,
            format_func=lambda p: f"{p['title']} ({p['scene_count']} scenes • {float(p['actual_duration_sec']):.1f}s)",
            key=f"tl_sel_{format_type}",
        )
        c_sync1, c_sync2 = st.columns([2, 1])
        with c_sync1:
            st.caption(f"Current timeline length: **{float(sel['actual_duration_sec']):.2f}s** • Format: `{sel['width']}x{sel['height']} @ {sel['fps']}fps`")
        with c_sync2:
            if st.button("Sync Scene Durations to Audio", type="primary", key=f"sync_{sel['id']}"):
                res = sync_scene_durations_to_audio(sel["id"])
                st.success(f"Synced {res['synced_scenes']}/{res['total_scenes']} scenes → total {res['total_duration_sec']:.2f}s")
                st.rerun()

        images = [None] + list_media(channel_id=ch["id"], asset_types=["image", "blender_render", "character_ref"])
        audios = [None] + list_media(channel_id=ch["id"], asset_types=["audio_voice", "audio_sfx"])
        videos = [None] + list_media(channel_id=ch["id"], asset_types=["video", "blender_render"])
        scenes = list_scenes(project_id=sel["id"])

        for sc in scenes:
            img_tag = "🖼️" if sc.get("image_path") or sc.get("video_path") else "⚠️"
            aud_tag = "🎙️" if sc.get("audio_path") else "🔇"
            with st.expander(f"#{sc['scene_order']:02d} {img_tag}{aud_tag} {sc['title']} — {sc['start_sec']:.1f}s ({sc['duration_sec']:.1f}s)"):
                with st.form(f"tl_sc_{sc['id']}"):
                    col1, col2, col3, col4 = st.columns(4)
                    with col1:
                        sorder = st.number_input("Order", 1, 500, int(sc["scene_order"]))
                    with col2:
                        sdur = st.number_input("Duration (s)", 0.5, 300.0, float(sc["duration_sec"]), 0.25)
                    with col3:
                        spause = st.number_input("Pause After (s)", 0.0, 5.0, float(sc["pause_after_sec"]), 0.05)
                    with col4:
                        svol = st.slider("VO Vol", 0.0, 2.0, float(sc["audio_volume"]), 0.05)

                    mc1, mc2, mc3 = st.columns(3)
                    cur_im = next((i for i, m in enumerate(images) if m and m["id"] == sc.get("image_media_id")), 0)
                    cur_au = next((i for i, m in enumerate(audios) if m and m["id"] == sc.get("audio_media_id")), 0)
                    cur_vi = next((i for i, m in enumerate(videos) if m and m["id"] == sc.get("video_media_id")), 0)
                    with mc1:
                        sel_im = st.selectbox("Image Asset", images, index=cur_im, format_func=lambda m: "None" if m is None else f"{m['title']} ({m['width']}x{m['height']})")
                    with mc2:
                        sel_au = st.selectbox("Voice/Audio Clip", audios, index=cur_au, format_func=lambda m: "None" if m is None else f"{m['title']} ({m['duration_sec']:.1f}s)")
                    with mc3:
                        sel_vi = st.selectbox("Video Clip (overrides image)", videos, index=cur_vi, format_func=lambda m: "None" if m is None else f"{m['title']} ({m['duration_sec']:.1f}s)")

                    cc1, cc2 = st.columns(2)
                    with cc1:
                        scam = st.selectbox("Camera Motion", list(CAMERA_MOTIONS), index=list(CAMERA_MOTIONS).index(sc["camera_motion"]) if sc["camera_motion"] in CAMERA_MOTIONS else 1)
                    with cc2:
                        strans = st.selectbox("Transition", list(TRANSITIONS), index=list(TRANSITIONS).index(sc["transition"]) if sc["transition"] in TRANSITIONS else 0)
                    snarr = st.text_area("Narration", value=sc["narration"] or "", height=65)
                    cs, cd = st.columns([3, 1])
                    with cs:
                        if st.form_submit_button("Save Scene Assignment"):
                            update_scene(
                                sc["id"],
                                scene_order=int(sorder),
                                duration_sec=float(sdur),
                                pause_after_sec=float(spause),
                                audio_volume=float(svol),
                                image_media_id=sel_im["id"] if sel_im else None,
                                audio_media_id=sel_au["id"] if sel_au else None,
                                video_media_id=sel_vi["id"] if sel_vi else None,
                                camera_motion=scam,
                                transition=strans,
                                narration=snarr,
                            )
                            st.success("Scene updated.")
                            st.rerun()
                    with cd:
                        if st.form_submit_button("Delete Scene"):
                            delete_scene(sc["id"])
                            st.rerun()

        with st.expander("Add Scene to Project Timeline"):
            with st.form(f"add_tl_sc_{sel['id']}", clear_on_submit=True):
                nt = st.text_input("Title", value=f"Scene {len(scenes) + 1:02d}")
                nn = st.text_area("Narration", height=65)
                nd = st.number_input("Duration (s)", 0.5, 300.0, 4.0, 0.5)
                if st.form_submit_button("Add Scene", type="primary"):
                    add_scene(channel_id=ch["id"], project_id=sel["id"], title=nt, narration=nn, duration_sec=float(nd))
                    st.success("Added scene.")
                    st.rerun()
