"""End-to-end automated tests for NEXORA Universal Video Creation Studio."""

from __future__ import annotations

import ast
import json
import math
import struct
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from nexora import config
from nexora.db import get_setting, init_db, list_history, set_setting
from nexora.services.channels import (
    add_character_ref,
    create_channel,
    list_channels,
    list_character_refs,
    save_branding_asset,
    update_branding,
)
from nexora.services.export_manager import (
    export_approved_project,
    list_exports,
    record_approval,
)
from nexora.services.integrations import (
    export_audacity_bundle,
    export_kdenlive_project,
    generate_blender_script,
    generate_script_with_ollama,
)
from nexora.services.media import (
    generate_placeholder_image,
    import_media_bytes,
    list_media,
)
from nexora.services.projects import (
    create_project,
    list_projects,
    sync_scene_durations_to_audio,
    update_project,
)
from nexora.services.qc import get_latest_qc
from nexora.services.render_engine import validate_project_for_render
from nexora.services.render_queue import enqueue_render_job, process_render_job
from nexora.services.scripts import (
    create_script,
    generate_scene_breakdown_from_script,
    import_script_file,
    list_scenes,
    update_scene,
)
from nexora.services.subtitles import (
    build_srt,
    build_vtt,
    generate_cues_from_scenes,
    parse_srt_or_vtt,
    save_subtitle_track,
)
from nexora.storage import save_bytes_nondestructive


def _make_wav_bytes(duration_sec: float = 2.0, freq: float = 440.0, sample_rate: int = 48000) -> bytes:
    import io

    buf = io.BytesIO()
    n_samples = int(duration_sec * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2.0 * math.pi * freq * (i / sample_rate)))
            frames += struct.pack("<h", val)
        wf.writeframes(bytes(frames))
    return buf.getvalue()


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "nexora_data"
    channels_dir = data_dir / "channels"
    temp_dir = data_dir / "temp"
    logs_dir = data_dir / "logs"
    db_file = data_dir / "nexora.db"

    monkeypatch.setattr(config, "DATA_ROOT", data_dir)
    monkeypatch.setattr(config, "CHANNELS_ROOT", channels_dir)
    monkeypatch.setattr(config, "TEMP_ROOT", temp_dir)
    monkeypatch.setattr(config, "LOGS_ROOT", logs_dir)
    monkeypatch.setattr(config, "DB_PATH", db_file)

    import nexora.db as db_mod
    import nexora.storage as storage_mod
    import nexora.services.render_engine as render_mod

    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    monkeypatch.setattr(storage_mod, "CHANNELS_ROOT", channels_dir)
    monkeypatch.setattr(render_mod, "TEMP_ROOT", temp_dir)

    init_db(db_file)
    return db_file


def test_settings_and_auto_publish_lock(isolated_env: Path) -> None:
    set_setting("auto_publish_enabled", "true", db_path=isolated_env)
    assert get_setting("auto_publish_enabled", db_path=isolated_env) == "false"


def test_unlimited_channels_isolation_and_nondestructive_storage(isolated_env: Path, tmp_path: Path) -> None:
    ch1 = create_channel("Alpha Explainers", language="en", niche="Science", db_path=isolated_env)
    ch2 = create_channel("Beta Stories", language="ta", niche="Folklore", default_format="long_form", db_path=isolated_env)
    assert ch1["channel_uid"] != ch2["channel_uid"]
    assert ch1["folder_path"] != ch2["folder_path"]
    assert Path(ch1["folder_path"], "images").is_dir()
    assert Path(ch2["folder_path"], "exports").is_dir()
    assert len(list_channels(db_path=isolated_env)) == 2

    update_branding(ch1["id"], primary_color="#112233", caption_style="clean_boxed", db_path=isolated_env)
    img_card = generate_placeholder_image(ch1["id"], "Logo", width=256, height=256, db_path=isolated_env)
    logo_bytes = Path(img_card["file_path"]).read_bytes()
    logo_path = save_branding_asset(ch1["id"], "logo", "brand.png", logo_bytes, db_path=isolated_env)
    assert logo_path.exists()

    add_character_ref(
        ch1["id"],
        name="Host Bot",
        role="Narrator",
        visual_anchor="Minimalist blue geometric cube host",
        image_filename="host.png",
        image_bytes=logo_bytes,
        db_path=isolated_env,
    )
    assert len(list_character_refs(ch1["id"], db_path=isolated_env)) == 1
    assert len(list_character_refs(ch2["id"], db_path=isolated_env)) == 0

    # Non-destructive save: identical deduplicates, differing versions as __v2
    d = tmp_path / "vault"
    p1, _h1, dedup1 = save_bytes_nondestructive(d, "frame.txt", b"hello-v1")
    p2, _h2, dedup2 = save_bytes_nondestructive(d, "frame.txt", b"hello-v1")
    p3, _h3, dedup3 = save_bytes_nondestructive(d, "frame.txt", b"hello-v2")
    assert p1 == p2 and dedup2 is True and dedup1 is False
    assert p3 != p1 and dedup3 is False and "__v2" in p3.name
    assert p1.read_bytes() == b"hello-v1"
    assert p3.read_bytes() == b"hello-v2"


