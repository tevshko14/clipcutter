"""ClipCutter configuration and paths.

Single source of truth for:
- Filesystem locations (APP_DIR, CONFIG_PATH, SESSIONS_DIR, OUTPUT_DIR)
- Supported input video formats
- User-settable config (load_config / save_config / DEFAULT_CONFIG)
"""

import copy
import functools
import hashlib
import os
import shutil
import tempfile
import threading
import time
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

# YouTube counts a view the moment a video starts since late August 2026. From this day on every upload is counted that way,
# so views from before it never go into the same average, chart or ranking.
VIEW_SHIFT_DATE = datetime(2026, 8, 27)

# ---------- Paths ----------

APP_DIR = Path.home() / ".clipcutter"
APP_DIR.mkdir(mode=0o700, exist_ok=True)
DB_PATH = APP_DIR / "clipcutter.db"
CONFIG_PATH = APP_DIR / "config.json"
SESSIONS_DIR = APP_DIR / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)
# Not on the Desktop: macOS only lets ClipCutter in there with a permission Tevis chose not to give.
OUTPUT_DIR = Path.home() / "ClipCutter_Clips"
DESKTOP_OUTPUT_DIR = Path.home() / "Desktop" / "ClipCutter Clips RAW"  # shows cut Aug 19 to Dec 22, 2026
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Video file extensions accepted by SnipCut (input) and right-click "Open With".
# The output is always CFR MP4 regardless of input codec.
SUPPORTED_VIDEO_EXTS = (".mp4", ".mkv", ".mov", ".webm", ".avi",
                        ".ts", ".mts", ".flv", ".m4v", ".wmv")

# ---------- User config ----------

