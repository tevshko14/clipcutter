"""ClipCutter Motion Graphics Director & Local Remotion Renderer.

Turns a Pre-Vetted Rough Cut transcript (exact kept units + word timestamps) into
brand-matched Royal Navy (#050B2F) & Brushed Gold (#E3AD5B) animated motion graphics
rendered 100% locally via Remotion on Apple Silicon, placed non-destructively on V3
in DaVinci Resolve alongside optional royalty-free background music on A3.

Zero extra pip dependencies: uses stdlib urllib for Gemini/OpenAI/Anthropic APIs
and Yahoo Finance real historical price curves.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import queue
import re
import shutil
import signal
import struct
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collections import Counter
from typing import Any, Callable, Iterable, Optional

import cc_factlock as factlock
import cc_figures as figures
import cc_labels as labels
import cc_layout as layout
import cc_own_words as own_words
from cc_config import (
    APP_DIR,
    is_default_motion_style,
    load_config,
    motion_style_signature,
    normalize_motion_style,
)
from cc_log import log
from cc_motion_registry import (
    DEFAULT_SPECIALTY_CAPS,
    OVERLAY_TEMPLATES,
    TALK_ALONG,
    TEMPLATE_BY_ID,
    TEMPLATE_CATEGORIES,
    TEMPLATE_LABELS,
    TEMPLATE_REGISTRY,
    VALID_TEMPLATES,
    build_prompt_template_catalog,
    get_disabled_templates,
    get_effective_template_caps,
    get_template_catalog,
    max_seconds,
)

MOTION_AUDIO_DIR = APP_DIR / "motion_audio"
MOTION_MUSIC_DIR = MOTION_AUDIO_DIR / "music"
MOTION_ASSETS_DIR = APP_DIR / "motion_assets"

MOTION_EXTEND_HANDLE_SEC = 10.0
# These never stand still (money flows, a pin pulses), and neither does a slide's background, so a still frame after them looks like a freeze.
# Their extra seconds are animated.
ALWAYS_MOVING = {"money_flow", "geo_map_story"}


# How a graphic is drawn, apart from what it says. Part of the render hash.
LOOK_KEYS = ("look", "logos", "backdrop")


def _moving_tail_sec(cue: dict) -> float:
    moving = cue.get("backdrop") or (cue.get("template") in ALWAYS_MOVING and (cue.get("look") == "clean" or cue.get("template") == "money_flow"))
    return MOTION_EXTEND_HANDLE_SEC if moving else 0.0

PHASE3_VALID_MODES = ("frame_gold", "upgrade_motion", "keep_raw", "skip")

_SCREENSHOT_HINTS = (
    "fiscal", "screenshot", "screen shot", "screen_shot", "cleanshot",
    "chart", "graph", "sec", "10-k", "10-q", "10k", "10q", "filing",
    "tweet", "twitter", "reddit", "yahoo", "finviz", "tradingview",
    "bloomberg", "reuters", "cnbc", "table", "earnings", "valuation",
    "revenue", "margin", "capex", "cashflow", "balance", "income",
    "multiple", "pe_", "ev_", "img_", "capture", "press", "transcript",
)


_EDITOR_NOTE_HINTS = (
    "user-supplied", "user supplied", "sourcebook", "scribd", "replace with",
    "newswire capture", "wsj capture", "linked in", "distinguish ",
    "optional reference", "visual aid", "insert ", "screenshot of",
    "supplied ", "replacement", "return to camera", "if available", "not live", "illustrative",
    "full frame", "aspect ratio", "timeline based on", "source capture", "verified ", "complement with",
)

_GENERIC_FILENAME_RE = re.compile(
    r"^(?:img|image|screenshot|screen[\s_]?shot|cleanshot|capture|clip|photo|pic|untitled|slide|asset)[\s_\-\d]*$",
    re.I,
)


def _smart_truncate(text: str, max_len: int = 64) -> str:
    """Truncate text cleanly on a word boundary (never mid-word)."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut + "…") if cut else s[: max_len - 1] + "…"


def _is_editor_note(note: str) -> bool:
    low = (note or "").strip().lower()
    if not low or low in ("optional reference", "visual aid", "slide"):
        return True
    return any(h in low for h in _EDITOR_NOTE_HINTS)


def _infer_source_pill(filename: str, note: str) -> str:
    """Infer clean neutral pill for Phase 3 filings/reports, NEVER hardcoding third-party chart tools like Fiscal.ai."""
    blob = f"{filename} {note}".lower()
    if any(k in blob for k in ("10-k", "10-q", "10k", "10q", "sec", "filing")):
        return "FILING EXHIBIT"
    if any(k in blob for k in ("transcript", "hearing", "testimony")):
        return "TRANSCRIPT EXHIBIT"
    if any(k in blob for k in ("wsj", "bloomberg", "reuters", "cnbc", "newswire", "tweet", "twitter", "reddit", "x.com", "news", "press", "headline")):
        return "MARKET REPORT"
    return ""


def _clean_exhibit_caption(filename: str, note: str, cue_text: str) -> str:
    """Derive a clean viewer-facing headline (never printing internal editor instructions on screen)."""
    stem = Path(filename or "").stem
    stem = re.sub(r"^\d+[a-z]?[\s_\-]+", "", stem)  # "15b_NVIDIA_Relationship"
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    is_meaningful_stem = bool(stem and len(stem) >= 4 and not _GENERIC_FILENAME_RE.match(stem))

    n = (note or "").strip()
    # Notes are written for the editor ("Original 10Q, page 39."); the filename is the viewer's title.
    if is_meaningful_stem:
        return _smart_truncate(stem, 64)
    if n and not _is_editor_note(n):
        n_clean = re.sub(r"^(?:replace\s+with|use|show)\s+", "", n, flags=re.I).strip()
        if len(n_clean) >= 5:
            return _smart_truncate(n_clean, 64)
    ct = (cue_text or "").strip()
    if ct:
        return _smart_truncate(ct, 64)
    return "Key Visual Exhibit"


def classify_phase3_placements(
    placements: list[dict],
    existing_modes: Optional[dict] = None,
) -> tuple[list[dict], dict]:
    """Classify Phase 3 folder visuals into Real Data Screenshots vs. ChatGPT Generic Slides.

    Returns (items_for_ui, resolved_modes_map) where each item has:
      placement_id, filename, file_path, start_sec, end_sec, duration_sec,
      detected_kind ('screenshot' | 'chatgpt_slide'), mode ('frame_gold' | 'upgrade_motion' | 'keep_raw' | 'skip'),
      source_pill, caption, ticker, note, enabled.
    """
    modes_in = existing_modes if isinstance(existing_modes, dict) else {}
    resolved_modes: dict[str, str] = {}
    items: list[dict] = []

    for pl in (placements or []):
        if not isinstance(pl, dict):
            continue
        kind = (pl.get("kind") or "").strip().lower()
        if kind in ("title_card", "title_slide", "motion_graphic", "subscribe_page"):
            continue
        fp = (pl.get("file_path") or "").strip()
        if not fp or not os.path.isfile(fp):
            continue
        pid = str(pl.get("id") or "")
        if not pid:
            continue
        fname = pl.get("filename") or Path(fp).name
        note = (pl.get("note") or "").strip()
        cue_text = (pl.get("cue_text") or "").strip()
        blob = f"{fname} {note}".lower()
        w = int(pl.get("width") or 1920)
        h = int(pl.get("height") or 1080)
        aspect = (w / h) if h > 0 else (16.0 / 9.0)
        is_numbered_slide = bool(re.match(r"^(?:\d{2}[_\-]|slide[_\-\s]?\d|asset[_\-\s]?\d)", fname.lower()))
        has_screenshot_hint = any(k in blob for k in _SCREENSHOT_HINTS)
        non_slide_aspect = abs(aspect - (16.0 / 9.0)) > 0.14

        # Real screenshots / Fiscal charts / SEC tables -> 'screenshot' (default: Royal Gold Frame)
        # Numbered 16:9 ChatGPT concept slides without screenshot/data hints -> 'chatgpt_slide' (default: Upgrade to Motion)
        if has_screenshot_hint or non_slide_aspect or not is_numbered_slide:
            detected_kind = "screenshot"
            default_mode = "frame_gold" if pl.get("enabled", True) else "skip"
        else:
            detected_kind = "chatgpt_slide"
            default_mode = "upgrade_motion" if pl.get("enabled", True) else "skip"

        mode = modes_in.get(pid)
        if mode not in PHASE3_VALID_MODES:
            mode = default_mode
        resolved_modes[pid] = mode

        tks = pl.get("tickers") or []
        ticker = str(tks[0]).upper() if tks else ""
        s_sec = float(pl.get("start_sec") or 0.0)
        e_sec = float(pl.get("end_sec") or 0.0)
        dur = max(0.0, round(e_sec - s_sec, 2))
        items.append({
            "placement_id": pid,
            "filename": fname,
            "file_path": fp,
            "start_sec": round(s_sec, 2),
            "end_sec": round(e_sec, 2),
            "duration_sec": dur,
            "detected_kind": detected_kind,
            "mode": mode,
            "source_pill": _infer_source_pill(fname, note),
            "caption": _clean_exhibit_caption(fname, note, cue_text),
            "ticker": ticker,
            "note": note,
            "cue_text": cue_text,
            "enabled": bool(pl.get("enabled", True)),
        })

    return items, resolved_modes


def fix_exhibit_headlines(cues: list[dict], phase3_items: list[dict]) -> int:
    """Replace editor notes that older plans put on screen as exhibit headlines. Titles Tevis typed stay."""
    items = {str(it["placement_id"]): it for it in (phase3_items or [])}
    fixed = 0
    for c in cues or []:
        it = items.get(str(c.get("source_placement_id") or ""))
        head = str((c.get("props") or {}).get("headline") or "").rstrip("…").strip()
        if not it or len(head) < 5 or head == it["caption"] or head not in str(it.get("note") or ""):
            continue
        if c.get("label") == c["props"]["headline"]:
            c["label"] = it["caption"]
        c["props"] = {**c["props"], "headline": it["caption"]}
        c["status"] = "planned"
        fixed += 1
    return fixed


_SCRIPT_NOTE_RE = re.compile(r"^\s*(?:source\s*:\s*)?(?:per\s+)?(?:the\s+)?approved\s+script\s*(?:[:\-–—·]\s*|$)", re.I)
_MINUS_RE = re.compile(r"^\s*[-−–]\s*[$€£]?\d")
PRICE_TEMPLATES = ("stock_price_trace", "stock_drawdown_chart", "catalyst_chart", "pip_chart_frame")


def _drop_script_notes(obj: Any) -> Any:
    """Remove "Approved Script:" from on-screen wording. It cites the script to the editor, not to viewers."""
    if isinstance(obj, str):
        return _SCRIPT_NOTE_RE.sub("", obj)
    if isinstance(obj, list):
        return [_drop_script_notes(x) for x in obj]
    if isinstance(obj, dict):
        return {k: (v if k in _DATA_PROP_KEYS else _drop_script_notes(v)) for k, v in obj.items()}
    return obj


def _repair_price_dates(dates: Any) -> Any:
    """Undo an old year rewrite. Prices run oldest to newest, so a date after the next one has the wrong year."""
    if not isinstance(dates, list) or len(dates) < 2:
        return dates
    out = [str(d) for d in dates]
    if not all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for d in out):
        return dates
    for i in range(len(out) - 2, -1, -1):
        while out[i] > out[i + 1]:
            out[i] = f"{int(out[i][:4]) - 1}{out[i][4:]}"
    return out


def _design_version(cue: dict) -> int:
    """2 when this graphic uses a design whose earlier version drew it wrongly, so an old render must be redone."""
    p, tpl = cue.get("props") or {}, cue.get("template")
    if tpl in ("waterfall_bridge", "money_flow"):  # the money used to stop dead when the clip was stretched
        return 2
    if tpl == "price_math":  # labels at the same price were drawn over each other, and 11.5x was shown as 12x
        return 2
    # The title over a slide the camera moves in on used to be black on navy.
    if tpl == "media_showcase" and cue.get("look") == "clean" and (p.get("speech") or {}).get("focus") and str(p.get("headline") or "").strip():
        return 2
    # Dates used to be drawn as 2025-12-22.
    if tpl in ("stock_price_trace", "stock_drawdown_chart", "pip_chart_frame") and (p.get("priceDates") or p.get("dateLabels")):
        return 2
    if tpl == "revenue_bars":
        shown = [re.search(r"\d\s*([KMBT])\b", str(b.get("display") or ""), re.I) for b in p.get("bars") or [] if isinstance(b, dict)]
        if len({m.group(1).upper() for m in shown if m}) > 1:
            return 2
        for b in p.get("bars") or []:
            try:
                if isinstance(b, dict) and float(b.get("value") or 0) <= 0:
                    return 2
            except (TypeError, ValueError):
                continue
    if tpl == "price_vs_fundamentals" and re.search(r"\d,\d", str(p.get("gapSub") or p.get("gapTitle") or p.get("subtitle") or "")):
        return 2
    if tpl == "pip_stat_frame" and any(
        isinstance(m, dict) and m.get("highlight") and _MINUS_RE.match(str(m.get("value") or "")) for m in p.get("metrics") or []
    ):
        return 2
    return 1


def repair_cues(cues: list[dict], phase3_items: Optional[list[dict]] = None) -> int:
    """Fix saved graphics that would show a wrong date, a private note or a faulty old design. Returns how many need rendering."""
    before = {id(c): (json.dumps(c.get("props") or {}, sort_keys=True, default=str), c.get("design_v")) for c in cues or []}
    fix_exhibit_headlines(cues, phase3_items or [])
    fixed = 0
    for c in cues or []:
        props = _drop_script_notes(c.get("props") or {})
        if "priceDates" in props:
            props["priceDates"] = _repair_price_dates(props["priceDates"])
        c["props"] = props
        if _design_version(c) > 1:
            c["design_v"] = _design_version(c)
        else:
            c.pop("design_v", None)
        if (json.dumps(props, sort_keys=True, default=str), c.get("design_v")) != before[id(c)]:
            c["status"] = "planned"
            fixed += 1
    return fixed


# Designs that have a clean version (motion_engine/src/cleanDesigns.tsx): all of them.
CLEAN_TEMPLATES = frozenset(VALID_TEMPLATES)


def apply_look(cues: list[dict], only_cue_ids: Optional[Iterable[str]] = None, look: str = "") -> int:
    """Give graphics that are about to be rendered the chosen look. Returns how many changed.

    Leave out graphics that won't be rendered now: the look is part of the render hash.
    """
    look = look or str(load_config().get("motion_look") or "clean")
    wanted, changed = set(only_cue_ids or ()), 0
    for c in cues or []:
        if not c.get("enabled") or (wanted and c.get("id") not in wanted):
            continue
        clean = look == "clean" and c.get("template") in CLEAN_TEMPLATES
        if not clean and not c.get("look"):
            continue
        # The clean big number sits beside Tevis; the classic one is a full-screen card.
        overlay = c.get("template") in OVERLAY_TEMPLATES or (clean and c.get("template") == "stat_hero")
        if clean and c.get("look") == "clean" and bool(c.get("transparent")) == overlay:
            changed += _stamp_extras(c, c.get("id") in wanted)
            continue
        c.pop("look", None)
        if clean:
            c["look"] = "clean"
        c["transparent"] = overlay
        c["status"] = "planned"
        _stamp_extras(c, True)
        changed += 1
    return changed


def _stamp_extras(cue: dict, asked: bool) -> int:
    """Note the company logos and the background this graphic is drawn with. A finished graphic keeps its look unless it is the one asked for."""
    import cc_logos
    import cc_slide_frame

    if cue.get("status") == "rendered" and not asked:
        return 0
    now = {"logos": cc_logos.stamp(cue), "backdrop": cc_slide_frame.stamp(cue)}
    if all(v == (cue.get(k) or "") for k, v in now.items()):
        return 0
    for k, v in now.items():
        cue.pop(k, None)
        if v:
            cue[k] = v
    cue["status"] = "planned"
    return 1


def price_history_missing(cue: dict) -> bool:
    """True for a price chart that has no prices to draw."""
    if cue.get("template") not in PRICE_TEMPLATES:
        return False
    pts = (cue.get("props") or {}).get("pricePoints")
    return not (isinstance(pts, list) and len(pts) >= 4)


def build_hybrid_context(
    placements: list[dict],
    phase3_modes: dict,
    units: list[dict],
) -> dict:
    """Compute reserved V3 windows, ChatGPT slide upgrade briefs, and framed media_showcase cues."""
    items, resolved_modes = classify_phase3_placements(placements, phase3_modes)
    reserved_windows: list[dict] = []
    upgrade_briefs: list[dict] = []
    framed_cues: list[dict] = []

    # 1. Always reserve the Auto Title Card / Title Slide window so AI motion never overlaps it
    for pl in (placements or []):
        if (pl.get("kind") or "") in ("title_card", "title_slide", "subscribe_page") and pl.get("enabled", True):
            s = float(pl.get("start_sec") or 0.0)
            e = float(pl.get("end_sec") or 0.0)
            if e > s:
                reserved_windows.append({
                    "start_sec": round(max(0.0, s - 0.5), 2),
                    "end_sec": round(e + 0.5, 2),
                    "label": "Subscribe page" if pl.get("kind") == "subscribe_page" else "Auto Title Card",
                })

    kept_units = [u for u in (units or []) if u.get("keep")]

    def _spoken_in_window(s_t: float, e_t: float) -> str:
        parts = [
            (u.get("text") or "").strip()
            for u in kept_units
            if float(u.get("end", 0)) >= s_t - 0.5 and float(u.get("start", 0)) <= e_t + 0.5
        ]
        return " ".join(p for p in parts if p)[:280]

    for it in items:
        s = it["start_sec"]
        e = it["end_sec"]
        if e <= s + 0.4:
            continue
        mode = it["mode"]
        if mode == "skip":
            continue
        if mode in ("frame_gold", "keep_raw"):
            reserved_windows.append({
                "start_sec": s,
                "end_sec": e,
                "label": f"Phase 3 Exhibit: {it['caption']}",
            })
        if mode == "frame_gold":
            dur = max(2.5, min(16.0, round(e - s, 2)))
            e_clamped = round(s + dur, 2)
            framed_cues.append({
                "id": f"p3_{it['placement_id'][:8]}",
                "source_placement_id": it["placement_id"],
                "enabled": True,
                "template": "media_showcase",
                "template_label": TEMPLATE_LABELS["media_showcase"],
                "transparent": False,
                "has_real_prices": False,
                "label": it["caption"][:72],
                "start_sec": s,
                "end_sec": e_clamped,
                "duration_sec": dur,
                "props": {
                    "imagePath": it["file_path"],
                    "sourcePill": it["source_pill"],
                    "ticker": it["ticker"],
                    "headline": it["caption"],
                    "subline": "",
                },
                "rendered_path": "",
                "render_hash": "",
                "status": "planned",
            })
        elif mode == "upgrade_motion":
            upgrade_briefs.append({
                "placement_id": it["placement_id"],
                "start_sec": s,
                "end_sec": e,
                "filename": it["filename"],
                "caption": it["caption"],
                "note": it["note"],
                "cue_text": it["cue_text"],
                "spoken_text": _spoken_in_window(s, e),
            })

    reserved_windows.sort(key=lambda w: w["start_sec"])
    return {
        "phase3_items": items,
        "phase3_modes": resolved_modes,
        "reserved_windows": reserved_windows,
        "upgrade_briefs": upgrade_briefs,
        "framed_cues": framed_cues,
    }


