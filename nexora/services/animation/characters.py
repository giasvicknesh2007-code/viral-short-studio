"""Character Studio: original 2D character creation, turnaround views, expression sheets, palettes & library."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

from nexora.config import find_default_font
from nexora.db import db_session, log_history, utc_now
from nexora.services.animation.series import get_series
from nexora.services.animation.storage import ensure_character_dirs
from nexora.storage import save_bytes_nondestructive, slugify

VIEW_SLOT_MAP = {
    "front": ("front_view_path", "views"),
    "side": ("side_view_path", "views"),
    "back": ("back_view_path", "views"),
    "expression": ("expression_sheet_path", "expressions"),
    "krita": ("krita_source_path", "krita"),
}


def create_character(
    series_id: int,
    name: str,
    role: str = "Lead",
    archetype: str = "",
    personality: str = "",
    proportions_notes: str = "",
    palette: Optional[list[dict[str, str]]] = None,
    consistency_notes: str = "",
    reusable: bool = True,
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Character name is required.")
    series = get_series(series_id, db_path=db_path)
    if not series:
        raise ValueError("Animation series not found.")
    ensure_character_dirs(series["folder_path"], clean_name)
    now = utc_now()
    pal = palette if palette else [
        {"name": "Primary Body", "hex": "#6366F1"},
        {"name": "Secondary Accent", "hex": "#22D3EE"},
        {"name": "Highlight", "hex": "#F59E0B"},
        {"name": "Outline Ink", "hex": "#111827"},
    ]
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_characters (
                series_id, name, role, archetype, personality, proportions_notes,
                palette_json, consistency_notes, reusable, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(series_id),
                clean_name,
                role.strip(),
                archetype.strip(),
                personality.strip(),
                proportions_notes.strip(),
                json.dumps(pal, ensure_ascii=False),
                consistency_notes.strip(),
                1 if reusable else 0,
                now,
                now,
            ),
        )
        cid = int(cur.lastrowid)
    log_history("character_studio", "character_created", f"Created original character '{clean_name}'", channel_id=series.get("channel_id"), db_path=db_path)
    return get_character(cid, db_path=db_path)  # type: ignore[return-value]


def get_character(character_id: int, db_path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT c.*, s.title AS series_title, s.folder_path AS series_folder
            FROM anim_characters c
            JOIN anim_series s ON s.id = c.series_id
            WHERE c.id = ?
            """,
            (int(character_id),),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    try:
        item["palette"] = json.loads(item["palette_json"])
    except Exception:
        item["palette"] = []
    return item


