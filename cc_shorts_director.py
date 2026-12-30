"""ClipCutter AI Shorts Producer & Visual Director.

Acts as a deliberate, human-caliber Vertical Shorts Producer combining Tevis's
YouTube Shorts & Instagram Reels algorithm playbooks with WhisperX 20ms precision:

  1. Strict Rough Cut Outtake Guard (`clip_segments_to_kept_spans`):
     Intersects every Studio Long-Form Short strictly against the Rough Cut's final
     kept timeline (`timeline_json` / `keep: true` units) so zero raw outtakes or
     retakes can ever slip into a Short — with zero extra video upload needed.
  2. Surgical Script Tightener (`tighten_short_words_and_spans`):
     Compresses dead pauses (>0.35s -> 0.10s), strips standalone vocal fillers
     ("um", "uh", repeated stutters, "you know") + Producer-flagged rambling intros,
     producing a non-destructive Redline Script diff (toggleable Tightened vs Uncut).
  3. 2-Stage AI Shorts Producer & Visual Director (`direct_short_job`, $0 Claude CLI):
     - Editorial Producer: Single Core Thesis, Payoff, Intelligent Format Recommendation
       (+ 1-sentence rationale), 5-Signal YT Shorts + IG Reels Algorithm Scorecard (0-100),
       Loopability coaching, and optimal 18-38s tight cut spans.
     - Visual Director: 5-9 word-synced dynamic motion beats (1 fresh graphic every
       3.5-6.5s, never repeating templates back-to-back, anchored verbatim via
       WhisperX `trigger_phrase` word matching — mirroring Long-Form Motion Studio).
"""

from __future__ import annotations

import copy
import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cc_director_v2 as director_v2
import cc_factlock as factlock
import cc_short_rejects as rejects
from cc_config import load_config
from cc_db import row_to_dict, with_db, safe_json as _safe_json
from cc_log import log

# ---------- Filler & Word Normalization Helpers ----------

_SINGLE_FILLERS = {
    "um", "uh", "umm", "uhh", "uhm", "er", "erm", "ah", "ahh", "hmm", "hm",
}
_BIGRAM_FILLERS = {
    ("you", "know"),
    ("i", "mean"),
    ("kind", "of"),
    ("sort", "of"),
}
_WHISPER_HALLUCINATION_PHRASES = (
    ("thanks", "for", "watching"),
    ("thank", "you", "for", "watching"),
    ("please", "subscribe"),
    ("thanks", "for", "listening"),
    ("thank", "you", "for", "listening"),
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9$%]+")


def _norm_tok(w: str) -> str:
    return _NON_ALNUM_RE.sub("", (w or "").lower()).strip()


# ---------- 1. Strict Rough Cut Outtake Elimination Guard ----------

def extract_kept_timeline_spans(roughcut_job: Dict[str, Any]) -> List[Tuple[float, float]]:
    """Extract clean sorted non-overlapping (start, end) source-time spans from a Rough Cut's final kept edit.

    Prefers `timeline_json` (the exact cut list sent to DaVinci Resolve) and falls back to
    `analysis_json["units"]` where `keep` is truthy. Guarantees outtakes/retakes are excluded.
    """
    spans: List[Tuple[float, float]] = []

    tl = _safe_json(roughcut_job.get("timeline_json"), None)
    if isinstance(tl, dict):
        clips = tl.get("clips") or tl.get("segments") or tl.get("kept_clips") or []
    elif isinstance(tl, list):
        clips = tl
    else:
        clips = []

    for c in clips:
        if not isinstance(c, dict):
            continue
        if c.get("keep") is False or c.get("deleted") is True:
            continue
        s = c.get("src_start", c.get("source_start", c.get("start")))  # src_*: what the rough cut's own timeline uses
        e = c.get("src_end", c.get("source_end", c.get("end")))
        if s is not None and e is not None:
            try:
                t0, t1 = float(s), float(e)
                if t1 > t0 + 0.08:
                    spans.append((t0, t1))
            except (TypeError, ValueError):
                pass

    if not spans:
        analysis = _safe_json(roughcut_job.get("analysis_json"), {})
        for u in (analysis.get("units") or []):
            if not u.get("keep"):
                continue
            try:
                t0, t1 = float(u.get("start", 0.0)), float(u.get("end", 0.0))
                if t1 > t0 + 0.08:
                    spans.append((t0, t1))
            except (TypeError, ValueError):
                pass

    if not spans:
        return []
    spans.sort(key=lambda x: x[0])
    merged: List[Tuple[float, float]] = [spans[0]]
    for t0, t1 in spans[1:]:
        if t0 <= merged[-1][1] + 0.06:
            merged[-1] = (merged[-1][0], max(merged[-1][1], t1))
        else:
            merged.append((t0, t1))
    return merged


def clip_segments_to_kept_spans(
    segments: List[Dict[str, Any]],
    kept_spans: List[Tuple[float, float]],
) -> List[Dict[str, Any]]:
    """Intersect candidate Short segments strictly with Rough Cut kept spans so ZERO outtakes slip through."""
    if not kept_spans or not segments:
        return list(segments or [])
    out: List[Dict[str, Any]] = []
    for seg in segments:
        try:
            s0 = float(seg.get("start", 0.0))
            s1 = float(seg.get("end", 0.0))
        except (TypeError, ValueError):
            continue
        role = str(seg.get("role") or "story")
        for k0, k1 in kept_spans:
            a = max(s0, k0)
            b = min(s1, k1)
            if b > a + 0.18:
                out.append({"start": round(a, 3), "end": round(b, 3), "role": role})
    return out


# ---------- 2. Surgical WhisperX Pause & Filler Script Tightener ----------

def tighten_short_words_and_spans(
    source_words: List[Dict[str, Any]],
    base_segments: List[Dict[str, Any]],
    *,
    max_pause_sec: float = 0.32,
    keep_breath_sec: float = 0.09,
    cut_fillers: bool = True,
    extra_cut_ranges: Optional[List[Tuple[float, float]]] = None,
) -> Dict[str, Any]:
    """Build tightened source-time cut spans + remapped 20ms words + Redline Script diff.

    Preserves exact `base_segments` order (so out-of-order Cold Open hooks stay at t=0.0s!),
    strips Whisper silence hallucinations ("Thanks for watching!"), trims dead silences
    (> `max_pause_sec`), removes standalone vocal fillers & repeated stutter words, and
    honors any AI Producer `extra_cut_ranges`.
    """
    if not base_segments:
        return {
            "tight_segments": [],
            "tight_words": [],
            "redline": [],
            "raw_dur_sec": 0.0,
            "tight_dur_sec": 0.0,
            "saved_sec": 0.0,
            "fillers_removed": 0,
            "pauses_trimmed": 0,
        }

    raw_dur = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in base_segments)
    cuts = list(extra_cut_ranges or [])
    pad = max(0.03, min(0.08, keep_breath_sec * 0.55))

    merged_segs: List[Dict[str, Any]] = []
    tight_words: List[Dict[str, Any]] = []
    redline: List[Dict[str, Any]] = []
    fillers_removed = 0
    pauses_trimmed = 0
    cursor = 0.0
    any_words = False

    # Process each base segment independently in EXACT segment order so Cold Opens stay first!
    for seg_idx, seg in enumerate(base_segments):
        s0, s1 = float(seg["start"]), float(seg["end"])
        role = str(seg.get("role") or "story")
        seg_words: List[Dict[str, Any]] = []
        for w in (source_words or []):
            ws, we = float(w.get("start", 0.0)), float(w.get("end", 0.0))
            mid = 0.5 * (ws + we)
            if mid >= s0 and mid <= s1:
                seg_words.append({
                    "word": str(w.get("word") or "").strip(),
                    "start": max(s0, ws),
                    "end": min(s1, max(ws + 0.04, we)),
                })

        if not seg_words:
            if s1 > s0 + 0.08:
                merged_segs.append({"start": round(s0, 3), "end": round(s1, 3), "role": role})
                cursor += max(0.0, s1 - s0)
            continue

        any_words = True
        seg_words.sort(key=lambda x: x["start"])
        flags: List[Tuple[bool, str]] = [(True, "") for _ in seg_words]

        # Strip known Whisper silence-hallucination phrases (e.g. "Thanks for watching!")
        norm_toks = [_norm_tok(w["word"]) for w in seg_words]
        for i in range(len(seg_words)):
            if not flags[i][0]:
                continue
            for phrase in _WHISPER_HALLUCINATION_PHRASES:
                plen = len(phrase)
                if i + plen <= len(seg_words) and tuple(norm_toks[i : i + plen]) == phrase:
                    for k in range(i, i + plen):
                        flags[k] = (False, "whisper_hallucination")
                    fillers_removed += plen
                    break

        for i, w in enumerate(seg_words):
            if not flags[i][0]:
                continue
            ws, we = w["start"], w["end"]
            if any(ws >= c0 - 0.04 and we <= c1 + 0.04 for c0, c1 in cuts):
                flags[i] = (False, "producer_trim")
                continue

            if cut_fillers:
                tok = norm_toks[i]
                if tok in _SINGLE_FILLERS:
                    flags[i] = (False, "filler")
                    fillers_removed += 1
                    continue
                # Consecutive duplicate stutter (e.g., "that that", "the the")
                if i > 0 and flags[i - 1][0] and tok and tok == norm_toks[i - 1] and len(tok) >= 2:
                    if (ws - seg_words[i - 1]["end"]) < 0.35:
                        flags[i] = (False, "stutter")
                        fillers_removed += 1
                        continue
                # Isolated bigram fillers ("you know", "I mean", "kind of", "sort of")
                if i + 1 < len(seg_words) and flags[i + 1][0]:
                    pair = (tok, norm_toks[i + 1])
                    if pair in _BIGRAM_FILLERS and (seg_words[i + 1]["start"] - we) < 0.25:
                        flags[i] = (False, "filler")
                        flags[i + 1] = (False, "filler")
                        fillers_removed += 2
                        continue

        # Never chop the very last word's trailing resonance on the final segment
        last_kept_idx = max((idx for idx, fl in enumerate(flags) if fl[0]), default=-1)
        is_final_seg = seg_idx == len(base_segments) - 1

        seg_sub: List[Dict[str, Any]] = []
        cur_s: Optional[float] = None
        cur_e: Optional[float] = None
        prev_kept_idx: Optional[int] = None

        for i, w in enumerate(seg_words):
            kept, _reason = flags[i]
            if not kept:
                if cur_s is not None and cur_e is not None:
                    seg_sub.append({"start": round(cur_s, 3), "end": round(cur_e, 3), "role": role})
                    cur_s, cur_e = None, None
                prev_kept_idx = None
                continue

            ws, we = w["start"], w["end"]
            end_pad = 0.14 if (is_final_seg and i == last_kept_idx) else pad
            if cur_s is None:
                cur_s = max(0.0, ws - pad)
                cur_e = we + end_pad
            else:
                gap = ws - seg_words[prev_kept_idx]["end"] if prev_kept_idx is not None else 0.0
                if gap > max_pause_sec:
                    pauses_trimmed += 1
                    seg_sub.append({"start": round(cur_s, 3), "end": round(cur_e, 3), "role": role})
                    cur_s = max(0.0, ws - pad)
                    cur_e = we + end_pad
                else:
                    cur_e = max(cur_e or we, we + end_pad)
            prev_kept_idx = i

        if cur_s is not None and cur_e is not None:
            seg_sub.append({"start": round(cur_s, 3), "end": round(cur_e, 3), "role": role})

        # Merge tiny adjacent sub-segments within this same segment separated by < 0.06s
        seg_merged: List[Dict[str, Any]] = []
        for sub in seg_sub:
            if seg_merged and sub["start"] <= seg_merged[-1]["end"] + 0.06:
                seg_merged[-1]["end"] = round(max(seg_merged[-1]["end"], sub["end"]), 3)
            elif sub["end"] > sub["start"] + 0.08:
                seg_merged.append(sub)

        for sub in seg_merged:
            sub0, sub1 = float(sub["start"]), float(sub["end"])
            merged_segs.append(sub)
            for i, w in enumerate(seg_words):
                if not flags[i][0]:
                    continue
                ws, we = w["start"], w["end"]
                if we > sub0 + 0.01 and ws < sub1 - 0.01:
                    tight_words.append({
                        "word": w["word"],
                        "start": round(cursor + max(0.0, ws - sub0), 3),
                        "end": round(cursor + max(0.04, min(sub1 - sub0, we - sub0)), 3),
                    })
            cursor += max(0.0, sub1 - sub0)

        for i, w in enumerate(seg_words):
            redline.append({"word": w["word"], "kept": flags[i][0], "reason": flags[i][1]})

    if not any_words:
        return {
            "tight_segments": [dict(s) for s in base_segments],
            "tight_words": [],
            "redline": [],
            "raw_dur_sec": round(raw_dur, 2),
            "tight_dur_sec": round(raw_dur, 2),
            "saved_sec": 0.0,
            "fillers_removed": 0,
            "pauses_trimmed": 0,
        }

    tight_dur = round(cursor, 2)
    saved_sec = round(max(0.0, raw_dur - tight_dur), 2)

    return {
        "tight_segments": merged_segs,
        "tight_words": tight_words,
        "redline": redline,
        "raw_dur_sec": round(raw_dur, 2),
        "tight_dur_sec": tight_dur,
        "saved_sec": saved_sec,
        "fillers_removed": fillers_removed,
        "pauses_trimmed": pauses_trimmed,
    }


