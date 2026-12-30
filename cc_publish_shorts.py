"""A video goes to Published, and its best Short gets made without Tevis asking.

The rough cut's own search usually left ideas already. The best one is edited and rendered and lands in To decide; the
others stay in Ideas. With no ideas left, it searches once more. It runs on his Claude plan only: when that can't be
used it waits and tries again. Nothing starts while he streams. Videos that were published before this existed are left alone.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional

import cc_live_shorts as live
import cc_short_ideas as ideas
import cc_short_rejects as rejects
import cc_shorts as sh
from cc_config import config_transaction, load_config, save_config
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log
import cc_work

CHECK_SEC, WAIT_SEC, MOST_TRIES = 20, 30 * 60, 12
BEFORE, WAITING, FINDING, MAKING, DONE, FAILED, SEEN = "before", "waiting", "finding", "making", "done", "failed", "seen"
AWAY = "Your Claude plan can't be used right now. It tries again by itself."
_LOCK = threading.Lock()


def is_on() -> bool:
    return bool(load_config().get("shorts_on_publish", True))


@config_transaction
def set_on(on: bool) -> None:
    cfg = load_config()
    cfg["shorts_on_publish"] = bool(on)
    save_config(cfg)


def ensure_table() -> None:
    """The first time, everything already published is written down as dealt with."""
    with with_db() as conn:
        new = not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'publish_shorts'").fetchone()
        conn.execute("""CREATE TABLE IF NOT EXISTS publish_shorts (
            card TEXT PRIMARY KEY, state TEXT NOT NULL, short_id TEXT DEFAULT '', note TEXT DEFAULT '',
            try_at REAL DEFAULT 0, tries INTEGER DEFAULT 0, at REAL DEFAULT 0)""")
        if new:
            conn.execute("INSERT INTO publish_shorts (card, state, at) SELECT id, ?, ? FROM producer_projects WHERE status = 'published'", (BEFORE, time.time()))
        conn.commit()


def _set(card: str, **fields: Any) -> None:
    with with_db() as conn:
        conn.execute(f"UPDATE publish_shorts SET {', '.join(k + ' = ?' for k in fields)} WHERE card = ?", (*fields.values(), card))
        conn.commit()


def notice() -> None:
    """Write down videos that were published since the last look, however that happened."""
    ensure_table()
    with with_db() as conn:
        conn.execute("""INSERT OR IGNORE INTO publish_shorts (card, state, at)
            SELECT id, ?, ? FROM producer_projects WHERE status = 'published' AND id NOT IN (SELECT card FROM publish_shorts)""",
                     (WAITING if is_on() else BEFORE, time.time()))
        conn.commit()


def recover() -> None:
    """ClipCutter closed halfway: take that video up again, with the same idea when its edit never finished."""
    ensure_table()
    with with_db() as conn:
        halfway = rows_to_list(conn.execute("SELECT * FROM publish_shorts WHERE state IN (?, ?)", (FINDING, MAKING)).fetchall())
    for row in halfway:
        job = sh.get_short_job(row["short_id"]) if row["short_id"] else None
        if job and job["lifecycle_stage"] == "active" and job["spec"].get("producer_brief"):
            _set(row["card"], state=DONE)  # edited; an interrupted render says so on the Short itself
            continue
        if job:
            _put_back(row["short_id"])
        _set(row["card"], state=WAITING, short_id="", try_at=0)


def _shorts_of(roughcut: str) -> list[dict]:
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM short_jobs WHERE source_kind = 'roughcut' AND source_id = ? ORDER BY created_at, id", (roughcut,)).fetchall())
    return [sh._hydrate_short_row(r) for r in rows]


def _best(jobs: list[dict]) -> Optional[dict]:
    """The idea the AI scored highest, out of the ones he hasn't answered."""
    late = rejects.timed_out()
    open_ones = [j for j in jobs if j["lifecycle_stage"] == "idea" or (j["lifecycle_stage"] == "passed" and j["id"] in late)]

    def score(job: dict) -> float:
        try:
            return float(job["spec"].get("editorial_score") or 0)
        except (TypeError, ValueError):
            return 0.0

    return max(open_ones, key=score) if open_ones else None


def _take(job: dict) -> bool:
    """Move the idea to To decide. False when he answered it this very moment. It isn't his yes, so none is written down."""
    with with_db() as conn:
        moved = conn.execute(
            "UPDATE short_jobs SET status = 'rendering', progress = 0, status_message = 'Waiting for the AI edit', lifecycle_stage = 'active', "
            "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND lifecycle_stage = ?", (job["id"], job["lifecycle_stage"])).rowcount
        conn.commit()
    if moved:
        rejects.forget(job["id"])
    return bool(moved)


def _put_back(short_id: str) -> None:
    with with_db() as conn:
        conn.execute("UPDATE short_jobs SET status = 'draft', progress = 0, status_message = '', error_text = '', lifecycle_stage = 'idea', "
                     "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND lifecycle_stage = 'active'", (short_id,))
        conn.commit()


