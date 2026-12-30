"""FFmpeg Input Validation & Local CPU-Safe Video Assembly / Render Engine."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import Image, ImageDraw, ImageFont

from nexora.config import (
    DEFAULT_FFMPEG_THREADS,
    DEFAULT_SAMPLE_RATE,
    TEMP_ROOT,
    find_default_font,
    find_font_for_language,
)
from nexora.db import get_setting
from nexora.services.channels import get_branding, get_channel
from nexora.services.media import get_media
from nexora.services.projects import get_project
from nexora.services.scripts import list_scenes
from nexora.services.subtitles import build_ass, get_latest_subtitle
from nexora.storage import get_channel_subdir, slugify, unique_destination


def _ensure_even(value: int) -> int:
    v = max(2, int(value))
    return v if v % 2 == 0 else v - 1


def _ffmpeg_escape_filter_path(path: Path) -> str:
    """Escape a filesystem path safely for FFmpeg filter arguments (ass=/subtitles=)."""
    text = str(path.resolve()).replace("\\", "/")
    text = text.replace(":", r"\:").replace("'", r"\'").replace(",", r"\,")
    return text


def validate_project_for_render(
    project_id: int,
    allow_missing_media_slate: bool = True,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Validate FFmpeg toolchain, output geometry, and all scene media inputs before rendering."""
    errors: list[str] = []
    warnings: list[str] = []

    if not shutil.which("ffmpeg"):
        errors.append("FFmpeg binary is missing from PATH.")
    if not shutil.which("ffprobe"):
        errors.append("FFprobe binary is missing from PATH.")

    project = get_project(project_id, db_path=db_path)
    if not project:
        return {"valid": False, "errors": ["Project not found."], "warnings": [], "scene_checks": []}

    width = int(project["width"])
    height = int(project["height"])
    fps = int(project["fps"])
    if width < 160 or height < 160:
        errors.append(f"Invalid resolution {width}x{height}. Minimum is 160x160.")
    if width % 2 != 0 or height % 2 != 0:
        warnings.append(f"Resolution {width}x{height} has odd dimensions; will adjust to {_ensure_even(width)}x{_ensure_even(height)} for yuv420p.")
    if fps < 12 or fps > 120:
        errors.append(f"Invalid frame rate: {fps} fps.")

    scenes = list_scenes(project_id=project_id, db_path=db_path)
    if not scenes:
        errors.append("Project has no scenes. Add scenes or generate a breakdown from a script first.")

    scene_checks: list[dict[str, Any]] = []
    total_dur = 0.0
    for sc in scenes:
        dur = max(0.5, float(sc["duration_sec"])) + max(0.0, float(sc["pause_after_sec"]))
        total_dur += dur
        img_path = sc.get("image_path") or ""
        vid_path = sc.get("video_path") or ""
        aud_path = sc.get("audio_path") or ""

        has_visual = (bool(vid_path) and Path(vid_path).exists()) or (bool(img_path) and Path(img_path).exists())
        has_audio = bool(aud_path) and Path(aud_path).exists()

        if not has_visual:
            msg = f"Scene {sc['scene_order']} ('{sc['title']}'): missing image/video asset."
            if allow_missing_media_slate:
                warnings.append(msg + " Will generate a clean storyboard slate automatically.")
            else:
                errors.append(msg)
        if aud_path and not has_audio:
            warnings.append(f"Scene {sc['scene_order']} ('{sc['title']}'): linked audio file missing on disk; using silence.")
        elif not aud_path:
            warnings.append(f"Scene {sc['scene_order']} ('{sc['title']}'): no voiceover audio attached; using silence track.")

        scene_checks.append(
            {
                "scene_order": sc["scene_order"],
                "title": sc["title"],
                "duration_sec": round(dur, 2),
                "has_visual": has_visual,
                "has_audio": has_audio,
            }
        )

    if project.get("music_media_id"):
        mus = get_media(int(project["music_media_id"]), db_path=db_path)
        if not mus or not mus["exists_on_disk"]:
            warnings.append("Selected background music file is missing on disk; music track will be skipped.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "scene_checks": scene_checks,
        "estimated_duration_sec": round(total_dur, 2),
        "scene_count": len(scenes),
    }


