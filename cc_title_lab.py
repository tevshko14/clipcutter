"""ClipCutter Title Lab — Analytics-Backed Multi-LLM YouTube Title Generator & Arena.

Feeds Tevis's real YouTube channel analytics (`youtube_analytics_latest.csv`,
`Channel_Analytics_Playbook_2026Q4.md`, `Monthly_Scorecard_LATEST.md`, and
`Tevis_Voice_Style.md`) into parallel LLM contenders:
  1. Gemini / Neon  — Gemini REST API (`gemini-3.5-flash` / `gemini-pro-latest`) or `agy` CLI ($0 extra API)
  2. Claude         — Anthropic API or local `claude` CLI ($0 extra API w/ paid Claude)
  3. ChatGPT/OpenAI — OpenAI API (`gpt-4.1`) or local `codex` CLI ($0 extra API w/ paid ChatGPT)

Every title (generated, synthesized, or pasted/edited) is scored 0-100 against the
channel's proven Playbook rules (5-Tier Ticker vs. Macro Wrapper strategy, declarative
open-loop vs. passive questions, 2-3 ALL-CAPS emphasis words, winning mechanisms,
anti-cheerleading filter, and mobile truncation length).
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import Any, Dict, List, Optional, Tuple

from cc_config import AGY_NO_TOOLS, AGY_RULES, current_claude, load_config
from cc_config import VIEW_SHIFT_DATE, classify_ticker_to_tier, get_content_tiers
import cc_title_names as title_names
from cc_log import log

# ---------- Channel Analytics Taxonomy (Synced with Channel_Analytics_Playbook_2026Q4.md) ----------

TIER1_CORE = {"SOFI", "BMNR", "NBIS"}
TIER2_VALIDATION = {"MU", "ONDS", "RKLB", "NOW", "TTWO"}
TIER3_WRAPPERS = {"5 STOCKS", "MY BUYS", "MACRO NEWS", "MACRO", "PORTFOLIO", "OTHER"}
TIER4_CONDITIONAL = {"NVDA", "AMZN", "MSFT", "SPCX", "CRWV", "TSLA", "AAPL", "GOOGL", "GOOG"}
TIER5_COLD = {"META", "RDDT", "AEHR", "AVGO", "VST", "UBER", "APP", "ANT", "10K CHALLENGE"}

TICKER_ALIASES: Dict[str, List[str]] = {
    "SOFI": ["sofi", "sofi technologies"],
    "BMNR": ["bmnr", "bitmine", "bitmine immersion", "tom lee"],
    "NBIS": ["nbis", "nebius"],
    "MU": ["mu", "micron"],
    "ONDS": ["onds", "ondas"],
    "RKLB": ["rklb", "rocket lab", "rocketlab"],
    "NOW": ["now", "servicenow"],
    "TTWO": ["ttwo", "take-two", "take two", "gta 6", "gta"],
    "NVDA": ["nvda", "nvidia", "jensen"],
    "AMZN": ["amzn", "amazon"],
    "MSFT": ["msft", "microsoft"],
    "SPCX": ["spcx", "spacex"],
    "CRWV": ["crwv", "coreweave"],
    "TSLA": ["tsla", "tesla"],
    "META": ["meta", "facebook", "zuckerberg"],
    "RDDT": ["rddt", "reddit"],
    "AVGO": ["avgo", "broadcom"],
    "AEHR": ["aehr"],
    "VST": ["vst", "vistra"],
    "UBER": ["uber"],
    "APP": ["app", "applovin"],
    "ANT": ["ant", "anthropic"],
    "PLTR": ["pltr", "palantir"],
    "HOOD": ["hood", "robinhood"],
    "IREN": ["iren"],
    "GOOGL": ["googl", "google", "alphabet"],
    "AAPL": ["aapl", "apple"],
    "AMD": ["amd"],
    "SMCI": ["smci", "super micro", "supermicro"],
}

# Words that look uppercase in titles but are tickers / finance acronyms rather than CAPS emphasis words
_ACRONYM_SKIP = {
    "AI", "CEO", "CFO", "COO", "CTO", "SEC", "IPO", "EPS", "GDP", "CPI", "FED",
    "ETF", "USA", "USD", "YOY", "QOQ", "FCF", "ROI", "ROE", "GAAP", "WSJ", "CNBC",
    "GPU", "CPU", "LLM", "API", "AWS", "GCP", "ARR", "YTD", "ATH", "GTA", "US", "UK",
    "Q1", "Q2", "Q3", "Q4", "FY", "FY25", "FY26", "FY27", "10K", "10Q", "8K",
    "NVDA", "NBIS", "SOFI", "BMNR", "ONDS", "RKLB", "TTWO", "AMZN", "MSFT", "TSLA",
    "META", "RDDT", "AVGO", "AEHR", "UBER", "SPCX", "CRWV", "PLTR", "HOOD", "IREN",
    "GOOGL", "AAPL", "AMD", "SMCI", "MU", "VST", "APP", "ANT", "NOW", "BTC", "ETH",
}

_PASSIVE_QUESTION_RE = re.compile(
    r"\b(?:should you buy|time to buy|is it time to buy|worth buying|buy or sell|buy or wait|is .+ a buy)\b",
    re.I,
)
_CHEERLEADING_RE = re.compile(
    r"\b(?:is back|fires back|to the moon|easy \d+x|price target|must buy now|guaranteed|going parabolic|crushing bears)\b",
    re.I,
)
_URGENCY_RE = re.compile(
    r"\b(?:watch before|watch for this|before (?:monday|tuesday|wednesday|thursday|friday|earnings|dec|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|\d)|deadline|countdown|this week|this date|in \d+ days|urgent|right now)\b",
    re.I,
)
_SKIN_RE = re.compile(
    r"(?:\$\d+[kKmMbB]|\b(?:i bought|i just bought|i sold|i trimmed|what i bought|what i sold|i'm buying|i'm doubling down|my portfolio|my biggest|my 10 predictions|my predictions|grading my|i'm selling|all in)\b)",
    re.I,
)
_FIRST_PERSON_RE = re.compile(
    r"\b(?:i|i'm|i've|i'd|i'll|my|we|we're|we've)\b",
    re.I,
)
_TENSION_RE = re.compile(
    r"\b(?:collapsed|crash|crashed|warning|catch|not adding up|complicated|problem|debt|cancels|delayed|delay|blew up|pivots|short|trap|mispriced|overlooked|risk|hidden|insane discounts|wrong|pain|selling|danger|red flag|brutal|dilution|panic|shakeout|exposed|weakness|trouble|mistake|unlocks|losers)\b",
    re.I,
)
_EXCLUSIVE_RE = re.compile(
    r"\b(?:exclusive|i asked|told me|ceo reveals|interview)\b",
    re.I,
)
_MACRO_WRAPPER_RE = re.compile(
    r"\b(?:these stocks|this stock|my buys|what i sold|what i bought|insane discounts|5 stocks|3 stocks|ai stocks|ai semiconductor|the market|stock market|wall street|billionaire|selling end|big ai trade|my portfolio|biggest opportunity)\b",
    re.I,
)
_AI_CLICHE_RE = re.compile(
    r"\b(?:you cannot ignore|you can't ignore|wall street misses|wall street is missing|massive reality check|reality check|what nobody is talking about|nobody is talking about|the real reason|what investors need to know|everything changes|game changer|buckle up|here'?s why it matters|is huge \w+ next)\b",
    re.I,
)
_TWIST_STRUCTURE_RE = re.compile(
    r"(?:\.\.\.|…)\s*(?:until|but|now|here'?s|something|i bought|i trimmed|i sold|grading|and|yet|before)\b",
    re.I,
)
_OPEN_QUESTION_RE = re.compile(
    r"(?:\?!|\b(?:will|when|how|why)\b.{3,48}\?|\b(?:misguided|wrong|over|next|trapped|cooked|finished|dilute|dilutes|crash|collapsing)\?!)",
    re.I,
)
_PREACHY_SPOILER_RE = re.compile(
    r"\b(?:panic is wrong|fears are wrong|is overblown|don't panic|here's why it's fine|nothing to worry about)\b",
    re.I,
)
_HISTORICAL_YEAR_CTX_RE = re.compile(
    r"\b(?:last year|since 20\d\d|from 20\d\d|202[0-5] levels|grading my 20\d\d)\b",
    re.I,
)


TITLE_GEN_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "strategy_note": {"type": "string"},
        "titles": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "thumbnail_hook": {"type": "string"},
                    "angle_type": {"type": "string"},
                    "mechanism": {"type": "string"},
                    "why_tevis": {"type": "string"},
                    "recommended": {"type": "boolean"},
                    "from_results": {"type": "boolean"},
                    "from_name": {"type": "boolean"},
                },
                "required": ["title", "thumbnail_hook", "angle_type", "mechanism", "why_tevis", "recommended"],
            },
        },
    },
    "required": ["strategy_note", "titles"],
}

SYNTHESIS_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict_summary": {"type": "string"},
        "winners": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "thumbnail_hook": {"type": "string"},
                    "angle_type": {"type": "string"},
                    "mechanism": {"type": "string"},
                    "inspired_by": {"type": "string"},
                    "why_winner": {"type": "string"},
                },
                "required": ["title", "thumbnail_hook", "angle_type", "mechanism", "inspired_by", "why_winner"],
            },
        },
    },
    "required": ["verdict_summary", "winners"],
}


# ---------- File & Analytics Helpers ----------

def _neon_dir() -> Path:
    cfg = load_config()
    p = Path(cfg.get("neon_project_dir") or "/Users/Tevis_1/Claude Projects/NeonProject")
    return p


def _parse_int(s: str) -> int:
    clean = re.sub(r"[^0-9.\-]", "", str(s or ""))
    try:
        return int(round(float(clean)))
    except ValueError:
        return 0


def _parse_float(s: str) -> float:
    clean = re.sub(r"[^0-9.\-]", "", str(s or ""))
    try:
        return float(clean)
    except ValueError:
        return 0.0


def _parse_yt_date(s: str) -> Optional[datetime]:
    raw = (s or "").strip().strip('"')
    for fmt in ("%b %d, %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def classify_ticker_strategy(ticker: str) -> Dict[str, Any]:
    """Return Title Lab packaging strategy dynamically synced with Settings Content Tiers."""
    tk = re.sub(r"[^A-Za-z0-9 \-]", "", (ticker or "").strip().upper())
    tiers = get_content_tiers()
    matched_tier = classify_ticker_to_tier(tk, tiers=tiers) if tk else None
    matched_explicit = bool(
        tk and matched_tier and not matched_tier.get("is_catchall")
        and (
            tk in (matched_tier.get("tickers") or [])
            or any(len(e) >= 4 and (e in tk or tk in e) for e in (matched_tier.get("tickers") or []))
        )
    )

    if not tk or (matched_explicit and (matched_tier["id"] == "tier3" or "wrapper" in matched_tier["name"].lower() or "macro" in matched_tier["name"].lower())) or tk in TIER3_WRAPPERS:
        tier_label = matched_tier["name"] if (matched_explicit and matched_tier) else "Tier 3 · Wrappers & Macro"
        return {
            "ticker": tk or "MACRO",
            "tier": tier_label,
            "strategy_code": "macro_wrapper",
            "headline_rule": "Broad Macro / Portfolio Frame (No Solo Ticker Required)",
            "guidance": (
                "Lead with broad investor stakes, calendar urgency, or personal buys/sells "
                "(e.g. 'WHEN WILL THE SELLING END... (Watch For THIS Date)' or "
                "'These Stocks Are Trading at INSANE Discounts')."
            ),
            "include_ticker_recommended": False,
        }
    if matched_explicit and (matched_tier["id"] == "tier1" or (tiers and matched_tier["id"] == tiers[0]["id"])):
        return {
            "ticker": tk,
            "tier": matched_tier["name"],
            "strategy_code": "solo_ticker",
            "headline_rule": f"PUT {tk} / Company Name Front-and-Center",
            "guidance": (
                f"{tk} is a Tier-1 Core Anchor (18k–31k avg views, ~7% CTR). Your subscribers click "
                f"immediately when {tk} or its company name is clearly visible in the title—pair it with "
                "declarative tension, an open loop, or a date trigger."
            ),
            "include_ticker_recommended": True,
        }
    if matched_explicit and (matched_tier["id"] == "tier2" or (len(tiers) > 1 and matched_tier["id"] == tiers[1]["id"])):
        return {
            "ticker": tk,
            "tier": matched_tier["name"],
            "strategy_code": "solo_ticker_catalyst",
            "headline_rule": f"Include {tk} + Strong Catalyst / Tension Hook",
            "guidance": (
                f"{tk} is in {matched_tier['name']} (~13k–17k avg views, high sub conversion). Include the "
                f"company name or ({tk} Stock) parenthetical paired with a sharp catalyst, deadline, "
                "or asymmetric tension—never a passive 'Should You Buy?' question."
            ),
            "include_ticker_recommended": True,
        }
    if tk in TIER4_CONDITIONAL:
        return {
            "ticker": tk,
            "tier": "Tier 4 · Conditional Mega-Cap",
            "strategy_code": "conditional_megacap",
            "headline_rule": f"Only Solo {tk} w/ Personal $XXK Stake or Systemic Threat — Else Wrap Macro",
            "guidance": (
                f"{tk} is a crowded Mega-Cap/AI-Adjacent name. Solo titles work ONLY with (a) personal "
                "skin-in-the-game ($XXK buy/sell) OR (b) systemic threat / debt / deal risk / warning sign. "
                "Include BOTH a high-tension ticker title AND 1–2 broader Macro/AI-market wrapper titles!"
            ),
            "include_ticker_recommended": "conditional",
        }
    if tk in TIER5_COLD:
        return {
            "ticker": tk,
            "tier": "Tier 5 · Cold / Wrapper-Only",
            "strategy_code": "hide_ticker_wrapper",
            "headline_rule": f"HIDE {tk} → Use Broad Macro / Portfolio / Blind Curiosity Wrapper (~3× CTR Lift)",
            "guidance": (
                f"Channel analytics prove {tk} flops solo (<5k–7k avg views, <4.5% CTR), while blind "
                "Portfolio / 'Insane Discounts' / 'What I Bought' / Macro wrappers lift CTR & views ~3× "
                "(e.g. META jumped from 4.6k solo to 13.8k & 15.6% CTR wrapped). Default 4 of 5 titles "
                "to Macro/Portfolio wrappers (keeping the ticker for the thumbnail or 1 optional fallback)."
            ),
            "include_ticker_recommended": False,
        }
    return {
        "ticker": tk,
        "tier": "Exploratory Lab · New / Untested Ticker",
        "strategy_code": "exploratory_hybrid",
        "headline_rule": f"Test {tk} w/ High-Tension Hook + Provide Macro/Curiosity Wrapper Option",
        "guidance": (
            f"{tk} is an Exploratory Lab ticker. Give Tevis a mix of strong declarative tension titles "
            f"naming {tk} AND 2 broader curiosity/macro-wrapper titles so weak ticker awareness doesn't "
            "drag CTR."
        ),
        "include_ticker_recommended": "conditional",
    }


def load_title_analytics_context(ticker: str = "", topic: str = "") -> Dict[str, Any]:
    """Load real channel CSV benchmarks, ticker history, top winners, flops, and Playbook strategy."""
    nd = _neon_dir()
    csv_path = nd / "Production" / "_Analytics" / "youtube_analytics_latest.csv"
    playbook_path = nd / "brand_engine" / "Channel_Analytics_Playbook_2026Q4.md"
    scorecard_path = nd / "Production" / "_Analytics" / "Monthly_Scorecard_LATEST.md"
    voice_path = nd / "brand_engine" / "Tevis_Voice_Style.md"

    tk_clean = re.sub(r"[^A-Za-z0-9 \-]", "", (ticker or "").strip().upper())
    # Auto-detect ticker from topic if ticker box was left empty
    if not tk_clean and topic:
        low_t = topic.lower()
        for sym, aliases in TICKER_ALIASES.items():
            if any(re.search(rf"\b{re.escape(a)}\b", low_t) for a in aliases):
                tk_clean = sym
                break

    tier_info = classify_ticker_strategy(tk_clean)

    rows_post: List[Dict[str, Any]] = []
    rows_all: List[Dict[str, Any]] = []
    csv_found = csv_path.is_file()
    if csv_found:
        try:
            with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if (r.get("Type") or "").strip().lower() != "video":
                        continue
                    title = (r.get("Video title") or "").strip()
                    if not title:
                        continue
                    dt = _parse_yt_date(r.get("Video publish date") or "")
                    views = _parse_int(r.get("Views") or "0")
                    ctr = _parse_float(r.get("Impressions CTR (%)") or "0")
                    subs = _parse_int(r.get("Subscribers") or "0")
                    dur_m = _parse_float(r.get("Duration (mins)") or "0")
                    r_tk = (r.get("Ticker") or "").strip().upper()
                    rec = {
                        "title": title,
                        "ticker": r_tk,
                        "date": (r.get("Video publish date") or "").strip(),
                        "dt": dt,
                        "views": views,
                        "ctr": round(ctr, 2),
                        "subs": subs,
                        "subs_per_1k": round((subs * 1000.0 / views), 2) if views > 0 else 0.0,
                        "duration_min": round(dur_m, 1),
                    }
                    rows_all.append(rec)
                    if dt and dt >= VIEW_SHIFT_DATE:
                        rows_post.append(rec)
        except Exception as e:
            log.warning("Title Lab CSV read error: %s", e)

    # Benchmarks (post-Aug-27 comparable era)
    post_views = sorted(r["views"] for r in rows_post if r["views"] > 0)
    post_ctrs = sorted(r["ctr"] for r in rows_post if r["ctr"] > 0)
    benchmarks = {
        "total_videos_analyzed": len(rows_all),
        "post_shift_videos": len(rows_post),
        "median_views": int(median(post_views)) if post_views else 12500,
        "p75_views": int(post_views[int(len(post_views) * 0.75)]) if post_views else 18300,
        "median_ctr": round(median(post_ctrs), 2) if post_ctrs else 6.36,
        "csv_loaded": csv_found,
        "csv_path": str(csv_path),
    }

    # Top post-Aug-27 winning titles (exclude tiny <500 view outliers)
    winners_sorted = sorted(rows_post, key=lambda r: r["views"], reverse=True)
    top_winners = [
        {k: v for k, v in r.items() if k != "dt"}
        for r in winners_sorted[:14]
    ]
    flops_sorted = sorted([r for r in rows_post if r["views"] > 500], key=lambda r: r["views"])
    bottom_flops = [
        {k: v for k, v in r.items() if k != "dt"}
        for r in flops_sorted[:7]
    ]

    # Exact historical stats & past titles for this specific ticker
    ticker_rows_post = [r for r in rows_post if tk_clean and (r["ticker"] == tk_clean or tk_clean in r["title"].upper())]
    ticker_rows_all = [r for r in rows_all if tk_clean and (r["ticker"] == tk_clean or tk_clean in r["title"].upper())]
    use_tk_rows = ticker_rows_post if ticker_rows_post else ticker_rows_all[:10]
    ticker_history: Dict[str, Any] = {
        "ticker": tk_clean,
        "post_shift_count": len(ticker_rows_post),
        "all_time_count": len(ticker_rows_all),
        "avg_views": int(round(mean([r["views"] for r in use_tk_rows]))) if use_tk_rows else 0,
        "avg_ctr": round(mean([r["ctr"] for r in use_tk_rows if r["ctr"] > 0]), 2) if any(r["ctr"] > 0 for r in use_tk_rows) else 0.0,
        "avg_subs_per_1k": round(mean([r["subs_per_1k"] for r in use_tk_rows]), 2) if use_tk_rows else 0.0,
        "top_titles": [
            {k: v for k, v in r.items() if k != "dt"}
            for r in sorted(use_tk_rows, key=lambda r: r["views"], reverse=True)[:6]
        ],
    }

    playbook_excerpt = ""
    if playbook_path.is_file():
        try:
            playbook_excerpt = playbook_path.read_text(encoding="utf-8")[:4200]
        except Exception:
            pass

    voice_excerpt = ""
    if voice_path.is_file():
        try:
            voice_excerpt = voice_path.read_text(encoding="utf-8")[:1600]
        except Exception:
            pass

    return {
        "ticker": tk_clean,
        "tier_info": tier_info,
        "benchmarks": benchmarks,
        "ticker_history": ticker_history,
        "top_winners": top_winners,
        "bottom_flops": bottom_flops,
        "playbook_loaded": bool(playbook_excerpt),
        "scorecard_loaded": scorecard_path.is_file(),
        "voice_loaded": bool(voice_excerpt),
        "playbook_excerpt": playbook_excerpt,
        "voice_excerpt": voice_excerpt,
    }


# ---------- Deterministic Playbook Rule Scorer (0-100) ----------

def _title_mentions_ticker(title: str, ticker: str) -> bool:
    tk = (ticker or "").strip().upper()
    if not tk or tk in TIER3_WRAPPERS:
        return False
    low = (title or "").lower()
    if re.search(rf"\b{re.escape(tk.lower())}\b", low):
        return True
    for alias in TICKER_ALIASES.get(tk, []):
        if re.search(rf"\b{re.escape(alias)}\b", low):
            return True
    return False


def _count_emphasis_caps(title: str, ticker: str = "") -> List[str]:
    tk = (ticker or "").strip().upper()
    words = re.findall(r"\b[A-Z]{2,}\b", title or "")
    out = []
    for w in words:
        if w == tk or w in _ACRONYM_SKIP:
            continue
        if len(w) >= 3 or w in ("NO", "UP"):
            out.append(w)
    return out


def _load_tevis_recent_approved_titles(
    exclude_topic: str = "",
    exclude_ticker: str = "",
    limit: int = 10,
) -> List[Dict[str, str]]:
    """Pull Tevis's recent published/scheduled titles across OTHER tickers so Title Lab learns his real voice without ticker/topic anchoring."""
    out: List[Dict[str, str]] = []
    seen: set = set()
    ex_low = (exclude_topic or "").strip().lower()
    ex_tk = (exclude_ticker or "").strip().upper()
    ex_words = re.findall(r"[a-z0-9']+", ex_low)
    ex_trigrams = {
        " ".join(ex_words[i:i + 3])
        for i in range(max(0, len(ex_words) - 2))
    }

    def _conflicts_with_exclude(ttl_low: str) -> bool:
        if not ex_low:
            return False
        if ex_low in ttl_low or ttl_low in ex_low:
            return True
        if ex_trigrams:
            t_words = re.findall(r"[a-z0-9']+", ttl_low)
            for i in range(max(0, len(t_words) - 2)):
                if " ".join(t_words[i:i + 3]) in ex_trigrams:
                    return True
        return False

    try:
        from cc_db import with_db
        with with_db() as conn:
            rows = conn.execute(
                "SELECT ticker, title, stage FROM producer_projects "
                "WHERE stage IN ('published', 'scheduled') AND TRIM(COALESCE(title, '')) != '' "
                "ORDER BY COALESCE(NULLIF(target_date, ''), updated_at) DESC LIMIT ?",
                (limit * 3,),
            ).fetchall()
            for r in rows:
                ttl = str(r["title"] or "").strip()
                tk = str(r["ticker"] or "").strip().upper()
                if len(ttl) < 18:
                    continue
                if ex_tk and tk == ex_tk:
                    continue
                if _conflicts_with_exclude(ttl.lower()):
                    continue
                key = ttl.lower()
                if key in seen:
                    continue
                seen.add(key)
                out.append({"ticker": tk, "title": ttl})
                if len(out) >= limit:
                    break
            if len(out) < limit:
                r2 = conn.execute(
                    "SELECT ticker, winner_title FROM title_races "
                    "WHERE TRIM(COALESCE(winner_title, '')) != '' ORDER BY created_at DESC LIMIT ?",
                    (limit * 2,),
                ).fetchall()
                for r in r2:
                    ttl = str(r["winner_title"] or "").strip()
                    tk = str(r["ticker"] or "").strip().upper()
                    if len(ttl) < 18 or ttl.lower() in seen:
                        continue
                    if ex_tk and tk == ex_tk:
                        continue
                    if _conflicts_with_exclude(ttl.lower()):
                        continue
                    seen.add(ttl.lower())
                    out.append({"ticker": tk, "title": ttl})
                    if len(out) >= limit:
                        break
    except Exception:
        pass
    return out