# ---------- 3. WhisperX Trigger-Phrase Word Matcher ----------

def match_trigger_phrase_to_words(
    trigger_phrase: str,
    words: List[Dict[str, Any]],
    min_t: float = 0.0,
    fallback_t: float = 0.0,
) -> Tuple[float, bool]:
    """Locate the exact WhisperX onset timestamp of `trigger_phrase` inside `words` (>= `min_t`).

    Returns (matched_start_sec, exact_or_fuzzy_hit).
    """
    if not trigger_phrase or not words:
        return round(max(min_t, fallback_t), 2), False

    needle = [_norm_tok(t) for t in trigger_phrase.split() if _norm_tok(t)]
    if not needle:
        return round(max(min_t, fallback_t), 2), False

    hay = [(_norm_tok(w.get("word") or ""), float(w.get("start", 0.0))) for w in words]
    n_len = len(needle)

    # Pass 1: Exact contiguous subsequence match at or after min_t - 0.3s
    for i in range(0, len(hay) - n_len + 1):
        if hay[i][1] < min_t - 0.35:
            continue
        if all(hay[i + j][0] == needle[j] for j in range(n_len)):
            return round(max(min_t, hay[i][1]), 2), True

    # Pass 2: Best token-overlap window (handles minor ASR punctuation / number splits like "10" vs "$10")
    best_score = 0.0
    best_t = fallback_t
    win = max(n_len, min(n_len + 2, 6))
    needle_set = set(needle)
    for i in range(0, max(1, len(hay) - win + 1)):
        if hay[i][1] < min_t - 0.35:
            continue
        chunk = [hay[k][0] for k in range(i, min(len(hay), i + win))]
        hits = sum(1 for tok in needle_set if tok in chunk)
        ratio = hits / float(len(needle_set))
        if ratio > best_score and ratio >= 0.55:
            best_score = ratio
            best_t = hay[i][1]

    if best_score >= 0.55:
        return round(max(min_t, best_t), 2), True
    return round(max(min_t, fallback_t), 2), False


# ---------- 4. AI Shorts Producer & Visual Director Schema + Prompt ----------

PLAN_TIMEOUT_SEC = 240  # his Claude plan needs longer for a whole Short than the 50 seconds other questions get
SHORTS_DIRECTOR_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "core_thesis": {"type": "string"},
        "payoff_line": {"type": "string"},
        "recommended_layout": {"type": "string"},
        "layout_rationale": {"type": "string"},
        "loop_note": {"type": "string"},
        "producer_note": {"type": "string"},
        "optional_voice_hook": {"type": "string"},
        "algorithm_scores": {
            "type": "object",
            "properties": {
                "swipe_hook": {"type": "integer"},
                "pacing_tightness": {"type": "integer"},
                "single_idea_payoff": {"type": "integer"},
                "share_save_value": {"type": "integer"},
                "loop_discovery": {"type": "integer"},
            },
            "required": [
                "swipe_hook",
                "pacing_tightness",
                "single_idea_payoff",
                "share_save_value",
                "loop_discovery",
            ],
        },
        "keep_window": {
            "type": "object",
            "properties": {
                "start_sec": {"type": "number"},
                "end_sec": {"type": "number"},
                "trim_reason": {"type": "string"},
            },
        },
        "cut_clauses": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start_sec": {"type": "number"},
                    "end_sec": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["start_sec", "end_sec"],
            },
        },
        "banner": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "kicker": {"type": "string"},
                "headline": {"type": "string"},
                "badge": {"type": "string"},
                "sentiment": {"type": "string"},
                "exitSec": {"type": "number"},
            },
            "required": ["kicker", "headline"],
        },
        "beats": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["motion", "image", "video"]},
                    "asset_id": {"type": "string"},
                    "trigger_phrase": {"type": "string"},
                    "start": {"type": "number"},
                    "duration_sec": {"type": "number"},
                    "template": {"type": "string"},
                    "purpose": {"type": "string"},
                    "props": {"type": "object"},
                },
                "required": ["trigger_phrase", "duration_sec"],
            },
        },
        "suggested_slots": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "trigger_phrase": {"type": "string"},
                    "start": {"type": "number"},
                    "duration_sec": {"type": "number"},
                    "title": {"type": "string"},
                    "asset_hint": {"type": "string"},
                    "suggested_template": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["trigger_phrase", "title", "asset_hint"],
            },
        },
    },
    "required": [
        "core_thesis",
        "payoff_line",
        "recommended_layout",
        "layout_rationale",
        "algorithm_scores",
        "banner",
        "beats",
    ],
}


def _words_to_timed_lines(words: List[Dict[str, Any]], chunk_sec: float = 3.5) -> str:
    """Format WhisperX 20ms words into crisp timestamped lines so the AI Director sees exact phrasing & timing."""
    if not words:
        return ""
    lines: List[str] = []
    cur: List[Dict[str, Any]] = []
    for w in words:
        if cur and (
            (float(w["start"]) - float(cur[0]["start"])) >= chunk_sec
            or cur[-1]["word"].rstrip().endswith((".", "?", "!"))
        ):
            lines.append(
                f"[{cur[0]['start']:.2f}s - {cur[-1]['end']:.2f}s] {' '.join(x['word'] for x in cur)}"
            )
            cur = []
        cur.append(w)
    if cur:
        lines.append(
            f"[{cur[0]['start']:.2f}s - {cur[-1]['end']:.2f}s] {' '.join(x['word'] for x in cur)}"
        )
    return "\n".join(lines)


def _load_channel_shorts_analytics_snippet(max_chars: int = 950) -> str:
    """Read live Section 7 YouTube Shorts Scorecard from NeonProject/Production/_Analytics/Monthly_Scorecard_LATEST.md."""
    try:
        cfg = load_config()
        neon_dir = Path(cfg.get("neon_project_dir") or "/Users/Tevis_1/Claude Projects/NeonProject").expanduser()
        sc = neon_dir / "Production" / "_Analytics" / "Monthly_Scorecard_LATEST.md"
        if not sc.is_file():
            return ""
        txt = sc.read_text(encoding="utf-8", errors="ignore")
        idx = txt.find("## 7.")
        if idx < 0:
            return ""
        sec7 = txt[idx:].strip()
        if len(sec7) > max_chars:
            sec7 = sec7[:max_chars].rsplit("\n", 1)[0]
        return f"\nLIVE @FUNOFINVESTING CHANNEL SHORTS ANALYTICS (ADAPT HOOK & PROOF TO WHAT ACTUALLY PERFORMS):\n{sec7}\n"
    except Exception:
        return ""


VALID_MOTION_DENSITIES = ("light", "balanced", "high", "every_stat")

MOTION_DENSITY_PROFILES: Dict[str, Dict[str, Any]] = {
    "light": {
        "label": "Light (Sparse)",
        "sec_per_beat": 11.0,
        "min_beats": 4,
        "max_beats": 12,
        "min_gap_sec": 4.0,
        "max_beat_dur": 12.0,
        "cap": 14,
        "pace_label": "1 visual every 9–14 seconds (key anchor moments only)",
    },
    "balanced": {
        "label": "Balanced (Standard)",
        "sec_per_beat": 7.0,
        "min_beats": 5,
        "max_beats": 18,
        "min_gap_sec": 2.6,
        "max_beat_dur": 8.5,
        "cap": 20,
        "pace_label": "1 fresh visual every 5–8 seconds",
    },
    "high": {
        "label": "High (Fast)",
        "sec_per_beat": 4.2,
        "min_beats": 8,
        "max_beats": 30,
        "min_gap_sec": 1.8,
        "max_beat_dur": 5.5,
        "cap": 32,
        "pace_label": "1 fresh visual every 3–5 seconds (cover almost every key metric & claim)",
    },
    "every_stat": {
        "label": "Every Stat (Rapid-Fire)",
        "sec_per_beat": 2.8,
        "min_beats": 10,
        "max_beats": 42,
        "min_gap_sec": 1.3,
        "max_beat_dur": 4.5,
        "cap": 45,
        "pace_label": "EVERY spoken statistic, %, $, margin, beat/miss & guidance number gets its own beat (1 every 2–4s)",
    },
}


def normalize_motion_density(raw: Optional[str]) -> str:
    val = str(raw or "balanced").strip().lower()
    return val if val in VALID_MOTION_DENSITIES else "balanced"


