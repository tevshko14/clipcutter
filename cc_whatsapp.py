"""WhatsApp Group Mod Alerts + YouTube Scheduled Livestream Watcher for ClipCutter.

Polls the channel's YouTube /streams tab via yt-dlp ($0, no YouTube API keys),
detects newly scheduled upcoming livestreams (live_status == 'is_upcoming') or
unscheduled live broadcasts ('is_live'), deduplicates by video_id in SQLite,
and automatically posts the formatted promo alert + link into a linked WhatsApp
Group via the local localhost-only Baileys bridge (wa_bridge/bridge.mjs).
"""

from __future__ import annotations

import atexit
import copy
import datetime as dt
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from cc_config import APP_DIR, load_config, save_config, config_transaction
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log
import cc_autolive as autolive_eng
import cc_prompter as prompter_eng

DEFAULT_CHANNEL_STREAMS_URL = "https://www.youtube.com/@Funofinvesting/streams"
DEFAULT_MESSAGE_TEMPLATE = (
    "🔴 New Livestream Scheduled!\n\n"
    "{title}\n"
    "{when_line}"
    "🔗 {url}"
)

DEFAULT_WHATSAPP_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "channel_url": DEFAULT_CHANNEL_STREAMS_URL,
    "group_jid": "",
    "group_name": "",
    "poll_interval_min": 5,
    "notify_upcoming": True,
    "notify_live_unscheduled": True,
    "template": DEFAULT_MESSAGE_TEMPLATE,
}

WA_BRIDGE_PORT = 5559
WA_AUTH_DIR = APP_DIR / "whatsapp_auth"


def normalize_settings(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return validated, clamped WhatsApp notification settings."""
    src = raw if isinstance(raw, dict) else {}
    out = copy.deepcopy(DEFAULT_WHATSAPP_SETTINGS)

    for bkey in ("enabled", "notify_upcoming", "notify_live_unscheduled"):
        if bkey in src:
            out[bkey] = bool(src[bkey])

    if isinstance(src.get("channel_url"), str):
        u = src["channel_url"].strip()[:512]
        if u:
            if "://" not in u and ("youtube.com" in u.lower() or "youtu.be" in u.lower()):
                u = "https://" + u
            try:
                p = urlparse(u)
                if p.scheme in ("http", "https") and p.netloc:
                    out["channel_url"] = u
            except ValueError:
                pass

    if isinstance(src.get("group_jid"), str):
        jid = src["group_jid"].strip()[:160]
        if not jid or jid.endswith("@g.us") or jid.endswith("@s.whatsapp.net"):
            out["group_jid"] = jid

    if isinstance(src.get("group_name"), str):
        out["group_name"] = src["group_name"].strip()[:160]

    if "poll_interval_min" in src:
        try:
            mins = int(round(float(src["poll_interval_min"])))
            out["poll_interval_min"] = max(2, min(60, mins))
        except (TypeError, ValueError):
            pass

    if isinstance(src.get("template"), str) and src["template"].strip():
        out["template"] = src["template"][:2000]

    return out


def get_saved_settings() -> dict[str, Any]:
    try:
        cfg = load_config()
    except Exception:
        cfg = {}
    return normalize_settings(cfg.get("whatsapp_notify"))


@config_transaction
def save_whatsapp_settings(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    merged = normalize_settings(cfg.get("whatsapp_notify"))
    if isinstance(patch, dict):
        merged.update(patch)
    clean = normalize_settings(merged)
    cfg["whatsapp_notify"] = clean
    save_config(cfg)
    return clean


# ---------- SQLite Deduplication ----------


def ensure_tables() -> None:
    with with_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS whatsapp_notified_streams (
                video_id TEXT PRIMARY KEY,
                title TEXT DEFAULT '',
                url TEXT DEFAULT '',
                live_status TEXT DEFAULT '',
                scheduled_ts INTEGER,
                group_jid TEXT DEFAULT '',
                group_name TEXT DEFAULT '',
                notified_at TEXT DEFAULT CURRENT_TIMESTAMP,
                status TEXT DEFAULT 'sent',
                error_text TEXT DEFAULT ''
            )
            """
        )
        conn.commit()


