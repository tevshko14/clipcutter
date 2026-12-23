"""Automatic Live Show lifecycle synced with YouTube /streams (ClipCutter).

Uses the channel's YouTube /streams scan (yt-dlp, $0, no API keys) to:
  1. Auto-stage upcoming scheduled streams as `pre` shows in ClipCutter.
  2. Auto-start the Live Show the moment YouTube transitions to `is_live`,
     setting `started_at` to YouTube's exact `release_timestamp` so all
     captured timestamps and Potential Clips match the VOD frame-accurately.
  3. Auto-end the Live Show once YouTube confirms `was_live` on two
     consecutive polls (avoiding premature stops on transient hiccups).
  4. Tighten polling to every 30s around scheduled start times & while live.
"""

from __future__ import annotations

import copy
import datetime as dt
import threading
import time
import uuid
from typing import Any, Callable

from cc_config import load_config, save_config, config_transaction
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log
from cc_prompter import extract_youtube_video_id, youtube_live_chat_url

DEFAULT_AUTO_LIVE_SETTINGS: dict[str, Any] = {
    "enabled": True,          # Auto-start Live Show when YouTube broadcast goes live
    "auto_stage": True,       # Auto-create pre-live show when upcoming stream is scheduled
    "auto_end": True,         # Auto-end Live Show once YouTube confirms stream ended (was_live)
    "auto_cut": True,         # Cut the marked moments once YouTube has processed the ended stream (cc_autocut)
    "auto_cut_wait": True,    # ...but only after he ticked that the timestamps are on YouTube
    "auto_draft_shorts": False,  # Draft Shorts from the clips once they are cut (cc_live_shorts); may use his AI key, so it is his choice
    "auto_prompter": False,   # Optional: auto-open YouTube Live Chat on Elgato Prompter when going live
}


