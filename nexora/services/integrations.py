"""Optional local integrations: Ollama (Qwen2.5 1.5B), Blender 5.3.1, Kdenlive MLT XML, Audacity."""

from __future__ import annotations

import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional

from nexora.config import DEFAULT_BLENDER_BIN, DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_URL
from nexora.db import get_setting, log_history
from nexora.services.channels import get_channel
from nexora.services.projects import get_project, update_project
from nexora.services.scripts import list_scenes
from nexora.storage import get_channel_subdir, slugify, write_text_versioned


# ---------------------------------------------------------------------------
# Ollama (Qwen2.5 1.5B) local AI — strictly optional with offline fallback
# ---------------------------------------------------------------------------

def ollama_health(ollama_url: Optional[str] = None, db_path: Optional[Path] = None) -> dict[str, Any]:
    url = (ollama_url or get_setting("ollama_url", DEFAULT_OLLAMA_URL, db_path=db_path)).rstrip("/")
    try:
        import requests

        resp = requests.get(f"{url}/api/tags", timeout=1.5)
        if resp.status_code == 200:
            models = [m.get("name", "") for m in resp.json().get("models", [])]
            return {"online": True, "url": url, "models": models, "error": ""}
        return {"online": False, "url": url, "models": [], "error": f"HTTP {resp.status_code}"}
    except Exception as exc:
        return {"online": False, "url": url, "models": [], "error": str(exc)}


def generate_script_with_ollama(
    topic: str,
    format_type: str = "shorts",
    language: str = "English",
    niche: str = "",
    tone: str = "engaging",
    model: Optional[str] = None,
    ollama_url: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> dict[str, str]:
    """Generate a YouTube script via local Ollama if online, or return a clean local template."""
    url = (ollama_url or get_setting("ollama_url", DEFAULT_OLLAMA_URL, db_path=db_path)).rstrip("/")
    chosen_model = model or get_setting("ollama_model", DEFAULT_OLLAMA_MODEL, db_path=db_path)
    target_desc = "30-45 second vertical YouTube Short (90-120 words)" if format_type == "shorts" else "4-6 minute YouTube video (450-650 words)"

    prompt = (
        f"Write a {target_desc} script in {language} about: {topic}.\n"
        f"Niche: {niche or 'general education/storytelling'}. Tone: {tone}.\n"
        "Structure clearly with short spoken sentences suitable for narration and captions.\n"
        "Return plain text with a strong hook on the first line and a concise CTA at the end."
    )

    try:
        import requests

        resp = requests.post(
            f"{url}/api/generate",
            json={
                "model": chosen_model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.7, "num_predict": 450 if format_type == "shorts" else 900},
            },
            timeout=45,
        )
        if resp.status_code == 200:
            text = (resp.json().get("response") or "").strip()
            if text:
                lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                hook = lines[0] if lines else ""
                cta = lines[-1] if len(lines) > 2 else ""
                body = "\n\n".join(lines[1:-1]) if len(lines) > 2 else text
                return {"source": f"ollama:{chosen_model}", "hook": hook, "body": body, "cta": cta, "note": "Generated locally via Ollama."}
    except Exception as exc:
        offline_err = str(exc)
    else:
        offline_err = "Ollama returned empty response."

    # Graceful offline template (never blocks workflow)
    if format_type == "shorts":
        hook = f"Most people miss this about {topic} — watch closely."
        body = (
            f"First, let's look at why {topic} matters in {niche or 'this space'}.\n\n"
            f"The key pattern is simpler than it looks, once you break it into clear steps.\n\n"
            f"Apply this one insight today and you will immediately notice the difference."
        )
        cta = f"Save this for later and comment what topic you want next!"
    else:
        hook = f"In the next few minutes, we are breaking down {topic} from first principles."
        body = (
            f"Section 1 — Context:\nWhy does {topic} matter right now in {niche or 'your workflow'}?\n\n"
            f"Section 2 — Core Breakdown:\nWalk through three practical points with visual examples on screen.\n\n"
            f"Section 3 — Real-World Example:\nShow a before-and-after comparison so viewers retain the lesson.\n\n"
            f"Section 4 — Action Plan:\nSummarize the top takeaway into one repeatable checklist."
        )
        cta = "If this helped, leave your question in the comments and check the next episode."
    return {
        "source": "offline_template",
        "hook": hook,
        "body": body,
        "cta": cta,
        "note": f"Ollama offline/unavailable ({offline_err[:120]}). Provided editable local draft template.",
    }


