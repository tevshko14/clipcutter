"""ClipCutter AI Thumbnail Studio — Curated Visual Memory, Hybrid Rough Composer & Multi-LLM Arena.

Combines:
  1. Curated Visual Memory (anti-drift):
     - My YT Winners synced from youtube_analytics_latest.csv (with real CTR%, views, impressions & Golden Style pins)
     - Competitor Swipe File (YouTube URL auto-import or image upload, tagged by archetype)
     - Brand Kit (real transparent headshots tagged by emotion/direction, reusable studio backgrounds,
       ticker logos via cc_motion.fetch_ticker_logo, upgraded 1920x1080 video slide PNGs, Semi-Locked Style DNA)
  2. Hybrid Rough Composition -> AI Polish + Clean-Plate Pixel-Locked Headshot Composite:
     - Tevis places/drags/swaps ingredients on a 16:9 canvas (seeded from proven archetype skeletons)
     - Clean-Plate Lock mode: AI elevates the graphic/typography/scene with an empty host zone -> PIL composites
       Tevis's exact untouched transparent PNG headshot pixel-for-pixel (0% AI face distortion!) + saves clean plate for Canva
     - Full AI mode: Multimodal AI blends headshot + ingredients together
  3. Stage A: Anti-Anchored 3-LLM Concept Race (Claude CLI vs Gemini API vs ChatGPT Codex CLI, $0 extra API)
  4. Stage B & C: Multimodal Image Render (Gemini Image Gen + OpenAI gpt-image-1 + 1-click ChatGPT Bridge),
     Iterative v1->v2->v3 Taste Refinement Filmstrip, Vision CTR Audit, and Top-3 YouTube Test & Compare Export.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from cc_config import APP_DIR, load_config, save_config, config_transaction
from cc_db import row_to_dict, rows_to_list, with_db, safe_json as _safe_json
from cc_log import log
import cc_work
import cc_cutout as cutout
import cc_upscale as upscaler
import cc_title_lab as tlab

# ---------- Storage Paths ----------

THUMB_ROOT = APP_DIR / "thumbnail_studio"
WINNERS_DIR = THUMB_ROOT / "winners"
COMPETITORS_DIR = THUMB_ROOT / "competitors"
ASSETS_DIR = THUMB_ROOT / "assets"
ORIGINALS_DIR = ASSETS_DIR / "_originals"
HEADSHOTS_DIR = ASSETS_DIR / "headshots"
BACKGROUNDS_DIR = ASSETS_DIR / "backgrounds"
FOREGROUNDS_DIR = ASSETS_DIR / "foregrounds"
GENERATIONS_DIR = THUMB_ROOT / "generations"
BRIDGES_DIR = THUMB_ROOT / "chatgpt_bridges"
SHORT_COVERS_DIR = THUMB_ROOT / "short_covers"

for _d in (
    THUMB_ROOT, WINNERS_DIR, COMPETITORS_DIR, ASSETS_DIR, ORIGINALS_DIR,
    HEADSHOTS_DIR, BACKGROUNDS_DIR, FOREGROUNDS_DIR, GENERATIONS_DIR, BRIDGES_DIR,
    SHORT_COVERS_DIR,
):
    _d.mkdir(parents=True, exist_ok=True)


# ---------- Locked Brand Palettes & Archetypes ----------

BRAND_PALETTES: List[Dict[str, Any]] = [
    {
        "id": "royal_navy_gold",
        "name": "Royal Navy & Gold",
        "mood": "Institutional authority & flagship channel brand",
        "bg_deep": "#03061C",
        "bg_center": "#0D1E4D",
        "accent": "#E3AD5B",
        "accent_bright": "#F3CC7E",
        "verdict_box": "#E62020",
        "verdict_bull": "#14A44D",
        "rim_rgb": [120, 175, 255],
    },
    {
        "id": "micron_tech_blue",
        "name": "Deep Tech Blue",
        "mood": "Semiconductors, AI hardware, earnings catalysts",
        "bg_deep": "#050D22",
        "bg_center": "#0E3570",
        "accent": "#38BDF8",
        "accent_bright": "#7DD3FC",
        "verdict_box": "#E62020",
        "verdict_bull": "#2BE36F",
        "rim_rgb": [56, 189, 248],
    },
    {
        "id": "sofi_teal",
        "name": "Studio Teal",
        "mood": "Fintech, SoFi, crisp high-contrast editorial",
        "bg_deep": "#022030",
        "bg_center": "#0082AD",
        "accent": "#22D3EE",
        "accent_bright": "#FFFFFF",
        "verdict_box": "#E62020",
        "verdict_bull": "#14A44D",
        "rim_rgb": [56, 200, 245],
    },
    {
        "id": "bullish_emerald",
        "name": "Bullish Emerald",
        "mood": "Breakouts, personal buys, massive upside",
        "bg_deep": "#03130C",
        "bg_center": "#0E5A36",
        "accent": "#2BE36F",
        "accent_bright": "#CBF43A",
        "verdict_box": "#14A44D",
        "verdict_bull": "#2BE36F",
        "rim_rgb": [43, 227, 111],
    },
    {
        "id": "crash_crimson",
        "name": "Warning Crimson",
        "mood": "Sell-offs, short reports, risks, red flags",
        "bg_deep": "#0D0304",
        "bg_center": "#5C1216",
        "accent": "#FF3B30",
        "accent_bright": "#FCA5A5",
        "verdict_box": "#E62020",
        "verdict_bull": "#FF3B30",
        "rim_rgb": [255, 80, 75],
    },
    {
        "id": "obsidian_minimal",
        "name": "Obsidian Contrast",
        "mood": "Minimal dark studio, high-pop yellow/white hook",
        "bg_deep": "#07090E",
        "bg_center": "#182030",
        "accent": "#FACC15",
        "accent_bright": "#FFFFFF",
        "verdict_box": "#E62020",
        "verdict_bull": "#14A44D",
        "rim_rgb": [180, 195, 220],
    },
]

PALETTE_BY_ID = {p["id"]: p for p in BRAND_PALETTES}

THUMB_ARCHETYPES: List[Dict[str, Any]] = [
    {
        "id": "face_stat",
        "name": "Face + Big Proof",
        "desc": "Tevis right, ticker/hook top-left, chart or proof card bottom-left (zero timestamp clash)",
        "default_slots": {
            "headshot": {"x": 58, "y": 7, "w": 42, "h": 93, "flipX": False},
            "logo": {"x": 4, "y": 5, "w": 22, "h": 14},
            "headline": {"x": 4, "y": 21, "w": 52, "h": 34},
            "proof": {"x": 4, "y": 56, "w": 48, "h": 37},
        },
    },
    {
        "id": "big_stat_hero",
        "name": "Stat Hero",
        "desc": "Giant $35B / -54% hero number + slanted verdict bar left, Tevis right",
        "default_slots": {
            "headshot": {"x": 59, "y": 6, "w": 41, "h": 94, "flipX": False},
            "logo": {"x": 5, "y": 6, "w": 26, "h": 15},
            "proof": {"x": 4, "y": 24, "w": 50, "h": 34},
            "headline": {"x": 4, "y": 60, "w": 52, "h": 32},
        },
    },
    {
        "id": "filing_zoom",
        "name": "Calendar / Filing",
        "desc": "Ticker top-left, angled calendar/filing/headline mid-left, punchy verdict bottom-left, Tevis right",
        "default_slots": {
            "headshot": {"x": 57, "y": 7, "w": 43, "h": 93, "flipX": False},
            "logo": {"x": 5, "y": 4, "w": 28, "h": 11},
            "proof": {"x": 5, "y": 17, "w": 45, "h": 46},
            "headline": {"x": 4, "y": 65, "w": 52, "h": 30},
        },
    },
    {
        "id": "split_versus",
        "name": "Split Versus",
        "desc": "Bold 2-word hook top-left, two rival logos/metrics side-by-side mid-left, Tevis right",
        "default_slots": {
            "headshot": {"x": 59, "y": 8, "w": 41, "h": 92, "flipX": False},
            "logo": {"x": 4, "y": 5, "w": 24, "h": 11},
            "proof": {"x": 4, "y": 49, "w": 52, "h": 42},
            "headline": {"x": 4, "y": 8, "w": 54, "h": 36},
        },
    },
    {
        "id": "ceo_confrontation",
        "name": "CEO Split",
        "desc": "Tevis left looking toward CEO/public figure right, crisp centered hook top",
        "default_slots": {
            "headshot": {"x": 0, "y": 14, "w": 38, "h": 86, "flipX": False},
            "proof": {"x": 60, "y": 8, "w": 40, "h": 92},
            "logo": {"x": 4, "y": 4, "w": 16, "h": 10},
            "headline": {"x": 24, "y": 8, "w": 52, "h": 32},
        },
    },
    {
        "id": "chart_shock",
        "name": "Chart Shock",
        "desc": "Full-bleed dramatic chart sweep behind huge 2-word hook top-left, Tevis right",
        "default_slots": {
            "headshot": {"x": 58, "y": 8, "w": 42, "h": 92, "flipX": False},
            "logo": {"x": 4, "y": 5, "w": 24, "h": 11},
            "headline": {"x": 4, "y": 18, "w": 52, "h": 34},
            "proof": {"x": 4, "y": 53, "w": 52, "h": 41},
        },
        "default_prop": "live_chart",
        "default_text_style": "skewed_slab",
    },
    {
        "id": "no_face_editorial",
        "name": "Clean No-Face",
        "desc": "Zero headshot — crisp institutional wordmark, centered visual proof/chart, bold verdict bar",
        "no_face": True,
        "default_slots": {
            "headshot": {"x": 58, "y": 8, "w": 42, "h": 92, "flipX": False},
            "logo": {"x": 5, "y": 6, "w": 30, "h": 12},
            "headline": {"x": 5, "y": 24, "w": 44, "h": 54},
            "proof": {"x": 50, "y": 14, "w": 45, "h": 72},
        },
        "default_prop": "live_chart",
        "default_text_style": "institutional_gold",
    },
]

THUMB_TEXT_STYLES: List[Dict[str, str]] = [
    {
        "id": "skewed_slab",
        "name": "Skewed Slab",
        "desc": "White condensed Line 1 + sharp crimson/green box ONLY on key Line 2 (NOT [GOOD], FORCE [SELLING], WATCH THIS [DATE])",
        "prompt": "Ultra-bold condensed uppercase white top headline + sharp slightly slanted high-contrast verdict box behind Line 2 ONLY with crisp 3D drop shadow.",
    },
    {
        "id": "two_tone_split",
        "name": "Two-Tone Split",
        "desc": "Giant white Line 1 + vivid green/gold/orange Line 2 with NO box (DEBT FEARS / OVER?, WORTH THE / HYPE?, BUY NOW / +432%)",
        "prompt": "Heavy condensed uppercase white Line 1 + bright vivid verdict-colored Line 2 (neon green, warm orange, or gold) with ZERO background box and crisp dark drop shadow.",
    },
    {
        "id": "word_behind_face",
        "name": "Word Behind Face",
        "desc": "Massive full-bleed 1-2 word statement spanning behind centered host (GAIN, PAIN, IT'S TIME)",
        "prompt": "Monumental full-width condensed uppercase single word (or 2 split words) spanning behind the centered host's shoulders with high-contrast dramatic backlighting.",
    },
    {
        "id": "institutional_gold",
        "name": "Gold Authority",
        "desc": "Flagship Royal Navy & brushed gold metallic headline with crisp hairline rule",
        "prompt": "Clean institutional wide uppercase white headline with metallic brushed gold (#E3AD5B) accent on Line 2 and refined editorial shadow.",
    },
    {
        "id": "outlined_giant",
        "name": "Giant Outlined",
        "desc": "Massive heavy-stroked statement headline + glowing accent highlight ($950 / $3000)",
        "prompt": "Monumental extra-heavy uppercase display text with crisp dark stroke outline and bright accent glow on the focal hook word.",
    },
    {
        "id": "breaking_tape",
        "name": "Breaking Tape",
        "desc": "High-urgency financial wire / SEC alert strip with yellow/red highlight",
        "prompt": "Financial breaking-news graphic style: bold black-on-amber or white-on-crimson sharp tape bar with crisp high-urgency editorial typography.",
    },
    {
        "id": "minimal_editorial",
        "name": "Clean Minimal",
        "desc": "Restrained sharp white condensed caps letting the vector chart or visual proof dominate (AI BREAKS CRYPTO, NOV 2024 LEVELS, BOTTOM?)",
        "prompt": "Minimalist high-contrast white condensed uppercase headline with zero boxes, letting the vector chart and circled turning point dominate.",
    },
]

# Complete 17-item labeled Visual Component Library (drawn from Tevis's 13 Crisp Winners + 7 Future Investing Benchmarks + 43-Page Teardown)
THUMB_PROP_PRESETS: List[Dict[str, str]] = [
    {"id": "v_dip_chart", "cat": "charts", "name": "V-Bottom Dip Chart", "desc": "Red falling line -> glowing white dot at low -> bright green rebound line + curved arrow (BUY NOW +432%, NVIDIA BOTTOM?)"},
    {"id": "crash_cliff_chart", "cat": "charts", "name": "Crash Cliff Drop", "desc": "Clean 6% dark grid + crimson price line plunging vertically at right + white oval circle + curved arrow (AI BREAKS CRYPTO)"},
    {"id": "support_level_chart", "cat": "charts", "name": "200-DMA / Support", "desc": "Neon-green/candlestick trend + horizontal support line + yellow/white circled touchpoints + curved arrow (NEBIUS 200-DMA, NOV 2024 LEVELS)"},
    {"id": "cutoff_line_chart", "cat": "charts", "name": "Index Cutoff Line", "desc": "Dark chart card + dashed white threshold line (INDEX CUTOFF) + red line circled underneath (FORCE SELLING)"},
    {"id": "projection_curve", "cat": "charts", "name": "Dashed Projection", "desc": "Solid blue actuals -> orange dashed exponential curve ($1T->$4T) + white oval on peak + curved arrow (HYPERSCALER CAPEX)"},
    {"id": "bar_growth_chart", "cat": "charts", "name": "Ascending Bars", "desc": "Crisp glowing vertical bars climbing right + optional warning red circle or red trend arrow (ANTHROPIC, ETH/BMNR, Bloom Energy)"},
    {"id": "live_chart", "cat": "charts", "name": "Live Yahoo Chart", "desc": "Real Yahoo Finance 1M/3M/6M/1Y price trace with glowing line and live % change badge"},
    {"id": "scorecard_card", "cat": "cards", "name": "Scorecard / Checklist", "desc": "Dark glass tilted scorecard card showing 7/11 verdict badge + green checkmarks & red X bars (Prediction Reviews)"},
    {"id": "multi_drop_cards", "cat": "cards", "name": "Multi-Drop Cards", "desc": "3-4 tilted dark crimson cards showing -35% / -58% / -38% / -52% downward badges (DON'T WAIT / Insane Discounts)"},
    {"id": "blurred_trades", "cat": "cards", "name": "Blurred Trade Log", "desc": "Dark blurred brokerage order list with neon-green oval (BOUGHT THIS) top & red oval (SOLD THIS) bottom"},
    {"id": "position_card", "cat": "cards", "name": "My Position Card", "desc": "Dark charcoal card with green/red border, MY POSITION / BUYING pill, ticker & $100K+ stake"},
    {"id": "calendar", "cat": "cards", "name": "Catalyst Calendar", "desc": "Tilted dark-header cream calendar with red oval around $35B / date + curved white arrow (Micron WATCH THIS DATE)"},
    {"id": "sec_filing", "cat": "cards", "name": "SEC / News Tear", "desc": "Angled white Form 10-K / News headline card with red tag & yellow highlight strip"},
    {"id": "stat_hero", "cat": "brand", "name": "Giant Stat Plate", "desc": "Monumental $35B / +66% / -54% glowing hero stat centerpiece"},
    {"id": "versus_card", "cat": "brand", "name": "VS Matchup Cards", "desc": "Side-by-side Tier 1-4 brand wordmarks with glowing VS divider (max 2 logos)"},
    {"id": "custom_image", "cat": "brand", "name": "Slide / CEO Cutout", "desc": "Phase 3 1080p slide, Fiscal.ai chart screenshot, or CEO photo with 1-click Remove BG"},
    {"id": "none", "cat": "brand", "name": "Clean / Word Only", "desc": "No proof card — pure wordmark + bold typography or massive word behind face (CoreWeave, GAIN, PAIN)"},
]

# First-Class Callout Annotations (Circled Highlights & Pointing Arrows — used across 32%+ of winners & nearly all chart thumbnails!)
THUMB_CALLOUT_PRESETS: List[Dict[str, str]] = [
    {"id": "curved_arrow", "name": "Curved Arrow", "default_color": "red", "desc": "Bold hand-drawn curved callout arrow directing the viewer's eye straight to the dip, turning point, or card"},
    {"id": "straight_arrow", "name": "Straight Arrow", "default_color": "green", "desc": "Crisp directional vector arrow showing sharp breakout, plunge, or A->B connection"},
    {"id": "hand_oval", "name": "Circled Oval", "default_color": "white", "desc": "High-contrast hand-drawn oval highlighting a crash cliff, peak projection, date, or chart turning point (stretchable tall or wide)"},
    {"id": "target_ring", "name": "Target Ring", "default_color": "yellow", "desc": "Glowing circular ring pinpointing an exact trendline touchpoint or buy-the-dip dot (e.g. 200-DMA touch)"},
]

# Tier 1-4 Official Brand Library (with series banner colors + official SimpleIcons vector support!)
TICKER_BRANDS: Dict[str, Dict[str, Any]] = {
    # Tier 1 — Core Anchors
    "SOFI": {"tier": 1, "name": "SoFi", "accent": "#00A2C7", "banner_bg": "#00A2C7", "banner_fg": "#FFFFFF", "style": "clean", "mark": "sofi_dots"},
    "BMNR": {"tier": 1, "name": "BMNR", "accent": "#14A44D", "banner_bg": "#14A44D", "banner_fg": "#FFFFFF", "style": "wide", "mark": "diamond"},
    "NBIS": {"tier": 1, "name": "NEBIUS", "accent": "#CBF43A", "banner_bg": "#CBF43A", "banner_fg": "#090B10", "style": "tech", "mark": "nebius_n"},
    # Tier 2 — Validation Cohort
    "MU": {"tier": 2, "name": "micron", "accent": "#2E8BFF", "banner_bg": "#0D2D6B", "banner_fg": "#FFFFFF", "style": "lower", "mark": "orbit"},
    "ONDS": {"tier": 2, "name": "ONDAS", "accent": "#38BDF8", "banner_bg": "#0C3258", "banner_fg": "#FFFFFF", "style": "wide", "mark": "bars"},
    "RKLB": {"tier": 2, "name": "ROCKET LAB", "accent": "#EF4444", "banner_bg": "#141824", "banner_fg": "#FFFFFF", "style": "wide", "mark": "slash"},
    "NOW": {"tier": 2, "name": "servicenow", "accent": "#62D84E", "banner_bg": "#0A2A22", "banner_fg": "#FFFFFF", "style": "lower", "mark": "ring"},
    "TTWO": {"tier": 2, "name": "TAKE-TWO", "accent": "#F59E0B", "banner_bg": "#1F1A10", "banner_fg": "#FFFFFF", "style": "wide", "mark": "bars"},
    # Tier 3 — Crypto & Benchmarks
    "BTC": {"tier": 3, "name": "BITCOIN", "accent": "#F7931A", "banner_bg": "#F7931A", "banner_fg": "#090B10", "style": "wide", "mark": "diamond"},
    "ETH": {"tier": 3, "name": "ETHEREUM", "accent": "#627EEA", "banner_bg": "#2B3A8A", "banner_fg": "#FFFFFF", "style": "wide", "mark": "diamond"},
    "SPY": {"tier": 3, "name": "S&P 500", "accent": "#22C55E", "banner_bg": "#0E3B22", "banner_fg": "#FFFFFF", "style": "wide", "mark": "bars"},
    "QQQ": {"tier": 3, "name": "NASDAQ 100", "accent": "#38BDF8", "banner_bg": "#0B2948", "banner_fg": "#FFFFFF", "style": "wide", "mark": "bars"},
    # Tier 4 — Mega-Cap & AI Infrastructure
    "NVDA": {"tier": 4, "name": "NVIDIA", "accent": "#76B900", "banner_bg": "#76B900", "banner_fg": "#090B10", "style": "wide", "mark": "eye"},
    "CRWV": {"tier": 4, "name": "CoreWeave", "accent": "#0066FF", "banner_bg": "#0A1B45", "banner_fg": "#FFFFFF", "style": "clean", "mark": "cw_mark"},
    "AMZN": {"tier": 4, "name": "amazon", "accent": "#FF9900", "banner_bg": "#FF9900", "banner_fg": "#090B10", "style": "lower", "mark": "smile"},
    "MSFT": {"tier": 4, "name": "Microsoft", "accent": "#00A4EF", "banner_bg": "#0C2B46", "banner_fg": "#FFFFFF", "style": "clean", "mark": "grid"},
    "META": {"tier": 4, "name": "Meta", "accent": "#0081FB", "banner_bg": "#0064E0", "banner_fg": "#FFFFFF", "style": "clean", "mark": "infinity"},
    "GOOGL": {"tier": 4, "name": "Google", "accent": "#4285F4", "banner_bg": "#152B58", "banner_fg": "#FFFFFF", "style": "clean", "mark": "ring"},
    "GOOG": {"tier": 4, "name": "Google", "accent": "#4285F4", "banner_bg": "#152B58", "banner_fg": "#FFFFFF", "style": "clean", "mark": "ring"},
    "TSLA": {"tier": 4, "name": "TESLA", "accent": "#E82127", "banner_bg": "#CC1B20", "banner_fg": "#FFFFFF", "style": "wide", "mark": "slash"},
    "AMD": {"tier": 4, "name": "AMD", "accent": "#ED1C24", "banner_bg": "#14161D", "banner_fg": "#FFFFFF", "style": "wide", "mark": "corner"},
    "PLTR": {"tier": 4, "name": "PALANTIR", "accent": "#E2E8F0", "banner_bg": "#151924", "banner_fg": "#FFFFFF", "style": "wide", "mark": "ring"},
    "ORCL": {"tier": 4, "name": "ORACLE", "accent": "#F80000", "banner_bg": "#C80000", "banner_fg": "#FFFFFF", "style": "wide", "mark": "pill"},
    "AAPL": {"tier": 4, "name": "Apple", "accent": "#E2E8F0", "banner_bg": "#181B24", "banner_fg": "#FFFFFF", "style": "clean", "mark": "dot"},
    "AVGO": {"tier": 4, "name": "BROADCOM", "accent": "#CC092F", "banner_bg": "#9E0925", "banner_fg": "#FFFFFF", "style": "wide", "mark": "ring"},
    "TSM": {"tier": 4, "name": "TSMC", "accent": "#EF4444", "banner_bg": "#3A1215", "banner_fg": "#FFFFFF", "style": "wide", "mark": "grid"},
    "HOOD": {"tier": 4, "name": "Robinhood", "accent": "#00C805", "banner_bg": "#00C805", "banner_fg": "#090B10", "style": "clean", "mark": "leaf"},
    "HIMS": {"tier": 4, "name": "hims", "accent": "#E3AD5B", "banner_bg": "#E3AD5B", "banner_fg": "#090B10", "style": "lower", "mark": "dot"},
    "COIN": {"tier": 4, "name": "coinbase", "accent": "#0052FF", "banner_bg": "#0052FF", "banner_fg": "#FFFFFF", "style": "lower", "mark": "ring"},
    "SPCX": {"tier": 4, "name": "SPACEX", "accent": "#FFFFFF", "banner_bg": "#0B0E17", "banner_fg": "#FFFFFF", "style": "wide", "mark": "slash"},
    "ANTHROPIC": {"tier": 4, "name": "ANTHROP\\C", "accent": "#D97757", "banner_bg": "#D97757", "banner_fg": "#090B10", "style": "wide", "mark": "none"},
    "OPENAI": {"tier": 4, "name": "OpenAI", "accent": "#10A37F", "banner_bg": "#10A37F", "banner_fg": "#FFFFFF", "style": "clean", "mark": "ring"},
    "INTC": {"tier": 4, "name": "intel.", "accent": "#0071C5", "banner_bg": "#0071C5", "banner_fg": "#FFFFFF", "style": "lower", "mark": "dot"},
    "NFLX": {"tier": 4, "name": "NETFLIX", "accent": "#E50914", "banner_bg": "#B80710", "banner_fg": "#FFFFFF", "style": "wide", "mark": "slash"},
    "ARM": {"tier": 4, "name": "arm", "accent": "#0091BD", "banner_bg": "#006989", "banner_fg": "#FFFFFF", "style": "lower", "mark": "dot"},
    "PANW": {"tier": 4, "name": "paloalto", "accent": "#FA582D", "banner_bg": "#C23B18", "banner_fg": "#FFFFFF", "style": "lower", "mark": "slash"},
    "CRWD": {"tier": 4, "name": "CROWDSTRIKE", "accent": "#FF3B30", "banner_bg": "#9E1410", "banner_fg": "#FFFFFF", "style": "wide", "mark": "slash"},
}

_SPARKLINE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

TASTE_PILLS: List[Dict[str, str]] = [
    {"id": "ultra_crisp", "label": "Zero Grain / Ultra-Crisp", "prompt": "Eliminate all film grain, surface noise, haze, and muddy mid-tones. Re-render with razor-sharp vector-crisp charts, ultra-clean edges, deep near-black (#070B14) outer field, and crisp studio polish."},
    {"id": "darker_bg", "label": "Darker Near-Black BG", "prompt": "Darken the outer background field to 40%+ near-black (#070B14) with a subtle bright spotlight behind the focal proof & face so contrast pops at 168px mobile width."},
    {"id": "bigger_text", "label": "Bigger Condensed Text", "prompt": "Make the headline 25% larger in ultra-bold condensed uppercase (Anton/Impact style), box ONLY the single key word, with crisp dark drop shadows."},
    {"id": "simpler", "label": "Less Clutter (1 Proof)", "prompt": "Strip out secondary icons, axis clutter, and busy background details. Keep ONLY the 2-4 word headline, 1 clean vector proof object, and strong dark depth."},
    {"id": "bullish_green", "label": "Green Bullish Verdict", "prompt": "Shift the verdict highlight and chart line to bright bullish green (#2BE36F / #14A44D) on near-black so the viewer reads upside in 0.2 seconds."},
    {"id": "warning_red", "label": "Red Warning Verdict", "prompt": "Shift the verdict highlight box (1 key word only) and chart accent to urgent warning red (#F61F1D) on dark red-tinted near-black."},
    {"id": "circle_arrow", "label": "White Circle & Arrow", "prompt": "Add a crisp hand-drawn white oval circle highlighting the exact turning point / anomaly on the chart or card, with a bold curved arrow pointing straight to it."},
]

COMPETITOR_TEARDOWN_LAWS = """43-PAGE COMPETITOR TEARDOWN & CRISP STUDIO LAWS (141 FINANCE THUMBNAILS + TEVIS'S 13 CRISP WINNERS):
1. ZERO GRAIN / VECTOR-CRISP QUALITY: Modern winners are razor-sharp with ZERO film grain, ZERO AI noise/haze, ZERO muddy mid-tones. Charts look like clean crisp vector graphics on thin 6% gridlines.
2. CONTRAST OVER COLOR (37%-50% NEAR-BLACK): Keep outer edges near-black (#070B14-#0B0C10) with a brighter spotlit center behind the proof & host (82% of winners). Only ~15-20% saturated accent color.
3. 2-4 WORDS MAX, 2 COLORS: Heavy condensed ALL CAPS (Anton/Impact/Montserrat Black). White + ONE verdict color. Box ONLY the single emotional key word (e.g. NOT [GOOD], FORCE [SELLING], WATCH THIS [DATE]) — NEVER box every line.
4. COLOR = VERDICT: Bright green (#2BE36F/#76FF03) on near-black = bullish/buy (41/53). Pure red (#F61F1D/#E62020) = warning/risk/sell (11/17). Red falling line -> white dot -> green rising line + curved arrow = buy the dip.
5. ONE PROOF OBJECT & ONE BACKGROUND IDEA: 1 chart (62% — line shows mood/direction, zero tiny unreadable axes), 1 crisp wordmark (41% — often replaces a word), or 1 circled calendar/trade card + curved arrow (32%). Max 2 logos (3+ logos underperform).
6. TITLE & THUMBNAIL SPLIT THE JOB (57% ZERO OVERLAP): Never repeat title words on the thumbnail! Title explains the story; thumbnail delivers the visual anomaly, stakes, or verdict.
7. HOST & BIG NAME RULES: Calm direct stare or 1 purposeful gesture (hand on chin = skeptical, eyes toward CEO/chart) at ~60%+ frame height with bright clean front light and subtle ambient separation (NO thick white outline, NO waxy AI repaint). Use CEO cutout (e.g. Jensen Huang) when news is about them.
8. BOTTOM-RIGHT 280x120 SAFE ZONE: Keep all headline text & key numbers out of the bottom-right YouTube timestamp corner."""

# Private/non-ETF tickers that must NEVER pull unrelated ETF icons from Parqet
PRIVATE_OR_NON_ETF_TICKERS = {"SPCX", "SPACEX", "ANTHROPIC", "OPENAI", "STRIPE", "DATABRICKS", "ANDURIL", "XAI"}

# Permanent face-free Option D Typography Reference Swatch (locks chunky modern athletic grotesque across every render)
TYPO_ANCHOR_D_PATH = Path(__file__).resolve().parent / "brand_assets" / "typo_anchor_D_swatch.png"
STUDIO_PACKS_DIR = Path(__file__).resolve().parent / "brand_assets" / "studio_packs"

STUDIO_BACKDROP_PACK: List[Dict[str, str]] = [
    {"id": "data_center", "label": "AI Data Center", "file": "bg_bokeh_datacenter.png"},
    {"id": "silicon_circuit", "label": "Silicon / Chip", "file": "bg_bokeh_silicon.png"},
    {"id": "space_launchpad", "label": "Space / Launch", "file": "bg_bokeh_space.png"},
    {"id": "macro_fed", "label": "Macro / Wall St", "file": "bg_bokeh_macro.png"},
]

STUDIO_GRID_PACK: List[Dict[str, str]] = [
    {"id": "grid_obsidian", "label": "Obsidian Grid", "file": "bg_grid_obsidian.png"},
    {"id": "grid_royal_navy", "label": "Royal Navy", "file": "bg_grid_royal_navy.png"},
    {"id": "grid_perspective", "label": "3D Horizon", "file": "bg_grid_perspective.png"},
    {"id": "grid_dot_beam", "label": "Dot Matrix", "file": "bg_grid_dot_beam.png"},
]

STUDIO_PROP_PACK: List[Dict[str, str]] = [
    {"id": "prop_mystery_chip", "label": "3D ? AI Chip", "focal_type": "mystery_object", "file": "prop_mystery_chip.png"},
    {"id": "prop_sec_filing", "label": "SEC Form 10-Q", "focal_type": "document_quote", "file": "prop_sec_filing.png"},
    {"id": "prop_catalyst_calendar", "label": "Catalyst Card", "focal_type": "document_quote", "file": "prop_catalyst_calendar.png"},
]


def _list_studio_packs() -> Dict[str, List[Dict[str, str]]]:
    backdrops = []
    for item in STUDIO_BACKDROP_PACK:
        p = STUDIO_PACKS_DIR / item["file"]
        if p.is_file():
            backdrops.append({**item, "image_path": str(p)})
    grids = []
    for item in STUDIO_GRID_PACK:
        p = STUDIO_PACKS_DIR / item["file"]
        if p.is_file():
            grids.append({**item, "image_path": str(p)})
    props = []
    for item in STUDIO_PROP_PACK:
        p = STUDIO_PACKS_DIR / item["file"]
        if p.is_file():
            props.append({**item, "image_path": str(p)})
    return {"backdrops": backdrops, "grids": grids, "props": props}

# Tevis's 5 Cyclable Thumbnail Building Blocks (Long-Form YouTube Standard)
COMPONENT_OPTIONS: Dict[str, Any] = {
    "background_modes": [
        {"id": "dark_grid", "label": "Dark Grid", "desc": "Deep near-black obsidian/navy with subtle 6% editorial grid — #1 default for charts, docs, and clean graphics"},
        {"id": "topic_scene", "label": "Topic Bokeh (Dark)", "desc": "Deeply darkened f/1.4 bokeh topic scene (55-65% near-black shadows) so foreground text & face pop cleanly"},
        {"id": "studio_mood", "label": "Studio Spotlight", "desc": "Minimal dark cinema studio with subtle harmonized directional spotlight — clean zero-distraction fallback"},
    ],
    "topic_scene_presets": [
        {"id": "auto", "label": "Auto from Script", "prompt": ""},
        {"id": "data_center", "label": "AI Data Center", "prompt": "Deeply darkened AI GPU data center server corridor with heavy f/1.4 bokeh and faint distant rack LED pinpoints"},
        {"id": "silicon_circuit", "label": "Silicon / Circuit", "prompt": "Deeply darkened macro semiconductor wafer & circuit board bokeh receding into near-black shadows"},
        {"id": "space_launchpad", "label": "Space / Launchpad", "prompt": "Deeply darkened night rocket launchpad / orbital horizon with heavy shallow bokeh and subtle atmospheric light"},
        {"id": "macro_fed", "label": "Macro / Wall St", "prompt": "Deeply darkened institutional marble/trading-floor bokeh receding into near-black shadows"},
    ],
    "pop_glows": [
        {"id": "back_glow_halo", "label": "Back-Glow Halo (Default)", "desc": "HS-C Locked: rich smooth atmospheric colored back-glow halo behind head & dark blazer harmonized to the palette for crisp foreground contrast"},
        {"id": "neutral_backlight", "label": "Neutral Backlight", "desc": "Clean subtle cool-white studio backlight directly behind head & shoulders without color tint"},
        {"id": "none", "label": "Clean Dark", "desc": "Pure front studio key light on dark backdrop (no back-glow halo)"},
    ],
    "highlight_colors": [
        {"id": "red", "label": "Red (White Text)", "desc": "Crimson (#E62020) highlight with crisp WHITE text inside"},
        {"id": "green", "label": "Green (Black Text)", "desc": "Vivid green (#22C55E) highlight with PURE BLACK text inside for max contrast"},
        {"id": "yellow", "label": "Yellow (Black Text)", "desc": "Vivid yellow (#FACC15) highlight with PURE BLACK text inside for max contrast"},
        {"id": "none", "label": "White Only", "desc": "Pure white (or brushed metallic silver) with no accent color"},
    ],
    "box_shapes": [
        {"id": "sharp_rect", "label": "Sharp Box", "desc": "Straight upright sharp-cornered solid rectangle hugging ONLY 1 key word inline"},
        {"id": "soft_gradient", "label": "Soft Gradient", "desc": "Smooth rounded-corner gradient highlight plate with gentle feathered edge glow"},
        {"id": "tannor_skew_dual", "label": "Angled Dual", "desc": "Angled skewed overlapping white setup tag + bold tilted color trapezoid banner (black text)"},
        {"id": "none", "label": "No Box", "desc": "Clean unboxed typography (two-tone color or pure white — pairs great with Metallic Glow)"},
    ],
    "text_finishes": [
        {"id": "clean_matte", "label": "Clean Matte", "desc": "Razor-sharp pure matte white Option D letters with clean dark cast shadow"},
        {"id": "metallic_glow", "label": "Metallic / Glow", "desc": "Brushed vertical silver-white sheen + luminous metallic gold/accent shimmer & subtle specular glow"},
    ],
    "highlight_modes": [
        {"id": "red_box", "label": "Red Word Box", "desc": "Straight upright solid crimson (#E62020) rectangle with WHITE text"},
        {"id": "green_box", "label": "Green Word Box", "desc": "Straight upright solid vivid green (#22C55E) rectangle with PURE BLACK text"},
        {"id": "gold_box", "label": "Yellow Word Box", "desc": "Straight upright solid vivid yellow (#FACC15) rectangle with PURE BLACK text"},
        {"id": "two_tone", "label": "Two-Tone Color", "desc": "White caps + vivid harmonized accent color key word with ZERO box"},
        {"id": "pure_white", "label": "Pure White", "desc": "Massive crisp white caps with heavy dark shadow and ZERO box"},
    ],
    "focal_types": [
        {"id": "brand_banner", "label": "Brand Banner", "desc": "FP-A Locked: large mobile-legible company pill/wordmark banner upper-left (ZERO stock chart — ideal for dilution/earnings/news theses)"},
        {"id": "chart_cliff", "label": "Cliff Chart", "desc": "FP-B Locked: borderless glowing red price-drop line on faint 6% grid + crisp flat ticker icon (ONLY when price crash is the story)"},
        {"id": "mystery_object", "label": "Mystery ? Prop", "desc": "FP-C Locked: razor-sharp 3D unbranded dark hardware/chip/card with massive crisp white '?' + zero ticker/logo branding"},
        {"id": "document_quote", "label": "Calendar / Filing", "desc": "FP-D Locked: high-contrast tilted catalyst calendar card or highlighted SEC filing/quote sized for 168px mobile"},
        {"id": "chart_dip", "label": "Dip / Level Chart", "desc": "Borderless glowing stock price line on faint 6% grid showing a clean dip or entry level"},
        {"id": "ceo_or_photo", "label": "Photo / CEO", "desc": "Real uploaded screenshot, CEO portrait, or public-figure focal cutout graded cleanly into the scene"},
        {"id": "topic_visual", "label": "Topic / Stat", "desc": "One uncluttered story-specific stat or topic visual (NEVER a random unrelated stock chart)"},
        {"id": "blurred_ticker", "label": "Curiosity Blur", "desc": "Redacted gaussian-blurred ticker/buy-order card with crisp '?' or REDACTED stamp — ideal for Tier-3 Wrappers & Cold Tickers (2027 blur lift)"},
    ],
    "puzzle_roles": [
        {"id": "complete_story", "label": "Complete the Story", "desc": "Title holds emotion/premise -> Thumbnail reveals the specific catalyst or subject"},
        {"id": "one_word_verdict", "label": "1-Word Power Verdict", "desc": "Single ultra-bold declarative word (TRAPPED, DILUTED, EXPOSED, FAKE — +42% median lift over multi-word phrases)"},
        {"id": "curiosity_blur_loop", "label": "Curiosity Blur Loop", "desc": "Withhold the ticker or key buy/sell number behind a redacted blur card so clicking closes the loop"},
        {"id": "binary_question", "label": "Binary Gut Question", "desc": "Title names event -> Thumbnail asks the 2-word investor verdict (PRICED IN?, FLOOR OR TRAP?, 2027 FIXED?)"},
        {"id": "concrete_stakes", "label": "Concrete Stakes / Proof", "desc": "Title announces shift -> Thumbnail puts the visceral number, doc, or chart cliff on screen"},
        {"id": "double_down", "label": "Double Down on Play", "desc": "Title states conviction/urgency -> Thumbnail amplifies the action/deadline without spoiling the open loop"},
        {"id": "visual_anchor", "label": "Visual / Time Anchor", "desc": "Title promises twist/timing -> Thumbnail anchors contrast or horizon (2026 vs 2027, SELLING STOPS)"},
    ],
    "emojis": ["", "🚨", "📉", "📈", "🔥", "👀", "⚠️", "🤯"],
}

CONCEPT_RACE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "strategy_note": {"type": "string"},
        "recommended_index": {"type": "integer"},
        "recommendation_reason": {"type": "string"},
        "golden_ref_matched": {"type": "string"},
        "analytics_signal": {"type": "string"},
        "concepts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "concept_title": {"type": "string"},
                    "puzzle_role": {"type": "string"},
                    "loop_check": {"type": "string"},
                    "archetype": {"type": "string"},
                    "prop_type": {"type": "string"},
                    "text_style": {"type": "string"},
                    "verdict_color": {"type": "string"},
                    "face_position": {"type": "string"},
                    "logo_mode": {"type": "string"},
                    "background_mode": {"type": "string"},
                    "background_desc": {"type": "string"},
                    "pop_glow": {"type": "string"},
                    "highlight_mode": {"type": "string"},
                    "highlight_word": {"type": "string"},
                    "focal_type": {"type": "string"},
                    "hide_branding": {"type": "boolean"},
                    "accessories": {
                        "type": "object",
                        "properties": {
                            "circle": {"type": "boolean"},
                            "arrow": {"type": "boolean"},
                            "emoji": {"type": "string"},
                            "note": {"type": "string"},
                        },
                    },
                    "callouts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string"},
                                "color": {"type": "string"},
                                "target_note": {"type": "string"},
                            },
                        },
                    },
                    "palette_id": {"type": "string"},
                    "overlay_line1": {"type": "string"},
                    "overlay_line2": {"type": "string"},
                    "stat_badge": {"type": "string"},
                    "headshot_id": {"type": "string"},
                    "headshot_emotion": {"type": "string"},
                    "proof_idea": {"type": "string"},
                    "composition_brief": {"type": "string"},
                    "why_click": {"type": "string"},
                },
                "required": [
                    "concept_title", "archetype", "palette_id",
                    "overlay_line1", "overlay_line2", "headshot_emotion",
                    "proof_idea", "composition_brief", "why_click",
                ],
            },
        },
    },
    "required": ["strategy_note", "recommended_index", "recommendation_reason", "concepts"],
}

CTR_AUDIT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "overall_score": {"type": "number"},
        "verdict": {"type": "string"},
        "scores": {
            "type": "object",
            "properties": {
                "mobile_legibility": {"type": "number"},
                "title_synergy": {"type": "number"},
                "visual_hierarchy": {"type": "number"},
                "emotional_hook": {"type": "number"},
            },
        },
        "title_synergy_note": {"type": "string"},
        "suggested_text_swap": {"type": "string"},
        "fixes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "fix": {"type": "string"},
                    "why": {"type": "string"},
                },
            },
        },
    },
}


# ---------- Asset Seeding (Headshots + Procedural Studio Backgrounds) ----------

def _hex_to_rgb(h: str) -> Tuple[int, int, int]:
    h = (h or "#050B2F").lstrip("#")
    if len(h) != 6:
        return (5, 11, 47)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _generate_studio_bg_png(palette: Dict[str, Any], out_path: Path, style: str = "radial") -> None:
    """Create a crisp 1280x720 reusable studio background PNG locally with PIL."""
    W, H = 1280, 720
    c_deep = _hex_to_rgb(palette["bg_deep"])
    c_mid = _hex_to_rgb(palette["bg_center"])
    c_acc = _hex_to_rgb(palette["accent"])

    # Compute smooth radial gradient on smaller grid then upscale cleanly (fast <30ms!)
    sw, sh = 320, 180
    img = Image.new("RGB", (sw, sh), c_deep)
    px = img.load()
    cx, cy = sw * 0.42, sh * 0.48
    max_d = (sw * 0.68) ** 2 + (sh * 0.72) ** 2
    for y in range(sh):
        dy2 = (y - cy) ** 2
        for x in range(sw):
            d = ((x - cx) ** 2 + dy2) / max_d
            t = max(0.0, 1.0 - min(1.0, d ** 0.85))
            r = int(c_deep[0] + (c_mid[0] - c_deep[0]) * t)
            g = int(c_deep[1] + (c_mid[1] - c_deep[1]) * t)
            b = int(c_deep[2] + (c_mid[2] - c_deep[2]) * t)
            px[x, y] = (r, g, b)

    canvas = img.resize((W, H), Image.BICUBIC).convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Subtle studio grid
    grid_col = (255, 255, 255, 11)
    for gx in range(0, W, 64):
        draw.line([(gx, 0), (gx, H)], fill=grid_col, width=1)
    for gy in range(0, H, 64):
        draw.line([(0, gy), (W, gy)], fill=grid_col, width=1)

    if style == "chart_up":
        pts = [(0, 610), (220, 520), (350, 560), (580, 340), (720, 390), (980, 140), (1280, 70)]
        draw.line(pts, fill=(*c_acc, 95), width=12)
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=4))
        draw2 = ImageDraw.Draw(overlay)
        draw2.line(pts, fill=(*c_acc, 165), width=5)
    elif style == "chart_down":
        pts = [(0, 130), (240, 210), (380, 165), (600, 380), (740, 340), (1020, 590), (1280, 660)]
        draw.line(pts, fill=(*c_acc, 95), width=12)
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=4))
        draw2 = ImageDraw.Draw(overlay)
        draw2.line(pts, fill=(*c_acc, 165), width=5)
    elif style == "rings":
        draw.ellipse([700, -40, 960, 220], fill=(*c_acc, 28))
        draw.ellipse([660, 200, 920, 460], outline=(*c_acc, 38), width=26)
        draw.ellipse([1040, 340, 1320, 620], fill=(*c_acc, 24))
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=2))
    elif style == "beams":
        draw.polygon([(620, 0), (770, 0), (570, H), (420, H)], fill=(*c_acc, 22))
        draw.polygon([(900, 0), (1040, 0), (840, H), (700, H)], fill=(*c_acc, 18))
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=3))

    out = Image.alpha_composite(canvas, overlay).convert("RGB")
    out.save(out_path, "PNG")


def _save_trimmed_headshot(src: Path, dest: Path) -> None:
    """Copy a headshot PNG/JPG and auto-trim empty transparent canvas margins so portraits center cleanly."""
    try:
        with Image.open(src) as im:
            if im.mode in ("RGBA", "LA") or ("transparency" in im.info):
                rgba = im.convert("RGBA")
                mask = rgba.getchannel("A").point(lambda a: 255 if a > 8 else 0)
                bbox = mask.getbbox()
                if bbox:
                    pad = 6
                    l = max(0, bbox[0] - pad)
                    t = max(0, bbox[1] - pad)
                    r = min(rgba.width, bbox[2] + pad)
                    b = min(rgba.height, bbox[3])
                    rgba = rgba.crop((l, t, r, b))
                rgba.save(dest, "PNG", optimize=True)
                return
    except Exception:
        pass
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)


def _trim_headshot_file_if_needed(path: Path) -> None:
    if not path.is_file() or path.suffix.lower() != ".png":
        return
    try:
        with Image.open(path) as im:
            if im.mode in ("RGBA", "LA") and im.width > int(im.height * 1.15):
                _save_trimmed_headshot(path, path)
    except Exception:
        pass


def ensure_seeded_assets() -> None:
    """Idempotently seed Tevis's real headshots from NeonProject and built-in studio backgrounds."""
    neon_dir = tlab._neon_dir()
    src_hs_dir = neon_dir / "brand_engine" / "assets" / "headshots"

    headshot_seeds = [
        ("hs_calm_right", "Calm Direct Stare (Blazer)", "calm", "right", "tevis_calm_right.png"),
        ("hs_hand_on_chin", "Skeptical Hand-on-Chin", "hand_on_chin", "left", "tevis_hand_on_chin.png"),
        ("hs_look_left", "Analytical Look-Left", "skeptical", "right", "tevis_look_left.png"),
        ("hs_center_neutral", "Neutral Close-Up (Center)", "serious", "center", "tevis_center_neutral.jpg"),
    ]

    with with_db() as conn:
        existing_ids = {r["id"] for r in conn.execute("SELECT id FROM thumb_assets").fetchall()}

        for aid, label, emotion, direction, fname in headshot_seeds:
            dest = HEADSHOTS_DIR / fname
            if aid in existing_ids:
                _trim_headshot_file_if_needed(dest)
                continue
            src = src_hs_dir / fname
            if not src.exists():
                continue
            if not dest.exists():
                _save_trimmed_headshot(src, dest)
            else:
                _trim_headshot_file_if_needed(dest)
            conn.execute(
                "INSERT OR IGNORE INTO thumb_assets (id, kind, label, emotion, direction, image_path, meta_json) "
                "VALUES (?, 'headshot', ?, ?, ?, ?, ?)",
                (aid, label, emotion, direction, str(dest), json.dumps({"source": "seeded"})),
            )

        bg_seeds = [
            ("bg_royal_navy_gold", "Royal Navy & Gold Vignette", "royal_navy_gold", "beams"),
            ("bg_micron_tech", "Deep Tech Blue Compute", "micron_tech_blue", "rings"),
            ("bg_sofi_teal", "Studio Teal Geometric", "sofi_teal", "rings"),
            ("bg_bullish_chart", "Bullish Emerald Chart Sweep", "bullish_emerald", "chart_up"),
            ("bg_crash_chart", "Market Crash Red Sweep", "crash_crimson", "chart_down"),
            ("bg_obsidian", "Obsidian Minimal Dark", "obsidian_minimal", "radial"),
        ]
        for bid, label, pal_id, style in bg_seeds:
            dest = BACKGROUNDS_DIR / f"{bid}.png"
            if not dest.exists():
                _generate_studio_bg_png(PALETTE_BY_ID[pal_id], dest, style=style)
            if bid not in existing_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO thumb_assets (id, kind, label, emotion, direction, image_path, meta_json) "
                    "VALUES (?, 'background', ?, ?, 'center', ?, ?)",
                    (bid, label, pal_id, str(dest), json.dumps({"palette_id": pal_id, "style": style})),
                )

        # Seed Tevis's curated Golden Crisp References + Future Investing Competitor Benchmarks from NeonProject manifest
        ref_root = neon_dir / "brand_engine" / "assets" / "reference_thumbnails"
        manifest_p = ref_root / "manifest.json"
        if manifest_p.is_file():
            try:
                mdata = json.loads(manifest_p.read_text(encoding="utf-8"))
                existing_lib = {r["id"] for r in conn.execute("SELECT id FROM thumb_library").fetchall()}
                for item in mdata.get("mine") or []:
                    rid = item.get("id") or ""
                    src = ref_root / "mine" / (item.get("file") or "")
                    if not rid or not src.is_file():
                        continue
                    rec_str = json.dumps(item.get("recipe") or {})
                    if rid in existing_lib:
                        conn.execute("UPDATE thumb_library SET recipe_json=? WHERE id=? AND (recipe_json IS NULL OR recipe_json='' OR recipe_json='{}')", (rec_str, rid))
                        continue
                    dest = WINNERS_DIR / src.name
                    if not dest.is_file():
                        shutil.copy2(src, dest)
                    conn.execute(
                        "INSERT OR IGNORE INTO thumb_library (id, kind, title, ticker, image_path, archetype, note, recipe_json, pinned) "
                        "VALUES (?, 'mine', ?, ?, ?, ?, ?, ?, 1)",
                        (rid, item.get("title", ""), item.get("ticker", ""), str(dest),
                         item.get("archetype", "face_stat"), item.get("note", ""), rec_str),
                    )
                for item in mdata.get("competitors") or []:
                    rid = item.get("id") or ""
                    src = ref_root / "competitors" / (item.get("file") or "")
                    if not rid or not src.is_file():
                        continue
                    rec_str = json.dumps(item.get("recipe") or {})
                    if rid in existing_lib:
                        conn.execute("UPDATE thumb_library SET recipe_json=? WHERE id=? AND (recipe_json IS NULL OR recipe_json='' OR recipe_json='{}')", (rec_str, rid))
                        continue
                    dest = COMPETITORS_DIR / src.name
                    if not dest.is_file():
                        shutil.copy2(src, dest)
                    conn.execute(
                        "INSERT OR IGNORE INTO thumb_library (id, kind, title, ticker, image_path, archetype, note, recipe_json, pinned) "
                        "VALUES (?, 'competitor', ?, ?, ?, ?, ?, ?, 0)",
                        (rid, item.get("title", ""), item.get("ticker", ""), str(dest),
                         item.get("archetype", "chart_shock"), item.get("note", ""), rec_str),
                    )
            except Exception as e:
                log.warning("reference_thumbnails seed skipped: %s", e)

        conn.commit()


# ---------- Visual Memory & Library CRUD ----------

def get_style_dna() -> Dict[str, Any]:
    cfg = load_config()
    return dict(cfg.get("thumbnail_style_dna") or {})


@config_transaction
def save_style_dna(dna: Dict[str, Any]) -> Dict[str, Any]:
    cfg = load_config()
    cur = dict(cfg.get("thumbnail_style_dna") or {})
    cur.update({k: v for k, v in (dna or {}).items() if v is not None})
    cfg["thumbnail_style_dna"] = cur
    save_config(cfg)
    return cur


def get_studio_bootstrap(project_id: str = "") -> Dict[str, Any]:
    """Single-call payload populating the entire Thumbnail Studio UI cleanly."""
    ensure_seeded_assets()
    cfg = load_config()
    keys = tlab._get_provider_keys(cfg)

    with with_db() as conn:
        winners = rows_to_list(
            conn.execute(
                "SELECT * FROM thumb_library WHERE kind = 'mine' "
                "ORDER BY pinned DESC, ctr DESC, views DESC LIMIT 60"
            ).fetchall()
        )
        competitors = rows_to_list(
            conn.execute(
                "SELECT * FROM thumb_library WHERE kind = 'competitor' "
                "ORDER BY pinned DESC, created_at DESC LIMIT 60"
            ).fetchall()
        )
        assets = rows_to_list(
            conn.execute("SELECT * FROM thumb_assets ORDER BY kind, created_at ASC").fetchall()
        )
        if project_id:
            gens = rows_to_list(
                conn.execute(
                    "SELECT * FROM thumb_generations WHERE project_id = ? OR project_id = '' "
                    "ORDER BY (CASE WHEN project_id = ? THEN 0 ELSE 1 END), created_at DESC LIMIT 40",
                    (project_id, project_id),
                ).fetchall()
            )
            races = rows_to_list(
                conn.execute(
                    "SELECT * FROM thumb_races WHERE project_id = ? OR project_id = '' "
                    "ORDER BY (CASE WHEN project_id = ? THEN 0 ELSE 1 END), created_at DESC LIMIT 8",
                    (project_id, project_id),
                ).fetchall()
            )
        else:
            gens = rows_to_list(
                conn.execute(
                    "SELECT * FROM thumb_generations ORDER BY created_at DESC LIMIT 30"
                ).fetchall()
            )
            races = rows_to_list(
                conn.execute(
                    "SELECT * FROM thumb_races ORDER BY created_at DESC LIMIT 6"
                ).fetchall()
            )

    for g in gens:
        g["audit"] = _safe_json(g.get("audit_json"), {})
        g["components"] = _safe_json(g.get("components_json"), {})
    for r in races:
        r["concepts"] = _safe_json(r.get("concepts_json"), {})
        r["providers"] = _safe_json(r.get("providers_json"), {})
        _hydrate_race_generations(r)

    for w in winners:
        w["recipe"] = _safe_json(w.get("recipe_json"), {})
    for c in competitors:
        c["recipe"] = _safe_json(c.get("recipe_json"), {})
    for a in assets:
        _annotate_asset_row(a)

    video_ctx = get_video_assets(project_id) if project_id else None

    return {
        "ok": True,
        "style_dna": get_style_dna(),
        "palettes": BRAND_PALETTES,
        "archetypes": THUMB_ARCHETYPES,
        "text_styles": THUMB_TEXT_STYLES,
        "prop_presets": THUMB_PROP_PRESETS,
        "callout_presets": THUMB_CALLOUT_PRESETS,
        "component_options": COMPONENT_OPTIONS,
        "default_face_mode": "full_ai",
        "ticker_brands": TICKER_BRANDS,
        "taste_pills": TASTE_PILLS,
        "winners": winners,
        "competitors": competitors,
        "headshots": [a for a in assets if a["kind"] == "headshot"],
        "backgrounds": [a for a in assets if a["kind"] == "background"],
        "foregrounds": [a for a in assets if a["kind"] in ("foreground", "ceo")],
        "studio_packs": _list_studio_packs(),
        "generations": gens,
        "races": races,
        "video_context": video_ctx,
        "engines": {
            "gemini_image_ready": bool(keys.get("gemini")),
            "gemini_image_model": GEMINI_IMAGE_MODELS[0],
            "gemini_image_label": "Nano Banana 3",
            "openai_image_ready": bool(keys.get("openai", "").startswith("sk-")),
            "openai_image_model": OPENAI_IMAGE_MODELS_FLARE[0],
            "openai_image_models": [OPENAI_IMAGE_MODELS_FLARE[0], OPENAI_IMAGE_MODELS_SUNBURST[0]],
            "openai_image_label": "GPT Image 2.6",
            "sam2_cutout": cutout.get_cutout_status(),
            "realesrgan_upscale": upscaler.get_upscale_status(),
            "contenders": tlab.get_contender_statuses(),
        },
    }


def _download_yt_thumb(video_id: str, dest_dir: Path) -> Optional[Path]:
    """Download highest-available YouTube thumbnail for video_id."""
    if not video_id:
        return None
    out_path = dest_dir / f"{video_id}.jpg"
    if out_path.exists() and out_path.stat().st_size > 2000:
        return out_path
    ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    for variant in ("maxresdefault.jpg", "sddefault.jpg", "hqdefault.jpg", "mqdefault.jpg"):
        url = f"https://i.ytimg.com/vi/{video_id}/{variant}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read()
                if len(data) > 2500:
                    out_path.write_bytes(data)
                    return out_path
        except Exception:
            continue
    return None


def sync_youtube_winners(limit: int = 24, download_images: bool = True) -> Dict[str, Any]:
    """Sync Tevis's real YouTube videos + CTR% + Views from youtube_analytics_latest.csv."""
    csv_path = tlab._neon_dir() / "Production" / "_Analytics" / "youtube_analytics_latest.csv"
    if not csv_path.exists():
        return {"error": f"Analytics CSV not found at {csv_path}"}

    rows: List[Dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            vtype = (r.get("Type") or "").strip().lower()
            if vtype and vtype != "video":
                continue
            vid = (r.get("Content") or "").strip()
            title = (r.get("Video title") or "").strip()
            if not vid or not title or len(vid) < 6:
                continue
            ctr = tlab._parse_float(r.get("Impressions CTR (%)") or "")
            views = tlab._parse_int(r.get("Views") or "")
            imps = tlab._parse_int(r.get("Impressions") or "")
            pub_raw = (r.get("Video publish date") or "").strip()
            pub_dt = tlab._parse_yt_date(pub_raw)
            ticker = (r.get("Ticker") or "").strip().upper()
            rows.append({
                "video_id": vid,
                "title": title,
                "ticker": ticker,
                "ctr": round(ctr, 2),
                "views": views,
                "impressions": imps,
                "publish_date": pub_raw,
                "pub_dt": pub_dt,
            })

    # Prioritize post-Aug-27 modern era sorted by CTR & views, with fallback to overall top CTR
    recent = [r for r in rows if r["pub_dt"] and r["pub_dt"] >= tlab.VIEW_SHIFT_DATE and r["impressions"] >= 10000]
    pool = recent if len(recent) >= 10 else rows
    pool.sort(key=lambda x: (x["ctr"] * 1000 + min(x["views"], 50000) * 0.04), reverse=True)
    selected = pool[:max(6, min(limit, 50))]

    # Download YouTube thumbnail JPGs in parallel (~1.5s for 24 videos)
    dl_map: Dict[str, str] = {}
    if download_images:
        def _dl_one(it: Dict[str, Any]) -> Tuple[str, str]:
            p = _download_yt_thumb(it["video_id"], WINNERS_DIR)
            return it["video_id"], (str(p) if p else "")

        with ThreadPoolExecutor(max_workers=8) as pool_exec:
            for vid_k, path_v in pool_exec.map(_dl_one, selected):
                if path_v:
                    dl_map[vid_k] = path_v

    synced = 0
    downloaded = 0
    with with_db() as conn:
        for item in selected:
            vid = item["video_id"]
            item_id = f"yt_{vid}"
            img_path = ""
            if download_images:
                img_path = dl_map.get(vid, "")
                if img_path:
                    downloaded += 1
            else:
                cand = WINNERS_DIR / f"{vid}.jpg"
                if cand.exists():
                    img_path = str(cand)

            existing = conn.execute("SELECT id, pinned, image_path FROM thumb_library WHERE id = ?", (item_id,)).fetchone()
            if existing:
                conn.execute(
                    "UPDATE thumb_library SET title=?, ticker=?, ctr=?, views=?, impressions=?, publish_date=?, "
                    "image_path=CASE WHEN ?!='' THEN ? ELSE image_path END WHERE id=?",
                    (item["title"], item["ticker"], item["ctr"], item["views"], item["impressions"],
                     item["publish_date"], img_path, img_path, item_id),
                )
            else:
                conn.execute(
                    "INSERT INTO thumb_library (id, kind, title, ticker, video_id, youtube_url, image_path, "
                    "ctr, views, impressions, publish_date, pinned) VALUES (?, 'mine', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                    (item_id, item["title"], item["ticker"], vid, f"https://www.youtube.com/watch?v={vid}",
                     img_path, item["ctr"], item["views"], item["impressions"], item["publish_date"]),
                )
            synced += 1
        conn.commit()

        winners = rows_to_list(
            conn.execute(
                "SELECT * FROM thumb_library WHERE kind = 'mine' "
                "ORDER BY pinned DESC, ctr DESC, views DESC LIMIT 60"
            ).fetchall()
        )

    return {"ok": True, "synced": synced, "downloaded": downloaded, "winners": winners}


def _extract_yt_video_id(url: str) -> str:
    s = (url or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return s
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})", s)
    return m.group(1) if m else ""


def _fetch_yt_oembed_title(url: str) -> str:
    try:
        oembed = f"https://www.youtube.com/oembed?url={urllib.parse.quote(url, safe='')}&format=json"
        req = urllib.request.Request(oembed, headers={"User-Agent": "ClipCutter/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return (data.get("title") or "").strip()
    except Exception:
        return ""


def add_competitor_swipe(
    youtube_url: str = "",
    image_bytes: Optional[bytes] = None,
    filename: str = "",
    title: str = "",
    archetype: str = "face_stat",
    note: str = "",
) -> Dict[str, Any]:
    item_id = f"comp_{uuid.uuid4().hex[:10]}"
    vid = _extract_yt_video_id(youtube_url)
    img_path = ""

    if image_bytes:
        ext = Path(filename or "swipe.png").suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            ext = ".png"
        dest = COMPETITORS_DIR / f"{item_id}{ext}"
        dest.write_bytes(image_bytes)
        img_path = str(dest)
    elif vid:
        p = _download_yt_thumb(vid, COMPETITORS_DIR)
        if not p:
            return {"error": f"Could not fetch thumbnail for YouTube video {vid}"}
        img_path = str(p)
        if not title:
            title = _fetch_yt_oembed_title(f"https://www.youtube.com/watch?v={vid}") or f"YouTube {vid}"
    else:
        return {"error": "Provide a valid YouTube URL or upload an image."}

    with with_db() as conn:
        conn.execute(
            "INSERT INTO thumb_library (id, kind, title, video_id, youtube_url, image_path, archetype, note, pinned) "
            "VALUES (?, 'competitor', ?, ?, ?, ?, ?, ?, 0)",
            (item_id, title or "Competitor Reference", vid, youtube_url, img_path, archetype, note),
        )
        conn.commit()
        row = row_to_dict(conn.execute("SELECT * FROM thumb_library WHERE id = ?", (item_id,)).fetchone())
    return {"ok": True, "item": row}


def update_library_item(item_id: str, **fields) -> Dict[str, Any]:
    allowed = {"pinned", "archetype", "note", "title", "ticker"}
    upd = {k: v for k, v in fields.items() if k in allowed}
    if not upd:
        return {"error": "No valid fields"}
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in upd)
        conn.execute(f"UPDATE thumb_library SET {cols} WHERE id = ?", list(upd.values()) + [item_id])
        conn.commit()
        row = row_to_dict(conn.execute("SELECT * FROM thumb_library WHERE id = ?", (item_id,)).fetchone())
    if not row:
        return {"error": "Library item not found"}
    return {"ok": True, "item": row}


def delete_library_item(item_id: str) -> Dict[str, Any]:
    with with_db() as conn:
        conn.execute("DELETE FROM thumb_library WHERE id = ?", (item_id,))
        conn.commit()
    return {"ok": True}


def _annotate_asset_row(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not row:
        return row
    meta = _safe_json(row.get("meta_json"), {})
    row["meta"] = meta
    img_p = row.get("image_path") or ""
    row["has_transparency"] = cutout.image_has_transparency(img_p) if row.get("kind") in ("headshot", "ceo", "foreground") else False
    orig_p = meta.get("original_image_path") or ""
    row["has_original_backup"] = bool(orig_p and os.path.isfile(orig_p))
    w_px, h_px = 0, 0
    if img_p and os.path.isfile(img_p):
        try:
            with Image.open(img_p) as _im:
                w_px, h_px = _im.size
        except Exception:
            pass
    row["width"] = w_px
    row["height"] = h_px
    return row


def _classify_headshot_with_gemini(image_path: Path) -> Dict[str, str]:
    """Quickly tag a newly uploaded headshot's expression & facing direction so Concept Race picks it accurately."""
    try:
        cfg = load_config()
        keys = tlab._get_provider_keys(cfg)
        api_key = keys.get("gemini") or ""
        if not api_key or not image_path.is_file():
            return {}
        mime, _ = mimetypes.guess_type(str(image_path))
        mime = mime or "image/png"
        b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
        prompt = (
            "Inspect this YouTube creator headshot photo and return ONLY valid JSON with keys:\n"
            '- "emotion": 1-3 word expression/vibe tag (e.g. "confident smile", "bullish pointing", "skeptical thinking", "shocked alert", "serious direct", "calm analytical")\n'
            '- "direction": one of "left", "right", or "center" (which side of the thumbnail this person is best placed on / looking toward: if looking/angled toward the left of the frame use "right" since they sit on the right looking left; if looking right use "left"; if facing straight ahead use "center")\n'
            '- "short_label": concise 2-4 word label (e.g. "Confident Smile", "Pointing Bullish", "Skeptical Chin")'
        )
        body = json.dumps({
            "contents": [{
                "role": "user",
                "parts": [
                    {"inlineData": {"mimeType": mime, "data": b64}},
                    {"text": prompt},
                ],
            }],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }).encode("utf-8")
        for m in ("gemini-2.5-flash", "gemini-2.0-flash"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={urllib.parse.quote(api_key)}"
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                txt = "".join(
                    p.get("text", "")
                    for c in (data.get("candidates") or [])
                    for p in ((c.get("content") or {}).get("parts") or [])
                ).strip()
                parsed = json.loads(txt)
                if isinstance(parsed, dict):
                    direction = str(parsed.get("direction") or "right").strip().lower()
                    if direction not in ("left", "right", "center"):
                        direction = "right"
                    return {
                        "emotion": str(parsed.get("emotion") or "").strip()[:32],
                        "direction": direction,
                        "short_label": str(parsed.get("short_label") or "").strip()[:48],
                    }
            except Exception:
                continue
    except Exception:
        pass
    return {}


def add_brand_asset(
    kind: str,
    label: str,
    image_bytes: bytes,
    filename: str = "asset.png",
    emotion: str = "",
    direction: str = "right",
    auto_cutout: bool = False,
) -> Dict[str, Any]:
    if kind not in ("headshot", "background", "foreground", "ceo"):
        return {"error": "Invalid asset kind"}
    aid = f"{kind[:2]}_{uuid.uuid4().hex[:8]}"
    ext = Path(filename or "asset.png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".png"
    target_dir = HEADSHOTS_DIR if kind == "headshot" else (BACKGROUNDS_DIR if kind == "background" else FOREGROUNDS_DIR)
    dest = target_dir / f"{aid}{ext}"
    dest.write_bytes(image_bytes)
    meta: Dict[str, Any] = {}

    if auto_cutout and kind in ("headshot", "ceo", "foreground") and not cutout.image_has_transparency(dest):
        try:
            orig_backup = ORIGINALS_DIR / f"{aid}_orig{ext}"
            shutil.copy2(dest, orig_backup)
            cut_dest = target_dir / f"{aid}.png"
            c_mode = "portrait" if kind in ("headshot", "ceo") else "auto"
            c_meta = cutout.cutout_image_file(dest, cut_dest, mode=c_mode, trim=True)
            if dest != cut_dest and dest.exists():
                dest.unlink(missing_ok=True)
            dest = cut_dest
            meta.update({
                "bg_removed": True,
                "cutout_engine": c_meta.get("engine", "sam2.1-hiera-small"),
                "sam2_iou": c_meta.get("iou"),
                "sam2_elapsed_sec": c_meta.get("elapsed_sec"),
                "original_image_path": str(orig_backup),
            })
        except Exception as e:
            log.warning("Auto SAM 2 cutout skipped for %s (kept original): %s", aid, e)

    if kind == "headshot" and not meta.get("bg_removed"):
        _save_trimmed_headshot(dest, dest)

    final_label = label.strip() or Path(filename).stem
    final_emotion = emotion.strip()
    final_dir = direction.strip() or "right"
    if kind == "headshot" and (not final_emotion or final_emotion.lower() == "custom"):
        auto_tag = _classify_headshot_with_gemini(dest)
        if auto_tag.get("emotion"):
            final_emotion = auto_tag["emotion"]
            meta["auto_tagged"] = True
        if auto_tag.get("direction"):
            final_dir = auto_tag["direction"]
        # Replace generic camera filenames (IMG_1234, DSC001, Screenshot...) with a readable label
        if auto_tag.get("short_label") and re.match(r"^(img|dsc|pxl|photo|screenshot|image|untitled|headshot)[\s_\-0-9]*$", final_label, re.I):
            final_label = auto_tag["short_label"]

    with with_db() as conn:
        conn.execute(
            "INSERT INTO thumb_assets (id, kind, label, emotion, direction, image_path, meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (aid, kind, final_label, final_emotion or "confident", final_dir, str(dest), json.dumps(meta)),
        )
        conn.commit()
        row = _annotate_asset_row(row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (aid,)).fetchone()))
    return {"ok": True, "asset": row}


def update_brand_asset(
    asset_id: str,
    label: Optional[str] = None,
    emotion: Optional[str] = None,
    direction: Optional[str] = None,
) -> Dict[str, Any]:
    """Update label, emotion, or facing direction on a Brand Kit asset (e.g. headshots)."""
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone())
        if not row:
            return {"error": "Asset not found"}
        new_label = row.get("label") or ""
        new_emotion = row.get("emotion") or ""
        new_dir = row.get("direction") or "right"
        if label is not None and label.strip():
            new_label = label.strip()[:64]
        if emotion is not None:
            new_emotion = emotion.strip()[:40]
        if direction is not None and direction.strip().lower() in ("left", "right", "center"):
            new_dir = direction.strip().lower()
        conn.execute(
            "UPDATE thumb_assets SET label = ?, emotion = ?, direction = ? WHERE id = ?",
            (new_label, new_emotion, new_dir, asset_id),
        )
        conn.commit()
        updated = _annotate_asset_row(row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone()))
    return {"ok": True, "asset": updated}


def cutout_brand_asset(
    asset_id: str,
    mode: str = "auto",
    include_points: Optional[List[Any]] = None,
    exclude_points: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Non-destructively run SAM 2.1 subject cutout on an existing Brand Kit headshot, CEO, or foreground asset."""
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone())
    if not row:
        return {"error": "Brand asset not found"}
    if row.get("kind") == "background":
        return {"error": "Background assets do not need cutouts"}

    meta = _safe_json(row.get("meta_json"), {})
    orig_backup_str = meta.get("original_image_path") or ""
    cur_path = Path(row.get("image_path") or "")
    # Always run SAM 2 from the untouched original if a backup exists (prevents double-cutout degradation!)
    src_path = Path(orig_backup_str) if (orig_backup_str and os.path.isfile(orig_backup_str)) else cur_path
    if not src_path.is_file():
        return {"error": f"Source image missing on disk: {src_path}"}

    if not orig_backup_str or not os.path.isfile(orig_backup_str):
        orig_backup = ORIGINALS_DIR / f"{asset_id}_orig{src_path.suffix.lower() or '.png'}"
        shutil.copy2(src_path, orig_backup)
        orig_backup_str = str(orig_backup)

    target_dir = HEADSHOTS_DIR if row.get("kind") == "headshot" else FOREGROUNDS_DIR
    out_png = target_dir / f"{asset_id}_sam2.png"
    eff_mode = mode if mode != "auto" else ("portrait" if row.get("kind") in ("headshot", "ceo") else "auto")
    try:
        c_meta = cutout.cutout_image_file(
            src_path,
            out_png,
            mode=eff_mode,
            include_points=include_points,
            exclude_points=exclude_points,
            trim=True,
        )
    except Exception as e:
        return {"error": f"SAM 2 cutout failed: {e}"}

    meta.update({
        "bg_removed": True,
        "cutout_engine": c_meta.get("engine", "sam2.1-hiera-small"),
        "sam2_iou": c_meta.get("iou"),
        "sam2_elapsed_sec": c_meta.get("elapsed_sec"),
        "original_image_path": orig_backup_str,
    })
    with with_db() as conn:
        conn.execute(
            "UPDATE thumb_assets SET image_path = ?, meta_json = ? WHERE id = ?",
            (str(out_png), json.dumps(meta), asset_id),
        )
        conn.commit()
        updated = _annotate_asset_row(row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone()))
    return {"ok": True, "asset": updated, "cutout_meta": c_meta}


def upscale_brand_asset(asset_id: str, scale: int = 2) -> Dict[str, Any]:
    """Non-destructively upscale a Brand Kit headshot, CEO, foreground, or background via Real-ESRGAN MPS."""
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone())
    if not row:
        return {"error": "Brand asset not found"}

    meta = _safe_json(row.get("meta_json"), {})
    cur_path = Path(row.get("image_path") or "")
    if not cur_path.is_file():
        return {"error": f"Source image missing on disk: {cur_path}"}

    # Preserve untouched original before first modification (shared with SAM 2 Restore)
    orig_backup_str = meta.get("original_image_path") or ""
    if not orig_backup_str or not os.path.isfile(orig_backup_str):
        orig_backup = ORIGINALS_DIR / f"{asset_id}_orig{cur_path.suffix.lower() or '.png'}"
        shutil.copy2(cur_path, orig_backup)
        orig_backup_str = str(orig_backup)

    req_scale = 2 if int(scale) <= 2 else 4
    target_dir = (
        HEADSHOTS_DIR
        if row.get("kind") == "headshot"
        else (BACKGROUNDS_DIR if row.get("kind") == "background" else FOREGROUNDS_DIR)
    )
    out_png = target_dir / f"{asset_id}_sr{req_scale}x.png"
    try:
        u_meta = upscaler.upscale_image_file(cur_path, out_png, scale=req_scale, max_output_side=3840)
    except Exception as e:
        return {"error": f"Real-ESRGAN upscale failed: {e}"}

    meta.update({
        "upscaled_scale": req_scale,
        "upscale_engine": u_meta.get("engine", "RealESRGAN_x4plus"),
        "upscale_elapsed_sec": u_meta.get("elapsed_sec"),
        "upscale_size": u_meta.get("output_size"),
        "original_image_path": orig_backup_str,
    })
    with with_db() as conn:
        conn.execute(
            "UPDATE thumb_assets SET image_path = ?, meta_json = ? WHERE id = ?",
            (str(out_png), json.dumps(meta), asset_id),
        )
        conn.commit()
        updated = _annotate_asset_row(row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone()))
    return {"ok": True, "asset": updated, "upscale_meta": u_meta}


def restore_brand_asset_original(asset_id: str) -> Dict[str, Any]:
    """Restore a SAM 2 cut-out or Real-ESRGAN upscaled Brand Kit asset back to its untouched original file."""
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone())
    if not row:
        return {"error": "Brand asset not found"}
    meta = _safe_json(row.get("meta_json"), {})
    orig_p = meta.get("original_image_path") or ""
    if not orig_p or not os.path.isfile(orig_p):
        return {"error": "No original backup found for this asset"}

    target_dir = (
        HEADSHOTS_DIR
        if row.get("kind") == "headshot"
        else (BACKGROUNDS_DIR if row.get("kind") == "background" else FOREGROUNDS_DIR)
    )
    restored_path = target_dir / f"{asset_id}_restored{Path(orig_p).suffix.lower() or '.png'}"
    shutil.copy2(orig_p, restored_path)
    for k in (
        "bg_removed", "cutout_engine", "sam2_iou", "sam2_elapsed_sec",
        "upscaled_scale", "upscale_engine", "upscale_elapsed_sec", "upscale_size",
    ):
        meta.pop(k, None)
    with with_db() as conn:
        conn.execute(
            "UPDATE thumb_assets SET image_path = ?, meta_json = ? WHERE id = ?",
            (str(restored_path), json.dumps(meta), asset_id),
        )
        conn.commit()
        updated = _annotate_asset_row(row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id = ?", (asset_id,)).fetchone()))
    return {"ok": True, "asset": updated}


def delete_brand_asset(asset_id: str) -> Dict[str, Any]:
    with with_db() as conn:
        conn.execute("DELETE FROM thumb_assets WHERE id = ?", (asset_id,))
        conn.commit()
    return {"ok": True}


# ---------- Active Video Context & Assets (Logo + Upgraded Video Slides) ----------

def derive_title_brief(
    title: str,
    ticker: str = "",
    pkg: Optional[Dict[str, Any]] = None,
    script_text: str = "",
    checklist: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build the full Title Creative Brief handed from Title Lab / Packaging Step 01 to Thumbnail Studio."""
    pkg = pkg if isinstance(pkg, dict) else {}
    checklist = checklist if isinstance(checklist, dict) else {}
    clean_title = (title or "").strip()
    clean_ticker = (ticker or "").strip().upper()

    saved_brief = pkg.get("title_brief") if isinstance(pkg.get("title_brief"), dict) else {}
    titles_list = pkg.get("titles") if isinstance(pkg.get("titles"), list) else []
    sel_idx = int(pkg.get("selected_title_idx") or 0)
    sel_entry = titles_list[sel_idx] if (0 <= sel_idx < len(titles_list) and isinstance(titles_list[sel_idx], dict)) else {}

    locked_title = (
        clean_title
        or (saved_brief.get("locked_title") or "").strip()
        or (sel_entry.get("title") or "").strip()
        or (pkg.get("selected_title") or "").strip()
    )

    # Determine if Tevis has explicitly locked a title (via Title Lab winner, Packaging lock, or title checklist)
    title_locked = bool(
        pkg.get("title_locked")
        or (checklist.get("title") or {}).get("done")
        or (saved_brief.get("locked_title") or "").strip()
        or (sel_entry.get("title") or "").strip()
    )

    paired_hook = (
        (saved_brief.get("thumbnail_hook") or "").strip()
        or (sel_entry.get("thumbnail_hook") or "").strip()
        or (pkg.get("selected_hook") or "").strip()
    )
    mechanism = (
        (saved_brief.get("mechanism") or "").strip()
        or (sel_entry.get("mechanism") or "").strip()
    )
    archetype = (saved_brief.get("archetype") or "").strip() or mechanism
    emotional_driver = (saved_brief.get("emotional_driver") or "").strip()
    open_loop = (saved_brief.get("open_loop") or "").strip()
    why_it_works = (saved_brief.get("why_it_works") or "").strip()

    tl = locked_title.lower()

    # Infer emotional driver when not explicitly provided
    if not emotional_driver:
        if any(k in tl for k in ("crash", "scary", "not good", "trouble", "warn", "dilut", "sell", "sold", "risk", "wrong", "collapse", "kicked out", "bad")):
            emotional_driver = "Fear / Risk / Thesis Challenge"
        elif any(k in tl for k in ("buy", "buying", "opportunity", "discount", "shock", "solved", "cheap", "millionaire", "comeback", "winner")):
            emotional_driver = "Greed / Conviction / Opportunity"
        elif any(k in tl for k in ("when", "date", "before", "too late", "last chance")):
            emotional_driver = "Urgency / Timing Tension"
        else:
            emotional_driver = "Curiosity / Investor Stakes"

    # Automatic Do-Not-Spoil / Hide-Branding check!
    # Example: "I'm BUYING This AI Semiconductor Stock BEFORE 2027" with ticker AVGO -> HIDE AVGO/Broadcom logo!
    brand_info = TICKER_BRANDS.get(clean_ticker, {})
    brand_name = (brand_info.get("name") or "").lower().strip()
    mentions_ticker = False
    if clean_ticker:
        if re.search(rf"\b{re.escape(clean_ticker.lower())}\b", tl):
            mentions_ticker = True
        elif brand_name and len(brand_name) >= 3 and brand_name in tl:
            mentions_ticker = True

    withholding_phrases = (
        "this stock", "these stocks", "this ai", "this semiconductor", "this company",
        "secret stock", "hidden stock", "one stock", "my #1 stock", "this is getting",
        "this is not good", "this is huge", "this could",
    )
    inferred_hide_branding = bool(
        clean_ticker
        and not mentions_ticker
        and any(p in tl for p in withholding_phrases)
    )
    hide_ticker_branding = (
        bool(saved_brief["hide_ticker_branding"])
        if "hide_ticker_branding" in saved_brief
        else inferred_hide_branding
    )

    do_not_spoil_notes: List[str] = []
    if hide_ticker_branding:
        do_not_spoil_notes.append(
            f"Title deliberately withholds the stock name ({clean_ticker or 'subject'}) — "
            "STRICTLY DO NOT put the company name, ticker, or official logo on the thumbnail! Use a mystery visual (e.g., bold '?' on an unbranded chip/card)."
        )
    if re.search(r"\b(the price i'?d buy|price target|my buy price)\b", tl):
        do_not_spoil_notes.append(
            "Title withholds the exact entry price — DO NOT print the exact dollar buy price on the thumbnail; use 'BUY HERE?' + chart turning point instead."
        )
    if not do_not_spoil_notes:
        do_not_spoil_notes.append(
            "Keep the primary open loop unresolved — DO NOT answer the title's question or give away the final conclusion on the thumbnail."
        )

    if not open_loop and locked_title:
        if hide_ticker_branding:
            open_loop = "Which exact stock is Tevis talking about, and why now?"
        elif "price" in tl and "buy" in tl:
            open_loop = "What exact price / chart level would trigger Tevis to buy?"
        elif "?" in locked_title or "wrong" in tl or "..." in locked_title:
            open_loop = f"Viewer clicks to resolve the tension posed by: \"{locked_title}\""
        else:
            open_loop = f"What is the proof/catalyst behind \"{locked_title}\"?"

    return {
        "locked_title": locked_title,
        "title_locked": title_locked,
        "ticker": clean_ticker,
        "thumbnail_hook": paired_hook,
        "mechanism": mechanism,
        "archetype": archetype,
        "emotional_driver": emotional_driver,
        "open_loop": open_loop,
        "why_it_works": why_it_works,
        "hide_ticker_branding": hide_ticker_branding,
        "do_not_spoil_note": " ".join(do_not_spoil_notes),
        "source": (saved_brief.get("source") or ("title_lab" if saved_brief else "project")).strip(),
    }


def get_video_assets(project_id: str) -> Dict[str, Any]:
    """Pull active Producer card metadata + Title Creative Brief + real ticker logo + upgraded video slide PNGs."""
    with with_db() as conn:
        proj = row_to_dict(conn.execute("SELECT * FROM producer_projects WHERE id = ?", (project_id,)).fetchone())
    if not proj:
        return {}

    ticker = (proj.get("ticker") or "").strip().upper()
    title = (proj.get("title") or "").strip()
    script_text = (proj.get("script_text") or "").strip()
    folder_path = (proj.get("folder_path") or "").strip()
    # If DB script_text is empty or short, auto-read the approved script TXT/MD from the video's Phase 2 folder!
    if len(script_text) < 400 and folder_path:
        sdir = Path(folder_path) / "02_Script"
        if sdir.is_dir():
            cands = sorted(sdir.glob("*APPROVED*.txt")) + sorted(sdir.glob("*.txt")) + sorted(sdir.glob("*.md"))
            for cp in cands:
                try:
                    txt = cp.read_text(encoding="utf-8", errors="ignore").strip()
                    if len(txt) > len(script_text):
                        script_text = txt
                        break
                except OSError:
                    pass
    pub = _safe_json(proj.get("publish_json"), {})
    pkg = _safe_json(proj.get("packaging_json"), {})
    checklist = _safe_json(proj.get("checklist_json"), {})
    merged_pkg = dict(pub)
    merged_pkg.update(pkg)

    # Pick locked/selected title cleanly from packaging_json / publish_json / card title
    titles_list = merged_pkg.get("titles") if isinstance(merged_pkg.get("titles"), list) else []
    sel_idx = int(merged_pkg.get("selected_title_idx") or 0)
    sel_title = (
        titles_list[sel_idx].get("title", "")
        if (0 <= sel_idx < len(titles_list) and isinstance(titles_list[sel_idx], dict))
        else ""
    )
    locked_title = (
        (merged_pkg.get("title_brief") or {}).get("locked_title")
        or merged_pkg.get("selected_title")
        or sel_title
        or title
    ).strip()

    title_brief = derive_title_brief(
        title=locked_title,
        ticker=ticker,
        pkg=merged_pkg,
        script_text=script_text,
        checklist=checklist,
    )
    active_hook = title_brief.get("thumbnail_hook") or ""

    # Opening hook + FULL script (up to 14,000 chars so Concept Race reads every beat & number!)
    hook_excerpt = re.sub(r"\s+", " ", script_text[:500]).strip()
    summary_excerpt = script_text[:14000].strip()

    # Fetch real ticker logo cleanly via cc_motion (cached locally!) — skip Parqet for private companies like SPCX!
    logo_path = ""
    if ticker and ticker not in PRIVATE_OR_NON_ETF_TICKERS:
        try:
            import cc_motion as mot
            lp = mot.fetch_ticker_logo(ticker)
            if lp and Path(lp).exists():
                logo_path = str(lp)
        except Exception:
            pass
    if ticker and not logo_path:
        cand = tlab._neon_dir() / "brand_engine" / "assets" / "logos" / f"{ticker}.png"
        if cand.exists():
            logo_path = str(cand)

    # Collect video slides from project folder AND Rough Cut job motion cues
    slides: List[Dict[str, Any]] = []
    if folder_path:
        png_dir = Path(folder_path) / "04_Visual_Assets" / "PNGs"
        if png_dir.is_dir():
            for p in sorted(png_dir.glob("*.png")):
                if p.name.upper().startswith("CONTACT_SHEET"):
                    continue
                slides.append({
                    "id": f"file_{p.stem}",
                    "label": p.stem.replace("_", " "),
                    "source": "folder_png",
                    "path": str(p),
                    "url": f"/api/thumb-studio/file?path={urllib.parse.quote(str(p), safe='')}",
                })

    rc_job_id = (proj.get("roughcut_job_id") or "").strip()
    if rc_job_id:
        with with_db() as conn:
            job = row_to_dict(conn.execute("SELECT motion_json FROM roughcut_jobs WHERE id = ?", (rc_job_id,)).fetchone())
        if job:
            mdata = _safe_json(job.get("motion_json"), {})
            for cue in (mdata.get("cues") or []):
                cid = cue.get("id") or ""
                if not cid:
                    continue
                # Skip untouched optional placeholder slots that have no rendered clip yet (prevents 404 tiles)
                if cue.get("optional_slot") and not (cue.get("rendered_path") and os.path.isfile(str(cue.get("rendered_path")))):
                    continue
                if not cue.get("rendered_path") or not os.path.isfile(str(cue.get("rendered_path"))):
                    continue
                tpl = cue.get("template") or "slide"
                lbl = (cue.get("props") or {}).get("title") or (cue.get("props") or {}).get("headline") or tpl
                slides.append({
                    "id": f"motion_{cid}",
                    "label": str(lbl)[:48],
                    "source": "motion_still",
                    "job_id": rc_job_id,
                    "cue_id": cid,
                    "url": f"/api/roughcut/jobs/{rc_job_id}/motion/still/{cid}?bg=navy",
                })
                if len(slides) >= 24:
                    break

    return {
        "project_id": project_id,
        "ticker": ticker,
        "title": locked_title,
        "title_locked": bool(title_brief.get("title_locked")),
        "title_brief": title_brief,
        "active_hook": active_hook,
        "hook_excerpt": hook_excerpt,
        "script_summary": summary_excerpt,
        "folder_path": folder_path,
        "roughcut_job_id": rc_job_id,
        "logo_path": logo_path,
        "logo_url": f"/api/thumb-studio/file?path={urllib.parse.quote(logo_path, safe='')}" if logo_path else "",
        "slides": slides,
        "current_thumbnail_path": proj.get("thumbnail_path") or "",
    }


# ---------- Stage A: Anti-Anchored 3-LLM Concept Race ($0 Extra API) ----------

def _build_channel_analytics_digest(ticker: str = "") -> str:
    """Summarize Tevis's real YouTube CTR & ticker performance from youtube_analytics_latest.csv."""
    lines = [
        "- Post-Aug-27 Channel Benchmarks: Median CTR = 6.36%; above-median CTR yields +113% median view lift (15.9k vs 7.5k).",
        "- Proven High-CTR Drivers: Personal skin-in-the-game / real scorecard (7.9%–8.6% CTR), Urgency/Catalyst Date (+47% lift, 7.13% CTR), Asymmetric Threat / Warning (2x–3x vs cheerleading), Direct CEO Access (+215% lift).",
        "- Proven CTR Drags: Passive 'Should You Buy?' questions (-41%), pure bullish cheerleading (-27.5%), repeating title words on the thumbnail.",
    ]
    csv_path = tlab._neon_dir() / "Production" / "_Analytics" / "youtube_analytics_latest.csv"
    if csv_path.is_file():
        try:
            tk_u = (ticker or "").strip().upper()
            tk_hits: List[Tuple[float, int, str]] = []
            top_all: List[Tuple[float, int, str, str]] = []
            with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if (r.get("Type") or "").strip().lower() not in ("", "video"):
                        continue
                    ctr = tlab._parse_float(r.get("Impressions CTR (%)") or "")
                    views = tlab._parse_int(r.get("Views") or "")
                    imps = tlab._parse_int(r.get("Impressions") or "")
                    ttl = (r.get("Video title") or "").strip()
                    rtk = (r.get("Ticker") or "").strip().upper()
                    if imps >= 8000 and ctr > 0 and ttl:
                        top_all.append((ctr, views, rtk, ttl))
                        if tk_u and (rtk == tk_u or tk_u in ttl.upper()):
                            tk_hits.append((ctr, views, ttl))
            if tk_hits:
                tk_hits.sort(reverse=True)
                lines.append(f"- Historical {tk_u} Performance on Tevis's Channel:")
                for ctr, views, ttl in tk_hits[:4]:
                    lines.append(f"  * {ctr:.2f}% CTR | {views:,} views — \"{ttl}\"")
            if top_all:
                top_all.sort(reverse=True)
                lines.append("- Top Overall High-CTR Channel Winners:")
                for ctr, views, rtk, ttl in top_all[:4]:
                    lines.append(f"  * [{rtk or 'YT'}] {ctr:.2f}% CTR | {views:,} views — \"{ttl}\"")
        except Exception:
            pass
    return "\n".join(lines)


def _load_channel_packaging_analytics_snippet(max_chars: int = 900) -> str:
    """Read live Sections 5-6 CTR & Packaging A/B Scoreboard from NeonProject/Production/_Analytics/Monthly_Scorecard_LATEST.md."""
    try:
        cfg = load_config()
        neon_dir = Path(cfg.get("neon_project_dir") or "/Users/Tevis_1/Claude Projects/NeonProject").expanduser()
        sc = neon_dir / "Production" / "_Analytics" / "Monthly_Scorecard_LATEST.md"
        if not sc.is_file():
            return ""
        txt = sc.read_text(encoding="utf-8", errors="ignore")
        s5 = txt.find("## 5.")
        s7 = txt.find("## 7.")
        if s5 < 0:
            return ""
        chunk = (txt[s5:s7] if s7 > s5 else txt[s5:]).strip()
        if len(chunk) > max_chars:
            chunk = chunk[:max_chars].rsplit("\n", 1)[0]
        return f"\nLIVE CHANNEL CTR & PACKAGING SCOREBOARD (MONTHLY SCORECARD):\n{chunk}\n"
    except Exception:
        return ""


FINANCE_THUMBNAIL_FORMATS: List[Dict[str, str]] = [
    {"id": "dashboard_receipt", "label": "Dashboard Receipt", "desc": "Host face + crisp terminal/filing metric card with one unmistakable dollar figure"},
    {"id": "two_graphs", "label": "The Two Graphs", "desc": "Contrast flat/falling chart vs surging curve to visualize divergence instantly"},
    {"id": "red_to_green", "label": "Red-to-Green Split", "desc": "Stark crimson-to-emerald visual turnaround showing fear flipping to upside"},
    {"id": "economics_of", "label": "The Economics Of…", "desc": "Clean labelled breakdown diagram teasing the hidden business model math"},
    {"id": "you_are_here", "label": "You Are Here Curve", "desc": "Cycle/bell curve with a sharp 'YOU ARE HERE' arrow pointing to the inflection"},
    {"id": "countdown_chart", "label": "2026→2030 Countdown", "desc": "Forward multi-year catalyst timeline turning a thesis into a dated prediction"},
    {"id": "then_vs_now", "label": "Then vs. Now Split", "desc": "Side-by-side two-era contrast showing what fundamentally changed"},
    {"id": "spotlight_verdict", "label": "Spotlight + 1 Verdict", "desc": "Single dramatic focal object (chip, filing, logo) paired with one bold verdict word"},
    {"id": "ceo_quote_face", "label": "CEO Face + Quote", "desc": "Recognizable CEO portrait + tight 2-3 word quote hook"},
    {"id": "converging_graph", "label": "Converging Graph", "desc": "Two diverging or crossing trendlines tagged with competing company logos"},
    {"id": "its_over", "label": "'It's Over' Winner", "desc": "One dominant giant logo overshadowing smaller rival logos"},
    {"id": "breaking_news", "label": "Breaking Alert Bar", "desc": "Crisp broadcast news-bar strip framing an urgent market catalyst"},
]
FINANCE_FORMAT_MAP: Dict[str, Dict[str, str]] = {f["id"]: f for f in FINANCE_THUMBNAIL_FORMATS}


def _build_concept_race_prompt(
    title: str,
    ticker: str,
    hook: str,
    script_summary: str,
    style_dna: Dict[str, Any],
    headshots: List[Dict[str, Any]],
    golden_winners: List[Dict[str, Any]],
    competitor_ref: Optional[Dict[str, Any]],
    contender_angle: str = "",
    analytics_digest: str = "",
    title_brief: Optional[Dict[str, Any]] = None,
) -> str:
    brief = title_brief if isinstance(title_brief, dict) and title_brief else derive_title_brief(title, ticker, {}, script_summary)
    hs_lines = "\n".join(
        f"  - id=\"{h['id']}\" | label=\"{h['label']}\" | emotion=\"{h['emotion']}\" | direction=\"{h['direction']}\""
        for h in headshots
    ) or "  - id=\"hs_calm_right\" | emotion=\"calm\" | direction=\"right\""

    win_lines = "\n".join(
        f"  - [{w.get('archetype') or 'ref'}] \"{w['title']}\" ({w.get('ticker', '')}"
        f"{', ' + str(w['ctr']) + '% CTR' if w.get('ctr') else ''}): {(w.get('note') or '')[:160]}"
        for w in golden_winners[:8]
    ) or "  - Ultra-clean near-black field, crisp chart/focal object upper-left, massive upright bottom-left text, calm serious blazer portrait right"

    comp_block = ""
    if competitor_ref:
        comp_block = (
            f"\nCOMPETITOR LAYOUT INSPIRATION (match energy/spatial hierarchy only, NEVER copy branding/face):\n"
            f"  - Title: {competitor_ref.get('title', '')}\n"
            f"  - Archetype: {competitor_ref.get('archetype', '')}\n"
            f"  - Why it works: {competitor_ref.get('note', 'Clean high-contrast split layout')}\n"
        )

    paired_hook_line = f"- Paired Title-Lab Thumbnail Hook Seed: \"{brief.get('thumbnail_hook')}\"\n" if brief.get("thumbnail_hook") else ""
    why_line = f"- Why This Title Works: {brief.get('why_it_works')}\n" if brief.get("why_it_works") else ""

    return f"""You are a top-1% YouTube Finance Thumbnail Creative Director receiving a formal Creative Brief from Tevis ("Fundamentals of Investing") for a LONG-FORM YouTube video.

========================================================
LOCKED TITLE CREATIVE BRIEF (YOUR DESIGN NORTH STAR)
========================================================
- Locked Video Title: "{title}"
- Ticker / Topic: {ticker or 'General Market'}
- Title Angle / Archetype: {brief.get('archetype') or brief.get('mechanism') or 'High-Stakes Investor Story'}
- Emotional Driver / Stance: {brief.get('emotional_driver') or 'Curiosity / Investor Stakes'}
- Primary Open Loop (what viewer clicks to discover): {brief.get('open_loop') or 'Resolve the tension opened by the title'}
- DO-NOT-SPOIL RULE: {brief.get('do_not_spoil_note')}
- Hide Company Name / Logo Branding?: {"YES — STRICTLY DO NOT SHOW TICKER OR LOGO!" if brief.get('hide_ticker_branding') else "No (clean logo allowed if it sharpens the story)"}
{paired_hook_line}{why_line}- Opening Spoken Hook: {hook[:500] or '(not supplied)'}
- Full Video Script / Key Beats:
{script_summary[:7500] or '(not supplied)'}

========================================================
PART 1: TITLE + THUMBNAIL AS ONE PUZZLE (5 ROLES)
========================================================
The Thumbnail is the COMPLEMENTARY PUZZLE PIECE to the Locked Title. Pick a distinct role for each concept from:
1. complete_story — Title holds emotion/accusation, Thumbnail supplies the missing catalyst/subject (e.g., "This is Getting REALLY Scary..." + "AI BREAKS CRYPTO?", "Nebius Investors Are WRONG..." + "DILUTION FEARS")
2. binary_question — Title names event/catalyst, Thumbnail reframes into the 2-word gut verdict (e.g., "Is It TOO LATE To Buy TTWO Before GTA 6?" + "PRICED IN?", "Micron $35B Catalyst" + "FLOOR OR TRAP?", "NEBIUS CEO Just Solved 2027 Problem" + "2027 FIXED?")
3. concrete_stakes — Title announces shift, Thumbnail puts visceral proof, document, or chart cliff on screen (e.g., "Ondas CEO PIVOTS" + "WHAT CHANGED?" / "$15 -> $4", "Is SpaceX Flashing WARNING Signs" + "LEAKED DOC")
4. double_down — Title states a clear play/deadline, Thumbnail amplifies conviction without spoiling the withheld piece (e.g., "I'm BUYING This AI Semiconductor Stock BEFORE 2027" + "BUYING BEFORE 2027" + unbranded '?' silicon chip; "Why I SOLD My BMNR" + "NOT GOOD")
5. visual_anchor — Title promises a twist/date, Thumbnail anchors horizon or contrast (e.g., "SoFi Could SHOCK Investors in 2027" + "2026 vs 2027")

STRICT NARRATIVE RULES:
- NEVER contradict the title's emotional stance (a bullish BUY title NEVER gets a bearish WARNING thumbnail!).
- NEVER spoil the Primary Open Loop (if hide_ticker_branding is YES, set hide_branding=true, logo_mode="hide", and use a mystery focal object like a glowing '?' chip/card!).
- STRICTLY 1-3 WORDS TOTAL across overlay_line1 + overlay_line2 (4 words absolute max). Punchy, scannable in 0.2s at 168px mobile width.

========================================================
PART 2: TEVIS'S 5 VISUAL BUILDING BLOCKS (LONG-FORM DNA)
========================================================
Every concept MUST explicitly design all 5 building blocks with STRICT COLOR HARMONY (background lighting hue + headshot rim glow + accent color belong to ONE cohesive palette):

1. BACKGROUND (background_mode + background_desc + palette_id):
   - "dark_grid": Deep near-black navy/obsidian studio with razor-thin faint 6% editorial gridlines fading to pure near-black edges — PRIMARY #1 choice whenever using a chart, document, or clean graphic proof!
   - "topic_scene": Deeply darkened (55%-65% near-black shadows!) cinematic f/1.4 shallow-bokeh scene tied specifically to the video topic (e.g. AI GPU data center racks, silicon circuit board, rocket launchpad) so foreground text & face pop cleanly with ZERO background distraction.
   - "studio_mood": Clean minimal cinema-black studio with subtle harmonized directional spotlight (zero objects, generic fallback when neither grid nor topic scene fits).
   - palette_id choices: royal_navy_gold | micron_tech_blue | sofi_teal | bullish_emerald | crash_crimson | obsidian_minimal

2. HEADSHOT + POP GLOW (headshot_id + headshot_emotion + face_position + pop_glow):
   - Available Real Headshots (pick exact headshot_id):
{hs_lines}
   - Default position: "right" (huge chest-up portrait right ~42%, head near top border, dark blazer/shirt, CALM / SERIOUS / SKEPTICAL direct gaze — STRICTLY NO exaggerated YouTube shock/O-face, NO creepy grin!). Use "center" only for dramatic symmetrical concepts (e.g. 2027 WINNERS/LOSERS).
   - pop_glow choices (HS-C Locked): back_glow_halo (DEFAULT — smooth atmospheric colored back-glow halo behind head & dark blazer harmonized to palette for strong contrast) | neutral_backlight | none

3. TEXT / HOOK (overlay_line1 + overlay_line2 + highlight_mode + highlight_word):
   - Anchored MASSIVE in the BOTTOM-LEFT (upright chunky bold sans-serif — Impact/Montserrat Black feel, NEVER overly skinny/compressed tall letters!).
   - MOBILE 168px WORD LENGTH RULE: Prefer short punchy words (<=7 chars per word when possible, e.g. "$45B / DILUTED?", "NOT GOOD", "BUY HERE?", "2027 FIXED?", "PRICED IN?") so letters stay THICK, WIDE, and effortlessly readable on a phone screen!
   - highlight_mode choices:
     * "red_box": STRAIGHT UPRIGHT solid crimson (#E62020) rectangle hugging ONLY 1 key word (e.g. NOT [GOOD], BUY [HERE?]) — NEVER slanted!
     * "green_box": STRAIGHT UPRIGHT solid emerald (#16A34A) rectangle hugging ONLY 1 key word (e.g. 2027 [FIXED?])
     * "gold_box": STRAIGHT UPRIGHT solid amber/gold rectangle hugging ONLY 1 key word
     * "two_tone": White caps + vivid harmonized accent color on highlight_word with ZERO box (e.g. BUYING / BEFORE [2027] in lime green)
     * "pure_white": Massive pure white caps with ZERO box (when a bold visual carries the color)

4. MAIN FOCAL POINT (focal_type + proof_idea + hide_branding) — STRICT RHYME & REASON COHERENCE LAW:
   - EVERY visual object MUST directly illustrate THIS SPECIFIC STORY — STRICTLY FORBIDDEN to slap a generic falling red stock chart onto a video that isn't about a stock price crash!
     * Non-Chart Thesis / Dilution / Capex / Earnings -> Use "brand_banner" (FP-A: large unmistakable mobile-legible company banner spanning 40-46% width + moody topic scene, ZERO chart!) or "topic_visual".
     * Actual Stock Price Crash / Buy-the-Dip Price Level -> Use "chart_cliff" (FP-B: borderless glowing red cliff line on BG-A dark grid + flat ticker icon) or "chart_dip" (ONLY when price action IS the story!).
     * Hidden / Unnamed Stock -> Use "mystery_object" (FP-C: dramatic 3D unbranded dark chip/prop with massive crisp white '?' + hide_branding=true).
     * Catalyst Date / SEC Filing / Testimony -> Use "document_quote" (FP-D: tilted high-contrast calendar page like "DECEMBER 9" or highlighted filing card — ANTI-REDUNDANCY LAW: NEVER echo the exact same date or words verbatim in both the calendar/card AND the bottom-left headline; e.g., pair a "DECEMBER 9" calendar with "WATCH THIS / DATE?" or "BIGGEST / CATALYST?").
     * CEO / Interview / Scandal -> Use "ceo_or_photo" (photo cutout graded cleanly into scene).
   - LARGE MOBILE-LEGIBLE LOGO RULE: Whenever hide_branding=false and a company logo/banner is shown, make it LARGE and unmistakable at 168px mobile width (bold pill banner or wide clean wordmark spanning 40-46% width — NEVER a tiny floating watermark!).
   - focal_type choices: brand_banner | chart_cliff | mystery_object | document_quote | chart_dip | ceo_or_photo | topic_visual

5. ACCESSORIES (accessories object: circle, arrow, emoji, note) — EARNED A->B RULE ONLY:
   - DEFAULT BOTH circle=false AND arrow=false! Only enable them when they have an OBVIOUS visual job:
     * circle=true ONLY when highlighting ONE specific turning point, calendar date, or person's face (imperfect hand-drawn white or crimson oval).
     * arrow=true ONLY when the curved white arrow PHYSICALLY CONNECTS Element A -> Element B (starting cleanly from ABOVE THE LOWER-LEFT HEADLINE or circled subject and landing right on the circled focal target). STRICTLY BANNED to draw a floating arrow coming from empty dark space!
     * emoji ("" default — use only when it truly adds punch).

TEVIS'S REFERENCE LIBRARY & ANALYTICS:
{win_lines}
{analytics_digest or _build_channel_analytics_digest(ticker)}
{comp_block}
CREATIVE DIRECTION FOR THIS CONTENDER:
{contender_angle or 'Produce 2 genuinely different high-CTR concepts using DIFFERENT puzzle_roles and DIFFERENT focal_types, weigh them against the Locked Title Brief, and put your #1 Pick FIRST (index 0).'}

PROVEN FINANCE OUTLIER THUMBNAIL FORMATS (pick ONE distinct `outlier_format` per concept — never repeat the same format across concepts):
  - dashboard_receipt: Host face + crisp terminal/filing metric card with one massive dollar figure
  - two_graphs: Flat/falling line vs surging line showing instant valuation/business divergence
  - red_to_green: Stark crimson-to-emerald turnaround framing fear flipping to opportunity
  - economics_of: Clean labelled breakdown diagram teasing hidden business-model math
  - you_are_here: Cycle/bell curve with a sharp "YOU ARE HERE" arrow at the inflection point
  - countdown_chart: Forward multi-year catalyst timeline (2026->2030) turning thesis into dated prediction
  - then_vs_now: Side-by-side two-era contrast showing what fundamentally changed
  - spotlight_verdict: Single dramatic lit focal object (chip, filing, logo) + 1 bold verdict word
  - ceo_quote_face: Recognizable CEO portrait + tight 2-3 word verbatim quote hook
  - converging_graph: Two crossing/diverging lines tagged with competing company logos
  - its_over: One giant dominant company logo overshadowing smaller rival logos
  - breaking_news: Crisp broadcast alert strip framing an urgent market shift

Output ONLY valid JSON matching the exact schema:
{{
  "strategy_note": "1-sentence thumbnail psychology takeaway tied to the Locked Title Brief",
  "recommended_index": 0,
  "recommendation_reason": "2-3 crisp sentences explaining WHY Pick #1 beats Pick #2: how it completes the Locked Title's open loop without spoiling it, and why all 5 visual components harmonize at 168px mobile width.",
  "golden_ref_matched": "Closest winning thumbnail vibe (e.g., AI BREAKS CRYPTO?, BUY HERE?, BUYING BEFORE 2027, NOT GOOD)",
  "analytics_signal": "Short 5-10 word creative lever tag",
  "concepts": [
    {{
      "concept_title": "Short concept name",
      "outlier_format": "dashboard_receipt | two_graphs | red_to_green | economics_of | you_are_here | countdown_chart | then_vs_now | spotlight_verdict | ceo_quote_face | converging_graph | its_over | breaking_news",
      "puzzle_role": "complete_story | binary_question | concrete_stakes | double_down | visual_anchor",
      "loop_check": "Title says X -> Thumbnail adds Y -> Viewer still must click to learn Z",
      "archetype": "chart_shock | face_stat | filing_zoom | big_stat_hero | ceo_confrontation | split_versus | no_face_editorial",
      "prop_type": "crash_cliff_chart | v_dip_chart | sec_filing | calendar | stat_hero | custom | none",
      "text_style": "skewed_slab | two_tone_split | minimal_editorial | word_behind_face",
      "verdict_color": "red | green | gold | cyan",
      "palette_id": "royal_navy_gold | micron_tech_blue | sofi_teal | bullish_emerald | crash_crimson | obsidian_minimal",
      "background_mode": "topic_scene | dark_studio",
      "background_desc": "Specific dark moody scene or grid description harmonized to palette",
      "headshot_id": "exact id from list",
      "headshot_emotion": "calm | serious | skeptical | confident",
      "face_position": "right | center | left | none",
      "pop_glow": "back_glow_halo | neutral_backlight | none",
      "overlay_line1": "1-2 words MAX",
      "overlay_line2": "1-2 words MAX (1-3 words TOTAL across both lines)",
      "highlight_mode": "red_box | green_box | gold_box | two_tone | pure_white",
      "highlight_word": "Single key word to box or color (e.g. GOOD or HERE? or 2027)",
      "focal_type": "brand_banner | chart_cliff | mystery_object | document_quote | chart_dip | ceo_or_photo | topic_visual",
      "hide_branding": false,
      "logo_mode": "white | color | banner | pill | hide",
      "accessories": {{"circle": true, "arrow": true, "emoji": "", "note": "Imperfect hand-drawn white circle on cliff peak + curved white arrow pointing to circle"}},
      "callouts": [{{"type": "hand_oval", "color": "white", "target_note": "Circle turning point"}}, {{"type": "curved_arrow", "color": "white", "target_note": "Point to circle"}}],
      "stat_badge": "",
      "proof_idea": "Exact upper-left focal proof detail",
      "composition_brief": "Precise 2-sentence layout & color-harmony brief across all 5 components",
      "why_click": "1-sentence curiosity tension paired with the Locked Title"
    }}
  ]
}}"""


def _check_title_overlap(title: str, overlay_text: str) -> List[str]:
    # Ignore stopwords AND deliberate 1-word action/conviction anchors (BUY, BUYING, 2027, SOLD)
    # that intentionally double down on the title's core promise.
    stop = {
        "the", "a", "an", "is", "are", "to", "of", "in", "on", "for", "and", "or", "but",
        "this", "that", "it", "my", "your", "stock", "stocks", "why", "now", "before", "after",
        "buy", "buying", "bought", "sell", "selling", "sold", "2025", "2026", "2027", "2028",
    }
    t_words = {w.lower() for w in re.findall(r"[a-zA-Z0-9$%]+", title or "") if len(w) > 2 and w.lower() not in stop}
    o_words = [w for w in re.findall(r"[a-zA-Z0-9$%]+", overlay_text or "") if w.lower() in t_words]
    return list(dict.fromkeys(o_words))


def _normalize_concepts(
    raw: Dict[str, Any],
    title: str,
    headshots: List[Dict[str, Any]],
    provider: str,
    title_brief: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    valid_hs = {h["id"] for h in headshots}
    default_hs = headshots[0]["id"] if headshots else "hs_calm_right"
    valid_arch = {a["id"] for a in THUMB_ARCHETYPES}
    out = []
    valid_props = {p["id"] for p in THUMB_PROP_PRESETS} | {"custom"}
    valid_tstyles = {t["id"] for t in THUMB_TEXT_STYLES}
    valid_bg_modes = {x["id"] for x in COMPONENT_OPTIONS["background_modes"]}
    valid_glows = {x["id"] for x in COMPONENT_OPTIONS["pop_glows"]}
    valid_hl_modes = {x["id"] for x in COMPONENT_OPTIONS["highlight_modes"]}
    valid_focal = {x["id"] for x in COMPONENT_OPTIONS["focal_types"]}
    valid_roles = {x["id"] for x in COMPONENT_OPTIONS["puzzle_roles"]}
    force_hide_branding = bool((title_brief or {}).get("hide_ticker_branding"))

    for idx, c in enumerate((raw.get("concepts") or [])[:3]):
        if not isinstance(c, dict):
            continue
        l1 = (c.get("overlay_line1") or "").strip().upper()
        l2 = (c.get("overlay_line2") or "").strip().upper()
        full_ov = f"{l1} {l2}".strip()
        arch = (c.get("archetype") or "face_stat").strip()
        if arch not in valid_arch:
            arch = "face_stat"
        prop_t = (c.get("prop_type") or "").strip()
        if prop_t not in valid_props:
            prop_t = "v_dip_chart" if arch == "chart_shock" else ("calendar" if arch == "filing_zoom" else "stat_hero")
        t_style = (c.get("text_style") or "").strip()
        if t_style not in valid_tstyles:
            t_style = "skewed_slab"
        v_col = (c.get("verdict_color") or "").strip().lower()
        if v_col not in ("red", "green", "gold", "cyan"):
            v_col = "green" if (c.get("palette_id") == "bullish_emerald") else "red"
        f_pos = (c.get("face_position") or "right").strip().lower()
        if f_pos not in ("right", "left", "center", "none"):
            f_pos = "right"
        hide_branding = bool(c.get("hide_branding")) or force_hide_branding
        l_mode = "hide" if hide_branding else (c.get("logo_mode") or "white").strip().lower()
        if l_mode not in ("white", "color", "banner", "pill", "icon", "hide"):
            l_mode = "white"
        valid_callouts = {x["id"] for x in THUMB_CALLOUT_PRESETS}
        clean_callouts = []
        for co in (c.get("callouts") or [])[:4]:
            if isinstance(co, dict):
                ct = (co.get("type") or "").strip().lower()
                if ct in valid_callouts:
                    cc = (co.get("color") or "white").strip().lower()
                    if cc not in ("red", "yellow", "white", "green", "cyan"):
                        cc = "white"
                    clean_callouts.append({
                        "type": ct,
                        "color": cc,
                        "target_note": (co.get("target_note") or "").strip()[:120],
                    })
        pal = (c.get("palette_id") or "royal_navy_gold").strip()
        if pal not in PALETTE_BY_ID:
            pal = "royal_navy_gold"
        hs_id = (c.get("headshot_id") or "").strip()
        if hs_id not in valid_hs:
            emo = (c.get("headshot_emotion") or "").lower()
            matched = next((h["id"] for h in headshots if emo and emo in (h.get("emotion") or "").lower()), default_hs)
            hs_id = matched

        # Normalize Tevis's 5 Building Blocks cleanly
        bg_mode = (c.get("background_mode") or "").strip().lower()
        if bg_mode == "dark_studio":
            bg_mode = "dark_grid"
        if bg_mode not in valid_bg_modes:
            bg_mode = "dark_grid" if prop_t in ("crash_cliff_chart", "v_dip_chart", "support_level_chart", "cutoff_line_chart", "calendar", "sec_filing") else "topic_scene"
        bg_desc = (c.get("background_desc") or "").strip() or (
            "Deep near-black obsidian navy backdrop with faint subtle 6% editorial gridlines"
            if bg_mode == "dark_grid"
            else (
                "Pure dark cinema studio with subtle harmonized directional spotlight"
                if bg_mode == "studio_mood"
                else (c.get("composition_brief") or "Deeply darkened f/1.4 bokeh topic-relevant scene (60% near-black shadows)")[:160]
            )
        )
        pop_glow = (c.get("pop_glow") or "back_glow_halo").strip().lower()
        if pop_glow in ("harmonized", "cool_blue", "emerald_green", "crimson_red", "warm_gold"):
            pop_glow = "back_glow_halo"
        elif pop_glow == "studio_white":
            pop_glow = "neutral_backlight"
        if pop_glow not in valid_glows:
            pop_glow = "back_glow_halo"
        hl_mode = (c.get("highlight_mode") or "").strip().lower()
        if hl_mode not in valid_hl_modes:
            if t_style == "minimal_editorial":
                hl_mode = "pure_white"
            elif t_style == "two_tone_split":
                hl_mode = "two_tone"
            else:
                hl_mode = "green_box" if v_col == "green" else ("gold_box" if v_col == "gold" else "red_box")
        hl_word = (c.get("highlight_word") or "").strip().upper()
        if not hl_word:
            # Default highlight word to the punchiest word on Line 2 (or last word of Line 1)
            l2_words = [w for w in l2.split() if w]
            l1_words = [w for w in l1.split() if w]
            hl_word = l2_words[-1] if l2_words else (l1_words[-1] if l1_words else "")
        focal_type = (c.get("focal_type") or "").strip().lower()
        if focal_type == "text_only":
            focal_type = "brand_banner"
        if focal_type not in valid_focal:
            if hide_branding:
                focal_type = "mystery_object"
            elif prop_t in ("crash_cliff_chart", "cutoff_line_chart"):
                focal_type = "chart_cliff"
            elif prop_t in ("v_dip_chart", "support_level_chart", "projection_curve", "bar_growth_chart", "live_chart"):
                focal_type = "chart_dip"
            elif prop_t in ("calendar", "sec_filing", "scorecard_card", "blurred_trades", "position_card"):
                focal_type = "document_quote"
            elif arch == "ceo_confrontation":
                focal_type = "ceo_or_photo"
            elif prop_t == "none":
                focal_type = "brand_banner"
            else:
                focal_type = "topic_visual"
        raw_acc = c.get("accessories") if isinstance(c.get("accessories"), dict) else {}
        acc_circle = bool(raw_acc.get("circle")) if "circle" in raw_acc else any(co["type"] in ("hand_oval", "target_ring") for co in clean_callouts)
        acc_arrow = bool(raw_acc.get("arrow")) if "arrow" in raw_acc else any(co["type"] in ("curved_arrow", "straight_arrow") for co in clean_callouts)
        acc_emoji = (raw_acc.get("emoji") or "").strip()[:4]
        acc_note = (raw_acc.get("note") or "").strip()[:180] or "; ".join(co["target_note"] for co in clean_callouts if co.get("target_note"))[:180]

        puzzle_role = (c.get("puzzle_role") or "").strip().lower()
        if puzzle_role not in valid_roles:
            puzzle_role = "double_down" if hide_branding else "complete_story"
        loop_check = (c.get("loop_check") or "").strip() or (c.get("why_click") or "").strip()

        hl_color_map = {"red_box": "red", "green_box": "green", "gold_box": "yellow", "two_tone": ("green" if v_col == "green" else "yellow" if v_col == "gold" else "red"), "pure_white": "none"}
        box_shape_map = {"red_box": "sharp_rect", "green_box": "sharp_rect", "gold_box": "sharp_rect", "two_tone": "none", "pure_white": "none"}
        hl_color = (c.get("highlight_color") or hl_color_map.get(hl_mode, "red")).strip().lower()
        if hl_color not in ("red", "green", "yellow", "none"):
            hl_color = "red"
        box_shape = (c.get("box_shape") or box_shape_map.get(hl_mode, "sharp_rect")).strip().lower()
        if box_shape not in ("sharp_rect", "soft_gradient", "tannor_skew_dual", "none"):
            box_shape = "sharp_rect"
        text_finish = (c.get("text_finish") or "clean_matte").strip().lower()
        if text_finish not in ("clean_matte", "metallic_glow"):
            text_finish = "clean_matte"

        components = {
            "background": {
                "mode": bg_mode,
                "description": bg_desc,
                "palette_id": pal,
            },
            "headshot": {
                "headshot_id": hs_id,
                "emotion": (c.get("headshot_emotion") or "serious").strip(),
                "position": f_pos,
                "pop_glow": pop_glow,
            },
            "text": {
                "line1": l1,
                "line2": l2,
                "highlight_mode": hl_mode,
                "highlight_color": hl_color,
                "box_shape": box_shape,
                "text_finish": text_finish,
                "highlight_word": hl_word,
                "placement": "center_behind" if f_pos == "center" else "bottom_left",
            },
            "focal_point": {
                "type": focal_type,
                "description": (c.get("proof_idea") or "").strip(),
                "hide_branding": hide_branding,
                "source_image_path": "",
            },
            "accessories": {
                "circle": acc_circle,
                "arrow": acc_arrow,
                "emoji": acc_emoji,
                "note": acc_note,
            },
            "narrative": {
                "puzzle_role": puzzle_role,
                "loop_check": loop_check,
            },
        }

        overlap = _check_title_overlap(title, full_ov)
        word_cnt = len(full_ov.split())
        raw_fmt = str(c.get("outlier_format") or "").strip().lower()
        fmt_info = FINANCE_FORMAT_MAP.get(raw_fmt)
        if not fmt_info:
            # Infer cleanest matching outlier format from focal/archetype if LLM omitted it
            if focal_type in ("chart_cliff", "chart_dip"):
                fmt_info = FINANCE_FORMAT_MAP["two_graphs"]
            elif focal_type == "ceo_or_photo":
                fmt_info = FINANCE_FORMAT_MAP["ceo_quote_face"]
            elif focal_type == "document_quote":
                fmt_info = FINANCE_FORMAT_MAP["dashboard_receipt"]
            elif focal_type == "mystery_object":
                fmt_info = FINANCE_FORMAT_MAP["spotlight_verdict"]
            else:
                fmt_info = FINANCE_FORMAT_MAP["spotlight_verdict"]
        out.append({
            "id": f"{provider}_{idx}_{uuid.uuid4().hex[:5]}",
            "provider": provider,
            "concept_title": (c.get("concept_title") or f"Concept {idx+1}").strip(),
            "outlier_format": fmt_info["id"],
            "outlier_format_label": fmt_info["label"],
            "puzzle_role": puzzle_role,
            "loop_check": loop_check,
            "archetype": arch,
            "prop_type": prop_t,
            "text_style": t_style,
            "verdict_color": v_col,
            "face_position": f_pos,
            "logo_mode": l_mode,
            "hide_branding": hide_branding,
            "callouts": clean_callouts,
            "palette_id": pal,
            "overlay_line1": l1,
            "overlay_line2": l2,
            "stat_badge": (c.get("stat_badge") or "").strip(),
            "headshot_id": hs_id,
            "headshot_emotion": (c.get("headshot_emotion") or "serious").strip(),
            "proof_idea": (c.get("proof_idea") or "").strip(),
            "composition_brief": (c.get("composition_brief") or "").strip(),
            "why_click": (c.get("why_click") or "").strip(),
            "word_count": word_cnt,
            "title_overlap_words": overlap,
            "has_question": ("?" in full_ov),
            "components": components,
        })
    # Pin the LLM's #1 Recommended Pick at index 0 cleanly
    try:
        rec_idx = int(raw.get("recommended_index", 0) or 0)
    except Exception:
        rec_idx = 0
    if 0 < rec_idx < len(out):
        chosen = out.pop(rec_idx)
        out.insert(0, chosen)
    for i, item in enumerate(out):
        item["is_recommended"] = (i == 0)

    rec_reason = (raw.get("recommendation_reason") or raw.get("strategy_note") or "").strip()
    return {
        "strategy_note": (raw.get("strategy_note") or "").strip(),
        "recommended_index": 0,
        "recommendation_reason": rec_reason,
        "golden_ref_matched": (raw.get("golden_ref_matched") or "").strip(),
        "analytics_signal": (raw.get("analytics_signal") or "").strip(),
        "concepts": out,
    }


def _expire_if_stuck_rendering(conn, g: Dict[str, Any], stale_sec: int = 240) -> Dict[str, Any]:
    """Ensure a crashed/interrupted render worker can never leave a thumbnail spinning forever."""
    if not g or g.get("status") != "rendering":
        return g
    created_s = str(g.get("created_at") or "").strip()
    if not created_s:
        return g
    try:
        dt = datetime.strptime(created_s[:19], "%Y-%m-%d %H:%M:%S")
        # Compare against both UTC and local clock so SQLite CURRENT_TIMESTAMP (UTC) never false-triggers
        age_utc = (datetime.utcnow() - dt).total_seconds()
        age_loc = (datetime.now() - dt).total_seconds()
        age = min(abs(age_utc), abs(age_loc)) if (age_utc >= 0 and age_loc >= 0) else max(age_utc, age_loc)
        if age > stale_sec:
            msg = "Render timed out or was interrupted — click Render to retry."
            conn.execute(
                "UPDATE thumb_generations SET status='error', error_text=? WHERE id=? AND status='rendering'",
                (msg, g["id"]),
            )
            conn.commit()
            g["status"] = "error"
            g["error_text"] = msg
    except Exception:
        pass
    return g


def _hydrate_race_generations(row: Dict[str, Any]) -> None:
    """Attach live thumb_generations rows onto each provider that auto-rendered its #1 Pick."""
    provs = row.get("providers") or {}
    gen_ids = [p.get("gen_id") for p in provs.values() if isinstance(p, dict) and p.get("gen_id")]
    if not gen_ids:
        return
    with with_db() as conn:
        for cid, p in provs.items():
            if not isinstance(p, dict) or not p.get("gen_id"):
                continue
            g = row_to_dict(conn.execute("SELECT * FROM thumb_generations WHERE id=?", (p["gen_id"],)).fetchone())
            if g:
                g = _expire_if_stuck_rendering(conn, g)
                g["audit"] = _safe_json(g.get("audit_json"), {})
                p["gen"] = g


# He used questions a lot lately and they stopped standing out, so only one of the three ideas may be one.
MAY_ASK = "claude"
QUESTION_RULE = {
    False: """

LAST RULE, ABOVE EVERY EXAMPLE: overlay_line1 and overlay_line2 are statements in ALL your concepts, with no question mark, even where the examples or the hook seed above have one. Never choose "binary_question".
Say what is true in this video. Never turn something open into a fact: if the video doesn't answer it, name the event, the number or the stakes instead.""",
    True: """

LAST RULE, ABOVE EVERY EXAMPLE: at most ONE of your concepts may have a question mark in overlay_line1 or overlay_line2, and only if it is clearly stronger than a statement, even where the examples or the hook seed above have one.
A statement has to be true in this video. Never turn something open into a fact.""",
}


def _statement_first(norm: Dict[str, Any]) -> None:
    """If an AI put a question first all the same, its statement goes first. Its reason was about the other order, so that goes."""
    ideas = norm["concepts"]
    if ideas and ideas[0]["has_question"] and any(not c["has_question"] for c in ideas):
        ideas.sort(key=lambda c: c["has_question"])
        for i, c in enumerate(ideas):
            c["is_recommended"] = i == 0
        norm["recommendation_reason"] = ideas[0]["why_click"]


def start_concept_race(
    project_id: str = "",
    title: str = "",
    ticker: str = "",
    hook: str = "",
    script_summary: str = "",
    competitor_id: str = "",
    contenders: Optional[List[str]] = None,
    auto_render_top_picks: bool = True,
    face_mode: str = "full_ai",
    render_engine: str = "gemini",
    logo_path: str = "",
    title_brief: Optional[Dict[str, Any]] = None,
    style_anchor_id: str = "",
    openai_tier: str = "flare",
    results: str = "",
) -> Dict[str, Any]:
    """results: what got clicked lately (cc_title_results.thumbs). It takes the place of the fixed numbers and allows one question at most.
    Non-blocking prepare -> background 3-LLM concept race using Title Creative Brief -> optional auto-render!"""
    ensure_seeded_assets()
    race_id = f"trace_{uuid.uuid4().hex[:10]}"
    contender_list = contenders or ["gemini", "claude", "openai"]

    # Auto-enrich Title Creative Brief from Producer project when project_id is provided
    proj_ctx = get_video_assets(project_id) if project_id else {}
    effective_title = (title or proj_ctx.get("title") or "").strip()
    effective_ticker = (ticker or proj_ctx.get("ticker") or "").strip().upper()
    effective_hook = (hook or proj_ctx.get("hook_excerpt") or "").strip()
    effective_script = (script_summary or proj_ctx.get("script_summary") or "").strip()
    effective_brief = (
        title_brief
        if (isinstance(title_brief, dict) and title_brief.get("locked_title"))
        else (proj_ctx.get("title_brief") or derive_title_brief(effective_title, effective_ticker, {}, effective_script))
    )
    effective_logo = "" if effective_brief.get("hide_ticker_branding") else (logo_path or proj_ctx.get("logo_path") or "")

    with with_db() as conn:
        headshots = rows_to_list(conn.execute("SELECT * FROM thumb_assets WHERE kind='headshot'").fetchall())
        golden = rows_to_list(
            conn.execute("SELECT * FROM thumb_library WHERE kind='mine' AND pinned=1 ORDER BY ctr DESC LIMIT 13").fetchall()
        )
        comp_ref = None
        if competitor_id:
            comp_ref = row_to_dict(conn.execute("SELECT * FROM thumb_library WHERE id=?", (competitor_id,)).fetchone())

        init_providers = {cid: {"status": "running", "error": "", "model": "", "gen_id": ""} for cid in contender_list}
        conn.execute(
            "INSERT INTO thumb_races (id, project_id, ticker, title, hook, script_summary, status, concepts_json, providers_json) "
            "VALUES (?, ?, ?, ?, ?, ?, 'running', '{}', ?)",
            (race_id, project_id, effective_ticker, effective_title, effective_hook, effective_script, json.dumps(init_providers)),
        )
        conn.commit()

    style_dna = get_style_dna()
    analytics_digest = results or _build_channel_analytics_digest(effective_ticker)
    angle_hints = {
        "gemini": "Puzzle focus: Pick 1 = 'concrete_stakes' or 'complete_story' (crisp upper-left chart/proof + massive bottom-left hook + hand-drawn circle/arrow); Pick 2 = 'visual_anchor'. Strictly obey DO-NOT-SPOIL & color harmony.",
        "claude": "Puzzle focus: Pick 1 = 'binary_question' (2-word gut verdict like PRICED IN? / FLOOR OR TRAP? / 2027 FIXED? with upright highlight box); Pick 2 = 'double_down'. Strictly obey DO-NOT-SPOIL & calm direct portrait.",
        "openai": "Puzzle focus: Pick 1 = 'double_down' or 'complete_story' (bold high-contrast focal visual + tight 1-3 word bottom-left typography); Pick 2 = 'concrete_stakes'. Strictly obey DO-NOT-SPOIL & color harmony.",
    }

    if results:
        angle_hints[MAY_ASK] = "Puzzle focus: Pick 1 = 'complete_story', or 'binary_question' if a question is clearly stronger for this story; Pick 2 = 'double_down'. Strictly obey DO-NOT-SPOIL & calm direct portrait."

    def _run_one(cid: str) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
        cfg = load_config()
        keys = tlab._get_provider_keys(cfg)
        prompt = _build_concept_race_prompt(
            title=effective_title, ticker=effective_ticker, hook=effective_hook, script_summary=effective_script,
            style_dna=style_dna, headshots=headshots, golden_winners=golden,
            competitor_ref=comp_ref, contender_angle=angle_hints.get(cid, ""),
            analytics_digest=analytics_digest, title_brief=effective_brief,
        )
        if results:
            prompt += QUESTION_RULE[cid == MAY_ASK]
        try:
            if cid == "gemini":
                if keys.get("gemini"):
                    raw, model = tlab._call_gemini_json(prompt, keys["gemini"], cfg.get("title_lab_gemini_model") or "gemini-3.5-flash")
                else:
                    agy = tlab._find_cli_bin("agy", [cfg.get("agy_bin") or ""])
                    if not agy:
                        raise RuntimeError("No Gemini API key or agy CLI configured")
                    raw, model = tlab._call_agy_json(prompt, CONCEPT_RACE_SCHEMA, agy)
            elif cid == "claude":
                if keys.get("anthropic"):
                    raw, model = tlab._call_anthropic_api_json(prompt, keys["anthropic"], cfg.get("title_lab_claude_model") or "")
                else:
                    cbin = tlab._find_cli_bin("claude")
                    if not cbin:
                        raise RuntimeError("Claude CLI not found and no Anthropic API key set")
                    raw, model = tlab._call_claude_cli_json(prompt, CONCEPT_RACE_SCHEMA, cbin)
            elif cid == "openai":
                if keys.get("openai"):
                    raw, model = tlab._call_openai_api_json(prompt, keys["openai"], cfg.get("title_lab_openai_model") or "gpt-4.1")
                else:
                    obin = tlab._find_cli_bin("codex")
                    if not obin:
                        raise RuntimeError("Codex CLI not found and no OpenAI API key set")
                    raw, model = tlab._call_codex_cli_json(prompt, obin)
            else:
                raise RuntimeError(f"Unknown contender {cid}")

            norm = _normalize_concepts(raw or {}, effective_title, headshots, cid, title_brief=effective_brief)
            if results and cid != MAY_ASK:
                _statement_first(norm)
            gen_id = ""
            # Auto-render this engine's #1 Recommended Pick immediately!
            if auto_render_top_picks and norm.get("concepts"):
                eng = render_engine if (render_engine == "openai" and (keys.get("openai") or "").startswith("sk-")) else "gemini"
                can_render = (eng == "openai" and (keys.get("openai") or "").startswith("sk-")) or bool(keys.get("gemini"))
                if can_render:
                    top = norm["concepts"][0]
                    top_hide = bool(top.get("hide_branding")) or bool(effective_brief.get("hide_ticker_branding"))
                    g = start_render_job({
                        "project_id": project_id,
                        "source_mode": f"race_{cid}_pick1",
                        "engine": eng,
                        "openai_tier": openai_tier,
                        "face_mode": "no_face" if (top.get("archetype") == "no_face_editorial" or top.get("face_position") == "none") else face_mode,
                        "palette_id": top.get("palette_id") or "royal_navy_gold",
                        "archetype": top.get("archetype") or "face_stat",
                        "overlay_line1": top.get("overlay_line1") or "",
                        "overlay_line2": top.get("overlay_line2") or "",
                        "stat_badge": top.get("stat_badge") or "",
                        "proof_idea": top.get("proof_idea") or "",
                        "composition_brief": (
                            f"{top.get('composition_brief') or ''} "
                            f"{'' if top_hide else f'Ticker: {effective_ticker}. '}"
                            f"Matched style vibe: {norm.get('golden_ref_matched') or 'Crisp Modern Studio'}."
                        ).strip(),
                        "components": top.get("components") or {},
                        "title_brief": effective_brief,
                        "style_anchor_id": style_anchor_id,
                        "headshot_id": top.get("headshot_id") or "",
                        "logo_path": "" if top_hide else effective_logo,
                        "competitor_id": competitor_id,
                    })
                    gen_id = g.get("id") or ""
                    norm["recommended_gen_id"] = gen_id
            return cid, {"status": "done", "model": model, "error": "", "gen_id": gen_id}, norm
        except Exception as e:
            return cid, {"status": "error", "model": "", "error": str(e)[:240], "gen_id": ""}, {"strategy_note": "", "concepts": []}

    def _worker():
        providers_state = dict(init_providers)
        concepts_by_provider: Dict[str, Any] = {}
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                futs = [ex.submit(_run_one, cid) for cid in contender_list]
                for f in as_completed(futs):
                    cid, pstate, norm = f.result()
                    providers_state[cid] = pstate
                    concepts_by_provider[cid] = norm
                    with with_db() as conn:
                        conn.execute(
                            "UPDATE thumb_races SET concepts_json=?, providers_json=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                            (json.dumps(concepts_by_provider), json.dumps(providers_state), race_id),
                        )
                        conn.commit()
            any_ok = any(p.get("status") == "done" for p in providers_state.values())
            final_status = "done" if any_ok else "error"
            err = "" if any_ok else "All contenders failed — check Settings -> Linked LLMs"
            with with_db() as conn:
                conn.execute(
                    "UPDATE thumb_races SET status=?, error_text=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (final_status, err, race_id),
                )
                conn.commit()
        except Exception as e:
            cc_work.failed()
            log.warning("thumb_race %s failed: %s", race_id, e)
            with with_db() as conn:
                conn.execute(
                    "UPDATE thumb_races SET status='error', error_text=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (str(e)[:240], race_id),
                )
                conn.commit()

    threading.Thread(target=cc_work.timed("Thumbnail ideas", _worker, race_id), daemon=True).start()
    return get_concept_race(race_id)


def get_concept_race(race_id: str) -> Dict[str, Any]:
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM thumb_races WHERE id=?", (race_id,)).fetchone())
    if not row:
        return {"error": "Concept race not found"}
    row["concepts"] = _safe_json(row.get("concepts_json"), {})
    row["providers"] = _safe_json(row.get("providers_json"), {})
    _hydrate_race_generations(row)
    return row


# ---------- Clean-Plate Pixel-Locked Headshot Compositor (Our Micron Breakthrough!) ----------

def _detect_faces_in_pil(im: Image.Image) -> List[Tuple[float, float, float, float]]:
    """Fast local MediaPipe face detector returning normalized (x, y, w, h) boxes in 0..1."""
    try:
        import numpy as np
        import cc_face as face_mod

        rgb = np.asarray(im.convert("RGB"))
        raw_boxes = face_mod.detect_faces_in_rgb(rgb)
        if not raw_boxes:
            return []
        ih, iw = rgb.shape[:2]
        out: List[Tuple[float, float, float, float]] = []
        for b in raw_boxes:
            if isinstance(b, dict):
                bx = float(b.get("x", 0.0))
                by = float(b.get("y", 0.0))
                bw = float(b.get("w", 0.0))
                bh = float(b.get("h", 0.0))
                if bw > 1.0 or bh > 1.0:
                    bx, by, bw, bh = bx / max(1, iw), by / max(1, ih), bw / max(1, iw), bh / max(1, ih)
                out.append((bx, by, bw, bh))
            elif isinstance(b, (list, tuple)) and len(b) >= 4:
                bx, by, bw, bh = [float(v) for v in b[:4]]
                if bw > 1.0 or bh > 1.0:
                    bx, by, bw, bh = bx / max(1, iw), by / max(1, ih), bw / max(1, iw), bh / max(1, ih)
                out.append((bx, by, bw, bh))
        return out
    except Exception:
        return []


def _make_faceless_style_ref(src_path: Path) -> Path:
    """Return a cached style-reference copy with any human host cropped/masked away so clean-plate
    image generation NEVER copies a face from Golden/Competitor reference thumbnails."""
    cache_dir = THUMB_ROOT / "_faceless_refs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    st = src_path.stat()
    sig = hashlib.md5(f"{src_path.resolve()}|{st.st_size}|{int(st.st_mtime)}|v1".encode()).hexdigest()[:12]
    out_p = cache_dir / f"{src_path.stem}_{sig}.png"
    if out_p.is_file() and out_p.stat().st_size > 2000:
        return out_p
    try:
        im = Image.open(src_path).convert("RGB")
        W, H = im.size
        faces = _detect_faces_in_pil(im)
        # Keep the graphic/typography half cleanly away from any detected host face
        if faces:
            fx_centers = [bx + bw * 0.5 for bx, _, bw, _ in faces]
            if any(cx >= 0.48 for cx in fx_centers):
                cut_x = max(int(W * 0.42), min(int(W * 0.58), int(min(bx for bx, _, bw, _ in faces if bx + bw * 0.5 >= 0.48) * W - W * 0.04)))
                cropped = im.crop((0, 0, cut_x, H))
            else:
                cut_x = min(int(W * 0.58), max(int(W * 0.42), int(max(bx + bw for bx, _, bw, _ in faces) * W + W * 0.04)))
                cropped = im.crop((cut_x, 0, W, H))
        else:
            # Default channel thumbnails place host on the right ~42% — keep left 56% typography/proof only
            cropped = im.crop((0, 0, int(W * 0.56), H))
        cropped.save(out_p, "PNG")
        return out_p
    except Exception:
        return src_path


def _erase_accidental_host_face(bg: Image.Image, target_side: str = "right") -> Image.Image:
    """Safety net for Clean-Plate Lock: if an image generator drew an unwanted person/face inside
    the host zone, smoothly erase that half with a feathered gradient sampled from the plate's own
    studio background color before compositing Tevis's real pixel-locked cutout PNG on top."""
    import numpy as np

    W, H = bg.size
    faces = _detect_faces_in_pil(bg)
    if not faces:
        return bg

    side_faces = []
    for bx, by, bw, bh in faces:
        cx = bx + bw * 0.5
        if target_side == "left" and cx <= 0.55:
            side_faces.append((bx, by, bw, bh))
        elif target_side != "left" and cx >= 0.42:
            side_faces.append((bx, by, bw, bh))
    if not side_faces:
        return bg

    arr = np.asarray(bg.convert("RGBA"), dtype=np.float32)
    # Sample clean dark studio background color from top edge just outside the accidental head
    if target_side == "left":
        max_fx = max(bx + bw for bx, _, bw, _ in side_faces)
        erase_end = min(W, int((max_fx + 0.14) * W))
        feather_end = min(W, erase_end + int(0.10 * W))
        sample_x0 = min(W - 40, max(0, erase_end))
        sample_patch = arr[12:90, sample_x0 : min(W, sample_x0 + 80), :3]
    else:
        min_fx = min(bx for bx, _, _, _ in side_faces)
        # Cover face + shoulders cleanly while preserving mid-left proof badges (e.g. $102B UNLOCK)
        erase_start = max(int(W * 0.57), int((min_fx - 0.04) * W))
        feather_start = max(int(W * 0.51), erase_start - int(0.06 * W))
        sample_x1 = max(40, feather_start)
        sample_patch = arr[12:110, max(0, sample_x1 - 90) : sample_x1, :3]

    if sample_patch.size > 0:
        bg_rgb = np.median(sample_patch.reshape(-1, 3), axis=0)
    else:
        bg_rgb = np.array([10.0, 18.0, 34.0], dtype=np.float32)

    # Subtle vertical studio vignette gradient so the erased host zone looks naturally lit
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    cx_glow = 0.78 if target_side != "left" else 0.22
    dist2 = ((xx - cx_glow) * 1.4) ** 2 + ((yy - 0.44) * 1.1) ** 2
    glow = np.clip(1.0 - dist2 * 0.55, 0.55, 1.18)[..., None]
    fill_rgb = np.clip(bg_rgb[None, None, :] * glow, 4.0, 68.0)

    if target_side == "left":
        mask = np.zeros((1, W), dtype=np.float32)
        mask[:, :erase_end] = 1.0
        if feather_end > erase_end:
            t = np.linspace(1.0, 0.0, feather_end - erase_end, dtype=np.float32)
            mask[:, erase_end:feather_end] = t * t * (3.0 - 2.0 * t)
    else:
        mask = np.zeros((1, W), dtype=np.float32)
        mask[:, erase_start:] = 1.0
        if erase_start > feather_start:
            t = np.linspace(0.0, 1.0, erase_start - feather_start, dtype=np.float32)
            mask[:, feather_start:erase_start] = t * t * (3.0 - 2.0 * t)

    m3 = mask[:, :, None]
    out_rgb = arr[:, :, :3] * (1.0 - m3) + fill_rgb * m3
    out_rgba = np.concatenate([np.clip(out_rgb, 0, 255), arr[:, :, 3:4]], axis=2).astype(np.uint8)
    log.info("Thumbnail Studio: erased unwanted AI-drawn face from %s host zone of clean plate", target_side)
    return Image.fromarray(out_rgba, "RGBA")


def composite_clean_plate_with_headshot(
    clean_plate_path: Path,
    headshot_path: Path,
    out_path: Path,
    placement: Optional[Dict[str, Any]] = None,
    palette_id: str = "royal_navy_gold",
) -> Path:
    """Composite Tevis's exact untouched transparent PNG headshot pixel-for-pixel onto a 1280x720 clean plate."""
    W, H = 1280, 720
    bg = Image.open(clean_plate_path).convert("RGBA")
    if bg.size != (W, H):
        # Center-crop to 16:9 then resize cleanly
        bw, bh = bg.size
        target_ratio = W / H
        cur_ratio = bw / bh
        if cur_ratio > target_ratio:
            nw = int(bh * target_ratio)
            left = (bw - nw) // 2
            bg = bg.crop((left, 0, left + nw, bh))
        elif cur_ratio < target_ratio:
            nh = int(bw / target_ratio)
            top = (bh - nh) // 2
            bg = bg.crop((0, top, bw, top + nh))
        bg = bg.resize((W, H), Image.LANCZOS)

    place = placement or {}
    box_cx = (float(place.get("x", 58)) + float(place.get("w", 40)) * 0.5) if place else 78.0
    target_side = "left" if box_cx < 45.0 else "right"
    bg = _erase_accidental_host_face(bg, target_side=target_side)

    fg = Image.open(headshot_path).convert("RGBA")
    a_chan = fg.split()[3].point(lambda p: 255 if p > 15 else 0)
    bbox = a_chan.getbbox()
    if bbox:
        fg = fg.crop(bbox)

    if place.get("flipX"):
        fg = fg.transpose(Image.FLIP_LEFT_RIGHT)

    fw, fh = fg.size
    h_pct = float(place.get("h", 90)) / 100.0
    h_pct = max(0.45, min(1.08, h_pct))
    target_h = int(H * h_pct)
    target_w = max(1, int(fw * (target_h / fh)))
    fg_resized = fg.resize((target_w, target_h), Image.LANCZOS)

    # Default right-aligned cleanly clearing bottom-left text & covering timestamp corner
    if "x" in place and place["x"] is not None:
        # Align center of headshot to the dragged box center X
        box_x = float(place["x"]) / 100.0 * W
        box_w = float(place.get("w", 40)) / 100.0 * W
        x = int(box_x + (box_w - target_w) / 2.0)
    else:
        x = W - target_w + int(W * 0.05)

    if "y" in place and place["y"] is not None:
        y = int(float(place["y"]) / 100.0 * H)
        # Snap near bottom if within 5% of bottom so blazer never floats mid-air
        if abs((y + target_h) - H) < H * 0.08:
            y = H - target_h
    else:
        y = H - target_h

    pal = PALETTE_BY_ID.get(palette_id, BRAND_PALETTES[0])
    rim_rgb = tuple(pal.get("rim_rgb") or (120, 175, 255))

    alpha = fg_resized.split()[3]

    # Subtle ambient separation halo matched to scene palette (zero harsh neon!)
    rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rim_mask = Image.new("L", (W, H), 0)
    rim_mask.paste(alpha, (x, y - 3))
    rim_mask = rim_mask.filter(ImageFilter.GaussianBlur(radius=14))
    rim.paste(Image.new("RGBA", (W, H), (*rim_rgb, 62)), (0, 0), rim_mask)

    # Natural studio drop shadow
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow_mask = Image.new("L", (W, H), 0)
    shadow_mask.paste(alpha, (x - 14, y + 8))
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(radius=20))
    shadow.paste(Image.new("RGBA", (W, H), (2, 6, 14, 175)), (0, 0), shadow_mask)

    fg_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fg_layer.paste(fg_resized, (x, y))

    comp = Image.alpha_composite(bg, rim)
    comp = Image.alpha_composite(comp, shadow)
    comp = Image.alpha_composite(comp, fg_layer).convert("RGB")
    comp.save(out_path, "PNG")
    return out_path


def _normalize_to_1280x720(img_bytes: bytes, out_path: Path) -> Path:
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    W, H = 1280, 720
    if im.size != (W, H):
        bw, bh = im.size
        target_ratio = W / H
        cur_ratio = bw / bh
        if cur_ratio > target_ratio:
            nw = int(bh * target_ratio)
            left = (bw - nw) // 2
            im = im.crop((left, 0, left + nw, bh))
        elif cur_ratio < target_ratio:
            nh = int(bw / target_ratio)
            top = (bh - nh) // 2
            im = im.crop((0, top, bw, top + nh))
        im = im.resize((W, H), Image.LANCZOS)
    im.save(out_path, "PNG")
    return out_path


# ---------- Multimodal Image Engines (Gemini Nano Banana 3 + OpenAI gpt-image-2.6) ----------

GEMINI_IMAGE_MODELS: Tuple[str, ...] = (
    "gemini-nano-banana-3",
    "gemini-nano-banana-2.1",
    "gemini-3.1-flash-image",
    "gemini-2.5-flash-image",
)

OPENAI_IMAGE_MODELS_FLARE: Tuple[str, ...] = (
    "gpt-image-2.6-flare",
    "gpt-image-2.5-flare",
    "gpt-image-2.6-sunburst",
    "gpt-image-1",
)

OPENAI_IMAGE_MODELS_SUNBURST: Tuple[str, ...] = (
    "gpt-image-2.6-sunburst",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-1",
)


def _call_gemini_image_gen(
    prompt: str,
    ref_images: List[Tuple[str, Path]],
    api_key: str,
    aspect_ratio: str = "16:9",
) -> Tuple[bytes, str]:
    """Call Gemini Nano Banana 3 (1K 16:9 or 9:16) with automatic fallback chain; returns (image_bytes, model_used)."""
    parts: List[Dict[str, Any]] = []
    for label, p in ref_images:
        if not p or not p.exists():
            continue
        mime, _ = mimetypes.guess_type(str(p))
        mime = mime or "image/png"
        b64 = base64.b64encode(p.read_bytes()).decode("ascii")
        parts.append({"text": f"[Reference Image: {label}]"})
        parts.append({"inlineData": {"mimeType": mime, "data": b64}})
    parts.append({"text": prompt})

    body_with_cfg = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE", "TEXT"],
            "imageConfig": {
                "aspectRatio": aspect_ratio or "16:9",
                "imageSize": "1K",
            },
        },
    }
    body_plain = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseModalities": ["IMAGE", "TEXT"],
        },
    }
    payload_with_cfg = json.dumps(body_with_cfg).encode("utf-8")
    payload_plain = json.dumps(body_plain).encode("utf-8")

    last_err = "Gemini image generation failed"
    for model in GEMINI_IMAGE_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"
        attempts = [payload_with_cfg, payload_plain] if "2.5" not in model else [payload_plain]
        for payload in attempts:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=110) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for cand in data.get("candidates") or []:
                    for part in (cand.get("content") or {}).get("parts") or []:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            log.info("Gemini thumbnail rendered via %s", model)
                            return base64.b64decode(inline["data"]), model
                last_err = f"{model} returned no image data"
                break
            except urllib.error.HTTPError as e:
                err_txt = e.read().decode("utf-8", errors="ignore")[:300]
                last_err = f"{model} HTTP {e.code}: {err_txt}"
                if e.code == 400 and payload is payload_with_cfg and len(attempts) > 1:
                    continue
                if e.code in (400, 404):
                    break
                raise RuntimeError(last_err)
            except Exception as e:
                last_err = f"{model}: {e}"
                break
    raise RuntimeError(last_err)