def get_notified_map() -> dict[str, dict[str, Any]]:
    ensure_tables()
    with with_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM whatsapp_notified_streams ORDER BY notified_at DESC LIMIT 200"
            ).fetchall()
        )
    return {r["video_id"]: r for r in rows if r.get("video_id")}


def record_notification(
    video_id: str,
    title: str,
    url: str,
    live_status: str = "is_upcoming",
    scheduled_ts: int | None = None,
    group_jid: str = "",
    group_name: str = "",
    status: str = "sent",
    error_text: str = "",
) -> None:
    ensure_tables()
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    with with_db() as conn:
        conn.execute(
            """
            INSERT INTO whatsapp_notified_streams
                (video_id, title, url, live_status, scheduled_ts, group_jid, group_name, notified_at, status, error_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET
                title = excluded.title,
                url = excluded.url,
                live_status = excluded.live_status,
                scheduled_ts = COALESCE(excluded.scheduled_ts, whatsapp_notified_streams.scheduled_ts),
                group_jid = excluded.group_jid,
                group_name = excluded.group_name,
                notified_at = excluded.notified_at,
                status = excluded.status,
                error_text = excluded.error_text
            """,
            (
                video_id,
                (title or "")[:300],
                (url or "")[:500],
                (live_status or "")[:40],
                int(scheduled_ts) if scheduled_ts else None,
                (group_jid or "")[:160],
                (group_name or "")[:160],
                now_iso,
                status,
                (error_text or "")[:500],
            ),
        )
        conn.commit()


def list_recent_notifications(limit: int = 15) -> list[dict[str, Any]]:
    ensure_tables()
    with with_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM whatsapp_notified_streams ORDER BY notified_at DESC LIMIT ?",
                (max(1, min(100, int(limit))),),
            ).fetchall()
        )


# ---------- Message Formatting ----------


def format_scheduled_time(scheduled_ts: int | None) -> str:
    """Format Unix timestamp into a crisp local date/time string like 'Fri, Dec 18 at 2:30 PM EST'."""
    if not scheduled_ts:
        return ""
    try:
        local_dt = dt.datetime.fromtimestamp(int(scheduled_ts)).astimezone()
        hour = local_dt.strftime("%I").lstrip("0") or "12"
        day = str(local_dt.day)
        tz = local_dt.tzname() or ""
        tz_part = f" {tz}" if tz else ""
        return f"{local_dt.strftime('%a, %b')} {day} at {hour}:{local_dt.strftime('%M %p')}{tz_part}"
    except Exception:
        return ""


def format_stream_message(stream: dict[str, Any], template: str | None = None) -> str:
    """Render the WhatsApp notification text cleanly using safe placeholder replacement."""
    tpl = (template or DEFAULT_MESSAGE_TEMPLATE).strip() or DEFAULT_MESSAGE_TEMPLATE
    title = (stream.get("title") or "New Livestream").strip()
    url = (stream.get("url") or "").strip()
    live_status = (stream.get("live_status") or "is_upcoming").strip()
    when_str = format_scheduled_time(stream.get("scheduled_ts") or stream.get("release_timestamp"))

    if live_status == "is_live":
        status_label = "LIVE NOW"
        when_line = "🟢 Live right now!\n" if not when_str else f"🟢 Live now (scheduled {when_str})\n"
    else:
        status_label = "SCHEDULED"
        when_line = f"🗓 {when_str}\n" if when_str else ""

    text = (
        tpl.replace("{title}", title)
        .replace("{url}", url)
        .replace("{when}", when_str)
        .replace("{when_line}", when_line)
        .replace("{status}", status_label)
    )
    return text.strip()


# ---------- YouTube /streams Scanner (yt-dlp, $0) ----------


def _find_yt_dlp() -> str:
    for cand in (
        shutil.which("yt-dlp"),
        "/opt/homebrew/bin/yt-dlp",
        "/usr/local/bin/yt-dlp",
        str(APP_DIR / "venv" / "bin" / "yt-dlp"),
    ):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return "yt-dlp"