CLAUDE_MODEL = "claude-sonnet-5-6"
_CLAUDE_GONE = re.compile(r"claude-(3|(sonnet|opus)-4-(5|1|0|2025))")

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
    # WhisperX-architecture wav2vec2 20ms CTC forced word alignment pass after
    # Rough Cut transcription (Apple Silicon MPS GPU, ~90x realtime).
    "whisperx_word_align": True,
    # Persistent Rough Cut auto title card (dropped on V3/V2 whenever an intro
    # transition phrase is spoken — works with or without a Phase 3 folder).
    "title_style": "reel",  # "reel" = this video zooms out into his film reel, "file" = the picture or video below
    "subscribe_page": True,  # on "subscribe and hit the bell" the video shrinks into its YouTube page
    "subscribe_count": "39.2K",
    "subscribe_about": (  # the page's description; its first line is bold
        "New videos every week   #Stocks #Investing #AIStocks\n"
        "I share what I'm buying and selling, then go back later to see how it played out.\n"
        "Nebius, Nvidia, SoFi, Micron, BitMine and the AI buildout, explained with the numbers."
    ),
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
    # Learn from the videos he finished in Resolve (cc_edit_lessons.py). The AI examples stay off until they are tested.
    "learn_from_edits": True,
    "keep_sentence_starts": True,
    "learn_ai_examples": False,
    # AI Motion Graphics Studio (Step 3 in Pre-Vet -> V3 Royal Navy & Gold clips + A3 music bed)
    "motion_director_provider": "gemini",
    "motion_director_api_key": "",
    "motion_director_model": "gemini-3.5-flash",
    # Graphics director v2 (ENGINE_SPEC.md, Part 2): "v2" is opt-in. Blank models use the provider's strongest.
    "motion_director_version": "v1",
    "motion_director_v2_model": "",
    "motion_review_model": "",
    # "clean" is the look Tevis chose on 2026-12-21; "classic" keeps the earlier versions of the same designs.
    "motion_look": "clean",
    # Looks over each graphic as it renders for words on top of each other, cut off, too small or too dark (cc_layout.py).
    "check_graphics": True,
    # Holds the tickers, quarters and wording on graphics against what he said (cc_labels.py).
    "check_labels": True,
    # Draws the price vs fundamentals card from company filings and share prices (cc_figures.py).
    "real_figures": True,
    # Brings Shorts and exported recordings to the level YouTube plays at (cc_loudness.py).
    "even_loudness": True,
    # Also makes the color look he didn't pick, so changing it at export costs no wait.
    "both_color_looks": True,
    "motion_density": "high",
    "motion_music_mode": "off",
    "motion_music_track": "01_Royal_Ambient_Piano.wav",
    # Motion Graphic Studio — Global Design Tokens, Curated Presets & Template Rules
    "motion_style": {
        "preset_id": "royal_navy_gold",
        "font_pairing": "institutional_sans",
        "surface_mode": "institutional_glass",
        "spring_preset": "institutional",
        "glow_intensity": 0.34,
        "ribbon_enabled": False,
        "texture_intensity": 0.0,
        "border_weight": 2.0,
        "safe_area_padding": 0,
        "default_duration_sec": 6.5,
        "colors": {
            "bgDeep": "#03061C",
            "bgNavy": "#050B2F",
            "bgCard": "rgba(13, 18, 52, 0.92)",
            "bgCardElevated": "rgba(18, 23, 59, 0.94)",
            "bgCardGlass": "rgba(10, 15, 44, 0.84)",
            "gold": "#E3AD5B",
            "goldBright": "#F3CC7E",
            "goldMid": "#CD9D4F",
            "goldMuted": "#BC9550",
            "bullish": "#2DD4A8",
            "bearish": "#F45B69",
            "text": "#F8FAFC",
            "textMuted": "#9AA8C7",
        },
    },
    "motion_template_rules": {},
    "motion_custom_presets": [],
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
    "title_lab_claude_model": CLAUDE_MODEL,
    "title_lab_openai_model": "gpt-4.1",
    # Thumbnail Studio — Semi-Locked Channel Style DNA
    "thumbnail_style_dna": {
        "default_palette": "royal_navy_gold",
        "default_face_mode": "clean_plate_lock",
        "face_position": "right",
        "max_words": 4,
        "typography": "Ultra-bold wide geometric sans-serif (Montserrat Black / Impact), crisp 3D cast shadows, sharp skewed verdict plates (never rounded Bootstrap pills)",
        "lighting": "Bright studio front light on face, deep radial contrast edges (35%+ near-black/navy), zero neon red halo around headshot",
        "rules": "Never repeat exact title words on thumbnail; keep bottom-right 280x120 timestamp corner clear of text; max 1 proof object (chart, big number, calendar/filing card, or 2 logos)",
    },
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
    # Elgato Prompter Live Chat window (replaces Elgato Camera Hub chat mode)
    "prompter_chat": {
        "url": "",
        "display_name": "",
        "mirror_h": False,
        "flip_v": False,
        "zoom": 135,
        "margin_x": 5,
        "pure_black": True,
        "clean_mode": True,
        "auto_scroll": True,
        "show_timer": True,
        "on_top": True,
    },
    # WhatsApp Group Mod Alerts (auto-notifies mods when a new YouTube livestream is scheduled)
    "whatsapp_notify": {
        "enabled": False,
        "channel_url": "https://www.youtube.com/@Funofinvesting/streams",
        "group_jid": "",
        "group_name": "",
        "poll_interval_min": 5,
        "notify_upcoming": True,
        "notify_live_unscheduled": True,
        "template": "🔴 New Livestream Scheduled!\n\n{title}\n{when_line}🔗 {url}",
    },
    # Published videos, Shorts and clips: working files go to the Trash after a week (cc_tidy)
    "trash_after_publish": True,
    # Automatic Live Show lifecycle synced with YouTube /streams
    "auto_live_show": {
        "enabled": True,
        "auto_stage": True,
        "auto_end": True,
        "auto_cut": True,
        "auto_cut_wait": True,
        "auto_draft_shorts": True,
        "auto_prompter": False,
    },
}

TIER_ALLOWED_COLORS = ("emerald", "amber", "indigo", "sky", "rose", "violet", "slate")

# ---------- Motion Graphic Studio Design Tokens & Presets ----------

