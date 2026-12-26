"""Which stocks bring new people: new subscribers for every 1,000 clicks on a thumbnail.

Watch hours say what the people he has like to watch. This says who finds him. It counts per click, so a stock that is
shown to few people can still stand out. Clicks are times shown and click rate, which YouTube never counted differently.
A few subscribers more or less prove little, so every stock is pulled toward the usual rate until it has enough of them.
Replayed on his last year, the next video agreed about 6 times out of 10 for "many" and 3 out of 4 for "few". Two
videos said nothing about the next one, unless a new stock was far above the usual: that held 9 times out of 11.
"""

from __future__ import annotations

import datetime as dt
import statistics

import cc_advice as advice
import cc_numbers as numbers
from cc_advice import _day
from cc_channel import NOT_STOCKS, name

DAYS = 180            # days of videos that say what a stock does now
PULL = 20             # subscribers' worth of the usual rate every stock starts with
MANY, FEW = 1.25, 0.75  # times the usual rate
LEAST = 3             # videos before a stock is called anything
START, YOUNG = 1.5, 4  # times the usual rate, and the most videos ever (two at least), for a strong start
REST = 14             # days without a video before one is suggested for this


def on() -> bool:
    return numbers._state("fans_off") != "1"


def switch(to: bool) -> None:
    numbers._state("fans_off", "" if to else "1")


def _rated(vs: list[dict], before: dt.date) -> list[dict]:
    """His settled videos with their clicks and new subscribers per 1,000 of them, oldest first."""
    out = []
    for v in vs:
        if v.get("type", "Video") == "Video" and v.get("imp") and v.get("ctr") and v.get("subs") is not None and before - _day(v) >= advice.settled("Video"):
            clicks, new = v["imp"] * v["ctr"] / 100, max(v["subs"], 0)
            out.append({"id": v["id"], "stock": name(v["ticker"]), "day": _day(v), "clicks": clicks, "new": new, "rate": 1000 * new / clicks})
    return sorted(out, key=lambda v: v["day"])


def _judge(of: list[dict], usual: float) -> dict:
    new, clicks = sum(v["new"] for v in of), sum(v["clicks"] for v in of)
    times = (new + PULL) / (usual * clicks / 1000 + PULL)
    say = "early" if len(of) < LEAST else "many" if times >= MANY else "few" if times <= FEW else "usual"
    return {"n": len(of), "rate": 1000 * new / clicks, "times": times, "say": say}


def stocks(vs: list[dict], today: dt.date, read: dt.date) -> dict:
    """Every stock with a video in the last months, and the usual rate. Empty when there are too few videos for a usual one."""
    done = _rated(vs, min(today, read))
    late = [v for v in done if (today - v["day"]).days <= DAYS]
    usual = statistics.median(v["rate"] for v in late) if len(late) >= advice.NEEDED else 0
    if not usual:
        return {"usual": None, "rows": {}}
    rows = {}
    for t in {v["stock"] for v in late}:
        r = _judge([v for v in late if v["stock"] == t], usual)
        ever = sum(v.get("type", "Video") == "Video" and name(v["ticker"]) == t and _day(v) <= today for v in vs)
        rows[t] = {**r, "start": r["times"] >= START and 2 <= r["n"] <= ever <= YOUNG and t not in NOT_STOCKS}
    return {"usual": usual, "rows": rows}


def times(vs: list[dict], today: dt.date, read: dt.date) -> dict[str, float]:
    """Every video's rate next to the usual one of the weeks around it."""
    done = _rated(vs, min(today, read))
    return {v["id"]: t for v, _, t in advice.beside([{**v, "watch": 1, "date": v["day"].isoformat()} for v in done], "rate")}


def held(vs: list[dict], today: dt.date, read: dt.date) -> dict[str, dict]:
    """How often a stock's next video agreed over the last year, only with what was known then."""
    done, went = _rated(vs, min(today, read)), times(vs, today, read)
    out = {k: {"n": 0, "right": 0} for k in ("many", "few")}
    for v in done:
        if v["stock"] in NOT_STOCKS or v["id"] not in went or (today - v["day"]).days > 365:
            continue
        past = [u for u in done if advice.SETTLED <= (v["day"] - u["day"]).days <= DAYS]
        own = [u for u in past if u["stock"] == v["stock"]]
        usual = statistics.median(u["rate"] for u in past) if len(past) >= advice.NEEDED else 0
        say = _judge(own, usual)["say"] if own and usual else ""
        if say in out:
            out[say]["n"] += 1
            out[say]["right"] += went[v["id"]] > 1 if say == "many" else went[v["id"]] < 1
    return out


def move(found: dict, last: dict[str, dt.date], way: dict[str, dict], today: dt.date, taken: set[str]) -> dict | None:
    """One video worth making for the new people it brings. taken: stocks that are on this week's list anyway."""
    fit = [(r["times"], t, r) for t, r in found["rows"].items()
           if (r["say"] == "many" or r["start"]) and t not in NOT_STOCKS and t not in taken and way.get(t, {}).get("way") != "cooling" and (today - last[t]).days >= REST]
    if not fit:
        return None
    _, t, r = max(fit, key=lambda f: f[:2])
    return {"key": f"people:{t}", "kind": "people", "ticker": t, "days": (today - last[t]).days, "n": r["n"], "rate": r["rate"], "usual": found["usual"], "start": r["start"], "sure": "strong" if r["n"] >= advice.ENOUGH else "early"}
