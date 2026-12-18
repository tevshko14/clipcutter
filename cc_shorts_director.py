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

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from cc_config import load_config
from cc_db import row_to_dict, with_db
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


def _safe_json(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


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
        s = c.get("source_start", c.get("start"))
        e = c.get("source_end", c.get("end"))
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
                    "trigger_phrase": {"type": "string"},
                    "start": {"type": "number"},
                    "duration_sec": {"type": "number"},
                    "template": {"type": "string"},
                    "purpose": {"type": "string"},
                    "props": {"type": "object"},
                },
                "required": ["trigger_phrase", "template", "duration_sec", "props"],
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


def _build_shorts_director_prompt(
    *,
    ticker: str,
    title: str,
    total_dur: float,
    timed_transcript: str,
    is_multi_host: bool = False,
) -> str:
    target_beats = max(5, min(14, int(round(max(18.0, total_dur) / 7.5))))
    analytics_block = _load_channel_shorts_analytics_snippet()
    ref_blueprint_block = ""
    try:
        import cc_shorts_qa as sqa

        ref_blueprint_block = sqa.get_active_reference_blueprint_prompt_block()
    except Exception:
        ref_blueprint_block = ""
    return f"""You are the Executive Shorts Producer & Lead Motion Graphics Director for "Fundamentals of Investing" (@FunOfInvesting), hosted by Tevis.
Think like a seasoned human short-form producer directing a breakout YouTube Short, Instagram Reel, and TikTok simultaneously.

CONTEXT:
- Ticker: {ticker or 'General Markets'}
- Working Title: {title or 'Vertical Short'}
- Current Tightened Clip Length: {total_dur:.1f}s
- Multi-Host Split-Screen Livestream: {'YES' if is_multi_host else 'NO'}
{analytics_block}{ref_blueprint_block}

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
   - Include at least ONE saveable breakdown card (`short_checklist_save` or `short_bars_compare`) summarizing the key numbers/takeaways viewers would screenshot or send to a friend.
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

DYNAMIC WORD-SYNCED VISUAL CUE SHEET ({target_beats} BEATS — 1 FRESH VISUAL EVERY 3.5–6.5 SECONDS!):
- NEVER leave one graphic frozen for 15–60 seconds!
- NEVER use the same template twice in a row! (If two stats appear back-to-back, combine them into one `short_bars_compare` or `short_checklist_save` card instead of two `short_stat_punch` cards!)
- Pull EVERY number, quote, ticker, and bullet strictly from what Tevis actually says below (zero invented stats).
- Every beat MUST include `trigger_phrase`: 2–5 VERBATIM consecutive words from the transcript below marking the exact moment that graphic should pop in!
- Include `short_stock_trace` or `short_drawdown_chart` ONLY when Tevis actually discusses stock price action, a rally/drop, drawdown, valuation, or chart movement (do NOT force an unrelated stock chart during pure 10-K/contract/business-model explanations — use `short_stat_punch`, `short_bars_compare`, or `short_checklist_save` instead!). **WHEN A STOCK IS DOWN / IN A DRAWDOWN / SELLOFF / PULLBACK:** prefer `short_drawdown_chart` (our branded underwater % off-peak chart) over `short_stock_trace`!
- Available templates & exact `props`:
  - `short_quote_card`: {{"ticker":"SOFI","kicker":"CEO SOUNDBITE","speaker":"Anthony Noto","role":"CEO","quote":"Short verbatim quote","highlightPhrase":"key words"}}
  - `short_stat_punch`: {{"ticker":"SOFI","kicker":"ANNUALIZED REVENUE","headline":"At 1M Subscribers","prefix":"$","statNumber":120,"suffix":"M","statUnit":"Per Year","sentiment":"gold|bullish|bearish"}}
  - `short_metric_counter`: {{"ticker":"NVDA","kicker":"ROLLING METRIC","label":"OpenAI Guarantee Exposure","sublabel":"Disclosed in 10-Q filing","prefix":"$","fromValue":0,"toValue":118,"suffix":"B","decimals":0,"sentiment":"gold|bull|bear"}} (USE for big dramatic numbers that pop with an odometer roll!)
  - `short_slider_reveal`: {{"ticker":"SOFI","kicker":"BEFORE VS. AFTER","leftLabel":"EXPECTED","leftValue":"$2.10","leftSub":"Consensus estimate","rightLabel":"ACTUAL","rightValue":"$2.85","rightSub":"Reported beat","verdict":"35% beat on accelerating demand","sentiment":"bull|bear"}} (USE whenever comparing Expected vs Actual, Bull vs Bear, or Then vs Now!)
  - `short_verdict_stamp`: {{"ticker":"NBIS","kicker":"THE VERDICT","stamp":"MISPRICED","headline":"Why the drawdown misses the backlog","bullets":["Contracted capacity already sold out","Margin expansion ahead of schedule"],"sentiment":"bull|bear|gold"}} (USE ONCE near the closing payoff to slam home the conviction!)
  - `short_stock_trace`: {{"ticker":"SOFI","companyName":"SoFi","timeframe":"1Y","headline":"Short 4-5 word chart title","callout":"Key level or catalyst"}}
  - `short_drawdown_chart`: {{"ticker":"HOOD","companyName":"Robinhood","timeframe":"1Y","headline":"40% Off Highs","callout":"Peak-to-trough selloff"}} (USE INSTEAD OF `short_stock_trace` whenever the stock is down, in a pullback, selloff, or drawdown!)
  - `short_bars_compare`: {{"mode":"compare","ticker":"SOFI","kicker":"GROWTH TARGET","title":"Short title","leftTitle":"NOW","leftValue":"275K","leftBullets":["Short bullet 1","Short bullet 2"],"rightTitle":"2027 TARGET","rightValue":"1M","rightBullets":["Short bullet 1","Short bullet 2"],"sentiment":"bullish"}}
  - `short_checklist_save`: {{"ticker":"SOFI","kicker":"SAVE THIS BREAKDOWN","title":"Why It Matters","badge":"SAVE FOR LATER","sentiment":"gold|bullish","items":[{{"label":"Short point 1","metric":"$120M"}},{{"label":"Short point 2","metric":"4x"}},{{"label":"Short point 3","metric":"Prime Model"}}]}}

ANTI-SLOP / BROADCAST TASTE GUARDRAILS (NEVER):
- NEVER use hype/AI-slop kickers or stamps ("GAME CHANGER", "INSANE", "MIND BLOWN", "UNLEASHED", "REVOLUTIONARY") — use sharp institutional finance language ("10-Q FILING", "MISPRICED", "CAPEX SHOCK", "THE CATCH", "REAL RISK").
- NEVER overcrowd cards: keep headlines <= 5 words, bullets <= 7 words, and `text_behind_head.text` strictly 1–3 punchy words (never a full sentence).
- NEVER fire back-to-back identical templates or force a stock chart when Tevis is explaining business mechanics/contracts instead of price action.
- NEVER invent numbers, prices, dates, or quotes not spoken verbatim in the transcript below.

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
      "trigger_phrase": "2-5 verbatim words from transcript",
      "start": 3.45,
      "duration_sec": 5.5,
      "template": "short_quote_card | short_stat_punch | short_metric_counter | short_slider_reveal | short_verdict_stamp | short_stock_trace | short_drawdown_chart | short_bars_compare | short_checklist_save",
      "purpose": "Why this visual fires on this exact phrase",
      "props": {{}}
    }}
  ]
}}"""


