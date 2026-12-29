"""Shorts straight from a stream: every Potential Clip he marked becomes a draft, without going through Clips.

This only connects what already exists. cc_autocut cuts the marks, cc_live_shorts joins the ones about the same thing and
drafts a Short from each, cc_short_ideas takes his yes or no. Here is which streams should be drafted, where each topic
stands, and why something is waiting. It drafts with his Claude plan only: when that isn't available it waits and says so.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable, Optional

import cc_live_shorts as live
import cc_short_ideas as ideas
import cc_shorts as sh
from cc_autolive import get_saved_settings
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log

YES, UNSAID, NO = 1, 0, -1
CHECK_SEC, PLAN_WAIT_SEC, MOST_TRIES = 15, 30 * 60, 8
PLAN_NAME = "your Claude plan"
PLAN_AWAY = "Your Claude plan can't be used right now. Your drafts are waiting and it tries again by itself."


def ensure_table() -> None:
    with with_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS show_shorts (
            show_id TEXT PRIMARY KEY, want INTEGER DEFAULT 0, failed_json TEXT DEFAULT '{}', hold TEXT DEFAULT '',
            try_at REAL DEFAULT 0, tries INTEGER DEFAULT 0, seen_task TEXT DEFAULT '')""")
        conn.commit()


def _state(show_id: str) -> dict:
    ensure_table()
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM show_shorts WHERE show_id = ?", (show_id,)).fetchone())
    row = row or {"show_id": show_id, "want": UNSAID, "failed_json": "{}", "hold": "", "try_at": 0, "tries": 0, "seen_task": ""}
    return {**row, "failed": json.loads(row["failed_json"] or "{}")}


def _save(show_id: str, **fields: Any) -> None:
    ensure_table()
    if "failed" in fields:
        fields["failed_json"] = json.dumps(fields.pop("failed"))
    with with_db() as conn:
        conn.execute("INSERT OR IGNORE INTO show_shorts (show_id) VALUES (?)", (show_id,))
        conn.execute(f"UPDATE show_shorts SET {', '.join(k + ' = ?' for k in fields)} WHERE show_id = ?", (*fields.values(), show_id))
        conn.commit()


def wanted(show_id: str) -> bool:
    """He asked for Shorts from this stream, so its marks are cut even when automatic cutting would leave it alone."""
    return _state(show_id)["want"] == YES


def want(show_id: str) -> None:
    _save(show_id, want=YES, failed={}, hold="", try_at=0, tries=0)


def stop(show_id: str) -> None:
    """No more drafts from this stream. Clips and drafts that exist stay."""
    _save(show_id, want=NO, hold="", try_at=0)


def cutting_started(session_id: str) -> None:
    """Automatic cutting picked up a stream. Its Shorts follow, unless he said no or switched that off."""
    with with_db() as conn:
        show = conn.execute("SELECT id FROM shows WHERE generated_session_id = ?", (session_id,)).fetchone()
    if show and get_saved_settings().get("auto_draft_shorts") and _state(show["id"])["want"] == UNSAID:
        want(show["id"])


def _key(clips: list[str]) -> str:
    return "|".join(sorted(clips))


def _learn(show_id: str, session_id: str) -> dict:
    """Write down what went wrong in the last round of drafts, once."""
    state, task = _state(show_id), live.running(session_id)
    if not task or task["status"] == "running" or task["task_id"] == state["seen_task"]:
        return state
    news: dict[str, Any] = {"seen_task": task["task_id"], "failed": dict(state["failed"])}
    result = task.get("result") or {}
    again = state["want"] == YES and state["tries"] + 1 < MOST_TRIES
    away = again and any(f.get("plan") for f in result.get("failed") or [])
    for f in result.get("failed") or []:
        if not (away and f.get("plan")):
            news["failed"][_key(f["clips"])] = f["why"]
    if away:
        news.update(hold=PLAN_AWAY, try_at=time.time() + PLAN_WAIT_SEC, tries=state["tries"] + 1)
    elif result.get("made"):
        news.update(hold="", try_at=0, tries=0)
    _save(show_id, **news)
    return _state(show_id)


