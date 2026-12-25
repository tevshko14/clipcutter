"""Why each video did what it did: how much YouTube showed it, how many clicked, and how long they stayed.

Watch hours are those three multiplied, so the weak one shows where a video lost them. YouTube shows a video more
when people click and stay, so those two come first, and "shown too little" is only said when both were fine.
Staying is judged for the length of the video, because a long one always holds people for more minutes. Livestreams
are held next to livestreams, and Shorts are judged on views, because nobody clicks a Short in the feed. No AI here.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import statistics
from bisect import bisect_left, bisect_right
from collections import defaultdict
from typing import Callable

import cc_numbers as numbers
import cc_opening
from cc_advice import AROUND, ENOUGH, NEEDED, _day, settled, since
from cc_db import with_db

GOOD, POOR = 1.25, 0.75  # watch hours next to the usual ones, for a Short its views
# About a quarter of his uploads are past each of these. Livestreams differ less from each other than videos do.
LOW = {"Video": {"clicked": 0.8, "stayed": 0.85, "shown": 0.67, "sec": 0.8}, "Livestream": {"clicked": 0.87, "stayed": 0.84, "shown": 0.8, "sec": 0.8}, "Short": {"stayed": 0.8, "shown": 0.75}}
HIGH = {"Video": {"clicked": 1.25, "stayed": 1.18, "shown": 1.5, "sec": 1.25}, "Livestream": {"clicked": 1.15, "stayed": 1.18, "shown": 1.25, "sec": 1.25}, "Short": {"stayed": 1.25, "shown": 1.25}}
OPENING = 30             # seconds of a video that count as its opening
SURE = 3.0               # how far apart two groups of titles have to be, in standard errors, before it's more than luck

HABITS: tuple[tuple[str, Callable[[str], bool]], ...] = (
    ("I or my", lambda t: bool(re.search(r"\b(I|I'm|I’m|my)\b", t, re.I))),
    ("a question mark", lambda t: "?" in t),
    ("dots at the end", lambda t: bool(re.search(r"(\.\.\.|…)\s*$", t))),
    ("a number", lambda t: bool(re.search(r"\d", re.sub(r"\b20\d\d\b", "", t)))),
    ("why, how or what", lambda t: bool(re.search(r"\b(why|how|what)\b", t, re.I))),
    ("brackets", lambda t: "(" in t),
    ("this or these", lambda t: bool(re.search(r"\b(this|these)\b", t, re.I))),
    ("45 letters or fewer", lambda t: len(t) <= 45),
)


# What could make one livestream bring more for every hour than another
DAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")
LIVE: tuple[tuple[str, Callable[[dict], bool]], ...] = (
    ("earnings", lambda v: bool(re.search(r"earnings|results", v["title"], re.I))),
    ("a guest in the title", lambda v: bool(re.search(r"\bw/|\bwith\b|\bfeat\b|\bft\b| x ", v["title"], re.I))),
    *((name, lambda v, n=n: _day(v).weekday() == n) for n, name in enumerate(DAYS)),
)
LONG = ((0, "Under 1 hour"), (3600, "1 to 2 hours"), (7200, "2 to 3 hours"), (10800, "3 hours or more"))


def _held(v: dict) -> float:
    return v["watch"] * 60 / v["views"]


def _slope(xs: list[float], ys: list[float]) -> float:
    """How much more minutes a longer video holds people. 0 is not at all, 1 is in step with its length."""
    mx, my = statistics.mean(xs), statistics.mean(ys)
    wide = sum((x - mx) ** 2 for x in xs)
    return min(1.0, max(0.0, sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / wide)) if wide else 0.0


def measure(vs: list[dict], kind: str = "Video") -> list[dict]:
    """Each upload of one kind with its watch hours, and what they're made of, next to the usual of the weeks around it. 1 is usual."""
    short = kind == "Short"
    dated = sorted(((_day(v), v) for v in vs if all(v.get(k) for k in ("watch", "views", "sec", *(() if short else ("imp", "ctr"))))), key=lambda p: p[0])
    if len(dated) <= NEEDED:
        return []
    days, keys = [d for d, _ in dated], {"watch": lambda v: v["watch"], "shown": lambda v: v["imp"], "clicked": lambda v: v["ctr"], "held": _held, "sec": lambda v: v["sec"]}
    if short:
        keys = {"watch": lambda v: v["views"], "shown": lambda v: v["views"], "held": _held, "sec": lambda v: v["sec"]}
    out = []
    for i, (d, v) in enumerate(dated):
        a, b = bisect_left(days, d - dt.timedelta(days=AROUND)), bisect_right(days, d + dt.timedelta(days=AROUND))
        near = [dated[j][1] for j in range(a, b) if j != i]
        if len(near) < NEEDED:
            near = [p for j, (_, p) in enumerate(dated) if j != i]
        usual = {k: statistics.median(map(f, near)) for k, f in keys.items()}
        out.append({"v": v, "usual": usual, "times": {k: f(v) / usual[k] for k, f in keys.items()}})
    slope = _slope([math.log(m["times"]["sec"]) for m in out], [math.log(m["times"]["held"]) for m in out])
    for m in out:
        longer = m["times"]["sec"] ** slope
        m["usual"]["held"] *= longer
        m["times"]["stayed"] = m["times"].pop("held") / longer
    return out