def score_title_against_playbook(
    title: str,
    ticker: str = "",
    tier_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Score any candidate YouTube title 0-100 against Tevis's real channel analytics playbook."""
    t = (title or "").strip()
    if not t:
        return {"score": 0, "grade": "D", "caps_words": [], "char_len": 0, "word_count": 0, "checks": []}

    word_count = len([w for w in re.split(r"\s+", t) if re.search(r"[A-Za-z0-9]", w)])

    ti = tier_info or classify_ticker_strategy(ticker)
    tk = ti.get("ticker") or (ticker or "").strip().upper()
    code = ti.get("strategy_code", "exploratory_hybrid")

    score = 68
    checks: List[Dict[str, str]] = []

    # 1. Ticker vs. Macro Strategy Alignment
    has_tk = _title_mentions_ticker(t, tk)
    has_macro = bool(_MACRO_WRAPPER_RE.search(t))
    has_skin = bool(_SKIN_RE.search(t))
    has_tension = bool(_TENSION_RE.search(t))

    if code in ("solo_ticker", "solo_ticker_catalyst"):
        if has_tk:
            score += 10
            checks.append({"label": f"Ticker Visible ({tk})", "status": "pass", "detail": f"Core/Validation ticker {tk} named cleanly"})
        else:
            score -= 10
            checks.append({"label": f"Missing {tk} Name", "status": "warn", "detail": f"{ti['tier']} performs stronger with {tk} visible"})
    elif code == "hide_ticker_wrapper":
        if not has_tk:
            score += 12
            checks.append({"label": "Wrapper Strategy (~3× Lift)", "status": "pass", "detail": f"Smartly wraps cold ticker {tk} into broader curiosity/macro frame"})
        else:
            score -= 18
            checks.append({"label": f"Cold Ticker Exposed ({tk})", "status": "fail", "detail": f"Analytics show {tk} drags CTR solo — wrap into Portfolio/Macro"})
    elif code == "conditional_megacap":
        if not has_tk and has_macro:
            score += 10
            checks.append({"label": "Macro Wrapper Fit", "status": "pass", "detail": f"Wraps mega-cap {tk} into broad market curiosity"})
        elif has_tk and (has_skin or has_tension):
            score += 10
            checks.append({"label": "Mega-Cap Gate Passed", "status": "pass", "detail": f"Solo {tk} backed by personal stake or systemic threat"})
        elif has_tk:
            score -= 8
            checks.append({"label": "Mega-Cap Gate Weak", "status": "warn", "detail": f"Solo {tk} needs personal $XXK stake or systemic threat to beat crowded feed"})
    else:  # macro_wrapper or exploratory
        if has_macro or has_tk:
            score += 6
            checks.append({"label": "Clear Frame", "status": "pass", "detail": "Matches channel topic positioning"})

    # 2. Open Loop / Tension Premise Question vs. Passive Advice Question
    if _PASSIVE_QUESTION_RE.search(t):
        score -= 22
        checks.append({"label": "Passive 'Buy?' Question (-41%)", "status": "fail", "detail": "Playbook bans passive advice questions like 'Should You Buy / Time To Buy?'"})
    elif "?" in t:
        # Tevis's signature tension-premise questions ("Nebius Dilution Panic MISGUIDED?!", "NBIS DILUTES Shareholders?! NOT GOOD", "WILL Nebius Dilute Again?")
        is_tension_premise = bool(_OPEN_QUESTION_RE.search(t)) or (has_tension and ("?!" in t or "..." in t or "…" in t or ":" in t or "!" in t))
        if is_tension_premise:
            score += 9
            checks.append({"label": "Premise Tension Loop (?!)", "status": "pass", "detail": "Sharp open-ended premise question creates intrigue without spoiling the answer"})
        else:
            score -= 8
            checks.append({"label": "Soft Question", "status": "warn", "detail": "Sharpen '?' with a bold emotional trigger (?!) or WILL/WHEN/HOW mechanism"})
    else:
        score += 9
        checks.append({"label": "Open Loop (+60%)", "status": "pass", "detail": "Declarative open loop creates strong scroll-stop curiosity"})

    # 2b. Penalize flat conclusion/answer spoilers ("... Panic Is Wrong" tells viewers what to think instead of opening a loop)
    if _PREACHY_SPOILER_RE.search(t) and "?" not in t:
        score -= 10
        checks.append({"label": "Spoils Conclusion", "status": "warn", "detail": "Don't give away the answer — flip into an open premise (?!) or withhold the topic for the thumbnail"})

    # 3. 1–3 Punchy ALL-CAPS Words (short 24-40ch punchy titles naturally use 1-2 CAPS; longer titles use 2-3)
    caps = _count_emphasis_caps(t, tk)
    n_caps = len(caps)
    if 2 <= n_caps <= 3:
        score += 10
        checks.append({"label": f"{n_caps} CAPS Words (+37%)", "status": "pass", "detail": f"Emphasis: {', '.join(caps)}"})
    elif n_caps == 1 and len(t) <= 44:
        score += 8
        checks.append({"label": f"1 Punchy CAPS ({caps[0]})", "status": "pass", "detail": "Short, tight title pops cleanly with 1 bold trigger word"})
    elif n_caps == 1:
        score += 3
        checks.append({"label": "1 CAPS Word", "status": "warn", "detail": f"Sweet spot on longer titles is 2–3 ALL-CAPS words (currently: {caps[0]})"})
    elif n_caps == 0:
        score -= 6
        checks.append({"label": "0 CAPS Emphasis", "status": "warn", "detail": "Add 1–3 strategic ALL-CAPS emphasis words for feed pop"})
    else:
        score -= 12
        checks.append({"label": f"{n_caps} CAPS Words (Too Many)", "status": "fail", "detail": "4+ ALL-CAPS words underperform by -52% — trim to 1–3"})

    # 4. Winning Mechanisms
    mechs: List[str] = []
    if _EXCLUSIVE_RE.search(t):
        mechs.append("Exclusive (+215%)")
    if _URGENCY_RE.search(t):
        mechs.append("Urgency/Date (+47%)")
    if has_skin:
        mechs.append("Skin-in-Game (8%+ CTR)")
    elif _FIRST_PERSON_RE.search(t):
        mechs.append("First-Person (+30%)")
    if has_tension:
        mechs.append("Tension/Threat")
    if re.search(r"\([^)]{2,28}\)", t):
        mechs.append("Parenthetical (+5%)")

    if mechs:
        score += min(12, 5 + 3 * len(mechs))
        checks.append({"label": " + ".join(mechs[:2]), "status": "pass", "detail": "Uses proven high-CTR channel mechanisms"})
    else:
        score -= 6
        checks.append({"label": "Low Hook Mechanism", "status": "warn", "detail": "Add urgency date, personal stake, or asymmetric tension"})

    # 5. Anti-Cheerleading + Generic AI Cliché + Stale Year Filters
    if _CHEERLEADING_RE.search(t):
        score -= 18
        checks.append({"label": "Bull Hype Drag (-27.5%)", "status": "fail", "detail": "Flip pure cheerleading into mispricing or personal capital"})

    cliche_m = _AI_CLICHE_RE.search(t)
    if cliche_m:
        score -= 18
        checks.append({"label": "Generic AI Cliché", "status": "fail", "detail": f"Avoid robotic YouTube cliché '{cliche_m.group(0)}' — use Tevis's grounded voice"})

    cur_year = datetime.now().year
    mentioned_years = [int(y) for y in re.findall(r"\b(202\d)\b", t)]
    stale_years = [y for y in mentioned_years if y < cur_year]
    if stale_years and not _HISTORICAL_YEAR_CTX_RE.search(t):
        score -= 25
        checks.append({"label": f"Stale Year ({stale_years[0]})", "status": "fail", "detail": f"Current year is {cur_year} — never cite {stale_years[0]} as current/future"})

    # 5b. Reward Tevis's signature 2-beat ellipsis/contrast twist rhythm & standalone suspense ellipsis
    if _TWIST_STRUCTURE_RE.search(t):
        score += 7
        checks.append({"label": "Tevis 2-Beat Twist", "status": "pass", "detail": "Matches Tevis's signature contrast pivot (... Until / But / Now / I BOUGHT)"})
    elif "..." in t or "…" in t:
        score += 4
        checks.append({"label": "Suspense Ellipsis (...)", "status": "pass", "detail": "Ellipsis is the #1 punctuation mark for creating an instant curiosity gap"})

    # 6. Mobile Feed Length (24–72 chars sweet spot) + Finance Word Count (6–9w sweet spot from 2027 outlier study)
    clen = len(t)
    if 24 <= clen <= 72:
        score += 5
        checks.append({"label": f"{clen} chars (Mobile OK)", "status": "pass", "detail": "Punchy mobile-safe length (24–72 chars — never pad short hooks!)"})
    elif 73 <= clen <= 84:
        score -= 3
        checks.append({"label": f"{clen} chars (Slightly Long)", "status": "warn", "detail": "Tighten <=72 chars so tail stays crisp on mobile"})
    else:
        score -= 10
        checks.append({"label": f"{clen} chars (Length Risk)", "status": "fail", "detail": "Ideal title length is 24–72 characters"})

    if 5 <= word_count <= 9:
        score += 3
        checks.append({"label": f"{word_count}w (Finance Sweet Spot)", "status": "pass", "detail": "2027 Finance outlier sweet spot is 6–9 words (fast scan, low friction)"})
    elif word_count >= 12:
        score -= 4
        checks.append({"label": f"{word_count}w (Wordy)", "status": "warn", "detail": "12+ words adds scan friction — aim for 6–9 words where possible"})

    score = max(15, min(100, int(round(score))))
    grade = "S" if score >= 90 else "A" if score >= 82 else "B" if score >= 72 else "C" if score >= 60 else "D"
    return {
        "score": score,
        "grade": grade,
        "caps_words": caps,
        "char_len": clen,
        "word_count": word_count,
        "mechanisms": mechs,
        "checks": checks,
    }


_HOOK_END_RE = re.compile(
    r"\b(?:without further ado|let'?s get into|let'?s jump right in|let'?s dive right in|let'?s break down)\b",
    re.I,
)


def _detect_ticker_from_texts(filename: str = "", hook: str = "", full_text: str = "") -> str:
    """Detect primary stock ticker from video filename, spoken hook, and transcript/script."""
    scores: Dict[str, int] = {}

    def _scan(txt: str, weight: int) -> None:
        low = (txt or "").lower()
        if not low:
            return
        for sym, aliases in TICKER_ALIASES.items():
            for a in aliases:
                if re.search(rf"\b{re.escape(a)}\b", low):
                    scores[sym] = scores.get(sym, 0) + weight
                    break

    _scan(Path(filename or "").stem.replace("_", " ").replace("-", " "), 8)
    _scan(hook, 5)
    _scan((full_text or "")[:2500], 2)
    if not scores:
        return "MACRO"
    return max(scores.items(), key=lambda kv: kv[1])[0]


def extract_roughcut_video_brief(job: Dict[str, Any]) -> Dict[str, Any]:
    """Extract ticker, clean topic, spoken Opening Hook, full-video narrative arc, and runtime from a Rough Cut job."""
    fname = (job.get("video_filename") or Path(job.get("video_path") or "").name or "Rough Cut Video").strip()
    script_text = (job.get("script_text") or "").strip()

    units: List[Dict[str, Any]] = []
    try:
        analysis = json.loads(job.get("analysis_json") or "{}")
        units = analysis.get("units") or []
    except Exception:
        units = []

    kept_dur = 0.0
    try:
        tl = json.loads(job.get("timeline_json") or "{}")
        kept_dur = float(tl.get("kept_duration") or 0.0)
    except Exception:
        kept_dur = 0.0

    kept = [u for u in units if u.get("keep") and (u.get("text") or "").strip()]
    if kept and kept_dur <= 0.0:
        kept_dur = sum(max(0.0, float(u.get("end", 0)) - float(u.get("start", 0))) for u in kept)

    # 1. Extract spoken Opening Hook (up to signature transition phrase OR ~55s / ~140 words of kept speech)
    hook_parts: List[str] = []
    hook_dur = 0.0
    for u in kept:
        txt = (u.get("text") or "").strip()
        hook_parts.append(txt)
        hook_dur += max(0.0, float(u.get("end", 0)) - float(u.get("start", 0)))
        if _HOOK_END_RE.search(txt) and len(" ".join(hook_parts).split()) >= 8:
            break
        if hook_dur >= 55.0 or len(" ".join(hook_parts).split()) >= 145:
            break
    hook_spoken = re.sub(r"\s+", " ", " ".join(hook_parts)).strip()

    # Fallback hook from clean script if Rough Cut transcript is empty
    if not hook_spoken and script_text:
        paras = [p.strip() for p in re.split(r"\n\s*\n", script_text) if p.strip()]
        hook_spoken = " ".join(paras[:2])[:750]

    # 2. Build full-video narrative arc (Opening Hook + Middle Core Analysis + Closing Verdict)
    full_spoken = re.sub(r"\s+", " ", " ".join((u.get("text") or "").strip() for u in kept)).strip()
    base_body = script_text if len(script_text) >= 400 else full_spoken
    body_clean = re.sub(r"\s+", " ", base_body).strip()
    if len(body_clean) > 4200:
        # Preserve opening, middle core math/catalysts, AND closing conclusion so LLMs see the full payoff!
        mid_start = max(0, (len(body_clean) // 2) - 900)
        script_arc = (
            "[OPENING & THESIS]\n" + body_clean[:1400]
            + "\n\n[MIDDLE CORE ANALYSIS & NUMBERS]\n" + body_clean[mid_start : mid_start + 1600]
            + "\n\n[CLOSING VERDICT & TAKEAWAY]\n" + body_clean[-1200:]
        )
    else:
        script_arc = body_clean

    # 3. Auto-detect Ticker & build clean readable topic headline from the opening hook
    ticker = _detect_ticker_from_texts(fname, hook_spoken, base_body)
    first_sentences = re.split(r"(?<=[.!?])\s+", hook_spoken)
    topic_from_hook = " ".join(first_sentences[:2]).strip()
    if len(topic_from_hook) > 150:
        topic_from_hook = topic_from_hook[:147].rsplit(" ", 1)[0] + "…"
    topic = topic_from_hook or Path(fname).stem

    hook_preview = (hook_spoken[:118].rsplit(" ", 1)[0] + "…") if len(hook_spoken) > 120 else hook_spoken
    tier_info = classify_ticker_strategy(ticker)

    return {
        "id": job.get("id") or "",
        "filename": fname,
        "ticker": ticker,
        "tier": tier_info["tier"],
        "strategy_code": tier_info["strategy_code"],
        "topic": topic,
        "hook_excerpt": hook_spoken[:1100],
        "hook_preview": hook_preview,
        "script_excerpt": script_arc,
        "runtime_min": round(kept_dur / 60.0, 1) if kept_dur > 0 else 0.0,
        "kept_units": len(kept),
        "has_script": bool(script_text),
        "status": job.get("status") or "ready",
        "created_at": job.get("created_at") or "",
    }


# ---------- Anti-Anchoring & Analytics-Fed Prompt Builder ----------

_DRAFT_TITLE_CLICHE_RE = re.compile(
    r"(?:\.{3}|…|\?!|\bhere'?s\s+(?:why|the\s+catch)\b|\bbut\s+there'?s\s+a\s+catch\b|"
    r"\bjust\s+(?:revealed|dropped|announced|collapsed|exploded|warned)\b|"
    r"\bwatch\s+before\b|\bdid\s+we\s+miss\b|\bbefore\s+it'?s\s+too\s+late\b|"
    r"\bthe\s+truth\s+about\b|\bwhat\s+nobody\b|\bwhy\s+i\s+just\b)",
    re.I,
)
_TRAILING_TICKER_PAREN_RE = re.compile(r"\([A-Z]{2,5}(?:\s+Stock)?\)\s*$")


def _looks_like_draft_title(text: str, ticker: str = "") -> bool:
    """Detect whether a string looks like a pre-written YouTube title that would anchor/bias LLMs."""
    s = (text or "").strip()
    if not s:
        return False
    if _DRAFT_TITLE_CLICHE_RE.search(s):
        return True
    if _TRAILING_TICKER_PAREN_RE.search(s):
        return True
    if "!" in s or "?" in s:
        return True
    if len(_count_emphasis_caps(s, ticker)) >= 2:
        return True
    return False


def _clean_expanded_philosophy_text(raw_text: str, exclude_topic: str = "") -> str:
    """Prepare an expanded philosophy doc for LLM prompt injection: strip maintenance/changelog meta-tail
    (keeping Sections 1-9 + Section 11 Final Compact Checklist) and prevent accidental draft-title echo."""
    txt = (raw_text or "").strip()
    if not txt:
        return ""
    # Strip Section 10 (maintenance/evidence template) while preserving Section 11 (Final compact checklist)
    m10 = re.search(r"(?m)^##\s+10\.\s+Evidence", txt)
    m11 = re.search(r"(?m)^##\s+11\.\s+Final", txt)
    if m10 and m11 and m11.start() > m10.start():
        txt = txt[:m10.start()].rstrip() + "\n\n" + txt[m11.start():]
    # Strip trailing Change log
    m_log = re.search(r"(?m)^##\s+Change\s+log\b", txt, re.I)
    if m_log:
        txt = txt[:m_log.start()].rstrip()

    # Anti-anchoring guard: if a caller passes a draft title as topic, filter any matching example line
    ex_low = (exclude_topic or "").strip().lower()
    if ex_low and len(ex_low) >= 12:
        ex_words = re.findall(r"[a-z0-9']+", ex_low)
        ex_trigrams = {" ".join(ex_words[i:i + 3]) for i in range(max(0, len(ex_words) - 2))}
        if ex_trigrams:
            kept_lines = []
            for ln in txt.splitlines():
                lw = re.findall(r"[a-z0-9']+", ln.lower())
                hit = any(" ".join(lw[i:i + 3]) in ex_trigrams for i in range(max(0, len(lw) - 2)))
                if not hit:
                    kept_lines.append(ln)
            txt = "\n".join(kept_lines)
    return txt.strip()


def list_title_philosophies() -> List[Dict[str, Any]]:
    """Auto-discover available Tevis Title Philosophy documents in NeonProject/samples and brand_engine."""
    nd = _neon_dir()
    items: List[Dict[str, Any]] = []
    seen_ids: set = set()

    # 1. Discover versioned expanded playbooks (samples/ and brand_engine/), newest version first
    candidates: List[Path] = []
    for sub in ("samples", "brand_engine"):
        d = nd / sub
        if d.is_dir():
            for p in sorted(d.glob("Tevis_Title_Philosophy_v*.md"), reverse=True):
                if p.is_file():
                    candidates.append(p)
    for p in candidates:
        stem = p.stem
        vm = re.search(r"v(\d+)(?:[_\.](\d+))?", stem, re.I)
        ver_tag = f"v{vm.group(1)}.{vm.group(2) or '0'}" if vm else "v1.0"
        pid = f"expanded_{ver_tag.replace('.', '_')}"
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        try:
            raw = p.read_text(encoding="utf-8", errors="ignore")
            wc = len(raw.split())
        except Exception:
            wc = 0
        items.append({
            "id": pid,
            "mode": "expanded",
            "label": f"Expanded Playbook {ver_tag}",
            "short_label": f"Playbook {ver_tag}",
            "description": f"Full editorial decision system (~{wc:,} words: Fear×Greed, Tier 1–3 rules, Curiosity-Gap & Archetype libraries, Tannor examples)",
            "word_count": wc,
            "path": str(p),
            "is_default": len(items) == 0,
        })

    # 2. Always include our pared-down Concise Philosophy + Channel Playbook option
    concise_path = nd / "brand_engine" / "Tevis_Title_Philosophy.md"
    concise_wc = 0
    if concise_path.is_file():
        try:
            concise_wc = len(concise_path.read_text(encoding="utf-8", errors="ignore").split())
        except Exception:
            concise_wc = 0
    items.append({
        "id": "concise",
        "mode": "concise",
        "label": "Concise Philosophy (Pared Down)",
        "short_label": "Concise",
        "description": f"Compact 4-angle open-loop philosophy (~{concise_wc or 450:,} words) + channel analytics rules",
        "word_count": concise_wc or 450,
        "path": str(concise_path) if concise_path.is_file() else "",
        "is_default": len(items) == 0,
    })
    return items


def get_default_title_philosophy_id() -> str:
    items = list_title_philosophies()
    for it in items:
        if it.get("is_default"):
            return it["id"]
    return items[0]["id"] if items else "concise"


def _resolve_title_philosophy(philosophy_id: str = "") -> Dict[str, Any]:
    items = list_title_philosophies()
    req = (philosophy_id or "").strip()
    if req:
        for it in items:
            if it["id"] == req:
                return it
    # Default: Expanded Playbook v1.0 if present, else Concise
    for it in items:
        if it.get("is_default"):
            return it
    return items[0] if items else {
        "id": "concise",
        "mode": "concise",
        "label": "Concise Philosophy (Pared Down)",
        "short_label": "Concise",
        "path": "",
    }


def build_title_race_prompt(
    topic: str,
    ticker: str = "",
    script_excerpt: str = "",
    angle_hint: str = "",
    analytics_ctx: Optional[Dict[str, Any]] = None,
    count: int = 5,
    hook_excerpt: str = "",
    runtime_min: float = 0.0,
    philosophy_id: str = "",
) -> str:
    """Build the unified, anti-anchoring prompt sent identically to every LLM contender."""
    ctx = analytics_ctx or load_title_analytics_context(ticker=ticker, topic=f"{topic} {hook_excerpt[:300]}")
    ti = ctx["tier_info"]
    bm = ctx["benchmarks"]
    th = ctx["ticker_history"]
    phil = _resolve_title_philosophy(philosophy_id)

    winners_lines = "\n".join(
        f"  - \"{r['title']}\" ({r['ticker']} · {r['views']:,} views · {r['ctr']:.2f}% CTR)"
        for r in (ctx.get("top_winners") or [])[:6]
    )
    flops_lines = "\n".join(
        f"  - \"{r['title']}\" ({r['ticker']} · {r['views']:,} views · {r['ctr']:.2f}% CTR)"
        for r in (ctx.get("bottom_flops") or [])[:4]
    )
    tk_lines = ""
    if th.get("top_titles"):
        tk_lines = (
            f"\nPAST CHANNEL PERFORMANCE FOR {th['ticker']} ({th['all_time_count']} historical videos, "
            f"avg {th['avg_views']:,} views, {th['avg_ctr']:.2f}% CTR, {th['avg_subs_per_1k']:.2f} subs/1k — "
            f"audience baseline only; DO NOT reuse or copy these old titles):\n"
            + "\n".join(
                f"  - \"{r['title']}\" ({r['views']:,} views · {r['ctr']:.2f}% CTR)"
                for r in th["top_titles"][:4]
            )
        )
    else:
        tk_lines = f"\nPAST CHANNEL PERFORMANCE FOR {ti['ticker']}: New/untested standalone ticker on channel — lean heavily on proven winning structures & macro curiosity framing."

    hook_clean = (hook_excerpt or "").strip()
    script_clean = (script_excerpt or "").strip()
    has_video_context = len(hook_clean) >= 80 or len(script_clean) >= 160

    # Anti-anchoring guard: NEVER inject a pre-written draft YouTube title (or duplicated opening hook)
    # as "Topic / Core Thesis" when the real spoken hook & script are attached.
    topic_clean = (topic or "").strip()
    topic_line = ""
    if topic_clean and topic_clean.upper() != (ti["ticker"] or "").upper():
        is_draft = _looks_like_draft_title(topic_clean, ti["ticker"])
        is_hook_dup = bool(hook_clean) and (topic_clean.rstrip("….").lower() in hook_clean.lower())
        if has_video_context and (is_draft or is_hook_dup):
            topic_line = ""
        elif is_draft:
            topic_line = f"- Working Note (DO NOT reuse or paraphrase this wording — write 100% original titles): {topic_clean}\n"
        else:
            topic_line = f"- Subject Note (neutral context only — NOT a draft title; invent original titles from scratch): {topic_clean}\n"

    hook_block = ""
    if hook_clean:
        hook_block = f"\nEXACT SPOKEN OPENING HOOK (FIRST ~60s FROM TEVIS'S EDITED VIDEO — YOUR TITLE MUST PAY OFF THIS EXACT HOOK):\n\"{hook_clean[:1200]}\"\n"

    script_block = ""
    if script_clean:
        script_block = f"\nFULL VIDEO SCRIPT / EDITED CUT CONTEXT (OPENING · MIDDLE ANALYSIS · CLOSING VERDICT):\n{script_clean[:4400]}\n"

    angle_block = f"\nEXTRA CREATIVE DIRECTION FROM TEVIS:\n{angle_hint.strip()}\n" if (angle_hint or "").strip() else ""
    runtime_line = f"- Edited Video Runtime: {runtime_min:.1f} min\n" if runtime_min and runtime_min > 0 else ""

    now_dt = datetime.now()
    today_label = now_dt.strftime("%B %d, %Y")
    cur_year = now_dt.year
    next_year = cur_year + 1

    # Mode B: Expanded Playbook v1.0+ — let Tevis's full decision system govern cleanly without conflicting rules!
    if phil.get("mode") == "expanded" and phil.get("path") and os.path.isfile(phil["path"]):
        try:
            raw_doc = Path(phil["path"]).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            raw_doc = ""
        cleaned_doc = _clean_expanded_philosophy_text(raw_doc, exclude_topic=topic_clean)
        if cleaned_doc:
            return f"""You are the Head YouTube Packaging Strategist for "Fundamentals of Investing" (hosted by Tevis, @FunOfInvesting).

TODAY'S DATE: {today_label} (Current Year = {cur_year}; Next Year = {next_year}). STRICTLY NEVER write stale years like {cur_year - 1} unless explicitly referencing a past event!

ORIGINAL ANGLES ONLY (ZERO ANCHORING): Derive every title directly from the real facts, tension, numbers, risks, or catalyst inside Tevis's Opening Hook & Edited Script below. Follow Tevis's complete governing Title Philosophy Playbook below faithfully as your sole editorial rulebook.

VIDEO BRIEF (PULLED FROM TEVIS'S EDITED VIDEO):
- Primary Ticker / Category: {ti['ticker']}
{topic_line}{runtime_line}{angle_block}{hook_block}{script_block}
========================================================================
GOVERNING EDITORIAL PLAYBOOK — {phil['label'].upper()}
========================================================================
{cleaned_doc}
========================================================================

TASK & OUTPUT FORMAT:
Generate {count} genuinely distinct YouTube title + thumbnail packages for THIS specific video by applying Step A through Step D of the Playbook above (different stories/angles across the four required angle families + fear/greed lenses, NEVER wording permutations).
- Include at least ONE **Contradiction Hook** angle where it fits the facts (pair an extreme positive/milestone with an unexpected negative/twist so the viewer instantly asks "Wait, why?!", e.g. "[Company] Just Landed a $20B Backlog — So Why Won't Institutions Buy It?").
- **2027 Outlier Benchmarks (105,509-video study):** Finance titles peak at **6–9 words**; **first-person protagonist** angles ("I Read...", "Why I'm...", "My Plan...") earn **+30% median views**; **ellipsis (`...`)** is the only punctuation mark linked to higher views; and **thumbnail_hook** must NEVER repeat words from the title (+25% lift; prefer 1–2 punchy declarative words over questions).
- Keep titles punchy & mobile-safe (aim <= 50 characters whenever possible so mobile feeds never truncate the twist).
- Mark `"recommended": true` on ONLY your single strongest #1 lead pick (and `"recommended": false` on the other options), and place your #1 recommended title first in the array.
- Return ONLY valid JSON matching this exact structure (no markdown fences, no commentary outside JSON):
{{
  "strategy_note": "1-2 sentences identifying the real story/stakes (Step A), which curiosity gap & fear/greed lens you prioritized, and why your #1 pick wins",
  "titles": [
    {{
      "title": "Exact YouTube title following the Playbook above",
      "thumbnail_hook": "2-4 WORD COMPLEMENTARY THUMBNAIL MESSAGE",
      "angle_type": "open_split | sentiment_premise | mechanism_loop | personal_stake | raw_fear | greed_opportunity",
      "mechanism": "Short tag naming the curiosity gap & archetype used (e.g. Ambiguous Split · Fear Lens)",
      "why_tevis": "1-sentence rationale on what is withheld, how Title + Thumbnail work as one story, and why this pays off the video hook",
      "recommended": true
    }}
  ]
}}"""

    recent_approved = _load_tevis_recent_approved_titles(
        exclude_topic=topic_clean,
        exclude_ticker=ti.get("ticker") or "",
        limit=6,
    )
    recent_approved_block = ""
    if recent_approved:
        ra_lines = "\n".join(f"  - [{r['ticker']}] \"{r['title']}\"" for r in recent_approved)
        recent_approved_block = (
            "\nTEVIS'S RECENT REAL PUBLISHED TITLES (LIVE TASTE CALIBRATION — MATCH THIS EXACT VOICE, CADENCE & SHARPNESS):\n"
            f"{ra_lines}\n"
            "NOTICE TEVIS'S REAL SIGNATURE DNA ABOVE:\n"
            "  • 2-Beat Tension Twist (`[Shock / Catalyst / Panic]... [Sharp Contrarian Twist / Math / Personal Stake]`) — punchy contrast pivot instead of flat news headlines.\n"
            "  • Direct, human, investor-to-investor tone (never Wall Street pundit essays, never generic YouTube clickbait).\n"
            "  • Clean parenthetical ticker/scope tail when helpful, e.g. `(NBIS)`, `(MU Stock)`, `(10 Predictions)`.\n"
        )

    return f"""You are the Head YouTube Packaging Strategist for "Fundamentals of Investing" (hosted by Tevis, @FunOfInvesting — a grounded, institutional-yet-conversational stock & AI investing channel).

TODAY'S DATE: {today_label} (Current Year = {cur_year}; Next Year = {next_year}). STRICTLY NEVER write stale years like {cur_year - 1} unless explicitly referencing a past event!

Generate {count} genuinely original, high-CTR YouTube titles that sound 100% like TEVIS (matching the cadence and sharpness of his real recent published titles below), come directly from the actual facts & tension inside this video's spoken hook and script, and respect the channel analytics below.

VIDEO BRIEF (PULLED FROM TEVIS'S EDITED VIDEO):
- Primary Ticker / Category: {ti['ticker']}
{topic_line}{runtime_line}{angle_block}{hook_block}{script_block}{recent_approved_block}
COMPREHENSIVE CHANNEL ANALYTICS INTELLIGENCE ({bm['total_videos_analyzed']:,} LONG-FORM UPLOADS ANALYZED):
- Detected Growth Tier: {ti['tier']}
- MANDATORY TICKER vs. MACRO WRAPPER RULE: {ti['headline_rule']}
- Strategic Rationale: {ti['guidance']}
- Post-Aug-27 Comparable Benchmarks: Median {bm['median_views']:,} views · P75 {bm['p75_views']:,} views · Median CTR {bm['median_ctr']}%
- Empirical Channel A/B Lift Findings (Audience Data — NOT Templates to Copy):
  • Declarative Open Loop vs. Question (?): +59.6% median views lift (12,868 vs 8,061)
  • 2–3 Punchy ALL-CAPS Words vs. 0–1 or 4+: +25.6% to +52% median lift (13,010 vs 10,361)
  • Urgency / Calendar Trigger ("Watch Before Tuesday", "BEFORE {next_year}"): +47% lift (7.13% CTR)
  • Personal Skin-in-the-Game ("I'm BUYING...", "I TRIMMED...", "I BOUGHT MORE"): 7.94%–8.65% CTR
  • Cold Ticker (Tier 5: META, RDDT, AVGO, UBER, etc.) wrapped in Broad Macro/Portfolio frame vs. Solo Ticker: ~3.0x views & CTR lift (e.g. META 4.6k solo -> 13.8k & 15.6% CTR wrapped)
  • Passive "Should You Buy / Time To Buy?" Questions: -41% median drag (4.94% CTR) — BANNED
  • Pure Bullish Cheerleading ("IS BACK", "Fires BACK", "Price Target"): -27.5% median drag — BANNED
{tk_lines}

TEVIS'S CORE TITLE PHILOSOPHY (HOW TEVIS ACTUALLY THINKS — FOLLOW THIS PROCESS!):
- **OPEN THE LOOP — NEVER GIVE AWAY THE ANSWER:** The #1 goal is to pose a tension-filled premise or create intrigue — NEVER tell the viewer what to think or spoil your verdict in the title!
  • ❌ BAD (spoils conclusion / tells them what to think): "[Company] Needs $45B... But Dilution Panic Is Wrong"
  • ✓ BETTER (poses the premise as a tension question): "[Company] Dilution Panic MISGUIDED?!"
  • ★ BEST (splits the story across Title + Thumbnail — withhold the specific catalyst from the title so the Thumbnail completes the story!):
      Title: "[Company] Investors Are WRONG..."  |  Thumbnail: "DILUTION FEARS"
- **SHORT & TIGHT BEATS WORDY (6–9 WORDS / 24–55 CHARS SWEET SPOT):** Strip out every filler word the thumbnail can carry instead! Never pad a killer 28–42 character hook with extra explanation.
- **2027 OUTLIER SIGNALS:** Include at least one grounded **first-person protagonist** option ("I Read...", "Why I'm...", "My Plan...") where truthful (+30% median views), use **ellipsis (`...`)** cleanly for suspense gaps, and ensure `thumbnail_hook` adds 1–2 NEW declarative words that never repeat the title (+25% lift).
- **POSE SHARP PREMISE QUESTIONS — NOT PASSIVE ADVICE:**
  • BANNED passive advice questions: "Should You Buy X?", "Is It Time To Buy?"
  • ENCOURAGED tension/mechanism questions: `?!` premise challenges ("... MISGUIDED?!", "... NOT GOOD"), and open-ended `WILL` / `WHEN` / `HOW` / `WHY` curiosity loops ("WILL [Co] ... Again...", "HOW [Co] Funds $XXB...", "WHEN Does [Catalyst] Hit?").

STRICT PACKAGING REQUIREMENTS (BUILD ACROSS TEVIS'S EXACT 4 STRATEGIC ANGLES):
1. SOUND LIKE TEVIS (ZERO GENERIC AI CLICKBAIT): Crisp, tight, intriguing, human investor voice. STRICTLY BANNED robotic phrases: "You CANNOT Ignore", "Wall Street MISSES", "Massive Reality CHECK", "The REAL Reason", "What Nobody Is Talking About", "What Investors Need to Know", "Game Changer", "Everything Changes", "Buckle Up".
2. ORIGINAL ANGLES ONLY (ZERO ANCHORING) — GROUNDED IN THIS VIDEO'S EXACT HOOK & NUMBERS: Derive every title directly from the real catalyst, numbers, panic, mispricing, or personal move inside Tevis's Opening Hook & Edited Script above. NEVER copy or recycle old video topics — invent fresh angles for THIS video.
3. COVER ALL 4 OF TEVIS'S MENTAL ANGLES ACROSS THE {count} OPTIONS (ONE SHARP OPTION PER ANGLE):
   - **Angle A — Open-Ended Title + Thumbnail Story Split (Ambiguity = Clicks):** Ultra-tight 24–45 char title that withholds the specific catalyst/topic (e.g. "[Company] Investors Are WRONG..." or "[Company] Just Changed EVERYTHING...") paired with a `thumbnail_hook` that reveals the missing half (e.g. "DILUTION FEARS" or "$45B MATH").
   - **Bonus Angle — Contradiction Twist (Instant "Wait, Why?!" Open Loop):** Pair a strong positive/milestone with an unexpected negative or refusal (e.g. "[Company] Hit Record Revenue — So Why Is Wall Street Selling?" or "The Cheapest AI Stock on Earth — Nobody Will Touch It"). Aim <= 50 characters so mobile never truncates the twist!
   - **Angle B — Investor Sentiment / Premise Challenge (`?!`):** Challenge the crowd's reaction with a strong emotional word + `?!` — posing the question instead of giving away the answer (e.g. "[Company] [Fear] MISGUIDED?!").
   - **Angle C — Forward Mechanism / Timeline (`WILL` / `WHEN` / `HOW` / `WHY`):** Open a clean curiosity loop around what happens next, when it hits, how it works, or what to watch out for (e.g. "WILL [Company] ... Again...", "HOW [Company] Actually ...").
   - **Angle D — Personal Action / Skin-in-the-Game:** First-person investor play ("What I'M Doing With My [Ticker] WHEN...", "I'm BUYING This ... BEFORE {next_year}").
   - **Angle E — Raw News + Fear Callout:** Punchy news/fear headline with visceral reaction (e.g. "[Ticker] [SHOCK EVENT]?! NOT GOOD").
4. OBEY THE TIER RULE: Respect the Ticker-in-Title vs. Macro Wrapper rule above (Tier 1/2 lead with company/ticker; Tier 5 hide ticker into curiosity/macro wrapper; Tier 4 require personal stake or systemic threat + give Macro wrapper options).
5. PUNCHY EMPHASIS (1–3 ALL-CAPS WORDS): Capitalize 1–2 bold trigger words on short titles (24–44 chars) or 2–3 on longer titles (45–70 chars), excluding ticker symbols. Never 4+. Zero passive "Should You Buy?" questions.
6. COMPLEMENTARY THUMBNAIL HOOK (TWO HALVES OF ONE STORY): Pair every title with a 2–4 word `thumbnail_hook` that completes the title's open loop (especially on Angle A where the title intentionally withholds the topic!) and NEVER contradicts the title's stance.
7. YOUR OWN AUTHENTIC #1 PICK: Pick the single sharpest, most intriguing title that opens a curiosity loop Tevis himself would publish right now (NOT a flat answer-spoiling summary!).

VOICE & TONE REFERENCE ONLY — PAST CHANNEL WINNERS (DO NOT copy, remix, or reuse these phrasing templates):
{winners_lines}

PATTERNS TO AVOID — PAST UNDERPERFORMERS:
{flops_lines}

IMPORTANT: Mark `"recommended": true` on ONLY your single strongest #1 lead pick (and `"recommended": false` on the other options), and place your #1 recommended title first in the array. Return ONLY valid JSON matching this exact structure (no markdown fences, no commentary outside JSON):
{{
  "strategy_note": "1-sentence explanation of why you chose ticker-forward vs macro wrapper and which specific hook from the script you prioritized",
  "titles": [
    {{
      "title": "Exact YouTube title (24-62 chars — short, tight & punchy; 1-3 ALL-CAPS trigger words)",
      "thumbnail_hook": "2-4 WORD HOOK",
      "angle_type": "ticker_direct | macro_wrapper | personal_stake | urgency_tension | contrarian",
      "mechanism": "Short tag e.g. Declarative Tension + Parenthetical",
      "why_tevis": "1-sentence rationale on why this specific angle stops the scroll for Tevis's audience and pays off this video's hook",
      "recommended": true
    }}
  ]
}}"""


# ---------- Contender Detection & Execution (Gemini/Neon, Claude, ChatGPT/OpenAI) ----------

def _find_cli_bin(name: str, extra_candidates: Optional[List[str]] = None) -> Optional[str]:
    cands = list(extra_candidates or [])
    cands.extend([
        str(Path.home() / ".local" / "bin" / name),
        f"/opt/homebrew/bin/{name}",
        f"/usr/local/bin/{name}",
    ])
    nvm_root = Path.home() / ".nvm" / "versions" / "node"
    if nvm_root.is_dir():
        for v in sorted(nvm_root.iterdir(), key=lambda p: p.name, reverse=True):
            cands.append(str(v / "bin" / name))
    found = shutil.which(name)
    if found:
        cands.insert(0, found)
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def _get_provider_keys(cfg: Dict[str, Any]) -> Dict[str, str]:
    gemini_key = (
        (cfg.get("title_lab_gemini_api_key") or "").strip()
        or (cfg.get("motion_director_api_key") or "").strip()
        or ((cfg.get("llm_editor_api_key") or "").strip() if (cfg.get("llm_editor_provider") or "").lower() == "gemini" else "")
    )
    anthropic_key = (
        (cfg.get("title_lab_anthropic_api_key") or "").strip()
        or ((cfg.get("motion_director_api_key") or "").strip() if (cfg.get("motion_director_provider") or "").lower() == "anthropic" else "")
        or ((cfg.get("llm_editor_api_key") or "").strip() if (cfg.get("llm_editor_provider") or "").lower() == "anthropic" else "")
    )
    openai_key = (
        (cfg.get("title_lab_openai_api_key") or "").strip()
        or ((cfg.get("motion_director_api_key") or "").strip() if (cfg.get("motion_director_provider") or "").lower() == "openai" else "")
        or ((cfg.get("llm_editor_api_key") or "").strip() if (cfg.get("llm_editor_provider") or "").lower() == "openai" else "")
    )
    return {"gemini": gemini_key, "claude": anthropic_key, "openai": openai_key}


def _cli_env(bin_path: str = "") -> Dict[str, str]:
    """Build a GUI-safe PATH so Node-based CLIs (Codex) and user CLIs (Claude/agy) always use their own runtime."""
    env = os.environ.copy()
    front: List[str] = []
    if bin_path:
        parent = str(Path(bin_path).resolve().parent)
        if parent:
            front.append(parent)
        raw_parent = str(Path(bin_path).parent)
        if raw_parent and raw_parent not in front:
            front.append(raw_parent)
    for d in (str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", "/usr/local/bin"):
        if os.path.isdir(d) and d not in front:
            front.append(d)
    cur = env.get("PATH", "")
    env["PATH"] = ":".join(front + ([cur] if cur else []))
    return env


def _is_claude_cli_logged_in(claude_bin: str) -> bool:
    """Fast local auth check via `claude auth status` (returns False if not logged in)."""
    try:
        res = subprocess.run([claude_bin, "auth", "status"], env=_cli_env(claude_bin), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
        obj = _extract_json_obj(res.stdout or "")
        if isinstance(obj, dict):
            return bool(obj.get("loggedIn"))
    except Exception:
        pass
    return False


def _is_codex_cli_logged_in(codex_bin: str) -> bool:
    """Check if OpenAI Codex CLI has saved auth credentials."""
    if (Path.home() / ".codex" / "auth.json").is_file():
        return True
    try:
        res = subprocess.run([codex_bin, "login", "status"], env=_cli_env(codex_bin), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
        out = f"{res.stdout} {res.stderr}".lower()
        return res.returncode == 0 and ("logged in" in out or "authenticated" in out)
    except Exception:
        return False


def get_contender_statuses() -> List[Dict[str, Any]]:
    """Inspect live readiness for all 3 Title Lab contenders (Claude, Gemini/Neon, ChatGPT/OpenAI)."""
    cfg = load_config()
    keys = _get_provider_keys(cfg)
    agy_bin = _find_cli_bin("agy", [cfg.get("agy_bin") or ""])
    claude_bin = _find_cli_bin("claude")
    codex_bin = _find_cli_bin("codex")

    # 1. Claude
    if keys["claude"]:
        cla_status = {"id": "claude", "name": "Claude", "ready": True, "mode": "api", "detail": f"Anthropic API ({current_claude(cfg.get('title_lab_claude_model'))})", "badge": "Connected · API", "auth_action": ""}
    elif claude_bin:
        if _is_claude_cli_logged_in(claude_bin):
            cla_status = {"id": "claude", "name": "Claude", "ready": True, "mode": "cli", "detail": "Uses your Claude plan, no extra cost", "badge": "Connected", "auth_action": ""}
        else:
            cla_status = {"id": "claude", "name": "Claude", "ready": False, "mode": "cli_needs_login", "detail": "Sign in once with your Claude plan, or add a key", "badge": "Sign in needed", "auth_action": "claude_login"}
    else:
        cla_status = {"id": "claude", "name": "Claude", "ready": False, "mode": "none", "detail": "Sign in with your Claude plan, or add a key", "badge": "Not connected", "auth_action": "claude_login"}

    # 2. Gemini / Neon
    if keys["gemini"]:
        gem_status = {"id": "gemini", "name": "Gemini", "ready": True, "mode": "api", "detail": f"Gemini API ({cfg.get('title_lab_gemini_model') or 'gemini-3.5-flash'})", "badge": "Connected · API", "auth_action": ""}
    elif agy_bin:
        gem_status = {"id": "gemini", "name": "Gemini", "ready": True, "mode": "cli", "detail": "Uses the Antigravity app, no extra cost", "badge": "Connected", "auth_action": ""}
    else:
        gem_status = {"id": "gemini", "name": "Gemini", "ready": False, "mode": "none", "detail": "Add Gemini API key or install agy CLI", "badge": "Not connected", "auth_action": ""}

    # 3. ChatGPT / OpenAI
    if keys["openai"]:
        oai_status = {"id": "openai", "name": "ChatGPT", "ready": True, "mode": "api", "detail": f"OpenAI API ({cfg.get('title_lab_openai_model') or 'gpt-4.1'})", "badge": "Connected · API", "auth_action": ""}
    elif codex_bin:
        if _is_codex_cli_logged_in(codex_bin):
            oai_status = {"id": "openai", "name": "ChatGPT", "ready": True, "mode": "cli", "detail": "Uses your ChatGPT plan, no extra cost", "badge": "Connected", "auth_action": ""}
        else:
            oai_status = {"id": "openai", "name": "ChatGPT", "ready": False, "mode": "cli_needs_login", "detail": "Sign in once with your ChatGPT plan, or add a key", "badge": "Sign in needed", "auth_action": "codex_login"}
    else:
        oai_status = {"id": "openai", "name": "ChatGPT", "ready": False, "mode": "none", "detail": "Sign in with your ChatGPT plan, or add a key", "badge": "Not connected", "auth_action": "openai_setup"}

    return [cla_status, gem_status, oai_status]


def test_contender_connection(cid: str) -> Dict[str, Any]:
    """Run a fast live ping against a single contender ('claude', 'gemini', or 'openai') to verify it actually works."""
    t0 = time.monotonic()
    cfg = load_config()
    keys = _get_provider_keys(cfg)
    ping_prompt = 'Return ONLY valid JSON: {"ok": true, "ping": "ready"}'
    ping_schema = {"type": "object", "properties": {"ok": {"type": "boolean"}, "ping": {"type": "string"}}, "required": ["ok"]}

    try:
        if cid == "gemini":
            if keys["gemini"]:
                _, lbl = _call_gemini_json(ping_prompt, keys["gemini"], cfg.get("title_lab_gemini_model") or "gemini-3.5-flash")
            else:
                agy_bin = _find_cli_bin("agy", [cfg.get("agy_bin") or ""])
                if not agy_bin:
                    return {"id": cid, "ok": False, "message": "No Gemini API key or agy CLI found", "elapsed_sec": 0.0}
                _, lbl = _call_agy_json(ping_prompt, ping_schema, agy_bin)
            return {"id": cid, "ok": True, "model_label": lbl, "message": f"Verified live ({lbl})", "elapsed_sec": round(time.monotonic() - t0, 2)}

        if cid == "claude":
            if keys["claude"]:
                _, lbl = _call_anthropic_api_json(ping_prompt, keys["claude"], cfg.get("title_lab_claude_model") or "")
                return {"id": cid, "ok": True, "model_label": lbl, "message": f"Verified live ({lbl})", "elapsed_sec": round(time.monotonic() - t0, 2)}
            claude_bin = _find_cli_bin("claude")
            if not claude_bin:
                return {"id": cid, "ok": False, "message": "Claude isn't set up yet. Sign in with your Claude plan or paste a key.", "auth_action": "claude_login", "elapsed_sec": 0.0}
            if not _is_claude_cli_logged_in(claude_bin):
                return {"id": cid, "ok": False, "message": "Claude needs you to sign in. Choose 'Sign in with your Claude plan'.", "auth_action": "claude_login", "elapsed_sec": round(time.monotonic() - t0, 2)}
            _, lbl = _call_claude_cli_json(ping_prompt, ping_schema, claude_bin)
            return {"id": cid, "ok": True, "model_label": lbl, "message": f"Verified live ({lbl})", "elapsed_sec": round(time.monotonic() - t0, 2)}

        if cid == "openai":
            if keys["openai"]:
                _, lbl = _call_openai_api_json(ping_prompt, keys["openai"], cfg.get("title_lab_openai_model") or "gpt-4.1")
                return {"id": cid, "ok": True, "model_label": lbl, "message": f"Verified live ({lbl})", "elapsed_sec": round(time.monotonic() - t0, 2)}
            codex_bin = _find_cli_bin("codex")
            if not codex_bin:
                return {"id": cid, "ok": False, "message": "ChatGPT isn't set up yet. Sign in with your ChatGPT plan or paste a key.", "auth_action": "openai_setup", "elapsed_sec": 0.0}
            if not _is_codex_cli_logged_in(codex_bin):
                return {"id": cid, "ok": False, "message": "ChatGPT needs you to sign in again.", "auth_action": "codex_login", "elapsed_sec": round(time.monotonic() - t0, 2)}
            _, lbl = _call_codex_cli_json(ping_prompt, codex_bin)
            return {"id": cid, "ok": True, "model_label": lbl, "message": f"Verified live ({lbl})", "elapsed_sec": round(time.monotonic() - t0, 2)}

        return {"id": cid, "ok": False, "message": f"Unknown contender: {cid}", "elapsed_sec": 0.0}
    except Exception as e:
        return {"id": cid, "ok": False, "message": str(e)[:220], "elapsed_sec": round(time.monotonic() - t0, 2)}


def _extract_json_obj(raw: str) -> Optional[Dict[str, Any]]:
    txt = (raw or "").strip()
    if not txt:
        return None
    if "```" in txt:
        m = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", txt)
        if m:
            txt = m.group(1)
    try:
        obj = json.loads(txt)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    lo = txt.find("{")
    hi = txt.rfind("}")
    if lo >= 0 and hi > lo:
        try:
            obj = json.loads(txt[lo : hi + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


def _call_gemini_json(prompt: str, api_key: str, model: str = "gemini-2.5-flash") -> Tuple[Dict[str, Any], str]:
    models = [model, "gemini-2.5-flash", "gemini-flash-latest", "gemini-pro-latest"]
    seen: List[str] = []
    last_err = "Gemini request failed"
    for mdl in models:
        if not mdl or mdl in seen:
            continue
        seen.append(mdl)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent"
        gen_cfg: Dict[str, Any] = {
            "temperature": 0.75,
            "responseMimeType": "application/json",
            "maxOutputTokens": 12288,
        }
        if "lite" not in mdl.lower():
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 512 if "pro" in mdl.lower() else 0}
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen_cfg}
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key.strip()}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            parsed = _extract_json_obj(text)
            if parsed:
                return parsed, f"Gemini ({mdl})"
            last_err = f"Gemini ({mdl}) returned incomplete JSON"
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")[:200]
            last_err = f"Gemini HTTP {e.code}: {err_body}"
            if e.code in (401, 403):
                raise RuntimeError(last_err)
        except Exception as e:
            last_err = str(e)
    raise RuntimeError(last_err)


class EmptyAnswer(RuntimeError):
    """The AI finished without an answer."""


def _call_agy_json(prompt: str, schema: Dict[str, Any], agy_bin: str) -> Tuple[Dict[str, Any], str]:
    """`_call_agy_once`, asked a second time when it comes back empty: it stops there when it tries a file or command it may not use."""
    try:
        return _call_agy_once(prompt + AGY_RULES, schema, agy_bin)
    except EmptyAnswer:
        time.sleep(3)
    return _call_agy_once(prompt + AGY_NO_TOOLS, schema, agy_bin)


def _call_agy_once(prompt: str, schema: Dict[str, Any], agy_bin: str) -> Tuple[Dict[str, Any], str]:
    schema_fd, schema_path = tempfile.mkstemp(prefix="cc_tlab_agy_", suffix=".json")
    try:
        with os.fdopen(schema_fd, "w", encoding="utf-8") as f:
            json.dump(schema, f)
        cmd = [
            agy_bin,
            "--output-format", "json",
            "--json-schema", schema_path,
            "--mode", "plan",
            "--sandbox",
            "--disable-slash-commands",
            f"-p={prompt}",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if res.returncode != 0:
            raise RuntimeError((res.stderr or res.stdout or "agy failed")[-240:])
        parsed = _extract_json_obj(res.stdout)
        if isinstance(parsed, dict):
            if "structured_output" in parsed and isinstance(parsed["structured_output"], dict):
                return parsed["structured_output"], "Antigravity (Neon CLI)"
            if "result" in parsed and isinstance(parsed["result"], str):
                inner = _extract_json_obj(parsed["result"])
                if inner:
                    return inner, "Antigravity (Neon CLI)"
            if any(k in parsed for k in ("titles", "winners", "shorts", "beats", "cues", "ok")):
                return parsed, "Antigravity (Neon CLI)"
        raise EmptyAnswer("The AI came back without an answer. Try again in a minute.")
    finally:
        try:
            os.unlink(schema_path)
        except OSError:
            pass


def ask_claude_api(prompt: str, api_key: str, model: str = "", timeout_sec: int = 150) -> Tuple[str, str]:
    """One question to Claude with a paid key: (what it wrote, the model)."""
    model = current_claude(model)
    body: Dict[str, Any] = {"model": model, "max_tokens": 16000, "messages": [{"role": "user", "content": prompt}]}
    if "haiku-4-5" not in model:
        body["output_config"] = {"effort": "low"}  # these models always think first; more of it only makes him wait
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-api-key": api_key, "anthropic-version": "2023-06-01"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("stop_reason") in ("refusal", "max_tokens"):
        raise RuntimeError("Claude declined this one." if data["stop_reason"] == "refusal" else "Claude's answer was cut off.")
    return "".join(b.get("text", "") for b in (data.get("content") or []) if b.get("type") == "text"), model


def _call_anthropic_api_json(prompt: str, api_key: str, model: str = "") -> Tuple[Dict[str, Any], str]:
    text, model = ask_claude_api(prompt, api_key, model)
    parsed = _extract_json_obj(text)
    if not parsed:
        raise RuntimeError("Claude API returned non-JSON output")
    return parsed, f"Claude ({model})"


def _call_claude_cli_json(prompt: str, schema: Dict[str, Any], claude_bin: str, timeout_sec: int = 50) -> Tuple[Dict[str, Any], str]:
    cmd = [
        claude_bin,
        "-p",
        "--output-format", "json",
        "--no-session-persistence",
        "--tools", "",
        "--strict-mcp-config",
        "--mcp-config", '{"mcpServers":{}}',
    ]
    eff_timeout = max(20, int(timeout_sec or 50))
    try:
        res = subprocess.run(
            cmd,
            input=prompt,
            env=_cli_env(claude_bin),
            cwd=tempfile.gettempdir(),
            capture_output=True,
            text=True,
            timeout=eff_timeout,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Claude CLI timed out after {eff_timeout}s")
    raw = (res.stdout or "").strip()
    outer = _extract_json_obj(raw)
    if outer and outer.get("is_error"):
        msg = str(outer.get("result") or "Claude CLI error")
        if "not logged in" in msg.lower() or "/login" in msg.lower():
            raise PermissionError("NEEDS_CLAUDE_LOGIN")
        raise RuntimeError(msg[:240])
    if res.returncode != 0:
        err = (res.stderr or raw or "Claude CLI failed")[-240:]
        if "not logged in" in err.lower() or "/login" in err.lower():
            raise PermissionError("NEEDS_CLAUDE_LOGIN")
        raise RuntimeError(err)
    if outer:
        if isinstance(outer.get("structured_output"), dict):
            return outer["structured_output"], "Claude (Paid Sub CLI)"
        if isinstance(outer.get("result"), str):
            inner = _extract_json_obj(outer["result"])
            if inner:
                return inner, "Claude (Paid Sub CLI)"
        if any(k in outer for k in ("titles", "winners", "shorts", "beats", "cues", "ok")):
            return outer, "Claude (Paid Sub CLI)"
    raise RuntimeError("Claude CLI did not return valid JSON")


def _call_openai_api_json(prompt: str, api_key: str, model: str = "gpt-4.1") -> Tuple[Dict[str, Any], str]:
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps({
            "model": model,
            "temperature": 0.75,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["choices"][0]["message"]["content"]
    parsed = _extract_json_obj(text)
    if not parsed:
        raise RuntimeError("OpenAI API returned non-JSON output")
    return parsed, f"ChatGPT ({model})"


def _call_codex_cli_json(prompt: str, codex_bin: str) -> Tuple[Dict[str, Any], str]:
    out_fd, out_path = tempfile.mkstemp(prefix="cc_tlab_codex_", suffix=".txt")
    os.close(out_fd)
    try:
        cmd = [
            codex_bin, "exec",
            "--skip-git-repo-check",
            "-c", 'model_reasoning_effort="low"',
            "-o", out_path,
            "-",
        ]
        try:
            res = subprocess.run(
                cmd,
                input=prompt,
                env=_cli_env(codex_bin),
                cwd=tempfile.gettempdir(),
                capture_output=True,
                text=True,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError("Codex CLI timed out after 120s")
        raw = Path(out_path).read_text(encoding="utf-8") if os.path.isfile(out_path) else ""
        if not raw.strip():
            raw = res.stdout or ""
        if res.returncode != 0 and not raw.strip():
            err = (res.stderr or res.stdout or "Codex CLI failed")[-240:]
            if "login" in err.lower() or "auth" in err.lower():
                raise PermissionError("NEEDS_CODEX_LOGIN")
            raise RuntimeError(err)
        parsed = _extract_json_obj(raw)
        if parsed:
            return parsed, "ChatGPT Codex (Paid Sub CLI)"
        raise RuntimeError("Codex CLI did not return valid JSON")
    finally:
        try:
            os.unlink(out_path)
        except OSError:
            pass


def _normalize_contender_titles(
    raw_titles: List[Any],
    ticker: str,
    tier_info: Dict[str, Any],
    contender_id: str,
    company: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """company: the name to have in at least one title (cc_title_names). Without it, that part does nothing."""
    out: List[Dict[str, Any]] = []
    named: List[Dict[str, Any]] = []  # the one more with the company's name
    extra: List[Dict[str, Any]] = []  # made from his results (cc_title_results): always last, never the recommended one
    seen = set()
    for item in (raw_titles or []):
        if isinstance(item, str):
            title_txt = item.strip().strip('"').strip("'")
            hook = ""
            angle_type = "custom"
            mechanism = "Manual Entry"
            why = ""
        elif isinstance(item, dict):
            title_txt = str(item.get("title") or "").strip().strip('"')
            hook = str(item.get("thumbnail_hook") or "").strip().upper()[:36]
            angle_type = str(item.get("angle_type") or "ticker_direct").strip()
            mechanism = str(item.get("mechanism") or "").strip()
            why = str(item.get("why_tevis") or item.get("why_winner") or "").strip()
            rec = bool(item.get("recommended", False))
        else:
            continue
        if not title_txt or title_txt.lower() in seen:
            continue
        seen.add(title_txt.lower())
        scored = score_title_against_playbook(title_txt, ticker=ticker, tier_info=tier_info)
        from_results = isinstance(item, dict) and item.get("from_results") is True
        from_name = company is not None and not from_results and isinstance(item, dict) and item.get("from_name") is True
        (extra if from_results else named if from_name else out).append({
            "title": title_txt,
            "thumbnail_hook": hook,
            "angle_type": angle_type,
            "mechanism": mechanism,
            "why_tevis": why,
            "recommended": rec if isinstance(item, dict) and not from_results and not from_name else False,
            "contender": contender_id,
            **scored,
            **({"from_results": True} if from_results else {}),
        })
    if named and not out:  # it marked all of them: then these are its own
        out, named = named, []
    # Ensure exactly 1 recommended title per LLM (preserve LLM's own #1 pick; fallback to highest Playbook score)
    rec_idxs = [i for i, x in enumerate(out) if x.get("recommended")]
    if len(rec_idxs) == 0 and out:
        best_i = max(range(len(out)), key=lambda i: out[i]["score"])
        out[best_i]["recommended"] = True
    elif len(rec_idxs) > 1:
        keep_i = max(rec_idxs, key=lambda i: out[i]["score"])
        for i in rec_idxs:
            out[i]["recommended"] = (i == keep_i)
    # Pin each LLM's #1 Recommended title first, then sort remaining by Playbook score descending
    out.sort(key=lambda x: (not x.get("recommended"), -x["score"]))
    more = title_names.one_with_name(out, extra, named, company) if company else None
    if more:
        if more.pop("swapped", False):
            more.update(score_title_against_playbook(more["title"], ticker=ticker, tier_info=tier_info))
        extra.append({**more, "recommended": False, "from_name": True})
    return out + extra


def _by_the_playbook(titles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The ones an AI is judged on, without the extra ones."""
    return [t for t in titles if not t.get("from_results") and not t.get("from_name")] or titles


def _run_single_contender(
    cid: str,
    prompt: str,
    ticker: str,
    tier_info: Dict[str, Any],
    cfg: Dict[str, Any],
    company: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    t0 = time.monotonic()
    keys = _get_provider_keys(cfg)
    names = {"gemini": "Gemini / Neon", "claude": "Claude", "openai": "ChatGPT / OpenAI"}
    cname = names.get(cid, cid)

    try:
        if cid == "gemini":
            if keys["gemini"]:
                data, model_lbl = _call_gemini_json(prompt, keys["gemini"], cfg.get("title_lab_gemini_model") or "gemini-3.5-flash")
            else:
                agy_bin = _find_cli_bin("agy", [cfg.get("agy_bin") or ""])
                if not agy_bin:
                    return {"id": cid, "name": cname, "status": "needs_setup", "error": "Add a Gemini API key or install agy CLI.", "titles": [], "elapsed_sec": 0.0}
                data, model_lbl = _call_agy_json(prompt, TITLE_GEN_SCHEMA, agy_bin)

        elif cid == "claude":
            if keys["claude"]:
                data, model_lbl = _call_anthropic_api_json(prompt, keys["claude"], cfg.get("title_lab_claude_model") or "")
            else:
                claude_bin = _find_cli_bin("claude")
                if not claude_bin:
                    return {"id": cid, "name": cname, "status": "needs_setup", "error": "Sign in with your Claude plan, or add a key.", "titles": [], "elapsed_sec": 0.0}
                try:
                    data, model_lbl = _call_claude_cli_json(prompt, TITLE_GEN_SCHEMA, claude_bin)
                except PermissionError:
                    return {
                        "id": cid,
                        "name": cname,
                        "status": "needs_auth",
                        "auth_action": "claude_login",
                        "error": "Sign in once with your Claude plan, add a key, or paste a reply from the Claude app.",
                        "titles": [],
                        "elapsed_sec": round(time.monotonic() - t0, 2),
                    }

        elif cid == "openai":
            if keys["openai"]:
                data, model_lbl = _call_openai_api_json(prompt, keys["openai"], cfg.get("title_lab_openai_model") or "gpt-4.1")
            else:
                codex_bin = _find_cli_bin("codex")
                if not codex_bin:
                    return {
                        "id": cid,
                        "name": cname,
                        "status": "needs_setup",
                        "auth_action": "openai_setup",
                        "error": "Sign in with your ChatGPT plan, add a key, or copy the prompt into ChatGPT and paste the reply here.",
                        "titles": [],
                        "elapsed_sec": 0.0,
                    }
                try:
                    data, model_lbl = _call_codex_cli_json(prompt, codex_bin)
                except PermissionError:
                    return {
                        "id": cid,
                        "name": cname,
                        "status": "needs_auth",
                        "auth_action": "codex_login",
                        "error": "Sign in again with your ChatGPT plan, or add a key.",
                        "titles": [],
                        "elapsed_sec": round(time.monotonic() - t0, 2),
                    }
        else:
            return {"id": cid, "name": cname, "status": "error", "error": f"Unknown contender: {cid}", "titles": [], "elapsed_sec": 0.0}

        titles = _normalize_contender_titles(data.get("titles") or [], ticker, tier_info, cid, company)
        if not titles:
            return {"id": cid, "name": cname, "status": "error", "model_label": model_lbl, "error": "Model returned 0 valid titles", "titles": [], "elapsed_sec": round(time.monotonic() - t0, 2)}

        top_score = max(x["score"] for x in _by_the_playbook(titles))
        avg_score = int(round(mean([x["score"] for x in _by_the_playbook(titles)])))
        rec_item = next((x for x in titles if x.get("recommended")), titles[0])
        return {
            "id": cid,
            "name": cname,
            "status": "ok",
            "model_label": model_lbl,
            "strategy_note": str(data.get("strategy_note") or "").strip(),
            "recommended_title": rec_item,
            "titles": titles,
            "top_score": top_score,
            "avg_score": avg_score,
            "elapsed_sec": round(time.monotonic() - t0, 2),
        }
    except Exception as e:
        log.warning("Title Lab contender %s failed: %s", cid, e)
        return {
            "id": cid,
            "name": cname,
            "status": "error",
            "error": str(e)[:260],
            "titles": [],
            "elapsed_sec": round(time.monotonic() - t0, 2),
        }


def prepare_title_race(
    topic: str,
    ticker: str = "",
    script_excerpt: str = "",
    angle_hint: str = "",
    contenders: Optional[List[str]] = None,
    count: int = 5,
    hook_excerpt: str = "",
    runtime_min: float = 0.0,
    philosophy_id: str = "",
    extra: str = "",
    company: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Prepare prompt, analytics, and initial running-state race snapshot for instant async UI response.

    extra: goes after the whole prompt, which stays as it is (cc_title_results.ask, cc_title_names.ask).
    company: the name at least one title of each AI should have."""
    cfg = load_config()
    selected = [c for c in (contenders or ["claude", "gemini", "openai"]) if c in ("claude", "gemini", "openai")]
    if not selected:
        selected = ["claude", "gemini", "openai"]

    phil = _resolve_title_philosophy(philosophy_id)
    analytics_ctx = load_title_analytics_context(ticker=ticker, topic=f"{topic} {hook_excerpt[:300]}")
    prompt = build_title_race_prompt(
        topic=topic,
        ticker=analytics_ctx["ticker"],
        script_excerpt=script_excerpt,
        angle_hint=angle_hint,
        analytics_ctx=analytics_ctx,
        count=max(3, min(8, int(count or 5))),
        hook_excerpt=hook_excerpt,
        runtime_min=runtime_min,
        philosophy_id=phil["id"],
    ) + extra
    names = {"gemini": "Gemini / Neon", "claude": "Claude", "openai": "ChatGPT / OpenAI"}
    ui_analytics = {k: v for k, v in analytics_ctx.items() if k not in ("playbook_excerpt", "voice_excerpt")}
    display_topic = (topic or "").strip() or (
        f"{analytics_ctx['ticker']} — Script & Hook Race" if analytics_ctx.get("ticker") else "Video Script Race"
    )
    initial_race = {
        "ticker": analytics_ctx["ticker"],
        "topic": display_topic,
        "philosophy_id": phil["id"],
        "philosophy_label": phil.get("short_label") or phil.get("label") or phil["id"],
        "analytics": ui_analytics,
        "prompt": prompt,
        "running": True,
        "contenders": [
            {"id": cid, "name": names.get(cid, cid), "status": "running", "titles": [], "elapsed_sec": 0.0}
            for cid in selected
        ],
        **({"company": company} if company else {}),
    }
    return {
        "cfg": cfg,
        "selected": selected,
        "analytics_ctx": analytics_ctx,
        "prompt": prompt,
        "initial_race": initial_race,
        "philosophy": phil,
    }


def execute_title_race_prepared(
    prep: Dict[str, Any],
    on_update: Optional[Any] = None,
) -> Dict[str, Any]:
    """Execute prepared contenders in parallel, invoking on_update(snapshot) as each LLM finishes."""
    from concurrent.futures import as_completed

    cfg = prep["cfg"]
    selected = prep["selected"]
    analytics_ctx = prep["analytics_ctx"]
    prompt = prep["prompt"]
    race_state = dict(prep["initial_race"])
    results_by_id: Dict[str, Dict[str, Any]] = {c["id"]: dict(c) for c in race_state["contenders"]}

    with ThreadPoolExecutor(max_workers=len(selected)) as ex:
        fut_to_cid = {
            ex.submit(_run_single_contender, cid, prompt, analytics_ctx["ticker"], analytics_ctx["tier_info"], cfg, race_state.get("company")): cid
            for cid in selected
        }
        for fut in as_completed(fut_to_cid):
            cid = fut_to_cid[fut]
            try:
                results_by_id[cid] = fut.result()
            except Exception as e:
                results_by_id[cid] = {
                    "id": cid,
                    "name": results_by_id[cid].get("name", cid),
                    "status": "error",
                    "error": str(e)[:240],
                    "titles": [],
                    "elapsed_sec": 0.0,
                }
            still_running = any(results_by_id[c].get("status") == "running" for c in selected)
            snapshot = {
                **race_state,
                "running": still_running,
                "contenders": [results_by_id[c] for c in selected],
            }
            if on_update:
                try:
                    on_update(snapshot)
                except Exception as cb_e:
                    log.warning("Title Lab race progress save failed: %s", cb_e)

    final_race = {
        **race_state,
        "running": False,
        "contenders": [results_by_id[c] for c in selected],
    }
    if on_update:
        try:
            on_update(final_race)
        except Exception:
            pass
    return final_race


def parse_manual_contender_reply(
    raw_text: str,
    contender_id: str,
    ticker: str = "",
    topic: str = "",
    company: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Parse pasted JSON or numbered/bulleted titles from Claude.app / ChatGPT.app & score them."""
    ctx = load_title_analytics_context(ticker=ticker, topic=topic)
    names = {"gemini": "Gemini / Neon", "claude": "Claude", "openai": "ChatGPT / OpenAI"}
    cname = names.get(contender_id, contender_id)
    parsed = _extract_json_obj(raw_text)
    raw_titles: List[Any] = []
    strategy_note = ""
    if parsed and isinstance(parsed.get("titles"), list):
        raw_titles = parsed["titles"]
        strategy_note = str(parsed.get("strategy_note") or "").strip()
    else:
        for line in (raw_text or "").splitlines():
            clean = re.sub(r"^\s*(?:\d+[\.\)\-:]|\-|\*|•)\s*", "", line).strip()
            clean = re.sub(r"^\*\*(.+?)\*\*$", r"\1", clean).strip().strip('"')
            if len(clean) >= 18 and not clean.lower().startswith(("here are", "strategy", "option", "thumbnail")):
                raw_titles.append(clean)

    titles = _normalize_contender_titles(raw_titles[:10], ctx["ticker"], ctx["tier_info"], contender_id, company)
    if not titles:
        raise ValueError("Could not find any titles in pasted text — paste JSON or one title per line.")
    rec_item = next((x for x in titles if x.get("recommended")), titles[0])
    return {
        "id": contender_id,
        "name": cname,
        "status": "ok",
        "model_label": f"{cname} (Pasted)",
        "strategy_note": strategy_note or "Imported manually & scored against Channel Playbook",
        "recommended_title": rec_item,
        "titles": titles,
        "top_score": max(x["score"] for x in _by_the_playbook(titles)),
        "avg_score": int(round(mean([x["score"] for x in _by_the_playbook(titles)]))),
        "elapsed_sec": 0.0,
    }


def synthesize_best_hybrid_titles(
    topic: str,
    ticker: str,
    contenders: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Fuse the strongest ideas across all contenders into Top 3 Ultimate Hybrid Titles."""
    cfg = load_config()
    keys = _get_provider_keys(cfg)
    ctx = load_title_analytics_context(ticker=ticker, topic=topic)
    ti = ctx["tier_info"]

    entries: List[str] = []
    for c in (contenders or []):
        if c.get("status") != "ok":
            continue
        cname = c.get("name") or c.get("id")
        for t in _by_the_playbook(c.get("titles") or []):
            entries.append(
                f"- [{cname} | Playbook {t.get('score', 0)}/100] \"{t.get('title', '')}\" "
                f"(Thumb: {t.get('thumbnail_hook', '')} · {t.get('mechanism', '')})"
            )
    if not entries:
        raise ValueError("Run at least one LLM contender before synthesizing hybrids.")

    now_dt = datetime.now()
    recent_approved = _load_tevis_recent_approved_titles(
        exclude_topic=topic,
        exclude_ticker=ti.get("ticker") or "",
        limit=8,
    )
    ra_block = ""
    if recent_approved:
        ra_block = "\nTEVIS'S RECENT REAL PUBLISHED TITLES (MATCH THIS VOICE & SHARPNESS):\n" + "\n".join(
            f"  - [{r['ticker']}] \"{r['title']}\"" for r in recent_approved
        ) + "\n"

    prompt = f"""You are Tevis's Chief YouTube Packaging Editor for "Fundamentals of Investing".
TODAY'S DATE: {now_dt.strftime('%B %d, %Y')} (Current Year = {now_dt.year}; never use stale years like {now_dt.year - 1}).

Multiple LLMs just raced to write titles for this video:
- Ticker / Category: {ti['ticker']} ({ti['tier']})
- Mandatory Framing Rule: {ti['headline_rule']}
- Topic: {topic}
{ra_block}
CONTENDER SUBMISSIONS (with Playbook Scores):
{chr(10).join(entries)}

TASK:
Synthesize the **Top 3 Ultimate Titles** for Tevis to A/B test on YouTube — following Tevis's core rule (**OPEN THE LOOP, NEVER GIVE AWAY THE ANSWER**, and let Title + Thumbnail work as two halves of one story):
- #1: The single highest-intrigue **Lead Title** (tight open loop or ambiguous Title+Thumbnail split that withholds the answer so viewers MUST click)
- #2: The sharpest **Sentiment / Premise Question (`?!`) or `WILL`/`WHEN`/`HOW` Mechanism Loop**
- #3: The strongest **Personal Action (What I'M Doing) or Raw News/Fear Callout**

STRICT RULES:
- 24–70 characters (short & punchy 28–44 char hooks are GREAT — never pad with filler!), 1–3 ALL-CAPS trigger words (excluding ticker), NO passive "Should You Buy?" advice questions, NO giving away the final conclusion, ZERO generic AI clichés ("You CANNOT Ignore", "Wall Street MISSES", "Reality CHECK", "The REAL Reason"), authentic Tevis voice.
- Return ONLY valid JSON:
{{
  "verdict_summary": "2-sentence comparison of which LLM nailed Tevis's voice best and why these 3 win",
  "winners": [
    {{
      "title": "...",
      "thumbnail_hook": "2-4 WORDS",
      "angle_type": "lead | wrapper | wildcard",
      "mechanism": "Short mechanism tag",
      "inspired_by": "e.g. Claude + Gemini",
      "why_winner": "1-sentence rationale"
    }}
  ]
}}"""

    if keys["gemini"]:
        data, model_lbl = _call_gemini_json(prompt, keys["gemini"], "gemini-3.5-flash")
    elif keys["claude"]:
        data, model_lbl = _call_anthropic_api_json(prompt, keys["claude"])
    elif keys["openai"]:
        data, model_lbl = _call_openai_api_json(prompt, keys["openai"])
    else:
        agy_bin = _find_cli_bin("agy", [cfg.get("agy_bin") or ""])
        if not agy_bin:
            raise RuntimeError("No active LLM configured to synthesize hybrids.")
        data, model_lbl = _call_agy_json(prompt, SYNTHESIS_SCHEMA, agy_bin)

    winners_raw = data.get("winners") or []
    winners = []
    for w in winners_raw[:3]:
        if not isinstance(w, dict) or not w.get("title"):
            continue
        title_txt = str(w["title"]).strip().strip('"')
        scored = score_title_against_playbook(title_txt, ticker=ctx["ticker"], tier_info=ti)
        winners.append({
            "title": title_txt,
            "thumbnail_hook": str(w.get("thumbnail_hook") or "").strip().upper()[:36],
            "angle_type": str(w.get("angle_type") or "hybrid"),
            "mechanism": str(w.get("mechanism") or ""),
            "inspired_by": str(w.get("inspired_by") or "Multi-LLM Hybrid"),
            "why_winner": str(w.get("why_winner") or ""),
            **scored,
        })
    return {
        "synthesized_by": model_lbl,
        "verdict_summary": str(data.get("verdict_summary") or "").strip(),
        "winners": winners,
    }


# ---------- 3-Platform Vertical Shorts Packaging Engine (YT Shorts + IG Reels + TikTok) ----------

_PART_SERIAL_RE = re.compile(r"\b(?:part|pt\.?)\s*\d+\b", re.I)
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\u2600-\u27BF\u2300-\u23FF]+",
    flags=re.UNICODE,
)
_WHY_OPENER_RE = re.compile(r"^\s*why\b", re.I)

SHORTS_PACKAGING_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "youtube_shorts": {
            "type": "object",
            "properties": {
                "titles": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "angle": {"type": "string"},
                            "why_it_works": {"type": "string"},
                        },
                        "required": ["title"],
                    },
                },
                "description": {"type": "string"},
                "pinned_comment": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["titles", "description", "pinned_comment", "tags"],
        },
        "instagram_reels": {
            "type": "object",
            "properties": {
                "caption": {"type": "string"},
                "hashtags": {"type": "array", "items": {"type": "string"}},
                "cover_headline": {"type": "string"},
            },
            "required": ["caption", "hashtags", "cover_headline"],
        },
        "tiktok": {
            "type": "object",
            "properties": {
                "caption": {"type": "string"},
                "hashtags": {"type": "array", "items": {"type": "string"}},
                "cover_headline": {"type": "string"},
                "search_keywords": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["caption", "hashtags", "cover_headline", "search_keywords"],
        },
        "cover_brief": {
            "type": "object",
            "properties": {
                "kicker": {"type": "string"},
                "headline": {"type": "string"},
                "stat_badge": {"type": "string"},
                "sentiment": {"type": "string"},
                "recommended_palette": {"type": "string"},
            },
            "required": ["kicker", "headline", "sentiment"],
        },
    },
    "required": ["youtube_shorts", "instagram_reels", "tiktok", "cover_brief"],
}


def score_short_title(title: str, ticker: str = "") -> Dict[str, Any]:
    """Score a YouTube Shorts title 0-100 against Tevis's 136-Short historical performance findings."""
    t = (title or "").strip()
    tk = (ticker or "").strip().upper()
    score = 68
    checks: List[Dict[str, Any]] = []

    n_chars = len(t)
    if 24 <= n_chars <= 56:
        score += 10
        checks.append({"rule": "Mobile length (24-56 chars)", "ok": True, "delta": 10})
    elif n_chars <= 68:
        score += 3
        checks.append({"rule": f"Acceptable length ({n_chars} chars)", "ok": True, "delta": 3})
    else:
        score -= 12
        checks.append({"rule": f"Too long for Shorts feed ({n_chars} chars)", "ok": False, "delta": -12})

    # Penalize historical Shorts slump patterns (Aug-Sep 2026 audit)
    if _PART_SERIAL_RE.search(t):
        score -= 25
        checks.append({"rule": "Avoid 'Part 1/2/3' serials (killed reach)", "ok": False, "delta": -25})
    if _EMOJI_RE.search(t):
        score -= 15
        checks.append({"rule": "Strip emojis from Shorts title", "ok": False, "delta": -15})
    if _WHY_OPENER_RE.search(t):
        score -= 10
        checks.append({"rule": "Avoid passive 'Why...' opener", "ok": False, "delta": -10})
    if _PASSIVE_QUESTION_RE.search(t):
        score -= 14
        checks.append({"rule": "Avoid 'Should you buy?' passive question", "ok": False, "delta": -14})
    if _CHEERLEADING_RE.search(t):
        score -= 15
        checks.append({"rule": "Zero hype / cheerleading", "ok": False, "delta": -15})

    # Reward winning Shorts mechanisms (personal stakes, numbers, tension, CEO/insider quotes)
    if re.search(r"(?:\$\d|\d+%|\b\d+[BMK]\b)", t):
        score += 9
        checks.append({"rule": "Concrete number/catalyst anchor", "ok": True, "delta": 9})
    if _SKIN_RE.search(t):
        score += 8
        checks.append({"rule": "Personal capital / skin in the game", "ok": True, "delta": 8})
    if _TENSION_RE.search(t) or _EXCLUSIVE_RE.search(t) or _URGENCY_RE.search(t):
        score += 7
        checks.append({"rule": "Clear tension / hook stakes", "ok": True, "delta": 7})

    if tk and tk in (TIER1_CORE | TIER2_VALIDATION):
        if _title_mentions_ticker(t, tk):
            score += 6
            checks.append({"rule": f"Tier 1/2 anchor ({tk}) named", "ok": True, "delta": 6})
        else:
            score -= 5
            checks.append({"rule": f"Missing core ticker anchor ({tk})", "ok": False, "delta": -5})

    final_score = max(0, min(100, int(round(score))))
    grade = "A+" if final_score >= 90 else ("A" if final_score >= 82 else ("B" if final_score >= 72 else "C"))
    return {
        "score": final_score,
        "grade": grade,
        "chars": n_chars,
        "checks": checks,
    }


def _clean_hashtag(tag: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]", "", str(tag or "").strip().lstrip("#"))
    return f"#{s}" if s else ""


def _extract_key_stat(text: str) -> str:
    m = re.search(r"(?:[+\-]?\$\d[\d,.]*\s*(?:billion|million|[BMK])?|[+\-]?\d+(?:\.\d+)?%)", text or "", re.I)
    if not m:
        return ""
    raw = m.group(0).strip()
    raw = re.sub(r"\s+billion\b", "B", raw, flags=re.I)
    raw = re.sub(r"\s+million\b", "M", raw, flags=re.I)
    return raw[:14].upper()


def _heuristic_shorts_packaging(
    transcript: str,
    ticker: str = "",
    topic: str = "",
    hook_line: str = "",
    banner: Optional[Dict[str, Any]] = None,
    long_form_url: str = "",
) -> Dict[str, Any]:
    """Deterministic zero-latency 3-platform packaging pack when offline or use_llm=False."""
    tk = (ticker or "").strip().upper()
    ban = banner or {}
    lead_stat = str(ban.get("badge") or _extract_key_stat(hook_line + " " + transcript) or "").strip()
    clean_topic = re.sub(r"\s+", " ", (topic or ban.get("headline") or f"{tk} Breakdown").strip())
    first_sent = re.split(r"(?<=[.!?])\s+", (hook_line or transcript or clean_topic).strip())[0][:130]

    tk_label = f"${tk}" if tk else "This Stock"
    tk_plain = tk or "Markets"
    stat_frag = f" ({lead_stat})" if lead_stat else ""

    raw_titles = [
        {
            "title": f"{tk_plain}: The Number Wall Street Missed{stat_frag}"[:58],
            "angle": "data_mismatch",
            "why_it_works": "Declarative curiosity gap anchored on a specific financial catalyst.",
        },
        {
            "title": f"What Everyone Gets Wrong About {tk_plain} Stock"[:58],
            "angle": "contrarian_thesis",
            "why_it_works": "Contrarian tension frame without passive question phrasing.",
        },
        {
            "title": f"{tk_plain} Breakdown: {lead_stat or 'The Real Catalyst'} Explained"[:58],
            "angle": "direct_proof",
            "why_it_works": "Crisp mobile length with direct proof framing.",
        },
    ]

    cover_words = (str(ban.get("headline") or "").strip() or (f"{tk_plain} MISPRICED" if tk else "WALL ST MISSED IT")).upper()
    cover_words = " ".join(cover_words.split()[:4])

    tk_tag = _clean_hashtag(tk) if tk else ""
    yt_tags = [t for t in [tk, f"{tk} stock" if tk else "", "stock market", "investing", "fundamentals of investing", "stocks to buy", "earnings"] if t]
    yt_hash = " ".join([h for h in [tk_tag, "#Stocks", "#Investing", "#Shorts"] if h])
    lf_line = f"\n\nFull deep dive: {long_form_url}" if long_form_url else ""

    ig_tags = [h for h in [tk_tag, "#investing", "#stockmarket", "#finance", "#stocks", "#wealthbuilding", "#fundamentalanalysis"] if h]
    tt_tags = [h for h in [tk_tag, "#stockmarket", "#investing", "#stocks", "#financetok"] if h]

    sentiment = str(ban.get("sentiment") or "neutral").lower()
    if sentiment not in ("bull", "bear", "neutral"):
        sentiment = "bull" if any(w in (transcript or "").lower() for w in ("surged", "growth", "upside", "beat", "bought")) else (
            "bear" if any(w in (transcript or "").lower() for w in ("crash", "risk", "warning", "debt", "drop")) else "neutral"
        )
    rec_pal = "sofi_teal" if tk == "SOFI" else ("bullish_emerald" if sentiment == "bull" else ("crash_crimson" if sentiment == "bear" else "royal_navy_gold"))

    return {
        "youtube_shorts": {
            "titles": raw_titles,
            "description": (
                f"{first_sent}\n\n"
                f"In this breakdown, we look at the real numbers behind {tk_label}{stat_frag} and what long-term investors should actually watch next.\n\n"
                f"Subscribe to Fundamentals of Investing (@FunOfInvesting) for daily institutional-grade stock research.{lf_line}\n\n"
                f"{yt_hash}"
            ),
            "pinned_comment": (
                f"Are you holding {tk_label} at these levels or waiting for a pullback? "
                f"Drop your thesis below — full breakdown is on the channel."
            ),
            "tags": yt_tags,
        },
        "instagram_reels": {
            "caption": (
                f"{first_sent}\n\n"
                f"Key takeaway:\n"
                f"• Market narrative vs. actual fundamentals on {tk_label}\n"
                f"• Watch the margin & cash-flow trajectory, not just headlines\n\n"
                f"Save this for your {tk_plain} watchlist and comment your take below.\n\n"
                f"{' '.join(ig_tags)}"
            ),
            "hashtags": ig_tags,
            "cover_headline": cover_words,
        },
        "tiktok": {
            "caption": f"{first_sent[:160]} {' '.join(tt_tags)}".strip(),
            "hashtags": tt_tags,
            "cover_headline": cover_words,
            "search_keywords": [k for k in [f"{tk.lower()} stock" if tk else "stock market news", f"{tk.lower()} stock analysis" if tk else "investing tips", "fundamental investing", "stocks to watch"] if k],
        },
        "cover_brief": {
            "kicker": str(ban.get("kicker") or (f"{tk_plain} BREAKDOWN" if tk else "MARKET SIGNAL")).upper()[:28],
            "headline": cover_words,
            "stat_badge": lead_stat[:14],
            "sentiment": sentiment,
            "recommended_palette": rec_pal,
        },
    }


def generate_shorts_packaging_pack(
    transcript: str,
    ticker: str = "",
    topic: str = "",
    hook_line: str = "",
    banner: Optional[Dict[str, Any]] = None,
    long_form_url: str = "",
    use_llm: bool = True,
    plan_only: bool = False,
) -> Dict[str, Any]:
    """Generate a complete 3-platform Shorts Packaging Pack (YT Shorts, IG Reels, TikTok + 9:16 Cover brief)."""
    tk = (ticker or "").strip().upper()
    ti = classify_ticker_strategy(tk) if tk else {"ticker": "MARKET", "tier": "General", "headline_rule": "Lead with sharp stakes or personal conviction."}

    prompt = f"""You are Tevis's Packaging Producer for "Fundamentals of Investing" (@FunOfInvesting).
Create a 3-platform vertical video packaging pack (YouTube Shorts, Instagram Reels, TikTok) + 9:16 Cover brief.

CLIP CONTEXT:
- Ticker / Tier: {tk or 'General Markets'} ({ti.get('tier', '')})
- Topic / Working Title: {topic or 'Vertical Short'}
- Opening Spoken Hook: {hook_line or '(see transcript)'}
- Spoken Transcript:
{(transcript or '')[:2200]}
{f'- Linked Full Deep-Dive Video URL: {long_form_url}' if long_form_url else ''}

HISTORICAL SHORTS PLAYBOOK (from Tevis's 136-Short CSV audit):
- WINNERS (5k-11k+ views): Personal capital moves ("I bought...", "$100K"), CEO quotes/catalysts, sharp numeric valuation mismatches on Tier 1/2 tickers.
- LOSERS (NEVER DO): "Part 1 / Part 2 / Part 3" serial titles, emojis in YT Shorts titles, passive "Why..." or "Should You Buy?" openers, clickbait hype ("to the moon", "is back").
- VOICE: Measured, analytical, plainspoken Wall Street fundamentals — zero bro-finance hype.

DELIVERABLES (return ONLY strict JSON matching schema):
1. `youtube_shorts`:
   - `titles`: 3 punchy titles (24-56 chars each, NO emojis, NO Part 1/2/3, NO passive questions)
   - `description`: Complete YouTube Shorts SEO description (3-4 crisp sentences summarizing the exact thesis & key numbers from the transcript + Subscribe to @FunOfInvesting CTA + optional full video link + #Shorts + 3-4 topical ticker/finance hashtags)
   - `pinned_comment`: Smart investor debate prompt driving replies
   - `tags`: 6-10 clean search tags
2. `instagram_reels`:
   - `caption`: 1-line hook above fold + 2-3 crisp bullet takeaways + save/comment CTA
   - `hashtags`: 5-7 clean niche finance/ticker hashtags (NO #fyp/#viral spam)
   - `cover_headline`: 2-4 ALL-CAPS punchy words that fit inside Instagram's 4:5 profile grid safe zone
3. `tiktok`:
   - `caption`: Search-optimized conversational caption (<220 chars) + 4-6 targeted hashtags
   - `hashtags`: 4-6 targeted hashtags
   - `cover_headline`: 2-4 ALL-CAPS words for TikTok profile cover
   - `search_keywords`: 4-6 natural TikTok search queries viewers type for this topic
4. `cover_brief`:
   - `kicker`: Short 2-3 word uppercase label (e.g. "Q3 EARNINGS", "FEE SURGE")
   - `headline`: 2-4 ALL-CAPS punchy words (never repeating the YT title verbatim)
   - `stat_badge`: Short crisp metric pill if present in transcript (e.g. "+40% FEES", "$320M", or "")
   - `sentiment`: "bull" | "bear" | "neutral"
   - `recommended_palette`: "royal_navy_gold" | "micron_tech_blue" | "sofi_teal" | "bullish_emerald" | "crash_crimson" | "obsidian_minimal"
"""

    raw: Optional[Dict[str, Any]] = None
    engine_used = "heuristic-offline"
    if plan_only:  # written without being asked: no paid key, and no stand-in texts either
        import cc_live_shorts as live
        raw, engine_used = live.plan_json(prompt, SHORTS_PACKAGING_SCHEMA)
        if not raw.get("youtube_shorts"):
            raise RuntimeError("The AI's answer had no titles in it.")
    elif use_llm:
        cfg = load_config()
        keys = _get_provider_keys(cfg)
        # Prioritize $0 paid-subscription CLIs (Claude CLI -> Codex CLI) before pay-per-token APIs
        attempts = []
        claude_bin = _find_cli_bin("claude", [cfg.get("claude_bin") or ""])
        if claude_bin and _is_claude_cli_logged_in(claude_bin):
            attempts.append(("claude_cli", lambda: _call_claude_cli_json(prompt, SHORTS_PACKAGING_SCHEMA, claude_bin)))
        codex_bin = _find_cli_bin("codex", [cfg.get("codex_bin") or ""])
        if codex_bin and _is_codex_cli_logged_in(codex_bin):
            attempts.append(("codex_cli", lambda: _call_codex_cli_json(prompt, codex_bin)))
        if keys.get("gemini"):
            attempts.append(("gemini", lambda: _call_gemini_json(prompt, keys["gemini"], "gemini-3.5-flash")))
        if keys.get("claude"):
            attempts.append(("claude_api", lambda: _call_anthropic_api_json(prompt, keys["claude"])))
        if keys.get("openai"):
            attempts.append(("openai_api", lambda: _call_openai_api_json(prompt, keys["openai"])))
        for name, fn in attempts:
            try:
                raw, engine_used = fn()
                if isinstance(raw, dict) and raw.get("youtube_shorts"):
                    break
            except Exception as e:
                log.warning("Shorts packaging provider %s skipped: %s", name, str(e)[:140])
                raw = None

    fallback = _heuristic_shorts_packaging(
        transcript=transcript,
        ticker=tk,
        topic=topic,
        hook_line=hook_line,
        banner=banner,
        long_form_url=long_form_url,
    )
    src = raw if isinstance(raw, dict) and raw.get("youtube_shorts") else fallback

    # Normalize & score every YouTube Shorts title against the 136-Short Playbook
    yt_raw = src.get("youtube_shorts") or fallback["youtube_shorts"]
    scored_titles: List[Dict[str, Any]] = []
    for item in (yt_raw.get("titles") or fallback["youtube_shorts"]["titles"])[:4]:
        if isinstance(item, str):
            t_str, angle, why = item.strip(), "direct", ""
        elif isinstance(item, dict):
            t_str = str(item.get("title") or "").strip().strip('"')
            angle = str(item.get("angle") or "direct").strip()
            why = str(item.get("why_it_works") or "").strip()
        else:
            continue
        if not t_str:
            continue
        sc = score_short_title(t_str, ticker=tk)
        scored_titles.append({"title": t_str, "angle": angle, "why_it_works": why, **sc})
    scored_titles.sort(key=lambda x: x["score"], reverse=True)

    ig_raw = src.get("instagram_reels") or fallback["instagram_reels"]
    tt_raw = src.get("tiktok") or fallback["tiktok"]
    cb_raw = src.get("cover_brief") or fallback["cover_brief"]

    ig_tags = [_clean_hashtag(h) for h in (ig_raw.get("hashtags") or []) if _clean_hashtag(h)][:8]
    tt_tags = [_clean_hashtag(h) for h in (tt_raw.get("hashtags") or []) if _clean_hashtag(h)][:7]
    cb_hl = " ".join(str(cb_raw.get("headline") or ig_raw.get("cover_headline") or fallback["cover_brief"]["headline"]).upper().split()[:5])

    return {
        "ok": True,
        "engine": engine_used,
        "ticker": tk,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "youtube_shorts": {
            "titles": scored_titles,
            "best_title": scored_titles[0]["title"] if scored_titles else "",
            "description": str(yt_raw.get("description") or fallback["youtube_shorts"]["description"]).strip(),
            "pinned_comment": str(yt_raw.get("pinned_comment") or fallback["youtube_shorts"]["pinned_comment"]).strip(),
            "tags": [str(x).strip() for x in (yt_raw.get("tags") or fallback["youtube_shorts"]["tags"]) if str(x).strip()][:12],
        },
        "instagram_reels": {
            "caption": str(ig_raw.get("caption") or fallback["instagram_reels"]["caption"]).strip(),
            "hashtags": ig_tags or fallback["instagram_reels"]["hashtags"],
            "cover_headline": " ".join(str(ig_raw.get("cover_headline") or cb_hl).upper().split()[:5]),
        },
        "tiktok": {
            "caption": str(tt_raw.get("caption") or fallback["tiktok"]["caption"]).strip(),
            "hashtags": tt_tags or fallback["tiktok"]["hashtags"],
            "cover_headline": " ".join(str(tt_raw.get("cover_headline") or cb_hl).upper().split()[:5]),
            "search_keywords": [str(x).strip() for x in (tt_raw.get("search_keywords") or fallback["tiktok"]["search_keywords"]) if str(x).strip()][:8],
        },
        "cover_brief": {
            "kicker": str(cb_raw.get("kicker") or fallback["cover_brief"]["kicker"]).strip().upper()[:30],
            "headline": cb_hl,
            "stat_badge": str(cb_raw.get("stat_badge") or "").strip().upper()[:16],
            "sentiment": str(cb_raw.get("sentiment") or fallback["cover_brief"]["sentiment"]).strip().lower(),
            "recommended_palette": str(cb_raw.get("recommended_palette") or fallback["cover_brief"]["recommended_palette"]).strip().lower(),
        },
    }
