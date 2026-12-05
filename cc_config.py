"""ClipCutter configuration and paths.

Single source of truth for:
- Filesystem locations (APP_DIR, CONFIG_PATH, SESSIONS_DIR, OUTPUT_DIR)
- Supported input video formats
- User-settable config (load_config / save_config / DEFAULT_CONFIG)
"""

import json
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
    "motion_music_mode": "hook_only",
    "motion_music_track": "01_Royal_Ambient_Piano.wav",
    # Producer Studio (Antigravity CLI bridge + NeonProject brand_engine)
    "neon_project_dir": "/Users/Tevis_1/Claude Projects/NeonProject",
    "agy_bin": "/Users/Tevis_1/.local/bin/agy",
    "producer_model": "",
    "producer_pdf_dark": False,
    "producer_default_fiscal": True,
    "producer_default_kalshi": False,
    # Title Lab (Multi-LLM Arena: Claude + Gemini/Neon + ChatGPT/OpenAI)
    "title_lab_gemini_api_key": "",
    "title_lab_anthropic_api_key": "",
    "title_lab_openai_api_key": "",
    "title_lab_gemini_model": "gemini-3.5-flash",
    "title_lab_claude_model": "claude-sonnet-4-5",
    "title_lab_openai_model": "gpt-4.1",
}


def load_config():
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH) as f:
                saved = json.load(f)
            return {**DEFAULT_CONFIG, **saved}
        except (json.JSONDecodeError, IOError):
            pass
    return dict(DEFAULT_CONFIG)


def save_config(config):
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)