# Every graphic a Short can have, with its exact props. Also used to correct one graphic (cc_short_fix.py).
CARD_DESIGNS = r"""  - `short_quote_card`: {"ticker":"SOFI","kicker":"CEO SOUNDBITE","speaker":"Anthony Noto","role":"CEO","quote":"Short verbatim quote","highlightPhrase":"key words"}
  - `short_stat_punch`: {"ticker":"SOFI","kicker":"ANNUALIZED REVENUE","headline":"At 1M Subscribers","prefix":"$","statNumber":120,"suffix":"M","statUnit":"Per Year","sentiment":"gold|bullish|bearish"} (ONLY for a number he says. When the point has no number, leave out `statNumber` and write {"ticker":"NBIS","kicker":"THE CONDITION","headline":"The Operative Word","statement":"If They Deliver"} instead. NEVER fill in 0, 1 or 100%.)
  - `short_metric_counter`: {"ticker":"NVDA","kicker":"ROLLING METRIC","label":"OpenAI Guarantee Exposure","sublabel":"Disclosed in 10-Q filing","prefix":"$","fromValue":0,"toValue":118,"suffix":"B","decimals":0,"sentiment":"gold|bull|bear"} (USE for big dramatic numbers that pop with an odometer roll!)
  - `short_slider_reveal`: {"ticker":"SOFI","kicker":"BEFORE VS. AFTER","leftLabel":"LAST YEAR","leftValue":"$2.10","leftSub":"Earnings per share","rightLabel":"THIS YEAR","rightValue":"$2.85","rightSub":"Earnings per share","verdict":"Up on accelerating demand","sentiment":"bull|bear"} (USE whenever comparing Bull vs Bear, or Then vs Now!)
  - `short_beat_bar`: {"ticker":"NVDA","kicker":"Q3 REVENUE","title":"Short takeaway","expected":"$33.2B","actual":"$35.1B","expectedLabel":"Wall Street expected","actualLabel":"Reported or Company guided"} (USE INSTEAD OF `short_slider_reveal` when he gives BOTH the expected and the actual figure for one measure where higher is better. Never write the difference: the app works it out.)
  - `short_company_slice`: {"ticker":"RKLB","kicker":"SHARE COUNT","title":"Short takeaway","sharesBefore":"205M","sharesAfter":"250M","change":"","direction":"more|fewer"} (USE ONLY for dilution or buybacks when he says both share counts, or put the percentage the share count changed by in `change`. `fewer` is a buyback.)
  - `short_verdict_stamp`: {"ticker":"NBIS","kicker":"THE VERDICT","stamp":"MISPRICED","headline":"Why the drawdown misses the backlog","bullets":["Contracted capacity already sold out","Margin expansion ahead of schedule"],"sentiment":"bull|bear|gold"} (USE ONCE near the closing payoff to slam home the conviction!)
  - `short_stock_trace`: {"ticker":"SOFI","companyName":"SoFi","timeframe":"1Y","headline":"Short 4-5 word chart title","callout":"Key level or catalyst"}
  - `short_drawdown_chart`: {"ticker":"HOOD","companyName":"Robinhood","timeframe":"1Y","headline":"40% Off Highs","callout":"Peak-to-trough selloff"} (USE INSTEAD OF `short_stock_trace` whenever the stock is down, in a pullback, selloff, or drawdown!)
  - `short_bars_compare`: {"mode":"compare","ticker":"SOFI","kicker":"GROWTH TARGET","title":"Short title","leftTitle":"NOW","leftValue":"275K","leftBullets":["Short bullet 1","Short bullet 2"],"rightTitle":"2027 TARGET","rightValue":"1M","rightBullets":["Short bullet 1","Short bullet 2"],"sentiment":"bullish"}
  - `short_checklist_save`: {"ticker":"SOFI","kicker":"SAVE THIS BREAKDOWN","title":"Why It Matters","badge":"SAVE FOR LATER","sentiment":"gold|bullish","items":[{"label":"Short point 1","metric":"$120M"},{"label":"Short point 2","metric":"4x"},{"label":"Short point 3","metric":"Prime Model"}]}"""


def _build_shorts_director_prompt(
    *,
    ticker: str,
    title: str,
    total_dur: float,
    timed_transcript: str,
    is_multi_host: bool = False,
    motion_density: str = "balanced",
    custom_assets: Optional[List[Dict[str, Any]]] = None,
    research_notes: str = "",
    custom_assets_only: bool = False,
    limit: Optional[int] = None,
    lessons: str = "",
) -> str:
    """`limit` is how many graphics director v2 may use. Without it, v1 aims for a number of beats."""
    density = normalize_motion_density(motion_density)
    prof = MOTION_DENSITY_PROFILES[density]
    target_beats = max(
        prof["min_beats"],
        min(prof["max_beats"], int(round(max(18.0, total_dur) / float(prof["sec_per_beat"])))),
    )
    if density == "every_stat":
        density_rules = (
            f"- **EVERY-STAT RAPID-FIRE MODE ({target_beats} BEATS — {prof['pace_label']}):**\n"
            "- Give EVERY distinct spoken statistic, dollar figure, percentage, YoY growth number, margin comparison, cash flow figure, valuation multiple, and guidance target its OWN dedicated word-synced beat!\n"
            "- DO NOT combine or skip separate spoken metrics into one card — fire a fresh graphic right on the spoken word for each statistic (alternate across `short_stat_punch`, `short_metric_counter`, `short_slider_reveal`, `short_bars_compare`, `short_drawdown_chart`, `short_checklist_save`, and `short_verdict_stamp` so consecutive cards stay visually varied!).\n"
            "- Never leave a single graphic frozen on screen for more than ~5 seconds while Tevis keeps reading new numbers!"
        )
    elif density == "high":
        density_rules = (
            f"- **HIGH DENSITY MODE ({target_beats} BEATS — {prof['pace_label']}):**\n"
            "- Give nearly every spoken statistic, comparison, and turning point its own dedicated word-synced beat.\n"
            "- Alternate templates cleanly (`short_stat_punch`, `short_metric_counter`, `short_slider_reveal`, `short_bars_compare`, `short_drawdown_chart`, `short_checklist_save`, `short_verdict_stamp`) and avoid leaving any single graphic on screen longer than ~6–7 seconds."
        )
    elif density == "light":
        density_rules = (
            f"- **LIGHT DENSITY MODE ({target_beats} BEATS — {prof['pace_label']}):**\n"
            "- Reserve graphics strictly for the biggest headline numbers, charts, and closing verdict so Tevis's talking head stays front and center."
        )
    else:
        density_rules = (
            f"- NEVER leave one graphic frozen for 15–60 seconds!\n"
            "- NEVER use the same template twice in a row! (If two stats appear back-to-back, combine them into one `short_bars_compare` or `short_checklist_save` card instead of two `short_stat_punch` cards!)"
        )
    density_line = f"{prof['label']} ({target_beats} target beats)"
    sheet_title = f"{target_beats} BEATS — {prof['pace_label']}"
    save_rule = ("Include at least ONE saveable breakdown card (`short_checklist_save` or `short_bars_compare`) summarizing the key "
                 "numbers/takeaways viewers would screenshot or send to a friend.")
    slot_count, priority_field = "2 TO 4", ""
    if limit is not None:
        density_line = f"about {limit} graphics"
        sheet_title = f"ABOUT {limit} GRAPHICS"
        save_rule = "A saveable breakdown card (`short_checklist_save` or `short_bars_compare`) helps only when Tevis really gives a set of numbers or steps."
        slot_count, priority_field = "0 TO 3", '\n      "priority": 1,'
        density_rules = (
            f"- Aim for about {limit} graphics, spread over the whole Short, and never more. Tevis fills the screen in between.\n"
            "- Each one shows something a viewer should catch: a number to hold on to, a comparison, a trend, a source, an order of events, or his point in a few words.\n"
            "- Never use the same design twice in a row.\n"
            "- Give each graphic a `priority`: 1 if the point is hard to follow without it, 2 if it clearly helps, 3 if it is optional.\n"
            "- Each graphic makes a different point. Never show the same number twice.\n"
            "- Hold each one for 2.5 to 6 seconds, long enough to read once, then return to Tevis."
        )
    analytics_block = _load_channel_shorts_analytics_snippet()
    ref_blueprint_block = ""
    try:
        import cc_shorts_qa as sqa

        ref_blueprint_block = sqa.get_active_reference_blueprint_prompt_block()
    except Exception:
        ref_blueprint_block = ""

    research_block = ""
    clean_notes = str(research_notes or "").strip()
    if clean_notes:
        research_block = (
            "\nRESEARCH & EXACT SCRIPT NOTES (SOURCE OF TRUTH FOR PRECISION):\n"
            "- Tevis provided these exact script/research notes. If Tevis casually rounds a number while speaking on camera "
            "(for example saying '6%' when the notes say '5.8%'), ALWAYS display the exact unrounded figure from these notes "
            "on the motion graphic!\n"
            f"\"\"\"\n{clean_notes[:3500]}\n\"\"\"\n"
        )

    assets_block = ""
    valid_assets = [a for a in (custom_assets or []) if isinstance(a, dict) and a.get("id") and (a.get("path") or a.get("filename"))]
    if valid_assets:
        asset_lines = []
        for a in valid_assets:
            aid = str(a.get("id"))
            akind = str(a.get("kind") or "image").lower()
            fname = str(a.get("filename") or Path(str(a.get("path") or "")).name)
            dur_txt = f" ({float(a['duration']):.1f}s)" if akind == "video" and a.get("duration") else ""
            note_txt = f" — Cue note: {str(a.get('note')).strip()}" if str(a.get("note") or "").strip() else ""
            asset_lines.append(f"  - id=\"{aid}\" | kind=\"{akind}\" | file=\"{fname}\"{dur_txt}{note_txt}")
        assets_block = (
            "\nATTACHED CUSTOM VISUAL ASSETS (MUST PLACE EVERY SINGLE ONE IN `beats`!):\n"
            "- Tevis uploaded these custom charts, screenshots, or pre-made DaVinci motion graphics specifically for this Short.\n"
            "- For EVERY asset below, emit a beat in `beats` with `\"kind\": \"image\"` or `\"video\"`, `\"asset_id\": \"<id>\"`, "
            "`\"trigger_phrase\"` matching the exact spoken moment it illustrates best, `\"start\"`, `\"duration_sec\"` (use the video's natural length capped at 3–8s, or 3.5–5.5s for images), and `\"purpose\"`.\n"
            + (
                "- **CUSTOM ASSETS ONLY MODE:** Tevis already created all his motion graphics in Motion Graphic Studio. DO NOT emit any Remotion `motion` beats — emit ONLY his attached custom assets (`kind: 'video'|'image'` with `asset_id`) synced to the exact spoken phrases!\n"
                if custom_assets_only
                else "- Weave Remotion motion graphics cleanly around these custom asset beats with ZERO overlap.\n"
            )
            + "\n".join(asset_lines)
            + "\n"
        )

    return f"""You are the Executive Shorts Producer & Lead Motion Graphics Director for "Fundamentals of Investing" (@FunOfInvesting), hosted by Tevis.
Think like a seasoned human short-form producer directing a breakout YouTube Short, Instagram Reel, and TikTok simultaneously.

CONTEXT:
- Ticker: {ticker or 'General Markets'}
- Working Title: {title or 'Vertical Short'}
- Current Tightened Clip Length: {total_dur:.1f}s
- Multi-Host Split-Screen Livestream: {'YES' if is_multi_host else 'NO'}
- Requested Motion Graphics Density: {density_line}
{analytics_block}{ref_blueprint_block}{lessons}

YOUTUBE SHORTS + INSTAGRAM REELS ALGORITHM PLAYBOOK (MANDATORY):
1. COLD AUDIENCE FIRST: Strangers decide in SECOND 0–1 whether to watch or swipe.
   - Start on the sharpest claim, number, or quote (NO slow intro, NO "welcome back", NO "so I decided to make that one of my predictions of saying...").
   - If the opening seconds ramble before the real hook, set `keep_window.start_sec` to the exact second the real hook starts!
2. COMPLETE 50–165s STORY ARC (ALL 3 PLATFORMS ALLOW UP TO 3 MINUTES!):
   - YouTube Shorts, Instagram Reels, and TikTok ALL allow up to 3 minutes (180s) with zero penalty!
   - Keep the full Hook → Mechanism/Context → Proof → Closing Synthesis arc intact (50–150s natural breathing room — NEVER slash a rich 90–140s story back under 60s!).
   - NEVER use `keep_window` to chop a complete story down to 30–40s; only trim genuine dead rambling at the very start/end.
   - Every visual beat must use exact numbers, dates, and quotes spoken in the transcript below (current calendar year is 2026; NEVER backdate recent events to 2025!).
3. SINGLE IDEA + CLEAN PAYOFF:
   - State the ONE core thesis (`core_thesis`) and ONE clean resolution (`payoff_line`).
4. SHARE & SAVE FACTOR (IG Reels):
   - {save_rule}
5. LOOP & DISCOVERY:
   - Make the topic unmistakable in the 0–3.2s Top Context Banner (`banner.headline` 3–6 words, `banner.exitSec: 3.2`).
   - NEVER schedule Beat #1 before `3.4s`! The opening 0.0s–3.4s is reserved exclusively for the Top Context Banner so no motion graphic EVER overlaps behind the banner.
   - Evaluate whether the final line loops cleanly back to the opening hook (`loop_note`).

CHOOSE THE BEST VISUAL FORMAT (`recommended_layout` + clear 1-sentence `layout_rationale`):
- `presenter_cutout` (Virtual Green Screen): BEST when the Short has 4+ rapid financial numbers, quotes, charts, or comparisons that shine as a full-bleed animated slideshow behind Tevis.
- `full_bleed_cutaway` (Full-Bleed + Cutaways): BEST for high-conviction opinion/story clips where direct eye-contact sells the take, punctuated by crisp 3–5s fullscreen visual proof cutaways.
- `split_media_top` (Split-Screen Media): BEST when pairing Tevis's live reaction below with a persistent chart/video/slide deck above.
- `dual_host_stack` (Dual-Host Stack): BEST for 2-host livestreams (Bootleg Weekly debates/banter).
- `floating_card` (Floating Proof Card): BEST for fast 15–28s hot takes needing lightweight transparent cards over Tevis's face.

DYNAMIC WORD-SYNCED VISUAL CUE SHEET ({sheet_title}):
{density_rules}
- Pull EVERY number, quote, ticker, and bullet strictly from what Tevis actually says below (zero invented stats).
- Every beat MUST include `trigger_phrase`: 2–5 VERBATIM consecutive words from the transcript below marking the exact moment that graphic should pop in!
- Include `short_stock_trace` or `short_drawdown_chart` ONLY when Tevis actually discusses stock price action, a rally/drop, drawdown, valuation, or chart movement (do NOT force an unrelated stock chart during pure 10-K/contract/business-model explanations — use `short_stat_punch`, `short_bars_compare`, or `short_checklist_save` instead!). **WHEN A STOCK IS DOWN / IN A DRAWDOWN / SELLOFF / PULLBACK:** prefer `short_drawdown_chart` (our branded underwater % off-peak chart) over `short_stock_trace`!
- Available templates & exact `props`:
{CARD_DESIGNS}

ANTI-SLOP / BROADCAST TASTE GUARDRAILS (NEVER):
- NEVER use hype/AI-slop kickers or stamps ("GAME CHANGER", "INSANE", "MIND BLOWN", "UNLEASHED", "REVOLUTIONARY") — use sharp institutional finance language ("10-Q FILING", "MISPRICED", "CAPEX SHOCK", "THE CATCH", "REAL RISK").
- NEVER overcrowd cards: keep headlines <= 5 words, bullets <= 7 words, and `text_behind_head.text` strictly 1–3 punchy words (never a full sentence).
- NEVER fill a card with words that say nothing. A value is a number, a name, a date, or what happened, never a lone High, Low, Active, Required, Positive or Restricted. A label names the real thing, never "Catalyst A" or "Factor 2". Someone who reads only the card, with the sound off, must learn something Tevis says.
- NEVER fire back-to-back identical templates or force a stock chart when Tevis is explaining business mechanics/contracts instead of price action.
- NEVER invent numbers, prices, dates, or quotes not spoken verbatim in the transcript below (or explicitly supplied in Research & Exact Script Notes above).
{research_block}{assets_block}
SUGGESTED VISUAL AID SLOTS (`suggested_slots` — {slot_count} HIGH-IMPACT MOMENTS):
- Just like Long-Form Studio's optional visual-aid callouts, identify {slot_count.lower()} specific moments in this Short where dropping a custom chart, SEC filing screenshot, earnings slide, or pre-made DaVinci motion graphic would meaningfully elevate viewer retention or proof.
- For each slot, provide `trigger_phrase` (2–5 verbatim words), `start`, `duration_sec` (3.0–6.0s), `title` (3–5 words), `asset_hint` (concrete 1-line suggestion like "10-Q gross margin table screenshot" or "DaVinci price-chart animation"), `suggested_template` (fallback Remotion template if Tevis wants ClipCutter to generate a graphic here instead), and `why` (1 crisp sentence).

TIMESTAMPED SPOKEN TRANSCRIPT (0.00s to {total_dur:.2f}s):
\"\"\"
{timed_transcript}
\"\"\"

Return ONLY valid JSON using THESE EXACT TOP-LEVEL KEYS (no markdown fences, no commentary):
{{
  "core_thesis": "1 crisp sentence stating the single core thesis",
  "payoff_line": "1 crisp sentence stating the payoff viewers take away",
  "recommended_layout": "presenter_cutout | full_bleed_cutaway | split_media_top | dual_host_stack | floating_card",
  "layout_rationale": "1 crisp sentence explaining why this layout fits this exact Short",
  "loop_note": "1 crisp tip on how the ending connects back to the opening hook",
  "producer_note": "1-sentence director summary of the pacing & visual arc",
  "algorithm_scores": {{
    "swipe_hook": 88,
    "pacing_tightness": 84,
    "single_idea_payoff": 90,
    "share_save_value": 89,
    "loop_discovery": 82
  }},
  "banner": {{
    "ticker": "{ticker or 'MARKET'}",
    "kicker": "SHORT KICKER",
    "headline": "3-6 WORD HOOK HEADLINE",
    "badge": "OPTIONAL 1-2 WORD TAG",
    "sentiment": "gold",
    "exitSec": 3.5
  }},
  "text_behind_head": {{
    "text": "1-3 PUNCHY WORDS (e.g. $118B RISK, DILUTION?, NVIDIA)",
    "subtext": "OPTIONAL 2-WORD TAG",
    "accent": "white | gold | red | green"
  }},
  "beats": [
    {{
      "kind": "motion | image | video (default motion; use image/video with asset_id for attached custom assets)",
      "asset_id": "ONLY set when placing an attached custom asset id",
      "trigger_phrase": "2-5 verbatim words from transcript",
      "start": 3.45,
      "duration_sec": 5.5,{priority_field}
      "template": "short_quote_card | short_stat_punch | short_metric_counter | short_slider_reveal | short_beat_bar | short_company_slice | short_verdict_stamp | short_stock_trace | short_drawdown_chart | short_bars_compare | short_checklist_save",
      "purpose": "Why this visual fires on this exact phrase",
      "props": {{}}
    }}
  ],
  "suggested_slots": [
    {{
      "trigger_phrase": "2-5 verbatim words from transcript",
      "start": 14.2,
      "duration_sec": 4.5,
      "title": "3-5 word visual slot title",
      "asset_hint": "Concrete chart, filing screenshot, or DaVinci graphic to drop here",
      "suggested_template": "short_stat_punch | short_bars_compare | short_drawdown_chart | short_metric_counter | short_slider_reveal",
      "why": "1 crisp sentence on why a visual aid here boosts proof/retention"
    }}
  ]
}}"""


