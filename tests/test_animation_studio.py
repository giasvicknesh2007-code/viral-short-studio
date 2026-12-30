"""Comprehensive tests for NEXORA 2D Animation Studio modules."""

from __future__ import annotations

import ast
import io
import json
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from nexora import config
from nexora.db import init_db
from nexora.services.animation.audio import (
    add_anim_audio_track,
    list_anim_audio_tracks,
    synthesize_cartoon_sfx,
)
from nexora.services.animation.backgrounds import (
    create_background,
    generate_layered_background_starter,
    list_backgrounds,
)
from nexora.services.animation.bridges import (
    create_animation_backup,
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
)
from nexora.services.animation.storyboard import (
    assign_character_to_scene,
    create_anim_scene,
    generate_storyboard_panel,
    list_anim_scenes,
    list_scene_characters,
)
from nexora.services.animation.studio import (
    auto_generate_lipsync_from_dialogue,
    create_animation_cycle,
    import_sequence_frames,
    list_animation_cycles,
    list_lipsync_cues,
    list_sequence_frames,
)


def _draw_bouncing_character_frame(width: int, height: int, frame_idx: int, total: int, color: str = "#F59E0B") -> bytes:
    """Create a transparent RGBA cartoon bouncing-character frame (100% original geometry)."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    t = frame_idx / max(1, total - 1)
    cx = int(width * (0.22 + 0.56 * t))
    bounce = abs((t * 4) % 2 - 1)
    cy = int(height * (0.64 - 0.16 * bounce))
    # Squash & stretch
    rx = 72 if bounce < 0.25 else 52
    ry = 48 if bounce < 0.25 else 68
    draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=color, outline="#111827", width=6)
    # Expressive cartoon eyes
    draw.ellipse([cx - 24, cy - 22, cx - 4, cy + 4], fill="#FFFFFF", outline="#111827", width=3)
    draw.ellipse([cx + 4, cy - 22, cx + 24, cy + 4], fill="#FFFFFF", outline="#111827", width=3)
    draw.ellipse([cx - 14, cy - 14, cx - 6, cy - 4], fill="#111827")
    draw.ellipse([cx + 10, cy - 14, cx + 18, cy - 4], fill="#111827")
    # Small ear puffs
    draw.ellipse([cx - 46, cy - ry - 18, cx - 18, cy - ry + 12], fill=color, outline="#111827", width=4)
    draw.ellipse([cx + 18, cy - ry - 18, cx + 46, cy - ry + 12], fill=color, outline="#111827", width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def anim_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "nexora_data"
    db_file = data_dir / "nexora.db"
    anim_root = data_dir / "animation"
    series_root = anim_root / "series"
    temp_dir = data_dir / "temp"

    import nexora.db as db_mod
    import nexora.services.animation.renderer as ren_mod
    import nexora.services.animation.storage as st_mod

    monkeypatch.setattr(config, "DATA_ROOT", data_dir)
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(config, "ANIMATION_ROOT", anim_root)
    monkeypatch.setattr(config, "ANIMATION_SERIES_ROOT", series_root)
    monkeypatch.setattr(config, "TEMP_ROOT", temp_dir)
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    monkeypatch.setattr(st_mod.config, "ANIMATION_SERIES_ROOT", series_root)
    monkeypatch.setattr(ren_mod, "TEMP_ROOT", temp_dir)

    init_db(db_file)
    return db_file


def test_full_2d_animation_pipeline_horizontal_and_vertical(anim_env: Path) -> None:
    # 1. Series & Episode Manager
    series = create_series(
        "Brass Alley Mischief",
        genre="Slapstick Chase Comedy",
        logline="An inventive clockwork mouse outsmarts a grumpy sweeping cat in a bustling bakery.",
        default_width=1920,
        default_height=1080,
        default_fps=24,
        db_path=anim_env,
    )
    assert len(list_series(db_path=anim_env)) == 1

    # 2. Character Studio (original characters, palettes, turnaround sheet, Krita source)
    pip = create_character(
        series["id"],
        name="Pip",
        role="Lead",
        archetype="Clever clockwork mouse",
        palette=[{"name": "Amber", "hex": "#F59E0B"}, {"name": "Teal", "hex": "#14B8A6"}],
        consistency_notes="Brass winding key on back always spins clockwise.",
        db_path=anim_env,
    )
    ms = generate_turnaround_sheet_guide(pip["id"], db_path=anim_env)
    assert Path(ms["file_path"]).exists()
    # Non-destructive Krita placeholder save
    save_character_asset(pip["id"], "krita", "pip_turnaround.kra", b"KRITA-MOCK-V1", label="Master KRA", db_path=anim_env)
    save_character_asset(pip["id"], "krita", "pip_turnaround.kra", b"KRITA-MOCK-V2", label="Master KRA v2", db_path=anim_env)
    assets = list_character_assets(pip["id"], db_path=anim_env)
    assert len(assets) == 3
    kra_paths = [a["file_path"] for a in assets if a["asset_kind"] == "krita"]
    assert len(set(kra_paths)) == 2  # Never overwrote source drawing!
    assert len(list_characters(series["id"], db_path=anim_env)) == 1

    # 3. Background Studio (reusable multi-layer FG/MG/BG)
    bg = create_background(series["id"], "Bakery Kitchen", location="Interior", lighting_time="morning", width=1920, height=1080, continuity_notes="Flour sack on lower right", db_path=anim_env)
    layers = generate_layered_background_starter(bg["id"], db_path=anim_env)
    assert all(Path(p).exists() for p in layers.values())
    assert len(list_backgrounds(series["id"], db_path=anim_env)) == 1

    # 4. Episode & Storyboard Studio
    ep = create_episode(series["id"], 1, "The Great Dough Dash", format_type="horizontal_episode", animation_fps=24, export_fps=24, db_path=anim_env)
    assign_character_to_episode(ep["id"], pip["id"], episode_role="Prankster", db_path=anim_env)
    assert len(list_episode_characters(ep["id"], db_path=anim_env)) == 1
    assert len(list_episodes(series["id"], db_path=anim_env)) == 1

    sc1 = create_anim_scene(
        ep["id"],
        scene_number=1,
        shot_number="1A",
        title="Pip Springs Into Action",
        camera_angle="wide_shot",
        action_description="Pip leaps across the bakery counter while ducking a sweeping broom.",
        comedy_beat="Oversized wind-up key spins mid-air before landing on a dough ball.",
        dialogue="Whoa! Catch me if you can!",
        sound_cues="whoosh, boing, footsteps",
        duration_frames=24,
        fps=24,
        background_id=bg["id"],
        db_path=anim_env,
    )
    assign_character_to_scene(sc1["id"], pip["id"], expression="grinning", db_path=anim_env)
    assert len(list_scene_characters(sc1["id"], db_path=anim_env)) == 1
    sb_png = generate_storyboard_panel(sc1["id"], db_path=anim_env)
    assert sb_png.exists()
    assert len(list_anim_scenes(ep["id"], db_path=anim_env)) == 1

    # 5. Animation Studio: frame sequence, cycles, lip-sync, OpenToonz .tnz, Blender 5.3.1 FX, ZIP backup
    seq_files = [(f"frame_{i:04d}.png", _draw_bouncing_character_frame(640, 360, i, 12)) for i in range(12)]
    import_sequence_frames(sc1["id"], seq_files, db_path=anim_env)
    assert len(list_sequence_frames(sc1["id"], db_path=anim_env)) == 12

    cy = create_animation_cycle(series["id"], "Pip Jump Arc", cycle_type="jump", exposure="on_2s", fps=24, total_frames=12, character_id=pip["id"], scene_id=sc1["id"], db_path=anim_env)
    assert len(list_animation_cycles(series["id"], db_path=anim_env)) == 1
    assert cy["exposure"] == "on_2s"

    lips = auto_generate_lipsync_from_dialogue(sc1["id"], character_id=pip["id"], db_path=anim_env)
    assert len(lips) >= 3 and len(list_lipsync_cues(sc1["id"], db_path=anim_env)) == len(lips)

    tnz = generate_opentoonz_scene(sc1["id"], db_path=anim_env)
    tnz_root = ET.parse(tnz).getroot()
    assert tnz_root.tag == "tnz"
    assert tnz_root.attrib["framecount"] == "24"

    bl_py = generate_blender_2d_fx_script(sc1["id"], fx_type="impact_burst", db_path=anim_env)
    ast.parse(bl_py.read_text(encoding="utf-8"))

    bk = create_animation_backup(series["id"], episode_id=ep["id"], label="pre_render", db_path=anim_env)
    assert Path(bk["backup_zip_path"]).exists()
    with zipfile.ZipFile(bk["backup_zip_path"], "r") as zf:
        assert any(name.endswith(".tnz") for name in zf.namelist())
    assert len(list_backups(series["id"], db_path=anim_env)) == 1

    # 6. Audio Studio (frame-synced cartoon SFX)
    add_anim_audio_track(ep["id"], "cartoon_sfx", "Boing Jump", "boing.wav", synthesize_cartoon_sfx("boing"), start_frame=4, db_path=anim_env)
    add_anim_audio_track(ep["id"], "impact", "Dough Bonk", "bonk.wav", synthesize_cartoon_sfx("bonk"), start_frame=16, db_path=anim_env)
    assert len(list_anim_audio_tracks(ep["id"], db_path=anim_env)) == 2

    # 7. Scene-by-scene rendering + cache hit verification (1920x1080 @ 24fps)
    r1 = render_animation_scene(sc1["id"], width=1920, height=1080, export_fps=24, db_path=anim_env)
    assert r1["cached_hit"] is False and Path(r1["output_path"]).exists()
    r2 = render_animation_scene(sc1["id"], width=1920, height=1080, export_fps=24, db_path=anim_env)
    assert r2["cached_hit"] is True  # Unchanged scene skips re-render!

    # Full episode render @ 24fps horizontal 1920x1080
    ep_ren = render_animation_episode(ep["id"], export_fps=24, db_path=anim_env)
    assert Path(ep_ren["output_path"]).exists()
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", ep_ren["output_path"]], capture_output=True, text=True, check=True)
    streams = json.loads(probe.stdout)["streams"]
    vs = next(s for s in streams if s["codec_type"] == "video")
    aus = next(s for s in streams if s["codec_type"] == "audio")
    assert (vs["width"], vs["height"]) == (1920, 1080)
    assert vs["codec_name"] == "h264"
    assert vs["avg_frame_rate"] == "24/1"
    assert aus["codec_name"] == "aac"

    # Optional 30 FPS vertical Short export from same scene!
    short_ren = render_animation_episode(ep["id"], export_fps=30, width_override=1080, height_override=1920, db_path=anim_env)
    probe2 = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", short_ren["output_path"]], capture_output=True, text=True, check=True)
    vs2 = next(s for s in json.loads(probe2.stdout)["streams"] if s["codec_type"] == "video")
    assert (vs2["width"], vs2["height"]) == (1080, 1920)
    assert vs2["avg_frame_rate"] == "30/1"

    # Approval workflow
    review_anim_render(ep_ren["id"], "approved", reviewer="director", notes="Great bounce timing!", db_path=anim_env)
    revs = list_anim_renders(ep["id"], db_path=anim_env)
    assert any(r["approval_status"] == "approved" for r in revs)