def _call_openai_gpt_image(
    prompt: str,
    ref_images: List[Tuple[str, Path]],
    api_key: str,
    tier: str = "flare",
) -> Tuple[bytes, str]:
    """Call OpenAI GPT Image 2.6 (flare or sunburst) with automatic fallback chain; returns (image_bytes, model_used)."""
    valid_refs = [(lbl, p) for lbl, p in ref_images if p and p.exists()]
    models = OPENAI_IMAGE_MODELS_SUNBURST if (tier or "").lower() == "sunburst" else OPENAI_IMAGE_MODELS_FLARE
    quality = "high" if (tier or "").lower() == "sunburst" else "medium"

    # Pre-encode PNG bytes once so fallback across model IDs is fast
    encoded_refs: List[Tuple[int, bytes]] = []
    for idx, (_lbl, p) in enumerate(valid_refs[:5]):
        im = Image.open(p).convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        encoded_refs.append((idx, buf.getvalue()))

    last_err = "OpenAI image generation failed"
    for model in models:
        try:
            if not encoded_refs:
                body = json.dumps({
                    "model": model,
                    "prompt": prompt,
                    "size": "1536x1024",
                    "quality": quality,
                }).encode("utf-8")
                req = urllib.request.Request(
                    "https://api.openai.com/v1/images/generations",
                    data=body,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=130) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                b64 = (data.get("data") or [{}])[0].get("b64_json")
                if b64:
                    log.info("OpenAI thumbnail rendered via %s", model)
                    return base64.b64decode(b64), model
                last_err = f"{model} returned no b64_json"
                continue

            boundary = f"----ClipCutterBoundary{uuid.uuid4().hex[:12]}"
            chunks: List[bytes] = []

            def add_field(name: str, val: str) -> None:
                chunks.append(f"--{boundary}\r\n".encode())
                chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode("utf-8"))

            add_field("model", model)
            add_field("prompt", prompt)
            add_field("size", "1536x1024")
            add_field("quality", quality)

            for idx, png_bytes in encoded_refs:
                chunks.append(f"--{boundary}\r\n".encode())
                chunks.append(
                    f'Content-Disposition: form-data; name="image[]"; filename="ref_{idx}.png"\r\n'
                    f'Content-Type: image/png\r\n\r\n'.encode("utf-8")
                )
                chunks.append(png_bytes)
                chunks.append(b"\r\n")

            chunks.append(f"--{boundary}--\r\n".encode())
            body_bytes = b"".join(chunks)

            req = urllib.request.Request(
                "https://api.openai.com/v1/images/edits",
                data=body_bytes,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=140) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            b64 = (data.get("data") or [{}])[0].get("b64_json")
            if b64:
                log.info("OpenAI thumbnail rendered via %s", model)
                return base64.b64decode(b64), model
            last_err = f"{model} edits returned no image"
        except urllib.error.HTTPError as e:
            err_txt = e.read().decode("utf-8", errors="ignore")[:300]
            last_err = f"{model} HTTP {e.code}: {err_txt}"
            if e.code in (400, 404):
                continue
            raise RuntimeError(last_err)
        except Exception as e:
            last_err = f"{model}: {e}"
            continue
    raise RuntimeError(last_err)