def _call_director_llm(prompt: str, plan_only: bool = False) -> Tuple[Optional[Dict[str, Any]], str]:
    """Call fastest connected LLM first (Gemini Flash API ~2s -> APIs -> Claude CLI -> Codex -> Neon CLI).

    plan_only: his Claude plan and nothing else, or cc_live_shorts.PlanAway."""
    import cc_title_lab as tlab

    if plan_only:
        import cc_live_shorts as live

        data, label = live.plan_json(prompt, SHORTS_DIRECTOR_SCHEMA, timeout_sec=PLAN_TIMEOUT_SEC)
        if not (isinstance(data, dict) and isinstance(data.get("beats"), list) and data["beats"]):
            raise live.PlanAway("Its answer had no graphics in it.")
        return data, label

    cfg = load_config()
    keys = tlab._get_provider_keys(cfg)
    attempts: List[Tuple[str, Callable[[], Tuple[Dict[str, Any], str]]]] = []

    if keys.get("gemini"):
        attempts.append(("gemini", lambda: tlab._call_gemini_json(prompt, keys["gemini"], cfg.get("title_lab_gemini_model") or "gemini-3.5-flash")))
    if keys.get("claude"):
        attempts.append(("claude_api", lambda: tlab._call_anthropic_api_json(prompt, keys["claude"])))
    if keys.get("openai"):
        attempts.append(("openai_api", lambda: tlab._call_openai_api_json(prompt, keys["openai"])))
    cbin = tlab._find_cli_bin("claude", [cfg.get("claude_bin") or ""])
    if cbin and tlab._is_claude_cli_logged_in(cbin):
        attempts.append(("claude_cli", lambda: tlab._call_claude_cli_json(prompt, SHORTS_DIRECTOR_SCHEMA, cbin, timeout_sec=PLAN_TIMEOUT_SEC)))
    codex_bin = tlab._find_cli_bin("codex", [cfg.get("codex_bin") or ""])
    if codex_bin and tlab._is_codex_cli_logged_in(codex_bin):
        attempts.append(("codex_cli", lambda: tlab._call_codex_cli_json(prompt, codex_bin)))
    agy_bin = tlab._find_cli_bin("agy", [cfg.get("agy_bin") or ""])
    if agy_bin:
        attempts.append(("agy_cli", lambda: tlab._call_agy_json(prompt, SHORTS_DIRECTOR_SCHEMA, agy_bin)))

    for name, fn in attempts:
        try:
            data, model_lbl = fn()
            if isinstance(data, dict):
                # Normalize common key aliases if a model uses alternate section names
                if not isinstance(data.get("beats"), list) or not data.get("beats"):
                    for alias in ("visual_cue_sheet", "visual_beats", "cue_sheet", "visuals"):
                        if isinstance(data.get(alias), list) and data[alias]:
                            data["beats"] = data[alias]
                            break
                if not isinstance(data.get("algorithm_scores"), dict):
                    for alias in ("scores", "scorecard", "algo_scores"):
                        if isinstance(data.get(alias), dict):
                            data["algorithm_scores"] = data[alias]
                            break
                if isinstance(data.get("beats"), list) and data["beats"]:
                    return data, model_lbl
        except Exception as e:
            log.info("Shorts Director provider %s skipped: %s", name, str(e)[:140])
            continue
    return None, ""


