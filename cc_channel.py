"""What to make next: today's news read against how each stock has done on the channel.

No AI and no web here. The news comes from Market Desk, the numbers from the last YouTube Studio export,
and the newest uploads from the video cards, which exist before YouTube Studio has numbers for them.
"""

from __future__ import annotations

import datetime as dt
import statistics
from collections import defaultdict

from cc_config import VIEW_SHIFT_DATE

WINDOW = 180          # days that say how a stock does now
SETTLED = 7           # days a video needs before its views say something
ENOUGH = 3            # fewer videos than this say nothing about a stock
RUNS_WELL, RUNS_LOW = 1.25, 0.7   # times the usual views
QUIET = 7             # days without a video before a good stock counts as quiet
MACRO = "MACRO"
SAME = {"MACRO NEWS": MACRO, "SPY": MACRO, "QQQ": MACRO, "DIA": MACRO, "TLT": MACRO, "BTC": "CRYPTO", "IBIT": "CRYPTO", "BITCOIN": "CRYPTO"}
NOT_STOCKS = {"", "VIDEO", "VID", "NEW", "OTHER", "OPTIONS", "MY BUYS", "5 STOCKS", "10K CHALLENGE"}


def name(ticker: str) -> str:
    t = (ticker or "").strip().upper()
    return SAME.get(t, t)


def overview(videos: list[dict], cards: list[dict], news: dict, today: dt.date, hide: frozenset | set = frozenset(), read: dt.date | None = None) -> dict:
    """videos: id, title, ticker, date, views, ctr, subs. cards: ticker, title, published (a date), also (other stocks in that video). news: one Market Desk day. hide: stocks to leave out of the quiet ones. read: the day the numbers are from.

    Only videos counted the new way are compared with each other, and only once their views have settled."""
    read, shift = read or today, VIEW_SHIFT_DATE.date()
    fair = [v for v in videos if v["date"] >= shift and (read - v["date"]).days >= SETTLED]
    recent = [v for v in fair if 0 <= (today - v["date"]).days < WINDOW]
    year = [v for v in fair if WINDOW <= (today - v["date"]).days < 365]
    usual = statistics.median(v["views"] for v in recent) if recent else 0
    through = max((v["date"] for v in videos), default=None)
    newer = [c for c in cards if not through or c["published"] > through]

    by: dict[str, list[dict]] = defaultdict(list)
    for v in recent:
        by[name(v["ticker"])].append(v)
    before: dict[str, list[dict]] = defaultdict(list)
    for v in year:
        before[name(v["ticker"])].append(v)
    last: dict[str, tuple[dt.date, str]] = {}
    for d, t, title in [(v["date"], v["ticker"], v["title"]) for v in videos] + [(c["published"], t, c["title"]) for c in newer for t in (c["ticker"], *c.get("also", []))]:
        if name(t) not in last or d >= last[name(t)][0]:
            last[name(t)] = (d, title)

    def record(t: str) -> dict:
        vs, months = by.get(t, []), 6
        if len(vs) < ENOUGH and len(vs) + len(before.get(t, [])) >= ENOUGH:
            vs, months = vs + before[t], 12
        typical = statistics.median(v["views"] for v in vs) if vs else 0
        ratio = typical / usual if usual and vs else 0
        level = "new" if len(vs) < ENOUGH else "well" if ratio >= RUNS_WELL else "low" if ratio <= RUNS_LOW else "usual"
        best = max(vs, key=lambda v: v["views"], default=None)
        ctrs, views = [v["ctr"] for v in vs if v["ctr"] is not None], sum(v["views"] for v in vs)
        seen = last.get(t)
        return {"ticker": t, "videos": len(vs), "months": months, "typical": round(typical), "ratio": round(ratio, 2), "level": level,
                "best": {"title": best["title"], "views": round(best["views"])} if best else None,
                "ctr": round(statistics.mean(ctrs), 1) if ctrs else None, "subs": round(1000 * sum(v["subs"] for v in vs) / views, 1) if views else None,
                "days": (today - seen[0]).days if seen else None, "last_title": seen[1] if seen else ""}

    def pull(r: dict) -> float:
        # A stock with one lucky video is pulled toward the usual, so it can't outrank a proven one.
        n = r["videos"]
        steady = (n * r["ratio"] + 2) / (n + 2)
        rest = 1.0 if r["days"] is None or r["days"] > 4 else 0.75 if r["days"] > 1 else 0.5
        return min(1.7, max(0.4, steady)) * rest * (0.7 if r["days"] is None else 1)  # viewers didn't come for a stock that was never covered here

    ideas: dict[str, dict] = {}
    for s in news.get("stories", []):
        if s.get("rank", 0) < 5:
            continue
        for i, t in enumerate(dict.fromkeys(name(t) for t in s["tickers"][:2])):
            if t in NOT_STOCKS:
                continue
            r = record(t)
            score = s["rank"] * pull(r) * (0.8 if i else 1)
            if t not in ideas or score > ideas[t]["score"]:
                ideas[t] = {"score": round(score, 2), "record": r, "story": s["id"]}
    picks: list[dict] = []
    for idea in sorted(ideas.values(), key=lambda x: -x["score"]):
        if len(picks) < 5 and idea["record"]["level"] != "low" and idea["story"] not in {p["story"] for p in picks}:
            picks.append(idea)

    picked = {p["record"]["ticker"] for p in picks}
    stocks = [record(t) for t in by if t not in NOT_STOCKS]
    quiet = []
    for r in sorted(stocks, key=lambda r: -r["typical"]):
        if r["ticker"] not in picked and r["ticker"] not in hide and r["level"] in ("well", "usual") and (r["days"] or 0) >= QUIET and r["ratio"] >= 1:
            story = next((s for s in sorted(news.get("stories", []), key=lambda s: -s.get("rank", 0)) if r["ticker"] in [name(t) for t in s["tickers"]]), None)
            quiet.append({"record": r, "story": story["id"] if story else ""})
    return {
        "usual": round(usual), "through": through.isoformat() if through else "", "waiting": len(newer), "since": max(shift, today - dt.timedelta(days=WINDOW - 1)).isoformat(),
        "picks": picks, "quiet": quiet[:4],
        "stocks": sorted((r for r in stocks if r["videos"] >= 2), key=lambda r: -r["typical"]),
        "recent": [{"id": v["id"], "title": v["title"], "ticker": name(v["ticker"]), "date": v["date"].isoformat(), "views": round(v["views"]), "ctr": v["ctr"],
                    "ratio": round(v["views"] / usual, 2) if usual else 0, "early": (read - v["date"]).days < SETTLED}
                   for v in sorted((v for v in videos if v["date"] >= shift and 0 <= (today - v["date"]).days < WINDOW), key=lambda v: v["date"], reverse=True)[:10]],
    }