# ---------- Stage B & C: 5-Component Render + Cross-Model Surgical Refinement ----------

def _describe_pop_glow(pop_glow: str, pal: Dict[str, Any]) -> str:
    # Locked Component 3 (HS-C): Atmospheric Color-Harmonized Back-Glow Halo behind head & dark blazer for crisp contrast.
    default_halo = (
        f"rich smooth atmospheric colored back-glow halo (HS-C) radiating softly behind Tevis's head and dark-blazer shoulders, "
        f"harmonized strictly to the thumbnail's accent palette ({pal['name']} / {pal['accent']}) for strong foreground contrast and clean dark-blazer separation (ZERO hard white sticker outline)"
    )
    m = {
        "back_glow_halo": default_halo,
        "harmonized": default_halo,
        "cool_blue": "rich smooth atmospheric cool cyan-blue back-glow halo (#38BDF8) behind head and dark-blazer shoulders for strong contrast",
        "emerald_green": "rich smooth atmospheric emerald-green back-glow halo (#22C55E) behind head and dark-blazer shoulders for strong contrast",
        "crimson_red": "rich smooth atmospheric crimson-red back-glow halo (#EF4444) behind head and dark-blazer shoulders for strong contrast",
        "warm_gold": "rich smooth atmospheric warm amber-gold back-glow halo (#E3AD5B) behind head and dark-blazer shoulders for strong contrast",
        "neutral_backlight": "clean subtle cool-white studio backlight directly behind head and shoulders for crisp dark-blazer separation without color tint",
        "studio_white": "clean subtle cool-white studio backlight directly behind head and shoulders for crisp dark-blazer separation without color tint",
        "none": "clean front studio key light with pure dark studio backdrop behind shoulders (no back-glow halo)",
    }
    return m.get((pop_glow or "back_glow_halo").lower(), default_halo)


