"""How new uploads do in their first days, from the view counts anyone can see on YouTube.

No key and no login: three small public feeds list the channel's 15 newest videos, livestreams and Shorts with their
views. They are read a few times a day, so two uploads can be compared at the same age instead of "so far".
The first comparison is after one day. Every day after that updates it, and after a week it is final.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import re
import statistics
import threading
import time
from collections import defaultdict
from typing import Any, Callable

import cc_advice as advice
import cc_numbers as numbers
from cc_db import with_db

log = logging.getLogger("clipcutter.early")

FEEDS = {"Video": "UULF", "Livestream": "UULV", "Short": "UUSH"}
EVERY = 6 * 3600     # seconds between two looks
AGAIN = 3600         # after a look that failed
ASK = 600            # his own button does nothing sooner than this after the last look
DAY = 86400
AGES = (1, 2, 3, 4, 5, 6, 7)  # days after which uploads are compared, each day anew until the week is over
CLOSE = 8            # up to this age every look is kept, later one a day
SHOWN = 21           # days an upload stays on the list
LOOK_BACK = 90       # days of uploads that make the usual one
ENOUGH = 5           # with fewer there is no usual one yet
STEP = 3             # uploads needed to say how much views grow from one day to the next

_LOCK = threading.Lock()
_started = False


def _tables() -> None:
    with with_db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS channel_uploads (video TEXT PRIMARY KEY, kind TEXT, title TEXT, published REAL)")
        conn.execute("CREATE TABLE IF NOT EXISTS channel_counts (video TEXT, at REAL, views INTEGER, PRIMARY KEY (video, at))")
        conn.commit()


# ---------- reading ----------

def read_feed(text: str) -> list[dict]:
    """id, title, published and views of each upload in one feed."""
    out = []
    for entry in text.split("<entry>")[1:]:
        vid, title, when, views = (re.search(p, entry) for p in (r"<yt:videoId>([\w-]+)<", r"<title>([^<]*)<", r"<published>([^<]+)<", r'views="(\d+)"'))
        if vid and title and when and views:
            out.append({"id": vid.group(1), "title": html.unescape(title.group(1)), "published": dt.datetime.fromisoformat(when.group(1).replace("Z", "+00:00")).timestamp(), "views": int(views.group(1))})
    return out


def look(channel_url: str, get: Callable[[str], str] = numbers._get, now: float | None = None) -> int:
    """Read the feeds once and keep what they say. Returns how many uploads were seen."""
    now = now or time.time()
    _tables()
    with _LOCK:
        numbers._state("counts_tried", str(now))
        channel, seen, failed = numbers.channel_id(channel_url, get), 0, 0
        if not channel:
            raise ValueError("YouTube didn't say which channel this is.")
        for kind, feed in FEEDS.items():
            try:
                found = read_feed(get(f"https://www.youtube.com/feeds/videos.xml?playlist_id={feed}{channel[2:]}"))
            except Exception as e:  # one feed missing doesn't cost the other two
                log.info("No public counts for %ss: %s", kind, str(e)[:160])
                failed += 1
                continue
            seen += len(found)
            with with_db() as conn:
                for u in found:
                    if not u["views"]:  # a stream that is planned or still on
                        continue
                    conn.execute("INSERT INTO channel_uploads (video, kind, title, published) VALUES (?,?,?,?) ON CONFLICT(video) DO UPDATE SET title = excluded.title, published = excluded.published", (u["id"], kind, u["title"], u["published"]))
                    last = conn.execute("SELECT MAX(at) AS at FROM channel_counts WHERE video = ?", (u["id"],)).fetchone()["at"]
                    if not last or now - u["published"] <= CLOSE * DAY or now - last >= 20 * 3600:
                        conn.execute("INSERT OR REPLACE INTO channel_counts (video, at, views) VALUES (?,?,?)", (u["id"], now, u["views"]))
                conn.commit()
        if not failed:
            numbers._state("counts_read", str(now))
        if not seen:
            raise ValueError("YouTube didn't answer.")
        return seen


def _when(name: str) -> float:
    return float(numbers._state(name) or 0)


def due(now: float) -> bool:
    tried, read = _when("counts_tried"), _when("counts_read")
    return now - read >= EVERY and now - tried >= (AGAIN if tried > read else EVERY) or tried > now + 60  # a clock that was set back


def begin_loop(channel_url: Callable[[], str], sleep: Callable[[float], None] = time.sleep) -> None:
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        while True:
            sleep(60)
            try:
                if due(time.time()):
                    look(channel_url())
            except Exception as e:
                log.info("Public view counts couldn't be read: %s", str(e)[:160])

    threading.Thread(target=loop, daemon=True, name="channel-counts").start()


# ---------- comparing ----------

def views_at(counts: list[tuple[float, int]], want: float, apart: float) -> int | None:
    """The views at a moment, between the looks just before and after it. Nothing if those are too far apart to say."""
    before = max((c for c in counts if c[0] <= want), default=None)
    after = min((c for c in counts if c[0] >= want), default=None)
    if not before or not after or after[0] - before[0] > apart:
        return None
    if after[0] == before[0]:
        return after[1]
    return round(before[1] + (after[1] - before[1]) * (want - before[0]) / (after[0] - before[0]))


def at_age(published: float, counts: list[tuple[float, int]], days: float) -> int | None:
    return views_at(counts, published + days * DAY, days * DAY / 2)


def growth(marks: list[dict[int, int | None]]) -> dict[int, float]:
    """The share of a week's views an upload usually has after each day, worked out one day at a time.
    An upload that was only followed for two of the days still says how much came in between them."""
    out, share = {AGES[-1]: 1.0}, 1.0
    for a, b in reversed(list(zip(AGES, AGES[1:]))):
        steps = [min(1.0, m[a] / m[b]) for m in marks if m[a] and m[b]]
        if len(steps) < STEP:
            break
        share *= statistics.median(steps)
        out[a] = share
    return out


def view(saved: list[dict], label: Callable[[str, str, str], str], now: float | None = None, read: dt.date | None = None) -> dict:
    """The newest uploads of each kind next to the usual one at the same age. saved: the videos of the last export. label: (title, kind, day) -> stock or show.
    read: the day of that export. YouTube's public list ends after 15 of a kind, so older ones of these weeks come from the export."""
    now = now or time.time()
    _tables()
    with with_db() as conn:
        uploads = [dict(r) for r in conn.execute("SELECT * FROM channel_uploads WHERE published >= ? ORDER BY published DESC", (now - (LOOK_BACK + SHOWN) * DAY,)).fetchall()]
        rows = conn.execute("SELECT video, at, views FROM channel_counts WHERE at >= ? ORDER BY at", (now - (LOOK_BACK + SHOWN) * DAY,)).fetchall()
    counts: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for r in rows:
        counts[r["video"]].append((r["at"], r["views"]))
    known = {v["id"]: v for v in saved}
    ages = {u["video"]: {a: at_age(u["published"], counts[u["video"]], a) for a in AGES} for u in uploads}

    kinds: dict[str, Any] = {}
    for kind in FEEDS:
        mine = [u for u in uploads if u["kind"] == kind and counts[u["video"]]]
        listed = {u["video"] for u in uploads}
        extra = [{"video": v["id"], "title": v["title"], "published": _noon(v["date"]), "saved": True} for v in saved
                 if read and v["type"] == kind and v["views"] and v["id"] not in listed and now - _noon(v["date"]) <= (SHOWN + 0.5) * DAY]  # the export only knows the day
        days = advice.settled(kind).days
        then = _noon(read.isoformat()) if read else now  # how old they were when they were read, not how old they are today
        ended = {v["id"]: (_noon(v["date"]), v["views"]) for v in saved if v["type"] == kind and v["views"] and numbers.new_count(v) and days * DAY <= then - _noon(v["date"]) and now - _noon(v["date"]) <= LOOK_BACK * DAY}
        for u in mine:  # the ones followed here have a newer count, and keep the usual up to date without an export
            at, views = counts[u["video"]][-1]
            if at - u["published"] >= days * DAY and now - u["published"] <= LOOK_BACK * DAY:
                ended[u["video"]] = (u["published"], views)
        shares = growth([ages[u["video"]] for u in mine])

        def usual_end(but: str = "") -> tuple[float, int]:
            """Where the others of the last weeks ended up, or of the last months if those are few."""
            rest = [(p, n) for i, (p, n) in ended.items() if i != but]
            near = [n for p, n in rest if now - p <= advice.AROUND * DAY]
            of = near if len(near) >= advice.NEEDED else [n for _, n in rest]
            return (statistics.median(of), len(of)) if len(of) >= ENOUGH else (0, len(of))

        def usual(a: int, but: str = "") -> dict | None:
            """What the usual one has after so many days: its end times how far one is by then. Without that, the others at that age."""
            end, n = usual_end(but)
            if end and a in shares:
                return {"usual": end * shares[a], "of": n, "share": shares[a], "end": end}
            others = [v for o in mine if o["video"] != but and 0 <= now - o["published"] <= LOOK_BACK * DAY for v in [ages[o["video"]][a]] if v]
            return {"usual": statistics.median(others), "of": len(others)} if len(others) >= ENOUGH else None

        out = []
        for u in sorted([u for u in mine if now - u["published"] <= SHOWN * DAY] + extra, key=lambda u: -u["published"]):
            mark = ages.get(u["video"]) or dict.fromkeys(AGES)
            seen = [(_noon(read.isoformat()), known[u["video"]]["views"])] if u.get("saved") else counts[u["video"]]
            at, views = seen[-1]
            daily = {a: {"days": a, "times": mark[a] / x["usual"], **x} for a in AGES if mark[a] for x in [usual(a, u["video"])] if x}
            against = daily[max(daily)] if daily else None
            old = (at - u["published"]) / DAY
            ends, n_ends = usual_end(u["video"])
            # After a week a video has most of its views, a livestream after two days, so where the others ended up is fair. A younger one is only held against that once it is past it.
            if ends and ((old >= days and (not against or against["days"] < days)) or (not against and views >= ends)):
                against = {"days": 0, "times": views / ends, "usual": ends, "of": n_ends}
            day = views_at(seen, at - DAY, DAY / 2)
            was, when = known.get(u["video"]), dt.datetime.fromtimestamp(u["published"], dt.timezone.utc).date().isoformat()
            next_age = next((a for a in AGES if a > old), None)
            out.append({"id": u["video"], "title": u["title"], "label": was["ticker"] if was else label(u["title"], kind, when), "published": u["published"], "age": round((now - u["published"]) / DAY, 2),
                        "views": views, "day": views - day if day is not None else None, "marks": {str(a): mark[a] for a in AGES}, "daily": {str(a): round(x["times"], 3) for a, x in daily.items()}, "against": against, "final": bool(against and old >= days),
                        "saved": bool(u.get("saved")), "line": [] if u.get("saved") else [[round((t - u["published"]) / DAY, 2), n] for t, n in seen if t - u["published"] <= CLOSE * DAY], "next": next_age})
        kinds[kind] = {"uploads": out, "days": days, "known": {str(a): sum(1 for u in mine if ages[u["video"]][a]) for a in AGES}, "usual": {str(a): usual(a) for a in AGES}}
    return {"kinds": kinds, "read": _when("counts_read") or None, "tried": _when("counts_tried") or None, "since": min((c[0][0] for c in counts.values() if c), default=None), "enough": ENOUGH, "ages": list(AGES)}