MOTION_FONT_PAIRINGS = [
    {
        "id": "institutional_sans",
        "name": "Institutional Sans",
        "subtitle": "SF Pro Display + Georgia Serif · Clean Wall Street authority",
        "fontSans": '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Helvetica Neue", sans-serif',
        "fontDisplay": '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Helvetica Neue", sans-serif',
        "fontSerif": 'Georgia, "Times New Roman", serif',
        "fontMono": '"SF Mono", ui-monospace, Menlo, Monaco, monospace',
        "displayWeight": 800,
        "displayTracking": "-0.025em",
    },
    {
        "id": "editorial_serif",
        "name": "Vox Editorial Serif + Sans",
        "subtitle": "Editorial Serif headlines + crisp geometric sans · Documentary feel",
        "fontSans": '"Avenir Next", -apple-system, BlinkMacSystemFont, "Helvetica Neue", sans-serif',
        "fontDisplay": '"New York", "Iowan Old Style", Georgia, "Palatino Linotype", serif',
        "fontSerif": '"New York", "Iowan Old Style", Georgia, serif',
        "fontMono": '"SF Mono", ui-monospace, Menlo, monospace',
        "displayWeight": 700,
        "displayTracking": "-0.015em",
    },
    {
        "id": "condensed_display",
        "name": "Condensed Display",
        "subtitle": "Tight condensed headline punch + clean sans body · High-impact stats",
        "fontSans": '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", sans-serif',
        "fontDisplay": '"DIN Condensed", "Avenir Next Condensed", "Arial Narrow", "Helvetica Neue", sans-serif',
        "fontSerif": 'Georgia, "Times New Roman", serif',
        "fontMono": '"SF Mono", ui-monospace, Menlo, monospace',
        "displayWeight": 800,
        "displayTracking": "0.015em",
    },
    {
        "id": "tabular_mono",
        "name": "Tabular Financial Mono",
        "subtitle": "Precision monospace headers & figures · Bloomberg terminal vibe",
        "fontSans": '-apple-system, BlinkMacSystemFont, "SF Pro Text", "Inter", sans-serif',
        "fontDisplay": '"SF Mono", "JetBrains Mono", ui-monospace, Menlo, monospace',
        "fontSerif": 'Georgia, "Times New Roman", serif',
        "fontMono": '"SF Mono", "JetBrains Mono", ui-monospace, Menlo, monospace',
        "displayWeight": 700,
        "displayTracking": "-0.02em",
    },
]

MOTION_SPRING_PRESETS = [
    {
        "id": "institutional",
        "name": "Institutional Crisp",
        "subtitle": "Measured executive weight — zero cartoon bounce",
        "dampingScale": 1.0,
        "stiffnessScale": 1.0,
        "speedScale": 1.0,
    },
    {
        "id": "snappy",
        "name": "Snappy Kinetic",
        "subtitle": "Fast, punchy entrances for high-retention hooks",
        "dampingScale": 0.9,
        "stiffnessScale": 1.38,
        "speedScale": 1.15,
    },
    {
        "id": "editorial",
        "name": "Vox Editorial Smooth",
        "subtitle": "Silky, deliberate documentary motion & camera pans",
        "dampingScale": 1.22,
        "stiffnessScale": 0.82,
        "speedScale": 0.88,
    },
]

MOTION_STYLE_PRESETS = [
    {
        "id": "royal_navy_gold",
        "name": "Royal Navy & Brushed Gold",
        "tagline": "Official Fundamentals of Investing channel identity",
        "builtin": True,
        "style": copy.deepcopy(DEFAULT_CONFIG["motion_style"]),
    },
    {
        "id": "vox_editorial",
        "name": "Vox Editorial Paper & Ink",
        "tagline": "Warm archival paper, halftone texture, vermilion & ochre editorial ink",
        "builtin": True,
        "style": {
            "preset_id": "vox_editorial",
            "font_pairing": "editorial_serif",
            "surface_mode": "editorial_paper",
            "spring_preset": "editorial",
            "glow_intensity": 0.14,
            "ribbon_enabled": False,
            "texture_intensity": 0.55,
            "border_weight": 2.0,
            "safe_area_padding": 12,
            "default_duration_sec": 7.0,
            "colors": {
                "bgDeep": "#E8E0D0",
                "bgNavy": "#F4EFE4",
                "bgCard": "rgba(255, 253, 248, 0.95)",
                "bgCardElevated": "rgba(255, 255, 252, 0.98)",
                "bgCardGlass": "rgba(247, 242, 232, 0.92)",
                "gold": "#D94826",
                "goldBright": "#E5A00D",
                "goldMid": "#B83B1D",
                "goldMuted": "#8C6D46",
                "bullish": "#168A66",
                "bearish": "#C9353B",
                "text": "#171923",
                "textMuted": "#525866",
            },
        },
    },
    {
        "id": "obsidian_terminal",
        "name": "Obsidian Terminal",
        "tagline": "Bloomberg-dark graphite glass with electric sky & tabular mono",
        "builtin": True,
        "style": {
            "preset_id": "obsidian_terminal",
            "font_pairing": "tabular_mono",
            "surface_mode": "institutional_glass",
            "spring_preset": "snappy",
            "glow_intensity": 0.24,
            "ribbon_enabled": False,
            "texture_intensity": 0.08,
            "border_weight": 1.5,
            "safe_area_padding": 0,
            "default_duration_sec": 6.0,
            "colors": {
                "bgDeep": "#06080C",
                "bgNavy": "#0C1018",
                "bgCard": "rgba(17, 22, 33, 0.94)",
                "bgCardElevated": "rgba(23, 30, 44, 0.96)",
                "bgCardGlass": "rgba(13, 17, 26, 0.88)",
                "gold": "#38BDF8",
                "goldBright": "#7DD3FC",
                "goldMid": "#0EA5E9",
                "goldMuted": "#64748B",
                "bullish": "#22C55E",
                "bearish": "#FB7185",
                "text": "#F8FAFC",
                "textMuted": "#94A3B8",
            },
        },
    },
    {
        "id": "emerald_private_wealth",
        "name": "Emerald Private Wealth",
        "tagline": "Deep forest slate with warm champagne gold & editorial serif",
        "builtin": True,
        "style": {
            "preset_id": "emerald_private_wealth",
            "font_pairing": "editorial_serif",
            "surface_mode": "institutional_glass",
            "spring_preset": "institutional",
            "glow_intensity": 0.30,
            "ribbon_enabled": True,
            "texture_intensity": 0.12,
            "border_weight": 2.0,
            "safe_area_padding": 0,
            "default_duration_sec": 6.5,
            "colors": {
                "bgDeep": "#04120F",
                "bgNavy": "#081E1A",
                "bgCard": "rgba(11, 35, 30, 0.92)",
                "bgCardElevated": "rgba(15, 45, 38, 0.94)",
                "bgCardGlass": "rgba(8, 28, 24, 0.86)",
                "gold": "#E6C27A",
                "goldBright": "#F5DCA3",
                "goldMid": "#C8A055",
                "goldMuted": "#9B8356",
                "bullish": "#34D399",
                "bearish": "#F87171",
                "text": "#F8FAFC",
                "textMuted": "#9BB8AF",
            },
        },
    },
]

