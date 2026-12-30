"""Finished Shorts Tevis turns down, and what the next ones learn from it.

Rejecting means too much is wrong to be worth fixing. His reasons go to the AI step that can do something about them:
picking the moment, cutting it, or editing it with graphics. A Short or idea nobody answered for three days moves
out of the way by itself. That teaches nothing until he says why, because not getting to one isn't a verdict.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import Counter
from typing import Any, Optional

import cc_shorts as sh
from cc_config import config_transaction, load_config, save_config
from cc_db import rows_to_list, with_db

log = logging.getLogger("clipcutter")

REASONS = {
    "boring": "Not interesting enough",
    "no_take": "No real opinion in it",
    "old_news": "Old news by now",
    "bad_cut": "Starts or ends in the wrong place",
    "confusing": "Choppy or hard to follow",
    "graphics": "Graphics are off",
    "wrong": "Wrong numbers or words",
    "look": "Framing or layout is off",
}
PICK = ("boring", "no_take", "old_news")  # the moment itself was wrong, so his earlier yes to the idea no longer counts
STEPS = {"cut": ("boring", "no_take", "bad_cut", "confusing"), "edit": ("graphics", "wrong", "look", "confusing")}
WAIT_DAYS = 3
CHECK_SEC = 1800
LAST = 20          # Shorts the approval share looks at
_LESSON_CHARS = 2600


def _table() -> None:
    with with_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS short_rejects (
            short_id TEXT PRIMARY KEY, reasons TEXT DEFAULT '[]', note TEXT DEFAULT '', auto INTEGER DEFAULT 0, at REAL NOT NULL,
            was TEXT DEFAULT 'active', title TEXT DEFAULT '', take TEXT DEFAULT '', ticker TEXT DEFAULT '', facts TEXT DEFAULT '{}', made TEXT DEFAULT '')""")
        conn.commit()


def is_on() -> bool:
    return bool(load_config().get("shorts_move_after_wait", True))


@config_transaction
def set_on(on: bool) -> None:
    cfg = load_config()
    cfg["shorts_move_after_wait"] = bool(on)
    save_config(cfg)


def _line(text: Any, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _facts(job: dict) -> dict:
    """What it was like, so a reason can be matched to something the AI did."""
    spec, segments = job["spec"], job["spec"].get("segments") or []
    joins = sum(1 for a, b in zip(segments, segments[1:]) if not 0 <= float(b["start"]) - float(a["end"]) < 1.5)
    return {"seconds": round(float((job.get("render_meta") or {}).get("duration_sec") or spec.get("duration_est_sec") or 0)), "joins": joins,
            "graphics": sum(1 for b in spec.get("beats") or [] if (b or {}).get("kind", "motion") == "motion"), "layout": job.get("layout") or "",
            "opens": _line(spec.get("hook_line"), 160), "ends": _line(spec.get("closing_line"), 160)}


def _keep(conn, job: dict, reasons: list[str], note: str, auto: bool, was: str) -> None:
    conn.execute("INSERT OR REPLACE INTO short_rejects (short_id, reasons, note, auto, at, was, title, take, ticker, facts, made) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                 (job["id"], json.dumps(reasons), note, int(auto), time.time(), was, job["title"], _line(job["spec"].get("take_summary") or job["spec"].get("hook_line"), 220),
                  job["ticker"], json.dumps(_facts(job)), job["created_at"]))


def reject(short_id: str, reasons: list[str], note: str = "") -> Optional[dict]:
    """His no to a Short, or his reasons for one that already moved here. None when it is gone."""
    if any(r not in REASONS for r in reasons):
        raise ValueError("Unknown reason")
    _table()
    job = sh.get_short_job(short_id)
    if not job or job["lifecycle_stage"] in ("idea", "passed"):
        return None
    if job["status"] == "rendering":
        raise ValueError("This Short is being made. Try again when it's done.")
    reasons = [r for r in REASONS if r in reasons]
    with with_db() as conn:
        if job["lifecycle_stage"] == "rejected":  # only says why, and stays where it is
            conn.execute("UPDATE short_rejects SET reasons = ?, note = ? WHERE short_id = ?", (json.dumps(reasons), _line(note, 300), short_id))
        else:
            conn.execute("UPDATE short_jobs SET lifecycle_stage = 'rejected', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (short_id,))
            _keep(conn, job, reasons, _line(note, 300), False, job["lifecycle_stage"])
        conn.commit()
    return sh.get_short_job(short_id)


def forget(short_id: str) -> None:
    """It is back in play, so it no longer counts as a no."""
    _table()
    with with_db() as conn:
        conn.execute("DELETE FROM short_rejects WHERE short_id = ?", (short_id,))
        conn.commit()


def bring_back(short_id: str) -> Optional[dict]:
    """Back to where it was, with three new days."""
    _table()
    with with_db() as conn:
        row = conn.execute("SELECT was FROM short_rejects WHERE short_id = ?", (short_id,)).fetchone()
        moved = conn.execute("UPDATE short_jobs SET lifecycle_stage = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND lifecycle_stage = 'rejected'",
                             (row["was"] if row else "active", short_id)).rowcount
        if moved:
            conn.execute("DELETE FROM short_rejects WHERE short_id = ?", (short_id,))
        conn.commit()
    return sh.get_short_job(short_id) if moved else None


def sweep(days: float = WAIT_DAYS) -> int:
    """Move what has waited too long. Changing or making a Short starts its days again. Shorts he edited himself never move."""
    if not is_on():
        return 0
    _table()
    moved = 0
    old = f"updated_at <= datetime('now', '-{float(days)} days')"
    with with_db() as conn:
        rows = rows_to_list(conn.execute(
            f"""SELECT * FROM short_jobs WHERE {old} AND status != 'rendering' AND source_kind != 'edited_short'
                AND COALESCE(NULLIF(lifecycle_stage, ''), 'active') IN ('active', 'idea')
                AND NOT (COALESCE(posted_yt, 0) OR COALESCE(posted_ig, 0) OR COALESCE(posted_tt, 0) OR COALESCE(posted_x, 0))""").fetchall())
        for job in map(sh._hydrate_short_row, rows):
            was = job["lifecycle_stage"]
            if conn.execute(f"UPDATE short_jobs SET lifecycle_stage = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND {old} AND status != 'rendering'",
                            ("passed" if was == "idea" else "rejected", job["id"])).rowcount:
                _keep(conn, job, [], "", True, was)
                moved += 1
        conn.commit()
    if moved:
        log.info("Shorts: %d moved out of the way after %s days without an answer", moved, days)
    return moved


def _rows(where: str = "") -> list[dict]:
    _table()
    with with_db() as conn:
        rows = rows_to_list(conn.execute(f"SELECT * FROM short_rejects {where} ORDER BY at DESC LIMIT 200").fetchall())
    return [{**r, "reasons": [x for x in json.loads(r["reasons"] or "[]") if x in REASONS], "facts": json.loads(r["facts"] or "{}"), "auto": bool(r["auto"])} for r in rows]


def timed_out() -> set[str]:
    """Ideas that moved because the days were up."""
    return {r["short_id"] for r in _rows("WHERE was = 'idea' AND auto = 1")}


def _approved() -> list[dict]:
    """Shorts ClipCutter made that he approved, newest first."""
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM short_jobs WHERE lifecycle_stage IN ('scheduled', 'posted') AND source_kind != 'edited_short' "
                                         "ORDER BY created_at DESC LIMIT 60").fetchall())
    return [sh._hydrate_short_row(r) for r in rows]