def beside_advice(page: dict, new: dict, saved: set[str]) -> dict:
    """The uploads the last export doesn't have yet, as open dots next to their stock or show. They don't move the verdict, which stays with watch hours."""
    for kind, k in page["kinds"].items():
        rows = {r["label"]: r for r in k["rows"]}
        k["early"] = 0
        for u in new["kinds"][kind]["uploads"]:
            if not u["label"] or not u["against"] or u["saved"]:
                continue
            r = rows.get(u["label"])
            if r and any(d["id"] == u["id"] for d in r["dots"]):
                continue
            day = dt.datetime.fromtimestamp(u["published"], dt.timezone.utc).date().isoformat()
            if not r:
                r = rows[u["label"]] = {"label": u["label"], "n": 0, "ratio": None, "above": 0, "say": "early", "lean": "", "watch": None, "rev": None, "per_hour": None, "uploads": 0, "hours": 0, "new": 0, "last": day, "dots": []}
                k["rows"].append(r)
            r["dots"].append({"id": u["id"], "title": u["title"], "date": day, "views": u["views"], "times": u["against"]["times"], "days": u["against"]["days"], "new": True})
            r["last"] = max(r["last"], day)
            r["fresh"] = r.get("fresh", 0) + (u["id"] not in saved)
            k["early"] += 1
    return page


def _noon(day: str) -> float:
    return dt.datetime.combine(dt.date.fromisoformat(day), dt.time(12), dt.timezone.utc).timestamp()
