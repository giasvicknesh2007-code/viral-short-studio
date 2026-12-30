"""Modules 4 & 5: Story & Script Manager and Scene Breakdown Manager."""

from __future__ import annotations

import streamlit as st

from nexora.config import CAMERA_MOTIONS, TRANSITIONS
from nexora.services.integrations import generate_script_with_ollama, ollama_health
from nexora.services.scripts import (
    add_scene,
    create_script,
    delete_scene,
    generate_scene_breakdown_from_script,
    import_script_file,
    list_scenes,
    list_scripts,
    update_scene,
    update_script,
)
from nexora.ui.components import render_hero, select_channel_widget


def render_scripts_page() -> None:
    render_hero(
        "Stories, Scripts & Scene Breakdown",
        "Write, import (.txt / .md / story .json), or draft locally with optional Ollama Qwen2.5 1.5B, then split into timed scenes.",
    )
    ch = select_channel_widget("Active Channel", key="scripts_ch")
    if not ch:
        return

    tab_write, tab_import, tab_ai, tab_scenes = st.tabs(
        ["Story & Script Editor", "Import Script File", "Local AI Draft (Ollama)", "Scene Breakdown Manager"]
    )

    with tab_write:
        left, right = st.columns([1.15, 1.0])
        with left:
            st.markdown("#### Create New Script")
            with st.form("new_script_form", clear_on_submit=True):
                title = st.text_input("Script Title *")
                c1, c2 = st.columns(2)
                with c1:
                    fmt = st.selectbox("Format", ["shorts", "long_form"], format_func=lambda x: "Shorts (9:16)" if x == "shorts" else "Long-form (16:9)")
                    lang = st.text_input("Language", value=ch["language"])
                with c2:
                    target_dur = st.number_input("Target Duration (s)", 10.0, 14400.0, 35.0, step=5.0)
                    status = st.selectbox("Status", ["draft", "ready"])
                hook = st.text_area("Hook (Opening 3 seconds)", height=65)
                body = st.text_area("Main Story / Script Body *", height=170)
                cta = st.text_input("Closing Call-to-Action (optional)")
                if st.form_submit_button("Save Script", type="primary"):
                    try:
                        sc = create_script(
                            channel_id=ch["id"],
                            title=title,
                            format_type=fmt,
                            language=lang,
                            hook=hook,
                            body=body,
                            cta=cta,
                            target_duration_sec=float(target_dur),
                            status=status,
                        )
                        st.success(f"Saved script **{sc['title']}** ({sc['word_count']} words).")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))

        with right:
            scripts = list_scripts(channel_id=ch["id"])
            st.markdown(f"#### Saved Scripts ({len(scripts)})")
            if not scripts:
                st.caption("No scripts for this channel yet.")
            for sc in scripts:
                with st.expander(f"{sc['title']} — {sc['format_type']} • {sc['word_count']}w • {sc['scene_count']} scenes"):
                    st.caption(f"Source: `{sc['source']}` • Language: `{sc['language']}` • File: `{sc['source_file_path']}`")
                    with st.form(f"upd_sc_{sc['id']}"):
                        nhook = st.text_area("Hook", value=sc["hook"] or "", height=60)
                        nbody = st.text_area("Body", value=sc["body"] or "", height=140)
                        ncta = st.text_input("CTA", value=sc["cta"] or "")
                        nstat = st.selectbox("Status", ["draft", "ready", "archived"], index=["draft", "ready", "archived"].index(sc["status"]))
                        if st.form_submit_button("Update Script"):
                            update_script(sc["id"], hook=nhook, body=nbody, cta=ncta, status=nstat)
                            st.success("Script updated.")
                            st.rerun()
                    if st.button("Auto-generate Scene Breakdown", key=f"bd_{sc['id']}"):
                        scenes = generate_scene_breakdown_from_script(sc["id"], replace_existing=True)
                        st.success(f"Generated {len(scenes)} timed scenes!")
                        st.rerun()

    with tab_import:
        st.markdown("#### Import Existing Script or Legacy Story JSON")
        st.caption("Supports `.txt`, `.md`, and `story.json` beat lists (automatically converted into scene breakdowns without modifying the source file).")
        c1, c2 = st.columns(2)
        with c1:
            imp_fmt = st.selectbox("Target Format", ["shorts", "long_form"], key="imp_fmt")
        with c2:
            imp_lang = st.text_input("Language", value=ch["language"], key="imp_lang")
        uploaded = st.file_uploader("Upload Script File", type=["txt", "md", "json"])
        if uploaded is not None and st.button("Import Script Non-Destructively", type="primary"):
            try:
                script, scenes = import_script_file(
                    channel_id=ch["id"],
                    filename=uploaded.name,
                    raw_bytes=uploaded.getvalue(),
                    format_type=imp_fmt,
                    language=imp_lang,
                )
                msg = f"Imported **{script['title']}** ({script['word_count']} words)."
                if scenes:
                    msg += f" Also created {len(scenes)} scene breakdowns from JSON beats."
                st.success(msg)
                st.rerun()
            except Exception as exc:
                st.error(f"Import failed: {exc}")

    with tab_ai:
        st.markdown("#### Optional Local AI Script Generator (Ollama / Qwen2.5 1.5B)")
        health = ollama_health()
        if health["online"]:
            st.success(f"Ollama online at `{health['url']}` • Models: {', '.join(health['models']) or 'none pulled yet'}")
        else:
            st.info(
                f"Ollama is currently offline (`{health['url']}`). "
                "You can still draft instantly using NEXORA's built-in offline template, or start Ollama locally (`ollama run qwen2.5:1.5b`)."
            )
        with st.form("ollama_draft_form"):
            topic = st.text_input("Video Topic *", placeholder="e.g., How SSDs store data in 45 seconds")
            c1, c2, c3 = st.columns(3)
            with c1:
                ai_fmt = st.selectbox("Format", ["shorts", "long_form"], key="ai_fmt")
            with c2:
                ai_lang = st.text_input("Language", value=ch["language"], key="ai_lang")
            with c3:
                ai_tone = st.text_input("Tone", value="clear, punchy, curious")
            if st.form_submit_button("Generate Draft", type="primary"):
                if not topic.strip():
                    st.error("Enter a topic first.")
                else:
                    with st.spinner("Generating draft locally..."):
                        draft = generate_script_with_ollama(
                            topic=topic.strip(),
                            format_type=ai_fmt,
                            language=ai_lang,
                            niche=ch.get("niche") or "",
                            tone=ai_tone,
                        )
                    st.session_state["nexora_ai_draft"] = {"topic": topic.strip(), "format": ai_fmt, "language": ai_lang, **draft}

        draft = st.session_state.get("nexora_ai_draft")
        if draft:
            st.caption(f"Source: `{draft['source']}` — {draft['note']}")
            with st.form("save_ai_draft_form"):
                dt = st.text_input("Script Title", value=draft["topic"])
                dh = st.text_area("Hook", value=draft["hook"], height=60)
                db = st.text_area("Body", value=draft["body"], height=160)
                dc = st.text_input("CTA", value=draft["cta"])
                if st.form_submit_button("Save Draft to Script Library", type="primary"):
                    created = create_script(
                        channel_id=ch["id"],
                        title=dt,
                        format_type=draft["format"],
                        language=draft["language"],
                        source=draft["source"],
                        hook=dh,
                        body=db,
                        cta=dc,
                        target_duration_sec=35.0 if draft["format"] == "shorts" else 300.0,
                    )
                    del st.session_state["nexora_ai_draft"]
                    st.success(f"Saved AI/template draft as **{created['title']}**.")
                    st.rerun()

    with tab_scenes:
        scripts = list_scripts(channel_id=ch["id"])
        if not scripts:
            st.info("Create or import a script first to manage its scene breakdown.")
            return
        sel = st.selectbox("Select Script", options=scripts, format_func=lambda s: f"{s['title']} ({s['scene_count']} scenes)")
        c_gen1, c_gen2 = st.columns([2, 1])
        with c_gen1:
            max_w = st.slider("Max words per auto-split scene", 8, 35, 18)
        with c_gen2:
            if st.button("Generate / Rebuild Breakdown", type="primary"):
                created = generate_scene_breakdown_from_script(sel["id"], max_words_per_scene=max_w, replace_existing=True)
                st.success(f"Created {len(created)} scenes.")
                st.rerun()

        scenes = list_scenes(script_id=sel["id"])
        st.markdown(f"##### Scenes ({len(scenes)})")
        for sc in scenes:
            with st.expander(f"#{sc['scene_order']:02d} — {sc['title']} ({sc['duration_sec']:.1f}s • {sc['camera_motion']})"):
                with st.form(f"edit_sc_tmpl_{sc['id']}"):
                    col1, col2, col3 = st.columns(3)
                    with col1:
                        stitle = st.text_input("Title", value=sc["title"])
                        sorder = st.number_input("Order", 1, 500, int(sc["scene_order"]))
                    with col2:
                        sdur = st.number_input("Duration (s)", 0.5, 300.0, float(sc["duration_sec"]), 0.5)
                        scam = st.selectbox("Camera Motion", list(CAMERA_MOTIONS), index=list(CAMERA_MOTIONS).index(sc["camera_motion"]) if sc["camera_motion"] in CAMERA_MOTIONS else 1)
                    with col3:
                        strans = st.selectbox("Transition", list(TRANSITIONS), index=list(TRANSITIONS).index(sc["transition"]) if sc["transition"] in TRANSITIONS else 0)
                        ssfx = st.text_input("SFX Cue", value=sc["sfx_cue"] or "")
                    snarr = st.text_area("Narration / Spoken Line", value=sc["narration"] or "", height=70)
                    sprompt = st.text_area("Visual Prompt / Shot Direction", value=sc["visual_prompt"] or "", height=60)
                    c_save, c_del = st.columns([3, 1])
                    with c_save:
                        if st.form_submit_button("Save Scene"):
                            update_scene(
                                sc["id"],
                                scene_order=int(sorder),
                                title=stitle,
                                duration_sec=float(sdur),
                                camera_motion=scam,
                                transition=strans,
                                sfx_cue=ssfx,
                                narration=snarr,
                                visual_prompt=sprompt,
                            )
                            st.success("Scene updated.")
                            st.rerun()
                    with c_del:
                        if st.form_submit_button("Delete"):
                            delete_scene(sc["id"])
                            st.rerun()

        with st.expander("Add Manual Scene"):
            with st.form(f"add_sc_tmpl_{sel['id']}", clear_on_submit=True):
                ntitle = st.text_input("Scene Title", value=f"Scene {len(scenes) + 1:02d}")
                nnarr = st.text_area("Narration", height=70)
                nprompt = st.text_area("Visual Prompt", height=60)
                ndur = st.number_input("Duration (s)", 0.5, 120.0, 4.0, 0.5)
                if st.form_submit_button("Add Scene"):
                    add_scene(
                        channel_id=ch["id"],
                        script_id=sel["id"],
                        title=ntitle,
                        narration=nnarr,
                        visual_prompt=nprompt,
                        duration_sec=float(ndur),
                    )
                    st.success("Scene added.")
                    st.rerun()