def why(t: dict, kind: str = "Video") -> tuple[str, list[str]]:
    """'good', 'poor' or 'usual', and what made it so. What he can change comes before how much YouTube showed it."""
    how = "good" if t["watch"] >= GOOD else "poor" if t["watch"] <= POOR else "usual"
    if how == "usual":
        return how, []
    high, low = HIGH[kind], LOW[kind]
    past = (lambda k, by: t[k] >= high[by]) if how == "good" else (lambda k, by: t[k] <= low[by])
    cause = [k for k in ("clicked", "stayed") if k in t and past(k, k)]
    if not cause and past("shown", "clicked" if "clicked" in t else "shown"):
        cause = ["shown"]
    if not cause and "sec" in low and past("sec", "sec"):
        cause = ["sec"]
    return how, cause


def habits(ms: list[dict]) -> dict:
    """Which ways of writing a title got clicked more or less, next to other titles about the same stock. Only what is clearly more than luck."""
    by = defaultdict(list)
    for m in ms:
        by[m["v"]["ticker"]].append(math.log(m["times"]["clicked"]))
    own = [(m["v"], math.log(m["times"]["clicked"]) - (statistics.median(by[m["v"]["ticker"]]) if len(by[m["v"]["ticker"]]) >= ENOUGH else 0)) for m in ms]
    clear, unclear = [], []
    for name, has in HABITS:
        _tell(name, [x for v, x in own if has(v["title"])], [x for v, x in own if not has(v["title"])], clear, unclear)
    return {"clear": clear, "unclear": unclear}


def _tell(name: str, a: list[float], b: list[float], clear: list[dict], unclear: list[str]) -> None:
    """Puts a difference between two groups under clear or unclear. With fewer than ten on a side it says nothing."""
    if min(len(a), len(b)) < 2 * ENOUGH:
        return
    apart = statistics.mean(a) - statistics.mean(b)
    error = math.sqrt(statistics.variance(a) / len(a) + statistics.variance(b) / len(b))
    if error and abs(apart) / error >= SURE:
        clear.append({"name": name, "times": math.exp(apart), "n": len(a), "of": len(a) + len(b)})
    else:
        unclear.append(name)