def fetch_stream_details(video_url: str) -> dict[str, Any]:
    """Fetch full metadata (release_timestamp, live_status, duration) for a YouTube stream."""
    if not video_url:
        return {}
    yt_dlp = _find_yt_dlp()
    try:
        res = subprocess.run(
            [
                yt_dlp,
                "--no-update",
                "--dump-json",
                "--skip-download",
                "--ignore-no-formats-error",
                "--no-playlist",
                "--",
                video_url,
            ],
            capture_output=True,
            text=True,
            timeout=18,
            check=False,
        )
        raw = (res.stdout or "").strip()
        if not raw:
            return {}
        first_line = raw.splitlines()[0]
        data = json.loads(first_line)
        ts = data.get("release_timestamp")
        return {
            "id": str(data.get("id") or ""),
            "title": str(data.get("title") or ""),
            "live_status": str(data.get("live_status") or ""),
            "release_timestamp": int(ts) if ts else None,
            "duration": data.get("duration"),
        }
    except Exception as exc:
        log.debug("Could not fetch stream details for %s: %s", video_url, exc)
        return {}


def fetch_stream_release_timestamp(video_url: str) -> int | None:
    """Fetch scheduled or actual start Unix timestamp for a YouTube livestream."""
    det = fetch_stream_details(video_url)
    return det.get("release_timestamp")