# ---------------------------------------------------------------------------
# Kdenlive (.kdenlive MLT XML) Timeline Export
# ---------------------------------------------------------------------------

def export_kdenlive_project(project_id: int, db_path: Optional[Path] = None) -> Path:
    """Export an editable Kdenlive MLT XML timeline linking the project's scenes and audio."""
    proj = get_project(project_id, db_path=db_path)
    if not proj:
        raise ValueError("Project not found.")
    ch = get_channel(proj["channel_id"], db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    scenes = list_scenes(project_id=project_id, db_path=db_path)

    fps = int(proj["fps"])
    width = int(proj["width"])
    height = int(proj["height"])
    dar_num, dar_den = (9, 16) if height > width else (16, 9)

    mlt = ET.Element("mlt", attrib={"LC_NUMERIC": "C", "producer": "main_bin", "version": "7.22.0"})
    ET.SubElement(
        mlt,
        "profile",
        attrib={
            "description": f"NEXORA {width}x{height} {fps}fps",
            "width": str(width),
            "height": str(height),
            "progressive": "1",
            "sample_aspect_num": "1",
            "sample_aspect_den": "1",
            "display_aspect_num": str(dar_num),
            "display_aspect_den": str(dar_den),
            "frame_rate_num": str(fps),
            "frame_rate_den": "1",
            "colorspace": "709",
        },
    )

    video_entries: list[tuple[str, int]] = []
    audio_entries: list[tuple[str, int]] = []
    bin_entries: list[str] = []

    for idx, sc in enumerate(scenes, start=1):
        dur = max(0.5, float(sc["duration_sec"])) + max(0.0, float(sc["pause_after_sec"]))
        frames = max(1, int(round(dur * fps)))
        v_id = f"scene_v_{idx:03d}"
        media_path = sc.get("video_path") or sc.get("image_path") or ""

        if media_path and Path(media_path).exists():
            prod = ET.SubElement(mlt, "producer", attrib={"id": v_id, "in": "0", "out": str(frames - 1)})
            ET.SubElement(prod, "property", attrib={"name": "resource"}).text = str(Path(media_path).resolve())
            ET.SubElement(prod, "property", attrib={"name": "mlt_service"}).text = "qimage" if sc.get("image_path") and not sc.get("video_path") else "avformat"
        else:
            prod = ET.SubElement(mlt, "producer", attrib={"id": v_id, "in": "0", "out": str(frames - 1)})
            ET.SubElement(prod, "property", attrib={"name": "resource"}).text = "#0f172a"
            ET.SubElement(prod, "property", attrib={"name": "mlt_service"}).text = "color"
        ET.SubElement(prod, "property", attrib={"name": "kdenlive:clipname"}).text = sc["title"]
        video_entries.append((v_id, frames))
        bin_entries.append(v_id)

        aud_path = sc.get("audio_path") or ""
        if aud_path and Path(aud_path).exists():
            a_id = f"scene_a_{idx:03d}"
            aprod = ET.SubElement(mlt, "producer", attrib={"id": a_id, "in": "0", "out": str(frames - 1)})
            ET.SubElement(aprod, "property", attrib={"name": "resource"}).text = str(Path(aud_path).resolve())
            ET.SubElement(aprod, "property", attrib={"name": "mlt_service"}).text = "avformat"
            ET.SubElement(aprod, "property", attrib={"name": "kdenlive:clipname"}).text = f"{sc['title']} VO"
            audio_entries.append((a_id, frames))
            bin_entries.append(a_id)
        else:
            audio_entries.append(("blank", frames))

    pl_video = ET.SubElement(mlt, "playlist", attrib={"id": "playlist_v1"})
    for v_id, frames in video_entries:
        ET.SubElement(pl_video, "entry", attrib={"producer": v_id, "in": "0", "out": str(frames - 1)})

    pl_audio = ET.SubElement(mlt, "playlist", attrib={"id": "playlist_a1"})
    for a_id, frames in audio_entries:
        if a_id == "blank":
            ET.SubElement(pl_audio, "blank", attrib={"length": str(frames)})
        else:
            ET.SubElement(pl_audio, "entry", attrib={"producer": a_id, "in": "0", "out": str(frames - 1)})

    tractor = ET.SubElement(mlt, "tractor", attrib={"id": "main_tractor", "in": "0"})
    ET.SubElement(tractor, "track", attrib={"producer": "playlist_v1"})
    ET.SubElement(tractor, "track", attrib={"producer": "playlist_a1", "hide": "video"})

    main_bin = ET.SubElement(mlt, "playlist", attrib={"id": "main_bin"})
    for bid in bin_entries:
        ET.SubElement(main_bin, "entry", attrib={"producer": bid})

    ET.indent(mlt, space="  ")
    xml_text = '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(mlt, encoding="unicode") + "\n"

    kden_dir = get_channel_subdir(ch["channel_uid"], "kdenlive")
    saved = write_text_versioned(kden_dir, f"{slugify(proj['title'], 'project')}.kdenlive", xml_text)
    update_project(project_id, db_path=db_path, kdenlive_project_path=str(saved))
    log_history(
        module="kdenlive",
        action="kdenlive_exported",
        details=f"Generated Kdenlive timeline XML: {saved.name}",
        channel_id=proj["channel_id"],
        project_id=project_id,
        db_path=db_path,
    )
    return saved


# ---------------------------------------------------------------------------
# Audacity (.lof track list & label cue markers)
# ---------------------------------------------------------------------------

def export_audacity_bundle(project_id: int, db_path: Optional[Path] = None) -> dict[str, str]:
    """Export Audacity-compatible .lof file and scene timing labels .txt."""
    proj = get_project(project_id, db_path=db_path)
    if not proj:
        raise ValueError("Project not found.")
    ch = get_channel(proj["channel_id"], db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    scenes = list_scenes(project_id=project_id, db_path=db_path)

    aud_dir = get_channel_subdir(ch["channel_uid"], "audacity")
    base = slugify(proj["title"], "project")

    lof_lines = [f"# Audacity List of Files generated by NEXORA for '{proj['title']}'"]
    label_lines: list[str] = []
    cursor = 0.0
    for sc in scenes:
        dur = max(0.5, float(sc["duration_sec"])) + max(0.0, float(sc["pause_after_sec"]))
        label_lines.append(f"{cursor:.3f}\t{cursor + dur:.3f}\t{sc['title']}: {(sc.get('narration') or '')[:60]}")
        aud_path = sc.get("audio_path") or ""
        if aud_path and Path(aud_path).exists():
            lof_lines.append(f'file "{Path(aud_path).resolve()}" offset {cursor:.3f}')
        cursor += dur

    lof_path = write_text_versioned(aud_dir, f"{base}.lof", "\n".join(lof_lines) + "\n")
    lbl_path = write_text_versioned(aud_dir, f"{base}_labels.txt", "\n".join(label_lines) + "\n")
    update_project(project_id, db_path=db_path, audacity_export_path=str(lof_path))
    log_history(
        module="audacity",
        action="audacity_exported",
        details=f"Exported Audacity LOF & label cues: {lof_path.name}",
        channel_id=proj["channel_id"],
        project_id=project_id,
        db_path=db_path,
    )
    return {"lof_path": str(lof_path), "labels_path": str(lbl_path)}


# ---------------------------------------------------------------------------
# Blender 5.3.1 Headless Title / Scene Script Builder
# ---------------------------------------------------------------------------

def generate_blender_script(
    channel_id: int,
    title_text: str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    duration_sec: float = 3.0,
    accent_hex: str = "#6366F1",
    db_path: Optional[Path] = None,
) -> Path:
    """Create a Blender 5.3.1-compatible Python script to render a clean CPU-friendly 3D title card."""
    ch = get_channel(channel_id, db_path=db_path)
    if not ch:
        raise ValueError("Channel not found.")
    bl_dir = get_channel_subdir(ch["channel_uid"], "blender")
    base = slugify(title_text, "title_card")
    out_mp4 = bl_dir / f"{base}_{width}x{height}.mp4"
    frames = max(12, int(round(duration_sec * fps)))
    hex_clean = accent_hex.lstrip("#") if accent_hex.startswith("#") and len(accent_hex) == 7 else "6366F1"
    r = round(int(hex_clean[0:2], 16) / 255.0, 3)
    g = round(int(hex_clean[2:4], 16) / 255.0, 3)
    b = round(int(hex_clean[4:6], 16) / 255.0, 3)
    safe_text = title_text.replace('"', '\\"').replace("\n", " ")

    script = f'''"""Headless Blender 5.3.1 title card script generated by NEXORA.
Run with:
    blender --background --python "{base}.py"
"""
import bpy

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [i.identifier for i in scene.render.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE"
scene.render.resolution_x = {int(width)}
scene.render.resolution_y = {int(height)}
scene.render.resolution_percentage = 100
scene.render.fps = {int(fps)}
scene.frame_start = 1
scene.frame_end = {frames}

# World dark background
world = bpy.data.worlds.new("NEXORA_World")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.04, 0.05, 0.09, 1.0)
    bg.inputs[1].default_value = 1.0

# Camera
cam_data = bpy.data.cameras.new("Camera")
cam = bpy.data.objects.new("Camera", cam_data)
scene.collection.objects.link(cam)
cam.location = (0.0, -7.5, 0.0)
cam.rotation_euler = (1.5708, 0.0, 0.0)
scene.camera = cam

# 3D Text
bpy.ops.object.text_add(location=(0.0, 0.0, 0.0), rotation=(1.5708, 0.0, 0.0))
txt = bpy.context.active_object
txt.data.body = "{safe_text}"
txt.data.align_x = "CENTER"
txt.data.align_y = "CENTER"
txt.data.extrude = 0.06
txt.data.bevel_depth = 0.015
mat = bpy.data.materials.new("TitleAccent")
mat.use_nodes = True
bsdf = mat.node_tree.nodes.get("Principled BSDF")
if bsdf:
    bsdf.inputs["Base Color"].default_value = ({r}, {g}, {b}, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.35
txt.data.materials.append(mat)

# Subtle scale animation
txt.scale = (0.82, 0.82, 0.82)
txt.keyframe_insert(data_path="scale", frame=1)
txt.scale = (1.0, 1.0, 1.0)
txt.keyframe_insert(data_path="scale", frame=int({frames} * 0.6))

# Key light
light_data = bpy.data.lights.new(name="Key", type="AREA")
light_data.energy = 240.0
light = bpy.data.objects.new(name="Key", object_data=light_data)
scene.collection.objects.link(light)
light.location = (2.8, -5.2, 3.0)

# H.264 MP4 output
scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
scene.render.filepath = r"{out_mp4}"

bpy.ops.render.render(animation=True)
'''
    saved = write_text_versioned(bl_dir, f"{base}.py", script)
    log_history(
        module="blender",
        action="script_generated",
        details=f"Generated Blender 5.3.1 title card script: {saved.name}",
        channel_id=channel_id,
        db_path=db_path,
    )
    return saved


def run_blender_script(script_path: Path, db_path: Optional[Path] = None) -> dict[str, Any]:
    blender_bin = get_setting("blender_bin", DEFAULT_BLENDER_BIN, db_path=db_path)
    exe = shutil.which(blender_bin) or (blender_bin if Path(blender_bin).exists() else None)
    if not exe:
        return {"ok": False, "error": f"Blender binary '{blender_bin}' is not installed in this environment. Script is ready to run on your local machine."}
    res = subprocess.run([exe, "--background", "--python", str(script_path)], capture_output=True, text=True, timeout=180, check=False)
    return {"ok": res.returncode == 0, "stdout": res.stdout[-2000:], "stderr": res.stderr[-2000:], "returncode": res.returncode}
