"""What to do next on the channel: a few moves for the week, where each stock is heading, and what a new video may bring.

cc_advice says how a stock does next to the others. This looks at its direction, so an old run doesn't pass for a current
one, and turns both into moves. Everything is judged on watch hours, which YouTube never changed how it counts, so years
can be compared. Every rule here only uses what was known before the day it speaks for, so it can be replayed. No AI.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import statistics
import time
from collections import defaultdict
from typing import Callable, Iterable

import cc_advice as advice
import cc_fans as fans
import cc_numbers as numbers
import cc_plans as plans
from cc_advice import ENOUGH, FEW, SETTLED, _day
from cc_channel import NOT_STOCKS, name
from cc_db import with_db

LAST, BEFORE = 3, 4         # uploads that say where a stock is now, and the ones they are held against
COOLING, RISING = 0.7, 1.43  # times the ones before. Replayed on his last year, the next video agreed about 4 times out of 5, and over two years the next livestream did too.
CURRENT = 120               # days after which a stock's last video says nothing about now
SHOWN = 730                 # days of uploads a stock's line shows
PEAK = 5                    # uploads in a row that make a peak, so one hit isn't one
REST = 7                    # days without a video before a good stock is due
MOST = 4                    # moves a week
BACK = 120                  # days of uploads a range is worked out from
OWN = 4                     # a stock's own uploads that count in its range
UNNAMED = NOT_STOCKS | {"OTHER LIVE"}  # labels that hold a bit of everything, so they have no direction worth a highlight
STORY_REST = {"interview": 30, "money": 14}
STORIES: dict[str, Callable[[str], bool]] = {
    "interview": lambda t: bool(re.search(r"\bI asked\b|\binterview\b|\bexclusive\b", t, re.I)),
    "money": lambda t: bool(re.search(r"\bI(?:'m|’m|m| am)?\s+(?:just\s+)?(?:bought|sold|buying|selling|doubling)\b|\bI (?:quietly |finally )?(?:bought|sold)\b|\bmy (?:\S+ ){0,2}(?:position|trade)\b|\bI['’]d (?:buy|double)\b", t, re.I)
    and not re.search(r"\b(five|5) stocks\b", t, re.I)),
}
STORY_GOOD = 1.25           # times what its stock was good for, and three out of four above it, before a kind of story is a move
PLANS = ("series", "earnings")  # these have a date and come from cc_plans
POOR_MOVE = 5               # followed moves of a kind after which a bad record stops it


def _mid(xs: Iterable[float]) -> float:
    return statistics.median(xs)


def _videos(vs: list[dict], before: dt.date | None = None, kind: str = "Video") -> list[dict]:
    """His videos (or livestreams) with watch hours, oldest first, only the ones that had settled by `before`."""
    out = [{**v, "day": _day(v), "stock": name(v["ticker"])} for v in vs if v.get("type", "Video") == kind and v.get("watch")]
    if before:
        out = [v for v in out if before - v["day"] >= advice.settled(kind)]
    return sorted(out, key=lambda v: v["day"])


def _standing(done: list[dict], today: dt.date) -> dict[str, dict]:
    """How every stock did next to the others in the last months, by the rule of cc_advice. Older ones don't count, however good they were."""
    by = defaultdict(list)
    for v, _, t in advice.beside([v for v in done if (today - v["day"]).days <= BACK]):
        by[v["stock"]].append((v, t))
    out = {}
    for stock, of in by.items():
        lean, ratio, above = advice.judge("Video", [t for _, t in of])
        out[stock] = {"n": len(of), "ratio": ratio, "above": above, "lean": lean, "watch": _mid([v["watch"] for v, _ in of])}
    return out


# ---------- where a stock is heading ----------

