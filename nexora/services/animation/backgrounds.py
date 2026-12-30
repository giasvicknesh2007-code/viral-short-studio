"""Background Studio: reusable multi-layer cartoon backgrounds (BG / MG / FG / FX) and continuity."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

from nexora.config import find_default_font
from nexora.db import db_session, log_history, utc_now
from nexora.services.animation.series import get_series
from nexora.services.animation.storage import ensure_background_dirs
from nexora.storage import save_bytes_nondestructive, slugify

BG_LAYER_SLOTS = {
    "bg": "bg_layer_path",
    "mg": "mg_layer_path",
    "fg": "fg_layer_path",
    "fx": "fx_layer_path",
    "krita": "krita_source_path",
}


def create_background(
    series_id: int,
    name: str,
    location: str = "",
    lighting_time: str = "day",
    width: int = 1920,
    height: int = 1080,
    continuity_notes: str = "",
    reusable: bool = True,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Background name is required.")
    series = get_series(series_id, db_path=db_path)
    if not series:
        raise ValueError("Animation series not found.")
    ensure_background_dirs(series["folder_path"], clean_name)
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_backgrounds (
                series_id, name, location, lighting_time, width, height,
                continuity_notes, reusable, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (int(series_id), clean_name, location.strip(), lighting_time.strip(), int(width), int(height), continuity_notes.strip(), 1 if reusable else 0, now, now),
        )
        bid = int(cur.lastrowid)
    log_history("background_studio", "background_created", f"Created reusable background '{clean_name}'", channel_id=series.get("channel_id"), db_path=db_path)
    return get_background(bid, db_path=db_path)  # type: ignore[return-value]


def get_background(bg_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT b.*, s.title AS series_title, s.folder_path AS series_folder
            FROM anim_backgrounds b
            JOIN anim_series s ON s.id = b.series_id
            WHERE b.id = ?
            """,
            (int(bg_id),),
        ).fetchone()
        return dict(row) if row else None


def list_backgrounds(series_id: Optional[int] = None, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    where = "WHERE b.series_id = ?" if series_id is not None else ""
    params = (int(series_id),) if series_id is not None else ()
    sql = f"SELECT b.*, s.title AS series_title FROM anim_backgrounds b JOIN anim_series s ON s.id = b.series_id {where} ORDER BY b.id DESC"
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def save_background_layer(
    bg_id: int,
    layer: str,
    filename: str,
    data: bytes,
    db_path: Optional[Path] = None,
) -> Path:
    if layer not in BG_LAYER_SLOTS:
        raise ValueError(f"Unsupported layer '{layer}'. Choose from {list(BG_LAYER_SLOTS)}")
    bg = get_background(bg_id, db_path=db_path)
    if not bg:
        raise ValueError("Background not found.")
    bg_dir = ensure_background_dirs(bg["series_folder"], bg["name"])
    target = bg_dir / ("krita" if layer == "krita" else "layers")
    saved_path, _digest, _dedup = save_bytes_nondestructive(target, f"{layer}_{filename}", data)
    col = BG_LAYER_SLOTS[layer]
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE anim_backgrounds SET {col} = ?, updated_at = ? WHERE id = ?", (str(saved_path), utc_now(), int(bg_id)))
    log_history("background_studio", "layer_saved", f"Saved {layer.upper()} layer for '{bg['name']}'", db_path=db_path)
    return saved_path


def generate_layered_background_starter(
    bg_id: int,
    sky_color: str = "#1E3A5F",
    mid_color: str = "#2F5233",
    fg_color: str = "#0F172A",
    db_path: Optional[Path] = None,
) -> dict[str, str]:
    """Generate separate BG, MG, and transparent FG PNG layers ready for Krita & FFmpeg compositing."""
    bg = get_background(bg_id, db_path=db_path)
    if not bg:
        raise ValueError("Background not found.")
    w, h = int(bg["width"]), int(bg["height"])
    font_path = find_default_font()
    font = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()

    # 1. Far Background Layer (opaque sky/floor)
    bg_img = Image.new("RGBA", (w, h), sky_color)
    d_bg = ImageDraw.Draw(bg_img)
    d_bg.rectangle([0, int(h * 0.68), w, h], fill="#D9C39E")
    d_bg.ellipse([int(w * 0.72), int(h * 0.12), int(w * 0.86), int(h * 0.12) + int(w * 0.14)], fill="#FEF3C7")
    d_bg.text((32, 24), f"BG: {bg['name']} ({bg['lighting_time']})", fill="#E2E8F0", font=font)
    b1 = io.BytesIO()
    bg_img.save(b1, format="PNG")
    p_bg = save_background_layer(bg_id, "bg", f"{slugify(bg['name'])}_bg.png", b1.getvalue(), db_path=db_path)

    # 2. Midground Layer (transparent with props/walls)
    mg_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d_mg = ImageDraw.Draw(mg_img)
    d_mg.rectangle([int(w * 0.08), int(h * 0.42), int(w * 0.28), int(h * 0.72)], fill=mid_color, outline="#0B0F1A", width=5)
    d_mg.rectangle([int(w * 0.66), int(h * 0.36), int(w * 0.90), int(h * 0.72)], fill=mid_color, outline="#0B0F1A", width=5)
    b2 = io.BytesIO()
    mg_img.save(b2, format="PNG")
    p_mg = save_background_layer(bg_id, "mg", f"{slugify(bg['name'])}_mg.png", b2.getvalue(), db_path=db_path)

    # 3. Foreground Layer (transparent frame silhouette)
    fg_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d_fg = ImageDraw.Draw(fg_img)
    d_fg.polygon([(0, h), (0, int(h * 0.78)), (int(w * 0.14), h)], fill=fg_color)
    d_fg.polygon([(w, h), (w, int(h * 0.76)), (int(w * 0.85), h)], fill=fg_color)
    b3 = io.BytesIO()
    fg_img.save(b3, format="PNG")
    p_fg = save_background_layer(bg_id, "fg", f"{slugify(bg['name'])}_fg.png", b3.getvalue(), db_path=db_path)

    return {"bg": str(p_bg), "mg": str(p_mg), "fg": str(p_fg)}
