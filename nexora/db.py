"""SQLite database layer for NEXORA with WAL mode and schema initialization."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from nexora.config import (
    DB_PATH,
    DEFAULT_BLENDER_BIN,
    DEFAULT_CRF,
    DEFAULT_FFMPEG_THREADS,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    DEFAULT_TARGET_LUFS,
    DEFAULT_X264_PRESET,
    ensure_base_dirs,
)

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_uid TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    handle TEXT DEFAULT '',
    language TEXT NOT NULL DEFAULT 'en',
    niche TEXT NOT NULL DEFAULT '',
    description TEXT DEFAULT '',
    default_format TEXT NOT NULL DEFAULT 'shorts' CHECK(default_format IN ('shorts', 'long_form')),
    shorts_width INTEGER NOT NULL DEFAULT 1080,
    shorts_height INTEGER NOT NULL DEFAULT 1920,
    long_width INTEGER NOT NULL DEFAULT 1920,
    long_height INTEGER NOT NULL DEFAULT 1080,
    default_fps INTEGER NOT NULL DEFAULT 30,
    default_duration_shorts REAL NOT NULL DEFAULT 35.0,
    default_duration_long REAL NOT NULL DEFAULT 300.0,
    voice_preference TEXT DEFAULT '',
    folder_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'archived')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS channel_branding (
    channel_id INTEGER PRIMARY KEY,
    primary_color TEXT NOT NULL DEFAULT '#6366F1',
    secondary_color TEXT NOT NULL DEFAULT '#22D3EE',
    accent_color TEXT NOT NULL DEFAULT '#F59E0B',
    background_color TEXT NOT NULL DEFAULT '#0F172A',
    font_family TEXT NOT NULL DEFAULT 'Poppins-ExtraBold',
    logo_path TEXT DEFAULT '',
    banner_path TEXT DEFAULT '',
    watermark_path TEXT DEFAULT '',
    intro_path TEXT DEFAULT '',
    outro_path TEXT DEFAULT '',
    caption_style TEXT NOT NULL DEFAULT 'bold_popup',
    caption_position TEXT NOT NULL DEFAULT 'bottom',
    tone_guidelines TEXT DEFAULT '',
    watermark_opacity REAL NOT NULL DEFAULT 0.75,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS character_refs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    role TEXT DEFAULT '',
    description TEXT DEFAULT '',
    visual_anchor TEXT DEFAULT '',
    voice_notes TEXT DEFAULT '',
    reference_image_path TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS media_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    asset_type TEXT NOT NULL CHECK(
        asset_type IN ('image', 'audio_voice', 'audio_music', 'audio_sfx', 'video', 'blender_render', 'logo', 'character_ref', 'other')
    ),
    title TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    file_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    mime_type TEXT DEFAULT '',
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    width INTEGER DEFAULT 0,
    height INTEGER DEFAULT 0,
    duration_sec REAL DEFAULT 0.0,
    sample_rate INTEGER DEFAULT 0,
    audio_channels INTEGER DEFAULT 0,
    codec TEXT DEFAULT '',
    tags TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scripts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    format_type TEXT NOT NULL DEFAULT 'shorts' CHECK(format_type IN ('shorts', 'long_form')),
    language TEXT NOT NULL DEFAULT 'en',
    source TEXT NOT NULL DEFAULT 'manual',
    hook TEXT DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    cta TEXT DEFAULT '',
    summary TEXT DEFAULT '',
    target_duration_sec REAL NOT NULL DEFAULT 35.0,
    word_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft', 'ready', 'archived')),
    source_file_path TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_uid TEXT NOT NULL UNIQUE,
    channel_id INTEGER NOT NULL,
    script_id INTEGER,
    title TEXT NOT NULL,
    format_type TEXT NOT NULL CHECK(format_type IN ('shorts', 'long_form')),
    width INTEGER NOT NULL DEFAULT 1080,
    height INTEGER NOT NULL DEFAULT 1920,
    fps INTEGER NOT NULL DEFAULT 30,
    target_duration_sec REAL NOT NULL DEFAULT 35.0,
    actual_duration_sec REAL NOT NULL DEFAULT 0.0,
    video_codec TEXT NOT NULL DEFAULT 'libx264',
    audio_codec TEXT NOT NULL DEFAULT 'aac',
    x264_preset TEXT NOT NULL DEFAULT 'veryfast',
    crf INTEGER NOT NULL DEFAULT 22,
    target_lufs REAL NOT NULL DEFAULT -14.0,
    music_media_id INTEGER,
    music_volume REAL NOT NULL DEFAULT 0.16,
    burn_subtitles INTEGER NOT NULL DEFAULT 1,
    include_watermark INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft',
    approved_render_id INTEGER,
    latest_render_path TEXT DEFAULT '',
    kdenlive_project_path TEXT DEFAULT '',
    audacity_export_path TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (script_id) REFERENCES scripts(id) ON DELETE SET NULL,
    FOREIGN KEY (music_media_id) REFERENCES media_assets(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS scenes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    script_id INTEGER,
    project_id INTEGER,
    scene_order INTEGER NOT NULL DEFAULT 1,
    title TEXT NOT NULL,
    narration TEXT DEFAULT '',
    visual_prompt TEXT DEFAULT '',
    on_screen_text TEXT DEFAULT '',
    duration_sec REAL NOT NULL DEFAULT 4.0,
    start_sec REAL NOT NULL DEFAULT 0.0,
    camera_motion TEXT NOT NULL DEFAULT 'zoom_in',
    transition TEXT NOT NULL DEFAULT 'cut',
    mood TEXT NOT NULL DEFAULT 'neutral',
    sfx_cue TEXT DEFAULT '',
    image_media_id INTEGER,
    audio_media_id INTEGER,
    video_media_id INTEGER,
    audio_volume REAL NOT NULL DEFAULT 1.0,
    pause_after_sec REAL NOT NULL DEFAULT 0.15,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (script_id) REFERENCES scripts(id) ON DELETE SET NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (image_media_id) REFERENCES media_assets(id) ON DELETE SET NULL,
    FOREIGN KEY (audio_media_id) REFERENCES media_assets(id) ON DELETE SET NULL,
    FOREIGN KEY (video_media_id) REFERENCES media_assets(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS subtitles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    style_preset TEXT NOT NULL DEFAULT 'bold_popup',
    font_size INTEGER NOT NULL DEFAULT 54,
    cues_json TEXT NOT NULL DEFAULT '[]',
    srt_path TEXT DEFAULT '',
    vtt_path TEXT DEFAULT '',
    ass_path TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS render_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    job_type TEXT NOT NULL DEFAULT 'full_render' CHECK(job_type IN ('preview', 'full_render', 'thumbnail')),
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued', 'running', 'completed', 'failed', 'canceled')),
    progress_pct REAL NOT NULL DEFAULT 0.0,
    width INTEGER NOT NULL DEFAULT 1080,
    height INTEGER NOT NULL DEFAULT 1920,
    fps INTEGER NOT NULL DEFAULT 30,
    x264_preset TEXT NOT NULL DEFAULT 'veryfast',
    crf INTEGER NOT NULL DEFAULT 22,
    threads INTEGER NOT NULL DEFAULT 2,
    output_path TEXT DEFAULT '',
    thumbnail_path TEXT DEFAULT '',
    ffmpeg_command TEXT DEFAULT '',
    log_text TEXT DEFAULT '',
    error_message TEXT DEFAULT '',
    duration_sec REAL DEFAULT 0.0,
    file_size_bytes INTEGER DEFAULT 0,
    elapsed_sec REAL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS qc_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    render_job_id INTEGER NOT NULL,
    overall_status TEXT NOT NULL CHECK(overall_status IN ('pass', 'warn', 'fail')),
    checks_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (render_job_id) REFERENCES render_jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    render_job_id INTEGER NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('approved', 'rejected', 'changes_requested')),
    reviewer TEXT NOT NULL DEFAULT 'local_user',
    checklist_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (render_job_id) REFERENCES render_jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS exports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    render_job_id INTEGER NOT NULL,
    approval_id INTEGER NOT NULL,
    export_dir TEXT NOT NULL,
    video_path TEXT NOT NULL,
    subtitle_path TEXT DEFAULT '',
    thumbnail_path TEXT DEFAULT '',
    metadata_path TEXT DEFAULT '',
    kdenlive_path TEXT DEFAULT '',
    manifest_path TEXT DEFAULT '',
    file_size_bytes INTEGER DEFAULT 0,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE CASCADE,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (render_job_id) REFERENCES render_jobs(id) ON DELETE CASCADE,
    FOREIGN KEY (approval_id) REFERENCES approvals(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS production_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER,
    project_id INTEGER,
    module TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE SET NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_media_channel_type ON media_assets(channel_id, asset_type);
CREATE INDEX IF NOT EXISTS idx_scripts_channel ON scripts(channel_id);
CREATE INDEX IF NOT EXISTS idx_projects_channel_format ON projects(channel_id, format_type);
CREATE INDEX IF NOT EXISTS idx_scenes_project_order ON scenes(project_id, scene_order);
CREATE INDEX IF NOT EXISTS idx_render_jobs_status ON render_jobs(status, created_at);
CREATE INDEX IF NOT EXISTS idx_history_created ON production_history(created_at DESC);

-- =====================================================================
-- NEXORA 2D ANIMATION STUDIO (Additive schema — preserves all existing)
-- =====================================================================

CREATE TABLE IF NOT EXISTS anim_series (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_uid TEXT NOT NULL UNIQUE,
    channel_id INTEGER,
    title TEXT NOT NULL,
    genre TEXT NOT NULL DEFAULT 'Slapstick Comedy',
    logline TEXT DEFAULT '',
    style_bible TEXT DEFAULT '',
    default_width INTEGER NOT NULL DEFAULT 1920,
    default_height INTEGER NOT NULL DEFAULT 1080,
    default_fps INTEGER NOT NULL DEFAULT 24,
    folder_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'archived')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (channel_id) REFERENCES channels(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS anim_characters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    role TEXT DEFAULT 'Lead',
    archetype TEXT DEFAULT '',
    personality TEXT DEFAULT '',
    proportions_notes TEXT DEFAULT '',
    palette_json TEXT NOT NULL DEFAULT '[]',
    consistency_notes TEXT DEFAULT '',
    front_view_path TEXT DEFAULT '',
    side_view_path TEXT DEFAULT '',
    back_view_path TEXT DEFAULT '',
    expression_sheet_path TEXT DEFAULT '',
    krita_source_path TEXT DEFAULT '',
    reusable INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (series_id) REFERENCES anim_series(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anim_character_assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id INTEGER NOT NULL,
    asset_kind TEXT NOT NULL CHECK(asset_kind IN ('front', 'side', 'back', 'expression', 'pose', 'prop', 'krita', 'reference')),
    label TEXT NOT NULL,
    file_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (character_id) REFERENCES anim_characters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anim_backgrounds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    location TEXT DEFAULT '',
    lighting_time TEXT DEFAULT 'day',
    width INTEGER NOT NULL DEFAULT 1920,
    height INTEGER NOT NULL DEFAULT 1080,
    bg_layer_path TEXT DEFAULT '',
    mg_layer_path TEXT DEFAULT '',
    fg_layer_path TEXT DEFAULT '',
    fx_layer_path TEXT DEFAULT '',
    krita_source_path TEXT DEFAULT '',
    continuity_notes TEXT DEFAULT '',
    reusable INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (series_id) REFERENCES anim_series(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anim_episodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id INTEGER NOT NULL,
    episode_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    format_type TEXT NOT NULL DEFAULT 'horizontal_episode' CHECK(format_type IN ('horizontal_episode', 'vertical_short')),
    width INTEGER NOT NULL DEFAULT 1920,
    height INTEGER NOT NULL DEFAULT 1080,
    animation_fps INTEGER NOT NULL DEFAULT 24,
    export_fps INTEGER NOT NULL DEFAULT 24,
    synopsis TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planning' CHECK(status IN ('planning', 'storyboard', 'animation', 'audio', 'rendering', 'awaiting_approval', 'approved', 'changes_requested')),
    folder_path TEXT NOT NULL,
    latest_render_path TEXT DEFAULT '',
    approved_render_id INTEGER,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(series_id, episode_number),
    FOREIGN KEY (series_id) REFERENCES anim_series(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anim_episode_characters (
    episode_id INTEGER NOT NULL,
    character_id INTEGER NOT NULL,
    episode_role TEXT DEFAULT '',
    continuity_notes TEXT DEFAULT '',
    PRIMARY KEY (episode_id, character_id),
    FOREIGN KEY (episode_id) REFERENCES anim_episodes(id) ON DELETE CASCADE,
    FOREIGN KEY (character_id) REFERENCES anim_characters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anim_scenes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id INTEGER NOT NULL,
    scene_number INTEGER NOT NULL,
    shot_number TEXT NOT NULL DEFAULT '1A',
    title TEXT NOT NULL,
    camera_angle TEXT NOT NULL DEFAULT 'wide_shot',
    camera_move TEXT NOT NULL DEFAULT 'static',
    action_description TEXT DEFAULT '',
    comedy_beat TEXT DEFAULT '',
    dialogue TEXT DEFAULT '',
    sound_cues TEXT DEFAULT '',
    duration_frames INTEGER NOT NULL DEFAULT 72,
    fps INTEGER NOT NULL DEFAULT 24,
    background_id INTEGER,
    storyboard_image_path TEXT DEFAULT '',
    sequence_dir TEXT DEFAULT '',
    opentoonz_scene_path TEXT DEFAULT '',
    krita_file_path TEXT DEFAULT '',
    blender_fx_script_path TEXT DEFAULT '',
    stage TEXT NOT NULL DEFAULT 'storyboard' CHECK(stage IN ('storyboard', 'layout', 'rough_keys', 'inbetweens', 'cleanup_color', 'composited', 'approved')),
    render_cache_path TEXT DEFAULT '',
    render_cache_hash TEXT DEFAULT '',
    last_rendered_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (episode_id) REFERENCES anim_episodes(id) ON DELETE CASCADE,
    FOREIGN KEY (background_id) REFERENCES anim_backgrounds(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS anim_scene_characters (
    scene_id INTEGER NOT NULL,
    character_id INTEGER NOT NULL,
    expression TEXT DEFAULT 'neutral',
    action_note TEXT DEFAULT '',
    PRIMARY KEY (scene_id, character_id),
    FOREIGN KEY (scene_id) REFERENCES anim_scenes(id) ON DELETE CASCADE,
    FOREIGN KEY (character_id) REFERENCES anim_characters(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS anim_cycles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id INTEGER NOT NULL,
    character_id INTEGER,
    scene_id INTEGER,
    name TEXT NOT NULL,
    cycle_type TEXT NOT NULL DEFAULT 'walk',
    exposure TEXT NOT NULL DEFAULT 'on_2s' CHECK(exposure IN ('on_1s', 'on_2s', 'on_3s')),
    fps INTEGER NOT NULL DEFAULT 24,
    total_frames INTEGER NOT NULL DEFAULT 16,
    keyframes_json TEXT NOT NULL DEFAULT '[]',
    inbetween_count INTEGER NOT NULL DEFAULT 0,
    opentoonz_level_path TEXT DEFAULT '',
    sequence_dir TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned', 'rough', 'inbetweens', 'cleanup', 'done')),
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (series_id) REFERENCES anim_series(id) ON DELETE CASCADE,
    FOREIGN KEY (character_id) REFERENCES anim_characters(id) ON DELETE SET NULL,
    FOREIGN KEY (scene_id) REFERENCES anim_scenes(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS anim_lipsync_cues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scene_id INTEGER NOT NULL,
    character_id INTEGER,
    frame_start INTEGER NOT NULL,
    frame_end INTEGER NOT NULL,
    mouth_shape TEXT NOT NULL DEFAULT 'REST',
    syllable TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (scene_id) REFERENCES anim_scenes(id) ON DELETE CASCADE,
    FOREIGN KEY (character_id) REFERENCES anim_characters(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS anim_audio_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id INTEGER NOT NULL,
    scene_id INTEGER,
    category TEXT NOT NULL CHECK(category IN ('dialogue', 'footsteps', 'impact', 'cartoon_sfx', 'music', 'ambience')),
    label TEXT NOT NULL,
    file_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    start_frame INTEGER NOT NULL DEFAULT 0,
    duration_sec REAL NOT NULL DEFAULT 0.0,
    volume REAL NOT NULL DEFAULT 1.0,
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (episode_id) REFERENCES anim_episodes(id) ON DELETE CASCADE,
    FOREIGN KEY (scene_id) REFERENCES anim_scenes(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS anim_renders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id INTEGER NOT NULL,
    scene_id INTEGER,
    render_scope TEXT NOT NULL CHECK(render_scope IN ('scene', 'episode')),
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    export_fps INTEGER NOT NULL,
    cache_hash TEXT DEFAULT '',
    cached_hit INTEGER NOT NULL DEFAULT 0,
    output_path TEXT NOT NULL,
    thumbnail_path TEXT DEFAULT '',
    duration_sec REAL DEFAULT 0.0,
    file_size_bytes INTEGER DEFAULT 0,
    elapsed_sec REAL DEFAULT 0.0,
    qc_summary TEXT DEFAULT '',
    approval_status TEXT NOT NULL DEFAULT 'pending' CHECK(approval_status IN ('pending', 'approved', 'changes_requested', 'rejected')),
    reviewer TEXT DEFAULT '',
    review_notes TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (episode_id) REFERENCES anim_episodes(id) ON DELETE CASCADE,
    FOREIGN KEY (scene_id) REFERENCES anim_scenes(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS anim_backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id INTEGER NOT NULL,
    episode_id INTEGER,
    label TEXT NOT NULL,
    backup_zip_path TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (series_id) REFERENCES anim_series(id) ON DELETE CASCADE,
    FOREIGN KEY (episode_id) REFERENCES anim_episodes(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_anim_episodes_series ON anim_episodes(series_id, episode_number);
CREATE INDEX IF NOT EXISTS idx_anim_scenes_episode ON anim_scenes(episode_id, scene_number);
CREATE INDEX IF NOT EXISTS idx_anim_audio_episode ON anim_audio_tracks(episode_id, start_frame);
CREATE INDEX IF NOT EXISTS idx_anim_lipsync_scene ON anim_lipsync_cues(scene_id, frame_start);
"""