def heading(of: list[dict], today: dt.date, fresh: Iterable[dict] = ()) -> dict:
    """Rising, steady or cooling, from one stock's settled uploads (oldest first). fresh: its newer ones, whose hours can still only grow."""
    w = [v["watch"] for v in of]
    out = {"way": "", "now": _mid(w[-LAST:]) if len(w) >= LAST else None, "was": None, "times": None, "peak": None}
    if len(w) >= PEAK:
        runs = [(_mid(w[i:i + PEAK]), i) for i in range(len(w) - PEAK + 1)]
        top, i = max(runs)
        out["peak"] = {"watch": top, "from": of[i]["day"].isoformat(), "to": of[i + PEAK - 1]["day"].isoformat(), "now": i + PEAK == len(w)}
    if len(w) < LAST + BEFORE:
        return out
    out["was"] = _mid(w[-LAST - BEFORE:-LAST])
    out["times"] = out["now"] / out["was"]
    if out["peak"] and out["was"] > out["peak"]["watch"]:  # a run of four that no run of five reached
        out["peak"] = {"watch": out["was"], "from": of[-LAST - BEFORE]["day"].isoformat(), "to": of[-LAST - 1]["day"].isoformat(), "now": False}
    if (today - of[-1]["day"]).days > CURRENT:
        out["way"] = "quiet"
    elif out["times"] <= COOLING and not any(v["watch"] > COOLING * out["was"] for v in fresh):
        out["way"] = "cooling"
    elif out["times"] >= RISING:
        out["way"] = "rising"
    else:
        out["way"] = "steady"
    return out


def trends(vs: list[dict], today: dt.date, read: dt.date, kind: str = "Video", every: bool = False) -> dict[str, dict]:
    """Where each stock (or show) is heading. every: also the labels that are no stock, and the ones with nothing old enough to count."""
    by, new = defaultdict(list), defaultdict(list)
    for v in _videos(vs, kind=kind):
        if v["day"] <= today:
            (by if min(today, read) - v["day"] >= advice.settled(kind) else new)[v["stock"]].append(v)
    for t in new if every else ():
        by[t]
    return {t: {**heading(of, today, new[t]), "n": len(of), "last": max(v["day"] for v in [*of, *new[t]]).isoformat(),
                "fresh": [{"id": v["id"], "title": v["title"], "date": v["day"].isoformat(), "watch": v["watch"]} for v in new[t]],
                "dots": [{"id": v["id"], "title": v["title"], "date": v["day"].isoformat(), "watch": v["watch"]} for v in of if (today - v["day"]).days <= SHOWN]} for t, of in by.items() if every or t not in NOT_STOCKS}


def lines(vs: list[dict], today: dt.date, read: dt.date, kind: str) -> dict:
    """Every stock with a video in the time the lines show, or every show with a livestream. older: how many labels only have older ones."""
    every = mark(trends(vs, today, read, kind, every=True), vs, today, read, kind)
    rows = {}
    for t, h in every.items():
        of = h["dots"] + h["fresh"]
        if of:
            if h["peak"] and (today - _day({"date": h["last"]})).days > CURRENT:
                h["peak"]["now"] = False  # its best run was its last one, but that is long ago
            rows[t] = {**h, "shown": len(of), "before": h["n"] - len(h["dots"]), "named": t not in UNNAMED, "few": _mid([d["watch"] for d in of]) if h["now"] is None else None}
    return {"rows": rows, "older": len(every) - len(rows), "called": _once(f"called {kind}", vs, today, lambda: called(vs, today, read, kind))}


def mark(ways: dict[str, dict], vs: list[dict], today: dt.date, read: dt.date, kind: str = "Video") -> dict[str, dict]:
    """Every dot of the lines with how it did next to the usual video of the weeks around it, the same as Videos by stock says."""
    times = {v["id"]: t for v, _, t in advice.beside(_videos(vs, min(today, read), kind))}
    times |= {v["id"]: t for r in advice.labels(vs, kind, today, read).values() for v, _, t in r["of"]}
    for h in ways.values():
        for d in h["dots"]:
            d["times"] = times.get(d["id"])
    return ways