def _build_render_prompt(
    overlay_line1: str,
    overlay_line2: str,
    stat_badge: str,
    palette_id: str,
    archetype: str,
    proof_idea: str,
    composition_brief: str,
    face_mode: str,
    has_rough_comp: bool,
    style_dna: Dict[str, Any],
    tweak_note: str = "",
    components: Optional[Dict[str, Any]] = None,
    title_brief: Optional[Dict[str, Any]] = None,
    is_refinement: bool = False,
) -> str:
    pal = PALETTE_BY_ID.get(palette_id, BRAND_PALETTES[0])
    comp = components if isinstance(components, dict) else {}
    bg_c = comp.get("background") if isinstance(comp.get("background"), dict) else {}
    hs_c = comp.get("headshot") if isinstance(comp.get("headshot"), dict) else {}
    txt_c = comp.get("text") if isinstance(comp.get("text"), dict) else {}
    foc_c = comp.get("focal_point") if isinstance(comp.get("focal_point"), dict) else {}
    acc_c = comp.get("accessories") if isinstance(comp.get("accessories"), dict) else {}
    brief = title_brief if isinstance(title_brief, dict) else {}

    l1 = (txt_c.get("line1") or overlay_line1 or "").strip().upper()
    l2 = (txt_c.get("line2") or overlay_line2 or "").strip().upper()
    # Resolve Tevis's Locked Option D Typography + 3 Orthogonal Variations (Color, Box Shape, Text Finish)
    hl_mode = (txt_c.get("highlight_mode") or "red_box").strip().lower()
    legacy_color = {"red_box": "red", "green_box": "green", "gold_box": "yellow", "two_tone": ("green" if pal["id"] == "bullish_emerald" else "yellow"), "pure_white": "none"}
    legacy_shape = {"red_box": "sharp_rect", "green_box": "sharp_rect", "gold_box": "sharp_rect", "two_tone": "none", "pure_white": "none"}
    hl_color = (txt_c.get("highlight_color") or legacy_color.get(hl_mode, "red")).strip().lower()
    box_shape = (txt_c.get("box_shape") or legacy_shape.get(hl_mode, "sharp_rect")).strip().lower()
    text_finish = (txt_c.get("text_finish") or "clean_matte").strip().lower()
    hl_word = (txt_c.get("highlight_word") or "").strip().upper()
    if not hl_word:
        l2_words = [w for w in l2.split() if w]
        l1_words = [w for w in l1.split() if w]
        hl_word = l2_words[-1] if l2_words else (l1_words[-1] if l1_words else "")

    bg_mode = (bg_c.get("mode") or "dark_grid").strip().lower()
    bg_desc = (bg_c.get("description") or "").strip()
    face_pos = (hs_c.get("position") or "right").strip().lower()
    hs_emotion = (hs_c.get("emotion") or "serious, calm, direct").strip()
    pop_glow = (hs_c.get("pop_glow") or "back_glow_halo").strip().lower()
    focal_type = (foc_c.get("type") or "brand_banner").strip().lower()
    focal_desc = (foc_c.get("description") or proof_idea or "").strip()
    hide_branding = bool(foc_c.get("hide_branding")) or bool(brief.get("hide_ticker_branding"))

    # Helper specs for Locked Option D Core + Variations
    color_tokens = {
        "red": ("crimson (#E62020)", "#FF2E2E -> #B91C1C", "crisp WHITE", "red"),
        "green": ("vivid emerald green (#22C55E)", "#4ADE80 -> #16A34A", "PURE BLACK (#0A0D12)", "green"),
        "yellow": ("vivid bright yellow (#FACC15)", "#FEF08A -> #EAB308", "PURE BLACK (#0A0D12)", "warm yellow/gold"),
        "none": ("pure white", "#FFFFFF -> #E2E8F0", "crisp WHITE", "none"),
    }
    col_hex, col_grad, col_text_contrast, col_glow = color_tokens.get(hl_color, color_tokens["red"])

    if text_finish == "metallic_glow":
        finish_rule = (
            "METALLIC SHIMMER & LUMINOUS GLOW FINISH: Render white headline letters with a crisp vertical brushed bright-white-to-cool-silver metallic sheen "
            "and deep dark cast shadow; render accented text with a luminous glowing brushed metallic gradient (rich specular rim sparkle + subtle soft ambient glow)."
        )
    else:
        finish_rule = (
            "CLEAN MATTE STUDIO FINISH: Pure bright razor-sharp matte letters with a clean dark cast shadow (zero muddy glow, zero chrome bevel, zero film grain)."
        )

    if hl_color == "none" or box_shape == "none":
        if hl_color == "none":
            box_rule = "ZERO background box! Render ALL headline words in pure crisp Option D white uppercase (with Clean Matte or Brushed Silver Metallic finish as specified)."
        else:
            accent_hex = "#4ADE80" if hl_color == "green" else ("#FACC15" if hl_color == "yellow" else "#FF3B30")
            box_rule = (
                f'ZERO background box! Render "{hl_word}" in vivid {col_glow} ({accent_hex}, with luminous metallic glow if Metallic finish is selected) '
                f'and all other headline words in crisp white, keeping Line 1 and Line 2 the EXACT SAME CAP HEIGHT.'
            )
    elif box_shape == "soft_gradient":
        box_rule = (
            f'SOFT GRADIENT HIGHLIGHT PLATE: Highlight ONLY "{hl_word}" inside a smooth rounded-corner (~14px corner radius) rich {col_grad} gradient highlight plate '
            f'with a gentle feathered {col_glow} edge glow blending smoothly into the dark backdrop (NO harsh flat sharp box corners). '
            f'STRICT CONTRAST LAW: Render "{hl_word}" inside this {hl_color} plate in {col_text_contrast} letters! All other words remain crisp white.'
        )
    elif box_shape in ("tannor_skew_dual", "angled_dual"):
        setup_word = l1 or "IN"
        payoff_word = l2 or hl_word or "2027?!"
        box_rule = (
            f'ANGLED SKEWED DUAL-BOX: Tilt/skew the Option D typography ~4 degrees upward to the right with dynamic angled trapezoid/parallelogram boxes: '
            f'(a) Compact overlapping sharp white skewed tag on "{setup_word}" with PURE BLACK (#0A0D12) letters tucked cleanly at top-left overlapping the main banner; '
            f'(b) Bold angled skewed {col_hex} trapezoid banner on "{payoff_word}" with {col_text_contrast} Option D letters inside and crisp dark drop shadow!'
        )
    else:
        box_rule = (
            f'SHARP UPRIGHT INLINE BOX: Highlight ONLY the single key word "{hl_word}" inside a STRAIGHT, UPRIGHT, clean solid {col_hex} rectangle '
            f'inline on the exact same baseline (sharp 90-degree corners, tight symmetric padding, NOT slanted, NOT skewed, NOT rounded pill). '
            f'STRICT CONTRAST LAW: Render "{hl_word}" inside this {hl_color} box in {col_text_contrast} letters (WHITE on Red; PURE BLACK on Green or Yellow)! '
            f'All other headline words remain pure bold white.'
        )

    # SURGICAL REFINEMENT MODE (v2 -> v3 -> v4): Preserve parent image, change ONLY requested pieces!
    if is_refinement:
        edit_instructions = (tweak_note or "").strip() or "Apply the updated 5-component settings cleanly while preserving untouched areas."
        lines_spec = "\n".join(
            x for x in [
                f'  - Line 1 (top): "{l1}"' if l1 else "",
                f'  - Line 2 (bottom, EXACT SAME CAP HEIGHT as Line 1): "{l2}"' if l2 else "",
                f'  - Locked Option D Variation: color={hl_color} ({col_text_contrast} text), box_shape={box_shape}, finish={text_finish} on "{hl_word}"',
            ] if x
        )
        return f"""SURGICAL THUMBNAIL REVISION (16:9 YouTube thumbnail, 1280x720).

Start directly from the "Previous Version to Refine" reference image.
KEEP the overall composition, Tevis's exact facial likeness & calm expression, lighting quality, and every UNTOUCHED element LOCKED.

APPLY ONLY THESE SPECIFIC CHANGES:
{edit_instructions}

CURRENT TARGET COMPONENT SPEC (for reference on changed items — do NOT drift untouched items):
- Locked Option D Typography (chunky modern athletic grotesque ALL CAPS, EQUAL CAP HEIGHT on both rows, left-aligned, NEVER add slashes or squished '?'):
{lines_spec}
  - Box Rule: {box_rule}
  - Finish: {finish_rule}
- Background: {bg_mode} — {bg_desc or pal['name']}
- Headshot Pop Glow: {_describe_pop_glow(pop_glow, pal)}
- Main Focal Point ({focal_type}): {focal_desc or 'Preserve focal visual from previous version'}
- Accessories: circle={bool(acc_c.get('circle'))}, arrow={bool(acc_c.get('arrow'))}, emoji="{acc_c.get('emoji') or ''}" ({acc_c.get('note') or 'strictly A->B earned arrows only'})
{'- DO-NOT-SPOIL: Keep company name, ticker, and brand logos COMPLETELY HIDDEN!' if hide_branding else ''}

HARD RULES:
- Strictly ZERO film grain, ZERO haze, ZERO gibberish text, ZERO YouTube UI chrome.
- Maintain strict color harmony between background lighting, rim glow, and highlight accent.
- Keep bottom-right 280x120 corner clear of text."""

    # FRESH v1 GENERATION MODE — Built cleanly around Tevis's 5 Components & Locked Option D DNA
    if face_mode == "no_face" or face_pos == "none":
        host_block = (
            "2. HEADSHOT: NONE (Zero-face editorial layout). Do NOT draw any person, face, or silhouette. "
            "Let the massive focal visual and ultra-crisp typography command 100% of the frame."
        )
    elif face_mode == "clean_plate_lock":
        side_txt = "LEFT ~42%" if face_pos == "left" else ("CENTER ~36%" if face_pos == "center" else "RIGHT ~42%")
        host_block = (
            f"2. HEADSHOT ZONE (Clean-Plate Lock): Leave the {side_txt} of the frame COMPLETELY EMPTY of any person or face! "
            "Continue the dark atmospheric background cleanly across that zone with a subtle studio spotlight so Tevis's untouched PNG portrait can be composited locally. "
            "Do NOT draw any face, head, or silhouette!"
        )
    else:
        pos_desc = (
            "LARGE in the DEAD CENTER chest-up (head near top border, symmetrical composition flanking him left and right)"
            if face_pos == "center"
            else (
                "LARGE on the LEFT ~42% of the frame (chest-up, top of hair nearly grazing the top border)"
                if face_pos == "left"
                else "LARGE on the RIGHT ~42% of the frame (chest-up, top of hair nearly grazing the top border, dark blazer naturally covering the bottom-right YouTube timestamp corner)"
            )
        )
        host_block = (
            f"2. HEADSHOT + POP GLOW (Full AI Studio Blend): Place the EXACT man from the 'Host Portrait' reference image {pos_desc}. "
            f"Preserve his exact face, hair, stubble, dark navy blazer over black crew-neck tee, and a natural {hs_emotion} direct-to-camera expression "
            "(STRICTLY NO exaggerated YouTube shock/O-face, NO creepy wide-eyed grin!). "
            f"Lighting & Separation: Bright clean front studio key light on his face + {_describe_pop_glow(pop_glow, pal)}. NO thick white sticker outline."
        )

    text_placement = (
        "spanning bold behind/around the centered portrait with strong legibility"
        if face_pos == "center"
        else ("anchored MASSIVE in the LOWER-RIGHT" if face_pos == "left" else "anchored MASSIVE in the LOWER-LEFT (left-aligned cleanly under the upper-left focal zone)")
    )

    text_lines_spec = []
    if l1:
        text_lines_spec.append(f'   - Line 1 (top): "{l1}"')
    if l2:
        text_lines_spec.append(f'   - Line 2 (bottom, EXACT SAME FONT HEIGHT as Line 1): "{l2}"')
    if stat_badge:
        text_lines_spec.append(f'   - Optional Small Crisp Stat Tag: "{stat_badge}"')
    if not text_lines_spec:
        text_lines_spec.append('   - Line 1 (top): "WATCH THIS"')

    # Component 1: Background (Locked Component 2 — Dark Grid | Darker Topic Bokeh | Studio Spotlight)
    if bg_mode == "dark_studio":
        bg_mode = "dark_grid"
    if bg_mode == "topic_scene":
        bg_rule = (
            f"DEEPLY DARKENED CINEMATIC TOPIC BOKEH (BG-B): Atmospheric topic-relevant scene ({bg_desc or 'subtle out-of-focus dark scene tied directly to the video'}) "
            f"shot with heavy f/1.4 shallow depth-of-field bokeh and pushed DARK into deep near-black shadows (55%-65% near-black {pal['bg_deep']} + heavy dark vignette behind the left text zone) "
            f"so foreground typography, focal point, and portrait POP dramatically with ZERO background distraction."
        )
    elif bg_mode == "studio_mood":
        bg_rule = (
            f"MINIMAL STUDIO SPOTLIGHT (BG-D): Pure dark cinema studio backdrop ({pal['bg_deep']} outer edges, zero literal room or objects) "
            f"with a subtle, clean directional volumetric spotlight harmonized to {pal['name']} ({pal['bg_center']}) — understated, zero distraction, zero film grain."
        )
    else:
        bg_rule = (
            f"DARK STUDIO + SUBTLE 6% EDITORIAL GRID (BG-A): Deep near-black obsidian/navy studio backdrop ({pal['bg_deep']} fading gently to subtle {pal['bg_center']} radial glow behind center) "
            f"with razor-thin faint 6% editorial gridlines fading smoothly into pure near-black outer edges — ultra-clean, zero scene objects, built for crisp charts & graphics."
        )

    # Component 4: Main Focal Point (Locked 4 Proven Archetypes FP-A..D + Photo/Topic)
    if focal_type == "text_only":
        focal_type = "brand_banner"
    focal_zone = "UPPER-RIGHT" if face_pos == "left" else ("FLANKING LEFT & RIGHT" if face_pos == "center" else "UPPER-LEFT (~52% width x 50% height, sitting cleanly above the bottom-left text with balanced breathing room)")
    chart_icon_clause = (
        " Leave the upper-left corner above the price line COMPLETELY EMPTY & CLEAN dark grid — STRICTLY ZERO icons, ZERO candlestick symbols, ZERO corner badges!"
        if hide_branding
        else " Paired with one crisp flat ticker/brand icon top-left sized clearly for 168px mobile."
    )
    focal_type_notes = {
        "brand_banner": (
            "FP-A LOCKED CLEAN EDITORIAL (BRANDING HIDDEN): ZERO company name, ZERO ticker, ZERO substitute icon or candlestick badge — let the bold typography, portrait, and moody background carry 100% of the frame."
            if hide_branding
            else "FP-A LOCKED LARGE BRAND BANNER (ZERO CHART): Render ONE large, unmistakable mobile-legible company pill banner or bold wordmark (~42%-46% width, ~14% height) upper-left sized for effortless 168px phone reading. STRICTLY ZERO stock chart and ZERO filler props!"
        ),
        "chart_cliff": f"FP-B LOCKED BORDERLESS CLIFF CHART: Render a sharp glowing red stock/crypto price line trending up from left then plunging vertically off a cliff directly over the faint 6% background grid (STRICTLY NO hard rectangular chart box border to break through!), staying 100% cleanly ABOVE the lower-left headline.{chart_icon_clause}",
        "mystery_object": "FP-C LOCKED MYSTERY UNBRANDED ? PROP: Render a dramatic, razor-sharp 3D dark matte-black & brushed-metal unbranded topic prop (e.g. slightly angled AI semiconductor processor chip or sealed dossier card) with harmonized underglow and a MASSIVE crisp pure-white '?' centered cleanly on top. STRICT DO-NOT-SPOIL: ZERO company name, ticker, or logo anywhere!",
        "document_quote": "FP-D LOCKED CATALYST CALENDAR / FILING CARD: Render a clean, high-contrast slightly tilted dark-header crisp white catalyst calendar page (bold month header + huge readable day number) OR crisp SEC filing / testimony quote card with bright highlight — sized for effortless 168px mobile reading with ZERO tiny unreadable clutter. ANTI-REDUNDANCY: Complement the bottom-left headline rather than duplicating identical wording.",
        "chart_dip": f"BORDERLESS DIP / LEVEL CHART: Render a crisp glowing price line integrated directly over the faint 6% background grid (STRICTLY NO rectangular chart box border!) showing a clear dip/turning point staying 100% cleanly above the lower-left headline.{chart_icon_clause}",
        "ceo_or_photo": "Cleanly integrated real uploaded photo, screenshot, or CEO cutout from the attached reference image, color-graded smoothly into the dark scene.",
        "topic_visual": "ONE cohesive, uncluttered high-impact visual directly illustrating this specific topic (e.g. bold glowing metric/stat visual, hardware prop, or clean dark-glass card) — STRICTLY DO NOT draw an unrelated generic falling stock chart!",
    }
    branding_rule = (
        " STRICT DO-NOT-SPOIL & ZERO-BADGE RULE: DO NOT draw any company name, stock ticker, brand logo, OR substitute generic finance icon anywhere on the thumbnail (STRICTLY ZERO candlestick icons, ZERO corner badges, ZERO dollar icons — leave empty corner space clean dark background)!"
        if hide_branding
        else " MOBILE-LEGIBLE BRANDING RULE: If showing the company wordmark/logo banner, make it LARGE, crisp, and bold (spanning ~40%-46% of the thumbnail width, ~12%-14% height) so it is effortlessly readable at 168px mobile width — NEVER a tiny unreadable watermark!"
    )
    focal_block = (
        f"4. MAIN FOCAL POINT ({focal_zone}): {focal_desc or focal_type_notes.get(focal_type, 'Clean high-contrast visual proof')}. "
        f"Visual execution: {focal_type_notes.get(focal_type, '')}{branding_rule}"
    )

    # Component 5: Accessories — LOCKED EARNED A->B RULE (Zero floating arrows from thin air!)
    acc_parts = []
    if acc_c.get("circle"):
        acc_parts.append("one slightly imperfect hand-drawn white or crimson-red oval circle tightly framing ONE specific focal detail (the exact chart cliff peak, the catalyst calendar date, or a person's face)")
    if acc_c.get("arrow"):
        acc_parts.append("ONE crisp curved white arrow STARTING FROM ABOVE THE LOWER-LEFT HEADLINE (or from the circled subject) and pointing cleanly up into the circled focal target — STRICT A->B CONNECTION, NEVER a floating arrow coming from empty dark space!")
    if acc_c.get("emoji"):
        acc_parts.append(f"subtle crisp placement of the emoji {acc_c.get('emoji')} near the focal tension")
    if acc_parts:
        acc_block = f"5. ACCESSORIES (LOCKED EARNED A->B): Include {' + '.join(acc_parts)}. {acc_c.get('note') or ''}".strip()
    else:
        acc_block = "5. ACCESSORIES (LOCKED CLEAN): NONE (clean, uncluttered composition — STRICTLY ZERO arrows, ZERO circles, ZERO emojis)."

    rough_rule = (
        "LAYOUT BLUEPRINT (STRICT SPATIAL MATCH): Follow the EXACT positions, proportions, sizing, and relative placement of every element in the attached 'Rough Composition Layout' image "
        "(headshot size/side, focal object placement/size, headline placement/box style, and exact circle/arrow locations) — elevate every element into photorealistic studio-lit YouTube polish while honoring this exact layout!\n"
        if has_rough_comp
        else ""
    )
    extra_tweak = f"\nADDITIONAL DIRECTION:\n{tweak_note}\n" if tweak_note else ""
    brief_ctx = (
        f'\nVIDEO CONTEXT (for visual mood ONLY — do NOT write the video title on the thumbnail): Locked Title = "{brief.get("locked_title")}".'
        if brief.get("locked_title")
        else ""
    )

    return f"""Create ONE ultra-crisp 16:9 YouTube finance thumbnail (1280x720) in Tevis's modern high-contrast studio style.
{rough_rule}
THE 5 COMPONENTS (STRICT COLOR HARMONY — background hue, portrait rim glow, and accent color MUST belong to ONE cohesive color family: {pal['name']}):

1. BACKGROUND: {bg_rule}

{host_block}

3. TEXT / HOOK — LOCKED OPTION D CORE TYPOGRAPHY (render ONLY these exact words — NEVER print a '/' slash, NEVER misspell, uniform letter spacing, ZERO squished '?'):
   Placement: {text_placement}.
   Core Font Lock: Match the exact Option D chunky modern athletic grotesque ALL CAPS letterforms & thick stroke weight from the "Option D Typography Font Swatch" reference (thick vertical stems, clean flat terminals, natural readable width — STRICTLY DO NOT squish into thin tall sticks, ZERO bubbly rounded fonts).
   STRICT EQUAL ROW-HEIGHT RULE: Left-align both lines cleanly with the EXACT SAME CAP HEIGHT / FONT SIZE across Line 1 and Line 2 — NEVER shrink Line 2 smaller than Line 1! (Let shorter rows end naturally rather than stretching them.)
{chr(10).join(text_lines_spec)}
   Box & Contrast Variation: {box_rule}
   Text Finish Variation: {finish_rule}

{focal_block}

{acc_block}
{brief_ctx}
{f'EXTRA COMPOSITION DETAIL: {composition_brief}' if composition_brief else ''}
{extra_tweak}
HARD QUALITY STANDARDS (168px MOBILE-FIRST BAR):
- Every element must earn its place — ZERO random unrelated charts, ZERO floating arrows pointing from nowhere, ZERO lines breaking out of chart frames, ZERO tiny unreadable logos.
- Vector-crisp modern Photoshop/Figma polish: STRICTLY ZERO film grain, ZERO noise speckles, ZERO AI haze/fog, ZERO gibberish text.
- Keep bottom-right 280x120 corner completely free of headline text or key numbers (YouTube duration badge sits there).
- Imagine shrinking this image to 168px wide on a phone screen: the logo/focal point, 1-3 word headline, and Tevis's face must each read effortlessly in 0.3 seconds."""