def _heuristic_direct_short(
    *,
    ticker: str,
    title: str,
    words: List[Dict[str, Any]],
    total_dur: float,
    is_multi_host: bool = False,
    motion_density: str = "balanced",
) -> Dict[str, Any]:
    """Deterministic zero-latency AI Director fallback (used offline or in CI tests)."""
    tk = (ticker or "MARKET").upper()
    full_txt = " ".join(w.get("word", "") for w in words).strip()
    first_sent = re.split(r"(?<=[.?!])\s+", full_txt)[0][:110] if full_txt else title
    quote = first_sent if len(first_sent) <= 100 else first_sent[:100].rsplit(" ", 1)[0]
    # Only a number he actually said, with its real unit, can carry a stat card.
    stat = re.search(r"(\$?)(\d+(?:\.\d+)?)\s?(%|percent|trillion|billion|million)", full_txt.replace(",", ""), re.I)

    prof = MOTION_DENSITY_PROFILES[normalize_motion_density(motion_density)]
    n_beats = max(prof["min_beats"], min(prof["max_beats"], int(round(max(12.0, total_dur) / float(prof["sec_per_beat"])))))
    slice_dur = max(float(prof["min_gap_sec"]), total_dur / float(max(1, n_beats)))
    tpl_cycle = ["short_stock_trace", "short_stat_punch", "short_bars_compare", "short_quote_card", "short_checklist_save"]
    if stat is None:
        tpl_cycle.remove("short_stat_punch")
    beats: List[Dict[str, Any]] = []
    for i in range(n_beats):
        t0 = round(i * slice_dur, 2)
        tpl = tpl_cycle[i % len(tpl_cycle)]
        # Grab a real 3-word trigger_phrase near t0
        near = [w["word"] for w in words if float(w["start"]) >= t0 - 0.1][:3]
        trig = " ".join(near) if near else (title.split()[:3] and " ".join(title.split()[:3]) or tk)
        if tpl == "short_stock_trace":
            props = {"ticker": tk if tk != "MARKET" else "SPY", "timeframe": "1Y", "headline": title[:34], "callout": "Key Setup"}
        elif tpl == "short_stat_punch":
            unit = stat.group(3).lower()
            props = {
                "ticker": tk, "kicker": "KEY METRIC", "headline": title[:30], "prefix": stat.group(1),
                "statNumber": float(stat.group(2)), "suffix": "%" if unit in ("%", "percent") else unit[0].upper(),
                "sentiment": "gold",
            }
        elif tpl == "short_bars_compare":
            props = {"mode": "compare", "ticker": tk, "kicker": "THEN VS NOW", "title": f"{tk} Shift", "leftTitle": "CONSENSUS", "leftValue": "Skeptical", "leftBullets": ["Legacy view"], "rightTitle": "REALITY", "rightValue": "Accelerating", "rightBullets": ["Improving fundamentals"], "sentiment": "bullish"}
        elif tpl == "short_quote_card":
            props = {"ticker": tk, "kicker": "KEY POINT", "speaker": "Tevis", "role": "@FunOfInvesting", "quote": quote, "highlightPhrase": trig}
        else:
            props = {
                "ticker": tk,
                "kicker": "SAVE THIS BREAKDOWN",
                "title": f"{tk} Key Takeaways",
                "badge": "SAVE FOR LATER",
                "sentiment": "gold",
                "items": [
                    {"label": "Single Core Thesis", "metric": tk},
                    {"label": "Watch the Catalyst", "metric": "NEXT"},
                    {"label": "Check Full Deep Dive", "metric": "YT"},
                ],
            }
        beats.append({
            "trigger_phrase": trig,
            "start": t0,
            "duration_sec": round(slice_dur, 2),
            "template": tpl,
            "purpose": f"Visual reinforcement beat #{i + 1}",
            "props": props,
        })

    rec_layout = "dual_host_stack" if is_multi_host else "presenter_cutout"
    return {
        "core_thesis": first_sent or f"Core fundamental catalyst driving {tk}.",
        "payoff_line": f"Clear fundamental takeaway on {tk} worth saving.",
        "recommended_layout": rec_layout,
        "layout_rationale": (
            "Dual-Host Stack frames both livestream speakers cleanly without ping-pong crops."
            if is_multi_host
            else "Virtual Green Screen keeps rapid financial charts, stats, and saveable breakdowns full-bleed behind you."
        ),
        "loop_note": "Trim trailing breath after final word so auto-replay snaps cleanly into the opening hook.",
        "producer_note": f"Structured into {n_beats} dynamic visual beats (~{slice_dur:.1f}s each) anchored to spoken triggers.",
        "optional_voice_hook": "",
        "algorithm_scores": {
            "swipe_hook": 82,
            "pacing_tightness": 86 if total_dur <= 40 else 72,
            "single_idea_payoff": 84,
            "share_save_value": 85,
            "loop_discovery": 80,
        },
        "banner": {
            "ticker": tk if tk != "MARKET" else "",
            "kicker": "KEY BREAKDOWN",
            "headline": title[:40].upper(),
            "badge": "",
            "sentiment": "gold",
            "exitSec": min(3.8, total_dur),
        },
        "beats": beats,
    }


def _asset_cue_keywords(asset: Dict[str, Any]) -> str:
    """Build a short searchable phrase from an asset's cue note + filename stem."""
    note = str(asset.get("note") or "").strip()
    fname = Path(str(asset.get("filename") or asset.get("path") or "")).stem
    fname_clean = re.sub(r"[_\-\.]+", " ", fname).strip()
    return f"{note} {fname_clean}".strip()


def _make_custom_asset_beat(
    asset: Dict[str, Any],
    *,
    beat_id: str,
    start_t: float,
    end_t: float,
    trigger_phrase: str = "",
    trigger_matched: bool = False,
    purpose: str = "",
) -> Dict[str, Any]:
    kind = str(asset.get("kind") or "image").strip().lower()
    if kind not in ("video", "image"):
        kind = "image"
    path = str(asset.get("path") or asset.get("video_path") or asset.get("image_path") or "")
    label = str(asset.get("filename") or (Path(path).name if path else "Custom Asset"))
    fit = str(asset.get("fit") or "contain").strip().lower()
    if fit not in ("contain", "cover"):
        fit = "contain"
    beat: Dict[str, Any] = {
        "id": beat_id,
        "start": round(float(start_t), 2),
        "end": round(float(end_t), 2),
        "kind": kind,
        "asset_id": str(asset.get("id") or ""),
        "fit": fit,
        "source_label": label,
        "preview_url": str(asset.get("preview_url") or ""),
        "trigger_phrase": trigger_phrase,
        "trigger_matched": bool(trigger_matched),
        "purpose": purpose or str(asset.get("note") or f"Custom {kind}: {label}").strip(),
    }
    if kind == "video":
        beat["video_path"] = path
        beat["video_start"] = float(asset.get("video_start") or 0.0)
        amode = str(asset.get("audio_mode") or "broll_muted").strip().lower()
        beat["audio_mode"] = amode if amode in ("broll_muted", "featured_clip", "ducked") else "broll_muted"
    else:
        beat["image_path"] = path
    return beat


def resolve_directed_beats(
    raw_beats: List[Dict[str, Any]],
    words: List[Dict[str, Any]],
    total_dur: float,
    fallback_ticker: str = "",
    intro_hold_sec: float = 0.0,
    motion_density: str = "balanced",
    custom_assets: Optional[List[Dict[str, Any]]] = None,
    custom_assets_only: bool = False,
) -> List[Dict[str, Any]]:
    """Anchor every directed beat (motion + attached custom images/videos) to exact WhisperX word onset, prevent duplicates & guarantee zero overlaps."""
    import cc_short_video as sv

    asset_by_id: Dict[str, Dict[str, Any]] = {}
    ordered_assets: List[Dict[str, Any]] = []
    for a in (custom_assets or []):
        if isinstance(a, dict) and a.get("id") and (a.get("path") or a.get("video_path") or a.get("image_path")):
            aid = str(a["id"])
            asset_by_id[aid] = a
            ordered_assets.append(a)

    if not raw_beats and not ordered_assets:
        return []

    prof = MOTION_DENSITY_PROFILES[normalize_motion_density(motion_density)]
    min_gap_sec = float(prof["min_gap_sec"])
    max_beat_dur = float(prof["max_beat_dur"])
    beat_cap = int(prof["cap"])

    resolved: List[Dict[str, Any]] = []
    used_asset_ids: set = set()
    n = max(1, len(raw_beats))
    hold = max(0.0, min(float(intro_hold_sec or 0.0), max(0.0, total_dur - 2.0)))
    default_step = max(min_gap_sec, max(min_gap_sec, total_dur - hold) / float(n))
    cursor = hold
    prev_tpl = ""

    for idx, b in enumerate(raw_beats[:beat_cap]):
        if not isinstance(b, dict):
            continue

        aid = str(b.get("asset_id") or "").strip()
        raw_kind = str(b.get("kind") or "motion").strip().lower()
        matched_asset = asset_by_id.get(aid) if aid else None

        trig = str(b.get("trigger_phrase") or "").strip()
        hint_start = float(b.get("start") if b.get("start") is not None else hold + idx * default_step)
        matched_t, hit = match_trigger_phrase_to_words(trig, words, min_t=cursor, fallback_t=max(cursor, hint_start))

        # Anchor Beat 1 cleanly right after intro_hold_sec (banner / TBH) so graphics NEVER overlap at the start!
        # In custom_assets_only mode, let a matched custom asset fire at its exact spoken trigger_phrase rather than forcing it to intro_hold_sec.
        if idx == 0 and not (custom_assets_only and hit):
            start_t = hold
        else:
            start_t = max(cursor, matched_t)
            # Only pull an UNMATCHED fallback beat closer — NEVER pull a verified spoken
            # WhisperX trigger earlier than when Tevis actually says that phrase!
            if (not hit) and resolved and (start_t - resolved[-1]["start"]) > max(6.0, max_beat_dur + 1.5):
                start_t = round(resolved[-1]["start"] + max(min_gap_sec + 1.0, default_step), 2)

        if start_t >= total_dur - 0.8:
            break

        if matched_asset is not None and aid not in used_asset_ids:
            nat_dur = float(matched_asset.get("duration") or 0.0)
            default_asset_dur = nat_dur if (matched_asset.get("kind") == "video" and 1.2 <= nat_dur <= 15.0) else 4.5
            want_dur = float(b.get("duration_sec") or default_asset_dur)
            want_dur = max(1.5, min(max(max_beat_dur, default_asset_dur, 8.0), want_dur))
            end_t = min(total_dur, round(start_t + want_dur, 2))
            if resolved and float(resolved[-1]["end"]) > start_t:
                resolved[-1]["end"] = round(start_t, 2)
            resolved.append(
                _make_custom_asset_beat(
                    matched_asset,
                    beat_id=f"b{len(resolved) + 1}",
                    start_t=start_t,
                    end_t=end_t,
                    trigger_phrase=trig,
                    trigger_matched=hit,
                    purpose=str(b.get("purpose") or "").strip(),
                )
            )
            used_asset_ids.add(aid)
            prev_tpl = ""
            cursor = round(start_t + min_gap_sec, 2)
            continue

        if custom_assets_only:
            continue

        if raw_kind in ("video", "image") and (b.get("video_path") or b.get("image_path") or b.get("file_path")):
            want_dur = max(1.5, min(max(max_beat_dur, 10.0), float(b.get("duration_sec") or (float(b.get("end") or start_t + 4.5) - float(b.get("start") or start_t)))))
            end_t = min(total_dur, round(start_t + want_dur, 2))
            if resolved:
                resolved[-1]["end"] = round(start_t, 2)
            nb = dict(b)
            nb["id"] = f"b{len(resolved) + 1}"
            nb["start"] = round(start_t, 2)
            nb["end"] = end_t
            nb["kind"] = raw_kind
            resolved.append(nb)
            prev_tpl = ""
            cursor = round(start_t + min_gap_sec, 2)
            continue

        tpl = str(b.get("template") or "").strip()
        if tpl not in sv.VALID_SHORT_TEMPLATES or tpl in sv.OVERLAY_SHORT_TEMPLATES:
            log.warning("Dropped a beat with unknown template %r", tpl)
            continue
        props = dict(b.get("props") or {})
        if fallback_ticker and "ticker" not in props:
            props["ticker"] = fallback_ticker

        # Keep visual variety without EVER mismatching template <-> props!
        if tpl == prev_tpl:
            if tpl == "short_stat_punch":
                cur_sent = str(props.get("sentiment") or "gold").lower()
                props["sentiment"] = "bullish" if cur_sent == "gold" else "gold"
            elif tpl == "short_quote_card" and not props.get("quote"):
                tpl = "short_stat_punch"
        prev_tpl = tpl

        want_dur = float(b.get("duration_sec") or default_step)
        want_dur = max(min_gap_sec, min(max_beat_dur, want_dur))
        end_t = min(total_dur, round(start_t + want_dur, 2))

        # Clamp previous beat's end strictly to this beat's start (zero overlap & continuous visual flow!)
        if resolved:
            resolved[-1]["end"] = round(start_t, 2)

        resolved.append({
            "id": f"b{len(resolved) + 1}",
            "start": round(start_t, 2),
            "end": end_t,
            "kind": "motion",
            "template": tpl,
            "trigger_phrase": trig,
            "trigger_matched": hit,
            "purpose": str(b.get("purpose") or "").strip(),
            "props": props,
        })
        cursor = round(start_t + min_gap_sec, 2)

    # Guarantee EVERY uploaded custom asset gets placed even if the LLM omitted it or heuristic ran
    unplaced = [a for a in ordered_assets if str(a["id"]) not in used_asset_ids]
    if unplaced:
        usable_span = max(2.0, total_dur - hold)
        for u_idx, asset in enumerate(unplaced):
            cue_txt = _asset_cue_keywords(asset)
            fallback_t = hold + usable_span * (float(u_idx + 1) / float(len(unplaced) + 1))
            matched_t, hit = match_trigger_phrase_to_words(cue_txt, words, min_t=hold, fallback_t=fallback_t)
            start_t = max(hold, min(max(hold, total_dur - 2.0), matched_t))
            nat_dur = float(asset.get("duration") or 0.0)
            dur = nat_dur if (asset.get("kind") == "video" and 1.5 <= nat_dur <= 8.0) else 4.2
            end_t = min(total_dur, round(start_t + dur, 2))
            resolved.append(
                _make_custom_asset_beat(
                    asset,
                    beat_id=f"u{u_idx + 1}",
                    start_t=start_t,
                    end_t=end_t,
                    trigger_phrase=cue_txt[:60],
                    trigger_matched=hit,
                )
            )
        # Re-sort chronologically and normalize boundaries so ZERO beats ever overlap
        resolved.sort(key=lambda x: (float(x.get("start", 0.0)), 0 if x.get("asset_id") else 1))
        cleaned: List[Dict[str, Any]] = []
        for item in resolved:
            st = round(float(item.get("start", 0.0)), 2)
            en = round(float(item.get("end", st + 3.0)), 2)
            if cleaned:
                prev = cleaned[-1]
                # If two beats start practically on top of each other, keep the custom asset beat
                if st - float(prev["start"]) < 0.85:
                    if item.get("asset_id") and prev.get("asset_id"):
                        # Both are uploads and every upload must appear: play the second right after.
                        moved = round(float(prev["start"]) + 1.5, 2)
                        if moved < total_dur - 0.8:
                            item["start"] = moved
                            item["end"] = min(total_dur, round(moved + max(1.5, en - st), 2))
                            prev["end"] = moved
                            cleaned.append(item)
                        else:
                            log.warning("No room left to place uploaded asset %s", item.get("asset_id"))
                        continue
                    if item.get("asset_id") and not prev.get("asset_id"):
                        item["start"] = prev["start"]
                        cleaned[-1] = item
                    continue
                if prev["end"] > st:
                    prev["end"] = st
            item["start"] = st
            item["end"] = max(st + 0.8, min(total_dur, en))
            cleaned.append(item)
        resolved = cleaned
        for i, item in enumerate(resolved):
            item["id"] = f"b{i + 1}"

    # Extend final beat cleanly to total_dur for AI motion reels (but keep custom_assets_only beats at their natural duration!)
    if resolved and not custom_assets_only:
        resolved[-1]["end"] = round(total_dur, 2)
    return resolved


