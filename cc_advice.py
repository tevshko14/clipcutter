"""What to make more and less of, by stock for videos and by show for livestreams.

Judged on watch hours: YouTube never changed how it counts them, and a label's watch hours say more about its
next upload than its views do. Every upload is compared with the others from the weeks around it, so a slow
month doesn't make a good stock look bad. No AI here, and nothing is said on fewer than five uploads.
"""

from __future__ import annotations

import datetime as dt
import statistics
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from typing import Callable, Iterable

from cc_config import VIEW_SHIFT_DATE

WINDOW = 180       # days of uploads that say how a label does now
SETTLED = 7        # days an upload needs before its numbers say something
SOONER = {"Livestream": 2}  # nearly everyone watches a livestream live: in his exports they had 98% of their hours after a day, and all after three
AROUND = 30        # days before and after an upload that make its usual
NEEDED = 8         # with fewer uploads around it there is no usual
FEW, ENOUGH = 3, 5  # below FEW nothing is said, below ENOUGH only which way it leans
MOST = 0.75        # share of a label's uploads that has to be on the same side
LIMITS = {"Video": (1.25, 0.75), "Livestream": (1.1, 0.85)}  # times the usual. Shows differ less from each other than stocks do.
AGAIN = 14         # days in which more uploads about the same thing count as covering it again


def settled(kind: str) -> dt.timedelta:
    """How old an upload of this kind has to be before it counts."""
    return dt.timedelta(days=SOONER.get(kind, SETTLED))


def _day(v: dict) -> dt.date:
    return v["date"] if isinstance(v["date"], dt.date) else dt.date.fromisoformat(v["date"])


def beside(vs: list[dict], what: str = "watch") -> list[tuple[dict, dt.date, float]]:
    """Each upload with its day and its watch hours (or `what`) next to the usual of the weeks around it. 1 is usual."""
    dated = sorted(((_day(v), v) for v in vs if v.get("watch") and v.get(what) is not None), key=lambda p: p[0])
    days = [d for d, _ in dated]
    out = []
    for i, (d, v) in enumerate(dated):
        a, b = bisect_left(days, d - dt.timedelta(days=AROUND)), bisect_right(days, d + dt.timedelta(days=AROUND))
        near = [dated[j][1][what] for j in range(a, b) if j != i]
        if len(near) < NEEDED:
            near = [p[what] for j, (_, p) in enumerate(dated) if j != i]
        if len(near) >= NEEDED and statistics.median(near) > 0:
            out.append((v, d, v[what] / statistics.median(near)))
    return out


def judge(kind: str, times: list[float]) -> tuple[str, float, int]:
    """'more', 'less' or 'usual' for one label, its usual result, and how many of its uploads were above the usual one."""
    high, low = LIMITS[kind]
    ratio, above = statistics.median(times), sum(t > 1 for t in times)
    if ratio >= high and above >= MOST * len(times):
        return "more", ratio, above
    if ratio <= low and len(times) - above >= MOST * len(times):
        return "less", ratio, above
    return "usual", ratio, above


def since(today: dt.date, days: int = WINDOW) -> dt.date:
    return max(VIEW_SHIFT_DATE.date(), today - dt.timedelta(days=days - 1))


def labels(vs: Iterable[dict], kind: str, today: dt.date, read: dt.date, name: Callable[[str], str] = lambda t: t, days: int = WINDOW) -> dict[str, dict]:
    """How every label of this kind does now, from uploads that are counted the same way and have settled."""
    start = since(today, days)
    fair = [v for v in vs if v.get("type", kind) == kind and start <= _day(v) <= min(today, read - settled(kind))]
    by: dict[str, list[tuple[dict, dt.date, float]]] = defaultdict(list)
    for v, d, times in beside(fair):
        by[name(v["ticker"])].append((v, d, times))
    out = {}
    for label, of in by.items():
        lean, ratio, above = judge(kind, [t for *_, t in of])
        out[label] = {"n": len(of), "ratio": ratio, "above": above, "lean": lean if len(of) >= FEW else "",
                      "say": lean if len(of) >= ENOUGH else "early", "of": of}
    return out