def called(vs: list[dict], today: dt.date, read: dt.date, kind: str = "Video") -> dict[str, dict]:
    """How often a stock's next video agreed when this rule would have called it rising or cooling, over the last year."""
    by, out = defaultdict(list), {k: {"n": 0, "right": 0} for k in ("rising", "cooling")}
    for v in _videos(vs, min(today, read), kind):
        own = [u for u in by[v["stock"]] if v["day"] - u["day"] >= advice.settled(kind)]
        by[v["stock"]].append(v)
        if v["stock"] in UNNAMED or (today - v["day"]).days > 365 or not own:
            continue
        h = heading(own, v["day"])
        if h["way"] in out:
            out[h["way"]]["n"] += 1
            out[h["way"]]["right"] += v["watch"] > h["was"] if h["way"] == "rising" else v["watch"] < h["was"]
    return out


# ---------- what a new video may bring ----------

def _center(stock: str, past: list[dict]) -> float | None:
    """The middle of what a video about this stock may bring: its own last few, pulled toward what a stock brings here."""
    if len(past) < advice.NEEDED:
        return None
    by = defaultdict(list)
    for v in past:
        by[v["stock"]].append(v["watch"])
    own = by.get(stock, [])[-OWN:]
    return math.exp((math.log(_mid([_mid(x) for x in by.values()])) + sum(map(math.log, own))) / (1 + len(own)))


def _guesses(vs: list[dict], wanted: Callable[[dict], bool] = lambda v: True) -> list[tuple[dict, float]]:
    """The wanted ones of these settled videos, each with what would have been expected of it the day it came out."""
    out = []
    for v in filter(wanted, vs):
        mid = _center(v["stock"], [u for u in vs if SETTLED <= (v["day"] - u["day"]).days <= BACK])
        if mid:
            out.append((v, mid))
    return out


def ranges(vs: list[dict], today: dt.date, read: dt.date) -> Callable[[str], dict | None]:
    """(stock) -> what a video about it may bring: about two out of three land between low and high. In a replay fewer did than the last months promised, so it's drawn a little wider."""
    done = _videos(vs, min(today, read))
    past = [v for v in done if (today - v["day"]).days <= BACK]
    off = sorted(v["watch"] / mid for v, mid in _guesses(done, lambda v: (today - v["day"]).days <= BACK))
    if len(off) < 20:
        return lambda stock: None
    low, high = off[round((len(off) - 1) / 8)], off[round((len(off) - 1) * 7 / 8)]
    of = {v["stock"] for v in past}

    def say(stock: str) -> dict | None:
        mid = _center(name(stock), past)
        return {"low": mid * low, "mid": mid, "high": mid * high, "known": name(stock) in of} if mid else None
    return say


# ---------- the moves ----------

def _stories(done: list[dict], today: dt.date) -> dict[str, dict]:
    """How each kind of story did next to what its stock was good for then."""
    out = {}
    year = [(v, v["watch"] / mid) for v, mid in _guesses(done, lambda v: (today - v["day"]).days <= 365 and any(fits(v["title"]) for fits in STORIES.values()))]
    for kind, fits in STORIES.items():
        of = [(v, t) for v, t in year if fits(v["title"])]
        if len(of) >= FEW + 1:
            out[kind] = {"n": len(of), "times": _mid([t for _, t in of]), "above": sum(t > 1 for _, t in of),
                         "best": [{"title": v["title"], "date": v["day"].isoformat(), "times": t, "watch": v["watch"]} for v, t in sorted(of, key=lambda p: -p[1])[:3]]}
    return out


