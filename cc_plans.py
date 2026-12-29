"""What is coming up anyway: his monthly series, and earnings of the stocks he covers as up to three uploads each.

cc_moves says what is worth making from how past videos did. This adds what has a date. Earnings dates come from the price
service Market Desk uses, once a day, and say themselves whether a company has confirmed them. No AI.
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
import re
import statistics
import threading
import urllib.parse
import urllib.request
from typing import Any, Iterable

import cc_advice as advice
import cc_numbers as numbers
from cc_advice import _day
from cc_channel import NOT_STOCKS, name
import cc_news as news  # the whole module: it needs this one too, so WATCH may not be there yet

AHEAD = 45           # days earnings are shown before they come
SOON = 7             # days before a piece is due when it goes on this week's list
BEFORE, AFTER = 3, 1  # days from earnings to his prediction and his breakdown, about as he did them so far
GONE = 60            # days a dismissed event stays away, which is until the next earnings
LATE = 6             # days after earnings a breakdown still makes sense
COVERED = 180        # days in which two videos make a stock one he covers
SAME = 45            # days a date can move and still be the same earnings
_LOCK = threading.Lock()
_ABOUT = re.compile(r"\bearnings?\b|\bresults\b|\bguidance\b|\bQ[1-4]\b", re.I)
_LIVE = re.compile(r"\blive\b.*\b(earnings|results)\b|\bearnings\b.*\b(call|results)\b", re.I)
_AFTER = re.compile(r"breakdown|results|crushed|crashed|revealed|missed|what you|did not|didn't|recap", re.I)
_SUFFIX = re.compile(r"(\.com)?,?\s+(Inc|Corp|Corporation|Technolog(y|ies)|Group|N\.?V|Limited|Ltd|Platforms|Markets|Holdings|Immersion|Class|Co|PLC|Systems)\b.*$|\.com\b.*$", re.I)
MONTHS = ("JAN.", "FEB.", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUG.", "SEPT.", "OCT.", "NOV.", "DEC.")
FIVE = re.compile(r"\b(five|5) stocks\b.*\bbuying\b", re.I)


def on() -> bool:
    return numbers._state("plans_off") != "1"


def switch(to: bool) -> None:
    numbers._state("plans_off", "" if to else "1")


# ---------- the monthly series ----------

def _edition(d: dt.date) -> dt.date:
    """The month a five stocks video is for: the next one, or this one when it comes out in the first days."""
    return d.replace(day=1) if d.day <= 7 else (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


def five_stocks(vs: list[dict], new: Iterable[dict], cards: Iterable[dict], today: dt.date) -> dict | None:
    """His five stocks to buy, in the last week of the month. None when it is out already or not due yet."""
    made = sorted((v for v in [*(v for v in vs if v["type"] == "Video"), *new] if FIVE.search(v["title"]) and _day(v) <= today), key=_day)
    if len(made) < 3 or (today - _day(made[-1])).days > 100:  # no series, or he stopped it
        return None
    end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    if today.day <= 3 and _edition(_day(made[-1])) != today.replace(day=1):  # last month's is late
        end = today.replace(day=1) - dt.timedelta(days=1)
    month, start = _edition(end), end - dt.timedelta(days=6)
    if today < start - dt.timedelta(days=SOON) or _edition(_day(made[-1])) == month:
        return None
    card = next((c for c in cards if start - dt.timedelta(days=5) <= c["day"] <= end + dt.timedelta(days=4) and (name(c["ticker"]) == "5 STOCKS" or re.search(r"\b(five|5) stocks\b", c["title"], re.I))), None)
    stamp = f"({MONTHS[month.month - 1]} {month.year})"
    title = re.sub(r"\([^()]*\d{4}\)\s*$", stamp, made[-1]["title"])
    past = made[-6:]
    ids, ratio = {v["id"] for v in past}, [t for v, _, t in advice.beside([v for v in vs if v["type"] == "Video"])  if v["id"] in {m["id"] for m in past}]
    return {"key": f"series:five:{month:%Y-%m}", "kind": "series", "ticker": "5 STOCKS", "from": start.isoformat(), "to": end.isoformat(), "date": max(today, start).isoformat(),
            "title": title if stamp in title else f"FIVE STOCKS I'm BUYING NOW {stamp}", "last": made[-1]["date"][:10], "n": len(ids), "times": statistics.median(ratio) if ratio else None, "card": _said(card), "now": True}


def _said(card: dict | None) -> dict | None:
    return card and {"id": card["id"], "title": card["title"], "date": card["day"].isoformat()}


# ---------- earnings dates ----------

def short(company: str) -> str:
    """SoFi, from SoFi Technologies Inc."""
    return _SUFFIX.sub("", company).strip() or company


def read_dates(raw: dict) -> dict[str, dict]:
    out = {}
    for q in (raw.get("FormattedQuoteResult") or {}).get("FormattedQuote") or []:
        m = re.match(r"(\d\d)/(\d\d)/(\d{4})(.*)", str((q.get("EventData") or {}).get("next_earnings_date") or ""))
        if m and q.get("symbol"):
            sure = "est" not in m[4].lower()
            out[q["symbol"]] = {"date": f"{m[3]}-{m[1]}-{m[2]}", "sure": sure, "when": {"B": "before", "A": "after"}.get(q["EventData"].get("announce_time"), "") if sure else "", "name": short(str(q.get("name") or q["symbol"]))}
    return out


def _fetch(stocks: list[str]) -> dict[str, dict]:
    query = urllib.parse.urlencode({"symbols": "|".join(stocks), "requestMethod": "itv", "noform": 1, "partnerId": 2, "fund": 1, "exthrs": 1, "output": "json", "events": 1})
    req = urllib.request.Request(f"https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?{query}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return read_dates(json.loads(r.read().decode("utf-8")))


def _saved() -> dict:
    try:
        return json.loads(numbers._state("earnings_dates") or "{}")
    except ValueError:
        return {}


def known_name(ticker: str) -> str:
    return str((_saved().get("dates") or {}).get(ticker, {}).get("name") or "")


def join(old: dict[str, dict], new: dict[str, dict]) -> dict[str, dict]:
    """The new dates. The service moves on to the next quarter right after a report, so the one that just was is kept for its breakdown."""
    out = dict(old)
    for t, d in new.items():
        was = old.get(t, {})
        jumped = was and (dt.date.fromisoformat(d["date"]) - dt.date.fromisoformat(was["date"])).days > SAME
        out[t] = {**d, "past": was["date"] if jumped else was.get("past", "")}
    return out


def refresh(stocks: list[str], today: dt.date) -> None:
    """Ask for the dates again, and try once more tomorrow when it doesn't answer."""
    with _LOCK:
        s = _saved()
        if s.get("asked") == today.isoformat() and set(stocks) <= set(s.get("for", [])):
            return
        try:
            s["dates"] = join(s.get("dates", {}), _fetch(stocks))
            s["at"] = today.isoformat()
        except Exception as e:  # the last dates stay
            print(f"[earnings dates] {type(e).__name__}: {e}", flush=True)
        numbers._state("earnings_dates", json.dumps({**s, "asked": today.isoformat(), "for": stocks}))