def weave_cues_with_framed_phase3(
    ai_cues: list[dict],
    framed_cues: list[dict],
    previous_cues: Optional[list[dict]] = None,
) -> list[dict]:
    """Combine AI-generated cues with framed Phase 3 media_showcase cues cleanly (preserving cached renders)."""
    prev_by_pid = {
        c.get("source_placement_id"): c
        for c in (previous_cues or [])
        if c.get("source_placement_id")
    }
    merged_framed = []
    for fc in (framed_cues or []):
        prev = prev_by_pid.get(fc.get("source_placement_id"))
        fc = {**fc, **{k: prev[k] for k in LOOK_KEYS if prev and prev.get(k)}}
        if prev and prev.get("hold_still"):
            fc = {**fc, "hold_still": True}
        speech = (prev or {}).get("props", {}).get("speech")
        if speech and all(prev.get(k) == fc[k] for k in ("start_sec", "end_sec")) and prev["props"].get("imagePath") == fc["props"]["imagePath"]:
            fc = {**fc, "speech_sig": prev.get("speech_sig"), "props": {**fc["props"], "speech": speech}}
        if prev and prev.get("rendered_path") and os.path.isfile(prev["rendered_path"]) and prev.get("render_hash") == _cue_hash(fc):
            fc = {
                **fc,
                "rendered_path": prev["rendered_path"],
                "render_hash": prev["render_hash"],
                "status": "rendered",
                **{k: prev[k] for k in ("tag", "layout", "layout_ok") if prev.get(k)},
            }
        merged_framed.append(fc)

    # Preserve any user-attached custom Fiscal.ai wrappers / custom exec quotes across AI regenerations
    preserved_custom = [
        c for c in (previous_cues or [])
        if not c.get("source_placement_id") and (
            c.get("user_custom")
            or (c.get("optional_slot") and c.get("enabled") and (
                (c.get("props") or {}).get("imagePath")
                or (c.get("props") or {}).get("quote")
            ))
        )
    ]
    preserved_ids = {c.get("id") for c in preserved_custom}
    filtered_ai = [c for c in (ai_cues or []) if c.get("id") not in preserved_ids]
    combined = filtered_ai + merged_framed + preserved_custom
    combined.sort(key=lambda c: float(c.get("start_sec") or 0.0))
    return combined


def disable_overlapping_active_cues(cues: list[dict], target_cue: dict, min_overlap_sec: float = 1.5) -> int:
    """When the user attaches a Fiscal.ai chart or exec quote wrapper, disable colliding AI cues on V3."""
    ts = float(target_cue.get("start_sec") or 0.0)
    te = float(target_cue.get("end_sec") or (ts + 6.0))
    tid = target_cue.get("id")
    replaced = 0
    for c in cues:
        if c.get("id") == tid or not c.get("enabled"):
            continue
        if c.get("source_placement_id") or c.get("user_custom"):
            continue
        cs = float(c.get("start_sec") or 0.0)
        ce = float(c.get("end_sec") or cs)
        ov = min(te, ce) - max(ts, cs)
        if ov >= min_overlap_sec:
            c["enabled"] = False
            replaced += 1
    return replaced


def find_motion_engine_dir() -> Optional[Path]:
    """Locate the local Remotion motion_engine directory (repo or installed APP_DIR)."""
    candidates = [
        Path(__file__).resolve().parent / "motion_engine",
        APP_DIR / "motion_engine",
        APP_DIR / "repo" / "motion_engine",
        Path.home() / "Claude Projects" / "ClipCutter" / "motion_engine",
    ]
    for c in candidates:
        if (c / "src" / "index.ts").exists() and (c / "node_modules" / ".bin" / "remotion").exists():
            return c
    return None


def _ensure_music_bed_file(path: Path, style: str = "piano") -> None:
    """Synthesize a lush, genuinely musical, 100% royalty-free dark-ambient finance bed (75s WAV)."""
    if path.exists() and path.stat().st_size > 100_000:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    sr = 48000
    dur = 75.0
    n = int(sr * dur)

    # Warm institutional chord progressions (D minor 9 -> Bb maj7 -> F maj7 -> C sus2)
    if style == "piano":
        chords = [
            [146.83, 220.00, 261.63, 329.63, 349.23],  # Dm9
            [116.54, 174.61, 220.00, 293.66, 349.23],  # Bbmaj7
            [174.61, 220.00, 261.63, 329.63, 392.00],  # Fmaj9
            [130.81, 196.00, 261.63, 293.66, 392.00],  # Csus2
        ]
        bar_sec = 4.0
    else:
        # Midnight Institutional Pulse (A minor -> F maj7 -> C maj7 -> G6)
        chords = [
            [110.00, 164.81, 220.00, 261.63, 329.63],  # Am
            [87.31,  174.61, 220.00, 261.63, 329.63],  # Fmaj7
            [130.81, 196.00, 246.94, 329.63, 392.00],  # Cmaj7
            [98.00,  146.83, 196.00, 246.94, 329.63],  # G6
        ]
        bar_sec = 4.0

    # Precompute stereo buffers with simple lush stereo delay tail
    delay_l = int(0.375 * sr)
    delay_r = int(0.500 * sr)
    left = [0.0] * n
    right = [0.0] * n

    # Generate warm pad + gentle felt-piano arpeggio notes
    note_step = 0.50 if style == "piano" else 1.0
    total_bars = int(math.ceil(dur / bar_sec))
    for b in range(total_bars):
        t0 = b * bar_sec
        ch = chords[b % len(chords)]
        i0 = int(t0 * sr)
        i1 = min(n, int((t0 + bar_sec) * sr))
        # Warm breathing pad across the bar
        root = ch[0] * 0.5  # warm sub bass octave
        for i in range(i0, i1):
            tl = (i - i0) / sr
            t = i / sr
            bar_env = math.sin(math.pi * min(1.0, tl / bar_sec)) ** 0.45
            pulse = 0.86 + 0.14 * math.sin(2.0 * math.pi * 0.5 * t)
            pad = (
                0.36 * math.sin(2.0 * math.pi * root * t)
                + 0.20 * math.sin(2.0 * math.pi * ch[0] * t)
                + 0.16 * math.sin(2.0 * math.pi * ch[1] * t)
                + 0.14 * math.sin(2.0 * math.pi * ch[2] * t)
                + 0.10 * math.sin(2.0 * math.pi * ch[3] * t)
            ) * bar_env * pulse * 0.16
            left[i] += pad
            right[i] += pad * 0.96

        # Soft felt-piano / Rhodes plucked notes on arpeggio grid
        steps_in_bar = int(bar_sec / note_step)
        for st in range(steps_in_bar):
            nt = t0 + st * note_step
            if nt >= dur - 1.5:
                break
            freq = ch[(st + 1) % len(ch)] * (2.0 if (style == "piano" and st % 4 == 2) else 1.0)
            ni0 = int(nt * sr)
            ndur = min(n - ni0, int(2.2 * sr))
            pan_l = 0.62 if (st % 2 == 0) else 0.38
            pan_r = 1.0 - pan_l
            for j in range(ndur):
                tj = j / sr
                env = min(1.0, tj / 0.018) * math.exp(-tj * 2.4)
                # Warm Rhodes/felt-piano timbre (fundamental + soft 2nd harmonic)
                tone = (
                    0.78 * math.sin(2.0 * math.pi * freq * tj)
                    + 0.18 * math.sin(2.0 * math.pi * (freq * 2.0) * tj) * math.exp(-tj * 5.0)
                ) * env * 0.13
                left[ni0 + j] += tone * pan_l
                right[ni0 + j] += tone * pan_r

    # Add gentle stereo ping-pong delay reverb + smooth fade-in/fade-out
    out_buf = bytearray()
    for i in range(n):
        t = i / sr
        dl = right[i - delay_l] * 0.28 if i >= delay_l else 0.0
        dr = left[i - delay_r] * 0.26 if i >= delay_r else 0.0
        fi = min(1.0, t / 1.5)
        fo = min(1.0, (dur - t) / 2.5)
        g = fi * fo
        sl = max(-0.95, min(0.95, (left[i] + dl) * g))
        sr_v = max(-0.95, min(0.95, (right[i] + dr) * g))
        out_buf += struct.pack("<hh", int(sl * 32767), int(sr_v * 32767))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(out_buf))


def ensure_motion_audio_library() -> list[dict]:
    """Ensure ~/.clipcutter/motion_audio/music/ exists with clean royalty-free default beds."""
    MOTION_MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    MOTION_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        _ensure_music_bed_file(MOTION_MUSIC_DIR / "01_Royal_Ambient_Piano.wav", style="piano")
        _ensure_music_bed_file(MOTION_MUSIC_DIR / "02_Midnight_Institutional_Pulse.wav", style="pulse")
    except Exception as e:
        log.warning("Could not create default music beds: %s", e)
    return list_music_tracks()


def list_music_tracks() -> list[dict]:
    """List available license-free background music tracks in ~/.clipcutter/motion_audio/music/."""
    MOTION_MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    exts = (".wav", ".mp3", ".m4a", ".aac", ".flac")
    tracks = []
    for p in sorted(MOTION_MUSIC_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in exts:
            label = p.stem.replace("_", " ").strip()
            tracks.append({"filename": p.name, "name": label, "label": label, "path": str(p.resolve())})
    return tracks


_EXCHANGE_DISPLAY_MAP = {
    "NMS": "NASDAQ",
    "NGM": "NASDAQ",
    "NCM": "NASDAQ",
    "NAS": "NASDAQ",
    "NASDAQGS": "NASDAQ",
    "NASDAQGM": "NASDAQ",
    "NYQ": "NYSE",
    "NYS": "NYSE",
    "PCX": "NYSE ARCA",
    "ASE": "NYSE AMERICAN",
    "ARCX": "NYSE ARCA",
    "BTS": "CBOE",
    "TOR": "TSX",
    "LSE": "LSE",
}

_TIMEFRAME_TO_YF = {
    "1M": ("1mo", "1d", "%b %d"),
    "3M": ("3mo", "1d", "%b %d"),
    "6M": ("6mo", "1wk", "%b '%y"),
    "YTD": ("ytd", "1wk", "%b '%y"),
    "1Y": ("1y", "1wk", "%b '%y"),
    "5Y": ("5y", "1mo", "%Y"),
}

_COMPANY_TO_TICKER = {
    "nvidia": "NVDA",
    "nebius": "NBIS",
    "micron": "MU",
    "super micro": "SMCI",
    "supermicro": "SMCI",
    "palantir": "PLTR",
    "sofi": "SOFI",
    "tesla": "TSLA",
    "apple": "AAPL",
    "microsoft": "MSFT",
    "alphabet": "GOOGL",
    "google": "GOOGL",
    "amazon": "AMZN",
    "meta platforms": "META",
    "broadcom": "AVGO",
    "advanced micro": "AMD",
    "intel": "INTC",
    "coreweave": "CRWV",
    "robinhood": "HOOD",
    "coinbase": "COIN",
    "crowdstrike": "CRWD",
    "tsmc": "TSM",
    "taiwan semiconductor": "TSM",
    "netflix": "NFLX",
    "spotify": "SPOT",
    "oracle": "ORCL",
    "salesforce": "CRM",
    "asml": "ASML",
    "qualcomm": "QCOM",
    "shopify": "SHOP",
    "snowflake": "SNOW",
    "datadog": "DDOG",
    "cloudflare": "NET",
    "duolingo": "DUOL",
    "hims": "HIMS",
    "uber": "UBER",
    "airbnb": "ABNB",
    "berkshire": "BRK-B",
    "jpmorgan": "JPM",
    "costco": "COST",
    "walmart": "WMT",
    "eli lilly": "LLY",
    "novo nordisk": "NVO",
    "vertiv": "VRT",
    "iren": "IREN",
    "celestica": "CLS",
    "ast spacemobile": "ASTS",
    "rocket lab": "RKLB",
}

_NON_TICKER_WORDS = {
    "AI", "CEO", "CFO", "COO", "CTO", "SEC", "IPO", "EPS", "GDP", "CPI", "FED",
    "ETF", "USA", "USD", "YOY", "QOQ", "FCF", "ROI", "ROE", "PE", "EV", "PS",
    "PB", "GAAP", "WSJ", "CNBC", "GPU", "CPU", "LLM", "API", "AWS", "GCP",
    "ARR", "MRR", "TAM", "SAM", "SOM", "YTD", "ATH", "IMO", "FYI", "TV", "PC",
    "THE", "AND", "FOR", "ARE", "BUT", "NOT", "YOU", "ALL", "CAN", "HER", "WAS",
    "ONE", "OUR", "OUT", "DAY", "GET", "HAS", "HIM", "HIS", "HOW", "MAN", "NEW",
    "NOW", "OLD", "SEE", "TWO", "WAY", "WHO", "BOY", "DID", "ITS", "LET", "PUT",
    "SAY", "SHE", "TOO", "USE", "BIG", "TOP", "LOW", "HIGH", "BUY", "SELL",
    "HOLD", "LONG", "SHORT", "CALL", "PUTS", "BULL", "BEAR", "CASH", "DEBT",
    "NEWS", "DATA", "TECH", "RATE", "BOND", "GOLD", "RISK", "YEAR", "TIME",
    "NEXT", "LAST", "BEST", "MORE", "LESS", "VERY", "JUST", "EVEN", "ONLY",
    "THIS", "THAT", "WITH", "FROM", "HAVE", "BEEN", "WILL", "WHAT", "WHEN",
    "YOUR", "THEY", "THEM", "THAN", "THEN", "INTO", "OVER", "ALSO", "BACK",
    "HERE", "GOOD", "WELL", "MUCH", "SOME", "MAKE", "LIKE", "LOOK", "TAKE",
    "KNOW", "WANT", "NEED", "REAL", "FREE", "LIVE", "FULL", "PART", "STEP",
    "V1", "V2", "V3", "A1", "A2", "A3", "Q1", "Q2", "Q3", "Q4", "FY", "MP4",
    "MOV", "PDF", "PNG", "JPG", "SRT", "EDL", "XML", "OBS", "YOUTUBE", "YT",
}


def normalize_exchange_name(raw: str) -> str:
    code = (raw or "").strip().upper()
    if not code:
        return "NASDAQ"
    return _EXCHANGE_DISPLAY_MAP.get(code, code)


def normalize_timeframe(raw: str) -> str:
    tf = (raw or "").strip().upper()
    aliases = {
        "1MO": "1M", "1 MONTH": "1M", "MONTH": "1M", "MONTHLY": "1M",
        "3MO": "3M", "3 MONTH": "3M", "3 MONTHS": "3M", "QUARTER": "3M",
        "6MO": "6M", "6 MONTH": "6M", "6 MONTHS": "6M",
        "YTD": "YTD", "YEAR TO DATE": "YTD",
        "1YR": "1Y", "1 YEAR": "1Y", "YEAR": "1Y", "YEARLY": "1Y", "12M": "1Y",
        "5YR": "5Y", "5 YEAR": "5Y", "5 YEARS": "5Y",
    }
    tf = aliases.get(tf, tf)
    return tf if tf in _TIMEFRAME_TO_YF else "1Y"


# Parqet has another company's logo for these: an old SPAC fund, Grayscale, and one that isn't ServiceNow.
_SKIP_STALE_PARQET_LOGOS = {"SPCX", "BTC", "NOW"}
CUSTOM_LOGOS_DIR = MOTION_ASSETS_DIR / "custom_logos"


def _find_custom_ticker_logo(sym: str) -> str:
    """Check user-pinned verified brand logos (`~/.clipcutter/motion_assets/custom_logos/<SYM>.png`) FIRST."""
    if not sym:
        return ""
    for ext in ("png", "webp", "jpg", "jpeg"):
        p = CUSTOM_LOGOS_DIR / f"{sym}.{ext}"
        if p.is_file() and p.stat().st_size > 200:
            return str(p)
    return ""


def list_custom_logos() -> list[dict]:
    """List all user-pinned verified brand logos in custom_logos/."""
    if not CUSTOM_LOGOS_DIR.is_dir():
        return []
    items = []
    for p in sorted(CUSTOM_LOGOS_DIR.iterdir()):
        if not p.is_file() or p.suffix.lower() not in (".png", ".webp", ".jpg", ".jpeg"):
            continue
        sym = p.stem.upper()
        items.append({
            "ticker": sym,
            "filename": p.name,
            "path": str(p),
            "size_kb": round(p.stat().st_size / 1024.0, 1),
            "url": f"/api/motion/logos/file/{sym}",
        })
    return items


def save_custom_logo(ticker: str, raw_bytes: bytes) -> dict:
    """Save a verified brand logo override for `ticker` (normalized crisp PNG <= 512px) and purge stale Parqet cache."""
    sym = re.sub(r"[^A-Za-z0-9.\-]", "", (ticker or "").strip().upper().lstrip("$"))
    if not sym or len(sym) > 10:
        raise ValueError("Enter a valid ticker symbol (e.g. SPCX, SOFI, TSLA)")
    if not raw_bytes or len(raw_bytes) < 100:
        raise ValueError("Uploaded logo image is empty")

    from PIL import Image
    import io

    im = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
    if max(im.size) > 512:
        im.thumbnail((512, 512), Image.LANCZOS)

    CUSTOM_LOGOS_DIR.mkdir(parents=True, exist_ok=True)
    # Remove any alternate extension for this ticker
    for ext in ("png", "webp", "jpg", "jpeg"):
        old = CUSTOM_LOGOS_DIR / f"{sym}.{ext}"
        if old.is_file():
            try:
                old.unlink()
            except OSError:
                pass
    out_p = CUSTOM_LOGOS_DIR / f"{sym}.png"
    im.save(out_p, format="PNG", optimize=True)

    # Purge any stale Parqet cached logo so every downstream consumer picks up the verified override
    stale = MOTION_ASSETS_DIR / "logos" / f"{sym}.png"
    if stale.is_file():
        try:
            stale.unlink()
        except OSError:
            pass
    return {
        "ticker": sym,
        "filename": out_p.name,
        "path": str(out_p),
        "size_kb": round(out_p.stat().st_size / 1024.0, 1),
        "url": f"/api/motion/logos/file/{sym}",
    }


def delete_custom_logo(ticker: str) -> bool:
    sym = re.sub(r"[^A-Za-z0-9.\-]", "", (ticker or "").strip().upper().lstrip("$"))
    removed = False
    for ext in ("png", "webp", "jpg", "jpeg"):
        p = CUSTOM_LOGOS_DIR / f"{sym}.{ext}"
        if p.is_file():
            try:
                p.unlink()
                removed = True
            except OSError:
                pass
    return removed


def fetch_ticker_logo(ticker: str) -> str:
    """Resolve ticker logo: 1) User-pinned verified custom_logos/ FIRST, 2) local Parqet cache, 3) Parqet download."""
    sym = re.sub(r"[^A-Za-z0-9.\-]", "", (ticker or "").strip().upper())
    if not sym or len(sym) > 10:
        return ""
    custom_hit = _find_custom_ticker_logo(sym)
    if custom_hit:
        return custom_hit
    if sym in _SKIP_STALE_PARQET_LOGOS:
        return ""
    logos_dir = MOTION_ASSETS_DIR / "logos"
    logos_dir.mkdir(parents=True, exist_ok=True)
    cached = logos_dir / f"{sym}.png"
    if cached.is_file() and cached.stat().st_size > 200:
        return str(cached)
    url = f"https://assets.parqet.com/logos/symbol/{sym}?format=png"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read()
        if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) > 200:
            cached.write_bytes(raw)
            return str(cached)
    except Exception as e:
        log.info("Logo fetch skipped for %s (will use brushed-gold monogram): %s", sym, str(e)[:80])
    return ""