def _call_director_llm(prompt: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Call fastest connected LLM first (Gemini Flash API ~2s -> APIs -> Claude CLI -> Codex -> Neon CLI)."""
    import cc_title_lab as tlab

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
        attempts.append(("claude_cli", lambda: tlab._call_claude_cli_json(prompt, SHORTS_DIRECTOR_SCHEMA, cbin)))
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
) -> Dict[str, Any]:
    """Deterministic zero-latency AI Director fallback (used offline or in CI tests)."""
    tk = (ticker or "MARKET").upper()
    full_txt = " ".join(w.get("word", "") for w in words).strip()
    first_sent = re.split(r"(?<=[.?!])\s+", full_txt)[0][:110] if full_txt else title

    # Pick 4-9 dynamic beats spaced every ~5.5s with alternating templates
    n_beats = max(4, min(9, int(round(max(12.0, total_dur) / 5.5))))
    slice_dur = max(3.5, total_dur / float(n_beats))
    tpl_cycle = ["short_stock_trace", "short_stat_punch", "short_bars_compare", "short_quote_card", "short_checklist_save"]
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
            m = re.search(r"(\d+(?:\.\d+)?)", full_txt)
            props = {"ticker": tk, "kicker": "KEY METRIC", "headline": title[:30], "prefix": "", "statNumber": float(m.group(1)) if m else 40, "suffix": "%", "statUnit": "Catalyst", "sentiment": "gold"}
        elif tpl == "short_bars_compare":
            props = {"mode": "compare", "ticker": tk, "kicker": "THEN VS NOW", "title": f"{tk} Shift", "leftTitle": "CONSENSUS", "leftValue": "Skeptical", "leftBullets": ["Legacy view"], "rightTitle": "REALITY", "rightValue": "Accelerating", "rightBullets": ["Improving fundamentals"], "sentiment": "bullish"}
        elif tpl == "short_quote_card":
            props = {"ticker": tk, "kicker": "KEY POINT", "speaker": "Tevis", "role": "@FunOfInvesting", "quote": first_sent[:100], "highlightPhrase": trig}
        else:
            props = {
                "ticker": tk,
                "kicker": "SAVE THIS BREAKDOWN",
                "title": f"{tk} Key Takeaways",
                "badge": "SAVE FOR LATER",
                "sentiment": "gold",
                "items": [
                    {"label": "Single Core Thesis", "metric": tk},
                    {"label": "Watch the Catalyst", "metric": "2027"},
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


def resolve_directed_beats(
    raw_beats: List[Dict[str, Any]],
    words: List[Dict[str, Any]],
    total_dur: float,
    fallback_ticker: str = "",
    intro_hold_sec: float = 0.0,
) -> List[Dict[str, Any]]:
    """Anchor every directed beat to exact WhisperX word onset, prevent duplicates & guarantee zero overlaps (including with the opening Hook Banner)."""
    import cc_short_video as sv

    if not raw_beats:
        return []

    resolved: List[Dict[str, Any]] = []
    n = len(raw_beats)
    hold = max(0.0, min(float(intro_hold_sec or 0.0), max(0.0, total_dur - 2.0)))
    default_step = max(3.2, max(3.2, total_dur - hold) / float(max(1, n)))
    cursor = hold
    prev_tpl = ""

    for idx, b in enumerate(raw_beats[:18]):
        if not isinstance(b, dict):
            continue
        tpl = str(b.get("template") or "short_stat_punch").strip()
        if tpl not in sv.VALID_SHORT_TEMPLATES or tpl in sv.OVERLAY_SHORT_TEMPLATES:
            tpl = "short_stat_punch"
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

        trig = str(b.get("trigger_phrase") or "").strip()
        hint_start = float(b.get("start") if b.get("start") is not None else hold + idx * default_step)
        matched_t, hit = match_trigger_phrase_to_words(trig, words, min_t=cursor, fallback_t=max(cursor, hint_start))

        # Anchor Beat 1 cleanly right after intro_hold_sec (banner / TBH) so graphics NEVER overlap at the start!
        if idx == 0:
            start_t = hold
        else:
            start_t = max(cursor, matched_t)
            # Only pull an UNMATCHED fallback beat closer — NEVER pull a verified spoken
            # WhisperX trigger earlier than when Tevis actually says that phrase!
            if (not hit) and resolved and (start_t - resolved[-1]["start"]) > 9.0:
                start_t = round(resolved[-1]["start"] + 6.5, 2)

        if start_t >= total_dur - 1.2:
            break

        want_dur = float(b.get("duration_sec") or default_step)
        want_dur = max(3.0, min(8.5, want_dur))
        end_t = min(total_dur, round(start_t + want_dur, 2))

        # Clamp previous beat's end strictly to this beat's start (zero overlap & continuous visual flow!)
        if resolved:
            resolved[-1]["end"] = round(start_t, 2)

        resolved.append({
            "id": f"b{idx + 1}",
            "start": round(start_t, 2),
            "end": end_t,
            "kind": "motion",
            "template": tpl,
            "trigger_phrase": trig,
            "trigger_matched": hit,
            "purpose": str(b.get("purpose") or "").strip(),
            "props": props,
        })
        cursor = round(start_t + 2.8, 2)

    # Extend final beat cleanly to total_dur so the closing seconds never drop to an empty screen
    if resolved:
        resolved[-1]["end"] = round(total_dur, 2)
    return resolved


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
) -> Dict[str, Any]:
    """Run the full AI Shorts Producer & Visual Director on a Short job ($0 Claude CLI + WhisperX 20ms)."""
    import cc_short_video as sv
    import cc_shorts as sh

    job = sh.get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    spec = dict(job.get("spec") or {})
    # Preserve original un-tightened segments once so Tevis can toggle Tightened <-> Original non-destructively
    orig_segs = spec.get("original_segments") or spec.get("segments") or []
    if orig_segs and not spec.get("original_segments"):
        spec["original_segments"] = [dict(s) for s in orig_segs]

    source_words, kept_spans = _load_source_words_and_kept_spans(job)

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

    prompt = _build_shorts_director_prompt(
        ticker=job.get("ticker") or "",
        title=job.get("title") or "",
        total_dur=total_dur,
        timed_transcript=timed_txt,
        is_multi_host=is_multi_host,
    )

    ai_data: Optional[Dict[str, Any]] = None
    engine_used = "heuristic-director"
    if use_llm:
        ai_data, lbl = _call_director_llm(prompt)
        if ai_data:
            engine_used = lbl

    if not ai_data:
        ai_data = _heuristic_direct_short(
            ticker=job.get("ticker") or "",
            title=job.get("title") or "",
            words=active_words,
            total_dur=total_dur,
            is_multi_host=is_multi_host,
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
    # Preserve any user-added external video inserts so re-directing never wipes user B-roll clips!
    user_video_beats = [b for b in (spec.get("beats") or []) if str(b.get("kind") or "").lower() == "video"]
    directed_beats = resolve_directed_beats(
        ai_data.get("beats") or [],
        words=active_words,
        total_dur=total_dur,
        fallback_ticker=job.get("ticker") or "",
        intro_hold_sec=intro_hold_sec,
    )
    all_beats = directed_beats + user_video_beats

    # Normalize 5-Signal YT Shorts + IG Reels Algorithm Scorecard
    raw_sc = ai_data.get("algorithm_scores") if isinstance(ai_data.get("algorithm_scores"), dict) else {}
    scores = {
        "swipe_hook": max(0, min(100, int(raw_sc.get("swipe_hook", 80)))),
        "pacing_tightness": max(0, min(100, int(raw_sc.get("pacing_tightness", 82)))),
        "single_idea_payoff": max(0, min(100, int(raw_sc.get("single_idea_payoff", 82)))),
        "share_save_value": max(0, min(100, int(raw_sc.get("share_save_value", 84)))),
        "loop_discovery": max(0, min(100, int(raw_sc.get("loop_discovery", 78)))),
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
    }

    spec.update({
        "segments": active_segs,
        "words": active_words,
        "duration_est_sec": total_dur,
        "layout": new_layout,
        "banner": banner,
        "text_behind_head": text_behind_head,
        "beats": all_beats,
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

    updated = sh.update_short_job(short_id, layout=new_layout, spec=spec)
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
        motion_b = [b for b in spec["beats"] if str(b.get("kind") or "motion").lower() != "video"]
        vid_b = [b for b in spec["beats"] if str(b.get("kind") or "").lower() == "video"]
        spec["beats"] = resolve_directed_beats(motion_b, words=words, total_dur=max(1.0, tot), fallback_ticker=job.get("ticker") or "") + vid_b

    updated = sh.update_short_job(short_id, spec=spec)
    return {"ok": True, "tightened_mode": spec["tightened_mode"], "job": updated}