def moves(vs: list[dict], today: dt.date, read: dt.date, newer: Iterable[dict] = (), drop: Iterable[str] = (), gone: Iterable[str] = ()) -> list[dict]:
    """The moves for the days from `today` on, best first. vs: the saved uploads. newer: videos that are out but not in the numbers yet (title, date, ticker). drop: kinds of moves that didn't work for him. gone: what he dismissed, by `about`."""
    known, drop, gone = [v for v in vs if _day(v) < today], set(drop), set(gone)
    done = _videos(known, min(today, read))
    if len(done) < advice.NEEDED:
        return []
    out_now = [(_day(v), name(v["ticker"]), v["title"]) for v in [*known, *(n for n in newer if _day(n) <= today)] if v.get("type", "Video") == "Video"]
    last: dict[str, dt.date] = {}
    for d, t, _ in out_now:
        last[t] = max(d, last.get(t, d))
    by, way, expect = _standing(done, today), trends(known, today, read), ranges(known, today, read)
    found = []
    for t, r in by.items():
        if t in NOT_STOCKS or r["n"] < FEW:
            continue
        w, days = way.get(t, {}), (today - last[t]).days
        facts = {"ticker": t, "days": days, "n": r["n"], "above": r["above"], "times": r["ratio"], "watch": r["watch"],
                 "way": w.get("way", ""), "now": w.get("now"), "was": w.get("was"), "range": expect(t), "sure": "strong" if r["n"] >= ENOUGH else "early"}
        if w.get("way") == "cooling":
            if r["ratio"] >= 1:  # the page would still call it a good one, so this is the one he has to hear about
                found.append((5, {"kind": "hold", **facts, "sure": "strong"}))
        elif days >= REST and r["lean"] == "more":
            found.append((r["ratio"] * (1.2 if w.get("way") == "rising" else 1) * (1 if r["n"] >= ENOUGH else 0.6), {"kind": "due", **facts}))
        elif days >= REST and w.get("way") == "rising" and r["ratio"] >= 1:
            found.append((r["ratio"], {"kind": "rising", **facts}))
    for kind, s in _stories(done, today).items():
        told = [d for d, _, title in out_now if STORIES[kind](title)]
        if s["times"] >= STORY_GOOD and s["above"] >= advice.MOST * s["n"] and (not told or (today - max(told)).days >= STORY_REST[kind]):
            found.append((min(1.5, s["times"]) if s["n"] >= 2 * ENOUGH else 1.1, {"kind": kind, **s, "days": (today - max(told)).days if told else None, "sure": "early"}))
    found = [(p, m) for p, m in found if m["kind"] not in drop and about(m) not in gone]
    makes = sorted((x for x in found if x[1]["kind"] in ("due", "rising")), key=lambda x: -x[0])[:2]
    rest = sorted((x for x in found if x[1]["kind"] not in ("due", "rising")), key=lambda x: -x[0])
    return [{"key": f"{m['kind']}:{m.get('ticker', '')}", **m} for _, m in [*makes, *rest][:MOST]]


def about(m: dict) -> str:
    """What a move is about, however it is put: a stock he dismissed as due doesn't come back as rising."""
    return f"{'make' if m['kind'] in ('due', 'rising', 'people') else m['kind']}:{m.get('ticker', '')}"


def follows(m: dict, title: str, ticker: str) -> bool:
    """Whether an upload is what this move asked for."""
    return STORIES[m["kind"]](title) if m["kind"] in STORIES else m["kind"] in ("due", "rising", "people") and name(ticker) == m["ticker"]


def monday(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def replay(vs: list[dict], today: dt.date, read: dt.date, weeks: int = 52) -> dict:
    """What these moves would have been every Monday of the last year, only from what was known then, and how the videos that week did."""
    done = _videos(vs, min(today, read))
    times = {v["id"]: t for v, _, t in advice.beside(done)}
    out = {k: {"n": 0, "above": 0} for k in ("followed", "other")}
    start = monday(today) - dt.timedelta(weeks=weeks)
    for i in range(weeks):
        week = start + dt.timedelta(weeks=i)
        these = [v for v in done if week <= v["day"] < week + dt.timedelta(days=7) and v["id"] in times]
        said = moves(vs, week, week) if these else []
        for v in these:
            r = out["followed" if any(follows(m, v["title"], v["ticker"]) for m in said) else "other"]
            r["n"] += 1
            r["above"] += times[v["id"]] > 1
    return out


# ---------- what he was told, and what came of it ----------

def _tables() -> None:
    with with_db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS channel_moves (week TEXT, key TEXT, at TEXT, read TEXT, data TEXT, skipped INTEGER DEFAULT 0, PRIMARY KEY (week, key))")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'channel_moves_gone'").fetchone():
            conn.execute("CREATE TABLE channel_moves_gone (about TEXT PRIMARY KEY, at TEXT, data TEXT)")
            for r in conn.execute("SELECT data, at FROM channel_moves WHERE skipped = 1").fetchall():  # what he took off a week's list before dismissing was for good
                conn.execute("INSERT OR REPLACE INTO channel_moves_gone VALUES (?,?,?)", (about(json.loads(r["data"])), r["at"], r["data"]))
        conn.commit()