def scan_youtube_streams(
    channel_url: str,
    max_items: int = 8,
    *,
    include_was_live: bool = False,
) -> tuple[list[dict[str, Any]], str]:
    """Scan a YouTube channel /streams tab for upcoming, live (and optionally ended) streams.

    Returns (streams, error_message).
    """
    u = (channel_url or DEFAULT_CHANNEL_STREAMS_URL).strip()
    parsed = urlparse(u)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return [], "Invalid YouTube channel streams URL."

    yt_dlp = _find_yt_dlp()
    try:
        res = subprocess.run(
            [
                yt_dlp,
                "--no-update",
                "--flat-playlist",
                "--dump-json",
                "--playlist-end",
                str(max(1, min(20, int(max_items)))),
                "--",
                u,
            ],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
    except FileNotFoundError:
        return [], "yt-dlp is not installed."
    except subprocess.TimeoutExpired:
        return [], "YouTube check timed out — will retry on next poll."
    except Exception as exc:
        return [], f"YouTube check failed: {exc}"

    allowed = ("is_upcoming", "is_live", "was_live") if include_was_live else ("is_upcoming", "is_live")
    streams: list[dict[str, Any]] = []
    for line in (res.stdout or "").splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        vid = str(item.get("id") or "").strip()
        live_status = str(item.get("live_status") or "").strip()
        if not vid or live_status not in allowed:
            continue
        url = str(item.get("url") or f"https://www.youtube.com/watch?v={vid}").strip()
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={vid}"
        ts = item.get("release_timestamp")
        streams.append({
            "video_id": vid,
            "title": str(item.get("title") or "Untitled Livestream").strip(),
            "url": url,
            "live_status": live_status,
            "scheduled_ts": int(ts) if ts else None,
        })

    if res.returncode != 0 and not streams:
        err = (res.stderr or "").strip().splitlines()
        msg = err[-1][:180] if err else f"yt-dlp exited with code {res.returncode}"
        return [], msg

    return streams, ""


# ---------- Local Baileys Bridge Manager & Background Watcher ----------


class WhatsAppNotifier:
    """Manages the local Baileys Node bridge and periodic YouTube /streams polling."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._token: str = secrets.token_hex(24)
        self._port: int = WA_BRIDGE_PORT
        self._wake_event = threading.Event()
        self._watcher_started = False
        self._last_check_at: str = ""
        self._last_error: str = ""
        self._upcoming_streams: list[dict[str, Any]] = []
        self._cached_groups: list[dict[str, Any]] = []
        self._check_lock = threading.Lock()
        self._release_ts_cache: dict[str, tuple[float, int | None]] = {}
        atexit.register(self.stop_bridge)

    def _find_bridge_dir(self) -> Path | None:
        candidates = [
            Path(__file__).resolve().parent / "wa_bridge",
            APP_DIR / "wa_bridge",
            APP_DIR / "repo" / "wa_bridge",
        ]
        for c in candidates:
            if (c / "bridge.mjs").is_file() and (c / "node_modules").is_dir():
                return c
        for c in candidates:
            if (c / "bridge.mjs").is_file():
                return c
        return None

    def _find_node(self) -> str:
        cands = [
            shutil.which("node"),
            "/opt/homebrew/bin/node",
            "/usr/local/bin/node",
        ]
        nvm_dir = Path.home() / ".nvm" / "versions" / "node"
        if nvm_dir.is_dir():
            for ver in sorted(nvm_dir.iterdir(), reverse=True):
                cands.append(str(ver / "bin" / "node"))
        for cand in cands:
            if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
                return cand
        return "node"

    def _has_saved_creds(self) -> bool:
        return (WA_AUTH_DIR / "creds.json").is_file()

    def _is_bridge_alive_unlocked(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def ensure_bridge_running(self) -> tuple[bool, str]:
        """Start the local wa_bridge Node worker if not already running."""
        with self._lock:
            if self._is_bridge_alive_unlocked():
                return True, ""

            bdir = self._find_bridge_dir()
            if not bdir:
                return False, "wa_bridge/bridge.mjs not found."
            if not (bdir / "node_modules").is_dir():
                return False, "WhatsApp bridge dependencies not installed (run npm install in wa_bridge)."

            WA_AUTH_DIR.mkdir(mode=0o700, exist_ok=True)
            env = os.environ.copy()
            env["WA_BRIDGE_PORT"] = str(self._port)
            env["WA_BRIDGE_TOKEN"] = self._token
            env["WA_AUTH_DIR"] = str(WA_AUTH_DIR)

            node_bin = self._find_node()
            try:
                self._proc = subprocess.Popen(
                    [node_bin, str(bdir / "bridge.mjs")],
                    cwd=str(bdir),
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
            except Exception as exc:
                self._proc = None
                return False, f"Failed to start WhatsApp bridge: {exc}"

        # Wait briefly for HTTP listener to come up
        deadline = time.time() + 6.0
        while time.time() < deadline:
            res = self._bridge_request("GET", "/status", timeout=1.5)
            if res.get("ok"):
                return True, ""
            with self._lock:
                if not self._is_bridge_alive_unlocked():
                    return False, "WhatsApp bridge exited unexpectedly."
            time.sleep(0.25)

        return False, "Timed out waiting for WhatsApp bridge to start."

    def stop_bridge(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _bridge_request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        timeout: float = 8.0,
    ) -> dict[str, Any]:
        url = f"http://127.0.0.1:{self._port}{path}"
        headers = {"Authorization": f"Bearer {self._token}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw else {"ok": True}
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
            return {"ok": False, "error": f"Bridge HTTP {exc.code}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def connect(self) -> dict[str, Any]:
        ok, err = self.ensure_bridge_running()
        if not ok:
            return {"ok": False, "error": err, **self.status()}
        res = self._bridge_request("POST", "/connect", {})
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Connect failed", **self.status()}
        # Give Baileys a brief moment to emit initial QR or open state
        time.sleep(0.6)
        return {"ok": True, **self.status()}

    def disconnect(self) -> dict[str, Any]:
        if self._is_bridge_alive_unlocked():
            self._bridge_request("POST", "/disconnect", {})
        return {"ok": True, **self.status()}

    def logout(self) -> dict[str, Any]:
        if self._is_bridge_alive_unlocked():
            self._bridge_request("POST", "/logout", {})
        else:
            try:
                shutil.rmtree(WA_AUTH_DIR, ignore_errors=True)
            except Exception:
                pass
        with self._lock:
            self._cached_groups = []
        save_whatsapp_settings({"enabled": False, "group_jid": "", "group_name": ""})
        return {"ok": True, **self.status()}

    def fetch_groups(self) -> dict[str, Any]:
        if not self._is_bridge_alive_unlocked():
            if self._has_saved_creds():
                self.ensure_bridge_running()
            else:
                return {"ok": True, "groups": [], "connected": False}
        res = self._bridge_request("GET", "/groups", timeout=12.0)
        if res.get("ok"):
            with self._lock:
                self._cached_groups = res.get("groups") or []
            return {"ok": True, "groups": self._cached_groups, "connected": bool(res.get("connected"))}
        return {"ok": False, "error": res.get("error") or "Failed to list groups", "groups": self._cached_groups}

    def send_text(self, group_jid: str, text: str, dedup_key: str = "") -> dict[str, Any]:
        jid = (group_jid or "").strip()
        if not jid:
            return {"ok": False, "error": "Select a WhatsApp Group first."}
        ok, err = self.ensure_bridge_running()
        if not ok:
            return {"ok": False, "error": err}
        payload: dict[str, Any] = {"jid": jid, "text": text}
        if dedup_key:
            payload["dedup_key"] = str(dedup_key).strip()[:160]
        return self._bridge_request("POST", "/send", payload, timeout=15.0)

    def send_test_message(self) -> dict[str, Any]:
        cfg = get_saved_settings()
        jid = cfg.get("group_jid") or ""
        if not jid:
            return {"ok": False, "error": "Select your Moderator WhatsApp Group first."}
        text = "✅ ClipCutter Mod Alerts connected! Newly scheduled livestreams will post here automatically."
        res = self.send_text(jid, text)
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "Test message failed."}
        return {"ok": True, "message_id": res.get("message_id") or ""}

    def notify_stream_now(
        self,
        video_id: str,
        title: str,
        url: str,
        scheduled_ts: int | None = None,
        live_status: str = "is_upcoming",
    ) -> dict[str, Any]:
        cfg = get_saved_settings()
        jid = cfg.get("group_jid") or ""
        if not jid:
            return {"ok": False, "error": "Select your Moderator WhatsApp Group first."}

        if scheduled_ts is None and live_status == "is_upcoming" and url:
            scheduled_ts = fetch_stream_release_timestamp(url)

        stream = {
            "video_id": video_id,
            "title": title,
            "url": url,
            "live_status": live_status,
            "scheduled_ts": scheduled_ts,
        }
        text = format_stream_message(stream, cfg.get("template"))
        dedup_key = f"{jid}:{video_id}:{live_status}" if video_id else ""
        try:
            res = self.send_text(jid, text, dedup_key=dedup_key)
        except TypeError:
            res = self.send_text(jid, text)
        if not res.get("ok"):
            err = res.get("error") or "Failed to send WhatsApp message"
            if video_id:
                record_notification(
                    video_id, title, url, live_status, scheduled_ts,
                    jid, cfg.get("group_name") or "", status="error", error_text=err,
                )
            return {"ok": False, "error": err}

        if video_id:
            record_notification(
                video_id, title, url, live_status, scheduled_ts,
                jid, cfg.get("group_name") or "", status="sent", error_text="",
            )
        log.info("WhatsApp Mod Alert sent for %s (%s) -> %s", video_id, title, cfg.get("group_name") or jid)
        return {"ok": True, "message_id": res.get("message_id") or "", "text": text, **self.status()}

    def check_and_notify(self, *, send_new: bool = False, run_autolive: bool = True) -> dict[str, Any]:
        """Scan YouTube /streams for upcoming/live streams, reconcile Auto-Live, and optionally notify mods."""
        if not self._check_lock.acquire(blocking=False):
            return {"ok": True, "busy": True, **self.status()}
        try:
            cfg = get_saved_settings()
            # Scan with was_live included when Auto-Live needs to detect ended streams
            try:
                all_streams, scan_err = scan_youtube_streams(
                    cfg.get("channel_url") or DEFAULT_CHANNEL_STREAMS_URL,
                    include_was_live=run_autolive,
                )
            except TypeError:
                # Compatible with tests that mock scan_youtube_streams(url) without kwargs
                all_streams, scan_err = scan_youtube_streams(
                    cfg.get("channel_url") or DEFAULT_CHANNEL_STREAMS_URL
                )
            now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
            notified_map = get_notified_map()

            active_streams = [s for s in all_streams if s.get("live_status") in ("is_upcoming", "is_live")]

            enriched: list[dict[str, Any]] = []
            sent_count = 0
            for s in active_streams:
                vid = s["video_id"]
                existing = notified_map.get(vid)
                already_sent = bool(existing and existing.get("status") in ("sent", "skipped"))
                sched_ts = s.get("scheduled_ts") or (existing.get("scheduled_ts") if existing else None)

                # Look up exact scheduled timestamp for upcoming streams so adaptive polling & UI have it
                if not sched_ts and s.get("live_status") == "is_upcoming":
                    sched_ts = self._cached_release_timestamp(vid, s["url"])

                item = {
                    **s,
                    "scheduled_ts": sched_ts,
                    "scheduled_label": format_scheduled_time(sched_ts),
                    "notified": already_sent,
                    "notified_status": (existing.get("status") if existing else ""),
                }
                enriched.append(item)

                should_notify = (
                    send_new
                    and not already_sent
                    and bool(cfg.get("group_jid"))
                    and (
                        (s["live_status"] == "is_upcoming" and cfg.get("notify_upcoming", True))
                        or (s["live_status"] == "is_live" and cfg.get("notify_live_unscheduled", True))
                    )
                )
                if should_notify:
                    res = self.notify_stream_now(
                        vid, s["title"], s["url"],
                        scheduled_ts=sched_ts, live_status=s["live_status"],
                    )
                    if res.get("ok"):
                        item["notified"] = True
                        item["notified_status"] = "sent"
                        sent_count += 1
                    else:
                        scan_err = res.get("error") or scan_err

            # Reconcile Auto-Live Show (auto-stage upcoming, auto-start on is_live, auto-end on was_live)
            autolive_actions: dict[str, Any] = {"staged": [], "started": [], "ended": []}
            if run_autolive and all_streams:
                # Pass enriched scheduled_ts into all_streams copy
                sched_by_vid = {x["video_id"]: x.get("scheduled_ts") for x in enriched}
                reconcile_input = [
                    {**s, "scheduled_ts": sched_by_vid.get(s["video_id"], s.get("scheduled_ts"))}
                    for s in all_streams
                ]
                try:
                    autolive_actions = autolive_eng.autolive.sync_from_streams(
                        reconcile_input,
                        detail_fetcher=fetch_stream_details,
                        prompter_opener=lambda chat_url: prompter_eng.prompter.open_window(url=chat_url),
                    )
                except Exception as exc:
                    log.warning("Auto-Live reconciliation warning: %s", exc)

            with self._lock:
                self._last_check_at = now_iso
                self._last_error = scan_err
                self._upcoming_streams = enriched

            return {
                "ok": True,
                "sent_count": sent_count,
                "scan_error": scan_err,
                "autolive": autolive_actions,
                **self.status(),
            }
        finally:
            self._check_lock.release()

    def _cached_release_timestamp(self, video_id: str, url: str) -> int | None:
        """Look up a stream's start time at most every 30 min (10 min after a miss).

        Each lookup is a full yt-dlp page extraction; repeating it on every poll gets the
        Mac's IP flagged by YouTube.
        """
        now = time.monotonic()
        hit = self._release_ts_cache.get(video_id)
        if hit and now - hit[0] < (1800 if hit[1] else 600):
            return hit[1]
        ts = fetch_stream_release_timestamp(url)
        if len(self._release_ts_cache) > 100:
            self._release_ts_cache.clear()
        self._release_ts_cache[video_id] = (now, ts)
        return ts

    def wake_watcher(self) -> None:
        self._wake_event.set()

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        cfg = save_whatsapp_settings(patch)
        if cfg.get("enabled") and self._has_saved_creds():
            threading.Thread(target=self.ensure_bridge_running, daemon=True).start()
        self._wake_event.set()
        return {"ok": True, **self.status()}

    def start_background_watcher(self) -> None:
        """Start daemon loop that auto-connects WhatsApp creds and polls /streams for Auto-Live + Mod Alerts."""
        with self._lock:
            if self._watcher_started:
                return
            self._watcher_started = True

        def _loop() -> None:
            # Delay slightly on cold launch so ClipCutter UI renders immediately
            time.sleep(3.0)
            cfg = get_saved_settings()
            if cfg.get("enabled") or self._has_saved_creds():
                ok, err = self.ensure_bridge_running()
                if not ok:
                    log.debug("WhatsApp bridge cold auto-start skipped: %s", err)

            # The bridge is retried every 5s while it reconnects, but YouTube is only scanned on its
            # own schedule: tying the two together sent a yt-dlp request every few seconds.
            next_scan_at = 0.0
            was_connected = False
            while True:
                cfg = get_saved_settings()
                al_cfg = autolive_eng.get_saved_settings()
                al_active = bool(al_cfg.get("enabled") or al_cfg.get("auto_stage") or al_cfg.get("auto_end"))
                wa_active = bool(cfg.get("enabled") and cfg.get("group_jid"))

                wa_connected = False
                short_retry = False
                if wa_active:
                    try:
                        st = self._bridge_request("GET", "/status", timeout=2.0) if self._is_bridge_alive_unlocked() else {}
                        cur_state = st.get("state")
                        if cur_state == "connected":
                            wa_connected = True
                        elif cur_state == "connecting":
                            short_retry = True
                        elif self._has_saved_creds():
                            self.ensure_bridge_running()
                            short_retry = True
                    except Exception as exc:
                        log.warning("WhatsApp bridge health check warning: %s", exc)

                if wa_connected and not was_connected:
                    next_scan_at = 0.0  # alerts may have queued up while WhatsApp was offline
                was_connected = wa_connected

                scan_due = time.monotonic() >= next_scan_at
                if scan_due and (al_active or wa_connected):
                    try:
                        self.check_and_notify(send_new=wa_connected, run_autolive=al_active)
                    except Exception as exc:
                        log.warning("Streams watcher poll warning: %s", exc)

                with self._lock:
                    cur_streams = list(self._upcoming_streams)

                if scan_due:
                    next_scan_at = time.monotonic() + autolive_eng.compute_next_poll_seconds(
                        cur_streams,
                        default_interval_min=int(cfg.get("poll_interval_min", 5)),
                        has_active_live_show=autolive_eng.autolive.has_active_live_show(),
                    )

                wait_sec = max(1.0, next_scan_at - time.monotonic())
                if short_retry and not wa_connected:
                    wait_sec = min(5.0, wait_sec)
                # Clear only after waking, so a wake sent while scanning is never lost.
                if self._wake_event.wait(timeout=wait_sec):
                    self._wake_event.clear()
                    next_scan_at = 0.0

        threading.Thread(target=_loop, daemon=True, name="whatsapp-streams-watcher").start()

    def status(self) -> dict[str, Any]:
        cfg = get_saved_settings()
        bridge_st: dict[str, Any] = {
            "state": "disconnected",
            "has_creds": self._has_saved_creds(),
            "qr_data_url": "",
            "me": None,
            "groups_count": len(self._cached_groups),
            "last_error": "",
        }
        with self._lock:
            alive = self._is_bridge_alive_unlocked()
        if alive:
            res = self._bridge_request("GET", "/status", timeout=2.0)
            if res.get("ok"):
                bridge_st.update(res)
                if bridge_st.get("state") == "connected" and not self._cached_groups:
                    g_res = self._bridge_request("GET", "/groups", timeout=5.0)
                    if g_res.get("ok"):
                        with self._lock:
                            self._cached_groups = g_res.get("groups") or []

        with self._lock:
            groups = list(self._cached_groups)
            upcoming = list(self._upcoming_streams)
            last_check = self._last_check_at
            last_err = self._last_error or bridge_st.get("last_error") or ""

        # Refresh notified badges against SQLite
        notified_map = get_notified_map()
        for item in upcoming:
            rec = notified_map.get(item.get("video_id"))
            if rec:
                item["notified"] = rec.get("status") in ("sent", "skipped")
                item["notified_status"] = rec.get("status") or ""

        return {
            "bridge_running": alive,
            "state": bridge_st.get("state") or "disconnected",
            "has_creds": bool(bridge_st.get("has_creds")),
            "qr_data_url": bridge_st.get("qr_data_url") or "",
            "me": bridge_st.get("me"),
            "groups": groups,
            "settings": cfg,
            "upcoming_streams": upcoming,
            "recent_notifications": list_recent_notifications(10),
            "last_check_at": last_check,
            "last_error": last_err,
        }


whatsapp = WhatsAppNotifier()