def _save_b64_data_url(data_url: str, out_path: Path) -> Optional[Path]:
    if not data_url:
        return None
    if "," in data_url:
        data_url = data_url.split(",", 1)[1]
    try:
        raw = base64.b64decode(data_url)
        out_path.write_bytes(raw)
        return out_path
    except Exception:
        return None


def start_render_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Start async image generation (or surgical cross-model refinement) on Gemini Nano Banana 3 or OpenAI GPT Image 2.6."""
    ensure_seeded_assets()
    gen_id = f"tgen_{uuid.uuid4().hex[:10]}"
    project_id = (payload.get("project_id") or "").strip()
    parent_id = (payload.get("parent_id") or "").strip()
    source_mode = (payload.get("source_mode") or "director").strip()
    engine = (payload.get("engine") or "gemini").strip().lower()
    openai_tier = (payload.get("openai_tier") or "flare").strip().lower()
    face_mode = (payload.get("face_mode") or "full_ai").strip()
    palette_id = (payload.get("palette_id") or "royal_navy_gold").strip()
    archetype = (payload.get("archetype") or "face_stat").strip()
    components = payload.get("components") if isinstance(payload.get("components"), dict) else {}
    title_brief = payload.get("title_brief") if isinstance(payload.get("title_brief"), dict) else {}
    style_anchor_id = (payload.get("style_anchor_id") or "").strip()

    txt_c = components.get("text") if isinstance(components.get("text"), dict) else {}
    hs_c = components.get("headshot") if isinstance(components.get("headshot"), dict) else {}
    bg_c = components.get("background") if isinstance(components.get("background"), dict) else {}
    foc_c = components.get("focal_point") if isinstance(components.get("focal_point"), dict) else {}

    overlay_line1 = (payload.get("overlay_line1") or txt_c.get("line1") or "").strip()
    overlay_line2 = (payload.get("overlay_line2") or txt_c.get("line2") or "").strip()
    stat_badge = (payload.get("stat_badge") or "").strip()
    proof_idea = (payload.get("proof_idea") or foc_c.get("description") or "").strip()
    composition_brief = (payload.get("composition_brief") or "").strip()
    tweak_note = (payload.get("tweak_note") or "").strip()
    headshot_id = (payload.get("headshot_id") or hs_c.get("headshot_id") or "").strip()
    if bg_c.get("palette_id") in PALETTE_BY_ID:
        palette_id = bg_c["palette_id"]
    headshot_placement = payload.get("headshot_placement") or {}
    foreground_path_str = (payload.get("foreground_path") or foc_c.get("source_image_path") or "").strip()
    hide_branding = bool(foc_c.get("hide_branding")) or bool(title_brief.get("hide_ticker_branding"))
    logo_path_str = "" if hide_branding else (payload.get("logo_path") or "").strip()
    competitor_id = (payload.get("competitor_id") or "").strip()
    rough_comp_b64 = payload.get("rough_comp_b64") or ""
    extra_ref_b64 = payload.get("extra_ref_b64") or ""
    extra_ref_label = (payload.get("extra_ref_label") or "User-Attached Focal Reference Image (integrate cleanly)").strip()

    version = 1
    parent_row = None
    if parent_id:
        with with_db() as conn:
            parent_row = row_to_dict(conn.execute("SELECT * FROM thumb_generations WHERE id=?", (parent_id,)).fetchone())
        if parent_row:
            version = int(parent_row.get("version") or 1) + 1
            project_id = project_id or parent_row.get("project_id") or ""
            headshot_id = headshot_id or parent_row.get("headshot_id") or ""
            palette_id = palette_id or parent_row.get("palette_id") or "royal_navy_gold"
            archetype = archetype or parent_row.get("archetype") or "face_stat"
            if not components:
                components = _safe_json(parent_row.get("components_json"), {})
            if not overlay_line1 and not overlay_line2:
                parts = (parent_row.get("overlay_text") or "").split(" / ")
                overlay_line1 = parts[0] if parts else ""
                overlay_line2 = parts[1] if len(parts) > 1 else ""

    rough_path: Optional[Path] = None
    if rough_comp_b64:
        rough_path = _save_b64_data_url(rough_comp_b64, GENERATIONS_DIR / f"{gen_id}_rough.png")
    extra_ref_path: Optional[Path] = None
    if extra_ref_b64:
        extra_ref_path = _save_b64_data_url(extra_ref_b64, GENERATIONS_DIR / f"{gen_id}_extraref.png")

    overlay_text = " / ".join(x for x in (overlay_line1, overlay_line2) if x).strip()
    style_dna = get_style_dna()
    prompt = _build_render_prompt(
        overlay_line1=overlay_line1,
        overlay_line2=overlay_line2,
        stat_badge=stat_badge,
        palette_id=palette_id,
        archetype=archetype,
        proof_idea=proof_idea,
        composition_brief=composition_brief,
        face_mode=face_mode,
        has_rough_comp=bool(rough_path),
        style_dna=style_dna,
        tweak_note=tweak_note,
        components=components,
        title_brief=title_brief,
        is_refinement=bool(parent_row),
    )

    with with_db() as conn:
        conn.execute(
            "INSERT INTO thumb_generations (id, project_id, parent_id, version, source_mode, engine, face_mode, "
            "prompt, tweak_note, overlay_text, archetype, palette_id, rough_comp_path, headshot_id, components_json, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'rendering')",
            (gen_id, project_id, parent_id, version, source_mode, engine, face_mode,
             prompt, tweak_note, overlay_text, archetype, palette_id, str(rough_path or ""), headshot_id, json.dumps(components)),
        )
        conn.commit()

    def _worker():
        try:
            cfg = load_config()
            keys = tlab._get_provider_keys(cfg)

            with with_db() as conn:
                hs_row = (
                    row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id=?", (headshot_id,)).fetchone())
                    if headshot_id else None
                )
                if not hs_row:
                    hs_row = row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE kind='headshot' LIMIT 1").fetchone())

                anchor_row = (
                    row_to_dict(conn.execute("SELECT * FROM thumb_library WHERE id=?", (style_anchor_id,)).fetchone())
                    if style_anchor_id else None
                )
                golden = (
                    [anchor_row]
                    if (anchor_row and anchor_row.get("image_path"))
                    else rows_to_list(
                        conn.execute(
                            "SELECT * FROM thumb_library WHERE kind='mine' AND pinned=1 AND image_path != '' "
                            "ORDER BY (CASE WHEN archetype = ? THEN 0 ELSE 1 END), ctr DESC, created_at ASC LIMIT 1",
                            (archetype,),
                        ).fetchall()
                    )
                )
                comp_row = (
                    row_to_dict(conn.execute("SELECT * FROM thumb_library WHERE id=?", (competitor_id,)).fetchone())
                    if competitor_id else None
                )

            hs_path = Path(hs_row["image_path"]) if hs_row and hs_row.get("image_path") else None

            # Assemble multimodal references cleanly
            refs: List[Tuple[str, Path]] = []
            if parent_row:
                prev_src = (
                    parent_row.get("clean_plate_path")
                    if (face_mode == "clean_plate_lock" and parent_row.get("clean_plate_path"))
                    else parent_row.get("image_path")
                )
                if prev_src and Path(prev_src).is_file():
                    refs.append(("Previous Version to Refine (preserve untouched crisp areas & face)", Path(prev_src)))
            if rough_path and rough_path.is_file():
                lbl = (
                    "Updated Manual Layout Sketch (rearrange/match this exact new spatial layout)"
                    if parent_row
                    else "Rough Composition Layout (follow this exact spatial placement)"
                )
                refs.append((lbl, rough_path))
            if extra_ref_path and extra_ref_path.is_file():
                refs.append((extra_ref_label, extra_ref_path))

            if face_mode == "full_ai" and hs_path and hs_path.is_file():
                refs.append(("Host Portrait (preserve Tevis's exact face, hair, stubble, blazer & calm expression)", hs_path))
            if TYPO_ANCHOR_D_PATH.is_file():
                refs.append(("Option D Typography Font Swatch ONLY (match this exact chunky grotesque letterform & thick stroke weight — DO NOT copy its sample words!)", TYPO_ANCHOR_D_PATH))
            if foreground_path_str and Path(foreground_path_str).is_file():
                refs.append(("Attached Focal Proof Image / Screenshot / Photo (integrate cleanly in upper-left)", Path(foreground_path_str)))
            if logo_path_str and not hide_branding and Path(logo_path_str).is_file():
                refs.append(("Official Company Logo (keep small & crisp)", Path(logo_path_str)))

            # Style anchor ONLY on fresh v1 (on surgical refinement, parent_row IS the anchor!)
            if not parent_row:
                for g in golden[:1]:
                    if g and g.get("image_path") and Path(g["image_path"]).is_file():
                        ref_p = Path(g["image_path"])
                        if face_mode in ("clean_plate_lock", "no_face"):
                            ref_p = _make_faceless_style_ref(ref_p)
                            refs.append((f"Typography & Dark Contrast Style Anchor ONLY — DO NOT DRAW ANY PERSON ({g.get('title', '')})", ref_p))
                        else:
                            refs.append((f"Layout, Typography & Contrast Style Anchor ONLY — use Host Portrait for the person's face ({g.get('title', '')})", ref_p))
                if comp_row and comp_row.get("image_path") and Path(comp_row["image_path"]).is_file():
                    comp_p = Path(comp_row["image_path"])
                    if face_mode in ("clean_plate_lock", "no_face"):
                        comp_p = _make_faceless_style_ref(comp_p)
                    refs.append(("Competitor Layout Inspiration (typography & graphic crispness only — NO PERSON)", comp_p))

            model_used = ""
            if engine == "local_recomposite" and parent_row and parent_row.get("clean_plate_path") and Path(parent_row["clean_plate_path"]).exists():
                clean_plate_out = Path(parent_row["clean_plate_path"])
                final_out = GENERATIONS_DIR / f"{gen_id}.png"
                model_used = "local_recomposite"
                if hs_path and hs_path.exists():
                    composite_clean_plate_with_headshot(clean_plate_out, hs_path, final_out, headshot_placement, palette_id)
                else:
                    shutil.copy2(clean_plate_out, final_out)
            else:
                if engine == "openai":
                    api_key = keys.get("openai") or ""
                    if not api_key.startswith("sk-"):
                        raise RuntimeError("No OpenAI API key set — add sk-... in Settings -> Linked LLMs, or use the 1-click ChatGPT Handoff button.")
                    raw_bytes, model_used = _call_openai_gpt_image(prompt, refs, api_key, tier=openai_tier)
                else:
                    api_key = keys.get("gemini") or ""
                    if not api_key:
                        raise RuntimeError("No Gemini API key configured in Settings -> Linked LLMs.")
                    raw_bytes, model_used = _call_gemini_image_gen(prompt, refs, api_key)

                if face_mode == "clean_plate_lock":
                    clean_plate_out = GENERATIONS_DIR / f"{gen_id}_clean_plate.png"
                    _normalize_to_1280x720(raw_bytes, clean_plate_out)
                    final_out = GENERATIONS_DIR / f"{gen_id}.png"
                    if hs_path and hs_path.exists():
                        composite_clean_plate_with_headshot(clean_plate_out, hs_path, final_out, headshot_placement, palette_id)
                    else:
                        shutil.copy2(clean_plate_out, final_out)
                else:
                    clean_plate_out = None
                    final_out = GENERATIONS_DIR / f"{gen_id}.png"
                    _normalize_to_1280x720(raw_bytes, final_out)

            with with_db() as conn:
                conn.execute(
                    "UPDATE thumb_generations SET image_path=?, clean_plate_path=?, model_used=?, status='done', error_text='' WHERE id=?",
                    (str(final_out), str(clean_plate_out or ""), model_used, gen_id),
                )
                conn.commit()
        except Exception as e:
            cc_work.failed()
            log.warning("thumb_gen %s failed: %s", gen_id, e)
            with with_db() as conn:
                conn.execute(
                    "UPDATE thumb_generations SET status='error', error_text=? WHERE id=?",
                    (str(e)[:320], gen_id),
                )
                conn.commit()

    threading.Thread(target=cc_work.timed("Thumbnail picture", _worker, gen_id), daemon=True).start()
    return get_generation(gen_id)


def start_dual_render_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Fire Gemini Nano Banana 3 AND OpenAI GPT Image 2.6 side-by-side from the exact same 5-component brief!"""
    cfg = load_config()
    keys = tlab._get_provider_keys(cfg)
    req_engines = payload.get("engines")
    if isinstance(req_engines, list) and req_engines:
        engines = [str(e).strip().lower() for e in req_engines if str(e).strip().lower() in ("gemini", "openai")]
    else:
        engines = []
        if keys.get("gemini"):
            engines.append("gemini")
        if (keys.get("openai") or "").startswith("sk-"):
            engines.append("openai")
        if not engines:
            engines = ["gemini"]

    gens = []
    for eng in engines:
        sub = dict(payload)
        sub["engine"] = eng
        sub["source_mode"] = payload.get("source_mode") or (f"dual_{eng}")
        gens.append(start_render_job(sub))
    return {"ok": True, "engines": engines, "generations": gens}