def record(vs: Iterable[dict], kind: str, today: dt.date, read: dt.date, name: Callable[[str], str] = lambda t: t) -> dict:
    """What this advice would have said before each upload of the last year, only from what was known then, and how that upload did."""
    mine = sorted(((_day(v), v) for v in vs if v.get("type", kind) == kind and v.get("watch")), key=lambda p: p[0])
    days = [d for d, _ in mine]
    out = {k: {"n": 0, "above": 0, "labels": []} for k in ("more", "less", "usual")}
    real = {id(v): t for v, _, t in beside([v for d, v in mine if d <= read - settled(kind)])}
    for i, (d, v) in enumerate(mine):
        if d <= today - dt.timedelta(days=365) or id(v) not in real:
            continue
        known = [p for _, p in mine[bisect_left(days, d - dt.timedelta(days=WINDOW)):bisect_right(days, d - settled(kind))]]
        own = [t for p, _, t in beside(known) if name(p["ticker"]) == name(v["ticker"])]
        if len(own) >= ENOUGH:
            said = out[judge(kind, own)[0]]
            said["n"] += 1
            said["above"] += real[id(v)] > 1
            if name(v["ticker"]) not in said["labels"]:
                said["labels"].append(name(v["ticker"]))
    return out


def again(vs: Iterable[dict], kind: str, today: dt.date, read: dt.date) -> dict | None:
    """Whether covering the same thing again within two weeks costs watch hours, each upload next to that label's own usual."""
    done = [x for x in beside([v for v in vs if v.get("type", kind) == kind and _day(v) <= read - settled(kind)]) if x[1] > today - dt.timedelta(days=365)]
    by: dict[str, list[tuple[dt.date, float]]] = defaultdict(list)
    for v, d, t in done:
        by[v["ticker"]].append((d, t))
    first, more = [], []
    for of in by.values():
        if len(of) < ENOUGH:
            continue
        own = statistics.median(t for _, t in of)
        for i, (d, t) in enumerate(of):
            before = sum(1 for e, _ in of[:i] if (d - e).days <= AGAIN)
            (more if before >= 2 else first).append(t / own)
    return {"n": len(more), "ratio": statistics.median(more), "first": statistics.median(first)} if len(more) >= 20 and len(first) >= 10 else None


def page(vs: list[dict], today: dt.date, read: dt.date) -> dict:
    """Videos by stock and livestreams by show, each label with every upload behind its verdict."""
    kinds = {}
    for kind in LIMITS:
        mine = [v for v in vs if v["type"] == kind]
        by = labels(mine, kind, today, read)
        done = [v for r in by.values() for v, _, _ in r["of"]]
        hours, latest = sum(v["watch"] for v in done), {}
        for v in mine:
            latest[v["ticker"]] = max(latest.get(v["ticker"], ""), v["date"])
        mid = lambda of, get: (lambda xs: statistics.median(xs) if xs else None)([x for x in map(get, of) if x is not None])
        fresh = [v for v in mine if _day(v) > read - settled(kind) and since(today) <= _day(v) <= today]
        new = Counter(v["ticker"] for v in fresh)
        # A new livestream has most of its hours already, so it gets a dot of its own. A new video doesn't.
        soon = defaultdict(list)
        for v in fresh if kind in SOONER else []:
            near = [o["watch"] for o in done if abs((_day(o) - _day(v)).days) <= AROUND]
            if v["watch"] and len(near) >= NEEDED:
                soon[v["ticker"]].append({"id": v["id"], "title": v["title"], "date": v["date"], "watch": v["watch"], "times": v["watch"] / statistics.median(near), "new": True})
        rows = [{"label": label or "NO LABEL", "n": 0, "ratio": None, "above": 0, "say": "early", "lean": "", "watch": None, "rev": None, "per_hour": None,
                 "uploads": 0, "hours": 0, "new": n, "last": latest[label], "dots": soon[label]} for label, n in new.items() if label not in by]
        for label, r in by.items():
            of = [v for v, _, _ in r["of"]]
            rows.append({"label": label or "NO LABEL", **{k: r[k] for k in ("n", "ratio", "above", "say", "lean")},
                         "watch": mid(of, lambda v: v["watch"]), "rev": mid(of, lambda v: v["rev"]), "per_hour": mid(of, lambda v: v["watch"] * 3600 / v["sec"] if v["sec"] else None),
                         "uploads": len(of) / len(done), "hours": sum(v["watch"] for v in of) / hours, "new": new[label], "last": latest[label],
                         "dots": [{"id": v["id"], "title": v["title"], "date": v["date"], "watch": v["watch"], "times": t} for v, _, t in r["of"]] + soon[label]})
        kinds[kind] = {"n": len(done), "new": len(fresh), "watch": mid(done, lambda v: v["watch"]), "rev": mid(done, lambda v: v["rev"]), "rows": sorted(rows, key=lambda r: -(r["ratio"] or 0)),
                       "through": max((v["date"] for v in done), default=""), "days": settled(kind).days, "record": record(mine, kind, today, read), "again": again(mine, kind, today, read)}
    return {"kinds": kinds, "since": since(today).isoformat(), "enough": ENOUGH}
