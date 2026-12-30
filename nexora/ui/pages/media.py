"""Modules 6, 7 & 8: Media Library, Image Asset Manager, and Voice & Audio Manager."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from nexora.services.media import (
    generate_placeholder_image,
    import_media_bytes,
    import_media_from_path,
    list_media,
    remove_media_record,
    update_media_metadata,
)
from nexora.ui.components import badge_html, format_bytes, render_hero, select_channel_widget


def render_media_page() -> None:
    render_hero(
        "Media Library, Images & Audio",
        "Non-destructive per-channel asset vault with SHA-256 deduplication, FFprobe metadata, storyboard card generator, and Audacity-ready audio management.",
    )
    ch = select_channel_widget("Active Channel", key="media_ch")
    if not ch:
        return

    tab_all, tab_images, tab_audio, tab_import = st.tabs(
        ["Media Library", "Image Asset Manager", "Voice & Audio Manager", "Import Local Path / Folder"]
    )

    with tab_images:
        c_up, c_gen = st.columns([1.2, 1.0])
        with c_up:
            st.markdown("#### Upload Image Assets")
            uploads = st.file_uploader(
                "Drop PNG / JPG / WebP images",
                type=["png", "jpg", "jpeg", "webp", "bmp"],
                accept_multiple_files=True,
                key=f"img_up_{ch['id']}",
            )
            img_tags = st.text_input("Tags (comma-separated)", value="scene", key="img_tags")
            if uploads and st.button("Save Images to Channel Vault", type="primary"):
                for uf in uploads:
                    import_media_bytes(ch["id"], uf.name, uf.getvalue(), asset_type="image", tags=img_tags)
                st.success(f"Imported {len(uploads)} image(s) non-destructively into `{ch['channel_uid']}/images/`.")
                st.rerun()

        with c_gen:
            st.markdown("#### Storyboard Card Generator (Offline)")
            with st.form("gen_slate_form"):
                stitle = st.text_input("Card Title", value="Opening Hook Scene")
                sfmt = st.selectbox("Aspect Ratio", ["9:16 (1080x1920)", "16:9 (1920x1080)"])
                sc1, sc2 = st.columns(2)
                with sc1:
                    sbg = st.color_picker("Background", ch.get("background_color") or "#0F172A")
                with sc2:
                    sacc = st.color_picker("Accent", ch.get("primary_color") or "#6366F1")
                if st.form_submit_button("Generate Storyboard PNG", type="primary"):
                    w, h = (1080, 1920) if "9:16" in sfmt else (1920, 1080)
                    item = generate_placeholder_image(ch["id"], stitle, width=w, height=h, bg_hex=sbg, accent_hex=sacc)
                    st.success(f"Created storyboard card: `{item['original_filename']}`")
                    st.rerun()

        imgs = list_media(channel_id=ch["id"], asset_types=["image", "character_ref", "logo"])
        st.markdown(f"#### Channel Images ({len(imgs)})")
        if not imgs:
            st.caption("No images indexed yet.")
        else:
            cols = st.columns(4)
            for idx, item in enumerate(imgs):
                with cols[idx % 4]:
                    with st.container(border=True):
                        if item["exists_on_disk"]:
                            st.image(item["file_path"], use_container_width=True)
                        else:
                            st.warning("Missing on disk")
                        st.markdown(f"**{item['title']}**")
                        st.caption(f"{item['width']}×{item['height']} • {format_bytes(item['file_size_bytes'])}")
                        if st.button("Unlink", key=f"un_img_{item['id']}"):
                            remove_media_record(item["id"])
                            st.rerun()

    with tab_audio:
        st.markdown("#### Upload Voiceovers, Music Beds & SFX")
        st.caption("Record or master audio in **Audacity** (WAV 48 kHz recommended), then import non-destructively here.")
        ac1, ac2 = st.columns([1.2, 1.0])
        with ac1:
            a_type = st.selectbox(
                "Audio Category",
                ["audio_voice", "audio_music", "audio_sfx"],
                format_func=lambda x: {"audio_voice": "Voiceover / Narration", "audio_music": "Background Music", "audio_sfx": "Sound Effect (SFX)"}[x],
            )
        with ac2:
            a_tags = st.text_input("Audio Tags", value="mastered", key="a_tags")
        a_files = st.file_uploader(
            "Upload WAV / MP3 / M4A / FLAC / OGG",
            type=["wav", "mp3", "m4a", "aac", "flac", "ogg"],
            accept_multiple_files=True,
            key=f"aud_up_{ch['id']}",
        )
        if a_files and st.button("Save Audio to Channel Vault", type="primary"):
            for uf in a_files:
                import_media_bytes(ch["id"], uf.name, uf.getvalue(), asset_type=a_type, tags=a_tags)
            st.success(f"Imported {len(a_files)} audio file(s) safely.")
            st.rerun()

        audios = list_media(channel_id=ch["id"], asset_types=["audio_voice", "audio_music", "audio_sfx"])
        st.markdown(f"#### Audio Assets ({len(audios)})")
        if not audios:
            st.caption("No audio assets indexed yet.")
        for item in audios:
            with st.container(border=True):
                c1, c2, c3 = st.columns([1.4, 2.0, 0.7])
                with c1:
                    st.markdown(f"**{item['title']}**")
                    st.markdown(badge_html(item["asset_type"], "cyan"), unsafe_allow_html=True)
                    st.caption(
                        f"{item['duration_sec']:.2f}s • {item['sample_rate']} Hz • "
                        f"{item['audio_channels']}ch • {format_bytes(item['file_size_bytes'])}"
                    )
                with c2:
                    if item["exists_on_disk"]:
                        st.audio(item["file_path"])
                    else:
                        st.warning("File missing on disk")
                with c3:
                    if st.button("Unlink", key=f"un_aud_{item['id']}"):
                        remove_media_record(item["id"])
                        st.rerun()

    with tab_all:
        f1, f2 = st.columns([2, 1])
        with f1:
            query = st.text_input("Search media by title, filename, or tag")
        with f2:
            kind = st.selectbox("Filter Type", ["all", "image", "audio_voice", "audio_music", "audio_sfx", "video", "blender_render"])
        types = None if kind == "all" else [kind]
        assets = list_media(channel_id=ch["id"], asset_types=types, search=query)
        st.markdown(f"#### All Assets ({len(assets)})")
        for item in assets:
            with st.expander(f"[{item['asset_type']}] {item['title']} — {item['original_filename']} ({format_bytes(item['file_size_bytes'])})"):
                st.caption(f"Path: `{item['file_path']}` • SHA-256: `{item['sha256'][:16]}…` • Exists: `{item['exists_on_disk']}`")
                if item["width"]:
                    st.caption(f"Dimensions: {item['width']}x{item['height']} • Codec: {item['codec']}")
                if item["duration_sec"]:
                    st.caption(f"Duration: {item['duration_sec']:.2f}s • Sample rate: {item['sample_rate']} Hz")
                with st.form(f"meta_{item['id']}"):
                    nt = st.text_input("Title", value=item["title"])
                    ntg = st.text_input("Tags", value=item["tags"] or "")
                    nnt = st.text_area("Notes", value=item["notes"] or "", height=60)
                    c_s, c_d = st.columns([3, 1])
                    with c_s:
                        if st.form_submit_button("Update Metadata"):
                            update_media_metadata(item["id"], nt, ntg, nnt)
                            st.success("Updated.")
                            st.rerun()
                    with c_d:
                        if st.form_submit_button("Unlink (keep file)"):
                            remove_media_record(item["id"])
                            st.rerun()

    with tab_import:
        st.markdown("#### Non-Destructive Import from Local Path")
        st.caption("Copies existing files on your machine (including existing workspace `scenes/` or `output/audio/` assets) into this channel's isolated folder without ever modifying the originals.")
        with st.form("import_path_form"):
            local_path = st.text_input("Absolute or relative file path", placeholder="/path/to/scene.jpg")
            cat = st.selectbox("Asset Category (optional override)", ["auto", "image", "audio_voice", "audio_music", "audio_sfx", "video", "blender_render"])
            custom_title = st.text_input("Title (optional)")
            if st.form_submit_button("Copy & Index Asset", type="primary"):
                try:
                    item = import_media_from_path(
                        channel_id=ch["id"],
                        src_path=local_path.strip(),
                        asset_type=None if cat == "auto" else cat,
                        title=custom_title,
                    )
                    st.success(f"Imported `{item['original_filename']}` → `{item['file_path']}`")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