def get_generation(gen_id: str) -> Dict[str, Any]:
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM thumb_generations WHERE id=?", (gen_id,)).fetchone())
        if row:
            row = _expire_if_stuck_rendering(conn, row)
    if not row:
        return {"error": "Generation not found"}
    row["audit"] = _safe_json(row.get("audit_json"), {})
    row["components"] = _safe_json(row.get("components_json"), {})
    return row


def upload_external_generation(
    image_bytes: bytes,
    filename: str = "chatgpt_thumb.png",
    project_id: str = "",
    overlay_text: str = "",
    archetype: str = "",
    palette_id: str = "royal_navy_gold",
    engine: str = "chatgpt_bridge",
) -> Dict[str, Any]:
    """Import a thumbnail rendered externally (e.g., from ChatGPT.app or Canva) straight into the filmstrip."""
    gen_id = f"tgen_{uuid.uuid4().hex[:10]}"
    out_path = GENERATIONS_DIR / f"{gen_id}.png"
    _normalize_to_1280x720(image_bytes, out_path)
    with with_db() as conn:
        conn.execute(
            "INSERT INTO thumb_generations (id, project_id, version, source_mode, engine, face_mode, "
            "overlay_text, archetype, palette_id, image_path, status) "
            "VALUES (?, ?, 1, 'upload', ?, 'full_ai', ?, ?, ?, ?, 'done')",
            (gen_id, project_id, engine, overlay_text, archetype, palette_id, str(out_path)),
        )
        conn.commit()
    return get_generation(gen_id)


def stage_chatgpt_bridge(payload: Dict[str, Any], reveal: bool = True) -> Dict[str, Any]:
    """Stage rough comp + headshot + logo + golden winners + exact prompt into a clean Finder folder for ChatGPT.app."""
    ensure_seeded_assets()
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", (payload.get("ticker") or "thumb").strip())[:24]
    folder = BRIDGES_DIR / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{slug}"
    folder.mkdir(parents=True, exist_ok=True)

    staged: List[str] = []
    if payload.get("rough_comp_b64"):
        p = _save_b64_data_url(payload["rough_comp_b64"], folder / "01_Rough_Composition.png")
        if p:
            staged.append(str(p))

    hs_id = (payload.get("headshot_id") or "").strip()
    with with_db() as conn:
        hs_row = row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id=?", (hs_id,)).fetchone()) if hs_id else None
        golden = rows_to_list(conn.execute("SELECT * FROM thumb_library WHERE kind='mine' AND pinned=1 ORDER BY ctr DESC LIMIT 2").fetchall())

    if hs_row and hs_row.get("image_path") and Path(hs_row["image_path"]).exists():
        dst = folder / f"02_Headshot{Path(hs_row['image_path']).suffix}"
        shutil.copy2(hs_row["image_path"], dst)
        staged.append(str(dst))

    for label, key in [("03_Logo", "logo_path"), ("04_Foreground", "foreground_path")]:
        sp = (payload.get(key) or "").strip()
        if sp and Path(sp).exists():
            dst = folder / f"{label}{Path(sp).suffix}"
            shutil.copy2(sp, dst)
            staged.append(str(dst))

    for i, g in enumerate(golden, start=1):
        if g.get("image_path") and Path(g["image_path"]).exists():
            dst = folder / f"05_Golden_Style_{i}.jpg"
            shutil.copy2(g["image_path"], dst)
            staged.append(str(dst))

    prompt = _build_render_prompt(
        overlay_line1=(payload.get("overlay_line1") or "").strip(),
        overlay_line2=(payload.get("overlay_line2") or "").strip(),
        stat_badge=(payload.get("stat_badge") or "").strip(),
        palette_id=(payload.get("palette_id") or "royal_navy_gold").strip(),
        archetype=(payload.get("archetype") or "face_stat").strip(),
        proof_idea=(payload.get("proof_idea") or "").strip(),
        composition_brief=(payload.get("composition_brief") or "").strip(),
        face_mode=(payload.get("face_mode") or "full_ai").strip(),
        has_rough_comp=bool(payload.get("rough_comp_b64")),
        style_dna=get_style_dna(),
        tweak_note=(payload.get("tweak_note") or "").strip(),
        components=payload.get("components") if isinstance(payload.get("components"), dict) else None,
        title_brief=payload.get("title_brief") if isinstance(payload.get("title_brief"), dict) else None,
        is_refinement=bool(payload.get("parent_id")),
    )
    (folder / "PROMPT.txt").write_text(prompt, encoding="utf-8")

    try:
        subprocess.run(["pbcopy"], input=prompt.encode("utf-8"), check=False)
    except Exception:
        pass
    if reveal:
        try:
            subprocess.run(["open", str(folder)], check=False)
        except Exception:
            pass

    return {"ok": True, "folder": str(folder), "staged_files": staged, "prompt": prompt}


# ---------- Vision CTR Audit + Producer Apply + Test & Compare Export ----------