def test_scripts_breakdown_subtitles_and_offline_ai(isolated_env: Path) -> None:
    ch = create_channel("Tech Bite", language="en", niche="Hardware", db_path=isolated_env)
    draft = generate_script_with_ollama("NVMe SSD caching", format_type="shorts", ollama_url="http://127.0.0.1:19999", db_path=isolated_env)
    assert draft["source"] == "offline_template"
    assert draft["body"]

    sc = create_script(
        ch["id"],
        title="NVMe Caching",
        hook=draft["hook"],
        body=draft["body"],
        cta=draft["cta"],
        format_type="shorts",
        source=draft["source"],
        db_path=isolated_env,
    )
    scenes = generate_scene_breakdown_from_script(sc["id"], max_words_per_scene=12, db_path=isolated_env)
    assert len(scenes) >= 3

    # Also test importing existing story.json read-only
    story_file = Path(__file__).resolve().parent.parent / "story.json"
    if story_file.exists():
        imp_script, imp_scenes = import_script_file(
            ch["id"], "story.json", story_file.read_bytes(), format_type="shorts", db_path=isolated_env
        )
        assert imp_script["word_count"] > 20
        assert len(imp_scenes) >= 5

    proj = create_project(ch["id"], "NVMe Short 01", format_type="shorts", script_id=sc["id"], db_path=isolated_env)
    cues = generate_cues_from_scenes(proj["id"], max_words_per_cue=6, db_path=isolated_env)
    assert len(cues) >= 3
    srt_text = build_srt(cues)
    vtt_text = build_vtt(cues)
    assert "-->" in srt_text
    assert vtt_text.startswith("WEBVTT")
    parsed = parse_srt_or_vtt(srt_text)
    assert len(parsed) == len(cues)

    sub_row = save_subtitle_track(proj["id"], cues, title="EN Main", language="en", db_path=isolated_env)
    assert Path(sub_row["srt_path"]).exists()
    assert Path(sub_row["vtt_path"]).exists()
    assert Path(sub_row["ass_path"]).exists()