def on() -> bool:
    return numbers._state("moves_off") != "1"


def switch(to: bool) -> None:
    numbers._state("moves_off", "" if to else "1")


def _rows(week: str = "") -> list[dict]:
    with with_db() as conn:
        rows = conn.execute("SELECT * FROM channel_moves WHERE week = ? OR ? = '' ORDER BY week DESC, rowid", (week, week)).fetchall()
    return [{**json.loads(r["data"]), "key": r["key"], "week": r["week"], "at": r["at"], "read": r["read"], "skipped": bool(r["skipped"])} for r in rows]


def this_week(today: dt.date) -> list[dict]:
    """The moves as they were last shown. Empty while Next moves is off."""
    if not on():
        return []
    _tables()
    return [m for m in _rows(monday(today).isoformat()) if m["kind"] != "people" or fans.on()]


def dismiss(m: dict, today: dt.date) -> None:
    """Take a move or a plan away for good. It only comes back when he has made that video since, or a stock cools again."""
    _tables()
    with with_db() as conn:
        conn.execute("UPDATE channel_moves SET skipped = 1 WHERE week = ? AND key = ?", (monday(today).isoformat(), m["key"]))
        conn.execute("INSERT OR REPLACE INTO channel_moves_gone VALUES (?,?,?)", (m["key"] if m["kind"] in PLANS else about(m), today.isoformat(), json.dumps({k: m.get(k) for k in ("key", "kind", "ticker", "name", "title", "date")})))
        conn.commit()


def bring_back(what: str, today: dt.date) -> None:
    _tables()
    with with_db() as conn:
        if not conn.execute("DELETE FROM channel_moves_gone WHERE about = ?", (what,)).rowcount:
            raise ValueError("That one isn't dismissed anymore.")
        for r in conn.execute("SELECT key, data FROM channel_moves WHERE week = ?", (monday(today).isoformat(),)).fetchall():
            if about(json.loads(r["data"])) == what:
                conn.execute("UPDATE channel_moves SET skipped = 0 WHERE week = ? AND key = ?", (monday(today).isoformat(), r["key"]))
        conn.execute("UPDATE channel_moves SET read = '' WHERE week = ?", (monday(today).isoformat(),))  # the list is worked out again
        conn.commit()
    numbers._state("fans_told", "")


def dismissed(ups: list[dict], ways: dict[str, dict], today: dt.date) -> dict[str, dict]:
    """What he dismissed and still stays away. ups: his videos, the newest too."""
    _tables()
    with with_db() as conn:
        rows = conn.execute("SELECT * FROM channel_moves_gone ORDER BY at DESC").fetchall()
    out, over = {}, []
    for r in rows:
        m, at = json.loads(r["data"]), r["at"]
        if m["kind"] == "hold":
            back = ways.get(m["ticker"], {}).get("way") not in ("cooling", None)
        elif m["kind"] in PLANS:
            back = (today - dt.date.fromisoformat(at)).days > plans.GONE
        else:
            back = any(v["date"][:10] > at and follows(m, v["title"], v["ticker"]) for v in ups)
        if back:
            over.append(r["about"])
        else:
            out[r["about"]] = {**m, "about": r["about"], "at": at}
    if over:
        with with_db() as conn:
            conn.executemany("DELETE FROM channel_moves_gone WHERE about = ?", [(a,) for a in over])
            conn.commit()
    return out