def run_vision_ctr_audit(gen_id: str, title: str = "") -> Dict[str, Any]:
    """Run Gemini Vision CTR Audit on any generated thumbnail."""
    row = get_generation(gen_id)
    if row.get("error"):
        return row
    img_str = row.get("image_path") or ""
    img_path = Path(img_str) if img_str else None
    if not img_path or not img_path.is_file():
        return {"error": "Generated image not found"}

    cfg = load_config()
    keys = tlab._get_provider_keys(cfg)
    api_key = keys.get("gemini") or ""
    if not api_key:
        return {"error": "Gemini API key required for Vision CTR Audit"}

    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    audit_prompt = f"""Audit this YouTube finance thumbnail for click-through rate (CTR) paired with the video title:
Title: "{title or '(not provided)'}"

Score each dimension 1–10 (be honest and strict — top-1% thumbnails score 8.5+):
1. mobile_legibility: Can you read every word and recognize the focal object instantly at 168px phone width? Is bottom-right timestamp corner clear?
2. title_synergy: Does the thumbnail ADD new tension/proof instead of repeating the title words?
3. visual_hierarchy: Clean dark/light contrast, clear face/subject separation, max 1 proof object, zero clutter?
4. emotional_hook: Does it trigger immediate investor curiosity, stakes, or surprise?

Return ONLY valid JSON:
{{
  "overall_score": 8.4,
  "verdict": "Short 4-6 word verdict",
  "scores": {{
    "mobile_legibility": 8,
    "title_synergy": 9,
    "visual_hierarchy": 8,
    "emotional_hook": 8
  }},
  "title_synergy_note": "1-2 sentence honest critique of how title and thumbnail split the job",
  "suggested_text_swap": "Optional punchier 2-3 word alternative if helpful",
  "fixes": [
    {{"fix": "Concrete visual tweak", "why": "Why it lifts CTR"}}
  ]
}}"""

    body = {
        "contents": [{
            "role": "user",
            "parts": [
                {"inlineData": {"mimeType": "image/png", "data": b64}},
                {"text": audit_prompt},
            ],
        }],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.25},
    }
    model = cfg.get("title_lab_gemini_model") or "gemini-2.5-flash"
    # Fall back cleanly if model alias isn't vision-compatible
    for m in (model, "gemini-2.5-flash", "gemini-2.0-flash"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={urllib.parse.quote(api_key)}"
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            txt = ""
            for cand in data.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    if part.get("text"):
                        txt += part["text"]
            parsed = tlab._extract_json_obj(txt)
            if parsed:
                parsed["audited_title"] = title
                with with_db() as conn:
                    conn.execute("UPDATE thumb_generations SET audit_json=? WHERE id=?", (json.dumps(parsed), gen_id))
                    conn.commit()
                return {"ok": True, "audit": parsed, "generation": get_generation(gen_id)}
        except Exception:
            continue
    return {"error": "Vision CTR audit failed — check Gemini API key"}


def toggle_star_generation(gen_id: str, starred: bool) -> Dict[str, Any]:
    with with_db() as conn:
        conn.execute("UPDATE thumb_generations SET starred=? WHERE id=?", (1 if starred else 0, gen_id))
        conn.commit()
    return {"ok": True, "generation": get_generation(gen_id)}


def delete_generation(gen_id: str) -> Dict[str, Any]:
    with with_db() as conn:
        conn.execute("DELETE FROM thumb_generations WHERE id=?", (gen_id,))
        conn.commit()
    return {"ok": True}


def apply_generation_to_producer(gen_id: str, project_id: str) -> Dict[str, Any]:
    """Copy finalized thumbnail into Producer card's 05_Packaging/Thumbnails and update DB."""
    row = get_generation(gen_id)
    if row.get("error"):
        return row
    src_str = row.get("image_path") or ""
    src = Path(src_str) if src_str else None
    if not src or not src.is_file():
        return {"error": "Generated image missing"}

    with with_db() as conn:
        proj = row_to_dict(conn.execute("SELECT * FROM producer_projects WHERE id=?", (project_id,)).fetchone())
    if not proj:
        return {"error": "Producer project not found"}

    folder = Path(proj.get("folder_path") or "")
    if folder.is_dir():
        dest_dir = folder / "05_Packaging" / "Thumbnails"
    else:
        dest_dir = GENERATIONS_DIR / "applied"
    dest_dir.mkdir(parents=True, exist_ok=True)

    ticker = re.sub(r"[^A-Za-z0-9_-]+", "", (proj.get("ticker") or "THUMB").upper()) or "THUMB"
    dest_jpg = dest_dir / f"{ticker}_Thumb_v{row.get('version', 1)}_{gen_id[-4:]}.jpg"
    with Image.open(src) as im_raw:
        im = im_raw.convert("RGB")
        im.save(dest_jpg, "JPEG", quality=93, optimize=True)

    audit_json = row.get("audit_json") or "{}"
    with with_db() as conn:
        conn.execute(
            "UPDATE producer_projects SET thumbnail_path=?, thumbnail_audit_json=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (str(dest_jpg), audit_json, project_id),
        )
        conn.commit()

    return {"ok": True, "thumbnail_path": str(dest_jpg), "project_id": project_id}


def export_test_and_compare(gen_ids: List[str], project_id: str = "", reveal: bool = True) -> Dict[str, Any]:
    """Export up to 3 starred thumbnails as YouTube-ready (<2MB 1280x720 JPG) Test & Compare pack."""
    if not gen_ids:
        return {"error": "Select 1 to 3 thumbnails to export"}
    own_dir = Path.home() / "ClipCutter_Thumbnails"  # macOS can block the Desktop
    dest_dir = own_dir
    ticker = "THUMB"
    if project_id:
        with with_db() as conn:
            proj = row_to_dict(conn.execute("SELECT folder_path, ticker FROM producer_projects WHERE id=?", (project_id,)).fetchone())
        if proj:
            ticker = re.sub(r"[^A-Za-z0-9_-]+", "", (proj.get("ticker") or "THUMB").upper()) or "THUMB"
            if proj.get("folder_path") and Path(proj["folder_path"]).is_dir():
                dest_dir = Path(proj["folder_path"]) / "05_Packaging" / "Thumbnails" / "Test_And_Compare"
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
        if not os.access(dest_dir, os.W_OK):
            raise PermissionError(dest_dir)
    except OSError:
        dest_dir = own_dir
        dest_dir.mkdir(parents=True, exist_ok=True)

    exported: List[str] = []
    labels = ["A", "B", "C"]
    for idx, gid in enumerate(gen_ids[:3]):
        row = get_generation(gid)
        src_str = (row.get("image_path") or "").strip()
        if not src_str or not Path(src_str).is_file():
            continue
        out_jpg = dest_dir / f"{ticker}_Test_{labels[idx]}_v{row.get('version', 1)}.jpg"
        with Image.open(src_str) as im:
            im.convert("RGB").save(out_jpg, "JPEG", quality=92, optimize=True)
        exported.append(str(out_jpg))
        # Also include clean plate alongside if present (handy for Canva tweaks!)
        cp_str = (row.get("clean_plate_path") or "").strip()
        if cp_str and Path(cp_str).is_file():
            out_cp = dest_dir / f"{ticker}_Test_{labels[idx]}_CleanPlate_NoFace.jpg"
            with Image.open(cp_str) as cp_im:
                cp_im.convert("RGB").save(out_cp, "JPEG", quality=92, optimize=True)

    if reveal and exported:
        try:
            subprocess.run(["open", str(dest_dir)], check=False)
        except Exception:
            pass
    return {"ok": True, "folder": str(dest_dir), "exported": exported}


# ---------- v2 Enrichment: Wordmark Logo Engine, Live Sparkline, BG Removal, Direct Export & 3-Way Batch Race ----------

def _load_official_svg_inner(ticker: str, color: str, use_brand_colors: bool = False) -> str:
    """Embed authentic official vector <path>/<circle> from brand_engine/assets/logos/tier_svg/ with auto viewBox scaling."""
    svg_p = tlab._neon_dir() / "brand_engine" / "assets" / "logos" / "tier_svg" / f"{ticker}_icon.svg"
    if not svg_p.is_file():
        return ""
    try:
        raw = svg_p.read_text(encoding="utf-8", errors="ignore")
        vb_m = re.search(r'viewBox="([^"]+)"', raw)
        vb_x, vb_y, vb_w, vb_h = 0.0, 0.0, 24.0, 24.0
        if vb_m:
            parts = [float(x) for x in re.split(r"[\s,]+", vb_m.group(1).strip()) if x]
            if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
                vb_x, vb_y, vb_w, vb_h = parts
        scale = 46.0 / max(vb_w, vb_h)
        tx = 8.0 + (46.0 - vb_w * scale) / 2.0 - vb_x * scale
        ty = 14.0 + (46.0 - vb_h * scale) / 2.0 - vb_y * scale

        els: List[str] = []
        for m in re.finditer(r"<circle([^>/]+)/?>", raw):
            attrs = m.group(1)
            attrs_clean = attrs.replace("currentColor", color)
            els.append(f"<circle{attrs_clean}/>")
        for m in re.finditer(r"<path([^>]+)/?>", raw):
            attrs = m.group(1)
            dm = re.search(r'd="([^"]+)"', attrs)
            if not dm:
                continue
            bfm = re.search(r'data-brand-fill="([^"]+)"', attrs)
            fill_c = bfm.group(1) if (use_brand_colors and bfm) else color
            els.append(f'<path d="{dm.group(1)}" fill="{fill_c}"/>')
        if not els:
            return ""
        return f'<g transform="translate({tx:.2f},{ty:.2f}) scale({scale:.4f})">{"".join(els)}</g>'
    except Exception:
        return ""


def _svg_brand_mark(mark: str, color: str, ticker: str = "", use_brand_colors: bool = False) -> str:
    if mark == "none":
        return ""
    if mark == "sofi_dots":
        # Official SoFi 3x3 ring/dot matrix
        return (
            f'<g transform="translate(0,14)">'
            f'<circle cx="9" cy="9" r="5.8" fill="{color}"/><circle cx="24" cy="9" r="5.8" fill="{color}"/><circle cx="39" cy="9" r="4.8" fill="none" stroke="{color}" stroke-width="2.6"/>'
            f'<circle cx="9" cy="24" r="5.8" fill="{color}"/><circle cx="24" cy="24" r="4.8" fill="none" stroke="{color}" stroke-width="2.6"/><circle cx="39" cy="24" r="5.8" fill="{color}"/>'
            f'<circle cx="9" cy="39" r="4.8" fill="none" stroke="{color}" stroke-width="2.6"/><circle cx="24" cy="39" r="5.8" fill="{color}"/><circle cx="39" cy="39" r="5.8" fill="{color}"/>'
            f'</g>'
        )
    if mark == "cw_mark":
        # Authentic CoreWeave interlocking blue+white geometric CW mark
        c_left = "#0066FF" if use_brand_colors else color
        c_right = "#FFFFFF" if use_brand_colors else color
        return (
            f'<g transform="translate(8,15)">'
            f'<polygon points="10,2 24,2 14,22 24,42 10,42 0,22" fill="{c_left}"/>'
            f'<polygon points="24,2 34,2 28,28 36,2 46,2 34,42 22,42" fill="{c_right}"/>'
            f'</g>'
        )
    # Prefer authentic official vector SVG in tier_svg/ for ALL Tier 1-4 brands!
    if ticker:
        official = _load_official_svg_inner(ticker, color, use_brand_colors=use_brand_colors)
        if official:
            return official
    if mark == "eye":
        return f'<g transform="translate(8,14)"><rect width="46" height="46" rx="8" fill="{color}"/><path d="M12 24 C18 14, 34 14, 38 24 C34 34, 18 34, 12 24 Z" fill="none" stroke="#081220" stroke-width="4.5"/><circle cx="25" cy="24" r="5" fill="#081220"/></g>'
    if mark == "bars":
        return f'<g transform="translate(8,15)" fill="{color}"><rect x="0" y="24" width="10" height="20" rx="2"/><rect x="14" y="12" width="10" height="32" rx="2"/><rect x="28" y="2" width="10" height="42" rx="2"/></g>'
    if mark == "orbit":
        return f'<g transform="translate(6,16)" fill="none" stroke="{color}" stroke-width="4"><ellipse cx="24" cy="22" rx="20" ry="9" transform="rotate(-18 24 22)"/><circle cx="24" cy="22" r="5" fill="{color}" stroke="none"/></g>'
    if mark == "dots":
        return f'<g transform="translate(10,16)" fill="{color}"><circle cx="8" cy="8" r="5.5"/><circle cx="24" cy="8" r="5.5"/><circle cx="8" cy="24" r="5.5"/><circle cx="24" cy="24" r="5.5"/><circle cx="8" cy="40" r="5.5"/><circle cx="24" cy="40" r="5.5" opacity="0.55"/></g>'
    if mark == "infinity":
        return f'<g transform="translate(6,18)" fill="none" stroke="{color}" stroke-width="5.5"><path d="M14 28 C4 28, 4 10, 14 10 C22 10, 26 28, 34 28 C44 28, 44 10, 34 10 C26 10, 22 28, 14 28 Z"/></g>'
    if mark == "grid":
        return f'<g transform="translate(10,16)" fill="{color}"><rect x="0" y="0" width="18" height="18" rx="2"/><rect x="22" y="0" width="18" height="18" rx="2" opacity="0.82"/><rect x="0" y="22" width="18" height="18" rx="2" opacity="0.82"/><rect x="22" y="22" width="18" height="18" rx="2" opacity="0.64"/></g>'
    if mark == "slash":
        return f'<g transform="translate(10,14)" fill="{color}"><polygon points="12,0 28,0 16,46 0,46"/><polygon points="30,10 42,10 32,46 20,46" opacity="0.72"/></g>'
    if mark == "corner":
        return f'<g transform="translate(10,15)" fill="{color}"><polygon points="0,0 40,0 40,40 28,28 28,12 12,12"/><polygon points="0,18 14,18 14,32 26,32 26,44 0,44" opacity="0.82"/></g>'
    if mark == "diamond":
        return f'<g transform="translate(8,14)" fill="{color}"><polygon points="22,0 44,22 22,44 0,22"/></g>'
    if mark == "pill":
        return f'<g transform="translate(6,21)" fill="none" stroke="{color}" stroke-width="7"><rect x="3" y="3" width="42" height="26" rx="13"/></g>'
    if mark == "smile":
        return f'<g transform="translate(8,22)" fill="none" stroke="{color}" stroke-width="5" stroke-linecap="round"><path d="M4 16 Q22 30 40 12"/><path d="M33 10 L41 12 L38 20"/></g>'
    if mark == "leaf":
        return f'<g transform="translate(10,14)" fill="{color}"><path d="M36 2 C12 4, 4 20, 6 44 C26 42, 38 26, 36 2 Z"/></g>'
    return f'<g transform="translate(10,15)" fill="none" stroke="{color}" stroke-width="6"><circle cx="20" cy="22" r="16"/><circle cx="20" cy="22" r="5" fill="{color}" stroke="none"/></g>'


def _build_wordmark_svg(ticker: str, mode: str = "white") -> str:
    tk = re.sub(r"[^A-Za-z0-9.-]+", "", (ticker or "TICKER").upper())[:10] or "STOCK"
    info = TICKER_BRANDS.get(tk) or {
        "name": tk, "accent": "#38BDF8", "banner_bg": "#15254A", "banner_fg": "#FFFFFF", "style": "wide", "mark": "ring"
    }
    label = info["name"]
    accent = info["accent"]
    banner_bg = info.get("banner_bg") or accent
    banner_fg = info.get("banner_fg") or "#FFFFFF"
    font_size = 44 if len(label) <= 7 else (36 if len(label) <= 10 else 30)
    letter_spacing = "0.08em" if info["style"] == "wide" else ("0.04em" if info["style"] == "tech" else "-0.02em")

    # Authentic SoFi lockup puts "SoFi" on the LEFT and the 3x3 ring/dot matrix on the RIGHT!
    mark_right = (tk == "SOFI")
    # Stylized full-wordmark SVGs (TSMC, hims) don't need duplicate text beside them
    mark_only_wordmark = tk in ("TSM", "HIMS") and _load_official_svg_inner(tk, "#FFFFFF") != ""
    has_mark = info["mark"] != "none" and not (mode == "banner" and tk == "ANTHROPIC")

    if mark_only_wordmark:
        total_w = 210
        mark_c = banner_fg if mode == "banner" else ("#FFFFFF" if mode == "white" else accent)
        raw_mark = _load_official_svg_inner(tk, mark_c, use_brand_colors=(mode == "color"))
        bg_rect = (
            f'<rect x="2" y="4" width="{total_w - 4}" height="66" rx="14" fill="{banner_bg}"/>'
            if mode == "banner"
            else (
                f'<rect x="1" y="4" width="{total_w - 2}" height="66" rx="14" fill="rgba(7,14,32,0.86)" stroke="{accent}" stroke-opacity="0.65" stroke-width="2.5"/>'
                if mode == "pill"
                else ""
            )
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} 74" width="{total_w}" height="74">'
            f'{bg_rect}<g transform="translate(26,-52) scale(2.45)">{raw_mark}</g>'
            f"</svg>"
        )

    char_mult = 0.88 if info["style"] == "wide" else (0.78 if info["style"] == "tech" else 0.72)
    text_w = max(124 if tk == "SOFI" else 155, int(len(label) * font_size * char_mult))
    if mark_right:
        text_x = 18
        mark_x = text_x + text_w - 6
        total_w = mark_x + 60
    else:
        text_x = 68 if has_mark else 24
        mark_x = 0
        total_w = text_x + text_w + 28

    use_brand_c = (mode == "color")
    if mode == "banner":
        mark_svg = _svg_brand_mark(info["mark"], banner_fg, tk, use_brand_colors=False) if has_mark else ""
        bg_rect = f'<rect x="2" y="4" width="{total_w - 4}" height="66" rx="14" fill="{banner_bg}"/>'
        text_color = banner_fg
    else:
        mark_color = "#FFFFFF" if mode == "white" else accent
        text_color = "#FFFFFF" if mode in ("white", "color") else "#F8FAFC"
        mark_svg = _svg_brand_mark(info["mark"], mark_color, tk, use_brand_colors=use_brand_c) if has_mark else ""
        bg_rect = (
            f'<rect x="1" y="4" width="{total_w - 2}" height="66" rx="14" '
            f'fill="rgba(7,14,32,0.86)" stroke="{accent}" stroke-opacity="0.65" stroke-width="2.5"/>'
            if mode == "pill"
            else ""
        )

    if mark_right and mark_svg:
        mark_svg = f'<g transform="translate({mark_x},0)">{mark_svg}</g>'

    safe_lbl = label.replace("&", "&amp;").replace("<", "&lt;")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} 74" width="{total_w}" height="74">'
        f"{bg_rect}{mark_svg}"
        f'<text x="{text_x}" y="52" fill="{text_color}" font-family="Montserrat, Inter, -apple-system, Arial Black, sans-serif" '
        f'font-weight="900" font-size="{font_size}" letter-spacing="{letter_spacing}">{safe_lbl}</text>'
        f"</svg>"
    )


def get_ticker_wordmark(ticker: str) -> Dict[str, Any]:
    """Return crisp SVG wordmarks (white / official color / channel series banner / glass pill) + optional local PNG icon."""
    tk = re.sub(r"[^A-Za-z0-9.-]+", "", (ticker or "").upper())[:10]
    if not tk:
        return {"error": "Ticker required"}
    info = TICKER_BRANDS.get(tk) or {"tier": 0, "name": tk, "accent": "#38BDF8", "style": "wide", "mark": "ring"}

    icon_path = ""
    neon_logo = tlab._neon_dir() / "brand_engine" / "assets" / "logos" / f"{tk}.png"
    if neon_logo.is_file():
        icon_path = str(neon_logo)
    else:
        try:
            import cc_motion as mot
            lp = mot.fetch_ticker_logo(tk)
            if lp and Path(lp).is_file():
                icon_path = str(lp)
        except Exception:
            pass

    svg_white = _build_wordmark_svg(tk, "white")
    svg_color = _build_wordmark_svg(tk, "color")
    svg_banner = _build_wordmark_svg(tk, "banner")
    svg_pill = _build_wordmark_svg(tk, "pill")

    return {
        "ok": True,
        "ticker": tk,
        "tier": info.get("tier", 0),
        "name": info["name"],
        "accent": info["accent"],
        "svg_white_uri": "data:image/svg+xml;base64," + base64.b64encode(svg_white.encode("utf-8")).decode("ascii"),
        "svg_color_uri": "data:image/svg+xml;base64," + base64.b64encode(svg_color.encode("utf-8")).decode("ascii"),
        "svg_banner_uri": "data:image/svg+xml;base64," + base64.b64encode(svg_banner.encode("utf-8")).decode("ascii"),
        "svg_pill_uri": "data:image/svg+xml;base64," + base64.b64encode(svg_pill.encode("utf-8")).decode("ascii"),
        "icon_path": icon_path,
    }


def fetch_ticker_sparkline(ticker: str, range_str: str = "6mo") -> Dict[str, Any]:
    """Fetch live Yahoo Finance price series for the Composer's Stock Chart Prop (with offline fallback)."""
    tk = re.sub(r"[^A-Za-z0-9.^-]+", "", (ticker or "NVDA").upper())[:10] or "NVDA"
    rng = range_str if range_str in ("1mo", "3mo", "6mo", "1y", "2y", "ytd") else "6mo"
    cache_key = f"{tk}:{rng}"
    now = time.time()
    cached = _SPARKLINE_CACHE.get(cache_key)
    if cached and (now - cached[0]) < 900:
        return cached[1]

    yf_sym = f"{tk}-USD" if tk in ("BTC", "ETH", "SOL") else tk
    interval = "1d" if rng in ("1mo", "3mo", "6mo", "ytd") else "1wk"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(yf_sym)}?range={rng}&interval={interval}"
    ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"

    closes: List[float] = []
    live = False
    try:
        req = urllib.request.Request(url, headers={"User-Agent": ua})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        res_list = ((data.get("chart") or {}).get("result") or [])
        if res_list:
            q = ((res_list[0].get("indicators") or {}).get("quote") or [{}])[0]
            closes = [float(v) for v in (q.get("close") or []) if v is not None]
            live = len(closes) >= 5
    except Exception:
        closes = []

    if len(closes) < 5:
        # Clean deterministic fallback series so Composer always renders a realistic chart offline
        seed = sum(ord(c) for c in tk)
        bullish = (seed % 3) != 0
        closes = []
        v = 100.0
        for i in range(36):
            drift = 1.65 if bullish else -1.15
            wave = (((i * 19 + seed) % 11) - 5) * 1.4
            v = max(25.0, v + drift + wave)
            closes.append(round(v, 2))

    # Downsample cleanly to <= 44 points
    if len(closes) > 44:
        step = len(closes) / 44.0
        sampled = [closes[min(len(closes) - 1, int(i * step))] for i in range(43)] + [closes[-1]]
    else:
        sampled = closes

    lo, hi = min(sampled), max(sampled)
    span = max(hi - lo, 1e-6)
    norm = [round((v - lo) / span, 4) for v in sampled]
    first_p, last_p = sampled[0], sampled[-1]
    pct = round(((last_p - first_p) / max(first_p, 1e-6)) * 100.0, 1)
    direction = "up" if pct >= 0 else "down"

    out = {
        "ok": True,
        "ticker": tk,
        "range": rng,
        "live": live,
        "points": norm,
        "last_price": round(last_p, 2),
        "pct_change": pct,
        "pct_label": f"{'+' if pct >= 0 else ''}{pct:.1f}%",
        "direction": direction,
    }
    _SPARKLINE_CACHE[cache_key] = (now, out)
    return out


