"""ClipCutter Motion Graphics Director & Local Remotion Renderer.

Turns a Pre-Vetted Rough Cut transcript (exact kept units + word timestamps) into
brand-matched Royal Navy (#050B2F) & Brushed Gold (#E3AD5B) animated motion graphics
rendered 100% locally via Remotion on Apple Silicon, placed non-destructively on V3
in DaVinci Resolve alongside optional royalty-free background music on A3.

Zero extra pip dependencies: uses stdlib urllib for Gemini/OpenAI/Anthropic APIs
and Yahoo Finance real historical price curves.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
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

OVERLAY_TEMPLATES = {"checklist_overlay", "drawdown_overlay"}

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

    combined = list(ai_cues or []) + merged_framed
    combined.sort(key=lambda c: float(c.get("start_sec") or 0.0))
    return combined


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


def fetch_ticker_history(ticker: str, range_str: str = "1y", interval: str = "1wk") -> Optional[dict]:
    """Fetch real historical closing prices from Yahoo Finance chart API (free, stdlib urllib)."""
    sym = re.sub(r"[^A-Za-z0-9.\-^]", "", (ticker or "").strip().upper())
    if not sym or len(sym) > 10:
        return None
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
        closes = (((r0.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
        pts = [round(float(v), 2) for v in closes if v is not None and not math.isnan(float(v))]
        if len(pts) < 6:
            return None
        # Downsample cleanly to <= 32 smooth points for crisp Remotion SVG rendering
        if len(pts) > 32:
            step = (len(pts) - 1) / 31.0
            pts = [pts[int(round(i * step))] for i in range(32)]
        return {
            "ticker": sym,
            "companyName": meta.get("shortName") or meta.get("longName") or sym,
            "pricePoints": pts,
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
            est = max(3, min(6, int(round(total_dur / 42.0))))
            target_desc = (
                f"This is a BODY chapter ({total_dur:.0f}s). Output {est} crisp, high-value animated beats "
                f"(~1 graphic every 35-45s). Do NOT use `agenda_roadmap` in body chapters."
            )
        else:
            est = max(5, min(9, int(round(total_dur / 26.0))))
            target_desc = (
                f"This is a BODY chapter ({total_dur:.0f}s). Output {est} high-impact animated beats "
                f"(~1 graphic every 20-30s, never overlapping). Do NOT use `agenda_roadmap` in body chapters."
            )
        kept_for_prompt = kept
    elif density == "balanced":
        est = max(5, min(10, int(round(total_dur / 38.0)) + 2))
        target_desc = (
            f"Opening 60s Hook: 4-5 high-density beats. Rest of this section: 1 graphic every ~35-45s "
            f"(target ~{est} cues in this section)."
        )
        kept_for_prompt = kept
    else:  # "high" (default per user preference)
        est = max(7, min(12, int(round(total_dur / 24.0)) + 3))
        target_desc = (
            f"Opening 60s Hook: 4-6 high-density beats. Rest of this section: 1 graphic every ~20-30s "
            f"(target ~{est} cues in this section — keep viewers visually engaged without overlapping cues)."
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
2. NEVER use the same template twice in a row. Mix full-screen graphics with transparent floating overlays (`checklist_overlay`, `drawdown_overlay`) so Tevis stays connected on camera.
3. Keep durations crisp (3.5s to 8.5s each) and NEVER overlap two cues (leave at least 1.5s gap between `end_sec` of one cue and `start_sec` of the next).
4. Do NOT place a graphic over the "without further ado / let's get into the news" transition (Tevis's animated Title Card automatically sits there).
5. Use exact `start_sec` and `end_sec` matching the timestamps in brackets `[start - end]` below.

AVAILABLE TEMPLATES & EXACT `props` SCHEMA:
1. "catalyst_chart" (Full-screen real Yahoo Finance stock chart + 2-4 stacked catalyst cards — BEST whenever discussing a stock's price + multiple catalysts/deals):
   props: {{"ticker": "NBIS", "companyName": "Nebius Group", "headline": "Short 5-7 word headline", "priceBadge": "$80 / sh", "pinLabel": "Sept 2025 Level", "rightKicker": "KEY CATALYSTS", "rightTitle": "Same Price. Bigger Business.", "catalysts": [{{"title": "Meta Agreement", "subtitle": "Hyperscaler cloud deal", "tag": "NEW DEAL", "delaySec": 0.9}}]}}
2. "time_rewind" (Full-screen animated calendar rewind + stock entry ticket — BEST for "go back in time / remember when X traded at $Y"):
   props: {{"pill": "Rewind · Sept 2025", "targetDate": "SEP 2025", "ticker": "NBIS", "companyName": "Nebius Group", "priceText": "$80", "subLabel": "per share"}}
3. "stat_hero" (Full-screen 3D fanned report deck + big rolling number — BEST for a big number: pages, $ millions/billions, %, years):
   props: {{"pill": "Short top pill", "docHeader": "Report / Company", "docTitle": "SHORT TITLE", "docSub": "Date / Context", "prefix": "$", "statNumber": 550, "suffix": "M", "statUnit": "Potential Selling", "sentiment": "gold|bullish|bearish"}}
4. "checklist_overlay" (TRANSPARENT floating glass card beside Tevis's face — BEST for 2-4 pros/cons, bull/bear points, or quick takeaways):
   props: {{"pill": "KEY TAKEAWAYS", "items": [{{"text": "Short crisp point (<=6 words)", "positive": true, "delaySec": 0.35}}, {{"text": "Risk or counterpoint", "positive": false, "delaySec": 1.6}}]}}
5. "drawdown_overlay" (TRANSPARENT floating red drawdown or green breakout mini-chart beside Tevis's face — BEST for volatility/pullback/rally commentary):
   props: {{"pill": "MARKET DRAWDOWN", "leftLabel": "Short label", "badgeText": "Short takeaway", "bullish": false}}
6. "news_callout" (Full-screen news/research headline with magnified glowing highlight strip — BEST when citing a specific news event, headline, or percentage move):
   props: {{"sourcePill": "Market News · Date", "sectionLabel": "MARKETS", "headline": "Full punchy headline", "highlight": "exact 3-5 word phrase to magnify", "snippet": "1-sentence context", "sentiment": "gold|bullish|bearish"}}
7. "quote_highlight" (Full-screen crisp white document card with animated gold highlighter sweep — BEST for a notable thesis statement, letter excerpt, or CEO quote):
   props: {{"pill": "KEY INSIGHT", "source": "Source / Context", "beforeText": "Short lead-in context", "highlightText": "Exact punchy sentence to highlight", "afterText": ""}}
8. "price_vs_fundamentals" (Full-screen divergence chart showing flat/down price vs rising fundamentals — BEST when contrasting valuation disconnect / margin of safety / mispricing):
   props: {{"pill": "Conviction Check", "title": "Why Drawdowns Create Mispricing", "subtitle": "Business growth vs. stock price", "topSeries": "Business Fundamentals", "bottomSeries": "Stock Price", "gapTitle": "THE DISCOUNT GAP", "gapSub": "Bigger business, same price"}}
9. "agenda_roadmap" (Full-screen 3-part "In this video" roadmap — BEST once in the intro hook when Tevis previews 3 things he'll cover):
   props: {{"heading": "In this video", "items": [{{"title": "Point 1", "subtitle": "Short sub", "delaySec": 0.2}}, {{"title": "Point 2", "subtitle": "Short sub", "delaySec": 1.2}}, {{"title": "Point 3", "subtitle": "Short sub", "delaySec": 2.2}}]}}
10. "metric_compare" (Full-screen 2-column institutional comparison card — BEST for Then vs Now, Bull vs Bear, Company A vs Company B):
    props: {{"pill": "COMPARISON", "leftTitle": "Then", "leftValue": "$10B", "leftBullets": ["Point 1", "Point 2"], "rightTitle": "Today", "rightValue": "$45B", "rightBullets": ["Upgrade 1", "Upgrade 2"]}}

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
    ticker_cache: dict[str, Optional[dict]] = {}
    res_wins = sorted(
        [(float(w["start_sec"]), float(w["end_sec"])) for w in (reserved_windows or []) if float(w["end_sec"]) > float(w["start_sec"])],
        key=lambda x: x[0],
    )

    for item in raw_cues:
        if not isinstance(item, dict):
            continue
        tpl = str(item.get("template") or "").strip().lower()
        if tpl not in VALID_TEMPLATES or tpl == "media_showcase":
            continue
        try:
            s = max(0.0, float(item.get("start_sec", 0.0)))
            e = float(item.get("end_sec", s + 5.0))
        except (TypeError, ValueError):
            continue
        dur = max(2.5, min(14.0, e - s))
        e = min(vid_dur, s + dur)
        if e - s < 2.0:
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

        props = item.get("props") if isinstance(item.get("props"), dict) else {}
        # Enrich catalyst_chart with real Yahoo Finance 1-year price points!
        has_real = False
        if tpl == "catalyst_chart" and props.get("ticker"):
            tk = str(props["ticker"]).strip().upper()
            if tk not in ticker_cache:
                ticker_cache[tk] = fetch_ticker_history(tk)
            yf = ticker_cache[tk]
            if yf:
                props["pricePoints"] = yf["pricePoints"]
                has_real = True
                if not props.get("companyName") or props["companyName"] == tk:
                    props["companyName"] = yf["companyName"]
                if not props.get("priceBadge"):
                    props["priceBadge"] = f"${yf['latestPrice']:.2f}"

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
        if non_overlapping and c["start_sec"] < non_overlapping[-1]["end_sec"] + 0.5:
            prev = non_overlapping[-1]
            # Trim previous slightly if possible, otherwise skip colliding cue
            if c["start_sec"] - prev["start_sec"] >= 3.0:
                prev["end_sec"] = round(c["start_sec"] - 0.5, 2)
                prev["duration_sec"] = round(prev["end_sec"] - prev["start_sec"], 2)
                non_overlapping.append(c)
            else:
                continue
        else:
            non_overlapping.append(c)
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
    return non_overlapping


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


def generate_motion_cues(
    units: list[dict],
    provider: str = "gemini",
    api_key: str = "",
    model: str = "gemini-3.5-flash",
    density: str = "high",
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
    upgrade_briefs: Optional[list[dict]] = None,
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
    used_label = used_models[0] if used_models else (model or "gemini-3.5-flash")
    return cues, f"{prov}:{used_label}"


def parse_pasted_cue_plan(
    raw_json_text: str,
    units: list[dict],
    max_duration: float = 0.0,
    reserved_windows: Optional[list[dict]] = None,
) -> list[dict]:
    """Parse a JSON cue plan pasted from ChatGPT/Claude (zero-API setup workflow)."""
    raw_cues = _extract_json_array(raw_json_text)
    return normalize_and_enrich_cues(
        raw_cues, units, max_duration=max_duration, reserved_windows=reserved_windows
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
            "sfx_v": 2,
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


def compress_alpha_overlay_hevc(mov_path: Path, env: Optional[dict] = None) -> bool:
    """Compress a ProRes 4444 alpha .mov into Apple Silicon HEVC-with-Alpha (~50-90x smaller, native macOS/Resolve).

    Atomically replaces mov_path ONLY if transcoding succeeds cleanly; falls back safely to ProRes on any error.
    """
    if not mov_path.is_file() or os.uname().sysname != "Darwin":
        return False
    tmp_out = mov_path.with_suffix(".hevc_tmp.mov")
    cmd = [
        "ffmpeg", "-y", "-i", str(mov_path),
        "-c:v", "hevc_videotoolbox", "-pix_fmt", "bgra",
        "-alpha_quality", "0.85", "-b:v", "6M", "-tag:v", "hvc1",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        str(tmp_out),
    ]
    try:
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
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


def render_motion_cues_batch(
    cues: list[dict],
    out_dir: Path,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    save_cb: Optional[Callable[[list[dict]], None]] = None,
) -> list[dict]:
    """Render all enabled motion cues locally via Remotion (1-time bundle + skip cached unchanged clips)."""
    engine_dir = find_motion_engine_dir()
    if not engine_dir:
        raise RuntimeError(
            "Local Remotion motion_engine not found — ensure motion_engine/node_modules is installed."
        )
    out_dir.mkdir(parents=True, exist_ok=True)

    enabled_cues = [c for c in cues if c.get("enabled")]
    total = len(enabled_cues)
    if total == 0:
        return cues

    base_cmd, env = _build_remotion_runtime(engine_dir)

    # Check if any cue actually needs rendering before bundling
    needs_render = any(
        not (
            (out_dir / f"{c['id']}_{c['template']}_{_cue_hash(c)}{'.mov' if (c.get('transparent') or c.get('template') in OVERLAY_TEMPLATES) else '.mp4'}").exists()
            and c.get("render_hash") == _cue_hash(c)
        )
        for c in enabled_cues
    )

    bundle_dir: Optional[Path] = None
    entry_target = "src/index.ts"
    if needs_render:
        if progress_cb:
            progress_cb(0, total, "Preparing local Royal Navy & Gold motion engine (1-time bundle)…")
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

    try:
        for idx, cue in enumerate(enabled_cues, start=1):
            h = _cue_hash(cue)
            is_overlay = bool(cue.get("transparent") or cue.get("template") in OVERLAY_TEMPLATES)
            ext = ".mov" if is_overlay else ".mp4"
            out_file = out_dir / f"{cue['id']}_{cue['template']}_{h}{ext}"

            if out_file.exists() and out_file.stat().st_size > 10_000 and cue.get("render_hash") == h:
                cue["rendered_path"] = str(out_file)
                cue["status"] = "rendered"
                cue.pop("error", None)
                if progress_cb:
                    progress_cb(idx, total, f"Cached {idx}/{total}: {cue.get('label', '')}")
                continue

            if progress_cb:
                progress_cb(idx - 1, total, f"Rendering {idx}/{total}: {cue.get('label', cue['template'])}")
            cue["status"] = "rendering"

            render_props = dict(cue.get("props") or {})
            staged_file: Optional[Path] = None
            if cue["template"] == "media_showcase":
                img_path = (render_props.get("imagePath") or "").strip()
                if not img_path or not os.path.isfile(img_path):
                    cue["status"] = "error"
                    cue["error"] = f"Source screenshot missing on disk: {img_path}"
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

            input_props = {
                "template": cue["template"],
                "durationSec": float(cue.get("duration_sec") or 5.0),
                "transparent": is_overlay,
                "props": render_props,
            }
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
                json.dump(input_props, tf)
                props_path = tf.name

            try:
                cmd = base_cmd + [
                    "render",
                    entry_target,
                    "DynamicMotionClip",
                    str(out_file),
                    f"--props={props_path}",
                    "--concurrency=6",
                ]
                if is_overlay:
                    # ProRes 4444 with alpha transparency so DaVinci Resolve composites directly over V1!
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
                res = subprocess.run(cmd, cwd=str(engine_dir), env=env, capture_output=True, text=True, timeout=180)
                if res.returncode != 0 or not out_file.exists():
                    err = (res.stderr or res.stdout or "Remotion render failed")[-300:]
                    log.error("Motion cue %s failed: %s", cue["id"], err)
                    cue["status"] = "error"
                    cue["error"] = err
                else:
                    if is_overlay:
                        compress_alpha_overlay_hevc(out_file, env=env)
                    cue["rendered_path"] = str(out_file)
                    cue["render_hash"] = h
                    cue["status"] = "rendered"
                    cue.pop("error", None)
                if progress_cb:
                    progress_cb(idx, total, f"Done {idx}/{total}: {cue.get('label', cue['template'])}")
                if save_cb:
                    save_cb(cues)
            finally:
                try:
                    os.unlink(props_path)
                except OSError:
                    pass
                if staged_file and staged_file.exists():
                    try:
                        staged_file.unlink()
                    except OSError:
                        pass
    finally:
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
                updated["render_hash"] = ren.get("render_hash", "")
                updated["status"] = "rendered"
                updated.pop("error", None)
            elif ren.get("status") == "error":
                updated["status"] = "error"
                updated["error"] = ren.get("error", "Render failed")
            elif ren.get("status") == "rendering":
                updated["status"] = "rendering"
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
            "native_duration_sec": dur,
            "fps_num": 30,
            "fps_den": 1,
            "has_audio": True,
            "audio_rate": 48000,
            "audio_channels": 2,
            "note": f"AI Motion: {c.get('label', '')}",
        })
    return placements