# ---------- 4b. Graphics director v2 (`motion_director_version` = "v2") ----------

_V2_SEC_PER_GRAPHIC = {k: float(p["sec_per_beat"]) for k, p in MOTION_DENSITY_PROFILES.items()}  # the same pace as v1
_V2_MIN_SEC, _V2_MAX_SEC = 2.5, 6.0


def short_graphics_limit(density: str, total_dur: float, words: List[Dict[str, Any]]) -> int:
    """How many graphics a Short gets, counting Tevis's own: the pace he chose, or one per figure he says."""
    if density == "every_stat":
        spoken = " ".join(str(w.get("word") or "") for w in words)
        return len({(round(value, 4), unit) for value, unit, _, _ in factlock.read_numbers(spoken)})
    return max(1, round(total_dur / _V2_SEC_PER_GRAPHIC[density]))


def _is_motion(beat: Dict[str, Any]) -> bool:
    return str(beat.get("kind") or "motion").lower() == "motion"


def _on_spoken_words(beat: Dict[str, Any], words: List[Dict[str, Any]], total_dur: float, hold: float) -> Dict[str, Any]:
    """The beat moved to the words it belongs to, at the length it already has."""
    old_start = float(beat.get("start") or 0.0)
    start, spoken = match_trigger_phrase_to_words(str(beat.get("trigger_phrase") or ""), words, fallback_t=old_start)
    start = max(hold, start)
    length = float(beat.get("duration_sec") or (float(beat.get("end") or 0.0) - old_start) or 4.5)
    return {**beat, "start": round(start, 2), "end": round(min(total_dur, start + max(_V2_MIN_SEC, length)), 2), "trigger_matched": spoken}


def with_his_graphics(beats: List[Dict[str, Any]], his: List[Dict[str, Any]], words: List[Dict[str, Any]], total_dur: float, hold: float = 0.0) -> List[Dict[str, Any]]:
    """A quick plan with the graphics Tevis changed or took off put back at their words; planned ones make room."""
    mine: List[Dict[str, Any]] = []
    for b in sorted((_on_spoken_words(b, words, total_dur, hold) for b in his), key=lambda b: b["start"]):
        if b["start"] >= total_dur - 0.8:
            continue
        if mine and mine[-1]["end"] > b["start"]:
            mine[-1]["end"] = b["start"]
        mine.append(b)
    if not mine:
        return beats
    taken = {str(b.get("id")) for b in mine}
    fresh = (f"b{i}" for i in range(1, 1000) if f"b{i}" not in taken)
    planned = []
    for b in beats:
        start, end = float(b["start"]), float(b["end"])
        if any(m["start"] - 0.05 <= start < m["end"] for m in mine):
            continue
        end = min([end, *(m["start"] for m in mine if m["start"] > start)])
        if end - start >= 1.2:
            planned.append({**b, "end": end})
    out = sorted([*mine, *planned], key=lambda b: float(b["start"]))
    for b, after in zip(out, out[1:]):
        b["end"] = after["start"]  # in this plan one graphic runs until the next
    return [b if str(b.get("id")) in taken and b in mine else {**b, "id": next(fresh)} for b in out]


def place_short_graphics(beats: List[Dict[str, Any]], words: List[Dict[str, Any]], total_dur: float, hold: float = 0.0) -> List[Dict[str, Any]]:
    """Re-time a v2 plan after the Short's cut changes, leaving Tevis on camera in between."""
    placed: List[Dict[str, Any]] = []
    for b in sorted((_on_spoken_words(b, words, total_dur, hold) for b in beats), key=lambda b: b["start"]):
        if b["start"] >= total_dur - 0.8:
            continue
        if placed and placed[-1]["end"] > b["start"]:
            placed[-1]["end"] = b["start"]
        placed.append(b)
    return placed


def _correction_prompt(prompt: str, wrong: List[Tuple[int, Dict[str, Any], str]]) -> str:
    rows = "\n".join(json.dumps({"n": n, "problem": why, **{k: b.get(k) for k in ("trigger_phrase", "template", "props")}}) for n, b, why in wrong)
    return (f"{prompt}\n\nYou already answered, and these graphics can't be used:\n{rows}\n\n"
            "Fix each one, or leave it out. Use only numbers and quotes from the transcript or notes above. "
            'Return only {"beats": [...]} with the fixed graphics in the same format, each with its "n".')


