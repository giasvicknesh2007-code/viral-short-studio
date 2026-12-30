"""Scene-by-scene cached FFmpeg 2D animation compositor, episode renderer, QC & approval gate."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import Image, ImageDraw, ImageFont

from nexora.config import DEFAULT_FFMPEG_THREADS, DEFAULT_SAMPLE_RATE, TEMP_ROOT, find_default_font
from nexora.db import db_session, get_setting, log_history, utc_now
from nexora.services.animation.audio import list_anim_audio_tracks
from nexora.services.animation.series import get_episode, update_episode
from nexora.services.animation.storyboard import get_anim_scene, list_anim_scenes, update_anim_scene
from nexora.services.animation.studio import list_sequence_frames
from nexora.storage import slugify, unique_destination


def _compute_scene_cache_hash(sc: dict[str, Any], frames: list[Path], width: int, height: int, export_fps: int) -> str:
    h = hashlib.sha256()
    payload = {
        "scene_id": sc["id"],
        "duration_frames": sc["duration_frames"],
        "fps": sc["fps"],
        "export_fps": export_fps,
        "width": width,
        "height": height,
        "bg": sc.get("bg_layer_path") or "",
        "mg": sc.get("mg_layer_path") or "",
        "fg": sc.get("fg_layer_path") or "",
        "fx": sc.get("fx_layer_path") or "",
        "storyboard": sc.get("storyboard_image_path") or "",
        "frames_meta": [(p.name, p.stat().st_size, int(p.stat().st_mtime)) for p in frames],
    }
    h.update(json.dumps(payload, sort_keys=True).encode("utf-8"))
    return h.hexdigest()[:20]


def _make_scene_slate(path: Path, sc: dict[str, Any], width: int, height: int) -> Path:
    img = Image.new("RGB", (width, height), "#131C31")
    draw = ImageDraw.Draw(img)
    fp = find_default_font()
    f1 = ImageFont.truetype(fp, max(28, height // 24)) if fp else ImageFont.load_default()
    f2 = ImageFont.truetype(fp, max(20, height // 38)) if fp else ImageFont.load_default()
    draw.rectangle([28, 28, width - 28, height - 28], outline="#6366F1", width=5)
    draw.text((64, int(height * 0.35)), f"SC {sc['scene_number']:02d} • SHOT {sc['shot_number']}", fill="#F8FAFC", font=f1)
    draw.text((64, int(height * 0.45)), sc["title"][:48], fill="#22D3EE", font=f2)
    draw.text((64, int(height * 0.54)), (sc.get("action_description") or "")[:72], fill="#CBD5E1", font=f2)
    img.save(path, format="PNG")
    return path


def render_animation_scene(
    scene_id: int,
    width: Optional[int] = None,
    height: Optional[int] = None,
    export_fps: Optional[int] = None,
    force_rerender: bool = False,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Composite and cache a single scene (BG -> MG -> Char Sequence -> FG -> FX) to MP4."""
    t0 = time.monotonic()
    sc = get_anim_scene(scene_id, db_path=db_path)
    if not sc:
        raise ValueError("Animation scene not found.")

    w = int(width or sc["ep_width"])
    h = int(height or sc["ep_height"])
    w -= w % 2
    h -= h % 2
    anim_fps = max(1, int(sc["fps"]))
    out_fps = int(export_fps or sc["ep_export_fps"] or anim_fps)
    dur_sec = max(0.25, int(sc["duration_frames"]) / anim_fps)
    threads = max(1, min(4, int(get_setting("ffmpeg_threads", str(DEFAULT_FFMPEG_THREADS), db_path=db_path))))

    frames = list_sequence_frames(scene_id, db_path=db_path)
    cache_hash = _compute_scene_cache_hash(sc, frames, w, h, out_fps)
    cached_path = Path(sc["render_cache_path"]) if sc.get("render_cache_path") else None

    # Skip re-rendering unchanged scenes (16 GB RAM CPU-only efficiency!)
    if not force_rerender and cached_path and cached_path.exists() and sc.get("render_cache_hash") == cache_hash:
        return {
            "scene_id": scene_id,
            "output_path": str(cached_path),
            "cache_hash": cache_hash,
            "cached_hit": True,
            "duration_sec": round(dur_sec, 3),
            "elapsed_sec": 0.0,
        }

    out_dir = Path(sc["ep_folder"]) / "scene_renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = out_dir / f"sc{sc['scene_number']:03d}_{slugify(sc['shot_number'])}_{w}x{h}_{out_fps}fps_{cache_hash[:8]}.mp4"

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(TEMP_ROOT), prefix="nx_anim_sc_") as tmp:
        tmp_dir = Path(tmp)
        inputs: list[str] = []
        filter_parts: list[str] = []
        layer_idx = 0

        # Base layer: BG layer -> storyboard image -> slate
        bg_path = Path(sc["bg_layer_path"]) if sc.get("bg_layer_path") and Path(sc["bg_layer_path"]).exists() else None
        sb_path = Path(sc["storyboard_image_path"]) if sc.get("storyboard_image_path") and Path(sc["storyboard_image_path"]).exists() else None
        if bg_path:
            base_src = bg_path
        elif sb_path:
            base_src = sb_path
        else:
            base_src = _make_scene_slate(tmp_dir / "slate.png", sc, w, h)

        inputs += ["-loop", "1", "-framerate", str(anim_fps), "-i", str(base_src)]
        filter_parts.append(f"[{layer_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1[base0]")
        cur = "[base0]"
        layer_idx += 1

        # Optional Midground Layer
        if sc.get("mg_layer_path") and Path(sc["mg_layer_path"]).exists():
            inputs += ["-loop", "1", "-framerate", str(anim_fps), "-i", str(sc["mg_layer_path"])]
            filter_parts.append(f"[{layer_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},format=rgba[mg]")
            filter_parts.append(f"{cur}[mg]overlay=0:0[vmg]")
            cur = "[vmg]"
            layer_idx += 1

        # Animation PNG image sequence layer (supports transparent RGBA frames!)
        if frames:
            seq_concat = tmp_dir / "frames.txt"
            frame_dur = 1.0 / anim_fps
            lines = []
            # Loop or hold sequence to fill scene duration cleanly
            target_n = max(len(frames), int(sc["duration_frames"]))
            for i in range(target_n):
                fp_i = frames[i % len(frames)].resolve().as_posix()
                lines.append(f"file '{fp_i}'")
                lines.append(f"duration {frame_dur:.6f}")
            lines.append(f"file '{frames[-1].resolve().as_posix()}'")
            seq_concat.write_text("\n".join(lines) + "\n", encoding="utf-8")

            inputs += ["-f", "concat", "-safe", "0", "-i", str(seq_concat)]
            filter_parts.append(f"[{layer_idx}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x00000000,format=rgba[anim]")
            filter_parts.append(f"{cur}[anim]overlay=0:0:shortest=1[vanim]")
            cur = "[vanim]"
            layer_idx += 1

        # Optional Foreground Layer
        if sc.get("fg_layer_path") and Path(sc["fg_layer_path"]).exists():
            inputs += ["-loop", "1", "-framerate", str(anim_fps), "-i", str(sc["fg_layer_path"])]
            filter_parts.append(f"[{layer_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},format=rgba[fg]")
            filter_parts.append(f"{cur}[fg]overlay=0:0[vfg]")
            cur = "[vfg]"
            layer_idx += 1

        # Optional FX overlay Layer
        if sc.get("fx_layer_path") and Path(sc["fx_layer_path"]).exists():
            inputs += ["-loop", "1", "-framerate", str(anim_fps), "-i", str(sc["fx_layer_path"])]
            filter_parts.append(f"[{layer_idx}:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},format=rgba[fx]")
            filter_parts.append(f"{cur}[fx]overlay=0:0[vfx]")
            cur = "[vfx]"
            layer_idx += 1

        filter_parts.append(f"{cur}fps={out_fps},format=yuv420p[vout]")

        cmd = [
            "ffmpeg", "-y", "-v", "error", "-threads", str(threads),
            *inputs,
            "-filter_complex", ";".join(filter_parts),
            "-map", "[vout]",
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-an",
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"Scene render failed: {(res.stderr or '')[-600:]}")

    elapsed = round(time.monotonic() - t0, 2)
    update_anim_scene(
        scene_id,
        render_cache_path=str(out_mp4),
        render_cache_hash=cache_hash,
        last_rendered_at=utc_now(),
        db_path=db_path,
    )
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO anim_renders (
                episode_id, scene_id, render_scope, width, height, export_fps,
                cache_hash, cached_hit, output_path, duration_sec, file_size_bytes, elapsed_sec, qc_summary, created_at
            ) VALUES (?, ?, 'scene', ?, ?, ?, ?, 0, ?, ?, ?, ?, 'scene_cached', ?)
            """,
            (
                sc["episode_id"],
                int(scene_id),
                w,
                h,
                out_fps,
                cache_hash,
                str(out_mp4),
                round(dur_sec, 3),
                out_mp4.stat().st_size,
                elapsed,
                utc_now(),
            ),
        )
    return {
        "scene_id": scene_id,
        "output_path": str(out_mp4),
        "cache_hash": cache_hash,
        "cached_hit": False,
        "duration_sec": round(dur_sec, 3),
        "elapsed_sec": elapsed,
    }


def render_animation_episode(
    episode_id: int,
    export_fps: Optional[int] = None,
    width_override: Optional[int] = None,
    height_override: Optional[int] = None,
    force_rerender_scenes: bool = False,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Assemble full episode by concatenating cached scene MP4s and mixing frame-accurate audio."""
    t0 = time.monotonic()
    ep = get_episode(episode_id, db_path=db_path)
    if not ep:
        raise ValueError("Episode not found.")
    scenes = list_anim_scenes(episode_id, db_path=db_path)
    if not scenes:
        raise ValueError("Episode has no scenes to render.")

    w = int(width_override or ep["width"])
    h = int(height_override or ep["height"])
    w -= w % 2
    h -= h % 2
    out_fps = int(export_fps or ep["export_fps"] or ep["animation_fps"] or 24)
    anim_fps = max(1, int(ep["animation_fps"] or 24))
    threads = max(1, min(4, int(get_setting("ffmpeg_threads", str(DEFAULT_FFMPEG_THREADS), db_path=db_path))))

    scene_outputs: list[Path] = []
    cache_hits = 0
    total_dur = 0.0
    for idx, sc in enumerate(scenes, start=1):
        res = render_animation_scene(
            sc["id"],
            width=w,
            height=h,
            export_fps=out_fps,
            force_rerender=force_rerender_scenes,
            db_path=db_path,
        )
        scene_outputs.append(Path(res["output_path"]))
        if res["cached_hit"]:
            cache_hits += 1
        total_dur += float(res["duration_sec"])
        if progress_cb:
            progress_cb((idx / len(scenes)) * 65.0, f"Scene {idx}/{len(scenes)} ({'cached' if res['cached_hit'] else 'rendered'})")

    ep_render_dir = Path(ep["folder_path"]) / "episode_renders"
    ep_render_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = unique_destination(ep_render_dir, f"ep{ep['episode_number']:03d}_{slugify(ep['title'])}_{w}x{h}_{out_fps}fps.mp4")
    thumb_jpg = unique_destination(ep_render_dir, f"ep{ep['episode_number']:03d}_{slugify(ep['title'])}_thumb.jpg")

    tracks = [t for t in list_anim_audio_tracks(episode_id, db_path=db_path) if t["exists_on_disk"]]

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(TEMP_ROOT), prefix="nx_anim_ep_") as tmp:
        tmp_dir = Path(tmp)
        concat_txt = tmp_dir / "scenes.txt"
        concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_outputs) + "\n", encoding="utf-8")
        joined_v = tmp_dir / "joined_v.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(joined_v)],
            check=True,
        )

        # Mix frame-synced audio tracks via adelay + amix + loudnorm
        if tracks:
            cmd = ["ffmpeg", "-y", "-v", "error", "-threads", str(threads), "-i", str(joined_v)]
            filter_parts: list[str] = []
            mix_labels = ["[sil]"]
            # Guarantee full episode length silence base
            cmd += ["-f", "lavfi", "-t", f"{max(0.5, total_dur):.3f}", "-i", f"anullsrc=channel_layout=stereo:sample_rate={DEFAULT_SAMPLE_RATE}"]
            filter_parts.append(f"[1:a]aresample={DEFAULT_SAMPLE_RATE}[sil]")

            for idx, tr in enumerate(tracks, start=2):
                cmd += ["-i", tr["file_path"]]
                delay_ms = max(0, int(round((int(tr["start_frame"]) / anim_fps) * 1000.0)))
                vol = float(tr.get("volume", 1.0))
                lbl = f"[a{idx}]"
                filter_parts.append(
                    f"[{idx}:a]aresample={DEFAULT_SAMPLE_RATE},aformat=channel_layouts=stereo,volume={vol:.2f},adelay={delay_ms}|{delay_ms}{lbl}"
                )
                mix_labels.append(lbl)

            filter_parts.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]"
            )
            cmd += [
                "-filter_complex", ";".join(filter_parts),
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-ar", str(DEFAULT_SAMPLE_RATE), "-ac", "2",
                "-movflags", "+faststart",
                "-shortest",
                str(out_mp4),
            ]
        else:
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(joined_v),
                "-f", "lavfi", "-t", f"{max(0.5, total_dur):.3f}", "-i", f"anullsrc=channel_layout=stereo:sample_rate={DEFAULT_SAMPLE_RATE}",
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(DEFAULT_SAMPLE_RATE), "-ac", "2",
                "-movflags", "+faststart", "-shortest",
                str(out_mp4),
            ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"Episode mux failed: {(res.stderr or '')[-600:]}")

    # Thumbnail extraction
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{min(0.4, total_dur * 0.2):.2f}", "-i", str(out_mp4), "-frames:v", "1", "-q:v", "3", str(thumb_jpg)],
        check=False,
    )

    # Probe exact output metadata for QC summary
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(out_mp4)],
        capture_output=True, text=True, check=False,
    )
    qc_summary = "QC pending"
    exact_dur = total_dur
    if probe.returncode == 0 and probe.stdout.strip():
        meta = json.loads(probe.stdout)
        vs = next((s for s in meta.get("streams", []) if s.get("codec_type") == "video"), {})
        aus = next((s for s in meta.get("streams", []) if s.get("codec_type") == "audio"), {})
        exact_dur = round(float(meta.get("format", {}).get("duration") or total_dur), 3)
        qc_summary = (
            f"{vs.get('width')}x{vs.get('height')} {vs.get('codec_name')}/{aus.get('codec_name')} "
            f"@ {vs.get('avg_frame_rate')} ({exact_dur:.2f}s) • {cache_hits}/{len(scenes)} scenes cached"
        )

    elapsed = round(time.monotonic() - t0, 2)
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_renders (
                episode_id, render_scope, width, height, export_fps, cached_hit,
                output_path, thumbnail_path, duration_sec, file_size_bytes, elapsed_sec, qc_summary, approval_status, created_at
            ) VALUES (?, 'episode', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                int(episode_id),
                w,
                h,
                out_fps,
                cache_hits,
                str(out_mp4),
                str(thumb_jpg) if thumb_jpg.exists() else "",
                exact_dur,
                out_mp4.stat().st_size,
                elapsed,
                qc_summary,
                utc_now(),
            ),
        )
        rid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM anim_renders WHERE id = ?", (rid,)).fetchone()

    update_episode(episode_id, status="awaiting_approval", latest_render_path=str(out_mp4), db_path=db_path)
    log_history("animation_render", "episode_rendered", f"Rendered EP{ep['episode_number']:03d}: {qc_summary}", channel_id=ep.get("channel_id"), db_path=db_path)
    if progress_cb:
        progress_cb(100.0, "Episode render complete")
    return dict(row)