def normalize_settings(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    out = copy.deepcopy(DEFAULT_AUTO_LIVE_SETTINGS)
    for k in DEFAULT_AUTO_LIVE_SETTINGS:
        if k in src:
            out[k] = bool(src[k])
    return out


def get_saved_settings() -> dict[str, Any]:
    try:
        cfg = load_config()
    except Exception:
        cfg = {}
    return normalize_settings(cfg.get("auto_live_show"))


@config_transaction
def save_auto_live_settings(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    merged = normalize_settings(cfg.get("auto_live_show"))
    if isinstance(patch, dict):
        merged.update(patch)
    clean = normalize_settings(merged)
    cfg["auto_live_show"] = clean
    save_config(cfg)
    return clean


def ensure_tables() -> None:
    with with_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS auto_live_ignored (
                video_id TEXT PRIMARY KEY,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def ignore_video_id(video_id: str) -> None:
    """Remember a manually deleted show's YouTube video ID so auto-stage won't recreate it."""
    vid = (video_id or "").strip()
    if not vid:
        return
    ensure_tables()
    with with_db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO auto_live_ignored (video_id) VALUES (?)",
            (vid,),
        )
        conn.commit()


def _get_ignored_ids() -> set[str]:
    ensure_tables()
    with with_db() as conn:
        rows = conn.execute("SELECT video_id FROM auto_live_ignored").fetchall()
    return {str(r["video_id"]) for r in rows if r["video_id"]}


def _series_key(text: str) -> str:
    low = (text or "").lower()
    if "power hour" in low:
        return "power_hour"
    if "b4tb" in low or "before the bell" in low:
        return "b4tb"
    if "bootleg weekly" in low:
        return "bootleg_weekly"
    if "fiesta friday" in low:
        return "fiesta_friday"
    if "siesta saturday" in low:
        return "siesta_saturday"
    return ""


def match_best_stream(
    streams: list[dict[str, Any]],
    show_title: str = "",
    *,
    prefer_active: bool = True,
) -> dict[str, Any] | None:
    """Pick the best-matching YouTube stream for a ClipCutter show title/series."""
    if not streams:
        return None
    want_series = _series_key(show_title)
    want_words = {
        w for w in (show_title or "").lower().replace("|", " ").replace("-", " ").split()
        if len(w) >= 3 and w not in {"the", "and", "for", "with", "dec", "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov"}
    }

    best: dict[str, Any] | None = None
    best_score = -1
    for idx, s in enumerate(streams):
        score = max(0, 20 - idx)  # recency tie-breaker (streams are newest-first)
        st = s.get("live_status") or ""
        if prefer_active:
            if st == "is_live":
                score += 60
            elif st == "is_upcoming":
                score += 45
        elif st == "is_live":
            score += 20

        s_title = s.get("title") or ""
        if want_series and _series_key(s_title) == want_series:
            score += 100
        if want_words:
            s_low = s_title.lower()
            overlap = sum(1 for w in want_words if w in s_low)
            score += overlap * 18

        if score > best_score:
            best_score = score
            best = s

    return best


def _valid_started_iso(release_ts: int | None, now_ts: float | None = None) -> str:
    """Use YouTube's exact release_timestamp if within [now-6h, now+120s]; else use now."""
    now = time.time() if now_ts is None else float(now_ts)
    use_ts = now
    if release_ts:
        try:
            cand = float(release_ts)
            if (now - 6 * 3600) <= cand <= (now + 120):
                use_ts = cand
        except (TypeError, ValueError):
            pass
    return dt.datetime.fromtimestamp(use_ts, tz=dt.timezone.utc).isoformat()


def compute_next_poll_seconds(
    streams: list[dict[str, Any]],
    default_interval_min: int = 5,
    has_active_live_show: bool = False,
    now_ts: float | None = None,
) -> int:
    """Tighten polling to 30s near a scheduled start time or while live; otherwise normal cadence."""
    if has_active_live_show:
        return 30
    now = time.time() if now_ts is None else float(now_ts)
    for s in streams or []:
        st = s.get("live_status")
        if st == "is_live":
            return 30
        if st == "is_upcoming":
            ts = s.get("scheduled_ts") or s.get("release_timestamp")
            if ts:
                try:
                    delta = float(ts) - now
                    # 12 minutes before scheduled start through 35 minutes after
                    if -35 * 60 <= delta <= 12 * 60:
                        return 30
                except (TypeError, ValueError):
                    pass
    return max(120, int(default_interval_min or 5) * 60)


class AutoLiveController:
    """Reconciles YouTube /streams status with ClipCutter's `shows` table."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._was_live_strikes: dict[str, int] = {}
        self._last_event: dict[str, Any] | None = None

    def last_event(self) -> dict[str, Any] | None:
        with self._lock:
            return dict(self._last_event) if self._last_event else None

    def has_active_live_show(self) -> bool:
        try:
            with with_db() as conn:
                row = conn.execute(
                    "SELECT id FROM shows WHERE started_at IS NOT NULL AND ended_at IS NULL LIMIT 1"
                ).fetchone()
            return row is not None
        except Exception:
            return False

    def sync_from_streams(
        self,
        streams: list[dict[str, Any]],
        *,
        settings: dict[str, Any] | None = None,
        detail_fetcher: Callable[[str], dict[str, Any]] | None = None,
        prompter_opener: Callable[[str], Any] | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        """Apply auto-stage, auto-start, and auto-end rules from a /streams snapshot."""
        cfg = normalize_settings(settings) if settings is not None else get_saved_settings()
        actions: dict[str, list[dict[str, Any]]] = {
            "staged": [],
            "started": [],
            "ended": [],
        }
        if not (cfg["enabled"] or cfg["auto_stage"] or cfg["auto_end"]):
            return actions

        ignored = _get_ignored_ids()
        now = time.time() if now_ts is None else float(now_ts)

        with with_db() as conn:
            existing_shows = rows_to_list(
                conn.execute("SELECT * FROM shows ORDER BY created_at DESC LIMIT 100").fetchall()
            )

        by_vid: dict[str, dict[str, Any]] = {}
        active_live_show: dict[str, Any] | None = None
        for sh in existing_shows:
            if sh.get("started_at") and not sh.get("ended_at") and active_live_show is None:
                active_live_show = sh
            vid = extract_youtube_video_id(sh.get("youtube_url") or "")
            if vid and vid not in by_vid:
                by_vid[vid] = sh

        status_by_vid: dict[str, dict[str, Any]] = {}
        for s in streams or []:
            vid = str(s.get("video_id") or "").strip()
            if vid:
                status_by_vid[vid] = s

        # 1. Auto-Stage upcoming scheduled streams as `pre` shows
        if cfg["auto_stage"]:
            for s in streams or []:
                if s.get("live_status") != "is_upcoming":
                    continue
                vid = str(s.get("video_id") or "").strip()
                if not vid or vid in ignored or vid in by_vid:
                    continue
                title = (s.get("title") or "Scheduled Livestream").strip()[:200]
                url = (s.get("url") or f"https://www.youtube.com/watch?v={vid}").strip()
                show_id = uuid.uuid4().hex[:12]
                with with_db() as conn:
                    conn.execute(
                        "INSERT INTO shows (id, title, youtube_url) VALUES (?, ?, ?)",
                        (show_id, title, url),
                    )
                    conn.commit()
                new_row = {
                    "id": show_id,
                    "title": title,
                    "youtube_url": url,
                    "started_at": None,
                    "ended_at": None,
                }
                by_vid[vid] = new_row
                actions["staged"].append({"show_id": show_id, "video_id": vid, "title": title})
                log.info("Auto-Live staged upcoming show: %s (%s)", title, vid)

        # 2. Auto-Start Live Show when a broadcast transitions to `is_live`
        if cfg["enabled"]:
            for s in streams or []:
                if s.get("live_status") != "is_live":
                    continue
                vid = str(s.get("video_id") or "").strip()
                if not vid or vid in ignored:
                    continue
                existing = by_vid.get(vid)
                # Never resurrect an already-ended show
                if existing and existing.get("ended_at"):
                    continue
                # Already live!
                if existing and existing.get("started_at") and not existing.get("ended_at"):
                    with self._lock:
                        self._was_live_strikes.pop(vid, None)
                    continue
                url = (s.get("url") or f"https://www.youtube.com/watch?v={vid}").strip()
                title = (s.get("title") or "Live Show").strip()[:200]

                # If user manually started a live show WITHOUT a YouTube URL, auto-attach this live URL to it!
                if active_live_show is not None:
                    if not (active_live_show.get("youtube_url") or "").strip():
                        with with_db() as conn:
                            conn.execute(
                                "UPDATE shows SET youtube_url = ? WHERE id = ? AND (youtube_url IS NULL OR youtube_url = '')",
                                (url, active_live_show["id"]),
                            )
                            conn.commit()
                        active_live_show["youtube_url"] = url
                        by_vid[vid] = active_live_show
                        log.info("Auto-Live attached YouTube URL %s to active manual show %s", url, active_live_show["id"])
                    continue

                release_ts = s.get("scheduled_ts") or s.get("release_timestamp")
                if detail_fetcher:
                    try:
                        det = detail_fetcher(url) or {}
                        if det.get("release_timestamp"):
                            release_ts = det["release_timestamp"]
                    except Exception:
                        pass

                started_at = _valid_started_iso(release_ts, now_ts=now)

                # Also match a manually created `pre` show with no YouTube URL yet ONLY when both titles share a known series
                if not existing:
                    s_series = _series_key(title)
                    if s_series:
                        for cand in existing_shows:
                            if cand.get("started_at") or cand.get("ended_at"):
                                continue
                            if (cand.get("youtube_url") or "").strip():
                                continue
                            cand_series = _series_key(cand.get("title") or "")
                            if cand_series and cand_series == s_series:
                                existing = cand
                                break

                if existing:
                    show_id = existing["id"]
                    with with_db() as conn:
                        claimed = conn.execute(
                            "UPDATE shows SET started_at = ?, youtube_url = ? WHERE id = ? AND started_at IS NULL",
                            (started_at, url, show_id),
                        ).rowcount
                        conn.commit()
                    if claimed == 0:
                        # A manual start won the race — do not overwrite or emit a duplicate started event
                        continue
                    existing["started_at"] = started_at
                    active_live_show = existing
                else:
                    show_id = uuid.uuid4().hex[:12]
                    with with_db() as conn:
                        conn.execute(
                            "INSERT INTO shows (id, title, youtube_url, started_at) VALUES (?, ?, ?, ?)",
                            (show_id, title, url, started_at),
                        )
                        conn.commit()
                    active_live_show = {
                        "id": show_id,
                        "title": title,
                        "youtube_url": url,
                        "started_at": started_at,
                        "ended_at": None,
                    }
                    by_vid[vid] = active_live_show

                ev = {"action": "started", "show_id": show_id, "video_id": vid, "title": title, "started_at": started_at}
                actions["started"].append(ev)
                with self._lock:
                    self._last_event = ev
                    self._was_live_strikes.pop(vid, None)
                log.info("Auto-Live started show %s (%s) synced to %s", title, vid, started_at)

                if cfg.get("auto_prompter") and prompter_opener:
                    chat_url = youtube_live_chat_url(url)
                    if chat_url:
                        try:
                            prompter_opener(chat_url)
                        except Exception as exc:
                            log.debug("Auto-prompter open skipped: %s", exc)
                break  # Only one show can be live at a time

        # 3. Auto-End Live Show once YouTube confirms `was_live` on 2 consecutive scans
        if cfg["auto_end"] and active_live_show is not None:
            live_vid = extract_youtube_video_id(active_live_show.get("youtube_url") or "")
            if live_vid:
                cur_stream = status_by_vid.get(live_vid)
                cur_status = cur_stream.get("live_status") if cur_stream else ""
                if cur_status == "is_live":
                    with self._lock:
                        self._was_live_strikes.pop(live_vid, None)
                elif cur_status == "was_live":
                    with self._lock:
                        strikes = self._was_live_strikes.get(live_vid, 0) + 1
                        self._was_live_strikes[live_vid] = strikes
                    if strikes >= 2:
                        ended_at = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc).isoformat()
                        with with_db() as conn:
                            conn.execute(
                                "UPDATE shows SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
                                (ended_at, active_live_show["id"]),
                            )
                            conn.commit()
                        ev = {
                            "action": "ended",
                            "show_id": active_live_show["id"],
                            "video_id": live_vid,
                            "title": active_live_show.get("title") or "",
                            "ended_at": ended_at,
                        }
                        actions["ended"].append(ev)
                        with self._lock:
                            self._last_event = ev
                            self._was_live_strikes.pop(live_vid, None)
                        log.info("Auto-Live ended show %s (%s)", active_live_show.get("title"), live_vid)

        return actions


autolive = AutoLiveController()