def _make_slate_image(out_path: Path, title: str, narration: str, width: int, height: int, bg_hex: str, accent_hex: str, lang: str = "en") -> Path:
    bg = bg_hex if isinstance(bg_hex, str) and bg_hex.startswith("#") and len(bg_hex) == 7 else "#0F172A"
    acc = accent_hex if isinstance(accent_hex, str) and accent_hex.startswith("#") and len(accent_hex) == 7 else "#6366F1"
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    margin = max(20, width // 36)
    draw.rectangle([margin, margin, width - margin, height - margin], outline=acc, width=4)

    font_path = find_font_for_language(lang) or find_default_font()
    f_title = ImageFont.truetype(font_path, max(28, width // 18)) if font_path else ImageFont.load_default()
    f_body = ImageFont.truetype(font_path, max(20, width // 28)) if font_path else ImageFont.load_default()

    # Title near top third
    tb = draw.textbbox((0, 0), title[:36], font=f_title)
    draw.text(((width - (tb[2] - tb[0])) // 2, int(height * 0.24)), title[:36], fill="#F8FAFC", font=f_title)

    # Wrapped narration text
    words = (narration or "").split()
    lines, cur = [], ""
    limit = 24 if height > width else 42
    for w in words[:48]:
        cand = f"{cur} {w}".strip()
        if len(cand) > limit and cur:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)

    y = int(height * 0.42)
    for ln in lines[:8]:
        bb = draw.textbbox((0, 0), ln, font=f_body)
        draw.text(((width - (bb[2] - bb[0])) // 2, y), ln, fill="#CBD5E1", font=f_body)
        y += int(max(28, width // 22))

    img.save(out_path, format="PNG")
    return out_path


def _motion_vf(camera_motion: str, width: int, height: int, fps: int, duration_sec: float, transition: str) -> str:
    """Build CPU-efficient FFmpeg filtergraph for scaling, optional motion, and transitions."""
    frames = max(2, int(round(duration_sec * fps)))
    if camera_motion == "static" or duration_sec < 0.8:
        base = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps={fps}"
    else:
        # Scale slightly larger before smooth pan/zoom to keep RAM low and avoid upscaling blur
        up_w = _ensure_even(int(width * 1.16))
        up_h = _ensure_even(int(height * 1.16))
        if camera_motion == "zoom_in":
            zp = f"zoompan=z='min(zoom+0.0012,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        elif camera_motion == "zoom_out":
            zp = f"zoompan=z='if(eq(on,1),1.14,max(1.0,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        elif camera_motion == "dread_zoom":
            zp = f"zoompan=z='min(zoom+0.0020,1.22)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        elif camera_motion == "pan_right":
            zp = f"zoompan=z='1.10':x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        elif camera_motion == "pan_left":
            zp = f"zoompan=z='1.10':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        elif camera_motion == "pan_up":
            zp = f"zoompan=z='1.10':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{frames})':d={frames}:s={width}x{height}:fps={fps}"
        elif camera_motion == "pan_down":
            zp = f"zoompan=z='1.10':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*on/{frames}':d={frames}:s={width}x{height}:fps={fps}"
        else:
            zp = f"zoompan=z='min(zoom+0.0010,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        base = f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase,crop={up_w}:{up_h},{zp},setsar=1"

    fades = []
    if transition in ("fade", "fadeblack") and duration_sec >= 1.2:
        fd = min(0.35, duration_sec * 0.2)
        fades.append(f"fade=t=in:st=0:d={fd:.2f}")
        fades.append(f"fade=t=out:st={max(0.1, duration_sec - fd):.2f}:d={fd:.2f}")

    return ",".join([base, *fades, "format=yuv420p"])


def _run_ffmpeg(cmd: list[str], logs: list[str]) -> str:
    logs.append("$ " + " ".join(shlex.quote(c) for c in cmd))
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.stderr:
        logs.append(res.stderr[-2500:])
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed (exit {res.returncode}): {(res.stderr or '')[-600:]}")
    return res.stderr or ""


def render_project(
    project_id: int,
    job_type: str = "full_render",
    width_override: Optional[int] = None,
    height_override: Optional[int] = None,
    fps_override: Optional[int] = None,
    preset_override: Optional[str] = None,
    crf_override: Optional[int] = None,
    threads_override: Optional[int] = None,
    allow_missing_media_slate: bool = True,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Assemble and render a project into H.264 MP4 + AAC audio + thumbnail locally."""
    start_time = time.monotonic()
    logs: list[str] = []

    validation = validate_project_for_render(
        project_id=project_id,
        allow_missing_media_slate=allow_missing_media_slate,
        db_path=db_path,
    )
    if not validation["valid"]:
        raise ValueError("; ".join(validation["errors"]))

    project = get_project(project_id, db_path=db_path)
    assert project is not None
    channel = get_channel(project["channel_id"], db_path=db_path)
    assert channel is not None
    branding = get_branding(project["channel_id"], db_path=db_path)
    scenes = list_scenes(project_id=project_id, db_path=db_path)

    # Preview renders use fast half-resolution scaling to stay snappy on CPU-only i5
    if job_type == "preview":
        width = _ensure_even(width_override or max(360, int(project["width"]) // 2))
        height = _ensure_even(height_override or max(360, int(project["height"]) // 2))
        preset = preset_override or "ultrafast"
        crf = int(crf_override if crf_override is not None else 28)
    else:
        width = _ensure_even(width_override or int(project["width"]))
        height = _ensure_even(height_override or int(project["height"]))
        preset = preset_override or project["x264_preset"] or get_setting("default_x264_preset", "veryfast", db_path=db_path)
        crf = int(crf_override if crf_override is not None else project["crf"])

    fps = int(fps_override or project["fps"])
    threads = max(1, min(4, int(threads_override or get_setting("ffmpeg_threads", str(DEFAULT_FFMPEG_THREADS), db_path=db_path))))
    target_lufs = float(project.get("target_lufs", -14.0))

    target_dir = get_channel_subdir(channel["channel_uid"], "previews" if job_type == "preview" else "renders")
    base_name = slugify(f"{project['title']}_{project['format_type']}_{job_type}", "render")
    output_path = unique_destination(target_dir, f"{base_name}.mp4")
    thumb_path = unique_destination(target_dir, f"{base_name}_thumb.jpg")

    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    command_summary = ""

    with tempfile.TemporaryDirectory(dir=str(TEMP_ROOT), prefix="nexora_render_") as tmp:
        tmp_dir = Path(tmp)
        segment_paths: list[Path] = []
        total_scenes = len(scenes)

        if progress_cb:
            progress_cb(5.0, f"Preparing {total_scenes} scene segment(s)...")

        for idx, sc in enumerate(scenes, start=1):
            dur = max(0.5, float(sc["duration_sec"])) + max(0.0, float(sc["pause_after_sec"]))
            seg_out = tmp_dir / f"seg_{idx:03d}.mp4"
            img_path = Path(sc["image_path"]) if sc.get("image_path") else None
            vid_path = Path(sc["video_path"]) if sc.get("video_path") else None
            aud_path = Path(sc["audio_path"]) if sc.get("audio_path") else None
            has_aud = aud_path is not None and aud_path.exists()
            vol = float(sc.get("audio_volume", 1.0))

            if vid_path and vid_path.exists():
                vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,fps={fps},format=yuv420p"
                cmd = [
                    "ffmpeg", "-y", "-v", "error", "-threads", str(threads),
                    "-stream_loop", "-1", "-i", str(vid_path),
                ]
            else:
                if img_path and img_path.exists():
                    visual_src = img_path
                else:
                    slate = tmp_dir / f"slate_{idx:03d}.png"
                    visual_src = _make_slate_image(
                        slate,
                        title=sc["title"],
                        narration=sc.get("narration") or sc.get("on_screen_text") or "",
                        width=width,
                        height=height,
                        bg_hex=branding.get("background_color", "#0F172A"),
                        accent_hex=branding.get("primary_color", "#6366F1"),
                        lang=channel.get("language", "en"),
                    )
                vf = _motion_vf(
                    camera_motion=sc.get("camera_motion", "zoom_in"),
                    width=width,
                    height=height,
                    fps=fps,
                    duration_sec=dur,
                    transition=sc.get("transition", "cut"),
                )
                cmd = [
                    "ffmpeg", "-y", "-v", "error", "-threads", str(threads),
                    "-loop", "1", "-framerate", str(fps), "-i", str(visual_src),
                ]

            if has_aud:
                cmd += ["-i", str(aud_path)]
                af = f"aresample={DEFAULT_SAMPLE_RATE},aformat=channel_layouts=stereo,volume={vol:.2f},apad"
                map_args = ["-map", "0:v:0", "-map", "1:a:0"]
            else:
                cmd += ["-f", "lavfi", "-i", f"anullsrc=channel_layout=stereo:sample_rate={DEFAULT_SAMPLE_RATE}"]
                af = f"aresample={DEFAULT_SAMPLE_RATE}"
                map_args = ["-map", "0:v:0", "-map", "1:a:0"]

            cmd += [
                *map_args,
                "-t", f"{dur:.3f}",
                "-vf", vf,
                "-af", af,
                "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", str(DEFAULT_SAMPLE_RATE), "-ac", "2",
                "-shortest",
                str(seg_out),
            ]
            _run_ffmpeg(cmd, logs)
            segment_paths.append(seg_out)
            if progress_cb:
                pct = 5.0 + (idx / total_scenes) * 60.0
                progress_cb(pct, f"Rendered scene {idx}/{total_scenes}")

        # Concatenate scene segments via stream copy (zero RAM buffering)
        concat_txt = tmp_dir / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in segment_paths) + "\n",
            encoding="utf-8",
        )
        raw_joined = tmp_dir / "joined.mp4"
        _run_ffmpeg(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-c", "copy",
                str(raw_joined),
            ],
            logs,
        )
        if progress_cb:
            progress_cb(72.0, "Applying audio mastering, subtitles & branding...")

        # Optional subtitle ASS file
        ass_to_burn: Optional[Path] = None
        if project.get("burn_subtitles"):
            latest_sub = get_latest_subtitle(project_id, db_path=db_path)
            if latest_sub and latest_sub.get("cues"):
                ass_path = tmp_dir / "burn.ass"
                font_name = "Hind Madurai" if channel.get("language", "en").lower().startswith("ta") else "DejaVu Sans"
                scaled_font = max(18, int(round(int(latest_sub.get("font_size", 52)) * (width / max(1, int(project["width"]))))))
                ass_path.write_text(
                    build_ass(
                        latest_sub["cues"],
                        width=width,
                        height=height,
                        font_name=font_name,
                        font_size=scaled_font,
                    ),
                    encoding="utf-8",
                )
                ass_to_burn = ass_path

        # Optional music track
        music_path: Optional[Path] = None
        if project.get("music_media_id"):
            mus = get_media(int(project["music_media_id"]), db_path=db_path)
            if mus and mus["exists_on_disk"]:
                music_path = Path(mus["file_path"])

        # Optional watermark
        wm_path: Optional[Path] = None
        if project.get("include_watermark"):
            cand = branding.get("watermark_path") or branding.get("logo_path") or ""
            if cand and Path(cand).exists():
                wm_path = Path(cand)

        # Final mastering pass (only re-encodes video if subtitles or watermark need burn-in)
        needs_video_filter = ass_to_burn is not None or wm_path is not None
        final_cmd = ["ffmpeg", "-y", "-v", "error", "-threads", str(threads), "-i", str(raw_joined)]
        next_idx = 1
        music_idx = None
        wm_idx = None
        if music_path:
            final_cmd += ["-stream_loop", "-1", "-i", str(music_path)]
            music_idx = next_idx
            next_idx += 1
        if wm_path:
            final_cmd += ["-i", str(wm_path)]
            wm_idx = next_idx
            next_idx += 1

        filter_parts: list[str] = []
        v_map = "0:v:0"
        if needs_video_filter:
            cur_v = "[0:v]"
            if wm_idx is not None:
                wm_w = max(48, width // 8)
                opacity = max(0.1, min(1.0, float(branding.get("watermark_opacity", 0.75))))
                filter_parts.append(f"[{wm_idx}:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa={opacity:.2f}[wm]")
                filter_parts.append(f"{cur_v}[wm]overlay=W-w-28:28[vwm]")
                cur_v = "[vwm]"
            if ass_to_burn is not None:
                esc_ass = _ffmpeg_escape_filter_path(ass_to_burn)
                filter_parts.append(f"{cur_v}ass='{esc_ass}'[vout]")
                cur_v = "[vout]"
            v_map = cur_v

        a_map = "[aout]"
        if music_idx is not None:
            m_vol = max(0.0, min(1.0, float(project.get("music_volume", 0.16))))
            filter_parts.append(
                f"[{music_idx}:a]aresample={DEFAULT_SAMPLE_RATE},aformat=channel_layouts=stereo,volume={m_vol:.3f}[mus]"
            )
            filter_parts.append(
                f"[0:a][mus]amix=inputs=2:duration=first:dropout_transition=2,loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]"
            )
        else:
            filter_parts.append(f"[0:a]loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]")

        final_cmd += ["-filter_complex", ";".join(filter_parts)]
        final_cmd += ["-map", v_map, "-map", a_map]
        if needs_video_filter:
            final_cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
        else:
            final_cmd += ["-c:v", "copy"]
        final_cmd += [
            "-c:a", "aac", "-b:a", "192k", "-ar", str(DEFAULT_SAMPLE_RATE), "-ac", "2",
            "-movflags", "+faststart",
            str(output_path),
        ]
        command_summary = " ".join(shlex.quote(x) for x in final_cmd)
        _run_ffmpeg(final_cmd, logs)

        if progress_cb:
            progress_cb(90.0, "Extracting preview thumbnail...")

        # Probe output duration
        dur_out = 0.0
        try:
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1", str(output_path),
                ],
                capture_output=True, text=True, check=False,
            )
            dur_out = round(float(probe.stdout.strip() or 0.0), 3)
        except Exception:
            pass

        # Extract thumbnail near 20% mark
        thumb_sec = min(max(0.1, dur_out * 0.2), max(0.1, dur_out - 0.1))
        _run_ffmpeg(
            [
                "ffmpeg", "-y", "-v", "error", "-ss", f"{thumb_sec:.2f}",
                "-i", str(output_path), "-frames:v", "1", "-q:v", "3",
                str(thumb_path),
            ],
            logs,
        )

    elapsed = round(time.monotonic() - start_time, 2)
    size_bytes = output_path.stat().st_size if output_path.exists() else 0
    if progress_cb:
        progress_cb(100.0, "Render complete")

    return {
        "output_path": str(output_path),
        "thumbnail_path": str(thumb_path) if thumb_path.exists() else "",
        "duration_sec": dur_out,
        "file_size_bytes": size_bytes,
        "elapsed_sec": elapsed,
        "width": width,
        "height": height,
        "fps": fps,
        "preset": preset,
        "crf": crf,
        "threads": threads,
        "ffmpeg_command": command_summary,
        "log_text": "\n".join(logs),
        "warnings": validation["warnings"],
    }