def newer(vs: list[dict], today: dt.date) -> list[dict]:
    """His videos that are out but not in the saved numbers, from YouTube's public list and the cards."""
    import cc_early as early
    from cc_news import ET
    early._tables()
    with with_db() as conn:
        ups = conn.execute("SELECT * FROM channel_uploads WHERE kind = 'Video' ORDER BY published").fetchall()
    known, titles = {v["id"] for v in vs}, {numbers._plain(v["title"]) for v in vs}
    cards, ends, his = numbers.cards(), numbers.endings_of(vs), numbers.his_tickers(vs)
    out = [{**v, "date": v["date"]} for v in vs if v["type"] == "Video" and v["date"] == today.isoformat()]
    for u in ups:
        if u["video"] not in known:
            day = dt.datetime.fromtimestamp(u["published"], ET).date().isoformat()
            out.append({"id": u["video"], "title": u["title"], "date": day, "ticker": numbers.about(u["title"], "Video", cards, ends, his, day)[0]})
            titles.add(numbers._plain(u["title"]))
    return out + [{"id": "", "title": c["title"], "date": c["date"], "ticker": c["ticker"]} for c in cards if c["date"] and c["ticker"] and numbers._plain(c["title"]) not in titles]


def _result(m: dict, vs: list[dict], new: list[dict], times: dict[str, float], today: dt.date) -> dict:
    """Whether he did what this move said between being told and the end of that week, and how it went. times: next to usual, in what the move was about."""
    end = dt.date.fromisoformat(m["week"]) + dt.timedelta(days=6)
    did = [v for v in [*(v for v in vs if v["type"] == "Video"), *new] if m["at"] <= v["date"] <= end.isoformat() and follows(m, v["title"], v["ticker"])]
    if not did:
        return {"state": "skipped" if m["skipped"] else "open" if today <= end else "missed"}
    best = max(did, key=lambda v: times.get(v["id"], -1))
    return {"state": "done" if best["id"] in times else "waiting", "title": best["title"], "date": best["date"], "times": times.get(best["id"]), "watch": best.get("watch")}


_kept: dict[tuple, dict] = {}


def _once(what: str, vs: list[dict], today: dt.date, make: Callable[[], dict]) -> dict:
    """The replays look at a whole year, so they are worked out once a day and again when the numbers change."""
    key = (what, today, len(vs), round(sum(v["watch"] or 0 for v in vs), 3), hash(tuple(v["ticker"] for v in vs)))
    if key not in _kept:
        for old in [k for k in _kept if k[0] == what]:
            _kept.pop(old, None)
        _kept[key] = make()
    return _kept[key]