def live(ms: list[dict]) -> dict:
    """What longer livestreams bring, and what else makes an hour live bring more."""
    xs, ys = [math.log(m["v"]["sec"]) for m in ms], [math.log(m["times"]["watch"]) for m in ms]
    mx, my = statistics.mean(xs), statistics.mean(ys)
    wide = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / wide if wide else 0.0
    off = math.sqrt(sum((y - my - slope * (x - mx)) ** 2 for x, y in zip(xs, ys)) / (len(ms) - 2) / wide) if wide else 0.0
    rows = []
    for i, (start, name) in enumerate(LONG):
        end = LONG[i + 1][0] if i + 1 < len(LONG) else math.inf
        of = [m["v"] for m in ms if start <= m["v"]["sec"] < end]
        if len(of) >= ENOUGH:
            rows.append({"name": name, "n": len(of), "watch": statistics.median(v["watch"] for v in of), "per_hour": statistics.median(v["watch"] * 3600 / v["sec"] for v in of),
                         "rev": (lambda xs: statistics.median(xs) if xs else None)([v["rev"] for v in of if v["rev"] is not None])})
    clear: list[dict] = []
    unclear: list[str] = []
    hour = [(m["v"], math.log(m["times"]["watch"] / m["times"]["sec"])) for m in ms]
    for name, has in LIVE:
        _tell(name, [x for v, x in hour if has(v)], [x for v, x in hour if not has(v)], clear, unclear)
    if any(d in unclear for d in DAYS):  # one name for all seven, or for the rest of them
        rest = "the other days" if any(c["name"] in DAYS for c in clear) else "the day of the week"
        unclear = [n for n in unclear if n not in DAYS] + [rest]
    return {"double": 2 ** slope if off and slope / off >= SURE else None, "rows": rows, "clear": clear, "unclear": unclear}


def page(vs: list[dict], today: dt.date, read: dt.date, kind: str = "Video") -> dict:
    """Every upload of one kind from the last half year, newest first: the settled ones with a verdict, the others with their numbers so far."""
    start, last = since(today), min(today, read - settled(kind))
    mine = [v for v in vs if v["type"] == kind and start <= _day(v) <= today]
    ms = measure([v for v in mine if _day(v) <= last], kind)
    shown = defaultdict(list)
    for m in ms:
        shown[m["v"]["ticker"]].append(m["times"]["shown"])
    out = []
    for m in reversed(ms):
        v, t = m["v"], m["times"]
        how, cause = why(t, kind)
        best = None
        if how == "poor" and cause and cause[0] in ("clicked", "stayed"):
            # The one about the same stock that did this best, to hold next to it
            others = [o for o in ms if o["v"]["ticker"] == v["ticker"] and v["ticker"] and o["times"][cause[0]] >= max(1.0, t[cause[0]] * 1.25)]
            top = max(others, key=lambda o: o["times"][cause[0]], default=None)
            best = top and {"id": top["v"]["id"], "title": top["v"]["title"], "date": top["v"]["date"], "for": cause[0], "ctr": top["v"]["ctr"], "minutes": _held(top["v"]), "times": top["times"][cause[0]]}
        others, parts = shown[v["ticker"]], [k for k in ("shown", "clicked", "stayed") if k in t]
        out.append({"id": v["id"], "title": v["title"], "label": v["ticker"], "date": v["date"], "sec": v["sec"], "how": how, "why": cause, "best": best,
                    "times": {k: t[k] for k in ("watch", *parts)}, "mark": {k: (t[k] >= HIGH[kind][k]) - (t[k] <= LOW[kind][k]) for k in parts},
                    "is": {"watch": v["watch"], "shown": v["views"] if kind == "Short" else v["imp"], "clicked": v["ctr"], "stayed": _held(v)},
                    "usual": {"watch": m["usual"]["watch"], "shown": m["usual"]["shown"], "clicked": m["usual"].get("clicked", 0), "stayed": m["usual"]["held"]},
                    "topic": statistics.median(others) if v["ticker"] and len(others) >= ENOUGH else None})
    judged = {v["id"] for v in out}
    waiting = [{"id": v["id"], "title": v["title"], "label": v["ticker"], "date": v["date"], "sec": v["sec"], "new": _day(v) > last,
                "is": {"watch": v["watch"], "shown": v["views"] if kind == "Short" else v["imp"], "clicked": v["ctr"], "stayed": _held(v) if v["views"] and v["watch"] is not None else None}}
               for v in sorted(mine, key=_day, reverse=True) if v["id"] not in judged]
    total = lambda k: sum(v[k] or 0 for v in mine)
    return {"videos": out, "waiting": waiting, "since": start.isoformat(), "new": sum(_day(v) > last for v in mine), "needed": NEEDED + 1, "days": settled(kind).days, "settled": sum(_day(v) <= last for v in mine),
            "total": {"n": len(mine), **{k: total(k) for k in ("views", "watch", "rev", "subs")}, "share": total("watch") / (sum(v["watch"] or 0 for v in vs if start <= _day(v) <= today) or 1)},
            "habits": habits(ms) if kind != "Short" and ms else {"clear": [], "unclear": []}, "live": live(ms) if kind == "Livestream" and ms else None}