def advance(show: dict, streaming: bool = False) -> None:
    """Draft whatever is cut and not drafted yet."""
    session_id = show.get("generated_session_id") or ""
    if not session_id or streaming:
        return
    task = live.running(session_id)
    if task and task["status"] == "running":
        return
    state = _learn(show["id"], session_id)
    if state["want"] != YES or state["try_at"] > time.time():
        return
    left = [g for g in live.plan(session_id) if not g["drafts"] and _key(g["clips"]) not in state["failed"]]
    todo = [g["clips"] for g in left if g["ready"]]
    if todo and live.ai_in_use()["name"] != PLAN_NAME:
        _save(show["id"], hold=PLAN_AWAY, try_at=time.time() + PLAN_WAIT_SEC)
    elif todo:
        _save(show["id"], hold="", try_at=0)
        live.start(session_id, todo, plan_only=True)
    elif not _still_cutting(session_id) and all(any(c["status"] == "error" for c in _clips_of(session_id, g["clips"])) for g in left):
        _save(show["id"], want=UNSAID)  # finished, or what is left can't be cut


def _still_cutting(session_id: str) -> bool:
    """Automatic cutting still has tries left for these clips."""
    with with_db() as conn:
        return bool(conn.execute("SELECT 1 FROM auto_cut WHERE session_id = ? AND state IN ('waiting', 'cutting')", (session_id,)).fetchone())


def one(show: dict, clips: list[str]) -> str:
    """He pressed the button on one topic. Returns what is in the way, or ""."""
    session_id = show.get("generated_session_id") or ""
    task = live.running(session_id) if session_id else None
    if task and task["status"] == "running":
        return "Another draft is being written. Try again when it's done."
    group = next((g for g in live.plan(session_id) if _key(g["clips"]) == _key(clips)), None) if session_id else None
    if not group or not group["ready"]:
        return "This one isn't cut yet."
    state = _learn(show["id"], session_id)
    _save(show["id"], failed={k: v for k, v in state["failed"].items() if k != _key(clips)}, tries=0)
    if live.ai_in_use()["name"] != PLAN_NAME:
        return "Your Claude plan can't be used right now. Try again later."
    live.start(session_id, [group["clips"]], plan_only=True)
    return ""


# ---------- What the page shows ----------

def _clips_of(session_id: str, ids: list[str]) -> list[dict]:
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT id, status, error_text FROM clips WHERE session_id = ?", (session_id,)).fetchall())
    return [r for r in rows if r["id"] in ids]


def _short(job: dict) -> dict:
    """A Short he said yes to, as far as this page needs it."""
    meta, stage = job.get("render_meta") or {}, job["lifecycle_stage"]
    held = sum(1 for h in meta.get("held") or [] if not (h.get("no_prices") or h.get("empty")))
    seen = len([i for i in (meta.get("visual_qa") or {}).get("issues") or [] if i.get("category") != "unverified_fact"])
    notes = ([f"{held} graphic{' is' if held == 1 else 's are'} left out until you confirm the number or quote."] if held else []) + \
            ([f"The automatic check found {seen} thing{'' if seen == 1 else 's'} to look at."] if seen else [])
    status = job["status"]
    state = "making" if status == "rendering" else "error" if status == "error" else "rejected" if stage == "rejected" else "approved" if stage != "active" else \
        "ready" if status == "ready" and job.get("output_mp4_path") else "making" if status == "draft" and not job.get("output_mp4_path") else "ready"
    return {"id": job["id"], "title": job["title"], "ticker": job["ticker"], "state": state, "progress": round(float(job.get("progress") or 0)),
            "text": job.get("error_text") if state == "error" else job.get("status_message") or "", "notes": notes if state == "ready" else [],
            "seconds": float(meta.get("duration_sec") or job["spec"].get("duration_est_sec") or 0),
            "version": f"{meta.get('elapsed_sec', '')}-{meta.get('file_size_mb', '')}"}