def page(vs: list[dict], today: dt.date, read: dt.date, cards: Iterable[dict] = ()) -> dict:
    """This week's moves, where every stock is heading, and how earlier moves went. A week's moves are kept once he has seen them, so they can be held against what he made. cards: his unpublished cards that have a day."""
    if not on():
        return {"on": False}
    _tables()
    new, week = newer(vs, today), monday(today).isoformat()
    times = {v["id"]: t for v, _, t in advice.beside(_videos(vs, min(today, read)))}
    people = fans.on()
    joined = fans.times(vs, today, read) if people else {}
    score = lambda m: {**m, "result": _result(m, vs, new, joined if m["kind"] == "people" else times, today)}
    told = [score(m) for m in _rows()]
    away = dismissed([*(v for v in vs if v["type"] == "Video"), *new], trends(vs, today, read), today)
    followed = defaultdict(list)
    for m in told:
        if m["result"]["state"] == "done":
            followed[m["kind"]].append(m["result"]["times"] > 1)
    drop = {k for k, of in followed.items() if len(of) >= POOR_MOVE and sum(of) < len(of) / 2}
    now = [m for m in told if m["week"] == week]
    if not now or any(m["read"] != read.isoformat() for m in now):  # a new week, or new numbers: what he did or skipped stays
        keep = [m for m in now if m["skipped"] or m["result"]["state"] in ("done", "waiting")]
        fresh = [m for m in moves(vs, today, read, new, drop, away) if m["key"] not in {k["key"] for k in keep}]
        with with_db() as conn:
            conn.execute("DELETE FROM channel_moves WHERE week = ? AND key NOT IN (SELECT value FROM json_each(?))", (week, json.dumps([m["key"] for m in keep])))
            conn.execute("UPDATE channel_moves SET read = ? WHERE week = ?", (read.isoformat(), week))
            for m in fresh:
                conn.execute("INSERT INTO channel_moves (week, key, at, read, data) VALUES (?,?,?,?,?)", (week, m["key"], today.isoformat(), read.isoformat(), json.dumps(m)))
            conn.commit()
        now = [score(m) for m in _rows(week)]
    found = fans.stocks(vs, today, read) if people else None
    if people:
        now = sorted(_people(now, found, vs, new, today, read, week, "people" in drop, score, away), key=lambda m: m["kind"] == "people")
    else:
        now, told = [[m for m in of if m["kind"] != "people"] for of in (now, told)]
    dated = plans.page(vs, new, list(cards), today) if plans.on() else None
    if dated:
        dated["list"] = [p for p in dated["list"] if p["key"] not in away]
        busy = {p["ticker"] for p in dated["list"] if p["kind"] == "earnings" and p["now"]}
        coming = {p["ticker"]: {"date": p["date"], "sure": p["sure"]} for p in dated["list"] if p["kind"] == "earnings"}
        for m in now:
            m["earnings"] = coming.get(m.get("ticker"))
            m["under"] = m["kind"] in ("due", "rising", "people") and m["ticker"] in busy  # its earnings video is that video
    return {"on": True, "week": week, "moves": now, "plans": {"on": bool(dated), **(dated or {})}, "gone": list(away.values()), "past": [m for m in told if m["week"] < week and m["kind"] != "hold"], "stopped": sorted(drop),
            "lines": {kind: lines(vs, today, read, kind) for kind in advice.LIMITS}, "read": read.isoformat(), "numbers_old": (today - read).days,
            "people": {"on": people, **({**found, "held": _once("fans", vs, today, lambda: fans.held(vs, today, read))} if people else {})},
            "replay": _once("replay", vs, today, lambda: replay(vs, today, read))}


def _people(now: list[dict], found: dict, vs: list[dict], new: list[dict], today: dt.date, read: dt.date, week: str, stop: bool, score: Callable[[dict], dict], away: Iterable[str]) -> list[dict]:
    """Adds one move for new people after this week's others, once a week and again with new numbers. It never takes the place of another."""
    if stop or any(m["kind"] == "people" for m in now) or numbers._state("fans_told") == f"{week} {read}":
        return now
    last: dict[str, dt.date] = {}
    for v in [*(v for v in vs if v["type"] == "Video"), *new]:
        if _day(v) <= today:
            last[name(v["ticker"])] = max(_day(v), last.get(name(v["ticker"]), _day(v)))
    m = fans.move(found, last, trends(vs, today, read), today, {m.get("ticker") for m in now} | {a[5:] for a in away if a.startswith("make:")})
    if m:
        m["range"] = ranges(vs, today, read)(m["ticker"])
        with with_db() as conn:
            conn.execute("INSERT OR IGNORE INTO channel_moves (week, key, at, read, data) VALUES (?,?,?,?,?)", (week, m["key"], today.isoformat(), read.isoformat(), json.dumps(m)))
            conn.commit()
        now = [score(r) for r in _rows(week)]
    numbers._state("fans_told", f"{week} {read}")
    return now


def beside_ideas(vs: list[dict], today: dt.date, read: dt.date) -> Callable[[str], dict]:
    """(stock) -> what goes next to it on Ideas: what a video may bring and where the stock is heading."""
    if not on():
        return lambda stock: {}
    expect, way = ranges(vs, today, read), trends(vs, today, read)
    return lambda stock: {"range": expect(stock), "way": way.get(stock, {}).get("way", "")}
