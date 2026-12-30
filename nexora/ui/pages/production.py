"""Modules 12, 13 & 14: Video Assembly Engine, FFmpeg Render Engine, Render Queue & External Bridges."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from nexora.config import DEFAULT_FFMPEG_THREADS, X264_PRESETS
from nexora.db import get_setting
from nexora.services.integrations import (
    export_audacity_bundle,
    export_kdenlive_project,
    generate_blender_script,
    run_blender_script,
)
from nexora.services.render_engine import validate_project_for_render
from nexora.services.render_queue import (
    cancel_render_job,
    enqueue_render_job,
    list_render_jobs,
    process_render_job,
    run_next_queued_job,
)
from nexora.ui.components import (
    badge_html,
    format_bytes,
    render_hero,
    select_channel_widget,
    select_project_widget,
    status_tone,
)


def render_production_page() -> None:
    render_hero(
        "Assembly, FFmpeg Render Engine & Queue",
        "Validate inputs, assemble H.264/AAC videos sequentially (16 GB RAM safe), export Kdenlive timelines, Audacity cues, and Blender 5.3.1 title scripts.",
    )
    tab_assemble, tab_queue, tab_bridges = st.tabs(
        ["Video Assembly & FFmpeg Render", "Render Queue & Logs", "Kdenlive / Audacity / Blender Bridges"]
    )

    with tab_assemble:
        ch = select_channel_widget("Active Channel", key="prod_ch")
        if not ch:
            return
        proj = select_project_widget(channel_id=ch["id"], label="Select Project to Assemble", key="prod_proj")
        if not proj:
            return

        val = validate_project_for_render(proj["id"], allow_missing_media_slate=True)
        c1, c2 = st.columns([1.3, 1.0])
        with c1:
            st.markdown("#### Pre-Flight FFmpeg Validation")
            if val["valid"]:
                st.success(f"Ready to assemble **{val['scene_count']} scenes** (~{val['estimated_duration_sec']}s total).")
            else:
                for err in val["errors"]:
                    st.error(err)
            for warn in val["warnings"]:
                st.warning(warn)

            if val.get("scene_checks"):
                st.dataframe(val["scene_checks"], use_container_width=True, hide_index=True)

        with c2:
            st.markdown("#### Render Parameters")
            job_type = st.selectbox(
                "Render Type",
                ["full_render", "preview"],
                format_func=lambda x: "Full Master Render (H.264/AAC)" if x == "full_render" else "Fast Half-Res Preview (CPU quick check)",
            )
            preset = st.selectbox("x264 Preset", X264_PRESETS, index=X264_PRESETS.index(proj["x264_preset"]) if proj["x264_preset"] in X264_PRESETS else 2)
            crf = st.slider("CRF Quality", 16, 30, int(proj["crf"]))
            threads = st.number_input("CPU Thread Limit", 1, 4, int(get_setting("ffmpeg_threads", str(DEFAULT_FFMPEG_THREADS))))
            allow_slate = st.checkbox("Auto-generate clean slate if scene image missing", value=True)

            b1, b2 = st.columns(2)
            with b1:
                if st.button("Add to Render Queue", disabled=not val["valid"]):
                    job = enqueue_render_job(
                        project_id=proj["id"],
                        job_type=job_type,
                        x264_preset=preset,
                        crf=crf,
                        threads=int(threads),
                    )
                    st.success(f"Queued job #{job['id']}.")
                    st.rerun()
            with b2:
                if st.button("Render Now (Sequential)", type="primary", disabled=not val["valid"]):
                    job = enqueue_render_job(
                        project_id=proj["id"],
                        job_type=job_type,
                        x264_preset=preset,
                        crf=crf,
                        threads=int(threads),
                    )
                    prog = st.progress(0.0, text="Starting FFmpeg...")

                    def _update(pct: float, msg: str) -> None:
                        prog.progress(min(1.0, max(0.0, pct / 100.0)), text=f"{pct:.0f}% — {msg}")

                    try:
                        done = process_render_job(job["id"], allow_missing_media_slate=allow_slate, progress_cb=_update)
                        st.success(f"Render #{done['id']} complete in {done['elapsed_sec']}s! Sent to **Quality Control & Approval**.")
                        if done.get("output_path") and Path(done["output_path"]).exists():
                            st.video(done["output_path"])
                    except Exception as exc:
                        st.error(f"Render failed: {exc}")

    with tab_queue:
        st.markdown("#### Sequential Render Queue")
        st.caption("Single-worker execution protects 16 GB RAM CPU-only machines from memory spikes and overheating.")
        q_col1, q_col2 = st.columns([2, 1])
        with q_col2:
            if st.button("Run Next Queued Job", type="primary"):
                prog = st.progress(0.0, text="Picking next queued job...")
                try:
                    res = run_next_queued_job(progress_cb=lambda p, m: prog.progress(min(1.0, p / 100.0), text=f"{p:.0f}% — {m}"))
                    if res is None:
                        st.info("Queue is empty.")
                    else:
                        st.success(f"Finished job #{res['id']} ({res['status']}).")
                        st.rerun()
                except Exception as exc:
                    st.error(f"Job failed: {exc}")

        jobs = list_render_jobs(limit=50)
        if not jobs:
            st.caption("No render jobs yet.")
        for job in jobs:
            with st.container(border=True):
                jc1, jc2, jc3 = st.columns([2.2, 1.2, 1.0])
                with jc1:
                    st.markdown(f"**Job #{job['id']} — {job['project_title']}** ({job['channel_name']})")
                    st.markdown(
                        badge_html(job["status"], status_tone(job["status"]))
                        + badge_html(job["job_type"], "indigo")
                        + badge_html("QC: " + (job.get("qc_status") or "pending"), status_tone(job.get("qc_status") or "slate")),
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"{job['width']}x{job['height']} @ {job['fps']}fps • preset `{job['x264_preset']}` • "
                        f"CRF {job['crf']} • {job['threads']}t • {format_bytes(int(job.get('file_size_bytes') or 0))} • "
                        f"{float(job.get('elapsed_sec') or 0):.1f}s"
                    )
                with jc2:
                    st.progress(min(1.0, max(0.0, float(job.get("progress_pct", 0.0)) / 100.0)))
                    if job.get("error_message"):
                        st.error(job["error_message"][:180])
                with jc3:
                    if job["status"] == "queued":
                        if st.button("Run", key=f"run_j_{job['id']}"):
                            with st.spinner("Rendering..."):
                                process_render_job(job["id"])
                            st.rerun()
                        if st.button("Cancel", key=f"can_j_{job['id']}"):
                            cancel_render_job(job["id"])
                            st.rerun()
                    elif job["status"] == "failed":
                        if st.button("Retry", key=f"ret_j_{job['id']}"):
                            with st.spinner("Retrying..."):
                                process_render_job(job["id"])
                            st.rerun()
                with st.expander("FFmpeg Command & Logs"):
                    if job.get("ffmpeg_command"):
                        st.code(job["ffmpeg_command"], language="bash")
                    if job.get("log_text"):
                        st.text(job["log_text"][-3000:])

    with tab_bridges:
        ch = select_channel_widget("Channel", key="br_ch")
        if not ch:
            return
        proj = select_project_widget(channel_id=ch["id"], label="Project", key="br_proj")
        b1, b2, b3 = st.columns(3)

        with b1:
            with st.container(border=True):
                st.markdown("##### Kdenlive Timeline Export")
                st.caption("Generates a `.kdenlive` MLT XML timeline linking every scene visual and audio track for manual editing.")
                if proj and st.button("Export .kdenlive XML", type="primary", key="exp_kden"):
                    path = export_kdenlive_project(proj["id"])
                    st.success(f"Saved: `{path.name}`")
                    st.download_button(
                        "Download .kdenlive",
                        data=path.read_text(encoding="utf-8"),
                        file_name=path.name,
                        mime="application/xml",
                    )

        with b2:
            with st.container(border=True):
                st.markdown("##### Audacity Audio Bundle")
                st.caption("Creates a `.lof` multi-track list and `_labels.txt` cue sheet for noise reduction & mastering in Audacity.")
                if proj and st.button("Export Audacity LOF & Labels", type="primary", key="exp_aud"):
                    res = export_audacity_bundle(proj["id"])
                    st.success(f"Saved `{Path(res['lof_path']).name}` & labels.")
                    st.download_button(
                        "Download Labels .txt",
                        data=Path(res["labels_path"]).read_text(encoding="utf-8"),
                        file_name=Path(res["labels_path"]).name,
                        mime="text/plain",
                    )

        with b3:
            with st.container(border=True):
                st.markdown("##### Blender 5.3.1 Title Card")
                st.caption("Generates a CPU-friendly headless Blender Python script (`--background --python`) for animated 3D titles.")
                b_title = st.text_input("Title Text", value=proj["title"] if proj else "NEXORA INTRO")
                b_dur = st.slider("Duration (s)", 2.0, 8.0, 3.0, 0.5)
                if st.button("Generate Blender Script", type="primary", key="gen_bl"):
                    w = proj["width"] if proj else 1080
                    h = proj["height"] if proj else 1920
                    fps = proj["fps"] if proj else 30
                    sp = generate_blender_script(
                        channel_id=ch["id"],
                        title_text=b_title,
                        width=w,
                        height=h,
                        fps=fps,
                        duration_sec=b_dur,
                        accent_hex=ch.get("primary_color") or "#6366F1",
                    )
                    st.session_state["last_blender_script"] = str(sp)
                    st.success(f"Generated `{sp.name}`")
                last_sp = st.session_state.get("last_blender_script")
                if last_sp and Path(last_sp).exists():
                    st.download_button(
                        "Download .py Script",
                        data=Path(last_sp).read_text(encoding="utf-8"),
                        file_name=Path(last_sp).name,
                        mime="text/x-python",
                    )
                    if st.button("Attempt Local Blender Render"):
                        out = run_blender_script(Path(last_sp))
                        if out["ok"]:
                            st.success("Blender render completed!")
                        else:
                            st.warning(out.get("error") or out.get("stderr", "Blender render failed."))