def remove_image_background(
    image_bytes: bytes,
    filename: str = "cutout.png",
    label: str = "",
    kind: str = "foreground",
    mode: str = "auto",
    include_points: Optional[List[Any]] = None,
    exclude_points: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """1-click local background removal powered by Meta SAM 2.1 on M4 Max MPS GPU (with safe fallback)."""
    try:
        im_orig = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    except Exception as e:
        return {"error": f"Could not open image: {e}"}

    out_im: Optional[Image.Image] = None
    cutout_meta: Dict[str, Any] = {}

    # 1. Primary engine: Meta SAM 2.1 on Apple Silicon MPS GPU (~0.35-0.5s warm, studio-grade hair & jacket edges!)
    try:
        out_im, cutout_meta = cutout.sam2_cutout_pil(
            im_orig,
            mode=mode,
            include_points=include_points,
            exclude_points=exclude_points,
            trim=True,
        )
    except Exception as e:
        log.warning("SAM 2 remove_image_background fallback triggered: %s", e)
        out_im = None

    # 2. Secondary fallback: rembg if installed
    if out_im is None:
        try:
            import rembg  # type: ignore
            cut_bytes = rembg.remove(image_bytes)
            out_im = Image.open(io.BytesIO(cut_bytes)).convert("RGBA")
            cutout_meta = {"engine": "rembg"}
        except Exception:
            out_im = None

    if out_im is None:
        # Fast border-connected smart flood-fill matte + soft edge feathering (<0.15s pure PIL)
        w, h = im_orig.size
        if max(w, h) > 1400:
            scale = 1400.0 / max(w, h)
            im_work = im_orig.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
        else:
            im_work = im_orig.copy()
        w, h = im_work.size
        px = im_work.load()

        # Sample perimeter pixels to estimate dominant background color(s)
        border_pts = (
            [(x, 0) for x in range(0, w, max(1, w // 24))]
            + [(x, h - 1) for x in range(0, w, max(1, w // 24))]
            + [(0, y) for y in range(0, h, max(1, h // 24))]
            + [(w - 1, y) for y in range(0, h, max(1, h // 24))]
        )
        samples = [px[x, y][:3] for x, y in border_pts]
        # Median perimeter color
        rs = sorted(c[0] for c in samples)
        gs = sorted(c[1] for c in samples)
        bs = sorted(c[2] for c in samples)
        bg_c = (rs[len(rs) // 2], gs[len(gs) // 2], bs[len(bs) // 2])

        def _dist(c1: Tuple[int, int, int], c2: Tuple[int, int, int]) -> int:
            return abs(c1[0] - c2[0]) + abs(c1[1] - c2[1]) + abs(c1[2] - c2[2])

        visited = bytearray(w * h)
        bg_mask = bytearray(w * h)
        stack: List[Tuple[int, int]] = []
        tol = 88

        for x, y in border_pts:
            if _dist(px[x, y][:3], bg_c) <= tol + 24:
                idx = y * w + x
                if not visited[idx]:
                    visited[idx] = 1
                    stack.append((x, y))

        while stack:
            cx, cy = stack.pop()
            idx = cy * w + cx
            bg_mask[idx] = 1
            for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if 0 <= nx < w and 0 <= ny < h:
                    nidx = ny * w + nx
                    if not visited[nidx]:
                        visited[nidx] = 1
                        if _dist(px[nx, ny][:3], bg_c) <= tol:
                            stack.append((nx, ny))

        alpha_im = Image.new("L", (w, h), 255)
        apx = alpha_im.load()
        for y in range(h):
            row_off = y * w
            for x in range(w):
                if bg_mask[row_off + x]:
                    apx[x, y] = 0
        alpha_im = alpha_im.filter(ImageFilter.GaussianBlur(radius=1.2))
        im_work.putalpha(alpha_im)
        out_im = im_work
        cutout_meta = {"engine": "border_flood_fill"}

    # Auto-trim transparent margin
    a_chan = out_im.getchannel("A").point(lambda a: 255 if a > 12 else 0)
    bbox = a_chan.getbbox()
    if bbox:
        out_im = out_im.crop(bbox)

    eff_kind = kind if kind in ("headshot", "foreground", "ceo") else "foreground"
    aid = f"{eff_kind[:2]}_{uuid.uuid4().hex[:8]}"
    orig_ext = Path(filename or "cutout.png").suffix.lower()
    if orig_ext not in (".png", ".jpg", ".jpeg", ".webp"):
        orig_ext = ".png"
    orig_backup = ORIGINALS_DIR / f"{aid}_orig{orig_ext}"
    orig_backup.write_bytes(image_bytes)

    target_dir = HEADSHOTS_DIR if eff_kind == "headshot" else FOREGROUNDS_DIR
    dest = target_dir / f"{aid}.png"
    out_im.save(dest, "PNG", optimize=True)
    clean_lbl = (label or f"{Path(filename).stem} (Cutout)").strip()
    meta_out = {
        "bg_removed": True,
        "cutout_engine": cutout_meta.get("engine", "border_flood_fill"),
        "sam2_iou": cutout_meta.get("iou"),
        "sam2_elapsed_sec": cutout_meta.get("elapsed_sec"),
        "original_image_path": str(orig_backup),
    }

    with with_db() as conn:
        conn.execute(
            "INSERT INTO thumb_assets (id, kind, label, emotion, direction, image_path, meta_json) "
            "VALUES (?, ?, ?, 'cutout', 'center', ?, ?)",
            (aid, eff_kind, clean_lbl, str(dest), json.dumps(meta_out)),
        )
        conn.commit()
        row = _annotate_asset_row(row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id=?", (aid,)).fetchone()))
    return {"ok": True, "asset": row, "cutout_meta": cutout_meta}


def save_direct_canvas_generation(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Save the enriched 1280x720 Rough Composer canvas directly into Renders & Audit (No AI, 0.1s)."""
    ensure_seeded_assets()
    data_url = payload.get("image_b64") or ""
    if not data_url:
        return {"error": "Canvas snapshot required"}

    gen_id = f"tgen_{uuid.uuid4().hex[:10]}"
    raw_tmp = GENERATIONS_DIR / f"{gen_id}_raw.png"
    saved = _save_b64_data_url(data_url, raw_tmp)
    if not saved or not saved.is_file():
        return {"error": "Invalid canvas image data"}

    final_out = GENERATIONS_DIR / f"{gen_id}.png"
    _normalize_to_1280x720(saved.read_bytes(), final_out)
    try:
        raw_tmp.unlink()
    except OSError:
        pass

    project_id = (payload.get("project_id") or "").strip()
    overlay_text = " / ".join(x for x in (payload.get("overlay_line1") or "", payload.get("overlay_line2") or "") if x).strip()
    archetype = (payload.get("archetype") or "face_stat").strip()
    palette_id = (payload.get("palette_id") or "royal_navy_gold").strip()
    face_mode = (payload.get("face_mode") or "clean_plate_lock").strip()
    headshot_id = (payload.get("headshot_id") or "").strip()
    components = payload.get("components") if isinstance(payload.get("components"), dict) else {}

    with with_db() as conn:
        next_v = 1
        if project_id:
            row_v = conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM thumb_generations WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            next_v = int(row_v[0] or 0) + 1
        conn.execute(
            "INSERT INTO thumb_generations (id, project_id, version, source_mode, engine, model_used, face_mode, "
            "overlay_text, archetype, palette_id, image_path, headshot_id, components_json, status) "
            "VALUES (?, ?, ?, 'direct_canvas', 'direct_studio', 'direct_canvas_1280', ?, ?, ?, ?, ?, ?, ?, 'done')",
            (gen_id, project_id, next_v, face_mode, overlay_text, archetype, palette_id, str(final_out), headshot_id, json.dumps(components)),
        )
        conn.commit()
    return get_generation(gen_id)


def generate_ai_focal_prop(
    prompt: str,
    label: str = "",
    remove_bg: bool = True,
) -> Dict[str, Any]:
    """Generate ONE isolated crisp 3D/editorial focal prop via Nano Banana 3 + local SAM 2.1 transparent cutout."""
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return {"error": "Describe the focal prop to generate first"}
    cfg = load_config()
    api_key = tlab._get_provider_keys(cfg).get("gemini") or ""
    if not api_key:
        return {"error": "Gemini API key required to generate AI focal props"}

    prop_prompt = (
        f"ONE single isolated ultra-crisp YouTube finance thumbnail focal object/prop centered cleanly on a PURE SOLID UNIFORM STUDIO BACKGROUND (pure white #FFFFFF for dark objects, or pure dark navy #040814 for white documents/papers): "
        f"{clean_prompt}. "
        "Clean studio product lighting, sharp readable details at 168px mobile scale, subtle dynamic angle. "
        "STRICTLY ZERO people, ZERO faces, ZERO background clutter, ZERO extra random objects, ZERO gibberish text."
    )
    try:
        raw_bytes, model_used = _call_gemini_image_gen(prop_prompt, [], api_key)
    except Exception as e:
        return {"error": f"AI prop generation failed: {e}"}

    try:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
    except Exception as e:
        return {"error": f"Could not decode generated prop image: {e}"}

    out_im = im
    cutout_engine = "none"
    if remove_bg:
        try:
            cut_im, meta = cutout.sam2_cutout_pil(im, mode="auto", trim=True)
            if cut_im is not None:
                out_im = cut_im
                cutout_engine = str(meta.get("engine") or "sam2")
        except Exception as e:
            log.warning("SAM 2 focal prop cutout skipped: %s", e)

    w, h = out_im.size
    if max(w, h) > 960:
        sc = 960.0 / max(w, h)
        out_im = out_im.resize((int(w * sc), int(h * sc)), Image.LANCZOS)

    aid = f"fp_{uuid.uuid4().hex[:8]}"
    dest = FOREGROUNDS_DIR / f"{aid}.png"
    out_im.save(dest, "PNG", optimize=True)
    clean_lbl = (label or clean_prompt[:34]).strip()
    meta_out = {
        "ai_prop": True,
        "prompt": clean_prompt,
        "model_used": model_used,
        "cutout_engine": cutout_engine,
    }
    with with_db() as conn:
        conn.execute(
            "INSERT INTO thumb_assets (id, kind, label, emotion, direction, image_path, meta_json) "
            "VALUES (?, 'foreground', ?, 'ai_prop', 'center', ?, ?)",
            (aid, clean_lbl, str(dest), json.dumps(meta_out)),
        )
        conn.commit()
        row = _annotate_asset_row(row_to_dict(conn.execute("SELECT * FROM thumb_assets WHERE id=?", (aid,)).fetchone()))
    return {"ok": True, "asset": row, "model_used": model_used, "cutout_engine": cutout_engine}


def start_batch_variant_race(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Launch 3 genuinely distinct visual directions in parallel for immediate side-by-side variety."""
    base = dict(payload or {})
    pal_id = base.get("palette_id") or "royal_navy_gold"
    alt_pal = "micron_tech_blue" if pal_id == "royal_navy_gold" else "royal_navy_gold"
    base_brief = (base.get("composition_brief") or "").strip()

    directions = [
        {
            "label": "A · Editorial Clean-Plate + Real Face Lock",
            "face_mode": "clean_plate_lock" if base.get("face_mode") != "no_face" else "no_face",
            "palette_id": pal_id,
            "composition_brief": (
                f"{base_brief} DIRECTION A (Editorial Proof): Ultra-crisp pro Photoshop editorial treatment, "
                "deep dramatic vignette, tactile 3D shadows on the focal proof graphic and crisp bold headline."
            ).strip(),
        },
        {
            "label": "B · High-Contrast Stat & Chart Shock",
            "face_mode": "clean_plate_lock" if base.get("face_mode") != "no_face" else "no_face",
            "palette_id": alt_pal,
            "composition_brief": (
                f"{base_brief} DIRECTION B (Future Investing High-Contrast): Dramatic tilted geometric graphic energy, "
                "razor-sharp glowing chart/stat centerpiece, ultra-bold high-contrast typography popping at 168px mobile width."
            ).strip(),
        },
        {
            "label": "C · Zero-Face Institutional Challenger",
            "face_mode": "no_face",
            "palette_id": pal_id,
            "composition_brief": (
                f"{base_brief} DIRECTION C (Zero-Face Institutional Magazine Cover): Remove the host completely and expand "
                "the ticker wordmark, monumental visual proof/scene, and headline across the full 16:9 frame for clean A/B testing."
            ).strip(),
        },
    ]

    gens: List[Dict[str, Any]] = []
    for d in directions:
        job_payload = dict(base)
        job_payload["face_mode"] = d["face_mode"]
        job_payload["palette_id"] = d["palette_id"]
        job_payload["composition_brief"] = d["composition_brief"]
        job_payload["tweak_note"] = d["label"]
        job_payload["source_mode"] = "batch_3way"
        gens.append(start_render_job(job_payload))

    return {"ok": True, "generations": gens}


# ---------- Vertical 9:16 Cover Studio (1080x1920 + Instagram 4:5 Center-Grid Safe Zone) ----------

SHORT_COVER_W = 1080
SHORT_COVER_H = 1920
IG_45_H = 1350
IG_45_TOP = (SHORT_COVER_H - IG_45_H) // 2       # 285 px
IG_45_BOTTOM = IG_45_TOP + IG_45_H               # 1635 px


BARLOW_CONDENSED_BLACK_TTF = (
    Path(__file__).resolve().parent / "frontend" / "src" / "assets" / "fonts" / "BarlowCondensed-Black.ttf"
)


def _load_display_font(size: int, condensed: bool = True) -> ImageFont.ImageFont:
    """Load Option D Barlow Condensed Black first, with crisp broadcast TrueType fallbacks."""
    barlow = str(BARLOW_CONDENSED_BLACK_TTF)
    candidates = (
        [
            barlow,
            "/System/Library/Fonts/Supplemental/Impact.ttf",
            "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
        ]
        if condensed
        else [
            barlow,
            "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
        ]
    )
    for fp in candidates:
        if os.path.isfile(fp):
            try:
                return ImageFont.truetype(fp, size=max(12, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_cover_headline(text: str, max_lines: int = 2) -> List[str]:
    """Split a punchy 2-6 word cover headline into a bold 2-row Option D stack (e.g. '$118B' / 'GUARANTEE')."""
    words = [w for w in (text or "").strip().upper().split() if w]
    if not words:
        return ["MARKET", "SIGNAL"]
    if len(words) == 1 or max_lines <= 1:
        return [" ".join(words)]
    if len(words) == 2:
        # Always split 2 strong words into Monumental Row 1 (Chrome White) + Vivid Box Row 2 (Option D Cover DNA!)
        return [words[0], words[1]]
    # If word 1 is a hero number/stat ('$118B', '-54%', '2027?'), give it its own monumental top row!
    if re.match(r"^[+-]?\$?\d", words[0]) and len(words) <= 3:
        return [words[0], " ".join(words[1:])]
    best_split = 1
    best_cost = 10**9
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        cost = max(len(l1), len(l2)) + abs(len(l1) - len(l2)) * 0.35
        if cost < best_cost:
            best_cost = cost
            best_split = i
    return [" ".join(words[:best_split]), " ".join(words[best_split:])]


def _resolve_brand_headshot(headshot_id: str = "", headshot_path: str = "") -> Tuple[Optional[Path], str]:
    """Locate a transparent SAM 2.1 headshot from an explicit path, asset ID, or Brand Kit default."""
    if headshot_path and os.path.isfile(headshot_path):
        return Path(headshot_path), Path(headshot_path).stem

    try:
        with with_db() as conn:
            if headshot_id:
                row = row_to_dict(
                    conn.execute(
                        "SELECT id, label, image_path FROM thumb_assets WHERE id = ? AND kind = 'headshot'",
                        (headshot_id,),
                    ).fetchone()
                )
                if row and row.get("image_path") and os.path.isfile(row["image_path"]):
                    return Path(row["image_path"]), str(row.get("label") or row["id"])

            rows = rows_to_list(
                conn.execute(
                    "SELECT id, label, image_path FROM thumb_assets WHERE kind = 'headshot' ORDER BY created_at DESC"
                ).fetchall()
            )
            for r in rows:
                ip = str(r.get("image_path") or "")
                if ip and os.path.isfile(ip):
                    return Path(ip), str(r.get("label") or r["id"])
    except Exception:
        pass

    # Filesystem fallback if Brand Kit DB hasn't been seeded yet
    if HEADSHOTS_DIR.is_dir():
        pngs = sorted(HEADSHOTS_DIR.glob("*.png"))
        if pngs:
            return pngs[0], pngs[0].stem
    return None, ""


def _pick_vertical_bokeh_backdrop(ticker: str, headline: str, sentiment: str) -> Optional[Path]:
    """Pick the best matching photorealistic BG-B bokeh studio backdrop for a vertical Short cover."""
    tk = (ticker or "").upper()
    hl = (headline or "").lower()
    if tk in ("TSLA", "RKLB", "ASTS", "SPCX") or any(w in hl for w in ("space", "rocket", "launch", "orbit")):
        cand = STUDIO_PACKS_DIR / "bg_bokeh_space.png"
    elif tk in ("AMD", "AVGO", "MU", "TSM", "INTC", "ASML") or any(w in hl for w in ("chip", "silicon", "wafer", "semi")):
        cand = STUDIO_PACKS_DIR / "bg_bokeh_silicon.png"
    elif tk in ("SOFI", "JPM", "HOOD", "NU", "PYPL", "SPY", "QQQ") or any(w in hl for w in ("fed", "rate", "bank", "macro", "wall st")):
        cand = STUDIO_PACKS_DIR / "bg_bokeh_macro.png"
    else:
        cand = STUDIO_PACKS_DIR / "bg_bokeh_datacenter.png"
    if cand.is_file():
        return cand
    for item in STUDIO_BACKDROP_PACK:
        p = STUDIO_PACKS_DIR / item["file"]
        if p.is_file():
            return p
    return None


def _build_vertical_studio_bg(
    palette: Dict[str, Any],
    ticker: str = "",
    headline: str = "",
    sentiment: str = "neutral",
    accent_rgb: Optional[Tuple[int, int, int]] = None,
) -> Image.Image:
    """Create a cinematic 1080x1920 vertical bokeh studio backdrop (real BG-B depth + deep black top typography floor + color-matched lower glow)."""
    import numpy as np

    W, H = SHORT_COVER_W, SHORT_COVER_H
    c_acc = accent_rgb or _hex_to_rgb(palette["accent"])
    bokeh_p = _pick_vertical_bokeh_backdrop(ticker, headline, sentiment)

    if bokeh_p and bokeh_p.is_file():
        bg_im = Image.open(bokeh_p).convert("RGB")
        # Crop center vertical slice & resize cleanly to 1080x1920 so bokeh perspective fills the lower half behind Tevis
        bw, bh = bg_im.size
        target_ratio = W / float(H)
        crop_w = min(bw, int(round(bh * target_ratio)))
        x0 = (bw - crop_w) // 2
        bg_crop = bg_im.crop((x0, 0, x0 + crop_w, bh)).resize((W, H), Image.LANCZOS)
        # Subtle palette color grade so green/crimson/gold/blue backdrops harmonize with the Option D box!
        arr = np.asarray(bg_crop, dtype=np.float32)
        luma = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]) / 255.0
        tint = np.zeros_like(arr)
        tint[:, :, 0] = luma * c_acc[0] * 1.25
        tint[:, :, 1] = luma * c_acc[1] * 1.25
        tint[:, :, 2] = luma * c_acc[2] * 1.25
        # Blend 55% original bokeh + 45% harmonized color grade, darkened cleanly for high foreground pop
        blended = np.clip((arr * 0.45 + tint * 0.55) * 0.78, 0, 255).astype(np.uint8)
        canvas = Image.fromarray(blended, "RGB").convert("RGBA")
    else:
        c_deep = _hex_to_rgb(palette["bg_deep"])
        canvas = Image.new("RGBA", (W, H), (*c_deep, 255))

    # Smooth full-height cinema lighting envelope (pure deep obsidian at top y=0..820 behind text, luminous corridor glow behind shoulders y=920..1620, dark edges)
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    # Top darkness veil: strong near-black (alpha ~240) across y=0..760, smooth cosine transition into bokeh corridor at y=860..1180
    top_dark = np.clip((0.56 - yy) / 0.24, 0.0, 1.0)
    top_dark = 0.5 * (1.0 - np.cos(np.pi * top_dark))
    dark_alpha = (top_dark * 238.0).astype(np.uint8)
    veil_arr = np.zeros((H, W, 4), dtype=np.uint8)
    veil_arr[:, :, 0] = 3
    veil_arr[:, :, 1] = 5
    veil_arr[:, :, 2] = 9
    veil_arr[:, :, 3] = np.broadcast_to(dark_alpha, (H, W))
    canvas = Image.alpha_composite(canvas, Image.fromarray(veil_arr, "RGBA"))

    # Harmonized atmospheric back-glow behind Tevis's head/shoulders (y ~ 1180)
    xx = np.linspace(-1.0, 1.0, W, dtype=np.float32)[None, :]
    yg = (yy - 0.63) / 0.28
    rad = np.sqrt((xx / 0.78) ** 2 + yg ** 2)
    glow_w = np.clip(1.0 - rad, 0.0, 1.0) ** 1.7
    glow_arr = np.zeros((H, W, 4), dtype=np.uint8)
    glow_arr[:, :, 0] = c_acc[0]
    glow_arr[:, :, 1] = c_acc[1]
    glow_arr[:, :, 2] = c_acc[2]
    glow_arr[:, :, 3] = (glow_w * 115.0).astype(np.uint8)
    canvas = Image.alpha_composite(canvas, Image.fromarray(glow_arr, "RGBA"))

    return canvas


def _draw_mini_sparkline_card(
    canvas: Image.Image,
    ticker: str,
    x: int,
    y: int,
    w: int,
    h: int,
    range_str: str = "6mo",
) -> Optional[float]:
    """Draw a compact glowing Yahoo Finance sparkline badge onto the vertical cover."""
    try:
        sp = fetch_ticker_sparkline(ticker, range_str=range_str)
    except Exception:
        return None
    pts_norm = sp.get("points") or []
    if len(pts_norm) < 4:
        return None

    pct = float(sp.get("pct_change") or 0.0)
    is_up = pct >= 0
    line_rgb = (43, 227, 111) if is_up else (255, 75, 70)

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(
        [x, y, x + w, y + h],
        radius=16,
        fill=(6, 13, 38, 195),
        outline=(*line_rgb, 140),
        width=2,
    )

    pad_l, pad_r, pad_t, pad_b = 14, 14, 28, 12
    cw = max(20, w - pad_l - pad_r)
    ch = max(14, h - pad_t - pad_b)
    coords = []
    n = len(pts_norm)
    for i, nv in enumerate(pts_norm):
        px_i = x + pad_l + (i / max(1, n - 1)) * cw
        py_i = y + pad_t + (1.0 - float(nv)) * ch
        coords.append((px_i, py_i))

    # Glow stroke + sharp core stroke
    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.line(coords, fill=(*line_rgb, 120), width=7)
    glow = glow.filter(ImageFilter.GaussianBlur(radius=3))
    layer = Image.alpha_composite(layer, glow)

    d2 = ImageDraw.Draw(layer)
    d2.line(coords, fill=(*line_rgb, 245), width=3)
    lx, ly = coords[-1]
    d2.ellipse([lx - 5, ly - 5, lx + 5, ly + 5], fill=(*line_rgb, 255))

    pct_txt = f"{'+' if pct >= 0 else ''}{pct:.1f}%"
    pf = _load_display_font(22, condensed=False)
    d2.text((x + 14, y + 5), f"{range_str.upper()}  {pct_txt}", font=pf, fill=(*line_rgb, 255))

    canvas.alpha_composite(layer)
    return pct


def _draw_safe_zone_guide(cover_img: Image.Image, out_path: Path) -> Path:
    """Save an inspection copy showing the Instagram 4:5 (1080x1350) center-grid safe zone."""
    W, H = SHORT_COVER_W, SHORT_COVER_H
    base = cover_img.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    # Dim top/bottom 9:16 bleed bands outside IG 4:5
    d.rectangle([0, 0, W, IG_45_TOP], fill=(0, 0, 0, 125))
    d.rectangle([0, IG_45_BOTTOM, W, H], fill=(0, 0, 0, 125))

    # Crisp dashed gold border lines at y=285 and y=1635
    gold = (227, 173, 91, 240)
    for bx in range(0, W, 34):
        d.line([(bx, IG_45_TOP), (min(W, bx + 20), IG_45_TOP)], fill=gold, width=4)
        d.line([(bx, IG_45_BOTTOM), (min(W, bx + 20), IG_45_BOTTOM)], fill=gold, width=4)

    lbl_font = _load_display_font(24, condensed=False)
    lbl_txt = "IG 4:5 PROFILE GRID SAFE ZONE (1080x1350)"
    gb = d.textbbox((0, 0), lbl_txt, font=lbl_font)
    gw = (gb[2] - gb[0]) + 32
    d.rounded_rectangle([24, IG_45_TOP - 46, 24 + gw, IG_45_TOP - 8], radius=8, fill=(227, 173, 91, 235))
    d.text((40 - gb[0], IG_45_TOP - 40 - gb[1]), lbl_txt, font=lbl_font, fill=(5, 11, 35, 255))
    d.text((28, 22), "9:16 TOP BLEED (SHORTS / TIKTOK ONLY - NO CRITICAL TEXT)", font=lbl_font, fill=(255, 255, 255, 195))
    d.text((28, IG_45_BOTTOM + 18), "9:16 BOTTOM BLEED (SHORTS / TIKTOK ONLY - NO CRITICAL TEXT)", font=lbl_font, fill=(255, 255, 255, 195))

    out = Image.alpha_composite(base, ov).convert("RGB")
    out.save(out_path, "PNG")
    return out_path


def _draw_metallic_text(
    canvas: Image.Image,
    text: str,
    font: ImageFont.ImageFont,
    center_x: int,
    top_y: int,
) -> Tuple[int, int, int, int]:
    """Render chunky Option D silver-chrome metallic gradient text with crisp 3D dark extrusion shadow."""
    import numpy as np

    tmp = ImageDraw.Draw(canvas)
    bb = tmp.textbbox((0, 0), text, font=font)
    tw, th = max(1, bb[2] - bb[0]), max(1, bb[3] - bb[1])
    pad = 28
    mw, mh = tw + pad * 2, th + pad * 2

    # Build crisp alpha glyph mask
    mask = Image.new("L", (mw, mh), 0)
    md = ImageDraw.Draw(mask)
    md.text((pad - bb[0], pad - bb[1]), text, font=font, fill=255)

    # Vertical silver-chrome gradient fill (#FFFFFF -> #EEF2F7 -> #9CA8B8 -> #DCE4EE)
    grad = np.zeros((mh, mw, 4), dtype=np.uint8)
    ys = np.linspace(0.0, 1.0, mh, dtype=np.float32)
    r_c = np.interp(ys, [0.0, 0.32, 0.62, 0.85, 1.0], [255, 245, 168, 224, 150]).astype(np.uint8)
    g_c = np.interp(ys, [0.0, 0.32, 0.62, 0.85, 1.0], [255, 248, 178, 232, 160]).astype(np.uint8)
    b_c = np.interp(ys, [0.0, 0.32, 0.62, 0.85, 1.0], [255, 252, 194, 242, 178]).astype(np.uint8)
    grad[:, :, 0] = r_c[:, None]
    grad[:, :, 1] = g_c[:, None]
    grad[:, :, 2] = b_c[:, None]
    grad[:, :, 3] = np.asarray(mask, dtype=np.uint8)

    dx = center_x - tw // 2 - pad
    dy = top_y - pad

    # 3D dark extrusion + ambient drop shadow
    sh_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh_mask = mask.filter(ImageFilter.GaussianBlur(radius=10))
    sh_layer.paste(Image.new("RGBA", (mw, mh), (0, 0, 0, 225)), (dx, dy + 11), sh_mask)
    canvas.alpha_composite(sh_layer)

    fg_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fg_layer.paste(Image.fromarray(grad, "RGBA"), (dx, dy))
    canvas.alpha_composite(fg_layer)

    x0 = center_x - tw // 2
    return (x0, top_y, x0 + tw, top_y + th)


def render_short_cover_916(
    *,
    headline: str,
    ticker: str = "",
    kicker: str = "",
    stat_badge: str = "",
    sentiment: str = "neutral",
    palette_id: str = "royal_navy_gold",
    headshot_id: str = "",
    headshot_path: str = "",
    include_sparkline: bool = False,
    ai_polish: bool = False,
    out_dir: Optional[str | Path] = None,
    stem: str = "",
    render_guide: bool = True,
    render_ig45_crop: bool = True,
) -> Dict[str, Any]:
    """Render a high-impact 1080x1920 Vertical Cover (Option D full-width chrome + vivid box + bokeh backdrop + studio headshot, plus optional 1-click Nano Banana 3 AI Polish)."""
    t0 = time.time()
    W, H = SHORT_COVER_W, SHORT_COVER_H
    pal = PALETTE_BY_ID.get(palette_id) or BRAND_PALETTES[0]
    tk = re.sub(r"[^A-Za-z0-9.]+", "", (ticker or "").strip().upper())[:10]

    def _font_safe(s: str) -> str:
        return (
            (s or "")
            .replace("·", "|")
            .replace("•", "|")
            .replace("—", "-")
            .replace("–", "-")
            .replace("\u2019", "'")
            .replace("\u2018", "'")
            .replace("\u201c", '"')
            .replace("\u201d", '"')
        )

    clean_hl = " ".join(_font_safe(headline or "MARKET SIGNAL").strip().upper().split())
    clean_kicker = _font_safe(kicker or "").strip().upper()[:30]
    clean_stat = _font_safe(stat_badge or "").strip().upper()[:22]
    sent = (sentiment or "neutral").strip().lower()

    # High-contrast Option D box color rules (Red -> White, Neon Green -> Pure Black, Gold -> Pure Black)
    if sent == "bull" or tk == "NVDA":
        box_rgb = (102, 232, 24) if tk == "NVDA" else (34, 211, 94)
        box_fg = (7, 10, 15, 255)
        glow_rgb = (68, 224, 52)
    elif sent == "bear":
        box_rgb = (230, 32, 32)
        box_fg = (255, 255, 255, 255)
        glow_rgb = (238, 42, 42)
    else:
        box_rgb = (250, 204, 21)
        box_fg = (7, 10, 15, 255)
        glow_rgb = _hex_to_rgb(pal["accent"])

    dest_dir = Path(out_dir) if out_dir else SHORT_COVERS_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", (stem or f"{tk or 'SHORT'}_{uuid.uuid4().hex[:6]}")).strip("_")[:48]

    cover_916_path = dest_dir / f"{safe_stem}_cover_916.png"
    cover_ig45_path = dest_dir / f"{safe_stem}_cover_ig45.png"
    cover_guide_path = dest_dir / f"{safe_stem}_cover_guide.png"

    # 1. Cinematic Real Bokeh Backdrop (deep obsidian top floor + color-matched bokeh corridor behind Tevis)
    canvas = _build_vertical_studio_bg(pal, ticker=tk, headline=clean_hl, sentiment=sent, accent_rgb=glow_rgb)

    # 2. Large Front-Facing Studio Headshot + Vivid Harmonized Back-Glow Halo (y = 820..1920, flush to bottom!)
    hs_path, hs_label = _resolve_brand_headshot(headshot_id=headshot_id, headshot_path=headshot_path)
    hs_bbox: Optional[List[int]] = None
    if hs_path and hs_path.is_file():
        fg = Image.open(hs_path).convert("RGBA")
        a_chan = fg.split()[3].point(lambda p: 255 if p > 18 else 0)
        bbox = a_chan.getbbox()
        if bbox:
            fg = fg.crop(bbox)
        fw, fh = fg.size
        target_h = 1110
        target_w = max(1, int(round(fw * (target_h / max(1, fh)))))
        if target_w > int(W * 1.18):
            target_w = int(W * 1.18)
            target_h = max(1, int(round(fh * (target_w / max(1, fw)))))
        fg_resized = fg.resize((target_w, target_h), Image.LANCZOS)
        hx = (W - target_w) // 2
        hy = H - target_h

        alpha = fg_resized.split()[3]
        # Vivid harmonized rim-separation halo (HS-C)
        rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        rim_mask = Image.new("L", (W, H), 0)
        rim_mask.paste(alpha, (hx, hy - 6))
        rim_mask = rim_mask.filter(ImageFilter.GaussianBlur(radius=28))
        rim.paste(Image.new("RGBA", (W, H), (*glow_rgb, 115)), (0, 0), rim_mask)

        # Grounded drop shadow
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh_mask = Image.new("L", (W, H), 0)
        sh_mask.paste(alpha, (hx, hy + 16))
        sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(radius=24))
        sh.paste(Image.new("RGBA", (W, H), (0, 0, 0, 200)), (0, 0), sh_mask)

        fg_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fg_layer.paste(fg_resized, (hx, hy))

        canvas = Image.alpha_composite(canvas, rim)
        canvas = Image.alpha_composite(canvas, sh)
        canvas = Image.alpha_composite(canvas, fg_layer)
        hs_bbox = [hx, hy, hx + target_w, hy + target_h]

    # 3. Clean Top Brand Anchor Row (y = 296..364 — strictly inside IG 4:5 y >= 285!)
    ui_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ui_layer)
    brand_y = 298
    logo_im: Optional[Image.Image] = None
    if tk:
        try:
            import cc_motion as mot

            lp = mot.fetch_ticker_logo(tk)
            if lp and os.path.isfile(lp):
                logo_im = Image.open(lp).convert("RGBA")
                logo_im.thumbnail((68, 68), Image.LANCZOS)
        except Exception:
            logo_im = None

    company_names = {
        "NVDA": "NVIDIA",
        "NBIS": "NEBIUS",
        "TSLA": "TESLA",
        "SOFI": "SoFi",
        "AVGO": "BROADCOM",
        "MU": "MICRON",
        "AMD": "AMD",
        "META": "META",
        "GOOG": "GOOGLE",
        "GOOGL": "GOOGLE",
        "AMZN": "AMAZON",
        "PLTR": "PALANTIR",
    }
    anchor_label = company_names.get(tk, f"${tk}" if tk else "")
    if clean_kicker and anchor_label and anchor_label not in clean_kicker:
        header_txt = f"{anchor_label}  |  {clean_kicker}" if len(clean_kicker) <= 18 else anchor_label
    else:
        header_txt = clean_kicker or anchor_label or "FUNDAMENTALS OF INVESTING"

    hdr_font = _load_display_font(54, condensed=True)
    hb = draw.textbbox((0, 0), header_txt, font=hdr_font)
    hw_t, hh_t = hb[2] - hb[0], hb[3] - hb[1]
    logo_w = (logo_im.width + 18) if logo_im else 0
    total_hdr_w = logo_w + hw_t
    start_hx = (W - total_hdr_w) // 2
    if logo_im:
        ui_layer.paste(logo_im, (start_hx, brand_y + max(0, (hh_t - logo_im.height) // 2)), logo_im)
    draw.text((start_hx + logo_w - hb[0], brand_y - hb[1]), header_txt, font=hdr_font, fill=(248, 250, 252, 245))
    canvas = Image.alpha_composite(canvas, ui_layer)

    sparkline_pct: Optional[float] = None
    if include_sparkline and tk:
        sparkline_pct = _draw_mini_sparkline_card(canvas, tk, x=W - 266, y=292, w=210, h=76, range_str="6mo")

    # 4. Monumental Full-Width Option D 2-Row Hero Stack (y = 384..828 — 100% inside IG 4:5 safe zone!)
    lines = _wrap_cover_headline(clean_hl, max_lines=2)
    max_w = W - 88  # 992px ultra-bold full-width mobile punch!
    tmp_draw = ImageDraw.Draw(canvas)
    min_x, min_y, max_x, max_y = W, H, 0, 0

    # Row 1: Giant Metallic Silver-Chrome Condensed Display Text (fills ~90% width just like hero cover!)
    row1 = lines[0]
    fs1 = 340 if len(row1) <= 6 else 256
    f1 = _load_display_font(fs1, condensed=True)
    while fs1 > 88:
        f1 = _load_display_font(fs1, condensed=True)
        bb1 = tmp_draw.textbbox((0, 0), row1, font=f1)
        if (bb1[2] - bb1[0]) <= max_w and (bb1[3] - bb1[1]) <= 248:
            break
        fs1 -= 6
    x0, y0, x1, y1 = _draw_metallic_text(canvas, row1, f1, W // 2, 376)
    min_x, min_y, max_x, max_y = min(min_x, x0), min(min_y, y0), max(max_x, x1), max(max_y, y1)

    # Row 2 (or Stat Badge fallback if 1-word headline): Full-Width Vivid Option D Highlight Box!
    row2 = lines[1] if len(lines) > 1 else clean_stat
    if row2:
        box_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bd = ImageDraw.Draw(box_layer)
        fs2 = 216
        f2 = _load_display_font(fs2, condensed=True)
        inner_max_w = max_w - 64
        while fs2 > 76:
            f2 = _load_display_font(fs2, condensed=True)
            bb2 = bd.textbbox((0, 0), row2, font=f2)
            if (bb2[2] - bb2[0]) <= inner_max_w and (bb2[3] - bb2[1]) <= 176:
                break
            fs2 -= 6
        bb2 = bd.textbbox((0, 0), row2, font=f2)
        tw2, th2 = bb2[2] - bb2[0], bb2[3] - bb2[1]
        pad_x = 34
        pad_y = 20
        box_w = min(W - 64, max(tw2 + pad_x * 2, int(W * 0.86)))
        box_h = th2 + pad_y * 2
        bx0 = (W - box_w) // 2
        by0 = min(646, max(y1 + 22, 608))
        # Subtle outer glow around the vivid highlight box
        glow_box = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gbd = ImageDraw.Draw(glow_box)
        gbd.rectangle([bx0 - 6, by0 - 6, bx0 + box_w + 6, by0 + box_h + 6], fill=(*box_rgb, 110))
        glow_box = glow_box.filter(ImageFilter.GaussianBlur(radius=22))
        canvas = Image.alpha_composite(canvas, glow_box)

        bd.rectangle([bx0, by0 + 10, bx0 + box_w, by0 + box_h + 10], fill=(0, 0, 0, 175))
        bd.rectangle([bx0, by0, bx0 + box_w, by0 + box_h], fill=(*box_rgb, 255))
        tx2 = bx0 + (box_w - tw2) // 2 - bb2[0]
        ty2 = by0 + (box_h - th2) // 2 - bb2[1]
        bd.text((tx2, ty2), row2, font=f2, fill=box_fg)
        canvas = Image.alpha_composite(canvas, box_layer)
        min_x, min_y = min(min_x, bx0), min(min_y, by0)
        max_x, max_y = max(max_x, bx0 + box_w), max(max_y, by0 + box_h)

    final_rgb = canvas.convert("RGB")
    final_rgb.save(cover_916_path, "PNG")

    engine_used = "local-studio-v2"
    # Optional 1-Click Nano Banana 3 Cinematic 9:16 AI Polish (uses our exact Studio Cover as layout blueprint + exact headshot as face lock!)
    if ai_polish:
        cfg = load_config()
        keys = tlab._get_provider_keys(cfg)
        gemini_key = keys.get("gemini") or ""
        if gemini_key:
            box_col_name = "vibrant neon green with pure black bold text" if (sent == "bull" or tk == "NVDA") else (
                "vivid crimson red with pure white bold text" if sent == "bear" else "bright gold yellow with pure black bold text"
            )
            ai_prompt = (
                "Create a museum-grade, ultra-high-CTR 9:16 vertical YouTube Shorts / Instagram Reels cover thumbnail "
                "using Reference Image 1 (Spatial Blueprint) for exact composition and Reference Image 2 (Host Portrait) for 100% EXACT face identity.\n"
                f"TOP BRAND HEADER: Crisp white minimalist company wordmark/logo for '{header_txt}' centered at the top.\n"
                f"MASSIVE 2-ROW OPTION D TYPOGRAPHY (chunky condensed all-caps athletic grotesque, zero distortion):\n"
                f"- Row 1: Giant full-width 3D brushed metallic silver-white '{row1}'.\n"
                f"- Row 2: Giant full-width sharp upright box in {box_col_name} containing '{row2 or clean_stat}'.\n"
                "LOWER HALF PORTRAIT: Place the exact man from Reference Image 2 front-facing in his dark navy blazer & black crewneck, "
                "filling the lower 55% cleanly flush to the bottom edge. Keep his exact natural face likeness (no waxy AI repaint). "
                "Add dramatic volumetric rim light on his hair & shoulders matching the deeply darkened cinematic f/1.4 bokeh background corridor behind him.\n"
                "Keep all text cleanly centered in the upper-middle safe zone so both 9:16 and 4:5 Instagram crops look flawless. Zero extra clutter, zero tiny unreadable text."
            )
            refs: List[Tuple[str, Path]] = [("Spatial 9:16 Layout Blueprint", cover_916_path)]
            if hs_path and hs_path.is_file():
                refs.append(("Host Portrait — Preserve Exact Face Likeness", hs_path))
            try:
                img_bytes, model_used = _call_gemini_image_gen(ai_prompt, refs, gemini_key, aspect_ratio="9:16")
                ai_im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
                # Fit cleanly to exact 1080x1920
                aw, ah = ai_im.size
                if (aw, ah) != (W, H):
                    scale = max(W / float(aw), H / float(ah))
                    nw, nh = int(round(aw * scale)), int(round(ah * scale))
                    ai_im = ai_im.resize((nw, nh), Image.LANCZOS)
                    ai_im = ai_im.crop(((nw - W) // 2, (nh - H) // 2, (nw - W) // 2 + W, (nh - H) // 2 + H))
                final_rgb = ai_im
                final_rgb.save(cover_916_path, "PNG")
                engine_used = f"nano-banana-3 ({model_used})"
            except Exception as e:
                log.warning("Short cover Nano Banana 3 AI polish fallback to local studio v2: %s", str(e)[:160])

    ig45_str = ""
    if render_ig45_crop:
        crop_45 = final_rgb.crop((0, IG_45_TOP, W, IG_45_BOTTOM))
        crop_45.save(cover_ig45_path, "PNG")
        ig45_str = str(cover_ig45_path)

    guide_str = ""
    if render_guide:
        _draw_safe_zone_guide(final_rgb, cover_guide_path)
        guide_str = str(cover_guide_path)

    word_count = len(clean_hl.split())
    warnings: List[str] = []
    if word_count > 5:
        warnings.append(f"Headline has {word_count} words — aim for 2-4 punchy words on mobile.")
    if min_y < IG_45_TOP or max_y > IG_45_BOTTOM:
        warnings.append("Headline extends outside IG 4:5 profile grid safe zone.")
    if not hs_path:
        warnings.append("No Brand Kit headshot found — rendered typography-only cover.")

    ig_45_safe = (min_y >= IG_45_TOP) and (max_y <= IG_45_BOTTOM) and (min_x >= 24) and (max_x <= W - 24)

    return {
        "ok": True,
        "engine": engine_used,
        "cover_916_path": str(cover_916_path),
        "cover_ig45_path": ig45_str,
        "cover_guide_path": guide_str,
        "dimensions": [W, H],
        "ig_45_crop_box": [0, IG_45_TOP, W, IG_45_BOTTOM],
        "palette_id": pal["id"],
        "headline": clean_hl,
        "kicker": clean_kicker,
        "stat_badge": clean_stat,
        "headshot_used": hs_label,
        "sparkline_pct": sparkline_pct,
        "audit": {
            "ig_45_safe": ig_45_safe,
            "mobile_legible": word_count <= 5,
            "word_count": word_count,
            "headline_bbox": [min_x, min_y, max_x, max_y],
            "headshot_bbox": hs_bbox,
            "warnings": warnings,
        },
        "elapsed_sec": round(time.time() - t0, 3),
    }
