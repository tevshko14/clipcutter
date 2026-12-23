"""Cut the moments Tevis marked during a stream, once YouTube has finished processing it.

He picks the moments; nothing here judges them. A stream that ends with Potential Clips on it waits for
YouTube, then its clips are pulled one at a time. YouTube blocks this Mac when it is asked too often, so:
the first clip tests the water, waits between tries get longer, and a block stops the show altogether.

It holds off while he is live, while the disk is low, and until he has ticked "I've added the timestamps
to YouTube" (a lock he asked for, and can switch off). Only streams that end after this was switched on are touched.
"""
from __future__ import annotations

import datetime as dt
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from cc_autolive import get_saved_settings
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log

FIRST_TRY_MIN = 20  # YouTube is never ready sooner than this
WAITS_MIN = (20, 30, 45, 60, 90, 120, 180, 240, 360)  # after each try that came too early; about 19 hours in all
LOW_QUALITY_WAIT_SEC = 3 * 3600  # until then, hold out for the full-quality files instead of the replay stream
KEEP_DAYS = 3  # how long a finished stream stays eligible (app closed, timestamps not ticked, no link)
MIN_FREE_GB = 15
BLOCK_SEC = 6 * 3600  # YouTube blocks the whole Mac, not one video, so every show waits this long
GAP_SEC = 20  # between clips
MERGE_SEC = 120  # marks this close become one clip, the same as the ticked default on Get Clips
MAX_OTHER = 3  # tries at a problem that isn't about YouTube being early

WAITING, CUTTING, DONE, STOPPED, SKIPPED = "waiting", "cutting", "done", "stopped", "skipped"


def ensure_tables() -> None:
    with with_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS auto_cut (
            show_id TEXT PRIMARY KEY, state TEXT NOT NULL, session_id TEXT DEFAULT '', attempts INTEGER DEFAULT 0,
            next_at REAL DEFAULT 0, reason TEXT DEFAULT '', updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("CREATE TABLE IF NOT EXISTS auto_cut_since (id INTEGER PRIMARY KEY CHECK (id = 1), since REAL NOT NULL)")
        conn.commit()


def start_from_now(only_if_new: bool = False) -> None:
    """Leave every stream that has already ended alone."""
    ensure_tables()
    with with_db() as conn:
        conn.execute(f"INSERT OR {'IGNORE' if only_if_new else 'REPLACE'} INTO auto_cut_since (id, since) VALUES (1, ?)", (time.time(),))
        conn.commit()


def epoch(iso: Any) -> float:
    try:
        d = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return (d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)).timestamp()


def is_auto_session(session_id: str) -> bool:
    ensure_tables()
    with with_db() as conn:
        return conn.execute("SELECT 1 FROM auto_cut WHERE session_id = ? LIMIT 1", (session_id,)).fetchone() is not None


def failure_kind(error_text: str) -> str:
    """"early" (YouTube isn't ready), "stop" (trying again would hurt or can't help) or "other"."""
    low = (error_text or "").lower()
    if "timed out after" in low:  # its text quotes the whole command, cookies setting included
        return "other"
    if any(k in low for k in ("finalizing it", "not ready yet", "still processing", "interrupted when clipcutter closed", "no hd format")):
        return "early"
    if any(k in low for k in ("blocked", "rate-limit", "not a bot", "cookies", "javascript runtime", "isn't downloadable",
                              "disk space", "no youtube url")):
        return "stop"
    return "other"


def merge_groups(entries: list[dict]) -> list[list[str]]:
    groups: list[list[dict]] = []
    for e in sorted(entries, key=lambda e: e["elapsed_seconds"]):
        if groups and e["elapsed_seconds"] - groups[-1][-1]["elapsed_seconds"] <= MERGE_SEC:
            groups[-1].append(e)
        else:
            groups.append([e])
    return [[e["id"] for e in g] for g in groups if len(g) > 1]


def video_offset(show: dict, entries: list[dict], details: dict) -> int:
    """Seconds to add to a mark to get its place in the video, when the show was started late or early."""
    release, length = details.get("release_timestamp"), float(details.get("duration") or 0)
    if not release or not length:
        return 0
    offset = round(epoch(show["started_at"]) - float(release))
    inside = all(0 <= e["elapsed_seconds"] + offset <= length + 60 for e in entries)
    return offset if inside and abs(offset) < 6 * 3600 else 0


