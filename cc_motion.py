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
}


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


def build_director_prompt(units: list[dict], density: str = "high") -> str:
    """Build the AI Visual Director prompt from final kept units + exact source timestamps."""
    kept = [u for u in (units or []) if u.get("keep")]
    if not kept:
        return ""
    total_dur = max(1.0, float(kept[-1]["end"]) - float(kept[0]["start"]))
    if density == "hook_only":
        target_desc = "Focus ONLY on the opening 65 seconds (Intro Hook): output 4 to 6 high-impact animated beats."
        kept_for_prompt = [u for u in kept if float(u["start"]) <= float(kept[0]["start"]) + 75.0]
    elif density == "balanced":
        est = max(6, min(16, int(round(total_dur / 38.0)) + 3))
        target_desc = (
            f"Opening 60s Hook: 4-5 high-density beats. Body (after 60s): 1 graphic every ~30-45s "
            f"(target ~{est} total cues across the full video)."
        )
        kept_for_prompt = kept
    else:  # "high" (default per user preference)
        est = max(8, min(26, int(round(total_dur / 22.0)) + 4))
        target_desc = (
            f"Opening 60s Hook: 4-6 high-density beats. Body (after 60s): 1 graphic every ~15-25s "
            f"(target ~{est} total cues across the full video — keep viewers visually engaged without overlapping cues)."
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

    return f"""You are the Lead Motion Graphics Director for "Fundamentals of Investing" (an elevated, institutional tech & AI stock investing YouTube channel hosted by Tevis).

Your job: Read the exact kept spoken transcript below (with source timestamps in seconds) and output a JSON array of animated motion graphics cues to be rendered locally in Tevis's Royal Navy (#050B2F) & Brushed Gold (#E3AD5B) brand kit and placed on Track V3 in DaVinci Resolve.

PACING TARGET:
{target_desc}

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
    """Robustly extract a JSON array from LLM output (handles markdown fences or preamble)."""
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
    parsed = json.loads(txt)
    if isinstance(parsed, dict) and isinstance(parsed.get("cues"), list):
        parsed = parsed["cues"]
    if not isinstance(parsed, list):
        raise ValueError("AI Director did not return a JSON array of cues")
    return parsed


def _call_gemini_director(prompt: str, api_key: str, model: str = "gemini-2.5-pro") -> tuple[str, str]:
    """Call Gemini REST API with automatic fallback from 2.5-pro -> 2.5-flash if quota/model error."""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Gemini API key is required — add it in ClipCutter Settings (free at aistudio.google.com)")
    models_to_try = [model] if model else ["gemini-2.5-pro"]
    if "gemini-2.5-flash" not in models_to_try:
        models_to_try.append("gemini-2.5-flash")

    last_err = None
    for mdl in models_to_try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={key}"
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.45,
                "responseMimeType": "application/json",
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            cands = data.get("candidates") or []
            if not cands:
                raise RuntimeError("Empty Gemini response")
            parts = ((cands[0].get("content") or {}).get("parts")) or []
            text = "".join(p.get("text", "") for p in parts)
            if text.strip():
                return text, mdl
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")[:260]
            last_err = f"Gemini ({mdl}) HTTP {e.code}: {err_body}"
            log.warning("%s — trying fallback if available", last_err)
            if e.code in (401, 403):
                raise RuntimeError(f"Invalid Gemini API key (HTTP {e.code}): check your key in Settings")
        except Exception as e:
            last_err = f"Gemini ({mdl}) error: {e}"
            log.warning("%s", last_err)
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


def normalize_and_enrich_cues(raw_cues: list[dict], units: list[dict], max_duration: float = 0.0) -> list[dict]:
    """Validate AI-generated cues, prevent overlaps, and fetch real Yahoo Finance price data for charts."""
    kept = [u for u in (units or []) if u.get("keep")]
    vid_dur = max_duration or (float(kept[-1]["end"]) if kept else 600.0)

    cleaned = []
    ticker_cache: dict[str, Optional[dict]] = {}

    for item in raw_cues:
        if not isinstance(item, dict):
            continue
        tpl = str(item.get("template") or "").strip().lower()
        if tpl not in VALID_TEMPLATES:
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
    return non_overlapping


def generate_motion_cues(
    units: list[dict],
    provider: str = "gemini",
    api_key: str = "",
    model: str = "gemini-2.5-pro",
    density: str = "high",
    max_duration: float = 0.0,
) -> tuple[list[dict], str]:
    """Run the AI Visual Director to propose Royal Navy & Gold motion cues from kept transcript."""
    prompt = build_director_prompt(units, density=density)
    if not prompt:
        return [], "no-speech"

    prov = (provider or "gemini").strip().lower()
    if prov == "gemini":
        raw, used_model = _call_gemini_director(prompt, api_key, model or "gemini-2.5-pro")
    elif prov == "openai":
        raw, used_model = _call_openai_director(prompt, api_key, model or "gpt-4.1")
    elif prov == "anthropic":
        raw, used_model = _call_anthropic_director(prompt, api_key, model or "claude-sonnet-4-5")
    else:
        raise ValueError(f"Unsupported AI Director provider: {prov}")

    raw_cues = _extract_json_array(raw)
    cues = normalize_and_enrich_cues(raw_cues, units, max_duration=max_duration)
    return cues, f"{prov}:{used_model}"


def parse_pasted_cue_plan(raw_json_text: str, units: list[dict], max_duration: float = 0.0) -> list[dict]:
    """Parse a JSON cue plan pasted from ChatGPT/Claude (zero-API setup workflow)."""
    raw_cues = _extract_json_array(raw_json_text)
    return normalize_and_enrich_cues(raw_cues, units, max_duration=max_duration)


def _cue_hash(cue: dict) -> str:
    payload = json.dumps(
        {
            "template": cue.get("template"),
            "duration_sec": round(float(cue.get("duration_sec") or 5.0), 2),
            "transparent": bool(cue.get("transparent")),
            "props": cue.get("props") or {},
        },
        sort_keys=True,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def render_motion_cues_batch(
    cues: list[dict],
    out_dir: Path,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> list[dict]:
    """Render all enabled motion cues locally via Remotion (skipping cached unchanged clips)."""
    engine_dir = find_motion_engine_dir()
    if not engine_dir:
        raise RuntimeError(
            "Local Remotion motion_engine not found — ensure motion_engine/node_modules is installed."
        )
    remotion_bin = str(engine_dir / "node_modules" / ".bin" / "remotion")
    out_dir.mkdir(parents=True, exist_ok=True)

    enabled_cues = [c for c in cues if c.get("enabled")]
    total = len(enabled_cues)
    if total == 0:
        return cues

    env = os.environ.copy()
    for p in ("/opt/homebrew/bin", "/usr/local/bin"):
        if p not in env.get("PATH", ""):
            env["PATH"] = p + ":" + env.get("PATH", "")

    for idx, cue in enumerate(enabled_cues, start=1):
        h = _cue_hash(cue)
        is_overlay = bool(cue.get("transparent") or cue.get("template") in OVERLAY_TEMPLATES)
        ext = ".mov" if is_overlay else ".mp4"
        out_file = out_dir / f"{cue['id']}_{cue['template']}_{h}{ext}"

        if out_file.exists() and out_file.stat().st_size > 10_000 and cue.get("render_hash") == h:
            cue["rendered_path"] = str(out_file)
            cue["status"] = "rendered"
            if progress_cb:
                progress_cb(idx, total, f"Cached {idx}/{total}: {cue.get('label', '')}")
            continue

        if progress_cb:
            progress_cb(idx, total, f"Rendering {idx}/{total}: {cue.get('label', cue['template'])}")
        cue["status"] = "rendering"

        input_props = {
            "template": cue["template"],
            "durationSec": float(cue.get("duration_sec") or 5.0),
            "transparent": is_overlay,
            "props": cue.get("props") or {},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(input_props, tf)
            props_path = tf.name

        try:
            cmd = [
                remotion_bin,
                "render",
                "src/index.ts",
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
                cue["rendered_path"] = str(out_file)
                cue["render_hash"] = h
                cue["status"] = "rendered"
                cue.pop("error", None)
        finally:
            try:
                os.unlink(props_path)
            except OSError:
                pass

    return cues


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
