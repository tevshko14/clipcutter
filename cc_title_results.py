"""What viewers clicked, brought back to where titles and thumbnails are made. For titles it only adds: his playbook, the scores
and the titles the AIs write by it stay as they are. For thumbnail ideas it takes the place of older fixed numbers, unless switched off. Clicks are always next to the usual ones of the weeks around it, because views say more about
the stock than about the title.
"""

from __future__ import annotations

import datetime as dt
import re
import statistics

import cc_numbers as numbers
import cc_review as review
from cc_advice import SETTLED, _day, since

BETTER, WORSE = 1.1, 0.9   # clicks next to the usual ones
FEW = 3                    # settled videos about a stock before its own titles are used
PAIR = 2                   # good ones it takes to see a pattern, else the best of the whole channel stand in
SEEN = 0.5                 # shown to fewer people than this next to usual, and mostly fans saw it: they click anything
SAME = 0.6                 # share of words a picked title and an upload have in common when it's the same one
SOON = 14                  # days after picking in which it comes out
LABEL = {"MACRO": "MACRO NEWS"}


def _settled(vs: list[dict], today: dt.date) -> tuple[list[dict], dt.date]:
    last = min(today, (numbers.taken(vs) or today) - dt.timedelta(days=SETTLED))
    return review.measure([v for v in vs if v["type"] == "Video" and since(today) <= _day(v) <= last]), last


def _row(m: dict) -> dict:
    v = m["v"]
    return {"id": v["id"], "title": v["title"], "label": v["ticker"], "date": v["date"], "ctr": v["ctr"], "times": m["times"]["clicked"]}


def clicked(vs: list[dict], ticker: str, today: dt.date) -> dict:
    """The titles about this stock that got more or fewer clicks than usual. Where it has too few, the best of the whole channel stand in."""
    ticker = LABEL.get(ticker.strip().upper(), ticker.strip().upper())
    ms, _ = _settled(vs, today)
    fair = [m for m in ms if m["times"]["shown"] >= SEEN]
    mine = [m for m in fair if ticker and m["v"]["ticker"] == ticker]
    own = len(mine) >= FEW
    best = lambda of: [_row(m) for m in sorted(of, key=lambda m: -m["times"]["clicked"]) if m["times"]["clicked"] >= BETTER][:4]
    better = best(mine) if own else []
    borrowed = len(better) < PAIR
    return {"ticker": ticker, "own": own, "borrowed": borrowed, "n": len(mine) if own else len(fair), "better": best(fair) if borrowed else better,
            "worse": [_row(m) for m in sorted(mine if own else fair, key=lambda m: m["times"]["clicked"]) if m["times"]["clicked"] <= WORSE][:3],
            "habits": review.habits(ms)["clear"] if ms else [], "usual": statistics.median(m["v"]["ctr"] for m in ms) if ms else None}


def ask(found: dict, count: int) -> str:
    """Goes after everything the AIs are given today, and asks for one title more. Nothing when there is nothing to learn from."""
    if not found["better"]:
        return ""
    lines = lambda rows: "\n".join(f'  - "{r["title"]}" ({r["times"]:.2f}x)' for r in rows)
    channel, about = "on the whole channel", f'about {found["ticker"]}'
    worse = f"\nClicked less than usual, {about if found['own'] else channel}:\n{lines(found['worse'])}" if found["worse"] else ""
    habits = "".join(f"\nAcross all videos, titles with {h['name']} got {h['times']:.2f}x the clicks of other titles about the same stock." for h in found["habits"])
    return f"""

========================================================================
ONE EXTRA TITLE, FROM TEVIS'S OWN RESULTS
========================================================================
Everything above stays exactly as it is. First write the {count} titles by the rules above and mark your recommended one among them, without using this section.
Then add ONE more object at the end of "titles", with "from_results": true and "recommended": false.
Build that one on what viewers really clicked. The numbers are click rates next to the usual one of the weeks around it, so 1.00x is usual.

Clicked more than usual, {channel if found['borrowed'] else about}:
{lines(found['better'])}{worse}{habits}

Work out what the better ones promise that the others don't, and do that for THIS video. Never copy their wording or their topic.
Never say Tevis bought, sold or did anything that isn't in the script above.
The thumbnail and the news of the day also played a part, so take this as a hint, not a rule. It has to be true to the video, and every ban above still counts.
In "why_tevis", say in one short sentence which of these results it builds on."""


def thumbs(found: dict) -> str:
    """What the AIs hear about clicks when they think up thumbnails. Nothing when there is nothing to learn from."""
    if not found["better"]:
        return ""
    lines = lambda rows: "\n".join(f'  * {r["times"]:.2f}x ({r["ctr"]:.1f}%) "{r["title"]}"' for r in rows)
    channel, about = "on the whole channel", f'about {found["ticker"]}'
    out = [f"- His usual click rate now is {found['usual']:.1f}%. Below, 1.00x is the usual one of the weeks around each video. Title and thumbnail earned it together.",
           f"- Clicked more than usual, {channel if found['borrowed'] else about}:\n{lines(found['better'])}"]
    if found["worse"]:
        out.append(f"- Clicked less than usual, {about if found['own'] else channel}:\n{lines(found['worse'])}")
    out += [f"- Titles with {h['name']} got {h['times']:.2f}x the clicks of other titles about the same stock." for h in found["habits"]]
    out.append("- No single look (face, logo, big number, chart, number of words) is proven to win on this channel. Choose what fits this story. "
               "Never say Tevis bought, sold or did anything that isn't in the script or the title.")
    return "\n".join(out)


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (s or "").lower()))


def picked(races: list[dict], vs: list[dict], today: dt.date) -> dict[str, dict]:
    """How the titles he picked did, by race. 'times' is missing until the clicks have settled in an export."""
    ms, last = _settled(vs, today)
    times = {m["v"]["id"]: m["times"]["clicked"] for m in ms}
    out = {}
    for r in races:
        want = _words(r.get("winner_title", ""))
        if not want:
            continue
        day = dt.date.fromisoformat(r["created_at"][:10])
        near = [(len(want & _words(v["title"])) / len(want | _words(v["title"])), v) for v in vs if v["type"] == "Video" and -1 <= (_day(v) - day).days <= SOON]
        same, v = max(near, key=lambda p: p[0], default=(0, None))
        if same >= SAME:
            out[r["id"]] = {"id": v["id"], "title": v["title"], "date": v["date"], "ctr": v["ctr"] if v["id"] in times else None, "times": times.get(v["id"])}
    return out