def list_characters(series_id: Optional[int] = None, reusable_only: bool = False, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if series_id is not None:
        clauses.append("c.series_id = ?")
        params.append(int(series_id))
    if reusable_only:
        clauses.append("c.reusable = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT c.*, s.title AS series_title,
               (SELECT COUNT(*) FROM anim_character_assets ca WHERE ca.character_id = c.id) AS asset_count
        FROM anim_characters c
        JOIN anim_series s ON s.id = c.series_id
        {where}
        ORDER BY c.id DESC
    """
    with db_session(db_path) as conn:
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    for item in rows:
        try:
            item["palette"] = json.loads(item["palette_json"])
        except Exception:
            item["palette"] = []
    return rows


def update_character(character_id: int, db_path: Optional[Path] = None, **fields: Any) -> dict[str, Any]:
    allowed = {"name", "role", "archetype", "personality", "proportions_notes", "consistency_notes", "reusable"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if "palette" in fields and isinstance(fields["palette"], list):
        updates["palette_json"] = json.dumps(fields["palette"], ensure_ascii=False)
    if not updates:
        return get_character(character_id, db_path=db_path) or {}
    updates["updated_at"] = utc_now()
    clause = ", ".join(f"{k} = ?" for k in updates)
    with db_session(db_path) as conn:
        conn.execute(f"UPDATE anim_characters SET {clause} WHERE id = ?", [*updates.values(), int(character_id)])
    return get_character(character_id, db_path=db_path) or {}


def save_character_asset(
    character_id: int,
    asset_kind: str,
    filename: str,
    data: bytes,
    label: str = "",
    notes: str = "",
    db_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Save character drawing, turnaround view, expression sheet, or Krita .kra non-destructively."""
    valid_kinds = ("front", "side", "back", "expression", "pose", "prop", "krita", "reference")
    if asset_kind not in valid_kinds:
        raise ValueError(f"Unsupported asset_kind: {asset_kind}")
    if not data:
        raise ValueError("Empty asset file.")
    ch = get_character(character_id, db_path=db_path)
    if not ch:
        raise ValueError("Character not found.")

    char_dir = ensure_character_dirs(ch["series_folder"], ch["name"])
    subdir_map = {
        "front": "views",
        "side": "views",
        "back": "views",
        "expression": "expressions",
        "pose": "poses",
        "prop": "props",
        "krita": "krita",
        "reference": "refs",
    }
    target_dir = char_dir / subdir_map[asset_kind]
    saved_path, digest, _dedup = save_bytes_nondestructive(target_dir, f"{asset_kind}_{filename}", data)
    now = utc_now()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO anim_character_assets (character_id, asset_kind, label, file_path, sha256, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (int(character_id), asset_kind, (label or asset_kind.title()).strip(), str(saved_path), digest, notes.strip(), now),
        )
        aid = int(cur.lastrowid)
        if asset_kind in VIEW_SLOT_MAP:
            col = VIEW_SLOT_MAP[asset_kind][0]
            conn.execute(f"UPDATE anim_characters SET {col} = ?, updated_at = ? WHERE id = ?", (str(saved_path), now, int(character_id)))
        row = conn.execute("SELECT * FROM anim_character_assets WHERE id = ?", (aid,)).fetchone()
    log_history("character_studio", "character_asset_saved", f"Saved {asset_kind} asset for '{ch['name']}'", db_path=db_path)
    return dict(row)


def list_character_assets(character_id: int, db_path: Optional[Path] = None) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM anim_character_assets WHERE character_id = ? ORDER BY id DESC", (int(character_id),)).fetchall()]
    for r in rows:
        r["exists_on_disk"] = Path(r["file_path"]).exists()
    return rows


def generate_turnaround_sheet_guide(character_id: int, width: int = 1920, height: int = 1080, db_path: Optional[Path] = None) -> dict[str, Any]:
    """Generate a clean Krita/OpenToonz-ready turnaround & colour palette model sheet PNG."""
    ch = get_character(character_id, db_path=db_path)
    if not ch:
        raise ValueError("Character not found.")
    img = Image.new("RGB", (width, height), "#F8FAFC")
    draw = ImageDraw.Draw(img)
    font_path = find_default_font()
    f_title = ImageFont.truetype(font_path, 40) if font_path else ImageFont.load_default()
    f_sub = ImageFont.truetype(font_path, 24) if font_path else ImageFont.load_default()

    palette = ch.get("palette") or []
    primary = palette[0]["hex"] if palette else "#6366F1"
    ink = "#111827"

    # Header bar
    draw.rectangle([0, 0, width, 96], fill="#0F172A")
    draw.text((40, 26), f"MODEL SHEET — {ch['name'].upper()} ({ch['role']})", fill="#F8FAFC", font=f_title)

    # Head-height proportion guide lines
    top_y, bot_y = 170, 820
    for i in range(6):
        y = int(top_y + i * (bot_y - top_y) / 5)
        draw.line([(40, y), (width - 40, y)], fill="#CBD5E1", width=2)
        draw.text((45, y - 24), f"{5 - i}H", fill="#64748B", font=f_sub)

    # Three turnaround guide panels: Front / Side / Back
    labels = ["FRONT VIEW", "SIDE PROFILE", "BACK VIEW"]
    panel_w = (width - 180) // 3
    for idx, lbl in enumerate(labels):
        x0 = 90 + idx * panel_w
        cx = x0 + panel_w // 2
        draw.rectangle([x0 + 18, top_y - 45, x0 + panel_w - 18, bot_y + 30], outline="#94A3B8", width=3)
        draw.text((cx - 80, bot_y + 42), lbl, fill="#0F172A", font=f_sub)
        # Simple cartoon proportion silhouette guide (head + torso + limbs)
        draw.ellipse([cx - 85, top_y + 30, cx + 85, top_y + 200], fill=primary, outline=ink, width=5)
        if idx == 0:
            draw.ellipse([cx - 38, top_y + 88, cx - 10, top_y + 124], fill="#FFFFFF", outline=ink, width=3)
            draw.ellipse([cx + 10, top_y + 88, cx + 38, top_y + 124], fill="#FFFFFF", outline=ink, width=3)
            draw.ellipse([cx - 26, top_y + 100, cx - 14, top_y + 114], fill=ink)
            draw.ellipse([cx + 14, top_y + 100, cx + 26, top_y + 114], fill=ink)
            draw.arc([cx - 32, top_y + 132, cx + 32, top_y + 170], start=10, end=170, fill=ink, width=4)
        elif idx == 1:
            draw.ellipse([cx + 18, top_y + 88, cx + 48, top_y + 124], fill="#FFFFFF", outline=ink, width=3)
            draw.ellipse([cx + 30, top_y + 100, cx + 42, top_y + 114], fill=ink)
        draw.rounded_rectangle([cx - 70, top_y + 205, cx + 70, top_y + 470], radius=32, fill=primary, outline=ink, width=5)
        draw.line([(cx - 32, top_y + 470), (cx - 42, bot_y - 10)], fill=ink, width=10)
        draw.line([(cx + 32, top_y + 470), (cx + 42, bot_y - 10)], fill=ink, width=10)

    # Colour palette strip
    py = 910
    draw.text((90, py), "COLOUR PALETTE:", fill="#0F172A", font=f_sub)
    sx = 340
    for sw in palette[:6]:
        hx = sw.get("hex", "#6366F1")
        draw.rectangle([sx, py - 8, sx + 74, py + 44], fill=hx, outline=ink, width=3)
        draw.text((sx + 84, py - 4), f"{sw.get('name', 'Color')}", fill="#0F172A", font=f_sub)
        draw.text((sx + 84, py + 24), hx, fill="#475569", font=f_sub)
        sx += 250

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return save_character_asset(
        character_id=character_id,
        asset_kind="front",
        filename=f"{slugify(ch['name'])}_model_sheet.png",
        data=buf.getvalue(),
        label="Turnaround Model Sheet Guide",
        notes="Starter proportion & colour palette sheet ready to refine in Krita.",
        db_path=db_path,
    )