def plan_short_graphics(
    rows: List[Dict[str, Any]],
    *,
    correct: Callable[[List[Tuple[int, Dict[str, Any], str]]], List[Dict[str, Any]]],
    spec: Dict[str, Any],
    words: List[Dict[str, Any]],
    total_dur: float,
    hold: float,
    density: str,
    ticker: str = "",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Choose which of the model's graphics a Short gets. Returns (beats, left out with a reason)."""
    import cc_short_video as sv

    assets = [a for a in (spec.get("custom_assets") or []) if isinstance(a, dict) and a.get("id")]
    asset_ids = {str(a["id"]) for a in assets}
    own = resolve_directed_beats(
        [r for r in rows if str(r.get("asset_id") or "") in asset_ids], words, total_dur,
        intro_hold_sec=hold, custom_assets=assets, custom_assets_only=True,
    ) if assets else []
    placed_assets = {b.get("asset_id") for b in own}
    for b in own:
        del b["id"]  # numbered again below, clear of the graphics Tevis edited
    for b in spec.get("beats") or []:
        if _is_motion(b):
            if b.get("user_edited"):
                own.append(_on_spoken_words(b, words, total_dur, hold))
        elif not b.get("asset_id") or b["asset_id"] not in placed_assets:
            own.append(b)

    evidence, approvals = factlock.short_evidence(spec, words), spec.get("fact_approvals")

    def build(row: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
        try:
            length = min(_V2_MAX_SEC, max(_V2_MIN_SEC, float(row.get("duration_sec") or 4.5)))
        except (TypeError, ValueError):
            length = 4.5
        props = dict(row["props"]) if isinstance(row.get("props"), dict) else {}
        if ticker:
            props.setdefault("ticker", ticker)
        beat = _on_spoken_words({
            "kind": "motion", "template": str(row.get("template") or "").strip(), "props": props, "start": 0.0, "duration_sec": length,
            "trigger_phrase": str(row.get("trigger_phrase") or "").strip(), "purpose": str(row.get("purpose") or "").strip(),
        }, words, total_dur, hold)
        del beat["duration_sec"]
        if beat["template"] not in sv.VALID_SHORT_TEMPLATES or beat["template"] in sv.OVERLAY_SHORT_TEMPLATES:
            return beat, "It used a design that doesn't exist"
        if not beat["trigger_matched"]:
            return beat, "Its trigger phrase isn't said in this Short"
        if beat["start"] > total_dur - _V2_MIN_SEC:
            return beat, "There is no time left to read it"
        fact = factlock.check_cue(beat, evidence, approvals, whole_video=True)
        claim = next((c for c in fact["claims"] if c["verdict"] in factlock.HELD), None)
        return beat, f"“{claim['shown']}”: {claim['reason']}" if claim else ""

    motion = [r for r in rows if not r.get("asset_id") and _is_motion(r)]
    built = [build(r) for r in motion]
    wrong = [(n, motion[n], why) for n, (_, why) in enumerate(built) if why]
    if wrong:
        for r in correct(wrong):
            n = next((w[0] for w in wrong if str(w[0]) == str(r.get("n"))), None)
            if n is not None:
                built[n] = build({**motion[n], **r})

    def rank(n: int) -> Tuple[int, float]:
        p = motion[n].get("priority")
        return (p if p in (1, 2, 3) else 3), built[n][0]["start"]

    most = short_graphics_limit(density, total_dur, words)
    chosen: List[Dict[str, Any]] = []
    left: List[Dict[str, Any]] = []
    for n in sorted(range(len(built)), key=rank):
        beat, reason = built[n]
        around = [*own, *chosen]
        next_start = min((float(o["start"]) for o in around if float(o["start"]) > beat["start"]), default=total_dur)
        if not reason:
            if any(director_v2.same_claim(director_v2._words_on(beat), director_v2._words_on(o)) for o in around if _is_motion(o)):
                reason = "Another graphic already makes this point"
            elif any(float(o["start"]) <= beat["start"] < float(o["end"]) for o in around) or next_start - beat["start"] < _V2_MIN_SEC:
                reason = "Another graphic is on screen then"
            elif len(around) >= most:
                reason = f"Over the limit of {most} for this setting"
        if reason:
            left.append({"id": f"left_{n + 1}", "reason": reason, "beat": beat})
        else:
            beat["end"] = min(beat["end"], round(next_start, 2))
            chosen.append(beat)

    taken = {str(b.get("id")) for b in own}
    fresh = (f"b{i}" for i in range(1, 1000) if f"b{i}" not in taken)
    beats = sorted([*own, *chosen], key=lambda b: float(b["start"]))
    for b in beats:
        if not b.get("id"):
            b["id"] = next(fresh)
    left.sort(key=lambda x: x["beat"]["start"])
    return beats, left


_SLOT_CUE_RE = re.compile(
    r"(\$|%|\b(?:billion|million|trillion|margin|margins|revenue|guidance|earnings|valuation|multiple|capex|backlog|growth|drawdown|rally|chart|filing|quarter|year|compare|versus|vs|profit|cash|debt)\b)",
    re.I,
)


def resolve_suggested_visual_slots(
    raw_slots: Optional[List[Dict[str, Any]]],
    words: List[Dict[str, Any]],
    total_dur: float,
    *,
    intro_hold_sec: float = 3.2,
    fallback_ticker: str = "",
) -> List[Dict[str, Any]]:
    """Resolve AI-suggested visual-aid insertion points (with numeric/chart heuristic fallback)."""
    import cc_short_video as sv

    hold = max(0.0, min(float(intro_hold_sec or 0.0), max(0.0, total_dur - 2.0)))
    resolved: List[Dict[str, Any]] = []

    for idx, s in enumerate((raw_slots or [])[:6]):
        if not isinstance(s, dict):
            continue
        trig = str(s.get("trigger_phrase") or "").strip()
        hint_start = float(s.get("start") if s.get("start") is not None else hold + (idx + 1) * max(4.0, (total_dur - hold) / 4.0))
        matched_t, hit = match_trigger_phrase_to_words(trig, words, min_t=hold, fallback_t=max(hold, hint_start))
        start_t = round(max(hold, min(max(hold, total_dur - 1.5), matched_t)), 2)
        dur = max(2.0, min(7.0, float(s.get("duration_sec") or 4.2)))
        end_t = round(min(total_dur, start_t + dur), 2)
        if any(abs(start_t - r["start"]) < 3.5 for r in resolved):
            continue
        tpl = str(s.get("suggested_template") or "short_stat_punch").strip()
        if tpl not in sv.VALID_SHORT_TEMPLATES or tpl in sv.OVERLAY_SHORT_TEMPLATES:
            tpl = "short_stat_punch"
        resolved.append({
            "id": f"slot_{len(resolved) + 1}",
            "start": start_t,
            "end": end_t,
            "trigger_phrase": trig,
            "trigger_matched": bool(hit),
            "title": str(s.get("title") or "Visual Aid Moment").strip()[:52],
            "asset_hint": str(s.get("asset_hint") or "Drop a chart, filing screenshot, or DaVinci graphic here").strip()[:140],
            "suggested_template": tpl,
            "why": str(s.get("why") or "Visual proof here strengthens the spoken claim.").strip()[:160],
        })

    # Heuristic fallback when LLM didn't return slots (or heuristic director ran)
    if not resolved and words and total_dur >= 6.0:
        last_t = hold - 6.0
        tk = (fallback_ticker or "").upper()
        for idx, w in enumerate(words):
            wt = float(w.get("start") or 0.0)
            if wt < hold or wt > total_dur - 2.2 or (wt - last_t) < 7.5:
                continue
            token = str(w.get("word") or "")
            if not _SLOT_CUE_RE.search(token):
                continue
            snippet = " ".join(str(x.get("word") or "") for x in words[max(0, idx - 1):min(len(words), idx + 4)]).strip()
            low = snippet.lower()
            if any(k in low for k in ("drawdown", "drop", "selloff", "down", "chart", "rally")):
                title = f"{tk or 'Stock'} Chart Proof".strip()
                hint = "Drop a price/drawdown chart screenshot or DaVinci chart animation"
                tpl = "short_drawdown_chart"
            elif any(k in low for k in ("versus", "vs", "compare", "margin", "guidance")):
                title = "Side-by-Side Comparison"
                hint = "Drop an earnings slide, margin table, or custom comparison graphic"
                tpl = "short_bars_compare"
            else:
                title = f"Proof Card: {token.strip('.,!?;:')[:18]}"
                hint = "Drop a 10-Q/earnings screenshot or custom DaVinci stat graphic"
                tpl = "short_stat_punch"
            resolved.append({
                "id": f"slot_{len(resolved) + 1}",
                "start": round(wt, 2),
                "end": round(min(total_dur, wt + 4.2), 2),
                "trigger_phrase": snippet[:64],
                "trigger_matched": True,
                "title": title,
                "asset_hint": hint,
                "suggested_template": tpl,
                "why": "Key metric/proof point spoken here — great spot for a visual aid.",
            })
            last_t = wt
            if len(resolved) >= 4:
                break

    resolved.sort(key=lambda x: float(x["start"]))
    return resolved[:5]


# ---------- 5. Main Orchestrator (`direct_short_job`) ----------

def _load_source_words_and_kept_spans(job: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Tuple[float, float]]]:
    """Load full source-time WhisperX words & kept timeline spans for a Short job (supports roughcut, clip, edited_video, companion)."""
    source_kind = (job.get("source_kind") or "").strip()
    source_id = (job.get("source_id") or "").strip()
    spec = job.get("spec") if isinstance(job.get("spec"), dict) else {}

    def _clean(wlist: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not wlist:
            return []
        try:
            import cc_shorts as sh

            return sh._clean_words_for_mining(wlist)
        except Exception:
            return wlist

    if source_kind == "roughcut" and source_id:
        with with_db() as conn:
            rc_job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (source_id,)).fetchone())
        if rc_job:
            kept_spans = extract_kept_timeline_spans(rc_job)
            analysis = _safe_json(rc_job.get("analysis_json"), {})
            all_words: List[Dict[str, Any]] = []
            for u in (analysis.get("units") or []):
                if u.get("keep"):
                    all_words.extend(u.get("words") or [])
            return _clean(all_words), kept_spans

    if source_kind == "clip" and source_id:
        try:
            import cc_shorts as sh

            # Check already-cached WhisperX clip transcript first (instant, zero ffmpeg/TCC needed!)
            cached_align = sh.SHORTS_CACHE_DIR / f"clip_align_{source_id}" / "aligned_words.json"
            if cached_align.is_file():
                cached_words = _safe_json(cached_align.read_text(encoding="utf-8"), {}).get("words") or []
                if cached_words:
                    return _clean(cached_words), []
            _, words, _ = sh.ensure_clip_whisperx_words(source_id)
            return _clean(words), []
        except Exception:
            pass

    if source_kind == "edited_short" and source_id:
        try:
            import cc_shorts as sh

            cached_align = sh.SHORTS_CACHE_DIR / f"edited_align_{source_id}" / "aligned_words.json"
            if cached_align.is_file():
                cached_words = _safe_json(cached_align.read_text(encoding="utf-8"), {}).get("words") or []
                if cached_words:
                    return _clean(cached_words), []
        except Exception:
            pass

    # Support raw / edited videos & companion Shorts via sibling `<stem>.words.json` cache
    src_v = str(spec.get("source_video") or "").strip()
    if src_v:
        try:
            vid_p = Path(src_v)
            words_json = vid_p.with_name(f"{vid_p.stem}.words.json")
            if words_json.is_file():
                cached = _safe_json(words_json.read_text(encoding="utf-8"), {})
                wlist = cached.get("words") if isinstance(cached, dict) else []
                if wlist:
                    return _clean(wlist), []
        except Exception:
            pass

    return [], []


