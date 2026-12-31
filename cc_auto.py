"""The channel's numbers straight from YouTube, so nobody has to download an export every month.

Views, watch time, subscribers and revenue come from YouTube's statistics. Impressions and click rate only exist in a
daily report that starts 30 days before it is first asked for, so they are added to the ones in his last export.
Nothing is used before these numbers were held next to that export, video by video, and agreed. The first time they go
through To check like an export. After that saved videos are kept up to date, and new ones still wait for him.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import logging
import re
import threading
import time
from collections import defaultdict
from typing import Any, Callable

import cc_numbers as numbers
import cc_youtube as youtube
from cc_db import with_db

log = logging.getLogger("clipcutter.auto")

STATS = "views,engagedViews,estimatedMinutesWatched,subscribersGained,subscribersLost"
REACH = "channel_reach_basic_a1"
MANY = 200             # videos per question
BACK = 6               # an export is looked for this many days before it was brought in
EVERY = 6 * 3600
ONE = dt.timedelta(days=1)
PACIFIC = dt.timedelta(hours=8)  # YouTube's day
# How far a number may be off next to the export: at least this much, or this share of it
NEAR = {"views": (2, 0.005), "watch": (0.2, 0.01), "subs": (1, 0.02), "rev": (0.05, 0.03), "imp": (5, 0.02), "ctr": (0.15, 0.03)}
ENOUGH = {"views": 20, "watch": 20, "subs": 20, "rev": 20, "imp": 5, "ctr": 5}  # videos needed to judge

_BUSY = threading.Lock()
_now: dict[str, Any] = {"busy": False, "error": "", "kind": ""}
_started = False


def _tables() -> None:
    with with_db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS channel_reach (day TEXT, video TEXT, imp INTEGER, ctr REAL, PRIMARY KEY (day, video))")
        conn.execute("CREATE TABLE IF NOT EXISTS channel_reach_days (day TEXT PRIMARY KEY, report TEXT, made TEXT)")
        conn.commit()


def _kept(name: str) -> dict:
    return json.loads(numbers._state(name) or "{}")


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


# ---------- what YouTube says ----------

def last_day(today: dt.date, ask: Callable[..., Any]) -> dt.date:
    """The last day YouTube has finished counting, for everything that is asked."""
    days = []
    for metrics in (STATS, *(["estimatedRevenue"] if youtube.money() else [])):
        rows = youtube.report(ask, startDate=(today - dt.timedelta(days=21)).isoformat(), endDate=today.isoformat(), dimensions="day", metrics=metrics, sort="day")
        if not rows:
            raise youtube.Refused("channel", "YouTube has no numbers for this sign-in. If your account has more than one channel, sign in again and pick the right one.")
        days.append(max(r["day"] for r in rows))
    return _date(min(days))


def totals(ids: list[str], start: str, end: dt.date, ask: Callable[..., Any]) -> dict[str, dict]:
    """Every video's numbers from its first day through that day."""
    out: dict[str, dict] = {}
    for i in range(0, len(ids), MANY):
        q = {"startDate": start, "endDate": end.isoformat(), "dimensions": "video", "filters": "video==" + ",".join(ids[i:i + MANY]), "maxResults": str(MANY)}
        for r in youtube.report(ask, **q, metrics=STATS, sort="-views"):
            out[r["video"]] = {"views": r["views"], "engaged": r["engagedViews"], "watch": r["estimatedMinutesWatched"] / 60, "subs": r["subscribersGained"] - r["subscribersLost"], "rev": None}
        if youtube.money():
            for r in youtube.report(ask, **q, metrics="estimatedRevenue", sort="-estimatedRevenue"):
                if r["video"] in out:
                    out[r["video"]]["rev"] = r["estimatedRevenue"]
    return out


