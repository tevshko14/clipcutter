"""Where viewers leave: YouTube's own curve of who is still watching, for every upload, next to the usual one.

YouTube cuts each upload into 100 parts and says for each how many watched it, compared with its views. A part that is
watched twice counts twice, so it can rise. The curve is read once an upload is a few days old and again until it settles.
No AI here.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import statistics
import threading
import time
from typing import Any, Callable

import cc_numbers as numbers
import cc_opening
import cc_youtube as youtube
from cc_advice import ENOUGH, _day, since
from cc_db import with_db

log = logging.getLogger("clipcutter.leave")

PARTS = 100
MARK = {"Video": 30, "Livestream": 300, "Short": 5}  # the seconds that make the opening
FIRST = 3        # days until YouTube has worked out the first numbers
AGAIN = 7        # days between two looks at one upload
DONE = 28        # days after which a curve hardly changes
EVERY = 6 * 3600
WIDE = 2         # a drop is measured over this many parts more
BEFORE = 8       # and from the lowest of this many before it, so the end of a part watched twice isn't one
LOST, TWICE = 0.04, 2.0  # a drop that counts: this share of those still there, and this many times the usual loss there

_BUSY = threading.Lock()
_now: dict[str, Any] = {"done": 0, "of": 0, "error": "", "kind": ""}
_started = False


def _tables() -> None:
    with with_db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS channel_curves (video TEXT PRIMARY KEY, at REAL, day TEXT, watch TEXT, beside TEXT)")
        conn.commit()


# ---------- reading ----------

def due(vs: list[dict], today: dt.date) -> list[dict]:
    """Uploads whose curve is missing or not final, videos first and the newest first."""
    _tables()
    with with_db() as conn:
        read = {r["video"]: (dt.date.fromisoformat(r["day"]), r["watch"] != "[]") for r in conn.execute("SELECT video, day, watch FROM channel_curves").fetchall()}
    out = []
    for v in vs:
        day = _day(v)
        if not since(today) <= day <= today - dt.timedelta(days=FIRST) or not v.get("views"):
            continue
        last, full = read.get(v["id"], (None, False))
        if last is None or (today - last).days >= (AGAIN if full else 1) and (not full or (last - day).days < DONE):
            out.append(v)
    return sorted(out, key=lambda v: (numbers.TYPES.index(v["type"]), -_day(v).toordinal()))


def fetch(v: dict, today: dt.date, ask: Callable[..., dict] = youtube._ask) -> bool:
    rows = youtube.report(ask, startDate=(_day(v) - dt.timedelta(days=1)).isoformat(), endDate=today.isoformat(), dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio,relativeRetentionPerformance", filters=f"video=={v['id']}")
    rows.sort(key=lambda r: r["elapsedVideoTimeRatio"])
    if len(rows) != PARTS:  # nothing yet, or not what is expected: better no curve than a wrong one
        if rows:
            log.warning("YouTube sent %d parts instead of %d for %s", len(rows), PARTS, v["id"])
        rows = []
    with with_db() as conn:
        conn.execute("INSERT OR REPLACE INTO channel_curves (video, at, day, watch, beside) VALUES (?,?,?,?,?)",
                     (v["id"], time.time(), today.isoformat(), json.dumps([r["audienceWatchRatio"] for r in rows]), json.dumps([r["relativeRetentionPerformance"] for r in rows])))
        conn.commit()
    return bool(rows)


def read(vs: list[dict], today: dt.date, ask: Callable[..., dict] = youtube._ask, sleep: Callable[[float], None] = time.sleep) -> int:
    """Read every curve that is due, one after the other. Stops at the first refusal."""
    if not _BUSY.acquire(blocking=False):
        return 0
    try:
        todo = due(vs, today)
        _now.update(done=0, of=len(todo), error="", kind="")
        got = 0
        for v in todo:
            got += fetch(v, today, ask)
            _now["done"] += 1
            if _now["done"] == ENOUGH and not got and not _any():  # five uploads without a single curve: this isn't his channel
                with with_db() as conn:
                    conn.execute("DELETE FROM channel_curves")
                    conn.commit()
                raise youtube.Refused("channel", "YouTube has no numbers for your videos under this sign-in. If your account has more than one channel, sign in again and pick the right one.")
            sleep(0.3)
        numbers._state("curves_read", str(time.time()))
        return len(todo)
    except youtube.Refused as e:
        _now.update(error=str(e), kind=e.kind)
        if e.kind == "login":
            youtube.forget()
        return _now["done"]
    finally:
        _now["of"] = 0
        numbers._state("curves_tried", str(time.time()))
        _BUSY.release()


def _any() -> bool:
    with with_db() as conn:
        return conn.execute("SELECT 1 FROM channel_curves WHERE watch != '[]' LIMIT 1").fetchone() is not None


def begin_loop(videos: Callable[[], list[dict]], today: Callable[[], dt.date], sleep: Callable[[float], None] = time.sleep) -> None:
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        while True:
            sleep(90)
            try:
                if youtube.connected() and time.time() - float(numbers._state("curves_tried") or 0) >= EVERY:
                    read(videos(), today())
            except Exception as e:
                log.warning("The curves couldn't be read: %s", str(e)[:160])

    threading.Thread(target=loop, daemon=True, name="channel-curves").start()


# ---------- comparing ----------

def at(curve: list[float], sec: float, length: float) -> float | None:
    """How many were still watching at a second."""
    return curve[min(PARTS - 1, int(sec * PARTS / length))] if length and sec < length else None


def moments(curve: list[float], usual: list[float], length: float, mark: float) -> tuple[list[dict], list[dict]]:
    """Where clearly more left than usually do at that point, and what was watched again. Not the opening or the goodbye."""
    drops, again = [], []
    for i in range(int(min(mark / length, 0.5) * PARTS) + 1 if length else PARTS, PARTS - 5 - WIDE):
        low = min(range(max(0, i - BEFORE), i + 1), key=lambda j: (curve[j], -j))
        if not curve[low] or not usual[i] or not usual[low]:
            continue
        gone = 1 - curve[i + WIDE] / curve[i]
        lost, normal = 1 - curve[i + WIDE] / curve[low], max(0.0, 1 - usual[i + WIDE] / usual[low])
        if lost >= LOST and lost >= TWICE * normal:
            step = max(range(i, i + WIDE), key=lambda j: curve[j] - curve[j + 1])  # the steepest one is the moment itself
            drops.append({"i": step, "sec": round((step + 1) * length / PARTS), "lost": lost, "usual": normal})
        elif -gone >= LOST and usual[i + WIDE] <= usual[i] * (1 + LOST / 2):
            again.append({"i": i + WIDE, "sec": round((i + WIDE) * length / PARTS), "more": -gone})

    def top(found: list[dict], by: str, n: int) -> list[dict]:
        kept: list[dict] = []
        for m in sorted(found, key=lambda m: -m[by]):
            if len(kept) < n and all(abs(m["i"] - k["i"]) > 2 * WIDE for k in kept):
                kept.append(m)
        return sorted(kept, key=lambda m: m["i"])
    return top(drops, "lost", 3), top(again, "more", 2)


def page(vs: list[dict], today: dt.date, kind: str) -> dict:
    """Every upload of one kind with its curve, the usual one, and the moments that differ."""
    _tables()
    with with_db() as conn:
        curves = {r["video"]: r for r in map(dict, conn.execute("SELECT * FROM channel_curves WHERE watch != '[]'").fetchall())}
    mine = [v for v in vs if v["type"] == kind and since(today) <= _day(v) <= today]
    have = [(v, json.loads(curves[v["id"]]["watch"]), json.loads(curves[v["id"]]["beside"])) for v in sorted(mine, key=_day, reverse=True) if v["id"] in curves and v["sec"]]
    mark, out = MARK[kind], []
    mid = lambda xs: statistics.median(xs) if len(xs) >= ENOUGH else None
    for v, curve, beside in have:
        rest = [(o, c) for o, c, _ in have if o is not v]
        usual = [statistics.median(c[i] for _, c in rest) for i in range(PARTS)] if len(rest) >= ENOUGH else None
        drops, again = moments(curve, usual, v["sec"], mark) if usual else ([], [])
        out.append({"id": v["id"], "title": v["title"], "label": v["ticker"], "date": v["date"], "sec": v["sec"], "curve": curve, "usual": usual, "drops": drops, "again": again,
                    "start": at(curve, mark, v["sec"]), "start_usual": mid([x for o, c in rest for x in [at(c, mark, o["sec"])] if x is not None]), "half": curve[PARTS // 2], "half_usual": mid([c[PARTS // 2] for _, c in rest]),
                    "beside": statistics.median(beside), "day": curves[v["id"]]["day"]})
    over = None
    if kind == "Video":
        try:
            over = cc_opening.add(out, vs)
        except Exception as e:  # the marks are an extra: the curves are there without them
            log.warning("The openings couldn't be marked: %s", str(e)[:160])
    whole = [statistics.median(c[i] for _, c, _ in have) for i in range(PARTS)] if len(have) > ENOUGH else None
    return {"uploads": out, "over": over, "usual": whole, "mark": mark, "start": mid([u["start"] for u in out if u["start"] is not None]), "half": mid([u["half"] for u in out]), "beside": mid([u["beside"] for u in out]),
            "missing": len(mine) - len(out), "young": sum(_day(v) > today - dt.timedelta(days=FIRST) for v in mine), "since": since(today).isoformat(), "enough": ENOUGH + 1, "read": float(numbers._state("curves_read") or 0) or None,
            "login": youtube.status(), "work": dict(_now)}