def list_anim_renders(episode_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "WHERE r.episode_id = ?" if episode_id is not None else ""
    params = (int(episode_id),) if episode_id is not None else ()
    sql = f"""
        SELECT r.*, e.episode_number, e.title AS episode_title, sc.shot_number
        FROM anim_renders r
        JOIN anim_episodes e ON e.id = r.episode_id
        LEFT JOIN anim_scenes sc ON sc.id = r.scene_id
        {where}
        ORDER BY r.id DESC
    """
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def review_anim_render(render_id: int, decision: str, reviewer: str = "local_user", notes: str = "", db_path: Optional[Path] = None) -> None:
    if decision not in ("approved", "changes_requested", "rejected"):
        raise ValueError("Invalid approval decision.")
    with db_session(db_path) as conn:
        row = conn.execute("SELECT episode_id, render_scope FROM anim_renders WHERE id = ?", (int(render_id),)).fetchone()
        if not row:
            raise ValueError("Animation render not found.")
        conn.execute(
            "UPDATE anim_renders SET approval_status = ?, reviewer = ?, review_notes = ? WHERE id = ?",
            (decision, reviewer.strip(), notes.strip(), int(render_id)),
        )
    if row["render_scope"] == "episode":
        update_episode(
            row["episode_id"],
            status="approved" if decision == "approved" else "changes_requested",
            approved_render_id=int(render_id) if decision == "approved" else None,
            db_path=db_path,
        )
    log_history("animation_render", f"render_{decision}", f"Animation render #{render_id} marked {decision} by {reviewer}", db_path=db_path)