def _find(roughcut: str) -> Optional[dict]:
    """The best idea there is, after a new search when there is none. The lock waits for a search he started himself."""
    with sh._MINE_EXEC_LOCK:
        best = _best(_shorts_of(roughcut))
        if best is None:
            with cc_work.work("Shorts ideas", roughcut):
                sh.mine_shorts_from_roughcut(roughcut, plan_only=True)
            best = _best(_shorts_of(roughcut))
    return best


def _one(row: dict, quiet: Callable[[], bool]) -> None:
    card, roughcut = row["card"], row["roughcut_job_id"] or ""
    if not roughcut:
        return _set(card, state=FAILED, note="This video has no rough cut in ClipCutter to look through.")
    made = next((j for j in _shorts_of(roughcut) if j["lifecycle_stage"] in ("active", "scheduled", "posted")), None)
    if made:  # he already took one from this video
        return _set(card, state=DONE, short_id=made["id"])
    if live.ai_in_use()["name"] != "your Claude plan":
        raise live.PlanAway("Claude isn't signed in on this Mac.")
    _set(card, state=FINDING, note="")
    best = _find(roughcut)
    if best is None:
        return _set(card, state=FAILED, note="The AI found no moment in it that works as a Short.")
    if not _take(best):
        return _set(card, state=WAITING, try_at=0)
    _set(card, state=MAKING, short_id=best["id"])
    try:
        ideas.edit(best["id"], plan_only=True)
        while quiet():  # a stream started meanwhile; making the video can wait
            sh.update_short_job(best["id"], status_message="Waiting until your stream is over")
            time.sleep(CHECK_SEC)
        ideas.render(best["id"])
    except live.PlanAway:
        _put_back(best["id"])
        _set(card, short_id="")
        raise
    except FileNotFoundError:
        if sh.get_short_job(best["id"]):
            raise
        log.info("Published video %s: its Short was deleted while it was being made", card)
    except Exception as e:  # said on the Short, like after his own yes
        ideas.edit_failed(best["id"], e)
    _set(card, state=DONE)


def step(quiet: Callable[[], bool] = lambda: False) -> bool:
    """Take the next published video. True when there was one."""
    with _LOCK:
        notice()
        if not is_on() or quiet():
            return False
        with with_db() as conn:
            row = row_to_dict(conn.execute(
                """SELECT s.*, p.roughcut_job_id FROM publish_shorts s JOIN producer_projects p ON p.id = s.card
                   WHERE s.state = ? AND s.try_at <= ? AND p.status = 'published' ORDER BY s.at LIMIT 1""", (WAITING, time.time())).fetchone())
        if not row:
            return False
        try:
            _one(row, quiet)
        except live.PlanAway as e:
            log.info("Published video %s waits for the Claude plan: %s", row["card"], e)
            again = row["tries"] + 1 < MOST_TRIES
            _set(row["card"], state=WAITING if again else FAILED, note=AWAY if again else "Your Claude plan didn't answer for hours.", try_at=time.time() + WAIT_SEC, tries=row["tries"] + 1)
        except Exception as e:
            log.warning("Published video %s: no Short: %s", row["card"], e)
            missing = isinstance(e, FileNotFoundError)
            _set(row["card"], state=FAILED, note="Its recording isn't where it was, so there's nothing to cut from." if missing else str(e)[:200])
        return True


def again(card: str) -> bool:
    with with_db() as conn:
        moved = conn.execute("UPDATE publish_shorts SET state = ?, note = '', try_at = 0, tries = 0 WHERE card = ? AND state IN (?, ?)", (WAITING, card, FAILED, WAITING)).rowcount
        conn.commit()
    return bool(moved)


def close(card: str) -> None:
    """He has read it. The line doesn't come back."""
    with with_db() as conn:
        conn.execute("UPDATE publish_shorts SET state = ? WHERE card = ? AND state = ?", (SEEN, card, FAILED))
        conn.commit()


def view(streaming: bool = False) -> dict:
    """What the top of To decide says. A Short that is being made is in the list itself, so it isn't repeated here."""
    ensure_table()
    with with_db() as conn:
        rows = rows_to_list(conn.execute(
            """SELECT s.card, s.state, s.note, p.title FROM publish_shorts s JOIN producer_projects p ON p.id = s.card
               WHERE s.state IN (?, ?, ?) ORDER BY s.at DESC""", (WAITING, FINDING, FAILED)).fetchall())
        made = conn.execute("SELECT COUNT(*) FROM publish_shorts WHERE short_id != ''").fetchone()[0]
    on = is_on()
    lines = [{**r, "note": r["note"] or ("Starts when your stream is over." if streaming and r["state"] == WAITING else "")} for r in rows if on or r["state"] == FAILED]
    return {"on": on, "lines": lines, "made": made}


def start(quiet: Callable[[], bool]) -> None:
    def loop() -> None:
        time.sleep(15)
        try:
            recover()
        except Exception:
            log.exception("Shorts from published videos: picking up again failed")
        while True:
            try:
                while step(quiet):
                    pass
            except Exception:
                log.exception("Shorts from published videos failed")
            time.sleep(CHECK_SEC)

    threading.Thread(target=loop, daemon=True, name="publish-shorts").start()