DEFAULT_SETTINGS = {
    "ollama_url": DEFAULT_OLLAMA_URL,
    "ollama_model": DEFAULT_OLLAMA_MODEL,
    "blender_bin": DEFAULT_BLENDER_BIN,
    "opentoonz_bin": "opentoonz",
    "krita_bin": "krita",
    "ffmpeg_threads": str(DEFAULT_FFMPEG_THREADS),
    "default_x264_preset": DEFAULT_X264_PRESET,
    "default_crf": str(DEFAULT_CRF),
    "default_target_lufs": str(DEFAULT_TARGET_LUFS),
    "max_ram_profile": "16gb_cpu_only",
    "auto_publish_enabled": "false",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DB_PATH
    if not db_path:
        ensure_base_dirs()
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def db_session(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> Path:
    target = Path(db_path) if db_path else DB_PATH
    with db_session(target) as conn:
        conn.executescript(SCHEMA_SQL)
        now = utc_now()
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (key, value, now),
            )
    return target


def get_setting(key: str, default: str = "", db_path: Optional[Path] = None) -> str:
    with db_session(db_path) as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str, db_path: Optional[Path] = None) -> None:
    if key == "auto_publish_enabled":
        value = "false"
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, str(value), utc_now()),
        )


def log_history(
    module: str,
    action: str,
    details: str = "",
    channel_id: Optional[int] = None,
    project_id: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> None:
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO production_history (channel_id, project_id, module, action, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (channel_id, project_id, module, action, details[:2000], utc_now()),
        )


def list_history(
    channel_id: Optional[int] = None,
    project_id: Optional[int] = None,
    module: Optional[str] = None,
    limit: int = 150,
    db_path: Optional[Path] = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if channel_id is not None:
        clauses.append("h.channel_id = ?")
        params.append(channel_id)
    if project_id is not None:
        clauses.append("h.project_id = ?")
        params.append(project_id)
    if module:
        clauses.append("h.module = ?")
        params.append(module)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    sql = f"""
        SELECT h.*, c.name AS channel_name, p.title AS project_title
        FROM production_history h
        LEFT JOIN channels c ON c.id = h.channel_id
        LEFT JOIN projects p ON p.id = h.project_id
        {where}
        ORDER BY h.id DESC
        LIMIT ?
    """
    with db_session(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)
