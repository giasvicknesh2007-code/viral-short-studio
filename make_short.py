#!/usr/bin/env python3
"""Local one-command 2D animated viral Short generator.

Usage:
    python make_short.py story.json
"""

import asyncio
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import wave
import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

SR = 48000


def find_font(base_dir):
    candidates = [
        os.path.join(base_dir, "fonts", "Poppins-ExtraBold.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/impact.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Impact.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    raise FileNotFoundError("No bold font found. Place Poppins-ExtraBold.ttf inside fonts/.")


def check_ffmpeg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("Error: ffmpeg and ffprobe must be installed and on PATH.")


def get_duration(path):
    res = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


async def synthesize_beat(beat, default_voice, work_dir, idx):
    raw_mp3 = os.path.join(work_dir, f"beat_{idx:02d}_raw.mp3")
    wav_out = os.path.join(work_dir, f"beat_{idx:02d}.wav")
    voice = beat.get("voice", default_voice)
    rate = beat.get("rate", "+5%")
    pitch = beat.get("pitch", "+0Hz")
    style = beat.get("style", "normal")

    last_err = None
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(beat["text"], voice, rate=rate, pitch=pitch)
            with open(raw_mp3, "wb") as f:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
            if os.path.getsize(raw_mp3) > 800:
                last_err = None
                break
        except Exception as exc:
            last_err = exc
            await asyncio.sleep(0.8 * (attempt + 1))
    if last_err is not None:
        raise last_err

    if style == "ghost":
        af = (
            "silenceremove=start_periods=1:start_threshold=-45dB:"
            "stop_periods=-1:stop_duration=0.35:stop_threshold=-45dB,"
            "highpass=f=90,lowpass=f=4800,"
            "acompressor=threshold=-20dB:ratio=3:attack=5:release=60,"
            "aecho=0.8:0.75:60|145|275:0.42|0.28|0.18,volume=1.35"
        )
    elif style == "whisper_cold":
        af = (
            "silenceremove=start_periods=1:start_threshold=-45dB:"
            "stop_periods=-1:stop_duration=0.25:stop_threshold=-45dB,"
            "highpass=f=120,aecho=0.6:0.5:45:0.20,volume=1.20"
        )
    else:
        af = (
            "silenceremove=start_periods=1:start_threshold=-45dB:"
            "stop_periods=-1:stop_duration=0.22:stop_threshold=-45dB,"
            "highpass=f=75,acompressor=threshold=-18dB:ratio=2.5:attack=5:release=80,"
            "volume=1.18"
        )

    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", raw_mp3, "-ar", str(SR), "-ac", "1", "-af", af, wav_out],
        check=True,
    )
    dur = get_duration(wav_out)
    speech_dur = max(0.35, dur - (0.75 if style == "ghost" else 0.06))

    # Weighted word timings for snappy caption pops
    raw_words = beat["text"].split()
    weights = []
    for rw in raw_words:
        base = max(1.8, len(rw.strip(".,!?:;\"'—")))
        if rw.endswith((".", "!", "?", "...")):
            base += 2.8
        elif rw.endswith((",", ":")):
            base += 1.6
        weights.append(base)
    total_w = sum(weights) or 1.0
    t = 0.0
    words = []
    for rw, wt in zip(raw_words, weights):
        wd = speech_dur * (wt / total_w)
        words.append({"word": rw, "start": t, "end": t + wd})
        t += wd
    return wav_out, dur, words


# ---------- Sound Design Helpers ----------

def write_wav_stereo(path, left, right):
    data = np.clip(np.stack([left, right], axis=1), -0.98, 0.98)
    pcm = (data * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def add_mono(buf_l, buf_r, clip, start_s, gain=1.0, pan=0.0):
    idx = int(round(start_s * SR))
    if idx >= len(buf_l) or idx + len(clip) <= 0:
        return
    c0 = max(0, -idx)
    b0 = max(0, idx)
    length = min(len(clip) - c0, len(buf_l) - b0)
    if length <= 0:
        return
    lg = gain * math.cos((pan + 1.0) * math.pi / 4.0)
    rg = gain * math.sin((pan + 1.0) * math.pi / 4.0)
    buf_l[b0:b0 + length] += clip[c0:c0 + length] * lg
    buf_r[b0:b0 + length] += clip[c0:c0 + length] * rg


def make_wood_knock(rng, strength=1.0):
    dur = 0.42
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    f0 = 155.0 + rng.uniform(-8, 8)
    body = np.sin(2 * np.pi * np.cumsum((f0 * np.exp(-t * 14.0) + 62.0) / SR)) * np.exp(-t * 22.0)
    hollow = 0.45 * np.sin(2 * np.pi * 245.0 * t) * np.exp(-t * 28.0)
    noise = rng.normal(0, 1, len(t))
    mid_n = np.convolve(noise, np.ones(10) / 10, mode="same") - np.convolve(noise, np.ones(45) / 45, mode="same")
    raw = body * 0.75 + hollow + mid_n * np.exp(-t * 95.0) * 2.2
    out = raw.copy()
    for d_s, decay in [(0.055, 0.28), (0.125, 0.14)]:
        d = int(d_s * SR)
        if d < len(out):
            out[d:] += raw[:-d] * decay
    return out * strength * 0.85


def make_heartbeat(amp=0.58):
    dur = 0.55
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    b1 = np.sin(2 * np.pi * np.cumsum((78.0 * np.exp(-t * 18.0) + 42.0) / SR)) * np.exp(-t * 18.0)
    t2 = np.maximum(0.0, t - 0.19)
    b2 = 0.72 * np.sin(2 * np.pi * np.cumsum((68.0 * np.exp(-t2 * 22.0) + 38.0) / SR)) * np.exp(-t2 * 24.0) * (t >= 0.19)
    return (b1 + b2) * amp


def make_boom(dur=1.9, freq_start=92.0, freq_end=30.0, amp=0.9):
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sub = np.tanh(np.sin(2 * np.pi * np.cumsum((freq_start * np.exp(-t * 2.6) + freq_end) / SR)) * np.exp(-t * 2.4) * 2.1) * 0.75
    rng = np.random.default_rng(7)
    hit = np.convolve(rng.normal(0, 1, len(t)), np.ones(40) / 40, mode="same") * np.exp(-t * 8.5) * 0.55
    sting = (np.sin(2 * np.pi * 622.25 * t) * 0.12 + np.sin(2 * np.pi * 659.25 * t) * 0.10) * np.exp(-t * 1.9)
    return (sub + hit + sting) * amp


def make_riser(dur=1.35, amp=0.50):
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    u = t / dur
    env = (u ** 2.3) * np.exp(-np.maximum(0, u - 0.94) * 35.0)
    f = 95.0 + 980.0 * (u ** 2.6)
    rng = np.random.default_rng(11)
    air = np.convolve(rng.normal(0, 1, len(t)), np.ones(12) / 12, mode="same") * 0.65
    return (np.sin(2 * np.pi * np.cumsum(f / SR)) * 0.45 + np.sin(2 * np.pi * np.cumsum(f * 1.06 / SR)) * 0.30 + air) * env * amp


def make_whoosh(dur=0.40, amp=0.35):
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    env = np.sin(np.pi * (t / dur)) ** 1.6
    rng = np.random.default_rng(23)
    return np.convolve(rng.normal(0, 1, len(t)), np.ones(18) / 18, mode="same") * env * amp


# ---------- Visual Rendering Helpers ----------

def ease_out_cubic(x):
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def ease_in_out(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def load_cover(path, w, h, scale=1.34):
    im = Image.open(path).convert("RGB")
    tw, th = int(w * scale), int(h * scale)
    iw, ih = im.size
    ratio = max(tw / iw, th / ih)
    nw, nh = int(round(iw * ratio)), int(round(ih * ratio))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    return im.crop(((nw - tw) // 2, (nh - th) // 2, (nw - tw) // 2 + tw, (nh - th) // 2 + th))


def crop_camera(big_img, w, h, zoom, cx=0.5, cy=0.5, dx=0.0, dy=0.0):
    bw, bh = big_img.size
    cw, ch = w / zoom, h / zoom
    x0 = max(0.0, min(bw - cw, cx * bw - cw * 0.5 + dx))
    y0 = max(0.0, min(bh - ch, cy * bh - ch * 0.5 + dy))
    return big_img.crop((int(round(x0)), int(round(y0)), int(round(x0 + cw)), int(round(y0 + ch)))).resize(
        (w, h), Image.Resampling.BILINEAR
    )


def make_vignette(w, h, strength=0.50):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.55)
    ny = (yy - h * 0.48) / (h * 0.58)
    v = 1.0 - strength * np.clip((nx * nx + ny * ny - 0.35) / 1.15, 0.0, 1.0) ** 1.4
    return v[:, :, None].astype(np.float32)


def has_non_latin(text):
    return any(ord(ch) > 0x024F for ch in text)


def group_captions(words):
    chunks, cur = [], []
    for w in words:
        if cur:
            p = cur[-1]
            indic = has_non_latin(w["word"]) or has_non_latin(p["word"])
            max_words = 2 if indic else 3
            max_chars = 16 if indic else 18
            same = (
                p["scene"] == w["scene"]
                and p["style"] == w["style"]
                and len(cur) < max_words
                and not p["word"].endswith((".", "!", "?", ":", "..."))
                and (w["start"] - p["end"]) < 0.35
                and sum(len(x["word"]) for x in cur) + len(w["word"]) <= max_chars
            )
            if not same:
                chunks.append(cur)
                cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return [
        {
            "words": c,
            "start": c[0]["start"],
            "end": c[-1]["end"] + (0.65 if c[-1]["style"] == "ghost" else 0.14),
            "style": c[0]["style"],
        }
        for c in chunks
    ]


def draw_caption(frame, chunk, t, w, h, font_path, font_cache, caption_scale=1.0, accent_rgb=None):
    words = chunk["words"]
    style = chunk["style"]
    is_ghost = style == "ghost"
    base_sz = int((92 if is_ghost else (84 if style in ("whisper_cold", "scare") else 78)) * caption_scale)
    pop_sz = int(base_sz * 1.13)
    draw = ImageDraw.Draw(frame)

    def gf(sz):
        if sz not in font_cache:
            font_cache[sz] = ImageFont.truetype(font_path, sz)
        return font_cache[sz]

    act = -1
    for i, wd in enumerate(words):
        if wd["start"] <= t <= wd["end"] + 0.04:
            act = i
            break
    if act == -1 and t >= words[-1]["start"]:
        act = len(words) - 1

    norm_hi = tuple(accent_rgb) if accent_rgb else (255, 212, 68)
    norm_gl = tuple(max(0, c - 20) for c in norm_hi)
    palette = {
        "ghost": ((255, 58, 78), (240, 248, 255), (10, 0, 4), (255, 30, 60)),
        "whisper_cold": ((120, 238, 255), (220, 246, 255), (0, 8, 16), (60, 200, 255)),
        "tense": ((82, 232, 255), (255, 255, 255), (0, 0, 0), (30, 180, 255)),
        "scare": ((82, 232, 255), (255, 255, 255), (0, 0, 0), (30, 180, 255)),
        "urgent": ((82, 232, 255), (255, 255, 255), (0, 0, 0), (30, 180, 255)),
    }
    hi_col, lo_col, st_col, gl_col = palette.get(style, (norm_hi, (255, 255, 255), (0, 0, 0), norm_gl))

    dt_in = max(0.0, t - chunk["start"])
    enter_y = int((1.0 - ease_out_cubic(dt_in / 0.14)) * 26)
    sx = int(math.sin(t * 72.0) * 6) if is_ghost else 0
    sy = int(math.cos(t * 58.0) * 4) if is_ghost else 0

    space_w = 24
    items = []
    for i, wd in enumerate(words):
        raw_lbl = wd["word"]
        lbl = raw_lbl if has_non_latin(raw_lbl) else raw_lbl.upper()
        is_a = i == act
        fnt = gf(pop_sz if is_a else base_sz)
        bb = draw.textbbox((0, 0), lbl, font=fnt)
        items.append((lbl, fnt, bb[2] - bb[0], is_a))

    lines, cw_acc = [[]], 0
    for it in items:
        add = it[2] + (space_w if lines[-1] else 0)
        if lines[-1] and cw_acc + add > int(w * 0.88):
            lines.append([it])
            cw_acc = it[2]
        else:
            lines[-1].append(it)
            cw_acc += add

    cy = int(h * (0.695 if is_ghost else 0.72))
    gap = int((124 if is_ghost else 112) * max(0.88, caption_scale))
    y0 = cy - ((len(lines) - 1) * gap) // 2 + enter_y + sy

    for li, line in enumerate(lines):
        lw = sum(x[2] for x in line) + space_w * (len(line) - 1)
        x = (w - lw) // 2 + sx
        yb = y0 + li * gap
        for lbl, fnt, ww, is_a in line:
            y = yb - (10 if is_a else 0)
            draw.text((x + 5, y + 8), lbl, font=fnt, fill=(0, 0, 0), stroke_width=10, stroke_fill=(0, 0, 0))
            if is_a:
                draw.text((x, y), lbl, font=fnt, fill=gl_col, stroke_width=12, stroke_fill=st_col)
            draw.text((x, y), lbl, font=fnt, fill=hi_col if is_a else lo_col, stroke_width=8, stroke_fill=st_col)
            x += ww + space_w


async def build(story_path):
    check_ffmpeg()
    story_path = os.path.abspath(story_path)
    base_dir = os.path.dirname(story_path)
    with open(story_path, encoding="utf-8") as f:
        cfg = json.load(f)

    w = int(cfg.get("width", 1080))
    h = int(cfg.get("height", 1920))
    fps = int(cfg.get("fps", 30))
    default_voice = cfg.get("default_voice", "en-US-AndrewNeural")
    out_mp4 = os.path.join(base_dir, cfg.get("output", "output/short.mp4"))
    os.makedirs(os.path.dirname(out_mp4), exist_ok=True)
    caption_scale = float(cfg.get("caption_scale", 1.0))
    accent_rgb = cfg.get("accent_color")
    mote_rgb = tuple(cfg.get("mote_color", [255, 225, 180]))
    if cfg.get("font"):
        cand = cfg["font"] if os.path.isabs(cfg["font"]) else os.path.join(base_dir, cfg["font"])
        font_path = cand if os.path.exists(cand) else find_font(base_dir)
    else:
        font_path = find_font(base_dir)

    with tempfile.TemporaryDirectory(prefix="viral_short_") as work:
        print(f"[1/3] Generating voiceover ({len(cfg['beats'])} beats)...")
        cursor = 0.15
        segments, words = [], []
        knock_times, boom_times, soft_boom_times, hb_spans, riser_ends, sting_times, duck_spans = [], [], [], [], [], [], []

        for idx, beat in enumerate(cfg["beats"]):
            wav_p, dur, b_words = await synthesize_beat(beat, default_voice, work, idx)
            st = cursor
            en = st + dur
            scene_abs = os.path.join(base_dir, beat["scene"])
            if not os.path.exists(scene_abs):
                raise FileNotFoundError(f"Missing scene image: {scene_abs}")

            seg_info = {
                "wav": wav_p,
                "start": st,
                "end": en,
                "scene": scene_abs,
                "camera": beat.get("camera", "push"),
                "style": beat.get("style", "normal"),
            }
            segments.append(seg_info)
            for bw in b_words:
                words.append({
                    "word": bw["word"],
                    "start": st + bw["start"],
                    "end": st + bw["end"],
                    "style": seg_info["style"],
                    "scene": scene_abs,
                })

            if beat.get("duck_music"):
                duck_spans.append((max(0.0, st - 0.32), en + 0.18))

            sfx = beat.get("sfx")
            if sfx == "knocks":
                kw = beat.get("sfx_keyword", "").lower()
                kt = st + dur * 0.45
                if kw:
                    for bw in b_words:
                        if bw["word"].lower().strip(".,!?") == kw:
                            kt = st + bw["start"] + 0.12
                            break
                knock_times.extend([kt, kt + 0.56, kt + 1.12])
            elif sfx == "heartbeat":
                hb_spans.append((st + 0.30, en + 3.0))
            elif sfx == "riser_end":
                riser_ends.append(en + beat.get("pause_after", 0.18))
            elif sfx == "boom":
                boom_times.append(st)
            elif sfx == "boom_soft":
                soft_boom_times.append(st)
            elif sfx == "sting_after":
                sting_times.append(st + 0.88)

            cursor = en + float(beat.get("pause_after", 0.25))

        total_s = cursor
        # Contiguous visual segments (extend previous scene cleanly to next beat start)
        vis_spans = []
        for i, seg in enumerate(segments):
            s_t = 0.0 if i == 0 else vis_spans[-1]["end"]
            e_t = total_s if i + 1 == len(segments) else segments[i + 1]["start"] - 0.05
            vis_spans.append({
                "start": s_t,
                "end": e_t,
                "scene": seg["scene"],
                "camera": seg["camera"],
                "style": seg["style"],
                "beat_start": seg["start"],
            })

        # Mix voice narration
        inputs, parts = [], []
        for i, seg in enumerate(segments):
            inputs += ["-i", seg["wav"]]
            d_ms = int(round(seg["start"] * 1000))
            parts.append(f"[{i}:a]adelay={d_ms}|{d_ms},apad=whole_dur={total_s:.3f}[v{i}]")
        fc = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(segments))) + f"amix=inputs={len(segments)}:normalize=0:duration=first[vo]"
        vo_wav = os.path.join(work, "narration.wav")
        subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", fc, "-map", "[vo]", "-ar", str(SR), "-ac", "1", vo_wav], check=True)

        print("[2/3] Synthesizing eerie score & spot SFX...")
        n = int(math.ceil(total_s * SR))
        t = np.linspace(0, n / SR, n, endpoint=False)
        rng = np.random.default_rng(42)
        l_bed = (0.30 * np.sin(2 * np.pi * 55.0 * t) + 0.22 * np.sin(2 * np.pi * 58.27 * t + 0.4) + 0.14 * np.sin(2 * np.pi * 82.41 * t)) * 0.16
        r_bed = (0.30 * np.sin(2 * np.pi * 55.2 * t + 0.3) + 0.22 * np.sin(2 * np.pi * 58.05 * t + 1.1) + 0.14 * np.sin(2 * np.pi * 82.65 * t)) * 0.16
        air = np.convolve(rng.normal(0, 1, n), np.ones(65) / 65, mode="same") * 0.015
        env = np.ones(n, dtype=np.float32) * 0.85
        env[:int(min(n, 0.5 * SR))] = np.linspace(0.25, 0.72, int(min(n, 0.5 * SR)))
        for a, b in duck_spans:
            i0, i1 = max(0, int(a * SR)), min(n, int(b * SR))
            if i1 > i0:
                env[i0:i1] = 0.10
        fade_end = max(0, n - int(1.2 * SR))
        env[fade_end:] = np.minimum(env[fade_end:], np.linspace(0.6, 0.0, n - fade_end))
        sfx_l = np.zeros(n, dtype=np.float32)
        sfx_r = np.zeros(n, dtype=np.float32)

        for i, kt in enumerate(knock_times):
            add_mono(sfx_l, sfx_r, make_wood_knock(rng, 0.95 + 0.06 * i), kt, gain=0.92, pan=-0.12 if i % 2 == 0 else 0.12)
        for a, b in hb_spans:
            ht = a
            while ht < min(b, total_s - 2.0):
                add_mono(sfx_l, sfx_r, make_heartbeat(0.52), ht, gain=0.72)
                ht += 0.92
        for re_t in riser_ends:
            add_mono(sfx_l, sfx_r, make_riser(1.35, 0.48), max(0.0, re_t - 1.30), gain=0.70)
        for bt in boom_times:
            add_mono(sfx_l, sfx_r, make_boom(1.9, 98, 28, 0.85), bt, gain=0.68)
        for sbt in soft_boom_times:
            add_mono(sfx_l, sfx_r, make_boom(1.4, 82, 32, 0.65), sbt, gain=0.58)
        for st_t in sting_times:
            add_mono(sfx_l, sfx_r, make_boom(2.3, 70, 26, 0.90), st_t, gain=0.62)
        # Subtle transition whooshes
        for sp in vis_spans[1:]:
            if sp["camera"] in ("knock_shake", "peek_right", "smash_cut"):
                add_mono(sfx_l, sfx_r, make_whoosh(), max(0.0, sp["start"] - 0.16), gain=0.70)

        score_wav = os.path.join(work, "score.wav")
        write_wav_stereo(score_wav, l_bed * env + air * env + sfx_l, r_bed * env + air * env + sfx_r)

        master_wav = os.path.join(work, "master.wav")
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", vo_wav, "-i", score_wav,
                "-filter_complex",
                "[0:a]pan=stereo|c0=c0|c1=c0,highpass=f=70,volume=1.18[vo];"
                "[1:a]volume=0.82[bg];[vo][bg]amix=inputs=2:normalize=0:duration=longest,"
                "loudnorm=I=-14:TP=-1.5:LRA=11[out]",
                "-map", "[out]", "-t", f"{total_s:.3f}", "-ar", str(SR), "-ac", "2", master_wav,
            ],
            check=True,
        )

        print(f"[3/3] Rendering {w}x{h} @ {fps}fps -> {out_mp4}")
        loaded = {}
        for sp in vis_spans:
            if sp["scene"] not in loaded:
                loaded[sp["scene"]] = load_cover(sp["scene"], w, h, scale=1.34)
        vignette = make_vignette(w, h, 0.50)
        captions = group_captions(words)
        font_cache = {}

        m_rng = np.random.default_rng(101)
        nm = 38
        mx0, my0 = m_rng.uniform(0, w, nm), m_rng.uniform(0, h, nm)
        mr = m_rng.uniform(2.0, 5.2, nm)
        mvx, mvy = m_rng.uniform(-10.0, 10.0, nm), m_rng.uniform(-48.0, -18.0, nm)
        ma = m_rng.uniform(0.18, 0.55, nm)

        proc = subprocess.Popen(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
                "-i", master_wav,
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
                "-shortest", "-movflags", "+faststart", out_mp4,
            ],
            stdin=subprocess.PIPE,
        )

        total_frames = int(math.ceil(total_s * fps))
        for fi in range(total_frames):
            tf = fi / fps
            sp = vis_spans[-1]
            for cand in vis_spans:
                if cand["start"] <= tf < cand["end"]:
                    sp = cand
                    break
            dur = max(0.01, sp["end"] - sp["start"])
            u = max(0.0, min(1.0, (tf - sp["start"]) / dur))
            cam = sp["camera"]
            zoom, cx, cy, dx, dy, bright, flash_rgb, flash_amt = 1.06, 0.5, 0.5, 0.0, 0.0, 1.0, None, 0.0
            dt = max(0.0, tf - sp["start"])

            if cam == "flicker_push":
                zoom = 1.04 + 0.11 * ease_in_out(u)
                cy = 0.47 - 0.02 * u
                if (0.55 < tf < 0.65) or (2.10 < tf < 2.18) or (3.65 < tf < 3.72):
                    bright = 0.80
            elif cam == "sway":
                zoom = 1.05 + 0.08 * ease_in_out(u)
                dx, dy = math.sin(tf * 1.4) * 14.0, math.cos(tf * 1.1) * 9.0
            elif cam == "knock_shake":
                zoom = 1.06 + 0.10 * ease_in_out(u)
                cy = 0.48
                for kt in knock_times:
                    dk = tf - kt
                    if 0.0 <= dk < 0.28:
                        dec = math.exp(-dk * 16.0)
                        dx += math.sin(dk * 145.0) * 34.0 * dec
                        dy += math.cos(dk * 120.0) * 24.0 * dec
                        zoom += 0.065 * dec
                        flash_rgb, flash_amt = (255, 165, 95), max(flash_amt, 0.18 * dec)
            elif cam == "dread_zoom":
                zoom = 1.05 + 0.21 * ease_out_cubic(min(1.0, u * 1.4))
                cy = 0.44
                dx = math.sin(tf * 44.0) * 2.5
                bright = 0.96 - 0.10 * u
                flash_rgb, flash_amt = (90, 185, 255), 0.12 * max(0.0, 1.0 - u * 3.5)
            elif cam == "peek_right":
                zoom = 1.04 + 0.18 * ease_in_out(u)
                cx, cy = 0.50 + 0.06 * u, 0.46 - 0.03 * u
                dy = math.sin(tf * 2.1) * 5.0
            elif cam == "smash_jitter":
                zoom = 1.04 + 0.18 * ease_out_cubic(min(1.0, dt / 0.30)) + 0.06 * u
                cy = 0.46
                dec = math.exp(-dt * 7.0)
                dx, dy = math.sin(tf * 88.0) * (18.0 * dec + 3.0), math.cos(tf * 76.0) * (14.0 * dec + 2.0)
                if dt < 0.22:
                    flash_rgb, flash_amt = (180, 245, 255), 0.50 * math.exp(-dt * 14.0)
            elif cam == "smash_cut":
                zoom = 1.03 + 0.14 * ease_out_cubic(min(1.0, dt / 0.32))
                cy = 0.46
                if dt < 0.20:
                    dec = math.exp(-dt * 14.0)
                    dx = math.sin(dt * 150.0) * 28.0 * dec
                    flash_rgb, flash_amt = (220, 245, 255), 0.42 * dec
            elif cam == "punch_twist":
                zoom = 1.14 + 0.16 * ease_out_cubic(min(1.0, dt / 1.4))
                cx, cy = 0.52 + 0.07 * ease_out_cubic(min(1.0, dt / 1.4)), 0.41
                if dt < 0.28:
                    flash_rgb, flash_amt = (255, 45, 70), 0.24 * math.exp(-dt * 8.0)
            else:
                zoom = 1.06 + 0.08 * ease_in_out(u)

            frame = crop_camera(loaded[sp["scene"]], w, h, zoom, cx, cy, dx, dy)
            if bright != 1.0:
                frame = ImageEnhance.Brightness(frame).enhance(bright)

            arr = np.asarray(frame, dtype=np.float32) * vignette
            if flash_rgb is not None and flash_amt > 0.004:
                arr = arr * (1.0 - flash_amt) + np.array(flash_rgb, dtype=np.float32)[None, None, :] * flash_amt
            if tf > total_s - 0.48:
                arr *= max(0.0, (total_s - tf) / 0.48)
            frame = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

            odraw = ImageDraw.Draw(frame, "RGBA")
            misty = sp["style"] in ("scare", "ghost", "urgent")
            for m in range(nm):
                mx = (mx0[m] + mvx[m] * tf + 12.0 * math.sin(tf * 0.8 + m)) % w
                my = (my0[m] + mvy[m] * tf) % h
                r = mr[m] * (1.3 if misty else 0.9)
                a = int(255 * ma[m] * (0.65 if misty else 0.35))
                odraw.ellipse((mx - r, my - r, mx + r, my + r), fill=(150, 240, 255, a) if misty else (*mote_rgb, a))

            for ch in captions:
                if ch["start"] <= tf <= ch["end"]:
                    draw_caption(frame, ch, tf, w, h, font_path, font_cache, caption_scale=caption_scale, accent_rgb=accent_rgb)
                    break

            proc.stdin.write(frame.tobytes())
            if fi % 150 == 0:
                print(f"  frame {fi}/{total_frames}", flush=True)

        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed during encoding.")
        print(f"Done! Saved {out_mp4} ({os.path.getsize(out_mp4) / 1024 / 1024:.2f} MB, {total_s:.2f}s)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python make_short.py story.json")
        sys.exit(1)
    asyncio.run(build(sys.argv[1]))
