"""Module 9: Subtitle Manager (SRT / VTT / ASS generation, import, timing edit, export)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from nexora.services.subtitles import (
    build_srt,
    build_vtt,
    generate_cues_from_scenes,
    list_subtitles,
    parse_srt_or_vtt,
    save_subtitle_track,
)
from nexora.ui.components import render_hero, select_channel_widget, select_project_widget


def render_subtitles_page() -> None:
    render_hero(
        "Subtitle Manager",
        "Auto-generate synchronized captions from project scenes, import SRT/VTT files, edit cue timings interactively, and export SRT / VTT / ASS.",
    )
    ch = select_channel_widget("Active Channel", key="sub_ch")
    if not ch:
        return
    proj = select_project_widget(channel_id=ch["id"], label="Select Project", key="sub_proj")
    if not proj:
        return

    tab_gen, tab_imp, tab_hist = st.tabs(["Generate & Edit Cues", "Import SRT / VTT", "Saved Subtitle Tracks"])

    with tab_gen:
        c1, c2, c3 = st.columns(3)
        with c1:
            max_words = st.slider("Max Words per Cue", 3, 14, 7)
        with c2:
            font_size = st.slider("Caption Font Size (ASS)", 24, 96, 54 if proj["format_type"] == "shorts" else 42)
        with c3:
            style_preset = st.selectbox("Style Preset", ["bold_popup", "clean_boxed", "minimal_lower"])

        state_key = f"sub_cues_proj_{proj['id']}"
        if st.button("Auto-generate Cues from Project Scenes", type="primary"):
            cues = generate_cues_from_scenes(proj["id"], max_words_per_cue=max_words)
            if not cues:
                st.warning("No narration or on-screen text found in project scenes.")
            else:
                st.session_state[state_key] = cues
                st.success(f"Generated {len(cues)} timed caption cues.")

        existing = list_subtitles(project_id=proj["id"])
        if state_key not in st.session_state and existing:
            st.session_state[state_key] = existing[0]["cues"]

        cues = st.session_state.get(state_key, [])
        df = pd.DataFrame(cues if cues else [{"start": 0.0, "end": 2.5, "text": ""}])
        edited_df = st.data_editor(
            df,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "start": st.column_config.NumberColumn("Start (s)", min_value=0.0, format="%.2f"),
                "end": st.column_config.NumberColumn("End (s)", min_value=0.1, format="%.2f"),
                "text": st.column_config.TextColumn("Subtitle Text", width="large"),
            },
            key=f"sub_editor_{proj['id']}",
        )

        track_title = st.text_input("Track Title", value="Main Subtitles")
        if st.button("Save Subtitle Track (SRT + VTT + ASS)", type="primary"):
            cleaned_cues = [
                {"start": float(r["start"]), "end": float(r["end"]), "text": str(r["text"]).strip()}
                for r in edited_df.to_dict(orient="records")
                if str(r.get("text", "")).strip()
            ]
            if not cleaned_cues:
                st.error("Add at least one non-empty caption cue.")
            else:
                saved = save_subtitle_track(
                    project_id=proj["id"],
                    cues=cleaned_cues,
                    title=track_title,
                    language=ch["language"],
                    style_preset=style_preset,
                    font_size=font_size,
                    width=proj["width"],
                    height=proj["height"],
                )
                st.session_state[state_key] = cleaned_cues
                st.success(f"Saved SRT, VTT, and ASS files inside `{ch['channel_uid']}/subtitles/`.")
                st.caption(f"SRT: `{saved['srt_path']}`")
                st.rerun()

    with tab_imp:
        st.markdown("#### Import Existing `.srt` or `.vtt`")
        up = st.file_uploader("Upload Subtitle File", type=["srt", "vtt"])
        imp_title = st.text_input("Imported Track Name", value="Imported Captions")
        if up is not None and st.button("Parse & Save Imported Track", type="primary"):
            parsed = parse_srt_or_vtt(up.getvalue().decode("utf-8", errors="replace"))
            if not parsed:
                st.error("No valid subtitle cues found in the uploaded file.")
            else:
                save_subtitle_track(
                    project_id=proj["id"],
                    cues=parsed,
                    title=imp_title,
                    language=ch["language"],
                    width=proj["width"],
                    height=proj["height"],
                )
                st.session_state[f"sub_cues_proj_{proj['id']}"] = parsed
                st.success(f"Imported {len(parsed)} cues.")
                st.rerun()

    with tab_hist:
        tracks = list_subtitles(project_id=proj["id"])
        if not tracks:
            st.caption("No subtitle tracks saved for this project yet.")
        for tr in tracks:
            with st.expander(f"{tr['title']} — {len(tr['cues'])} cues • {tr['language']} • {tr['created_at'][:19]}"):
                d1, d2, d3 = st.columns(3)
                with d1:
                    st.download_button(
                        "Download SRT",
                        data=build_srt(tr["cues"]),
                        file_name=Path(tr["srt_path"]).name if tr["srt_path"] else "subtitles.srt",
                        mime="text/plain",
                        key=f"dl_srt_{tr['id']}",
                    )
                with d2:
                    st.download_button(
                        "Download VTT",
                        data=build_vtt(tr["cues"]),
                        file_name=Path(tr["vtt_path"]).name if tr["vtt_path"] else "subtitles.vtt",
                        mime="text/vtt",
                        key=f"dl_vtt_{tr['id']}",
                    )
                with d3:
                    ass_text = Path(tr["ass_path"]).read_text(encoding="utf-8") if tr["ass_path"] and Path(tr["ass_path"]).exists() else ""
                    if ass_text:
                        st.download_button(
                            "Download ASS",
                            data=ass_text,
                            file_name=Path(tr["ass_path"]).name,
                            mime="text/plain",
                            key=f"dl_ass_{tr['id']}",
                        )
                st.code(build_srt(tr["cues"][:8]), language="text")