def test_full_shorts_render_qc_approval_export_and_bridges(isolated_env: Path) -> None:
    ch = create_channel("Shorts Lab", language="en", niche="Explainers", default_fps=24, db_path=isolated_env)
    img1 = generate_placeholder_image(ch["id"], "Hook Card", width=1080, height=1920, db_path=isolated_env)
    img2 = generate_placeholder_image(ch["id"], "Payoff Card", width=1080, height=1920, db_path=isolated_env)
    save_branding_asset(ch["id"], "watermark", "wm.png", Path(img1["file_path"]).read_bytes(), db_path=isolated_env)

    vo1 = import_media_bytes(ch["id"], "vo1.wav", _make_wav_bytes(1.6, 440.0), asset_type="audio_voice", db_path=isolated_env)
    vo2 = import_media_bytes(ch["id"], "vo2.wav", _make_wav_bytes(1.6, 523.0), asset_type="audio_voice", db_path=isolated_env)
    music = import_media_bytes(ch["id"], "bed.wav", _make_wav_bytes(4.0, 196.0), asset_type="audio_music", db_path=isolated_env)
    assert len(list_media(ch["id"], db_path=isolated_env)) == 5

    sc = create_script(
        ch["id"],
        title="Fast Short Demo",
        body="First quick fact about video pipelines. Second payoff sentence for the viewer.",
        format_type="shorts",
        db_path=isolated_env,
    )
    generate_scene_breakdown_from_script(sc["id"], max_words_per_scene=8, db_path=isolated_env)

    proj = create_project(
        ch["id"],
        title="Short Render Test",
        format_type="shorts",
        script_id=sc["id"],
        width=1080,
        height=1920,
        fps=24,
        x264_preset="ultrafast",
        crf=26,
        burn_subtitles=True,
        include_watermark=True,
        db_path=isolated_env,
    )
    update_project(proj["id"], music_media_id=music["id"], music_volume=0.18, db_path=isolated_env)
    scenes = list_scenes(project_id=proj["id"], db_path=isolated_env)
    assert len(scenes) >= 2
    update_scene(scenes[0]["id"], image_media_id=img1["id"], audio_media_id=vo1["id"], camera_motion="zoom_in", pause_after_sec=0.1, db_path=isolated_env)
    update_scene(scenes[1]["id"], image_media_id=img2["id"], audio_media_id=vo2["id"], camera_motion="pan_right", pause_after_sec=0.1, db_path=isolated_env)

    sync_res = sync_scene_durations_to_audio(proj["id"], db_path=isolated_env)
    assert sync_res["synced_scenes"] == 2
    cues = generate_cues_from_scenes(proj["id"], max_words_per_cue=5, db_path=isolated_env)
    save_subtitle_track(proj["id"], cues, db_path=isolated_env)

    # Kdenlive XML, Audacity LOF/Labels, Blender 5.3.1 script
    kden_path = export_kdenlive_project(proj["id"], db_path=isolated_env)
    root = ET.parse(kden_path).getroot()
    assert root.tag == "mlt"
    assert root.find("profile").attrib["width"] == "1080"
    assert root.find("profile").attrib["height"] == "1920"

    aud = export_audacity_bundle(proj["id"], db_path=isolated_env)
    assert Path(aud["lof_path"]).exists() and "file " in Path(aud["lof_path"]).read_text(encoding="utf-8")
    assert Path(aud["labels_path"]).exists()

    bl_script = generate_blender_script(ch["id"], "Intro Title", width=1080, height=1920, fps=24, db_path=isolated_env)
    ast.parse(bl_script.read_text(encoding="utf-8"))

    # Pre-flight validation & real FFmpeg render
    val = validate_project_for_render(proj["id"], db_path=isolated_env)
    assert val["valid"] is True

    job = enqueue_render_job(proj["id"], job_type="full_render", threads=2, db_path=isolated_env)
    done = process_render_job(job["id"], db_path=isolated_env)
    assert done["status"] == "completed"
    assert Path(done["output_path"]).exists()
    assert Path(done["thumbnail_path"]).exists()
    assert done["file_size_bytes"] > 5000

    qc = get_latest_qc(done["id"], db_path=isolated_env)
    assert qc is not None
    assert qc["overall_status"] in ("pass", "warn")

    # Approval gate MUST block export before approval
    with pytest.raises(PermissionError):
        export_approved_project(proj["id"], render_job_id=done["id"], db_path=isolated_env)

    # Explicit human approval unlocks export
    record_approval(done["id"], "approved", reviewer="tester", checklist={"visual": True, "audio": True}, db_path=isolated_env)
    exp = export_approved_project(
        proj["id"],
        render_job_id=done["id"],
        yt_title="Verified Short",
        yt_description="Manual upload description",
        yt_tags="demo, local",
        db_path=isolated_env,
    )
    assert Path(exp["video_path"]).exists()
    assert Path(exp["subtitle_path"]).exists()
    assert Path(exp["kdenlive_path"]).exists()
    manifest = json.loads(Path(exp["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["auto_publish"] is False
    assert len(list_exports(ch["id"], db_path=isolated_env)) == 1
    assert len(list_history(channel_id=ch["id"], db_path=isolated_env)) >= 8


def test_long_form_16x9_render_missing_media_slate_fallback(isolated_env: Path) -> None:
    ch = create_channel("Long Form Studio", language="en", niche="Documentary", default_format="long_form", default_fps=24, db_path=isolated_env)
    sc = create_script(
        ch["id"],
        title="Landscape Episode",
        body="Chapter one opens the story clearly. Chapter two explains the mechanism.",
        format_type="long_form",
        db_path=isolated_env,
    )
    generate_scene_breakdown_from_script(sc["id"], max_words_per_scene=10, db_path=isolated_env)
    proj = create_project(
        ch["id"],
        title="Long Form Test",
        format_type="long_form",
        script_id=sc["id"],
        width=1920,
        height=1080,
        fps=24,
        x264_preset="ultrafast",
        crf=28,
        burn_subtitles=False,
        db_path=isolated_env,
    )
    assert len(list_projects(ch["id"], format_type="long_form", db_path=isolated_env)) == 1
    scenes = list_scenes(project_id=proj["id"], db_path=isolated_env)
    for s in scenes:
        update_scene(s["id"], duration_sec=1.5, pause_after_sec=0.0, camera_motion="static", db_path=isolated_env)

    # Even with no images or audio attached, NEXORA handles missing media gracefully via slates + silence
    val = validate_project_for_render(proj["id"], allow_missing_media_slate=True, db_path=isolated_env)
    assert val["valid"] is True
    assert len(val["warnings"]) >= 1

    strict_val = validate_project_for_render(proj["id"], allow_missing_media_slate=False, db_path=isolated_env)
    assert strict_val["valid"] is False

    job = enqueue_render_job(proj["id"], job_type="full_render", threads=2, db_path=isolated_env)
    done = process_render_job(job["id"], allow_missing_media_slate=True, db_path=isolated_env)
    assert done["status"] == "completed"
    qc = get_latest_qc(done["id"], db_path=isolated_env)
    assert qc is not None
    checks = {c["check"]: c["status"] for c in qc["checks"]}
    assert checks["Resolution"] == "pass"
    assert checks["Aspect Ratio (16:9)"] == "pass"
    assert checks["Video Codec"] == "pass"
    assert checks["Audio Codec"] == "pass"