def direct_short_job(
    short_id: str,
    *,
    use_llm: bool = True,
    auto_apply_layout: bool = True,
    tighten_script: bool = True,
    motion_density: Optional[str] = None,
    custom_assets_only: Optional[bool] = None,
    director: Optional[str] = None,
    say: Callable[[str], None] = lambda message: None,
    plan_only: bool = False,
) -> Dict[str, Any]:
    """Run the full AI Shorts Producer & Visual Director on a Short job ($0 Claude CLI + WhisperX 20ms).

    `director` ("v1" or "v2") overrides the `motion_director_version` setting. When v2 fails it raises
    DirectorError and the Short is left as it was; it never switches to another model or to v1 by itself.
    """
    import cc_short_cards as short_cards
    import cc_short_cleanup as cleanup
    import cc_short_video as sv
    import cc_shorts as sh

    job = sh.get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    spec = dict(job.get("spec") or {})
    spec_before = copy.deepcopy(spec)
    density = normalize_motion_density(motion_density or spec.get("motion_density") or "balanced")
    # Preserve original un-tightened segments once so Tevis can toggle Tightened <-> Original non-destructively
    orig_segs = spec.get("original_segments") or spec.get("segments") or []
    if orig_segs and not spec.get("original_segments"):
        spec["original_segments"] = [dict(s) for s in orig_segs]

    source_words, kept_spans = _load_source_words_and_kept_spans(job)
    sources = sh.short_sources(job)

    # Step 1: Strictly intersect Rough Cut segments with kept timeline spans -> ZERO outtakes!
    clean_base_segs = clip_segments_to_kept_spans(orig_segs, kept_spans) if kept_spans else [dict(s) for s in orig_segs]
    if not clean_base_segs:
        clean_base_segs = [dict(s) for s in orig_segs]

    # Step 2: Surgical WhisperX Pause & Filler Tightening (if source words available)
    tight_info: Optional[Dict[str, Any]] = None
    if tighten_script and source_words and clean_base_segs:
        tight_info = tighten_short_words_and_spans(source_words, clean_base_segs)
        active_segs = tight_info["tight_segments"] or clean_base_segs
        active_words = tight_info["tight_words"] or sh.remap_words_for_segments(source_words, active_segs)
    else:
        active_segs = clean_base_segs
        active_words = (
            sh.remap_words_for_segments(source_words, active_segs)
            if (source_words and active_segs)
            else list(spec.get("words") or [])
        )

    total_dur = round(sum(max(0.0, float(s["end"]) - float(s["start"])) for s in active_segs), 2)
    if total_dur <= 0.5 and active_words:
        total_dur = round(float(active_words[-1]["end"]), 2)
    if total_dur <= 0.5:
        total_dur = float(spec.get("duration_est_sec") or 30.0)

    # Step 3: Run AI Shorts Producer & Visual Director ($0 Claude CLI -> fallback heuristic)
    is_multi_host = job.get("layout") == "dual_host_stack"
    timed_txt = _words_to_timed_lines(active_words)
    if not timed_txt:
        timed_txt = f"[0.00s - {total_dur:.2f}s] {spec.get('companion_script') or spec.get('hook_line') or job.get('title') or ''}"

    custom_assets = spec.get("custom_assets") if isinstance(spec.get("custom_assets"), list) else []
    research_notes = str(spec.get("research_notes") or "").strip()
    only_custom = bool(spec.get("custom_assets_only")) if custom_assets_only is None else bool(custom_assets_only)
    if only_custom and not custom_assets:
        only_custom = False

    cfg = load_config()
    v2 = use_llm and not only_custom and (director or cfg.get("motion_director_version")) == "v2"
    prompt = _build_shorts_director_prompt(
        ticker=job.get("ticker") or "",
        title=job.get("title") or "",
        total_dur=total_dur,
        timed_transcript=timed_txt,
        is_multi_host=is_multi_host,
        motion_density=density,
        custom_assets=custom_assets,
        research_notes=research_notes,
        custom_assets_only=only_custom,
        limit=short_graphics_limit(density, total_dur, active_words) if v2 else None,
        lessons=rejects.lessons("edit"),
    )

    ai_data: Optional[Dict[str, Any]] = None
    engine_used = "heuristic-director"
    run: Dict[str, Any] = {}
    if v2:
        provider, api_key = director_v2.director_key(cfg)
        if not api_key:
            raise director_v2.DirectorError(f"No {provider.title()} API key is set. Add one in Settings.")
        run.update({"version": "v2", "prompt": director_v2.PROMPT_VERSION})
        started = time.time()
        ask = director_v2.make_ask(provider, api_key, director_v2.pick_models(cfg, provider), run)
        say(f"Reading the Short with {run['model']}. This can take a few minutes")
        ai_data = director_v2._answer(ask("design", prompt, []), "beats")
        engine_used = run["model"]
    elif use_llm:
        ai_data, lbl = _call_director_llm(prompt, plan_only)
        if ai_data:
            engine_used = lbl

    planned_by_ai = bool(ai_data)
    if not ai_data:
        ai_data = _heuristic_direct_short(
            ticker=job.get("ticker") or "",
            title=job.get("title") or "",
            words=active_words,
            total_dur=total_dur,
            is_multi_host=is_multi_host,
            motion_density=density,
        )

    raw_ban = ai_data.get("banner") if isinstance(ai_data.get("banner"), dict) else {}
    prev_ban = spec.get("banner") if isinstance(spec.get("banner"), dict) else {}
    banner = {
        "ticker": str(raw_ban.get("ticker") or prev_ban.get("ticker") or job.get("ticker") or "").replace("$", "").upper(),
        "kicker": str(raw_ban.get("kicker") or prev_ban.get("kicker") or "KEY BREAKDOWN").upper()[:30],
        "headline": str(raw_ban.get("headline") or prev_ban.get("headline") or job.get("title") or "").upper()[:46],
        "badge": str(raw_ban.get("badge") or prev_ban.get("badge") or "").upper()[:20],
        "sentiment": str(raw_ban.get("sentiment") or "gold").lower(),
        "enterSec": 0.0,
        "exitSec": min(3.6, max(2.0, min(float(raw_ban.get("exitSec") or 3.2), max(2.0, total_dur)))),
    }

    raw_tbh = ai_data.get("text_behind_head") if isinstance(ai_data.get("text_behind_head"), dict) else {}
    prev_tbh = spec.get("text_behind_head") if isinstance(spec.get("text_behind_head"), dict) else {}
    default_tbh_words = " ".join((banner.get("headline") or job.get("title") or "").split()[:2]).upper()
    text_behind_head = {
        "enabled": bool(prev_tbh.get("enabled", False)),
        "text": str(prev_tbh.get("text") or raw_tbh.get("text") or default_tbh_words)[:22].upper(),
        "subtext": str(prev_tbh.get("subtext") or raw_tbh.get("subtext") or banner.get("kicker") or "")[:24].upper(),
        "accent": str(prev_tbh.get("accent") or raw_tbh.get("accent") or "white").lower(),
        "duration_sec": float(prev_tbh.get("duration_sec") or 2.5),
    }

    # Reserve the intro window for TBH or Top Context Banner so Beat #1 NEVER overlaps behind the banner!
    intro_hold_sec = (
        float(text_behind_head["duration_sec"])
        if (text_behind_head.get("enabled") and text_behind_head.get("text"))
        else (min(total_dur, float(banner["exitSec"]) + 0.25) if (banner.get("headline") or banner.get("kicker")) and total_dur > 4.2 else 0.0)
    )

    # Step 4: Resolve Word-Synced Visual Beats (exact WhisperX trigger_phrase anchoring, zero overlaps!)
    # Preserve any manually added external video/image inserts so re-directing never wipes user media!
    left_out: List[Dict[str, Any]] = []
    if v2:
        def _correct(wrong: List[Tuple[int, Dict[str, Any], str]]) -> List[Dict[str, Any]]:
            say(f"Correcting {len(wrong)} graphic{'s' if len(wrong) != 1 else ''}")
            return director_v2._answer(ask("correct", _correction_prompt(prompt, wrong), []), "beats")["beats"]

        all_beats, left_out = plan_short_graphics(
            ai_data["beats"], correct=_correct, spec={**spec, "source_text": sources}, words=active_words, total_dur=total_dur,
            hold=intro_hold_sec, density=density, ticker=job.get("ticker") or "",
        )
        run["seconds"] = round(time.time() - started)
    directed_beats = all_beats if v2 else resolve_directed_beats(
        ai_data.get("beats") or [],
        words=active_words,
        total_dur=total_dur,
        fallback_ticker=job.get("ticker") or "",
        intro_hold_sec=intro_hold_sec,
        motion_density=density,
        custom_assets=custom_assets,
        custom_assets_only=only_custom,
    )
    if not v2:
        # The quick planner makes up quotes and round numbers. Put his own words on those cards, or take the line off.
        if not only_custom:
            his = [b for b in spec.get("beats") or [] if b.get("user_edited") and not b.get("asset_id") and str(b.get("kind") or "motion").lower() in ("motion", "camera")]
            directed_beats = with_his_graphics(directed_beats, his, active_words, total_dur, intro_hold_sec)
        with_sources = {**spec, "source_text": sources}
        cleanup.tidy_new_plan(directed_beats, with_sources, active_words)
        if planned_by_ai:
            # One more small call: cards that say very little are written again from his own words.
            fine = short_cards.improve_plan(job.get("title") or "", job.get("ticker") or "", directed_beats, with_sources, active_words, plan_only)
            spec["cards_ok"] = sorted({*(spec.get("cards_ok") or []), *fine})
        placed_asset_ids = {str(b.get("asset_id") or "") for b in directed_beats if b.get("asset_id")}
        user_media_beats = [
            b for b in (spec.get("beats") or [])
            if str(b.get("kind") or "").lower() in ("video", "image")
            and (not b.get("asset_id") or str(b.get("asset_id")) not in placed_asset_ids)
        ]
        all_beats = directed_beats + user_media_beats

    slots = ai_data.get("suggested_slots") if isinstance(ai_data.get("suggested_slots"), list) else []
    suggested_slots = [] if v2 and not slots else resolve_suggested_visual_slots(
        slots,
        words=active_words,
        total_dur=total_dur,
        intro_hold_sec=intro_hold_sec,
        fallback_ticker=job.get("ticker") or "",
    )

    # Normalize 5-Signal YT Shorts + IG Reels Algorithm Scorecard
    raw_sc = ai_data.get("algorithm_scores") if isinstance(ai_data.get("algorithm_scores"), dict) else {}

    def _score_or(key: str, default: int) -> int:
        try:
            return int(float(raw_sc.get(key, default)))
        except (TypeError, ValueError):  # the model sometimes returns null or "85/100"
            return default

    scores = {
        "swipe_hook": max(0, min(100, _score_or("swipe_hook", 80))),
        "pacing_tightness": max(0, min(100, _score_or("pacing_tightness", 82))),
        "single_idea_payoff": max(0, min(100, _score_or("single_idea_payoff", 82))),
        "share_save_value": max(0, min(100, _score_or("share_save_value", 84))),
        "loop_discovery": max(0, min(100, _score_or("loop_discovery", 78))),
    }
    overall_score = int(round(sum(scores.values()) / float(len(scores))))

    rec_layout = str(ai_data.get("recommended_layout") or job.get("layout") or "presenter_cutout").strip().lower()
    if rec_layout not in sv.VALID_SHORT_LAYOUTS:
        rec_layout = "presenter_cutout"

    new_layout = rec_layout if auto_apply_layout else (job.get("layout") or rec_layout)

    producer_brief = {
        "engine": engine_used,
        "core_thesis": str(ai_data.get("core_thesis") or "").strip(),
        "payoff_line": str(ai_data.get("payoff_line") or "").strip(),
        "recommended_layout": rec_layout,
        "layout_rationale": str(ai_data.get("layout_rationale") or "").strip(),
        "loop_note": str(ai_data.get("loop_note") or "").strip(),
        "producer_note": str(ai_data.get("producer_note") or "").strip(),
        "overall_score": overall_score,
        "algorithm_scores": scores,
        "outtakes_guarded": bool(kept_spans),
        "tightened": bool(tight_info),
        "beats_count": len(directed_beats),
        "motion_density": density,
    }

    spec.update({
        "segments": active_segs,
        "words": active_words,
        "duration_est_sec": total_dur,
        "layout": new_layout,
        "banner": banner,
        "text_behind_head": text_behind_head,
        "beats": all_beats,
        "suggested_slots": suggested_slots,
        "custom_assets_only": only_custom,
        "motion_density": density,
        "camera_between_beats": v2,
        "left_out_beats": left_out,
        "director_run": run,
        "producer_brief": producer_brief,
        "tightened_mode": bool(tight_info),
        "optional_voice_hook": str(ai_data.get("optional_voice_hook") or spec.get("optional_voice_hook") or ""),
    })
    if tight_info:
        spec["redline"] = {
            "raw_dur_sec": tight_info["raw_dur_sec"],
            "tight_dur_sec": tight_info["tight_dur_sec"],
            "saved_sec": tight_info["saved_sec"],
            "fillers_removed": tight_info["fillers_removed"],
            "pauses_trimmed": tight_info["pauses_trimmed"],
            "tokens": tight_info["redline"][:450],
        }

    spec, title = sh.spell_names({**job, "spec": spec})
    # The AI call takes up to a minute. Write only what it changed so edits made meanwhile survive.
    changed = {k: v for k, v in spec.items() if k not in spec_before or spec_before[k] != v}
    updated = sh.patch_short_job_spec(short_id, changed, layout=new_layout, **({"title": title} if title != job.get("title") else {}))
    return {
        "ok": True,
        "engine": engine_used,
        "producer_brief": producer_brief,
        "job": updated,
    }


def toggle_short_tightening(short_id: str, tighten: bool = True) -> Dict[str, Any]:
    """Non-destructively switch a Short between Tightened Cut (fillers/pauses trimmed) and Original Uncut."""
    import cc_shorts as sh

    job = sh.get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")
    spec = dict(job.get("spec") or {})
    orig_segs = spec.get("original_segments") or spec.get("segments") or []
    source_words, kept_spans = _load_source_words_and_kept_spans(job)
    clean_base = clip_segments_to_kept_spans(orig_segs, kept_spans) if kept_spans else [dict(s) for s in orig_segs]

    if tighten and source_words and clean_base:
        ti = tighten_short_words_and_spans(source_words, clean_base)
        segs = ti["tight_segments"] or clean_base
        words = ti["tight_words"] or sh.remap_words_for_segments(source_words, segs)
        spec["redline"] = {
            "raw_dur_sec": ti["raw_dur_sec"],
            "tight_dur_sec": ti["tight_dur_sec"],
            "saved_sec": ti["saved_sec"],
            "fillers_removed": ti["fillers_removed"],
            "pauses_trimmed": ti["pauses_trimmed"],
            "tokens": ti["redline"][:450],
        }
        spec["tightened_mode"] = True
    else:
        segs = clean_base or orig_segs
        words = sh.remap_words_for_segments(source_words, segs) if (source_words and segs) else list(spec.get("words") or [])
        spec["tightened_mode"] = False

    tot = round(sum(max(0.0, float(s["end"]) - float(s["start"])) for s in segs), 2)
    spec["segments"] = segs
    spec["words"] = words
    spec["duration_est_sec"] = tot
    # Re-resolve beat timings cleanly against the toggled word timeline
    if spec.get("beats"):
        motion_b = [b for b in spec["beats"] if str(b.get("kind") or "motion").lower() not in ("video", "image")]
        media_b = [b for b in spec["beats"] if str(b.get("kind") or "").lower() in ("video", "image")]
        if spec.get("camera_between_beats"):
            spec["beats"] = place_short_graphics(motion_b, words, max(1.0, tot))
        else:
            his = [b for b in motion_b if b.get("user_edited") or str(b.get("kind") or "").lower() == "camera"]
            planned = resolve_directed_beats([b for b in motion_b if b not in his], words=words, total_dur=max(1.0, tot), fallback_ticker=job.get("ticker") or "", motion_density=str(spec.get("motion_density") or "balanced"))
            spec["beats"] = with_his_graphics(planned, his, words, max(1.0, tot))
        spec["beats"] += media_b

    updated = sh.update_short_job(short_id, spec=spec)
    return {"ok": True, "tightened_mode": spec["tightened_mode"], "job": updated}