def fetch_ticker_history(
    ticker: str,
    range_str: str = "1y",
    interval: str = "1wk",
    timeframe: str = "",
) -> Optional[dict]:
    """Fetch real historical closing prices + date labels from Yahoo Finance chart API (free, stdlib urllib)."""
    sym = re.sub(r"[^A-Za-z0-9.\-^]", "", (ticker or "").strip().upper())
    if not sym or len(sym) > 10:
        return None
    tf_label = normalize_timeframe(timeframe) if timeframe else "1Y"
    date_fmt = "%b '%y"
    if timeframe:
        range_str, interval, date_fmt = _TIMEFRAME_TO_YF[tf_label]
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={range_str}&interval={interval}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        res = (data.get("chart") or {}).get("result") or []
        if not res:
            return None
        r0 = res[0]
        meta = r0.get("meta") or {}
        timestamps = r0.get("timestamp") or []
        closes = (((r0.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
        pairs: list[tuple[Optional[int], float]] = []
        for idx, v in enumerate(closes):
            if v is not None and not math.isnan(float(v)):
                ts = int(timestamps[idx]) if idx < len(timestamps) and timestamps[idx] is not None else None
                pairs.append((ts, round(float(v), 2)))
        if len(pairs) < 6:
            return None
        # Downsample cleanly to <= 36 smooth points for crisp Remotion SVG rendering
        if len(pairs) > 36:
            step = (len(pairs) - 1) / 35.0
            pairs = [pairs[int(round(i * step))] for i in range(36)]
        pts = [p[1] for p in pairs]
        date_labels: list[str] = []
        price_dates: list[str] = []
        if all(p[0] is not None for p in pairs):
            price_dates = [
                datetime.datetime.fromtimestamp(p[0], tz=datetime.timezone.utc).strftime("%Y-%m-%d")
                for p in pairs
            ]
            label_idxs = [int(round(i * (len(pairs) - 1) / 5.0)) for i in range(6)]
            date_labels = [
                datetime.datetime.fromtimestamp(pairs[i][0], tz=datetime.timezone.utc).strftime(date_fmt)
                for i in label_idxs
            ]
        return {
            "ticker": sym,
            "companyName": meta.get("longName") or meta.get("shortName") or sym,
            "exchange": normalize_exchange_name(meta.get("exchangeName") or ""),
            "currency": str(meta.get("currency") or "USD").strip().upper(),
            "timeframe": tf_label,
            "pricePoints": pts,
            "dateLabels": date_labels,
            "priceDates": price_dates,
            "priceSource": "Yahoo Finance",
            "latestPrice": round(float(meta.get("regularMarketPrice") or pts[-1]), 2),
        }
    except Exception as e:
        log.info("Yahoo Finance lookup skipped for %s: %s", sym, str(e)[:100])
        return None


def _extract_matching_script_excerpt(
    ch_units: list[dict],
    script_text: str,
    max_chars: int = 7500,
) -> str:
    """Return the section of the approved recording script corresponding to this chapter chunk.
    Preserves exact decimals, percentages, dollar figures, dates, and spelling when Tevis rounds
    numbers casually while reading on camera (e.g., speaking '6%' when the script says '5.8%').
    """
    clean_script = (script_text or "").strip()
    if not clean_script:
        return ""
    if len(clean_script) <= max_chars:
        return clean_script

    # Split into clean non-empty paragraphs (or ~400-char blocks if single-block text)
    paras = [p.strip() for p in re.split(r"\n\s*\n+", clean_script) if p.strip()]
    if len(paras) <= 2:
        paras = [p.strip() for p in clean_script.splitlines() if p.strip()]
    if len(paras) <= 2:
        return clean_script[:max_chars]

    # Build spoken keyword set from this chunk's kept units
    chunk_txt = " ".join((u.get("text") or "").strip().lower() for u in (ch_units or []))
    stop = {"the", "and", "for", "that", "this", "with", "from", "have", "they", "what", "about", "just", "like", "your", "into", "more", "some", "very", "here", "when", "will", "been", "were", "their"}
    chunk_words = {w for w in re.findall(r"[a-z0-9]{3,}", chunk_txt) if w not in stop}
    if not chunk_words:
        return clean_script[:max_chars]

    scores = []
    for idx, p in enumerate(paras):
        p_words = {w for w in re.findall(r"[a-z0-9]{3,}", p.lower()) if w not in stop}
        hits = len(chunk_words & p_words)
        scores.append((hits, idx))

    # Find highest-scoring paragraph span that fits within max_chars
    top_indices = [idx for hits, idx in scores if hits >= 3]
    if not top_indices:
        best_idx = max(scores, key=lambda x: x[0])[1]
        lo = max(0, best_idx - 2)
        hi = min(len(paras) - 1, best_idx + 4)
    else:
        lo = max(0, min(top_indices) - 1)
        hi = min(len(paras) - 1, max(top_indices) + 1)

    selected = "\n\n".join(paras[lo : hi + 1])
    if len(selected) <= max_chars:
        return selected

    # Trim from the weakest end if the matched span is wider than max_chars
    while lo < hi and len("\n\n".join(paras[lo : hi + 1])) > max_chars:
        if scores[lo][0] <= scores[hi][0]:
            lo += 1
        else:
            hi -= 1
    return "\n\n".join(paras[lo : hi + 1])[:max_chars]


def build_director_prompt(
    units: list[dict],
    density: str = "high",
    reserved_windows: Optional[list[dict]] = None,
    upgrade_briefs: Optional[list[dict]] = None,
    is_body_chunk: bool = False,
    template_rules: Optional[dict] = None,
    default_duration_sec: Optional[float] = None,
    reference_date: Optional[datetime.date] = None,
    script_text: str = "",
) -> str:
    """Build the AI Visual Director prompt from final kept units + exact source timestamps."""
    kept = [u for u in (units or []) if u.get("keep")]
    if not kept:
        return ""
    total_dur = max(1.0, float(kept[-1]["end"]) - float(kept[0]["start"]))
    if density == "hook_only":
        target_desc = "Focus ONLY on the opening 65 seconds (Intro Hook): output 4 to 6 high-impact animated beats."
        kept_for_prompt = [u for u in kept if float(u["start"]) <= float(kept[0]["start"]) + 75.0]
    elif is_body_chunk:
        if density == "balanced":
            est = max(4, min(7, int(round(total_dur / 34.0))))
            target_desc = (
                f"This is a BODY chapter ({total_dur:.0f}s). Output {est} crisp, high-value animated beats "
                f"(~1 graphic every 30-38s). Mix full-screen cards with transparent `lower_third_stat` overlays. Do NOT use `agenda_roadmap` in body chapters."
            )
        else:
            est = max(7, min(13, int(round(total_dur / 18.0))))
            target_desc = (
                f"This is a BODY chapter ({total_dur:.0f}s). Output {est} high-impact animated beats "
                f"(~1 graphic every 14-22s, never overlapping). Actively alternate full-screen cards (`revenue_bars`, `stock_price_trace`, `timeline_milestones`, `verdict_gauge`, `stat_hero`, `metric_compare`, `news_callout`) "
                f"with lightweight transparent `lower_third_stat` / `checklist_overlay` / `drawdown_overlay` ribbons over Tevis's talking head so the video feels visually alive! Do NOT use `agenda_roadmap` in body chapters."
            )
        kept_for_prompt = kept
    elif density == "balanced":
        est = max(6, min(11, int(round(total_dur / 32.0)) + 2))
        target_desc = (
            f"Opening 60s Hook: 4-5 high-density beats. Rest of this section: 1 graphic every ~28-36s "
            f"(target ~{est} cues in this section)."
        )
        kept_for_prompt = kept
    else:  # "high" (default per user preference)
        est = max(9, min(15, int(round(total_dur / 17.0)) + 3))
        target_desc = (
            f"Opening 60s Hook: 5-6 high-density beats. Rest of this section: 1 graphic every ~14-20s "
            f"(target ~{est} cues in this section — alternate full-screen visuals with transparent `lower_third_stat` / `checklist_overlay` ribbons so there are no long visual dry spells)."
        )
        kept_for_prompt = kept

    lines = []
    for u in kept_for_prompt:
        s = round(float(u["start"]), 2)
        e = round(float(u["end"]), 2)
        txt = (u.get("text") or "").strip()
        if txt:
            lines.append(f"[{s:.2f}s - {e:.2f}s] {txt}")
    transcript_block = "\n".join(lines)

    reserved_block = ""
    if reserved_windows:
        r_lines = [
            f"- [{w['start_sec']:.2f}s - {w['end_sec']:.2f}s] {w.get('label', 'Reserved Visual')}"
            for w in reserved_windows
        ]
        reserved_block = (
            "\nRESERVED V3 WINDOWS (DO NOT OVERLAP — REAL FISCAL.AI SCREENSHOTS & TITLE CARD ALREADY SIT HERE):\n"
            + "\n".join(r_lines)
            + "\nLeave at least 1.0s breathing room before/after every reserved window above. Weave your motion graphics cleanly around them!\n"
        )

    upgrade_block = ""
    if upgrade_briefs:
        u_lines = []
        for ub in upgrade_briefs:
            u_lines.append(
                f"- [{ub['start_sec']:.2f}s - {ub['end_sec']:.2f}s] Topic: \"{ub['caption']}\" "
                f"| Note: \"{ub.get('note') or ub.get('cue_text') or ''}\" "
                f"| Spoken: \"{ub.get('spoken_text', '')[:160]}\""
            )
        upgrade_block = (
            "\nCHATGPT PHASE 3 SLIDES TO UPGRADE INTO ROYAL NAVY & GOLD ANIMATIONS:\n"
            "The user's Phase 3 Visual Map requested slides at these exact moments. Re-create EVERY one of these beats as a high-impact Royal Navy & Gold animated graphic using the best matching template below (do NOT skip them), PLUS weave additional independent motion graphics into uncovered parts of the video:\n"
            + "\n".join(u_lines)
            + "\n"
        )

    script_excerpt = _extract_matching_script_excerpt(kept_for_prompt, script_text)
    script_block = ""
    if script_excerpt:
        script_block = (
            "\nAPPROVED RECORDING SCRIPT (SOURCE OF TRUTH FOR EXACT NUMBERS, DECIMALS, DATES & SPELLING):\n"
            "Tevis often rounds numbers casually when speaking on camera (for example, saying '6%' or 'about 2 billion' "
            "when the approved script says '5.8%' or '$1.94B').\n"
            "- **EXACT SCRIPT PRECISION RULE:** Whenever a spoken stat, percentage, dollar amount, price target, multiple, "
            "or date corresponds to a figure in the APPROVED RECORDING SCRIPT below, ALWAYS display the **exact unrounded "
            "number from the script** (e.g., `5.8%` instead of `6%`, `$1.94B` instead of `$2B`) on the motion graphic!\n"
            "- Still anchor every cue's `start_sec` and `end_sec` strictly to the **SPOKEN TRANSCRIPT timestamps** below "
            "(because that is when Tevis actually speaks the line on camera).\n"
            "- Never invent numbers that appear in neither the approved script nor the spoken transcript.\n"
            "- Viewers never see this script. Never write 'Approved Script' or any note to the editor in a graphic.\n"
            "--- BEGIN APPROVED SCRIPT ---\n"
            f"{script_excerpt}\n"
            "--- END APPROVED SCRIPT ---\n"
        )

    template_catalog_block = build_prompt_template_catalog(template_rules)
    dur_lo = round(max(3.5, (float(default_duration_sec) - 1.5) if default_duration_sec else 5.5), 1)
    dur_hi = round(min(13.0, (float(default_duration_sec) + 2.5) if default_duration_sec else 9.5), 1)
    ref_dt = reference_date or datetime.date.today()
    cur_year = ref_dt.year
    prev_year = cur_year - 1
    next_year = cur_year + 1
    cur_q = (ref_dt.month - 1) // 3 + 1
    ref_date_str = ref_dt.strftime("%B %d, %Y")

    return f"""You are the Lead Motion Graphics Director for "Fundamentals of Investing" (an elevated, institutional tech & AI stock investing YouTube channel hosted by Tevis).

Your job: Read the exact kept spoken transcript below (with source timestamps in seconds) and output a JSON array of animated motion graphics cues to be rendered locally in Tevis's Motion Studio brand kit and placed on Track V2 in DaVinci Resolve.

RECORDING DATE & STRICT FACTUALITY CONTRACT (CRITICAL — ZERO TOLERANCE FOR WRONG YEARS OR INVENTED STATS):
- TODAY'S RECORDING DATE: **{ref_date_str}** (Current Year = **{cur_year}** | Current Quarter = **Q{cur_q} {cur_year}** | Last Year = {prev_year} | Next Year = {next_year}).
- CALENDAR YEAR RULE: Whenever Tevis mentions a month/day or recent timing without explicitly naming an older year (e.g., "December 2nd", "two days ago", "last week", "in September", "by the end of the year", "this year"), it ALWAYS refers to **{cur_year}** — NEVER fall back to {prev_year} or an older training-cutoff year! ONLY write "{prev_year}" if Tevis EXPLICITLY says "{prev_year}" or "last year" in that exact spoken segment. If Tevis says "December 2nd" without a year, write "Dec 2, {cur_year}" or simply "Dec 2".
- ZERO FABRICATED NUMBERS RULE: Every single year, calendar date, dollar figure, percentage, megawatt/unit count, valuation multiple, and company metric shown on a slide MUST come verbatim from the APPROVED RECORDING SCRIPT (preferred for exact decimal precision when Tevis rounds out loud) or what Tevis actually speaks in that segment (or the Phase 3 brief). NEVER invent filler numbers (e.g., "200+ Operators", guessed prior-quarter numbers, or guessed years) that appear in neither the script nor the spoken transcript! When Tevis speaks qualitatively, keep the slide labels qualitative.

PACING TARGET:
{target_desc}
{reserved_block}{upgrade_block}{script_block}
{labels.for_director(script_text)}STRICT CREATIVE RULES:
1. Pull EVERY graphic directly from what Tevis actually says — anchored to spoken timestamps, using **exact unrounded numbers from the approved script** whenever available (e.g., script `5.8%` over spoken `6%`). Never invent fake numbers or stale years (remember: today is {ref_date_str}, current year is {cur_year}).
2. MANDATORY STOCK PRICE CHART RULE: Whenever this video discusses a publicly traded stock/company (e.g. NVDA, NBIS, MU, SMCI, SOFI, PLTR, GOOGL, TSLA, AAPL, MSFT, META, AMZN, AMD, etc.), you MUST include at least ONE `"stock_price_trace"` cue for the primary stock ticker! Choose `"timeframe"` (`"1M"`, `"3M"`, `"6M"`, `"YTD"`, `"1Y"`, or `"5Y"`) matching the discussion context (default `"1Y"`). ClipCutter automatically fetches real Yahoo Finance price history + the company logo. **DRAWDOWN RULE:** Whenever Tevis discusses a stock being down, off its highs, crashing, selling off, or in a pullback/drawdown (e.g., "down 40%", "cut in half", "in a drawdown"), actively use `"stock_drawdown_chart"` (our branded underwater % off-peak chart with real Yahoo Finance history) instead of repeating plain price charts!
3. NEVER use the same template twice in a row. Actively mix full-screen graphics with Talking-Head Window frames (`pip_stat_frame`, `pip_chart_frame`, `pip_bullets_frame` — where Tevis talks live inside a sleek gold-framed window surrounded by animated charts/stats/bullets!) and lightweight transparent overlays (`lower_third_stat`, `checklist_overlay`, `drawdown_overlay`) so Tevis stays connected on camera while keeping high visual momentum.
4. Keep durations comfortable and readable ({dur_lo}s to {dur_hi}s each — give viewers time to absorb charts, stats, and bullet cards!) and NEVER overlap two cues (leave at least 1.0s gap between `end_sec` of one cue and `start_sec` of the next).
5. Do NOT place a graphic over the "without further ado / let's get into the news" transition (Tevis's animated Title Card automatically sits there).
6. Use exact `start_sec` and `end_sec` matching the timestamps in brackets `[start - end]` below.
7. ANTI-SLOP / BROADCAST TASTE GUARDRAILS (NEVER):
   - NEVER use cliché AI hype kickers ("GAME CHANGER", "UNLEASHED", "REVOLUTIONARY", "MIND-BLOWN", "INSANE") — write crisp institutional finance labels ("CAPEX RUN-RATE", "10-Q DISCLOSURE", "VALUATION RESET", "MARGIN INFLECTION").
   - NEVER cram walls of prose or 3 unrelated claims onto one slide — 1 clear focal takeaway per graphic, max 6–9 words per bullet, crisp tabular numbers.
   - NEVER invent unverified filler stats, guessed percentages, or generic decorative filler just to populate a template; if a point is qualitative, use qualitative templates (`thesis_split`, `quote_card`, `news_callout`, `timeline_milestones`).

AVAILABLE TEMPLATES & EXACT `props` SCHEMA:
{template_catalog_block}

VISUAL PACING & STRICT TRIGGER RULES:
- Actively alternate Full-Screen Data Cards, Talking-Head PiP Windows (`pip_*`), and Lightweight Transparent Overlays (`lower_third_stat`, `risk_alert_overlay`, `ticker_bug_overlay`, `checklist_overlay`) so Tevis stays visually present and never shows 3 heavy full-screen cards back-to-back.
- NEVER force a specialty template (`earnings_scorecard`, `portfolio_allocation`, `valuation_ladder`, `waterfall_bridge`, `scenario_projector`, `geo_map_story`, `money_flow`, `price_math`, `beat_bar`, `company_slice`) unless those exact facts actually appear in the spoken transcript!

OPTIONAL USER-SUPPLIED EXHIBIT & QUOTE OPPORTUNITIES (BONUS — OFF BY DEFAULT):
- In addition to your active motion cues, flag 1-2 high-impact OPTIONAL moments in this segment where Tevis could drop a **chart, filing, or visual screenshot** (stock price/drawdown, EV/Sales, P/E multiple, revenue/margin/FCF chart, slide, or post) OR paste a verbatim **leadership earnings-call quote** to wrap inside our clean Royal Navy & Brushed Gold branded frame before exporting to DaVinci Resolve:
  * Optional Visual / Chart slot: set `"optional_slot": "fiscal_chart"`, `"template": "media_showcase"`, `"suggestion": "Drop a <exact chart or visual type> screenshot here"`, and `"props": {{"sourcePill": "", "ticker": "NBIS", "headline": "", "subline": ""}}`
  * Optional Leadership Quote slot: set `"optional_slot": "exec_quote"`, `"template": "exec_quote_card"`, `"suggestion": "Paste exact CEO/CFO earnings-call quote here"`, and `"props": {{"kicker": "EARNINGS CALL QUOTE", "speaker": "Name or CEO", "role": "Title, Company", "source": "Earnings Call", "ticker": "NBIS", "quote": "", "highlightPhrase": ""}}`
- Optional slots start disabled and never replace active cues unless Tevis attaches a chart/quote.

OUTPUT FORMAT:
Return ONLY valid JSON (no markdown fences, no commentary) as an array of cue objects:
[
  {{
    "template": "stat_hero",
    "label": "NBIS $45B AI Infrastructure Backlog",
    "start_sec": 1.24,
    "end_sec": 7.30,
    "props": {{ ... }}
  }}
]

KEPT TRANSCRIPT WITH TIMESTAMPS:
{transcript_block}
"""


def _extract_json_array(raw_text: str) -> list[dict]:
    """Robustly extract a JSON array from LLM output (with truncation-safe object salvage)."""
    txt = (raw_text or "").strip()
    if "```" in txt:
        m = re.search(r"```(?:json)?\s*(\[[\s\S]*?\])\s*```", txt)
        if m:
            txt = m.group(1)
    if not txt.startswith("["):
        lo = txt.find("[")
        hi = txt.rfind("]")
        if lo >= 0 and hi > lo:
            txt = txt[lo : hi + 1]
        elif lo >= 0:
            txt = txt[lo:]
    try:
        parsed = json.loads(txt)
        if isinstance(parsed, dict) and isinstance(parsed.get("cues"), list):
            parsed = parsed["cues"]
        if isinstance(parsed, list):
            return parsed
    except Exception:
        pass

    # Salvage every complete cue object in case output truncated or had a single trailing comma/syntax glitch
    dec = json.JSONDecoder()
    salvaged: list[dict] = []
    pos = 0
    n = len(txt)
    while pos < n:
        idx = txt.find("{", pos)
        if idx < 0:
            break
        try:
            obj, end_idx = dec.raw_decode(txt, idx)
            if isinstance(obj, dict) and obj.get("template") and "start_sec" in obj:
                salvaged.append(obj)
                pos = end_idx
                continue
        except Exception:
            pass
        pos = idx + 1
    if salvaged:
        return salvaged
    raise ValueError("AI Director did not return valid JSON cues")


_LEGACY_GEMINI_MAP = {
    "gemini-2.5-pro": "gemini-pro-latest",
    "gemini-2.5-flash": "gemini-3.5-flash",
    "gemini-2.5-flash-lite": "gemini-3.5-flash-lite",
}


def _call_gemini_director(prompt: str, api_key: str, model: str = "gemini-3.5-flash") -> tuple[str, str]:
    """Call Gemini REST API with capped thinking budget, 16k output limit, and automatic fallback chain."""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Gemini API key is required — add it in ClipCutter Settings (free at aistudio.google.com)")
    req_mdl = _LEGACY_GEMINI_MAP.get((model or "").strip(), (model or "gemini-3.5-flash").strip())
    models_to_try: list[str] = []
    for cand in (req_mdl, "gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"):
        if cand and cand not in models_to_try:
            models_to_try.append(cand)

    last_err = None
    for mdl in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={key}"
        is_lite = "lite" in mdl.lower()
        # Try with thinkingConfig on models that support it; omit on flash-lite and retry without on HTTP 400
        attempts = [False] if is_lite else [True, False]
        for use_thinking in attempts:
            gen_cfg: dict = {
                "temperature": 0.4,
                "responseMimeType": "application/json",
                "maxOutputTokens": 16384,
            }
            if use_thinking:
                if "pro" in mdl.lower():
                    gen_cfg["thinkingConfig"] = {"thinkingBudget": 1024}
                else:
                    gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": gen_cfg,
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=55) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                cands = data.get("candidates") or []
                if not cands:
                    raise RuntimeError("Empty Gemini response")
                parts = ((cands[0].get("content") or {}).get("parts")) or []
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                if text.strip():
                    return text, mdl
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")[:260]
                last_err = f"Gemini ({mdl}) HTTP {e.code}: {err_body}"
                if e.code in (401, 403):
                    raise RuntimeError(f"Invalid Gemini API key (HTTP {e.code}): check your key in Settings")
                if e.code == 400 and use_thinking:
                    log.info("Gemini (%s) rejected thinkingConfig — retrying without it", mdl)
                    continue
                log.warning("%s — trying fallback if available", last_err)
                break
            except Exception as e:
                last_err = f"Gemini ({mdl}) error: {e}"
                log.warning("%s", last_err)
                break
    raise RuntimeError(last_err or "Gemini API request failed")


def _call_openai_director(prompt: str, api_key: str, model: str = "gpt-4.1") -> tuple[str, str]:
    key = (api_key or "").strip()
    if not key:
        raise ValueError("OpenAI API key is required — add it in ClipCutter Settings")
    mdl = model or "gpt-4.1"
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps({
            "model": mdl,
            "temperature": 0.45,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"], mdl


def _call_anthropic_director(prompt: str, api_key: str, model: str = "") -> tuple[str, str]:
    from cc_title_lab import ask_claude_api

    key = (api_key or "").strip()
    if not key:
        raise ValueError("Anthropic API key is required — add it in ClipCutter Settings")
    return ask_claude_api(prompt, key, model)


def _plain_figures(template: str, props: dict) -> dict:
    """Write figures the way they are shown and said ("20%", "15x", "$3B"), whatever form a model sent them in."""
    if template != "price_math":
        return props

    def show(key: str, v: Any) -> Any:
        n = factlock.amount(v, percent=key == "margin")
        if n is None or (isinstance(v, str) and re.search(r"[$%x×]|times", v, re.I)):
            return re.sub(r"×", "x", v) if isinstance(v, str) else v
        if key == "margin":
            return f"{n * 100:g}%"
        if key == "multiple":
            return f"{n:g}x"
        return f"${v.strip()}" if isinstance(v, str) else factlock.money_text(n) if n >= 1e6 else f"${n:g}"

    out = {**props}
    if out.get("today") not in (None, ""):
        out["today"] = show("today", out["today"])
    if isinstance(out.get("shares"), (int, float)) and not isinstance(out["shares"], bool):
        out["shares"] = factlock.money_text(out["shares"]).lstrip("$")
    out["cases"] = [
        {k: show(k, v) if k in ("revenue", "margin", "eps", "multiple", "price") and v not in (None, "") else v for k, v in c.items()}
        for c in out.get("cases") or [] if isinstance(c, dict)
    ]
    return out


def normalize_and_enrich_cues(
    raw_cues: list[dict],
    units: list[dict],
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
    template_rules: Optional[dict] = None,
) -> list[dict]:
    """Validate AI-generated cues, prevent overlaps (including reserved Phase 3/Title Card windows), and fetch Yahoo Finance prices."""
    kept = [u for u in (units or []) if u.get("keep")]
    vid_dur = max_duration or (float(kept[-1]["end"]) if kept else 600.0)
    disabled_templates = get_disabled_templates(template_rules)

    cleaned = []
    optional_slots: list[dict] = []
    ticker_cache: dict[str, Optional[dict]] = {}
    res_wins = sorted(
        [(float(w["start_sec"]), float(w["end_sec"])) for w in (reserved_windows or []) if float(w["end_sec"]) > float(w["start_sec"])],
        key=lambda x: x[0],
    )

    for item in raw_cues:
        if not isinstance(item, dict):
            continue
        tpl = str(item.get("template") or "").strip().lower()
        opt_slot = str(item.get("optional_slot") or "").strip().lower()
        if opt_slot not in ("fiscal_chart", "exec_quote"):
            opt_slot = ""
        if opt_slot == "fiscal_chart":
            tpl = "media_showcase"
        elif opt_slot == "exec_quote":
            tpl = "exec_quote_card"
        if tpl not in VALID_TEMPLATES or (tpl == "media_showcase" and not opt_slot):
            continue
        if not opt_slot and tpl in disabled_templates:
            continue
        try:
            s = max(0.0, float(item.get("start_sec", 0.0)))
            e = float(item.get("end_sec", s + 6.5))
        except (TypeError, ValueError):
            continue
        raw_dur = e - s
        if tpl in TALK_ALONG and isinstance(item.get("props"), dict):
            item = {**item, "props": _plain_figures(tpl, item["props"])}
        if tpl == "chapter_bumper":
            # Chapter dividers stay crisp & punchy (3.2s-4.6s)
            dur = max(3.2, min(4.6, raw_dur if raw_dur >= 2.8 else 3.6))
        elif tpl in TALK_ALONG:
            dur = max(6.0, min(max_seconds(tpl), raw_dur))
        else:
            # Give short cues a comfortable breathing floor (~5.5s) while respecting longer planned durations up to 16s
            if raw_dur < 5.5:
                raw_dur = min(6.2, max(5.2, raw_dur + 1.8))
            dur = max(4.2, min(16.0, raw_dur))
        e = min(vid_dur, s + dur)
        if e - s < 2.2:
            continue

        props = item.get("props") if isinstance(item.get("props"), dict) else {}

        # Optional user-supplied exhibit/quote slots stay OFF by default and do not block active AI cues
        if opt_slot:
            lbl = str(item.get("label") or props.get("headline") or props.get("source") or ("Visual / Chart Wrapper Opportunity" if opt_slot == "fiscal_chart" else "Leadership Quote Opportunity"))[:72]
            if opt_slot == "fiscal_chart":
                if re.match(r"^fiscal\.?ai(?:\s+data)?$", str(props.get("sourcePill") or "").strip(), re.I):
                    props["sourcePill"] = ""
                else:
                    props.setdefault("sourcePill", "")
                props.setdefault("headline", "")
                props.setdefault("subline", "")
                props.setdefault("imagePath", "")
            else:
                props.setdefault("kicker", "EARNINGS CALL QUOTE")
                props.setdefault("speaker", "Management")
                props.setdefault("role", "")
                props.setdefault("source", "Earnings Call")
                props.setdefault("quote", "")
                props.setdefault("highlightPhrase", "")
            optional_slots.append({
                "id": f"opt_{uuid.uuid4().hex[:8]}",
                "enabled": False,
                "optional_slot": opt_slot,
                "suggestion": str(item.get("suggestion") or (
                    "Drop or paste a chart, filing, or screenshot here to wrap in clean Royal Navy & Gold branding"
                    if opt_slot == "fiscal_chart"
                    else "Paste the exact CEO/CFO quote here to render as an animated Quote Card"
                ))[:160],
                "template": tpl,
                "template_label": "Visual / Chart Wrapper (Optional)" if opt_slot == "fiscal_chart" else "Exec Quote Card (Optional)",
                "transparent": False,
                "has_real_prices": False,
                "label": lbl,
                "start_sec": round(s, 2),
                "end_sec": round(e, 2),
                "duration_sec": round(e - s, 2),
                "props": props,
                "rendered_path": "",
                "render_hash": "",
                "status": "awaiting_asset",
            })
            continue

        # Hard collision guard against reserved Phase 3 screenshots & Auto Title Card
        collides = False
        for rs, re_t in res_wins:
            if e <= rs - 0.35 or s >= re_t + 0.35:
                continue
            if tpl in TALK_ALONG and (e > rs + 3.0 or s >= rs - 2.6):
                collides = True  # cut short, it would leave out what he says at the end
                break
            if s < rs - 2.6:
                e = round(rs - 0.4, 2)
            elif e > re_t + 2.6:
                s = round(re_t + 0.4, 2)
            else:
                collides = True
                break
        if collides or (e - s) < 2.2:
            continue
        # Enrich stock_price_trace, stock_drawdown_chart, pip_chart_frame & catalyst_chart with real Yahoo Finance price curves + logos!
        has_real = False
        if tpl in ("catalyst_chart", "stock_price_trace", "stock_drawdown_chart", "pip_chart_frame") and props.get("ticker"):
            tk = re.sub(r"[^A-Za-z0-9.\-^]", "", str(props["ticker"]).strip().upper())
            props["ticker"] = tk
            tf = normalize_timeframe(str(props.get("timeframe") or "1Y"))
            cache_key = f"{tk}:{tf}"
            if cache_key not in ticker_cache:
                ticker_cache[cache_key] = fetch_ticker_history(tk, timeframe=tf)
            yf = ticker_cache[cache_key]
            if yf:
                props["pricePoints"] = yf["pricePoints"]
                props["priceSource"] = "Yahoo Finance"
                if yf.get("currency") and not props.get("currency"):
                    props["currency"] = yf["currency"]
                if yf.get("priceDates"):
                    props["priceDates"] = yf["priceDates"]
                has_real = True
                if not props.get("companyName") or str(props["companyName"]).strip().upper() == tk:
                    props["companyName"] = yf["companyName"]
                if tpl == "catalyst_chart":
                    if not props.get("priceBadge"):
                        props["priceBadge"] = f"${yf['latestPrice']:.2f}"
                else:
                    props["timeframe"] = yf.get("timeframe") or tf
                    props["exchange"] = normalize_exchange_name(str(props.get("exchange") or yf.get("exchange") or ""))
                    if yf.get("dateLabels"):
                        props["dateLabels"] = yf["dateLabels"]
                    if not props.get("logoPath"):
                        logo_p = fetch_ticker_logo(tk)
                        if logo_p:
                            props["logoPath"] = logo_p
            elif tpl in ("stock_price_trace", "stock_drawdown_chart", "pip_chart_frame"):
                props["timeframe"] = tf
                props["exchange"] = normalize_exchange_name(str(props.get("exchange") or ""))
        elif tpl == "ticker_bug_overlay" and props.get("ticker") and not props.get("price"):
            tk = re.sub(r"[^A-Za-z0-9.\-^]", "", str(props["ticker"]).strip().upper())
            props["ticker"] = tk
            cache_key = f"{tk}:1Y"
            if cache_key not in ticker_cache:
                ticker_cache[cache_key] = fetch_ticker_history(tk, timeframe="1Y")
            yf = ticker_cache[cache_key]
            if yf and yf.get("latestPrice"):
                props["price"] = f"${yf['latestPrice']:.2f}"
                has_real = True

        is_overlay = tpl in OVERLAY_TEMPLATES
        lbl = str(item.get("label") or props.get("headline") or props.get("pill") or TEMPLATE_LABELS.get(tpl, tpl))[:72]
        cleaned.append({
            "id": f"m_{uuid.uuid4().hex[:8]}",
            "enabled": True,
            "template": tpl,
            "template_label": TEMPLATE_LABELS.get(tpl, tpl),
            "transparent": is_overlay,
            "has_real_prices": has_real,
            "label": lbl,
            "start_sec": round(s, 2),
            "end_sec": round(e, 2),
            "duration_sec": round(e - s, 2),
            "props": props,
            "rendered_path": "",
            "render_hash": "",
            "status": "planned",
        })

    # Sort chronologically and trim any accidental overlap so V3 clips never collide
    cleaned.sort(key=lambda x: x["start_sec"])
    non_overlapping: list[dict] = []
    for c in cleaned:
        if non_overlapping and c["start_sec"] < non_overlapping[-1]["end_sec"] + 0.4:
            prev = non_overlapping[-1]
            # Trim previous slightly if possible, otherwise skip colliding cue
            if c["start_sec"] - prev["start_sec"] >= 2.8 and prev["template"] not in TALK_ALONG:
                prev["end_sec"] = round(c["start_sec"] - 0.4, 2)
                prev["duration_sec"] = round(prev["end_sec"] - prev["start_sec"], 2)
                non_overlapping.append(c)
            else:
                continue
        else:
            non_overlapping.append(c)
    # Enforce sensible per-video caps on specialty templates (respecting user overrides from Motion Studio)
    _SPECIALTY_CAPS = get_effective_template_caps(template_rules)
    tpl_counts: dict[str, int] = {}
    last_bumper_sec = -999.0
    capped: list[dict] = []
    for c in non_overlapping:
        t = c["template"]
        cap = _SPECIALTY_CAPS.get(t)
        if cap is not None and tpl_counts.get(t, 0) >= cap:
            continue
        if t == "chapter_bumper" and (c["start_sec"] - last_bumper_sec) < 90.0:
            continue
        tpl_counts[t] = tpl_counts.get(t, 0) + 1
        if t == "chapter_bumper":
            last_bumper_sec = c["start_sec"]
        capped.append(c)
    non_overlapping = capped

    # Prevent consecutive identical templates across chunk boundaries when safely convertible
    for i in range(1, len(non_overlapping)):
        prev_c = non_overlapping[i - 1]
        cur_c = non_overlapping[i]
        if prev_c["template"] == cur_c["template"] and cur_c["template"] == "stat_hero":
            p = cur_c.get("props") or {}
            num_str = f"{p.get('prefix', '')}{p.get('statNumber', '')}{p.get('suffix', '')}".strip()
            unit_str = str(p.get("statUnit") or p.get("docTitle") or cur_c.get("label") or "").strip()
            if num_str and unit_str:
                cur_c["template"] = "news_callout"
                cur_c["template_label"] = TEMPLATE_LABELS["news_callout"]
                cur_c["props"] = {
                    "sourcePill": str(p.get("pill") or p.get("docHeader") or "KEY FIGURE"),
                    "sectionLabel": "MARKETS",
                    "headline": f"{num_str} {unit_str}".strip()[:88],
                    "highlight": num_str,
                    "snippet": str(p.get("docSub") or p.get("docTitle") or ""),
                    "sentiment": str(p.get("sentiment") or "gold"),
                }

    # Keep up to 6 well-spaced optional Fiscal.ai chart / exec quote slots (OFF by default)
    optional_slots.sort(key=lambda x: x["start_sec"])
    kept_opt: list[dict] = []
    for oc in optional_slots:
        if len(kept_opt) >= 6:
            break
        if kept_opt and (oc["start_sec"] - kept_opt[-1]["start_sec"]) < 18.0:
            continue
        kept_opt.append(oc)

    combined_out = non_overlapping + kept_opt
    combined_out.sort(key=lambda x: x["start_sec"])
    return combined_out


_FISCAL_OPP_PATTERNS = [
    (re.compile(r"\b(drawdown|down \d+%|off its highs|all[- ]time high|pullback|sell[- ]?off)\b", re.I), "Drawdown & Price History", "Drop a price / drawdown chart or exhibit here"),
    (re.compile(r"\b(ev[ /]to[ /]sales|ev/sales|p/e|price to earnings|forward multiple|valuation multiple|cheap|expensive|trading at \d+x)\b", re.I), "Valuation Multiple Chart", "Drop a valuation multiple chart (P/E, EV/Sales, EV/EBITDA) here"),
    (re.compile(r"\b(revenue|top line|arr|annual recurring|sales growth|gross margin|operating margin|ebitda|free cash flow|fcf|capex|eps)\b", re.I), "Financials & Margin Chart", "Drop a revenue, margin, or cash-flow chart here"),
    (re.compile(r"\b(balance sheet|cash position|debt|backlog|market cap|fiscal\.?ai|chart)\b", re.I), "Key Visual Exhibit", "Drop a supporting chart, filing, or screenshot here"),
]
_QUOTE_OPP_RE = re.compile(
    r"\b(ceo|cfo|chief executive|chief financial|management said|on the earnings call|earnings call|fireside chat|conference call|founder|leadership|told investors|guidance call|transcript)\b",
    re.I,
)


def suggest_optional_wrapper_slots(
    units: list[dict],
    existing_cues: Optional[list[dict]] = None,
    video_filename: str = "",
    max_slots: int = 5,
) -> list[dict]:
    """Deterministically scan the kept transcript for Optional Fiscal.ai Chart & Exec Quote wrapper moments ($0 / instant)."""
    kept = [u for u in (units or []) if u.get("keep") and (u.get("text") or "").strip()]
    if not kept:
        return []
    primary_tk, _ = detect_primary_stock_ticker(existing_cues or [], kept, video_filename=video_filename)
    existing_opt_times = [
        float(c.get("start_sec") or 0.0)
        for c in (existing_cues or [])
        if c.get("optional_slot") or c.get("template") == "media_showcase" or c.get("user_custom")
    ]

    candidates: list[tuple[int, float, dict]] = []
    for idx_u, u in enumerate(kept):
        txt = (u.get("text") or "").strip()
        s = float(u.get("start") or 0.0)
        e = float(u.get("end") or (s + 6.5))
        if s < 12.0 or len(txt) < 28:
            continue
        if any(abs(s - t) < 22.0 for t in existing_opt_times):
            continue
        about = labels.only_one(txt) or primary_tk  # a sentence on SpaceX in a Tesla video gets a SpaceX frame

        # Gather surrounding kept transcript sentences so Tevis always sees full context
        ctx_parts: list[str] = []
        if idx_u > 0:
            prev_t = (kept[idx_u - 1].get("text") or "").strip()
            if prev_t:
                ctx_parts.append(prev_t)
        ctx_parts.append(txt)
        if idx_u + 1 < len(kept):
            next_t = (kept[idx_u + 1].get("text") or "").strip()
            if next_t:
                ctx_parts.append(next_t)
        full_context = " ".join(ctx_parts).strip()

        # Check leadership quote opportunity first
        qm = _QUOTE_OPP_RE.search(txt)
        if qm:
            dur = max(5.5, min(9.0, max(e - s, 6.5)))
            candidates.append((
                2,
                s,
                {
                    "id": f"opt_{uuid.uuid4().hex[:8]}",
                    "enabled": False,
                    "optional_slot": "exec_quote",
                    "suggestion": f'Leadership / earnings call beat — paste exact quote to wrap in Royal Navy & Gold',
                    "spoken_quote": txt,
                    "spoken_context": full_context,
                    "template": "exec_quote_card",
                    "template_label": "Exec Quote Card (Optional)",
                    "transparent": False,
                    "has_real_prices": False,
                    "label": f"{about + ' · ' if about else ''}Leadership Earnings Quote",
                    "start_sec": round(s, 2),
                    "end_sec": round(s + dur, 2),
                    "duration_sec": round(dur, 2),
                    "props": {
                        "kicker": "EARNINGS CALL QUOTE",
                        "speaker": f"{about} Management" if about else "Management",
                        "role": "Leadership Team",
                        "source": "Earnings Call",
                        "ticker": about,
                        "quote": "",
                        "highlightPhrase": "",
                    },
                    "rendered_path": "",
                    "render_hash": "",
                    "status": "awaiting_asset",
                },
            ))
            continue

        # Check Fiscal.ai financial/valuation/drawdown chart opportunities
        for pat, title_suffix, hint in _FISCAL_OPP_PATTERNS:
            if pat.search(txt):
                dur = max(6.0, min(9.0, max(e - s, 7.0)))
                snippet = _smart_truncate(txt, 88)
                lbl = f"{about + ' ' if about else ''}{title_suffix}"[:72]
                candidates.append((
                    1,
                    s,
                    {
                        "id": f"opt_{uuid.uuid4().hex[:8]}",
                        "enabled": False,
                        "optional_slot": "fiscal_chart",
                        "suggestion": f'{hint} — spoken beat: "{txt}"',
                        "spoken_quote": txt,
                        "spoken_context": full_context,
                        "template": "media_showcase",
                        "template_label": "Visual / Chart Wrapper (Optional)",
                        "transparent": False,
                        "has_real_prices": False,
                        "label": lbl,
                        "start_sec": round(s, 2),
                        "end_sec": round(s + dur, 2),
                        "duration_sec": round(dur, 2),
                        "props": {
                            "sourcePill": "",
                            "ticker": about,
                            "headline": "",
                            "subline": "",
                            "imagePath": "",
                        },
                        "rendered_path": "",
                        "render_hash": "",
                        "status": "awaiting_asset",
                    },
                ))
                break

    # Pick up to max_slots well-spaced across the video (at least 1 exec_quote if found, rest fiscal_chart)
    selected: list[dict] = []
    # Prioritize quote slots first (up to 2), then evenly spaced fiscal chart slots
    quotes = [c for pri, _, c in candidates if pri == 2]
    charts = [c for pri, _, c in candidates if pri == 1]

    def _try_add(c_item: dict) -> bool:
        if any(abs(c_item["start_sec"] - x["start_sec"]) < 28.0 for x in selected):
            return False
        selected.append(c_item)
        return True

    for q in quotes[:2]:
        if len(selected) >= max_slots:
            break
        _try_add(q)

    # Spread fiscal charts across timeline (sample evenly if many)
    if charts and len(selected) < max_slots:
        need = max_slots - len(selected)
        step = max(1, len(charts) // max(1, need))
        for ch in charts[::step]:
            if len(selected) >= max_slots:
                break
            _try_add(ch)
        for ch in charts:
            if len(selected) >= max_slots:
                break
            _try_add(ch)

    selected.sort(key=lambda x: x["start_sec"])
    return selected


def should_suppress_raw_phase3_placement(
    placement: dict,
    pmode: Optional[str],
    motion_cues: list[dict],
) -> bool:
    """Per-placement decision on whether a raw Phase 3 static visual should be suppressed on export.

    - 'skip': always suppress.
    - 'frame_gold': suppress ONLY if its specific rendered media_showcase clip exists on disk.
    - 'upgrade_motion': suppress ONLY if an enabled, rendered AI cue overlaps this slide's timestamp window.
    - 'keep_raw' / other: never suppress.
    """
    if pmode == "skip":
        return True
    pid = str(placement.get("id") or "")
    if pmode == "frame_gold":
        return any(
            c.get("enabled")
            and c.get("source_placement_id") == pid
            and c.get("status") == "rendered"
            and c.get("rendered_path")
            and os.path.exists(c["rendered_path"])
            for c in (motion_cues or [])
        )
    if pmode == "upgrade_motion":
        ps = float(placement.get("start_sec") or 0.0)
        pe = float(placement.get("end_sec") or 0.0)
        for c in (motion_cues or []):
            if not c.get("enabled") or c.get("source_placement_id") or factlock.left_out(c):
                continue
            if c.get("status") != "rendered" or not c.get("rendered_path") or not os.path.exists(c["rendered_path"]):
                continue
            cs = float(c.get("start_sec") or 0.0)
            ce = float(c.get("end_sec") or 0.0)
            if (min(ce, pe) - max(cs, ps)) >= 1.0 or abs(cs - ps) <= 2.5:
                return True
        return False
    return False


def _chunk_kept_units(units: list[dict], chunk_sec: float = 240.0, max_units: int = 55) -> list[list[dict]]:
    """Split long transcripts into ~4-minute chapters so parallel LLM calls finish in ~8-10s with zero truncation."""
    kept = [u for u in (units or []) if u.get("keep")]
    if not kept:
        return []
    total_dur = float(kept[-1]["end"]) - float(kept[0]["start"])
    if total_dur <= chunk_sec + 35.0 and len(kept) <= max_units:
        return [kept]
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    t0 = float(kept[0]["start"])
    for u in kept:
        if cur and (float(u["start"]) - t0 >= chunk_sec or len(cur) >= max_units):
            chunks.append(cur)
            cur = [u]
            t0 = float(u["start"])
        else:
            cur.append(u)
    if cur:
        # Merge tiny trailing tail (<45s) into previous chunk
        if chunks and (float(cur[-1]["end"]) - float(cur[0]["start"])) < 45.0:
            chunks[-1].extend(cur)
        else:
            chunks.append(cur)
    return chunks


def detect_primary_stock_ticker(
    cues: list[dict],
    units: list[dict],
    video_filename: str = "",
) -> tuple[str, float]:
    """Detect the primary publicly traded stock ticker covered by a video and its earliest mention timestamp."""
    kept = [u for u in (units or []) if u.get("keep")]
    scores: dict[str, int] = {}
    first_seen: dict[str, float] = {}

    def _bump(sym: str, weight: int, ts: Optional[float] = None) -> None:
        s = re.sub(r"[^A-Za-z0-9.\-]", "", (sym or "").strip().upper())
        if not s or len(s) > 6 or s in _NON_TICKER_WORDS:
            return
        scores[s] = scores.get(s, 0) + weight
        if ts is not None and (s not in first_seen or ts < first_seen[s]):
            first_seen[s] = ts

    # 1. Tickers already identified by the AI Director in other cues (high confidence)
    for c in (cues or []):
        p = c.get("props") or {}
        if p.get("ticker"):
            _bump(str(p["ticker"]), 5, float(c.get("start_sec") or 0.0))

    # 2. Company names & explicit $TICKER / (TICKER) mentions in spoken transcript
    for u in kept:
        txt = (u.get("text") or "").strip()
        if not txt:
            continue
        low = txt.lower()
        t_u = float(u.get("start") or 0.0)
        for cname, sym in labels.companies().items():
            if re.search(rf"\b{re.escape(cname)}\b", low):
                _bump(sym, 3, t_u)
        for m in re.finditer(r"(?:\$([A-Z]{2,5})\b|\(([A-Z]{2,5})\))", txt):
            tok = m.group(1) or m.group(2) or ""
            _bump(tok, 4, t_u)

    # 3. Video filename hint (e.g. "768 - nvda.mp4", "746 - nbis.mp4")
    if video_filename:
        stem = Path(video_filename).stem
        low_stem = stem.lower()
        for cname, sym in labels.companies().items():
            if re.search(rf"\b{re.escape(cname)}\b", low_stem):
                _bump(sym, 6)
        for tok in re.findall(r"[A-Za-z]{2,5}", stem):
            up = tok.upper()
            if up in labels.companies().values():
                _bump(up, 6)

    if not scores:
        return "", 0.0
    best_sym = max(scores.items(), key=lambda kv: (kv[1], -first_seen.get(kv[0], 99999.0)))[0]
    return best_sym, first_seen.get(best_sym, float(kept[0]["start"]) if kept else 12.0)


def infer_context_timeframe(units: list[dict]) -> str:
    """Infer whether the discussion focuses on 1M, 3M, 6M, YTD, 1Y, or 5Y performance (defaults to 1Y)."""
    text = " ".join((u.get("text") or "").lower() for u in (units or []) if u.get("keep"))
    if re.search(r"\b(?:5[\s\-]?year|five[\s\-]?year|past 5 years|over 5 years)\b", text):
        return "5Y"
    if re.search(r"\b(?:year[\s\-]?to[\s\-]?date|ytd)\b", text):
        return "YTD"
    if re.search(r"\b(?:6[\s\-]?month|six[\s\-]?month|past 6 months)\b", text):
        return "6M"
    if re.search(r"\b(?:3[\s\-]?month|three[\s\-]?month|past quarter|last 90 days)\b", text):
        return "3M"
    if re.search(r"\b(?:past month|this month|last month|30 days|one month|1[\s\-]?month)\b", text):
        return "1M"
    return "1Y"


def ensure_mandatory_stock_price_trace(
    cues: list[dict],
    units: list[dict],
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
    video_filename: str = "",
) -> list[dict]:
    """Guarantee at least ONE live-data `stock_price_trace` cue on every video covering a tradable stock."""
    if any(c.get("template") == "stock_price_trace" for c in (cues or [])):
        return cues

    ticker, mention_ts = detect_primary_stock_ticker(cues, units, video_filename=video_filename)
    if not ticker:
        return cues

    tf = infer_context_timeframe(units)
    yf = fetch_ticker_history(ticker, timeframe=tf)
    if not yf or not yf.get("pricePoints"):
        return cues

    kept = [u for u in (units or []) if u.get("keep")]
    vid_start = float(kept[0]["start"]) if kept else 0.0
    vid_end = max_duration or (float(kept[-1]["end"]) if kept else 180.0)
    if vid_end - vid_start < 6.0:
        return cues

    # Build occupied intervals from existing cues + reserved Phase 3/Title Card windows
    occupied: list[tuple[float, float]] = []
    for c in (cues or []):
        occupied.append((float(c.get("start_sec") or 0.0) - 0.5, float(c.get("end_sec") or 0.0) + 0.5))
    for w in (reserved_windows or []):
        occupied.append((float(w.get("start_sec") or 0.0) - 0.5, float(w.get("end_sec") or 0.0) + 0.5))
    occupied.sort()

    # Merge occupied intervals and locate the best free 5.5s slot near the earliest stock mention
    merged: list[list[float]] = []
    for os_t, oe_t in occupied:
        if merged and os_t <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], oe_t)
        else:
            merged.append([os_t, oe_t])

    free_gaps: list[tuple[float, float]] = []
    cursor = max(vid_start + 4.0, 4.0)
    for os_t, oe_t in merged:
        if os_t - cursor >= 5.0:
            free_gaps.append((cursor, os_t))
        cursor = max(cursor, oe_t)
    if vid_end - cursor >= 5.0:
        free_gaps.append((cursor, vid_end))

    if not free_gaps:
        return cues

    target_t = max(vid_start + 8.0, mention_ts)
    best_gap = min(free_gaps, key=lambda g: abs(g[0] - target_t))
    slot_start = round(max(best_gap[0], min(target_t, best_gap[1] - 5.5)), 2)
    slot_dur = round(min(5.5, best_gap[1] - slot_start), 2)
    if slot_dur < 4.0:
        slot_start = round(best_gap[0], 2)
        slot_dur = round(min(5.5, best_gap[1] - slot_start), 2)
    slot_end = round(slot_start + slot_dur, 2)

    logo_p = fetch_ticker_logo(ticker)
    props: dict = {
        "ticker": ticker,
        "companyName": yf["companyName"],
        "exchange": yf.get("exchange") or "NASDAQ",
        "timeframe": yf.get("timeframe") or tf,
        "pricePoints": yf["pricePoints"],
        "priceSource": "Yahoo Finance",
        "currency": yf.get("currency") or "USD",
        "dateLabels": yf.get("dateLabels") or [],
        "priceDates": yf.get("priceDates") or [],
    }
    if logo_p:
        props["logoPath"] = logo_p

    injected = {
        "id": f"m_{uuid.uuid4().hex[:8]}",
        "enabled": True,
        "template": "stock_price_trace",
        "template_label": TEMPLATE_LABELS["stock_price_trace"],
        "transparent": False,
        "has_real_prices": True,
        "label": f"${ticker} · {props['timeframe']} Stock Price Trace",
        "start_sec": slot_start,
        "end_sec": slot_end,
        "duration_sec": slot_dur,
        "props": props,
        "rendered_path": "",
        "render_hash": "",
        "status": "planned",
    }
    out = list(cues or []) + [injected]
    out.sort(key=lambda x: float(x.get("start_sec") or 0.0))
    return out


# ---------- Automated Slide Fact-Check Auditor & Stale-Year Guardrail ----------

# Files, real prices and their dates: data, not wording, so no check may rewrite them.
_DATA_PROP_KEYS = (
    "logoPath", "imagePath", "originalImagePath", "dateLabels", "pricePoints", "priceDates", "rendered_path", "render_hash", "speech", "clipPath", "clipUrl", "saidOn", "saidIn",
    "business", "businessName", "priceName", "figuresTitle", "figuresSub", "since", "ahead",
)
_MONTH_RE = re.compile(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b", re.I)
_YEAR_RE = re.compile(r"\b(202[0-9]|203[0-2])\b")
_PRESENT_RELATIVE_RE = re.compile(
    r"\b(days? ago|couple days|yesterday|today|this week|last week|as of this recording|end of the year|year[- ]end|this year|earlier this|just announced|just reported|this month)\b",
    re.I,
)
_PAST_YEAR_SPOKEN_RE = re.compile(r"\b(last year|prior year|year ago|previous year)\b", re.I)

def _iter_cue_strings(obj: Any, path: str = "") -> list[tuple[str, str]]:
    """Collect (field_path, text) leaves from a cue's props/label for fact auditing."""
    out: list[tuple[str, str]] = []
    if isinstance(obj, str):
        if obj.strip():
            out.append((path, obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in _DATA_PROP_KEYS:
                continue
            sub = f"{path}.{k}" if path else str(k)
            out.extend(_iter_cue_strings(v, sub))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            out.extend(_iter_cue_strings(item, f"{path}[{idx}]"))
    return out


def _replace_year_in_obj(obj: Any, old_y: str, new_y: str) -> tuple[Any, int]:
    """Recursively replace exact 4-digit year word `old_y` with `new_y` in user-visible slide strings."""
    pat = re.compile(rf"\b{re.escape(old_y)}\b")
    if isinstance(obj, str):
        new_s, cnt = pat.subn(new_y, obj)
        return new_s, cnt
    if isinstance(obj, dict):
        total = 0
        out_d = {}
        for k, v in obj.items():
            if k in _DATA_PROP_KEYS:
                out_d[k] = v
            else:
                nv, c = _replace_year_in_obj(v, old_y, new_y)
                out_d[k] = nv
                total += c
        return out_d, total
    if isinstance(obj, list):
        total = 0
        out_l = []
        for item in obj:
            nv, c = _replace_year_in_obj(item, old_y, new_y)
            out_l.append(nv)
            total += c
        return out_l, total
    return obj, 0


def replace_year_in_cue(cue: dict, old_year: int | str, new_year: int | str) -> int:
    """Replace stale year in cue label & props (preserving Yahoo Finance prices and dates). Returns replacement count."""
    oy, ny = str(old_year).strip(), str(new_year).strip()
    if not oy or not ny or oy == ny:
        return 0
    total = 0
    dup_re = re.compile(rf"\b{re.escape(ny)}\s*[-–—]\s*{re.escape(ny)}\b")

    def _clean_dup_range(obj: Any) -> Any:
        if isinstance(obj, str):
            return dup_re.sub(ny, obj)
        if isinstance(obj, dict):
            return {k: (_clean_dup_range(v) if k not in _DATA_PROP_KEYS else v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_clean_dup_range(x) for x in obj]
        return obj

    if isinstance(cue.get("label"), str):
        nl, c = _replace_year_in_obj(cue["label"], oy, ny)
        cue["label"] = _clean_dup_range(nl) if c else nl
        total += c
    if isinstance(cue.get("props"), dict):
        np_d, c = _replace_year_in_obj(cue["props"], oy, ny)
        cue["props"] = _clean_dup_range(np_d) if c else np_d
        total += c
    if total > 0:
        cue["rendered_path"] = ""
        cue["render_hash"] = ""
        cue["status"] = "planned"
    return total


def _kept_units(units: list[dict]) -> list[dict]:
    kept = [u for u in (units or []) if u.get("status") != "cut" and u.get("keep", True)]
    return kept or list(units or [])


def _check_cue_fact(cue: dict, evidence: factlock.Evidence, approvals: Optional[dict]) -> None:
    if factlock.exempt(cue) or cue.get("status") == "awaiting_asset":
        cue.pop("fact", None)
    else:
        cue["fact"] = factlock.check_cue(cue, evidence, approvals)


def check_cue_facts(cues: list[dict], units: list[dict], script_text: str = "", approvals: Optional[dict] = None) -> None:
    """Set cue["fact"]: whether every number and quote on the graphic is verified (see cc_factlock)."""
    kept = _kept_units(units)
    evidence = factlock.Evidence(kept, script_text)
    for cue in cues or []:
        _check_cue_fact(cue, evidence, approvals)
        if factlock.is_held(cue):
            words = own_words.suggestion(cue, kept, script_text, approvals, evidence)
            if words:
                cue["fact"]["your_words"] = words


def audit_motion_cues_against_transcript(
    cues: list[dict],
    units: list[dict],
    reference_date: Optional[datetime.date] = None,
    auto_heal_stale_years: bool = False,
    script_text: str = "",
    approvals: Optional[dict] = None,
) -> dict:
    """Audit every active motion cue's years & numbers against the approved script + spoken transcript.

    When `script_text` is provided, exact unrounded script figures (e.g. `5.8%` when Tevis rounded to
    `6%` while reading aloud) are treated as verified ground truth rather than ungrounded numbers.
    When `auto_heal_stale_years=True` (used right after LLM generation), blatant stale-year
    hallucinations (e.g. stamping `2025` in Dec `2026` when Tevis said "December 2nd / days ago /
    end of the year" and NEVER said "2025" or "last year") are automatically healed to `cur_year`
    while still recording a transparent `info` audit flag. Made-up wording on a new quote graphic is also
    replaced with what he said there (see cc_own_words).
    """
    ref_dt = reference_date or datetime.date.today()
    cur_year = ref_dt.year
    prev_year = cur_year - 1

    kept_units = _kept_units(units)
    full_transcript = " ".join((u.get("text") or "").strip() for u in kept_units)
    script_clean = (script_text or "").strip()
    script_years = set(_YEAR_RE.findall(script_clean)) if script_clean else set()
    full_spoken_years = set(_YEAR_RE.findall(full_transcript)) | script_years

    evidence = factlock.Evidence(kept_units, script_clean)

    error_count = 0
    warning_count = 0
    auto_healed_count = 0
    flagged_ids: list[str] = []

    for cue in (cues or []):
        # Clear previous audit state before re-running
        cue["audit_flags"] = []
        if cue.get("optional_slot") or not cue.get("enabled", True):
            continue
        tpl = str(cue.get("template") or "")
        # Skip raw image showcase slides that carry user-uploaded screenshots
        if tpl == "media_showcase" and (cue.get("source_placement_id") or cue.get("user_custom")):
            continue

        s0 = float(cue.get("start_sec") or 0.0)
        s1 = float(cue.get("end_sec") or s0 + 5.0)
        win_units = [
            u for u in kept_units
            if float(u.get("end") or 0.0) >= s0 - 30.0 and float(u.get("start") or 0.0) <= s1 + 30.0
        ]
        spoken_win = " ".join((u.get("text") or "").strip() for u in win_units).strip()
        if not spoken_win:
            continue

        lbl_low = str(cue.get("label") or "").lower()
        is_recap_tpl = tpl in ("agenda_roadmap", "verdict_gauge") or any(
            kw in lbl_low for kw in ("recap", "retrospective", "summary", "agenda", "roadmap", "verdict", "overview", "unscheduled")
        )
        spoken_years = set(_YEAR_RE.findall(spoken_win)) | script_years
        has_present_rel = bool(_PRESENT_RELATIVE_RE.search(spoken_win))
        has_past_rel = bool(_PAST_YEAR_SPOKEN_RE.search(spoken_win))

        flags: list[dict] = []
        strings = _iter_cue_strings(cue.get("props") or {}, "props")
        if isinstance(cue.get("label"), str):
            strings.append(("label", cue["label"]))

        # 1. Year & Stale-Date Check
        seen_years: set[str] = set()
        healed_prev = False
        for fpath, txt in strings:
            for ym in _YEAR_RE.finditer(txt):
                y_str = ym.group(1)
                if y_str in seen_years:
                    continue
                seen_years.add(y_str)
                y_int = int(y_str)
                if y_str in spoken_years:
                    continue
                # Allow Q4 {prev_year} if Tevis is talking about February/Q4 earnings that just reported last quarter
                if y_int == prev_year and re.search(rf"\bQ4\s+{prev_year}\b", txt, re.I) and re.search(r"\b(january|february|q4|fourth quarter)\b", spoken_win, re.I):
                    continue
                if y_int == prev_year and not has_past_rel:
                    # High-confidence stale-year hallucination (e.g. "Dec 2, 2025" when Tevis said "Dec 2nd, three days ago")
                    has_month_or_yearend = bool(_MONTH_RE.search(txt) or re.search(r"\byear[- ]?end\b", txt, re.I))
                    if auto_heal_stale_years and (has_present_rel or has_month_or_yearend):
                        cnt = replace_year_in_cue(cue, prev_year, cur_year)
                        if cnt > 0:
                            healed_prev = True
                            auto_healed_count += 1
                            flags.append({
                                "type": "auto_healed_year",
                                "severity": "info",
                                "field": fpath,
                                "found": y_str,
                                "suggested": str(cur_year),
                                "message": f"Auto-fixed stale year {prev_year} → {cur_year} (not spoken; recording year is {cur_year})",
                            })
                            continue
                    flags.append({
                        "type": "stale_year",
                        "severity": "error",
                        "field": fpath,
                        "found": y_str,
                        "suggested": str(cur_year),
                        "message": f"Stale year \"{y_str}\" in \"{txt[:44]}\" — not spoken in transcript (current year is {cur_year})",
                    })
                elif y_int != cur_year and not (is_recap_tpl and y_str in full_spoken_years):
                    flags.append({
                        "type": "unspoken_year",
                        "severity": "warning",
                        "field": fpath,
                        "found": y_str,
                        "suggested": str(cur_year),
                        "message": f"Year \"{y_str}\" on slide was not spoken in this segment — verify",
                    })

        # 2. Numbers & quotes nobody said (catches invented stats like "200+ Operators")
        if auto_heal_stale_years:
            own_words.fix(cue, kept_units, script_clean, approvals, evidence)
        _check_cue_fact(cue, evidence, approvals)
        for claim in (cue.get("fact") or {}).get("claims") or []:
            if claim["verdict"] in factlock.HELD:
                flags.append({
                    "type": "ungrounded_number" if claim["kind"] == "number" else f"unverified_{claim['kind']}",
                    "severity": "warning",
                    "field": claim["field"],
                    "found": claim["found"] or claim["shown"],
                    "message": f"{claim['reason']} — \"{claim['shown'][:60]}\"",
                })

        cue["audit_flags"] = flags
        has_err = any(f["severity"] == "error" for f in flags)
        has_warn = any(f["severity"] == "warning" for f in flags)
        if has_err:
            error_count += 1
            flagged_ids.append(str(cue.get("id") or ""))
        elif has_warn:
            warning_count += 1
            flagged_ids.append(str(cue.get("id") or ""))

    return {
        "audited_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "reference_date": ref_dt.isoformat(),
        "reference_year": cur_year,
        "error_count": error_count,
        "warning_count": warning_count,
        "auto_healed_count": auto_healed_count,
        "flagged_count": len(flagged_ids),
        "flagged_cue_ids": flagged_ids,
    }


def generate_motion_cues(
    units: list[dict],
    provider: str = "gemini",
    api_key: str = "",
    model: str = "gemini-3.5-flash",
    density: str = "high",
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
    upgrade_briefs: Optional[list[dict]] = None,
    video_filename: str = "",
    template_rules: Optional[dict] = None,
    default_duration_sec: Optional[float] = None,
    script_text: str = "",
) -> tuple[list[dict], str]:
    """Run the AI Visual Director in parallel ~4-minute chapter chunks for fast (~10s) zero-timeout cue planning."""
    kept = [u for u in (units or []) if u.get("keep")]
    if not kept:
        return [], "no-speech"

    prov = (provider or "gemini").strip().lower()
    if prov not in ("gemini", "openai", "anthropic"):
        raise ValueError(f"Unsupported AI Director provider: {prov}")

    chunks = [kept] if density == "hook_only" else _chunk_kept_units(kept)

    def _run_one_chunk(idx_and_chunk: tuple[int, list[dict]]) -> tuple[list[dict], str]:
        idx, ch_units = idx_and_chunk
        ch_start = float(ch_units[0]["start"]) - 2.0
        ch_end = float(ch_units[-1]["end"]) + 2.0
        ch_reserved = [
            w for w in (reserved_windows or [])
            if float(w["end_sec"]) >= ch_start and float(w["start_sec"]) <= ch_end
        ]
        ch_upgrades = [
            ub for ub in (upgrade_briefs or [])
            if float(ub["end_sec"]) >= ch_start and float(ub["start_sec"]) <= ch_end
        ]
        prompt = build_director_prompt(
            ch_units,
            density=density,
            reserved_windows=ch_reserved,
            upgrade_briefs=ch_upgrades,
            is_body_chunk=(idx > 0),
            template_rules=template_rules,
            default_duration_sec=default_duration_sec,
            script_text=script_text,
        )
        if not prompt:
            return [], ""
        if prov == "gemini":
            raw, used_m = _call_gemini_director(prompt, api_key, model or "gemini-3.5-flash")
        elif prov == "openai":
            raw, used_m = _call_openai_director(prompt, api_key, model or "gpt-4.1")
        else:
            raw, used_m = _call_anthropic_director(prompt, api_key, model)
        return _extract_json_array(raw), used_m

    all_raw_cues: list[dict] = []
    used_models: list[str] = []
    last_err: Optional[Exception] = None

    if len(chunks) == 1:
        arr, um = _run_one_chunk((0, chunks[0]))
        all_raw_cues.extend(arr)
        if um:
            used_models.append(um)
    else:
        with ThreadPoolExecutor(max_workers=min(4, len(chunks))) as ex:
            futs = [ex.submit(_run_one_chunk, (i, ch)) for i, ch in enumerate(chunks)]
            for i, fut in enumerate(futs):
                try:
                    arr, um = fut.result()
                    all_raw_cues.extend(arr)
                    if um and um not in used_models:
                        used_models.append(um)
                except Exception as e:
                    log.warning("Motion Director chunk %d/%d failed: %s", i + 1, len(chunks), e)
                    last_err = e

    if not all_raw_cues and last_err is not None:
        raise last_err

    cues = normalize_and_enrich_cues(
        all_raw_cues,
        units,
        max_duration=max_duration,
        reserved_windows=reserved_windows,
        template_rules=template_rules,
    )
    labels.fix(cues, units, script_text)  # before the price chart is added, which goes by the tickers on the graphics
    figures.fill(cues)
    cues = ensure_mandatory_stock_price_trace(
        cues,
        units,
        max_duration=max_duration,
        reserved_windows=reserved_windows,
        video_filename=video_filename,
    )
    existing_opt_cnt = sum(1 for c in cues if c.get("optional_slot"))
    if existing_opt_cnt < 2:
        extra_opts = suggest_optional_wrapper_slots(
            units,
            existing_cues=cues,
            video_filename=video_filename,
            max_slots=max(0, 5 - existing_opt_cnt),
        )
        if extra_opts:
            cues = sorted(cues + extra_opts, key=lambda x: float(x.get("start_sec") or 0.0))
    repair_cues(cues)
    apply_look(cues)
    # Auto-audit & auto-heal stale-year hallucinations (e.g. Dec 2025 -> Dec 2026) before returning
    audit_summary = audit_motion_cues_against_transcript(
        cues, units, auto_heal_stale_years=True, script_text=script_text
    )
    log.info(
        "Motion Fact-Audit: %d auto-healed stale years, %d errors, %d warnings across %d cues",
        audit_summary["auto_healed_count"], audit_summary["error_count"], audit_summary["warning_count"], len(cues),
    )
    used_label = used_models[0] if used_models else (model or "gemini-3.5-flash")
    return cues, f"{prov}:{used_label}"


def parse_pasted_cue_plan(
    raw_json_text: str,
    units: list[dict],
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
    video_filename: str = "",
    template_rules: Optional[dict] = None,
    script_text: str = "",
) -> list[dict]:
    """Parse a JSON cue plan pasted from ChatGPT/Claude (zero-API setup workflow)."""
    raw_cues = _extract_json_array(raw_json_text)
    cues = normalize_and_enrich_cues(
        raw_cues,
        units,
        max_duration=max_duration,
        reserved_windows=reserved_windows,
        template_rules=template_rules,
    )
    labels.fix(cues, units, script_text)  # before the price chart is added, which goes by the tickers on the graphics
    figures.fill(cues)
    cues = ensure_mandatory_stock_price_trace(
        cues,
        units,
        max_duration=max_duration,
        reserved_windows=reserved_windows,
        video_filename=video_filename,
    )
    repair_cues(cues)
    apply_look(cues)
    audit_motion_cues_against_transcript(cues, units, auto_heal_stale_years=True, script_text=script_text)
    return cues


def _cue_hash(cue: dict, motion_style: Optional[dict] = None) -> str:
    props = dict(cue.get("props") or {})
    img_sig = ""
    img_p = (props.get("imagePath") or "").strip()
    if img_p and os.path.isfile(img_p):
        st = os.stat(img_p)
        img_sig = f"{st.st_size}:{int(st.st_mtime)}"
    payload_obj = {
        "template": cue.get("template"),
        "duration_sec": round(float(cue.get("duration_sec") or 5.0), 2),
        "transparent": bool(cue.get("transparent")),
        "props": props,
        "img_sig": img_sig,
        "sfx_v": 3,
        "handle_v": 3,
    }
    if cue.get("design_v"):
        payload_obj["design_v"] = cue["design_v"]
    payload_obj.update({k: cue[k] for k in LOOK_KEYS if cue.get(k)})
    if isinstance(motion_style, dict) and not is_default_motion_style(motion_style):
        payload_obj["style_sig"] = motion_style_signature(motion_style)
    payload = json.dumps(payload_obj, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def format_bytes(num_bytes: int) -> str:
    """Format byte size cleanly for UI buttons (e.g. '1.64 GB', '84 MB')."""
    n = max(0, int(num_bytes or 0))
    if n >= 1024 ** 3:
        return f"{n / (1024 ** 3):.2f} GB"
    if n >= 1024 ** 2:
        return f"{n / (1024 ** 2):.0f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


def compute_job_cache_bytes(cache_dir: Path) -> int:
    """Compute exact bytes used by ClipCutter's internal cache for a single Rough Cut job."""
    if not cache_dir or not cache_dir.is_dir():
        return 0
    total = 0
    try:
        for p in cache_dir.rglob("*"):
            if p.is_file() and not p.is_symlink():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def free_job_cache_space(cache_dir: Path, cfr_path: str = "") -> dict:
    """Manually delete ONLY ClipCutter's internal render/temp cache strictly inside cache_dir.

    NEVER touches original raw videos, Phase 3 folders, or exported Resolve .fcpxml/.srt files.
    """
    if not cache_dir or not cache_dir.is_dir():
        return {"freed_bytes": 0, "freed_label": "0 B", "remaining_bytes": 0, "cleared_cfr": False}

    root_resolved = cache_dir.resolve()
    before_bytes = compute_job_cache_bytes(root_resolved)
    cleared_cfr = False

    # 1. Remove rendered motion graphics folder (motion/)
    mot_dir = root_resolved / "motion"
    if mot_dir.is_dir() and mot_dir.resolve().parent == root_resolved:
        for item in mot_dir.iterdir():
            if item.name == "uploads":  # pictures he added himself; there may be no other copy
                continue
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
        if not any(mot_dir.iterdir()):
            mot_dir.rmdir()

    # 2. Remove temporary 16kHz Whisper audio WAV
    wav_f = root_resolved / "audio_16k.wav"
    if wav_f.is_file():
        try:
            wav_f.unlink()
        except OSError:
            pass

    # 3. Remove temporary CFR copy ONLY if it lives strictly inside cache_dir
    if cfr_path:
        try:
            cp = Path(cfr_path).resolve()
            if cp.is_file() and (cp.parent == root_resolved or root_resolved in cp.parents):
                cp.unlink()
                cleared_cfr = True
        except OSError:
            pass

    # Also remove any stray temp .mp4/.mov/.wav directly inside cache_dir
    for p in list(root_resolved.iterdir()):
        if p.is_file() and p.suffix.lower() in (".wav", ".mp4", ".mov") and p.resolve().parent == root_resolved:
            try:
                p.unlink()
                if cfr_path and Path(cfr_path).name == p.name:
                    cleared_cfr = True
            except OSError:
                pass

    after_bytes = compute_job_cache_bytes(root_resolved)
    freed = max(0, before_bytes - after_bytes)
    return {
        "freed_bytes": freed,
        "freed_label": format_bytes(freed),
        "remaining_bytes": after_bytes,
        "cleared_cfr": cleared_cfr,
    }


def _probe_video_duration_sec(file_path: str) -> float:
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(file_path)],
            capture_output=True, text=True, timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            return round(float(res.stdout.strip()), 3)
    except Exception:
        pass
    return 0.0


def compress_alpha_overlay_hevc(
    mov_path: Path,
    env: Optional[dict] = None,
    extend_handle_sec: float = MOTION_EXTEND_HANDLE_SEC,
) -> bool:
    """Compress a ProRes 4444 alpha .mov into Apple Silicon HEVC-with-Alpha (~50-90x smaller, native macOS/Resolve)
    and append a seamless hold-tail handle (+10s) so clips can be dragged longer or shorter in DaVinci Resolve.

    Atomically replaces mov_path ONLY if transcoding succeeds cleanly; falls back safely to ProRes on any error.
    """
    if not mov_path.is_file() or os.uname().sysname != "Darwin":
        return False
    tmp_out = mov_path.with_suffix(".hevc_tmp.mov")
    # CRITICAL: Apple HEVC-with-Alpha (hvc1) + DaVinci Resolve REQUIRE premultiplied alpha.
    # Remotion's ProRes 4444 (yuva444p10le) outputs straight (un-premultiplied) alpha; feeding
    # straight RGB into hevc_videotoolbox leaves R=255,G=255 on low-alpha glow/shadow pixels,
    # producing giant neon-yellow contour blobs in DaVinci Resolve!
    vf_chain = ["format=rgba", "premultiply=inplace=1", "format=bgra"]
    if extend_handle_sec and extend_handle_sec > 0.1:
        vf_chain.append(f"tpad=stop_mode=clone:stop_duration={extend_handle_sec:.2f}")
    vf_args = ["-vf", ",".join(vf_chain)]
    cmd = [
        "ffmpeg", "-y", "-i", str(mov_path),
        *vf_args,
        "-c:v", "hevc_videotoolbox", "-pix_fmt", "bgra",
        "-alpha_quality", "0.95", "-b:v", "6M", "-tag:v", "hvc1",
        "-an", "-movflags", "+faststart",
        str(tmp_out),
    ]
    try:
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=75)
        if res.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 10_000:
            os.replace(tmp_out, mov_path)
            return True
    except Exception as e:
        log.warning("HEVC-with-Alpha transcode skipped for %s (keeping ProRes 4444): %s", mov_path.name, e)
    finally:
        if tmp_out.exists():
            try:
                tmp_out.unlink()
            except OSError:
                pass
    return False


def append_opaque_tail_handle(
    mp4_path: Path,
    extend_handle_sec: float = MOTION_EXTEND_HANDLE_SEC,
    env: Optional[dict] = None,
) -> bool:
    """Append a seamless hold-tail handle (+10s) to an opaque H.264 .mp4 so DaVinci Resolve clips drag longer cleanly."""
    if not mp4_path.is_file() or not extend_handle_sec or extend_handle_sec <= 0.1:
        return False
    tmp_out = mp4_path.with_suffix(".handle_tmp.mp4")
    encoders = (
        ["-c:v", "h264_videotoolbox", "-b:v", "8M"]
        if os.uname().sysname == "Darwin"
        else ["-c:v", "libx264", "-crf", "16", "-preset", "fast"]
    )
    fallback_enc = ["-c:v", "libx264", "-crf", "16", "-preset", "fast"]
    for enc in (encoders, fallback_enc):
        cmd = [
            "ffmpeg", "-y", "-i", str(mp4_path),
            "-vf", f"tpad=stop_mode=clone:stop_duration={extend_handle_sec:.2f}",
            *enc, "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
            str(tmp_out),
        ]
        try:
            res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
            if res.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 10_000:
                os.replace(tmp_out, mp4_path)
                return True
        except Exception as e:
            log.warning("Opaque tail handle skipped for %s: %s", mp4_path.name, e)
        finally:
            if tmp_out.exists():
                try:
                    tmp_out.unlink()
                except OSError:
                    pass
    return False


def _build_remotion_runtime(engine_dir: Path) -> tuple[list[str], dict]:
    """Locate native Apple Silicon ARM64 Node + Remotion CLI and pin ESBUILD_BINARY_PATH."""
    env = os.environ.copy()
    path_dirs: list[str] = []

    # 1. Prefer nvm Node installations (pure arm64 on Apple Silicon), newest version first
    nvm_root = Path.home() / ".nvm" / "versions" / "node"
    node_bin: Optional[Path] = None
    if nvm_root.is_dir():
        vers = sorted(nvm_root.iterdir(), key=lambda p: p.name, reverse=True)
        for v in vers:
            cand = v / "bin" / "node"
            if cand.is_file():
                path_dirs.append(str(v / "bin"))
                if node_bin is None:
                    node_bin = cand

    for d in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
        if os.path.isdir(d) and d not in path_dirs:
            path_dirs.append(d)
        if node_bin is None and os.path.isfile(os.path.join(d, "node")):
            node_bin = Path(d) / "node"

    cur_path = env.get("PATH", "")
    env["PATH"] = ":".join(path_dirs + ([cur_path] if cur_path else []))

    # Pin esbuild binary explicitly to darwin-arm64 so Rosetta/universal Node never looks for darwin-x64
    arm_esbuild = engine_dir / "node_modules" / "@esbuild" / "darwin-arm64" / "bin" / "esbuild"
    if arm_esbuild.is_file():
        env["ESBUILD_BINARY_PATH"] = str(arm_esbuild)

    remotion_bin = engine_dir / "node_modules" / ".bin" / "remotion"
    base_cmd: list[str]
    if os.uname().sysname == "Darwin" and arm_esbuild.is_file() and node_bin is not None:
        base_cmd = ["/usr/bin/arch", "-arm64", str(node_bin), str(remotion_bin)]
    elif node_bin is not None:
        base_cmd = [str(node_bin), str(remotion_bin)]
    else:
        base_cmd = [str(remotion_bin)]
    return base_cmd, env


def _cue_file_prefix(cue: dict) -> str:
    """File names say which look was rendered; the Resolve export reads it to frame Tevis's camera."""
    return f"{cue['id']}_{cue['template']}{'-clean' if cue.get('look') == 'clean' else ''}_"


def expected_cue_output_path(
    cue: dict,
    out_dir: Path,
    motion_style: Optional[dict] = None,
) -> tuple[Path, str, bool]:
    """Return canonical (output_file, content_hash, is_overlay) for a motion cue."""
    h = _cue_hash(cue, motion_style=motion_style)
    is_overlay = bool(cue.get("transparent") or cue.get("template") in OVERLAY_TEMPLATES)
    ext = ".mov" if is_overlay else ".mp4"
    out_file = out_dir / f"{_cue_file_prefix(cue)}{h}{ext}"
    return out_file, h, is_overlay


def find_existing_cue_media(
    cue: dict,
    out_dir: Path,
    motion_style: Optional[dict] = None,
) -> Optional[Path]:
    """Locate the best existing rendered media file for a cue (current hash, saved path, or prior version on disk)."""
    if not isinstance(cue, dict) or not cue.get("id") or not cue.get("template"):
        return None
    out_file, _, is_overlay = expected_cue_output_path(cue, out_dir, motion_style=motion_style)
    if out_file.is_file() and out_file.stat().st_size > 10_000:
        return out_file
    saved = (cue.get("rendered_path") or "").strip()
    if saved:
        sp = Path(saved)
        if sp.is_file() and sp.stat().st_size > 10_000 and ".rendering." not in sp.name:
            return sp
    if out_dir.is_dir():
        ext = ".mov" if is_overlay else ".mp4"
        prefix = _cue_file_prefix(cue)
        cands = [
            p for p in out_dir.iterdir()
            if p.is_file()
            and p.name.startswith(prefix)
            and p.suffix.lower() == ext
            and ".rendering." not in p.name
            and not p.name.endswith(".hevc_tmp.mov")
            and not p.name.endswith(".handle_tmp.mp4")
            and p.stat().st_size > 10_000
        ]
        if cands:
            cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            return cands[0]
    return None


_AVF_FRAME_SWIFT = r"""
import Foundation
import AVFoundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

let args = CommandLine.arguments
guard args.count >= 4 else { exit(2) }
let url = URL(fileURLWithPath: args[1])
let outPath = args[2]
let sec = Double(args[3]) ?? 2.5
let navyBg = (args.count >= 5 && args[4] == "navy")

let asset = AVURLAsset(url: url)
let gen = AVAssetImageGenerator(asset: asset)
gen.appliesPreferredTrackTransform = true
gen.requestedTimeToleranceBefore = CMTime(seconds: 0.25, preferredTimescale: 600)
gen.requestedTimeToleranceAfter = CMTime(seconds: 0.25, preferredTimescale: 600)
let t = CMTime(seconds: sec, preferredTimescale: 600)
let cg = try gen.copyCGImage(at: t, actualTime: nil)

var finalImg = cg
if navyBg {
    let w = cg.width
    let h = cg.height
    let cs = CGColorSpaceCreateDeviceRGB()
    if let ctx = CGContext(
        data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
        space: cs, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) {
        ctx.setFillColor(red: 5.0/255.0, green: 11.0/255.0, blue: 47.0/255.0, alpha: 1.0)
        ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: w, height: h))
        if let composed = ctx.makeImage() {
            finalImg = composed
        }
    }
}

guard let dest = CGImageDestinationCreateWithURL(
    URL(fileURLWithPath: outPath) as CFURL,
    UTType.png.identifier as CFString, 1, nil
) else { exit(3) }
CGImageDestinationAddImage(dest, finalImg, nil)
guard CGImageDestinationFinalize(dest) else { exit(4) }
"""
_AVF_BIN_LOCK = threading.Lock()


def _ensure_avf_frame_bin() -> Optional[Path]:
    """Compile and cache a tiny native macOS AVFoundation frame extractor for HEVC-with-Alpha .mov stills."""
    if os.uname().sysname != "Darwin":
        return None
    bin_dir = APP_DIR / "bin"
    bin_path = bin_dir / "cc_avf_frame_v1"
    if bin_path.is_file() and os.access(bin_path, os.X_OK):
        return bin_path
    with _AVF_BIN_LOCK:
        if bin_path.is_file() and os.access(bin_path, os.X_OK):
            return bin_path
        swiftc = shutil.which("swiftc")
        if not swiftc:
            return None
        bin_dir.mkdir(parents=True, exist_ok=True)
        src_tmp = bin_dir / f"cc_avf_frame_{uuid.uuid4().hex[:6]}.swift"
        out_tmp = bin_dir / f"cc_avf_frame_{uuid.uuid4().hex[:6]}.bin"
        try:
            src_tmp.write_text(_AVF_FRAME_SWIFT, encoding="utf-8")
            res = subprocess.run([swiftc, "-O", str(src_tmp), "-o", str(out_tmp)], capture_output=True, text=True, timeout=45)
            if res.returncode == 0 and out_tmp.is_file():
                os.chmod(out_tmp, 0o755)
                os.replace(out_tmp, bin_path)
                return bin_path
        except Exception as e:
            log.warning("Could not compile AVFoundation frame helper: %s", e)
        finally:
            for p in (src_tmp, out_tmp):
                if p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass
    return None


def extract_motion_cue_still_png(
    cue: dict,
    out_dir: Path,
    navy_bg: bool = False,
) -> Optional[Path]:
    """Extract & cache a crisp 1920x1080 peak-settled PNG still frame from a rendered motion cue clip."""
    media = find_existing_cue_media(cue, out_dir)
    if not media:
        return None
    stills_dir = out_dir / "stills"
    stills_dir.mkdir(parents=True, exist_ok=True)
    suffix = "_v2_navy.png" if navy_bg else "_v2.png"
    still_path = stills_dir / f"{media.stem}{suffix}"
    if still_path.is_file() and still_path.stat().st_size > 2_000:
        if still_path.stat().st_mtime >= media.stat().st_mtime:
            return still_path

    # Pick a settled frame (~55% into authored cue duration, after entrance animations finish & before any exit fade)
    dur = _probe_video_duration_sec(str(media))
    authored_dur = float(cue.get("duration_sec") or 5.0)
    settled = 0.9 if "-clean_" in media.name else 0.55  # clean graphics keep building for most of their time
    if dur > 0.5:
        seek_sec = min(max(1.8, authored_dur * settled), max(0.3, dur - 0.8))
    else:
        seek_sec = max(1.0, authored_dur * 0.5)

    tmp_png = still_path.with_name(f"{still_path.stem}.tmp_{uuid.uuid4().hex[:6]}.png")
    try:
        is_overlay = bool(cue.get("transparent") or cue.get("template") in OVERLAY_TEMPLATES) or media.suffix.lower() == ".mov"
        # For HEVC-with-Alpha / ProRes 4444 .mov overlays on macOS, use native AVFoundation so real alpha decodes cleanly!
        if is_overlay and os.uname().sysname == "Darwin":
            avf_bin = _ensure_avf_frame_bin()
            if avf_bin:
                avf_args = [str(avf_bin), str(media), str(tmp_png), f"{seek_sec:.2f}"]
                if navy_bg:
                    avf_args.append("navy")
                res_avf = subprocess.run(avf_args, capture_output=True, text=True, timeout=15)
                if res_avf.returncode == 0 and tmp_png.is_file() and tmp_png.stat().st_size > 2_000:
                    os.replace(tmp_png, still_path)
                    return still_path

        if navy_bg and is_overlay:
            # Reset PTS on seeked input so overlay filter aligns cleanly at t=0
            cmd = [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "color=c=0x050B2F:s=1920x1080:d=1",
                "-ss", f"{seek_sec:.2f}", "-i", str(media),
                "-filter_complex", "[1:v]setpts=PTS-STARTPTS[ov];[0:v][ov]overlay=0:0:shortest=1",
                "-frames:v", "1",
                str(tmp_png),
            ]
        else:
            cmd = [
                "ffmpeg", "-y",
                "-ss", f"{seek_sec:.2f}",
                "-i", str(media),
                "-frames:v", "1",
                str(tmp_png),
            ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if res.returncode == 0 and tmp_png.is_file() and tmp_png.stat().st_size > 2_000:
            os.replace(tmp_png, still_path)
            return still_path
        cmd_fb = ["ffmpeg", "-y", "-ss", "0.50", "-i", str(media), "-frames:v", "1", str(tmp_png)]
        res2 = subprocess.run(cmd_fb, capture_output=True, text=True, timeout=20)
        if res2.returncode == 0 and tmp_png.is_file() and tmp_png.stat().st_size > 2_000:
            os.replace(tmp_png, still_path)
            return still_path
    except Exception as e:
        log.warning("Still PNG extraction failed for %s: %s", media.name, e)
    finally:
        if tmp_png.exists():
            try:
                tmp_png.unlink()
            except OSError:
                pass
    return None


def _terminate_proc_group(proc: subprocess.Popen) -> None:
    """Cleanly terminate a Remotion child process and any Chromium helpers in its session."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=3.0)
    except Exception:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


_RENDERING: Counter = Counter()  # folders a graphic is being made in right now, also when it's just the one he edited


def reconcile_motion_cues_with_disk(
    cues: list[dict],
    out_dir: Path,
    is_running: bool = False,
    verify_probe: bool = False,
    motion_style: Optional[dict] = None,
) -> dict:
    """Reconcile motion cue statuses with completed files on disk for crash-safe Resume.

    - Cleans stale `*.rendering.*`, `*.hevc_tmp.mov`, and `*.handle_tmp.mp4` temp files when idle.
    - Auto-recovers any valid hash-matched clip already on disk (even if the app crashed before DB save).
    - Removes corrupt/truncated clips when `verify_probe=True` so they re-render cleanly.
    - Clears stuck `rendering` badges when no render worker is active.
    """
    cleaned_tmp = 0
    recovered = 0
    invalidated = 0

    # The graphics list calls this every time it refreshes. A file that is still being made is not a leftover.
    if not is_running and not _RENDERING[str(out_dir)] and out_dir.is_dir():
        for p in out_dir.iterdir():
            if not p.is_file():
                continue
            name = p.name
            if ".rendering." in name or name.endswith(".hevc_tmp.mov") or name.endswith(".handle_tmp.mp4"):
                try:
                    p.unlink()
                    cleaned_tmp += 1
                except OSError:
                    pass

    for cue in (cues or []):
        if not isinstance(cue, dict) or not cue.get("id") or not cue.get("template"):
            continue
        out_file, h, _ = expected_cue_output_path(cue, out_dir, motion_style=motion_style)
        has_file = out_file.is_file() and out_file.stat().st_size > 10_000
        if has_file and (verify_probe or cue.get("status") != "rendered" or cue.get("render_hash") != h):
            # Verify integrity with ffprobe before trusting a recovered or unconfirmed clip
            dur = _probe_video_duration_sec(str(out_file))
            if dur < 0.5:
                try:
                    out_file.unlink()
                except OSError:
                    pass
                has_file = False
                invalidated += 1
            else:
                if not cue.get("native_duration_sec"):
                    cue["native_duration_sec"] = dur

        if has_file:
            was_rendered = (cue.get("status") == "rendered" and cue.get("render_hash") == h and cue.get("rendered_path") == str(out_file))
            cue["rendered_path"] = str(out_file)
            cue["render_hash"] = h
            cue["status"] = "rendered"
            cue["has_preview"] = True
            cue.pop("error", None)
            if not was_rendered:
                recovered += 1
        else:
            legacy_media = find_existing_cue_media(cue, out_dir, motion_style=motion_style) if not verify_probe else None
            if legacy_media:
                # Preserve visual preview & PNG download for slides rendered under a prior cache version
                cue["has_preview"] = True
                cue["rendered_path"] = str(legacy_media)
                if not is_running and cue.get("status") == "rendering":
                    cue["status"] = "planned"
            else:
                cue["has_preview"] = False
                if cue.get("status") == "rendered":
                    cue["status"] = "planned"
                    cue["rendered_path"] = ""
                    cue["render_hash"] = ""
                    invalidated += 1
                elif not is_running and cue.get("status") == "rendering":
                    cue["status"] = "planned"

    enabled = [c for c in (cues or []) if isinstance(c, dict) and c.get("enabled") and not factlock.left_out(c)]
    rendered_cnt = sum(1 for c in enabled if c.get("status") == "rendered")
    error_cnt = sum(1 for c in enabled if c.get("status") == "error")
    remaining_cnt = len(enabled) - rendered_cnt
    return {
        "total_enabled": len(enabled),
        "rendered_count": rendered_cnt,
        "error_count": error_cnt,
        "remaining_count": remaining_cnt,
        "recovered_count": recovered,
        "invalidated_count": invalidated,
        "cleaned_tmp_count": cleaned_tmp,
    }


def _optimal_remotion_concurrency() -> int:
    """Pick optimal Remotion Chromium tab concurrency for the host CPU without starving hardware encoders."""
    cpus = os.cpu_count() or 8
    if cpus >= 12:
        return 8
    if cpus >= 8:
        return 6
    return 4


def _build_node_batch_cmd(
    engine_dir: Path,
    base_cmd: list[str],
    serve_url: str,
    concurrency: int,
) -> Optional[list[str]]:
    """Build native ARM64 Node command for persistent batch_render.mjs if installed."""
    worker_js = engine_dir / "batch_render.mjs"
    renderer_pkg = engine_dir / "node_modules" / "@remotion" / "renderer"
    if not worker_js.is_file() or not renderer_pkg.is_dir():
        return None
    if len(base_cmd) >= 2 and "remotion" in Path(base_cmd[-1]).name.lower():
        node_prefix = base_cmd[:-1]
    else:
        node_bin = shutil.which("node")
        if not node_bin:
            return None
        node_prefix = [node_bin]
    return node_prefix + [
        str(worker_js),
        f"--serve-url={serve_url}",
        f"--concurrency={concurrency}",
    ]


class _PersistentRemotionWorker:
    """Manages one warm Headless Chrome Remotion Node worker across a whole batch of clips."""

    PREFIX = "__CC_BATCH__:"

    def __init__(self, cmd: list[str], cwd: Path, env: dict):
        self.cmd = cmd
        self.cwd = cwd
        self.env = env
        self.proc: Optional[subprocess.Popen] = None
        self._events: queue.Queue = queue.Queue()
        self.layout: list[dict] = []  # where the text was in the last clip, see cc_layout.py
        self._stderr_tail: list[str] = []
        self._reader_thread: Optional[threading.Thread] = None
        self._stderr_thread: Optional[threading.Thread] = None

    def start(self, cancel_event: Optional[threading.Event] = None, timeout: float = 30.0) -> bool:
        try:
            self.proc = subprocess.Popen(
                self.cmd,
                cwd=str(self.cwd),
                env=self.env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                start_new_session=True,
            )
        except Exception as e:
            log.warning("Could not spawn persistent Remotion worker: %s", e)
            return False

        def _read_stdout():
            assert self.proc is not None and self.proc.stdout is not None
            try:
                for line in self.proc.stdout:
                    s = line.strip()
                    if s.startswith(self.PREFIX):
                        try:
                            self._events.put(json.loads(s[len(self.PREFIX):]))
                        except Exception:
                            pass
            except Exception:
                pass
            finally:
                self._events.put({"event": "eof"})

        def _read_stderr():
            assert self.proc is not None and self.proc.stderr is not None
            try:
                for line in self.proc.stderr:
                    self._stderr_tail.append(line.rstrip())
                    if len(self._stderr_tail) > 25:
                        self._stderr_tail.pop(0)
            except Exception:
                pass

        self._reader_thread = threading.Thread(target=_read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=_read_stderr, daemon=True)
        self._reader_thread.start()
        self._stderr_thread.start()

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cancel_event and cancel_event.is_set():
                self.close(force=True)
                return False
            try:
                ev = self._events.get(timeout=0.15)
            except queue.Empty:
                if self.proc.poll() is not None:
                    break
                continue
            if ev.get("event") == "ready":
                return True
            if ev.get("event") in ("fatal", "eof"):
                log.warning("Persistent Remotion worker exited during startup: %s", ev.get("error") or "\n".join(self._stderr_tail[-5:]))
                self.close(force=True)
                return False
        self.close(force=True)
        return False

    def render_clip(
        self,
        job_payload: dict,
        cancel_event: Optional[threading.Event] = None,
        timeout: float = 180.0,
    ) -> tuple[str, str]:
        """Submit one clip to the warm worker. Returns ('ok'|'cancelled'|'error', detail)."""
        if cancel_event and cancel_event.is_set():
            return ("cancelled", "")
        if not self.proc or self.proc.poll() is not None or not self.proc.stdin:
            return ("error", "Persistent Remotion worker is not running")
        try:
            self.proc.stdin.write(json.dumps(job_payload) + "\n")
            self.proc.stdin.flush()
        except Exception as e:
            return ("error", f"Failed sending clip to worker: {e}")

        target_id = str(job_payload.get("id") or "")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if cancel_event and cancel_event.is_set():
                self.close(force=True)
                return ("cancelled", "")
            try:
                ev = self._events.get(timeout=0.15)
            except queue.Empty:
                if self.proc.poll() is not None:
                    return ("error", (" ".join(self._stderr_tail[-4:]) or "Remotion worker exited unexpectedly")[-300:])
                continue
            etype = ev.get("event")
            if etype == "done" and (not target_id or ev.get("id") == target_id):
                self.layout = ev.get("layout") or []
                return ("ok", f"{ev.get('elapsed_sec', 0)}s")
            if etype == "error" and (not target_id or ev.get("id") == target_id):
                return ("error", str(ev.get("error") or "Remotion render failed")[-300:])
            if etype in ("fatal", "eof"):
                return ("error", (str(ev.get("error") or "") or " ".join(self._stderr_tail[-4:]) or "Remotion worker crashed")[-300:])
        self.close(force=True)
        return ("error", "Remotion clip render timed out after 180s")

    def close(self, force: bool = False) -> None:
        if not self.proc:
            return
        proc = self.proc
        self.proc = None
        if not force and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.write('{"cmd":"quit"}\n')
                    proc.stdin.flush()
                    proc.stdin.close()
                proc.wait(timeout=4.0)
            except Exception:
                _terminate_proc_group(proc)
        else:
            _terminate_proc_group(proc)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream:
                try:
                    stream.close()
                except Exception:
                    pass


# Future Performance Path (Option B — Logged per Tevis's request, not active in Option A):
#   Smart Settle-Frame Hold Rendering: once each template's entrance animations are guaranteed 100% settled
#   (dynamically computed per template + props with generous safety padding so no item ever freezes mid-entry),
#   render only the animated window in Chrome and hold the settled frame via hardware ffmpeg `tpad` to
#   `duration_sec + MOTION_EXTEND_HANDLE_SEC` (~4.5-5.5x speedup vs original CLI; trades only ambient glow drift).
def _stage_cue_media(cue: dict, root: Path, tag: str) -> tuple[dict, Optional[Path]]:
    """Copy a cue's screenshot or logo where Chrome can load it. Returns (props to render, the copy to delete after)."""
    props = dict(cue.get("props") or {})
    if cue.get("logos"):
        import cc_logos

        props["logos"] = cc_logos.for_props(props)
    if price_history_missing(cue):
        raise FileNotFoundError(f"No price history was found for {props.get('ticker') or 'this chart'}. Check the ticker.")
    if cue["template"] == "media_showcase":
        source, field = (props.get("imagePath") or "").strip(), "stageFile"
        if not source or not os.path.isfile(source):
            raise FileNotFoundError(f"Source screenshot missing on disk: {source}")
        name = f"{cue['id']}_{tag}{Path(source).suffix.lower() or '.png'}"
    elif cue["template"] == "call_receipt":
        if len(props.get("pricePoints") or []) < 2:
            raise FileNotFoundError(f"No prices were found for {props.get('ticker') or 'this ticker'} since that day.")
        source, field = (props.get("clipPath") or "").strip(), "clipStageFile"
        if not source or not os.path.isfile(source):
            return props, None  # his words and the date carry it
        name = f"{cue['id']}_{tag}.mp4"
    elif cue["template"] in ("stock_price_trace", "stock_drawdown_chart", "pip_chart_frame"):
        source, field = (props.get("logoPath") or "").strip(), "logoStageFile"
        if not source and props.get("ticker"):
            source = fetch_ticker_logo(str(props["ticker"]))
        if not source or not os.path.isfile(source):
            return props, None
        name = f"logo_{cue['id']}_{tag}.png"
    else:
        return props, None
    # The engine folder always serves from public/; a bundle may or may not have one.
    public = root / "public"
    stage = (public if public.is_dir() or not (root / "index.html").is_file() else root) / "stage"
    stage.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, stage / name)
    props[field] = f"stage/{name}"
    return props, stage / name


def _pick_tags(pending: list[dict], cues: list[dict], around: Optional[list], worker: "_PersistentRemotionWorker", root: Path, out_dir: Path,
               style: Optional[dict], cancel_event: Optional[threading.Event]) -> None:
    """Choose the slides that get his picture, X handle and Subscribe. Draws small checks with the renderer that is already running."""
    import cc_slide_frame

    def corner(cue: dict) -> str:
        staged = None
        try:
            props, staged = _stage_cue_media(cue, root, "corner")
            inputs = {"template": cue["template"], "durationSec": float(cue.get("duration_sec") or 5.0), "transparent": False, "look": cue.get("look") or "", "props": props}
            if style is not None:
                inputs["style"] = style
            return cc_slide_frame.find_corner(cue, inputs, lambda bare, frame, path: worker.render_clip(
                {"id": cue["id"], "compositionId": "DynamicMotionClip", "outputLocation": str(path), "inputProps": bare,
                 "still": True, "frame": frame, "isOverlay": False}, cancel_event=cancel_event, timeout=60.0)[0] == "ok", out_dir)
        except OSError:  # the render itself reports a missing picture
            return ""
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)

    cc_slide_frame.pick(pending, cues, around, corner)


def render_motion_stills(cues: list[dict], out_dir: Path, motion_style: Optional[dict] = None) -> dict[str, str]:
    """Draw one settled 1920x1080 frame per cue without rendering video. Returns {cue id: png path}."""
    import cc_slide_frame
    from cc_short_video import _get_cached_short_remotion_bundle  # one bundle holds both compositions

    engine_dir = find_motion_engine_dir()
    if not engine_dir:
        raise RuntimeError("Local Remotion motion_engine not found — ensure motion_engine/node_modules is installed.")
    out_dir.mkdir(parents=True, exist_ok=True)
    base_cmd, env = _build_remotion_runtime(engine_dir)
    concurrency = _optimal_remotion_concurrency()
    bundle_dir = _get_cached_short_remotion_bundle(engine_dir, base_cmd, env)
    batch_cmd = _build_node_batch_cmd(engine_dir, base_cmd, str(bundle_dir), concurrency)
    worker = _PersistentRemotionWorker(batch_cmd, cwd=engine_dir, env=env) if batch_cmd else None
    if worker is None or not worker.start():
        raise RuntimeError("The graphics engine didn't start.")
    style = normalize_motion_style(motion_style) if isinstance(motion_style, dict) and motion_style else None
    done: dict[str, str] = {}
    try:
        for cue in cues:
            h = _cue_hash(cue, motion_style=style)
            out_png = out_dir / f"{cue['id']}_{h}.png"
            staged: Optional[Path] = None
            try:
                props, staged = _stage_cue_media(cue, bundle_dir, h)
                duration = float(cue.get("duration_sec") or 5.0)
                overlay = bool(cue.get("transparent"))
                inputs = {"template": cue["template"], "durationSec": duration, "transparent": overlay, "props": props,
                          "look": cue.get("look") or ""}
                if style is not None:
                    inputs["style"] = style
                inputs = cc_slide_frame.dress(cue, inputs)
                status, detail = worker.render_clip({
                    "id": cue["id"], "compositionId": "DynamicMotionClip", "outputLocation": str(out_png),
                    "inputProps": inputs, "still": True, "frame": int(duration * 30 * 0.8), "isOverlay": overlay,
                    "concurrency": concurrency,
                }, timeout=60.0)
                if status == "ok" and out_png.is_file():
                    done[cue["id"]] = str(out_png)
                else:
                    log.warning("Still for %s failed: %s", cue.get("label"), detail)
            except FileNotFoundError as e:
                log.warning("Still for %s failed: %s", cue.get("label"), e)
            finally:
                if staged is not None:
                    staged.unlink(missing_ok=True)
    finally:
        worker.close()
    return done


def render_motion_cues_batch(cues: list[dict], out_dir: Path, *args: Any, **kwargs: Any) -> list[dict]:
    """Make the graphics (see _render_batch), with their folder marked as in use for as long as it takes."""
    _RENDERING[str(out_dir)] += 1
    try:
        return _render_batch(cues, out_dir, *args, **kwargs)
    finally:
        _RENDERING[str(out_dir)] -= 1


def _render_batch(
    cues: list[dict],
    out_dir: Path,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    save_cb: Optional[Callable[[list[dict]], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    active_proc_cb: Optional[Callable[[Optional[subprocess.Popen]], None]] = None,
    only_cue_ids: Optional[set[str]] = None,
    motion_style: Optional[dict] = None,
    title_times: Optional[list] = None,
) -> list[dict]:
    """Render enabled motion cues locally via Remotion (Option A: warm persistent browser + overlapped VideoToolbox ffmpeg + atomic Resume).

    title_times: when the title and subscribe page play, for a whole video. Leave it out for one graphic on its own.
    """
    import cc_slide_frame

    engine_dir = find_motion_engine_dir()
    if not engine_dir:
        raise RuntimeError(
            "Local Remotion motion_engine not found — ensure motion_engine/node_modules is installed."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    effective_style = normalize_motion_style(motion_style) if isinstance(motion_style, dict) and motion_style else None

    # First reconcile with disk: recover any valid finished clips, clean crashed .rendering temp files,
    # and remove any truncated/corrupt legacy clips before deciding what needs rendering.
    summary = reconcile_motion_cues_with_disk(
        cues, out_dir, is_running=False, verify_probe=True, motion_style=effective_style
    )
    if (summary["recovered_count"] or summary["invalidated_count"]) and save_cb:
        save_cb(cues)

    enabled_cues = [c for c in cues if c.get("enabled") and not factlock.left_out(c)]
    if only_cue_ids:
        target_cues = [c for c in enabled_cues if c.get("id") in only_cue_ids]
    else:
        target_cues = enabled_cues

    total = len(enabled_cues)
    if total == 0 or not target_cues:
        return cues

    base_cmd, env = _build_remotion_runtime(engine_dir)
    concurrency = _optimal_remotion_concurrency()
    checking = bool(load_config().get("check_graphics", True))

    # Check which target cues actually still need rendering
    pending_cues = []
    for c in target_cues:
        out_file, h, _ = expected_cue_output_path(c, out_dir, motion_style=effective_style)
        is_cached = (
            not only_cue_ids
            and not price_history_missing(c)
            and out_file.is_file()
            and out_file.stat().st_size > 10_000
            and c.get("render_hash") == h
            and c.get("status") == "rendered"
        )
        if not is_cached:
            pending_cues.append(c)

    already_done = sum(1 for c in enabled_cues if c.get("status") == "rendered" and c not in pending_cues)
    needs_render = len(pending_cues) > 0

    if not needs_render:
        if progress_cb:
            progress_cb(total, total, f"All {total} graphic(s) already rendered & verified on disk!")
        return cues

    bundle_dir: Optional[Path] = None
    entry_target = "src/index.ts"
    if needs_render:
        if cancel_event and cancel_event.is_set():
            return cues
        if progress_cb:
            resume_prefix = f"Resuming ({already_done}/{total} cached) — " if already_done > 0 else ""
            progress_cb(already_done, total, f"{resume_prefix}Preparing local Royal Navy & Gold motion engine…")
        tmp_b = Path(tempfile.mkdtemp(prefix="cc_remotion_bundle_"))
        try:
            bres = subprocess.run(
                base_cmd + ["bundle", "src/index.ts", f"--out-dir={tmp_b}"],
                cwd=str(engine_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if bres.returncode == 0 and (tmp_b / "index.html").exists():
                bundle_dir = tmp_b
                entry_target = str(tmp_b)
            else:
                log.warning("Remotion pre-bundle fallback to src/index.ts: %s", (bres.stderr or bres.stdout or "")[-220:])
                shutil.rmtree(tmp_b, ignore_errors=True)
        except Exception:
            shutil.rmtree(tmp_b, ignore_errors=True)
            raise

    # Start persistent warm Remotion Chrome worker when pre-bundle succeeded (Option A fast path!)
    worker: Optional[_PersistentRemotionWorker] = None
    if bundle_dir is not None:
        batch_cmd = _build_node_batch_cmd(engine_dir, base_cmd, str(bundle_dir), concurrency)
        if batch_cmd:
            cand = _PersistentRemotionWorker(batch_cmd, cwd=engine_dir, env=env)
            if cand.start(cancel_event=cancel_event):
                worker = cand
                if active_proc_cb and worker.proc:
                    active_proc_cb(worker.proc)
            else:
                log.info("Persistent Remotion worker unavailable — falling back cleanly to CLI render path")

    if worker is not None:
        _pick_tags(pending_cues, enabled_cues, title_times, worker, bundle_dir, out_dir, effective_style, cancel_event)

    state_lock = threading.Lock()
    post_futures: list = []

    def _finalize_clip(
        cue_ref: dict,
        tmp_path: Path,
        final_path: Path,
        cue_hash: str,
        is_ov: bool,
        staged_p: Optional[Path],
        samples: Optional[list] = None,
    ) -> None:
        try:
            notes = layout.look_over(cue_ref, samples, layout.frame_of(str(tmp_path))) if samples else []
            if is_ov:
                compress_alpha_overlay_hevc(tmp_path, env=env, extend_handle_sec=MOTION_EXTEND_HANDLE_SEC)
            else:
                append_opaque_tail_handle(tmp_path, extend_handle_sec=0.2 if _moving_tail_sec(cue_ref) else MOTION_EXTEND_HANDLE_SEC, env=env)
            nat_d = _probe_video_duration_sec(str(tmp_path))
            with state_lock:
                if nat_d < 0.5:
                    cue_ref["status"] = "error"
                    cue_ref["error"] = "Rendered video file failed duration verification — retry clip."
                else:
                    os.replace(tmp_path, final_path)
                    cue_ref["rendered_path"] = str(final_path)
                    cue_ref["native_duration_sec"] = nat_d or round(float(cue_ref.get("duration_sec") or 5.5) + MOTION_EXTEND_HANDLE_SEC, 2)
                    cue_ref["render_hash"] = cue_hash
                    cue_ref["status"] = "rendered"
                    cue_ref["has_preview"] = True
                    cue_ref["layout"] = {"for": cue_hash, "notes": notes}
                    cue_ref.pop("error", None)
                done_now = sum(1 for c in enabled_cues if c.get("status") == "rendered")
                if progress_cb:
                    progress_cb(done_now, total, f"Done {done_now}/{total}: {cue_ref.get('label', cue_ref['template'])}")
                if save_cb:
                    save_cb(cues)
        except Exception as fe:
            log.error("Post-processing failed for cue %s: %s", cue_ref.get("id"), fe)
            with state_lock:
                cue_ref["status"] = "error"
                cue_ref["error"] = str(fe)[:260]
                if save_cb:
                    save_cb(cues)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            if staged_p and staged_p.exists():
                try:
                    staged_p.unlink()
                except OSError:
                    pass

    # Dedicated hardware VideoToolbox post-processing pool (runs in parallel with Remotion on separate Apple media engines!)
    post_pool = ThreadPoolExecutor(max_workers=2)
    started_count = already_done
    try:
        for cue in target_cues:
            if cancel_event and cancel_event.is_set():
                break

            out_file, h, is_overlay = expected_cue_output_path(cue, out_dir, motion_style=effective_style)
            ext = out_file.suffix

            if (
                not only_cue_ids
                and not price_history_missing(cue)
                and out_file.is_file()
                and out_file.stat().st_size > 10_000
                and cue.get("render_hash") == h
                and cue.get("status") == "rendered"
            ):
                with state_lock:
                    cue["rendered_path"] = str(out_file)
                    cue["status"] = "rendered"
                    cue["has_preview"] = True
                    cue.pop("error", None)
                continue

            # Gentle backpressure: keep at most 2 clips in hardware ffmpeg post-processing so temp ProRes files don't pile up
            while len(post_futures) >= 2:
                oldest = post_futures.pop(0)
                oldest.result()

            with state_lock:
                done_now = sum(1 for c in enabled_cues if c.get("status") == "rendered")
                started_count = min(total, started_count + 1)
                if progress_cb:
                    progress_cb(done_now, total, f"Rendering {started_count}/{total}: {cue.get('label', cue['template'])}")
                cue["status"] = "rendering"
                cue.pop("error", None)
                if save_cb:
                    save_cb(cues)

            try:
                render_props, staged_file = _stage_cue_media(cue, bundle_dir or engine_dir, h)
            except (FileNotFoundError, OSError) as e:
                with state_lock:
                    cue["status"] = "error"
                    cue["error"] = str(e)
                    cue["rendered_path"] = ""
                    if save_cb:
                        save_cb(cues)
                continue

            input_props = {
                "template": cue["template"],
                "durationSec": float(cue.get("duration_sec") or 5.0),
                "tailSec": _moving_tail_sec(cue),
                "transparent": is_overlay,
                "look": cue.get("look") or "",
                "props": render_props,
            }
            if effective_style is not None:
                input_props["style"] = effective_style
            input_props = cc_slide_frame.dress(cue, input_props)

            # Atomic render target: render into .rendering.<ext> and only os.replace() to out_file once 100% done!
            tmp_out = out_file.with_name(f"{out_file.stem}.rendering{ext}")
            if tmp_out.exists():
                try:
                    tmp_out.unlink()
                except OSError:
                    pass

            # --- Fast Path: Persistent Warm Remotion Browser Worker ---
            if worker is not None:
                status, detail = worker.render_clip(
                    {
                        "id": cue["id"],
                        "outputLocation": str(tmp_out),
                        "inputProps": {**input_props, "check": True} if checking else input_props,
                        "isOverlay": is_overlay,
                        "concurrency": concurrency,
                    },
                    cancel_event=cancel_event,
                    timeout=180.0,
                )
                if status == "cancelled":
                    with state_lock:
                        cue["status"] = "planned"
                        cue.pop("error", None)
                        if save_cb:
                            save_cb(cues)
                    if tmp_out.exists():
                        try:
                            tmp_out.unlink()
                        except OSError:
                            pass
                    if staged_file and staged_file.exists():
                        try:
                            staged_file.unlink()
                        except OSError:
                            pass
                    break
                if status == "ok" and tmp_out.is_file() and tmp_out.stat().st_size > 10_000:
                    # Hand off VideoToolbox ffmpeg + atomic promote to background thread and IMMEDIATELY render next clip!
                    fut = post_pool.submit(_finalize_clip, cue, tmp_out, out_file, h, is_overlay, staged_file, list(worker.layout))
                    post_futures.append(fut)
                    continue
                # Error in persistent worker: record error & try to restart worker cleanly for remaining clips
                log.error("Motion cue %s failed in persistent worker: %s", cue["id"], detail)
                with state_lock:
                    cue["status"] = "error"
                    cue["error"] = detail or "Remotion render failed"
                    if save_cb:
                        save_cb(cues)
                if tmp_out.exists():
                    try:
                        tmp_out.unlink()
                    except OSError:
                        pass
                if staged_file and staged_file.exists():
                    try:
                        staged_file.unlink()
                    except OSError:
                        pass
                # If worker process died, restart it fresh for subsequent clips
                if worker.proc is None or worker.proc.poll() is not None:
                    worker.close(force=True)
                    batch_cmd = _build_node_batch_cmd(engine_dir, base_cmd, str(bundle_dir), concurrency) if bundle_dir else None
                    restarted = _PersistentRemotionWorker(batch_cmd, cwd=engine_dir, env=env) if batch_cmd else None
                    if restarted and restarted.start(cancel_event=cancel_event):
                        worker = restarted
                        if active_proc_cb and worker.proc:
                            active_proc_cb(worker.proc)
                    else:
                        worker = None
                continue

            # --- Fallback Path: Per-Clip CLI Subprocess (used if batch_render.mjs unavailable) ---
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
                json.dump(input_props, tf)
                props_path = tf.name

            proc: Optional[subprocess.Popen] = None
            handed_off = False
            try:
                cmd = base_cmd + [
                    "render",
                    entry_target,
                    "DynamicMotionClip",
                    str(tmp_out),
                    f"--props={props_path}",
                    f"--concurrency={concurrency}",
                ]
                if is_overlay:
                    cmd += [
                        "--codec=prores",
                        "--prores-profile=4444",
                        "--pixel-format=yuva444p10le",
                        "--image-format=png",
                    ]
                else:
                    cmd += [
                        "--codec=h264",
                        "--crf=16",
                        "--pixel-format=yuv420p",
                    ]

                proc = subprocess.Popen(
                    cmd,
                    cwd=str(engine_dir),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    start_new_session=True,
                )
                if active_proc_cb:
                    active_proc_cb(proc)

                cancelled_mid_clip = False
                deadline = time.monotonic() + 180.0
                while proc.poll() is None:
                    if cancel_event and cancel_event.is_set():
                        cancelled_mid_clip = True
                        _terminate_proc_group(proc)
                        break
                    if time.monotonic() > deadline:
                        _terminate_proc_group(proc)
                        break
                    time.sleep(0.2)

                stdout_txt, stderr_txt = "", ""
                try:
                    stdout_txt, stderr_txt = proc.communicate(timeout=5)
                except Exception:
                    pass

                if active_proc_cb:
                    active_proc_cb(None)

                if cancelled_mid_clip:
                    with state_lock:
                        cue["status"] = "planned"
                        cue.pop("error", None)
                        if save_cb:
                            save_cb(cues)
                    break

                if proc.returncode != 0 or not tmp_out.is_file() or tmp_out.stat().st_size <= 10_000:
                    err = (stderr_txt or stdout_txt or "Remotion render failed")[-300:]
                    log.error("Motion cue %s failed: %s", cue["id"], err)
                    with state_lock:
                        cue["status"] = "error"
                        cue["error"] = err
                        done_now = sum(1 for c in enabled_cues if c.get("status") == "rendered")
                        if progress_cb:
                            progress_cb(done_now, total, f"Error on {cue.get('label', cue['template'])}")
                        if save_cb:
                            save_cb(cues)
                else:
                    handed_off = True
                    fut = post_pool.submit(_finalize_clip, cue, tmp_out, out_file, h, is_overlay, staged_file)
                    post_futures.append(fut)
            finally:
                if active_proc_cb:
                    active_proc_cb(None)
                try:
                    os.unlink(props_path)
                except OSError:
                    pass
                if not handed_off:
                    if tmp_out.exists():
                        try:
                            tmp_out.unlink()
                        except OSError:
                            pass
                    if staged_file and staged_file.exists():
                        try:
                            staged_file.unlink()
                        except OSError:
                            pass
    finally:
        # Always drain every already-rendered clip in hardware ffmpeg so zero completed work is lost even on Pause!
        for fut in post_futures:
            try:
                fut.result()
            except Exception as e:
                log.warning("Post-process future drain error: %s", e)
        post_pool.shutdown(wait=True)
        if worker is not None:
            worker.close(force=bool(cancel_event and cancel_event.is_set()))
        if active_proc_cb:
            active_proc_cb(None)
        if bundle_dir and bundle_dir.exists():
            shutil.rmtree(bundle_dir, ignore_errors=True)

    return cues


def merge_render_results_into_motion(
    fresh_motion: dict, rendered_cues: list[dict], motion_style: Optional[dict] = None
) -> dict:
    """Safely merge render output fields by cue ID into fresh DB motion state without clobbering user edits.

    motion_style must be the style the batch was rendered with: it is part of the render hash.
    """
    by_id = {c["id"]: c for c in (rendered_cues or []) if isinstance(c, dict) and c.get("id")}
    merged_cues = []
    for cur in (fresh_motion.get("cues") or []):
        cid = cur.get("id")
        ren = by_id.get(cid)
        if ren:
            updated = dict(cur)
            # Only apply render output if the cue's content hash wasn't edited mid-render
            if ren.get("status") == "rendered" and ren.get("render_hash") == _cue_hash(cur, motion_style):
                updated["rendered_path"] = ren.get("rendered_path", "")
                if ren.get("native_duration_sec"):
                    updated["native_duration_sec"] = ren["native_duration_sec"]
                updated["render_hash"] = ren.get("render_hash", "")
                updated.pop("tag", None)
                if ren.get("tag"):
                    updated["tag"] = ren["tag"]
                if ren.get("layout"):
                    updated["layout"] = ren["layout"]
                updated["status"] = "rendered"
                updated.pop("error", None)
            elif ren.get("status") == "error":
                updated["status"] = "error"
                updated["error"] = ren.get("error", "Render failed")
            elif ren.get("status") == "rendering":
                updated["status"] = "rendering"
            elif ren.get("status") == "planned" and cur.get("status") in ("rendering", "error"):
                updated["status"] = "planned"
                updated.pop("error", None)
            merged_cues.append(updated)
        else:
            merged_cues.append(cur)
    return {**fresh_motion, "cues": merged_cues}


def motion_cues_to_visual_placements(cues: list[dict]) -> list[dict]:
    """Convert rendered motion cues into standard V3 video visual placement dicts for export_fcpxml().

    A graphic with nothing to show stays off the timeline even if an older render of it exists.
    """
    placements = []
    for c in (cues or []):
        if not c.get("enabled") or factlock.left_out(c):
            continue
        rp = (c.get("rendered_path") or "").strip()
        if not rp or not os.path.exists(rp):
            continue
        dur = float(c.get("duration_sec") or (float(c["end_sec"]) - float(c["start_sec"])))
        nat_dur = float(c.get("native_duration_sec") or 0.0)
        if nat_dur < dur:
            probed = _probe_video_duration_sec(rp)
            nat_dur = max(dur, probed)
        placements.append({
            "id": c["id"],
            "kind": "motion_graphic",
            "template": str(c.get("template") or ""),
            "media_type": "video",
            "file_path": rp,
            "filename": Path(rp).name,
            "width": 1920,
            "height": 1080,
            "enabled": True,
            "start_sec": float(c["start_sec"]),
            "end_sec": float(c["end_sec"]),
            "duration_sec": dur,
            "native_duration_sec": nat_dur,
            "fps_num": 30,
            "fps_den": 1,
            "has_audio": False,
            "audio_rate": 48000,
            "audio_channels": 2,
            "note": f"AI Motion: {c.get('label', '')}",
        })
    return placements