_VALID_FONT_PAIRING_IDS = {p["id"] for p in MOTION_FONT_PAIRINGS}
_VALID_SPRING_PRESET_IDS = {p["id"] for p in MOTION_SPRING_PRESETS}
_VALID_SURFACE_MODES = ("institutional_glass", "editorial_paper")
_COLOR_KEYS = (
    "bgDeep", "bgNavy", "bgCard", "bgCardElevated", "bgCardGlass",
    "gold", "goldBright", "goldMid", "goldMuted",
    "bullish", "bearish", "text", "textMuted",
)
_COLOR_VAL_RE = re.compile(r"^(?:#[0-9a-fA-F]{3,8}|rgba?\([^)]{3,40}\))$")


def get_default_motion_style():
    """Return a deep copy of the default Royal Navy & Brushed Gold motion style tokens."""
    return copy.deepcopy(DEFAULT_CONFIG["motion_style"])


def normalize_motion_style(raw):
    """Sanitize and normalize a Motion Graphic Studio style token object."""
    base = get_default_motion_style()
    if not isinstance(raw, dict):
        return base

    preset_id = re.sub(r"[^a-z0-9_-]+", "_", str(raw.get("preset_id") or base["preset_id"]).strip().lower()).strip("_")
    base["preset_id"] = preset_id or "royal_navy_gold"

    fp = str(raw.get("font_pairing") or base["font_pairing"]).strip().lower()
    base["font_pairing"] = fp if fp in _VALID_FONT_PAIRING_IDS else base["font_pairing"]

    sm = str(raw.get("surface_mode") or base["surface_mode"]).strip().lower()
    base["surface_mode"] = sm if sm in _VALID_SURFACE_MODES else base["surface_mode"]

    sp = str(raw.get("spring_preset") or base["spring_preset"]).strip().lower()
    base["spring_preset"] = sp if sp in _VALID_SPRING_PRESET_IDS else base["spring_preset"]

    def _clamp_f(key, lo, hi, ndigits=2):
        try:
            v = float(raw.get(key, base[key]))
            base[key] = round(max(lo, min(hi, v)), ndigits)
        except (TypeError, ValueError):
            pass

    _clamp_f("glow_intensity", 0.0, 0.70, 2)
    _clamp_f("texture_intensity", 0.0, 1.0, 2)
    _clamp_f("border_weight", 1.0, 3.5, 2)
    _clamp_f("default_duration_sec", 3.5, 12.0, 1)
    try:
        base["safe_area_padding"] = max(0, min(48, int(round(float(raw.get("safe_area_padding", base["safe_area_padding"]))))))
    except (TypeError, ValueError):
        pass
    base["ribbon_enabled"] = bool(raw.get("ribbon_enabled", base["ribbon_enabled"]))

    raw_colors = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    for ck in _COLOR_KEYS:
        val = str(raw_colors.get(ck) or "").strip()
        if val and _COLOR_VAL_RE.match(val):
            base["colors"][ck] = val
    return base


