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
from typing import Callable, Optional

from cc_config import APP_DIR
from cc_log import log

MOTION_AUDIO_DIR = APP_DIR / "motion_audio"
MOTION_MUSIC_DIR = MOTION_AUDIO_DIR / "music"
MOTION_ASSETS_DIR = APP_DIR / "motion_assets"

MOTION_EXTEND_HANDLE_SEC = 10.0

OVERLAY_TEMPLATES = {
    "checklist_overlay",
    "drawdown_overlay",
    "lower_third_stat",
    "pip_stat_frame",
    "pip_chart_frame",
    "pip_bullets_frame",
    "pip_versus_frame",
    "risk_alert_overlay",
    "ticker_bug_overlay",
}

VALID_TEMPLATES = {
    "stat_hero",
    "checklist_overlay",
    "news_callout",
    "quote_highlight",
    "catalyst_chart",
    "time_rewind",
    "drawdown_overlay",
    "price_vs_fundamentals",
    "agenda_roadmap",
    "metric_compare",
    "media_showcase",
    "stock_price_trace",
    "lower_third_stat",
    "revenue_bars",
    "timeline_milestones",
    "verdict_gauge",
    "pip_stat_frame",
    "pip_chart_frame",
    "pip_bullets_frame",
    "bull_bear_matrix",
    "valuation_ladder",
    "waterfall_bridge",
    "scenario_projector",
    "ecosystem_flywheel",
    "chapter_bumper",
    "earnings_scorecard",
    "portfolio_allocation",
    "exec_quote_card",
    "pip_versus_frame",
    "risk_alert_overlay",
    "ticker_bug_overlay",
}

TEMPLATE_LABELS = {
    "stat_hero": "Big Stat & Report Stack",
    "checklist_overlay": "Floating Checklist (Overlay)",
    "news_callout": "News Headline Pop-Out",
    "quote_highlight": "Document Quote Highlighter",
    "catalyst_chart": "Real Stock Chart + Catalysts",
    "time_rewind": "Time Rewind + Entry Price",
    "drawdown_overlay": "Drawdown / Trend Mini-Chart (Overlay)",
    "price_vs_fundamentals": "Price vs. Fundamentals Gap",
    "agenda_roadmap": "3-Part Video Roadmap",
    "metric_compare": "Side-by-Side Comparison",
    "media_showcase": "Royal Gold Exhibit (Phase 3 Screenshot)",
    "stock_price_trace": "Live Stock Price Trace (Yahoo Finance)",
    "lower_third_stat": "Lower-Third Metric Ribbon (Overlay)",
    "revenue_bars": "Animated Financial Bar Chart",
    "timeline_milestones": "Catalyst & Event Timeline",
    "verdict_gauge": "Conviction / Risk-Reward Gauge",
    "pip_stat_frame": "Talking-Head Window + Hero Stat (PiP)",
    "pip_chart_frame": "Talking-Head Window + Live Chart (PiP)",
    "pip_bullets_frame": "Talking-Head Window + Thesis Cards (PiP)",
    "bull_bear_matrix": "Bull vs. Bear Split Scorecard",
    "valuation_ladder": "Peer Valuation Comps Table",
    "waterfall_bridge": "Cash / CapEx Waterfall Bridge",
    "scenario_projector": "Bear / Base / Bull Scenario Cards",
    "ecosystem_flywheel": "Supply Chain / Business Flywheel",
    "chapter_bumper": "Kinetic Chapter Divider",
    "earnings_scorecard": "Beat / Miss Earnings Report Card",
    "portfolio_allocation": "Portfolio Allocation Ring",
    "exec_quote_card": "Executive / Analyst Soundbite",
    "pip_versus_frame": "Talking-Head Window + Versus Panel (PiP)",
    "risk_alert_overlay": "Risk / Catalyst Alert Banner (Overlay)",
    "ticker_bug_overlay": "Corner Ticker / Position Pill (Overlay)",
}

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
    blob = f"{filename} {note}".lower()
    if "fiscal" in blob:
        return "FISCAL.AI DATA"
    if any(k in blob for k in ("10-k", "10-q", "10k", "10q", "sec", "filing", "earnings", "balance", "income", "cashflow")):
        return "FILING EXHIBIT"
    if any(k in blob for k in ("transcript", "hearing", "testimony")):
        return "TRANSCRIPT EXHIBIT"
    if any(k in blob for k in ("wsj", "bloomberg", "reuters", "cnbc", "newswire", "tweet", "twitter", "reddit", "x.com", "news", "press", "headline")):
        return "MARKET REPORT"
    if any(k in blob for k in ("chart", "graph", "tradingview", "finviz", "yahoo", "valuation", "multiple", "revenue", "margin")):
        return "DATA EXHIBIT"
    return "SOURCE EXHIBIT"


