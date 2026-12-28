#!/usr/bin/env python3
"""Batch runner for Viral Short Studio.

Usage:
    python render_batch.py               # Renders every story in stories/ whose scene images exist
    python render_batch.py --audio-only  # Generates mastered Tamil voiceover + SFX MP3s (no images needed)
"""

import asyncio
import glob
import json
import math
import os
import subprocess
import sys
import tempfile
import numpy as np

from make_short import (
    SR,
    add_mono,
    check_ffmpeg,
    make_boom,
    make_heartbeat,
    make_riser,
    make_whoosh,
    make_wood_knock,
    synthesize_beat,
    write_wav_stereo,
)


async def build_audio_only(story_path):
    story_path = os.path.abspath(story_path)
    base_dir = os.path.dirname(story_path)
    with open(story_path, encoding="utf-8") as f:
        cfg = json.load(f)

    out_dir = os.path.join(base_dir, "..", "output", "audio")
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(story_path))[0]
    out_mp3 = os.path.join(out_dir, f"{stem}.mp3")
    default_voice = cfg.get("default_voice", "ta-IN-ValluvarNeural")

    with tempfile.TemporaryDirectory(prefix="vs_aud_") as work:
        cursor = 0.15
        segments = []
        knock_times, boom_times, soft_boom_times, hb_spans, riser_ends, sting_times, duck_spans = [], [], [], [], [], [], []
        for idx, beat in enumerate(cfg["beats"]):
            wav_p, dur, b_words = await synthesize_beat(beat, default_voice, work, idx)
            st, en = cursor, cursor + dur
            segments.append({"wav": wav_p, "start": st, "end": en})
            if beat.get("duck_music"):
                duck_spans.append((max(0.0, st - 0.32), en + 0.18))
            sfx = beat.get("sfx")
            if sfx == "knocks":
                kt = st + dur * 0.45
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
        inputs, parts = [], []
        for i, seg in enumerate(segments):
            inputs += ["-i", seg["wav"]]
            d_ms = int(round(seg["start"] * 1000))
            parts.append(f"[{i}:a]adelay={d_ms}|{d_ms},apad=whole_dur={total_s:.3f}[v{i}]")
        fc = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(segments))) + f"amix=inputs={len(segments)}:normalize=0:duration=first[vo]"
        vo_wav = os.path.join(work, "narration.wav")
        subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", fc, "-map", "[vo]", "-ar", str(SR), "-ac", "1", vo_wav], check=True)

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
        sfx_l, sfx_r = np.zeros(n, dtype=np.float32), np.zeros(n, dtype=np.float32)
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
        add_mono(sfx_l, sfx_r, make_whoosh(), max(0.0, total_s * 0.42), gain=0.45)

        score_wav = os.path.join(work, "score.wav")
        write_wav_stereo(score_wav, l_bed * env + air * env + sfx_l, r_bed * env + air * env + sfx_r)

        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", vo_wav, "-i", score_wav,
                "-filter_complex",
                "[0:a]pan=stereo|c0=c0|c1=c0,highpass=f=70,volume=1.18[vo];"
                "[1:a]volume=0.82[bg];[vo][bg]amix=inputs=2:normalize=0:duration=longest,"
                "loudnorm=I=-14:TP=-1.5:LRA=11[out]",
                "-map", "[out]", "-t", f"{total_s:.3f}", "-ar", str(SR), "-ac", "2",
                "-c:a", "libmp3lame", "-b:a", "192k", out_mp3,
            ],
            check=True,
        )
    print(f"  [AUDIO READY] {out_mp3} ({total_s:.2f}s)")
    return out_mp3


def scenes_ready(story_path):
    base_dir = os.path.dirname(os.path.abspath(story_path))
    with open(story_path, encoding="utf-8") as f:
        cfg = json.load(f)
    missing = []
    for beat in cfg["beats"]:
        p = os.path.join(base_dir, beat["scene"])
        if not os.path.exists(p) and p not in missing:
            missing.append(beat["scene"])
    return missing


async def main():
    check_ffmpeg()
    audio_only = "--audio-only" in sys.argv
    stories = sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stories", "ta_*.json")))
    if not stories:
        print("No story JSON files found in stories/.")
        return

    if audio_only:
        print(f"Synthesizing mastered audio tracks for {len(stories)} stories...")
        for sp in stories:
            name = os.path.basename(sp)
            print(f"-> {name}")
            await build_audio_only(sp)
        return

    for sp in stories:
        missing = scenes_ready(sp)
        name = os.path.basename(sp)
        if missing:
            print(f"[SKIP] {name}: missing {len(missing)} image(s) (first: {missing[0]})")
            continue
        print(f"[RENDER] {name}...")
        subprocess.run([sys.executable, "make_short.py", sp], check=True)


if __name__ == "__main__":
    asyncio.run(main())
