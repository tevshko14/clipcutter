"""ClipCutter configuration and paths.

Single source of truth for:
- Filesystem locations (APP_DIR, CONFIG_PATH, SESSIONS_DIR, OUTPUT_DIR)
- Supported input video formats
- User-settable config (load_config / save_config / DEFAULT_CONFIG)
"""

import copy
import json
import re
from pathlib import Path

# ---------- Paths ----------

APP_DIR = Path.home() / ".clipcutter"
APP_DIR.mkdir(exist_ok=True)
DB_PATH = APP_DIR / "clipcutter.db"
CONFIG_PATH = APP_DIR / "config.json"
SESSIONS_DIR = APP_DIR / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)
OUTPUT_DIR = Path.home() / "Desktop" / "ClipCutter Clips RAW"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Video file extensions accepted by SnipCut (input) and right-click "Open With".
# The output is always CFR MP4 regardless of input codec.
SUPPORTED_VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".webm", ".avi",
                        ".ts", ".mts", ".flv", ".m4v", ".wmv")

# ---------- User config ----------

DEFAULT_CONFIG = {
    "default_clip_window": 5,
    "output_dir": str(OUTPUT_DIR),
    # Optional: pull YouTube cookies from this browser to authenticate
    # downloads (fixes YouTube's "confirm you're not a bot" block). Empty =
    # off. One of: chrome, safari, firefox, edge, brave.
    "youtube_cookies_browser": "",
    # How many clips download/extract at once on Get Clips. Staggering avoids
    # hammering YouTube (bot-flag / 429) with a big batch. Applied on relaunch.
    "download_batch_size": 5,
    # faster-whisper model for the per-clip Script (transcript). Bigger = more
    # accurate, slower, larger one-time download. tiny/base/small/medium.
    "whisper_model": "small",
    # Persistent Rough Cut auto title card (dropped on V3/V2 whenever an intro
    # transition phrase is spoken — works with or without a Phase 3 folder).
    "title_card_path": "",
    "title_card_duration": 3.0,
    "title_card_gap_sec": 1.5,
    "title_card_phrases": (
        "without further ado, let's get into the news, "
        "let's get into the content, let's get into it, "
        "let's jump right in, let's dive right in"
    ),
    # Optional AI Editorial Cut Engine for heavy off-script / multi-take videos.
    # Provider: 'off' (fast Heuristic v4), 'gemini', 'openai', 'anthropic', or 'mlx' (local M4 Max).
    "llm_editor_provider": "off",
    "llm_editor_api_key": "",
    "llm_editor_model": "",
    # AI Motion Graphics Studio (Step 3 in Pre-Vet -> V3 Royal Navy & Gold clips + A3 music bed)
    "motion_director_provider": "gemini",
    "motion_director_api_key": "",
    "motion_director_model": "gemini-3.5-flash",
    "motion_density": "high",
    "motion_music_mode": "off",
    "motion_music_track": "01_Royal_Ambient_Piano.wav",
    # Producer Studio (Antigravity CLI bridge + NeonProject brand_engine)
    "neon_project_dir": "/Users/Tevis_1/Claude Projects/NeonProject",
    "agy_bin": "/Users/Tevis_1/.local/bin/agy",
    "producer_model": "",
    "producer_pdf_dark": False,
    "producer_default_fiscal": True,
    "producer_default_kalshi": True,
    # Title Lab (Multi-LLM Arena: Claude + Gemini/Neon + ChatGPT/OpenAI)
    "title_lab_gemini_api_key": "",
    "title_lab_anthropic_api_key": "",
    "title_lab_openai_api_key": "",
    "title_lab_gemini_model": "gemini-3.5-flash",
    "title_lab_claude_model": "claude-sonnet-4-5",
    "title_lab_openai_model": "gpt-4.1",
    # Dynamic Content Tiers & Weekly/Monthly Quota Targets (Single Source of Truth)
    # Monthly targets extrapolate directly as weekly_target * 4 in Studio Calendar Month view.
    "content_tiers": [
        {
            "id": "tier1",
            "name": "Tier 1 · Core",
            "color": "emerald",
            "weekly_target": 3,
            "tickers": ["SOFI", "BMNR", "NBIS"],
            "is_catchall": False,
            "description": "Proven channel engines (13k–31k avg views · 6.7–7.6% CTR)",
        },
        {
            "id": "tier2",
            "name": "Tier 2 · Rising",
            "color": "amber",
            "weekly_target": 2,
            "tickers": ["ONDS", "MU", "TTWO", "NOW", "RKLB"],
            "is_catchall": False,
            "description": "Validation & high sub-magnet candidates proving out for Tier 1",
        },
        {
            "id": "tier3",
            "name": "Tier 3 · Wrappers",
            "color": "indigo",
            "weekly_target": 1,
            "tickers": ["5 STOCKS", "MY BUYS", "MACRO NEWS", "MACRO", "PORTFOLIO", "CRYPTO"],
            "is_catchall": False,
            "description": "Multi-stock roundups, portfolio buys, macro & crypto formats",
        },
        {
            "id": "news",
            "name": "News & Exploratory",
            "color": "sky",
            "weekly_target": 1,
            "tickers": ["NVDA", "AMZN", "MSFT", "TSLA", "IREN"],
            "is_catchall": True,
            "description": "Auto catch-all for breaking news & any unlisted ticker",
        },
    ],
}