def _clean_exhibit_caption(filename: str, note: str, cue_text: str) -> str:
    """Derive a clean viewer-facing headline (never printing internal editor instructions on screen)."""
    stem = Path(filename or "").stem
    stem = re.sub(r"^\d+[\s_\-]+", "", stem)
    stem = re.sub(r"[_\-]+", " ", stem).strip()
    is_meaningful_stem = bool(stem and len(stem) >= 4 and not _GENERIC_FILENAME_RE.match(stem))

    n = (note or "").strip()
    # If filename is a clean descriptive name (e.g. "01_WSJ_Headline.png" -> "WSJ Headline"), prefer it
    # whenever `note` is an internal production instruction (e.g. "User-supplied WSJ capture; SEC linked in sourcebook")
    if is_meaningful_stem and (not n or _is_editor_note(n)):
        return _smart_truncate(stem, 64)
    if n and not _is_editor_note(n):
        n_clean = re.sub(r"^(?:replace\s+with|use|show)\s+", "", n, flags=re.I).strip()
        if len(n_clean) >= 5:
            return _smart_truncate(n_clean, 64)
    if is_meaningful_stem:
        return _smart_truncate(stem, 64)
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
        if kind in ("title_card", "title_slide", "motion_graphic"):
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
        if (pl.get("kind") or "") in ("title_card", "title_slide") and pl.get("enabled", True):
            s = float(pl.get("start_sec") or 0.0)
            e = float(pl.get("end_sec") or 0.0)
            if e > s:
                reserved_windows.append({
                    "start_sec": round(max(0.0, s - 0.5), 2),
                    "end_sec": round(e + 0.5, 2),
                    "label": "Auto Title Card",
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
        if prev and prev.get("rendered_path") and os.path.isfile(prev["rendered_path"]) and prev.get("render_hash") == _cue_hash(fc):
            fc = {
                **fc,
                "rendered_path": prev["rendered_path"],
                "render_hash": prev["render_hash"],
                "status": "rendered",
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


def fetch_ticker_logo(ticker: str) -> str:
    """Download & locally cache a clean PNG ticker logo (Parqet free endpoint); returns '' on miss."""
    sym = re.sub(r"[^A-Za-z0-9.\-]", "", (ticker or "").strip().upper())
    if not sym or len(sym) > 10:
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
        if all(p[0] is not None for p in pairs):
            label_idxs = [int(round(i * (len(pairs) - 1) / 5.0)) for i in range(6)]
            date_labels = [
                datetime.datetime.fromtimestamp(pairs[i][0], tz=datetime.timezone.utc).strftime(date_fmt)
                for i in label_idxs
            ]
        return {
            "ticker": sym,
            "companyName": meta.get("longName") or meta.get("shortName") or sym,
            "exchange": normalize_exchange_name(meta.get("exchangeName") or ""),
            "timeframe": tf_label,
            "pricePoints": pts,
            "dateLabels": date_labels,
            "latestPrice": round(float(meta.get("regularMarketPrice") or pts[-1]), 2),
        }
    except Exception as e:
        log.info("Yahoo Finance lookup skipped for %s: %s", sym, str(e)[:100])
        return None


def build_director_prompt(
    units: list[dict],
    density: str = "high",
    reserved_windows: Optional[list[dict]] = None,
    upgrade_briefs: Optional[list[dict]] = None,
    is_body_chunk: bool = False,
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

    return f"""You are the Lead Motion Graphics Director for "Fundamentals of Investing" (an elevated, institutional tech & AI stock investing YouTube channel hosted by Tevis).

Your job: Read the exact kept spoken transcript below (with source timestamps in seconds) and output a JSON array of animated motion graphics cues to be rendered locally in Tevis's Royal Navy (#050B2F) & Brushed Gold (#E3AD5B) brand kit and placed on Track V3 in DaVinci Resolve.

PACING TARGET:
{target_desc}
{reserved_block}{upgrade_block}
STRICT CREATIVE RULES:
1. Pull EVERY graphic directly from what Tevis actually says — exact tickers, exact dollar amounts, percentages, dates, quotes, and business catalysts. Never invent fake numbers.
2. MANDATORY STOCK PRICE CHART RULE: Whenever this video discusses a publicly traded stock/company (e.g. NVDA, NBIS, MU, SMCI, SOFI, PLTR, GOOGL, TSLA, AAPL, MSFT, META, AMZN, AMD, etc.), you MUST include at least ONE `"stock_price_trace"` cue for the primary stock ticker! Choose `"timeframe"` (`"1M"`, `"3M"`, `"6M"`, `"YTD"`, `"1Y"`, or `"5Y"`) matching the discussion context (default `"1Y"`). ClipCutter automatically fetches real Yahoo Finance price history + the company logo.
3. NEVER use the same template twice in a row. Actively mix full-screen graphics with Talking-Head Window frames (`pip_stat_frame`, `pip_chart_frame`, `pip_bullets_frame` — where Tevis talks live inside a sleek gold-framed window surrounded by animated charts/stats/bullets!) and lightweight transparent overlays (`lower_third_stat`, `checklist_overlay`, `drawdown_overlay`) so Tevis stays connected on camera while keeping high visual momentum.
4. Keep durations comfortable and readable (5.5s to 9.5s each — give viewers time to absorb charts, stats, and bullet cards!) and NEVER overlap two cues (leave at least 1.0s gap between `end_sec` of one cue and `start_sec` of the next).
5. Do NOT place a graphic over the "without further ado / let's get into the news" transition (Tevis's animated Title Card automatically sits there).
6. Use exact `start_sec` and `end_sec` matching the timestamps in brackets `[start - end]` below.

AVAILABLE TEMPLATES & EXACT `props` SCHEMA:
1. "stock_price_trace" (MANDATORY >=1x on every stock video! Full-screen live Yahoo Finance animated price curve + company logo + rolling price & % performance counter — BEST when introducing the stock or discussing its 1M/3M/6M/YTD/1Y/5Y chart & performance):
   props: {{"ticker": "NVDA", "companyName": "NVIDIA Corporation", "timeframe": "1Y"}}
2. "lower_third_stat" (TRANSPARENT bottom-right Royal Navy & Gold metric ribbon over Tevis's talking head — BEST high-frequency graphic whenever Tevis drops a quick stat, guidance figure, margin, valuation multiple, or key fact without cutting away from camera):
   props: {{"kicker": "DATA CENTER GROWTH", "ticker": "NVDA", "headline": "$35.1B Quarterly Revenue", "badge": "+94% YoY", "subline": "Beat consensus by $2.1B", "sentiment": "gold|bullish|bearish"}}
3. "revenue_bars" (Full-screen animated 3-6 bar financial chart — BEST whenever Tevis cites multi-quarter or multi-year revenue, EPS, CapEx, margins, or growth progression):
   props: {{"pill": "FINANCIAL GROWTH", "title": "Quarterly Revenue Ramp", "subtitle": "5 consecutive quarters of expansion", "badgeText": "+94% YoY", "positive": true, "bars": [{{"label": "Q1 '25", "value": 26.0, "display": "$26.0B"}}, {{"label": "Q2 '25", "value": 30.0, "display": "$30.0B"}}, {{"label": "Q3 '25", "value": 35.1, "display": "$35.1B", "highlight": true}}]}}
4. "timeline_milestones" (Full-screen 3-4 node glowing horizontal catalyst timeline — BEST when explaining chronological events, earnings/audit sequences, product roadmaps, or regulatory dates):
   props: {{"pill": "CATALYST TIMELINE", "title": "Key Milestones Sequence", "events": [{{"date": "Q3 2025", "title": "Short event title", "subtitle": "Brief 4-6 word context", "sentiment": "bearish|gold|bullish"}}]}}
5. "verdict_gauge" (Full-screen animated 180-degree semicircle conviction/risk-reward needle meter — BEST for Tevis's final verdict, valuation judgment, or risk/reward takeaway):
   props: {{"pill": "CONVICTION CHECK", "ticker": "NVDA", "title": "Risk / Reward Assessment", "score": 78, "verdict": "HIGH CONVICTION", "leftLabel": "BEARISH", "midLabel": "NEUTRAL", "rightLabel": "BULLISH", "reasons": ["Reason 1", "Reason 2", "Reason 3"]}}
6. "catalyst_chart" (Full-screen real Yahoo Finance stock chart + 2-4 stacked catalyst cards — BEST whenever discussing a stock's price + multiple catalysts/deals):
   props: {{"ticker": "NBIS", "companyName": "Nebius Group", "headline": "Short 5-7 word headline", "priceBadge": "$80 / sh", "pinLabel": "Sept 2025 Level", "rightKicker": "KEY CATALYSTS", "rightTitle": "Same Price. Bigger Business.", "catalysts": [{{"title": "Meta Agreement", "subtitle": "Hyperscaler cloud deal", "tag": "NEW DEAL", "delaySec": 0.9}}]}}
7. "time_rewind" (Full-screen animated calendar rewind + stock entry ticket — BEST for "go back in time / remember when X traded at $Y"):
   props: {{"pill": "Rewind · Sept 2025", "targetDate": "SEP 2025", "ticker": "NBIS", "companyName": "Nebius Group", "priceText": "$80", "subLabel": "per share"}}
8. "stat_hero" (Full-screen 3D fanned report deck + big rolling number — BEST for a dramatic headline number: pages, $ millions/billions, %, years):
   props: {{"pill": "Short top pill", "docHeader": "Report / Company", "docTitle": "SHORT TITLE", "docSub": "Date / Context", "prefix": "$", "statNumber": 550, "suffix": "M", "statUnit": "Potential Selling", "sentiment": "gold|bullish|bearish"}}
9. "checklist_overlay" (TRANSPARENT floating glass card beside Tevis's face — BEST for 2-4 pros/cons, bull/bear points, or quick takeaways):
   props: {{"pill": "KEY TAKEAWAYS", "items": [{{"text": "Short crisp point (<=6 words)", "positive": true, "delaySec": 0.35}}, {{"text": "Risk or counterpoint", "positive": false, "delaySec": 1.6}}]}}
10. "drawdown_overlay" (TRANSPARENT floating red drawdown or green breakout mini-chart beside Tevis's face — BEST for volatility/pullback/rally commentary):
    props: {{"pill": "MARKET DRAWDOWN", "leftLabel": "Short label", "badgeText": "Short takeaway", "bullish": false}}
11. "news_callout" (Full-screen news/research headline with magnified glowing highlight strip — BEST when citing a specific news event, headline, or percentage move):
    props: {{"sourcePill": "Market News · Date", "sectionLabel": "MARKETS", "headline": "Full punchy headline", "highlight": "exact 3-5 word phrase to magnify", "snippet": "1-sentence context", "sentiment": "gold|bullish|bearish"}}
12. "quote_highlight" (Full-screen crisp white document card with animated gold highlighter sweep — BEST for a notable thesis statement, letter excerpt, or CEO quote):
    props: {{"pill": "KEY INSIGHT", "source": "Source / Context", "beforeText": "Short lead-in context", "highlightText": "Exact punchy sentence to highlight", "afterText": ""}}
13. "price_vs_fundamentals" (Full-screen divergence chart showing flat/down price vs rising fundamentals — BEST when contrasting valuation disconnect / margin of safety / mispricing):
    props: {{"pill": "Conviction Check", "title": "Why Drawdowns Create Mispricing", "subtitle": "Business growth vs. stock price", "topSeries": "Business Fundamentals", "bottomSeries": "Stock Price", "gapTitle": "THE DISCOUNT GAP", "gapSub": "Bigger business, same price"}}
14. "agenda_roadmap" (Full-screen 3-part "In this video" roadmap — BEST once in the intro hook when Tevis previews 3 things he'll cover):
    props: {{"heading": "In this video", "items": [{{"title": "Point 1", "subtitle": "Short sub", "delaySec": 0.2}}, {{"title": "Point 2", "subtitle": "Short sub", "delaySec": 1.2}}, {{"title": "Point 3", "subtitle": "Short sub", "delaySec": 2.2}}]}}
15. "metric_compare" (Full-screen 2-column institutional comparison card — BEST for Then vs Now, Bull vs Bear, Company A vs Company B):
    props: {{"pill": "COMPARISON", "leftTitle": "Then", "leftValue": "$10B", "leftBullets": ["Point 1", "Point 2"], "rightTitle": "Today", "rightValue": "$45B", "rightBullets": ["Upgrade 1", "Upgrade 2"]}}
16. "pip_stat_frame" (TALKING-HEAD WINDOW FRAME — Tevis talks live inside a framed cutout window on the right while Royal Navy & Gold animated Hero Stat + 2-3 supporting metric rows animate around him — BEST when Tevis is passionately breaking down a headline metric/valuation while staying on camera!):
    props: {{"ticker": "NVDA", "kicker": "DATA CENTER MARGIN", "title": "Industry-Leading Profitability", "heroValue": "75.2%", "heroLabel": "Gross Margin (Q3)", "badge": "+410 bps YoY", "sentiment": "bullish|gold|bearish", "metrics": [{{"label": "Operating Margin", "value": "62.4%"}}, {{"label": "Free Cash Flow", "value": "$16.8B", "highlight": true}}, {{"label": "Data Center Share", "value": "88%"}}], "footerNote": "Source: Q3 FY26 Filing"}}
17. "pip_chart_frame" (TALKING-HEAD WINDOW FRAME — Tevis talks live inside a framed cutout window on the right while a live Yahoo Finance animated stock price trace + logo + % performance animates around him — BEST when discussing a stock's price action without cutting away from Tevis!):
    props: {{"ticker": "NBIS", "companyName": "Nebius Group", "timeframe": "1Y", "headline": "Repricing on Hyperscaler Deals", "badge": "LIVE CHART", "callout": "Backlog grew 3x while stock pulled back"}}
18. "pip_bullets_frame" (TALKING-HEAD WINDOW FRAME — Tevis talks live inside a framed cutout window on the right while 3-4 staggered animated thesis/catalyst takeaway cards light up around him — BEST when Tevis explains 3 reasons, bull/bear points, or thesis pillars while staying on camera!):
    props: {{"ticker": "SOFI", "kicker": "CORE THESIS", "title": "Why The Market Is Mispricing This", "verdictBadge": "3 KEY DRIVERS", "items": [{{"title": "Member Growth", "subtitle": "Up 35% YoY to 10.1M members", "tag": "SCALE"}}, {{"title": "Fee-Based Mix", "subtitle": "Capital-light revenue surging", "tag": "MARGIN"}}, {{"title": "Tech Platform", "subtitle": "Galileo + Technisys moat", "tag": "MOAT"}}], "footerNote": "Fundamentals of Investing"}}
19. "bull_bear_matrix" (SPECIALTY — USE ONLY WHEN Tevis explicitly weighs both upside Bull arguments and downside Bear risks; max 1 per video! Full-screen 2-column Emerald Bull vs. Crimson Bear scorecard):
    props: {{"kicker": "THESIS TRADEOFF", "ticker": "NBIS", "title": "Bull Case vs. Bear Case", "bullPoints": ["Point 1", "Point 2", "Point 3"], "bearPoints": ["Risk 1", "Risk 2", "Risk 3"], "verdictNote": "Short 1-line bottom line"}}
20. "valuation_ladder" (SPECIALTY — USE ONLY WHEN Tevis compares valuation multiples or margins across 3-5 peer companies):
    props: {{"kicker": "PEER COMPS", "title": "AI Cloud Valuation Comparison", "columns": ["Fwd P/E", "EV/Sales", "Growth", "Margin"], "rows": [{{"ticker": "NBIS", "name": "Nebius", "values": ["18x", "6.2x", "+140%", "58%"], "highlight": true}}, {{"ticker": "CRWV", "name": "CoreWeave", "values": ["24x", "8.9x", "+115%", "54%"], "highlight": false}}], "footerNote": "Forward consensus estimates"}}
21. "waterfall_bridge" (SPECIALTY — USE ONLY WHEN Tevis breaks down how a big dollar figure splits into components like CapEx funding, cash flow bridge, or revenue-to-FCF math):
    props: {{"kicker": "FUNDING BRIDGE", "ticker": "NBIS", "title": "How $45B CapEx Gets Funded", "unit": "$B", "steps": [{{"label": "Total CapEx", "value": 45, "display": "$45B", "kind": "start"}}, {{"label": "Prepayments", "value": -14, "display": "-$14B", "kind": "sub"}}, {{"label": "Debt", "value": -18, "display": "-$18B", "kind": "sub"}}, {{"label": "Net Gap", "value": 13, "display": "$13B", "kind": "total"}}], "summaryNote": "Only $13B requires new capital"}}
22. "scenario_projector" (SPECIALTY — USE ONLY WHEN Tevis lays out Bear / Base / Bull future price targets, market caps, or multi-year CAGR projections; max 1 per video):
    props: {{"kicker": "VALUATION SCENARIOS", "ticker": "NBIS", "title": "2028 Price & Return Scenarios", "horizon": "2028 TARGET", "currentPrice": "$38", "scenarios": [{{"tier": "BEAR CASE", "target": "$32", "upside": "-16%", "assumption": "Slower buildout"}}, {{"tier": "BASE CASE", "target": "$74", "upside": "+95% (25% CAGR)", "assumption": "Contracted backlog ramps", "highlight": true}}, {{"tier": "BULL CASE", "target": "$118", "upside": "+210% (45% CAGR)", "assumption": "Full capacity + re-rating"}}]}}
23. "ecosystem_flywheel" (SPECIALTY — USE ONLY WHEN Tevis explains a 3-4 step supply chain, value chain, or compounding business moat):
    props: {{"kicker": "BUSINESS MOAT", "title": "How The AI Stack Compounds", "nodes": [{{"step": "01", "title": "GPU Clusters", "subtitle": "Next-gen Blackwell racks", "metric": "1GW+"}}, {{"step": "02", "title": "AI Cloud", "subtitle": "Managed inference stack", "metric": "Higher Margin"}}, {{"step": "03", "title": "Enterprise Lock-In", "subtitle": "Multi-year contracts", "metric": "$20B Backlog"}}], "cycleNote": "Scale lowers unit cost and deepens retention"}}
24. "chapter_bumper" (SPECIALTY — USE ONLY on major topic/chapter transitions in body segments, max 2-3 per video, ~3.5s duration):
    props: {{"partNumber": "PART 02", "title": "The $45B Funding Catch", "subtitle": "Breaking down debt, prepayments, and dilution risk", "ticker": "NBIS"}}
25. "earnings_scorecard" (SPECIALTY — USE ONLY WHEN Tevis reads actual quarterly Revenue/EPS/Guidance Beat or Miss numbers):
    props: {{"kicker": "EARNINGS REPORT", "ticker": "NVDA", "quarter": "Q3 FY26", "metrics": [{{"label": "Revenue", "actual": "$35.1B", "estimate": "$33.2B", "delta": "+5.7%", "status": "beat"}}, {{"label": "EPS", "actual": "$0.81", "estimate": "$0.75", "delta": "+8.0%", "status": "beat"}}, {{"label": "Guidance", "actual": "$37.5B", "estimate": "$37.0B", "delta": "RAISED", "status": "raised"}}], "headlineNote": "Clean beat and raise across every segment"}}
26. "portfolio_allocation" (SPECIALTY — USE ONLY WHEN Tevis discusses his personal portfolio weights, position sizing, or Buy/Sell/Trim actions):
    props: {{"kicker": "MY PORTFOLIO", "title": "AI & Fintech Position Sizing", "actionBadge": "BOUGHT $25K", "actionTone": "bullish|bearish|gold", "centerLabel": "CORE BOOK", "centerValue": "4 Themes", "slices": [{{"label": "AI Infra", "weight": 38, "note": "NVDA · NBIS"}}, {{"label": "Fintech", "weight": 26, "note": "SOFI"}}, {{"label": "Cash", "weight": 16, "note": "Dry powder"}}]}}
27. "exec_quote_card" (SPECIALTY — USE ONLY WHEN quoting a named CEO, CFO, or Wall Street analyst from an interview, fireside chat, or earnings call):
    props: {{"kicker": "CEO SOUNDBITE", "speaker": "Arkady Volozh", "role": "CEO, Nebius Group", "source": "UBS Fireside Chat", "ticker": "NBIS", "quote": "Exact or faithful concise quote here.", "highlightPhrase": "key 4-7 words to highlight"}}
28. "pip_versus_frame" (TALKING-HEAD WINDOW FRAME — Tevis stays live on camera in the right cutout window while a crisp Bull-vs-Bear or A-vs-B comparison animates on the left — BEST for keeping Tevis visible while debating two sides):
    props: {{"kicker": "HEAD-TO-HEAD", "ticker": "NBIS", "title": "Growth vs. Execution Risk", "leftLabel": "STRENGTH", "rightLabel": "RISK", "rows": [{{"metric": "Demand", "leftVal": "Sold Out", "rightVal": "Power Grid", "winner": "left"}}, {{"metric": "Payback", "leftVal": "19 Months", "rightVal": "Upfront CapEx", "winner": "left"}}], "footerNote": "Fundamentals of Investing"}}
29. "risk_alert_overlay" (TRANSPARENT lower-left alert banner over Tevis's talking head — BEST when dropping a hidden risk, red flag, regulatory threat, or urgent catalyst date without cutting away from camera):
    props: {{"kicker": "HIDDEN RISK", "ticker": "NBIS", "headline": "2027 Power Delivery Bottleneck", "detail": "Some contracted megawatts won't book revenue until 2028", "severity": "bearish|gold|bullish"}}
30. "ticker_bug_overlay" (TRANSPARENT top-left broadcast glass ticker pill over Tevis's talking head — BEST for lightweight stock/position callouts while Tevis keeps talking on camera):
    props: {{"ticker": "NBIS", "price": "$38.40", "change": "+6.2%", "sublabel": "TIER 1 WATCHLIST", "sentiment": "bullish|bearish|gold"}}

VISUAL PACING & STRICT TRIGGER RULES:
- Actively alternate Full-Screen Data Cards, Talking-Head PiP Windows (`pip_*`), and Lightweight Transparent Overlays (`lower_third_stat`, `risk_alert_overlay`, `ticker_bug_overlay`, `checklist_overlay`) so Tevis stays visually present and never shows 3 heavy full-screen cards back-to-back.
- NEVER force a specialty template (`earnings_scorecard`, `portfolio_allocation`, `valuation_ladder`, `waterfall_bridge`, `scenario_projector`) unless those exact facts actually appear in the spoken transcript!

OPTIONAL USER-SUPPLIED EXHIBIT & QUOTE OPPORTUNITIES (BONUS — OFF BY DEFAULT):
- In addition to your active motion cues, flag 1-2 high-impact OPTIONAL moments in this segment where Tevis could drop a dark-mode **Fiscal.ai chart screenshot** (stock price/drawdown, EV/Sales, P/E multiple, revenue/margin/FCF chart) OR paste a verbatim **leadership earnings-call quote** to wrap inside our Royal Navy & Brushed Gold frame before exporting to DaVinci Resolve:
  * Optional Fiscal.ai Chart slot: set `"optional_slot": "fiscal_chart"`, `"template": "media_showcase"`, `"suggestion": "Drop dark Fiscal.ai <exact chart type> chart here"`, and `"props": {{"sourcePill": "FISCAL.AI DATA", "ticker": "NBIS", "headline": "Short viewer headline", "subline": "1-line context"}}`
  * Optional Leadership Quote slot: set `"optional_slot": "exec_quote"`, `"template": "exec_quote_card"`, `"suggestion": "Paste exact CEO/CFO earnings-call quote here"`, and `"props": {{"kicker": "EARNINGS CALL QUOTE", "speaker": "Name or CEO", "role": "Title, Company", "source": "Earnings Call", "ticker": "NBIS", "quote": "", "highlightPhrase": ""}}`
- Optional slots start disabled and never replace active cues unless Tevis attaches a chart/quote.

OUTPUT FORMAT:
Return ONLY valid JSON (no markdown fences, no commentary) as an array of cue objects:
[
  {{
    "template": "time_rewind",
    "label": "Rewind to Sept 2025 · NBIS $80",
    "start_sec": 1.24,
    "end_sec": 5.30,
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


def _call_anthropic_director(prompt: str, api_key: str, model: str = "claude-sonnet-4-5") -> tuple[str, str]:
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Anthropic API key is required — add it in ClipCutter Settings")
    mdl = model or "claude-sonnet-4-5"
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps({
            "model": mdl,
            "max_tokens": 8192,
            "temperature": 0.45,
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return "".join(b.get("text", "") for b in (data.get("content") or [])), mdl


def normalize_and_enrich_cues(
    raw_cues: list[dict],
    units: list[dict],
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
) -> list[dict]:
    """Validate AI-generated cues, prevent overlaps (including reserved Phase 3/Title Card windows), and fetch Yahoo Finance prices."""
    kept = [u for u in (units or []) if u.get("keep")]
    vid_dur = max_duration or (float(kept[-1]["end"]) if kept else 600.0)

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
        try:
            s = max(0.0, float(item.get("start_sec", 0.0)))
            e = float(item.get("end_sec", s + 6.5))
        except (TypeError, ValueError):
            continue
        raw_dur = e - s
        if tpl == "chapter_bumper":
            # Chapter dividers stay crisp & punchy (3.2s-4.6s)
            dur = max(3.2, min(4.6, raw_dur if raw_dur >= 2.8 else 3.6))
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
            lbl = str(item.get("label") or props.get("headline") or props.get("source") or ("Fiscal.ai Chart Opportunity" if opt_slot == "fiscal_chart" else "Leadership Quote Opportunity"))[:72]
            if opt_slot == "fiscal_chart":
                props.setdefault("sourcePill", "FISCAL.AI DATA")
                props.setdefault("headline", lbl)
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
                    "Drop or paste a dark Fiscal.ai chart screenshot here to wrap in Royal Navy & Gold"
                    if opt_slot == "fiscal_chart"
                    else "Paste the exact CEO/CFO quote here to render as an animated Quote Card"
                ))[:160],
                "template": tpl,
                "template_label": "Fiscal.ai Gold Wrapper (Optional)" if opt_slot == "fiscal_chart" else "Exec Quote Card (Optional)",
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
            if s < rs - 2.6:
                e = round(rs - 0.4, 2)
            elif e > re_t + 2.6:
                s = round(re_t + 0.4, 2)
            else:
                collides = True
                break
        if collides or (e - s) < 2.2:
            continue
        # Enrich stock_price_trace, pip_chart_frame & catalyst_chart with real Yahoo Finance price curves + logos!
        has_real = False
        if tpl in ("catalyst_chart", "stock_price_trace", "pip_chart_frame") and props.get("ticker"):
            tk = re.sub(r"[^A-Za-z0-9.\-^]", "", str(props["ticker"]).strip().upper())
            props["ticker"] = tk
            tf = normalize_timeframe(str(props.get("timeframe") or "1Y"))
            cache_key = f"{tk}:{tf}"
            if cache_key not in ticker_cache:
                ticker_cache[cache_key] = fetch_ticker_history(tk, timeframe=tf)
            yf = ticker_cache[cache_key]
            if yf:
                props["pricePoints"] = yf["pricePoints"]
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
            elif tpl in ("stock_price_trace", "pip_chart_frame"):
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
            if c["start_sec"] - prev["start_sec"] >= 2.8:
                prev["end_sec"] = round(c["start_sec"] - 0.4, 2)
                prev["duration_sec"] = round(prev["end_sec"] - prev["start_sec"], 2)
                non_overlapping.append(c)
            else:
                continue
        else:
            non_overlapping.append(c)
    # Enforce sensible per-video caps on specialty templates so visual variety stays disciplined
    _SPECIALTY_CAPS = {
        "agenda_roadmap": 1,
        "bull_bear_matrix": 1,
        "verdict_gauge": 1,
        "scenario_projector": 1,
        "earnings_scorecard": 2,
        "portfolio_allocation": 2,
        "chapter_bumper": 3,
    }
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
    (re.compile(r"\b(drawdown|down \d+%|off its highs|all[- ]time high|pullback|sell[- ]?off)\b", re.I), "Drawdown & Price History", "Drop a dark Fiscal.ai price / drawdown chart here"),
    (re.compile(r"\b(ev[ /]to[ /]sales|ev/sales|p/e|price to earnings|forward multiple|valuation multiple|cheap|expensive|trading at \d+x)\b", re.I), "Valuation Multiple Chart", "Drop a dark Fiscal.ai valuation multiple chart (P/E, EV/Sales, EV/EBITDA)"),
    (re.compile(r"\b(revenue|top line|arr|annual recurring|sales growth|gross margin|operating margin|ebitda|free cash flow|fcf|capex|eps)\b", re.I), "Financials & Margin Chart", "Drop a dark Fiscal.ai revenue, margin, or cash-flow chart here"),
    (re.compile(r"\b(balance sheet|cash position|debt|backlog|market cap|fiscal\.?ai|chart)\b", re.I), "Key Financial Exhibit", "Drop a dark Fiscal.ai fundamentals chart here"),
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
    for u in kept:
        txt = (u.get("text") or "").strip()
        s = float(u.get("start") or 0.0)
        e = float(u.get("end") or (s + 6.5))
        if s < 12.0 or len(txt) < 28:
            continue
        if any(abs(s - t) < 22.0 for t in existing_opt_times):
            continue

        # Check leadership quote opportunity first
        qm = _QUOTE_OPP_RE.search(txt)
        if qm:
            dur = max(5.5, min(9.0, max(e - s, 6.5)))
            snippet = _smart_truncate(txt, 74)
            candidates.append((
                2,
                s,
                {
                    "id": f"opt_{uuid.uuid4().hex[:8]}",
                    "enabled": False,
                    "optional_slot": "exec_quote",
                    "suggestion": f'Leadership / earnings call beat: "{snippet}" — paste exact quote to wrap in Royal Navy & Gold',
                    "template": "exec_quote_card",
                    "template_label": "Exec Quote Card (Optional)",
                    "transparent": False,
                    "has_real_prices": False,
                    "label": f"{primary_tk + ' · ' if primary_tk else ''}Leadership Earnings Quote",
                    "start_sec": round(s, 2),
                    "end_sec": round(s + dur, 2),
                    "duration_sec": round(dur, 2),
                    "props": {
                        "kicker": "EARNINGS CALL QUOTE",
                        "speaker": f"{primary_tk} Management" if primary_tk else "Management",
                        "role": "Leadership Team",
                        "source": "Earnings Call",
                        "ticker": primary_tk,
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
                snippet = _smart_truncate(txt, 74)
                lbl = f"{primary_tk + ' ' if primary_tk else ''}{title_suffix}"[:72]
                candidates.append((
                    1,
                    s,
                    {
                        "id": f"opt_{uuid.uuid4().hex[:8]}",
                        "enabled": False,
                        "optional_slot": "fiscal_chart",
                        "suggestion": f'{hint} — spoken beat: "{snippet}"',
                        "template": "media_showcase",
                        "template_label": "Fiscal.ai Gold Wrapper (Optional)",
                        "transparent": False,
                        "has_real_prices": False,
                        "label": lbl,
                        "start_sec": round(s, 2),
                        "end_sec": round(s + dur, 2),
                        "duration_sec": round(dur, 2),
                        "props": {
                            "sourcePill": "FISCAL.AI DATA",
                            "ticker": primary_tk,
                            "headline": lbl,
                            "subline": snippet,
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
            if not c.get("enabled") or c.get("source_placement_id"):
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
        for cname, sym in _COMPANY_TO_TICKER.items():
            if re.search(rf"\b{re.escape(cname)}\b", low):
                _bump(sym, 3, t_u)
        for m in re.finditer(r"(?:\$([A-Z]{2,5})\b|\(([A-Z]{2,5})\))", txt):
            tok = m.group(1) or m.group(2) or ""
            _bump(tok, 4, t_u)

    # 3. Video filename hint (e.g. "768 - nvda.mp4", "746 - nbis.mp4")
    if video_filename:
        stem = Path(video_filename).stem
        low_stem = stem.lower()
        for cname, sym in _COMPANY_TO_TICKER.items():
            if re.search(rf"\b{re.escape(cname)}\b", low_stem):
                _bump(sym, 6)
        for tok in re.findall(r"[A-Za-z]{2,5}", stem):
            up = tok.upper()
            if up in _COMPANY_TO_TICKER.values():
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
        "dateLabels": yf.get("dateLabels") or [],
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
        )
        if not prompt:
            return [], ""
        if prov == "gemini":
            raw, used_m = _call_gemini_director(prompt, api_key, model or "gemini-3.5-flash")
        elif prov == "openai":
            raw, used_m = _call_openai_director(prompt, api_key, model or "gpt-4.1")
        else:
            raw, used_m = _call_anthropic_director(prompt, api_key, model or "claude-sonnet-4-5")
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
        all_raw_cues, units, max_duration=max_duration, reserved_windows=reserved_windows
    )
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
    used_label = used_models[0] if used_models else (model or "gemini-3.5-flash")
    return cues, f"{prov}:{used_label}"


def parse_pasted_cue_plan(
    raw_json_text: str,
    units: list[dict],
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
    video_filename: str = "",
) -> list[dict]:
    """Parse a JSON cue plan pasted from ChatGPT/Claude (zero-API setup workflow)."""
    raw_cues = _extract_json_array(raw_json_text)
    cues = normalize_and_enrich_cues(
        raw_cues, units, max_duration=max_duration, reserved_windows=reserved_windows
    )
    return ensure_mandatory_stock_price_trace(
        cues,
        units,
        max_duration=max_duration,
        reserved_windows=reserved_windows,
        video_filename=video_filename,
    )


def _cue_hash(cue: dict) -> str:
    props = dict(cue.get("props") or {})
    img_sig = ""
    img_p = (props.get("imagePath") or "").strip()
    if img_p and os.path.isfile(img_p):
        st = os.stat(img_p)
        img_sig = f"{st.st_size}:{int(st.st_mtime)}"
    payload = json.dumps(
        {
            "template": cue.get("template"),
            "duration_sec": round(float(cue.get("duration_sec") or 5.0), 2),
            "transparent": bool(cue.get("transparent")),
            "props": props,
            "img_sig": img_sig,
            "sfx_v": 3,
            "handle_v": 2,
        },
        sort_keys=True,
    )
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
        shutil.rmtree(mot_dir, ignore_errors=True)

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
    vf_args = []
    if extend_handle_sec and extend_handle_sec > 0.1:
        vf_args = ["-vf", f"format=bgra,tpad=stop_mode=clone:stop_duration={extend_handle_sec:.2f}"]
    cmd = [
        "ffmpeg", "-y", "-i", str(mov_path),
        *vf_args,
        "-c:v", "hevc_videotoolbox", "-pix_fmt", "bgra",
        "-alpha_quality", "0.85", "-b:v", "6M", "-tag:v", "hvc1",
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


def expected_cue_output_path(cue: dict, out_dir: Path) -> tuple[Path, str, bool]:
    """Return canonical (output_file, content_hash, is_overlay) for a motion cue."""
    h = _cue_hash(cue)
    is_overlay = bool(cue.get("transparent") or cue.get("template") in OVERLAY_TEMPLATES)
    ext = ".mov" if is_overlay else ".mp4"
    out_file = out_dir / f"{cue['id']}_{cue['template']}_{h}{ext}"
    return out_file, h, is_overlay


def find_existing_cue_media(cue: dict, out_dir: Path) -> Optional[Path]:
    """Locate the best existing rendered media file for a cue (current hash, saved path, or prior version on disk)."""
    if not isinstance(cue, dict) or not cue.get("id") or not cue.get("template"):
        return None
    out_file, _, is_overlay = expected_cue_output_path(cue, out_dir)
    if out_file.is_file() and out_file.stat().st_size > 10_000:
        return out_file
    saved = (cue.get("rendered_path") or "").strip()
    if saved:
        sp = Path(saved)
        if sp.is_file() and sp.stat().st_size > 10_000 and ".rendering." not in sp.name:
            return sp
    if out_dir.is_dir():
        ext = ".mov" if is_overlay else ".mp4"
        prefix = f"{cue['id']}_{cue['template']}_"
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
    if dur > 0.5:
        seek_sec = min(max(1.8, authored_dur * 0.55), max(0.3, dur - 0.8))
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


def reconcile_motion_cues_with_disk(
    cues: list[dict],
    out_dir: Path,
    is_running: bool = False,
    verify_probe: bool = False,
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

    if not is_running and out_dir.is_dir():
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
        out_file, h, _ = expected_cue_output_path(cue, out_dir)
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
            legacy_media = find_existing_cue_media(cue, out_dir) if not verify_probe else None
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

    enabled = [c for c in (cues or []) if isinstance(c, dict) and c.get("enabled")]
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
def render_motion_cues_batch(
    cues: list[dict],
    out_dir: Path,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    save_cb: Optional[Callable[[list[dict]], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    active_proc_cb: Optional[Callable[[Optional[subprocess.Popen]], None]] = None,
    only_cue_ids: Optional[set[str]] = None,
) -> list[dict]:
    """Render enabled motion cues locally via Remotion (Option A: warm persistent browser + overlapped VideoToolbox ffmpeg + atomic Resume)."""
    engine_dir = find_motion_engine_dir()
    if not engine_dir:
        raise RuntimeError(
            "Local Remotion motion_engine not found — ensure motion_engine/node_modules is installed."
        )
    out_dir.mkdir(parents=True, exist_ok=True)

    # First reconcile with disk: recover any valid finished clips, clean crashed .rendering temp files,
    # and remove any truncated/corrupt legacy clips before deciding what needs rendering.
    summary = reconcile_motion_cues_with_disk(cues, out_dir, is_running=False, verify_probe=True)
    if (summary["recovered_count"] or summary["invalidated_count"]) and save_cb:
        save_cb(cues)

    enabled_cues = [c for c in cues if c.get("enabled")]
    if only_cue_ids:
        target_cues = [c for c in enabled_cues if c.get("id") in only_cue_ids]
    else:
        target_cues = enabled_cues

    total = len(enabled_cues)
    if total == 0 or not target_cues:
        return cues

    base_cmd, env = _build_remotion_runtime(engine_dir)
    concurrency = _optimal_remotion_concurrency()

    # Check which target cues actually still need rendering
    pending_cues = []
    for c in target_cues:
        out_file, h, _ = expected_cue_output_path(c, out_dir)
        is_cached = (
            not only_cue_ids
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

    state_lock = threading.Lock()
    post_futures: list = []

    def _finalize_clip(
        cue_ref: dict,
        tmp_path: Path,
        final_path: Path,
        cue_hash: str,
        is_ov: bool,
        staged_p: Optional[Path],
    ) -> None:
        try:
            if is_ov:
                compress_alpha_overlay_hevc(tmp_path, env=env, extend_handle_sec=MOTION_EXTEND_HANDLE_SEC)
            else:
                append_opaque_tail_handle(tmp_path, extend_handle_sec=MOTION_EXTEND_HANDLE_SEC, env=env)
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

            out_file, h, is_overlay = expected_cue_output_path(cue, out_dir)
            ext = out_file.suffix

            if (
                not only_cue_ids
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

            render_props = dict(cue.get("props") or {})
            staged_file: Optional[Path] = None
            if cue["template"] == "media_showcase":
                img_path = (render_props.get("imagePath") or "").strip()
                if not img_path or not os.path.isfile(img_path):
                    with state_lock:
                        cue["status"] = "error"
                        cue["error"] = f"Source screenshot missing on disk: {img_path}"
                        if save_cb:
                            save_cb(cues)
                    continue
                stage_root = (bundle_dir / "public" / "stage") if (bundle_dir and (bundle_dir / "public").is_dir()) else (
                    (bundle_dir / "stage") if bundle_dir else (engine_dir / "public" / "stage")
                )
                stage_root.mkdir(parents=True, exist_ok=True)
                img_ext = Path(img_path).suffix.lower() or ".png"
                stage_name = f"{cue['id']}_{h}{img_ext}"
                staged_file = stage_root / stage_name
                shutil.copy2(img_path, staged_file)
                render_props["stageFile"] = f"stage/{stage_name}"
            elif cue["template"] in ("stock_price_trace", "pip_chart_frame"):
                logo_path = (render_props.get("logoPath") or "").strip()
                if not logo_path and render_props.get("ticker"):
                    logo_path = fetch_ticker_logo(str(render_props["ticker"]))
                if logo_path and os.path.isfile(logo_path):
                    stage_root = (bundle_dir / "public" / "stage") if (bundle_dir and (bundle_dir / "public").is_dir()) else (
                        (bundle_dir / "stage") if bundle_dir else (engine_dir / "public" / "stage")
                    )
                    stage_root.mkdir(parents=True, exist_ok=True)
                    stage_name = f"logo_{cue['id']}_{h}.png"
                    staged_file = stage_root / stage_name
                    shutil.copy2(logo_path, staged_file)
                    render_props["logoStageFile"] = f"stage/{stage_name}"

            input_props = {
                "template": cue["template"],
                "durationSec": float(cue.get("duration_sec") or 5.0),
                "transparent": is_overlay,
                "props": render_props,
            }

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
                        "inputProps": input_props,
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
                    fut = post_pool.submit(_finalize_clip, cue, tmp_out, out_file, h, is_overlay, staged_file)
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


def merge_render_results_into_motion(fresh_motion: dict, rendered_cues: list[dict]) -> dict:
    """Safely merge render output fields by cue ID into fresh DB motion state without clobbering user edits."""
    by_id = {c["id"]: c for c in (rendered_cues or []) if isinstance(c, dict) and c.get("id")}
    merged_cues = []
    for cur in (fresh_motion.get("cues") or []):
        cid = cur.get("id")
        ren = by_id.get(cid)
        if ren:
            updated = dict(cur)
            # Only apply render output if the cue's content hash wasn't edited mid-render
            if ren.get("status") == "rendered" and ren.get("render_hash") == _cue_hash(cur):
                updated["rendered_path"] = ren.get("rendered_path", "")
                if ren.get("native_duration_sec"):
                    updated["native_duration_sec"] = ren["native_duration_sec"]
                updated["render_hash"] = ren.get("render_hash", "")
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
    """Convert rendered motion cues into standard V3 video visual placement dicts for export_fcpxml()."""
    placements = []
    for c in (cues or []):
        if not c.get("enabled"):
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
