#!/usr/bin/env python3
"""
ClipCutter v3 — livestream clip prep.
Capture timestamps during your show (Live tab), then one click turns the
Potential Clips into DaVinci-ready CFR files. Convert tab CFR-converts any
recording. No AI, no editing — extraction and conversion only.
"""

import atexit
import hashlib
import os
import re
import sys
import json
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

# ---------- PATH & Venv Site-Packages Guard ----------
# Prevent macOS __PYVENV_LAUNCHER__ inherited from another Python framework
# from hiding ~/.clipcutter/venv/lib/pythonX.Y/site-packages (mlx_whisper / faster_whisper).
os.environ.pop("__PYVENV_LAUNCHER__", None)
_CC_DIR = Path(__file__).resolve().parent
_VENV_SP = _CC_DIR / "venv" / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
if _VENV_SP.is_dir() and str(_VENV_SP) not in sys.path:
    sys.path.insert(0, str(_VENV_SP))

# Ensure Homebrew binaries (ffmpeg, deno, yt-dlp, etc.) AND nvm node binaries are findable even when launched from .app
_EXTRA_PATH_DIRS = ["/opt/homebrew/bin", "/usr/local/bin"]
_NVM_VERSIONS = Path.home() / ".nvm" / "versions" / "node"
if _NVM_VERSIONS.is_dir():
    for _nv in sorted(_NVM_VERSIONS.iterdir(), reverse=True):
        _nb = _nv / "bin"
        if _nb.is_dir():
            _EXTRA_PATH_DIRS.append(str(_nb))
            break
for _p in _EXTRA_PATH_DIRS:
    if _p not in os.environ.get("PATH", ""):
        os.environ["PATH"] = _p + ":" + os.environ.get("PATH", "")

# Self-sync sibling .py modules + compiled ui_dist/ when launched via an older ClipCutter.app launcher
# that only copied clipcutter.py + index.html from ~/.clipcutter/repo
_CC_REPO = _CC_DIR / "repo"
if _CC_REPO.is_dir() and (_CC_REPO / ".git").exists():
    for _mod in _CC_REPO.glob("*.py"):
        if _mod.name != Path(__file__).name:
            try:
                shutil.copy2(_mod, _CC_DIR / _mod.name)
            except OSError:
                pass
    _repo_ui = _CC_REPO / "ui_dist"
    if _repo_ui.is_dir():
        try:
            shutil.copytree(_repo_ui, _CC_DIR / "ui_dist", dirs_exist_ok=True)
        except OSError:
            pass

# ---------- Dependency Bootstrap ----------

def check_and_install_pip_deps():
    """Auto-install Python dependencies on first run."""
    required = {"flask": "flask", "webview": "pywebview", "PIL": "Pillow"}
    missing = []
    for import_name, pip_name in required.items():
        try:
            __import__(import_name)
        except ImportError:
            missing.append(pip_name)
    if missing:
        print(f"  Installing: {', '.join(missing)}...")
        cmd = [sys.executable, "-m", "pip", "install", *missing, "-q"]
        try:
            subprocess.check_call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            subprocess.check_call(cmd + ["--break-system-packages"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("  Done.")

def check_system_deps():
    """Check for yt-dlp and ffmpeg, return list of missing."""
    missing = []
    if not shutil.which("ffmpeg"):
        missing.append("ffmpeg")
    if not shutil.which("yt-dlp"):
        try:
            subprocess.run([sys.executable, "-m", "yt_dlp", "--version"],
                           capture_output=True, check=True)
        except (subprocess.CalledProcessError, FileNotFoundError):
            missing.append("yt-dlp")
    return missing

_COOKIE_BROWSERS = {"chrome", "safari", "firefox", "edge", "brave", "chromium", "opera", "vivaldi"}


def get_ytdlp_cmd():
    """Return the correct command to invoke yt-dlp."""
    base = ["yt-dlp"] if shutil.which("yt-dlp") else [sys.executable, "-m", "yt_dlp"]
    # yt-dlp 2026+ requires a JS runtime (deno or node) + EJS challenge solver for YouTube
    js_rt = []
    if shutil.which("deno"):
        js_rt.append("deno")
    if shutil.which("node"):
        js_rt.append("node")
    if js_rt:
        for rt in js_rt:
            base += ["--js-runtimes", rt]
        base += ["--remote-components", "ejs:github"]
    # Optional: authenticate with the user's YouTube login. Bypasses YouTube's
    # "confirm you're not a bot" / rate-limit blocks that otherwise 403 downloads.
    browser = (load_config().get("youtube_cookies_browser") or "").strip().lower()
    if browser in _COOKIE_BROWSERS:
        base += ["--cookies-from-browser", browser]
    return base

# HD-only format chain for every YouTube download. YouTube's pre-muxed
# progressive MP4s cap at ~360p, so they are deliberately excluded — if no
# adaptive HD stream is available the download fails loudly instead of
# silently producing an unusable clip. Prefer seekable HTTPS DASH H.264+AAC
# first (fast remux & avoids YouTube's "Untested" m3u8 post-live stubs);
# any-codec HD merge as fallback (export re-encodes to h264 anyway).
YTDLP_HD_FORMAT = (
    "bestvideo[height<=1080][ext=mp4][vcodec^=avc1][protocol=https]+bestaudio[ext=m4a][protocol=https]"
    "/bestvideo[height<=1080][ext=mp4][protocol=https]+bestaudio[ext=m4a][protocol=https]"
    "/bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]"
    "/bestvideo[height<=1080]+bestaudio"
)

# Run bootstrap before importing flask/webview
check_and_install_pip_deps()

from typing import Callable, Optional

from flask import Flask, Response, request, jsonify, send_file
from werkzeug.exceptions import HTTPException
import webview

# ClipCutter modules (split out to keep this file navigable)
from cc_config import (
    APP_DIR, DB_PATH, CONFIG_PATH, SESSIONS_DIR, OUTPUT_DIR,
    SUPPORTED_VIDEO_EXTS, DEFAULT_CONFIG,
    MOTION_FONT_PAIRINGS, MOTION_SPRING_PRESETS,
    load_config, save_config, config_transaction, get_default_content_tiers, normalize_content_tiers,
    get_default_motion_style, normalize_motion_style,
    normalize_motion_template_rules, normalize_custom_motion_presets,
    list_all_motion_presets, resolve_motion_style,
)
from cc_db import (
    get_db, with_db, init_db, row_to_dict, rows_to_list, safe_json,
    get_session_output_dir, snipcut_update as _snipcut_update,
    roughcut_update as _roughcut_update,
    producer_update as _producer_update,
    planner_brief_update as _planner_brief_update,
)
from cc_helpers import (
    sanitize_note, resolve_user_path,
    seconds_to_hms,
)
from cc_log import log
import cc_roughcut as rc
import cc_visuals as vis
import cc_llm_editor as llm_ed
import cc_must_have as must
import cc_subscribe as subscribe
import cc_title_reel as title_reel
import cc_motion as mot
import cc_speech_sync as speech_sync
import cc_director_v2 as director_v2
import cc_factlock as factlock
import cc_figures as figures
import cc_labels as labels
import cc_own_words as own_words
import cc_producer as prod
import cc_planner as plan
import cc_cutout as cutout
import cc_align as aligner
import cc_upscale as upscaler
import cc_face as face_tracker
import cc_audio_clean as audio_clean
import cc_voice_patch as voice_patch
import cc_color as color_eng
import cc_title_lab as tlab
import cc_title_names as title_names
import cc_title_results as title_results
import cc_thumbnail_studio as tstudio
import cc_pipeline as pipe
import cc_short_video as short_video
import cc_shorts as shorts_eng
import cc_live_shorts as live_shorts
import cc_short_post as short_post
import cc_advice as advice
import cc_worth as worth
import cc_loudness as loudness
import cc_angles as angles
import cc_fans as fans
import cc_moves as next_moves
import cc_plans as dated
import cc_channel as channel
import cc_early as early
import cc_review as review
import cc_leave as where_left
import cc_auto as auto_numbers
import cc_youtube as youtube
import cc_numbers as numbers
import cc_news as news
import cc_sheets as sheets
import cc_show_shorts as show_shorts
import cc_receipts as receipts
import cc_short_ideas as short_ideas
import cc_short_cleanup as short_cleanup
import cc_publish_shorts as publish_shorts
import cc_short_rejects as short_rejects
import cc_short_source as short_source
import cc_shorts_director as shorts_dir
import cc_x_threads as xthreads_eng
import cc_changelog
import cc_logos
import cc_prompter as prompter_eng
import cc_whatsapp as wa_eng
import cc_autolive as autolive_eng
import cc_autocut as autocut_eng
import cc_tidy as tidy_eng
import cc_edit_lessons as lessons
import cc_work
import base64
import zipfile

app = Flask(__name__)

# The desktop shell and the Vite proxy both serve the UI and API on one origin.
_LOCAL_HOSTS = {"127.0.0.1:5557", "localhost:5557", "127.0.0.1:5173", "localhost:5173", "[::1]:5173"}


@app.errorhandler(Exception)
def _api_json_error(exc):
    """The UI parses every /api response as JSON, so never answer it with an HTML error page."""
    code = exc.code if isinstance(exc, HTTPException) else 500
    if code is None or code < 400 or not request.path.startswith("/api/"):
        if isinstance(exc, HTTPException):
            return exc
        raise exc
    if code >= 500:
        log.exception("Unhandled error on %s %s", request.method, request.path)
        message = f"Unexpected error: {type(exc).__name__}: {str(exc)[:240]}"
    else:
        message = exc.description or exc.name
    return jsonify({"error": message}), code


@app.before_request
def _check_desktop_origin():
    host = request.host.lower()
    if host not in _LOCAL_HOSTS and not (app.testing and host == "localhost"):
        return jsonify(error="Unexpected local host"), 403
    origin = request.headers.get("Origin")
    if origin is not None and origin != "http://" + host:
        return jsonify(error="Use the ClipCutter window"), 403
    # Includes same-site requests from a different local port. Native tools
    # without Fetch Metadata still work. This is a browser boundary only.
    if request.headers.get("Sec-Fetch-Site", "none") not in {"same-origin", "none"}:
        return jsonify(error="Cross-origin request refused"), 403
    if not origin and request.method not in {"GET", "HEAD", "OPTIONS"} and not app.testing:
        # Require proof of a same-origin UI for writes on older webviews.
        if request.headers.get("Sec-Fetch-Site") != "same-origin":
            return jsonify(error="Missing local origin"), 403


@app.after_request
def _desktop_headers(response):
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response

# ---------- Clip Workers ----------

_URL_RE = re.compile(r'https?://\S+')


def _meaningful_error_line(output: str) -> str:
    """Last human-readable error line from ffmpeg/yt-dlp output, with any URL
    stripped — so the UI never shows a raw signed-URL fragment."""
    lines = [ln.strip() for ln in (output or "").splitlines() if ln.strip()]
    KEYS = ("error", "forbidden", "denied", "failed", "unavailable",
            "not found", "no such", "unable", "cannot", "timed out")
    for ln in reversed(lines):                       # prefer an explicit error line
        cleaned = _URL_RE.sub("", ln).strip(" .:-")
        if cleaned and any(k in ln.lower() for k in KEYS):
            return cleaned[:200]
    for ln in reversed(lines):                       # else last substantive non-URL line
        cleaned = _URL_RE.sub("", ln).strip(" .:-")
        if len(cleaned) > 8:
            return cleaned[:200]
    return "Failed — see the log for details"


def _classify_download_error(output: str) -> str:
    """Turn a yt-dlp/ffmpeg failure into a short, actionable message. Raw output
    is often a giant signed URL that means nothing to a user."""
    low = (output or "").lower()
    # "Invalid data / exit 183" on a live/DVR URL is almost always transient:
    # right after a stream ends, YouTube is still finalizing the recording and
    # its fragments can't be cut yet. It clears on its own within minutes.
    if ("invalid data found" in low or "exited with code 183" in low
            or "playlist_type/dvr" in low or "force_finished" in low):
        return ("Couldn't cut this yet — if the stream just ended, YouTube is still "
                "finalizing it. Wait a few minutes and Retry, or use the local recording.")
    if "cookies" in low and any(k in low for k in ("could not", "unable", "failed to", "permission", "no such", "not found")):
        return ("Couldn't read your browser cookies. Make sure that browser is signed "
                "into YouTube and grant keychain access, or change the browser in Settings.")
    if "sign in to confirm" in low or "not a bot" in low:
        return ("YouTube wants a sign-in to confirm you're not a bot. Turn on YouTube "
                "login (cookies) in Settings, or use the local recording.")
    if "403" in low and ("forbidden" in low or "access denied" in low):
        return ("YouTube blocked the download (rate-limit or access). Wait ~15–30 min "
                "and Retry a few at a time, turn on YouTube login (cookies) in Settings, "
                "or use the local recording.")
    if "http error 429" in low or "too many requests" in low:
        return "YouTube rate-limited the download. Wait a few minutes and Retry, or use the local recording."
    if "n challenge" in low or "javascript runtime" in low or "jsinterp" in low:
        return "YouTube's download needs a JavaScript runtime (install Deno), or use the local recording."
    if "video unavailable" in low or "private video" in low or "members-only" in low:
        return "This video isn't downloadable (private, members-only, or removed). Use the local recording."
    if "requested format is not available" in low:
        return "No HD format available for this video. Use the local recording."
    if "no space left" in low:
        return "Ran out of disk space. Free some up and Retry."
    if "no such file" in low or "does not exist" in low or "permission denied" in low:
        return "Source file not found or unreadable — re-check the recording."
    return _meaningful_error_line(output)


def _session_has_youtube_source(conn, session_id: str) -> bool:
    row = conn.execute("SELECT youtube_url FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return bool(row and (row["youtube_url"] or "").strip())


def _raw_is_redownloadable_stub(path: str | Path, reason: str, has_youtube_source: bool) -> bool:
    """True only when deleting an invalid raw clip cannot lose footage.

    A clip cut from a local recording has no URL to fetch it from again, and a probe error
    (ffprobe missing or timed out) says nothing about the file itself.
    """
    return has_youtube_source and not reason.startswith("probe error")


def _validate_session_clip(path: str | Path, has_youtube_source: bool) -> tuple[bool, str]:
    """YouTube pulls can return silent or sub-2s stubs; a local recording may really be either."""
    if has_youtube_source:
        return _validate_clip_media(path)
    return _validate_clip_media(path, min_duration_sec=0.1, require_audio=False)


def _claim_export_path(conn, clip_id: str, path: Path) -> Path:
    """Keep two clips from sharing an export name.

    The NN_ prefix is the clip's *current* position, so adding, merging or re-timing clips can
    hand a clip the filename another clip already exported to.
    """
    taken = conn.execute(
        "SELECT 1 FROM clips WHERE export_file = ? AND id != ? LIMIT 1", (str(path), clip_id)
    ).fetchone()
    return path.with_name(f"{path.stem}_{clip_id[:6]}{path.suffix}") if taken else path


def _validate_clip_media(
    path: str | Path, min_duration_sec: float = 2.0, require_audio: bool = True
) -> tuple[bool, str]:
    """Verify a downloaded/exported clip MP4 actually contains valid video + audio streams
    and real duration (catches yt-dlp exiting 0 with 1.2KB header-only files when YouTube
    hasn't finished processing a just-ended livestream VOD yet).
    """
    p = Path(path)
    if not p.is_file():
        return False, "file missing"
    try:
        sz = p.stat().st_size
    except OSError as exc:
        return False, f"unreadable ({exc})"
    if sz < 32_768:
        return False, f"empty/tiny file ({sz} bytes)"
    try:
        probe = subprocess.run(
            [
                "ffprobe", "-v", "error", "-print_format", "json",
                "-show_format", "-show_streams", str(p),
            ],
            capture_output=True, text=True, timeout=20,
        )
        if probe.returncode != 0:
            return False, "ffprobe failed"
        info = json.loads(probe.stdout or "{}")
    except Exception as exc:
        return False, f"probe error ({exc})"
    streams = info.get("streams") or []
    has_video = any(s.get("codec_type") == "video" for s in streams)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    if not has_video:
        return False, "no video stream"
    if require_audio and not has_audio:
        return False, "no audio stream"
    try:
        dur = float((info.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        dur = 0.0
    if dur < min_duration_sec:
        return False, f"duration too short ({dur:.1f}s)"
    return True, ""


def download_clip(clip_id: str, url: str):
    """Download one clip segment from YouTube, then auto-export. Runs in a thread."""
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute(
            "SELECT id, session_id, note, start_seconds, end_seconds FROM clips WHERE id = ?",
            (clip_id,)
        ).fetchone())
        if not clip:
            return

        session_dir = SESSIONS_DIR / clip["session_id"] / "raw"
        session_dir.mkdir(parents=True, exist_ok=True)

        safe_note = sanitize_note(clip["note"] or "clip")
        output_path = session_dir / f"{safe_note}_{clip_id[:6]}.mp4"
        section_arg = f"*{seconds_to_hms(clip['start_seconds'])}-{seconds_to_hms(clip['end_seconds'])}"

        cmd = [
            *get_ytdlp_cmd(),
            "--download-sections", section_arg,
            # HD adaptive streams only. YouTube's pre-muxed progressive MP4s
            # cap at ~360p — never acceptable — so they are deliberately NOT
            # in the fallback chain. h264+aac preferred (remux only); any
            # codec merge second; fail loudly rather than degrade.
            "-f", YTDLP_HD_FORMAT,
            "--merge-output-format", "mp4",
            "-o", str(output_path),
            "--no-playlist",
            "--", url,
        ]

        # Stay 'queued' until a download slot frees (rolling batch of N).
        with _intake_sem:
            conn.execute("UPDATE clips SET status = 'downloading' WHERE id = ?", (clip_id,))
            conn.commit()
            with cc_work.work("Clip from YouTube", clip_id):
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                if result.returncode != 0:
                    cc_work.failed()
        combined_output = (result.stdout or "") + (result.stderr or "")
        if result.returncode != 0:
            log.error("Download of “%s” failed (rc=%s): %s", clip["note"], result.returncode, _meaningful_error_line(combined_output))

        if result.returncode == 0:
            valid, bad_reason = _validate_clip_media(output_path)
            if valid:
                conn.execute(
                    "UPDATE clips SET status = 'ready', raw_file = ?, error_text = '' WHERE id = ?",
                    (str(output_path), clip_id)
                )
                conn.commit()
                conn.close()
                _finish_clip(clip_id, clip["session_id"])
            else:
                log.warning("Download produced invalid clip %s (%s) — removing stub %s", clip_id, bad_reason, output_path)
                try:
                    output_path.unlink(missing_ok=True)
                except OSError:
                    pass
                conn.execute(
                    "UPDATE clips SET status = 'error', raw_file = '', error_text = ? WHERE id = ?",
                    (
                        f"YouTube VOD not ready yet ({bad_reason}) — wait a few minutes after the stream ends and click Retry.",
                        clip_id,
                    )
                )
                conn.commit()
                conn.close()
        else:
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (_classify_download_error(combined_output), clip_id)
            )
            conn.commit()
            conn.close()
    except (subprocess.TimeoutExpired, FileNotFoundError) as exc:
        conn.execute(
            "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
            (str(exc)[:300], clip_id)
        )
        conn.commit()
        conn.close()
    except Exception as exc:
        try:
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (f"Download failed: {str(exc)[:300]}", clip_id)
            )
            conn.commit()
        finally:
            conn.close()


def extract_clip_local(clip_id: str, source_path: str):
    """Extract a clip segment from a local video file using ffmpeg -c copy
    (instant, lossless), then auto-export. Runs in a thread."""
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute(
            "SELECT id, session_id, note, start_seconds, end_seconds FROM clips WHERE id = ?",
            (clip_id,)
        ).fetchone())
        if not clip:
            return

        session_dir = SESSIONS_DIR / clip["session_id"] / "raw"
        session_dir.mkdir(parents=True, exist_ok=True)

        safe_note = sanitize_note(clip["note"] or "clip")
        output_path = session_dir / f"{safe_note}_{clip_id[:6]}.mp4"

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(clip["start_seconds"]),
            "-to", str(clip["end_seconds"]),
            "-i", source_path,
            "-c", "copy",
            "-movflags", "+faststart",
            str(output_path),
        ]

        # Stay 'queued' until a slot frees (rolling batch of N).
        with _intake_sem:
            conn.execute("UPDATE clips SET status = 'downloading' WHERE id = ?", (clip_id,))
            conn.commit()
            with cc_work.work("Clip from a recording", clip_id):
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if result.returncode != 0:
                    cc_work.failed()
        if result.returncode == 0 and output_path.exists():
            conn.execute(
                "UPDATE clips SET status = 'ready', raw_file = ? WHERE id = ?",
                (str(output_path), clip_id)
            )
            conn.commit()
            conn.close()
            _finish_clip(clip_id, clip["session_id"])
        else:
            error_msg = _classify_download_error(result.stderr or "ffmpeg extraction failed")
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (error_msg, clip_id)
            )
            conn.commit()
            conn.close()
    except Exception as exc:
        try:
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (f"Extraction failed: {str(exc)[:300]}", clip_id)
            )
            conn.commit()
        finally:
            conn.close()


# ---------- Export ----------

# One x264 encode at a time. Every clip worker chains into export the moment
# its extraction lands, so a 5-clip session would otherwise run 5 concurrent
# encodes — each starved to a fraction of the CPU until all of them blow the
# timeout. x264 already uses all cores; serializing is strictly faster.
_export_lock = threading.Lock()

# Cap how many clips download/extract at once. A big Get-Clips batch (20-30
# clips) otherwise fires that many simultaneous YouTube downloads, which is
# what trips YouTube's rate-limit / bot-flag. This is a rolling window: every
# clip's worker spawns immediately but blocks here until a slot is free, so
# exactly N are in flight and the next queued clip starts as one finishes.
# Exports are separately serialized by _export_lock. Size is read once (config
# change takes effect on relaunch).
try:
    _INTAKE_CONCURRENCY = max(1, min(20, int(load_config().get("download_batch_size", 5))))
except Exception:
    _INTAKE_CONCURRENCY = 5
_intake_sem = threading.Semaphore(_INTAKE_CONCURRENCY)

# --- Per-clip transcript ("Script") via local faster-whisper: free, offline,
# no API key. The model is cached after first load; transcription is
# serialized (it's CPU-heavy) so many clips don't thrash at once. ---
_transcribe_lock = threading.Lock()
_whisper_model = None
_whisper_model_name = None


def _get_whisper():
    global _whisper_model, _whisper_model_name
    name = (load_config().get("whisper_model") or "small").strip()
    if _whisper_model is None or _whisper_model_name != name:
        from faster_whisper import WhisperModel
        _whisper_model = WhisperModel(name, device="cpu", compute_type="int8")
        _whisper_model_name = name
    return _whisper_model


def _set_transcript(clip_id, text):
    with with_db() as conn:
        conn.execute("UPDATE clips SET transcript_json = ? WHERE id = ?", (text, clip_id))
        conn.commit()


def transcribe_clip(clip_id: str):
    """Transcribe a clip's audio to text with local faster-whisper. Stores the
    text on the clip (transcript_json) and writes a .txt next to the exported
    file so the script lives in the clip folder. Runs in a thread."""
    with with_db() as conn:
        clip = row_to_dict(conn.execute(
            "SELECT id, export_file, raw_file FROM clips WHERE id = ?", (clip_id,)).fetchone())
    if not clip:
        return
    src = clip.get("export_file") or clip.get("raw_file")
    if not src or not Path(src).exists():
        _set_transcript(clip_id, "[no audio file to transcribe — export the clip first]")
        return
    try:
        import cc_glossary as glossary
        hotwords = glossary.build_whisper_hotwords()
    except Exception:
        glossary = None
        hotwords = ""
    try:
        with _transcribe_lock, cc_work.work("Clip transcript", clip_id):
            model = _get_whisper()
            try:
                segments, _ = model.transcribe(src, language="en", hotwords=hotwords or None)
            except TypeError:
                segments, _ = model.transcribe(src, language="en")
            text = " ".join(s.text.strip() for s in segments).strip() or "[no speech detected]"
    except Exception as e:                                # noqa: BLE001
        log.error("Transcribe failed for %s: %s", clip_id, e)
        _set_transcript(clip_id, f"[transcription failed: {str(e)[:140]}]")
        return
    if glossary is not None and text and not text.startswith("["):
        try:
            text = glossary.apply_glossary_to_text(text)
        except Exception:
            pass
    _set_transcript(clip_id, text)
    exp = clip.get("export_file")
    if exp:
        try:
            Path(exp).with_suffix(".txt").write_text(text)
        except OSError as e:
            log.warning("Couldn't write transcript .txt for %s: %s", clip_id, e)
    log.info("Transcribed clip %s (%d chars)", clip_id, len(text))


def export_clip(clip_id: str):
    """Re-encode a clip's raw download to CFR MP4 in the output folder.
    No trim (full raw range), no captions, no vertical crop — just DaVinci-ready CFR."""
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute(
            "SELECT id, session_id, note, raw_file, window_seconds "
            "FROM clips WHERE id = ?", (clip_id,)
        ).fetchone())
        if not clip or not clip["raw_file"]:
            if clip:
                conn.execute(
                    "UPDATE clips SET status = 'error', error_text = 'No raw file for export' WHERE id = ?",
                    (clip_id,)
                )
                conn.commit()
            return

        from_youtube = _session_has_youtube_source(conn, clip["session_id"])
        raw_ok, raw_bad = _validate_session_clip(clip["raw_file"], from_youtube)
        if not raw_ok and not _raw_is_redownloadable_stub(clip["raw_file"], raw_bad, from_youtube):
            log.warning("Export aborted: raw clip %s could not be verified (%s); file kept", clip_id, raw_bad)
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (f"Could not verify the raw clip ({raw_bad}). The file was kept — click Retry.", clip_id)
            )
            conn.commit()
            return
        if not raw_ok:
            log.warning("Export aborted: raw clip %s is invalid (%s)", clip_id, raw_bad)
            try:
                Path(clip["raw_file"]).unlink(missing_ok=True)
            except OSError:
                pass
            conn.execute(
                "UPDATE clips SET status = 'error', raw_file = '', error_text = ? WHERE id = ?",
                (
                    f"Raw clip was empty/corrupt ({raw_bad}) — click Retry to re-download from YouTube.",
                    clip_id,
                )
            )
            conn.commit()
            return

        conn.execute("UPDATE clips SET status = 'exporting' WHERE id = ?", (clip_id,))
        conn.commit()

        # Ordinal = this clip's position in the session's timeline, so files
        # sort in Finder the way they happened during the show.
        ordered = rows_to_list(conn.execute(
            "SELECT id FROM clips WHERE session_id = ? ORDER BY center_seconds, id",
            (clip["session_id"],)
        ).fetchall())
        ordinal = next((i + 1 for i, r in enumerate(ordered) if r["id"] == clip_id), 1)

        out_dir = get_session_output_dir(clip["session_id"])
        safe_note = sanitize_note(clip["note"] or "clip")[:60]
        # NN_note_raw.mp4 — numbered, clean note, "raw" marks the unedited cut.
        output_path = _claim_export_path(conn, clip_id, out_dir / f"{ordinal:02d}_{safe_note}_raw.mp4")

        cmd = [
            "ffmpeg", "-y",
            "-i", clip["raw_file"],
            # CRF 17: this export is a second encode generation (raw clip is
            # already compressed) and feeds DaVinci -> OpusClip -> YouTube,
            # each adding its own generation. Keep this one near-transparent.
            "-c:v", "libx264", "-preset", "fast", "-crf", "17",
            "-r", "30",
            "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart",
            str(output_path),
        ]

        with _export_lock, cc_work.work("Clip finished copy", clip_id):
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
            if result.returncode != 0:
                cc_work.failed()

        if result.returncode == 0:
            exp_ok, exp_bad = _validate_session_clip(output_path, from_youtube)
            if exp_ok:
                conn.execute(
                    "UPDATE clips SET status = 'exported', export_file = ?, error_text = '' WHERE id = ?",
                    (str(output_path), clip_id)
                )
            else:
                log.error("Export produced invalid output %s (%s)", output_path, exp_bad)
                try:
                    output_path.unlink(missing_ok=True)
                except OSError:
                    pass
                conn.execute(
                    "UPDATE clips SET status = 'error', export_file = '', error_text = ? WHERE id = ?",
                    (f"Export produced empty/invalid clip ({exp_bad}) — click Retry.", clip_id)
                )
        else:
            log.error("Export failed: %s", (result.stderr or "")[-500:])
            error_msg = _classify_download_error(result.stderr or "ffmpeg export failed")
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (f"Export failed — {error_msg}", clip_id)
            )
        conn.commit()
    except subprocess.TimeoutExpired:
        log.error("Export timed out for clip %s", clip_id)
        conn.execute(
            "UPDATE clips SET status = 'error', error_text = 'Export timed out (30 min) — Retry to try again' WHERE id = ?",
            (clip_id,)
        )
        conn.commit()
    except Exception as e:
        conn.execute(
            "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
            (f"Export failed: {str(e)[:400]}", clip_id)
        )
        conn.commit()
    finally:
        conn.close()


def _finish_clip(clip_id: str, session_id: str):
    """Auto-export a downloaded/extracted clip to CFR MP4, then — if it was
    the last one in the session — open the output folder in Finder.
    One click on Get Clips ends with files on disk, no further steps."""
    export_clip(clip_id)

    with with_db() as conn:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM clips WHERE session_id = ? "
            "AND status NOT IN ('exported', 'error')",
            (session_id,)
        ).fetchone()[0]
        if remaining > 0:
            return
        # Atomically claim the 'session finished' event so simultaneous
        # last-clip finishers don't open the folder twice.
        cur = conn.execute(
            "UPDATE sessions SET gather_phase = 'done' WHERE id = ? AND gather_phase != 'done'",
            (session_id,)
        )
        conn.commit()
        claimed = cur.rowcount > 0

    if claimed and not autocut_eng.is_auto_session(session_id):  # don't pop a folder up over whatever he's doing
        out_dir = get_session_output_dir(session_id)
        log.info("Session %s complete — opening %s", session_id, out_dir)
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(out_dir)])


# ---------- Retry ----------

def retry_clip(clip_id: str):
    """Re-attempt a failed clip: re-download if the raw file is gone, then
    auto-export. Re-arms the session-finished event so the folder opens
    again when the retry completes the set."""
    downloaded = False
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute(
            "SELECT id, session_id, raw_file, start_seconds, end_seconds, note "
            "FROM clips WHERE id = ?", (clip_id,)
        ).fetchone())
        if not clip:
            return

        conn.execute(
            "UPDATE sessions SET gather_phase = 'collecting' WHERE id = ?",
            (clip["session_id"],)
        )
        conn.commit()

        from_youtube = _session_has_youtube_source(conn, clip["session_id"])
        raw_valid, raw_bad = (
            _validate_session_clip(clip["raw_file"], from_youtube) if clip["raw_file"] else (False, "")
        )
        if not raw_valid and raw_bad and not _raw_is_redownloadable_stub(clip["raw_file"], raw_bad, from_youtube):
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (f"Could not verify the raw clip ({raw_bad}). The file was kept — click Retry.", clip_id)
            )
            conn.commit()
            return
        if raw_valid:
            conn.execute(
                "UPDATE clips SET status = 'ready', error_text = '' WHERE id = ?",
                (clip_id,)
            )
            conn.commit()
            downloaded = True
        else:
            if clip["raw_file"]:
                try:
                    Path(clip["raw_file"]).unlink(missing_ok=True)
                except OSError:
                    pass
            conn.execute(
                "UPDATE clips SET status = 'downloading', raw_file = '', error_text = '' WHERE id = ?",
                (clip_id,)
            )
            conn.commit()

            session = row_to_dict(conn.execute(
                "SELECT youtube_url FROM sessions WHERE id = ?",
                (clip["session_id"],)
            ).fetchone())
            if not session or not session["youtube_url"]:
                conn.execute(
                    "UPDATE clips SET status = 'error', error_text = 'No YouTube URL to re-download from' WHERE id = ?",
                    (clip_id,)
                )
                conn.commit()
                return

            session_dir = SESSIONS_DIR / clip["session_id"] / "raw"
            session_dir.mkdir(parents=True, exist_ok=True)

            safe_note = sanitize_note(clip["note"] or "clip")
            output_path = session_dir / f"{safe_note}_{clip_id[:6]}.mp4"
            try:
                output_path.unlink(missing_ok=True)
            except OSError:
                pass
            section_arg = f"*{seconds_to_hms(clip['start_seconds'])}-{seconds_to_hms(clip['end_seconds'])}"

            cmd = [
                *get_ytdlp_cmd(),
                "--download-sections", section_arg,
                "-f", YTDLP_HD_FORMAT,
                "--merge-output-format", "mp4",
                "-o", str(output_path),
                "--no-playlist",
                "--", session["youtube_url"],
            ]

            try:
                with _intake_sem:
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                if result.returncode == 0:
                    valid, bad_reason = _validate_clip_media(output_path)
                    if valid:
                        conn.execute(
                            "UPDATE clips SET status = 'ready', raw_file = ?, error_text = '' WHERE id = ?",
                            (str(output_path), clip_id)
                        )
                        conn.commit()
                        downloaded = True
                    else:
                        try:
                            output_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                        conn.execute(
                            "UPDATE clips SET status = 'error', raw_file = '', error_text = ? WHERE id = ?",
                            (
                                f"YouTube VOD not ready yet ({bad_reason}) — wait a few minutes and click Retry.",
                                clip_id,
                            )
                        )
                        conn.commit()
                else:
                    combined = (result.stdout or "") + (result.stderr or "")
                    conn.execute(
                        "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                        (_classify_download_error(combined), clip_id)
                    )
                    conn.commit()
            except (subprocess.TimeoutExpired, FileNotFoundError) as e:
                conn.execute(
                    "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                    (str(e)[:400], clip_id)
                )
                conn.commit()
    except Exception as e:
        try:
            conn.execute(
                "UPDATE clips SET status = 'error', error_text = ? WHERE id = ?",
                (f"Retry failed: {str(e)[:400]}", clip_id)
            )
            conn.commit()
        except Exception:
            pass
    finally:
        try:
            conn.close()
        except Exception:
            pass

    if downloaded and clip:
        _finish_clip(clip_id, clip["session_id"])

# ---------- SnipCut: AI-Assisted Rough Cut Pipeline ----------

def snipcut_probe(input_path: str) -> dict:
    """Probe video file for duration, fps, VFR status, resolution."""
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json",
           "-show_format", "-show_streams", input_path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr[:200]}")

    data = json.loads(result.stdout)
    video_stream = next((s for s in data.get("streams", []) if s["codec_type"] == "video"), None)
    if not video_stream:
        raise RuntimeError("No video stream found.")

    def parse_rate(rate_str):
        try:
            num, den = map(int, rate_str.split("/"))
            return num / den if den else 0
        except Exception:
            return 0

    r_fps = parse_rate(video_stream.get("r_frame_rate", "0/1"))
    avg_fps = parse_rate(video_stream.get("avg_frame_rate", "0/1"))
    is_vfr = abs(r_fps - avg_fps) > 1.0

    return {
        "duration": float(data.get("format", {}).get("duration", 0)),
        "fps": r_fps,
        "width": int(video_stream.get("width", 0)),
        "height": int(video_stream.get("height", 0)),
        "is_vfr": is_vfr,
        "size_mb": os.path.getsize(input_path) / (1024 * 1024),
    }


def snipcut_convert_cfr(input_path: str, output_path: str, job_id: str, target_fps: int = 30) -> tuple:
    """Convert to CFR or copy bit-for-bit if already CFR.
    Returns (output_path, actual_fps) — actual_fps is the source fps when copying,
    or target_fps when re-encoding."""
    info = snipcut_probe(input_path)
    duration_us = info["duration"] * 1_000_000

    if not info["is_vfr"]:
        # Already CFR — copy (zero quality loss). Output keeps source fps.
        _snipcut_update(job_id, cfr_progress=10.0)
        shutil.copy2(input_path, output_path)
        _snipcut_update(job_id, cfr_progress=100.0, cfr_output_path=output_path)
        return output_path, round(info["fps"])

    cmd = [
        "ffmpeg", "-i", input_path,
        "-vsync", "cfr", "-r", str(target_fps),
        "-c:v", "libx264", "-preset", "medium", "-crf", "16",
        "-c:a", "copy", "-movflags", "+faststart",
        "-progress", "pipe:1", "-y", output_path,
    ]
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace", universal_newlines=True)

    # Drain diagnostics and progress together so FFmpeg can always advance.
    from collections import deque
    recent = deque(maxlen=48)
    for line in process.stdout:
        recent.append(line[-512:])
        line = line.strip()
        if line.startswith("out_time_us="):
            try:
                current_us = int(line.split("=")[1])
                if duration_us > 0:
                    pct = min(98.0, (current_us / duration_us) * 100)
                    _snipcut_update(job_id, cfr_progress=pct)
            except (ValueError, ZeroDivisionError):
                pass
    process.stdout.close()
    process.wait()
    if process.returncode != 0:
        stderr = "".join(recent)
        if os.path.exists(output_path):
            os.remove(output_path)
        raise RuntimeError(f"FFmpeg CFR conversion failed: {stderr[-300:]}")

    _snipcut_update(job_id, cfr_progress=100.0, cfr_output_path=output_path)
    return output_path, target_fps


def _snipcut_checkpoint(candidate, source):
    """Do not promote an interrupted conversion or an older recording to done."""
    if not candidate:
        return None
    p = Path(candidate)
    try:
        if not p.is_file() or p.is_symlink() or p.stat().st_mtime_ns < Path(source).stat().st_mtime_ns:
            return None
        src = snipcut_probe(str(source))
        prior = snipcut_probe(str(p))
        if prior["is_vfr"] or prior["duration"] <= 0 or prior["fps"] <= 0:
            return None
        if abs(prior["duration"] - src["duration"]) > 0.5:
            return None
        if (prior["width"], prior["height"]) != (src["width"], src["height"]):
            return None
        return round(prior["fps"])
    except (OSError, RuntimeError, ValueError, KeyError):
        return None


@cc_work.timed("SnipCut")
def snipcut_process(job_id: str):
    """Probe and CFR-convert a video. Checkpoint-safe: if the CFR file
    already exists we skip re-conversion, useful for retries."""
    with with_db() as conn:
        job = row_to_dict(conn.execute(
            "SELECT * FROM snipcut_jobs WHERE id = ?", (job_id,)
        ).fetchone())

    if not job:
        return

    input_path = job["input_path"]
    cfr_output = str(Path(input_path).with_name(f"{Path(input_path).stem}_cfr{Path(input_path).suffix}"))

    try:
        # ── Probe (skip if we already have duration on file) ──
        if not (job["duration_seconds"] and job["duration_seconds"] > 0):
            _snipcut_update(job_id, status="probing")
            info = snipcut_probe(input_path)
            _snipcut_update(job_id, duration_seconds=info["duration"],
                            is_vfr=1 if info["is_vfr"] else 0,
                            width=info["width"], height=info["height"])
        else:
            log.info("SnipCut: resuming — probe data exists (%.0fs)", job["duration_seconds"])

        # Do not overwrite an unverified sibling. A fresh path preserves it for review.
        for candidate in dict.fromkeys((job.get("cfr_output_path"), cfr_output)):
            fps = _snipcut_checkpoint(candidate, input_path)
            if fps:
                _snipcut_update(job_id, cfr_output_path=candidate, cfr_progress=100.0, output_fps=fps)
                break
        else:
            if os.path.lexists(cfr_output):
                p = Path(cfr_output)
                cfr_output = str(p.with_name(f"{p.stem}_{uuid.uuid4().hex[:10]}{p.suffix}"))
            _snipcut_update(job_id, status="processing")
            cfr_output, output_fps = snipcut_convert_cfr(input_path, cfr_output, job_id)
            _snipcut_update(job_id, output_fps=output_fps)

        _snipcut_update(job_id, status="done")

    except Exception as e:
        cc_work.failed()
        _snipcut_update(job_id, status="error", error_text=str(e)[:400])


# ---------- Flask Routes ----------

def _find_ui_dist() -> Path | None:
    for base in [Path(__file__).resolve().parent, Path.cwd(), APP_DIR]:
        cand = base / "ui_dist"
        if (cand / "index.html").exists():
            return cand
    return None


@app.route("/")
def index():
    ui_dir = _find_ui_dist()
    if ui_dir and (ui_dir / "index.html").exists():
        resp = send_file(ui_dir / "index.html")
        resp.headers["Cache-Control"] = "no-store, max-age=0"
        return resp
    return legacy_index()


@app.route("/ui_assets/<path:filename>")
def ui_assets(filename):
    ui_dir = _find_ui_dist()
    if not ui_dir:
        return "Asset not found", 404
    target = (ui_dir / "ui_assets" / filename).resolve()
    if not target.is_relative_to((ui_dir / "ui_assets").resolve()) or not target.is_file():
        return "Asset not found", 404
    return send_file(target)


@app.route("/legacy")
def legacy_index():
    # Read from file on each request so HTML/JS/CSS changes are live without restart
    for candidate in [Path(__file__).resolve().parent / "index.html", Path.cwd() / "index.html", APP_DIR / "index.html"]:
        if candidate.exists():
            return candidate.read_text()
    return "index.html not found", 404

@app.route("/api/changelog")
def api_changelog():
    return jsonify(cc_changelog.as_json())

@app.route("/api/check")
def api_check():
    missing = check_system_deps()
    return jsonify({"ok": len(missing) == 0, "missing": missing})

# -- Config --

def _public_settings(config):
    public = {}
    configured = {}
    for key, value in config.items():
        if key == "api_key" or key.endswith("_api_key"):
            configured[key] = bool(value)
        else:
            public[key] = value
    public["configured_keys"] = configured
    return public


def _update_secret(config, data, key):
    # A blank draft never erases a saved key. Clearing is explicit.
    value = (data.get(key) or "").strip()
    clear = data.get("clear_keys")
    if value:
        config[key] = value
    elif isinstance(clear, list) and key in clear:
        config[key] = ""


@config_transaction
def _dismiss_production_folder(resolved: str) -> None:
    cfg = load_config()
    dismissed = list(cfg.get("dismissed_production_folders") or [])
    if resolved not in dismissed:
        dismissed.append(resolved)
        cfg["dismissed_production_folders"] = dismissed[-500:]
        save_config(cfg)


@app.route("/api/config", methods=["GET"])
def api_get_config():
    config = load_config()
    config = _public_settings(config)
    config["title_reel_ready"] = title_reel.ready()
    config["subscribe_ready"] = subscribe.ready()
    config["default_content_tiers"] = get_default_content_tiers()
    config["default_motion_style"] = get_default_motion_style()
    config["motion_presets"] = list_all_motion_presets(config)
    return jsonify(config)

@app.route("/api/config", methods=["PUT"])
@config_transaction
def api_update_config():
    config = load_config()
    data = request.json
    for key in ["default_clip_window", "output_dir"]:
        if key in data:
            config[key] = data[key]
    if "youtube_cookies_browser" in data:
        b = (data["youtube_cookies_browser"] or "").strip().lower()
        config["youtube_cookies_browser"] = b if b in _COOKIE_BROWSERS else ""
    if "download_batch_size" in data:
        try:
            config["download_batch_size"] = max(1, min(20, int(data["download_batch_size"])))
        except (TypeError, ValueError):
            pass
    if "whisper_model" in data:
        m = (data["whisper_model"] or "").strip().lower()
        if m in ("tiny", "base", "small", "medium"):
            config["whisper_model"] = m
    if "whisperx_word_align" in data:
        val = data["whisperx_word_align"]
        if isinstance(val, bool):
            config["whisperx_word_align"] = val
        elif isinstance(val, str):
            config["whisperx_word_align"] = val.strip().lower() not in ("0", "false", "off", "no")
        else:
            config["whisperx_word_align"] = bool(val)
    if data.get("title_style") in ("reel", "file"):
        config["title_style"] = data["title_style"]
    if isinstance(data.get("subscribe_page"), bool):
        config["subscribe_page"] = data["subscribe_page"]
    for key, most in (("subscribe_count", 12), ("subscribe_about", 400)):
        if isinstance(data.get(key), str):
            config[key] = data[key].strip()[:most]
    if "title_card_path" in data:
        raw_tc = (data["title_card_path"] or "").strip()
        if raw_tc:
            config["title_card_path"] = str(Path(raw_tc).expanduser())
        else:
            config["title_card_path"] = ""
    if "title_card_duration" in data:
        try:
            config["title_card_duration"] = round(max(1.0, min(30.0, float(data["title_card_duration"]))), 2)
        except (TypeError, ValueError):
            pass
    if "title_card_gap_sec" in data:
        try:
            config["title_card_gap_sec"] = round(max(0.0, min(5.0, float(data["title_card_gap_sec"]))), 2)
        except (TypeError, ValueError):
            pass
    if "title_card_phrases" in data:
        phrases = (data["title_card_phrases"] or "").strip()
        config["title_card_phrases"] = phrases
    if "llm_editor_provider" in data:
        prov = (data["llm_editor_provider"] or "off").strip().lower()
        if prov in ("off", "agy", "gemini", "openai", "anthropic", "mlx"):
            config["llm_editor_provider"] = prov
    _update_secret(config, data, "llm_editor_api_key")
    if "llm_editor_model" in data:
        config["llm_editor_model"] = (data["llm_editor_model"] or "").strip()
    if "motion_director_provider" in data:
        mp = (data["motion_director_provider"] or "gemini").strip().lower()
        if mp in ("gemini", "openai", "anthropic"):
            config["motion_director_provider"] = mp
    _update_secret(config, data, "motion_director_api_key")
    if "motion_director_model" in data:
        config["motion_director_model"] = (data["motion_director_model"] or "").strip()
    for key in ("motion_director_v2_model", "motion_review_model"):
        if key in data:
            config[key] = str(data[key] or "").strip()
    if data.get("motion_director_version") in ("v1", "v2"):
        config["motion_director_version"] = data["motion_director_version"]
    if data.get("motion_look") in ("clean", "classic"):
        config["motion_look"] = data["motion_look"]
    for key in ("check_graphics", "check_labels", "real_figures", "both_color_looks", "even_loudness"):
        if isinstance(data.get(key), bool):
            config[key] = data[key]
    if "motion_density" in data:
        md = (data["motion_density"] or "high").strip().lower()
        if md in ("high", "balanced", "hook_only"):
            config["motion_density"] = md
    if "motion_music_mode" in data:
        mm = (data["motion_music_mode"] or "off").strip().lower()
        if mm in ("off", "hook_only", "full"):
            config["motion_music_mode"] = mm
    if "motion_music_track" in data:
        config["motion_music_track"] = (data["motion_music_track"] or "").strip()
    for tl_field in (
        "title_lab_gemini_api_key",
        "title_lab_anthropic_api_key",
        "title_lab_openai_api_key",
        "title_lab_gemini_model",
        "title_lab_claude_model",
        "title_lab_openai_model",
    ):
        if tl_field.endswith("_api_key"):
            _update_secret(config, data, tl_field)
        elif tl_field in data:
            config[tl_field] = (data[tl_field] or "").strip()
    if "content_tiers" in data:
        config["content_tiers"] = normalize_content_tiers(data["content_tiers"])
    if "motion_style" in data:
        config["motion_style"] = normalize_motion_style(data["motion_style"])
    if "motion_template_rules" in data:
        config["motion_template_rules"] = normalize_motion_template_rules(data["motion_template_rules"])
    if "motion_custom_presets" in data:
        config["motion_custom_presets"] = normalize_custom_motion_presets(data["motion_custom_presets"])
    save_config(config)
    resp_cfg = _public_settings(config)
    resp_cfg["title_reel_ready"] = title_reel.ready()
    resp_cfg["subscribe_ready"] = subscribe.ready()
    resp_cfg["default_content_tiers"] = get_default_content_tiers()
    resp_cfg["default_motion_style"] = get_default_motion_style()
    resp_cfg["motion_presets"] = list_all_motion_presets(config)
    return jsonify({"ok": True, "config": resp_cfg})


@app.route("/api/motion/studio", methods=["GET"])
def api_motion_studio_get():
    """Return full Motion Graphic Studio catalog, active style tokens, presets, and template governance rules."""
    cfg = load_config()
    rules = normalize_motion_template_rules(cfg.get("motion_template_rules"))
    style = normalize_motion_style(cfg.get("motion_style"))
    return jsonify({
        "ok": True,
        "categories": mot.TEMPLATE_CATEGORIES,
        "templates": mot.get_template_catalog(rules),
        "style": style,
        "default_style": get_default_motion_style(),
        "template_rules": rules,
        "presets": list_all_motion_presets(cfg),
        "custom_presets": normalize_custom_motion_presets(cfg.get("motion_custom_presets")),
        "font_pairings": MOTION_FONT_PAIRINGS,
        "spring_presets": MOTION_SPRING_PRESETS,
        "look": cfg.get("motion_look") or "clean",
        "engine_ready": mot.find_motion_engine_dir() is not None,
    })


@app.route("/api/motion/studio", methods=["PUT"])
@config_transaction
def api_motion_studio_put():
    """Persist Motion Graphic Studio style tokens, custom presets, and template governance rules."""
    data = request.json or {}
    cfg = load_config()
    if data.get("reset_defaults"):
        cfg["motion_style"] = get_default_motion_style()
        if data.get("reset_rules"):
            cfg["motion_template_rules"] = {}
    else:
        if "style" in data:
            cfg["motion_style"] = normalize_motion_style(data["style"])
        if "template_rules" in data:
            cfg["motion_template_rules"] = normalize_motion_template_rules(data["template_rules"])
        if "custom_presets" in data:
            cfg["motion_custom_presets"] = normalize_custom_motion_presets(data["custom_presets"])
    save_config(cfg)
    rules = cfg["motion_template_rules"]
    return jsonify({
        "ok": True,
        "categories": mot.TEMPLATE_CATEGORIES,
        "templates": mot.get_template_catalog(rules),
        "style": cfg["motion_style"],
        "default_style": get_default_motion_style(),
        "template_rules": rules,
        "presets": list_all_motion_presets(cfg),
        "custom_presets": cfg["motion_custom_presets"],
        "font_pairings": MOTION_FONT_PAIRINGS,
        "spring_presets": MOTION_SPRING_PRESETS,
    })


# ---------- Universal Async Background Task Runner (Prevents WKWebView 60s Timeouts) ----------

_bg_tasks: dict[str, dict] = {}
_bg_tasks_lock = threading.Lock()


# How long each kind took is kept under these names; the rest go by their kind.
BG_NAMES = {"motion_director": "Graphics plan", "motion_left_out": "Adding a left-out graphic", "short_x_post": "X post"}


def _start_bg_task(kind: str, init_message: str, worker_fn):
    """Run any heavy render or LLM call in a daemon thread and return a pollable `task_id` immediately."""
    tid = f"bg_{uuid.uuid4().hex[:10]}"
    with _bg_tasks_lock:
        _bg_tasks[tid] = {
            "task_id": tid,
            "kind": kind,
            "status": "running",
            "message": init_message,
            "started_at": time.time(),
            "result": None,
            "error": "",
        }
        # Cap in-memory task dict at 120 most recent entries
        if len(_bg_tasks) > 120:
            # Never evict a running task: its poller would get a 404 and lose the result.
            finished = [kv for kv in _bg_tasks.items() if kv[1].get("status") != "running"]
            oldest = sorted(finished, key=lambda kv: kv[1].get("started_at", 0))[:30]
            for k, _ in oldest:
                _bg_tasks.pop(k, None)

    def _run():
        try:
            with cc_work.work(BG_NAMES.get(kind) or kind.replace("_", " ").capitalize()):
                res = worker_fn(tid)
            with _bg_tasks_lock:
                t = _bg_tasks.get(tid)
                if t is not None:
                    t["status"] = "done"
                    t["result"] = res
                    t["message"] = (res.get("message") if isinstance(res, dict) else None) or "Done"
        except Exception as e:
            log.warning("Background task %s (%s) failed: %s", tid, kind, e)
            with _bg_tasks_lock:
                t = _bg_tasks.get(tid)
                if t is not None:
                    t["status"] = "error"
                    t["error"] = str(e)[:320]
                    t["message"] = f"Failed: {str(e)[:120]}"

    threading.Thread(target=_run, daemon=True, name=f"bg-{kind}-{tid[-6:]}").start()
    return jsonify({"ok": True, "async": True, "task_id": tid, "status": "running", "message": init_message})


@app.route("/api/bg-tasks/<task_id>", methods=["GET"])
def api_bg_task_status(task_id):
    with _bg_tasks_lock:
        t = dict(_bg_tasks.get(task_id) or {})
    if not t:
        return jsonify({"error": "Background task not found"}), 404
    t["elapsed_sec"] = round(time.time() - float(t.get("started_at") or time.time()), 1)
    return jsonify({"ok": True, **t})


# ---------- Verified Brand Logo Overrides & System Storage / DB Backup ----------

@app.route("/api/motion/logos", methods=["GET"])
def api_motion_logos_list():
    return jsonify({
        "ok": True,
        "logos": mot.list_custom_logos(),
        "custom_logos_dir": str(mot.CUSTOM_LOGOS_DIR),
    })


@app.route("/api/motion/logos", methods=["POST"])
def api_motion_logos_upload():
    """Pin a verified brand logo PNG/JPG/WebP for any ticker (overrides Parqet across Shorts, Motion & Thumbnails)."""
    ticker = ""
    raw = b""
    if request.files and "file" in request.files:
        f = request.files["file"]
        ticker = str(request.form.get("ticker") or Path(f.filename or "").stem).strip()
        raw = f.read()
    else:
        data = request.get_json(silent=True) or {}
        ticker = str(data.get("ticker") or "").strip()
        b64 = str(data.get("image_base64") or "").strip()
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        if b64:
            import base64
            raw = base64.b64decode(b64)
    try:
        item = mot.save_custom_logo(cc_logos.symbol(ticker), raw)
        return jsonify({"ok": True, "logo": item, "logos": mot.list_custom_logos()})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/motion/logos/for", methods=["POST"])
def api_motion_logos_for():
    """The logos a graphic would show, for the live preview."""
    data = request.get_json(silent=True) or {}
    props = data.get("props")
    return jsonify({"ok": True, "logos": cc_logos.for_props(props) if isinstance(props, dict) else None})


@app.route("/api/motion/logos/<ticker>", methods=["DELETE"])
def api_motion_logos_delete(ticker):
    mot.delete_custom_logo(ticker)
    return jsonify({"ok": True, "logos": mot.list_custom_logos()})


@app.route("/api/motion/logos/file/<ticker>", methods=["GET"])
def api_motion_logos_file(ticker):
    sym = re.sub(r"[^A-Za-z0-9.\-]", "", (ticker or "").strip().upper().lstrip("$"))
    p = mot._find_custom_ticker_logo(sym)
    if not p:
        return jsonify({"error": "Custom logo not found"}), 404
    return send_file(p, mimetype="image/png", conditional=True)


def _dir_size_info(path: Path) -> dict:
    total = 0
    files = 0
    if path.is_dir():
        for root, _, fnames in os.walk(path):
            for fn in fnames:
                fp = Path(root) / fn
                try:
                    total += fp.stat().st_size
                    files += 1
                except OSError:
                    pass
    return {"path": str(path), "files": files, "size_mb": round(total / (1024 * 1024), 1), "size_bytes": total}


@app.route("/api/system/storage", methods=["GET"])
def api_system_storage():
    """Inspect ClipCutter disk usage across outputs, internal caches, and rolling SQLite backups."""
    import cc_db as db_mod

    buckets = [
        {"id": "shorts_cache", "label": "Shorts working files", "cleanable": True, **_dir_size_info(APP_DIR / "shorts_cache")},
        {"id": "custom_motion_cache", "label": "Graphics working files", "cleanable": True, **_dir_size_info(APP_DIR / "custom_motion_cache")},
        {"id": "roughcut_cache", "label": "Rough cuts and their graphics", "cleanable": False, **_dir_size_info(APP_DIR / "roughcut")},
        {"id": "shorts_out", "label": "Finished Shorts", "cleanable": False, **_dir_size_info(Path.home() / "ClipCutter_Shorts")},
        {"id": "motion_out", "label": "Saved graphics", "cleanable": False, **_dir_size_info(CUSTOM_MOTION_OUT_DIR)},
        {"id": "thumb_gens", "label": "Thumbnails", "cleanable": False, **_dir_size_info(APP_DIR / "thumbnail_studio" / "generations")},
    ]
    total_mb = round(sum(b["size_bytes"] for b in buckets) / (1024 * 1024), 1)
    cleanable_mb = round(sum(b["size_bytes"] for b in buckets if b["cleanable"]) / (1024 * 1024), 1)
    return jsonify({
        "ok": True,
        "buckets": buckets,
        "total_mb": total_mb,
        "cleanable_mb": cleanable_mb,
        "backups": db_mod.list_db_backups(),
        "db_path": str(DB_PATH),
    })


@app.route("/api/system/storage/clean", methods=["POST"])
def api_system_storage_clean():
    """Safely prune temporary render caches (NEVER touches raw footage, exported MP4s, or SQLite DB)."""
    freed = 0
    with with_db() as conn:
        rendering = {r["id"] for r in conn.execute("SELECT id FROM short_jobs WHERE status = 'rendering'").fetchall()}
    with _bg_tasks_lock:
        busy = any(t.get("status") == "running" for t in _bg_tasks.values())
    if rendering or busy:
        return jsonify({"error": "A render or export is still running — clear caches once it finishes."}), 409
    # 1. Prune shorts_cache keeping the 3 most recently used Short work dirs (preserves clip_align_* transcripts!)
    sc_dir = APP_DIR / "shorts_cache"
    if sc_dir.is_dir():
        sh_dirs = sorted([d for d in sc_dir.iterdir() if d.is_dir() and d.name.startswith("sh_")], key=lambda d: d.stat().st_mtime, reverse=True)
        for old_d in sh_dirs[3:]:
            freed += _dir_size_info(old_d)["size_bytes"]
            shutil.rmtree(old_d, ignore_errors=True)
    # 2. Clear custom_motion_cache (finished copies live permanently in ~/ClipCutter_Motion/)
    cm_cache = APP_DIR / "custom_motion_cache"
    if cm_cache.is_dir():
        freed += _dir_size_info(cm_cache)["size_bytes"]
        shutil.rmtree(cm_cache, ignore_errors=True)
    # 3. Clear faceless style ref cache
    fl_cache = APP_DIR / "thumbnail_studio" / "_faceless_refs"
    if fl_cache.is_dir():
        freed += _dir_size_info(fl_cache)["size_bytes"]
        shutil.rmtree(fl_cache, ignore_errors=True)

    return jsonify({
        "ok": True,
        "freed_mb": round(freed / (1024 * 1024), 1),
        "message": f"Cleared {round(freed / (1024 * 1024), 1)} MB of temporary caches (all exports & raw footage untouched)",
    })


def _tidy_busy(kind: str, item_id: str) -> bool:
    """Something is still using these files."""
    with _bg_tasks_lock:
        if any(t.get("status") == "running" for t in _bg_tasks.values()):
            return True
    if kind == "video":
        return bool((_motion_render_state.get(item_id) or {}).get("running"))
    if kind == "short":
        with shorts_eng._CACHE_USERS_LOCK:
            return item_id in shorts_eng._CACHE_USERS
    return False


tidy = tidy_eng.Tidier(trash=lambda p: _trash_file(p), restore=lambda a, b: _restore_from_trash(a, b), busy=_tidy_busy)


@app.route("/api/system/tidy", methods=["GET", "POST"])
def api_system_tidy():
    """Working files of published work: list them, move the ones he picked to the Trash, or switch this off."""
    data = (request.get_json(silent=True) or {}) if request.method == "POST" else {}
    moved = 0
    if "on" in data:
        tidy_eng.set_on(bool(data["on"]))
    if data.get("items"):
        moved = tidy.move([(str(i.get("kind")), str(i.get("id"))) for i in data["items"] if isinstance(i, dict)])
    return jsonify({"ok": True, "on": tidy_eng.is_on(), "wait_days": tidy_eng.WAIT_DAYS, "moved_bytes": moved, "items": tidy.ready()})


@app.route("/api/system/db-backup", methods=["POST"])
def api_system_db_backup():
    """Trigger an immediate online SQLite database backup snapshot."""
    import cc_db as db_mod

    p = db_mod.backup_db_if_needed(keep_days=7, force=True)
    return jsonify({
        "ok": True,
        "backup_path": str(p) if p else "",
        "backups": db_mod.list_db_backups(),
        "message": f"Saved SQLite backup: {p.name}" if p else "Backup skipped (temp DB)",
    })


# ---------- Standalone Custom Motion Graphics Builder (Motion Studio Tab 3) ----------

CUSTOM_MOTION_OUT_DIR = Path.home() / "ClipCutter_Motion"
CUSTOM_MOTION_HISTORY_FILE = APP_DIR / "custom_motion_history.json"


def _load_custom_motion_history() -> list[dict]:
    try:
        if CUSTOM_MOTION_HISTORY_FILE.is_file():
            raw = json.loads(CUSTOM_MOTION_HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return raw[:60]
    except Exception:
        pass
    return []


def _save_custom_motion_history(items: list[dict]) -> None:
    tmp_path = None
    try:
        CUSTOM_MOTION_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = CUSTOM_MOTION_HISTORY_FILE.with_name(f".{CUSTOM_MOTION_HISTORY_FILE.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp_path.write_text(json.dumps(items[:60], indent=2), encoding="utf-8")
        os.replace(tmp_path, CUSTOM_MOTION_HISTORY_FILE)
    except Exception as e:
        log.warning("Could not save custom motion history: %s", e)
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


@app.route("/api/motion/fetch-ticker", methods=["POST"])
def api_motion_fetch_ticker():
    """Fetch live Yahoo Finance price history + logo for any stock/ETF ticker (for Custom Motion Builder)."""
    data = request.json or {}
    raw_tk = str(data.get("ticker") or "").strip().upper().lstrip("$")
    tk = re.sub(r"[^A-Za-z0-9.\-^]", "", raw_tk)
    if not tk:
        return jsonify({"error": "Enter a ticker symbol (e.g. TSLA, NVDA, DXYZ, SPCX)"}), 400
    tf = mot.normalize_timeframe(str(data.get("timeframe") or "1Y"))
    try:
        yf = mot.fetch_ticker_history(tk, timeframe=tf)
    except Exception as e:
        yf = None
        log.warning("Ticker fetch error for %s (%s): %s", tk, tf, e)
    if not yf or not yf.get("pricePoints"):
        return jsonify({
            "ok": False,
            "error": (
                f"No public Yahoo Finance quote found for '{tk}'. "
                "If this is a private company (like SpaceX), switch to Custom / Private Data Points mode below!"
            ),
        }), 404

    logo_p = ""
    logo_data_uri = ""
    try:
        logo_p = mot.fetch_ticker_logo(tk) or ""
        if logo_p and os.path.isfile(logo_p):
            import base64
            ext = Path(logo_p).suffix.lower().lstrip(".") or "png"
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            b64 = base64.b64encode(Path(logo_p).read_bytes()).decode("ascii")
            logo_data_uri = f"data:{mime};base64,{b64}"
    except Exception:
        pass

    pts = yf.get("pricePoints") or []
    start_px = float(pts[0]) if pts else 0.0
    end_px = float(yf.get("latestPrice") or (pts[-1] if pts else 0.0))
    chg_pct = ((end_px - start_px) / start_px * 100.0) if start_px > 0 else 0.0

    return jsonify({
        "ok": True,
        "ticker": tk,
        "companyName": yf.get("companyName") or tk,
        "exchange": mot.normalize_exchange_name(str(yf.get("exchange") or "")),
        "timeframe": yf.get("timeframe") or tf,
        "pricePoints": pts,
        "dateLabels": yf.get("dateLabels") or [],
        "latestPrice": round(end_px, 2),
        "changePct": round(chg_pct, 2),
        "logoPath": logo_p,
        "logoDataUri": logo_data_uri,
    })


@app.route("/api/receipts", methods=["GET"])
def api_receipts_search():
    """Past lines about a stock, for the receipt graphic."""
    ticker = str(request.args.get("ticker") or "").strip().lstrip("$")
    if not ticker:
        return jsonify({"error": "Type a ticker first"}), 400
    return jsonify({"ok": True, "lines": receipts.search(ticker, str(request.args.get("words") or ""))})


@app.route("/api/receipts/use", methods=["POST"])
def api_receipts_use():
    data = request.get_json(silent=True) or {}
    try:
        return jsonify({"ok": True, **receipts.use(data.get("ticker"), str(data.get("job_id") or ""), data.get("uid"), str(data.get("video") or ""))})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/receipts/prices", methods=["POST"])
def api_receipts_prices():
    data = request.get_json(silent=True) or {}
    day = str(data.get("date") or "")
    prices = receipts.since(data.get("ticker"), day) if re.fullmatch(r"\d{4}-\d\d-\d\d", day) else None
    if not prices:
        return jsonify({"error": "No prices were found for that ticker since that day"}), 404
    return jsonify({"ok": True, **prices})


@app.route("/api/receipts/clip/<name>", methods=["GET"])
def api_receipts_clip(name):
    p = receipts.CLIPS / Path(name).name
    if not re.fullmatch(r"clip_[0-9a-f]{12}\.mp4", p.name) or not p.is_file():
        return jsonify({"error": "File not found"}), 404
    return send_file(str(p), mimetype="video/mp4", conditional=True)


@app.route("/api/motion/custom/ai-fill", methods=["POST"])
def api_motion_custom_ai_fill():
    """Turn a 1-sentence plain-English brief into populated props for any of the 31 motion templates."""
    data = request.json or {}
    brief = str(data.get("prompt") or "").strip()
    tpl_id = str(data.get("template") or "").strip()
    if not brief:
        return jsonify({"error": "Enter a short description of the graphic you want"}), 400

    if tpl_id == "call_receipt":
        return jsonify({"error": "A receipt has to be something you really said. Search your past videos for it."}), 400

    rules = normalize_motion_template_rules(load_config().get("motion_template_rules"))
    catalog = [t for t in mot.get_template_catalog(rules) if t["id"] != "call_receipt"]
    by_id = {t["id"]: t for t in catalog}
    chosen = by_id.get(tpl_id) if tpl_id in by_id else None

    if chosen:
        sample_json = json.dumps(chosen.get("sample_props") or {}, indent=2)
        prompt_txt = (
            f"You are the Motion Graphics Director for 'Fundamentals of Investing' (@FunOfInvesting).\n"
            f"Current year is 2026.\n"
            f"Populate valid JSON props for the template `{chosen['id']}` ({chosen['label']}) matching this request:\n"
            f"REQUEST: {brief}\n\n"
            f"SAMPLE PROPS SHAPE (keep exact key names and types; keep text punchy and concise):\n{sample_json}\n\n"
            f"Return ONLY valid JSON: {{\"template\": \"{chosen['id']}\", \"label\": \"Short 3-5 word title\", \"duration_sec\": {chosen.get('default_duration_sec', 6.5)}, \"props\": {{...}}}}"
        )
    else:
        tpl_list = "\n".join(f"- {t['id']}: {t['label']} — {t['when_ai_uses']}" for t in catalog)
        prompt_txt = (
            f"You are the Motion Graphics Director for 'Fundamentals of Investing' (@FunOfInvesting).\n"
            f"Current year is 2026.\n"
            f"Choose the single BEST template from the list below and populate its exact props for this request:\n"
            f"REQUEST: {brief}\n\nTEMPLATES:\n{tpl_list}\n\n"
            f"Return ONLY valid JSON: {{\"template\": \"<template_id>\", \"label\": \"Short 3-5 word title\", \"duration_sec\": 7.0, \"props\": {{...}}}}"
        )

    import cc_title_lab as tlab
    cfg = load_config()
    keys = tlab._get_provider_keys(cfg)
    result = None
    engine = ""
    attempts = []
    if keys.get("gemini"):
        attempts.append(("gemini", lambda: tlab._call_gemini_json(prompt_txt, keys["gemini"], cfg.get("title_lab_gemini_model") or "gemini-3.5-flash")))
    cbin = tlab._find_cli_bin("claude", [cfg.get("claude_bin") or ""])
    if cbin and tlab._is_claude_cli_logged_in(cbin):
        attempts.append(("claude_cli", lambda: tlab._call_claude_cli_json(prompt_txt, {"type": "object"}, cbin)))
    if keys.get("claude"):
        attempts.append(("claude_api", lambda: tlab._call_anthropic_api_json(prompt_txt, keys["claude"])))
    if keys.get("openai"):
        attempts.append(("openai_api", lambda: tlab._call_openai_api_json(prompt_txt, keys["openai"])))

    for _, fn in attempts:
        try:
            res, lbl = fn()
            if isinstance(res, dict) and isinstance(res.get("props"), dict):
                result = res
                engine = lbl
                break
        except Exception:
            continue

    if not result:
        return jsonify({"error": "No connected AI provider returned valid props — check API keys or edit fields directly."}), 502

    out_tpl = str(result.get("template") or (chosen["id"] if chosen else "stat_hero")).strip()
    if out_tpl not in by_id:
        out_tpl = chosen["id"] if chosen else "stat_hero"
    out_props = dict(result.get("props") or {})

    # Auto-enrich with live Yahoo prices if AI picked a stock chart for a public ticker!
    if out_tpl in ("stock_price_trace", "stock_drawdown_chart", "pip_chart_frame", "catalyst_chart") and out_props.get("ticker") and not out_props.get("pricePoints"):
        tk = re.sub(r"[^A-Za-z0-9.\-^]", "", str(out_props["ticker"]).upper())
        tf = mot.normalize_timeframe(str(out_props.get("timeframe") or "1Y"))
        try:
            yf = mot.fetch_ticker_history(tk, timeframe=tf)
            if yf and yf.get("pricePoints"):
                out_props["pricePoints"] = yf["pricePoints"]
                out_props["priceSource"] = "Yahoo Finance"
                if yf.get("currency"):
                    out_props["currency"] = yf["currency"]
                if yf.get("priceDates"):
                    out_props["priceDates"] = yf["priceDates"]
                if yf.get("dateLabels"):
                    out_props["dateLabels"] = yf["dateLabels"]
                if not out_props.get("companyName"):
                    out_props["companyName"] = yf.get("companyName") or tk
                out_props["exchange"] = mot.normalize_exchange_name(str(out_props.get("exchange") or yf.get("exchange") or ""))
        except Exception:
            pass

    return jsonify({
        "ok": True,
        "engine": engine,
        "template": out_tpl,
        "label": str(result.get("label") or by_id[out_tpl]["label"])[:72],
        "duration_sec": max(3.5, min(max(14.0, mot.max_seconds(out_tpl) if out_tpl in mot.TALK_ALONG else 0.0), float(result.get("duration_sec") or by_id[out_tpl].get("default_duration_sec") or 6.5))),
        "props": out_props,
    })


@app.route("/api/motion/custom/history", methods=["GET"])
def api_motion_custom_history():
    items = _load_custom_motion_history()
    cleaned = []
    for it in items:
        p = str(it.get("path") or "")
        it["exists"] = bool(p and os.path.isfile(p))
        cleaned.append(it)
    return jsonify({"ok": True, "items": cleaned, "out_dir": str(CUSTOM_MOTION_OUT_DIR)})


@app.route("/api/motion/custom/history/<item_id>", methods=["DELETE"])
def api_motion_custom_history_delete(item_id):
    items = [it for it in _load_custom_motion_history() if it.get("id") != item_id]
    _save_custom_motion_history(items)
    return jsonify({"ok": True})


@app.route("/api/motion/custom/file/<path:filename>", methods=["GET"])
def api_motion_custom_file(filename):
    safe = Path(filename).name
    p = CUSTOM_MOTION_OUT_DIR / safe
    if not p.is_file():
        return jsonify({"error": "File not found"}), 404
    mime = "video/quicktime" if p.suffix.lower() == ".mov" else "video/mp4"
    return send_file(str(p), mimetype=mime, conditional=True)


@app.route("/api/motion/custom/reveal", methods=["POST"])
def api_motion_custom_reveal():
    p = str((request.json or {}).get("path") or "").strip()
    if not p or not os.path.exists(p):
        p = str(CUSTOM_MOTION_OUT_DIR)
        CUSTOM_MOTION_OUT_DIR.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin":
        if os.path.isfile(p):
            subprocess.Popen(["open", "-R", p])
        else:
            subprocess.Popen(["open", p])
    return jsonify({"ok": True, "path": p})


def _run_custom_motion_render_sync(data: dict) -> dict:
    tpl = str(data.get("template") or "").strip()
    if tpl not in mot.VALID_TEMPLATES:
        raise ValueError(f"Unknown motion template: {tpl}")

    props = dict(data.get("props") or {})
    # Strip any huge client-side data URI logo before Remotion render (use local cached logoPath if available)
    props.pop("logoDataUri", None)
    if tpl in ("stock_price_trace", "stock_drawdown_chart", "pip_chart_frame", "catalyst_chart") and props.get("ticker"):
        tk = re.sub(r"[^A-Za-z0-9.\-^]", "", str(props["ticker"]).upper())
        props["ticker"] = tk
        if not props.get("logoPath"):
            try:
                lp = mot.fetch_ticker_logo(tk)
                if lp:
                    props["logoPath"] = lp
            except Exception:
                pass
        # If user didn't supply custom points yet, auto-fetch live Yahoo series
        if not props.get("pricePoints"):
            tf = mot.normalize_timeframe(str(props.get("timeframe") or "1Y"))
            yf = mot.fetch_ticker_history(tk, timeframe=tf)
            if yf and yf.get("pricePoints"):
                props["pricePoints"] = yf["pricePoints"]
                props["priceSource"] = "Yahoo Finance"
                if yf.get("currency"):
                    props["currency"] = yf["currency"]
                if yf.get("priceDates"):
                    props["priceDates"] = yf["priceDates"]
                if yf.get("dateLabels"):
                    props["dateLabels"] = yf["dateLabels"]
                if not props.get("companyName"):
                    props["companyName"] = yf.get("companyName") or tk
                props["exchange"] = mot.normalize_exchange_name(str(props.get("exchange") or yf.get("exchange") or ""))

    dur = max(3.0, min(mot.max_seconds(tpl), float(data.get("duration_sec") or 6.5)))
    label = str(data.get("label") or props.get("headline") or props.get("companyName") or props.get("ticker") or mot.TEMPLATE_LABELS.get(tpl, tpl)).strip()[:72]
    is_overlay = tpl in mot.OVERLAY_TEMPLATES
    cfg = load_config()
    preset_id = str(data.get("style_preset") or "active").strip()
    style = normalize_motion_style(cfg.get("motion_style"))
    if preset_id and preset_id != "active":
        for pr in list_all_motion_presets(cfg):
            if pr.get("id") == preset_id and isinstance(pr.get("style"), dict):
                style = normalize_motion_style(pr["style"])
                break

    cid = f"cm_{uuid.uuid4().hex[:8]}"
    cue = {
        "id": cid,
        "enabled": True,
        "template": tpl,
        "template_label": mot.TEMPLATE_LABELS.get(tpl, tpl),
        "transparent": is_overlay,
        "has_real_prices": bool(props.get("pricePoints")),
        "label": label,
        "start_sec": 0.0,
        "end_sec": round(dur, 2),
        "duration_sec": round(dur, 2),
        "props": props,
        "rendered_path": "",
        "render_hash": "",
        "status": "planned",
    }

    work_dir = APP_DIR / "custom_motion_cache"
    CUSTOM_MOTION_OUT_DIR.mkdir(parents=True, exist_ok=True)
    mot.apply_look([cue])
    t0 = time.time()
    out_cues = mot.render_motion_cues_batch([cue], work_dir, motion_style=style)

    res_cue = out_cues[0] if out_cues else cue
    src_rendered = str(res_cue.get("rendered_path") or "")
    if not src_rendered or not os.path.isfile(src_rendered):
        raise RuntimeError(res_cue.get("error") or "Render did not produce an output video")

    ext = Path(src_rendered).suffix.lower() or (".mov" if is_overlay else ".mp4")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", label).strip("_")[:40] or tpl
    out_name = f"{slug}_{tpl}{'-clean' if cue.get('look') else ''}_{cid[-6:]}{ext}"
    final_path = CUSTOM_MOTION_OUT_DIR / out_name
    shutil.copy2(src_rendered, final_path)

    size_mb = round(final_path.stat().st_size / (1024 * 1024), 2)
    elapsed = round(time.time() - t0, 1)
    item = {
        "id": cid,
        "template": tpl,
        "template_label": mot.TEMPLATE_LABELS.get(tpl, tpl),
        "transparent": bool(cue.get("transparent")),
        **{k: cue[k] for k in mot.LOOK_KEYS if cue.get(k)},
        "label": label,
        "duration_sec": round(dur, 2),
        "style_preset": preset_id,
        "props": props,
        "path": str(final_path),
        "filename": out_name,
        "media_url": f"/api/motion/custom/file/{out_name}",
        "size_mb": size_mb,
        "elapsed_sec": elapsed,
        "layout": res_cue.get("layout") or {},
        "created_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    hist = _load_custom_motion_history()
    hist.insert(0, item)
    _save_custom_motion_history(hist)

    if bool(data.get("reveal", False)) and sys.platform == "darwin" and not app.config.get("TESTING"):
        subprocess.Popen(["open", "-R", str(final_path)])

    return {"ok": True, "item": item, "message": f"Rendered {out_name} ({size_mb} MB in {elapsed}s)"}


@app.route("/api/motion/custom/render", methods=["POST"])
def api_motion_custom_render():
    """Render a standalone 1920x1080 custom motion graphic (.mp4 or Alpha .mov) ready for DaVinci Resolve.
    Supports `async: true` so cold Remotion bundles never hit WKWebView's 60s timeout."""
    data = request.json or {}
    if bool(data.get("async", False)):
        return _start_bg_task("custom_motion_render", "Rendering 1080p motion graphic locally…", lambda _tid: _run_custom_motion_render_sync(data))
    try:
        return jsonify(_run_custom_motion_render_sync(data))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        log.exception("Custom motion render failed")
        return jsonify({"error": f"Render failed: {str(e)[:220]}"}), 500


@app.route("/api/motion/custom/send-to-roughcut", methods=["POST"])
def api_motion_custom_send_to_roughcut():
    """Insert a rendered custom motion graphic directly onto V3 of any Rough Cut job at `start_sec`."""
    data = request.json or {}
    job_id = str(data.get("job_id") or "").strip()
    item_id = str(data.get("item_id") or "").strip()
    start_sec = max(0.0, float(data.get("start_sec") or 0.0))
    if not job_id or not item_id:
        return jsonify({"error": "Select a Rough Cut video and render your graphic first"}), 400

    hist = _load_custom_motion_history()
    item = next((it for it in hist if it.get("id") == item_id), None)
    if not item or not os.path.isfile(str(item.get("path") or "")):
        return jsonify({"error": "Rendered custom graphic file not found — render it first"}), 404

    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Rough Cut job not found"}), 404

    analysis = json.loads(job.get("analysis_json") or "{}")
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    motion_data = _load_job_motion(job, visuals_data, analysis_units=analysis.get("units"))
    cues = list(motion_data.get("cues") or [])

    job_motion_dir = APP_DIR / "roughcut" / job_id / "motion"
    job_motion_dir.mkdir(parents=True, exist_ok=True)
    src_p = Path(item["path"])

    dur = float(item.get("duration_sec") or 6.5)
    new_cue = {
        "id": f"m_{uuid.uuid4().hex[:8]}",
        "enabled": True,
        "user_custom": True,
        "template": item["template"],
        "template_label": item.get("template_label") or item["template"],
        "transparent": bool(item.get("transparent")),
        "has_real_prices": bool((item.get("props") or {}).get("pricePoints")),
        "label": item.get("label") or item["template"],
        "start_sec": round(start_sec, 2),
        "end_sec": round(start_sec + dur, 2),
        "duration_sec": round(dur, 2),
        "props": dict(item.get("props") or {}),
        "status": "rendered",
    }
    new_cue.update({k: item[k] for k in mot.LOOK_KEYS if item.get(k)})
    # Store the clip under the name the renderer expects, so a later batch render recognises it
    # as finished instead of rendering it again.
    style = resolve_motion_style(load_config(), motion_data.get("style_preset") or "")
    dst_p, cue_hash, _ = mot.expected_cue_output_path(new_cue, job_motion_dir, motion_style=style)
    if dst_p.suffix.lower() != src_p.suffix.lower():
        dst_p = job_motion_dir / src_p.name
    shutil.copy2(src_p, dst_p)
    new_cue["rendered_path"] = str(dst_p)
    new_cue["render_hash"] = cue_hash
    if (item.get("layout") or {}).get("notes"):
        new_cue["layout"] = {"for": cue_hash, "notes": item["layout"]["notes"]}
    cues.append(new_cue)
    cues.sort(key=lambda c: float(c.get("start_sec") or 0.0))
    motion_data["cues"] = cues
    _save_job_motion(job_id, motion_data)
    return jsonify({"ok": True, "cue": new_cue, "job_id": job_id, "video_filename": job.get("video_filename") or job_id})


def _update_roughcut_cue_sync(data: dict) -> dict:
    job_id = str(data.get("job_id") or "").strip()
    cue_id = str(data.get("cue_id") or "").strip()
    if not job_id or not cue_id:
        raise ValueError("Missing job_id or cue_id")

    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        raise FileNotFoundError("Rough Cut job not found")

    analysis = json.loads(job.get("analysis_json") or "{}")
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    motion_data = _load_job_motion(job, visuals_data, analysis_units=analysis.get("units"))
    cues = list(motion_data.get("cues") or [])
    target = next((c for c in cues if c.get("id") == cue_id), None)
    if not target:
        raise FileNotFoundError(f"Cue {cue_id} not found on this Rough Cut")

    tpl = str(data.get("template") or target.get("template") or "").strip()
    if tpl not in mot.VALID_TEMPLATES:
        raise ValueError(f"Unknown template: {tpl}")
    props = dict(data.get("props") or {})
    props.pop("logoDataUri", None)
    dur = max(3.0, min(mot.max_seconds(tpl), float(data.get("duration_sec") or target.get("duration_sec") or 6.5)))
    label = str(data.get("label") or target.get("label") or mot.TEMPLATE_LABELS.get(tpl, tpl)).strip()[:72]

    if tpl in ("stock_price_trace", "stock_drawdown_chart", "pip_chart_frame", "catalyst_chart") and props.get("ticker"):
        tk = re.sub(r"[^A-Za-z0-9.\-^]", "", str(props["ticker"]).upper())
        props["ticker"] = tk
        if not props.get("logoPath"):
            try:
                lp = mot.fetch_ticker_logo(tk)
                if lp:
                    props["logoPath"] = lp
            except Exception:
                pass
        if not props.get("pricePoints"):
            tf = mot.normalize_timeframe(str(props.get("timeframe") or "1Y"))
            yf = mot.fetch_ticker_history(tk, timeframe=tf)
            if yf and yf.get("pricePoints"):
                props["pricePoints"] = yf["pricePoints"]
                props["priceSource"] = "Yahoo Finance"
                if yf.get("currency"):
                    props["currency"] = yf["currency"]
                if yf.get("priceDates"):
                    props["priceDates"] = yf["priceDates"]
                if yf.get("dateLabels"):
                    props["dateLabels"] = yf["dateLabels"]

    before = {**target}
    start_s = float(target.get("start_sec") or 0.0)
    target.update({
        "enabled": True,
        "template": tpl,
        "template_label": mot.TEMPLATE_LABELS.get(tpl, tpl),
        "transparent": tpl in mot.OVERLAY_TEMPLATES,
        "has_real_prices": bool(props.get("pricePoints")),
        "label": label,
        "duration_sec": round(dur, 2),
        "end_sec": round(start_s + dur, 2),
        "props": props,
        "rendered_path": "",
        "render_hash": "",
        "status": "planned",
        "error": "",
    })

    job_motion_dir = APP_DIR / "roughcut" / job_id / "motion"
    job_motion_dir.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    style = normalize_motion_style(cfg.get("motion_style"))
    preset_id = str(data.get("style_preset") or motion_data.get("style_preset") or "active").strip()
    if preset_id and preset_id != "active":
        for pr in list_all_motion_presets(cfg):
            if pr.get("id") == preset_id and isinstance(pr.get("style"), dict):
                style = normalize_motion_style(pr["style"])
                break

    figures.fill([target], missing=True)  # he may have changed the ticker
    figures.own_title(target, before.get("props"))
    target.pop("own_words", None)
    target.pop("fact", None)  # he asked to see this one, so render it even if a claim is still unconfirmed
    mot.apply_look([target], {cue_id})
    speech_sync.sync([target], analysis.get("units") or [])
    mot.render_motion_cues_batch([target], job_motion_dir, only_cue_ids={cue_id}, motion_style=style)
    # The render takes seconds: replace only this cue in the *current* plan so edits made
    # meanwhile to other cues, music or density survive.
    with with_db() as conn:
        fresh_job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not fresh_job:
        raise FileNotFoundError("Rough Cut job was deleted during the render")
    motion_data = _load_job_motion(fresh_job, visuals_data, analysis_units=analysis.get("units"))
    fresh_cues = list(motion_data.get("cues") or [])
    if not any(c.get("id") == cue_id for c in fresh_cues):
        raise FileNotFoundError(f"Cue {cue_id} was removed during the render")
    motion_data["cues"] = [target if c.get("id") == cue_id else c for c in fresh_cues]
    factlock.approve_edits(before, target, motion_data.setdefault("fact_approvals", {}))
    _check_motion_facts(fresh_job, motion_data, analysis.get("units"))
    _save_job_motion(job_id, motion_data)
    return {
        "ok": True,
        "cue": target,
        "held": factlock.is_held(target),
        "job_id": job_id,
        "video_filename": job.get("video_filename") or job_id,
        "message": f"Updated & re-rendered '{label}' on {job.get('video_filename') or job_id}!"
        + (" It has something to check in Step 3." if factlock.is_held(target) else ""),
    }


@app.route("/api/motion/custom/update-roughcut-cue", methods=["POST"])
def api_motion_custom_update_roughcut_cue():
    """Update a single Rough Cut Step 3 motion cue from Custom Motion Builder & re-render just that clip (~6s)."""
    data = request.json or {}
    if bool(data.get("async", False)):
        return _start_bg_task(
            "update_rc_cue",
            "Updating & re-rendering single Rough Cut cue…",
            lambda _tid: _update_roughcut_cue_sync(data),
        )
    try:
        return jsonify(_update_roughcut_cue_sync(data))
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        log.exception("Update roughcut cue failed")
        return jsonify({"error": str(e)[:220]}), 500


@app.route("/api/clipboard", methods=["POST"])
def api_clipboard():
    """Copy text to the system clipboard from the backend. The app's webview
    clipboard API is unreliable (blocked outside a tight user gesture, or absent),
    so this is the robust fallback — macOS pbcopy, no extra dependencies."""
    text = (request.json or {}).get("text", "")
    if not isinstance(text, str) or not text:
        return jsonify({"error": "no text"}), 400
    try:
        if sys.platform == "darwin":
            p = subprocess.run(["pbcopy"], input=text.encode("utf-8"), timeout=5)
            if p.returncode == 0:
                return jsonify({"ok": True})
            return jsonify({"error": "pbcopy failed"}), 500
        return jsonify({"error": "unsupported platform"}), 500
    except Exception as e:                                # noqa: BLE001
        return jsonify({"error": str(e)[:140]}), 500

# -- Sessions --

def _build_clip_specs(clip_entries, merge_groups, offset, duration):
    """Turn clip taps into extraction specs.

    merge_groups (optional): a list of lists of show_entry ids the user
    confirmed should combine. Each group becomes one clip centered on the span
    of its taps, with their notes joined. Any tap not in a group stays its own
    clip. Without merge_groups every tap is its own clip (the original
    behavior). Non-destructive: only the extraction output changes, never the
    stored show_entries."""
    by_id = {e["id"]: e for e in clip_entries}
    groups, seen = [], set()
    for grp in (merge_groups or []):
        members = [by_id[i] for i in grp if i in by_id and i not in seen]
        if len(members) > 1:                       # a single id is not a merge
            groups.append(members)
            seen.update(e["id"] for e in members)
    for e in clip_entries:                          # uncovered taps -> own clip
        if e["id"] not in seen:
            groups.append([e])
    groups.sort(key=lambda cl: min(e["elapsed_seconds"] for e in cl))

    specs = []
    for cl in groups:
        secs = [e["elapsed_seconds"] for e in cl]
        notes = []
        for e in cl:
            n = (e["note"] or "").strip()
            if n and n not in notes:
                notes.append(n)
        # A merged clip spans the union: each tap keeps its ±half-window, so the
        # clip runs from (first tap - half) to (last tap + half). That means the
        # duration grows by the span between the outermost taps. A single tap
        # keeps the plain window.
        span = max(secs) - min(secs)
        clip_dur = duration + span if len(cl) > 1 else duration
        specs.append({"note": " / ".join(notes) or "clip",
                      "center": (min(secs) + max(secs)) // 2 + offset,
                      "duration": clip_dur})
    return specs


def _create_clip_session(url: str, local_file: str, clip_specs: list, title: str = "",
                         session_id: str = "", run_now: bool = True) -> str:
    """Create a session + clips and kick off workers (unless run_now is False). Returns session_id.
    clip_specs: [{note, center, duration}] — start/end derived from center±half.
    Source: local ffmpeg extraction when local_file is set, else yt-dlp from url.
    title names the output folder (YYYY-MM-DD_Title)."""
    session_id = session_id or uuid.uuid4().hex[:12]
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO sessions (id, youtube_url, video_title, gather_phase) VALUES (?, ?, ?, 'collecting')",
            (session_id, url or "", title or "")
        )
        clip_ids = []
        for spec in clip_specs:
            center = max(0, int(spec["center"]))
            duration = int(spec["duration"])
            half = duration // 2
            start = max(0, center - half)
            end = center + half
            clip_id = uuid.uuid4().hex[:10]
            conn.execute(
                """INSERT INTO clips (id, session_id, note, center_seconds, window_seconds,
                   start_seconds, end_seconds, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'queued')""",
                (clip_id, session_id, spec.get("note", ""), center, duration, start, end)
            )
            clip_ids.append(clip_id)
        conn.commit()
    finally:
        conn.close()

    for clip_id in clip_ids if run_now else ():
        if local_file:
            threading.Thread(target=extract_clip_local, args=(clip_id, local_file), daemon=True).start()
        else:
            threading.Thread(target=download_clip, args=(clip_id, url), daemon=True).start()
    return session_id


@app.route("/api/sessions", methods=["GET"])
def api_list_sessions():
    conn = get_db()
    try:
        rows = conn.execute("""
            SELECT s.*,
                   COUNT(c.id) AS clip_count,
                   SUM(CASE WHEN c.status = 'error' THEN 1 ELSE 0 END) AS error_count,
                   SUM(CASE WHEN c.status IN ('downloading','exporting') THEN 1 ELSE 0 END) AS active_count,
                   SUM(CASE WHEN c.status IN ('ready','exported') THEN 1 ELSE 0 END) AS done_count
            FROM sessions s
            LEFT JOIN clips c ON c.session_id = s.id
            GROUP BY s.id
            ORDER BY s.created_at DESC
        """).fetchall()
        # Fetch all clips for all sessions in one query (avoid N+1)
        all_clips = rows_to_list(conn.execute(
            """SELECT id, session_id, note, status, final_start, final_end,
                      window_seconds, export_file, generated_title, posted, rejected
               FROM clips ORDER BY center_seconds"""
        ).fetchall())

        # Group clips by session_id
        clips_by_session = {}
        for c in all_clips:
            sid = c["session_id"]
            if sid not in clips_by_session:
                clips_by_session[sid] = []
            # Compute trimmed duration
            if c["final_start"] is not None and c["final_end"] is not None:
                c["trimmed_duration"] = round(c["final_end"] - c["final_start"])
            else:
                c["trimmed_duration"] = None
            clips_by_session[sid].append(c)

        sessions = []
        for r in rows:
            s = dict(r)
            # Remove large stream_captions from listing response
            s.pop("stream_captions", None)
            phase = s.get("gather_phase", "")
            if phase == "scanning":
                s["overall_status"] = "scanning"
            elif phase in ("selecting", "no_captions"):
                s["overall_status"] = "ready to gather"
            elif s["done_count"] == s["clip_count"] and s["clip_count"] > 0:
                s["overall_status"] = "done"
            elif s["error_count"] > 0:
                s["overall_status"] = "error"
            elif s["active_count"] > 0:
                s["overall_status"] = "processing"
            else:
                s["overall_status"] = "queued"
            s["clips"] = clips_by_session.get(s["id"], [])
            sessions.append(s)
    finally:
        conn.close()
    return jsonify({"sessions": sessions})

@app.route("/api/sessions/<session_id>")
def api_get_session(session_id):
    conn = get_db()
    try:
        session = row_to_dict(conn.execute(
            "SELECT id, youtube_url, video_title, gather_phase, created_at FROM sessions WHERE id = ?",
            (session_id,)
        ).fetchone())
        if not session:
            return jsonify({"error": "Session not found"}), 404

        clips = rows_to_list(conn.execute(
            """SELECT id, session_id, note, center_seconds, window_seconds,
               start_seconds, end_seconds, status, error_text, raw_file,
               ai_suggestion_start, ai_suggestion_end, ai_reasoning,
               final_start, final_end, export_file, created_at,
               generated_title, generated_description, posted, rejected, transcript_json
               FROM clips WHERE session_id = ? ORDER BY center_seconds""",
            (session_id,)
        ).fetchall())
    finally:
        conn.close()

    for c in clips:
        c["start_hms"] = seconds_to_hms(c["start_seconds"])
        c["end_hms"] = seconds_to_hms(c["end_seconds"])
        c["center_hms"] = seconds_to_hms(c["center_seconds"])
        c["duration_min"] = round(c["window_seconds"] / 60, 1)

    session["clips"] = clips
    return jsonify(session)

@app.route("/api/clips/<clip_id>")
def api_get_clip(clip_id):
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute(
            "SELECT * FROM clips WHERE id = ?", (clip_id,)
        ).fetchone())
    finally:
        conn.close()
    if not clip:
        return jsonify({"error": "Clip not found"}), 404
    clip["start_hms"] = seconds_to_hms(clip["start_seconds"])
    clip["end_hms"] = seconds_to_hms(clip["end_seconds"])
    clip["center_hms"] = seconds_to_hms(clip["center_seconds"])
    return jsonify(clip)

@app.route("/api/clips/<clip_id>/video")
def api_clip_video(clip_id):
    conn = get_db()
    try:
        row = conn.execute("SELECT raw_file, export_file FROM clips WHERE id = ?", (clip_id,)).fetchone()
    finally:
        conn.close()
    if not row or not row["raw_file"]:
        return jsonify({"error": "No video file"}), 404
    # The raw download goes to the Trash once a clip is posted; the finished copy is the same footage.
    src = row["raw_file"] if os.path.isfile(row["raw_file"]) else row["export_file"] or row["raw_file"]
    try:
        return send_file(src, mimetype="video/mp4", conditional=True)
    except OSError:
        return jsonify({"error": "Video file not found"}), 404

@app.route("/api/clips/<clip_id>/retry", methods=["POST"])
def api_retry_clip(clip_id):
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute("SELECT id, status FROM clips WHERE id = ?", (clip_id,)).fetchone())
    finally:
        conn.close()
    if not clip:
        return jsonify({"error": "Clip not found"}), 404
    thread = threading.Thread(target=retry_clip, args=(clip_id,), daemon=True)
    thread.start()
    return jsonify({"ok": True, "message": "Retry started"})

@app.route("/api/sessions/<session_id>/retry-failed", methods=["POST"])
def api_retry_failed_clips(session_id):
    """Retry every failed clip in a session at once — they usually fail as a
    batch (a stale URL, a stream still finalizing), so this saves clicking
    Retry on each. Each clip re-runs on its own worker, same as a single retry."""
    conn = get_db()
    try:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM clips WHERE session_id = ? AND status = 'error'",
            (session_id,)).fetchall()]
    finally:
        conn.close()
    for clip_id in ids:
        threading.Thread(target=retry_clip, args=(clip_id,), daemon=True).start()
    return jsonify({"ok": True, "retried": len(ids)})

@app.route("/api/clips/<clip_id>/transcribe", methods=["POST"])
def api_transcribe_clip(clip_id):
    """Kick off a local transcript for one clip (free, offline faster-whisper).
    The frontend polls the clip until transcript_json fills in."""
    conn = get_db()
    try:
        exists = conn.execute("SELECT 1 FROM clips WHERE id = ?", (clip_id,)).fetchone()
    finally:
        conn.close()
    if not exists:
        return jsonify({"error": "Clip not found"}), 404
    threading.Thread(target=transcribe_clip, args=(clip_id,), daemon=True).start()
    return jsonify({"ok": True})


_short_916_jobs: dict = {}


@cc_work.timed("Upright copy of a clip")
def _run_short_916_worker(clip_id: str, src_path: str, out_path: str, layout: str = "active_speaker"):
    state = _short_916_jobs.setdefault(clip_id, {})
    try:
        state.update({"status": "running", "progress": 5.0, "message": "Tracking speaker face (MediaPipe)…", "error": ""})
        res = face_tracker.reframe_video_to_916(
            src_path,
            out_path,
            sample_fps=2.0,
            layout=layout,
            progress_cb=lambda pct, msg: state.update({"progress": round(float(pct), 1), "message": msg}),
        )
        state.update({
            "status": "done",
            "progress": 100.0,
            "message": f"9:16 Short ready ({res['file_size_mb']} MB in {res['elapsed_sec']}s)",
            "output_path": res["output_path"],
            "meta": res,
        })
    except Exception as e:
        cc_work.failed()
        log.warning("Short 9:16 export failed for clip %s: %s", clip_id, e)
        state.update({"status": "error", "error": str(e), "message": f"Failed: {e}"})


@app.route("/api/clips/<clip_id>/short-916", methods=["GET", "POST"])
def api_clip_short_916(clip_id):
    """Export (POST) or check status (GET) of a MediaPipe face-tracked 1080x1920 9:16 vertical Short."""
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute("SELECT id, export_file, raw_file, note FROM clips WHERE id = ?", (clip_id,)).fetchone())
    finally:
        conn.close()
    if not clip:
        return jsonify({"error": "Clip not found"}), 404

    src = (clip.get("export_file") or clip.get("raw_file") or "").strip()
    if not src or not os.path.isfile(src):
        return jsonify({"error": "Export the clip first before creating a 9:16 Short"}), 400

    src_p = Path(src)
    payload = request.get_json(silent=True) or {}
    layout = str(payload.get("layout") or request.args.get("layout") or "active_speaker").strip().lower()
    if layout not in ("active_speaker", "dual_host_stack"):
        layout = "active_speaker"
    suffix = "_916_stack.mp4" if layout == "dual_host_stack" else "_916_short.mp4"
    out_p = src_p.with_name(f"{src_p.stem}{suffix}")

    if request.method == "GET":
        st = dict(_short_916_jobs.get(clip_id) or {})
        if not st:
            if out_p.is_file():
                st = {"status": "done", "progress": 100.0, "output_path": str(out_p), "message": "9:16 Short ready"}
            else:
                st = {"status": "idle", "progress": 0.0, "output_path": ""}
        return jsonify({"ok": True, **st})

    # POST: start background 9:16 render unless already running
    cur = _short_916_jobs.get(clip_id) or {}
    if cur.get("status") == "running":
        return jsonify({"ok": True, **cur})

    _short_916_jobs[clip_id] = {
        "status": "running",
        "progress": 2.0,
        "message": f"Starting MediaPipe 9:16 ({layout.replace('_', ' ')})…",
        "output_path": str(out_p),
        "layout": layout,
        "error": "",
    }
    threading.Thread(target=_run_short_916_worker, args=(clip_id, str(src_p), str(out_p), layout), daemon=True).start()
    return jsonify({"ok": True, **_short_916_jobs[clip_id]})


_clean_voice_jobs: dict = {}


@cc_work.timed("Clean voice on a clip")
def _run_clean_voice_worker(clip_id: str, src_path: str, out_path: str, atten_lim_db: float = 35.0):
    state = _clean_voice_jobs.setdefault(clip_id, {})
    try:
        state.update({"status": "running", "progress": 8.0, "message": "Polishing voice (DeepFilterNet3)…", "error": ""})
        res = audio_clean.polish_video_audio(
            src_path,
            out_path,
            atten_lim_db=atten_lim_db,
            post_filter=True,
            progress_cb=lambda pct, msg: state.update({"progress": round(float(pct), 1), "message": msg}),
        )
        gain = res.get("snr_gain_db", 0.0)
        gain_txt = f"+{gain:.1f} dB SNR" if gain > 0 else "studio clean"
        state.update({
            "status": "done",
            "progress": 100.0,
            "message": f"Clean Voice ready ({gain_txt} in {res['elapsed_sec']}s)",
            "output_path": res["output_path"],
            "meta": res,
        })
    except Exception as e:
        cc_work.failed()
        log.warning("Clean Voice polish failed for clip %s: %s", clip_id, e)
        state.update({"status": "error", "error": str(e), "message": f"Failed: {e}"})


@app.route("/api/clips/<clip_id>/clean-voice", methods=["GET", "POST"])
def api_clip_clean_voice(clip_id):
    """Export (POST) or check status (GET) of a DeepFilterNet3 studio-voice polished copy of a clip."""
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute("SELECT id, export_file, raw_file, note FROM clips WHERE id = ?", (clip_id,)).fetchone())
    finally:
        conn.close()
    if not clip:
        return jsonify({"error": "Clip not found"}), 404

    src = (clip.get("export_file") or clip.get("raw_file") or "").strip()
    if not src or not os.path.isfile(src):
        return jsonify({"error": "Export the clip first before cleaning voice"}), 400

    src_p = Path(src)
    out_p = src_p.with_name(f"{src_p.stem}_clean_voice.mp4")

    if request.method == "GET":
        st = dict(_clean_voice_jobs.get(clip_id) or {})
        if not st:
            if out_p.is_file():
                st = {"status": "done", "progress": 100.0, "output_path": str(out_p), "message": "Clean Voice ready"}
            else:
                st = {"status": "idle", "progress": 0.0, "output_path": ""}
        return jsonify({"ok": True, **st})

    cur = _clean_voice_jobs.get(clip_id) or {}
    if cur.get("status") == "running":
        return jsonify({"ok": True, **cur})

    data = request.json or {}
    atten = float(data.get("atten_lim_db") or 35.0)
    _clean_voice_jobs[clip_id] = {
        "status": "running",
        "progress": 4.0,
        "message": "Starting DeepFilterNet3 studio voice polish…",
        "output_path": str(out_p),
        "error": "",
    }
    threading.Thread(target=_run_clean_voice_worker, args=(clip_id, str(src_p), str(out_p), atten), daemon=True).start()
    return jsonify({"ok": True, **_clean_voice_jobs[clip_id]})

@app.route("/api/clips/<clip_id>/repull", methods=["POST"])
def api_repull_clip(clip_id):
    """Re-extract one clip at custom bounds (from X to Y) — for when the default
    5-min window turned out too short. Updates the clip's start/end and re-runs
    the download+export from the session's source, replacing the files. Reuses
    the retry path (raw is cleared so it re-downloads with the new bounds)."""
    data = request.json or {}
    try:
        start = max(0, int(data["start_seconds"]))
        end = int(data["end_seconds"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "start_seconds and end_seconds are required"}), 400
    if end <= start:
        return jsonify({"error": "The end time must be after the start time"}), 400
    if end - start > 3600:
        return jsonify({"error": "A clip can't be longer than 60 minutes"}), 400
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute(
            "SELECT id, session_id FROM clips WHERE id = ?", (clip_id,)).fetchone())
        if not clip:
            return jsonify({"error": "Clip not found"}), 404
        sess = row_to_dict(conn.execute(
            "SELECT youtube_url FROM sessions WHERE id = ?", (clip["session_id"],)).fetchone())
        if not sess or not (sess.get("youtube_url") or "").strip():
            return jsonify({"error": "This session has no YouTube URL to re-pull from."}), 400
        conn.execute(
            "UPDATE clips SET start_seconds=?, end_seconds=?, center_seconds=?, "
            "window_seconds=?, raw_file='', status='downloading', error_text='' WHERE id=?",
            (start, end, (start + end) // 2, end - start, clip_id))
        conn.commit()
    finally:
        conn.close()
    threading.Thread(target=retry_clip, args=(clip_id,), daemon=True).start()
    return jsonify({"ok": True})

@app.route("/api/clips/<clip_id>/posted", methods=["POST"])
def api_set_clip_posted(clip_id):
    """User-set 'posted to social' (accepted) label. Pure bookkeeping — feeds
    the accept/reject counts in the UI, never touches files. Mutually exclusive
    with rejected: posting a clip clears any reject."""
    posted = 1 if (request.json or {}).get("posted") else 0
    conn = get_db()
    try:
        # posted=1 clears rejected; unposting leaves rejected as-is (it's 0 anyway)
        cur = conn.execute(
            "UPDATE clips SET posted = ?, rejected = CASE WHEN ? THEN 0 ELSE rejected END WHERE id = ?",
            (posted, posted, clip_id))
        conn.commit()
    finally:
        conn.close()
    if cur.rowcount == 0:
        return jsonify({"error": "Clip not found"}), 404
    return jsonify({"ok": True, "posted": bool(posted)})

@app.route("/api/clips/<clip_id>/rejected", methods=["POST"])
def api_set_clip_rejected(clip_id):
    """User-set 'rejected' label — a clip you decided not to post. Mutually
    exclusive with posted: rejecting a clip clears any post. Never touches
    files; decluttering is the manual Purge action instead."""
    rejected = 1 if (request.json or {}).get("rejected") else 0
    conn = get_db()
    try:
        cur = conn.execute(
            "UPDATE clips SET rejected = ?, posted = CASE WHEN ? THEN 0 ELSE posted END WHERE id = ?",
            (rejected, rejected, clip_id))
        conn.commit()
    finally:
        conn.close()
    if cur.rowcount == 0:
        return jsonify({"error": "Clip not found"}), 404
    return jsonify({"ok": True, "rejected": bool(rejected)})

@app.route("/api/clips/<clip_id>", methods=["DELETE"])
def api_delete_clip(clip_id):
    """Delete a single clip and its files. Only allowed for exported or ready clips."""
    conn = get_db()
    try:
        clip = row_to_dict(conn.execute(
            "SELECT id, session_id, status, raw_file, export_file FROM clips WHERE id = ?",
            (clip_id,)
        ).fetchone())
        if not clip:
            return jsonify({"error": "Clip not found"}), 404
        if clip["status"] not in ("exported", "ready"):
            return jsonify({"error": "Can only delete exported or ready clips"}), 400

        # Delete files
        for path_key in ("raw_file", "export_file"):
            p = clip.get(path_key)
            if p and Path(p).exists():
                Path(p).unlink(missing_ok=True)

        # Delete waveform cache
        waveform_cache = SESSIONS_DIR / clip["session_id"] / "waveforms" / f"{clip_id}.json"
        if waveform_cache.exists():
            waveform_cache.unlink(missing_ok=True)

        # Delete DB record
        conn.execute("DELETE FROM clips WHERE id = ?", (clip_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})

# Undo bundles for stitched merges, keyed by the new merged clip's id. Held in
# memory only — undo is a right-after action, so losing these on restart is fine.
_merge_undo = {}


def _stitch_pieces(clips):
    """Cover the union [earliest start, latest end] with no duplicated footage.
    Returns [(export_file, in_file_offset_seconds)] — the first clip whole, then
    each later clip's portion beyond what's already covered."""
    clips = sorted(clips, key=lambda c: c["start_seconds"])
    pieces = [(clips[0]["export_file"], 0.0)]
    running_end = clips[0]["end_seconds"]
    for c in clips[1:]:
        if c["end_seconds"] > running_end:
            pieces.append((c["export_file"], max(0.0, running_end - c["start_seconds"])))
            running_end = c["end_seconds"]
    return pieces


@cc_work.timed("Joining clips")
def _stitch_merge_worker(session_id, merged_id, originals, out_path):
    """Concatenate the originals' export files into one wider clip, then (on
    success) move the originals to the trash and drop their rows, recording an
    undo bundle. On failure the merged clip is marked error and originals stay."""
    pieces = _stitch_pieces(originals)
    inputs, filt = [], []
    for k, (f, off) in enumerate(pieces):
        inputs += ["-i", f]
        if off > 0:
            filt.append(f"[{k}:v]trim=start={off:.3f},setpts=PTS-STARTPTS[v{k}];"
                        f"[{k}:a]atrim=start={off:.3f},asetpts=PTS-STARTPTS[a{k}]")
        else:
            filt.append(f"[{k}:v]setpts=PTS-STARTPTS[v{k}];[{k}:a]asetpts=PTS-STARTPTS[a{k}]")
    concat_in = "".join(f"[v{k}][a{k}]" for k in range(len(pieces)))
    filt.append(f"{concat_in}concat=n={len(pieces)}:v=1:a=1[v][a]")
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filt),
           "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", "30",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)]
    try:
        with _export_lock:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        return _mark_merge_error(merged_id, "Merge stitch timed out")
    except Exception as e:  # e.g. ffmpeg missing: never leave the row stuck on 'exporting'
        return _mark_merge_error(merged_id, f"Merge stitch failed: {str(e)[:300]}")
    if result.returncode != 0:
        return _mark_merge_error(merged_id, (result.stderr or "")[-400:] or "Merge stitch failed")

    with with_db() as conn:
        conn.execute("UPDATE clips SET status='exported', export_file=? WHERE id=?",
                     (str(out_path), merged_id))
        dropped = []
        for c in originals:
            trashed = []
            for original in (c.get("export_file"), c.get("raw_file")):
                t = _trash_file(original)
                if t:
                    trashed.append({"original": original, "trashed": t})
            conn.execute("DELETE FROM clips WHERE id=?", (c["id"],))
            dropped.append({"clip": c, "trashed": trashed})
        conn.commit()
    _merge_undo[merged_id] = {"merged_file": str(out_path), "dropped": dropped}
    while len(_merge_undo) > 30:
        _merge_undo.pop(next(iter(_merge_undo)), None)
    log.info("Stitched merge %s from %d clips -> %s", merged_id, len(originals), out_path.name)


def _mark_merge_error(merged_id, msg):
    with with_db() as conn:
        conn.execute("UPDATE clips SET status='error', error_text=? WHERE id=?", (msg, merged_id))
        conn.commit()
    cc_work.failed()
    log.error("Stitch merge %s failed: %s", merged_id, msg)


@app.route("/api/sessions/<session_id>/merge-clips", methods=["POST"])
def api_merge_session_clips(session_id):
    """Stitch each confirmed group of already-extracted clips into ONE wider clip
    spanning the earliest start to the latest end. Runs in the background: a
    merged clip row appears as 'exporting' and turns 'exported' when the stitch
    finishes, at which point the originals move to the trash (recoverable, with
    Undo). Only settled clips with an export file are eligible."""
    groups_in = (request.json or {}).get("groups") or []
    started = []
    with with_db() as conn:
        rows = rows_to_list(conn.execute(
            "SELECT * FROM clips WHERE session_id = ?", (session_id,)).fetchall())
        by_id = {c["id"]: c for c in rows}
        for grp in groups_in:
            clips = [by_id[i] for i in grp if i in by_id
                     and by_id[i]["status"] in ("exported", "ready")
                     and by_id[i].get("export_file")]
            if len(clips) < 2:
                continue
            clips.sort(key=lambda c: c["start_seconds"])
            merged_start = clips[0]["start_seconds"]
            merged_end = max(c["end_seconds"] for c in clips)
            notes = []
            for c in clips:
                n = (c["note"] or "").strip()
                if n and n not in notes:
                    notes.append(n)
            note = " / ".join(notes) or "merged"
            merged_id = uuid.uuid4().hex[:12]
            conn.execute(
                """INSERT INTO clips (id, session_id, note, center_seconds,
                   window_seconds, start_seconds, end_seconds, status, raw_file,
                   export_file, posted)
                   VALUES (?,?,?,?,?,?,?, 'exporting', '', '', 0)""",
                (merged_id, session_id, note, (merged_start + merged_end) // 2,
                 merged_end - merged_start, merged_start, merged_end))
            conn.commit()
            ordered = rows_to_list(conn.execute(
                "SELECT id FROM clips WHERE session_id=? ORDER BY center_seconds, id",
                (session_id,)).fetchall())
            ordinal = next((i + 1 for i, r in enumerate(ordered) if r["id"] == merged_id), 1)
            out_path = _claim_export_path(
                conn, merged_id,
                get_session_output_dir(session_id) / f"{ordinal:02d}_{sanitize_note(note)[:60]}_merged_raw.mp4",
            )
            threading.Thread(target=_stitch_merge_worker,
                             args=(session_id, merged_id, clips, out_path),
                             daemon=True).start()
            started.append(merged_id)
    return jsonify({"ok": True, "merged_clip_ids": started})


@app.route("/api/sessions/<session_id>/live-shorts", methods=["GET", "POST"])
def api_live_shorts(session_id):
    """The conversations in this stream's clips. POST {"groups": [[clip id, ...], ...]} drafts a Short from each."""
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        known = {c["id"] for c in live_shorts._clips(session_id)}
        wanted = [[i for i in g if i in known] for g in data.get("groups") or [] if isinstance(g, list)]
        wanted = [g for g in wanted if g]
        if not wanted:
            return jsonify({"error": "Pick at least one."}), 400
        live_shorts.start(session_id, wanted, use_ai=bool(data.get("use_ai", True)))
    return jsonify({"ok": True, "groups": live_shorts.plan(session_id), "task": live_shorts.running(session_id), "ai": live_shorts.ai_in_use()})


@app.route("/api/sessions/<session_id>/merge-clips/undo", methods=["POST"])
def api_merge_session_clips_undo(session_id):
    """Reverse stitched merges: restore each original's files and row, then move
    the stitched clip to the trash and drop it."""
    ids = (request.json or {}).get("merged_clip_ids") or []
    restored = 0
    with with_db() as conn:
        valid_cols = {r[1] for r in conn.execute("PRAGMA table_info(clips)")}
        for mid in ids:
            bundle = _merge_undo.pop(mid, None)
            if not bundle:
                continue
            for it in bundle["dropped"]:
                clip = it.get("clip") or {}
                for t in (it.get("trashed") or []):
                    _restore_from_trash(t.get("trashed", ""), t.get("original", ""))
                cols = [k for k in clip.keys() if k in valid_cols]  # never trust raw keys in SQL
                conn.execute(
                    f"INSERT OR REPLACE INTO clips ({', '.join(cols)}) "
                    f"VALUES ({', '.join('?' for _ in cols)})",
                    [clip[k] for k in cols])
            _trash_file(bundle.get("merged_file"))
            conn.execute("DELETE FROM clips WHERE id=?", (mid,))
            restored += 1
        conn.commit()
    return jsonify({"ok": True, "restored": restored})


@app.route("/api/sessions/<session_id>/purge", methods=["POST"])
def api_purge_session(session_id):
    """Move to the Trash every clip file sitting directly in the session's
    output folder — i.e. everything the user hasn't filed into the posted/
    subfolder. Recoverable; returns undo data. posted/ and its contents, and
    any other subfolder, are left untouched (only top-level video files go)."""
    out_dir = get_session_output_dir(session_id)      # also guarantees posted/ exists
    trashed = []
    for entry in sorted(out_dir.iterdir()):
        if entry.is_file() and entry.suffix.lower() in SUPPORTED_VIDEO_EXTS:
            t = _trash_file(str(entry))
            if t:
                trashed.append({"original": str(entry), "trashed": t})
    log.info("Purged session %s: %d file(s) to trash (posted/ kept)", session_id, len(trashed))
    return jsonify({"ok": True, "purged": len(trashed), "undo": trashed})


@app.route("/api/sessions/<session_id>/purge/undo", methods=["POST"])
def api_purge_session_undo(session_id):
    """Restore purged clip files from the trash to the session folder."""
    items = (request.json or {}).get("undo") or []
    restored = sum(1 for it in items
                   if _restore_from_trash(it.get("trashed", ""), it.get("original", "")))
    return jsonify({"ok": True, "restored": restored})


@app.route("/api/sessions/<session_id>", methods=["DELETE"])
def api_delete_session(session_id):
    # Only remove a real session's own directory after the DB transaction succeeds.
    session_dir = SESSIONS_DIR / session_id
    if session_dir.is_symlink() or session_dir.resolve().parent != SESSIONS_DIR.resolve():
        return jsonify(error="Invalid session directory"), 400
    with with_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM sessions WHERE id=?", (session_id,)).fetchone():
            return jsonify(error="Session not found"), 404
        conn.execute("DELETE FROM suggestions WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM clips WHERE session_id = ?", (session_id,))
        conn.execute("UPDATE shows SET generated_session_id = '' WHERE generated_session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        conn.commit()
    if session_dir.is_dir():
        shutil.rmtree(session_dir, ignore_errors=True)
    return jsonify({"ok": True})

@app.route("/api/open-folder", methods=["POST"])
def api_open_folder():
    data = request.json
    # export_session_id -> the session's named export folder;
    # session_id -> its raw downloads; path -> explicit; default OUTPUT_DIR
    if data.get("export_session_id"):
        folder = str(get_session_output_dir(data["export_session_id"]))
    elif data.get("session_id"):
        folder = str(SESSIONS_DIR / data["session_id"] / "raw")
    else:
        folder = data.get("path", str(OUTPUT_DIR))
    folder_p = Path(str(folder)).expanduser()
    # `open` launches apps and runs .command files, so only ever hand it a plain folder.
    if not folder_p.is_dir() or folder_p.suffix.lower() in (".app", ".workflow", ".bundle", ".prefpane"):
        return jsonify({"error": "Folder not found"}), 404
    folder = str(folder_p.resolve())
    if sys.platform == "darwin":
        subprocess.Popen(["open", folder])
    elif sys.platform == "win32":
        subprocess.Popen(["explorer", folder])
    else:
        subprocess.Popen(["xdg-open", folder])
    return jsonify({"ok": True})


def _trash_file(path: str):
    """Move one file to the OS trash — recoverable, never a permanent delete.

    Returns its new path inside the trash (so it can be restored), or None if
    nothing was moved. Never raises: a missing path, a already-deleted file, an
    unsupported platform or an API failure are all logged and skipped so the
    caller (the Posted toggle) is never blocked.

    macOS only. pywebview already requires pyobjc-framework-Cocoa, so this uses
    the same NSFileManager API Finder does — no extra dependency. On other
    platforms it deliberately does nothing rather than falling back to any
    form of permanent deletion.
    """
    if not path:
        return None
    try:
        if not Path(path).exists():
            log.info("Auto-trash: file already gone, skipping: %s", path)
            return None
    except OSError as e:
        log.warning("Auto-trash: cannot stat %s: %s", path, e)
        return None

    if sys.platform != "darwin":
        log.info("Auto-trash: no trash API on %s, leaving file in place: %s",
                 sys.platform, path)
        return None

    try:
        from Foundation import NSFileManager, NSURL
        ok, resulting, err = NSFileManager.defaultManager() \
            .trashItemAtURL_resultingItemURL_error_(NSURL.fileURLWithPath_(path), None, None)
        if ok and resulting is not None:
            log.info("Auto-trash: moved to trash: %s", path)
            return resulting.path()
        log.warning("Auto-trash: failed for %s: %s", path, err)
    except Exception as e:                              # noqa: BLE001 - never block the toggle
        log.warning("Auto-trash: error for %s: %s", path, e)
    return None


def _restore_from_trash(trash_path: str, original_path: str) -> bool:
    """Undo one _trash_file: move it back to where it came from."""
    try:
        src, dst = Path(trash_path), Path(original_path)
        if not src.exists() or dst.exists():
            return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        log.info("Auto-trash: restored %s", original_path)
        return True
    except (OSError, shutil.Error) as e:
        log.warning("Auto-trash: restore failed for %s: %s", original_path, e)
        return False


@app.route("/api/open-url", methods=["POST"])
def api_open_url():
    """Open a URL in the user's default browser (not the pywebview window).
    Restricted to http(s) so the OS 'open' handler can't be pointed at a
    local file or app bundle."""
    url = ((request.json or {}).get("url") or "").strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        return jsonify({"error": "Only http(s) URLs can be opened"}), 400
    if sys.platform == "darwin":
        subprocess.Popen(["open", url])
    elif sys.platform == "win32":
        subprocess.Popen(["explorer", url])
    else:
        subprocess.Popen(["xdg-open", url])
    return jsonify({"ok": True})


# ---------- Automatic cutting of marked moments ----------

def _probe_finished_stream(url: str) -> dict:
    """Ask YouTube about an ended stream without downloading it."""
    cmd = [*get_ytdlp_cmd(), "--dump-json", "--skip-download", "--no-playlist", "-f", YTDLP_HD_FORMAT, "--", url]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        return {"error": "YouTube took too long to answer."}
    if res.returncode != 0:
        return {"error": _classify_download_error((res.stdout or "") + (res.stderr or ""))}
    try:
        d = json.loads(res.stdout.splitlines()[0])
    except (ValueError, IndexError):
        return {"error": "YouTube's answer couldn't be read."}
    return {
        "ready": d.get("live_status") in ("was_live", "not_live") and bool(d.get("duration")),
        "full_quality": all(f.get("protocol") == "https" for f in d.get("requested_formats") or [{}]),
        "duration": d.get("duration"), "release_timestamp": d.get("release_timestamp"),
    }


def _create_auto_session(url: str, marks: tuple, title: str, session_id: str) -> None:
    entries, groups, offset = marks
    window = load_config().get("default_clip_window", 5) * 60
    _create_clip_session(url, "", _build_clip_specs(entries, groups, offset, window), title=title, session_id=session_id, run_now=False)
    show_shorts.cutting_started(session_id)


# Late lookups, so the workers can be replaced in tests.
autocut = autocut_eng.AutoCutter(
    probe=lambda url: _probe_finished_stream(url), create=_create_auto_session,
    download=lambda clip_id, url: download_clip(clip_id, url), retry=lambda clip_id: retry_clip(clip_id), disk_path=APP_DIR,
    asked=lambda show_id: show_shorts.wanted(show_id),
)


# ---------- Live Show Routes (v3) ----------

def _show_state(show: dict) -> str:
    if show.get("ended_at"):
        return "ended"
    if show.get("started_at"):
        return "live"
    return "pre"


@app.route("/api/shows", methods=["POST"])
def api_create_show():
    data = request.json or {}
    title = (data.get("title") or "").strip()[:200]
    youtube_url = (data.get("youtube_url") or "").strip()
    if not title:
        return jsonify({"error": "Title required"}), 400
    show_id = uuid.uuid4().hex[:12]
    with with_db() as conn:
        conn.execute(
            "INSERT INTO shows (id, title, youtube_url) VALUES (?, ?, ?)",
            (show_id, title, youtube_url)
        )
        conn.commit()
    return jsonify({"ok": True, "show_id": show_id})


@app.route("/api/shows", methods=["GET"])
def api_list_shows():
    with with_db() as conn:
        # raw_clip_count / posted_count come from the generated session's
        # extracted clips (scalar subqueries so they don't fan out the
        # show_entries join). clip_count (potential-clip markers) is kept
        # unchanged for anything else that reads it.
        rows = rows_to_list(conn.execute("""
            SELECT s.*,
                   SUM(CASE WHEN e.type = 'timestamp' THEN 1 ELSE 0 END) AS timestamp_count,
                   SUM(CASE WHEN e.type = 'clip' THEN 1 ELSE 0 END) AS clip_count,
                   (SELECT COUNT(*) FROM clips c
                      WHERE c.session_id = s.generated_session_id) AS raw_clip_count,
                   (SELECT COUNT(*) FROM clips c
                      WHERE c.session_id = s.generated_session_id AND c.posted = 1) AS posted_count,
                   (SELECT COUNT(*) FROM clips c
                      WHERE c.session_id = s.generated_session_id AND c.rejected = 1) AS rejected_count
            FROM shows s
            LEFT JOIN show_entries e ON e.show_id = s.id
            GROUP BY s.id
            ORDER BY s.created_at DESC
            LIMIT 30
        """).fetchall())
    auto = autocut.statuses()
    for r in rows:
        r["state"] = _show_state(r)
        r["timestamp_count"] = r["timestamp_count"] or 0
        r["clip_count"] = r["clip_count"] or 0
        r["raw_clip_count"] = r["raw_clip_count"] or 0
        r["posted_count"] = r["posted_count"] or 0
        r["rejected_count"] = r["rejected_count"] or 0
        r["auto_cut"] = auto.get(r["id"])
    return jsonify({"shows": rows})


@app.route("/api/live-now", methods=["GET"])
def api_live_now():
    """The show that is live and its marks, for the bar on every screen. Asked often, so it does nothing else."""
    with with_db() as conn:
        show = row_to_dict(conn.execute(
            "SELECT id, title, started_at FROM shows WHERE started_at IS NOT NULL AND ended_at IS NULL ORDER BY started_at DESC LIMIT 1"
        ).fetchone())
        entries = rows_to_list(conn.execute(
            "SELECT id, type, note, elapsed_seconds FROM show_entries WHERE show_id = ? ORDER BY elapsed_seconds", (show["id"],)
        ).fetchall()) if show else []
    return jsonify({"show": show or None, "entries": entries})


@app.route("/api/shows/<show_id>", methods=["GET"])
def api_get_show(show_id):
    with with_db() as conn:
        show = row_to_dict(conn.execute(
            "SELECT * FROM shows WHERE id = ?", (show_id,)
        ).fetchone())
        if not show:
            return jsonify({"error": "Show not found"}), 404
        entries = rows_to_list(conn.execute(
            "SELECT * FROM show_entries WHERE show_id = ? ORDER BY elapsed_seconds ASC",
            (show_id,)
        ).fetchall())
    show["state"] = _show_state(show)
    show["entries"] = entries
    show["auto_cut"] = autocut.statuses().get(show_id)
    return jsonify(show)


@app.route("/api/shows/<show_id>/auto-cut", methods=["POST"])
def api_show_auto_cut(show_id):
    """Leave this stream out of automatic cutting, or try it again."""
    action = (request.json or {}).get("action")
    if action not in ("skip", "again"):
        return jsonify({"error": "action must be skip|again"}), 400
    with with_db() as conn:
        if not conn.execute("SELECT 1 FROM shows WHERE id = ?", (show_id,)).fetchone():
            return jsonify({"error": "Show not found"}), 404
    (autocut.skip if action == "skip" else autocut.again)(show_id)
    if action == "skip":
        show_shorts.stop(show_id)
    return jsonify({"ok": True, "auto_cut": autocut.statuses().get(show_id)})


@app.route("/api/shows/<show_id>/shorts", methods=["GET", "POST"])
def api_show_shorts(show_id):
    """Shorts from this stream, topic by topic. POST {"action": "make" | "stop"}, or {"action": "one", "clips": [...]}."""
    with with_db() as conn:
        show = row_to_dict(conn.execute("SELECT * FROM shows WHERE id = ?", (show_id,)).fetchone())
        marks = rows_to_list(conn.execute("SELECT id, note, elapsed_seconds, type FROM show_entries WHERE show_id = ? ORDER BY elapsed_seconds", (show_id,)).fetchall())
    if not show:
        return jsonify({"error": "Show not found"}), 404
    clips = [m for m in marks if m["type"] == "clip"]
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        action = data.get("action")
        if action == "make":
            if not show["ended_at"]:
                return jsonify({"error": "End the show first."}), 400
            if not clips:
                return jsonify({"error": "There are no Potential Clips on this show yet."}), 400
            if data.get("local_file") and not show["generated_session_id"]:
                if len(clips) < len(marks) and not show["timestamps_added"]:
                    return jsonify({"error": "Add your timestamps to YouTube first, then tick the box."}), 409
                try:
                    local_file = str(resolve_user_path(data["local_file"]))
                except FileNotFoundError as e:
                    return jsonify({"error": f"File not found: {e}"}), 400
                specs = _build_clip_specs(clips, autocut_eng.merge_groups(clips), 0, load_config().get("default_clip_window", 5) * 60)
                show["generated_session_id"] = _create_clip_session(show["youtube_url"] or "", local_file, specs, title=show["title"])
                with with_db() as conn:
                    conn.execute("UPDATE shows SET generated_session_id = ? WHERE id = ?", (show["generated_session_id"], show_id))
                    conn.commit()
            show_shorts.want(show_id)
            if not show["generated_session_id"]:
                autocut.again(show_id)  # when it had stopped, or was left out
        elif action == "stop":
            show_shorts.stop(show_id)
        elif action == "one":
            if why := show_shorts.one(show, [str(c) for c in data.get("clips") or []]):
                return jsonify({"error": why}), 409
        else:
            return jsonify({"error": "action must be make, stop or one"}), 400
    window = load_config().get("default_clip_window", 5) * 60
    cutting = autocut.statuses().get(show_id)
    found = show_shorts.topics(show, lambda: _build_clip_specs(clips, autocut_eng.merge_groups(clips), 0, window), cutting)
    return jsonify({"ok": True, "auto_cut": cutting, "session_id": show["generated_session_id"] or "", "reasons": short_ideas.REASONS, "ai": live_shorts.ai_in_use()["name"], **found})


@app.route("/api/shows/<show_id>", methods=["PUT"])
def api_update_show(show_id):
    data = request.json or {}
    fields = {}
    if "title" in data and (data["title"] or "").strip():
        fields["title"] = data["title"].strip()[:200]
    if "youtube_url" in data:
        fields["youtube_url"] = (data["youtube_url"] or "").strip()
    if "timestamps_added" in data:
        fields["timestamps_added"] = 1 if data["timestamps_added"] else 0
    if not fields:
        return jsonify({"error": "Nothing to update"}), 400
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in fields)
        cur = conn.execute(f"UPDATE shows SET {cols} WHERE id = ?",
                           list(fields.values()) + [show_id])
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"error": "Show not found"}), 404
    return jsonify({"ok": True})


@app.route("/api/shows/<show_id>/go-live", methods=["POST"])
def api_show_go_live(show_id):
    from datetime import datetime, timezone
    with with_db() as conn:
        show = row_to_dict(conn.execute(
            "SELECT id, started_at, ended_at FROM shows WHERE id = ?", (show_id,)
        ).fetchone())
        if not show:
            return jsonify({"error": "Show not found"}), 404
        if show["started_at"]:
            return jsonify({"ok": True, "already_live": True})
        other = conn.execute(
            "SELECT id, title FROM shows WHERE started_at IS NOT NULL AND ended_at IS NULL AND id != ?",
            (show_id,)
        ).fetchone()
        if other:
            return jsonify({"error": f'"{other["title"]}" is already live. End it first.'}), 409
        now = datetime.now(timezone.utc).isoformat()
        conn.execute("UPDATE shows SET started_at = ? WHERE id = ?", (now, show_id))
        conn.commit()
    return jsonify({"ok": True, "started_at": now})


@app.route("/api/shows/<show_id>/end", methods=["POST"])
def api_show_end(show_id):
    from datetime import datetime, timezone
    with with_db() as conn:
        show = row_to_dict(conn.execute(
            "SELECT id, started_at, ended_at FROM shows WHERE id = ?", (show_id,)
        ).fetchone())
        if not show:
            return jsonify({"error": "Show not found"}), 404
        if not show["started_at"]:
            return jsonify({"error": "Show hasn't started"}), 400
        if show["ended_at"]:
            return jsonify({"ok": True, "already_ended": True})
        now = datetime.now(timezone.utc).isoformat()
        conn.execute("UPDATE shows SET ended_at = ? WHERE id = ?", (now, show_id))
        conn.commit()
    return jsonify({"ok": True, "ended_at": now})


@app.route("/api/shows/<show_id>", methods=["DELETE"])
def api_delete_show(show_id):
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT youtube_url FROM shows WHERE id = ?", (show_id,)).fetchone())
        conn.execute("DELETE FROM shows WHERE id = ?", (show_id,))
        conn.commit()
    if row and row.get("youtube_url"):
        vid = prompter_eng.extract_youtube_video_id(row["youtube_url"])
        if vid:
            autolive_eng.ignore_video_id(vid)
    return jsonify({"ok": True})


@app.route("/api/shows/<show_id>/entries", methods=["POST"])
def api_add_show_entry(show_id):
    data = request.json or {}
    etype = data.get("type")
    if etype not in ("timestamp", "clip"):
        return jsonify({"error": "type must be timestamp|clip"}), 400
    try:
        elapsed = max(0, int(data.get("elapsed_seconds", 0)))
    except (TypeError, ValueError):
        return jsonify({"error": "elapsed_seconds must be an integer"}), 400
    note = (data.get("note") or "").strip()[:500]

    with with_db() as conn:
        show = conn.execute("SELECT id FROM shows WHERE id = ?", (show_id,)).fetchone()
        if not show:
            return jsonify({"error": "Show not found"}), 404
        entry_id = uuid.uuid4().hex[:12]
        conn.execute(
            "INSERT INTO show_entries (id, show_id, type, note, elapsed_seconds) VALUES (?, ?, ?, ?, ?)",
            (entry_id, show_id, etype, note, elapsed)
        )
        conn.commit()
    return jsonify({"ok": True, "entry_id": entry_id})


@app.route("/api/show-entries/<entry_id>", methods=["PUT"])
def api_update_show_entry(entry_id):
    data = request.json or {}
    fields = {}
    if "note" in data:
        fields["note"] = (data["note"] or "").strip()[:500]
    if "type" in data:
        if data["type"] not in ("timestamp", "clip"):
            return jsonify({"error": "type must be timestamp|clip"}), 400
        fields["type"] = data["type"]
    if "elapsed_seconds" in data:
        try:
            fields["elapsed_seconds"] = max(0, int(data["elapsed_seconds"]))
        except (TypeError, ValueError):
            return jsonify({"error": "elapsed_seconds must be an integer"}), 400
    if not fields:
        return jsonify({"error": "Nothing to update"}), 400
    with with_db() as conn:
        cols = ", ".join(f"{k} = ?" for k in fields)
        cur = conn.execute(f"UPDATE show_entries SET {cols} WHERE id = ?",
                           list(fields.values()) + [entry_id])
        conn.commit()
        if cur.rowcount == 0:
            return jsonify({"error": "Entry not found"}), 404
    return jsonify({"ok": True})


@app.route("/api/show-entries/<entry_id>", methods=["DELETE"])
def api_delete_show_entry(entry_id):
    with with_db() as conn:
        conn.execute("DELETE FROM show_entries WHERE id = ?", (entry_id,))
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/shows/<show_id>/get-clips", methods=["POST"])
def api_show_get_clips(show_id):
    """One-click: turn this show's clip-type entries into a clip session."""
    data = request.json or {}
    source = data.get("source")
    if source not in ("url", "local"):
        return jsonify({"error": "source must be url|local"}), 400
    try:
        offset = int(data.get("offset_seconds") or 0)
    except (TypeError, ValueError):
        return jsonify({"error": "offset_seconds must be an integer"}), 400

    with with_db() as conn:
        show = row_to_dict(conn.execute(
            "SELECT * FROM shows WHERE id = ?", (show_id,)
        ).fetchone())
        if not show:
            return jsonify({"error": "Show not found"}), 404
        clip_entries = rows_to_list(conn.execute(
            "SELECT id, note, elapsed_seconds FROM show_entries "
            "WHERE show_id = ? AND type = 'clip' ORDER BY elapsed_seconds ASC",
            (show_id,)
        ).fetchall())
        ts_count = conn.execute(
            "SELECT COUNT(*) FROM show_entries WHERE show_id = ? AND type = 'timestamp'",
            (show_id,)
        ).fetchone()[0]

    if not show["ended_at"]:
        return jsonify({"error": "End the show first"}), 400
    if not clip_entries:
        return jsonify({"error": "No Potential Clips entries on this show"}), 400
    # Hard lock: don't pull clips until the captured timestamps have been added
    # to the YouTube video (a manual confirmation). Only gates shows that
    # actually have timestamps to add.
    if ts_count > 0 and not show.get("timestamps_added"):
        return jsonify({"error": "Add your timestamps to YouTube first, then "
                                 "confirm it below to unlock Get Clips."}), 409

    # Allow overriding the stored URL at get-clips time
    url = (data.get("youtube_url") or show.get("youtube_url") or "").strip()
    local_file = ""
    if source == "local":
        try:
            local_file = str(resolve_user_path(data.get("local_file") or ""))
        except FileNotFoundError as e:
            return jsonify({"error": f"File not found: {e}"}), 400
    elif not url:
        return jsonify({"error": "No YouTube URL on this show — add one or use a local file"}), 400

    default_duration = load_config().get("default_clip_window", 5) * 60
    specs = _build_clip_specs(clip_entries, data.get("merge_groups"),
                              offset, default_duration)
    session_id = _create_clip_session(url, local_file, specs, title=show["title"])

    with with_db() as conn:
        conn.execute("UPDATE shows SET generated_session_id = ?, youtube_url = ? WHERE id = ?",
                     (session_id, url, show_id))
        conn.commit()

    log.info("Show %s -> session %s (%d taps -> %d clips, offset %+ds, source=%s)",
             show_id, session_id, len(clip_entries), len(specs), offset, source)
    return jsonify({"ok": True, "session_id": session_id,
                    "clip_count": len(specs), "tap_count": len(clip_entries)})


# ---------- Elgato Prompter Chat Routes ----------

def _prompter_live_timer_state() -> dict:
    """Return active Live Show timer state for the Prompter HUD pill."""
    try:
        from datetime import datetime, timezone
        with with_db() as conn:
            row = row_to_dict(conn.execute(
                "SELECT title, started_at FROM shows "
                "WHERE started_at IS NOT NULL AND ended_at IS NULL "
                "ORDER BY started_at DESC LIMIT 1"
            ).fetchone())
        if not row or not row.get("started_at"):
            return {"live": False, "label": "", "title": ""}
        raw_ts = str(row["started_at"]).strip()
        if raw_ts.endswith("Z"):
            raw_ts = raw_ts[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw_ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        elapsed = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
        h, rem = divmod(elapsed, 3600)
        m, s = divmod(rem, 60)
        label = f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m}:{s:02d}"
        return {"live": True, "label": label, "title": row.get("title") or ""}
    except Exception:
        return {"live": False, "label": "", "title": ""}


prompter_eng.prompter.set_timer_provider(_prompter_live_timer_state)


@app.route("/prompter-chat")
def prompter_chat_calibration_page():
    """Built-in Elgato Prompter calibration & ready preview page."""
    return Response(
        prompter_eng.render_calibration_html(prompter_eng.get_saved_settings()),
        mimetype="text/html",
    )


@app.route("/api/prompter-chat/status", methods=["GET"])
def api_prompter_chat_status():
    return jsonify(prompter_eng.prompter.status())


@app.route("/api/prompter-chat/open", methods=["POST"])
def api_prompter_chat_open():
    data = request.json or {}
    url = data.get("url")
    patch = {k: v for k, v in data.items() if k != "url"}
    res = prompter_eng.prompter.open_window(url=url, settings_patch=patch or None)
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/prompter-chat/paste-and-open", methods=["POST"])
def api_prompter_chat_paste_and_open():
    clip = prompter_eng.read_clipboard_text()
    if not clip:
        return jsonify({"ok": False, "error": "Clipboard is empty — copy your StreamYard Pop-Out Chat link first."}), 400
    resolved, err = prompter_eng.validate_chat_url(clip)
    if err:
        return jsonify({"ok": False, "error": f"Clipboard doesn't look like a chat link: {err}"}), 400
    res = prompter_eng.prompter.open_window(url=resolved)
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/prompter-chat/youtube", methods=["POST"])
def api_prompter_chat_youtube():
    data = request.json or {}
    raw_yt = (data.get("youtube_url") or "").strip()
    if not raw_yt:
        return jsonify({"ok": False, "error": "Add a YouTube URL to this show first."}), 400
    chat_url = prompter_eng.youtube_live_chat_url(raw_yt)
    if not chat_url:
        return jsonify({"ok": False, "error": "Couldn't extract a YouTube video ID from that URL."}), 400
    res = prompter_eng.prompter.open_window(url=chat_url)
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/prompter-chat/settings", methods=["PUT"])
def api_prompter_chat_settings():
    data = request.json or {}
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Invalid settings payload"}), 400
    res = prompter_eng.prompter.update_settings(data)
    return jsonify(res)


@app.route("/api/prompter-chat/snap", methods=["POST"])
def api_prompter_chat_snap():
    data = request.json or {}
    display_name = data.get("display_name")
    res = prompter_eng.prompter.snap_to_display(display_name=display_name)
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/prompter-chat/reload", methods=["POST"])
def api_prompter_chat_reload():
    res = prompter_eng.prompter.reload_window()
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/prompter-chat/close", methods=["POST"])
def api_prompter_chat_close():
    res = prompter_eng.prompter.close_window()
    return jsonify(res)


# ---------- WhatsApp Group Mod Alerts Routes ----------

@app.route("/api/whatsapp/status", methods=["GET"])
def api_whatsapp_status():
    return jsonify(wa_eng.whatsapp.status())


@app.route("/api/whatsapp/connect", methods=["POST"])
def api_whatsapp_connect():
    res = wa_eng.whatsapp.connect()
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/whatsapp/disconnect", methods=["POST"])
def api_whatsapp_disconnect():
    res = wa_eng.whatsapp.disconnect()
    return jsonify(res)


@app.route("/api/whatsapp/logout", methods=["POST"])
def api_whatsapp_logout():
    res = wa_eng.whatsapp.logout()
    return jsonify(res)


@app.route("/api/whatsapp/groups", methods=["GET"])
def api_whatsapp_groups():
    res = wa_eng.whatsapp.fetch_groups()
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/whatsapp/settings", methods=["PUT"])
def api_whatsapp_settings():
    data = request.json or {}
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Invalid settings payload"}), 400
    res = wa_eng.whatsapp.update_settings(data)
    return jsonify(res)


@app.route("/api/whatsapp/check-now", methods=["POST"])
def api_whatsapp_check_now():
    data = request.json or {}
    send_new = bool(data.get("send_new", False))
    res = wa_eng.whatsapp.check_and_notify(send_new=send_new)
    return jsonify(res)


@app.route("/api/whatsapp/send-test", methods=["POST"])
def api_whatsapp_send_test():
    res = wa_eng.whatsapp.send_test_message()
    return jsonify(res), (200 if res.get("ok") else 400)


@app.route("/api/whatsapp/notify-stream", methods=["POST"])
def api_whatsapp_notify_stream():
    data = request.json or {}
    video_id = (data.get("video_id") or "").strip()
    title = (data.get("title") or "").strip()
    url = (data.get("url") or "").strip()
    live_status = (data.get("live_status") or "is_upcoming").strip()
    scheduled_ts = data.get("scheduled_ts")
    if not url:
        return jsonify({"ok": False, "error": "Stream URL required."}), 400
    if not video_id:
        video_id = prompter_eng.extract_youtube_video_id(url)
    res = wa_eng.whatsapp.notify_stream_now(
        video_id=video_id,
        title=title or "New Livestream",
        url=url,
        scheduled_ts=int(scheduled_ts) if scheduled_ts else None,
        live_status=live_status,
    )
    return jsonify(res), (200 if res.get("ok") else 400)


# ---------- Auto-Live Show Routes ----------

_YT_STREAMS_CACHE = {"ts": 0.0, "streams": []}


@app.route("/api/shows/youtube-streams", methods=["GET"])
def api_shows_youtube_streams():
    """Fetch recent upcoming/live/VOD streams from the channel's /streams tab for 1-click URL auto-fill."""
    force = (request.args.get("refresh") or "").strip().lower() in ("1", "true", "yes")
    show_title = (request.args.get("title") or "").strip()
    prefer_active = (request.args.get("state") or "pre").strip().lower() != "ended"

    now = time.time()
    streams = list(_YT_STREAMS_CACHE["streams"])
    err = ""
    if force or not streams or (now - _YT_STREAMS_CACHE["ts"]) > 60:
        cfg = wa_eng.get_saved_settings()
        scanned, err = wa_eng.scan_youtube_streams(
            cfg.get("channel_url") or wa_eng.DEFAULT_CHANNEL_STREAMS_URL,
            max_items=15,
            include_was_live=True,
        )
        if scanned or not err:
            streams = scanned
            _YT_STREAMS_CACHE["streams"] = scanned
            _YT_STREAMS_CACHE["ts"] = now

    best = autolive_eng.match_best_stream(streams, show_title=show_title, prefer_active=prefer_active)
    return jsonify({
        "ok": not bool(err) or bool(streams),
        "streams": streams,
        "best_match": best,
        "error": err,
    })


@app.route("/api/auto-live/status", methods=["GET"])
def api_auto_live_status():
    wa_st = wa_eng.whatsapp.status()
    return jsonify({
        "ok": True,
        "settings": autolive_eng.get_saved_settings(),
        "last_event": autolive_eng.autolive.last_event(),
        "upcoming_streams": wa_st.get("upcoming_streams") or [],
        "last_check_at": wa_st.get("last_check_at") or "",
    })


@app.route("/api/auto-live/settings", methods=["PUT"])
def api_auto_live_settings():
    data = request.json or {}
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Invalid settings payload"}), 400
    was_on = autolive_eng.get_saved_settings()["auto_cut"]
    saved = autolive_eng.save_auto_live_settings(data)
    if saved["auto_cut"] and not was_on:
        autocut_eng.start_from_now()
    wa_eng.whatsapp.wake_watcher()
    return jsonify({"ok": True, "settings": saved})


@app.route("/api/auto-live/sync", methods=["POST"])
def api_auto_live_sync():
    res = wa_eng.whatsapp.check_and_notify(send_new=False, run_autolive=True)
    return jsonify({
        "ok": True,
        "autolive": res.get("autolive") or {},
        "settings": autolive_eng.get_saved_settings(),
        "upcoming_streams": res.get("upcoming_streams") or [],
        "last_check_at": res.get("last_check_at") or "",
    })


# ---------- SnipCut Routes ----------

@app.route("/api/snipcut/jobs", methods=["POST"])
def api_snipcut_create():
    data = request.json or {}
    raw_input = data.get("input_path") or ""
    if not raw_input.strip():
        return jsonify({"error": "input_path required"}), 400

    try:
        resolved = resolve_user_path(raw_input)
    except FileNotFoundError as e:
        return jsonify({"error": f"File not found: {e}"}), 400

    input_path = str(resolved)
    if not input_path.lower().endswith(SUPPORTED_VIDEO_EXTS):
        return jsonify({"error": f"Unsupported format. Accepted: {', '.join(SUPPORTED_VIDEO_EXTS)}"}), 400

    cfr_output = str(resolved.with_name(f"{resolved.stem}_cfr{resolved.suffix}"))
    if os.path.exists(cfr_output):
        return jsonify({"error": f"Output already exists: {Path(cfr_output).name}. Delete it first."}), 400

    job_id = uuid.uuid4().hex[:12]
    filename = resolved.name

    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO snipcut_jobs (id, input_path, input_filename, status) VALUES (?, ?, ?, 'queued')",
            (job_id, input_path, filename)
        )
        conn.commit()
    finally:
        conn.close()

    threading.Thread(target=snipcut_process, args=(job_id,), daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id})


@app.route("/api/snipcut/jobs/<job_id>")
def api_snipcut_get(job_id):
    conn = get_db()
    try:
        job = row_to_dict(conn.execute(
            "SELECT * FROM snipcut_jobs WHERE id = ?", (job_id,)
        ).fetchone())
    finally:
        conn.close()
    if not job:
        return jsonify({"error": "Job not found"}), 404

    # Don't send large transcript in the main poll; client fetches separately if needed
    job.pop("transcript_json", None)
    return jsonify(job)


@app.route("/api/snipcut/jobs")
def api_snipcut_list():
    conn = get_db()
    try:
        rows = rows_to_list(conn.execute(
            "SELECT id, input_filename, status, error_text, duration_seconds, is_vfr, "
            "cfr_output_path, cfr_progress, output_fps, created_at "
            "FROM snipcut_jobs ORDER BY created_at DESC LIMIT 20"
        ).fetchall())
    finally:
        conn.close()
    return jsonify({"jobs": rows})


@app.route("/api/snipcut/jobs/<job_id>/retry", methods=["POST"])
def api_snipcut_retry(job_id):
    """Resume a failed job from its last checkpoint."""
    conn = get_db()
    try:
        job = row_to_dict(conn.execute("SELECT id, status FROM snipcut_jobs WHERE id = ?", (job_id,)).fetchone())
    finally:
        conn.close()
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if job["status"] not in ("error", "done"):
        return jsonify({"error": "Job is still running"}), 400
    # Clear error, keep all checkpointed data (cfr, transcript, silence, etc)
    _snipcut_update(job_id, status="queued", error_text="")
    threading.Thread(target=snipcut_process, args=(job_id,), daemon=True).start()
    return jsonify({"ok": True, "message": "Resuming from last checkpoint"})


@app.route("/api/snipcut/jobs/<job_id>/cleanup", methods=["POST"])
def api_snipcut_cleanup(job_id):
    """Clear large data (transcript, silence gaps) from DB but keep the job record + outputs."""
    conn = get_db()
    try:
        conn.execute(
            "UPDATE snipcut_jobs SET transcript_json = '', silence_gaps_json = '' WHERE id = ?",
            (job_id,)
        )
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/snipcut/jobs/<job_id>", methods=["DELETE"])
def api_snipcut_delete(job_id):
    conn = get_db()
    try:
        conn.execute("DELETE FROM snipcut_jobs WHERE id = ?", (job_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/snipcut/pick-file", methods=["POST"])
def api_snipcut_pick_file():
    """Open a native file dialog and return the selected path."""
    # pywebview windows list
    try:
        windows = webview.windows
        if windows:
            result = windows[0].create_file_dialog(
                webview.OPEN_DIALOG,
                file_types=(f"Video Files ({';'.join(f'*{ext}' for ext in SUPPORTED_VIDEO_EXTS)})",),
            )
            if result and len(result) > 0:
                return jsonify({"path": result[0]})
            return jsonify({"path": None, "cancelled": True})
        # Browser-tab fallback: open macOS Finder file dialog via AppleScript
        r_osa = subprocess.run(
            ["osascript", "-e", 'POSIX path of (choose file with prompt "Select Video / Livestream Recording")'],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if r_osa.returncode == 0 and r_osa.stdout.strip():
            return jsonify({"path": r_osa.stdout.strip()})
        return jsonify({"path": None, "cancelled": True})
    except Exception as e:
        return jsonify({"error": str(e)[:200]}), 500


@app.route("/api/snipcut/pending-file")
def api_snipcut_pending_file():
    """Return the file path passed via 'Open With ClipCutter' if not yet consumed."""
    if _pending_file["path"] and not _pending_file["consumed"]:
        path = _pending_file["path"]
        _pending_file["consumed"] = True
        return jsonify({"path": path})
    return jsonify({"path": None})


# ---------- Rough Cut Studio (Script-Guided Non-Destructive Resolve Export) ----------

ROUGHCUT_CACHE_DIR = APP_DIR / "roughcut"
ROUGHCUT_CACHE_DIR.mkdir(exist_ok=True)
_rc_energy_cache: dict[str, tuple] = {}  # job_id -> (db_array, thresh_db)


def _rc_cache_energy(job_id: str, db_arr, thresh_db: float) -> None:
    _rc_energy_cache.pop(job_id, None)
    _rc_energy_cache[job_id] = (db_arr, thresh_db)
    while len(_rc_energy_cache) > 20:
        _rc_energy_cache.pop(next(iter(_rc_energy_cache)), None)


def _rc_get_energy(job_id: str, wav_path: str):
    """Cached 10ms RMS dB envelope so live UI slider/toggle edits recompute in <20ms."""
    if job_id in _rc_energy_cache:
        return _rc_energy_cache[job_id]
    if wav_path and os.path.exists(wav_path):
        info = rc.load_audio_and_energy(wav_path)
        _rc_cache_energy(job_id, info["db"], info["thresh_db"])
        return _rc_energy_cache[job_id]
    return None, -36.0


def _safe_extract_package_zip(
    zip_path: str | Path,
    dest_dir: Path,
    *,
    max_files: int = 500,
    max_total_bytes: int = 1_500_000_000,
) -> None:
    """Safely extract an uploaded Phase 3 package ZIP with path-traversal, file-count, and size limits."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise ValueError(f"Package ZIP has too many files ({len(infos)} > {max_files}).")
        total_uncompressed = 0
        for info in infos:
            # Skip macOS AppleDouble / metadata noise
            if info.is_dir():
                continue
            total_uncompressed += max(0, int(info.file_size))
            if total_uncompressed > max_total_bytes:
                raise ValueError("Package ZIP exceeds maximum uncompressed size limit (1.5 GB).")
            target = (dest_root / info.filename).resolve()
            if dest_root != target and dest_root not in target.parents:
                raise ValueError(f"Unsafe path in package ZIP: {info.filename}")
        for info in infos:
            if info.is_dir():
                continue
            target = (dest_root / info.filename).resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src_f, open(target, "wb") as out_f:
                shutil.copyfileobj(src_f, out_f)


def _start_with_last_look(job_id: str) -> None:
    """A new video starts on the color look he used last, so the one being prepared is the one he exports. Raw isn't carried over."""
    try:
        with with_db() as conn:
            rows = conn.execute("SELECT id, motion_json FROM roughcut_jobs ORDER BY id = ? DESC, created_at DESC", (job_id,)).fetchall()
        plans = [(r["id"], safe_json(r["motion_json"], {})) for r in rows]
        if not plans or plans[0][0] != job_id or plans[0][1].get("color_look"):
            return
        look = next((p["color_look"] for _, p in plans[1:] if p.get("color_look") in color_eng.COLOR_LOOKS and p["color_look"] != "raw"), "")
        if look:
            _roughcut_update(job_id, motion_json=json.dumps({**plans[0][1], "color_look": look}))
    except Exception as e:  # it starts on Look 1, as before
        log.warning("Couldn't start %s on the last color look: %s", job_id, e)


@cc_work.timed("Rough cut")
def roughcut_process(job_id: str):
    """Background worker: probe -> optional CFR -> chunked GPU Whisper -> script align -> timeline."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return

    video_path = job["video_path"]
    package_dir = (job.get("package_dir") or "").strip()
    script_path = (job.get("script_path") or "").strip()
    script_text = job.get("script_text") or ""
    work_dir = ROUGHCUT_CACHE_DIR / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    wav_path = str(work_dir / "audio_16k.wav")

    try:
        # 0. Scan Phase 3 package folder (or ZIP) if supplied
        package = None
        if package_dir:
            _roughcut_update(job_id, status="probing", progress=3.0, status_message="Scanning Phase 3 package folder…", error_text="")
            if package_dir.lower().endswith(".zip") and os.path.isfile(package_dir):
                unzip_dir = work_dir / "package"
                _safe_extract_package_zip(package_dir, unzip_dir)
                package_dir = str(unzip_dir)
                _roughcut_update(job_id, package_dir=package_dir)
            package = vis.scan_phase3_package(package_dir)
            if not script_path and not script_text.strip() and package.get("script_path"):
                script_path = package["script_path"]
                _roughcut_update(job_id, script_path=script_path)

        # 1. Probe
        _roughcut_update(job_id, status="probing", progress=5.0, status_message="Probing video metadata…", error_text="")
        info = rc.probe_video(video_path)
        _roughcut_update(job_id, video_info_json=json.dumps(info))

        # 2. CFR & Audio Sync (only re-encode video if VFR; lossless -c:v copy if only shifting audio sync!)
        settings = dict(rc.DEFAULT_SETTINGS)
        if job.get("settings_json"):
            try:
                settings.update(json.loads(job["settings_json"]))
            except Exception:
                pass
        audio_sync_ms = int(settings.get("audio_sync_ms", 0) or 0)

        if info["is_vfr"] or audio_sync_ms != 0:
            step_lbl = (
                f"Converting VFR & shifting audio {audio_sync_ms:+d}ms…"
                if (info["is_vfr"] and audio_sync_ms)
                else ("Converting VFR to constant frame rate…" if info["is_vfr"]
                      else f"Syncing audio ({audio_sync_ms:+d}ms, lossless video copy)…")
            )
            _roughcut_update(job_id, status="cfr", progress=10.0, status_message=step_lbl)
            cfr_path, info = rc.ensure_cfr(
                video_path, info,
                audio_sync_ms=audio_sync_ms,
                progress_cb=lambda pct: _roughcut_update(job_id, progress=round(10.0 + 0.20 * pct, 1)),
            )
        else:
            cfr_path = video_path
        # 2b. Fast MediaPipe speaker face probe (~0.2s) for face-safe transparent overlay placement
        try:
            info["speaker_face"] = face_tracker.probe_video_speaker_face(cfr_path, num_samples=6)
        except Exception as _fe:
            log.debug("Speaker face probe skipped: %s", _fe)
        _roughcut_update(job_id, cfr_path=cfr_path, video_info_json=json.dumps(info))

        # 3. Extract script text if file path provided
        if script_path and not script_text.strip():
            script_text = rc.extract_script_from_file(script_path)
            _roughcut_update(job_id, script_text=script_text)

        # 4. Extract 16kHz audio + adaptive silence chunking
        _roughcut_update(job_id, status="transcribing", progress=30.0, status_message="Extracting audio & detecting speech chunks…")
        rc.extract_audio_16k(cfr_path, wav_path)
        audio_info = rc.load_audio_and_energy(wav_path)
        _rc_cache_energy(job_id, audio_info["db"], audio_info["thresh_db"])
        chunks = rc.segment_utterances(audio_info)
        _roughcut_update(job_id, wav_path=wav_path, progress=35.0,
                         status_message=f"Found {len(chunks)} speech chunks — starting local transcription…")

        # 5. Transcribe chunks locally (mlx-whisper GPU -> faster-whisper fallback)
        cfg_now = load_config()
        model_size = cfg_now.get("whisper_model", "small") or "small"
        use_word_align = bool(cfg_now.get("whisperx_word_align", True))
        prompt_vocab = rc.extract_prompt_vocab(script_text)
        chunks, backend_used = rc.transcribe_chunks(
            audio_info, chunks,
            model_size=model_size,
            initial_prompt=prompt_vocab,
            progress_cb=lambda pct, msg: _roughcut_update(
                job_id,
                progress=round(35.0 + (0.45 if use_word_align else 0.55) * pct, 1),
                status_message=msg,
            ),
        )

        # 5b. WhisperX-architecture wav2vec2 20ms CTC forced word alignment (non-destructive)
        align_stats = None
        if use_word_align:
            try:
                chunks, align_stats = aligner.align_chunks(
                    audio_info, chunks,
                    progress_cb=lambda pct, msg: _roughcut_update(
                        job_id,
                        progress=round(80.0 + 0.10 * pct, 1),
                        status_message=msg,
                    ),
                )
                if align_stats and align_stats.get("words_aligned", 0) > 0:
                    backend_used = f"{backend_used} + wav2vec2-20ms"
            except Exception as _ae:
                log.warning("RoughCut %s: WhisperX-CTC alignment skipped (%s); keeping Whisper timestamps", job_id, _ae)

        # 6. Script-guided 3-layer take selection + optional LLM editorial cut pass + visual alignment
        _roughcut_update(job_id, status="analyzing", progress=91.0, status_message="Aligning takes & visual aids against script…")
        analysis = rc.analyze_roughcut(chunks, audio_info, script_text=script_text)
        if align_stats:
            analysis["word_alignment"] = align_stats

        cfg = load_config()
        llm_prov = (cfg.get("llm_editor_provider") or "off").strip().lower()
        if llm_prov != "off":
            analysis["units"], ed_engine = llm_ed.refine_cuts_with_llm(
                analysis["units"],
                provider=llm_prov,
                api_key=cfg.get("llm_editor_api_key") or "",
                model=cfg.get("llm_editor_model") or "",
                script_text=script_text,
                lessons=lessons.examples(),
                progress_cb=lambda pct, msg: _roughcut_update(
                    job_id, progress=round(91.0 + 0.05 * pct, 1), status_message=msg
                ),
            )
            analysis["cut_engine"] = ed_engine
            backend_used = f"{backend_used} + {ed_engine}"
        else:
            analysis["cut_engine"] = "heuristic-v4"
        lessons.keep_sentence_starts(analysis["units"])

        title_card_cfg = title_reel.card_cfg(cfg)
        has_title_card = bool(title_card_cfg["path"] and os.path.isfile(title_card_cfg["path"]))
        visuals_data = (
            vis.align_visuals_to_roughcut(
                package, analysis["units"], info["duration"], title_card_cfg=title_card_cfg
            )
            if (package or has_title_card)
            else {"package_dir": "", "map_source": "", "placements": [], "extra_assets": []}
        )
        title_reel.apply(visuals_data, cfg, analysis["units"])
        subscribe.apply(visuals_data, analysis["units"], cfg)

        settings = dict(rc.DEFAULT_SETTINGS)
        if job.get("settings_json"):
            try:
                settings.update(json.loads(job["settings_json"]))
            except Exception:
                pass

        timeline = rc.build_timeline(
            analysis["units"],
            audio_info["db"],
            analysis["energy_thresh_db"],
            info["duration"],
            fps_num=info["fps_num"],
            fps_den=info["fps_den"],
            pre_pad_ms=int(settings["pre_pad_ms"]),
            post_pad_ms=int(settings["post_pad_ms"]),
            min_silence_ms=int(settings["min_silence_ms"]),
            reorder_suggestions=analysis.get("reorder_suggestions"),
            reorder_to_script=bool(settings.get("reorder_to_script", False)),
        )

        prevet_data = rc.extract_prevet_data(
            analysis["units"],
            audio_info["db"],
            analysis,
            info["duration"],
            min_silence_ms=int(settings["min_silence_ms"]),
        )

        # Fast 1-shot AI Take Verifier + Pass 2 Whole-Video Surviving-Cut Repetition Hunter:
        # 1) Vetoes false-positive continuations ("Number one..." + "Number two...")
        # 2) Audits the entire surviving kept cut (+ script) for missed multi-sentence, bridged, & paraphrased repeats!
        if cfg.get("smart_take_verify", True):
            changed_v, v_note = llm_ed.verify_take_clusters_with_ai(
                analysis["units"],
                prevet_data,
                provider=llm_prov,
                api_key=cfg.get("llm_editor_api_key") or "",
                model=cfg.get("llm_editor_model") or "",
                progress_cb=lambda pct, msg: _roughcut_update(job_id, progress=pct, status_message=msg),
            )
            changed_r, ai_repeat_clusters, r_note = llm_ed.audit_surviving_repetitions_with_ai(
                analysis["units"],
                script_text=script_text,
                provider=llm_prov,
                api_key=cfg.get("llm_editor_api_key") or "",
                model=cfg.get("llm_editor_model") or "",
                progress_cb=lambda pct, msg: _roughcut_update(job_id, progress=pct, status_message=msg),
            )
            if ai_repeat_clusters:
                analysis["ai_repeat_clusters"] = ai_repeat_clusters
            if changed_v or changed_r or ai_repeat_clusters:
                timeline = rc.build_timeline(
                    analysis["units"],
                    audio_info["db"],
                    analysis["energy_thresh_db"],
                    info["duration"],
                    fps_num=info["fps_num"],
                    fps_den=info["fps_den"],
                    pre_pad_ms=int(settings["pre_pad_ms"]),
                    post_pad_ms=int(settings["post_pad_ms"]),
                    min_silence_ms=int(settings["min_silence_ms"]),
                    reorder_suggestions=analysis.get("reorder_suggestions"),
                    reorder_to_script=bool(settings.get("reorder_to_script", False)),
                )
                prevet_data = rc.extract_prevet_data(
                    analysis["units"],
                    audio_info["db"],
                    analysis,
                    info["duration"],
                    min_silence_ms=int(settings["min_silence_ms"]),
                    ai_repeat_clusters=ai_repeat_clusters,
                )
                notes = [n for n in (v_note if changed_v else "", r_note if (changed_r or ai_repeat_clusters) else "") if n]
                if notes:
                    analysis["cut_engine"] = f"{analysis.get('cut_engine', 'heuristic-v4')} + {' + '.join(notes)}"
                backend_used = f"{backend_used} + take-ai"

        _start_with_last_look(job_id)
        _roughcut_update(
            job_id,
            status="ready",
            progress=100.0,
            status_message="Ready for review",
            backend_used=backend_used,
            settings_json=json.dumps(settings),
            analysis_json=json.dumps(analysis),
            timeline_json=json.dumps(timeline),
            visuals_json=json.dumps(visuals_data),
            prevet_json=json.dumps(prevet_data),
        )
        log.info("RoughCut %s ready (%s): %.1fs -> %.1fs (-%.1f%%, %d clips)",
                 job_id, backend_used, timeline["raw_duration"],
                 timeline["kept_duration"], timeline["cut_pct"], timeline["clip_count"])
        # Silently pre-bake this video's Studio Color Grade in background while Tevis reviews takes & Motion Graphics!
        try:
            with with_db() as _conn:
                _jrow = row_to_dict(_conn.execute("SELECT cfr_path, video_path, motion_json FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
            if _jrow:
                _src = (_jrow.get("cfr_path") or "").strip()
                if not _src or not os.path.exists(_src):
                    _src = (_jrow.get("video_path") or "").strip()
                _mdata = json.loads(_jrow.get("motion_json") or "{}")
                _look = color_eng.normalize_look_id(_mdata.get("color_look") or color_eng.DEFAULT_COLOR_LOOK)
                if _src and os.path.exists(_src) and _look != "raw":
                    color_eng.start_background_prebake(_src, _look)
        except Exception as _pe:
            log.debug("Background color pre-bake skip for %s: %s", job_id, _pe)
    except Exception as e:
        cc_work.failed()
        log.exception("RoughCut %s failed", job_id)
        _roughcut_update(job_id, status="error", error_text=str(e)[:400], status_message="Failed")


def _resolve_project_roughcut_inputs(p: dict) -> tuple:
    """Resolve (package_dir, script_path, script_text) from a Producer card, auto-discovering scripts in Phase 3 folders."""
    checklist = p.get("checklist") or {}
    raw_pkg = (p.get("folder_path") or "").strip()
    if not raw_pkg:
        vis_ref = (checklist.get("visuals", {}).get("path_or_url") or "").strip()
        if vis_ref and not vis_ref.lower().startswith(("http://", "https://")):
            raw_pkg = vis_ref
    package_dir = ""
    if raw_pkg:
        pkg_p = Path(raw_pkg).expanduser()
        if pkg_p.exists():
            package_dir = str(pkg_p.resolve())

    script_path = ""
    for cand in (
        p.get("script_path"),
        checklist.get("script", {}).get("path_or_url"),
        p.get("pdf_path"),
    ):
        c_str = (cand or "").strip()
        if c_str and not c_str.lower().startswith(("http://", "https://")):
            cp = Path(c_str).expanduser()
            if cp.is_file():
                script_path = str(cp.resolve())
                break

    script_text = (p.get("script_text") or "").strip()
    if package_dir and os.path.isdir(package_dir) and (not script_path or not script_text):
        found = pipe.find_script_in_phase3_folder(package_dir)
        found_doc = found.get("doc_path") or ""
        found_pdf = found.get("pdf_path") or ""
        if not script_path:
            script_path = found_doc or found_pdf or ""
        if not script_text and (found_doc or found_pdf):
            script_text = pipe.extract_text_from_uploaded_doc(found_doc or found_pdf) or ""

    return package_dir, script_path, script_text


def _hydrate_project_roughcut(p):
    if not p:
        return p
    rc_job = None
    if p.get("roughcut_job_id"):
        with with_db() as conn:
            row = conn.execute(
                "SELECT id, status, progress, status_message, video_filename, fcpxml_path FROM roughcut_jobs WHERE id = ?",
                (p["roughcut_job_id"],),
            ).fetchone()
            rc_job = dict(row) if row else None
    p["roughcut_job"] = rc_job
    return p


def _link_roughcut_job_to_project(project_id: str, job_id: str, video_path: str, video_name: str):
    """Link a newly started Rough Cut job to its Studio Card and advance stage to Editing & Animations."""
    _producer_update(
        project_id,
        roughcut_job_id=job_id,
        status="cutting",
        status_message=f"Attached {video_name} → Rough Cut Studio analyzing with script & slides…",
    )
    pipe.update_checklist_item(
        project_id,
        "raw_video",
        done=True,
        source="upload",
        path_or_url=video_path,
        label=video_name,
        auto_advance=True,
        cascade_prior=True,
    )
    # Guarantee card stage reflects Editing & Animations when starting Rough Cut from pre-prod
    proj = prod.get_project(project_id)
    if proj and (proj.get("stage") or "idea") in ("idea", "scripting", "ready_to_record"):
        pipe.sync_stage_everywhere("editing", project_id=project_id, cascade_checklist=False)


@app.route("/api/roughcut/jobs", methods=["POST"])
def api_roughcut_create():
    data = request.json or {}
    raw_video = (data.get("video_path") or "").strip()
    if not raw_video:
        return jsonify({"error": "video_path is required"}), 400
    try:
        resolved_video = resolve_user_path(raw_video)
    except FileNotFoundError as e:
        return jsonify({"error": f"Video not found: {e}"}), 400

    video_path = str(resolved_video)
    if not video_path.lower().endswith(SUPPORTED_VIDEO_EXTS):
        return jsonify({"error": f"Unsupported video format. Accepted: {', '.join(SUPPORTED_VIDEO_EXTS)}"}), 400

    producer_project_id = (data.get("producer_project_id") or "").strip()
    linked_proj = prod.get_project(producer_project_id) if producer_project_id else None
    card_pkg, card_script_path, card_script_text = _resolve_project_roughcut_inputs(linked_proj) if linked_proj else ("", "", "")

    raw_package = (data.get("package_dir") or "").strip()
    package_dir = ""
    if raw_package:
        p_exp = Path(raw_package).expanduser()
        if not p_exp.exists():
            return jsonify({"error": f"Package folder/ZIP not found: {raw_package}"}), 400
        package_dir = str(p_exp.resolve())
    elif card_pkg:
        package_dir = card_pkg

    raw_script_path = (data.get("script_path") or "").strip()
    script_path = ""
    if raw_script_path:
        try:
            script_path = str(resolve_user_path(raw_script_path))
        except FileNotFoundError as e:
            return jsonify({"error": f"Script file not found: {e}"}), 400
    elif card_script_path:
        script_path = card_script_path

    script_text = (data.get("script_text") or "").strip() or card_script_text
    settings = dict(rc.DEFAULT_SETTINGS)
    if "audio_sync_ms" in data:
        try:
            settings["audio_sync_ms"] = max(-2000, min(2000, int(data["audio_sync_ms"])))
        except (ValueError, TypeError):
            pass
    job_id = uuid.uuid4().hex[:12]

    with with_db() as conn:
        conn.execute(
            "INSERT INTO roughcut_jobs (id, video_path, video_filename, package_dir, script_path, script_text, status, stage, settings_json) "
            "VALUES (?, ?, ?, ?, ?, ?, 'queued', 'editing', ?)",
            (job_id, video_path, resolved_video.name, package_dir, script_path, script_text, json.dumps(settings)),
        )
        conn.commit()

    updated_project = None
    if linked_proj:
        _link_roughcut_job_to_project(linked_proj["id"], job_id, video_path, resolved_video.name)
        updated_project = _hydrate_project_roughcut(prod.get_project(linked_proj["id"]))

    if not data.get("skip_worker"):
        threading.Thread(target=roughcut_process, args=(job_id,), daemon=True).start()
    resp = {"ok": True, "job_id": job_id}
    if updated_project:
        resp["producer_project_id"] = linked_proj["id"]
        resp["project"] = updated_project
    return jsonify(resp)


@app.route("/api/roughcut/jobs", methods=["GET"])
def api_roughcut_list():
    with with_db() as conn:
        rows = rows_to_list(conn.execute(
            "SELECT id, video_filename, script_path, status, stage, tags_json, progress, status_message, error_text, "
            "backend_used, fcpxml_path, srt_path, video_info_json, timeline_json, created_at "
            "FROM roughcut_jobs ORDER BY created_at DESC LIMIT 30"
        ).fetchall())
        linked_rows = rows_to_list(conn.execute(
            "SELECT id, ticker, title, stage, roughcut_job_id FROM producer_projects "
            "WHERE roughcut_job_id IS NOT NULL AND TRIM(roughcut_job_id) != ''"
        ).fetchall())
    linked_by_rc = {
        (lr.get("roughcut_job_id") or "").strip(): {
            "id": lr["id"],
            "ticker": lr.get("ticker") or "",
            "title": lr.get("title") or "",
            "stage": lr.get("stage") or "editing",
        }
        for lr in linked_rows
    }
    jobs = []
    for r in rows:
        tl = {}
        vi = {}
        try:
            tl = json.loads(r.pop("timeline_json") or "{}")
        except Exception:
            pass
        try:
            vi = json.loads(r.pop("video_info_json") or "{}")
        except Exception:
            pass
        try:
            r["tags"] = json.loads(r.pop("tags_json") or "[]")
        except Exception:
            r["tags"] = []
        if not (r.get("stage") or "").strip():
            r["stage"] = "packaging" if (r.get("fcpxml_path") or "").strip() else "editing"
        r["raw_duration"] = tl.get("raw_duration") or vi.get("duration") or 0
        r["kept_duration"] = tl.get("kept_duration") or 0
        r["cut_pct"] = tl.get("cut_pct") or 0
        r["clip_count"] = tl.get("clip_count") or 0
        r["is_vfr"] = vi.get("is_vfr", False)
        r["has_script"] = bool(r.get("script_path"))
        cb = mot.compute_job_cache_bytes(ROUGHCUT_CACHE_DIR / r["id"])
        r["cache_bytes"] = cb
        r["cache_size_label"] = mot.format_bytes(cb)
        r["linked_project"] = linked_by_rc.get(r["id"])
        jobs.append(r)
    return jsonify({"jobs": jobs})


@app.route("/api/roughcut/jobs/<job_id>", methods=["GET"])
def api_roughcut_get(job_id):
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
        linked_proj = row_to_dict(conn.execute(
            "SELECT id, ticker, title, stage, folder_path FROM producer_projects WHERE roughcut_job_id = ? LIMIT 1",
            (job_id,),
        ).fetchone()) if job else None
    if not job:
        return jsonify({"error": "Rough cut job not found"}), 404

    def _loads(s, default):
        try:
            return json.loads(s) if s else default
        except Exception:
            return default

    analysis = _loads(job.pop("analysis_json", ""), {})
    timeline = _loads(job.pop("timeline_json", ""), {})
    video_info = _loads(job.pop("video_info_json", ""), {})
    visuals_data = _loads(job.pop("visuals_json", ""), {"package_dir": "", "map_source": "", "placements": [], "extra_assets": []})
    title_reel.apply(visuals_data, load_config(), analysis.get("units"))
    subscribe.apply(visuals_data, analysis.get("units"), load_config())
    prevet_data = _loads(job.pop("prevet_json", ""), None)
    motion_data = _load_job_motion(job, visuals_data, analysis_units=analysis.get("units"))
    job.pop("motion_json", None)
    settings = {**rc.DEFAULT_SETTINGS, **_loads(job.pop("settings_json", ""), {})}
    # Lazily generate prevet waveform/cluster data for existing jobs created before Pre-Vet Studio
    if job.get("status") == "ready" and not prevet_data and analysis.get("units"):
        db_arr, _ = _rc_get_energy(job_id, job.get("wav_path", ""))
        prevet_data = rc.extract_prevet_data(
            analysis["units"],
            db_arr,
            analysis,
            float(video_info.get("duration") or 0.0),
            min_silence_ms=int(settings.get("min_silence_ms", 720)),
        )
        _roughcut_update(job_id, prevet_json=json.dumps(prevet_data))
    # Don't send raw script_text blob unless needed; send script_preview & has_script
    script_text = job.pop("script_text", "") or ""
    job["has_script"] = bool(script_text.strip()) or bool(analysis.get("has_script"))
    job["video_info"] = video_info
    job["settings"] = settings
    job["units"] = analysis.get("units", [])
    job["reorder_suggestions"] = analysis.get("reorder_suggestions", [])
    job["script_sentence_count"] = analysis.get("script_sentence_count", 0)
    job["timeline"] = timeline
    job["visuals"] = visuals_data
    job["prevet"] = prevet_data or {"dead_spaces": [], "take_clusters": [], "preroll_sec": 0.0, "auto_stumble_count": 0, "auto_stumble_sec": 0.0}
    job["motion"] = motion_data
    job["motion_render_state"] = _motion_render_state.get(job_id) or {"running": False, "done": 0, "total": 0, "message": "", "error": ""}
    cb = mot.compute_job_cache_bytes(ROUGHCUT_CACHE_DIR / job_id)
    job["cache_bytes"] = cb
    job["cache_size_label"] = mot.format_bytes(cb)
    job["music_tracks"] = mot.list_music_tracks()
    job["linked_project"] = linked_proj
    return jsonify(job)


@app.route("/api/roughcut/jobs/<job_id>/edits", methods=["PUT"])
def api_roughcut_edits(job_id):
    """Apply unit keep/cut toggles or timing/reorder slider changes and recompute timeline."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if job["status"] != "ready":
        return jsonify({"error": "Job is not ready for editing yet"}), 400

    analysis = json.loads(job["analysis_json"] or "{}")
    video_info = json.loads(job["video_info_json"] or "{}")
    settings = {**rc.DEFAULT_SETTINGS, **json.loads(job["settings_json"] or "{}")}
    units = analysis.get("units", [])
    uid_map = {u["uid"]: u for u in units}

    # Unit keep/cut updates: {uid: bool} or list of {uid, keep}
    unit_updates = data.get("unit_updates")
    if isinstance(unit_updates, dict):
        for k, val in unit_updates.items():
            u = uid_map.get(int(k))
            if u is not None:
                u["keep"] = bool(val)
                if not u["keep"] and not u.get("cut_category"):
                    u["cut_category"] = "manual"
                    u["cut_reason"] = "Manually cut"
                elif u["keep"] and u.get("cut_category") == "manual":
                    u["cut_category"] = ""
                    u["cut_reason"] = ""
    elif isinstance(unit_updates, list):
        for item in unit_updates:
            u = uid_map.get(int(item["uid"]))
            if u is not None:
                u["keep"] = bool(item["keep"])
                if not u["keep"] and not u.get("cut_category"):
                    u["cut_category"] = "manual"
                    u["cut_reason"] = "Manually cut"
                elif u["keep"] and u.get("cut_category") == "manual":
                    u["cut_category"] = ""
                    u["cut_reason"] = ""

    # Slider / settings updates
    new_settings = data.get("settings") or {}
    for key in ("pre_pad_ms", "post_pad_ms", "min_silence_ms"):
        if key in new_settings:
            settings[key] = max(0, min(2000, int(new_settings[key])))
    if "reorder_to_script" in new_settings:
        settings["reorder_to_script"] = bool(new_settings["reorder_to_script"])

    db_arr, thresh_db = _rc_get_energy(job_id, job.get("wav_path", ""))
    prevet_data = json.loads(job.get("prevet_json") or "{}")
    if not prevet_data or "min_silence_ms" in new_settings:
        prevet_data = _rc_carry_prevet_decisions(prevet_data, rc.extract_prevet_data(
            units, db_arr, analysis, float(video_info.get("duration", 0)),
            min_silence_ms=int(settings["min_silence_ms"]),
        ))
    timeline = rc.build_timeline(
        units,
        db_arr,
        analysis.get("energy_thresh_db", thresh_db),
        float(video_info.get("duration", 0)),
        fps_num=int(video_info.get("fps_num", 30)),
        fps_den=int(video_info.get("fps_den", 1)),
        pre_pad_ms=int(settings["pre_pad_ms"]),
        post_pad_ms=int(settings["post_pad_ms"]),
        min_silence_ms=int(settings["min_silence_ms"]),
        reorder_suggestions=analysis.get("reorder_suggestions"),
        reorder_to_script=bool(settings.get("reorder_to_script", False)),
        keep_silence_ranges=_rc_keep_silence_ranges(prevet_data),
    )
    _roughcut_update(
        job_id,
        analysis_json=json.dumps(analysis),
        settings_json=json.dumps(settings),
        timeline_json=json.dumps(timeline),
        prevet_json=json.dumps(prevet_data),
    )
    return jsonify({"ok": True, "settings": settings, "timeline": timeline, "units": units, "prevet": prevet_data})


@app.route("/api/roughcut/jobs/<job_id>/reset", methods=["POST"])
def api_roughcut_reset(job_id):
    """Reset all manual keep/cut overrides back to auto-detected state."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    analysis = json.loads(job["analysis_json"] or "{}")
    video_info = json.loads(job["video_info_json"] or "{}")
    settings = dict(rc.DEFAULT_SETTINGS)
    units = analysis.get("units", [])
    for u in units:
        u["keep"] = bool(u.get("auto_keep", True))
        if u["cut_category"] == "manual":
            u["cut_category"] = ""
            u["cut_reason"] = ""

    db_arr, thresh_db = _rc_get_energy(job_id, job.get("wav_path", ""))
    timeline = rc.build_timeline(
        units,
        db_arr,
        analysis.get("energy_thresh_db", thresh_db),
        float(video_info.get("duration", 0)),
        fps_num=int(video_info.get("fps_num", 30)),
        fps_den=int(video_info.get("fps_den", 1)),
        pre_pad_ms=int(settings["pre_pad_ms"]),
        post_pad_ms=int(settings["post_pad_ms"]),
        min_silence_ms=int(settings["min_silence_ms"]),
        reorder_suggestions=analysis.get("reorder_suggestions"),
        reorder_to_script=False,
    )
    prevet_data = rc.extract_prevet_data(
        units, db_arr, analysis, float(video_info.get("duration", 0)),
        min_silence_ms=int(settings["min_silence_ms"]),
    )
    _roughcut_update(
        job_id,
        analysis_json=json.dumps(analysis),
        settings_json=json.dumps(settings),
        timeline_json=json.dumps(timeline),
        prevet_json=json.dumps(prevet_data),
    )
    return jsonify({"ok": True, "settings": settings, "timeline": timeline, "units": units, "prevet": prevet_data})


def _rc_carry_prevet_decisions(old: dict, new: dict) -> dict:
    """Re-detect silences for a new threshold without discarding the user's Pre-Vet choices."""
    if not old:
        return new
    old_spaces = old.get("dead_spaces") or []
    for space in new.get("dead_spaces") or []:
        s0, s1 = float(space["start"]), float(space["end"])
        for prev in old_spaces:
            p0, p1 = float(prev["start"]), float(prev["end"])
            if min(s1, p1) - max(s0, p0) > 0.5 * min(s1 - s0, p1 - p0):
                space["action"] = prev.get("action", space.get("action"))
                break
    # Take clusters do not depend on the silence threshold and hold trims, picks and deletions.
    return {**new, "take_clusters": old.get("take_clusters") or new.get("take_clusters") or []}


def _rc_keep_silence_ranges(prevet_data) -> list[tuple[float, float]]:
    if not prevet_data:
        return []
    return [
        (float(s["start"]), float(s["end"]))
        for s in (prevet_data.get("dead_spaces") or [])
        if s.get("action") == "keep"
    ]


@app.route("/api/roughcut/jobs/<job_id>/prevet", methods=["PUT"])
def api_roughcut_prevet_update(job_id):
    """Apply Pre-Vet Studio dead-space decisions or multi-take selections and rebuild timeline."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if job["status"] != "ready":
        return jsonify({"error": "Job is not ready yet"}), 400

    analysis = json.loads(job.get("analysis_json") or "{}")
    video_info = json.loads(job.get("video_info_json") or "{}")
    settings = {**rc.DEFAULT_SETTINGS, **json.loads(job.get("settings_json") or "{}")}
    prevet = json.loads(job.get("prevet_json") or "{}")
    units = analysis.get("units") or []
    uid_map = {u["uid"]: u for u in units}
    db_arr, thresh_db = _rc_get_energy(job_id, job.get("wav_path", ""))

    if not prevet:
        prevet = rc.extract_prevet_data(
            units, db_arr, analysis, float(video_info.get("duration") or 0.0),
            min_silence_ms=int(settings.get("min_silence_ms", 720)),
        )

    def _sync_ds_units(ds_item):
        is_keep = (ds_item.get("action") == "keep")
        for uid in ds_item.get("unit_ids") or []:
            u = uid_map.get(int(uid))
            if u is not None:
                u["keep"] = is_keep

    action = data.get("action") or ""
    if action == "silence_toggle":
        sid = data.get("id")
        item = next((s for s in (prevet.get("dead_spaces") or []) if s["id"] == sid), None)
        if item:
            if data.get("sil_action") in ("keep", "delete"):
                item["action"] = data["sil_action"]
            else:
                item["action"] = "keep" if item.get("action", "delete") == "delete" else "delete"
            _sync_ds_units(item)
    elif action == "silence_bulk":
        mode_b = data.get("mode") or "delete_flat"
        for s in (prevet.get("dead_spaces") or []):
            if mode_b == "delete_flat":
                if not s.get("has_spike"):
                    s["action"] = "delete"
                    _sync_ds_units(s)
            elif mode_b == "delete_all":
                s["action"] = "delete"
                _sync_ds_units(s)
            elif mode_b == "keep_all":
                s["action"] = "keep"
                _sync_ds_units(s)
    elif action == "take_trim":
        cid = data.get("cluster_id")
        tid = data.get("take_id")
        cl = next((c for c in (prevet.get("take_clusters") or []) if c["id"] == cid), None)
        if not cl:
            return jsonify({"error": "Take cluster not found"}), 404
        tk = next((t for t in (cl.get("takes") or []) if t["id"] == tid), None)
        if not tk:
            return jsonify({"error": "Take not found"}), 404
        vid_dur = float(video_info.get("duration") or 99999.0)
        ds_sec = float(data.get("delta_start_sec") or 0.0)
        de_sec = float(data.get("delta_end_sec") or 0.0)
        new_s = max(0.0, round(float(tk["start"]) + ds_sec, 3))
        new_e = min(vid_dur, round(float(tk["end"]) + de_sec, 3))
        if new_e < new_s + 0.35:
            if ds_sec != 0.0:
                new_s = max(0.0, round(new_e - 0.35, 3))
            else:
                new_e = min(vid_dur, round(new_s + 0.35, 3))
        tk["start"] = new_s
        tk["end"] = new_e
        tk["dur"] = round(new_e - new_s, 2)
        uids = tk.get("unit_ids") or []
        if uids:
            u_first = uid_map.get(int(uids[0]))
            u_last = uid_map.get(int(uids[-1]))
            if u_first is not None:
                u_first["start"] = new_s
                u_first["manual_start"] = new_s
            if u_last is not None:
                u_last["end"] = new_e
                u_last["manual_end"] = new_e
    elif action == "take_delete":
        cid = data.get("cluster_id")
        tid = data.get("take_id")
        cl = next((c for c in (prevet.get("take_clusters") or []) if c["id"] == cid), None)
        if not cl:
            return jsonify({"error": "Take cluster not found"}), 404
        tk = next((t for t in (cl.get("takes") or []) if t["id"] == tid), None)
        if not tk:
            return jsonify({"error": "Take not found"}), 404
        is_del = bool(data.get("deleted", True))
        tk["deleted"] = is_del
        if is_del:
            tk["checked"] = False
            # If only 1 non-deleted take remains and none are checked, auto-check that remaining take
            alive = [t for t in (cl.get("takes") or []) if not t.get("deleted")]
            if len(alive) == 1 and not any(t.get("checked") for t in alive):
                alive[0]["checked"] = True
                for uid in alive[0].get("unit_ids") or []:
                    u_a = uid_map.get(int(uid))
                    if u_a is not None:
                        u_a["keep"] = True
                        if u_a.get("cut_category") == "manual":
                            u_a["cut_category"] = ""
                            u_a["cut_reason"] = ""
            # Advance active_tab to a remaining non-deleted take when possible
            alive_idxs = [i for i, t in enumerate(cl.get("takes") or []) if not t.get("deleted")]
            if alive_idxs:
                cl["active_tab"] = alive_idxs[-1]
        for uid in tk.get("unit_ids") or []:
            u = uid_map.get(int(uid))
            if u is not None:
                if is_del:
                    u["keep"] = False
                    u["cut_category"] = "manual"
                    u["cut_reason"] = "Deleted in Pre-Vet Take Selector"
                else:
                    u["keep"] = bool(tk.get("checked"))
                    if u["keep"] and u.get("cut_category") == "manual":
                        u["cut_category"] = ""
                        u["cut_reason"] = ""
    elif action == "take_decision":
        cid = data.get("cluster_id")
        cl = next((c for c in (prevet.get("take_clusters") or []) if c["id"] == cid), None)
        if not cl:
            return jsonify({"error": "Take cluster not found"}), 404
        if "active_tab" in data and data["active_tab"] is not None:
            cl["active_tab"] = max(0, min(len(cl["takes"]) - 1, int(data["active_tab"])))
        if "deleted_take_ids" in data and isinstance(data["deleted_take_ids"], list):
            del_set = set(data["deleted_take_ids"])
            for t in cl["takes"]:
                t["deleted"] = (t["id"] in del_set)
        if "checked_take_ids" in data and isinstance(data["checked_take_ids"], list):
            checked_set = set(data["checked_take_ids"])
            for t in cl["takes"]:
                is_checked = (t["id"] in checked_set) and (not t.get("deleted"))
                t["checked"] = is_checked
                for uid in t.get("unit_ids") or []:
                    u = uid_map.get(int(uid))
                    if u is not None:
                        u["keep"] = bool(t["checked"])
                        if not u["keep"] and not u.get("cut_category"):
                            u["cut_category"] = "manual"
                            u["cut_reason"] = "Deleted in Pre-Vet Take Selector" if t.get("deleted") else "Rejected in Pre-Vet Take Selector"
                        elif u["keep"] and u.get("cut_category") == "manual":
                            u["cut_category"] = ""
                            u["cut_reason"] = ""
        if "decided" in data:
            cl["decided"] = bool(data["decided"])
        if "sent_to_v2" in data:
            cl["sent_to_v2"] = bool(data["sent_to_v2"])

    timeline = rc.build_timeline(
        units,
        db_arr,
        analysis.get("energy_thresh_db", thresh_db),
        float(video_info.get("duration") or 0.0),
        fps_num=int(video_info.get("fps_num", 30)),
        fps_den=int(video_info.get("fps_den", 1)),
        pre_pad_ms=int(settings["pre_pad_ms"]),
        post_pad_ms=int(settings["post_pad_ms"]),
        min_silence_ms=int(settings["min_silence_ms"]),
        reorder_suggestions=analysis.get("reorder_suggestions"),
        reorder_to_script=bool(settings.get("reorder_to_script", False)),
        keep_silence_ranges=_rc_keep_silence_ranges(prevet),
    )

    _roughcut_update(
        job_id,
        analysis_json=json.dumps(analysis),
        timeline_json=json.dumps(timeline),
        prevet_json=json.dumps(prevet),
    )
    return jsonify({"ok": True, "prevet": prevet, "timeline": timeline, "units": units})


# ---------- Motion Graphics Studio (Step 3: Royal Navy & Gold Local Remotion + A3 Music) ----------

_motion_render_state: dict[str, dict] = {}
_motion_render_cancels: dict[str, threading.Event] = {}
_motion_render_procs: dict = {}
_motion_render_start_lock = threading.Lock()


def _load_job_motion(job: dict, visuals_data=None, analysis_units=None) -> dict:
    cfg = load_config()
    default_motion = {
        "cues": [],
        "density": cfg.get("motion_density") or "high",
        "music_mode": cfg.get("motion_music_mode") or "off",
        "music_track": cfg.get("motion_music_track") or "01_Royal_Ambient_Piano.wav",
        "style_preset": "",
        "director_used": "",
        "phase3_modes": {},
    }
    motion = dict(default_motion)
    try:
        raw = json.loads(job.get("motion_json") or "{}")
        if isinstance(raw, dict):
            motion.update(raw)
    except Exception:
        pass
    if visuals_data is None:
        try:
            visuals_data = json.loads(job.get("visuals_json") or "{}")
        except Exception:
            visuals_data = {}
    placements = (visuals_data or {}).get("placements") or []
    p3_items, p3_modes = mot.classify_phase3_placements(placements, motion.get("phase3_modes"))
    motion["phase3_modes"] = p3_modes
    motion["phase3_items"] = p3_items
    motion["director_version"] = cfg.get("motion_director_version") or "v1"
    effective_style = resolve_motion_style(cfg, motion.get("style_preset") or "")
    motion["style_presets"] = [
        {"id": p["id"], "name": p["name"], "tagline": p.get("tagline", ""), "builtin": bool(p.get("builtin", True))}
        for p in list_all_motion_presets(cfg)
    ]
    motion["channel_default_preset_id"] = (cfg.get("motion_style") or {}).get("preset_id") or "royal_navy_gold"
    # Reconcile cue statuses with completed files on disk whenever no worker is actively rendering
    # (recovers clips finished right before an app close/crash, cleans *.rendering.* temp files, clears stuck badges).
    jid = job.get("id") or ""
    is_running = bool((_motion_render_state.get(jid) or {}).get("running"))
    if jid and not is_running and (motion.get("cues") or []):
        out_dir = ROUGHCUT_CACHE_DIR / jid / "motion"
        mot.reconcile_motion_cues_with_disk(
            motion["cues"], out_dir, is_running=False, verify_probe=False, motion_style=effective_style
        )
    # Run lightweight (<3ms) read-only fact-check audit if not yet attached so Step 3 always shows date/stat status
    if (motion.get("cues") or []) and not motion.get("fact_audit"):
        try:
            _units = analysis_units
            if not _units and job.get("analysis_json"):
                _units = (json.loads(job.get("analysis_json") or "{}")).get("units") or []
            if _units:
                motion["fact_audit"] = mot.audit_motion_cues_against_transcript(
                    motion["cues"], _units, auto_heal_stale_years=False, script_text=_get_job_script_text(job),
                    approvals=motion.get("fact_approvals"),
                )
        except Exception:
            pass
    _check_motion_facts(job, motion, analysis_units)
    return motion


def _check_motion_facts(job: dict, motion: dict, units=None) -> None:
    """Refresh every cue's verdict. Stored ones are never trusted: the cut, script or text may have changed."""
    if not motion.get("cues"):
        return
    if units is None:
        try:
            units = (json.loads(job.get("analysis_json") or "{}")).get("units") or []
        except ValueError:
            units = []
    script = _get_job_script_text(job)
    mot.check_cue_facts(motion["cues"], units, script, motion.get("fact_approvals"))
    labels.review(motion["cues"], units, script)


def _get_job_script_text(job: dict) -> str:
    """Resolve the approved recording script text for a Rough Cut job (reading from script_path if needed)."""
    txt = str(job.get("script_text") or "").strip()
    if txt:
        return txt
    sp = str(job.get("script_path") or "").strip()
    if sp and os.path.isfile(sp):
        try:
            txt = (rc.extract_script_from_file(sp) or "").strip()
            if txt and job.get("id"):
                _roughcut_update(job["id"], script_text=txt)
            return txt
        except Exception:
            pass
    return ""


def _save_job_motion(job_id: str, motion: dict) -> None:
    """Persist motion_json (omitting transient UI-computed fields)."""
    transient = {"phase3_items", "style_presets", "channel_default_preset_id", "director_version"}
    to_save = {k: v for k, v in motion.items() if k not in transient}
    to_save["cues"] = [{k: v for k, v in c.items() if k != "fact"} for c in motion.get("cues") or []]
    _roughcut_update(job_id, motion_json=json.dumps(to_save))


@app.route("/api/roughcut/motion/music", methods=["GET"])
def api_motion_music_list():
    tracks = mot.list_music_tracks()
    return jsonify({
        "tracks": tracks,
        "music_dir": str(mot.MOTION_MUSIC_DIR),
        "engine_ready": mot.find_motion_engine_dir() is not None,
    })


@app.route("/api/roughcut/motion/open-music-folder", methods=["POST"])
def api_motion_open_music_folder():
    mot.ensure_motion_audio_library()
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(mot.MOTION_MUSIC_DIR)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return jsonify({"ok": True, "path": str(mot.MOTION_MUSIC_DIR)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/roughcut/jobs/<job_id>/motion/prompt", methods=["POST"])
def api_motion_prompt(job_id):
    """Return the exact copy-paste AI Visual Director prompt for Zero-API workflow (ChatGPT/Claude)."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    analysis = json.loads(job.get("analysis_json") or "{}")
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    motion = _load_job_motion(job, visuals_data)
    density = (data.get("density") or motion.get("density") or "high").strip().lower()
    units = analysis.get("units", [])
    cfg = load_config()
    subscribe.apply(visuals_data, units, cfg)
    hybrid = mot.build_hybrid_context(visuals_data.get("placements") or [], motion["phase3_modes"], units)
    prompt = mot.build_director_prompt(
        units,
        density=density,
        reserved_windows=hybrid["reserved_windows"],
        upgrade_briefs=hybrid["upgrade_briefs"],
        template_rules=lessons.graphics_rules(cfg.get("motion_template_rules")),
        default_duration_sec=(cfg.get("motion_style") or {}).get("default_duration_sec"),
        script_text=_get_job_script_text(job),
    )
    if not prompt:
        return jsonify({"error": "No kept speech found in transcript yet."}), 400
    return jsonify({"ok": True, "prompt": prompt, "density": density})


def _store_motion_plan(job_id: str, data: dict, units: list, visuals_data: dict, hybrid: dict, ai_cues: list,
                       director_used: str, density: str, v2: Optional[dict] = None) -> dict:
    """Merge a new plan with what Tevis owns, check its facts and save it. `v2` holds director v2's extra fields."""
    # Reload fresh DB motion plan after the AI call so concurrent edits (style_preset, music, custom cues) survive
    with with_db() as conn:
        fresh_job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not fresh_job:
        raise LookupError("Rough Cut job was deleted while generating motion cues")
    fresh_motion = _load_job_motion(fresh_job, visuals_data, analysis_units=units)
    custom_cues_kept = [
        c for c in (fresh_motion.get("cues") or [])
        if isinstance(c, dict) and (_survives_rerun(c) if v2 else c.get("user_custom")) and not any(x.get("id") == c.get("id") for x in ai_cues)
    ]
    if v2:
        # An edit Tevis made while the director was working wins over a new graphic in the same place.
        ai_cues = [c for c in ai_cues if not any(
            k.get("enabled", True) and float(k["start_sec"]) < c["end_sec"] and float(k["end_sec"]) > c["start_sec"]
            for k in custom_cues_kept)]

    cues = mot.weave_cues_with_framed_phase3(ai_cues, hybrid["framed_cues"], previous_cues=fresh_motion.get("cues"))
    if custom_cues_kept:
        existing_ids = {c.get("id") for c in cues}
        cues.extend(c for c in custom_cues_kept if c.get("id") not in existing_ids)
        cues.sort(key=lambda c: float(c.get("start_sec") or 0.0))
    # Apply MediaPipe face-safe overlay side automatically when speaker sits off-center
    sp_face = (json.loads(fresh_job.get("video_info_json") or "{}")).get("speaker_face") or {}
    safe_side = sp_face.get("safe_overlay_side")
    if sp_face.get("detected") and safe_side in ("left", "right"):
        for _c in cues:
            if _c.get("template") in ("checklist_overlay", "drawdown_overlay", "risk_alert_overlay", "ticker_bug_overlay"):
                _p = dict(_c.get("props") or {})
                if not _p.get("overlaySide"):
                    _p["overlaySide"] = safe_side
                    _c["props"] = _p
    fresh_motion["cues"] = cues
    fresh_motion["fact_audit"] = mot.audit_motion_cues_against_transcript(
        cues, units, auto_heal_stale_years=True, script_text=_get_job_script_text(fresh_job),
        approvals=fresh_motion.get("fact_approvals"),
    )
    _check_motion_facts(fresh_job, fresh_motion, units)
    fresh_motion["density"] = density
    fresh_motion["director_used"] = director_used
    fresh_motion["phase3_modes"] = hybrid["phase3_modes"]
    fresh_motion["phase3_items"] = hybrid["phase3_items"]
    if v2:
        fresh_motion.update(v2)
    elif not data.get("frame_only"):  # an older v2 run no longer describes this plan
        fresh_motion.pop("left_out", None)
        fresh_motion.pop("director_run", None)
    if "music_mode" in data:
        fresh_motion["music_mode"] = data["music_mode"]
    if "music_track" in data:
        fresh_motion["music_track"] = data["music_track"]
    _save_job_motion(job_id, fresh_motion)
    return {
        "ok": True,
        "motion": fresh_motion,
        "count": len(cues),
        "framed_count": len(hybrid["framed_cues"]),
        "upgraded_briefs": len(hybrid["upgrade_briefs"]),
    }


def _no_director_key(provider: str) -> str:
    return (f"No {provider.title()} API key configured. Add one in Settings → AI Motion Graphics Studio "
            "(free Gemini keys at aistudio.google.com), or use Copy Prompt / Paste JSON below.")


_director_runs: dict[str, str] = {}  # job id -> task id of its latest v2 run
_director_runs_lock = threading.Lock()


def _survives_rerun(cue: dict) -> bool:
    """Graphics Tevis added or edited stay when v2 plans again."""
    return bool(cue.get("user_custom") or cue.get("user_edited")) and not cue.get("source_placement_id")


def _start_director_v2(job: dict, data: dict, density: str):
    """Plan with director v2 in the background. The saved plan is only replaced once every step has worked."""
    job_id, cfg = job["id"], load_config()
    provider, api_key = director_v2.director_key(cfg, data.get("provider") or "", data.get("api_key") or "")
    if not api_key:
        return jsonify({"error": _no_director_key(provider)}), 400

    def work(tid):
        started = time.time()
        analysis = json.loads(job.get("analysis_json") or "{}")
        visuals_data = json.loads(job.get("visuals_json") or "{}")
        units = analysis.get("units") or []
        motion = _load_job_motion(job, visuals_data)
        subscribe.apply(visuals_data, units, cfg)
        hybrid = mot.build_hybrid_context(visuals_data.get("placements") or [], motion["phase3_modes"], units)
        used: dict = {}
        style = resolve_motion_style(cfg, motion.get("style_preset") or "")
        video = next((p for p in (job.get("cfr_path"), job.get("video_path")) if p and os.path.exists(p)), "")

        def say(message):
            with _bg_tasks_lock:
                if tid in _bg_tasks:
                    _bg_tasks[tid]["message"] = message

        stills_dir = Path(tempfile.mkdtemp(prefix="cc_director_"))
        try:
            result = director_v2.plan(
                units,
                ask=director_v2.make_ask(provider, api_key, director_v2.pick_models(cfg, provider), used),
                sheets=lambda cues: director_v2.draw_stills(cues, stills_dir, video, style),
                hybrid=hybrid,
                survivors=[c for c in motion.get("cues") or [] if _survives_rerun(c)],
                density=density,
                script=_get_job_script_text(job),
                video_filename=job.get("video_filename") or "",
                approvals=motion.get("fact_approvals"),
                template_rules=lessons.graphics_rules(cfg.get("motion_template_rules")),
                say=say,
            )
        finally:
            shutil.rmtree(stills_dir, ignore_errors=True)
        labels.fix(result["cues"], units, _get_job_script_text(job))
        run = {**result["run"], **used, "seconds": round(time.time() - started)}
        saved = _store_motion_plan(job_id, data, units, visuals_data, hybrid, result["cues"], f"{provider}:{used['model']}",
                                   density, v2={"left_out": result["left_out"], "director_run": run})
        note = f" {run['unreviewed']} weren't checked by the reviewer." if run["unreviewed"] else ""
        saved["message"] = f"Planned {len(result['cues'])} graphics and left out {len(result['left_out'])}.{note}"
        return saved

    with _director_runs_lock:
        with _bg_tasks_lock:
            current = _bg_tasks.get(_director_runs.get(job_id) or "") or {}
        if current.get("status") == "running":
            return jsonify({"ok": True, "async": True, "task_id": current["task_id"], "status": "running", "message": current["message"]})
        resp = _start_bg_task("motion_director", "Starting the graphics director…", work)
        _director_runs[job_id] = resp.get_json()["task_id"]
        return resp


@app.route("/api/roughcut/jobs/<job_id>/motion/left-out", methods=["POST"])
def api_motion_add_left_out(job_id):
    """Add a graphic the director considered but left out. The fact lock still applies to it."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    item = next((x for x in _load_job_motion(job).get("left_out") or [] if x.get("id") == data.get("id")), None)
    if not item:
        return jsonify({"error": "That suggestion is no longer in this plan."}), 404
    cfg = load_config()
    provider, api_key = director_v2.director_key(cfg, data.get("provider") or "", data.get("api_key") or "")
    if not item.get("cue") and not api_key:
        return jsonify({"error": _no_director_key(provider)}), 400

    def work(_tid):
        units = (json.loads(job.get("analysis_json") or "{}")).get("units") or []
        cue = item.get("cue")
        if not cue:  # it was left out before anyone designed it
            cue = director_v2.design_one(
                units, item, ask=director_v2.make_ask(provider, api_key, director_v2.pick_models(cfg, provider), {}),
                script=_get_job_script_text(job), approvals=_load_job_motion(job).get("fact_approvals"),
                template_rules=lessons.graphics_rules(cfg.get("motion_template_rules")),
            )
        with with_db() as conn:
            fresh = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
        if not fresh:
            raise RuntimeError("Rough Cut job was deleted")
        motion = _load_job_motion(fresh)
        # `user_edited`, not `user_custom`: Tevis chose the moment, but the AI wrote the figures.
        cue = {**cue, "enabled": True, "user_edited": True}
        if not any(c.get("id") == cue["id"] for c in motion.get("cues") or []):
            motion["cues"] = sorted([*(motion.get("cues") or []), cue], key=lambda c: float(c.get("start_sec") or 0.0))
        replaced = mot.disable_overlapping_active_cues(motion["cues"], cue)
        motion["left_out"] = [x for x in motion.get("left_out") or [] if x.get("id") != item["id"]]
        _check_motion_facts(fresh, motion, units)
        _save_job_motion(job_id, motion)
        added = next(c for c in motion["cues"] if c["id"] == cue["id"])
        message = "Added." if not factlock.is_held(added) else "Added. It has something to check."
        if replaced:
            message += f" Turned off {replaced} graphic{'s' if replaced > 1 else ''} at the same moment."
        return {"ok": True, "motion": motion, "message": message}

    return _start_bg_task("motion_left_out", "Adding the graphic…", work)


@app.route("/api/roughcut/jobs/<job_id>/motion/generate", methods=["POST"])
def api_motion_generate(job_id):
    """Generate motion graphic cue plan via Gemini/OpenAI/Anthropic API, pasted JSON, or Phase 3 framing only."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if job["status"] != "ready":
        return jsonify({"error": "Job is not ready yet"}), 400

    analysis = json.loads(job.get("analysis_json") or "{}")
    video_info = json.loads(job.get("video_info_json") or "{}")
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    units = analysis.get("units", [])
    max_dur = float(video_info.get("duration") or 0.0)
    motion = _load_job_motion(job, visuals_data)
    density = (data.get("density") or motion.get("density") or "high").strip().lower()
    if density not in ("high", "balanced", "hook_only"):
        density = "high"

    subscribe.apply(visuals_data, units, load_config())
    hybrid = mot.build_hybrid_context(visuals_data.get("placements") or [], motion["phase3_modes"], units)
    frame_only = bool(data.get("frame_only", False))
    pasted_json = (data.get("pasted_json") or "").strip()
    if not frame_only and not pasted_json and (data.get("director") or load_config().get("motion_director_version")) == "v2":
        return _start_director_v2(job, data, density)

    try:
        if frame_only:
            # Keep existing non-Phase-3 AI cues (if any), and refresh all framed Phase 3 media_showcase cues!
            existing_ai = [c for c in (motion.get("cues") or []) if not c.get("source_placement_id")]
            ai_cues = existing_ai
            director_used = motion.get("director_used") or "phase3-gold-frame"
        elif pasted_json:
            cfg = load_config()
            job_script = _get_job_script_text(job)
            ai_cues = mot.parse_pasted_cue_plan(
                pasted_json,
                units,
                max_duration=max_dur,
                reserved_windows=hybrid["reserved_windows"],
                video_filename=job.get("video_filename") or "",
                template_rules=cfg.get("motion_template_rules"),
                script_text=job_script,
            )
            director_used = "pasted-json"
        else:
            cfg = load_config()
            job_script = _get_job_script_text(job)
            provider, api_key = director_v2.director_key(cfg, data.get("provider") or "", data.get("api_key") or "")
            model = (data.get("model") or cfg.get("motion_director_model") or "gemini-3.5-flash").strip()
            if not api_key:
                return jsonify({"error": _no_director_key(provider)}), 400
            ai_cues, director_used = mot.generate_motion_cues(
                units,
                provider=provider,
                api_key=api_key,
                model=model,
                density=density,
                max_duration=max_dur,
                reserved_windows=hybrid["reserved_windows"],
                upgrade_briefs=hybrid["upgrade_briefs"],
                video_filename=job.get("video_filename") or "",
                template_rules=lessons.graphics_rules(cfg.get("motion_template_rules")),
                default_duration_sec=(cfg.get("motion_style") or {}).get("default_duration_sec"),
                script_text=job_script,
            )
    except Exception as e:
        log.error("Motion cue generation failed for %s: %s", job_id, e)
        return jsonify({"error": str(e)}), 400

    try:
        return jsonify(_store_motion_plan(job_id, data, units, visuals_data, hybrid, ai_cues, director_used, density))
    except LookupError as e:
        return jsonify({"error": str(e)}), 404


@app.route("/api/roughcut/jobs/<job_id>/motion/audit", methods=["POST"])
def api_motion_audit(job_id):
    """Run (or re-run) the deterministic Fact-Check Auditor across all active motion cues (optional auto_fix_years)."""
    data = request.json or {}
    auto_fix = bool(data.get("auto_fix_years"))
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    units = (json.loads(job.get("analysis_json") or "{}")).get("units") or []
    motion = _load_job_motion(job, visuals_data)
    cues = list(motion.get("cues") or [])
    summary = mot.audit_motion_cues_against_transcript(
        cues, units, auto_heal_stale_years=auto_fix, script_text=_get_job_script_text(job),
        approvals=motion.get("fact_approvals"),
    )
    motion["cues"] = cues
    _check_motion_facts(job, motion, units)
    motion["fact_audit"] = summary
    _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "motion": motion, "fact_audit": summary})


@app.route("/api/roughcut/jobs/<job_id>/motion/fix-year", methods=["POST"])
def api_motion_fix_year(job_id):
    """Replace a flagged stale year (e.g. 2025 -> 2026) on one cue (or all flagged cues) and re-audit cleanly."""
    data = request.json or {}
    cue_id = str(data.get("cue_id") or "").strip()
    old_year = str(data.get("old_year") or "").strip()
    new_year = str(data.get("new_year") or "").strip()
    if not old_year or not new_year:
        return jsonify({"error": "old_year and new_year are required"}), 400
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    units = (json.loads(job.get("analysis_json") or "{}")).get("units") or []
    motion = _load_job_motion(job, visuals_data)
    cues = list(motion.get("cues") or [])
    fixed_cues = 0
    for c in cues:
        if cue_id and c.get("id") != cue_id:
            continue
        if not cue_id:
            has_stale = any(
                f.get("type") == "stale_year" and str(f.get("found")) == old_year
                for f in (c.get("audit_flags") or [])
            )
            if not has_stale:
                continue
        if mot.replace_year_in_cue(c, old_year, new_year) > 0:
            fixed_cues += 1
    summary = mot.audit_motion_cues_against_transcript(
        cues, units, auto_heal_stale_years=False, script_text=_get_job_script_text(job),
        approvals=motion.get("fact_approvals"),
    )
    motion["cues"] = cues
    _check_motion_facts(job, motion, units)
    motion["fact_audit"] = summary
    _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "fixed_cues": fixed_cues, "motion": motion, "fact_audit": summary})


@app.route("/api/roughcut/jobs/<job_id>/motion", methods=["PUT"])
def api_motion_update(job_id):
    """Update motion settings (density, music_mode, music_track, phase3_modes) or toggle/edit/delete cues."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    visuals_data = json.loads(job.get("visuals_json") or "{}")
    analysis = json.loads(job.get("analysis_json") or "{}")
    motion = _load_job_motion(job, visuals_data)
    cues = list(motion.get("cues") or [])

    if "density" in data and data["density"] in ("high", "balanced", "hook_only"):
        motion["density"] = data["density"]
    if "music_mode" in data and data["music_mode"] in ("off", "hook_only", "full"):
        motion["music_mode"] = data["music_mode"]
    if "music_track" in data and isinstance(data["music_track"], str):
        motion["music_track"] = data["music_track"].strip()
    if "style_preset" in data and isinstance(data["style_preset"], str):
        new_sp = data["style_preset"].strip().lower()
        if new_sp != (motion.get("style_preset") or ""):
            motion["style_preset"] = "" if new_sp in ("", "default") else new_sp
            cfg_now = load_config()
            eff_style = resolve_motion_style(cfg_now, motion["style_preset"])
            out_dir_now = ROUGHCUT_CACHE_DIR / job_id / "motion"
            mot.reconcile_motion_cues_with_disk(
                cues, out_dir_now, is_running=False, verify_probe=False, motion_style=eff_style
            )

    action = (data.get("action") or "").strip().lower()
    cue_id = (data.get("cue_id") or "").strip()

    phase3_changed = False
    if action == "phase3_mode":
        pid = str(data.get("placement_id") or "").strip()
        pmode = str(data.get("mode") or "").strip()
        if pid and pmode in mot.PHASE3_VALID_MODES:
            motion["phase3_modes"][pid] = pmode
            phase3_changed = True
    elif action == "phase3_bulk":
        scope = str(data.get("scope") or "all").strip().lower()
        pmode = str(data.get("mode") or "").strip()
        if pmode in mot.PHASE3_VALID_MODES:
            for it in motion.get("phase3_items") or []:
                if scope == "all" or (scope == "screenshots" and it["detected_kind"] == "screenshot") or (scope == "chatgpt_slides" and it["detected_kind"] == "chatgpt_slide"):
                    motion["phase3_modes"][it["placement_id"]] = pmode
            phase3_changed = True
    elif action == "delete" and cue_id:
        cues = [c for c in cues if c.get("id") != cue_id]
    elif action == "clear":
        # Clear AI-generated cues while preserving framed Phase 3 Gold Exhibits & user-attached wrappers
        cues = [
            c for c in cues
            if c.get("source_placement_id")
            or c.get("user_custom")
            or (c.get("optional_slot") and c.get("enabled"))
        ]
    elif action == "clear_all":
        cues = []
    elif action == "toggle_all":
        en = bool(data.get("enabled", True))
        for c in cues:
            # Never auto-enable unattached optional exhibit/quote slots that lack an image/quote yet
            if en and c.get("status") == "awaiting_asset":
                continue
            c["enabled"] = en
    elif cue_id:
        for c in cues:
            if c.get("id") == cue_id:
                old_dur = float(c.get("duration_sec") or 0.0)
                if "own_words" in data:  # use his exact words on this quote, or put the planner's wording back
                    if data["own_words"]:
                        kept = [u for u in analysis.get("units") or [] if u.get("status") != "cut" and u.get("keep", True)]
                        if not own_words.fix(c, kept, _get_job_script_text(job), motion.get("fact_approvals"), asked=True):
                            return jsonify({"error": "No sentence you read here is close enough. Edit the graphic instead."}), 400
                    elif not own_words.undo(c):
                        return jsonify({"error": "There is no earlier wording to put back."}), 400
                if data.get("label_fixed") is False and not labels.put_back(c):
                    return jsonify({"error": "There is no earlier ticker to put back."}), 400
                if data.get("fix_labels"):  # the change his note already knows, so he doesn't have to type it
                    before = {**c}
                    if not labels.mend(c):
                        return jsonify({"error": "That can't be changed for you right now. Use Edit instead."}), 400
                    factlock.approve_edits(before, c, motion.setdefault("fact_approvals", {}))
                if data.get("labels_ok"):
                    labels.fine(c)
                if data.get("figures_ok") and c.get("figures"):
                    c["figures"] = {**c["figures"], "ok": True}
                if data.get("figures_show") and c.get("template") == figures.CARD and (c.get("figures") or {}).get("look"):
                    c["props"] = {**c["props"], "ahead": figures.ANY}
                    figures.fill([c])
                if "words_only" in data and c.get("template") == figures.CARD:  # his choice for this card: words, or the real figures
                    c.pop("words_only", None)
                    if data["words_only"]:
                        c["words_only"] = True
                    figures.fill([c])
                if "props" in data:
                    for k in ("own_words", "label_fixed", "word_fixed", "words_fixed"):  # it's his wording now
                        c.pop(k, None)
                if any(k in data for k in ("label", "start_sec", "end_sec", "props")):
                    c["user_edited"] = True
                if "enabled" in data:
                    want_en = bool(data["enabled"])
                    if want_en and c.get("status") == "awaiting_asset":
                        return jsonify({"error": "Attach a Fiscal.ai screenshot or paste a quote first to enable this wrapper."}), 400
                    c["enabled"] = want_en
                if data.get("layout_ok"):  # it's fine as it is, so don't bring it up again
                    c["layout_ok"] = sorted({*(c.get("layout_ok") or []), *(n["text"] for n in (c.get("layout") or {}).get("notes") or [])})
                if "hold_still" in data and c.get("template") == "media_showcase":
                    c.pop("hold_still", None)
                    if data["hold_still"]:
                        c["hold_still"] = True
                        c["props"] = {k: v for k, v in (c.get("props") or {}).items() if k != "speech"}
                    c.pop("speech_sig", None)
                    c["status"] = "planned"
                if "label" in data and isinstance(data["label"], str):
                    c["label"] = data["label"].strip()[:120]
                    if c.get("template") == "media_showcase" and isinstance(c.get("props"), dict):
                        c["props"]["headline"] = c["label"]
                        if c.get("status") != "awaiting_asset":
                            c["status"] = "planned"
                if "start_sec" in data:
                    try:
                        c["start_sec"] = max(0.0, round(float(data["start_sec"]), 2))
                        if float(c.get("end_sec") or 0.0) < c["start_sec"] + 2.5:
                            c["end_sec"] = round(c["start_sec"] + 2.5, 2)
                        c["duration_sec"] = round(float(c["end_sec"]) - c["start_sec"], 2)
                    except (ValueError, TypeError):
                        pass
                if "end_sec" in data:
                    try:
                        c["end_sec"] = max(float(c["start_sec"]) + 2.5, round(float(data["end_sec"]), 2))
                        c["duration_sec"] = round(c["end_sec"] - float(c["start_sec"]), 2)
                    except (ValueError, TypeError):
                        pass
                if abs(float(c.get("duration_sec") or 0.0) - old_dur) > 0.05:
                    c["status"] = "planned"
                if "props" in data and isinstance(data["props"], dict):
                    before = {**c}
                    was, c["props"] = c.get("props"), data["props"]
                    figures.own_title(c, was)
                    factlock.approve_edits(before, c, motion.setdefault("fact_approvals", {}))
                    c["status"] = "planned"
                break

    if phase3_changed:
        hybrid = mot.build_hybrid_context(
            visuals_data.get("placements") or [],
            motion["phase3_modes"],
            analysis.get("units", []),
        )
        motion["phase3_modes"] = hybrid["phase3_modes"]
        motion["phase3_items"] = hybrid["phase3_items"]
        # Live-sync media_showcase cues while keeping existing AI cues intact
        ai_only = [c for c in cues if not c.get("source_placement_id")]
        cues = mot.weave_cues_with_framed_phase3(ai_only, hybrid["framed_cues"], previous_cues=cues)

    motion["cues"] = cues
    _check_motion_facts(job, motion, analysis.get("units"))
    _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "motion": motion})


@app.route("/api/roughcut/jobs/<job_id>/motion/approve", methods=["POST"])
def api_motion_approve(job_id):
    """Tevis settles a graphic's note: "keep" it as written, use the numbers he said ("as_said"), or OK single claims (keys)."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    motion = _load_job_motion(job)
    cue = next((c for c in motion.get("cues") or [] if c.get("id") == data.get("cue_id")), None)
    if not cue:
        return jsonify({"error": "That graphic is no longer in this plan."}), 404
    units = (json.loads(job.get("analysis_json") or "{}")).get("units") or []
    approvals = motion.setdefault("fact_approvals", {})
    try:
        if data.get("as_said"):
            _check_motion_facts(job, motion, units)
            kept = [u for u in units if u.get("status") != "cut" and u.get("keep", True)]
            changed = factlock.as_he_said(cue, approvals)
            changed += own_words.fix(cue, kept, _get_job_script_text(job), approvals, asked=True)
            if not changed:
                raise ValueError("That graphic has changed. Check it again.")
            cue["user_edited"], cue["status"] = True, "planned"
        elif data.get("keep"):
            factlock.keep(cue, approvals)
        else:
            factlock.approve(cue, approvals, data.get("keys") or [])
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    motion["fact_audit"] = mot.audit_motion_cues_against_transcript(
        motion["cues"], units, script_text=_get_job_script_text(job), approvals=motion["fact_approvals"]
    )
    _check_motion_facts(job, motion, units)
    _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "motion": motion})


def _parse_ts_sec(raw_val, default_val: float = 0.0) -> float:
    """Parse seconds as float or mm:ss / h:mm:ss string."""
    if raw_val is None or raw_val == "":
        return float(default_val)
    if isinstance(raw_val, (int, float)):
        return max(0.0, float(raw_val))
    s = str(raw_val).strip()
    if ":" in s:
        parts = s.split(":")
        try:
            if len(parts) == 2:
                return max(0.0, int(parts[0]) * 60 + float(parts[1]))
            if len(parts) == 3:
                return max(0.0, int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]))
        except ValueError:
            return float(default_val)
    try:
        return max(0.0, float(s))
    except ValueError:
        return float(default_val)


@app.route("/api/roughcut/jobs/<job_id>/motion/suggest-opportunities", methods=["POST"])
def api_motion_suggest_opportunities(job_id):
    """Scan the kept transcript ($0 / instant) for Optional Fiscal.ai Chart & Exec Quote wrapper slots."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    analysis = json.loads(job.get("analysis_json") or "{}")
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    motion = _load_job_motion(job, visuals_data)
    cues = list(motion.get("cues") or [])
    extra = mot.suggest_optional_wrapper_slots(
        analysis.get("units") or [],
        existing_cues=cues,
        video_filename=job.get("video_filename") or "",
        max_slots=5,
    )
    if extra:
        cues = sorted(cues + extra, key=lambda c: float(c.get("start_sec") or 0.0))
        motion["cues"] = cues
        _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "added": len(extra), "motion": motion})


@app.route("/api/roughcut/jobs/<job_id>/motion/attach-media", methods=["POST"])
def api_motion_attach_media(job_id):
    """Attach a dark-mode Fiscal.ai chart screenshot (multipart upload, clipboard base64, or path) as a Royal Navy & Gold media_showcase wrapper."""
    import base64

    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    is_multipart = bool(request.files)
    form = request.form if is_multipart else (request.json or {})
    cue_id = str(form.get("cue_id") or "").strip()
    headline = str(form.get("headline") or "").strip()
    subline = str(form.get("subline") or "").strip()
    ticker = re.sub(r"[^A-Za-z0-9.\-^]", "", str(form.get("ticker") or "").strip().upper())[:12]
    source_pill = str(form.get("sourcePill") or form.get("source_pill") or "").strip()
    if re.match(r"^fiscal\.?ai(?:\s+data)?$", source_pill, re.I):
        source_pill = ""

    uploads_dir = ROUGHCUT_CACHE_DIR / job_id / "motion" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    saved_path: Optional[Path] = None

    def _save_or_convert_image(src_bytes, src_file, orig_name):
        ext = Path(orig_name or "chart.png").suffix.lower()
        if ext in (".png", ".jpg", ".jpeg", ".webp"):
            out = uploads_dir / f"visual_{uuid.uuid4().hex[:8]}{ext}"
            if src_file is not None:
                shutil.copy2(src_file, out)
            else:
                out.write_bytes(src_bytes or b"")
            return out
        # Convert HEIC / TIFF / BMP / GIF screenshots to crisp PNG automatically
        out = uploads_dir / f"visual_{uuid.uuid4().hex[:8]}.png"
        tmp_in = src_file
        cleanup_tmp = False
        if tmp_in is None:
            tmp_in = uploads_dir / f"_tmp_{uuid.uuid4().hex[:8]}{ext or '.img'}"
            tmp_in.write_bytes(src_bytes or b"")
            cleanup_tmp = True
        try:
            res = subprocess.run(
                ["sips", "-s", "format", "png", str(tmp_in), "--out", str(out)],
                capture_output=True,
                timeout=15,
            )
            if res.returncode == 0 and out.is_file() and out.stat().st_size > 64:
                return out
        except Exception:
            pass
        try:
            from PIL import Image as _PILImage
            with _PILImage.open(tmp_in) as im:
                im.convert("RGBA").save(out, format="PNG")
            if out.is_file() and out.stat().st_size > 64:
                return out
        except Exception:
            pass
        finally:
            if cleanup_tmp and tmp_in and tmp_in.exists():
                try:
                    tmp_in.unlink()
                except Exception:
                    pass
        # Final fallback: keep bytes as .png
        if src_file is not None:
            shutil.copy2(src_file, out)
        else:
            out.write_bytes(src_bytes or b"")
        return out

    if is_multipart and "file" in request.files:
        fobj = request.files["file"]
        raw_bytes = fobj.read()
        if len(raw_bytes) < 64:
            return jsonify({"error": "Uploaded image is empty"}), 400
        saved_path = _save_or_convert_image(raw_bytes, None, fobj.filename or "visual.png")
    else:
        img_b64 = str(form.get("image_b64") or "").strip()
        img_path = str(form.get("image_path") or "").strip()
        if img_b64:
            ext = ".png"
            if img_b64.startswith("data:"):
                hdr, _, b64_body = img_b64.partition(",")
                if "jpeg" in hdr or "jpg" in hdr:
                    ext = ".jpg"
                elif "webp" in hdr:
                    ext = ".webp"
                img_b64 = b64_body
            try:
                raw_bytes = base64.b64decode(img_b64)
            except Exception:
                return jsonify({"error": "Invalid clipboard image data"}), 400
            if len(raw_bytes) < 64:
                return jsonify({"error": "Clipboard image is empty"}), 400
            saved_path = _save_or_convert_image(raw_bytes, None, f"clipboard{ext}")
        elif img_path:
            src_p = Path(img_path).expanduser().resolve()
            if not src_p.is_file():
                return jsonify({"error": f"Image file not found: {img_path}"}), 400
            saved_path = _save_or_convert_image(None, src_p, src_p.name)

    if not saved_path or not saved_path.is_file():
        return jsonify({"error": "Please drop, paste (⌘V), or choose a chart screenshot image"}), 400

    visuals_data = json.loads(job.get("visuals_json") or "{}")
    video_info = json.loads(job.get("video_info_json") or "{}")
    max_dur = float(video_info.get("duration") or 3600.0)
    motion = _load_job_motion(job, visuals_data)
    cues = list(motion.get("cues") or [])

    target_cue = None
    if cue_id:
        for c in cues:
            if c.get("id") == cue_id:
                target_cue = c
                break

    if target_cue is not None:
        props = dict(target_cue.get("props") or {})
        props["imagePath"] = str(saved_path)
        props["sourcePill"] = source_pill
        if headline:
            props["headline"] = headline[:96]
            target_cue["label"] = headline[:72]
        else:
            props["headline"] = ""
        if subline:
            props["subline"] = subline[:120]
        else:
            props["subline"] = ""
        if ticker:
            props["ticker"] = ticker
        if form.get("start_sec") not in (None, ""):
            s_val = min(max(0.0, _parse_ts_sec(form.get("start_sec"), target_cue.get("start_sec", 0.0))), max_dur)
            dur_v = max(3.0, min(16.0, float(form.get("duration_sec") or target_cue.get("duration_sec") or 7.0)))
            target_cue["start_sec"] = round(s_val, 2)
            target_cue["end_sec"] = round(min(max_dur, s_val + dur_v), 2)
            target_cue["duration_sec"] = round(target_cue["end_sec"] - target_cue["start_sec"], 2)
        target_cue["template"] = "media_showcase"
        target_cue["template_label"] = "Visual Wrapper"
        target_cue["transparent"] = False
        target_cue["user_custom"] = True
        target_cue["enabled"] = True
        target_cue["props"] = props
        target_cue["rendered_path"] = ""
        target_cue["render_hash"] = ""
        target_cue["status"] = "planned"
        target_cue.pop("error", None)
    else:
        s_val = min(max(0.0, _parse_ts_sec(form.get("start_sec"), 15.0)), max(0.0, max_dur - 3.0))
        dur_v = max(3.0, min(16.0, float(form.get("duration_sec") or 7.0)))
        e_val = round(min(max_dur, s_val + dur_v), 2)
        lbl = (headline or (f"{ticker} Visual Exhibit" if ticker else "Visual / Chart Exhibit"))[:72]
        target_cue = {
            "id": f"usr_{uuid.uuid4().hex[:8]}",
            "enabled": True,
            "user_custom": True,
            "optional_slot": "fiscal_chart",
            "template": "media_showcase",
            "template_label": "Visual Wrapper",
            "transparent": False,
            "has_real_prices": False,
            "label": lbl,
            "start_sec": round(s_val, 2),
            "end_sec": e_val,
            "duration_sec": round(e_val - s_val, 2),
            "props": {
                "sourcePill": source_pill,
                "ticker": ticker,
                "headline": headline,
                "subline": subline,
                "imagePath": str(saved_path),
            },
            "rendered_path": "",
            "render_hash": "",
            "status": "planned",
        }
        cues.append(target_cue)

    replaced_cnt = mot.disable_overlapping_active_cues(cues, target_cue)
    cues.sort(key=lambda c: float(c.get("start_sec") or 0.0))
    motion["cues"] = cues
    _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "cue": target_cue, "motion": motion, "replaced_count": replaced_cnt})


@app.route("/api/roughcut/jobs/<job_id>/motion/upscale-media", methods=["POST"])
def api_motion_upscale_media(job_id):
    """Non-destructively upscale an attached Fiscal.ai chart screenshot on a motion cue via Real-ESRGAN MPS."""
    data = request.json or {}
    cue_id = str(data.get("cue_id") or "").strip()
    scale = 2 if int(data.get("scale") or 2) <= 2 else 4
    if not cue_id:
        return jsonify({"error": "cue_id is required"}), 400

    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    visuals_data = json.loads(job.get("visuals_json") or "{}")
    motion = _load_job_motion(job, visuals_data)
    cues = list(motion.get("cues") or [])
    target = next((c for c in cues if c.get("id") == cue_id), None)
    if not target:
        return jsonify({"error": "Cue not found"}), 404

    props = dict(target.get("props") or {})
    img_str = str(props.get("imagePath") or "").strip()
    if not img_str or not os.path.isfile(img_str):
        return jsonify({"error": "No attached chart image found on this cue"}), 400

    src_p = Path(img_str)
    orig_str = str(props.get("originalImagePath") or "").strip()
    if not orig_str or not os.path.isfile(orig_str):
        orig_str = str(src_p)
        props["originalImagePath"] = orig_str

    out_dir = ROUGHCUT_CACHE_DIR / job_id / "motion" / "uploads"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_png = out_dir / f"{Path(orig_str).stem}_sr{scale}x.png"
    try:
        u_meta = upscaler.upscale_image_file(orig_str, out_png, scale=scale, max_output_side=3840)
    except Exception as e:
        return jsonify({"error": f"Real-ESRGAN upscale failed: {e}"}), 500

    props["imagePath"] = str(out_png)
    props["upscaledScale"] = scale
    target["props"] = props
    target["rendered_path"] = ""
    target["render_hash"] = ""
    target["status"] = "planned"
    motion["cues"] = cues
    _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "cue": target, "motion": motion, "upscale_meta": u_meta})


@app.route("/api/roughcut/jobs/<job_id>/motion/save-quote", methods=["POST"])
def api_motion_save_quote(job_id):
    """Attach or create a leadership earnings-call Exec Quote Card wrapper cue in Royal Navy & Gold."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    quote_txt = str(data.get("quote") or "").strip()
    if not quote_txt:
        return jsonify({"error": "Quote text cannot be empty"}), 400

    cue_id = str(data.get("cue_id") or "").strip()
    speaker = str(data.get("speaker") or "Management").strip()[:64]
    role = str(data.get("role") or "Leadership Team").strip()[:72]
    source = str(data.get("source") or "Earnings Call").strip()[:64]
    kicker = str(data.get("kicker") or "EARNINGS CALL QUOTE").strip()[:48]
    ticker = re.sub(r"[^A-Za-z0-9.\-^]", "", str(data.get("ticker") or "").strip().upper())[:12]
    highlight = str(data.get("highlightPhrase") or data.get("highlight_phrase") or "").strip()[:80]

    visuals_data = json.loads(job.get("visuals_json") or "{}")
    video_info = json.loads(job.get("video_info_json") or "{}")
    max_dur = float(video_info.get("duration") or 3600.0)
    motion = _load_job_motion(job, visuals_data)
    cues = list(motion.get("cues") or [])

    target_cue = None
    if cue_id:
        for c in cues:
            if c.get("id") == cue_id:
                target_cue = c
                break

    props = {
        "kicker": kicker,
        "speaker": speaker,
        "role": role,
        "source": source,
        "ticker": ticker,
        "quote": quote_txt[:320],
        "highlightPhrase": highlight,
    }
    lbl = f"{speaker}: {mot._smart_truncate(quote_txt, 46)}"[:72]

    if target_cue is not None:
        if data.get("start_sec") not in (None, ""):
            s_val = min(max(0.0, _parse_ts_sec(data.get("start_sec"), target_cue.get("start_sec", 0.0))), max_dur)
            dur_v = max(3.5, min(16.0, float(data.get("duration_sec") or target_cue.get("duration_sec") or 7.5)))
            target_cue["start_sec"] = round(s_val, 2)
            target_cue["end_sec"] = round(min(max_dur, s_val + dur_v), 2)
            target_cue["duration_sec"] = round(target_cue["end_sec"] - target_cue["start_sec"], 2)
        target_cue["template"] = "exec_quote_card"
        target_cue["template_label"] = "Executive Quote Card"
        target_cue["transparent"] = False
        target_cue["user_custom"] = True
        target_cue["enabled"] = True
        target_cue["label"] = lbl
        target_cue["props"] = props
        target_cue["rendered_path"] = ""
        target_cue["render_hash"] = ""
        target_cue["status"] = "planned"
        target_cue.pop("error", None)
    else:
        s_val = min(max(0.0, _parse_ts_sec(data.get("start_sec"), 30.0)), max(0.0, max_dur - 3.5))
        dur_v = max(3.5, min(16.0, float(data.get("duration_sec") or 7.5)))
        e_val = round(min(max_dur, s_val + dur_v), 2)
        target_cue = {
            "id": f"usr_{uuid.uuid4().hex[:8]}",
            "enabled": True,
            "user_custom": True,
            "optional_slot": "exec_quote",
            "template": "exec_quote_card",
            "template_label": "Executive Quote Card",
            "transparent": False,
            "has_real_prices": False,
            "label": lbl,
            "start_sec": round(s_val, 2),
            "end_sec": e_val,
            "duration_sec": round(e_val - s_val, 2),
            "props": props,
            "rendered_path": "",
            "render_hash": "",
            "status": "planned",
        }
        cues.append(target_cue)

    replaced_cnt = mot.disable_overlapping_active_cues(cues, target_cue)
    cues.sort(key=lambda c: float(c.get("start_sec") or 0.0))
    motion["cues"] = cues
    _save_job_motion(job_id, motion)
    return jsonify({"ok": True, "cue": target_cue, "motion": motion, "replaced_count": replaced_cnt})


def _title_times(job: dict, units: list) -> list[tuple[float, float]]:
    """When the title and the subscribe page play in this video, in seconds of the recording."""
    visuals = json.loads(job.get("visuals_json") or "{}")
    try:
        title_reel.apply(visuals, load_config(), units)
        subscribe.apply(visuals, units, load_config())
    except Exception as e:  # only used to keep other things away from it
        log.warning("Subscribe page time not found: %s", e)
    return [(float(p.get("start_sec") or 0), float(p.get("end_sec") or p.get("start_sec") or 0)) for p in visuals.get("placements") or []
            if p.get("kind") in ("title_card", "title_slide", subscribe.KIND) and p.get("enabled", True)]


@cc_work.timed("Graphics render")
def _motion_render_worker(job_id: str, only_cue_ids=None):
    state = _motion_render_state.setdefault(job_id, {})
    cancel_ev = _motion_render_cancels.get(job_id)
    try:
        with with_db() as conn:
            job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
        if not job:
            state.update({"running": False, "paused": False, "error": "Job not found"})
            return
        motion = _load_job_motion(job)
        cues = list(motion.get("cues") or [])
        changed = mot.repair_cues(cues, motion.get("phase3_items"))
        changed += mot.apply_look(cues, only_cue_ids)
        state["message"] = "Matching graphics to your words…"
        units = json.loads(job.get("analysis_json") or "{}").get("units") or []
        changed += labels.fix(cues, units, _get_job_script_text(job), only_cue_ids)
        changed += figures.fill([c for c in cues if c.get("enabled")], missing=True, only=only_cue_ids)
        if speech_sync.sync(cues, units, only_cue_ids) or changed:
            _save_job_motion(job_id, motion)  # these fields are part of the render hash, so save them first
        out_dir = ROUGHCUT_CACHE_DIR / job_id / "motion"
        effective_style = resolve_motion_style(load_config(), motion.get("style_preset") or "")

        def _cb(done_n: int, total_n: int, msg: str):
            if cancel_ev and cancel_ev.is_set():
                return
            state.update({
                "running": True,
                "paused": False,
                "done": done_n,
                "total": total_n,
                "message": msg,
                "error": "",
            })

        def _set_active_proc(proc):
            if proc is None:
                _motion_render_procs.pop(job_id, None)
            else:
                _motion_render_procs[job_id] = proc

        def _save_progress(updated_cues: list[dict]):
            # Re-read fresh DB motion_json and merge render results by cue ID so concurrent user edits are never clobbered
            with with_db() as c2:
                fresh_job = row_to_dict(c2.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
            if not fresh_job:
                return
            fresh_motion = _load_job_motion(fresh_job)
            merged = mot.merge_render_results_into_motion(fresh_motion, updated_cues, motion_style=effective_style)
            _save_job_motion(job_id, merged)

        rendered = mot.render_motion_cues_batch(
            cues,
            out_dir,
            progress_cb=_cb,
            save_cb=_save_progress,
            cancel_event=cancel_ev,
            active_proc_cb=_set_active_proc,
            only_cue_ids=only_cue_ids,
            motion_style=effective_style,
            title_times=_title_times(job, units),
        )
        _save_progress(rendered)
        labels.review(rendered, units, _get_job_script_text(job))
        held_note = " · ".join(filter(None, [factlock.notes(rendered), labels.text(rendered)]))
        enabled_all = [c for c in rendered if c.get("enabled") and not factlock.left_out(c)]
        total_en = len(enabled_all)
        rendered_ok = sum(1 for c in enabled_all if c.get("status") == "rendered")
        errors = sum(1 for c in enabled_all if c.get("status") == "error")
        remaining = max(0, total_en - rendered_ok)

        if cancel_ev and cancel_ev.is_set():
            state.update({
                "running": False,
                "paused": True,
                "done": rendered_ok,
                "total": total_en,
                "message": f"Paused at {rendered_ok}/{total_en} graphics — {rendered_ok} saved, {remaining} remaining. Click Resume Render anytime.",
                "error": "",
            })
        else:
            state.update({
                "running": False,
                "paused": False,
                "done": rendered_ok,
                "total": total_en,
                "message": (
                    f"Rendered {rendered_ok}/{total_en} graphic(s) ({errors} failed — click Retry to finish)"
                    if errors
                    else f"Rendered {rendered_ok}/{total_en} graphic(s) — ready for V3!"
                ) + (f" · {held_note}" if held_note else ""),
                "error": "",
            })
    except Exception as e:
        cc_work.failed()
        log.error("Motion render batch failed for %s: %s", job_id, e)
        state.update({"running": False, "paused": False, "error": str(e), "message": f"Render failed: {e}"})
    finally:
        _motion_render_procs.pop(job_id, None)


@app.route("/api/roughcut/jobs/<job_id>/motion/render", methods=["POST"])
def api_motion_render(job_id):
    """Start or resume local background Remotion rendering for enabled motion cues (or retry 1 cue_id)."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    cur = _motion_render_state.get(job_id) or {}
    if cur.get("running"):
        return jsonify({"ok": True, "already_running": True, "state": cur})

    data = request.json or {}
    single_cue_id = (data.get("cue_id") or "").strip()
    only_cue_ids = {single_cue_id} if single_cue_id else None

    motion = _load_job_motion(job)
    wanted = [c for c in (motion.get("cues") or []) if c.get("enabled")]
    enabled = [c for c in wanted if not factlock.left_out(c)]
    if wanted and (not enabled or (only_cue_ids and any(factlock.left_out(c) for c in wanted if c.get("id") in only_cue_ids))):
        return jsonify({"error": "This graphic has nothing to show yet. Press Edit and fill in what's missing."}), 400
    if not enabled:
        return jsonify({"error": "No enabled motion cues to render."}), 400
    if only_cue_ids and not any(c.get("id") in only_cue_ids for c in enabled):
        return jsonify({"error": "Selected motion cue is not enabled or not found."}), 404
    if not mot.find_motion_engine_dir():
        return jsonify({"error": "Local Remotion motion_engine not found."}), 500

    already_done = sum(1 for c in enabled if c.get("status") == "rendered" and (not only_cue_ids or c.get("id") not in only_cue_ids))
    remaining = max(0, len(enabled) - already_done)
    if single_cue_id:
        start_msg = f"Retrying 1 motion graphic ({already_done}/{len(enabled)} already saved)…"
    elif already_done > 0 and remaining > 0:
        start_msg = f"Resuming render: {already_done}/{len(enabled)} already saved · {remaining} remaining…"
    elif remaining == 0:
        start_msg = f"Verifying {len(enabled)} rendered graphic(s) on disk…"
    else:
        start_msg = f"Starting local render of {len(enabled)} graphic(s)…"

    with _motion_render_start_lock:  # two quick clicks must not start two workers on one folder
        cur = _motion_render_state.get(job_id) or {}
        if cur.get("running"):
            return jsonify({"ok": True, "already_running": True, "state": cur})
        _motion_render_cancels[job_id] = threading.Event()
        _motion_render_state[job_id] = {
            "running": True,
            "paused": False,
            "done": already_done,
            "total": len(enabled),
            "message": start_msg,
            "error": "",
        }
    threading.Thread(target=_motion_render_worker, args=(job_id, only_cue_ids), daemon=True).start()
    return jsonify({"ok": True, "state": _motion_render_state[job_id]})


@app.route("/api/roughcut/jobs/<job_id>/motion/cancel", methods=["POST"])
def api_motion_render_cancel(job_id):
    """Safely pause/stop an active motion graphics render while preserving every completed clip on disk."""
    cur = _motion_render_state.get(job_id) or {}
    ev = _motion_render_cancels.get(job_id)
    if ev:
        ev.set()
    proc = _motion_render_procs.get(job_id)
    if proc is not None:
        try:
            mot._terminate_proc_group(proc)
        except Exception:
            pass
    if cur.get("running"):
        cur["message"] = "Pausing safely & preserving completed clips…"
    return jsonify({"ok": True, "state": cur})


@app.route("/api/roughcut/jobs/<job_id>/motion/render-status", methods=["GET"])
def api_motion_render_status(job_id):
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    st = _motion_render_state.get(job_id) or {"running": False, "done": 0, "total": 0, "message": "", "error": ""}
    cb = mot.compute_job_cache_bytes(ROUGHCUT_CACHE_DIR / job_id)
    return jsonify({
        "ok": True,
        "state": st,
        "motion": _load_job_motion(job),
        "cache_bytes": cb,
        "cache_size_label": mot.format_bytes(cb),
    })


@app.route("/api/roughcut/jobs/<job_id>/free-space", methods=["POST"])
def api_roughcut_free_space(job_id):
    """Manually clear ClipCutter's internal render/temp cache for a finished job (never touches raw video/Phase 3)."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if (_motion_render_state.get(job_id) or {}).get("running"):
        return jsonify({"error": "Cannot clear cache while motion graphics are actively rendering."}), 409

    res = mot.free_job_cache_space(ROUGHCUT_CACHE_DIR / job_id, cfr_path=job.get("cfr_path") or "")
    motion = _load_job_motion(job)
    for c in (motion.get("cues") or []):
        c["rendered_path"] = ""
        c["render_hash"] = ""
        if c.get("status") in ("rendered", "rendering", "error"):
            c["status"] = "planned"
        c.pop("error", None)
    _save_job_motion(job_id, motion)
    if res.get("cleared_cfr"):
        _roughcut_update(job_id, cfr_path="")
    return jsonify({
        "ok": True,
        **res,
        "cache_bytes": res["remaining_bytes"],
        "cache_size_label": mot.format_bytes(res["remaining_bytes"]),
        "motion": motion,
    })


@app.route("/api/roughcut/jobs/<job_id>/motion/clip/<cue_id>", methods=["GET"])
def api_motion_clip_serve(job_id, cue_id):
    """Stream or download a locally rendered motion graphic clip."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    motion = _load_job_motion(job)
    out_dir = ROUGHCUT_CACHE_DIR / job_id / "motion"
    download = (request.args.get("download") or "").strip().lower() in ("1", "true", "yes")
    for c in (motion.get("cues") or []):
        if c.get("id") == cue_id:
            media = mot.find_existing_cue_media(c, out_dir)
            if media and media.is_file():
                if download:
                    raw_lbl = (c.get("label") or c.get("template_label") or c.get("template") or cue_id).strip()
                    slug = re.sub(r"[^A-Za-z0-9]+", "_", raw_lbl).strip("_")[:60] or cue_id
                    return send_file(
                        str(media),
                        as_attachment=True,
                        download_name=f"{slug}{media.suffix}",
                    )
                return send_file(str(media), conditional=True)
    return jsonify({"error": "Rendered clip not found"}), 404


@app.route("/api/roughcut/jobs/<job_id>/motion/still/<cue_id>", methods=["GET"])
def api_motion_still_serve(job_id, cue_id):
    """Serve or download a crisp 1920x1080 PNG still frame of a rendered motion graphic / upgraded slide."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    motion = _load_job_motion(job)
    out_dir = ROUGHCUT_CACHE_DIR / job_id / "motion"
    download = (request.args.get("download") or "").strip().lower() in ("1", "true", "yes")
    navy_bg = (request.args.get("bg") or "").strip().lower() in ("navy", "1", "true")
    for c in (motion.get("cues") or []):
        if c.get("id") == cue_id:
            still_path = mot.extract_motion_cue_still_png(c, out_dir, navy_bg=navy_bg)
            if still_path and still_path.is_file():
                if download:
                    raw_lbl = (c.get("label") or c.get("template_label") or c.get("template") or cue_id).strip()
                    slug = re.sub(r"[^A-Za-z0-9]+", "_", raw_lbl).strip("_")[:60] or cue_id
                    dl_name = f"{slug}.png"
                    return send_file(
                        str(still_path),
                        mimetype="image/png",
                        as_attachment=True,
                        download_name=dl_name,
                    )
                return send_file(str(still_path), mimetype="image/png", conditional=True)
            return jsonify({"error": "Render this motion graphic first to preview or download its PNG still."}), 404
    return jsonify({"error": "Motion cue not found"}), 404


@app.route("/api/roughcut/jobs/<job_id>/motion/download-all", methods=["GET"])
def api_motion_download_all(job_id):
    """Batch-download all rendered motion graphics for a job as one ZIP (format=video or format=png)."""
    import zipfile

    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    motion = _load_job_motion(job)
    out_dir = ROUGHCUT_CACHE_DIR / job_id / "motion"
    fmt = (request.args.get("format") or "video").strip().lower()
    if fmt not in ("video", "png"):
        fmt = "video"
    include_disabled = (request.args.get("all") or "").strip().lower() in ("1", "true", "yes")

    cues = sorted(
        [
            c for c in (motion.get("cues") or [])
            if isinstance(c, dict)
            and c.get("status") != "awaiting_asset"
            and not factlock.left_out(c)
            and (include_disabled or c.get("enabled", True))
        ],
        key=lambda c: float(c.get("start_sec") or 0.0),
    )

    items = []
    seen_names = set()
    for idx, c in enumerate(cues, start=1):
        t_sec = max(0, int(round(float(c.get("start_sec") or 0.0))))
        mm, ss = divmod(t_sec, 60)
        raw_lbl = (c.get("label") or c.get("template_label") or c.get("template") or c.get("id") or f"cue_{idx}").strip()
        slug = re.sub(r"[^A-Za-z0-9]+", "_", raw_lbl).strip("_")[:48] or f"cue_{idx}"
        prefix = f"{idx:02d}_{mm:02d}m{ss:02d}s_{slug}"

        if fmt == "png":
            f_path = mot.extract_motion_cue_still_png(c, out_dir, navy_bg=bool(c.get("transparent")))
            ext = ".png"
        else:
            f_path = mot.find_existing_cue_media(c, out_dir)
            ext = f_path.suffix if f_path else ".mov"

        if not f_path or not f_path.is_file():
            continue
        arc_name = f"{prefix}{ext}"
        n = 2
        while arc_name in seen_names:
            arc_name = f"{prefix}_{n}{ext}"
            n += 1
        seen_names.add(arc_name)
        items.append((f_path, arc_name))

    if not items:
        return jsonify({"error": "No rendered motion graphics found yet. Render your graphics first."}), 404

    job_stem = Path(str(job.get("video_filename") or job_id)).stem
    job_slug = re.sub(r"[^A-Za-z0-9]+", "_", job_stem).strip("_")[:48] or job_id
    zip_name = f"{job_slug}_motion_{'pngs' if fmt == 'png' else 'clips'}.zip"
    zip_path = out_dir / f"_batch_{fmt}.zip"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Video & PNG files are already compressed -> ZIP_STORED is near-instant with zero CPU wait
    # Build beside the target and swap in, so a second click never truncates a ZIP being downloaded.
    tmp_zip = out_dir / f"_batch_{fmt}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_STORED) as zf:
            for src_p, arc_name in items:
                zf.write(str(src_p), arcname=arc_name)
        os.replace(tmp_zip, zip_path)
    finally:
        tmp_zip.unlink(missing_ok=True)

    return send_file(
        str(zip_path),
        mimetype="application/zip",
        as_attachment=True,
        download_name=zip_name,
    )


@app.route("/api/roughcut/jobs/<job_id>/motion/open-folder", methods=["POST"])
def api_motion_open_folder(job_id):
    """Reveal the job's local rendered motion graphics folder in Finder."""
    out_dir = ROUGHCUT_CACHE_DIR / job_id / "motion"
    out_dir.mkdir(parents=True, exist_ok=True)
    if sys.platform == "darwin" and not app.config.get("TESTING"):
        try:
            subprocess.Popen(["open", str(out_dir)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            return jsonify({"error": f"Could not open Finder: {e}"}), 500
    return jsonify({"ok": True, "path": str(out_dir)})


def _open_in_davinci_resolve(fcpxml_path: str, srt_path: str = "", reveal_finder: bool = True, final_srt_path: str = "") -> dict:
    """Launch/focus DaVinci Resolve on macOS and attempt 0-click API timeline import (Resolve Studio).

    On DaVinci Resolve Studio (with External Scripting -> Local enabled), directly calls
    mediaPool.ImportTimelineFromFile(fcpxml_path) + ImportMedia([srt_path]).
    On DaVinci Resolve Free (which disables external Python scripting), launches/focuses Resolve
    and reveals the exported .fcpxml in Finder so Cmd+Shift+I / drag-import takes 2 seconds.
    """
    res = {"opened": False, "auto_imported": False, "timeline_name": "", "message": ""}
    if sys.platform != "darwin" or app.config.get("TESTING"):
        return res

    app_path = Path("/Applications/DaVinci Resolve/DaVinci Resolve.app")
    if app_path.exists():
        try:
            subprocess.Popen(["open", "-a", "DaVinci Resolve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            res["opened"] = True
        except Exception as e:
            log.warning("Could not open DaVinci Resolve: %s", e)

    # Attempt Blackmagic DaVinciResolveScript direct import (works automatically on Resolve Studio)
    dev_mod = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules")
    fusion_lib = Path("/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so")
    if dev_mod.exists() and fusion_lib.exists():
        try:
            os.environ.setdefault("RESOLVE_SCRIPT_API", "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting")
            os.environ.setdefault("RESOLVE_SCRIPT_LIB", str(fusion_lib))
            if str(dev_mod) not in sys.path:
                sys.path.insert(0, str(dev_mod))
            import DaVinciResolveScript as dvr  # type: ignore
            resolve = dvr.scriptapp("Resolve")
            if resolve:
                pm = resolve.GetProjectManager()
                proj = pm.GetCurrentProject() if pm else None
                mp = proj.GetMediaPool() if proj else None
                if mp:
                    tl = mp.ImportTimelineFromFile(
                        str(fcpxml_path),
                        {"importSourceClips": True},
                    )
                    if tl:
                        res["auto_imported"] = True
                        res["timeline_name"] = str(tl.GetName() or "")
                        if srt_path and os.path.exists(srt_path):
                            try:
                                mp.ImportMedia([p for p in (str(srt_path), final_srt_path) if p])
                            except Exception:
                                pass
                        res["message"] = f"Auto-imported timeline into DaVinci Resolve ({res['timeline_name']})"
                        return res
        except Exception as e:
            log.info("DaVinci Resolve scripting API unavailable (Free edition or no open project): %s", e)

    if reveal_finder and fcpxml_path and os.path.exists(fcpxml_path):
        try:
            subprocess.Popen(["open", "-R", str(fcpxml_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

    if res["opened"]:
        res["message"] = "Opened DaVinci Resolve & revealed .fcpxml — press Cmd+Shift+I in Resolve to import timeline."
    else:
        res["message"] = "Exported .fcpxml — open DaVinci Resolve and press Cmd+Shift+I to import."
    return res


def _find_or_create_producer_for_roughcut(job: dict, analysis: dict) -> dict:
    """Resolve the matching Producer project for a Rough Cut job (or auto-create one for standalone recordings)."""
    job_id = job["id"]
    # 1. Exact roughcut_job_id link
    with with_db() as conn:
        row = conn.execute(
            "SELECT id FROM producer_projects WHERE roughcut_job_id = ? ORDER BY updated_at DESC LIMIT 1",
            (job_id,),
        ).fetchone()
    if row:
        p = prod.get_project(row["id"])
        if p:
            return p

    projects = prod.list_projects()
    pkg_dir = (job.get("package_dir") or "").strip()
    pkg_real = os.path.realpath(pkg_dir) if pkg_dir and os.path.exists(pkg_dir) else ""

    # 2. Match by package_dir <-> folder_path (exact or subfolder)
    if pkg_real:
        for p in projects:
            fp = (p.get("folder_path") or "").strip()
            if not fp:
                continue
            fp_real = os.path.realpath(fp) if os.path.exists(fp) else fp
            if pkg_real == fp_real or pkg_real.startswith(fp_real + os.sep) or fp_real.startswith(pkg_real + os.sep):
                if not p.get("roughcut_job_id"):
                    _producer_update(p["id"], roughcut_job_id=job_id)
                return prod.get_project(p["id"]) or p

    # 3. Smart ticker / stem token match against active (non-published) Producer projects
    vid_name = job.get("video_filename") or Path(job.get("video_path") or "").name
    stem = Path(vid_name).stem
    stem_tokens = {
        tok.upper() for tok in re.findall(r"[A-Za-z]{2,12}", stem)
        if tok.lower() not in ("video", "recording", "untitled", "raw", "final", "cfr", "clip", "cut", "mp4", "mov")
    }
    if stem_tokens:
        active_projs = [p for p in projects if p.get("status") != "published"]
        for p in active_projs:
            tk = (p.get("ticker") or "").strip().upper()
            if tk and tk != "VIDEO" and tk != "NEW" and tk in stem_tokens:
                _producer_update(p["id"], roughcut_job_id=job_id)
                return prod.get_project(p["id"]) or p
        for p in active_projs:
            title_toks = {t.upper() for t in re.findall(r"[A-Za-z]{3,14}", (p.get("title") or "") + " " + Path(p.get("folder_path") or "").name)}
            if stem_tokens & title_toks:
                _producer_update(p["id"], roughcut_job_id=job_id)
                return prod.get_project(p["id"]) or p

    # 4. Auto-create a Publish Kit Producer project seeded with script or kept transcript
    kept_transcript = " ".join(
        (u.get("text") or "").strip() for u in (analysis.get("units") or []) if u.get("keep")
    ).strip()
    seed_script = (job.get("script_text") or "").strip() or kept_transcript
    clean_title = re.sub(r"^\d+\s*[-_–—]\s*", "", stem).strip() or stem or "Video"
    inferred_tk = prod.infer_ticker_from_text(f"{clean_title}\n{seed_script[:3000]}", "")
    cfg = load_config()
    sponsors = {
        "fiscal": bool(cfg.get("producer_default_fiscal", True)),
        "kalshi": bool(cfg.get("producer_default_kalshi", True)),
        "custom": "",
    }
    pid = uuid.uuid4().hex[:12]
    with with_db() as conn:
        conn.execute(
            "INSERT INTO producer_projects (id, ticker, title, status, busy, status_message, "
            "pitch_text, script_text, roughcut_job_id, runtime_tier, pdf_dark, sponsors_json) "
            "VALUES (?, ?, ?, 'packaging', 0, 'Exported from Rough Cut — preparing Publish Kit…', ?, ?, ?, 'tight', ?, ?)",
            (
                pid,
                inferred_tk[:18],
                clean_title[:120],
                seed_script[:15000],
                seed_script[:40000],
                job_id,
                1 if cfg.get("producer_pdf_dark", False) else 0,
                json.dumps(sponsors),
            ),
        )
        conn.commit()
    prod.init_publish_only_project(
        pid,
        ticker_hint=inferred_tk,
        title_hint=clean_title,
        notes_text=seed_script[:15000],
        auto_generate=False,
    )
    if seed_script:
        _producer_update(pid, script_text=seed_script[:40000], roughcut_job_id=job_id)
    return prod.get_project(pid)


@app.route("/api/roughcut/jobs/<job_id>/color-preview", methods=["GET"])
def api_roughcut_color_preview(job_id):
    """Serve a fast cached preview frame of this exact Rough Cut video with `raw`, `look1`, or `look2` applied."""
    look = color_eng.normalize_look_id(request.args.get("look") or color_eng.DEFAULT_COLOR_LOOK)
    t_arg = request.args.get("t", "").strip()
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    cfr_p = (job.get("cfr_path") or "").strip()
    vid_p = (job.get("video_path") or "").strip()
    src_video = cfr_p if (cfr_p and os.path.exists(cfr_p)) else vid_p
    if not src_video or not os.path.exists(src_video):
        return jsonify({"error": "Source video missing on disk"}), 404

    seek_sec = 15.0
    if t_arg:
        try:
            seek_sec = max(0.5, float(t_arg))
        except ValueError:
            seek_sec = 15.0
    else:
        try:
            analysis = json.loads(job.get("analysis_json") or "{}")
            kept = [u for u in (analysis.get("units") or []) if u.get("keep")]
            if kept:
                mid_u = kept[min(len(kept) - 1, max(0, min(4, len(kept) // 6)))]
                seek_sec = max(1.0, 0.5 * (float(mid_u.get("start", 5.0)) + float(mid_u.get("end", 10.0))))
        except Exception:
            pass

    cache_dir = APP_DIR / "roughcut" / job_id / "color_previews"
    try:
        jpg_path = color_eng.generate_color_preview_jpg(src_video, look, cache_dir, seek_sec=seek_sec)
        return send_file(str(jpg_path), mimetype="image/jpeg", max_age=3600)
    except Exception as e:
        log.warning("Color preview failed for %s (%s): %s", job_id, look, e)
        return jsonify({"error": str(e)}), 500


@app.route("/api/roughcut/jobs/<job_id>/color-look", methods=["POST"])
def api_roughcut_set_color_look(job_id):
    """Save the chosen per-video Studio Color Grade (`raw`, `look1`, `look2`) on this Rough Cut job."""
    data = request.json or {}
    look = color_eng.normalize_look_id(data.get("color_look") or data.get("look"))
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    motion_data = json.loads(job.get("motion_json") or "{}")
    if not isinstance(motion_data, dict):
        motion_data = {}
    motion_data["color_look"] = look
    _roughcut_update(job_id, motion_json=json.dumps(motion_data))
    cfr_p = (job.get("cfr_path") or "").strip()
    vid_p = (job.get("video_path") or "").strip()
    src_video = cfr_p if (cfr_p and os.path.exists(cfr_p)) else vid_p
    prebake = {"status": "raw"}
    if src_video and os.path.exists(src_video):
        try:
            if look == "raw":
                color_eng.cancel_background_prebake(src_video)
                prebake = {"status": "raw", "cached": True}
            else:
                prebake = color_eng.start_background_prebake(src_video, look)
        except Exception as pe:
            log.debug("Pre-bake start failed on look toggle: %s", pe)
    return jsonify({"ok": True, "color_look": look, "prebake": prebake, "looks": color_eng.list_color_looks()})


_roughcut_export_tasks: dict[str, dict] = {}
_roughcut_export_lock = threading.Lock()


def _set_export_task(task_id: str, **updates):
    if not task_id:
        return
    with _roughcut_export_lock:
        t = _roughcut_export_tasks.get(task_id)
        if t is not None:
            t.update(updates)


@cc_work.timed("Export to DaVinci")
def _run_roughcut_export_core(job_id: str, data: dict, task_id: str = "") -> tuple[dict, int]:
    mode = data.get("mode", "prevet_multitrack")
    if mode not in ("prevet_multitrack", "prevet", "dual_track", "rippled"):
        mode = "prevet_multitrack"
    auto_open_resolve = bool(data.get("auto_open_resolve", True))
    include_markers_edl = bool(data.get("include_markers_edl", mode == "dual_track"))
    auto_publish_kit = bool(data.get("auto_publish_kit", True))
    auto_mine_shorts = bool(data.get("auto_mine_shorts", False))
    auto_draft_x_thread = bool(data.get("auto_draft_x_thread", False))

    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return {"error": "Job not found"}, 404
    if job["status"] != "ready":
        return {"error": "Job is not ready to export"}, 400

    analysis = json.loads(job["analysis_json"] or "{}")
    try:
        ad = lessons.ad_for_export(analysis.get("units") or [], data.get("ad")) if mode != "dual_track" else None
    except ValueError as e:
        return {"error": str(e)}, 400
    timeline = json.loads(job["timeline_json"] or "{}")
    video_info = json.loads(job["video_info_json"] or "{}")
    visuals_data = json.loads(job.get("visuals_json") or "{}")
    review = mode == "dual_track"  # that one is only for review
    both_cfg = {"title_style": "file", "subscribe_page": False} if review else load_config()
    if data.get("put_both_in") and not review:  # he was told one is missing and wants it in
        both_cfg = {**both_cfg, "title_style": "reel", "subscribe_page": True}
        for p in visuals_data.get("placements") or []:
            if p.get("kind") in ("title_card", "title_slide", subscribe.KIND):
                p["enabled"] = True
    title_reel.apply(visuals_data, both_cfg, analysis.get("units"))
    subscribe.apply(visuals_data, analysis.get("units"), both_cfg)
    needs_both = not review and not data.get("without_both")
    if needs_both and (gone := must.missing(visuals_data.get("placements"), analysis.get("units"), both_cfg)):
        return {"error": must.say(gone), "missing": gone}, 409
    if data.get("put_both_in") and not review:
        _roughcut_update(job_id, visuals_json=json.dumps(visuals_data))
    prevet_data = json.loads(job.get("prevet_json") or "{}")
    motion_data = _load_job_motion(job, visuals_data, analysis_units=analysis.get("units"))
    motion_cues = motion_data.get("cues") or []
    p3_modes = motion_data.get("phase3_modes") or {}

    placements = []
    for pl in (visuals_data.get("placements") or []):
        kind = (pl.get("kind") or "").strip().lower()
        pid = str(pl.get("id") or "")
        if kind in ("title_card", "title_slide", subscribe.KIND):
            placements.append(pl)
            continue
        if mot.should_suppress_raw_phase3_placement(pl, p3_modes.get(pid), motion_cues):
            continue
        placements.append(pl)

    motion_placements = mot.motion_cues_to_visual_placements(motion_cues)
    held_note = " · ".join(filter(None, [factlock.notes(motion_cues), labels.text(motion_cues)]))
    outdated = mot.repair_cues(
        [{**c} for c in motion_cues if c.get("enabled") and c.get("rendered_path")], motion_data.get("phase3_items")
    )
    if motion_placements:
        placements.extend(motion_placements)

    music_cfg = None
    m_mode = (motion_data.get("music_mode") or "off").strip().lower()
    m_track = (motion_data.get("music_track") or "").strip()
    if m_mode in ("hook_only", "full") and m_track:
        mot.ensure_motion_audio_library()
        m_path = Path(m_track) if os.path.isabs(m_track) else (mot.MOTION_MUSIC_DIR / m_track)
        if m_path.is_file():
            music_cfg = {"mode": m_mode, "path": str(m_path), "gain_db": -26.0}

    cfr_p = (job.get("cfr_path") or "").strip()
    vid_p = (job.get("video_path") or "").strip()
    src_video = cfr_p if (cfr_p and os.path.exists(cfr_p)) else vid_p
    if not src_video or not os.path.exists(src_video):
        return {"error": f"Source video missing on disk: {cfr_p or vid_p}"}, 400

    color_look = color_eng.normalize_look_id(
        data.get("color_look") or motion_data.get("color_look") or color_eng.DEFAULT_COLOR_LOOK
    )
    export_src_video = src_video
    grade_warning = ""
    if color_look != "raw":
        look_lbl = "Look 1" if color_look == "look1" else "Look 2"
        pb_st = color_eng.get_prebake_status(src_video, color_look)
        if pb_st.get("cached"):
            _set_export_task(task_id, progress=100, message=f"{look_lbl} Color Grade cached ✓ — writing timeline…")
        else:
            init_pct = int(pb_st.get("pct") or 0)
            _set_export_task(
                task_id,
                progress=init_pct,
                message=f"Baking {look_lbl} Color Grade · {init_pct}%…" if init_pct > 0 else f"Baking {look_lbl} Color Grade…",
            )

        def _on_grade_progress(pct: int, eta_sec):
            eta_s = f" · ~{eta_sec}s left" if (eta_sec and eta_sec > 2 and pct < 99) else ""
            _set_export_task(task_id, progress=pct, message=f"Baking {look_lbl} Color Grade · {pct}%{eta_s}")

        try:
            with cc_work.work("Color look at export", job_id):
                export_src_video = color_eng.render_graded_video_if_needed(
                    src_video, color_look, progress_cb=_on_grade_progress
                )
        except Exception as ce:
            log.warning("Studio color grade (%s) skipped on export; using raw source: %s", color_look, ce)
            grade_warning = f"{look_lbl} color grade failed ({str(ce)[:140]}) — exported using raw ungraded video."
            export_src_video = src_video

    raise_db, sound = 0.0, {}
    if loudness.on():
        _set_export_task(task_id, message="Setting the sound level…")
        if export_src_video == src_video:
            export_src_video = loudness.copy_of(src_video)
        raise_db = loudness.plan(src_video)["gain"] if export_src_video != src_video else 0.0
        sound = loudness.check(export_src_video)

    _set_export_task(task_id, message="Writing DaVinci Resolve .fcpxml & .srt timeline…")
    out_dir = Path(data.get("output_dir") or Path(src_video).parent)
    stem = Path(job["video_path"]).stem
    has_vis = any(v.get("enabled") and v.get("file_path") and os.path.exists(v["file_path"]) for v in placements)
    if mode == "prevet_multitrack":
        suffix = "_prevetted_3track.fcpxml"
    elif mode == "prevet":
        suffix = "_prevetted.fcpxml"
    elif mode == "dual_track":
        suffix = "_roughcut_3track.fcpxml" if has_vis else "_roughcut_2track.fcpxml"
    else:
        suffix = "_roughcut.fcpxml"
    fcpxml_path = str(out_dir / f"{stem}{suffix}")
    srt_path = str(out_dir / f"{stem}_roughcut.srt")
    final_srt_path = str(out_dir / f"{stem}_captions_spare_clips_deleted.srt")
    markers_edl_path = ""
    placed: list[dict] = []

    titles = []

    under_title: list[dict] = []

    def _twice(make: Callable[[], str]) -> str:
        try:
            return make()
        except title_reel.TitleFailed as e:
            log.warning("Trying it once more: %s", e)
            return make()

    def _make_title(shown: list) -> str:
        _set_export_task(task_id, message="Making your film reel title… · about 30 seconds")
        with cc_work.work("Title page", job_id):
            titles.append(_twice(lambda: title_reel.make(export_src_video, shown, ROUGHCUT_CACHE_DIR / job_id / "motion")))
        return titles[-1]

    sub_note, sub_why, subscribe_cfg = "", "", load_config()

    def _make_subscribe(spot: dict, left_out: list) -> str:
        nonlocal sub_note, sub_why
        sub_note = f"The subscribe page couldn't be made ({spot['error']}), so this export goes without it." if spot.get("error") else ""
        sub_why = spot.get("error") or ""
        if spot.get("error"):
            log.warning("Subscribe page left out of export %s: %s", job_id, spot["error"])
            return ""
        _set_export_task(task_id, message="Making your subscribe page… · about 30 seconds")
        try:
            with cc_work.work("Subscribe page", job_id):
                page = _twice(lambda: subscribe.make(export_src_video, spot, subscribe_cfg, ROUGHCUT_CACHE_DIR / job_id / "motion"))
        except title_reel.TitleFailed as e:
            log.warning("Subscribe page skipped on export: %s", e)
            sub_note = f"The subscribe page couldn't be made ({e}), so this export goes without it."
            sub_why = f"it couldn't be made ({e})"
            return ""
        if spot.get("moved"):
            at = int(spot["start"] / float(video_info.get("fps") or 30))
            sub_note = f"The subscribe page plays at {at // 60}:{at % 60:02d}, because {spot['moved']}."
        if left_out:
            names = ", ".join(str(v.get("note") or v.get("filename") or "a graphic")[:60] for v in left_out)
            sub_note = f"{sub_note} Left out because the subscribe page is on screen there: {names}.".strip()
        return page

    def _write_timeline():
        placed.clear()
        under_title.clear()
        rc.export_fcpxml(
            export_src_video, video_info, timeline, fcpxml_path,
            mode=mode, units=analysis.get("units", []), visuals=placements, prevet_data=prevet_data,
            music_cfg=music_cfg, ad=ad, placed=placed, make_title=_make_title, make_subscribe=_make_subscribe, under_title=under_title,
            raise_db=raise_db,
        )

    title_warning, title_why, reels = "", "", [p for p in placements if p.get("reel") and p.get("enabled")]
    try:
        _write_timeline()
        if reels and not titles:
            raise title_reel.TitleFailed("the sentence it follows isn't in the cut")
    except title_reel.TitleFailed as e:
        log.warning("Film reel title skipped on export: %s", e)
        for p in reels:
            title_reel.plain(p)
        title_why = f"it couldn't be made ({e})"
        title_warning = f"The film reel title couldn't be made ({e})" + (
            ", so your other title card is in its place." if any(p.get("enabled") for p in reels) else ", so this export has no title.")
        _write_timeline()
    # What counts is what is in the file DaVinci gets
    if needs_both and (gone := must.missing(placements, analysis.get("units"), both_cfg, xml=fcpxml_path, why={must.TITLE: title_why, must.SUBSCRIBE: sub_why})):
        log.warning("Export %s stopped: %s", job_id, must.say(gone))
        return {"error": must.say(gone), "missing": gone}, 409
    if under_title:
        names = ", ".join(str(v.get("note") or v.get("filename") or "a graphic")[:60] for v in under_title)
        title_warning = f"{title_warning} Left out because your title plays there: {names}.".strip()
    if mode == "dual_track":  # the recording's own timecode
        placed = [{"src": 0.0, "src_end": float(video_info.get("duration") or 1e6), "at": 0.0, "clean": 0.0}]
    rc.export_srt(analysis.get("units", []), timeline, srt_path, placed=placed)
    if any(p["at"] - p["clean"] > 0.01 for p in placed):
        rc.export_srt(analysis.get("units", []), timeline, final_srt_path, placed=placed, clean=True)
    else:
        Path(final_srt_path).unlink(missing_ok=True)  # one from an earlier export would no longer match
        final_srt_path = ""
    if include_markers_edl:
        markers_edl_path = str(out_dir / f"{stem}_roughcut_markers.edl")
        rc.export_markers_edl(
            analysis.get("units", []), timeline, markers_edl_path,
            mode=("dual_track" if mode == "dual_track" else "rippled"), title=stem[:32], placed=placed,
        )
    _roughcut_update(job_id, fcpxml_path=fcpxml_path, srt_path=srt_path)
    # Automation Rule: Exporting to Resolve advances Editing -> Packaging (surfacing video in Title Lab!)
    try:
        cur_rc_st = (job.get("stage") or "editing").strip().lower()
        if cur_rc_st not in ("published", "archived"):
            res_sync = pipe.sync_stage_everywhere("packaging", roughcut_id=job_id)
            if res_sync.get("project_id"):
                pipe.update_checklist_item(res_sync["project_id"], "roughcut_export", done=True, source="generated", auto_advance=True)
    except Exception as e:
        log.warning("Stage auto-advance on Resolve export skipped: %s", e)

    _set_export_task(task_id, message="Opening DaVinci Resolve & starting Publish Kit…")
    resolve_info = {"opened": False, "auto_imported": False, "timeline_name": "", "message": ""}
    if auto_open_resolve:
        resolve_info = _open_in_davinci_resolve(fcpxml_path, srt_path, reveal_finder=True, final_srt_path=final_srt_path)

    producer_project_id = ""
    publish_kit_started = False
    shorts_mining_started = False
    shorts_task_id = ""
    x_thread_started = False
    try:
        proj = _find_or_create_producer_for_roughcut(job, analysis)
        if proj and proj.get("id"):
            producer_project_id = proj["id"]
            if auto_publish_kit and not proj.get("busy"):
                phase4_summary = ""
                try:
                    phase4_summary = vis.build_phase4_summary(
                        analysis.get("units", []),
                        timeline,
                        int(analysis.get("script_sentence_count", 0)),
                    )
                except Exception as e:
                    log.warning("Could not build phase4 summary on export: %s", e)
                publish_kit_started = prod.start_publish_kit_worker(producer_project_id, phase4_summary=phase4_summary)
    except Exception as e:
        log.warning("Auto-publish handoff after Resolve export failed: %s", e)

    if auto_mine_shorts:
        try:
            task_info = shorts_eng.start_mine_shorts_task("roughcut", job_id, count=0, use_llm=True)
            if isinstance(task_info, dict) and task_info.get("task_id"):
                shorts_mining_started = True
                shorts_task_id = str(task_info["task_id"])
        except Exception as e:
            log.warning("Auto-mine Shorts on Resolve export skipped: %s", e)

    if auto_draft_x_thread and producer_project_id:
        try:
            xthreads_eng.start_synthesize_worker(producer_project_id)
            x_thread_started = True
        except Exception as e:
            log.warning("Auto-draft X Thread on Resolve export skipped: %s", e)

    return {
        "ok": True,
        "mode": mode,
        "color_look": color_look,
        "graded_video_path": export_src_video,
        "sound": sound,
        "warning": " ".join(filter(None, [
            grade_warning, title_warning, sub_note, sound.get("note"), held_note and f"{held_note} (Step 3).",
            outdated and f"{outdated} graphic(s) have fixes that aren't in this export; press Render in Step 3, then export again.",
        ])),
        "fcpxml_path": fcpxml_path,
        "srt_path": srt_path,
        "final_srt_path": final_srt_path,
        "markers_edl_path": markers_edl_path,
        "resolve": resolve_info,
        "producer_project_id": producer_project_id,
        "publish_kit_started": publish_kit_started,
        "shorts_mining_started": shorts_mining_started,
        "shorts_task_id": shorts_task_id,
        "x_thread_started": x_thread_started,
        "both_in": needs_both and must.is_video(analysis.get("units")),
        "clip_count": timeline.get("clip_count", 0),
        "visual_count": sum(1 for v in placements if v.get("enabled")),
        "kept_duration": timeline.get("kept_duration", 0),
        "cut_duration": timeline.get("cut_duration", 0),
        "cut_pct": timeline.get("cut_pct", 0),
    }, 200


@app.route("/api/roughcut/export-tasks/<task_id>", methods=["GET"])
def api_roughcut_export_task_status(task_id):
    with _roughcut_export_lock:
        t = dict(_roughcut_export_tasks.get(task_id) or {})
    if not t:
        return jsonify({"error": "Export task not found"}), 404
    t["elapsed_sec"] = round(time.time() - float(t.get("started_at") or time.time()), 1)
    return jsonify({"ok": True, **t})


@app.route("/api/roughcut/jobs/<job_id>/ad", methods=["GET"])
def api_roughcut_ad(job_id):
    """The ads he reuses and the best places for one in this video. `planned` is the Kalshi mark on the video's card."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT analysis_json, motion_json FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
        card = conn.execute("SELECT MAX(kalshi_ad) FROM producer_projects WHERE roughcut_job_id = ?", (job_id,)).fetchone()
    if not job:
        return jsonify({"error": "Job not found"}), 404
    units = json.loads(job["analysis_json"] or "{}").get("units") or []
    cues = json.loads(job["motion_json"] or "{}").get("cues") or []
    return jsonify({"ok": True, "planned": bool(card and card[0]), **lessons.ad_choices(units, cues)})


@app.route("/api/lessons", methods=["GET", "POST"])
def api_lessons():
    """What ClipCutter learned from his finished edits. POST {"item", "off"} drops or restores one thing, or a switch."""
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if data.get("item"):
            lessons.set_off(str(data["item"]), bool(data.get("off", True)))
        switches = {k: bool(data[k]) for k in ("learn_from_edits", "keep_sentence_starts") if k in data}
        if switches:
            lessons.set_switches(switches)
        if data.get("look"):
            lessons.scan()
    return jsonify({"ok": True, **lessons.report()})


@app.route("/api/roughcut/jobs/<job_id>/export", methods=["POST"])
def api_roughcut_export(job_id):
    """Export DaVinci Resolve .fcpxml (prevet_multitrack, prevet, dual_track, or rippled) + synced .srt (+ optional markers .edl).
    Supports `async: true` so full-video Studio Color Grade renders never hit WKWebView's 60s fetch timeout."""
    data = request.json or {}
    if bool(data.get("async")):
        tid = f"exp_{uuid.uuid4().hex[:10]}"
        look = color_eng.normalize_look_id(data.get("color_look") or "")
        init_msg = (
            f"Rendering {'Look 1' if look == 'look1' else 'Look 2'} Studio Color Grade…"
            if look != "raw"
            else "Exporting DaVinci Resolve timeline…"
        )
        with _roughcut_export_lock:
            # A second click on Export while the same one is running follows that one
            running = next((t for t in _roughcut_export_tasks.values() if t["status"] == "running" and t["job_id"] == job_id and t["asked"] == data), None)
            if running:
                return jsonify({"ok": True, "async": True, "task_id": running["task_id"], "status": "running", "message": running["message"]})
            _roughcut_export_tasks[tid] = {
                "task_id": tid,
                "asked": data,
                "job_id": job_id,
                "status": "running",
                "message": init_msg,
                "started_at": time.time(),
                "result": None,
                "error": "",
            }
            if len(_roughcut_export_tasks) > 60:
                finished_keys = [
                    k for k, v in _roughcut_export_tasks.items()
                    if v.get("status") != "running" and k != tid
                ]
                for old_k in finished_keys[: max(0, len(_roughcut_export_tasks) - 60)]:
                    _roughcut_export_tasks.pop(old_k, None)

        def _worker():
            try:
                res, code = _run_roughcut_export_core(job_id, data, task_id=tid)
                if code >= 400 or res.get("error"):
                    _set_export_task(tid, status="error", error=res.get("error") or f"HTTP {code}", missing=res.get("missing"), message="Export failed")
                else:
                    _set_export_task(tid, status="done", result=res, message="Exported & Ready for DaVinci Resolve")
            except Exception as e:
                log.exception("Async Rough Cut export failed for %s", job_id)
                _set_export_task(tid, status="error", error=str(e), message="Export failed")

        threading.Thread(target=_worker, daemon=True, name=f"rc-export-{job_id[:8]}").start()
        return jsonify({"ok": True, "async": True, "task_id": tid, "status": "running", "message": init_msg})

    res, code = _run_roughcut_export_core(job_id, data)
    return jsonify(res), code


@app.route("/api/roughcut/jobs/<job_id>/reanalyze", methods=["POST"])
def api_roughcut_reanalyze(job_id):
    """Instantly re-run cut selection (Heuristic v4 or configured AI Editorial Engine) + visual alignment
    using the cached transcript & WAV — skips Whisper so iterating takes 0.3s-8s instead of 60s!"""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    old_an = json.loads(job.get("analysis_json") or "{}")
    old_units = old_an.get("units") or []
    if not old_units:
        return jsonify({"error": "No cached transcript yet — run full Retry instead"}), 400

    video_info = json.loads(job.get("video_info_json") or "{}")
    settings = {**rc.DEFAULT_SETTINGS, **json.loads(job.get("settings_json") or "{}")}
    wav_path = job.get("wav_path") or ""
    if wav_path and os.path.exists(wav_path):
        audio_info = rc.load_audio_and_energy(wav_path)
        _rc_cache_energy(job_id, audio_info["db"], audio_info["thresh_db"])
    else:
        db_arr, thresh_db = _rc_get_energy(job_id, wav_path)
        audio_info = {
            "duration": float(video_info.get("duration") or 0.0),
            "db": db_arr,
            "thresh_db": float(old_an.get("energy_thresh_db", thresh_db)),
            "noise_floor_db": float(old_an.get("noise_floor_db", -55.0)),
            "speech_level_db": float(old_an.get("speech_level_db", -20.0)),
        }

    # Reconstruct utterance chunks from cached Whisper word timestamps
    by_cid: dict[int, list[dict]] = {}
    for u in old_units:
        by_cid.setdefault(int(u.get("chunk_id", u["uid"])), []).append(u)
    chunks = []
    for cid in sorted(by_cid.keys()):
        us = by_cid[cid]
        ws = [w for u in us for w in (u.get("words") or [])]
        chunks.append({
            "id": cid,
            "start": us[0]["start"],
            "end": us[-1]["end"],
            "words": ws,
            "text": " ".join(u["text"] for u in us),
        })

    job_script_text = job.get("script_text") or ""
    analysis = rc.analyze_roughcut(chunks, audio_info, script_text=job_script_text)
    cfg = load_config()
    llm_prov = (cfg.get("llm_editor_provider") or "off").strip().lower()
    if llm_prov != "off":
        analysis["units"], ed_engine = llm_ed.refine_cuts_with_llm(
            analysis["units"],
            provider=llm_prov,
            api_key=cfg.get("llm_editor_api_key") or "",
            model=cfg.get("llm_editor_model") or "",
            script_text=job_script_text,
            lessons=lessons.examples(),
        )
        analysis["cut_engine"] = ed_engine
    else:
        analysis["cut_engine"] = "heuristic-v4"
    lessons.keep_sentence_starts(analysis["units"])

    # Re-align visuals + persistent title card against the updated kept units
    package_dir = (job.get("package_dir") or "").strip()
    package = vis.scan_phase3_package(package_dir) if (package_dir and os.path.isdir(package_dir)) else None
    title_card_cfg = title_reel.card_cfg(cfg)
    has_tc = bool(title_card_cfg["path"] and os.path.isfile(title_card_cfg["path"]))
    visuals_data = (
        vis.align_visuals_to_roughcut(package, analysis["units"], float(video_info.get("duration") or 0.0), title_card_cfg=title_card_cfg)
        if (package or has_tc)
        else json.loads(job.get("visuals_json") or '{"package_dir":"","map_source":"","placements":[],"extra_assets":[]}')
    )
    title_reel.apply(visuals_data, cfg, analysis["units"])
    subscribe.apply(visuals_data, analysis["units"], cfg)

    timeline = rc.build_timeline(
        analysis["units"],
        audio_info["db"],
        analysis["energy_thresh_db"],
        float(video_info.get("duration") or 0.0),
        fps_num=int(video_info.get("fps_num", 30)),
        fps_den=int(video_info.get("fps_den", 1)),
        pre_pad_ms=int(settings["pre_pad_ms"]),
        post_pad_ms=int(settings["post_pad_ms"]),
        min_silence_ms=int(settings["min_silence_ms"]),
        reorder_suggestions=analysis.get("reorder_suggestions"),
        reorder_to_script=bool(settings.get("reorder_to_script", False)),
    )

    prevet_data = rc.extract_prevet_data(
        analysis["units"],
        audio_info["db"],
        analysis,
        float(video_info.get("duration") or 0.0),
        min_silence_ms=int(settings["min_silence_ms"]),
    )

    if cfg.get("smart_take_verify", True):
        changed_v, v_note = llm_ed.verify_take_clusters_with_ai(
            analysis["units"],
            prevet_data,
            provider=llm_prov,
            api_key=cfg.get("llm_editor_api_key") or "",
            model=cfg.get("llm_editor_model") or "",
        )
        changed_r, ai_repeat_clusters, r_note = llm_ed.audit_surviving_repetitions_with_ai(
            analysis["units"],
            script_text=job_script_text,
            provider=llm_prov,
            api_key=cfg.get("llm_editor_api_key") or "",
            model=cfg.get("llm_editor_model") or "",
        )
        if ai_repeat_clusters:
            analysis["ai_repeat_clusters"] = ai_repeat_clusters
        if changed_v or changed_r or ai_repeat_clusters:
            timeline = rc.build_timeline(
                analysis["units"],
                audio_info["db"],
                analysis["energy_thresh_db"],
                float(video_info.get("duration") or 0.0),
                fps_num=int(video_info.get("fps_num") or 30),
                fps_den=int(video_info.get("fps_den") or 1),
                pre_pad_ms=int(settings["pre_pad_ms"]),
                post_pad_ms=int(settings["post_pad_ms"]),
                min_silence_ms=int(settings["min_silence_ms"]),
                reorder_suggestions=analysis.get("reorder_suggestions"),
                reorder_to_script=bool(settings.get("reorder_to_script", False)),
            )
            prevet_data = rc.extract_prevet_data(
                analysis["units"],
                audio_info["db"],
                analysis,
                float(video_info.get("duration") or 0.0),
                min_silence_ms=int(settings["min_silence_ms"]),
                ai_repeat_clusters=ai_repeat_clusters,
            )
            notes = [n for n in (v_note if changed_v else "", r_note if (changed_r or ai_repeat_clusters) else "") if n]
            if notes:
                analysis["cut_engine"] = f"{analysis.get('cut_engine', 'heuristic-v4')} + {' + '.join(notes)}"

    _roughcut_update(
        job_id,
        analysis_json=json.dumps(analysis),
        timeline_json=json.dumps(timeline),
        visuals_json=json.dumps(visuals_data),
        prevet_json=json.dumps(prevet_data),
    )
    return jsonify({
        "ok": True,
        "cut_engine": analysis.get("cut_engine", "heuristic-v4"),
        "units": analysis["units"],
        "reorder_suggestions": analysis.get("reorder_suggestions", []),
        "timeline": timeline,
        "visuals": visuals_data,
        "prevet": prevet_data,
    })


@app.route("/api/roughcut/jobs/<job_id>/retry", methods=["POST"])
def api_roughcut_retry(job_id):
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT id, status FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    with with_db() as conn:  # atomic claim: only one worker may own the job's work folder
        claimed = conn.execute(
            "UPDATE roughcut_jobs SET status = 'queued', progress = 0.0, error_text = '', status_message = 'Queued…' "
            "WHERE id = ? AND status IN ('ready', 'error')", (job_id,)
        ).rowcount
        conn.commit()
    if not claimed:
        return jsonify({"error": "This video is already being processed."}), 409
    threading.Thread(target=roughcut_process, args=(job_id,), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/roughcut/jobs/<job_id>", methods=["DELETE"])
def api_roughcut_delete(job_id):
    _rc_energy_cache.pop(job_id, None)
    with with_db() as conn:
        conn.execute("DELETE FROM roughcut_jobs WHERE id = ?", (job_id,))
        conn.commit()
    work_dir = ROUGHCUT_CACHE_DIR / job_id
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    return jsonify({"ok": True})


@app.route("/api/roughcut/jobs/<job_id>/media")
def api_roughcut_media(job_id):
    """Serve source video with HTTP Range support for instant browser jump-cut preview.
    Falls back cleanly from cfr_path to original video_path if the synced copy was moved."""
    with with_db() as conn:
        row = conn.execute("SELECT cfr_path, video_path FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return jsonify({"error": "Job not found"}), 404
    cfr_p = (row["cfr_path"] or "").strip()
    vid_p = (row["video_path"] or "").strip()
    path = cfr_p if (cfr_p and os.path.exists(cfr_p)) else vid_p
    if not path or not os.path.exists(path):
        return jsonify({"error": "Video file not found on disk"}), 404
    return send_file(path, conditional=True)


@app.route("/api/roughcut/pick-script", methods=["POST"])
def api_roughcut_pick_script():
    """Open native file dialog to pick a PDF/TXT/MD script."""
    try:
        windows = webview.windows
        if windows:
            result = windows[0].create_file_dialog(
                webview.OPEN_DIALOG,
                file_types=("Script Files (*.pdf;*.txt;*.md)",),
            )
            if result and len(result) > 0:
                return jsonify({"path": result[0]})
            return jsonify({"path": None, "cancelled": True})
        return jsonify({"error": "No window available"}), 500
    except Exception as e:
        return jsonify({"error": str(e)[:200]}), 500


@app.route("/api/roughcut/pick-folder", methods=["POST"])
def api_roughcut_pick_folder():
    """Open native folder dialog to pick a ChatGPT Phase 3 Editing Package folder."""
    try:
        windows = webview.windows
        if windows:
            result = windows[0].create_file_dialog(webview.FOLDER_DIALOG)
            if result and len(result) > 0:
                return jsonify({"path": result[0]})
            return jsonify({"path": None, "cancelled": True})
        return jsonify({"error": "No window available"}), 500
    except Exception as e:
        return jsonify({"error": str(e)[:200]}), 500


@app.route("/api/roughcut/pick-title-card", methods=["POST"])
def api_roughcut_pick_title_card():
    """Open native file dialog to pick a persistent channel title card (image or video)."""
    try:
        windows = webview.windows
        if windows:
            result = windows[0].create_file_dialog(
                webview.OPEN_DIALOG,
                file_types=("Title Card (*.png;*.jpg;*.jpeg;*.webp;*.mp4;*.mov;*.mkv;*.webm)",),
            )
            if result and len(result) > 0:
                return jsonify({"path": result[0]})
            return jsonify({"path": None, "cancelled": True})
        return jsonify({"error": "No window available"}), 500
    except Exception as e:
        return jsonify({"error": str(e)[:200]}), 500


@app.route("/api/roughcut/pick-image", methods=["POST"])
def api_roughcut_pick_image():
    """Open native macOS Finder dialog to pick an optional visual / chart / quote screenshot image."""
    try:
        windows = webview.windows
        if windows:
            result = windows[0].create_file_dialog(
                webview.OPEN_DIALOG,
                file_types=("Images (*.png;*.jpg;*.jpeg;*.webp;*.heic;*.gif)",),
            )
            if result and len(result) > 0:
                return jsonify({"path": result[0]})
            return jsonify({"path": None, "cancelled": True})
        # Running in a standard browser tab (no pywebview window): tell frontend to fall back to <input type="file">
        return jsonify({"path": None, "fallback": True})
    except Exception as e:
        return jsonify({"error": str(e)[:200], "fallback": True}), 200


@app.route("/api/roughcut/jobs/<job_id>/asset")
def api_roughcut_asset(job_id):
    """Safely serve a visual image/video asset belonging to this job's package, cache dir, or configured title card."""
    req_path = (request.args.get("path") or "").strip()
    if not req_path:
        return jsonify({"error": "path required"}), 400
    with with_db() as conn:
        row = conn.execute("SELECT package_dir, visuals_json FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return jsonify({"error": "Job not found"}), 404

    target = Path(req_path).resolve()
    allowed_roots = [(ROUGHCUT_CACHE_DIR / job_id).resolve()]
    if row["package_dir"]:
        allowed_roots.append(Path(row["package_dir"]).resolve())
    allowed_files = set()
    cfg_tc = (load_config().get("title_card_path") or "").strip()
    allowed_files.add(title_reel.SAMPLE.resolve())
    allowed_files.add((subscribe.PAGE_DIR / "sample.mp4").resolve())
    if cfg_tc:
        allowed_files.add(Path(cfg_tc).expanduser().resolve())
    # Also allow any file explicitly stored in this job's visuals_json (e.g. title card at job creation time)
    if row["visuals_json"]:
        try:
            vj = json.loads(row["visuals_json"])
            for p in vj.get("placements") or []:
                if p.get("file_path"):
                    allowed_files.add(Path(p["file_path"]).expanduser().resolve())
        except Exception:
            pass
    in_root = any(target == r or r in target.parents for r in allowed_roots)
    if not in_root and target not in allowed_files:
        return jsonify({"error": "Access denied outside job folder"}), 403
    if not target.exists() or not target.is_file():
        return jsonify({"error": "Asset not found"}), 404
    download = (request.args.get("download") or "").strip().lower() in ("1", "true", "yes")
    if download:
        return send_file(str(target), as_attachment=True, download_name=target.name)
    return send_file(str(target), conditional=True)


@app.route("/api/roughcut/jobs/<job_id>/visuals", methods=["PUT"])
def api_roughcut_visuals_update(job_id):
    """Toggle, swap, time-adjust, add, or remove visual aids for a rough cut job."""
    data = request.json or {}
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    visuals_data = json.loads(job.get("visuals_json") or '{"package_dir":"","map_source":"","placements":[],"extra_assets":[]}')
    analysis = json.loads(job.get("analysis_json") or "{}")
    video_info = json.loads(job.get("video_info_json") or "{}")
    duration = float(video_info.get("duration") or 0.0)
    subscribe.apply(visuals_data, analysis.get("units"), load_config())  # videos from before it have no row for it yet
    placements = visuals_data.setdefault("placements", [])
    action = data.get("action") or "update"

    if action == "update":
        vid = data.get("id")
        item = next((p for p in placements if p["id"] == vid), None)
        if not item:
            return jsonify({"error": "Visual placement not found"}), 404
        if "enabled" in data:
            item["enabled"] = bool(data["enabled"])
        if "file_path" in data and data["file_path"]:
            fp = str(Path(data["file_path"]).resolve())
            if not os.path.exists(fp):
                return jsonify({"error": "Replacement image not found"}), 400
            w, h = vis.read_image_size(fp)
            if item.get("reel"):
                title_reel.plain(item)
            item["file_path"] = fp
            item["filename"] = Path(fp).name
            item["width"] = w
            item["height"] = h
            item["enabled"] = True
            if item.get("kind") == "title_card":
                item["own_title"] = True
        if "start_sec" in data:
            item["start_sec"] = max(0.0, round(float(data["start_sec"]), 3))
        if "duration_sec" in data:
            dur = max(1.0, min(60.0, float(data["duration_sec"])))
            item["duration_sec"] = round(dur, 2)
            item["end_sec"] = round(min(duration or 99999.0, item["start_sec"] + dur), 3)
        elif "end_sec" in data:
            item["end_sec"] = max(item["start_sec"] + 0.5, round(float(data["end_sec"]), 3))
            item["duration_sec"] = round(item["end_sec"] - item["start_sec"], 2)
        if "start_uid" in data and data["start_uid"] is not None:
            u = next((x for x in analysis.get("units", []) if x["uid"] == int(data["start_uid"])), None)
            if u:
                dur = float(item.get("duration_sec") or 8.0)
                item["start_uid"] = u["uid"]
                item["end_uid"] = u["uid"]
                item["start_sec"] = round(float(u["start"]), 3)
                item["end_sec"] = round(min(duration or 99999.0, u["start"] + dur), 3)
                item["duration_sec"] = round(item["end_sec"] - item["start_sec"], 2)
                item["matched_text"] = u["text"][:110]
                item["enabled"] = True
    elif action == "add":
        raw_fp = str(data.get("file_path") or "").strip()
        fp = str(Path(raw_fp).resolve()) if raw_fp else ""  # Path("") would be the app folder
        if not os.path.isfile(fp):
            return jsonify({"error": "Image file not found"}), 400
        start_uid = data.get("start_uid")
        start_sec = float(data.get("start_sec") or 0.0)
        matched_text = ""
        if start_uid is not None:
            u = next((x for x in analysis.get("units", []) if x["uid"] == int(start_uid)), None)
            if u:
                start_sec = float(u["start"])
                matched_text = u["text"][:110]
        dur = max(1.5, float(data.get("duration_sec") or 8.0))
        w, h = vis.read_image_size(fp)
        placements.append({
            "id": uuid.uuid4().hex[:8],
            "kind": "extra",
            "file_path": fp,
            "filename": Path(fp).name,
            "width": w,
            "height": h,
            "enabled": True,
            "start_uid": int(start_uid) if start_uid is not None else None,
            "end_uid": int(start_uid) if start_uid is not None else None,
            "start_sec": round(start_sec, 3),
            "end_sec": round(min(duration or 99999.0, start_sec + dur), 3),
            "duration_sec": round(dur, 2),
            "cue_text": data.get("cue_text") or "Added manually",
            "matched_text": matched_text,
            "note": "Manual visual",
            "tickers": sorted(vis.extract_tickers_from_name(Path(fp).stem)),
            "suggested_swaps": [],
        })
        placements.sort(key=lambda p: (0 if p.get("start_uid") is not None else 1, p.get("start_sec", 0)))
    elif action == "delete":
        vid = data.get("id")
        for p in placements:  # these two are only hidden, or they'd come right back
            if p["id"] == vid and p.get("kind") in ("title_card", "title_slide", subscribe.KIND):
                p["enabled"] = False
        visuals_data["placements"] = [p for p in placements if p["id"] != vid or p.get("kind") in ("title_card", "title_slide", subscribe.KIND)]

    title_reel.apply(visuals_data, load_config(), analysis.get("units"))
    subscribe.apply(visuals_data, analysis.get("units"), load_config())
    _roughcut_update(job_id, visuals_json=json.dumps(visuals_data))
    return jsonify({"ok": True, "visuals": visuals_data})


@app.route("/api/roughcut/jobs/<job_id>/visuals/paste", methods=["POST"])
def api_roughcut_visuals_paste(job_id):
    """Save a clipboard-pasted PNG/JPEG (Cmd+V) and swap onto a beat or add at a unit."""
    data = request.json or {}
    data_url = (data.get("image_data") or "").strip()
    if not data_url.startswith("data:image/"):
        return jsonify({"error": "Invalid image data"}), 400

    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    header, b64 = data_url.split(",", 1)
    ext = ".jpg" if "jpeg" in header or "jpg" in header else (".webp" if "webp" in header else ".png")
    raw_bytes = base64.b64decode(b64)

    save_dir = Path(job["package_dir"]) if (job.get("package_dir") and os.path.isdir(job["package_dir"])) else (ROUGHCUT_CACHE_DIR / job_id / "visuals")
    save_dir.mkdir(parents=True, exist_ok=True)
    fname = f"pasted_{uuid.uuid4().hex[:6]}{ext}"
    out_path = str((save_dir / fname).resolve())
    with open(out_path, "wb") as f:
        f.write(raw_bytes)

    w, h = vis.read_image_size(out_path)
    visuals_data = json.loads(job.get("visuals_json") or '{"package_dir":"","map_source":"","placements":[],"extra_assets":[]}')
    analysis = json.loads(job.get("analysis_json") or "{}")
    video_info = json.loads(job.get("video_info_json") or "{}")
    duration = float(video_info.get("duration") or 0.0)
    placements = visuals_data.setdefault("placements", [])

    target_id = data.get("visual_id")
    if target_id:
        item = next((p for p in placements if p["id"] == target_id), None)
        if item:
            if item.get("reel"):
                title_reel.plain(item)
            item["file_path"] = out_path
            item["filename"] = fname
            item["width"] = w
            item["height"] = h
            item["kind"] = "clipboard"
            item["enabled"] = True
    else:
        start_uid = data.get("start_uid")
        start_sec = float(data.get("start_sec") or 0.0)
        matched_text = ""
        if start_uid is not None:
            u = next((x for x in analysis.get("units", []) if x["uid"] == int(start_uid)), None)
            if u:
                start_sec = float(u["start"])
                matched_text = u["text"][:110]
        dur = 8.0
        placements.append({
            "id": uuid.uuid4().hex[:8],
            "kind": "clipboard",
            "file_path": out_path,
            "filename": fname,
            "width": w,
            "height": h,
            "enabled": True,
            "start_uid": int(start_uid) if start_uid is not None else None,
            "end_uid": int(start_uid) if start_uid is not None else None,
            "start_sec": round(start_sec, 3),
            "end_sec": round(min(duration or 99999.0, start_sec + dur), 3),
            "duration_sec": dur,
            "cue_text": "Pasted from clipboard",
            "matched_text": matched_text,
            "note": "Clipboard capture",
            "tickers": [],
            "suggested_swaps": [],
        })
        placements.sort(key=lambda p: (0 if p.get("start_uid") is not None else 1, p.get("start_sec", 0)))

    _roughcut_update(job_id, visuals_json=json.dumps(visuals_data))
    return jsonify({"ok": True, "filename": fname, "visuals": visuals_data})


@app.route("/api/roughcut/jobs/<job_id>/phase4-summary")
def api_roughcut_phase4_summary(job_id):
    """Return a paste-ready recording summary for ChatGPT Phase 4 (Titles & Packaging)."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT analysis_json, timeline_json FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404
    analysis = json.loads(job.get("analysis_json") or "{}")
    timeline = json.loads(job.get("timeline_json") or "{}")
    summary = vis.build_phase4_summary(
        analysis.get("units", []),
        timeline,
        int(analysis.get("script_sentence_count", 0)),
    )
    return jsonify({"ok": True, "summary": summary})


# ---------- Producer Studio API (1-Prompt Voice Idea -> Auto PDF + Slides -> Rough Cut -> Publish) ----------


@app.route("/api/producer/projects", methods=["GET"])
def api_producer_list():
    try:
        pipe.auto_publish_due_scheduled()
    except Exception as e:
        log.warning("Auto-publish scheduled check warning: %s", e)
    if request.args.get("sync") == "1":
        try:
            prod.sync_existing_production_folders()
        except Exception as e:
            log.warning("Producer folder sync warning: %s", e)
    projects = prod.list_projects()
    # Attach live roughcut status summary when linked
    rc_ids = [p["roughcut_job_id"] for p in projects if p.get("roughcut_job_id")]
    rc_map = {}
    if rc_ids:
        placeholders = ",".join("?" for _ in rc_ids)
        with with_db() as conn:
            for r in conn.execute(
                f"SELECT id, status, progress, status_message, video_filename FROM roughcut_jobs WHERE id IN ({placeholders})",
                rc_ids,
            ).fetchall():
                rc_map[r["id"]] = dict(r)
    for p in projects:
        p["roughcut_job"] = rc_map.get(p.get("roughcut_job_id") or "")
    prod_root = prod.get_neon_dir() / "Production"
    prod_root.mkdir(parents=True, exist_ok=True)
    return jsonify({"ok": True, "projects": projects, "production_root": str(prod_root)})


@app.route("/api/producer/pick-doc", methods=["POST"])
def api_producer_pick_doc():
    win = webview.windows[0] if webview.windows else None
    if not win:
        return jsonify({"error": "Window not available"}), 400
    try:
        result = win.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Script and Research (*.txt;*.md;*.pdf;*.srt)", "All files (*.*)"),
        )
    except Exception as e:
        return jsonify({"error": f"File picker failed: {e}"}), 500
    if not result:
        return jsonify({"path": "", "text": ""})
    try:
        resolved = resolve_user_path(result[0])
        txt = rc.extract_script_from_file(str(resolved))
        return jsonify({"ok": True, "path": str(resolved), "filename": resolved.name, "text": txt})
    except Exception as e:
        return jsonify({"error": f"Could not read file: {e}"}), 400


@app.route("/api/producer/extract-doc", methods=["POST"])
def api_producer_extract_doc():
    data = request.json or {}
    raw_path = (data.get("path") or "").strip()
    if not raw_path:
        return jsonify({"error": "File path is required"}), 400
    try:
        resolved = resolve_user_path(raw_path)
        txt = rc.extract_script_from_file(str(resolved))
        return jsonify({"ok": True, "path": str(resolved), "filename": resolved.name, "text": txt})
    except Exception as e:
        return jsonify({"error": f"Could not read file: {e}"}), 400


@app.route("/api/producer/projects", methods=["POST"])
def api_producer_create():
    data = request.json or {}
    entry_mode = (data.get("entry_mode") or "pitch").strip().lower()
    if entry_mode not in ("pitch", "research", "script", "publish"):
        entry_mode = "pitch"

    content_text = (data.get("content_text") or data.get("pitch_text") or data.get("script_text") or "").strip()
    file_path = (data.get("file_path") or "").strip()
    if file_path and not content_text:
        try:
            resolved = resolve_user_path(file_path)
            content_text = rc.extract_script_from_file(str(resolved)).strip()
        except Exception as e:
            return jsonify({"error": f"Could not read file: {e}"}), 400

    ticker_hint = (data.get("ticker") or "").strip().upper()
    title_hint = (data.get("title") or "").strip()
    runtime_tier = "deep" if data.get("runtime_tier") == "deep" else "tight"
    cfg = load_config()
    pdf_dark = 1 if data.get("pdf_dark", cfg.get("producer_pdf_dark", False)) else 0
    sponsors = {
        "fiscal": bool(cfg.get("producer_default_fiscal", True)),
        "kalshi": bool(cfg.get("producer_default_kalshi", True)),
        "custom": "",
    }

    if entry_mode in ("pitch", "research", "script") and not content_text:
        msg_map = {
            "pitch": "Drop or dictate a video idea first.",
            "research": "Paste or import your research notes / transcript first.",
            "script": "Paste or import your script first.",
        }
        return jsonify({"error": msg_map[entry_mode]}), 400
    if entry_mode == "publish" and not (content_text or title_hint or ticker_hint):
        return jsonify({"error": "Enter a ticker, title, or notes to start Publish Kit & Thumbnail Lab."}), 400

    pid = uuid.uuid4().hex[:12]
    inferred_tk = prod.infer_ticker_from_text(f"{title_hint}\n{content_text}", ticker_hint) if entry_mode != "pitch" else "NEW"
    init_title = title_hint or (prod.infer_title_from_script(content_text, fallback=inferred_tk) if entry_mode == "script" else (content_text[:72] or inferred_tk))

    init_status = "pitching"
    init_busy = 1
    init_msg = "Starting Antigravity research…"
    initial_step = 1

    if entry_mode == "research":
        direct = bool(data.get("direct_to_script", False))
        init_status = "scripting" if direct else "pitching"
        init_msg = "Writing script from your research…" if direct else "Building 3 angles from your research…"
        initial_step = 2 if direct else 1
    elif entry_mode == "script":
        init_status = "visuals_building"
        init_msg = "Saving script, building Screen-2 PDF & generating 1080p slides…"
        initial_step = 2
    elif entry_mode == "publish":
        init_status = "packaging"
        init_busy = 0
        init_msg = "Publish Kit & Thumbnail Lab ready"
        initial_step = 4

    with with_db() as conn:
        conn.execute(
            "INSERT INTO producer_projects (id, ticker, title, status, busy, status_message, "
            "pitch_text, runtime_tier, pdf_dark, sponsors_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, inferred_tk[:18], init_title, init_status, init_busy, init_msg, content_text[:15000], runtime_tier, pdf_dark, json.dumps(sponsors)),
        )
        conn.commit()

    if entry_mode == "pitch":
        prod.start_pitch_worker(pid, content_text, runtime_tier=runtime_tier)
    elif entry_mode == "research":
        prod.start_from_research_worker(
            pid,
            content_text,
            ticker_hint=ticker_hint,
            runtime_tier=runtime_tier,
            direct_to_script=bool(data.get("direct_to_script", False)),
        )
    elif entry_mode == "script":
        prod.start_from_script_worker(
            pid,
            content_text,
            ticker_hint=ticker_hint,
            title_hint=title_hint,
            build_pdf=bool(data.get("build_pdf", True)),
            build_slides=bool(data.get("build_slides", True)),
            polish_voice=bool(data.get("polish_voice", False)),
        )
    elif entry_mode == "publish":
        prod.init_publish_only_project(
            pid,
            ticker_hint=ticker_hint,
            title_hint=title_hint,
            notes_text=content_text,
            auto_generate=bool(data.get("auto_generate", False)),
        )

    slot_id = (data.get("slot_id") or "").strip()
    if slot_id:
        plan.update_slot(slot_id, producer_project_id=pid, status="in_progress")

    return jsonify({
        "ok": True,
        "project_id": pid,
        "initial_step": initial_step,
        "project": prod.get_project(pid),
    })


@app.route("/api/producer/projects/<project_id>", methods=["GET"])
def api_producer_get(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    rc_job = None
    if p.get("roughcut_job_id"):
        with with_db() as conn:
            row = conn.execute(
                "SELECT id, status, progress, status_message, video_filename, fcpxml_path FROM roughcut_jobs WHERE id = ?",
                (p["roughcut_job_id"],),
            ).fetchone()
            rc_job = dict(row) if row else None
    p["roughcut_job"] = rc_job
    return jsonify({"ok": True, "project": p})


@app.route("/api/producer/projects/<project_id>", methods=["DELETE"])
def api_producer_delete(project_id):
    folder_path = ""
    with with_db() as conn:
        row = conn.execute(
            "SELECT folder_path FROM producer_projects WHERE id = ?",
            (project_id,),
        ).fetchone()
        if row:
            folder_path = (row["folder_path"] or "").strip()
        conn.execute("DELETE FROM producer_projects WHERE id = ?", (project_id,))
        conn.execute("DELETE FROM planner_slots WHERE producer_project_id = ?", (project_id,))
        conn.commit()
    # Remember dismissed disk folders so ?sync=1 never resurrects an intentionally deleted card
    # (while keeping the user's actual NeonProject/Production files 100% safe on disk).
    if folder_path:
        try:
            _dismiss_production_folder(str(Path(folder_path).resolve()))
        except Exception as e:
            log.warning("Could not remember dismissed folder: %s", e)
    return jsonify({"ok": True})


@app.route("/api/producer/projects/<project_id>/status", methods=["PUT"])
def api_producer_set_status(project_id):
    """Kanban board move between In Progress and Published."""
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    data = request.json or {}
    bucket = (data.get("bucket") or "").strip().lower()
    explicit = (data.get("status") or "").strip().lower()

    if bucket == "published" or explicit == "published":
        from datetime import datetime
        _producer_update(
            project_id,
            status="published",
            published_at=p.get("published_at") or datetime.now().isoformat(timespec="seconds"),
            status_message="Marked as published",
        )
    elif bucket == "in_progress":
        # Smartly restore the most relevant active stage
        if p.get("roughcut_job_id"):
            next_status = "cutting"
            msg = "Moved back to In Progress (Rough Cut linked)"
        elif p.get("script_text"):
            next_status = "ready_to_record"
            msg = "Moved back to In Progress (Script & slides ready)"
        elif p.get("angles"):
            next_status = "angles_ready"
            msg = "Moved back to In Progress (Pick angle)"
        else:
            next_status = "idle"
            msg = "Moved back to In Progress"
        _producer_update(
            project_id,
            status=next_status,
            published_at="",
            status_message=msg,
        )
    elif explicit in ("idle", "angles_ready", "ready_to_record", "cutting", "packaging"):
        _producer_update(project_id, status=explicit)
    else:
        return jsonify({"error": "Invalid bucket or status"}), 400

    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/approve-angle", methods=["POST"])
def api_producer_approve_angle(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    if p.get("busy"):
        return jsonify({"error": "Project is already running an Antigravity task."}), 409
    data = request.json or {}
    try:
        angle_idx = int(data.get("angle_idx", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid angle_idx"}), 400
    tweak_note = (data.get("tweak_note") or "").strip()
    locked_title = (data.get("locked_title") or "").strip()
    locked_thumbnail_hook = (data.get("locked_thumbnail_hook") or "").strip()
    locked_hook_30s = (data.get("locked_hook_30s") or "").strip()
    if "runtime_tier" in data and data["runtime_tier"] in ("tight", "deep"):
        _producer_update(project_id, runtime_tier=data["runtime_tier"])
    if "pdf_dark" in data:
        _producer_update(project_id, pdf_dark=1 if data["pdf_dark"] else 0)
    try:
        prod.start_approve_angle_worker(
            project_id,
            angle_idx,
            tweak_note=tweak_note,
            locked_title=locked_title,
            locked_thumbnail_hook=locked_thumbnail_hook,
            locked_hook_30s=locked_hook_30s,
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/rewrite", methods=["POST"])
def api_producer_rewrite(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    if p.get("busy"):
        return jsonify({"error": "Project is already running an Antigravity task."}), 409
    data = request.json or {}
    mode = (data.get("mode") or "").strip()
    custom_note = (data.get("custom_note") or "").strip()
    try:
        prod.start_rewrite_worker(project_id, mode, custom_note=custom_note)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


def _managed_script_path(script_path: str, folder: Path, slug: str) -> Path:
    """Where an edited script may be written.

    script_path can point at the user's own attached .docx/.pdf/.md. Only a .txt inside this
    project's 02_Script folder is ours to overwrite; anything else gets an APPROVED.txt copy.
    """
    script_dir = folder / "02_Script"
    if script_path:
        cur = Path(script_path)
        if cur.suffix.lower() == ".txt" and cur.resolve().parent == script_dir.resolve():
            return cur
    return script_dir / f"{slug}_Recording_Script_APPROVED.txt"


@app.route("/api/producer/projects/<project_id>/script", methods=["PUT"])
def api_producer_save_script(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    data = request.json or {}
    new_text = (data.get("script_text") or "").strip()
    if not new_text:
        return jsonify({"error": "Script text cannot be empty"}), 400
    folder = prod.ensure_project_folder(project_id, ticker=p.get("ticker") or "VIDEO")
    slug = prod.sanitize_slug(p.get("ticker") or "VIDEO", "VIDEO")
    script_txt = _managed_script_path(p.get("script_path") or "", folder, slug)
    script_txt.parent.mkdir(parents=True, exist_ok=True)
    script_txt.write_text(new_text + "\n", encoding="utf-8")

    stats = prod.compute_script_stats(new_text)
    stats.pop("spoken_text", None)
    pdf_path = prod.build_recording_pdf(
        script_txt,
        folder,
        dark_mode=bool(p.get("pdf_dark")),
        auto_open=bool(data.get("open_pdf", False)),
    )
    _producer_update(
        project_id,
        script_text=new_text,
        script_stats_json=json.dumps(stats),
        script_path=str(script_txt),
        pdf_path=str(pdf_path),
        status_message="Script saved & Recording PDF refreshed",
    )
    pipe.update_checklist_item(
        project_id,
        "script",
        done=True,
        source="upload",
        path_or_url=str(script_txt),
        label=script_txt.name,
        auto_advance=True,
        cascade_prior=True,
    )
    if data.get("rebuild_visuals"):
        prod.start_rebuild_visuals_worker(project_id)
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/open-pdf", methods=["POST"])
def api_producer_open_pdf(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    data = request.json or {}
    dark = bool(data.get("dark", p.get("pdf_dark", False)))
    force_rebuild = bool(data.get("rebuild", False)) or (dark != bool(p.get("pdf_dark", False)))
    pdf_path = (p.get("pdf_path") or "").strip()
    script_path = (p.get("script_path") or "").strip()
    script_text = (p.get("script_text") or "").strip()
    folder_path = (p.get("folder_path") or "").strip()
    cl_script = (p.get("checklist") or {}).get("script") or {}
    cl_script_ref = (cl_script.get("path_or_url") or "").strip()

    # 1. If a linked script URL (e.g. Google Doc / ChatGPT link) was attached and no local file exists, return URL
    if cl_script_ref.lower().startswith(("http://", "https://")) and not (pdf_path and Path(pdf_path).exists()) and not script_text:
        return jsonify({"ok": True, "url": cl_script_ref, "pdf_dark": dark})

    # 2. If user uploaded a PDF directly as the script attachment, open it right away
    if not force_rebuild and not (pdf_path and Path(pdf_path).exists()) and cl_script_ref.lower().endswith(".pdf") and Path(cl_script_ref).is_file():
        pdf_path = cl_script_ref
        _producer_update(project_id, pdf_path=pdf_path)

    # 3. If no PDF/script is directly attached yet, auto-discover inside the linked Phase 3 folder!
    discovered_doc = ""
    if folder_path and Path(folder_path).is_dir() and (not (pdf_path and Path(pdf_path).exists()) or (force_rebuild and not script_path)):
        found = pipe.find_script_in_phase3_folder(folder_path)
        if not force_rebuild and not (pdf_path and Path(pdf_path).exists()) and found.get("pdf_path"):
            pdf_path = found["pdf_path"]
            _producer_update(project_id, pdf_path=pdf_path)
            if not cl_script_ref:
                pipe.update_checklist_item(
                    project_id, "script", done=True, source="upload",
                    path_or_url=pdf_path, label=Path(pdf_path).name,
                    auto_advance=False, cascade_prior=True,
                )
        if not script_path and found.get("doc_path"):
            discovered_doc = found["doc_path"]
            extracted = pipe.extract_text_from_uploaded_doc(discovered_doc)
            if extracted:
                script_path = discovered_doc
                script_text = extracted
                stats = prod.compute_script_stats(extracted)
                _producer_update(
                    project_id,
                    script_path=script_path,
                    script_text=script_text,
                    script_stats_json=json.dumps(stats),
                )
                if not cl_script_ref:
                    pipe.update_checklist_item(
                        project_id, "script", done=True, source="upload",
                        path_or_url=script_path, label=Path(script_path).name,
                        auto_advance=False, cascade_prior=True,
                    )

    # 4. Fast path: open existing local PDF directly (unless user explicitly asked to toggle Dark/Light rebuild)
    if pdf_path and Path(pdf_path).exists() and not force_rebuild:
        prod.open_file_macos(pdf_path)
        return jsonify({"ok": True, "pdf_path": pdf_path, "pdf_dark": dark, "project": prod.get_project(project_id)})

    # 5. Build Screen-2 Recording PDF from attached script file (.txt/.md/.docx) or saved script_text
    if not script_text and cl_script_ref and Path(cl_script_ref).is_file() and not cl_script_ref.lower().endswith(".pdf"):
        script_text = pipe.extract_text_from_uploaded_doc(cl_script_ref)
        script_path = cl_script_ref

    if script_path and Path(script_path).is_file() and Path(script_path).suffix.lower() == ".txt" and folder_path and (Path(folder_path) / "02_Script").is_dir():
        try:
            pdf_out = prod.build_recording_pdf(
                Path(script_path),
                Path(folder_path),
                dark_mode=dark,
                auto_open=True,
            )
            _producer_update(project_id, pdf_path=str(pdf_out), pdf_dark=1 if dark else 0)
            return jsonify({"ok": True, "pdf_path": str(pdf_out), "pdf_dark": dark, "project": prod.get_project(project_id)})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    if script_text:
        try:
            out_folder = prod.ensure_project_folder(project_id, ticker=p.get("ticker") or "VIDEO")
            slug = prod.sanitize_slug(p.get("ticker") or "VIDEO", "VIDEO")
            txt_dest = out_folder / "02_Script" / f"{slug}_Recording_Script_APPROVED.txt"
            txt_dest.parent.mkdir(parents=True, exist_ok=True)
            txt_dest.write_text(script_text + "\n", encoding="utf-8")
            pdf_out = prod.build_recording_pdf(
                txt_dest,
                out_folder,
                dark_mode=dark,
                auto_open=True,
            )
            _producer_update(project_id, pdf_path=str(pdf_out), script_path=str(txt_dest), pdf_dark=1 if dark else 0)
            return jsonify({"ok": True, "pdf_path": str(pdf_out), "pdf_dark": dark, "project": prod.get_project(project_id)})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    if pdf_path and Path(pdf_path).exists():
        prod.open_file_macos(pdf_path)
        return jsonify({"ok": True, "pdf_path": pdf_path, "pdf_dark": dark, "project": prod.get_project(project_id)})

    return jsonify({
        "error": "No script or PDF found yet (checked card & Phase 3 folder). Click Upload Script to attach a .pdf/.txt/.md/.docx."
    }), 404


@app.route("/api/producer/projects/<project_id>/rebuild-visuals", methods=["POST"])
def api_producer_rebuild_visuals(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    if p.get("busy"):
        return jsonify({"error": "Project is busy"}), 409
    data = request.json or {}
    script_override = (data.get("script_text") or "").strip()
    if not script_override and not (p.get("script_text") or "").strip():
        return jsonify({"error": "Upload or paste a script first before generating slides."}), 400
    prod.start_rebuild_visuals_worker(project_id, script_override=script_override)
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/contact-sheet")
def api_producer_contact_sheet(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    cs = (p.get("visuals_summary") or {}).get("contact_sheet_path") or ""
    if not cs and p.get("folder_path"):
        cand = Path(p["folder_path"]) / "04_Visual_Assets" / "PNGs" / "CONTACT_SHEET.png"
        if cand.exists():
            cs = str(cand)
    if not cs or not Path(cs).exists():
        return jsonify({"error": "Contact sheet not rendered yet"}), 404
    return send_file(cs, mimetype="image/png")


@app.route("/api/producer/projects/<project_id>/attach-video", methods=["POST"])
def api_producer_attach_video(project_id):
    """Zero-upload handoff: attach raw recording directly to this Producer project's
    Phase 3 folder + script + rendered slides and launch Rough Cut Studio immediately.
    """
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    data = request.json or {}
    raw_video = (data.get("video_path") or "").strip()
    if not raw_video:
        raw_video = ((p.get("checklist") or {}).get("raw_video", {}).get("path_or_url") or "").strip()
    if not raw_video:
        return jsonify({"error": "Upload or select a raw video file first"}), 400
    try:
        resolved_video = resolve_user_path(raw_video)
    except FileNotFoundError as e:
        return jsonify({"error": f"Video not found: {e}"}), 400

    video_path = str(resolved_video)
    if not video_path.lower().endswith(SUPPORTED_VIDEO_EXTS):
        return jsonify({"error": f"Unsupported video format. Accepted: {', '.join(SUPPORTED_VIDEO_EXTS)}"}), 400

    package_dir, script_path, script_text = _resolve_project_roughcut_inputs(p)

    settings = dict(rc.DEFAULT_SETTINGS)
    if "audio_sync_ms" in data:
        try:
            settings["audio_sync_ms"] = max(-2000, min(2000, int(data["audio_sync_ms"])))
        except (ValueError, TypeError):
            pass

    job_id = uuid.uuid4().hex[:12]
    with with_db() as conn:
        conn.execute(
            "INSERT INTO roughcut_jobs (id, video_path, video_filename, package_dir, script_path, script_text, status, stage, settings_json) "
            "VALUES (?, ?, ?, ?, ?, ?, 'queued', 'editing', ?)",
            (job_id, video_path, resolved_video.name, package_dir, script_path, script_text, json.dumps(settings)),
        )
        conn.commit()

    _link_roughcut_job_to_project(project_id, job_id, video_path, resolved_video.name)
    if not data.get("skip_worker"):
        threading.Thread(target=roughcut_process, args=(job_id,), daemon=True).start()
    return jsonify({"ok": True, "job_id": job_id, "project": _hydrate_project_roughcut(prod.get_project(project_id))})


@app.route("/api/producer/projects/<project_id>/publish-kit", methods=["POST"])
def api_producer_publish_kit(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    if p.get("busy"):
        return jsonify({"error": "Project is already running an Antigravity task."}), 409

    # Automatically pull Post-Cut Deviations from the linked Rough Cut job if available
    phase4_summary = ""
    if p.get("roughcut_job_id"):
        with with_db() as conn:
            job = row_to_dict(
                conn.execute(
                    "SELECT status, analysis_json, timeline_json FROM roughcut_jobs WHERE id = ?",
                    (p["roughcut_job_id"],),
                ).fetchone()
            )
        if job and job.get("status") == "ready":
            try:
                analysis = json.loads(job.get("analysis_json") or "{}")
                timeline = json.loads(job.get("timeline_json") or "{}")
                phase4_summary = vis.build_phase4_summary(
                    analysis.get("units", []),
                    timeline,
                    int(analysis.get("script_sentence_count", 0)),
                )
            except Exception as e:
                log.warning("Could not build phase4 summary: %s", e)

    prod.start_publish_kit_worker(project_id, phase4_summary=phase4_summary)
    return jsonify({"ok": True, "has_postcut_deviations": bool(phase4_summary), "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/preview-description", methods=["POST"])
def api_producer_preview_desc(project_id):
    data = request.json or {}
    full = prod.build_full_description(
        intro_text=data.get("desc_intro", ""),
        hashtags=data.get("hashtags", ""),
        fiscal=bool(data.get("fiscal", True)),
        kalshi=bool(data.get("kalshi", True)),
        custom_sponsor=str(data.get("custom") or ""),
    )
    return jsonify({"ok": True, "description": full})


@app.route("/api/producer/projects/<project_id>/finalize", methods=["POST"])
def api_producer_finalize(project_id):
    data = request.json or {}
    try:
        idx = int(data.get("selected_title_idx", 0))
    except (TypeError, ValueError):
        idx = 0
    sponsors = {
        "fiscal": bool(data.get("fiscal", True)),
        "kalshi": bool(data.get("kalshi", True)),
        "custom": str(data.get("custom") or ""),
    }
    target_stage = (data.get("target_stage") or "").strip().lower()
    mark_pub = (target_stage == "published") or bool(data.get("mark_published", False))
    try:
        res = prod.finalize_and_archive_memory(
            project_id,
            selected_title_idx=idx,
            sponsors=sponsors,
            desc_intro_override=data.get("desc_intro"),
            hashtags_override=data.get("hashtags"),
            mark_published=mark_pub,
        )
        if target_stage in ("packaging", "scheduled", "published"):
            pipe.sync_stage_everywhere(target_stage, project_id=project_id)
        elif mark_pub:
            pipe.sync_stage_everywhere("published", project_id=project_id)
        else:
            # Stay in Packaging (or preserve Scheduled/Published if already there — NEVER auto-jump to Published!)
            cur_p = prod.get_project(project_id) or {}
            if (cur_p.get("stage") or "idea") not in ("packaging", "scheduled", "published", "archived"):
                pipe.sync_stage_everywhere("packaging", project_id=project_id)
        res["project"] = prod.get_project(project_id)
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/producer/projects/<project_id>/thumbnail/pick", methods=["POST"])
def api_producer_pick_thumbnail(project_id):
    win = webview.windows[0] if webview.windows else None
    if not win:
        return jsonify({"error": "Window not available"}), 400
    try:
        result = win.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Thumbnail Images (*.png;*.jpg;*.jpeg;*.webp)", "All files (*.*)"),
        )
    except Exception as e:
        return jsonify({"error": f"File picker failed: {e}"}), 500
    if not result:
        return jsonify({"path": ""})
    return jsonify({"path": result[0]})


@app.route("/api/producer/projects/<project_id>/thumbnail", methods=["POST"])
def api_producer_upload_thumbnail(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    try:
        # Support multipart file upload (browser / file input) OR local path (native drag-drop / picker)
        if request.files and "file" in request.files:
            f = request.files["file"]
            if not f or not f.filename:
                return jsonify({"error": "No file provided"}), 400
            ext = Path(f.filename).suffix.lower() or ".png"
            if ext not in prod.THUMBNAIL_EXTS:
                return jsonify({"error": f"Unsupported image type '{ext}'"}), 400
            import tempfile as _tf
            with _tf.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
                f.save(tmp.name)
                tmp_path = tmp.name
            try:
                updated = prod.save_thumbnail_draft(project_id, tmp_path)
            finally:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            pipe.update_checklist_item(
                project_id,
                "thumbnail_desc",
                done=True,
                source="upload",
                path_or_url=updated.get("thumbnail_path") or "",
                label=f.filename,
                auto_advance=True,
                cascade_prior=True,
            )
            return jsonify({"ok": True, "project": prod.get_project(project_id)})

        data = request.json or {}
        raw_path = (data.get("path") or "").strip()
        if not raw_path:
            return jsonify({"error": "Image path is required"}), 400
        resolved = resolve_user_path(raw_path)
        updated = prod.save_thumbnail_draft(project_id, str(resolved))
        pipe.update_checklist_item(
            project_id,
            "thumbnail_desc",
            done=True,
            source="upload",
            path_or_url=updated.get("thumbnail_path") or str(resolved),
            label=resolved.name,
            auto_advance=True,
            cascade_prior=True,
        )
        return jsonify({"ok": True, "project": prod.get_project(project_id)})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/producer/projects/<project_id>/thumbnail/image", methods=["GET"])
def api_producer_thumbnail_image(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    tpath = (p.get("thumbnail_path") or "").strip()
    if not tpath or not Path(tpath).exists():
        return jsonify({"error": "No thumbnail uploaded"}), 404
    resp = send_file(tpath)
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp


@app.route("/api/producer/projects/<project_id>/thumbnail/audit", methods=["POST"])
def api_producer_thumbnail_audit(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    if p.get("busy"):
        return jsonify({"error": "Project is already running an Antigravity task."}), 409
    data = request.json or {}
    prod.start_thumbnail_audit_worker(
        project_id,
        title_override=(data.get("title") or "").strip(),
        hook_override=(data.get("thumbnail_hook") or "").strip(),
    )
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/voice-calibrate", methods=["POST"])
def api_producer_voice_calibrate(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    if p.get("busy"):
        return jsonify({"error": "Project is already running an Antigravity task."}), 409
    if not p.get("roughcut_job_id"):
        return jsonify({"error": "Attach a Rough Cut recording first."}), 400
    prod.start_voice_calibration_worker(project_id)
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/voice-calibrate/apply", methods=["POST"])
def api_producer_voice_calibrate_apply(project_id):
    data = request.json or {}
    rules = data.get("rules") or []
    try:
        res = prod.apply_voice_calibration_rules(project_id, rules)
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/planner/analytics/sync-tracker", methods=["POST"])
def api_planner_sync_tracker():
    try:
        sync_res = plan.sync_experiment_tracker_from_csv()
        dash = plan.compute_channel_dashboard()
        return jsonify({"ok": True, "tracker_sync": sync_res, "dashboard": dash})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/producer/projects/<project_id>/clear-error", methods=["POST"])
def api_producer_clear_error(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    data = request.json or {}
    kw = {"error_text": ""}
    if data.get("reset_busy"):
        kw["busy"] = 0
        if p.get("visuals_status") == "building":
            kw["visuals_status"] = "error"
        kw["status_message"] = "Task cancelled — ready to retry"
    _producer_update(project_id, **kw)
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/producer/projects/<project_id>/retry-pitch", methods=["POST"])
def api_producer_retry_pitch(project_id):
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    if p.get("busy"):
        return jsonify({"error": "Project is already running an Antigravity task."}), 409
    pitch_text = (p.get("pitch_text") or p.get("title") or "").strip()
    if not pitch_text:
        return jsonify({"error": "No pitch text found to retry."}), 400
    prod.start_pitch_worker(project_id, pitch_text, runtime_tier=p.get("runtime_tier") or "tight")
    return jsonify({"ok": True, "project": prod.get_project(project_id)})


# ---------- Market Desk: the day's news list ----------


@app.route("/api/news", methods=["GET"])
def api_news():
    return jsonify({"ok": True, **news.state(request.args.get("day") or "")})


@app.route("/api/news/search", methods=["GET"])
def api_news_search():
    return jsonify({"ok": True, "found": news.look_up(request.args.get("q") or "")})


@app.route("/api/news/check", methods=["POST"])
def api_news_check():
    news.start()
    return jsonify({"ok": True, **news.state()})


@app.route("/api/news/settings", methods=["PUT"])
def api_news_settings():
    return jsonify({"ok": True, "settings": news.set_auto(bool((request.json or {}).get("auto"))), "next": news.next_run(news.now_et())})


@app.route("/api/news/prices", methods=["GET"])
def api_news_prices():
    try:
        return jsonify({"ok": True, **news.prices(news.movers())})
    except Exception as e:
        log.info("Market Desk prices: %s", str(e)[:160])
        return jsonify({"ok": False, "stocks": [], "market": []})


@app.route("/api/news/<day>/stories/<story_id>/card", methods=["POST"])
def api_news_card(day, story_id):
    """Turn one or more stories into a video card on the picked day, or put them into a card that is already there (`into`)."""
    data = request.json or {}
    target, into = str(data.get("target_date") or ""), str(data.get("into") or "")
    if not into and not re.fullmatch(r"\d{4}-\d\d-\d\d", target):
        return jsonify({"error": "Pick a day first."}), 400
    also = data.get("also") if isinstance(data.get("also"), list) else []
    try:
        found = news.load(day)
        stories = [news.find(found, i) for i in dict.fromkeys([story_id, *map(str, also)])]
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    story = stories[0]
    free = [s["id"] for s in stories if not (s["project_id"] and prod.get_project(s["project_id"]))]
    if story_id not in free:
        return jsonify({"error": "This story already has a card on your calendar."}), 409
    tickers = [s["tickers"][0] for s in stories if s["tickers"]]
    if into:
        card = prod.get_project(into)
        if not card:
            return jsonify({"error": "That video isn't there any more."}), 404
        tags = list(dict.fromkeys([*(card.get("tags") or []), *(t for t in tickers if t != card["ticker"])]))
        with with_db() as conn:  # added in the database itself, so notes typed a moment ago stay
            conn.execute("UPDATE producer_projects SET pitch_text = TRIM(COALESCE(pitch_text, '') || ?, char(10)), tags_json = ? WHERE id = ?",
                         ("\n\n" + news.cards_text(stories, day, joining=True), json.dumps(tags), into))
            conn.execute("UPDATE planner_slots SET notes = (SELECT pitch_text FROM producer_projects WHERE id = ?) WHERE producer_project_id = ?", (into, into))
            conn.commit()
        card = prod.get_project(into)
    else:
        ticker = ((data["ticker"] if "ticker" in data else (story["tickers"] or [""])[0]) or "VIDEO").strip().upper()
        others = [s["tickers"][0] for s in stories[1:] if s["tickers"]]
        card = _create_card({
            "title": (data.get("title") or "").strip() or story["headline"], "ticker": ticker,
            "target_date": target, "pitch_text": news.cards_text(stories, day), "stage": "idea",
            "tags": [t for t in dict.fromkeys(others) if t != ticker],
        })
    news.change(day, lambda d: [news.find(d, i).update(project_id=card["id"]) for i in free])
    return jsonify({"ok": True, "project": card, **news.state(day)})


@app.route("/api/news/<day>/stories/<story_id>/explain", methods=["POST"])
def api_news_explain(day, story_id):
    """Write the full breakdown for a story that has none, on his Claude plan."""
    try:
        news.find(news.load(day), story_id)
        done = news.explain(day, [story_id])
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except news.Away as e:
        log.info("Market Desk breakdown: %s", e)
        return jsonify({"error": f"{news.PLAN_AWAY} Try again in a bit."}), 503
    if not done and story_id not in news.EXPLAINING:
        return jsonify({"error": "There wasn't enough to go on for a full breakdown."}), 502
    return jsonify({"ok": True, **news.state(day)})


@app.route("/api/news/<day>/pdf", methods=["POST"])
def api_news_pdf(day):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        return jsonify({"error": "That isn't a day."}), 400
    try:
        pdf = news.make_pdf(day)
    except Exception as e:
        log.warning("Market Desk PDF: %s", e)
        return jsonify({"error": "The PDF couldn't be made."}), 500
    prod.open_file_macos(str(pdf))
    return jsonify({"ok": True, "path": str(pdf)})


# ---------- Market Desk: cheat sheets ----------


@app.route("/api/sheets", methods=["GET"])
def api_sheets():
    return jsonify({"ok": True, **sheets.index()})


@app.route("/api/sheets/settings", methods=["PUT"])
def api_sheets_settings():
    sheets.set_auto(bool((request.json or {}).get("auto")))
    return jsonify({"ok": True, **sheets.index()})


def _sheet(key, do=None):
    """Do something to one sheet, then send it back as it is now."""
    try:
        if do:
            do()
        return jsonify({"ok": True, **sheets.state(key)})
    except ValueError as e:
        return jsonify({"error": str(e)}), 404 if key not in sheets.SHEETS else 400


@app.route("/api/sheets/<key>", methods=["GET"])
def api_sheet(key):
    return _sheet(key)


@app.route("/api/sheets/<key>/price", methods=["GET"])
def api_sheet_price(key):
    try:
        return jsonify({"ok": True, "rows": sheets.price(key)})
    except Exception as e:
        log.info("Cheat sheet price: %s", str(e)[:160])
        return jsonify({"ok": False, "rows": []})


@app.route("/api/sheets/<key>/update", methods=["POST"])
def api_sheet_update(key):
    return _sheet(key, lambda: sheets.start(key))


@app.route("/api/sheets/<key>/lines", methods=["POST"])
def api_sheet_add(key):
    return _sheet(key, lambda: sheets.add_line(key, str((request.json or {}).get("text") or "")))


@app.route("/api/sheets/<key>/lines/<line_id>", methods=["DELETE"])
def api_sheet_remove(key, line_id):
    return _sheet(key, lambda: sheets.remove_line(key, line_id))


@app.route("/api/sheets/<key>/back", methods=["POST"])
def api_sheet_back(key):
    data = request.json or {}
    return _sheet(key, lambda: sheets.put_back(key, str(data.get("id") or ""), data.get("own")))


@app.route("/api/ideas", methods=["GET"])
def api_ideas():
    return jsonify({"ok": True, **_ideas()})


@app.route("/api/ideas/clear", methods=["POST"])
def api_ideas_clear():
    """Take an idea off the list, or put it back with `gone` false."""
    data = request.json or {}
    story, ticker = str(data.get("story") or ""), str(data.get("ticker") or "").strip().upper()
    if not (story or ticker):
        return jsonify({"error": "Pick an idea first."}), 400
    try:
        news.clear_idea(str(data.get("day") or ""), story=story, ticker=ticker, gone=data.get("gone") is not False)
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify({"ok": True, **_ideas()})


def _ideas() -> dict:
    """Today's news against how each stock has done on the channel. Nothing is looked up or written here."""
    today = news.now_et().date()
    day = today.isoformat()
    data = news.state(day)
    if not data["stories"] and news.days(1):  # before the first check of the day, the last list is what there is
        day = news.days(1)[0]
        data = news.state(day)
    saved = numbers.videos()
    videos = [{**v, "date": numbers.day(v["date"])} for v in saved if v["type"] == "Video"]
    cards = []
    for p in prod.list_projects():
        when = plan._parse_date(p.get("published_at") or "")
        if when and (p.get("stage") == "published" or p.get("status") == "published"):
            cards.append({"ticker": p.get("ticker") or "", "also": p.get("tags") or [], "title": p.get("title") or "", "published": when.date()})
    gone, stocks = news.cleared_ideas(today)
    data["stories"] = [s for s in data["stories"] if not any(s["id"] == g["id"] or news.same_idea(g, s) for g in gone)]
    out = channel.overview(videos, cards, data, today, hide={s["ticker"] for s in stocks}, read=numbers.taken(saved))
    try:
        beside = next_moves.beside_ideas(saved, today, numbers.taken(saved) or today)
        for i in out["picks"] + out["quiet"]:
            i["record"] |= beside(i["record"]["ticker"])
    except (OSError, ValueError) as e:  # the ideas matter more than what they may bring
        log.warning("Couldn't work out what the ideas may bring: %s", e)
    wanted = {i["story"] for i in out["picks"] + out["quiet"]}
    return {**out, "day": day, "today": today.isoformat(), "stories": {s["id"]: s for s in data["stories"] if s["id"] in wanted},
            "cleared": [{"story": s["id"], "day": s["day"], "name": s["headline"]} for s in gone] + [{"ticker": s["ticker"], "day": s["day"], "name": s["ticker"]} for s in stocks]}


# ---------- Channel: the YouTube numbers ----------


def _channel_state() -> dict:
    d, last = numbers.draft(), numbers.last_save()
    return {"ok": True, "draft": d, "waiting": numbers.open_questions(d), "members_out": numbers.members_out(),
            "last": {k: last[k] for k in ("at", "file", "added", "updated")} | {"undo": bool(last["draft"])} if last else None}


@app.route("/api/channel", methods=["GET"])
def api_channel():
    if request.args.get("count"):
        return jsonify({"ok": True, "waiting": numbers.open_questions(numbers.draft())})
    vs = numbers.videos()
    return jsonify({**_channel_state(), **numbers.overview(vs, plan.TIER1_CORE, news.now_et().date(), numbers.taken(vs)), "labels": sorted({v["ticker"] for v in vs if v["ticker"]}),
                    "signed_out": youtube.status()["app"] and not youtube.connected()})


@app.route("/api/channel/advice", methods=["GET", "POST"])
def api_channel_advice():
    """What to make more and less of. POST switches revenue and subscribers next to it on or off with `worth`."""
    if request.method == "POST":
        to = (request.json or {}).get("worth")
        if not isinstance(to, bool):
            return jsonify({"error": "Say on or off."}), 400
        worth.switch(to)
    vs, today = numbers.videos(), news.now_et().date()
    read = numbers.taken(vs) or today
    out = advice.page(vs, today, read)
    if next_moves.on():
        ways = next_moves.trends(vs, today, read)
        for r in out["kinds"]["Video"]["rows"]:
            r["way"] = {k: ways.get(channel.name(r["label"]), {}).get(k) for k in ("way", "now", "was")}
    try:
        out = early.beside_advice(out, early.view(vs, numbers.labeler(vs), read=numbers.taken(vs)), {v["id"] for v in vs})
    except (KeyError, ValueError, ZeroDivisionError) as e:  # the advice stands without the newest ones
        log.warning("Couldn't add the newest uploads: %s", e)
    return jsonify({"ok": True, **worth.beside_advice(out, vs, today, read)})


@app.route("/api/channel/moves", methods=["GET", "POST"])
def api_channel_moves():
    """What to do next. POST switches it on or off with `on`, the part about new people with `people` and the one about dates with `plans`. `dismiss` takes a move or plan away for good, `back` brings one back."""
    vs, today = numbers.videos(), news.now_et().date()
    if request.method == "POST":
        data = request.json or {}
        if isinstance(data.get("on"), bool):
            next_moves.switch(data["on"])
        elif isinstance(data.get("people"), bool):
            fans.switch(data["people"])
        elif isinstance(data.get("plans"), bool):
            dated.switch(data["plans"])
        elif data.get("back"):
            try:
                next_moves.bring_back(str(data["back"]), today)
            except ValueError as e:
                return jsonify({"error": str(e)}), 404
        elif not data.get("dismiss"):
            return jsonify({"error": "Pick a move first."}), 400
    read = numbers.taken(vs) or today
    cards = [{"id": p["id"], "ticker": p.get("ticker") or "", "title": p.get("title") or "", "date": str(p["target_date"])[:10]} for p in prod.list_projects()
             if re.match(r"\d{4}-\d\d-\d\d", str(p.get("target_date") or "")) and not p.get("published_at") and p.get("stage") not in ("published", "archived")]
    out = next_moves.page(vs, today, read, cards)
    if request.method == "POST" and data.get("dismiss"):
        m = next((m for m in [*out.get("moves", []), *out.get("plans", {}).get("list", [])] if m["key"] == data["dismiss"]), None)
        if not m:
            return jsonify({"error": "That one isn't on the list anymore."}), 404
        next_moves.dismiss(m, today)
        out = next_moves.page(vs, today, read, cards)
    planned: dict = {}
    for c in cards:
        if c["date"] >= today.isoformat():
            planned.setdefault(channel.name(c["ticker"]), {"id": c["id"], "title": c["title"], "date": c["date"]})
    for m in out.get("moves", []):
        m["card"] = planned.get(m.get("ticker"))
    worth.beside_moves(out.get("moves", []), vs, today, read)
    return jsonify({"ok": True, **out})


@app.route("/api/channel/angles", methods=["GET", "POST"])
def api_channel_angles():
    """What a new video about this week's stocks could be about, and whether there's enough. POST looks up one `ticker`, or with `due` every stock that waits for it; `on` is the switch."""
    vs, now = numbers.videos(), news.now_et().replace(microsecond=0)
    rows = next_moves.this_week(now.date())
    data = (request.json or {}) if request.method == "POST" else {}
    if isinstance(data.get("on"), bool):
        angles.switch(data["on"])
    elif data.get("ticker"):
        if data["ticker"] not in {m.get("ticker") for m in rows}:
            return jsonify({"error": "That stock isn't on this week's list anymore."}), 404
        angles.look(data["ticker"], vs, now)
    elif request.method == "POST" and not data.get("due"):
        return jsonify({"error": "Pick a stock first."}), 400
    return jsonify({"ok": True, **angles.page(rows, vs, now, begin=bool(data.get("due")))})


@app.route("/api/channel/review", methods=["GET"])
def api_channel_review():
    vs, today = numbers.videos(), news.now_et().date()
    kind = request.args.get("kind", "Video")
    if kind not in numbers.TYPES:
        return jsonify({"error": "There is no such kind of upload."}), 400
    return jsonify({"ok": True, **review.page(vs, today, numbers.taken(vs) or today, kind)})


@app.route("/api/channel/review/<vid>", methods=["GET"])
def api_channel_review_details(vid):
    return jsonify({"ok": True, **review.details(vid, numbers.videos())})


def _read_curves() -> None:
    where_left.read(numbers.videos(), news.now_et().date())


def _signed_in() -> None:
    threading.Thread(target=_read_curves, daemon=True).start()  # a minute or two, and the numbers don't need to wait for it
    auto_numbers.run(news.now_et().date(), changed=plan.numbers_changed)


@app.route("/api/channel/auto", methods=["GET", "POST", "DELETE"])
def api_channel_auto():
    """The numbers straight from YouTube. POST reads now, or with use brings them into To check. DELETE goes back to exports."""
    if request.method == "DELETE":
        auto_numbers.stop()
    elif request.method == "POST":
        if not youtube.connected():
            return jsonify({"error": "ClipCutter isn't connected to YouTube."}), 409
        if (request.get_json(silent=True) or {}).get("use"):
            try:
                if not auto_numbers.run(news.now_et().date(), changed=plan.numbers_changed, first=True):
                    return jsonify({"error": "The numbers aren't complete yet. ClipCutter keeps looking."}), 409
            except ValueError as e:
                return jsonify({"error": str(e)}), 409
        else:
            threading.Thread(target=auto_numbers.run, args=(news.now_et().date(),), kwargs={"changed": plan.numbers_changed}, daemon=True).start()
    return jsonify({**_channel_state(), "auto": auto_numbers.page()})


@app.route("/api/channel/leave", methods=["GET", "POST"])
def api_channel_leave():
    """Where viewers leave. POST reads what is due from YouTube now."""
    kind = request.args.get("kind", "Video")
    if kind not in numbers.TYPES:
        return jsonify({"error": "There is no such kind of upload."}), 400
    if request.method == "POST":
        if not youtube.connected():
            return jsonify({"error": "ClipCutter isn't connected to YouTube."}), 409
        threading.Thread(target=_read_curves, daemon=True).start()
    return jsonify({"ok": True, **where_left.page(numbers.videos(), news.now_et().date(), kind)})


@app.route("/api/youtube/login", methods=["POST", "DELETE"])
def api_youtube_login():
    """Open Google's sign-in in his browser, or sign out."""
    if request.method == "DELETE":
        youtube.leave()
        return jsonify({"ok": True, **youtube.status()})
    d = request.get_json(silent=True) or {}
    try:
        url = youtube.begin(str(d.get("client_id") or ""), str(d.get("client_secret") or ""), then=_signed_in)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    subprocess.Popen(["open", url])
    return jsonify({"ok": True, **youtube.status()})


def _channel_url() -> str:
    return wa_eng.get_saved_settings().get("channel_url") or wa_eng.DEFAULT_CHANNEL_STREAMS_URL


@app.route("/api/channel/new", methods=["GET", "POST"])
def api_channel_new():
    """The newest uploads by their public view counts. POST looks at YouTube now, unless that just happened."""
    if request.method == "POST" and time.time() - early._when("counts_tried") >= early.ASK:
        try:
            early.look(_channel_url())
        except Exception as e:
            early.log.info("Public view counts couldn't be read: %s", str(e)[:160])
            return jsonify({"error": "YouTube didn't answer. ClipCutter tries again by itself within the hour."}), 502
    vs = numbers.videos()
    return jsonify({"ok": True, **early.view(vs, numbers.labeler(vs), read=numbers.taken(vs))})


@app.route("/api/channel/videos", methods=["GET"])
def api_channel_videos():
    return jsonify({"ok": True, "videos": numbers.videos()})


@app.route("/api/channel/rules", methods=["GET"])
def api_channel_rules():
    return jsonify({"ok": True, "rules": numbers.track_record(numbers.videos()), "earned": numbers.EARNED})


@app.route("/api/channel/import", methods=["POST"])
def api_channel_import():
    """Read and check a YouTube Studio export. His numbers don't change before he saves."""
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "Pick a file first."}), 400
    cfg = wa_eng.get_saved_settings()
    try:
        numbers.begin(f.read(numbers.BIGGEST + 1), f.filename or "", cfg.get("channel_url") or wa_eng.DEFAULT_CHANNEL_STREAMS_URL)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(_channel_state())


@app.route("/api/channel/check", methods=["PUT"])
def api_channel_check():
    items = (request.json or {}).get("items")
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        return jsonify({"error": "Nothing was picked."}), 400
    try:
        numbers.answer(items)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(_channel_state())


@app.route("/api/channel/members", methods=["PUT"])
def api_channel_members():
    """Whether videos only members can see are left out of the numbers."""
    out = (request.json or {}).get("out")
    if not isinstance(out, bool):
        return jsonify({"error": "Say on or off."}), 400
    numbers.leave_members_out(out)
    return jsonify(_channel_state())


@app.route("/api/channel/check", methods=["DELETE"])
def api_channel_discard():
    numbers.discard()
    return jsonify(_channel_state())


@app.route("/api/channel/save", methods=["POST"])
def api_channel_save():
    try:
        done = numbers.save()
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    plan.numbers_changed()
    return jsonify({**_channel_state(), "saved": done})


@app.route("/api/channel/undo", methods=["POST"])
def api_channel_undo():
    try:
        numbers.undo()
    except ValueError as e:
        return jsonify({"error": str(e)}), 409
    plan.numbers_changed()
    return jsonify(_channel_state())


@app.route("/api/channel/videos/<vid>", methods=["PUT"])
def api_channel_label(vid):
    data = request.json or {}
    try:
        v = numbers.set_label(vid, data.get("type"), data.get("ticker"))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    plan.numbers_changed()
    return jsonify({"ok": True, "video": v})


@app.route("/api/channel/copy", methods=["POST"])
def api_channel_copy():
    """Save a copy of the numbers in his sheet's format, wherever he picks."""
    win = webview.windows[0] if webview.windows else None
    if not win:
        return jsonify({"error": "Open ClipCutter's own window to save a copy."}), 400
    if not numbers.path().is_file():
        return jsonify({"error": "There are no numbers yet."}), 400
    try:
        to = win.create_file_dialog(webview.SAVE_DIALOG, save_filename=f"YouTube metrics {time.strftime('%Y-%m-%d')}.csv")
        to = to[0] if isinstance(to, (list, tuple)) and to else to
        if not to:
            return jsonify({"ok": True, "path": ""})
        Path(to).write_bytes(numbers.path().read_bytes())
    except Exception as e:
        log.warning("Copy of the numbers: %s", e)
        return jsonify({"error": "The copy couldn't be saved there."}), 500
    return jsonify({"ok": True, "path": str(to)})


@app.route("/api/producer/projects/<project_id>/numbers", methods=["GET"])
def api_producer_numbers(project_id):
    """How a published video did, next to the usual one."""
    p = prod.get_project(project_id)
    if not p:
        return jsonify({"error": "Project not found"}), 404
    vs = numbers.videos()
    return jsonify({"ok": True, "numbers": numbers.result(p, vs, numbers.cards(), numbers.taken(vs))})


# ---------- Planner Studio API (Weekly Quota Calendar, Daily Market Brief & Analytics-Scored Ideas) ----------


@app.route("/api/planner/dashboard", methods=["GET"])
def api_planner_dashboard():
    try:
        week_offset = int(request.args.get("week_offset", "0"))
    except ValueError:
        week_offset = 0
    brief_id = (request.args.get("brief_id") or "").strip()
    dash = plan.compute_channel_dashboard(week_offset=week_offset)
    active_brief = plan.get_brief(brief_id) if brief_id else plan.get_latest_brief()
    return jsonify({
        "ok": True,
        "dashboard": dash,
        "brief": active_brief,
        "briefs": plan.list_briefs(12),
    })


@app.route("/api/planner/brief/generate", methods=["POST"])
def api_planner_brief_generate():
    data = request.json or {}
    extra = (data.get("extra_watchlist") or "").strip()
    from datetime import datetime
    bid = uuid.uuid4().hex[:12]
    today = datetime.now().strftime("%Y-%m-%d")
    with with_db() as conn:
        conn.execute(
            "INSERT INTO planner_briefs (id, brief_date, source, title, status, status_message) "
            "VALUES (?, ?, 'agy', 'Generating Market News Desk…', 'generating', 'Starting Antigravity live market scan…')",
            (bid, today),
        )
        conn.commit()
    plan.start_brief_and_ideas_worker(bid, mode="live", extra_watchlist=extra)
    return jsonify({"ok": True, "brief_id": bid, "brief": plan.get_brief(bid)})


@app.route("/api/planner/brief/import", methods=["POST"])
def api_planner_brief_import():
    data = request.json or {}
    file_path = (data.get("file_path") or "").strip()
    raw_text = (data.get("raw_text") or "").strip()
    source = "paste"
    if file_path:
        try:
            resolved = resolve_user_path(file_path)
            raw_text = rc.extract_script_from_file(str(resolved))
            source = "pdf" if resolved.suffix.lower() == ".pdf" else "paste"
        except Exception as e:
            return jsonify({"error": f"Could not read briefing file: {e}"}), 400
    if not raw_text.strip():
        return jsonify({"error": "Provide a briefing PDF or paste briefing text first."}), 400

    from datetime import datetime
    bid = uuid.uuid4().hex[:12]
    today = datetime.now().strftime("%Y-%m-%d")
    with with_db() as conn:
        conn.execute(
            "INSERT INTO planner_briefs (id, brief_date, source, title, status, status_message, raw_text) "
            "VALUES (?, ?, ?, 'Importing Market Briefing…', 'generating', 'Parsing briefing & scoring video ideas…', ?)",
            (bid, today, source, raw_text[:25000]),
        )
        conn.commit()
    plan.start_brief_and_ideas_worker(bid, mode="import", imported_text=raw_text)
    return jsonify({"ok": True, "brief_id": bid, "brief": plan.get_brief(bid)})


@app.route("/api/planner/brief/pick-file", methods=["POST"])
def api_planner_pick_brief():
    win = webview.windows[0] if webview.windows else None
    if not win:
        return jsonify({"error": "Window not available"}), 400
    try:
        result = win.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=("Market Brief (*.pdf;*.txt;*.md)", "All files (*.*)"),
        )
    except Exception as e:
        return jsonify({"error": f"File picker failed: {e}"}), 500
    if not result:
        return jsonify({"path": ""})
    return jsonify({"path": result[0]})


@app.route("/api/planner/brief/<brief_id>", methods=["GET"])
def api_planner_get_brief(brief_id):
    b = plan.get_brief(brief_id)
    if not b:
        return jsonify({"error": "Brief not found"}), 404
    return jsonify({"ok": True, "brief": b})


@app.route("/api/planner/brief/<brief_id>/open-pdf", methods=["POST"])
def api_planner_open_brief_pdf(brief_id):
    b = plan.get_brief(brief_id)
    if not b:
        return jsonify({"error": "Brief not found"}), 404
    pdf_path = b.get("pdf_path") or ""
    if (not pdf_path or not Path(pdf_path).exists()) and b.get("brief"):
        rendered = plan.render_brief_pdf(b["brief"], b.get("brief_date") or "brief")
        if rendered and str(rendered):
            pdf_path = str(rendered)
            _planner_brief_update(brief_id, pdf_path=pdf_path)
    if pdf_path and Path(pdf_path).exists():
        prod.open_file_macos(pdf_path)
        return jsonify({"ok": True, "pdf_path": pdf_path})
    return jsonify({"error": "Brief PDF not available yet"}), 404


@app.route("/api/planner/brief/<brief_id>/checklist", methods=["PUT"])
def api_planner_update_checklist(brief_id):
    data = request.json or {}
    checked = data.get("checked")
    if not isinstance(checked, list):
        return jsonify({"error": "checked must be a list"}), 400
    _planner_brief_update(brief_id, checked_on_air_json=json.dumps(checked))
    return jsonify({"ok": True, "checked": checked})


@app.route("/api/planner/slots", methods=["POST"])
def api_planner_create_slot():
    data = request.json or {}
    day_iso = (data.get("day_iso") or "").strip()
    ticker = (data.get("ticker") or "VIDEO").strip().upper()
    tier = (data.get("tier") or "Tier 1 Core").strip()
    title = (data.get("title") or ticker).strip()
    notes = (data.get("notes") or "").strip()
    slot = plan.create_slot(day_iso=day_iso, ticker=ticker, tier=tier, title=title, notes=notes)
    return jsonify({"ok": True, "slot": slot})


@app.route("/api/planner/slots/<slot_id>", methods=["PUT"])
def api_planner_update_slot(slot_id):
    data = request.json or {}
    slot = plan.update_slot(slot_id, **data)
    if not slot:
        return jsonify({"error": "Slot not found"}), 404
    return jsonify({"ok": True, "slot": slot})


@app.route("/api/planner/slots/<slot_id>", methods=["DELETE"])
def api_planner_delete_slot(slot_id):
    plan.delete_slot(slot_id)
    return jsonify({"ok": True})


@app.route("/api/planner/slots/move-project", methods=["POST"])
def api_planner_move_project():
    data = request.json or {}
    project_id = (data.get("project_id") or "").strip()
    day_iso = (data.get("day_iso") or "").strip()
    if not project_id or not day_iso:
        return jsonify({"error": "project_id and day_iso are required"}), 400
    try:
        slot = plan.move_producer_project_to_day(project_id, day_iso)
        return jsonify({"ok": True, "slot": slot})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/planner/send-to-producer", methods=["POST"])
def api_planner_send_to_producer():
    """1-click handoff: turn a Planner Idea or scheduled slot into a live Producer project."""
    data = request.json or {}
    ticker = (data.get("ticker") or "VIDEO").strip().upper()
    title = (data.get("title") or ticker).strip()
    tier = (data.get("tier") or "Tier 1 Core").strip()
    pitch_seed = (data.get("pitch_seed") or title).strip()
    day_iso = (data.get("day_iso") or "").strip()
    slot_id = (data.get("slot_id") or "").strip()

    cfg = load_config()
    pdf_dark = 1 if cfg.get("producer_pdf_dark", False) else 0
    sponsors = {
        "fiscal": bool(cfg.get("producer_default_fiscal", True)),
        "kalshi": bool(cfg.get("producer_default_kalshi", True)),
        "custom": "",
    }
    pid = uuid.uuid4().hex[:12]
    with with_db() as conn:
        conn.execute(
            "INSERT INTO producer_projects (id, ticker, title, status, busy, status_message, "
            "pitch_text, runtime_tier, pdf_dark, sponsors_json) "
            "VALUES (?, ?, ?, 'pitching', 1, 'Starting Antigravity research from Planner idea…', ?, 'tight', ?, ?)",
            (pid, ticker[:18], title, pitch_seed, pdf_dark, json.dumps(sponsors)),
        )
        conn.commit()

    if slot_id:
        plan.update_slot(slot_id, producer_project_id=pid, status="in_progress")
    elif day_iso:
        plan.create_slot(
            day_iso=day_iso,
            ticker=ticker,
            tier=tier,
            title=title,
            producer_project_id=pid,
            status="in_progress",
        )

    prod.start_pitch_worker(pid, pitch_seed, runtime_tier="tight")
    return jsonify({"ok": True, "project_id": pid, "project": prod.get_project(pid)})


# ---------- Title Lab (Analytics-Fed Multi-LLM YouTube Title Arena) ----------


def _title_lab_leaderboard(conn) -> dict:
    rows = conn.execute(
        "SELECT winner_contender, COUNT(*) AS cnt FROM title_races "
        "WHERE winner_contender != '' GROUP BY winner_contender"
    ).fetchall()
    counts = {"claude": 0, "gemini": 0, "openai": 0, "hybrid": 0, "manual": 0}
    total = 0
    for r in rows:
        k = (r["winner_contender"] or "").strip().lower()
        c = int(r["cnt"] or 0)
        counts[k] = c
        total += c
    return {"counts": counts, "total_picked": total}


def _title_lab_recent_races(conn, limit: int = 12) -> list:
    rows = rows_to_list(
        conn.execute(
            "SELECT id, project_id, ticker, topic, winner_contender, winner_title, winner_hook, result_json, created_at "
            "FROM title_races ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    )
    for r in rows:
        pid = ""
        plbl = ""
        try:
            rj = json.loads(r.pop("result_json") or "{}")
            if isinstance(rj, dict):
                pid = str(rj.get("philosophy_id") or "")
                plbl = str(rj.get("philosophy_label") or "")
        except Exception:
            pass
        r["philosophy_id"] = pid or "concise"
        r["philosophy_label"] = plbl or ("Playbook v1.0" if pid.startswith("expanded") else "Concise")
    try:
        did = title_results.picked(rows, numbers.videos(), news.now_et().date())
    except (OSError, ValueError) as e:  # the titles matter more than how they did
        log.warning("Couldn't read how the picked titles did: %s", e)
        did = {}
    for r in rows:
        r["did"] = did.get(r["id"])
    return rows


def _title_ticker(data: dict) -> str:
    return tlab.load_title_analytics_context(ticker=str(data.get("ticker") or ""), topic=f"{data.get('topic') or ''} {str(data.get('hook_excerpt') or '')[:300]}")["ticker"]


def _title_company(data: dict) -> dict | None:
    """The company whose name at least one title should have, unless he switched that off."""
    return title_names.company(_title_ticker(data)) if data.get("company_name") is True else None


def _extra_title(data: dict, count: int = 5) -> str:
    """What the AIs are told about his results, unless he switched the extra title off."""
    if not data.get("from_results"):
        return ""
    ticker = _title_ticker(data)
    try:
        return title_results.ask(title_results.clicked(numbers.videos(), ticker, news.now_et().date()), max(3, min(8, count)))
    except (OSError, ValueError) as e:
        log.warning("Couldn't read what got clicked: %s", e)
        return ""


@app.route("/api/title-lab/results", methods=["GET"])
def api_title_lab_results():
    """The titles about a stock that got more or fewer clicks than usual."""
    return jsonify({"ok": True, **title_results.clicked(numbers.videos(), request.args.get("ticker", ""), news.now_et().date())})


@app.route("/api/title-lab/company", methods=["GET"])
def api_title_lab_company():
    """What the company behind a ticker is called, when that isn't the same word."""
    return jsonify({"ok": True, "company": title_names.company(request.args.get("ticker", ""))})


def _title_lab_philosophy_stats(conn) -> dict:
    """Count races & picked winners per Title Philosophy doc for A/B dogfooding."""
    stats = {}
    rows = conn.execute(
        "SELECT winner_title, result_json FROM title_races ORDER BY created_at DESC LIMIT 120"
    ).fetchall()
    for r in rows:
        pid = "concise"
        plbl = "Concise"
        try:
            rj = json.loads(r["result_json"] or "{}")
            if isinstance(rj, dict) and rj.get("philosophy_id"):
                pid = str(rj["philosophy_id"])
                plbl = str(rj.get("philosophy_label") or pid)
        except Exception:
            pass
        b = stats.setdefault(pid, {"id": pid, "label": plbl, "races": 0, "wins": 0})
        b["races"] += 1
        if (r["winner_title"] or "").strip():
            b["wins"] += 1
    return stats


@app.route("/api/title-lab/status", methods=["GET"])
def api_title_lab_status():
    """Return contender readiness, channel benchmarks, win-rate leaderboard, recent races, and stage-tagged videos."""
    pipe.backfill_and_sync_stages()
    ctx = tlab.load_title_analytics_context()
    ui_ctx = {k: v for k, v in ctx.items() if k not in ("playbook_excerpt", "voice_excerpt")}
    with with_db() as conn:
        leaderboard = _title_lab_leaderboard(conn)
        recent = _title_lab_recent_races(conn, limit=14)
        philosophy_stats = _title_lab_philosophy_stats(conn)
        proj_rows = rows_to_list(
            conn.execute(
                "SELECT id, ticker, title, status, stage, tags_json, updated_at FROM producer_projects "
                "ORDER BY updated_at DESC LIMIT 30"
            ).fetchall()
        )
        rc_full_rows = rows_to_list(
            conn.execute(
                "SELECT id, video_filename, video_path, script_text, analysis_json, timeline_json, status, stage, tags_json, created_at "
                "FROM roughcut_jobs "
                "WHERE status IN ('ready', 'prevet', 'exported', 'done') "
                "ORDER BY created_at DESC LIMIT 24"
            ).fetchall()
        )
        linked_proj_rows = rows_to_list(
            conn.execute("SELECT id, roughcut_job_id, stage FROM producer_projects WHERE roughcut_job_id != ''").fetchall()
        )
    for pr in proj_rows:
        try:
            pr["tags"] = json.loads(pr.pop("tags_json") or "[]")
        except Exception:
            pr["tags"] = []
        if not (pr.get("stage") or "").strip():
            pr["stage"] = pipe.map_legacy_status_to_stage(pr.get("status") or "")

    linked_by_rc = {r["roughcut_job_id"]: r for r in linked_proj_rows if r.get("roughcut_job_id")}
    rc_rows = []
    for jr in rc_full_rows:
        b = tlab.extract_roughcut_video_brief(jr)
        lp = linked_by_rc.get(b["id"]) or {}
        stage_val = (jr.get("stage") or lp.get("stage") or "editing").strip().lower()
        try:
            rc_tags = json.loads(jr.get("tags_json") or "[]")
        except Exception:
            rc_tags = []
        rc_rows.append({
            "id": b["id"],
            "filename": b["filename"],
            "ticker": b["ticker"],
            "tier": b["tier"],
            "strategy_code": b["strategy_code"],
            "topic": b["topic"],
            "hook_preview": b["hook_preview"],
            "runtime_min": b["runtime_min"],
            "kept_units": b["kept_units"],
            "has_script": b["has_script"],
            "status": b["status"],
            "stage": stage_val,
            "tags": rc_tags,
            "created_at": b["created_at"],
            "linked_project_id": lp.get("id", ""),
        })
    cfg = load_config()
    return jsonify({
        "ok": True,
        "contenders": tlab.get_contender_statuses(),
        "philosophies": tlab.list_title_philosophies(),
        "default_philosophy_id": tlab.get_default_title_philosophy_id(),
        "philosophy_stats": philosophy_stats,
        "analytics": ui_ctx,
        "leaderboard": leaderboard,
        "recent_races": recent,
        "projects": proj_rows,
        "roughcut_jobs": rc_rows,
        "keys_set": {
            "gemini": bool(tlab._get_provider_keys(cfg)["gemini"]),
            "claude": bool(tlab._get_provider_keys(cfg)["claude"]),
            "openai": bool(tlab._get_provider_keys(cfg)["openai"]),
        },
    })


@app.route("/api/title-lab/load-source", methods=["POST"])
def api_title_lab_load_source():
    """Pre-fill Title Lab from a Producer project (script + ticker + angle) or a Rough Cut transcript."""
    data = request.json or {}
    project_id = (data.get("project_id") or "").strip()
    roughcut_id = (data.get("roughcut_id") or "").strip()

    if project_id:
        proj = prod.get_project(project_id)
        if not proj:
            return jsonify({"error": "Producer project not found"}), 404
        script = (proj.get("script_text") or "").strip()
        pitch = (proj.get("pitch_text") or "").strip()
        ticker = (proj.get("ticker") or "").strip().upper()
        raw_title = (proj.get("title") or "").strip()
        hook_excerpt = ""
        # Pull spoken hook from linked Rough Cut job if one exists, otherwise opening paragraphs of script
        rc_id = (proj.get("roughcut_job_id") or "").strip()
        runtime_min = 0.0
        if rc_id:
            with with_db() as conn:
                rjob = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (rc_id,)).fetchone())
            if rjob:
                rb = tlab.extract_roughcut_video_brief(rjob)
                hook_excerpt = rb["hook_excerpt"]
                runtime_min = rb["runtime_min"]
                if not script:
                    script = rb["script_excerpt"]
        if not hook_excerpt and (script or pitch):
            paras = [p.strip() for p in re.split(r"\n\s*\n", script or pitch) if p.strip()]
            hook_excerpt = " ".join(paras[:2])[:900]
        # Anti-anchoring: when a real script or spoken hook is loaded, NEVER pre-fill `topic` with
        # `project.title` (which may already be a clickbait draft title that biases all 3 LLMs).
        has_context = len(hook_excerpt) >= 80 or len(script) >= 160
        if has_context:
            topic = ""
        elif raw_title and not tlab._looks_like_draft_title(raw_title, ticker):
            topic = raw_title
        else:
            topic = (pitch[:180] or "").strip()
        ctx = tlab.load_title_analytics_context(ticker=ticker, topic=f"{topic} {hook_excerpt[:300]}")
        ui_ctx = {k: v for k, v in ctx.items() if k not in ("playbook_excerpt", "voice_excerpt")}
        latest_race = None
        with with_db() as conn:
            # Strict per-project isolation: NEVER fall back to another video's race just because it shares a ticker!
            rrow = row_to_dict(conn.execute(
                "SELECT id, result_json, winner_contender, winner_title, winner_hook FROM title_races WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
                (project_id,),
            ).fetchone())
        if rrow:
            try:
                rjson = json.loads(rrow.get("result_json") or "{}")
                if rjson.get("contenders") or (rrow.get("winner_title") or "").strip():
                    latest_race = {
                        "race_id": rrow["id"],
                        "race": rjson if rjson.get("contenders") else None,
                        "running": bool(rjson.get("running")) or any(c.get("status") == "running" for c in (rjson.get("contenders") or [])),
                        "winner_contender": rrow.get("winner_contender") or "",
                        "winner_title": rrow.get("winner_title") or "",
                        "winner_hook": rrow.get("winner_hook") or "",
                    }
            except Exception:
                pass
        return jsonify({
            "ok": True,
            "project_id": project_id,
            "roughcut_id": rc_id,
            "source_label": f"Producer · {proj.get('ticker') or 'Video'}",
            "ticker": ctx["ticker"],
            "topic": topic,
            "hook_excerpt": hook_excerpt,
            "script_excerpt": (script or pitch)[:4600],
            "runtime_min": runtime_min,
            "analytics": ui_ctx,
            "latest_race": latest_race,
        })

    if roughcut_id:
        with with_db() as conn:
            job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (roughcut_id,)).fetchone())
            linked = row_to_dict(
                conn.execute("SELECT id FROM producer_projects WHERE roughcut_job_id = ? LIMIT 1", (roughcut_id,)).fetchone()
            )
        if not job:
            return jsonify({"error": "Rough Cut job not found"}), 404
        brief = tlab.extract_roughcut_video_brief(job)
        ctx = tlab.load_title_analytics_context(
            ticker=brief["ticker"],
            topic=f"{brief['topic']} {brief['hook_excerpt'][:300]}",
        )
        ui_ctx = {k: v for k, v in ctx.items() if k not in ("playbook_excerpt", "voice_excerpt")}
        has_rc_ctx = len((brief.get("hook_excerpt") or "").strip()) >= 80 or len((brief.get("script_excerpt") or "").strip()) >= 160
        linked_pid = (linked or {}).get("id", "")
        rc_latest_race = None
        if linked_pid:
            with with_db() as conn:
                rrow = row_to_dict(conn.execute(
                    "SELECT id, result_json, winner_contender, winner_title, winner_hook FROM title_races WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
                    (linked_pid,),
                ).fetchone())
            if rrow:
                try:
                    rjson = json.loads(rrow.get("result_json") or "{}")
                    if rjson.get("contenders") or (rrow.get("winner_title") or "").strip():
                        rc_latest_race = {
                            "race_id": rrow["id"],
                            "race": rjson if rjson.get("contenders") else None,
                            "running": bool(rjson.get("running")) or any(c.get("status") == "running" for c in (rjson.get("contenders") or [])),
                            "winner_contender": rrow.get("winner_contender") or "",
                            "winner_title": rrow.get("winner_title") or "",
                            "winner_hook": rrow.get("winner_hook") or "",
                        }
                except Exception:
                    pass
        return jsonify({
            "ok": True,
            "roughcut_id": roughcut_id,
            "project_id": linked_pid,
            "source_label": f"Rough Cut · {brief['filename']}",
            "ticker": ctx["ticker"],
            "topic": "" if has_rc_ctx else brief["topic"],
            "hook_excerpt": brief["hook_excerpt"],
            "script_excerpt": brief["script_excerpt"],
            "runtime_min": brief["runtime_min"],
            "kept_units": brief["kept_units"],
            "has_script": brief["has_script"],
            "analytics": ui_ctx,
            "latest_race": rc_latest_race,
        })

    return jsonify({"error": "Provide project_id or roughcut_id"}), 400


@app.route("/api/title-lab/analytics", methods=["POST"])
def api_title_lab_analytics():
    """Instant ticker triage & real channel history lookup for a ticker/topic."""
    data = request.json or {}
    ticker = (data.get("ticker") or "").strip()
    topic = (data.get("topic") or "").strip()
    ctx = tlab.load_title_analytics_context(ticker=ticker, topic=topic)
    ui_ctx = {k: v for k, v in ctx.items() if k not in ("playbook_excerpt", "voice_excerpt")}
    return jsonify({"ok": True, "analytics": ui_ctx})


@app.route("/api/title-lab/score", methods=["POST"])
def api_title_lab_score():
    """Score any user-typed or edited title live against Tevis's Channel Analytics Playbook (0-100)."""
    data = request.json or {}
    title = (data.get("title") or "").strip()
    ticker = (data.get("ticker") or "").strip()
    scored = tlab.score_title_against_playbook(title, ticker=ticker)
    return jsonify({"ok": True, "score": scored})


@app.route("/api/title-lab/preview-prompt", methods=["POST"])
def api_title_lab_preview_prompt():
    """Return the exact assembled analytics + hook + script prompt sent to all LLM contenders."""
    data = request.json or {}
    topic = (data.get("topic") or "").strip()
    ticker = (data.get("ticker") or "").strip()
    hook_excerpt = (data.get("hook_excerpt") or "").strip()
    script_excerpt = (data.get("script_excerpt") or "").strip()
    angle_hint = (data.get("angle_hint") or "").strip()
    runtime_min = float(data.get("runtime_min") or 0.0)
    philosophy_id = (data.get("philosophy_id") or "").strip()
    prompt = tlab.build_title_race_prompt(
        topic=topic,
        ticker=ticker,
        script_excerpt=script_excerpt,
        angle_hint=angle_hint,
        hook_excerpt=hook_excerpt,
        runtime_min=runtime_min,
        philosophy_id=philosophy_id,
    ) + _extra_title(data) + title_names.ask(_title_company(data))
    return jsonify({"ok": True, "prompt": prompt})


@app.route("/api/title-lab/race", methods=["POST"])
def api_title_lab_race():
    """Race Claude, Gemini/Neon, and ChatGPT/OpenAI in parallel (async streaming by default so WKWebView never times out)."""
    data = request.json or {}
    topic = (data.get("topic") or "").strip()
    ticker = (data.get("ticker") or "").strip()
    hook_excerpt = (data.get("hook_excerpt") or "").strip()
    script_excerpt = (data.get("script_excerpt") or "").strip()
    angle_hint = (data.get("angle_hint") or "").strip()
    project_id = (data.get("project_id") or "").strip()
    runtime_min = float(data.get("runtime_min") or 0.0)
    contenders = data.get("contenders") or ["claude", "gemini", "openai"]
    count = int(data.get("count") or 5)
    run_sync = bool(data.get("sync", False))
    philosophy_id = (data.get("philosophy_id") or "").strip()

    if not topic and not ticker and not script_excerpt and not hook_excerpt:
        return jsonify({"error": "Select a recent video or enter a topic/ticker to start a Title Race."}), 400

    try:
        company = _title_company(data)
        prep = tlab.prepare_title_race(
            topic=topic,
            ticker=ticker,
            script_excerpt=script_excerpt,
            angle_hint=angle_hint,
            contenders=contenders,
            count=count,
            hook_excerpt=hook_excerpt,
            runtime_min=runtime_min,
            philosophy_id=philosophy_id,
            extra=_extra_title(data, count) + title_names.ask(company),
            company=company,
        )
    except Exception as e:
        log.error("Title Lab race init failed: %s", e)
        return jsonify({"error": str(e)}), 500

    race_id = f"tr_{uuid.uuid4().hex[:10]}"
    init_race = prep["initial_race"]

    with with_db() as conn:
        conn.execute(
            "INSERT INTO title_races (id, project_id, ticker, topic, result_json) VALUES (?, ?, ?, ?, ?)",
            (race_id, project_id, init_race["ticker"], init_race["topic"], json.dumps(init_race)),
        )
        conn.commit()
        leaderboard = _title_lab_leaderboard(conn)
        recent = _title_lab_recent_races(conn, limit=14)

    def _save_snapshot(snapshot):
        with with_db() as conn:
            conn.execute(
                "UPDATE title_races SET result_json = ? WHERE id = ?",
                (json.dumps(snapshot), race_id),
            )
            conn.commit()

    if run_sync:
        res = tlab.execute_title_race_prepared(prep, on_update=_save_snapshot)
        return jsonify({
            "ok": True,
            "race_id": race_id,
            "race": res,
            "running": False,
            "leaderboard": leaderboard,
            "recent_races": recent,
        })

    def _worker():
        try:
            with cc_work.work("Titles", project_id):
                tlab.execute_title_race_prepared(prep, on_update=_save_snapshot)
        except Exception as e:
            log.error("Title Lab background race %s failed: %s", race_id, e)
            failed = {**init_race, "running": False, "error": str(e)[:240]}
            _save_snapshot(failed)

    threading.Thread(target=_worker, daemon=True).start()
    return jsonify({
        "ok": True,
        "race_id": race_id,
        "race": init_race,
        "running": True,
        "leaderboard": leaderboard,
        "recent_races": recent,
    })


@app.route("/api/title-lab/races/<race_id>", methods=["GET"])
def api_title_lab_get_race(race_id):
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM title_races WHERE id = ?", (race_id,)).fetchone())
        leaderboard = _title_lab_leaderboard(conn)
        recent = _title_lab_recent_races(conn, limit=14)
    if not row:
        return jsonify({"error": "Race not found"}), 404
    res = json.loads(row.get("result_json") or "{}")
    syn = json.loads(row.get("synthesis_json") or "{}")
    running = bool(res.get("running")) or any(c.get("status") == "running" for c in (res.get("contenders") or []))
    return jsonify({
        "ok": True,
        "race_id": row["id"],
        "project_id": row.get("project_id") or "",
        "race": res,
        "running": running,
        "synthesis": syn if syn.get("winners") else None,
        "winner_contender": row.get("winner_contender") or "",
        "winner_title": row.get("winner_title") or "",
        "winner_hook": row.get("winner_hook") or "",
        "leaderboard": leaderboard,
        "recent_races": recent,
    })


@app.route("/api/title-lab/paste", methods=["POST"])
def api_title_lab_paste():
    """Import & Playbook-score titles pasted manually from Claude.app or ChatGPT.app into a contender lane."""
    data = request.json or {}
    race_id = (data.get("race_id") or "").strip()
    contender_id = (data.get("contender_id") or "openai").strip().lower()
    raw_text = (data.get("raw_text") or "").strip()
    ticker = (data.get("ticker") or "").strip()
    topic = (data.get("topic") or "").strip()

    company = None
    if race_id:
        with with_db() as conn:
            row = conn.execute("SELECT result_json FROM title_races WHERE id = ?", (race_id,)).fetchone()
            company = json.loads(row["result_json"] or "{}").get("company") if row else None
    try:
        parsed_lane = tlab.parse_manual_contender_reply(raw_text, contender_id, ticker=ticker, topic=topic, company=company)
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    if race_id:
        with with_db() as conn:
            row = row_to_dict(conn.execute("SELECT result_json FROM title_races WHERE id = ?", (race_id,)).fetchone())
            if row:
                race = json.loads(row.get("result_json") or "{}")
                lanes = race.get("contenders") or []
                replaced = False
                for i, ln in enumerate(lanes):
                    if ln.get("id") == contender_id:
                        lanes[i] = parsed_lane
                        replaced = True
                        break
                if not replaced:
                    lanes.append(parsed_lane)
                race["contenders"] = lanes
                conn.execute("UPDATE title_races SET result_json = ? WHERE id = ?", (json.dumps(race), race_id))
                conn.commit()

    return jsonify({"ok": True, "contender": parsed_lane})


@app.route("/api/title-lab/synthesize", methods=["POST"])
def api_title_lab_synthesize():
    """1-click Hybrid Synthesis combining the best hooks across all raced LLMs."""
    data = request.json or {}
    race_id = (data.get("race_id") or "").strip()
    topic = (data.get("topic") or "").strip()
    ticker = (data.get("ticker") or "").strip()
    contenders = data.get("contenders") or []

    try:
        syn = tlab.synthesize_best_hybrid_titles(topic=topic, ticker=ticker, contenders=contenders)
    except Exception as e:
        return jsonify({"error": str(e)}), 400

    if race_id:
        with with_db() as conn:
            conn.execute("UPDATE title_races SET synthesis_json = ? WHERE id = ?", (json.dumps(syn), race_id))
            conn.commit()

    return jsonify({"ok": True, "synthesis": syn})


@app.route("/api/title-lab/pick-winner", methods=["POST"])
def api_title_lab_pick_winner():
    """Record winning contender/title (updating Win-Rate Scoreboard) + optionally apply straight into Producer Step 4."""
    data = request.json or {}
    race_id = (data.get("race_id") or "").strip()
    contender = (data.get("contender") or "hybrid").strip().lower()
    title = (data.get("title") or "").strip()
    thumbnail_hook = (data.get("thumbnail_hook") or "").strip()
    mechanism = (data.get("mechanism") or "Title Lab Winner").strip()
    archetype = (data.get("archetype") or mechanism).strip()
    emotional_driver = (data.get("emotional_driver") or "").strip()
    open_loop = (data.get("open_loop") or "").strip()
    why_it_works = (data.get("why_it_works") or "").strip()
    project_id = (data.get("project_id") or "").strip()
    ticker = (data.get("ticker") or "").strip().upper()
    topic = (data.get("topic") or "").strip()
    copy_clip = bool(data.get("copy", False))

    if not title:
        return jsonify({"error": "No title selected"}), 400

    if copy_clip:
        prod.copy_to_clipboard(title)

    with with_db() as conn:
        if race_id:
            # Enrich missing brief fields from the saved title_races JSON if present
            rrow = conn.execute("SELECT result_json FROM title_races WHERE id = ?", (race_id,)).fetchone()
            if rrow and rrow["result_json"]:
                try:
                    rdata = json.loads(rrow["result_json"])
                    for ln in (rdata.get("contenders") or []):
                        for cand in (ln.get("titles") or []):
                            if (cand.get("title") or "").strip().lower() == title.lower():
                                thumbnail_hook = thumbnail_hook or (cand.get("thumbnail_hook") or "").strip()
                                mechanism = mechanism or (cand.get("mechanism") or "").strip()
                                why_it_works = why_it_works or (cand.get("why_it_works") or cand.get("why_tevis") or "").strip()
                                emotional_driver = emotional_driver or (cand.get("emotional_driver") or "").strip()
                                open_loop = open_loop or (cand.get("open_loop") or cand.get("curiosity_gap") or "").strip()
                                break
                except Exception:
                    pass
            conn.execute(
                "UPDATE title_races SET winner_contender = ?, winner_title = ?, winner_hook = ? WHERE id = ?",
                (contender, title, thumbnail_hook, race_id),
            )
            conn.commit()
        else:
            # Record direct/manual wins even if Tevis wrote his own title without running an LLM race first
            race_id = uuid.uuid4().hex[:12]
            if not ticker and project_id:
                prow = conn.execute("SELECT ticker, title FROM producer_projects WHERE id = ?", (project_id,)).fetchone()
                if prow:
                    ticker = (prow["ticker"] or "").strip().upper()
                    if not topic:
                        topic = (prow["title"] or "").strip()
            manual_res = {
                "ticker": ticker,
                "topic": topic or title,
                "contenders": [],
                "manual_entry": contender == "manual",
            }
            conn.execute(
                "INSERT INTO title_races (id, project_id, ticker, topic, result_json, winner_contender, winner_title, winner_hook) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (race_id, project_id, ticker, topic or title, json.dumps(manual_res), contender, title, thumbnail_hook),
            )
            conn.commit()
        leaderboard = _title_lab_leaderboard(conn)
        recent = _title_lab_recent_races(conn, limit=14)

    updated_project = None
    if project_id:
        proj = prod.get_project(project_id)
        if proj:
            pkg = dict(proj.get("packaging") or {})
            titles_list = list(pkg.get("titles") or [])
            # Put winner at top (or select existing match) and mark recommended
            existing_idx = next((i for i, t in enumerate(titles_list) if (t.get("title") or "").strip().lower() == title.lower()), -1)
            if existing_idx >= 0:
                pkg["selected_title_idx"] = existing_idx
                if thumbnail_hook:
                    titles_list[existing_idx]["thumbnail_hook"] = thumbnail_hook
                    pkg["titles"] = titles_list
            else:
                new_entry = {
                    "title": title,
                    "thumbnail_hook": thumbnail_hook or (titles_list[0].get("thumbnail_hook", "") if titles_list else ""),
                    "mechanism": f"{mechanism} · via {contender.upper()}",
                    "recommended": True,
                }
                titles_list.insert(0, new_entry)
                pkg["titles"] = titles_list
                pkg["selected_title_idx"] = 0

            # Persist full Title Creative Brief for Thumbnail Studio hand-off!
            pkg["title_locked"] = True
            pkg["selected_title"] = title
            pkg["selected_hook"] = thumbnail_hook
            raw_brief = {
                "locked_title": title,
                "thumbnail_hook": thumbnail_hook,
                "mechanism": mechanism,
                "archetype": archetype,
                "emotional_driver": emotional_driver,
                "open_loop": open_loop,
                "why_it_works": why_it_works,
                "source": f"title_lab:{contender}",
            }
            pkg["title_brief"] = tstudio.derive_title_brief(
                title=title,
                ticker=proj.get("ticker") or "",
                pkg={**pkg, "title_brief": raw_brief},
                script_text=proj.get("script_text") or "",
            )
            _producer_update(project_id, packaging_json=json.dumps(pkg), title=title)
            try:
                pipe.update_checklist_item(project_id, "title", done=True, source="generated", label=title[:60], auto_advance=False)
            except Exception:
                pass
            updated_project = prod.get_project(project_id)

    return jsonify({
        "ok": True,
        "race_id": race_id,
        "winner_contender": contender,
        "winner_title": title,
        "leaderboard": leaderboard,
        "recent_races": recent,
        "project": updated_project,
    })


@app.route("/api/title-lab/keys", methods=["POST"])
@config_transaction
def api_title_lab_save_keys():
    """Save optional OpenAI / Anthropic / Gemini API keys for Title Lab contenders."""
    data = request.json or {}
    cfg = load_config()
    for field in ("title_lab_gemini_api_key", "title_lab_anthropic_api_key", "title_lab_openai_api_key"):
        _update_secret(cfg, data, field)
    for field in ("title_lab_gemini_model", "title_lab_claude_model", "title_lab_openai_model"):
        if field in data and (data.get(field) or "").strip():
            cfg[field] = (data.get(field) or "").strip()
    save_config(cfg)
    return jsonify({
        "ok": True,
        "contenders": tlab.get_contender_statuses(),
        "keys_set": {
            "gemini": bool(tlab._get_provider_keys(cfg)["gemini"]),
            "claude": bool(tlab._get_provider_keys(cfg)["claude"]),
            "openai": bool(tlab._get_provider_keys(cfg)["openai"]),
        },
    })


@app.route("/api/title-lab/test-connection", methods=["POST"])
def api_title_lab_test_connection():
    """Live-test 1 or all 3 LLMs (Claude, Gemini/Neon, ChatGPT/OpenAI) in parallel so Tevis can confirm all 3 work."""
    from concurrent.futures import ThreadPoolExecutor
    data = request.json or {}
    cids = data.get("contenders") or ([data["contender"]] if data.get("contender") else ["claude", "gemini", "openai"])
    cids = [c for c in cids if c in ("claude", "gemini", "openai")]
    results = {}
    with ThreadPoolExecutor(max_workers=max(1, len(cids))) as ex:
        futs = {c: ex.submit(tlab.test_contender_connection, c) for c in cids}
        for c, f in futs.items():
            results[c] = f.result()
    return jsonify({
        "ok": True,
        "results": [results[c] for c in cids],
        "contenders": tlab.get_contender_statuses(),
    })


@app.route("/api/title-lab/open-cli-login", methods=["POST"])
def api_title_lab_open_cli_login():
    """Launch macOS Terminal directly into `claude login` or Codex install+login so paid subscriptions work at $0 API."""
    data = request.json or {}
    action = (data.get("action") or "").strip()
    if action == "claude_login":
        shell_cmd = "/Users/Tevis_1/.local/bin/claude login"
    elif action == "codex_login":
        shell_cmd = "codex login"
    elif action == "openai_setup":
        shell_cmd = "npm install -g @openai/codex && codex login"
    else:
        return jsonify({"error": "Unknown CLI action"}), 400
    try:
        osa = f'tell application "Terminal"\nactivate\ndo script "{shell_cmd}"\nend tell'
        subprocess.Popen(["osascript", "-e", osa])
        return jsonify({"ok": True, "command": shell_cmd})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------- AI Thumbnail Studio (Visual Memory, Brand Kit, Rough Composer & Multi-LLM Arena) ----------


def _thumb_studio_allowed_path(raw_path: str):
    """Allow serving only local image assets under ~/.clipcutter, NeonProject, or Desktop."""
    if not raw_path:
        return None
    try:
        p = Path(raw_path).expanduser().resolve()
    except Exception:
        return None
    if not p.is_file():
        return None
    if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
        return None
    neon_dir = tlab._neon_dir().resolve()
    allowed_roots = [
        APP_DIR.resolve(),
        (Path(__file__).resolve().parent / "brand_assets").resolve(),
        neon_dir,
        (Path.home() / "Desktop").resolve(),
    ]
    if any(p.is_relative_to(root) for root in allowed_roots):
        return p
    return None


@app.route("/api/thumb-studio/file", methods=["GET"])
def api_thumb_studio_file():
    raw_path = request.args.get("path") or ""
    p = _thumb_studio_allowed_path(raw_path)
    if not p:
        return jsonify({"error": "File not found or not allowed"}), 404
    resp = send_file(str(p))
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp


@app.route("/api/thumb-studio/bootstrap", methods=["GET"])
def api_thumb_studio_bootstrap():
    project_id = (request.args.get("project_id") or "").strip()
    try:
        return jsonify(tstudio.get_studio_bootstrap(project_id=project_id))
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/thumb-studio/style-dna", methods=["POST"])
def api_thumb_studio_save_dna():
    data = request.json or {}
    return jsonify({"ok": True, "style_dna": tstudio.save_style_dna(data)})


@app.route("/api/thumb-studio/video-assets/<project_id>", methods=["GET"])
def api_thumb_studio_video_assets(project_id):
    return jsonify(tstudio.get_video_assets(project_id))


@app.route("/api/thumb-studio/library/sync-youtube", methods=["POST"])
def api_thumb_studio_sync_yt():
    data = request.json or {}
    limit = int(data.get("limit") or 24)
    res = tstudio.sync_youtube_winners(limit=limit, download_images=True)
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/library/competitor", methods=["POST"])
def api_thumb_studio_add_comp():
    if request.content_type and "multipart/form-data" in request.content_type:
        f = request.files.get("file")
        img_bytes = f.read() if f else None
        res = tstudio.add_competitor_swipe(
            youtube_url=request.form.get("youtube_url", ""),
            image_bytes=img_bytes,
            filename=f.filename if f else "",
            title=request.form.get("title", ""),
            archetype=request.form.get("archetype", "face_stat"),
            note=request.form.get("note", ""),
        )
    else:
        data = request.json or {}
        res = tstudio.add_competitor_swipe(
            youtube_url=data.get("youtube_url", ""),
            title=data.get("title", ""),
            archetype=data.get("archetype", "face_stat"),
            note=data.get("note", ""),
        )
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/library/<item_id>", methods=["PATCH", "DELETE"])
def api_thumb_studio_library_item(item_id):
    if request.method == "DELETE":
        return jsonify(tstudio.delete_library_item(item_id))
    data = request.json or {}
    res = tstudio.update_library_item(item_id, **data)
    return jsonify(res), (404 if res.get("error") else 200)


@app.route("/api/thumb-studio/assets", methods=["POST"])
def api_thumb_studio_upload_asset():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No file uploaded"}), 400
    auto_cut = str(request.form.get("auto_cutout", "")).strip().lower() in ("1", "true", "yes")
    res = tstudio.add_brand_asset(
        kind=request.form.get("kind", "headshot"),
        label=request.form.get("label", ""),
        image_bytes=f.read(),
        filename=f.filename or "asset.png",
        emotion=request.form.get("emotion", ""),
        direction=request.form.get("direction", "right"),
        auto_cutout=auto_cut,
    )
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/assets/<asset_id>/cutout", methods=["POST"])
def api_thumb_studio_cutout_asset(asset_id):
    data = request.json or {}
    res = tstudio.cutout_brand_asset(
        asset_id=asset_id,
        mode=str(data.get("mode") or "auto"),
        include_points=data.get("include_points"),
        exclude_points=data.get("exclude_points"),
    )
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/assets/<asset_id>/restore", methods=["POST"])
def api_thumb_studio_restore_asset(asset_id):
    res = tstudio.restore_brand_asset_original(asset_id)
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/assets/<asset_id>/upscale", methods=["POST"])
def api_thumb_studio_upscale_asset(asset_id):
    data = request.json or {}
    scale = int(data.get("scale") or 2)
    res = tstudio.upscale_brand_asset(asset_id, scale=scale)
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/media/upscale/status", methods=["GET"])
def api_media_upscale_status():
    return jsonify({"ok": True, **upscaler.get_upscale_status()})


@app.route("/api/media/face/status", methods=["GET"])
def api_media_face_status():
    return jsonify({"ok": True, **face_tracker.get_face_status()})


@app.route("/api/media/face-probe", methods=["POST"])
def api_media_face_probe():
    data = request.json or {}
    vpath = str(data.get("video_path") or "").strip()
    if not vpath:
        return jsonify({"error": "video_path is required"}), 400
    res = face_tracker.probe_video_speaker_face(Path(vpath).expanduser().resolve(), num_samples=int(data.get("samples") or 6))
    return jsonify({"ok": True, **res})


@app.route("/api/media/clean-voice/status", methods=["GET"])
def api_media_clean_voice_status():
    return jsonify({"ok": True, **audio_clean.get_audio_clean_status()})


@app.route("/api/media/voice-patch/status", methods=["GET"])
def api_media_voice_patch_status():
    return jsonify({"ok": True, **voice_patch.get_voice_patch_status()})


_voice_patch_jobs: dict = {}


def _voice_patches_dir(job_id: str) -> Path:
    d = ROUGHCUT_CACHE_DIR / job_id / "voice_patches"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_voice_patches(job_id: str) -> list:
    idx_p = _voice_patches_dir(job_id) / "index.json"
    if idx_p.is_file():
        try:
            items = json.loads(idx_p.read_text(encoding="utf-8"))
            if isinstance(items, list):
                return [it for it in items if it.get("wav_path") and os.path.isfile(str(it["wav_path"]))]
        except Exception:
            pass
    return []


def _save_voice_patches(job_id: str, items: list):
    idx_p = _voice_patches_dir(job_id) / "index.json"
    idx_p.write_text(json.dumps(items, indent=2), encoding="utf-8")


def _run_voice_patch_worker(job_id: str, patch_id: str, text: str, ref_source: str, timecode: str, exaggeration: float, cfg_weight: float):
    state = _voice_patch_jobs.setdefault(job_id, {})
    try:
        state.update({"running": True, "status": "running", "message": "Cloning voice & synthesizing 48 kHz WAV (Chatterbox MPS)…", "error": ""})
        out_wav = _voice_patches_dir(job_id) / f"patch_{patch_id}.wav"
        meta = voice_patch.generate_voice_patch(
            text=text,
            out_wav=out_wav,
            ref_source=ref_source,
            exaggeration=exaggeration,
            cfg_weight=cfg_weight,
            match_loudness=True,
        )
        entry = {
            "id": patch_id,
            "timecode": timecode,
            "text": meta["text"],
            "wav_path": str(out_wav),
            "url": f"/api/roughcut/jobs/{job_id}/voice-patches/{patch_id}.wav",
            "duration_sec": meta["duration_sec"],
            "target_speech_dbfs": meta["target_speech_dbfs"],
            "patch_dbfs_after": meta["patch_dbfs_after"],
            "elapsed_sec": meta["elapsed_sec"],
            "device": meta["device"],
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        items = _load_voice_patches(job_id)
        items.insert(0, entry)
        _save_voice_patches(job_id, items)
        state.update({"running": False, "status": "done", "message": f"48 kHz voice patch ready ({meta['duration_sec']}s in {meta['elapsed_sec']}s)", "latest": entry})
    except Exception as e:
        log.warning("Chatterbox voice patch failed for %s: %s", job_id, e)
        state.update({"running": False, "status": "error", "error": str(e), "message": f"Failed: {e}"})


@app.route("/api/roughcut/jobs/<job_id>/voice-patches", methods=["GET", "POST"])
def api_roughcut_voice_patches(job_id):
    """List (GET) or synthesize (POST) Chatterbox local B-roll voice patches cloned from this Rough Cut."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT id, wav_path, cfr_path, video_path FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Job not found"}), 404

    if request.method == "GET":
        st = dict(_voice_patch_jobs.get(job_id) or {"running": False, "status": "idle", "message": "", "error": ""})
        return jsonify({"ok": True, "patches": _load_voice_patches(job_id), "state": st})

    cur = _voice_patch_jobs.get(job_id) or {}
    if cur.get("running"):
        return jsonify({"ok": True, "patches": _load_voice_patches(job_id), "state": cur})

    data = request.json or {}
    text = " ".join(str(data.get("text") or "").strip().split())
    if not text:
        return jsonify({"error": "Please enter the corrected spoken line"}), 400
    if len(text) > 500:
        return jsonify({"error": "Keep B-roll voice patches under 500 characters"}), 400

    # Prefer this Rough Cut's own extracted studio WAV so voice & room acoustics match automatically
    ref_candidates = [
        job.get("wav_path") or "",
        str(ROUGHCUT_CACHE_DIR / job_id / "audio_16k.wav"),
        job.get("cfr_path") or "",
        job.get("video_path") or "",
        str(voice_patch.DEFAULT_VOICE_REF),
    ]
    ref_src = next((p for p in ref_candidates if p and os.path.isfile(p)), "")
    if not ref_src:
        return jsonify({"error": "No studio reference audio found for this Rough Cut job"}), 400

    patch_id = uuid.uuid4().hex[:8]
    timecode = str(data.get("timecode") or "").strip()[:16]
    exaggeration = float(data.get("exaggeration") or 0.42)
    cfg_weight = float(data.get("cfg_weight") or 0.50)

    _voice_patch_jobs[job_id] = {
        "running": True,
        "status": "running",
        "message": "Starting Chatterbox local MPS voice clone…",
        "error": "",
    }
    threading.Thread(
        target=_run_voice_patch_worker,
        args=(job_id, patch_id, text, ref_src, timecode, exaggeration, cfg_weight),
        daemon=True,
    ).start()
    return jsonify({"ok": True, "patch_id": patch_id, "patches": _load_voice_patches(job_id), "state": _voice_patch_jobs[job_id]})


@app.route("/api/roughcut/jobs/<job_id>/voice-patches/<patch_id>.wav", methods=["GET"])
def api_roughcut_voice_patch_file(job_id, patch_id):
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", patch_id)
    p = _voice_patches_dir(job_id) / f"patch_{safe_id}.wav"
    if not p.is_file():
        return jsonify({"error": "Voice patch WAV not found"}), 404
    as_dl = str(request.args.get("download") or "").strip() in ("1", "true", "yes")
    return send_file(str(p), mimetype="audio/wav", as_attachment=as_dl, download_name=f"voice_patch_{safe_id}_48k.wav")


@app.route("/api/roughcut/jobs/<job_id>/voice-patches/<patch_id>", methods=["DELETE"])
def api_roughcut_voice_patch_delete(job_id, patch_id):
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", patch_id)
    items = _load_voice_patches(job_id)
    kept = [it for it in items if it.get("id") != safe_id]
    p = _voice_patches_dir(job_id) / f"patch_{safe_id}.wav"
    try:
        if p.is_file():
            p.unlink()
    except OSError:
        pass
    _save_voice_patches(job_id, kept)
    return jsonify({"ok": True, "patches": kept})


@app.route("/api/media/clean-voice", methods=["POST"])
def api_media_clean_voice():
    """Non-destructively polish any local WAV or MP4 via native DeepFilterNet3 into a _clean_voice sidecar."""
    data = request.json or {}
    src_str = str(data.get("path") or "").strip()
    if not src_str:
        return jsonify({"error": "path is required"}), 400
    src_p = Path(src_str).expanduser().resolve()
    if not src_p.is_file():
        return jsonify({"error": f"File not found: {src_p}"}), 404
    atten = float(data.get("atten_lim_db") or 35.0)
    try:
        if src_p.suffix.lower() in (".wav", ".flac", ".aiff"):
            out_p = src_p.with_name(f"{src_p.stem}_clean_voice.wav")
            res = audio_clean.clean_wav_file(src_p, out_p, atten_lim_db=atten, post_filter=True)
        else:
            out_p = src_p.with_name(f"{src_p.stem}_clean_voice.mp4")
            res = audio_clean.polish_video_audio(src_p, out_p, atten_lim_db=atten, post_filter=True)
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": f"DeepFilterNet3 polish failed: {e}"}), 500


@app.route("/api/media/upscale", methods=["POST"])
def api_media_upscale():
    """Reusable local Real-ESRGAN 2x/4x super-resolution API (returns PNG data URL + timing/size metadata)."""
    import base64

    is_mp = bool(request.files)
    form = request.form if is_mp else (request.json or {})
    raw_bytes = None
    if is_mp and "file" in request.files:
        raw_bytes = request.files["file"].read()
    else:
        b64 = str(form.get("image_b64") or "").strip()
        if b64:
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            raw_bytes = base64.b64decode(b64)
        elif form.get("image_path"):
            p = Path(str(form["image_path"])).expanduser().resolve()
            if p.is_file():
                raw_bytes = p.read_bytes()
    if not raw_bytes:
        return jsonify({"error": "No image provided"}), 400
    try:
        req_scale = int(form.get("scale") or 4)
        png_bytes, meta = upscaler.upscale_image_bytes(raw_bytes, scale=req_scale, max_output_side=3840)
        return jsonify({
            "ok": True,
            "image_b64": "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii"),
            "meta": meta,
        })
    except Exception as e:
        return jsonify({"error": f"Real-ESRGAN upscale failed: {e}"}), 500


@app.route("/api/media/cutout/status", methods=["GET"])
def api_media_cutout_status():
    return jsonify({"ok": True, **cutout.get_cutout_status()})


@app.route("/api/media/align/status", methods=["GET"])
def api_media_align_status():
    return jsonify({
        "ok": True,
        "enabled": bool(load_config().get("whisperx_word_align", True)),
        **aligner.get_align_status(),
    })


@app.route("/api/media/cutout", methods=["POST"])
def api_media_cutout():
    """Reusable local SAM 2.1 subject cutout API (returns transparent PNG data URL + IoU/timing metadata)."""
    import base64

    is_mp = bool(request.files)
    form = request.form if is_mp else (request.json or {})
    raw_bytes = None
    if is_mp and "file" in request.files:
        raw_bytes = request.files["file"].read()
    else:
        b64 = str(form.get("image_b64") or "").strip()
        if b64:
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            raw_bytes = base64.b64decode(b64)
        elif form.get("image_path"):
            p = Path(str(form["image_path"])).expanduser().resolve()
            if p.is_file():
                raw_bytes = p.read_bytes()
    if not raw_bytes:
        return jsonify({"error": "No image provided"}), 400
    try:
        inc_pts = form.get("include_points")
        exc_pts = form.get("exclude_points")
        if isinstance(inc_pts, str) and inc_pts.strip():
            inc_pts = json.loads(inc_pts)
        if isinstance(exc_pts, str) and exc_pts.strip():
            exc_pts = json.loads(exc_pts)
        png_bytes, meta = cutout.cutout_image_bytes(
            raw_bytes,
            mode=str(form.get("mode") or "auto"),
            include_points=inc_pts if isinstance(inc_pts, list) else None,
            exclude_points=exc_pts if isinstance(exc_pts, list) else None,
            trim=str(form.get("trim", "1")).strip().lower() not in ("0", "false"),
        )
        return jsonify({
            "ok": True,
            "image_b64": "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii"),
            "meta": meta,
        })
    except Exception as e:
        return jsonify({"error": f"SAM 2 cutout failed: {e}"}), 500


@app.route("/api/thumb-studio/assets/<asset_id>", methods=["PUT"])
def api_thumb_studio_update_asset(asset_id):
    data = request.json or {}
    return jsonify(tstudio.update_brand_asset(
        asset_id,
        label=data.get("label"),
        emotion=data.get("emotion"),
        direction=data.get("direction"),
    ))


@app.route("/api/thumb-studio/assets/<asset_id>", methods=["DELETE"])
def api_thumb_studio_delete_asset(asset_id):
    return jsonify(tstudio.delete_brand_asset(asset_id))


@app.route("/api/thumb-studio/lock-title", methods=["POST"])
def api_thumb_studio_lock_title():
    """Lock a video title & persist its full Creative Brief onto the Producer card for Thumbnail Studio."""
    data = request.json or {}
    project_id = (data.get("project_id") or "").strip()
    title = (data.get("title") or "").strip()
    if not project_id or not title:
        return jsonify({"error": "project_id and title are required"}), 400
    proj = prod.get_project(project_id)
    if not proj:
        return jsonify({"error": "Project not found"}), 404
    pkg = dict(proj.get("packaging") or {})
    existing_brief = dict(pkg.get("title_brief") or {})
    raw_brief = {
        **existing_brief,
        "locked_title": title,
        "thumbnail_hook": (data.get("thumbnail_hook") if "thumbnail_hook" in data else existing_brief.get("thumbnail_hook", "")),
        "archetype": (data.get("archetype") if "archetype" in data else existing_brief.get("archetype", "")),
        "emotional_driver": (data.get("emotional_driver") if "emotional_driver" in data else existing_brief.get("emotional_driver", "")),
        "open_loop": (data.get("open_loop") if "open_loop" in data else existing_brief.get("open_loop", "")),
        "source": (data.get("source") or existing_brief.get("source") or "packaging_lock"),
    }
    if "hide_ticker_branding" in data:
        raw_brief["hide_ticker_branding"] = bool(data.get("hide_ticker_branding"))
    derived = tstudio.derive_title_brief(
        title=title,
        ticker=proj.get("ticker") or "",
        pkg={**pkg, "title_brief": raw_brief},
        script_text=proj.get("script_text") or "",
    )
    pkg["title_locked"] = True
    pkg["selected_title"] = title
    pkg["title_brief"] = derived
    _producer_update(project_id, packaging_json=json.dumps(pkg), title=title)
    try:
        pipe.update_checklist_item(project_id, "title", done=True, source="manual", label=title[:60], auto_advance=False)
    except Exception:
        pass
    return jsonify({"ok": True, "title_brief": derived, "project": prod.get_project(project_id)})


def _thumb_results(data: dict) -> str:
    """What the AIs hear about clicks for thumbnail ideas, unless he switched it off."""
    if not data.get("from_results"):
        return ""
    try:
        return title_results.thumbs(title_results.clicked(numbers.videos(), str(data.get("ticker") or ""), news.now_et().date()))
    except (OSError, ValueError) as e:
        log.warning("Couldn't read what got clicked: %s", e)
        return ""


@app.route("/api/thumb-studio/concept-race", methods=["POST"])
def api_thumb_studio_concept_race():
    data = request.json or {}
    res = tstudio.start_concept_race(
        project_id=data.get("project_id", ""),
        title=data.get("title", ""),
        ticker=data.get("ticker", ""),
        hook=data.get("hook", ""),
        script_summary=data.get("script_summary", ""),
        competitor_id=data.get("competitor_id", ""),
        contenders=data.get("contenders"),
        auto_render_top_picks=bool(data.get("auto_render_top_picks", True)),
        face_mode=data.get("face_mode", "full_ai"),
        render_engine=data.get("render_engine", "gemini"),
        logo_path=data.get("logo_path", ""),
        title_brief=data.get("title_brief"),
        style_anchor_id=data.get("style_anchor_id", ""),
        openai_tier=data.get("openai_tier", "flare"),
        results=_thumb_results(data),
    )
    return jsonify(res)


@app.route("/api/thumb-studio/concept-races/<race_id>", methods=["GET"])
def api_thumb_studio_get_race(race_id):
    res = tstudio.get_concept_race(race_id)
    return jsonify(res), (404 if res.get("error") else 200)


@app.route("/api/thumb-studio/render", methods=["POST"])
def api_thumb_studio_render():
    data = request.json or {}
    res = tstudio.start_render_job(data)
    return jsonify(res)


@app.route("/api/thumb-studio/render-dual", methods=["POST"])
def api_thumb_studio_render_dual():
    data = request.json or {}
    res = tstudio.start_dual_render_job(data)
    return jsonify(res)


@app.route("/api/thumb-studio/upload-focal", methods=["POST"])
def api_thumb_studio_upload_focal():
    """Upload a real screenshot/photo/quote image for Component 4 (Main Focal Point)."""
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No image uploaded"}), 400
    raw_bytes = f.read()
    fname = f.filename or "focal.png"
    res = tstudio.add_brand_asset(
        kind="foreground",
        image_bytes=raw_bytes,
        filename=fname,
        label=(request.form.get("label") or Path(fname).stem)[:64],
    )
    return jsonify(res)


@app.route("/api/thumb-studio/generate-focal-prop", methods=["POST"])
def api_thumb_studio_generate_focal_prop():
    """Generate an isolated transparent PNG focal prop via Nano Banana 3 + SAM 2.1 for the Live Canvas."""
    data = request.json or {}
    res = tstudio.generate_ai_focal_prop(
        prompt=str(data.get("prompt") or ""),
        label=str(data.get("label") or ""),
        remove_bg=bool(data.get("remove_bg", True)),
    )
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/generations/<gen_id>", methods=["GET", "DELETE"])
def api_thumb_studio_generation(gen_id):
    if request.method == "DELETE":
        return jsonify(tstudio.delete_generation(gen_id))
    res = tstudio.get_generation(gen_id)
    return jsonify(res), (404 if res.get("error") else 200)


@app.route("/api/thumb-studio/generations/upload", methods=["POST"])
def api_thumb_studio_upload_gen():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No image uploaded"}), 400
    res = tstudio.upload_external_generation(
        image_bytes=f.read(),
        filename=f.filename or "thumb.png",
        project_id=request.form.get("project_id", ""),
        overlay_text=request.form.get("overlay_text", ""),
        archetype=request.form.get("archetype", ""),
        palette_id=request.form.get("palette_id", "royal_navy_gold"),
    )
    return jsonify(res)


@app.route("/api/thumb-studio/generations/<gen_id>/star", methods=["POST"])
def api_thumb_studio_star_gen(gen_id):
    data = request.json or {}
    return jsonify(tstudio.toggle_star_generation(gen_id, bool(data.get("starred"))))


@app.route("/api/thumb-studio/generations/<gen_id>/audit", methods=["POST"])
def api_thumb_studio_audit_gen(gen_id):
    data = request.json or {}
    res = tstudio.run_vision_ctr_audit(gen_id, title=data.get("title", ""))
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/generations/<gen_id>/apply", methods=["POST"])
def api_thumb_studio_apply_gen(gen_id):
    data = request.json or {}
    pid = (data.get("project_id") or "").strip()
    if not pid:
        return jsonify({"error": "project_id required"}), 400
    res = tstudio.apply_generation_to_producer(gen_id, pid)
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/chatgpt-bridge", methods=["POST"])
def api_thumb_studio_chatgpt_bridge():
    data = request.json or {}
    return jsonify(tstudio.stage_chatgpt_bridge(data, reveal=bool(data.get("reveal", True))))


@app.route("/api/thumb-studio/export-ab", methods=["POST"])
def api_thumb_studio_export_ab():
    data = request.json or {}
    res = tstudio.export_test_and_compare(
        gen_ids=data.get("gen_ids") or [],
        project_id=data.get("project_id", ""),
        reveal=bool(data.get("reveal", True)),
    )
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/wordmark/<ticker>", methods=["GET"])
def api_thumb_studio_wordmark(ticker):
    res = tstudio.get_ticker_wordmark(ticker)
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/sparkline/<ticker>", methods=["GET"])
def api_thumb_studio_sparkline(ticker):
    rng = request.args.get("range", "6mo")
    return jsonify(tstudio.fetch_ticker_sparkline(ticker, range_str=rng))


@app.route("/api/thumb-studio/remove-bg", methods=["POST"])
def api_thumb_studio_remove_bg():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "No image uploaded"}), 400
    res = tstudio.remove_image_background(
        image_bytes=f.read(),
        filename=f.filename or "cutout.png",
        label=request.form.get("label", ""),
        kind=request.form.get("kind", "foreground"),
        mode=request.form.get("mode", "auto"),
    )
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/direct-save", methods=["POST"])
def api_thumb_studio_direct_save():
    res = tstudio.save_direct_canvas_generation(request.json or {})
    return jsonify(res), (400 if res.get("error") else 200)


@app.route("/api/thumb-studio/render-batch", methods=["POST"])
def api_thumb_studio_render_batch():
    res = tstudio.start_batch_variant_race(request.json or {})
    return jsonify(res), (400 if res.get("error") else 200)


# ---------- Unified Video Pipeline (Kanban Stages, Tags & Dual Upload/Generate Checklist) ----------


_TICKER_LOGO_MISSES: set = set()


@app.route("/api/ticker-logo/<ticker>", methods=["GET"])
def api_ticker_logo(ticker):
    """Serve locally cached company PNG logo (via Parqet) for Studio cards; 404 fast on non-stock tickers."""
    sym = re.sub(r"[^A-Za-z0-9.\-]", "", (ticker or "").strip().upper())
    if not sym or len(sym) > 10 or sym in {"VIDEO", "CRYPTO", "MACRO", "FED", "MARKET", "NEWS", "NEW", "VID"}:
        return ("", 404)
    if sym in _TICKER_LOGO_MISSES:
        return ("", 404)
    # A company he confirmed under its name (Anthropic) also has a ticker (ANT).
    logo_path = mot.fetch_ticker_logo(cc_logos._ALIASES.get(sym, sym))
    if not logo_path or not os.path.isfile(logo_path):
        _TICKER_LOGO_MISSES.add(sym)
        return ("", 404)
    resp = send_file(logo_path, mimetype="image/png")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/api/show-tag/<name>", methods=["GET"])
def api_show_tag(name):
    """A livestream show's title in the lettering of its thumbnail, if there is one on this Mac."""
    path = mot.MOTION_ASSETS_DIR / "show_tags" / f"{name.strip().upper()}.png"
    if not re.fullmatch(r"[A-Za-z0-9 ]{1,40}", name) or not path.is_file():
        return ("", 404)
    resp = send_file(path, mimetype="image/png")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route("/api/pipeline/meta", methods=["GET"])
def api_pipeline_meta():
    """Return canonical Kanban stages & 7-item deliverable checklist specification."""
    pipe.backfill_and_sync_stages()
    return jsonify({
        "ok": True,
        "stages": pipe.STAGES,
        "checklist_spec": pipe.CHECKLIST_SPEC,
    })


@app.route("/api/pipeline/cards", methods=["POST"])
def api_pipeline_create_card():
    """Quick-create a unified Video Card directly onto a Weekly Calendar day or Kanban stage."""
    return jsonify({"ok": True, "project": _create_card(request.json or {})})


def _create_card(data):
    ticker = (data.get("ticker") or "VIDEO").strip().upper()[:18]
    title = (data.get("title") or ticker).strip()
    stage = (data.get("stage") or "idea").strip().lower()
    if stage not in pipe.VALID_STAGES:
        stage = "idea"
    target_date = (data.get("target_date") or "").strip()[:20]
    raw_tags = data.get("tags") if isinstance(data.get("tags"), list) else []
    clean_tags = [str(t).strip()[:32] for t in raw_tags if str(t or "").strip()]
    pitch_text = (data.get("pitch_text") or "").strip()

    cfg = load_config()
    pdf_dark = 1 if cfg.get("producer_pdf_dark", False) else 0
    sponsors = {
        "fiscal": bool(cfg.get("producer_default_fiscal", True)),
        "kalshi": bool(cfg.get("producer_default_kalshi", True)),
        "custom": "",
    }
    pid = uuid.uuid4().hex[:12]
    legacy_st = pipe.stage_to_legacy_status(stage)
    kalshi_ad = 1 if data.get("kalshi_ad") else 0
    with with_db() as conn:
        conn.execute(
            "INSERT INTO producer_projects (id, ticker, title, status, stage, tags_json, target_date, "
            "pitch_text, busy, status_message, pdf_dark, sponsors_json, kalshi_ad) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 'Created in Studio', ?, ?, ?)",
            (pid, ticker, title, legacy_st, stage, json.dumps(clean_tags), target_date, pitch_text, pdf_dark, json.dumps(sponsors), kalshi_ad),
        )
        conn.commit()
    return prod.get_project(pid)


@app.route("/api/pipeline/projects/<project_id>", methods=["PUT"])
def api_pipeline_update_project(project_id):
    """Update Kanban stage, tags, target_date, or title on a Producer project (syncing Rough Cut & Planner)."""
    data = request.json or {}
    proj = prod.get_project(project_id)
    if not proj:
        return jsonify({"error": "Project not found"}), 404

    if "stage" in data and (data.get("stage") or "").strip():
        try:
            pipe.sync_stage_everywhere(str(data["stage"]), project_id=project_id)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    fields = {}
    if "tags" in data and isinstance(data["tags"], list):
        clean_tags = []
        for t in data["tags"]:
            s = str(t or "").strip()[:32]
            if s and s not in clean_tags:
                clean_tags.append(s)
        fields["tags_json"] = json.dumps(clean_tags)
    if "target_date" in data:
        fields["target_date"] = str(data.get("target_date") or "").strip()[:20]
        fields["auto_publish_paused_on"] = ""
    if "stage" in data and (data.get("stage") or "").strip():
        new_st = str(data["stage"]).strip().lower()
        eff_td = fields.get("target_date", proj.get("target_date") or "").strip()[:10]
        today_iso = __import__("datetime").date.today().isoformat()
        if new_st == "scheduled" and eff_td and eff_td <= today_iso:
            # Respect explicit manual override to keep a due/past card in Scheduled for today
            fields["auto_publish_paused_on"] = today_iso
        else:
            fields["auto_publish_paused_on"] = ""
    if "title" in data and (data.get("title") or "").strip():
        fields["title"] = str(data["title"]).strip()
    if "ticker" in data and (data.get("ticker") or "").strip():
        fields["ticker"] = str(data["ticker"]).strip().upper()[:18]
    if "pitch_text" in data:
        fields["pitch_text"] = str(data.get("pitch_text") or "").strip()
    if "kalshi_ad" in data:
        fields["kalshi_ad"] = 1 if data.get("kalshi_ad") else 0

    if fields:
        _producer_update(project_id, **fields)
        if "tags_json" in fields and proj.get("roughcut_job_id"):
            _roughcut_update(proj["roughcut_job_id"], tags_json=fields["tags_json"])
        if any(k in fields for k in ("target_date", "ticker", "title", "pitch_text")):
            with with_db() as conn:
                if "target_date" in fields:
                    if fields["target_date"]:
                        conn.execute("UPDATE planner_slots SET day_iso = ? WHERE producer_project_id = ?", (fields["target_date"], project_id))
                    else:
                        conn.execute("DELETE FROM planner_slots WHERE producer_project_id = ?", (project_id,))
                slot_updates = {}
                if "ticker" in fields:
                    slot_updates["ticker"] = fields["ticker"]
                if "title" in fields:
                    slot_updates["title"] = fields["title"]
                if "pitch_text" in fields:
                    slot_updates["notes"] = fields["pitch_text"]
                if slot_updates:
                    cols = ", ".join(f"{k} = ?" for k in slot_updates.keys())
                    conn.execute(
                        f"UPDATE planner_slots SET {cols} WHERE producer_project_id = ?",
                        list(slot_updates.values()) + [project_id],
                    )
                conn.commit()

    return jsonify({"ok": True, "project": prod.get_project(project_id)})


@app.route("/api/pipeline/projects/<project_id>/checklist", methods=["POST"])
def api_pipeline_update_checklist(project_id):
    """Toggle/update a checklist deliverable and automatically advance Kanban stage when completed."""
    data = request.json or {}
    key = (data.get("key") or "").strip()
    done = data.get("done")
    source = (data.get("source") or "manual").strip()
    path_or_url = (data.get("path_or_url") or "").strip()
    label = (data.get("label") or "").strip()
    auto_advance = bool(data.get("auto_advance", True))
    try:
        res = pipe.update_checklist_item(
            project_id,
            key,
            done=bool(done) if done is not None else None,
            source=source,
            path_or_url=path_or_url,
            label=label,
            auto_advance=auto_advance,
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True, **res, "project": prod.get_project(project_id)})


@app.route("/api/pipeline/projects/<project_id>/attach", methods=["POST"])
def api_pipeline_attach_deliverable(project_id):
    """Upload/link an external file, Phase 3 folder, or URL to any stage deliverable (with auto-advance)."""
    data = request.json or {}
    key = (data.get("key") or "").strip()
    if key not in pipe.CHECKLIST_BY_KEY:
        return jsonify({"error": f"Unknown deliverable: {key}"}), 400

    proj = prod.get_project(project_id)
    if not proj:
        return jsonify({"error": "Project not found"}), 404

    path_or_url = (data.get("path_or_url") or "").strip()
    pick_native = bool(data.get("pick", False))
    spec = pipe.CHECKLIST_BY_KEY[key]

    if pick_native and not path_or_url:
        win = webview.windows[0] if webview.windows else None
        if not win:
            return jsonify({"error": "Native file picker unavailable"}), 400
        try:
            if spec["accept"] == "folder":
                chosen = win.create_file_dialog(webview.FOLDER_DIALOG, allow_multiple=False)
            elif spec["accept"] == "video":
                chosen = win.create_file_dialog(
                    webview.OPEN_DIALOG, allow_multiple=False,
                    file_types=("Video files (*.mp4;*.mov;*.mkv;*.m4v)", "All files (*.*)"),
                )
            elif spec["accept"] == "image":
                chosen = win.create_file_dialog(
                    webview.OPEN_DIALOG, allow_multiple=False,
                    file_types=("Images (*.png;*.jpg;*.jpeg;*.webp)", "All files (*.*)"),
                )
            else:
                chosen = win.create_file_dialog(
                    webview.OPEN_DIALOG, allow_multiple=False,
                    file_types=("Documents (*.txt;*.md;*.pdf;*.docx;*.srt)", "All files (*.*)"),
                )
        except Exception as e:
            return jsonify({"error": f"File picker failed: {e}"}), 500
        if not chosen:
            return jsonify({"ok": True, "cancelled": True})
        path_or_url = str(chosen[0])

    if not path_or_url:
        return jsonify({"error": "Provide a file path, folder path, or URL"}), 400

    is_url = path_or_url.lower().startswith(("http://", "https://"))
    label = path_or_url if is_url else Path(path_or_url).name
    extra_msg = ""

    # Smart artifact ingestion depending on deliverable type!
    if not is_url:
        if key == "script" and os.path.isfile(path_or_url):
            extracted = pipe.extract_text_from_uploaded_doc(path_or_url)
            upd_fields = {"script_path": path_or_url}
            if path_or_url.lower().endswith(".pdf"):
                upd_fields["pdf_path"] = path_or_url
            if extracted:
                stats = prod.compute_script_stats(extracted)
                upd_fields["script_text"] = extracted
                upd_fields["script_stats_json"] = json.dumps(stats)
                extra_msg = f"Imported {stats.get('word_count', 0)} words from {label}"
            else:
                extra_msg = f"Attached script {label}"
            _producer_update(project_id, **upd_fields)
        elif key == "research" and os.path.isfile(path_or_url):
            extracted = pipe.extract_text_from_uploaded_doc(path_or_url)
            if extracted and not (proj.get("pitch_text") or "").strip():
                _producer_update(project_id, pitch_text=extracted[:8000])
                extra_msg = f"Attached notes from {label}"
        elif key == "visuals" and os.path.isdir(path_or_url):
            summary = pipe.scan_phase3_folder_summary(path_or_url)
            upd_fields = {
                "folder_path": path_or_url,
                "visuals_status": "ready",
                "visuals_summary_json": json.dumps({
                    "rendered_count": summary.get("asset_count", 0),
                    "external_folder": path_or_url,
                    "has_visual_map": summary.get("has_visual_map", False),
                }),
            }
            # Auto-pull Script PDF or Script doc from Phase 3 folder if user didn't upload one separately!
            found_pdf = summary.get("script_pdf_path") or ""
            found_doc = summary.get("script_doc_path") or ""
            pulled_note = ""
            if found_pdf and not (proj.get("pdf_path") or "").strip():
                upd_fields["pdf_path"] = found_pdf
                pulled_note = f" + pulled {Path(found_pdf).name}"
            if found_doc and not (proj.get("script_text") or "").strip():
                extracted = pipe.extract_text_from_uploaded_doc(found_doc)
                if extracted:
                    stats = prod.compute_script_stats(extracted)
                    upd_fields["script_path"] = found_doc
                    upd_fields["script_text"] = extracted
                    upd_fields["script_stats_json"] = json.dumps(stats)
                    if not pulled_note:
                        pulled_note = f" + pulled {Path(found_doc).name}"
            _producer_update(project_id, **upd_fields)
            # Also populate checklist['script'] label if we discovered a script file inside the Phase 3 folder
            disc_ref = found_pdf or found_doc
            if disc_ref and not ((proj.get("checklist") or {}).get("script") or {}).get("path_or_url"):
                pipe.update_checklist_item(
                    project_id,
                    "script",
                    done=True,
                    source="upload",
                    path_or_url=disc_ref,
                    label=Path(disc_ref).name,
                    auto_advance=False,
                    cascade_prior=True,
                )
            label = f"{summary.get('folder_name', label)} ({summary.get('asset_count', 0)} assets)"
            extra_msg = f"Linked Phase 3 folder ({summary.get('asset_count', 0)} assets){pulled_note}"
        elif key == "thumbnail_desc" and os.path.isfile(path_or_url):
            _producer_update(project_id, thumbnail_path=path_or_url)
            extra_msg = f"Linked thumbnail {label}"

    stage_only = bool(data.get("stage_only", False)) and key == "raw_video"
    res = pipe.update_checklist_item(
        project_id,
        key,
        done=(False if stage_only else True),
        source=("staged" if stage_only else ("link" if is_url else "upload")),
        path_or_url=path_or_url,
        label=label,
        auto_advance=(False if stage_only else True),
        cascade_prior=(False if stage_only else True),
    )
    return jsonify({
        "ok": True,
        "path_or_url": path_or_url,
        "label": label,
        "message": extra_msg or (f"Staged {label} — click Analyze & Build Rough Cut when ready" if stage_only else f"Attached {label}"),
        **res,
        "project": _hydrate_project_roughcut(prod.get_project(project_id)),
    })


@app.route("/api/roughcut/jobs/<job_id>/stage", methods=["PUT"])
def api_roughcut_update_stage(job_id):
    """Update editorial stage (editing / packaging / published / archived) on a Rough Cut job & synced project."""
    data = request.json or {}
    stage = (data.get("stage") or "").strip().lower()
    if stage not in pipe.VALID_STAGES:
        return jsonify({"error": f"Invalid stage: {stage}"}), 400
    res = pipe.sync_stage_everywhere(stage, roughcut_id=job_id)
    return jsonify({"ok": True, **res})


@app.route("/api/pipeline/promote-roughcut/<job_id>", methods=["POST"])
def api_pipeline_promote_roughcut(job_id):
    """Promote a standalone Rough Cut recording into a full Producer Kanban card (or return existing linked card)."""
    with with_db() as conn:
        existing = row_to_dict(
            conn.execute("SELECT id FROM producer_projects WHERE roughcut_job_id = ? LIMIT 1", (job_id,)).fetchone()
        )
        if existing:
            return jsonify({"ok": True, "project": prod.get_project(existing["id"]), "existing": True})
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    if not job:
        return jsonify({"error": "Rough Cut job not found"}), 404

    brief = tlab.extract_roughcut_video_brief(job)
    pid = uuid.uuid4().hex[:12]
    rc_stage = (job.get("stage") or "").strip().lower()
    if rc_stage not in pipe.VALID_STAGES:
        rc_stage = "packaging" if (job.get("fcpxml_path") or "").strip() else "editing"
    legacy_status = pipe.stage_to_legacy_status(rc_stage)
    script_txt = (job.get("script_text") or "").strip()
    stats = prod.compute_script_stats(script_txt) if script_txt else {}
    with with_db() as conn:
        conn.execute(
            "INSERT INTO producer_projects (id, ticker, title, status, stage, busy, status_message, "
            "script_text, script_stats_json, roughcut_job_id, folder_path) "
            "VALUES (?, ?, ?, ?, ?, 0, 'Linked from Rough Cut', ?, ?, ?, ?)",
            (
                pid, brief["ticker"][:18], brief["topic"][:140] or brief["filename"],
                legacy_status, rc_stage, script_txt, json.dumps(stats), job_id,
                (job.get("package_dir") or "").strip(),
            ),
        )
        conn.commit()
    return jsonify({"ok": True, "project": prod.get_project(pid), "existing": False})


# ---------- Shorts Studio & Vertical Pipeline API ----------


@app.route("/api/shorts/status", methods=["GET"])
def api_shorts_status():
    """Return local vertical render capabilities (RVM matting, MediaPipe, Remotion 9:16, WhisperX, DeepFilterNet3)."""
    st = short_video.get_short_video_status()
    return jsonify({"ok": True, **st, "director_version": load_config().get("motion_director_version") or "v1"})


@app.route("/api/shorts/sources", methods=["GET"])
def api_shorts_sources():
    """Return all ready sources for the Shorts Source Library: Livestream Clips, Rough Cuts, Producer Projects & Cover Assets."""
    from datetime import datetime, timezone

    def _parse_ts(raw_str: str, fallback_path: str = "") -> tuple[int, str]:
        s = (raw_str or "").strip()
        if s:
            try:
                if "T" in s:
                    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
                else:
                    dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                local_dt = dt.astimezone()
                return int(dt.timestamp()), local_dt.strftime("%Y-%m-%d")
            except Exception:
                pass
        if fallback_path and os.path.isfile(fallback_path):
            try:
                mt = int(os.path.getmtime(fallback_path))
                return mt, datetime.fromtimestamp(mt).strftime("%Y-%m-%d")
            except OSError:
                pass
        return 0, ""

    with with_db() as conn:
        # Count existing Shorts per (source_kind, source_id)
        cnt_rows = rows_to_list(
            conn.execute(
                "SELECT source_kind, source_id, COUNT(*) AS cnt FROM short_jobs "
                "WHERE COALESCE(lifecycle_stage, '') NOT IN ('idea', 'passed') GROUP BY source_kind, source_id"
            ).fetchall()
        )
        short_counts = {(r["source_kind"], r["source_id"]): int(r["cnt"] or 0) for r in cnt_rows}

        # 1. Livestream Clips Library (all exported or raw clips across shows, most recent first by show/clip date)
        clip_rows = rows_to_list(
            conn.execute(
                "SELECT c.id, c.session_id, c.note, c.start_seconds, c.end_seconds, c.final_start, c.final_end, "
                "c.status, c.export_file, c.raw_file, c.transcript_json, c.posted, c.rejected, c.created_at, "
                "s.video_title AS show_title, s.youtube_url AS show_url, s.created_at AS sess_created_at, "
                "sh.started_at AS show_started_at "
                "FROM clips c "
                "LEFT JOIN sessions s ON c.session_id = s.id "
                "LEFT JOIN shows sh ON sh.generated_session_id = s.id "
                "WHERE (c.export_file != '' OR c.raw_file != '') AND COALESCE(c.rejected, 0) = 0 "
                "ORDER BY COALESCE(sh.started_at, s.created_at, c.created_at) DESC, c.start_seconds ASC LIMIT 300"
            ).fetchall()
        )
        clips_lib = []
        for c in clip_rows:
            fp = (c.get("export_file") or c.get("raw_file") or "").strip()
            exists = bool(fp and os.path.isfile(fp))
            s0 = c.get("final_start") if c.get("final_start") is not None else (c.get("start_seconds") or 0)
            s1 = c.get("final_end") if c.get("final_end") is not None else (c.get("end_seconds") or 0)
            dur = max(0, int(round(float(s1) - float(s0)))) if s1 and s1 > s0 else 0
            raw_dt = c.get("show_started_at") or c.get("sess_created_at") or c.get("created_at") or ""
            rec_ts, rec_date = _parse_ts(raw_dt, fp)
            clips_lib.append({
                "id": c["id"],
                "session_id": c["session_id"],
                "show_title": (c.get("show_title") or "Livestream Session").strip(),
                "note": (c.get("note") or Path(fp).stem if fp else "Untitled Clip").strip(),
                "duration_sec": dur,
                "status": c.get("status") or "",
                "file_path": fp,
                "file_exists": exists,
                "has_export": bool(c.get("export_file") and os.path.isfile(c["export_file"])),
                "has_transcript": bool((c.get("transcript_json") or "").strip()),
                "posted": bool(c.get("posted")),
                "shorts_count": short_counts.get(("clip", c["id"]), 0),
                "created_at": c.get("created_at") or "",
                "recorded_at": raw_dt,
                "recorded_ts": rec_ts,
                "recorded_date": rec_date,
                "start_seconds": int(s0 or 0),
            })
        clips_lib.sort(key=lambda x: (-x["recorded_ts"], x["start_seconds"]))

        # 2. Studio Long-Form Rough Cuts (analyzed jobs ready for zero-retranscription Shorts mining, most recent first)
        rc_rows = rows_to_list(
            conn.execute(
                "SELECT r.id, r.video_filename, r.video_path, r.cfr_path, r.status, r.created_at, r.updated_at, "
                "r.video_info_json, p.id AS project_id, p.ticker AS proj_ticker, p.title AS proj_title "
                "FROM roughcut_jobs r "
                "LEFT JOIN producer_projects p ON p.roughcut_job_id = r.id "
                "WHERE COALESCE(r.analysis_json, '') != '' "
                "ORDER BY r.created_at DESC LIMIT 100"
            ).fetchall()
        )
        roughcuts_lib = []
        for r in rc_rows:
            fp = (r.get("cfr_path") or r.get("video_path") or "").strip()
            vinfo = {}
            try:
                vinfo = json.loads(r.get("video_info_json") or "{}")
            except Exception:
                pass
            raw_dt = r.get("created_at") or r.get("updated_at") or ""
            rec_ts, rec_date = _parse_ts(raw_dt, fp)
            roughcuts_lib.append({
                "id": r["id"],
                "project_id": r.get("project_id") or "",
                "ticker": (r.get("proj_ticker") or "").strip().upper(),
                "title": (r.get("proj_title") or r.get("video_filename") or Path(fp).stem if fp else r["id"]).strip(),
                "video_filename": r.get("video_filename") or (Path(fp).name if fp else ""),
                "file_exists": bool(fp and os.path.isfile(fp)),
                "duration_sec": int(round(float(vinfo.get("duration") or 0))),
                "status": r.get("status") or "",
                "shorts_count": short_counts.get(("roughcut", r["id"]), 0),
                "created_at": r.get("created_at") or "",
                "recorded_at": raw_dt,
                "recorded_ts": rec_ts,
                "recorded_date": rec_date,
            })
        roughcuts_lib.sort(key=lambda x: -x["recorded_ts"])

        # 3. Producer projects (for Companion Short linking + script lookup)
        proj_rows = rows_to_list(
            conn.execute(
                "SELECT id, ticker, title, folder_path, stage, status, created_at "
                "FROM producer_projects ORDER BY updated_at DESC LIMIT 60"
            ).fetchall()
        )
        projects_lib = []
        for p in proj_rows:
            folder = Path(p.get("folder_path") or "")
            has_comp = bool(folder.is_dir() and list((folder / "02_Script").glob("*_Companion_Short.json")))
            projects_lib.append({
                "id": p["id"],
                "ticker": (p.get("ticker") or "").strip().upper(),
                "title": (p.get("title") or p.get("ticker") or "Untitled Project").strip(),
                "stage": p.get("stage") or p.get("status") or "",
                "has_companion_short": has_comp,
                "shorts_count": short_counts.get(("companion", p["id"]), 0),
            })

        # 4. Brand Kit headshots for 9:16 Cover Studio
        hs_rows = rows_to_list(
            conn.execute(
                "SELECT id, label, emotion, image_path FROM thumb_assets WHERE kind = 'headshot' ORDER BY created_at DESC"
            ).fetchall()
        )
        headshots = [
            {"id": h["id"], "label": h["label"], "emotion": h.get("emotion") or ""}
            for h in hs_rows
            if h.get("image_path") and os.path.isfile(h["image_path"])
        ]

    return jsonify({
        "ok": True,
        "clips": clips_lib,
        "roughcuts": roughcuts_lib,
        "projects": projects_lib,
        "headshots": headshots,
        "palettes": [{"id": p["id"], "name": p["name"], "accent": p["accent"], "bg_center": p["bg_center"]} for p in tstudio.BRAND_PALETTES],
    })


@app.route("/api/shorts/jobs", methods=["GET", "POST"])
def api_shorts_jobs():
    """List Short jobs or create a new Companion / custom Vertical Short job."""
    if request.method == "GET":
        source_kind = (request.args.get("source_kind") or "").strip()
        source_id = (request.args.get("source_id") or "").strip()
        project_id = (request.args.get("project_id") or "").strip()
        lifecycle_stage = (request.args.get("lifecycle_stage") or "").strip()
        limit = int(request.args.get("limit") or 80)
        jobs = shorts_eng.list_short_jobs(
            source_kind=source_kind,
            source_id=source_id,
            project_id=project_id,
            lifecycle_stage=lifecycle_stage,
            limit=limit,
        )
        for job in jobs:
            job["source"] = short_source.of(job)
        return jsonify({"ok": True, "jobs": jobs, "older_posted": shorts_eng.posted_not_listed([j["id"] for j in jobs])})

    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or data.get("source_kind") or "companion").strip().lower()
    try:
        if mode == "companion" and data.get("video_path"):
            job = shorts_eng.create_companion_short_job(
                video_path=resolve_user_path(data["video_path"]),
                project_id=str(data.get("project_id") or ""),
                ticker=str(data.get("ticker") or ""),
                title=str(data.get("title") or ""),
                layout=str(data.get("layout") or "presenter_cutout"),
                matting_mode=str(data.get("matting_mode") or "rvm"),
                segments=data.get("segments"),
                beats=data.get("beats"),
                banner=data.get("banner"),
            )
        else:
            job = shorts_eng.create_short_job(
                source_kind=mode,
                source_id=str(data.get("source_id") or ""),
                project_id=str(data.get("project_id") or ""),
                ticker=str(data.get("ticker") or ""),
                title=str(data.get("title") or "Untitled Short"),
                layout=str(data.get("layout") or "presenter_cutout"),
                matting_mode=str(data.get("matting_mode") or "rvm"),
                spec=data.get("spec") or {},
                packaging=data.get("packaging") or {},
            )
        return jsonify({"ok": True, "job": job})
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>", methods=["GET", "PUT", "DELETE"])
def api_shorts_job_detail(short_id):
    """Inspect, update (layout, matting, beats, segments, packaging, posted flags), or delete a Short job."""
    if request.method == "GET":
        job = shorts_eng.get_short_job(short_id)
        if not job:
            return jsonify({"error": "Short job not found"}), 404
        return jsonify({"ok": True, "job": job, "names": shorts_eng.names_to_check(job)})

    if request.method == "DELETE":
        if not shorts_eng.delete_short_job(short_id):
            return jsonify({"error": "Short job not found"}), 404
        return jsonify({"ok": True})

    data = request.get_json(silent=True) or {}
    allowed = {
        "title", "ticker", "layout", "matting_mode", "spec", "packaging",
        "posted_yt", "posted_ig", "posted_tt", "posted_x", "lifecycle_stage", "posted_at", "status", "status_message",
    }
    fields = {k: v for k, v in data.items() if k in allowed}
    typed_ids = [str(i) for i in data.get("typed_ids") or []]
    if fields.get("lifecycle_stage") == "rejected":
        return jsonify({"error": "Use Reject for that."}), 400
    if fields.get("posted_at"):
        from datetime import datetime
        try:
            datetime.strptime(str(fields["posted_at"]), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return jsonify({"error": "That isn't a day."}), 400
    if "layout" in fields and fields["layout"] not in short_video.VALID_SHORT_LAYOUTS:
        return jsonify({"error": f"Invalid layout: {fields['layout']}"}), 400
    if "spec" in fields and not isinstance(fields["spec"], dict):
        return jsonify({"error": "spec must be an object"}), 400
    if isinstance(fields.get("packaging"), dict):  # the post for X has its own route, and this screen may hold an older one
        sent = {k: v for k, v in fields.pop("packaging").items() if k != "x_post"}
        shorts_eng.merge_packaging(short_id, {**sent, "texts_edited": True})
    ticks = ("posted_yt", "posted_ig", "posted_tt")  # X is on its own: posting there doesn't make the Short posted
    if any(k in fields for k in ticks) and "lifecycle_stage" not in fields:  # one tick is posted, no ticks is only approved
        now = shorts_eng.get_short_job(short_id) or {}
        if any(fields.get(k, now.get(k)) for k in ticks):
            if now.get("lifecycle_stage") in ("active", "scheduled"):
                fields["lifecycle_stage"] = "posted"
        elif now.get("lifecycle_stage") == "posted":
            fields["lifecycle_stage"] = "scheduled"
    if fields.get("lifecycle_stage") == "posted":  # posting settles it: the version he posted is the one he keeps
        short_cleanup.choose(short_id, "new", _trash_file)
    if "spec" in fields:
        updated = shorts_eng.patch_short_job_spec(short_id, fields.pop("spec"), typed_ids=typed_ids, **fields)
    else:
        updated = shorts_eng.update_short_job(short_id, **fields)
    if not updated:
        return jsonify({"error": "Short job not found"}), 404
    if "lifecycle_stage" in fields:
        short_rejects.forget(short_id)
    return jsonify({"ok": True, "job": updated})


@app.route("/api/shorts/published", methods=["GET", "POST"])
def api_shorts_published():
    """Shorts made because a video was published: what is being looked for and what didn't work.
    POST {"on"} switches it, {"again": card} tries once more, {"close": card} takes a line away."""
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        if "on" in data:
            publish_shorts.set_on(bool(data["on"]))
        if data.get("again") and not publish_shorts.again(str(data["again"])):
            return jsonify({"error": "It's already being looked at."}), 409
        if data.get("close"):
            publish_shorts.close(str(data["close"]))
    return jsonify({"ok": True, **publish_shorts.view(autocut.someone_live())})


@app.route("/api/shorts/rejected", methods=["GET", "POST"])
def api_shorts_rejected():
    """Why each one was rejected and how many he approves lately. POST {"on"} switches the move after three days."""
    if request.method == "POST":
        short_rejects.set_on(bool((request.get_json(silent=True) or {}).get("on")))
    return jsonify({"ok": True, **short_rejects.view()})


@app.route("/api/shorts/jobs/<short_id>/reject", methods=["POST"])
def api_shorts_reject(short_id):
    """He turns a Short down, with {"reasons", "note"}, or says why for one that is there already. {"undo": true} brings it back."""
    data = request.get_json(silent=True) or {}
    try:
        job = short_rejects.bring_back(short_id) if data.get("undo") else short_rejects.reject(short_id, [str(r) for r in data.get("reasons") or []], str(data.get("note") or ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    if not job:
        return jsonify({"error": "That Short isn't there any more."}), 404
    return jsonify({"ok": True, "job": job, **{k: v for k, v in short_rejects.view().items() if k != "reasons"}})


@app.route("/api/shorts/jobs/<short_id>/yes", methods=["POST"])
def api_shorts_yes(short_id):
    """He approves the finished video: a copy goes to Downloads and its texts get written."""
    try:
        job = short_post.approve(short_id)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    return jsonify({"ok": True, "job": job})


@app.route("/api/shorts/jobs/<short_id>/texts", methods=["POST"])
def api_shorts_texts(short_id):
    """Write whatever is still missing of its titles, captions and post for X."""
    short_post.start(short_id)
    job = shorts_eng.get_short_job(short_id)
    return jsonify({"ok": True, "job": job}) if job else (jsonify({"error": "Short job not found"}), 404)


@app.route("/api/shorts/jobs/<short_id>/x-post", methods=["PUT", "POST"])
def api_shorts_x_post(short_id):
    """PUT keeps the words he typed. POST has one of the two posts written again, with what he wants changed."""
    data = request.get_json(silent=True) or {}
    side = str(data.get("side") or "")
    if side not in short_post.SIDES:
        return jsonify({"error": "Unknown post"}), 400
    if request.method == "PUT":
        job = short_post.edit_x(short_id, side, str(data.get("text") or ""))
        return jsonify({"ok": True, "job": job}) if job else (jsonify({"error": "Short job not found"}), 404)

    def write(_tid):
        try:
            return {"ok": True, "job": short_post.write_x(short_id, side, str(data.get("note") or ""))}
        except live_shorts.PlanAway:
            raise RuntimeError("Your Claude plan can't be used right now. Try again later.") from None
    return _start_bg_task("short_x_post", "Writing it again", write)


@app.route("/api/shorts/jobs/<short_id>/approve", methods=["POST"])
def api_shorts_approve(short_id):
    """Tevis keeps a held graphic as written."""
    data = request.get_json(silent=True) or {}
    try:
        job = shorts_eng.approve_short_claims(
            short_id, str(data.get("item_id") or ""), data.get("keys") or [],
        )
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    return jsonify({"ok": True, "job": job})


@app.route("/api/shorts/jobs/<short_id>/name", methods=["POST"])
def api_shorts_name(short_id):
    """Tevis settles a name that looked misspelled: {"word", "right"}. The same word twice means it's right."""
    data = request.get_json(silent=True) or {}
    try:
        job = shorts_eng.answer_name(short_id, str(data.get("word") or ""), str(data.get("right") or ""))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    return jsonify({"ok": True, "job": job, "names": shorts_eng.names_to_check(job)})


@app.route("/api/shorts/cleanup", methods=["GET", "POST"])
def api_shorts_cleanup():
    """GET what a clean-up would change (or ?progress=1 for how it's going). POST the list he approved, or {"stop": true}."""
    if request.method == "GET":
        body = {"ok": True, "run": short_cleanup.progress(), "waiting": short_cleanup.waiting()}
        if not request.args.get("progress"):
            body["shorts"] = [] if body["run"]["running"] else short_cleanup.candidates()
        return jsonify(body)
    data = request.get_json(silent=True) or {}
    if data.get("stop"):
        short_cleanup.stop()
        return jsonify({"ok": True, "run": short_cleanup.progress()})
    shorts = [s for s in data.get("shorts") or [] if isinstance(s, dict) and s.get("id")]
    if not shorts or any(c not in short_cleanup.CHOICES for s in shorts for c in (s.get("choices") or {}).values()):
        return jsonify({"error": "Pick at least one Short."}), 400
    if not short_cleanup.start(shorts):
        return jsonify({"error": "A clean-up is already running."}), 409
    return jsonify({"ok": True, "run": short_cleanup.progress()})


@app.route("/api/shorts/jobs/<short_id>/version", methods=["GET", "POST"])
def api_shorts_version(short_id):
    """The video from before a clean-up: watch it (GET), or keep the "new" or "old" one (POST)."""
    if request.method == "GET":
        was = short_cleanup.previous(short_id)
        path = (was or {}).get("output_mp4_path") or ""
        if not os.path.isfile(path):
            return jsonify({"error": "That version is gone"}), 404
        return send_file(path, mimetype="video/mp4", conditional=True)
    version = (request.get_json(silent=True) or {}).get("keep")
    if version not in ("new", "old"):
        return jsonify({"error": "Pick the new or the old version."}), 400
    job = shorts_eng.get_short_job(short_id)
    if job and job["status"] == "rendering":
        return jsonify({"error": "This Short is being made. Try again when it's done."}), 409
    was = short_cleanup.choose(short_id, version, _trash_file)
    if not was:
        return jsonify({"error": "You already picked a version."}), 404
    return jsonify({"ok": True, "job": shorts_eng.get_short_job(short_id), "edited": bool(was.get("edited"))})


@app.route("/api/shorts/ideas", methods=["GET"])
def api_shorts_ideas():
    """Ideas waiting for a yes or no; ?stage=passed lists the ones he said no to, ?count=1 only counts."""
    if request.args.get("count"):
        return jsonify({"ok": True, "waiting": short_ideas.waiting()})
    stage = "passed" if request.args.get("stage") == "passed" else "idea"
    return jsonify({"ok": True, "ideas": short_ideas.listing(stage), "reasons": short_ideas.REASONS})


@app.route("/api/shorts/ideas/<short_id>", methods=["POST"])
def api_shorts_idea_answer(short_id):
    data = request.get_json(silent=True) or {}
    choice = data.get("answer")
    if choice == "undo":
        ok, task_id = short_ideas.undo_no(short_id), ""
    elif choice in ("yes", "no"):
        try:
            ok = short_ideas.answer(short_id, choice == "yes", reason=str(data.get("reason") or ""), note=str(data.get("note") or ""))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        task_id = short_ideas.make(short_id) if ok and choice == "yes" else ""
    else:
        return jsonify({"error": "answer must be yes, no or undo"}), 400
    if not ok:
        return jsonify({"error": "That idea was already answered or deleted."}), 409
    return jsonify({"ok": True, "task_id": task_id, "waiting": short_ideas.waiting()})


def _parse_short_mine_count(raw_val) -> int:
    """Return 0 for script-driven Auto mode (default), or clamped 1..12 when an explicit cap is supplied."""
    if raw_val is None or raw_val == "" or str(raw_val).strip().lower() == "auto":
        return 0
    try:
        n = int(raw_val)
        return 0 if n <= 0 else max(1, min(12, n))
    except (TypeError, ValueError):
        return 0


@app.route("/api/shorts/mine/roughcut/<job_id>", methods=["POST"])
def api_shorts_mine_roughcut(job_id):
    """Dynamically mine standalone vertical Shorts from an analyzed Studio Rough Cut job."""
    data = request.get_json(silent=True) or {}
    count = _parse_short_mine_count(data.get("count"))
    use_llm = bool(data.get("use_llm", True))
    if bool(data.get("async", False)):
        return jsonify(shorts_eng.start_mine_shorts_task("roughcut", job_id, count=count, use_llm=use_llm))
    try:
        res = shorts_eng.mine_shorts_from_roughcut(job_id, count=count, use_llm=use_llm)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("Short mine from roughcut %s failed: %s", job_id, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/mine/clip/<clip_id>", methods=["POST"])
def api_shorts_mine_clip(clip_id):
    """Dynamically mine standalone vertical Shorts from a Livestream Clip (WhisperX 20ms + active-speaker + DeepFilterNet3)."""
    data = request.get_json(silent=True) or {}
    count = _parse_short_mine_count(data.get("count"))
    use_llm = bool(data.get("use_llm", True))
    if bool(data.get("async", False)):
        return jsonify(shorts_eng.start_mine_shorts_task("clip", clip_id, count=count, use_llm=use_llm))
    try:
        res = shorts_eng.mine_shorts_from_clip(clip_id, count=count, use_llm=use_llm)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("Short mine from clip %s failed: %s", clip_id, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/mine-tasks/<task_id>", methods=["GET"])
def api_shorts_mine_task_status(task_id):
    """Poll status of an async background Short-mining or AI-Director task (immune to WKWebView 60s HTTP timeout)."""
    t = shorts_eng.get_mine_shorts_task(task_id)
    if not t:
        return jsonify({"error": "Mine task not found"}), 404
    return jsonify({"ok": True, **t})


_SHORT_PREVIEW_REGISTRY = {}
_SHORT_PREVIEW_LOCK = threading.Lock()


def _build_upload_filmstrip(vp: Path, duration: float) -> str:
    """Generate a lightweight 12-frame horizontal JPEG filmstrip for the OpusClip scrubber."""
    try:
        fs_dir = shorts_eng.SHORTS_CACHE_DIR / "filmstrips"
        fs_dir.mkdir(parents=True, exist_ok=True)
        st = vp.stat()
        key = f"{vp.name}|{st.st_size}|{int(st.st_mtime)}"
        import hashlib
        sig = hashlib.md5(key.encode("utf-8")).hexdigest()[:12]
        out_jpg = fs_dir / f"strip_{sig}.jpg"
        if out_jpg.is_file() and out_jpg.stat().st_size > 1000:
            return str(out_jpg)
        dur = max(1.0, float(duration or 1.0))
        fps_expr = max(0.02, 12.0 / dur)
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(vp),
            "-vf", f"fps={fps_expr:.4f},scale=120:-1,tile=12x1",
            "-frames:v", "1", "-q:v", "6",
            str(out_jpg),
        ]
        subprocess.run(cmd, capture_output=True, timeout=18, check=False)
        if out_jpg.is_file() and out_jpg.stat().st_size > 500:
            return str(out_jpg)
    except Exception as exc:
        log.debug("Filmstrip generation skipped for %s: %s", vp, exc)
    return ""


@app.route("/api/shorts/probe-upload", methods=["POST"])
def api_shorts_probe_upload():
    """Probe a local video path or uploaded video file for the Create Short workbench (9:16 preview + filmstrip)."""
    vp_str = ""
    if request.files and "file" in request.files:
        f = request.files["file"]
        orig = Path(f.filename or "upload.mp4").name
        ext = Path(orig).suffix.lower()
        if ext not in SUPPORTED_VIDEO_EXTS:
            return jsonify({"error": f"Unsupported video format ({ext}). Use .mp4, .mov, or .mkv."}), 400
        up_dir = shorts_eng.SHORTS_CACHE_DIR / "uploads"
        up_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(orig).stem)[:64] or "clip"
        dest = up_dir / f"{uuid.uuid4().hex[:8]}_{safe_stem}{ext}"
        f.save(str(dest))
        vp_str = str(dest.resolve())
    else:
        data = request.get_json(silent=True) or {}
        raw_path = str(data.get("video_path") or "").strip()
        if not raw_path:
            return jsonify({"error": "Select or drop a video file first."}), 400
        try:
            vp_str = str(resolve_user_path(raw_path))
        except FileNotFoundError as exc:
            return jsonify({"error": str(exc)}), 404

    vp = Path(vp_str)
    if not vp.is_file():
        return jsonify({"error": f"Video file not found: {vp}"}), 404
    if vp.suffix.lower() not in SUPPORTED_VIDEO_EXTS:
        return jsonify({"error": f"Unsupported video format: {vp.suffix}"}), 400

    try:
        info = short_video._probe_media(vp)
    except Exception as exc:
        return jsonify({"error": f"Could not probe video: {exc}"}), 400

    w = int(info.get("width") or 1920)
    h = int(info.get("height") or 1080)
    dur = round(float(info.get("duration") or 0.0), 2)
    fps = round(float(info.get("fps") or 30.0), 2)
    size_mb = round(vp.stat().st_size / (1024 * 1024), 1)
    filmstrip = _build_upload_filmstrip(vp, dur)

    token = uuid.uuid4().hex[:16]
    with _SHORT_PREVIEW_LOCK:
        # Cap in-memory preview registry cleanly
        if len(_SHORT_PREVIEW_REGISTRY) > 40:
            oldest = next(iter(_SHORT_PREVIEW_REGISTRY))
            _SHORT_PREVIEW_REGISTRY.pop(oldest, None)
        _SHORT_PREVIEW_REGISTRY[token] = {"path": str(vp), "filmstrip": filmstrip}

    return jsonify({
        "ok": True,
        "video_path": str(vp),
        "filename": vp.name,
        "width": w,
        "height": h,
        "duration": dur,
        "fps": fps,
        "size_mb": size_mb,
        "is_horizontal": w > h,
        "preview_token": token,
        "preview_url": f"/api/shorts/preview-media/{token}",
        "filmstrip_url": f"/api/shorts/preview-filmstrip/{token}" if filmstrip else "",
    })


@app.route("/api/shorts/preview-media/<token>", methods=["GET"])
def api_shorts_preview_media(token):
    with _SHORT_PREVIEW_LOCK:
        rec = _SHORT_PREVIEW_REGISTRY.get(token)
    if not rec or not rec.get("path") or not os.path.isfile(rec["path"]):
        return jsonify({"error": "Preview expired — re-select the video."}), 404
    return send_file(rec["path"], conditional=True)


@app.route("/api/shorts/preview-filmstrip/<token>", methods=["GET"])
def api_shorts_preview_filmstrip(token):
    with _SHORT_PREVIEW_LOCK:
        rec = _SHORT_PREVIEW_REGISTRY.get(token)
    if not rec or not rec.get("filmstrip") or not os.path.isfile(rec["filmstrip"]):
        return jsonify({"error": "Filmstrip unavailable"}), 404
    return send_file(rec["filmstrip"], mimetype="image/jpeg")


@app.route("/api/shorts/upload-asset", methods=["POST"])
def api_shorts_upload_asset():
    """Upload or register a custom visual asset (PNG/JPG chart/screenshot or MP4/MOV motion graphic) for a Short."""
    import uuid
    import cc_short_video as sv

    assets_dir = APP_DIR / "shorts_cache" / "user_assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    img_exts = {".png", ".jpg", ".jpeg", ".webp"}
    vid_exts = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}

    if request.files and "file" in request.files:
        f = request.files["file"]
        orig_name = Path(f.filename or "asset.png").name
        ext = Path(orig_name).suffix.lower()
        if ext not in img_exts and ext not in vid_exts:
            return jsonify({"error": f"Unsupported file type '{ext}'. Use PNG/JPG/WEBP or MP4/MOV/WEBM."}), 400
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(orig_name).stem).strip("_")[:48] or "asset"
        aid = f"ua_{uuid.uuid4().hex[:8]}"
        dest = assets_dir / f"{aid}_{safe_stem}{ext}"
        f.save(str(dest))
        src_path = dest
    else:
        data = request.get_json(silent=True) or {}
        raw_p = str(data.get("file_path") or data.get("path") or "").strip()
        if not raw_p:
            return jsonify({"error": "Provide a file upload or file_path."}), 400
        try:
            src = resolve_user_path(raw_p)
        except FileNotFoundError:
            return jsonify({"error": f"File not found: {raw_p}"}), 404
        orig_name = src.name
        ext = src.suffix.lower()
        if ext not in img_exts and ext not in vid_exts:
            return jsonify({"error": f"Unsupported file type '{ext}'. Use PNG/JPG/WEBP or MP4/MOV/WEBM."}), 400
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", src.stem).strip("_")[:48] or "asset"
        aid = f"ua_{uuid.uuid4().hex[:8]}"
        dest = assets_dir / f"{aid}_{safe_stem}{ext}"
        shutil.copy2(str(src), str(dest))
        src_path = dest

    kind = "video" if src_path.suffix.lower() in vid_exts else "image"
    dur = 0.0
    if kind == "video":
        try:
            info = sv._probe_media(src_path)
            dur = round(float(info.get("duration") or 0.0), 2)
        except Exception:
            dur = 0.0

    return jsonify({
        "ok": True,
        "id": aid,
        "kind": kind,
        "filename": orig_name,
        "stored_name": src_path.name,
        "path": str(src_path),
        "size_mb": round(src_path.stat().st_size / (1024 * 1024), 2),
        "duration": dur,
        "preview_url": f"/api/shorts/user-asset/{src_path.name}",
    })


@app.route("/api/shorts/user-asset/<path:filename>", methods=["GET"])
def api_shorts_user_asset_file(filename):
    """Serve an uploaded Short visual asset thumbnail/preview cleanly."""
    clean_name = Path(filename).name
    if clean_name != filename or ".." in clean_name:
        return jsonify({"error": "Invalid filename"}), 400
    target = APP_DIR / "shorts_cache" / "user_assets" / clean_name
    if not target.is_file():
        return jsonify({"error": "Asset not found"}), 404
    return send_file(str(target), conditional=True)


@app.route("/api/shorts/import-edited", methods=["POST"])
def api_shorts_import_edited():
    """Import an already-edited DaVinci Resolve Short MP4 (or manually trimmed/cut clip) straight into Shorts Studio."""
    data = request.get_json(silent=True) or {}
    raw_path = str(data.get("video_path") or "").strip()
    if not raw_path:
        return jsonify({"error": "Provide video_path to your edited Short MP4."}), 400
    try:
        vp = str(resolve_user_path(raw_path))
    except FileNotFoundError:
        return jsonify({"error": f"Video file not found: {raw_path}"}), 404
    allow_ai_cuts = bool(data.get("allow_ai_cuts", False))
    segments = data.get("segments") if isinstance(data.get("segments"), list) else None

    def _opt_int(key):
        val = data.get(key)
        if val is None or val == "":
            return None
        try:
            return int(round(float(val)))
        except (TypeError, ValueError):
            return None

    def _opt_float(key):
        val = data.get(key)
        if val is None or val == "":
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None

    kwargs = dict(
        project_id=str(data.get("project_id") or "").strip(),
        ticker=str(data.get("ticker") or "").strip().upper(),
        title=str(data.get("title") or "").strip(),
        layout=str(data.get("layout") or "floating_card").strip(),
        matting_mode=str(data.get("matting_mode") or "rvm").strip(),
        allow_ai_cuts=allow_ai_cuts,
        auto_direct=bool(data.get("auto_direct", True)),
        auto_render=bool(data.get("auto_render", False)),
        use_llm=bool(data.get("use_llm", True)),
        segments=segments,
        caption_style=str(data.get("caption_style") or "clean_bold").strip(),
        caption_font_size=_opt_int("caption_font_size"),
        caption_word_gap=_opt_int("caption_word_gap"),
        caption_letter_spacing=_opt_float("caption_letter_spacing"),
        max_words_per_line=_opt_int("max_words_per_line"),
        caption_y=_opt_int("caption_y"),
        motion_density=str(data.get("motion_density") or "high").strip(),
        custom_assets=data.get("custom_assets") if isinstance(data.get("custom_assets"), list) else None,
        research_notes=str(data.get("research_notes") or ""),
        speaker_focus=str(data.get("speaker_focus") or "auto").strip().lower(),
    )
    if bool(data.get("async", False)):
        msg = (
            "Aligning WhisperX captions, letting AI tighten cuts & adding motion graphics…"
            if allow_ai_cuts
            else (
                "Applying manual cuts, aligning WhisperX captions & adding motion graphics…"
                if segments
                else "Aligning WhisperX captions & adding motion graphics (keeping 100% of your cut)…"
            )
        )
        return _start_bg_task(
            "import_edited_short",
            msg,
            lambda _tid: shorts_eng.import_edited_short_video(vp, **kwargs),
        )
    try:
        return jsonify(shorts_eng.import_edited_short_video(vp, **kwargs))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/mine/video", methods=["POST"])
def api_shorts_mine_video():
    """Mine Shorts directly from a raw livestream or finished edited video (.mp4/.mov/.mkv)."""
    data = request.get_json(silent=True) or {}
    raw_path = str(data.get("video_path") or "").strip()
    if not raw_path:
        return jsonify({"error": "Provide video_path to the raw livestream or video file."}), 400
    try:
        vp = str(resolve_user_path(raw_path))
    except FileNotFoundError:
        return jsonify({"error": f"Video file not found: {raw_path}"}), 404
    count = _parse_short_mine_count(data.get("count"))
    use_llm = bool(data.get("use_llm", True))
    project_id = str(data.get("project_id") or "").strip()
    ticker = str(data.get("ticker") or "").strip().upper()
    topic = str(data.get("title") or "").strip()
    if bool(data.get("async", False)):
        return jsonify(
            shorts_eng.start_mine_shorts_task(
                "edited_video",
                vp,
                count=count,
                use_llm=use_llm,
                project_id=project_id,
                ticker=ticker,
                topic=topic,
            )
        )
    try:
        res = shorts_eng.mine_shorts_from_video_file(
            vp,
            project_id=project_id,
            ticker=ticker,
            topic=topic,
            count=count,
            use_llm=use_llm,
        )
        return jsonify(res)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/direct", methods=["POST"])
def api_shorts_direct(short_id):
    """Run the AI Shorts Producer & Visual Director (script tightening, 5-signal YT/IG audit, format pick & word-synced beats)."""
    data = request.get_json(silent=True) or {}
    use_llm = bool(data.get("use_llm", True))
    auto_apply = bool(data.get("auto_apply_layout", True))
    tighten = bool(data.get("tighten_script", True))
    motion_density = data.get("motion_density")
    director = "v1" if data.get("director") == "v1" else None
    if bool(data.get("async", False)):
        return jsonify(
            shorts_eng.start_direct_short_task(
                short_id,
                director=director,
                use_llm=use_llm,
                auto_apply_layout=auto_apply,
                tighten_script=tighten,
                motion_density=motion_density,
            )
        )
    try:
        res = shorts_dir.direct_short_job(
            short_id,
            director=director,
            use_llm=use_llm,
            auto_apply_layout=auto_apply,
            tighten_script=tighten,
            motion_density=motion_density,
        )
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("AI Shorts Director failed for %s: %s", short_id, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/glossary", methods=["GET", "PUT", "POST"])
def api_finance_glossary():
    """GET or update the persistent Channel Finance Whisper Glossary (layered on top of WhisperX)."""
    import cc_glossary as glossary

    if request.method == "GET":
        entries = glossary.load_glossary()
        return jsonify({
            "ok": True,
            "entries": entries,
            "initial_prompt_preview": glossary.build_whisper_initial_prompt(),
        })
    data = request.get_json(silent=True) or {}
    if data.get("reset"):
        entries = glossary.reset_glossary()
        return jsonify({"ok": True, "entries": entries, "reset": True})
    if "entries" in data and isinstance(data["entries"], list):
        entries = glossary.save_glossary(data["entries"])
        return jsonify({"ok": True, "entries": entries})
    # Convenience single-entry add: { canonical, aliases }
    canon = str(data.get("canonical") or "").strip()
    if not canon:
        return jsonify({"error": "Provide entries[] or canonical term"}), 400
    entries = glossary.load_glossary()
    raw_al = data.get("aliases") or []
    if isinstance(raw_al, str):
        raw_al = [x.strip() for x in raw_al.split(",") if x.strip()]
    updated = [e for e in entries if e["canonical"].lower() != canon.lower()]
    updated.insert(0, {"canonical": canon, "aliases": raw_al})
    entries = glossary.save_glossary(updated)
    return jsonify({"ok": True, "entries": entries})


@app.route("/api/shorts/jobs/<short_id>/apply-glossary", methods=["POST"])
def api_shorts_apply_glossary(short_id):
    """Apply the Channel Finance Glossary + AI Context Proofreader to an existing Short's words/title without re-transcribing."""
    import cc_glossary as glossary

    data = request.get_json(silent=True) or {}
    use_ai = bool(data.get("use_ai", True))

    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    spec = dict(job.get("spec") or {})
    words = spec.get("words") or []
    fixed_words, glossary_fixes = glossary.apply_glossary_to_words(words)
    ai_fixes = 0
    if use_ai and fixed_words:
        try:
            fixed_words, ai_fixes = glossary.ai_correct_transcript_words(
                fixed_words,
                title_hint=str(job.get("title") or ""),
            )
        except Exception as e:
            log.debug("AI glossary pass skipped for %s: %s", short_id, e)
    fixes = glossary_fixes + ai_fixes
    new_title = glossary.apply_glossary_to_text(job.get("title") or "")
    spec["words"] = fixed_words
    if isinstance(spec.get("banner"), dict) and spec["banner"].get("headline"):
        spec["banner"] = dict(spec["banner"], headline=glossary.apply_glossary_to_text(spec["banner"]["headline"]).upper())
    upd = shorts_eng.update_short_job(short_id, title=new_title, spec=spec)
    return jsonify({
        "ok": True,
        "fixes": fixes,
        "glossary_fixes": glossary_fixes,
        "ai_fixes": ai_fixes,
        "title_changed": new_title != (job.get("title") or ""),
        "job": upd,
    })


@app.route("/api/shorts/jobs/<short_id>/layout-previews", methods=["GET", "POST"])
def api_shorts_layout_previews(short_id):
    """GET cached layout preview frames or POST to generate 3 real preview frames per layout before full render."""
    if request.method == "GET":
        return jsonify(shorts_eng.get_short_layout_previews(short_id))
    data = request.get_json(silent=True) or {}
    include_dual = bool(data.get("include_dual_host", False))
    use_remotion = bool(data.get("use_remotion", True))
    if bool(data.get("async", False)):
        return _start_bg_task(
            f"layout_previews:{short_id}",
            "Rendering 3 preview frames per layout variant…",
            lambda _tid: shorts_eng.generate_short_layout_previews(
                short_id,
                include_dual_host=include_dual,
                use_remotion=use_remotion,
            ),
        )
    try:
        res = shorts_eng.generate_short_layout_previews(
            short_id,
            include_dual_host=include_dual,
            use_remotion=use_remotion,
        )
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("Short layout previews failed for %s: %s", short_id, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/layout-preview/<path:filename>", methods=["GET"])
def api_shorts_layout_preview_image(short_id, filename):
    """Serve a generated 9:16 layout comparison preview JPEG."""
    safe_name = os.path.basename(str(filename or ""))
    if not safe_name or not safe_name.endswith((".jpg", ".jpeg", ".png")):
        return jsonify({"error": "Invalid preview filename"}), 400
    fp = shorts_eng._short_layout_preview_dir(short_id) / safe_name
    if not fp.is_file():
        return jsonify({"error": "Preview frame not found"}), 404
    return send_file(str(fp), mimetype="image/jpeg")


@app.route("/api/shorts/jobs/<short_id>/tighten", methods=["POST"])
def api_shorts_tighten(short_id):
    """Non-destructively toggle a Short between Tightened Cut (pauses/fillers trimmed) and Original Uncut."""
    data = request.get_json(silent=True) or {}
    tighten = bool(data.get("tighten", True))
    try:
        res = shorts_dir.toggle_short_tightening(short_id, tighten=tighten)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/words", methods=["PUT", "POST"])
def api_shorts_update_words(short_id):
    """Save inline caption/transcript word edits (optionally triggering fast cached caption re-burn ~10-15s)."""
    data = request.get_json(silent=True) or {}
    words = data.get("words")
    if not isinstance(words, list):
        return jsonify({"error": "Provide words array [{word, start, end}, ...]"}), 400
    also_rerender = bool(data.get("also_rerender", False))
    try:
        res = shorts_eng.update_short_words(short_id, words, also_rerender=also_rerender)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/retranscribe", methods=["POST"])
def api_shorts_retranscribe(short_id):
    """Clear cached alignment for this Short's source video and re-transcribe cleanly (20ms WhisperX)."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    spec = dict(job.get("spec") or {})
    src = str(spec.get("source_video") or "").strip()
    if not src or not os.path.isfile(src):
        return jsonify({"error": "Source video not found on disk"}), 404
    vp = Path(src)
    import hashlib
    cache_sig = hashlib.md5(f"{vp}|{vp.stat().st_size}|{int(vp.stat().st_mtime)}".encode()).hexdigest()[:12]
    align_dir = shorts_eng.SHORTS_CACHE_DIR / f"edited_align_{cache_sig}"
    # Align into a scratch folder first: a failed run must not cost the transcript already cached.
    new_dir = align_dir.with_name(f"{align_dir.name}.new_{uuid.uuid4().hex[:6]}")
    new_dir.mkdir(parents=True, exist_ok=True)
    try:
        words, backend = short_video.align_short_transcript(vp, new_dir, initial_prompt="", fast_mine=False)
        words = shorts_eng._clean_words_for_mining(words)
        if not words:
            return jsonify({"error": "No speech was detected — kept the existing captions."}), 422
        (new_dir / "aligned_words.json").write_text(
            json.dumps({"backend": backend, "words": words}), encoding="utf-8"
        )
        if align_dir.exists():
            shutil.rmtree(align_dir, ignore_errors=True)
        os.replace(new_dir, align_dir)
        segs = spec.get("segments") or []
        dur = float(short_video._probe_media(vp).get("duration") or 0.0)
        is_custom = bool(segs) and (
            len(segs) > 1 or float(segs[0].get("start", 0.0)) > 0.15 or float(segs[0].get("end", dur)) < dur - 0.15
        )
        final_words = shorts_eng.remap_words_for_segments(words, segs) if is_custom else words
        updated = shorts_eng.patch_short_job_spec(short_id, {"words": final_words})
        return jsonify({
            "ok": True,
            "backend": backend,
            "words_count": len(final_words),
            "transcript": " ".join(str(w.get("word") or "") for w in final_words),
            "job": updated,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        shutil.rmtree(new_dir, ignore_errors=True)


@app.route("/api/shorts/jobs/<short_id>/adjust-bounds", methods=["POST"])
def api_shorts_adjust_bounds(short_id):
    """Extend or trim the Start/End of a Short (or 1-click Finish Last Sentence) without regenerating beats."""
    data = request.get_json(silent=True) or {}
    try:
        res = shorts_eng.adjust_short_bounds(
            short_id,
            delta_start_sec=float(data.get("delta_start_sec") or 0.0),
            delta_end_sec=float(data.get("delta_end_sec") or 0.0),
            extend_to_sentence_end=bool(data.get("extend_to_sentence_end", False)),
            through_sec=float(data.get("through_sec") or 0.0),
        )
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/next-lines", methods=["GET"])
def api_shorts_next_lines(short_id):
    """What he says right after the Short ends, one sentence at a time."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "This Short no longer exists."}), 404
    import cc_short_fix as short_fix
    return jsonify({"lines": short_fix.next_lines(job)})


@app.route("/api/shorts/jobs/<short_id>/graphics/weak", methods=["GET", "POST"])
def api_shorts_weak_graphics(short_id):
    """Graphics that say very little. POST writes them again (one AI call) and returns both versions; it changes no graphic."""
    import cc_short_cards as short_cards
    try:
        if request.method == "GET":
            return jsonify({"weak": short_cards.weak_in(short_id)})
        return jsonify(short_cards.suggest_all(short_id))
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 502


@app.route("/api/shorts/jobs/<short_id>/graphics/keep", methods=["POST"])
def api_shorts_keep_graphics(short_id):
    """Tevis keeps these graphics as they are, so they aren't brought up again."""
    signs = (request.get_json(silent=True) or {}).get("signs")
    if not isinstance(signs, list):
        return jsonify({"error": "Say which graphics to keep."}), 400
    import cc_short_cards as short_cards
    try:
        short_cards.keep(short_id, signs)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    return jsonify({"ok": True})


@app.route("/api/shorts/jobs/<short_id>/graphics/<beat_id>/suggest", methods=["POST"])
def api_shorts_suggest_graphic(short_id, beat_id):
    """Correct one graphic from what Tevis typed. Returns the new version with pictures; saves nothing."""
    data = request.get_json(silent=True) or {}
    import cc_short_fix as short_fix
    try:
        return jsonify(short_fix.suggest(short_id, beat_id, data.get("note") or ""))
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 502


@app.route("/api/shorts/jobs/<short_id>/script-editor", methods=["GET"])
def api_shorts_script_editor(short_id):
    """Return full Descript-style sentence & word-level script with cut/kept state + before/after source context."""
    try:
        pad_before = int(request.args.get("pad_before", 12))
        pad_after = int(request.args.get("pad_after", 12))
    except (TypeError, ValueError):
        pad_before, pad_after = 12, 12
    try:
        res = shorts_eng.get_short_script_editor(
            short_id,
            pad_before=pad_before,
            pad_after=pad_after,
        )
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/apply-script-cuts", methods=["POST"])
def api_shorts_apply_script_cuts(short_id):
    """Re-clip a Short's exact segments & synced captions from Tevis's sentence/word-level cuts & optional re-render."""
    data = request.get_json(silent=True) or {}
    kept_wids = data.get("kept_wids")
    also_rerender = bool(data.get("also_rerender", False))
    if not isinstance(kept_wids, list):
        return jsonify({"error": "kept_wids array is required"}), 400
    try:
        res = shorts_eng.apply_short_script_cuts(
            short_id,
            kept_wids=kept_wids,
            also_rerender=also_rerender,
        )
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/render", methods=["POST"])
def api_shorts_render(short_id):
    """Start background 1080x1920 MP4 + optional Resolve FCPXML + SRT render for a Short job."""
    data = request.get_json(silent=True) or {}
    also_fcpxml = bool(data.get("also_export_fcpxml", True))
    try:
        res = shorts_eng.start_render_short_job(short_id, also_export_fcpxml=also_fcpxml)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/export-fcpxml", methods=["POST"])
def api_shorts_export_fcpxml(short_id):
    """Export a true multi-track 1080x1920 DaVinci Resolve project bundle (.fcpxml + .srt + all V2 graphics/images + V3 presenter alpha + V4 captions alpha) & reveal in Finder."""
    data = request.get_json(silent=True) or {}
    reveal_finder = bool(data.get("reveal_finder", True))

    def _run(cb=None):
        res = shorts_eng.export_short_job_fcpxml(short_id, progress_cb=cb)
        revealed = False
        if reveal_finder and sys.platform == "darwin" and not app.config.get("TESTING") and res.get("fcpxml_path"):
            try:
                subprocess.Popen(["open", "-R", str(res["fcpxml_path"])], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                revealed = True
            except Exception:
                pass
        tr = res.get("tracks") or {}
        n_v2 = int(tr.get("v2_clips_count") or 0)
        res["resolve"] = {
            "opened": False,
            "auto_imported": False,
            "revealed": revealed,
            "message": (
                f"Exported multi-track Resolve project ({n_v2} graphics/images + Presenter Alpha + Captions) and revealed in Finder! Import .fcpxml via File → Import → Timeline."
                if revealed
                else f"Exported multi-track Resolve project ({n_v2} graphics/images + Presenter Alpha + Captions)."
            ),
        }
        return res

    if bool(data.get("async", False)):
        def _bg_worker(tid: str):
            def _on_prog(pct: float, msg: str):
                with _bg_tasks_lock:
                    t = _bg_tasks.get(tid)
                    if t is not None:
                        t["message"] = msg
                        t["progress"] = round(float(pct), 1)
            return _run(cb=_on_prog)

        return _start_bg_task(
            "shorts_resolve_export",
            "Packaging multi-track Resolve project (V1 Backdrop · V2 Graphics/Images · V3 Presenter · V4 Captions)…",
            _bg_worker,
        )

    try:
        return jsonify(_run())
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/download-mp4", methods=["POST"])
def api_shorts_download_mp4(short_id):
    """Save a copy of the rendered flattened 9:16 Short MP4 to ~/Downloads (or reveal directly in ~/ClipCutter_Shorts)
    so Tevis can drag it straight into DaVinci Resolve with 1 click."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    mp4_str = (job.get("output_mp4_path") or "").strip()
    if not mp4_str or not os.path.isfile(mp4_str):
        return jsonify({"error": "Render the 9:16 MP4 first before downloading."}), 400

    copied = short_post.save_copy(job)
    dest_p = copied or Path(mp4_str)
    if sys.platform == "darwin" and not app.config.get("TESTING"):
        try:
            subprocess.Popen(["open", "-R", str(dest_p)])
        except Exception:
            pass

    size_mb = round(dest_p.stat().st_size / (1024 * 1024), 1)
    return jsonify({
        "ok": True,
        "path": str(dest_p),
        "filename": dest_p.name,
        "size_mb": size_mb,
        "copied_to_downloads": bool(copied),
        "message": f"Saved to Downloads: {dest_p.name}" if copied else f"Downloads can't be used, so here is the original: {dest_p.name}",
    })


@app.route("/api/shorts/jobs/<short_id>/download", methods=["GET"])
def api_shorts_download_attachment(short_id):
    """Browser-friendly attachment download for the rendered 1080x1920 Short MP4."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    mp4 = (job.get("output_mp4_path") or "").strip()
    if not mp4 or not os.path.isfile(mp4):
        return jsonify({"error": "Rendered Short MP4 not ready yet"}), 404
    return send_file(mp4, mimetype="video/mp4", as_attachment=True, download_name=Path(mp4).name)


@app.route("/api/shorts/jobs/<short_id>/voice-hook", methods=["POST"])
def api_shorts_voice_hook(short_id):
    """Synthesize an optional 2-second Chatterbox voice-hook WAV in Tevis's voice for a Short lacking a clean intro."""
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"error": "Enter the 1-sentence hook line to synthesize."}), 400
    ref_source = (data.get("ref_source") or "").strip() or None
    if bool(data.get("async", False)):
        return _start_bg_task(
            "short_voice_hook",
            "Synthesizing 2s voice hook in your voice (Chatterbox MPS)…",
            lambda _tid: shorts_eng.generate_short_voice_hook(short_id, text=text, ref_source=ref_source),
        )
    try:
        res = shorts_eng.generate_short_voice_hook(short_id, text=text, ref_source=ref_source)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/video", methods=["GET"])
def api_shorts_video(short_id):
    """Stream the rendered 1080x1920 Short MP4 (supports HTTP Range scrubbing in the built-in 9:16 preview player)."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    mp4 = (job.get("output_mp4_path") or "").strip()
    if not mp4 or not os.path.isfile(mp4):
        return jsonify({"error": "Rendered Short MP4 not ready yet"}), 404
    return send_file(mp4, mimetype="video/mp4", conditional=True)


@app.route("/api/shorts/jobs/<short_id>/source-video", methods=["GET"])
def api_shorts_source_video(short_id):
    """Stream the underlying source video for instant playable preview before the final 9:16 render completes."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    src = str((job.get("spec") or {}).get("source_video") or "").strip()
    if not src or not os.path.isfile(src):
        return jsonify({"error": "Source video not found on disk"}), 404
    return send_file(src, mimetype="video/mp4", conditional=True)


@app.route("/api/shorts/jobs/<short_id>/draft-preview", methods=["GET"])
def api_shorts_draft_preview(short_id):
    """The small stitched preview of a draft made from livestream clips."""
    job = shorts_eng.get_short_job(short_id)
    src = str(((job or {}).get("spec") or {}).get("preview_video") or "")
    if not src or not os.path.isfile(src):
        return jsonify({"error": "There is no preview for this Short"}), 404
    return send_file(src, mimetype="video/mp4", conditional=True)


@app.route("/api/shorts/jobs/<short_id>/audition-sfx", methods=["POST"])
def api_shorts_audition_sfx(short_id):
    """Synthesize a standalone Solo SFX WAV stem (#12 Solo Effects Test) for instant muted-VO audition."""
    import cc_short_audio as short_audio

    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    data = request.get_json(silent=True) or {}
    spec = dict(job.get("spec") or {})
    sfx_mode = str(data.get("sfx_mode") or spec.get("sfx_mode") or "subtle").strip().lower()
    if sfx_mode == "off":
        sfx_mode = "subtle"

    mp4 = (job.get("output_mp4_path") or "").strip()
    total_dur = short_audio.probe_media_duration(Path(mp4)) if (mp4 and os.path.isfile(mp4)) else 0.0
    if total_dur <= 0.5:
        words = spec.get("words") or []
        beats = spec.get("beats") or []
        max_w = max((float(w.get("end") or 0.0) for w in words if isinstance(w, dict)), default=0.0)
        max_b = max((float(b.get("end") or 0.0) for b in beats if isinstance(b, dict)), default=0.0)
        total_dur = max(max_w, max_b, float(job.get("duration_sec") or 15.0))

    cues = short_audio.plan_short_sfx_cues(spec, total_dur, sfx_mode_override=sfx_mode)
    cache_dir = APP_DIR / "shorts_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_wav = cache_dir / f"solo_sfx_{short_id}.wav"
    short_audio.render_sfx_stem_wav(cues, total_dur, out_wav)
    return jsonify({
        "ok": True,
        "sfx_mode": sfx_mode,
        "cue_count": len(cues),
        "cues": cues,
        "duration_sec": round(total_dur, 2),
        "audio_url": f"/api/shorts/jobs/{short_id}/solo-sfx.wav",
    })


@app.route("/api/shorts/jobs/<short_id>/solo-sfx.wav", methods=["GET"])
def api_shorts_solo_sfx_wav(short_id):
    """Stream the cached Solo SFX WAV stem for synced muted-video audition in Shorts Studio."""
    if not re.match(r"^[A-Za-z0-9_-]{3,40}$", short_id):
        return jsonify({"error": "Invalid short_id"}), 400
    wav_p = APP_DIR / "shorts_cache" / f"solo_sfx_{short_id}.wav"
    if not wav_p.is_file():
        return jsonify({"error": "Solo SFX stem not generated yet"}), 404
    return send_file(str(wav_p), mimetype="audio/wav", conditional=True)


@app.route("/api/shorts/jobs/<short_id>/remix-audio", methods=["POST"])
def api_shorts_remix_audio(short_id):
    """Non-destructive ~1.5s audio remix (`-c:v copy`) for A/B testing Motion SFX & Music Reverb Tail."""
    import cc_short_audio as short_audio

    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    data = request.get_json(silent=True) or {}
    spec = dict(job.get("spec") or {})
    for key in ("sfx_mode", "music_mode", "music_track", "music_reverb_tail"):
        if key in data:
            spec[key] = data[key]
    norm = short_audio.normalize_audio_settings(spec)
    spec.update(norm)
    if job.get("status") == "rendering":
        return jsonify({"error": "This Short is still rendering — remix the audio once it finishes."}), 409

    mp4 = (job.get("output_mp4_path") or "").strip()
    if not mp4 or not os.path.isfile(mp4):
        upd = shorts_eng.patch_short_job_spec(short_id, norm)
        return jsonify({"ok": True, "saved_only": True, "job": upd, **norm})

    try:
        res = short_audio.remix_short_audio_in_place(Path(mp4), spec)
    except Exception as exc:
        log.warning("Short audio remix failed for %s: %s", short_id, exc)
        return jsonify({"error": str(exc)}), 400

    upd = shorts_eng.patch_short_job_spec(short_id, norm)
    return jsonify({**res, "job": upd})


@app.route("/api/shorts/jobs/<short_id>/package", methods=["POST"])
def api_shorts_package(short_id):
    """Generate a 3-Platform Packaging Pack (YouTube Shorts, Instagram Reels, TikTok + 9:16 Cover brief)."""
    data = request.get_json(silent=True) or {}
    use_llm = bool(data.get("use_llm", True))
    long_form_url = str(data.get("long_form_url") or "").strip()
    if bool(data.get("async", False)):
        return _start_bg_task(
            "short_package",
            "Generating 3-platform YouTube / IG Reels / TikTok packaging…",
            lambda _tid: shorts_eng.generate_short_packaging(short_id, use_llm=use_llm, long_form_url=long_form_url),
        )
    try:
        res = shorts_eng.generate_short_packaging(short_id, use_llm=use_llm, long_form_url=long_form_url)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("Shorts packaging failed for %s: %s", short_id, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/cover", methods=["POST"])
def api_shorts_cover(short_id):
    """Render a 1080x1920 Vertical Cover PNG + Instagram 4:5 crop + Safe-Zone Guide locally ($0)."""
    data = request.get_json(silent=True) or {}
    try:
        res = shorts_eng.render_short_cover(
            short_id,
            headline=str(data.get("headline") or ""),
            kicker=str(data.get("kicker") or ""),
            stat_badge=str(data.get("stat_badge") or ""),
            sentiment=str(data.get("sentiment") or ""),
            palette_id=str(data.get("palette_id") or ""),
            headshot_id=str(data.get("headshot_id") or ""),
            headshot_path=str(data.get("headshot_path") or ""),
            include_sparkline=bool(data.get("include_sparkline", False)),
            ai_polish=bool(data.get("ai_polish", False)),
        )
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("Shorts cover render failed for %s: %s", short_id, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/cover-image", methods=["GET"])
def api_shorts_cover_image(short_id):
    """Serve the rendered vertical cover PNG (`?variant=916|ig45|guide`)."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    cov = (job.get("packaging") or {}).get("cover") or {}
    variant = (request.args.get("variant") or "916").strip().lower()
    key = "cover_ig45_path" if variant == "ig45" else ("cover_guide_path" if variant == "guide" else "cover_916_path")
    fp = str(cov.get(key) or "").strip()
    if not fp or not os.path.isfile(fp):
        return jsonify({"error": f"Cover image ({variant}) not rendered yet"}), 404
    return send_file(fp, mimetype="image/png", conditional=True)


@app.route("/api/shorts/score-title", methods=["POST"])
def api_shorts_score_title():
    """Score a YouTube Shorts title 0-100 against Tevis's 136-Short historical Playbook."""
    data = request.get_json(silent=True) or {}
    title = str(data.get("title") or "").strip()
    ticker = str(data.get("ticker") or "").strip()
    return jsonify({"ok": True, **tlab.score_short_title(title, ticker=ticker)})


@app.route("/api/shorts/jobs/<short_id>/visual-qa", methods=["POST"])
def api_shorts_visual_qa(short_id):
    """Run (or re-run) automated 9-frame Contact Sheet + Visual Defect QA on a rendered Short."""
    data = request.get_json(silent=True) or {}
    use_vision = bool(data.get("use_vision", True))
    try:
        res = shorts_eng.run_visual_qa_for_short_job(short_id, use_vision=use_vision)
        return jsonify(res)
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("Shorts Visual QA failed for %s: %s", short_id, e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/jobs/<short_id>/visual-qa/sheet", methods=["GET"])
def api_shorts_visual_qa_sheet(short_id):
    """Serve the rendered 3x3 9-frame Visual QA contact sheet PNG."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    vqa = (job.get("render_meta") or {}).get("visual_qa") or {}
    fp = str(vqa.get("contact_sheet_path") or "").strip()
    if not fp or not os.path.isfile(fp):
        return jsonify({"error": "Visual QA contact sheet not generated yet"}), 404
    return send_file(fp, mimetype="image/png", conditional=True)


@app.route("/api/shorts/references", methods=["GET"])
def api_shorts_references_list():
    """List saved Reference Short Blueprints (Viral Shorts Swipe Library)."""
    import cc_shorts_qa as sqa

    return jsonify({"ok": True, "references": sqa.list_reference_blueprints()})


@app.route("/api/shorts/references/analyze", methods=["POST"])
def api_shorts_references_analyze():
    """Analyze a viral reference Short (URL via yt-dlp or local video path) into a reusable pacing/visual Blueprint."""
    import cc_shorts_qa as sqa

    data = request.get_json(silent=True) or {}
    url = str(data.get("url") or "").strip()
    video_path = str(data.get("video_path") or "").strip()
    title = str(data.get("title") or "").strip()
    use_llm = bool(data.get("use_llm", True))
    transcribe = bool(data.get("transcribe", True))
    try:
        res = sqa.analyze_reference_short(
            url=url,
            video_path=video_path,
            title=title,
            use_llm=use_llm,
            transcribe=transcribe,
        )
        return jsonify({**res, "references": sqa.list_reference_blueprints()})
    except FileNotFoundError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        log.warning("Reference Short analysis failed: %s", e)
        return jsonify({"error": str(e)}), 400


@app.route("/api/shorts/references/<ref_id>/activate", methods=["POST"])
def api_shorts_references_activate(ref_id):
    """Toggle a Reference Short Blueprint active so Shorts Director models beat cadence & hook pacing after it."""
    import cc_shorts_qa as sqa

    data = request.get_json(silent=True) or {}
    active = bool(data.get("active", True))
    rec = sqa.set_active_reference_blueprint(ref_id, active=active)
    if not rec:
        return jsonify({"error": "Reference blueprint not found"}), 404
    return jsonify({"ok": True, "reference": rec, "references": sqa.list_reference_blueprints()})


@app.route("/api/shorts/references/<ref_id>", methods=["DELETE"])
def api_shorts_references_delete(ref_id):
    """Delete a saved Reference Short Blueprint."""
    import cc_shorts_qa as sqa

    ok = sqa.delete_reference_blueprint(ref_id)
    if not ok:
        return jsonify({"error": "Reference blueprint not found"}), 404
    return jsonify({"ok": True, "references": sqa.list_reference_blueprints()})


@app.route("/api/shorts/references/<ref_id>/sheet", methods=["GET"])
def api_shorts_references_sheet(ref_id):
    """Serve a Reference Short Blueprint's 9-frame contact sheet PNG."""
    import cc_shorts_qa as sqa

    rec = sqa.get_reference_blueprint(ref_id)
    if not rec:
        return jsonify({"error": "Reference blueprint not found"}), 404
    fp = str(rec.get("contact_sheet_path") or "").strip()
    if not fp or not os.path.isfile(fp):
        return jsonify({"error": "Reference contact sheet not found"}), 404
    return send_file(fp, mimetype="image/png", conditional=True)


@app.route("/api/shorts/jobs/<short_id>/reveal", methods=["POST"])
def api_shorts_reveal(short_id):
    """Reveal the rendered Short MP4 / FCPXML / Cover output folder in macOS Finder."""
    job = shorts_eng.get_short_job(short_id)
    if not job:
        return jsonify({"error": "Short job not found"}), 404
    cov = (job.get("packaging") or {}).get("cover") or {}
    copy = (job["posting"].get("copy") or {}).get("path") or ""
    target = (
        (copy if os.path.exists(copy) else "")
        or job.get("output_mp4_path")
        or job.get("fcpxml_path")
        or cov.get("cover_916_path")
        or ""
    ).strip()
    if target and os.path.exists(target):
        try:
            subprocess.Popen(["open", "-R", target])
            return jsonify({"ok": True, "path": target})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
    out_dir = str(shorts_eng._resolve_short_output_dir(job))
    try:
        subprocess.Popen(["open", out_dir])
        return jsonify({"ok": True, "path": out_dir})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ---------- X Threads Producer Routes ----------


@app.route("/api/x-threads/library", methods=["GET"])
def api_x_threads_library():
    """List ONLY eligible videos in Packaging, Scheduled, or Published stages
    enriched with their persisted Finance X Producer strategy & slide assets."""
    try:
        pipe.auto_publish_due_scheduled()
    except Exception as e:
        log.warning("X Threads auto-publish check warning: %s", e)
    sync_flag = request.args.get("sync") == "1"
    try:
        data = xthreads_eng.list_eligible_library(sync_folders=sync_flag)
        return jsonify({"ok": True, **data})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/x-threads/projects/<project_id>", methods=["GET", "PUT"])
def api_x_threads_project(project_id):
    if request.method == "GET":
        item = xthreads_eng.get_library_item(project_id)
        if not item:
            return jsonify({"error": "Eligible video not found (must be Packaging, Scheduled, or Published)"}), 404
        return jsonify({"ok": True, "item": item})

    data = request.get_json(silent=True) or {}
    try:
        item = xthreads_eng.update_x_thread(project_id, data)
        return jsonify({"ok": True, "item": item})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/x-threads/projects/<project_id>/synthesize", methods=["POST"])
def api_x_threads_synthesize(project_id):
    """Run background Finance X Social Media Manager & Producer synthesis via local `agy`."""
    data = request.get_json(silent=True) or {}
    format_override = str(data.get("format_override") or "auto").strip().lower()
    custom_direction = str(data.get("custom_direction") or "").strip()
    try:
        item = xthreads_eng.start_synthesize_worker(
            project_id,
            format_override=format_override,
            custom_direction=custom_direction,
        )
        return jsonify({"ok": True, "item": item})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/x-threads/projects/<project_id>/clear-error", methods=["POST"])
def api_x_threads_clear_error(project_id):
    try:
        item = xthreads_eng.clear_error(project_id)
        return jsonify({"ok": True, "item": item})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/x-threads/projects/<project_id>/rewrite-post", methods=["POST"])
def api_x_threads_rewrite_post(project_id):
    """Ask AI to improve ONLY a single post text box (or the self-reply plug)."""
    data = request.get_json(silent=True) or {}
    target = data.get("target")
    instruction = str(data.get("instruction") or "").strip()
    current_text = data.get("current_text")
    if target is None or not instruction:
        return jsonify({"error": "Both target post and instruction are required"}), 400
    try:
        res = xthreads_eng.rewrite_single_post(
            project_id,
            target=target,
            instruction=instruction,
            current_text=current_text if current_text is not None else "",
        )
        return jsonify({"ok": True, **res})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/x-threads/projects/<project_id>/slide/<path:filename>", methods=["GET"])
def api_x_threads_slide_image(project_id, filename):
    """Serve a real rendered slide PNG/JPG from the video's 04_Visual_Assets/PNGs folder."""
    slide_path = xthreads_eng.resolve_slide_path(project_id, filename)
    if not slide_path:
        return jsonify({"error": "Slide image not found"}), 404
    ext = slide_path.suffix.lower()
    mime = "image/jpeg" if ext in (".jpg", ".jpeg") else ("image/webp" if ext == ".webp" else "image/png")
    return send_file(str(slide_path), mimetype=mime, conditional=True)


@app.route("/api/x-threads/projects/<project_id>/reveal-slide", methods=["POST"])
def api_x_threads_reveal_slide(project_id):
    """Reveal a slide image (or the video's folder) in macOS Finder for drag-and-drop into X."""
    data = request.get_json(silent=True) or {}
    filename = str(data.get("filename") or "").strip()
    if filename:
        slide_path = xthreads_eng.resolve_slide_path(project_id, filename)
        if slide_path:
            try:
                subprocess.Popen(["open", "-R", str(slide_path)])
                return jsonify({"ok": True, "path": str(slide_path)})
            except Exception as e:
                return jsonify({"error": str(e)}), 500
    item = xthreads_eng.get_library_item(project_id)
    if not item:
        return jsonify({"error": "Project not found"}), 404
    folder = (item.get("folder_path") or "").strip()
    if folder and os.path.isdir(folder):
        png_dir = os.path.join(folder, "04_Visual_Assets", "PNGs")
        target = png_dir if os.path.isdir(png_dir) else folder
        try:
            subprocess.Popen(["open", target])
            return jsonify({"ok": True, "path": target})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
    return jsonify({"error": "No local visuals folder linked for this video"}), 404


# ---------- Entry Point ----------


# Pending file from "Open With → ClipCutter" (or drag-drop onto .app)
_pending_file = {"path": None, "consumed": False}


def start_server():
    """Run Flask in a background thread."""
    app.run(host="127.0.0.1", port=5557, debug=False, use_reloader=False)


def main():
    # Initialize database & sync unified Kanban stages across Producer + Rough Cut
    init_db()
    short_cleanup.recover()
    try:
        pipe.backfill_and_sync_stages()
    except Exception as e:
        log.warning("Stage backfill skipped: %s", e)

    # Initialize config
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)

    # Ensure royalty-free background music beds exist in ~/.clipcutter/motion_audio/music/
    threading.Thread(target=mot.ensure_motion_audio_library, daemon=True).start()

    # Background scheduler: automatically flip due `scheduled` cards to `published` when their target_date arrives
    def _scheduled_autopublish_loop():
        import time as _t
        while True:
            _t.sleep(600)
            try:
                pipe.auto_publish_due_scheduled()
            except Exception as _e:
                log.warning("Scheduled auto-publish watcher warning: %s", _e)

    threading.Thread(target=_scheduled_autopublish_loop, daemon=True).start()

    # Background watcher: auto-notify Moderator WhatsApp Group when a new YouTube livestream is scheduled
    wa_eng.whatsapp.start_background_watcher()

    # Cut the moments he marked, once YouTube has processed a stream that ended
    autocut.start()
    show_shorts.start(autocut.someone_live)

    # Market Desk's news list, ready before his shows
    news.begin_loop()
    sheets.begin_loop()
    early.begin_loop(_channel_url)
    where_left.begin_loop(numbers.videos, lambda: news.now_et().date())
    auto_numbers.begin_loop(lambda: news.now_et().date(), plan.numbers_changed)

    # The best Short of every video he publishes
    publish_shorts.start(autocut.someone_live)

    # Shorts nobody answered for three days move to Rejected
    short_rejects.start()

    # Put the working files of published work in the Trash
    tidy.start()

    # Compare finished Resolve edits with the plan, so the next cut is closer
    lessons.start()

    # Check for file passed via sys.argv (right-click "Open With")
    if len(sys.argv) > 1:
        candidate = sys.argv[1]
        if os.path.isfile(candidate) and candidate.lower().endswith(SUPPORTED_VIDEO_EXTS):
            _pending_file["path"] = os.path.abspath(candidate)
            log.info("Queued for SnipCut: %s", Path(candidate).name)

    missing = check_system_deps()
    if missing:
        print(f"\n  Missing: {', '.join(missing)}")
        print("  The app will still launch but cutting won't work until you install them.\n")

    print(f"\n  ClipCutter v2")
    print(f"  Clips -> {OUTPUT_DIR}\n")

    # Start Flask in background
    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    # Open native window
    window = webview.create_window(
        "ClipCutter",
        "http://127.0.0.1:5557",
        width=1120,
        height=840,
        resizable=True,
        min_size=(760, 600),
    )

    def _bind_native_dnd():
        """Enable non-blocking native Finder drag-and-drop for videos, folders, ZIPs, PDFs, CSVs, and images.

        IMPORTANT: Never bind Python DOMEventHandler to dragenter/dragover (causes 60Hz IPC flooding
        and WKWebView freezes) and never call window.evaluate_js synchronously inside _on_drop
        (causes WebKit/Cocoa deadlock). Pure JS handles dragover; _on_drop dispatches off-thread.
        """
        try:
            from webview.dom import DOMEventHandler, _dnd_state

            def _on_drop(e):
                items = []
                files = (e.get("dataTransfer") or {}).get("files") or []
                for f in files:
                    p = (f.get("pywebviewFullPath") or "").strip()
                    if p:
                        p = p.rstrip("/") if len(p) > 1 else p
                        items.append({"path": p, "is_dir": os.path.isdir(p)})
                if not items and _dnd_state.get("paths"):
                    for _, raw_p in list(_dnd_state["paths"]):
                        p = str(raw_p or "").strip()
                        if p:
                            p = p.rstrip("/") if len(p) > 1 else p
                            items.append({"path": p, "is_dir": os.path.isdir(p)})
                    _dnd_state["paths"].clear()
                if not items:
                    return
                x = float(e.get("clientX", -1))
                y = float(e.get("clientY", -1))
                js_code = f"void (window.ccHandleNativeDrop && window.ccHandleNativeDrop({json.dumps(items)}, {x}, {y}))"
                threading.Thread(
                    target=lambda: window.evaluate_js(js_code),
                    daemon=True,
                ).start()

            # Register ONLY on `drop` with prevent_default=False, stop_propagation=False so
            # _dnd_state['num_listeners'] > 0 without blocking WebKit or internal UI events.
            window.dom.document.events.drop += DOMEventHandler(_on_drop, False, False)
        except Exception as exc:
            log.warning("Native drag-and-drop binding skipped: %s", exc)

    window.events.loaded += _bind_native_dnd
    # Keep WebKit cookies/storage persistent so StreamYard / YouTube Prompter Chat stays signed in
    webview.start(private_mode=False)


def _cleanup_child_processes_on_exit() -> None:
    """Terminate active motion-render child processes when ClipCutter exits."""
    for _jid, proc in list(_motion_render_procs.items()):
        try:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    proc.kill()
        except Exception:
            pass
    _motion_render_procs.clear()


atexit.register(_cleanup_child_processes_on_exit)


if __name__ == "__main__":
    main()
