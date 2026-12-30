"""NEXORA 2D Animation Studio — 7 integrated traditional 2D production modules."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from nexora.config import (
    ANIMATION_EXPORT_FPS_OPTIONS,
    ANIMATION_FORMAT_PRESETS,
    ANIMATION_STAGES,
    ANIM_AUDIO_CATEGORIES,
    CAMERA_ANGLES,
    CYCLE_TYPES,
    LIPSYNC_SHAPES,
)
from nexora.services.animation.audio import (
    add_anim_audio_track,
    list_anim_audio_tracks,
    synthesize_cartoon_sfx,
    update_audio_sync,
)
from nexora.services.animation.backgrounds import (
    create_background,
    generate_layered_background_starter,
    list_backgrounds,
    save_background_layer,
)
from nexora.services.animation.bridges import (
    create_animation_backup,
    detect_animation_apps,
    generate_blender_2d_fx_script,
    generate_opentoonz_scene,
    list_backups,
)
from nexora.services.animation.characters import (
    create_character,
    generate_turnaround_sheet_guide,
    list_character_assets,
    list_characters,
    save_character_asset,
)
from nexora.services.animation.renderer import (
    list_anim_renders,
    render_animation_episode,
    render_animation_scene,
    review_anim_render,
)
from nexora.services.animation.series import (
    assign_character_to_episode,
    create_episode,
    create_series,
    list_episode_characters,
    list_episodes,
    list_series,
    remove_character_from_episode,
    update_episode,
)
from nexora.services.animation.storyboard import (
    assign_character_to_scene,
    create_anim_scene,
    generate_storyboard_panel,
    list_anim_scenes,
    list_scene_characters,
    save_storyboard_image,
    update_anim_scene,
)
from nexora.services.animation.studio import (
    add_lipsync_cue,
    auto_generate_lipsync_from_dialogue,
    create_animation_cycle,
    import_sequence_frames,
    list_animation_cycles,
    list_lipsync_cues,
    list_sequence_frames,
    update_cycle_status,
)
from nexora.services.channels import list_channels
from nexora.ui.components import badge_html, format_bytes, render_hero, render_kpi, status_tone


def _select_series(key: str = "anim_sel_series") -> dict | None:
    all_series = list_series()
    if not all_series:
        st.info("Create your first original 2D cartoon series in **Episode Manager** to unlock all studio modules.")
        return None
    saved = st.session_state.get("nexora_anim_series_id")
    idx = next((i for i, s in enumerate(all_series) if s["id"] == saved), 0)
    chosen = st.selectbox(
        "Active Cartoon Series",
        options=all_series,
        index=idx,
        format_func=lambda s: f"{s['title']} ({s['default_width']}×{s['default_height']} @ {s['default_fps']}fps • {s['episode_count']} ep)",
        key=key,
    )
    if chosen:
        st.session_state["nexora_anim_series_id"] = chosen["id"]
    return chosen


def _select_episode(series_id: int, key: str = "anim_sel_ep") -> dict | None:
    eps = list_episodes(series_id=series_id)
    if not eps:
        st.info("Create an episode in **Episode Manager** first.")
        return None
    return st.selectbox(
        "Active Episode",
        options=eps,
        format_func=lambda e: f"EP{e['episode_number']:03d} — {e['title']} ({e['width']}×{e['height']} • {e['animation_fps']}→{e['export_fps']}fps • {e['status']})",
        key=key,
    )


def _render_toolchain_bar() -> None:
    apps = detect_animation_apps()
    pills = []
    labels = {"opentoonz": "OpenToonz", "krita": "Krita", "blender": "Blender", "ffmpeg": "FFmpeg"}
    for key, label in labels.items():
        info = apps[key]
        dot = "🟢" if info["available"] else "⚪"
        status = "Detected" if info["available"] else "Optional / Local App"
        pills.append(f'<span class="nx-pill">{dot} <b>{label}</b>: {status}</span>')
    st.markdown("".join(pills), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# 1. Episode Manager
# ---------------------------------------------------------------------------

def _tab_episodes() -> None:
    c_new, c_list = st.columns([1.0, 1.25])
    with c_new:
        st.markdown("#### Create Original Cartoon Series")
        channels = [None] + list_channels()
        with st.form("anim_create_series", clear_on_submit=True):
            stitle = st.text_input("Series Title *", placeholder="e.g., Clockwork Alley Capers")
            sgenre = st.text_input("Genre / Style", value="Slapstick Comedy & Chase")
            schan = st.selectbox("Linked YouTube Channel (optional)", channels, format_func=lambda c: "Standalone" if c is None else c["name"])
            c1, c2 = st.columns(2)
            with c1:
                sw = st.number_input("Default Width", 640, 3840, 1920, step=2)
                sfps = st.selectbox("Animation FPS", list(ANIMATION_EXPORT_FPS_OPTIONS), index=0)
            with c2:
                sh = st.number_input("Default Height", 640, 3840, 1080, step=2)
            slog = st.text_area("Logline", height=60)
            sstyle = st.text_area("Art & Animation Style Bible", height=60, placeholder="Squash-and-stretch, bold ink lines, expressive silhouettes...")
            if st.form_submit_button("Create Cartoon Series", type="primary"):
                try:
                    created = create_series(
                        title=stitle,
                        channel_id=schan["id"] if schan else None,
                        genre=sgenre,
                        logline=slog,
                        style_bible=sstyle,
                        default_width=int(sw),
                        default_height=int(sh),
                        default_fps=int(sfps),
                    )
                    st.session_state["nexora_anim_series_id"] = created["id"]
                    st.success(f"Created series **{created['title']}** inside `{created['folder_path']}`.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with c_list:
        series_list = list_series()
        st.markdown(f"#### Series Library ({len(series_list)})")
        for s in series_list:
            with st.container(border=True):
                st.markdown(f"**{s['title']}** — *{s['genre']}*")
                st.caption(
                    f"Episodes: **{s['episode_count']}** • Characters: **{s['character_count']}** • "
                    f"Backgrounds: **{s['background_count']}** • Cycles: **{s['cycle_count']}** • "
                    f"{s['default_width']}×{s['default_height']} @ {s['default_fps']}fps"
                )
                if s["logline"]:
                    st.caption(s["logline"])

    st.divider()
    series = _select_series(key="ep_mgr_series")
    if not series:
        return

    ec1, ec2 = st.columns([1.0, 1.35])
    with ec1:
        st.markdown("#### Add New Episode")
        existing_eps = list_episodes(series["id"])
        next_num = max([e["episode_number"] for e in existing_eps], default=0) + 1
        with st.form("anim_create_ep", clear_on_submit=True):
            ep_num = st.number_input("Episode Number", 1, 9999, next_num)
            ep_title = st.text_input("Episode Title *", placeholder="e.g., The Runaway Rolling Pin")
            ep_fmt = st.selectbox(
                "Output Format",
                list(ANIMATION_FORMAT_PRESETS.keys()),
                format_func=lambda k: ANIMATION_FORMAT_PRESETS[k]["label"],
            )
            f1, f2 = st.columns(2)
            with f1:
                anim_fps = st.selectbox("Animation FPS (default 24)", list(ANIMATION_EXPORT_FPS_OPTIONS), index=0)
            with f2:
                exp_fps = st.selectbox("Export FPS", list(ANIMATION_EXPORT_FPS_OPTIONS), index=0)
            ep_syn = st.text_area("Synopsis / Main Gag", height=70)
            if st.form_submit_button("Create Episode", type="primary"):
                try:
                    ep = create_episode(
                        series["id"],
                        episode_number=int(ep_num),
                        title=ep_title,
                        format_type=ep_fmt,
                        animation_fps=int(anim_fps),
                        export_fps=int(exp_fps),
                        synopsis=ep_syn,
                    )
                    st.success(f"Created EP{ep['episode_number']:03d} — **{ep['title']}**.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with ec2:
        eps = list_episodes(series["id"])
        st.markdown(f"#### Episodes ({len(eps)})")
        chars = list_characters(series["id"])
        for ep in eps:
            with st.container(border=True):
                st.markdown(
                    f"**EP{ep['episode_number']:03d} — {ep['title']}** "
                    + badge_html(ep["status"], status_tone(ep["status"]))
                    + badge_html(f"{ep['width']}×{ep['height']}", "cyan"),
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Scenes: {ep['scenes_done']}/{ep['scene_count']} done • "
                    f"{ep['total_frames']} frames ({ep['duration_sec']}s @ {ep['animation_fps']}fps, export {ep['export_fps']}fps) • "
                    f"Cast: {ep['character_count']} • Audio cues: {ep['audio_count']}"
                )
                st.progress(min(1.0, ep["progress_pct"] / 100.0))
                with st.expander("Cast Assignments, Status & ZIP Backup"):
                    assigned = list_episode_characters(ep["id"])
                    if assigned:
                        st.caption("Assigned cast: " + ", ".join(f"{a['name']} ({a['episode_role'] or 'Cast'})" for a in assigned))
                    if chars:
                        ac1, ac2, ac3 = st.columns([1.4, 1.2, 0.8])
                        with ac1:
                            sel_ch = st.selectbox("Assign Character", chars, format_func=lambda c: c["name"], key=f"as_ch_{ep['id']}")
                        with ac2:
                            ep_role = st.text_input("Role in Episode", value=sel_ch["role"], key=f"as_rl_{ep['id']}")
                        with ac3:
                            if st.button("Assign", key=f"as_btn_{ep['id']}"):
                                assign_character_to_episode(ep["id"], sel_ch["id"], episode_role=ep_role)
                                st.rerun()
                        if assigned:
                            rm_ch = st.selectbox("Remove Cast Member", assigned, format_func=lambda a: a["name"], key=f"rm_ch_{ep['id']}")
                            if st.button("Remove from Episode", key=f"rm_btn_{ep['id']}"):
                                remove_character_from_episode(ep["id"], rm_ch["id"])
                                st.rerun()
                    b1, b2 = st.columns(2)
                    with b1:
                        new_st = st.selectbox(
                            "Episode Status",
                            ["planning", "storyboard", "animation", "audio", "rendering", "awaiting_approval", "approved", "changes_requested"],
                            index=["planning", "storyboard", "animation", "audio", "rendering", "awaiting_approval", "approved", "changes_requested"].index(ep["status"]),
                            key=f"ep_st_{ep['id']}",
                        )
                        if st.button("Update Status", key=f"ep_st_btn_{ep['id']}"):
                            update_episode(ep["id"], status=new_st)
                            st.rerun()
                    with b2:
                        if st.button("Create ZIP Project Backup", key=f"ep_bk_{ep['id']}"):
                            bk = create_animation_backup(series["id"], episode_id=ep["id"], label="snapshot")
                            st.success(f"Backup saved: `{Path(bk['backup_zip_path']).name}` ({format_bytes(bk['file_size_bytes'])})")

    backups = list_backups(series["id"])
    if backups:
        with st.expander(f"Project Backups ({len(backups)})"):
            for b in backups[:10]:
                st.caption(f"`{b['created_at'][:19]}` **{b['label']}** — `{Path(b['backup_zip_path']).name}` ({format_bytes(b['file_size_bytes'])})")


# ---------------------------------------------------------------------------
# 2. Character Studio
# ---------------------------------------------------------------------------

def _tab_characters() -> None:
    series = _select_series(key="char_studio_series")
    if not series:
        return
    left, right = st.columns([1.0, 1.3])
    with left:
        st.markdown("#### Create Original Character")
        with st.form("anim_create_char", clear_on_submit=True):
            cname = st.text_input("Character Name *", placeholder="Original name only")
            crole = st.text_input("Role", value="Lead")
            carch = st.text_input("Comedy Archetype", placeholder="Clever trickster, grumpy foil, clumsy optimist...")
            cpers = st.text_area("Personality & Slapstick Traits", height=65)
            cprop = st.text_input("Proportions / Height Guide", placeholder="3.5 heads tall, big expressive hands")
            ccon = st.text_area("Consistency Notes", height=60, placeholder="Fixed hat tilt, outline width, eye shape rules...")
            p1, p2, p3 = st.columns(3)
            with p1:
                col1 = st.color_picker("Primary", "#6366F1")
            with p2:
                col2 = st.color_picker("Secondary", "#22D3EE")
            with p3:
                col3 = st.color_picker("Accent", "#F59E0B")
            reusable = st.checkbox("Reusable in Character Library", value=True)
            if st.form_submit_button("Save Character", type="primary"):
                try:
                    palette = [
                        {"name": "Primary", "hex": col1},
                        {"name": "Secondary", "hex": col2},
                        {"name": "Accent", "hex": col3},
                        {"name": "Ink Outline", "hex": "#111827"},
                    ]
                    ch = create_character(series["id"], cname, role=crole, archetype=carch, personality=cpers, proportions_notes=cprop, palette=palette, consistency_notes=ccon, reusable=reusable)
                    st.success(f"Created character **{ch['name']}**.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with right:
        chars = list_characters(series["id"])
        st.markdown(f"#### Character Asset Library ({len(chars)})")
        if not chars:
            st.caption("No original characters created for this series yet.")
        for ch in chars:
            with st.expander(f"{ch['name']} — {ch['role']} • {ch['asset_count']} assets"):
                swatches = "".join(f'<span class="nx-swatch" style="background:{sw["hex"]}" title="{sw["name"]}"></span>' for sw in ch.get("palette", []))
                st.markdown(f"Palette: {swatches}", unsafe_allow_html=True)
                if ch.get("consistency_notes"):
                    st.caption(f"Consistency: {ch['consistency_notes']}")
                if st.button("Generate Turnaround Model Sheet PNG", key=f"ms_{ch['id']}"):
                    generate_turnaround_sheet_guide(ch["id"])
                    st.success("Generated turnaround guide PNG (ready for Krita).")
                    st.rerun()
                # Display key turnaround slots
                vcols = st.columns(4)
                for col, (lbl, field) in zip(vcols, [("Front", "front_view_path"), ("Side", "side_view_path"), ("Back", "back_view_path"), ("Expressions", "expression_sheet_path")]):
                    with col:
                        vp = ch.get(field) or ""
                        if vp and Path(vp).exists():
                            st.image(vp, caption=lbl, use_container_width=True)
                        else:
                            st.caption(f"{lbl}: none")
                # Upload new non-destructive drawing / Krita .kra
                uc1, uc2 = st.columns(2)
                with uc1:
                    akind = st.selectbox("Asset Slot", ["front", "side", "back", "expression", "pose", "prop", "krita", "reference"], key=f"ak_{ch['id']}")
                with uc2:
                    alabel = st.text_input("Label", value=akind.title(), key=f"al_{ch['id']}")
                uf = st.file_uploader("Upload PNG / JPG / Krita .kra", type=["png", "jpg", "jpeg", "webp", "kra"], key=f"uf_ch_{ch['id']}")
                if uf is not None and st.button("Save Asset (Non-Destructive)", key=f"sv_ch_{ch['id']}"):
                    save_character_asset(ch["id"], akind, uf.name, uf.getvalue(), label=alabel)
                    st.success(f"Saved `{uf.name}` safely without overwriting existing drawings.")
                    st.rerun()
                assets = list_character_assets(ch["id"])
                if assets:
                    st.caption(f"Stored drawings/files ({len(assets)}): " + ", ".join(a["label"] for a in assets[:6]))


# ---------------------------------------------------------------------------
# 3. Background Studio
# ---------------------------------------------------------------------------

def _tab_backgrounds() -> None:
    series = _select_series(key="bg_studio_series")
    if not series:
        return
    left, right = st.columns([1.0, 1.3])
    with left:
        st.markdown("#### Create Reusable Multi-Layer Background")
        with st.form("anim_create_bg", clear_on_submit=True):
            bname = st.text_input("Background Name *", placeholder="e.g., Sunny Bakery Kitchen")
            bloc = st.text_input("Location", placeholder="Interior / Exterior")
            blight = st.selectbox("Lighting / Time", ["day", "morning", "sunset", "night", "interior_warm", "storm"])
            c1, c2 = st.columns(2)
            with c1:
                bw = st.number_input("Width", 640, 3840, int(series["default_width"]), step=2)
            with c2:
                bh = st.number_input("Height", 640, 3840, int(series["default_height"]), step=2)
            bcont = st.text_area("Scene Continuity Notes", height=70, placeholder="Keep refrigerator on left, swinging door on right...")
            if st.form_submit_button("Create Background Set", type="primary"):
                try:
                    bg = create_background(series["id"], bname, location=bloc, lighting_time=blight, width=int(bw), height=int(bh), continuity_notes=bcont)
                    st.success(f"Created background **{bg['name']}**.")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    with right:
        bgs = list_backgrounds(series["id"])
        st.markdown(f"#### Reusable Backgrounds ({len(bgs)})")
        if not bgs:
            st.caption("No backgrounds added yet.")
        for bg in bgs:
            with st.expander(f"{bg['name']} — {bg['location'] or 'Set'} ({bg['lighting_time']} • {bg['width']}×{bg['height']})"):
                if bg.get("continuity_notes"):
                    st.caption(f"Continuity: {bg['continuity_notes']}")
                if st.button("Generate Starter BG / MG / FG Layers (PNG)", key=f"gen_bg_{bg['id']}"):
                    generate_layered_background_starter(bg["id"])
                    st.success("Generated separated BG, MG, and transparent FG layers.")
                    st.rerun()
                lcols = st.columns(4)
                for col, (lbl, field) in zip(lcols, [("Far BG", "bg_layer_path"), ("Midground", "mg_layer_path"), ("Foreground", "fg_layer_path"), ("FX Layer", "fx_layer_path")]):
                    with col:
                        lp = bg.get(field) or ""
                        if lp and Path(lp).exists():
                            st.image(lp, caption=lbl, use_container_width=True)
                        else:
                            st.caption(f"{lbl}: empty")
                slot = st.selectbox("Upload Layer Slot", ["bg", "mg", "fg", "fx", "krita"], key=f"bgl_{bg['id']}")
                up = st.file_uploader("Upload PNG / Krita .kra", type=["png", "jpg", "jpeg", "webp", "kra"], key=f"bgup_{bg['id']}")
                if up is not None and st.button("Save Layer Non-Destructively", key=f"bgsv_{bg['id']}"):
                    save_background_layer(bg["id"], slot, up.name, up.getvalue())
                    st.success(f"Saved {slot.upper()} layer.")
                    st.rerun()


# ---------------------------------------------------------------------------
# 4. Storyboard Studio
# ---------------------------------------------------------------------------

def _tab_storyboard() -> None:
    series = _select_series(key="sb_series")
    if not series:
        return
    ep = _select_episode(series["id"], key="sb_ep")
    if not ep:
        return
    bgs = [None] + list_backgrounds(series["id"])
    chars = list_characters(series["id"])
    scenes = list_anim_scenes(ep["id"])

    with st.expander("➕ Add New Scene / Shot", expanded=len(scenes) == 0):
        with st.form("anim_new_scene", clear_on_submit=True):
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                snum = st.number_input("Scene #", 1, 999, (scenes[-1]["scene_number"] + 1) if scenes else 1)
            with c2:
                shot = st.text_input("Shot #", value=f"{(scenes[-1]['scene_number'] + 1) if scenes else 1}A")
            with c3:
                angle = st.selectbox("Camera Angle", list(CAMERA_ANGLES))
            with c4:
                dur_f = st.number_input("Duration (frames)", 6, 4800, 72, step=6)
            stitle = st.text_input("Shot Title *", placeholder="e.g., Slip & Vault Over Teapot")
            cmove = st.text_input("Camera Move", value="static")
            sbg = st.selectbox("Reusable Background", bgs, format_func=lambda b: "None" if b is None else f"{b['name']} ({b['lighting_time']})")
            sact = st.text_area("Action Description", height=65)
            sgag = st.text_input("Slapstick / Visual Comedy Beat")
            sdial = st.text_input("Dialogue Line (optional)")
            ssfx = st.text_input("Sound Cues", placeholder="whoosh, footsteps, bonk, boing")
            if st.form_submit_button("Add Shot to Storyboard", type="primary"):
                create_anim_scene(
                    ep["id"],
                    scene_number=int(snum),
                    shot_number=shot,
                    title=stitle,
                    camera_angle=angle,
                    camera_move=cmove,
                    action_description=sact,
                    comedy_beat=sgag,
                    dialogue=sdial,
                    sound_cues=ssfx,
                    duration_frames=int(dur_f),
                    fps=int(ep["animation_fps"]),
                    background_id=sbg["id"] if sbg else None,
                )
                st.success("Added shot to storyboard.")
                st.rerun()

    st.markdown(f"#### Storyboard Panels ({len(scenes)} shots)")
    for sc in scenes:
        with st.container(border=True):
            c_img, c_info = st.columns([1.0, 2.0])
            with c_img:
                sp = sc.get("storyboard_image_path") or ""
                if sp and Path(sp).exists():
                    st.image(sp, use_container_width=True)
                else:
                    st.caption("No storyboard panel yet")
                if st.button("Generate Animatic Panel", key=f"gbp_{sc['id']}"):
                    generate_storyboard_panel(sc["id"])
                    st.rerun()
                up = st.file_uploader("Import Storyboard PNG/JPG", type=["png", "jpg", "jpeg", "webp"], key=f"sbup_{sc['id']}")
                if up is not None and st.button("Save Panel", key=f"sbsv_{sc['id']}"):
                    save_storyboard_image(sc["id"], up.name, up.getvalue())
                    st.rerun()
            with c_info:
                st.markdown(
                    f"**SC {sc['scene_number']:02d} • Shot {sc['shot_number']} — {sc['title']}** "
                    + badge_html(sc["stage"], "indigo")
                    + badge_html(sc["camera_angle"], "cyan"),
                    unsafe_allow_html=True,
                )
                st.caption(f"{sc['duration_frames']}f @ {sc['fps']}fps ({sc['duration_sec']:.2f}s) • Move: `{sc['camera_move']}` • BG: **{sc.get('background_name') or 'None'}**")
                if sc["action_description"]:
                    st.write(sc["action_description"])
                if sc["comedy_beat"]:
                    st.caption(f"🎭 Comedy beat: {sc['comedy_beat']}")
                if sc["dialogue"]:
                    st.caption(f"🗣️ Dialogue: {sc['dialogue']}")
                if sc["sound_cues"]:
                    st.caption(f"🔊 SFX: {sc['sound_cues']}")
                cast = list_scene_characters(sc["id"])
                if cast:
                    st.caption("Cast: " + ", ".join(f"{c['name']} ({c['expression']})" for c in cast))
                if chars:
                    with st.expander("Assign Character to Shot"):
                        cc1, cc2, cc3 = st.columns([1.4, 1.0, 0.8])
                        with cc1:
                            sel_c = st.selectbox("Character", chars, format_func=lambda c: c["name"], key=f"sc_c_{sc['id']}")
                        with cc2:
                            expr = st.text_input("Expression", value="surprised", key=f"sc_ex_{sc['id']}")
                        with cc3:
                            if st.button("Add", key=f"sc_add_{sc['id']}"):
                                assign_character_to_scene(sc["id"], sel_c["id"], expression=expr)
                                st.rerun()


# ---------------------------------------------------------------------------
# 5. Animation Studio (Cycles, Sequences, Lip-Sync & OpenToonz)
# ---------------------------------------------------------------------------

def _tab_animation() -> None:
    series = _select_series(key="anim_tab_series")
    if not series:
        return
    ep = _select_episode(series["id"], key="anim_tab_ep")
    chars = list_characters(series["id"])
    t_seq, t_cycles, t_lip = st.tabs(["Frame Sequences & OpenToonz", "Keyframe / Walk / Run / Jump Cycles", "Lip-Sync Sheet"])

    with t_seq:
        if not ep:
            return
        scenes = list_anim_scenes(ep["id"])
        if not scenes:
            st.info("Add a scene in **Storyboard Studio** first.")
            return
        sc = st.selectbox("Select Scene", scenes, format_func=lambda s: f"SC {s['scene_number']:02d} • {s['shot_number']} — {s['title']} ({s['stage']})", key="seq_sc")
        c1, c2 = st.columns([1.2, 1.0])
        with c1:
            st.markdown("##### Production Stage & OpenToonz `.tnz` Project")
            new_stage = st.selectbox("Animation Stage", list(ANIMATION_STAGES), index=list(ANIMATION_STAGES).index(sc["stage"]))
            b1, b2 = st.columns(2)
            with b1:
                if st.button("Save Stage"):
                    update_anim_scene(sc["id"], stage=new_stage)
                    st.success(f"Updated stage to `{new_stage}`.")
                    st.rerun()
            with b2:
                if st.button("Generate OpenToonz .tnz Scene", type="primary"):
                    p = generate_opentoonz_scene(sc["id"])
                    st.success(f"Generated OpenToonz scene: `{p.name}`")
                    st.rerun()
            if sc.get("opentoonz_scene_path") and Path(sc["opentoonz_scene_path"]).exists():
                ot_path = Path(sc["opentoonz_scene_path"])
                st.caption(f"OpenToonz scene: `{ot_path}`")
                st.download_button("Download .tnz Scene XML", data=ot_path.read_text(encoding="utf-8"), file_name=ot_path.name, mime="application/xml")

        with c2:
            st.markdown("##### Import PNG Frame Sequence (Non-Destructive)")
            up_frames = st.file_uploader("Upload sequential PNG drawings", type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True, key=f"seq_up_{sc['id']}")
            if up_frames and st.button("Import Sequence Frames", type="primary"):
                saved = import_sequence_frames(sc["id"], [(f.name, f.getvalue()) for f in up_frames])
                st.success(f"Imported {len(saved)} frame(s) into scene sequence folder.")
                st.rerun()
            frames = list_sequence_frames(sc["id"])
            st.caption(f"Frames on disk: **{len(frames)}** • Folder: `{sc['sequence_dir']}`")
            if frames:
                fcols = st.columns(min(4, len(frames)))
                for col, fp in zip(fcols, frames[:4]):
                    with col:
                        st.image(str(fp), caption=fp.name, use_container_width=True)

    with t_cycles:
        left, right = st.columns([1.0, 1.3])
        with left:
            st.markdown("##### Track Animation Cycle")
            with st.form("new_cycle_form", clear_on_submit=True):
                cy_name = st.text_input("Cycle Name *", placeholder="e.g., Hero Sneak Walk")
                cy_type = st.selectbox("Cycle Type", list(CYCLE_TYPES))
                cy_ch = st.selectbox("Character", [None] + chars, format_func=lambda c: "Generic" if c is None else c["name"])
                c1, c2, c3 = st.columns(3)
                with c1:
                    cy_exp = st.selectbox("Exposure", ["on_2s", "on_1s", "on_3s"])
                with c2:
                    cy_fps = st.selectbox("FPS", list(ANIMATION_EXPORT_FPS_OPTIONS), index=0)
                with c3:
                    cy_tot = st.number_input("Total Frames", 4, 240, 16)
                cy_inb = st.number_input("In-Between Drawings Completed", 0, 200, 4)
                cy_notes = st.text_input("Timing / Arc Notes")
                if st.form_submit_button("Create Cycle", type="primary"):
                    create_animation_cycle(series["id"], cy_name, cycle_type=cy_type, exposure=cy_exp, fps=int(cy_fps), total_frames=int(cy_tot), inbetween_count=int(cy_inb), character_id=cy_ch["id"] if cy_ch else None, notes=cy_notes)
                    st.success("Created animation cycle.")
                    st.rerun()
        with right:
            cycles = list_animation_cycles(series["id"])
            st.markdown(f"##### Reusable Cycles ({len(cycles)})")
            for cy in cycles:
                with st.expander(f"{cy['name']} — {cy['cycle_type']} • {cy['exposure']} • {cy['total_frames']}f [{cy['status']}]"):
                    st.caption(f"Character: {cy.get('character_name') or 'Generic'} • Keyframes: `{cy['keyframes']}` • In-betweens: {cy['inbetween_count']}")
                    nc1, nc2, nc3 = st.columns([1.2, 1.0, 0.8])
                    with nc1:
                        st_sel = st.selectbox("Status", ["planned", "rough", "inbetweens", "cleanup", "done"], index=["planned", "rough", "inbetweens", "cleanup", "done"].index(cy["status"]), key=f"cy_st_{cy['id']}")
                    with nc2:
                        ib_val = st.number_input("In-betweens", 0, 200, int(cy["inbetween_count"]), key=f"cy_ib_{cy['id']}")
                    with nc3:
                        if st.button("Update", key=f"cy_u_{cy['id']}"):
                            update_cycle_status(cy["id"], st_sel, inbetween_count=int(ib_val))
                            st.rerun()

    with t_lip:
        if not ep:
            return
        scenes = list_anim_scenes(ep["id"])
        if not scenes:
            st.caption("Add a scene with dialogue first.")
            return
        sc = st.selectbox("Scene for Lip-Sync", scenes, format_func=lambda s: f"SC {s['scene_number']:02d} • {s['shot_number']} — {s['dialogue'][:40] or '(no dialogue)'}", key="lip_sc")
        if st.button("Auto-Generate Lip-Sync Cues from Dialogue", type="primary"):
            created = auto_generate_lipsync_from_dialogue(sc["id"], character_id=chars[0]["id"] if chars else None)
            if created:
                st.success(f"Generated {len(created)} mouth-shape cues.")
                st.rerun()
            else:
                st.warning("Scene has no dialogue text yet.")
        with st.form(f"add_lip_{sc['id']}", clear_on_submit=True):
            lc1, lc2, lc3, lc4 = st.columns(4)
            with lc1:
                fs = st.number_input("Start Frame", 1, int(sc["duration_frames"]), 1)
            with lc2:
                fe = st.number_input("End Frame", 1, int(sc["duration_frames"]), min(4, int(sc["duration_frames"])))
            with lc3:
                ms = st.selectbox("Mouth Shape", list(LIPSYNC_SHAPES))
            with lc4:
                syl = st.text_input("Syllable", placeholder="OH")
            if st.form_submit_button("Add Cue"):
                add_lipsync_cue(sc["id"], int(fs), int(fe), ms, syllable=syl)
                st.rerun()
        cues = list_lipsync_cues(sc["id"])
        if cues:
            st.dataframe(
                pd.DataFrame([{"Start": c["frame_start"], "End": c["frame_end"], "Shape": c["mouth_shape"], "Syllable": c["syllable"]} for c in cues]),
                use_container_width=True,
                hide_index=True,
            )


# ---------------------------------------------------------------------------
# 6. Audio Studio
# ---------------------------------------------------------------------------

def _tab_audio() -> None:
    series = _select_series(key="aud_series")
    if not series:
        return
    ep = _select_episode(series["id"], key="aud_ep")
    if not ep:
        return
    left, right = st.columns([1.0, 1.3])
    with left:
        st.markdown("#### Upload Audio Layer")
        with st.form("anim_upload_audio", clear_on_submit=True):
            cat = st.selectbox("Category", list(ANIM_AUDIO_CATEGORIES))
            lbl = st.text_input("Track Label", placeholder="e.g., Cat Skids Across Floor")
            start_f = st.number_input("Start Frame", 0, 50000, 0)
            vol = st.slider("Volume", 0.0, 2.0, 1.0, 0.05)
            up = st.file_uploader("Upload WAV / MP3 / M4A / FLAC / OGG", type=["wav", "mp3", "m4a", "flac", "ogg"])
            if st.form_submit_button("Add Audio Track", type="primary"):
                if up is None:
                    st.error("Choose an audio file first.")
                else:
                    add_anim_audio_track(ep["id"], cat, lbl or up.name, up.name, up.getvalue(), start_frame=int(start_f), volume=vol)
                    st.success("Audio track added with frame-accurate offset.")
                    st.rerun()

        st.markdown("#### Built-In Cartoon SFX Synthesizer (Offline)")
        sc1, sc2 = st.columns(2)
        with sc1:
            sfx_kind = st.selectbox("Slapstick SFX", ["boing", "bonk", "footstep", "whoosh", "pop", "slide_whistle", "music_sting"])
        with sc2:
            sfx_frame = st.number_input("Sync Frame", 0, 10000, 12, key="sfx_f")
        if st.button("Generate & Add Cartoon SFX"):
            wav_bytes = synthesize_cartoon_sfx(sfx_kind)
            cat_map = {"footstep": "footsteps", "bonk": "impact", "music_sting": "music"}
            add_anim_audio_track(ep["id"], cat_map.get(sfx_kind, "cartoon_sfx"), f"SFX: {sfx_kind}", f"{sfx_kind}.wav", wav_bytes, start_frame=int(sfx_frame), volume=0.9)
            st.success(f"Synthesized `{sfx_kind}.wav` at frame {sfx_frame}.")
            st.rerun()

    with right:
        tracks = list_anim_audio_tracks(ep["id"])
        st.markdown(f"#### Episode Audio Timeline ({len(tracks)} tracks @ {ep['animation_fps']}fps)")
        if not tracks:
            st.caption("No audio tracks added yet.")
        for tr in tracks:
            sec = int(tr["start_frame"]) / max(1, int(ep["animation_fps"]))
            with st.container(border=True):
                st.markdown(f"**{tr['label']}** " + badge_html(tr["category"], "cyan") + f" frame **{tr['start_frame']}** ({sec:.2f}s)", unsafe_allow_html=True)
                if tr["exists_on_disk"]:
                    st.audio(tr["file_path"])
                a1, a2, a3 = st.columns([1, 1, 0.8])
                with a1:
                    nf = st.number_input("Frame", 0, 50000, int(tr["start_frame"]), key=f"af_{tr['id']}")
                with a2:
                    nv = st.slider("Vol", 0.0, 2.0, float(tr["volume"]), 0.05, key=f"av_{tr['id']}")
                with a3:
                    if st.button("Sync", key=f"as_{tr['id']}"):
                        update_audio_sync(tr["id"], int(nf), float(nv))
                        st.rerun()


# ---------------------------------------------------------------------------
# 7. Rendering & Approval
# ---------------------------------------------------------------------------

def _tab_rendering() -> None:
    series = _select_series(key="ren_series")
    if not series:
        return
    ep = _select_episode(series["id"], key="ren_ep")
    if not ep:
        return
    scenes = list_anim_scenes(ep["id"])
    c1, c2 = st.columns([1.05, 1.2])
    with c1:
        st.markdown("#### Render Controls (16 GB RAM Safe)")
        fmt_choice = st.selectbox(
            "Target Resolution",
            ["horizontal_episode", "vertical_short"],
            index=0 if ep["format_type"] == "horizontal_episode" else 1,
            format_func=lambda k: ANIMATION_FORMAT_PRESETS[k]["label"],
        )
        out_fps = st.selectbox("Export Frame Rate", list(ANIMATION_EXPORT_FPS_OPTIONS), index=list(ANIMATION_EXPORT_FPS_OPTIONS).index(int(ep["export_fps"])))
        force = st.checkbox("Force re-render cached scenes", value=False)
        preset = ANIMATION_FORMAT_PRESETS[fmt_choice]

        if st.button("Render Full Episode (Cached Scenes + Audio)", type="primary", disabled=not scenes):
            prog = st.progress(0.0, text="Rendering scenes...")
            try:
                out = render_animation_episode(
                    ep["id"],
                    export_fps=int(out_fps),
                    width_override=preset["width"],
                    height_override=preset["height"],
                    force_rerender_scenes=force,
                    progress_cb=lambda p, m: prog.progress(min(1.0, p / 100.0), text=f"{p:.0f}% — {m}"),
                )
                st.success(f"Episode rendered in {out['elapsed_sec']}s! {out['qc_summary']}")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

        st.markdown("##### Scene-by-Scene Render & Blender 5.3.1 FX")
        for sc in scenes:
            with st.expander(f"SC {sc['scene_number']:02d} • {sc['shot_number']} — {sc['title']} ({'cached' if sc.get('render_cache_path') else 'pending'})"):
                b1, b2 = st.columns(2)
                with b1:
                    if st.button("Render Scene", key=f"rsc_{sc['id']}"):
                        res = render_animation_scene(sc["id"], width=preset["width"], height=preset["height"], export_fps=int(out_fps), force_rerender=force)
                        msg = "Cache hit!" if res["cached_hit"] else f"Rendered in {res['elapsed_sec']}s"
                        st.success(msg)
                        st.rerun()
                with b2:
                    if st.button("Generate Blender FX Script", key=f"bfx_{sc['id']}"):
                        sp = generate_blender_2d_fx_script(sc["id"], fx_type="impact_burst")
                        st.success(f"Saved `{sp.name}`")
                if sc.get("render_cache_path") and Path(sc["render_cache_path"]).exists():
                    st.video(sc["render_cache_path"])

    with c2:
        renders = [r for r in list_anim_renders(ep["id"]) if r["render_scope"] == "episode"]
        st.markdown(f"#### Episode Previews & Approval ({len(renders)})")
        if not renders:
            st.caption("No full episode renders yet.")
        for ren in renders:
            with st.container(border=True):
                st.markdown(
                    f"**Render #{ren['id']}** "
                    + badge_html(ren["approval_status"], status_tone(ren["approval_status"]))
                    + f" `{ren['width']}×{ren['height']} @ {ren['export_fps']}fps`",
                    unsafe_allow_html=True,
                )
                st.caption(ren["qc_summary"])
                if Path(ren["output_path"]).exists():
                    st.video(ren["output_path"])
                with st.form(f"arev_{ren['id']}"):
                    reviewer = st.text_input("Reviewer", value="local_user")
                    notes = st.text_input("Review Notes")
                    ca, cc, cr = st.columns(3)
                    with ca:
                        ok = st.form_submit_button("✅ Approve", type="primary")
                    with cc:
                        chg = st.form_submit_button("✏️ Changes")
                    with cr:
                        rej = st.form_submit_button("❌ Reject")
                    if ok:
                        review_anim_render(ren["id"], "approved", reviewer=reviewer, notes=notes)
                        st.success("Approved!")
                        st.rerun()
                    elif chg:
                        review_anim_render(ren["id"], "changes_requested", reviewer=reviewer, notes=notes)
                        st.rerun()
                    elif rej:
                        review_anim_render(ren["id"], "rejected", reviewer=reviewer, notes=notes)
                        st.rerun()


def render_animation_studio_page() -> None:
    render_hero(
        "NEXORA 2D Animation Studio",
        "Original cartoon production pipeline • OpenToonz • Krita • Blender 5.3.1 FX • Cached scene-by-scene FFmpeg rendering (24/30 FPS).",
    )
    series_list = list_series()
    eps = list_episodes()
    chars = list_characters()
    bgs = list_backgrounds()
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi("Series", len(series_list), "Unlimited original series")
    with k2:
        render_kpi("Episodes", len(eps), "1080p & 9:16 Shorts")
    with k3:
        render_kpi("Characters", len(chars), "Turnarounds & palettes")
    with k4:
        render_kpi("Backgrounds", len(bgs), "Multi-layer FG/MG/BG")

    _render_toolchain_bar()
    st.markdown("")

    tabs = st.tabs([
        "Episode Manager",
        "Character Studio",
        "Background Studio",
        "Storyboard Studio",
        "Animation Studio",
        "Audio Studio",
        "Rendering & Approval",
    ])
    with tabs[0]:
        _tab_episodes()
    with tabs[1]:
        _tab_characters()
    with tabs[2]:
        _tab_backgrounds()
    with tabs[3]:
        _tab_storyboard()
    with tabs[4]:
        _tab_animation()
    with tabs[5]:
        _tab_audio()
    with tabs[6]:
        _tab_rendering()