def normalize_motion_template_rules(raw):
    """Sanitize per-template governance rules: {template_id: {enabled: bool, max_per_video: int|None}}."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    for tid, rule in raw.items():
        clean_tid = re.sub(r"[^a-z0-9_]+", "", str(tid or "").strip().lower())
        if not clean_tid or not isinstance(rule, dict):
            continue
        entry = {"enabled": bool(rule.get("enabled", True))}
        cap_raw = rule.get("max_per_video")
        if cap_raw in (None, "", 0, "0"):
            entry["max_per_video"] = None
        else:
            try:
                entry["max_per_video"] = max(1, min(20, int(cap_raw)))
            except (TypeError, ValueError):
                entry["max_per_video"] = None
        out[clean_tid] = entry
    return out


def normalize_custom_motion_presets(raw):
    """Sanitize user-saved custom Motion Studio presets."""
    if not isinstance(raw, list):
        return []
    out = []
    seen = {p["id"] for p in MOTION_STYLE_PRESETS}
    for idx, item in enumerate(raw[:24]):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or f"Custom Preset {idx + 1}").strip()[:48]
        if not name:
            continue
        raw_id = str(item.get("id") or name).strip().lower()
        slug = re.sub(r"[^a-z0-9_-]+", "_", raw_id).strip("_") or f"custom_{idx + 1}"
        base_slug = slug
        n = 2
        while slug in seen:
            slug = f"{base_slug}_{n}"
            n += 1
        seen.add(slug)
        style = normalize_motion_style(item.get("style"))
        style["preset_id"] = slug
        out.append({
            "id": slug,
            "name": name,
            "tagline": str(item.get("tagline") or "Custom saved style preset").strip()[:96],
            "builtin": False,
            "style": style,
        })
    return out


def list_all_motion_presets(config=None):
    """Return built-in + custom Motion Studio presets."""
    cfg = config if isinstance(config, dict) else load_config()
    builtins = copy.deepcopy(MOTION_STYLE_PRESETS)
    customs = normalize_custom_motion_presets(cfg.get("motion_custom_presets"))
    return builtins + customs


def resolve_motion_style(config=None, preset_override_id=""):
    """Resolve the active motion style tokens (channel default or per-video preset override)."""
    cfg = config if isinstance(config, dict) else load_config()
    override = str(preset_override_id or "").strip().lower()
    if override and override != "default":
        for p in list_all_motion_presets(cfg):
            if p["id"] == override:
                return normalize_motion_style(p["style"])
    return normalize_motion_style(cfg.get("motion_style"))


def motion_style_signature(style):
    """Deterministic short hash of normalized motion style tokens (used for render cache invalidation)."""
    norm = normalize_motion_style(style)
    # Exclude non-visual metadata like preset_id & default_duration_sec from pixel hash
    visual_payload = {
        "font_pairing": norm["font_pairing"],
        "surface_mode": norm["surface_mode"],
        "spring_preset": norm["spring_preset"],
        "glow_intensity": norm["glow_intensity"],
        "ribbon_enabled": norm["ribbon_enabled"],
        "texture_intensity": norm["texture_intensity"],
        "border_weight": norm["border_weight"],
        "safe_area_padding": norm["safe_area_padding"],
        "colors": norm["colors"],
    }
    raw = json.dumps(visual_payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


def is_default_motion_style(style):
    """Return True if the visual tokens match the exact default Royal Navy & Brushed Gold brand kit."""
    if not isinstance(style, dict) or not style:
        return True
    return motion_style_signature(style) == motion_style_signature(get_default_motion_style())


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


# Settings are one JSON document written by several threads (Flask requests, the WhatsApp /
# Auto-Live watcher, Prompter). Every load -> change -> save must hold this lock, otherwise the
# slower writer silently reverts the faster one's change.
CONFIG_LOCK = threading.RLock()


def config_transaction(fn):
    """Run a load_config() -> save_config() function as one atomic settings update."""
    @functools.wraps(fn)
    def _locked(*args, **kwargs):
        with CONFIG_LOCK:
            return fn(*args, **kwargs)
    return _locked


# Nobody is there to approve what the Antigravity AI wants to run. It may list a folder and read files; one other command, even a
# calendar, ends its run with an empty answer.
AGY_RULES = (
    "\n\nFILES AND COMMANDS: only open files inside your workspace folder. Everything else (Downloads, Desktop, other folders) is refused and ends this run "
    "without an answer, so never open it, even when a note or a log gives its path. A script or text given above is all there is of it: don't look for its file. "
    "If you need to see what is in a workspace folder, a plain `ls` works. "
    "Any other shell command (find, grep, cat, python, cal, date) is refused too and ends this run, so never use one. "
    "If something isn't where you expect it, go on without it."
)
AGY_GO_ON = (
    "You stopped before giving the answer, because you tried to open a file or run a command that isn't allowed here. Do not try it again. "
    "Use no more tools: no files and no shell commands, not even `ls`. With what you have already read, do what you were asked and give the full answer now. "
    "Leave out what you couldn't check, and never fill it in from memory."
)
AGY_NO_COMMANDS = (
    "\n\nYOUR LAST TRY ENDED WITHOUT AN ANSWER because it did something that isn't allowed. Run no shell commands at all this time, not even `ls`, "
    "and open nothing outside your workspace folder. Use what is written above and workspace files whose exact path you know, then give the answer."
)
AGY_NO_TOOLS = (
    "\n\nYOUR LAST TRY ENDED WITHOUT AN ANSWER because it did something that isn't allowed. Use no tools at all this time: no files and no shell commands, not even `ls`. "
    "Everything you may use is written above. Leave out what isn't there, never fill it in from memory, and give the answer now."
)


def current_claude(name: Any) -> str:
    """The Claude model to ask. Ones Anthropic has switched off become today's."""
    name = str(name or "").strip()
    if name and not _CLAUDE_GONE.match(name):
        return name
    return "claude-opus-5-6" if "opus" in name else CLAUDE_MODEL