class AutoCutter:
    """`probe(url)` -> {"ready", "error", "live_status", "duration", "release_timestamp", "full_quality"}.
    `create(url, specs_args, title, session_id)` makes the session without starting it. `download` / `retry` cut one
    clip and return when it is finished."""

    def __init__(self, probe: Callable[[str], dict], create: Callable[..., None], download: Callable[[str, str], None],
                 retry: Callable[[str], None], disk_path: Path, sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], float] = time.time, after: Callable[[str], None] = lambda session_id: None) -> None:
        self.after = after  # told the session id once every clip of a stream is cut
        self.probe, self.create, self.download, self.retry = probe, create, download, retry
        self.disk_path, self.sleep, self.now = disk_path, sleep, now
        self._started = False

    # ---------- What is standing in the way ----------

    def free_gb(self) -> float:
        try:
            return shutil.disk_usage(self.disk_path).free / 1e9
        except OSError:
            return 0.0

    @staticmethod
    def someone_live() -> bool:
        with with_db() as conn:
            return conn.execute("SELECT 1 FROM shows WHERE started_at IS NOT NULL AND ended_at IS NULL LIMIT 1").fetchone() is not None

    def _rows(self) -> tuple[list[dict], dict[str, dict], float]:
        ensure_tables()
        with with_db() as conn:
            since = conn.execute("SELECT since FROM auto_cut_since").fetchone()
            shows = rows_to_list(conn.execute(
                "SELECT s.*, (SELECT COUNT(*) FROM show_entries e WHERE e.show_id = s.id AND e.type = 'clip') AS marks, "
                "(SELECT COUNT(*) FROM show_entries e WHERE e.show_id = s.id AND e.type = 'timestamp') AS stamps "
                "FROM shows s WHERE s.ended_at IS NOT NULL AND s.ended_at != '' ORDER BY s.ended_at DESC LIMIT 40").fetchall())
            rows = {r["show_id"]: r for r in rows_to_list(conn.execute("SELECT * FROM auto_cut").fetchall())}
        return shows, rows, float(since["since"]) if since else float("inf")

    def _eligible(self, show: dict, row: Optional[dict], since: float) -> bool:
        if row and row["state"] in (DONE, STOPPED, SKIPPED):
            return False
        if row and row["session_id"]:
            return True  # finish what was started
        ended = epoch(show["ended_at"])
        return bool(show["marks"]) and not show["generated_session_id"] and ended >= since and self.now() - ended < KEEP_DAYS * 86400

    def _hold(self, show: dict, row: Optional[dict]) -> str:
        """Why this show can't be worked on right now, or ""."""
        if show["stamps"] and not show["timestamps_added"] and get_saved_settings()["auto_cut_wait"]:
            return "Tick \"I've added the timestamps to YouTube\" and your clips will be cut automatically."
        if not (show["youtube_url"] or "").strip():
            return "Add the YouTube link and your clips will be cut automatically."
        if self.someone_live():
            return "Your clips will be cut after you finish streaming."
        with with_db() as conn:
            until = conn.execute("SELECT MAX(next_at) FROM auto_cut WHERE state = ? AND show_id != ?", (STOPPED, show["id"])).fetchone()[0] or 0
        if until > self.now():
            return f"YouTube is blocking downloads on this Mac. Your clips will wait until about {_clock(until)}."
        if self.free_gb() < MIN_FREE_GB:
            return f"Paused: less than {MIN_FREE_GB} GB of disk space is free. It carries on when there's room."
        return ""

    def statuses(self) -> dict[str, dict]:
        """{show id: {state, text, session_id}} for the shows this is handling."""
        shows, rows, since = self._rows()
        on, out = get_saved_settings()["auto_cut"], {}
        for show in shows:
            row = rows.get(show["id"])
            if row and row["state"] in (DONE, STOPPED, SKIPPED):
                if row["session_id"] == (show["generated_session_id"] or ""):
                    out[show["id"]] = {"state": row["state"], "text": row["reason"], "session_id": row["session_id"]}
                continue
            if not on or not self._eligible(show, row, since):
                continue
            text = self._hold(show, row)
            state = row["state"] if row else WAITING
            if not text:
                next_at = max(float(row["next_at"]) if row else 0.0, epoch(show["ended_at"]) + FIRST_TRY_MIN * 60)
                if next_at > self.now():
                    text = f"Waiting for YouTube to finish processing the stream. Next try around {_clock(next_at)}."
                else:
                    text = "Cutting your clips now." if state == CUTTING else "Checking whether YouTube is ready."
            out[show["id"]] = {"state": state, "text": text, "session_id": (row or {}).get("session_id") or ""}
        return out

    # ---------- Doing the work ----------

    def _save(self, show_id: str, **fields: Any) -> None:
        with with_db() as conn:
            conn.execute("INSERT OR IGNORE INTO auto_cut (show_id, state) VALUES (?, ?)", (show_id, WAITING))
            conn.execute(f"UPDATE auto_cut SET {', '.join(k + ' = ?' for k in fields)}, updated_at = CURRENT_TIMESTAMP "
                         f"WHERE show_id = ? AND state != '{SKIPPED}'", (*fields.values(), show_id))
            conn.commit()

    def _stop(self, show_id: str, why: str) -> None:
        blocked = any(k in why.lower() for k in ("blocked", "rate-limit", "not a bot"))
        self._save(show_id, state=STOPPED, reason=why, next_at=self.now() + BLOCK_SEC if blocked else 0)

    def _later(self, show_id: str, attempts: int, why: str) -> None:
        if attempts >= len(WAITS_MIN):
            self._save(show_id, state=STOPPED, attempts=attempts, next_at=0, reason=f"Gave up after {attempts} tries. {why}")
        else:
            self._save(show_id, attempts=attempts + 1, next_at=self.now() + WAITS_MIN[attempts] * 60, reason=why)

    def tick(self) -> None:
        """Do whatever is due. One show at a time, oldest first."""
        if not get_saved_settings()["auto_cut"]:
            return
        shows, rows, since = self._rows()
        for show in sorted(shows, key=lambda s: s["ended_at"]):
            row = rows.get(show["id"])
            if not self._eligible(show, row, since) or self._hold(show, row):
                continue
            if max(float((row or {}).get("next_at") or 0), epoch(show["ended_at"]) + FIRST_TRY_MIN * 60) > self.now():
                continue
            try:
                self._work(show, row or {"attempts": 0, "session_id": ""})
            except Exception as exc:
                log.exception("Automatic cutting failed for show %s", show["id"])
                self._later(show["id"], int((row or {}).get("attempts") or 0), str(exc)[:200])

    def _work(self, show: dict, row: dict) -> None:
        session_id, attempts = row["session_id"], int(row["attempts"] or 0)
        if not session_id:
            session_id = self._begin(show, attempts)
            if not session_id:
                return
        self._cut(show, session_id, attempts)

    def _begin(self, show: dict, attempts: int) -> str:
        """Create the clips once YouTube is ready. Returns the session id, or "" to try later."""
        details = self.probe(show["youtube_url"])
        if details.get("error"):
            if failure_kind(details["error"]) == "stop":
                self._stop(show["id"], details["error"])
            else:
                self._later(show["id"], attempts, details["error"])
            return ""
        too_soon = self.now() - epoch(show["ended_at"]) < LOW_QUALITY_WAIT_SEC
        if not details.get("ready") or (too_soon and not details.get("full_quality")):
            self._later(show["id"], attempts, "YouTube is still processing the stream.")
            return ""
        with with_db() as conn:
            entries = rows_to_list(conn.execute("SELECT id, note, elapsed_seconds FROM show_entries WHERE show_id = ? AND type = 'clip' "
                                                "ORDER BY elapsed_seconds", (show["id"],)).fetchall())
        if not entries:
            return ""
        session_id = uuid.uuid4().hex[:12]
        with with_db() as conn:  # he may have pressed Get Clips, or Don't cut, during the check
            conn.execute("INSERT OR IGNORE INTO auto_cut (show_id, state) VALUES (?, ?)", (show["id"], WAITING))
            claimed = conn.execute(
                "UPDATE shows SET generated_session_id = ? WHERE id = ? AND COALESCE(generated_session_id, '') = '' "
                "AND EXISTS (SELECT 1 FROM auto_cut WHERE show_id = ? AND state = ?)", (session_id, show["id"], show["id"], WAITING)).rowcount
            conn.commit()
        if not claimed:
            return ""
        offset = video_offset(show, entries, details)
        try:
            self.create(show["youtube_url"], (entries, merge_groups(entries), offset), show["title"], session_id)
        except Exception:
            with with_db() as conn:
                conn.execute("UPDATE shows SET generated_session_id = '' WHERE id = ? AND generated_session_id = ?", (show["id"], session_id))
                conn.commit()
            raise
        self._save(show["id"], state=CUTTING, session_id=session_id, attempts=0, next_at=0, reason="")
        log.info("Automatic cutting: show %s -> session %s (%d marks, offset %+ds)", show["id"], session_id, len(entries), offset)
        return session_id

    @staticmethod
    def _clips(session_id: str) -> list[dict]:
        with with_db() as conn:
            return rows_to_list(conn.execute("SELECT id, status, error_text FROM clips WHERE session_id = ? ORDER BY start_seconds",
                                             (session_id,)).fetchall())

    def _cut(self, show: dict, session_id: str, attempts: int) -> None:
        todo = [c for c in self._clips(session_id) if c["status"] in ("queued", "error")]
        trouble = ""
        for n, clip in enumerate(todo):
            if n:
                self.sleep(GAP_SEC)
            fresh, row = self._now_state(show["id"])
            if not fresh or not row or row["state"] != CUTTING or not get_saved_settings()["auto_cut"]:
                return
            if self._hold(fresh, row):
                return  # the next tick carries on when it clears
            with with_db() as conn:  # unless he pressed Retry on it, or removed it, in the meantime
                mine = conn.execute("UPDATE clips SET status = 'downloading' WHERE id = ? AND status = ?", (clip["id"], clip["status"])).rowcount
                conn.commit()
            if not mine:
                continue
            if clip["status"] == "queued":
                self.download(clip["id"], show["youtube_url"])
            else:
                self.retry(clip["id"])
            after = next((c for c in self._clips(session_id) if c["id"] == clip["id"]), None)
            if after and after["status"] == "error":
                trouble, kind = after["error_text"] or "It didn't work.", failure_kind(after["error_text"])
                if "timed out after" in trouble:
                    trouble = "YouTube took too long to answer."
                if kind == "stop":
                    self._stop(show["id"], trouble)
                    return
                if kind == "early":
                    break
        left = self._clips(session_id)
        if not left:  # he deleted the session
            self._save(show["id"], state=SKIPPED, reason="")
        elif all(c["status"] not in ("queued", "error") for c in left):
            n = len(left)
            self._save(show["id"], state=DONE, reason=f"{n} clip{'' if n == 1 else 's'} cut automatically.")
            try:
                self.after(session_id)
            except Exception:  # the clips are cut either way
                log.exception("What follows automatic cutting failed for session %s", session_id)
        elif failure_kind(trouble) == "other" and attempts + 1 >= MAX_OTHER:
            self._save(show["id"], state=STOPPED, next_at=0, reason=trouble)
        else:
            self._later(show["id"], attempts, trouble)

    @staticmethod
    def _now_state(show_id: str) -> tuple[Optional[dict], Optional[dict]]:
        with with_db() as conn:
            show = row_to_dict(conn.execute(
                "SELECT s.*, (SELECT COUNT(*) FROM show_entries e WHERE e.show_id = s.id AND e.type = 'timestamp') AS stamps "
                "FROM shows s WHERE id = ?", (show_id,)).fetchone())
            return show, row_to_dict(conn.execute("SELECT * FROM auto_cut WHERE show_id = ?", (show_id,)).fetchone())

    # ---------- His buttons ----------

    def skip(self, show_id: str) -> None:
        self._save(show_id, state=SKIPPED, reason="Left out of automatic cutting.")

    def again(self, show_id: str) -> None:
        with with_db() as conn:
            conn.execute("UPDATE auto_cut SET state = CASE WHEN session_id = '' THEN ? ELSE ? END, attempts = 0, next_at = 0, reason = '' "
                         "WHERE show_id = ? AND state IN (?, ?)", (WAITING, CUTTING, show_id, STOPPED, SKIPPED))
            conn.commit()

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        start_from_now(only_if_new=True)

        def loop() -> None:
            while True:
                self.sleep(60)
                try:
                    self.tick()
                except Exception:
                    log.exception("Automatic cutting check failed")

        threading.Thread(target=loop, daemon=True, name="auto-cut").start()


def _clock(at: float) -> str:
    return dt.datetime.fromtimestamp(at).strftime("%I:%M %p").lstrip("0")