def dates(stocks: list[str], today: dt.date) -> tuple[dict[str, dict], bool]:
    """The saved dates, and whether newer ones are on their way."""
    s = _saved()
    asked = s.get("asked") == today.isoformat() and set(stocks) <= set(s.get("for", []))
    if stocks and not asked and not _LOCK.locked():
        threading.Thread(target=refresh, args=(stocks, today), daemon=True).start()
    return s.get("dates", {}), bool(stocks) and not asked


# ---------- earnings as up to three uploads ----------

def _names(title: str, ticker: str, company: str) -> bool:
    first = company.split()[0].lower() if company else ""
    return bool(re.search(rf"\b{re.escape(ticker)}\b", title)) or len(first) >= 4 and first in title.lower()


def _stocks(vs: list[dict], today: dt.date) -> set[str]:
    return {t for v in vs if (today - _day(v)).days <= 365 and re.fullmatch(r"[A-Z]{1,5}", t := name(v["ticker"])) and t not in NOT_STOCKS and t != "MACRO"}


def covered(vs: list[dict], today: dt.date, known: dict[str, dict]) -> set[str]:
    """Stocks with two videos in half a year, or an earnings livestream in the last one."""
    n: dict[str, int] = {}
    for v in vs:
        if v["type"] == "Video" and (today - _day(v)).days <= COVERED:
            n[name(v["ticker"])] = n.get(name(v["ticker"]), 0) + 1
    live = [v["title"] for v in vs if v["type"] == "Livestream" and (today - _day(v)).days <= 365 and _LIVE.search(v["title"])]
    return {t for t in known if n.get(t, 0) >= 2 or any(_names(x, t, known[t]["name"]) for x in live)}