def topics(show: dict, specs: Callable[[], list[dict]], cutting: Optional[dict]) -> dict:
    """{"rows": [{clips, names, start, seconds, state, text, ...}], "on", "hold", "busy"} for one ended stream."""
    session_id = show.get("generated_session_id") or ""
    state = _learn(show["id"], session_id) if session_id else _state(show["id"])
    working = bool(cutting and cutting["state"] in ("waiting", "cutting"))
    on = state["want"] == YES or (state["want"] == UNSAID and working and bool(get_saved_settings().get("auto_draft_shorts")))
    rows: list[dict] = []
    if not session_id or not live._clips(session_id):
        marks = [{"id": f"mark{i}", "note": s["note"], "start_seconds": max(0, s["center"] - s["duration"] // 2),
                  "end_seconds": s["center"] + s["duration"] // 2} for i, s in enumerate(specs())]
        text = "Starts within a minute." if on and not cutting else ""  # why cutting waits is on the page already
        for g in live.groups(marks):
            rows.append({"clips": [], "key": g[0]["id"], "names": [c["note"] for c in g], "start": g[0]["start_seconds"],
                         "seconds": max(c["end_seconds"] for c in g) - g[0]["start_seconds"], "state": "waiting", "text": ""})
        return {"rows": rows, "on": on, "hold": state["hold"] or text, "busy": on or working}
    task = live.running(session_id)
    busy = bool(task and task["status"] == "running")
    answers = ideas._card_answers()
    for g in live.plan(session_id):
        key, clips = _key(g["clips"]), _clips_of(session_id, g["clips"])
        row = {"clips": g["clips"], "key": key, "names": g["names"], "start": g["start"], "seconds": g["seconds"], "state": "clip", "text": ""}
        jobs = [j for j in (sh.get_short_job(d["id"]) for d in g["drafts"]) if j]
        job = next((j for j in reversed(jobs) if j["lifecycle_stage"] != "passed"), jobs[-1] if jobs else None)
        bad = next((c for c in clips if c["status"] == "error"), None)
        if busy and _key(task.get("now") or []) == key:
            row.update(state="writing", text=task["message"].split(": ", 1)[-1])
        elif job and job["lifecycle_stage"] in ("idea", "passed"):
            row.update(state="draft" if job["lifecycle_stage"] == "idea" else "passed", draft=ideas._card(job, answers))
        elif job:
            made = _short(job)
            row.update(state=made["state"], text=made["text"], short=made)
        elif bad:
            row.update(state="stopped", text=bad["error_text"] or "This clip couldn't be cut.", bad=bad["id"])
        elif not g["ready"]:
            row.update(state="cutting")
        elif key in state["failed"]:
            row.update(state="failed", text=state["failed"][key])
        elif on or (busy and any(_key(w) == key for w in task.get("wanted") or [])):
            row.update(state="next")
        rows.append(row)
    moving = busy or any(r["state"] in ("cutting", "making", "next", "writing") for r in rows)
    return {"rows": rows, "on": on, "hold": state["hold"], "busy": moving}


# ---------- In the background ----------

def tick(streaming: bool) -> None:
    ensure_table()
    with with_db() as conn:
        shows = rows_to_list(conn.execute(
            "SELECT s.id, s.generated_session_id FROM shows s JOIN show_shorts w ON w.show_id = s.id "
            "WHERE w.want = ? AND COALESCE(s.generated_session_id, '') != ''", (YES,)).fetchall())
    for show in shows:
        advance(show, streaming)


def start(streaming: Callable[[], bool]) -> None:
    def loop() -> None:
        while True:
            time.sleep(CHECK_SEC)
            try:
                tick(streaming())
            except Exception:
                log.exception("Shorts from a stream: check failed")

    threading.Thread(target=loop, daemon=True, name="show-shorts").start()
