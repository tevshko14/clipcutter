"""Revenue and subscribers, next to the watch hours that the advice goes by.

Watch hours decide (cc_advice): they rank videos almost like revenue does, and a stock's hours repeat. They don't show
who brings subscribers, and livestreams with the same hours can differ a lot in what they bring. So both go next to the
hours and speak up when they say something else. Subscribers jump around more, so one hit never makes a verdict, and a
verdict that didn't hold in the last year isn't shown. No AI.
"""

from __future__ import annotations

import datetime as dt
import math
import statistics
from collections import defaultdict
from typing import Callable, Iterable

import cc_advice as advice
import cc_numbers as numbers
from cc_advice import ENOUGH, FEW, LIMITS, WINDOW, _day, settled, since
from cc_channel import name
from cc_config import VIEW_SHIFT_DATE
from cc_moves import BEFORE, LAST

WHAT = ("rev", "subs")
REV_LATE = 4    # days until YouTube's estimate of the revenue is about complete
LUCK = 0.05     # how likely a lopsided count may be by chance before it says something
TESTED, HOLDS = 10, 0.6  # a verdict only shows once it came up this often in the last year and held this often


def on() -> bool:
    return numbers._state("worth_off") != "1"


def switch(to: bool) -> None:
    numbers._state("worth_off", "" if to else "1")


def _chance(k: int, n: int) -> float:
    """How likely at least k of n coin tosses land on one side."""
    return sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n


def judge(kind: str, times: list[float]) -> tuple[str, float, int]:
    """The rule of the advice. With many uploads fewer than three in four are enough, when that can't well be luck."""
    said, ratio, above = advice.judge(kind, times)
    high, low = LIMITS[kind]
    if said == "usual" and ratio >= high and _chance(above, len(times)) < LUCK:
        said = "more"
    elif said == "usual" and ratio <= low and _chance(len(times) - above, len(times)) < LUCK:
        said = "less"
    return said, ratio, above


def _wait(kind: str, what: str) -> dt.timedelta:
    return max(settled(kind), dt.timedelta(days=REV_LATE)) if what == "rev" else settled(kind)


def labels(vs: Iterable[dict], kind: str, what: str, today: dt.date, read: dt.date, named: Callable[[str], str] = lambda t: t) -> dict[str, dict]:
    """How every label does on revenue or subscribers. `say` stays empty below the uploads the advice needs."""
    fair = [v for v in vs if v.get("type", kind) == kind and since(today) <= _day(v) <= min(today, read - _wait(kind, what))]
    by = defaultdict(list)
    for v, _, t in advice.beside(fair, what):
        by[named(v["ticker"])].append((v[what], t))
    out = {}
    for label, of in by.items():
        said, ratio, above = judge(kind, [t for _, t in of])
        out[label] = {"n": len(of), "ratio": ratio, "above": above, "typical": statistics.median(x for x, _ in of), "say": said if len(of) >= ENOUGH else ""}
    return out


def record(vs: Iterable[dict], kind: str, what: str, today: dt.date, read: dt.date) -> dict:
    """What this would have said before each upload of the last year, only from what was known then, and how often it held."""
    mine = sorted((v for v in vs if v.get("type", kind) == kind and v.get("watch") and v.get(what) is not None), key=_day)
    real = {id(v): t for v, _, t in advice.beside([v for v in mine if _day(v) <= read - _wait(kind, what)], what)}
    out, then = {k: {"n": 0, "right": 0} for k in ("more", "less")}, {}
    for v in mine:
        d = _day(v)
        if d <= today - dt.timedelta(days=365) or id(v) not in real:
            continue
        if d not in then:
            then[d] = defaultdict(list)
            for p, _, t in advice.beside([p for p in mine if d - dt.timedelta(days=WINDOW) <= _day(p) <= d - _wait(kind, what)], what):
                then[d][p["ticker"]].append(t)
        own = then[d][v["ticker"]]
        said = judge(kind, own)[0] if len(own) >= ENOUGH else ""
        if said in out:
            out[said]["n"] += 1
            out[said]["right"] += (real[id(v)] > 1) == (said == "more")
    return out


def beside_advice(page: dict, vs: list[dict], today: dt.date, read: dt.date) -> dict:
    """The advice page with revenue and subscribers on every row. What the watch hours say stays as it is."""
    page["worth"] = on()
    if not page["worth"]:
        return page
    for kind, k in page["kinds"].items():
        by = {w: labels(vs, kind, w, today, read) for w in WHAT}
        k["worth"] = {w: record(vs, kind, w, today, read) for w in WHAT}
        for w in WHAT:
            for r in by[w].values():
                was = k["worth"][w].get(r["say"])
                if was and (was["n"] < TESTED or was["right"] < HOLDS * was["n"]):
                    r["say"] = "usual"  # the numbers still show, but it isn't called better or worse
        for r in k["rows"]:
            r["by"] = {w: by[w].get("" if r["label"] == "NO LABEL" else r["label"]) for w in WHAT}
            said = [(r["by"][w] or {}).get("say") for w in WHAT]
            # A stock is a choice he makes, so its hours decide. A show has its own job: one that brings subscribers
            # isn't a poor show, and one that is good at anything stands out.
            r["group"] = "more" if kind == "Livestream" and r["say"] != "early" and "more" in said else r["say"]
    return page


def beside_moves(moves: list[dict], vs: list[dict], today: dt.date, read: dt.date) -> None:
    """What revenue and subscribers say about this week's moves, worked out when they are shown."""
    if not moves or not on():
        return
    by = {w: labels(vs, "Video", w, today, read, name) for w in WHAT}
    for m in moves:
        t = m.get("ticker")
        if m["kind"] in ("due", "rising"):
            m["also"] = {w: r for w in WHAT if (r := by[w].get(t)) and r["n"] >= FEW}
        elif m["kind"] == "hold":
            of = sorted((v for v in vs if v.get("type") == "Video" and v.get("watch") and name(v["ticker"]) == t and _day(v) <= min(today, read - settled("Video"))), key=_day)[-LAST - BEFORE:]
            whats = (*WHAT, "views") if of and _day(of[0]) >= VIEW_SHIFT_DATE.date() else WHAT  # views before that day are counted differently
            fell = {}
            for w in whats:
                xs = [v.get(w) for v in of]
                if len(xs) == LAST + BEFORE and None not in xs and (was := statistics.median(xs[:BEFORE])) > 0:
                    fell[w] = statistics.median(xs[BEFORE:]) / was
            m["fell"] = fell