def last_time(ticker: str, company: str, vs: list[dict], today: dt.date) -> dict:
    """What he made of this stock's last earnings: prediction, stream and breakdown, with the quarter his titles gave."""
    of = sorted((v for v in vs if v["type"] in ("Video", "Livestream") and 10 < (today - _day(v)).days <= 130 and _ABOUT.search(v["title"])
                 and (name(v["ticker"]) == ticker or v["type"] == "Livestream" and _LIVE.search(v["title"]) and _names(v["title"], ticker, company))), key=_day)
    of = [v for v in of if (_day(of[-1]) - _day(v)).days <= 12]
    out: dict[str, Any] = {}
    stream = next((v for v in of if v["type"] == "Livestream" and _LIVE.search(v["title"])), None)
    for v in of:
        if v is stream:
            step = "stream"
        elif v["type"] != "Video":
            continue
        elif stream and _day(v) != _day(stream):
            step = "before" if _day(v) < _day(stream) else "after"
        else:
            step = "after" if stream or _AFTER.search(v["title"]) else "before"
        out.setdefault(step, {"title": v["title"], "date": v["date"][:10], "watch": v.get("watch")})
    q = next((m[1] for v in of if (m := re.search(r"\bQ([1-4])\b", v["title"], re.I))), None)
    return {"made": out, "quarter": f"Q{int(q) % 4 + 1}" if q else ""}


def streams(vs: list[dict], today: dt.date) -> dict | None:
    """How his earnings livestreams did next to his usual one."""
    of = [t for v, d, t in advice.beside([v for v in vs if v["type"] == "Livestream"]) if (today - d).days <= 365 and _LIVE.search(v["title"])]
    return {"n": len(of), "times": statistics.median(of), "above": sum(t > 1 for t in of)} if len(of) >= advice.ENOUGH else None


def _event(t: str, d: dict, day: dt.date, vs: list[dict], new: list[dict], cards: list[dict], today: dt.date) -> dict:
    past = last_time(t, d["name"], vs, today)
    q = f" {past['quarter']}" if past["quarter"] else ""
    ups = [v for v in [*vs, *new] if v.get("type", "Video") == "Video" and name(v["ticker"]) == t]
    live = [v for v in vs if v["type"] == "Livestream" and _LIVE.search(v["title"]) and (name(v["ticker"]) == t or _names(v["title"], t, d["name"]))]
    steps = []
    for step, at, a, b, title in (
        ("before", day - dt.timedelta(days=BEFORE), day - dt.timedelta(days=10), day - dt.timedelta(days=1), f"{d['name']}{q} Earnings: My Predictions"),
        ("stream", day, day - dt.timedelta(days=1), day + dt.timedelta(days=1), f"LIVE: {d['name'].upper()}{q} EARNINGS CALL & RESULTS"),
        ("after", day + dt.timedelta(days=AFTER), day, day + dt.timedelta(days=LATE), f"What You MISSED About {d['name']}{q} Earnings"),
    ):
        of = live if step == "stream" else [v for v in ups if _ABOUT.search(v["title"])]
        done = next((v for v in of if a <= _day(v) <= min(b, today)), None)
        card = None if step == "stream" or done else next((c for c in cards if name(c["ticker"]) == t and a <= c["day"] <= b and re.search(rf"predict|preview|{_ABOUT.pattern}", c["title"], re.I)), None)
        over = today > (day if step == "stream" else b)  # his numbers may not have the stream yet, but its day is gone
        steps.append({"step": step, "date": (at if over else max(at, today)).isoformat(), "title": title, "done": done and done["title"], "card": _said(card), "gone": not done and over})
    left = next((s for s in steps if not s["done"] and not s["gone"]), None)
    return {"key": f"earnings:{t}", "kind": "earnings", "ticker": t, "name": d["name"], "date": day.isoformat(), "sure": d["sure"] or day <= today, "when": d["when"], "steps": steps, "next": left and left["step"], "last": past["made"],
            "now": bool(left) and (dt.date.fromisoformat(left["date"]) - today).days <= SOON}


def page(vs: list[dict], new: list[dict], cards: list[dict], today: dt.date) -> dict:
    """Everything with a date, first what comes first. cards: unpublished ones with a day."""
    cards = [{**c, "day": _day(c)} for c in cards]
    known, loading = dates(sorted(_stocks(vs, today) | set(news.WATCH)), today)
    done = [v for v in vs if today - _day(v) >= advice.settled("Video")]
    by = advice.labels(done, "Video", today, today, name)
    out = []
    for t in covered(vs, today, known):
        for raw in {known[t]["date"], known[t].get("past") or known[t]["date"]}:
            day = dt.date.fromisoformat(raw)
            if -LATE <= (day - today).days <= AHEAD:
                e = _event(t, known[t], day, vs, new, cards, today)
                if e["next"]:
                    r = by.get(t, {})
                    out.append({**e, "times": r.get("ratio") if r.get("n", 0) >= advice.FEW else None})
    five = five_stocks(vs, new, cards, today)
    return {"list": ([five] if five else []) + sorted(out, key=lambda e: (e["date"], -(e["times"] or 0))), "streams": streams(vs, today), "loading": loading}