def share() -> dict:
    """How many of the latest Shorts he approved, next to the ones before, and what he says is wrong most."""
    no = _rows("WHERE was != 'idea'")
    settled = [y for _, y in sorted([(r["made"], 0) for r in no] + [(j["created_at"], 1) for j in _approved()], reverse=True)]
    now, before = settled[:LAST], settled[LAST:2 * LAST]
    why = Counter(x for r in no[:LAST] for x in r["reasons"]).most_common(3)
    return {"of": len(now), "yes": sum(now), "before": {"of": len(before), "yes": sum(before)} if len(before) == LAST else None,
            "why": [{"reason": REASONS[k], "times": n} for k, n in why if n > 1]}


def view() -> dict:
    return {"on": is_on(), "days": WAIT_DAYS, "reasons": list(REASONS.items()), "share": share(),
            "rows": {r["short_id"]: {k: r[k] for k in ("reasons", "note", "auto", "at")} for r in _rows("WHERE was != 'idea'")}}


def picked_wrong() -> list[dict]:
    """Rejected Shorts where the moment itself was the problem."""
    return [r for r in _rows("WHERE was != 'idea'") if any(x in PICK for x in r["reasons"])]


def pick_nos() -> dict[str, str]:
    """{short id: why} for ideas he liked whose finished Short then turned out not to be worth it."""
    return {r["short_id"]: " ".join([*(f"{REASONS[x]}." for x in r["reasons"] if x in PICK), *([f'He wrote: {r["note"]}'] if r["note"] else [])])
            for r in picked_wrong()}


def lessons(step: str) -> str:
    """What he turned down and why, for the AI that cuts ("cut") or edits ("edit") the next Short. Empty until he gave a reason."""
    mine = STEPS[step]
    no = [r for r in _rows("WHERE was != 'idea'") if any(x in mine for x in r["reasons"]) or (r["note"] and not r["reasons"])][:12]
    if not no:
        return ""

    def like(f: dict) -> str:
        if step == "edit":
            return f"{f.get('seconds')} seconds, {f.get('graphics')} graphics, layout {f.get('layout')}"
        return f"{f.get('seconds')} seconds, {f.get('joins')} jumps in the recording. Opened: \"{f.get('opens')}\" Ended: \"{f.get('ends')}\""

    counts = Counter(x for r in no for x in r["reasons"] if x in mine)
    out = ["\nSHORTS TEVIS REJECTED (newest first). A rejected Short had too much wrong to be worth fixing, so not repeating this comes before everything else about style:"]
    if counts:
        out.append("What went wrong most: " + ", ".join(f"{REASONS[k].lower()} ({n} of {len(no)})" for k, n in counts.most_common()) + ".")
    for r in no:
        why = "; ".join(REASONS[x] for x in r["reasons"] if x in mine)
        note = f' He wrote: "{r["note"]}"' if r["note"] else ""
        out.append(f"- \"{_line(r['title'], 70)}\": {why or 'rejected'}.{note} It was {like(r['facts'])}.")
        if sum(map(len, out)) > _LESSON_CHARS - 700:
            break
    good = [f"- \"{_line(j['title'], 70)}\": {like(_facts(j))}." for j in _approved()[:2]]
    if good:
        out += ["For comparison, he approved these:", *good]
    out.append("Learn the pattern. The companies and topics above are not off limits, and none of their words or facts belong in this Short.\n")
    return "\n".join(out)


def start() -> None:
    def loop() -> None:
        time.sleep(20)
        while True:
            try:
                sweep()
            except Exception:
                log.exception("Shorts: moving old ones failed")
            time.sleep(CHECK_SEC)

    threading.Thread(target=loop, daemon=True, name="short-rejects").start()
