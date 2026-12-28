# Viral Short Studio (Local, Free)

Create vertical `9:16` (`1080×1920`, `30 fps`) 2D animated story Shorts **100% locally on your computer** with:
- Dual-voice neural narration via `edge-tts` (free, supports English, Hindi, Tamil, Spanish, and 100+ voices)
- Custom eerie ambient music, silence drops, door knocks, heartbeat, risers, and bass booms (`numpy` + `ffmpeg`)
- Dynamic anime camera direction (push-ins, flickers, knock shakes, smash-cuts, dread zooms, floating dust/mist motes)
- Word-by-word bold viral captions (`Poppins-ExtraBold.ttf`) with active-word pop & semantic mood colors
- Mobile-speaker loudness mastering (`-14 LUFS`)

## 1. Quick Setup (Windows / Mac / Linux)

1. Install **Python 3.10+** and **FFmpeg**:
   - **Windows:** `winget install Gyan.FFmpeg`
   - **Mac:** `brew install ffmpeg`
   - **Ubuntu/Debian:** `sudo apt install ffmpeg`
2. Install Python packages inside this folder:
   ```bash
   pip install -r requirements.txt
   ```

## 2. Generate the Demo Video

Run one command:
```bash
python make_short.py story.json
```
Your finished video saves to `output/ghost_story_short.mp4`!

## 3. Make Your Own New Videos

1. Generate or drop your own `9:16` 2D anime/cartoon frames into `scenes/` (e.g. `scene_1.jpg` ... `scene_7.jpg`).
2. Copy `story.json` (e.g. `my_story.json`) and edit the `beats` array:
   - `scene`: path to the image for that line
   - `text`: the spoken sentence
   - `voice` *(optional)*: override voice for a character or twist line!
     - Run `edge-tts --list-voices` to browse free voices (including `en-IN-*`, `hi-IN-*`, `ta-IN-*`, `en-US-*`, etc.)
   - `style`: `"normal"` (amber highlight), `"tense"` / `"scare"` / `"urgent"` (electric cyan), `"whisper_cold"` (pale ice cyan), `"ghost"` (echoed dark voice + crimson shake caption)
   - `camera`: `"flicker_push"`, `"sway"`, `"knock_shake"`, `"push"`, `"dread_zoom"`, `"peek_right"`, `"smash_jitter"`, `"smash_cut"`, `"punch_twist"`
   - `sfx`: `"knocks"`, `"heartbeat"`, `"riser_end"`, `"boom"`, `"boom_soft"`, `"sting_after"`
   - `duck_music`: `true` to drop the ambient bed near-silent right before a chilling line
3. Render:
   ```bash
   python make_short.py my_story.json
   ```

## Tips for Viral Retention
- Keep total length **22–38 seconds**.
- Use a **new image every 3–6 seconds** so the viewer never gets bored.
- Drop the music (`"duck_music": true`) right before the creepiest sentence — silence makes loud hits 10× scarier.