def load_config():
    if CONFIG_PATH.exists():
        # Migrate existing ordinary files on first use. Never chmod a symlink.
        if not CONFIG_PATH.is_symlink() and CONFIG_PATH.stat().st_mode & 0o077:
            os.chmod(CONFIG_PATH, 0o600, follow_symlinks=False)
        try:
            with open(CONFIG_PATH) as f:
                saved = json.load(f)
            if not isinstance(saved, dict):
                raise ValueError("settings file is not a JSON object")
            # Deep copy: callers mutate nested settings and must never edit DEFAULT_CONFIG itself.
            merged = {**copy.deepcopy(DEFAULT_CONFIG), **saved}
            merged["title_lab_claude_model"] = current_claude(merged.get("title_lab_claude_model"))
            if str(merged.get("motion_director_model") or "").startswith("claude"):
                merged["motion_director_model"] = current_claude(merged["motion_director_model"])
            merged["content_tiers"] = normalize_content_tiers(merged.get("content_tiers"))
            merged["motion_style"] = normalize_motion_style(merged.get("motion_style"))
            merged["motion_template_rules"] = normalize_motion_template_rules(merged.get("motion_template_rules"))
            merged["motion_custom_presets"] = normalize_custom_motion_presets(merged.get("motion_custom_presets"))
            return merged
        except (ValueError, OSError):
            # Readers fall back to defaults. save_config() preserves the unreadable file
            # before anything is written over it, so keys and settings stay recoverable.
            pass
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["content_tiers"] = get_default_content_tiers()
    cfg["motion_style"] = get_default_motion_style()
    cfg["motion_template_rules"] = {}
    cfg["motion_custom_presets"] = []
    return cfg


def _preserve_unparseable_config(path):
    """Keep a damaged settings file as config.corrupt-*.json before it is replaced.

    load_config() returns defaults for a damaged file, so without this the next save would
    permanently erase every API key and preference. An unreadable file (I/O or permission
    error) raises instead: overwriting settings we could not read is never safe.
    """
    if not path.exists():
        return
    raw = path.read_bytes()
    try:
        if isinstance(json.loads(raw.decode("utf-8")), dict):
            return
    except ValueError:
        pass
    if not raw.strip():
        return
    backup = path.with_name(f"{path.stem}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}")
    shutil.copy2(path, backup)
    os.chmod(backup, 0o600)


@config_transaction
def save_config(config):
    """Publish only a complete settings file, private from creation on macOS."""
    path = Path(CONFIG_PATH)
    _preserve_unparseable_config(path)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".settings-", delete=False) as f:
            tmp = Path(f.name)
            json.dump(config, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