TIER_ALLOWED_COLORS = ("emerald", "amber", "indigo", "sky", "rose", "violet", "slate")


def get_default_content_tiers():
    """Return a deep copy of the analytics-backed default Content Tiers."""
    return copy.deepcopy(DEFAULT_CONFIG["content_tiers"])


def normalize_content_tiers(raw_tiers):
    """Sanitize and normalize user-configured content tiers."""
    if not isinstance(raw_tiers, list) or not raw_tiers:
        return get_default_content_tiers()

    out = []
    seen_ids = set()
    for idx, item in enumerate(raw_tiers):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or f"Tier {idx + 1}").strip()[:48]
        if not name:
            name = f"Tier {idx + 1}"
        raw_id = str(item.get("id") or "").strip().lower()
        slug = re.sub(r"[^a-z0-9_-]+", "_", raw_id or name.lower()).strip("_") or f"tier_{idx + 1}"
        base_slug = slug
        n = 2
        while slug in seen_ids:
            slug = f"{base_slug}_{n}"
            n += 1
        seen_ids.add(slug)

        color = str(item.get("color") or "slate").strip().lower()
        if color not in TIER_ALLOWED_COLORS:
            color = TIER_ALLOWED_COLORS[idx % len(TIER_ALLOWED_COLORS)]

        try:
            weekly_target = max(0, min(30, int(round(float(item.get("weekly_target", 0))))))
        except (TypeError, ValueError):
            weekly_target = 0

        raw_tks = item.get("tickers") or []
        if isinstance(raw_tks, str):
            raw_tks = re.split(r"[,;\n]+", raw_tks)
        tickers = []
        seen_tk = set()
        if isinstance(raw_tks, list):
            for tk in raw_tks:
                clean_tk = re.sub(r"\s+", " ", str(tk or "").strip().upper())[:24]
                if clean_tk and clean_tk not in seen_tk:
                    seen_tk.add(clean_tk)
                    tickers.append(clean_tk)

        out.append(
            {
                "id": slug,
                "name": name,
                "color": color,
                "weekly_target": weekly_target,
                "tickers": tickers,
                "is_catchall": bool(item.get("is_catchall", False)),
                "description": str(item.get("description") or "").strip()[:140],
            }
        )

    if not out:
        return get_default_content_tiers()
    return out


def get_content_tiers(config=None):
    """Load and return the normalized Content Tiers list from config.json."""
    cfg = config if isinstance(config, dict) else load_config()
    return normalize_content_tiers(cfg.get("content_tiers"))


def classify_ticker_to_tier(ticker, tiers=None, tags=None):
    """Match a video's ticker (and optional tags fallback) to a configured Content Tier."""
    tier_list = normalize_content_tiers(tiers) if tiers is not None else get_content_tiers()
    tk = re.sub(r"\s+", " ", str(ticker or "").strip().upper())

    if tk and tk not in ("VIDEO", "VID", "NEW"):
        # 1. Exact ticker match on explicit (non-catchall first, then catchall)
        for pass_catchall in (False, True):
            for t in tier_list:
                if bool(t.get("is_catchall")) != pass_catchall:
                    continue
                if tk in (t.get("tickers") or []):
                    return t
        # 2. Substring match for multi-word wrapper/topic tokens (e.g., "MACRO NEWS" vs "MACRO")
        for pass_catchall in (False, True):
            for t in tier_list:
                if bool(t.get("is_catchall")) != pass_catchall:
                    continue
                for entry in t.get("tickers") or []:
                    if len(entry) >= 4 and (entry in tk or tk in entry):
                        return t

    # 3. Optional tag fallback (e.g., #Tier 1 / #Tier 2) if ticker was generic/empty
    if tags:
        tag_str = " ".join(str(x or "").lower() for x in tags)
        for t in tier_list:
            tid = str(t.get("id") or "").lower()
            tname = str(t.get("name") or "").lower()
            if tid and tid in tag_str.replace(" ", ""):
                return t
            if tname and tname.split("·")[0].strip() in tag_str:
                return t

    # 4. Catch-all tier (for breaking news & unlisted tickers)
    for t in tier_list:
        if t.get("is_catchall"):
            return t
    return tier_list[-1]


def load_config():
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH) as f:
                saved = json.load(f)
            merged = {**DEFAULT_CONFIG, **saved}
            merged["content_tiers"] = normalize_content_tiers(merged.get("content_tiers"))
            return merged
        except (json.JSONDecodeError, IOError):
            pass
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["content_tiers"] = get_default_content_tiers()
    return cfg


def save_config(config):
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)