def _seconds(iso: str) -> int:
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    return sum(int(n or 0) * by for n, by in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0


def uploads(ask: Callable[..., Any]) -> list[str]:
    """Every upload of the channel that is signed in, which has to be his."""
    mine = youtube.data(ask, "channels", part="contentDetails", mine="true").get("items") or []
    known = numbers._state("channel_id")
    if not mine or (known and mine[0]["id"] != known):
        raise youtube.Refused("channel", "This sign-in belongs to another channel. Sign in again and pick your own.")
    ids, page = [], ""
    while True:
        d = youtube.data(ask, "playlistItems", part="contentDetails", playlistId=mine[0]["contentDetails"]["relatedPlaylists"]["uploads"], maxResults="50", **({"pageToken": page} if page else {}))
        ids += [i["contentDetails"]["videoId"] for i in d.get("items") or []]
        page = d.get("nextPageToken", "")
        if not page:
            return list(dict.fromkeys(ids))


def details(ids: list[str], ask: Callable[..., Any]) -> dict[str, dict]:
    out = {}
    for i in range(0, len(ids), 50):
        for v in youtube.data(ask, "videos", part="snippet,contentDetails,status,statistics", id=",".join(ids[i:i + 50])).get("items") or []:
            out[v["id"]] = {"title": v["snippet"]["title"].strip(), "date": v["snippet"]["publishedAt"][:10],  # UTC, like the export
                            "sec": _seconds(v["contentDetails"].get("duration", "")), "seen": int((v.get("statistics") or {}).get("viewCount") or 0),
                            "public": v["status"]["privacyStatus"] == "public" and v["snippet"].get("liveBroadcastContent", "none") == "none"}
    return out


# ---------- impressions, a day at a time ----------

def collect(ask: Callable[..., Any]) -> int:
    """Fetch the daily reports that are new or were corrected. The first time this asks YouTube to start making them."""
    _tables()
    jobs = youtube.bulk(ask, "jobs").get("jobs") or []
    job = next((j for j in jobs if j["reportTypeId"] == REACH), None) or youtube.bulk(ask, "jobs", body={"reportTypeId": REACH, "name": "ClipCutter"})
    newest: dict[str, dict] = {}
    page = ""
    while True:
        d = youtube.bulk(ask, f"jobs/{job['id']}/reports", **({"pageToken": page} if page else {}))
        for r in d.get("reports") or []:
            day = (dt.datetime.fromisoformat(r["startTime"].replace("Z", "+00:00")) + dt.timedelta(hours=12) - PACIFIC).date().isoformat()  # its middle, so summer time can't shift it
            if day not in newest or r["createTime"] > newest[day]["createTime"]:
                newest[day] = r
        page = d.get("nextPageToken", "")
        if not page:
            break
    with with_db() as conn:
        have = {r["day"]: r["made"] for r in conn.execute("SELECT day, made FROM channel_reach_days").fetchall()}
    got = 0
    for day, r in sorted(newest.items()):
        if have.get(day, "") >= r["createTime"]:
            continue
        rows = list(csv.DictReader(io.StringIO(youtube.fetch(ask, r["downloadUrl"]))))
        if rows and not {"video_id", "video_thumbnail_impressions", "video_thumbnail_impressions_ctr"} <= set(rows[0]):
            raise youtube.Refused("later", "YouTube changed its report on impressions, so ClipCutter can't read it. Your export still works.")
        with with_db() as conn:
            conn.execute("DELETE FROM channel_reach WHERE day = ?", (day,))
            conn.executemany("INSERT OR REPLACE INTO channel_reach (day, video, imp, ctr) VALUES (?,?,?,?)",
                             [(day, x["video_id"], int(float(x["video_thumbnail_impressions"] or 0)), float(x["video_thumbnail_impressions_ctr"] or 0)) for x in rows if x["video_id"]])
            conn.execute("INSERT OR REPLACE INTO channel_reach_days (day, report, made) VALUES (?,?,?)", (day, r["id"], r["createTime"]))
            conn.commit()
        got += 1
    return got


class Reach:
    """The daily impressions, and which days are there without a gap."""

    def __init__(self) -> None:
        _tables()
        with with_db() as conn:
            self.days = {r["day"] for r in conn.execute("SELECT day FROM channel_reach_days").fetchall()}
            rows = conn.execute("SELECT day, video, imp, ctr FROM channel_reach").fetchall()
        # YouTube doesn't document whether 5% is sent as 5 or as 0.05. All of them together say it: one row can hold more clicks than impressions.
        whole = 1 if sum(r["imp"] * r["ctr"] for r in rows) > 0.5 * sum(r["imp"] for r in rows) else 100
        self.by: dict[str, dict[str, tuple[int, float]]] = defaultdict(dict)
        for r in rows:
            self.by[r["video"]][r["day"]] = (r["imp"], r["imp"] * r["ctr"] * whole / 100)

    def through(self, start: dt.date | None) -> dt.date | None:
        """The last day reached from there without a missing one."""
        d = start or (_date(min(self.days)) if self.days else None)
        if not d or d.isoformat() not in self.days:
            return None
        while (d + dt.timedelta(days=1)).isoformat() in self.days:
            d += dt.timedelta(days=1)
        return d

    def since(self, end: dt.date) -> dt.date:
        """The first day from which none is missing."""
        while (end - dt.timedelta(days=1)).isoformat() in self.days:
            end -= dt.timedelta(days=1)
        return end

    def sum(self, vid: str, after: str, end: str) -> tuple[float, float]:
        """Impressions and clicks after one day, through another."""
        of = [x for d, x in self.by.get(vid, {}).items() if after < d <= end]
        return sum(i for i, _ in of), sum(c for _, c in of)


# ---------- next to his last export ----------

def base() -> dict:
    """The numbers of his last export, kept as they came in, because the saved ones move on."""
    last = numbers.last_export()
    b = _kept("auto_base")
    if last and b.get("save") != last["id"]:
        d = json.loads(last["draft"]) if last["draft"] else {}
        rows = {v["id"]: {k: v[k] for k in ("title", "date", *NEAR)} for v in numbers.videos() if v["date"] >= (last["starts"] or "")}  # older ones weren't in that export
        b = {"save": last["id"], "at": dt.date.fromtimestamp(d.get("at") or last["at"]).isoformat(), "rows": rows, "day": "", "share": 0.0, "match": None}
        numbers._state("auto_base", json.dumps(b, ensure_ascii=False))
    return b


def _between(key: str, x: float, a: float, b: float) -> bool:
    least, share = NEAR[key]
    room = max(least, share * abs(x))
    return min(a, b) - room <= x <= max(a, b) + room


def compare(b: dict, start: str, ask: Callable[..., Any], reach: Reach) -> dict:
    """Find the day the export was made, then hold every number next to YouTube's of the evening before and of that evening."""
    at, rows = _date(b["at"]), b["rows"]
    newest = sorted(rows, key=lambda i: rows[i]["date"], reverse=True)[:MANY]
    ends = [totals(newest, start, at - dt.timedelta(days=n), ask) for n in range(BACK + 2)]
    none = dict.fromkeys(("views", "watch", "subs", "rev"), 0)
    fits = [sum(_between("views", rows[i]["views"] or 0, ends[n + 1].get(i, none)["views"], ends[n].get(i, none)["views"]) for i in newest) for n in range(BACK + 1)]
    n = max(range(BACK + 1), key=lambda n: (fits[n], -n))
    day, before = at - dt.timedelta(days=n), at - dt.timedelta(days=n + 1)
    late, early = totals(list(rows), start, day, ask), totals(list(rows), start, before, ask)
    total = lambda of: sum(v["views"] for v in of.values())
    b["day"] = day.isoformat()
    b["share"] = min(1.0, max(0.0, (sum(r["views"] or 0 for i, r in rows.items() if i in late) - total(early)) / ((total(late) - total(early)) or 1)))
    # An export's impressions can end a day or two before its views do, so they are looked for on their own.
    had = {i: r["imp"] for i, r in rows.items() if r["imp"] is not None}
    seen = lambda d, i: reach.sum(i, "", d.isoformat())[0]
    fit = lambda d: sum(_between("imp", n, seen(d - ONE, i), seen(d, i)) for i, n in had.items() if _date(rows[i]["date"]) > reach.since(d)) if {d.isoformat(), day.isoformat()} <= reach.days else -1
    imp_day = max((day - k * ONE for k in range(3)), key=lambda d: (fit(d), d))
    first = reach.since(imp_day) if fit(imp_day) >= 0 else None
    b["imp_day"], b["imp_share"] = day.isoformat(), b["share"]
    if first:
        whole = [i for i in had if _date(rows[i]["date"]) > first]
        a, z = (sum(seen(d, i) for i in whole) for d in (imp_day - ONE, imp_day))
        b["imp_day"], b["imp_share"] = imp_day.isoformat(), min(1.0, max(0.0, (sum(had[i] for i in whole) - a) / ((z - a) or 1)))
    out: dict[str, dict] = {k: {"right": 0, "of": 0, "off": []} for k in NEAR}
    for i, r in rows.items():
        pairs = {k: (early.get(i, none)[k], late.get(i, none)[k]) for k in none} if i in late else {}
        if first and _date(r["date"]) > first:
            (i0, c0), (i1, c1) = reach.sum(i, "", (imp_day - ONE).isoformat()), reach.sum(i, "", imp_day.isoformat())
            pairs["imp"] = (i0, i1)
            pairs["ctr"] = (100 * c0 / i0 if i0 else 100 * c1 / i1 if i1 else 0, 100 * c1 / i1 if i1 else 0)
        for k, (lo, hi) in pairs.items():
            if r[k] is None or lo is None or hi is None:
                continue
            out[k]["of"] += 1
            if _between(k, r[k], lo, hi):
                out[k]["right"] += 1
            else:
                out[k]["off"].append({"title": r["title"], "his": r[k], "ours": hi})
    for k, m in out.items():
        m["ok"] = m["of"] >= ENOUGH[k] and m["of"] - m["right"] <= max(1, 0.03 * m["of"])
        m["off"] = sorted(m["off"], key=lambda o: -abs(o["his"] - o["ours"]) / (abs(o["his"]) or 1))[:5]
    b["match"] = {"day": b["day"], "of": out, "ok": all(m["ok"] for m in out.values()), "videos": len(rows)}
    numbers._state("auto_base", json.dumps(b, ensure_ascii=False))
    return b["match"]


# ---------- bringing them in ----------

def _imp(b: dict) -> tuple[str, float]:
    """The day the export's impressions end on, and how much of that day it had."""
    return b.get("imp_day") or b.get("day") or "", b.get("imp_share", b.get("share", 0.0))


def rows(b: dict, end: dt.date, start: str, reach: Reach, ask: Callable[..., Any]) -> tuple[list[dict], dict[str, int]]:
    """What an export through that day would say, and the public view counts of the newest long videos."""
    saved = {v["id"]: v for v in numbers.videos()}
    ids = list(dict.fromkeys([*saved, *uploads(ask)]))
    now, about = totals(ids, start, end, ask), details(ids, ask)
    first, out, upto, share = reach.since(end), [], *_imp(b)
    for i in ids:
        old, new = saved.get(i), about.get(i)
        if i not in now or (not old and not (new and new["public"] and new["sec"] and new["date"] <= end.isoformat())):
            continue
        date, imp, clicks = (old or new)["date"], None, 0.0
        was = b["rows"].get(i)
        if _date(date) > first:  # every day it was up is there
            imp, clicks = reach.sum(i, "", end.isoformat())
        elif was and was["imp"] is not None and upto:  # what the export had, the rest of that day, and the days since
            part, clicked = reach.sum(i, (_date(upto) - ONE).isoformat(), upto)
            more, since = reach.sum(i, upto, end.isoformat())
            imp, clicks = was["imp"] + (1 - share) * part + more, was["imp"] * (was["ctr"] or 0) / 100 + (1 - share) * clicked + since
        out.append({"id": i, "title": new["title"] if new else old["title"], "date": date, "sec": old["sec"] if old and old["sec"] else new["sec"] if new else 0, "type": "", "ticker": "",
                    **now[i], "imp": None if imp is None else round(imp), "ctr": None if imp is None else 100 * clicks / imp if imp else 0.0})
    long = sorted((r for r in out if r["sec"] > 180 and about.get(r["id"], {}).get("public")), key=lambda r: r["date"], reverse=True)[:15]
    return out, {r["id"]: about[r["id"]]["seen"] for r in long}


def _start() -> str:
    return min((v["date"] for v in numbers.videos()), default="2013-01-01")


def _end(last: dt.date, b: dict, reach: Reach) -> dt.date | None:
    """The last day for which everything is there."""
    got = reach.through(_date(_imp(b)[0])) if b.get("day") else None
    return min(last, got) if got else None


def on() -> bool:
    return numbers._state("auto") == "on"


def stop() -> None:
    """Back to exports. What came by itself and wasn't saved goes too, or saving it would switch this on again."""
    numbers._state("auto", "")
    if (numbers.draft() or {}).get("auto"):
        numbers.discard()


def members() -> None:
    """Which videos only members can see. Without an answer the last one stands."""
    numbers._state("members_tried", str(time.time()))
    try:
        numbers.look_for_members()
    except Exception as e:
        log.info("The members-only list couldn't be read: %s", str(e)[:160])


def run(today: dt.date, ask: Callable[..., Any] = youtube._ask, changed: Callable[[], None] = lambda: None, first: bool = False) -> bool:
    """One round: collect, compare while that is open, and bring the numbers in when he uses them. first: he just said so."""
    if not _BUSY.acquire(blocking=False):
        if first:
            raise ValueError("ClipCutter is reading from YouTube right now. Try again in a minute.")
        return False
    try:
        _now.update(busy=True, error="", kind="")
        last = last_day(today, ask)
        numbers._state("auto_last", last.isoformat())
        collect(ask)
        b, reach, start = base(), Reach(), _start()
        if b and not (b["match"] or {}).get("ok") and last >= _date(b["at"]):
            compare(b, start, ask, reach)
        numbers._state("auto_read", str(time.time()))
        if not (b and (b["match"] or {}).get("ok") and (first or on())):
            return False
        end = _end(last, b, reach)
        if not end or end < _date(b["day"]) or not first and end.isoformat() <= numbers._state("auto_through"):
            return False
        if numbers.export_waits():
            if first:
                raise ValueError("An export still waits in To check. Save or discard it first.")
            return False
        found, public = rows(b, end, start, reach, ask)
        members()
        numbers.take(found, public, end.isoformat(), first and not on())
        if on():
            numbers.refresh()
            changed()
        return True
    except youtube.Refused as e:
        _now.update(error=youtube.ended() if e.kind == "login" else str(e), kind=e.kind)
        if first:
            raise ValueError(str(e)) from e
        return False
    finally:
        _now["busy"] = False
        numbers._state("auto_tried", str(time.time()))
        _BUSY.release()


def begin_loop(today: Callable[[], dt.date], changed: Callable[[], None], sleep: Callable[[float], None] = time.sleep) -> None:
    global _started
    if _started:
        return
    _started = True

    def loop() -> None:
        while True:
            sleep(150)
            try:
                if time.time() - float(numbers._state("members_tried") or 0) >= EVERY:
                    members()
                if youtube.connected() and time.time() - float(numbers._state("auto_tried") or 0) >= youtube.pause(EVERY):
                    run(today(), changed=changed)
            except Exception as e:
                log.warning("The automatic numbers couldn't be read: %s", str(e)[:160])

    threading.Thread(target=loop, daemon=True, name="channel-auto").start()


def page() -> dict:
    """Where it stands. step: 'export' none to compare with, 'wait' YouTube isn't that far yet, 'again' compared next, 'reach' impressions are missing,
    'differs', 'ready' he can use them, 'check' the first ones wait in To check, 'on'."""
    b, reach, last = base(), Reach(), numbers._state("auto_last")
    m = b.get("match")
    if not b:
        step = "export"
    elif not last or last < b["at"]:
        step = "wait"
    elif not m:
        step = "again"  # compared in the next round
    elif not m["ok"] and any(m["of"][k]["of"] < ENOUGH[k] for k in ("imp", "ctr")) and all(v["ok"] for k, v in m["of"].items() if k not in ("imp", "ctr")):
        step = "reach"
    elif not m["ok"]:
        step = "differs"
    else:
        d = numbers.draft()
        step = "on" if on() else "check" if d and d.get("auto") else "ready"
    gap = bool(on() and b.get("day") and last and reach.through(_date(_imp(b)[0])) and any(d > reach.through(_date(_imp(b)[0])).isoformat() for d in reach.days))
    return {"login": youtube.status(), "money": youtube.money(), "step": step, "match": m, "at": b.get("at", ""), "last": last, "through": numbers._state("auto_through"), "days": len(reach.days), "gap": gap,
            "read": float(numbers._state("auto_read") or 0) or None, "work": dict(_now)}