# ---------- how it was made, from its rough cut ----------

_READ: dict[str, tuple[str, dict]] = {}


def _place(clips: list[dict], sec: float) -> float | None:
    """Where a moment of the recording is in the finished video. Nothing if it was cut."""
    c = next((c for c in clips if c["src_start"] <= sec < c["src_end"]), None)
    return c["tl_start"] + sec - c["src_start"] if c else None


def opening(timeline: dict, analysis: dict, visuals: dict, motion: dict) -> dict | None:
    """The first words, and when something other than him is on screen."""
    clips, units = timeline.get("clips") or [], {u["uid"]: u for u in analysis.get("units") or []}
    if not clips:
        return None
    said, on = [], []
    for c in clips:
        for w in (w for uid in c.get("unit_ids") or [] for w in units.get(uid, {}).get("words") or []):
            if c["src_start"] <= w["start"] < c["src_end"] and c["tl_start"] + w["start"] - c["src_start"] < OPENING:
                said.append(w["word"].strip())
    for x in [*(visuals.get("placements") or []), *(motion.get("cues") or [])]:
        at = _place(clips, float(x.get("start_sec") or 0)) if x.get("enabled", True) else None
        if at is not None:
            on.append(at)
    minutes = (timeline.get("kept_duration") or clips[-1]["tl_end"]) / 60
    return {"words": " ".join(said), "first": round(min(on), 1) if on else None, "early": sum(a < OPENING for a in on), "per_minute": round(len(on) / minutes, 1) if minutes else None}


def made(vs: list[dict]) -> dict[str, dict]:
    """How each video that was cut here opens, by its id on YouTube. From his finished edit when that is known, else from the rough cut."""
    out = {}
    for video, r in cc_opening.linked(vs):
        if _READ.get(r["job"], ("",))[0] != r["at"]:
            with with_db() as conn:
                j = conn.execute("SELECT timeline_json, analysis_json, visuals_json, motion_json FROM roughcut_jobs WHERE id = ?", (r["job"],)).fetchone()
            _READ[r["job"]] = (r["at"], opening(*(json.loads(j[k] or "{}") for k in ("timeline_json", "analysis_json", "visuals_json", "motion_json"))) or {})
        found = _READ[r["job"]][1]
        if done := cc_opening.seen(video, r["job"]):
            on = done["on"]
            found = {"words": " ".join(w for at, w in done["words"] if at < OPENING), "first": round(on[0], 1) if on else None, "early": sum(a < OPENING for a in on), "per_minute": round(len(on) / (done["sec"] / 60), 1)}
        if found:
            out[video["id"]] = found
    return out


def details(vid: str, vs: list[dict]) -> dict:
    """The opening of one video next to the usual one of the others cut here."""
    all_made = made(vs)
    rest = [m for k, m in all_made.items() if k != vid]
    mid = lambda key: (lambda xs: round(statistics.median(xs), 1) if len(xs) >= ENOUGH else None)([m[key] for m in rest if m[key] is not None])
    return {"made": all_made.get(vid), "usual": {k: mid(k) for k in ("first", "early", "per_minute")}, "of": len(rest)}
