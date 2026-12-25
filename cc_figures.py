"""Real figures for the price vs fundamentals card: a company's revenue or profit against its share price.

The AI only says which stock, which figure and since when. The figures come from the company's own filings (SEC), and
share prices from the same place as the stock charts. A company that files yearly there (Nebius) gets its recent quarters
from Yahoo, but only when Yahoo agrees with the filings on the years both have.

Without solid, recent figures the card stays in words, as it always was. The same goes when the figures say the
opposite of the card: then Tevis gets a note. Nothing is held back.
"""

from __future__ import annotations

import datetime as dt
import functools
import json
import logging
import re
import time
import urllib.request
from typing import Any, Callable, Iterable, Optional

from cc_config import load_config

log = logging.getLogger("clipcutter")

CARD = "price_vs_fundamentals"
DATA = ("business", "businessName", "pricePoints", "priceDates", "priceName", "figuresTitle", "figuresSub")  # what is filled in here
ANY = "any"      # he asked to see the figures, whatever they say
MOST = 10        # times: beyond this the other line would look flat
YEARS = 2        # how far back when he names no moment
FRESH = 190      # days since the last quarter ended: a yearly report comes out up to three months after
POINTS = 60      # share prices on the line
NAMES = {"revenue": "Revenue", "profit": "Net profit"}
TAGS = {
    "revenue": [("Revenues", "RevenuesNetOfInterestExpense", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet")],
    # In this order: the first that is still being reported
    "profit": [("NetIncomeLoss",), ("NetIncomeLossAvailableToCommonStockholdersBasic",), ("ProfitLoss",)],
}
YAHOO = {"revenue": "OperatingRevenue", "profit": "NetIncome"}


class NoFigures(Exception):
    """Why this card stays in words, for Tevis to read."""


class Contradiction(NoFigures):
    """The figures don't show what the card says. Worth a look."""


class TooEarly(Exception):
    """It wasn't traded yet. Carries the first day it was."""


def on() -> bool:
    """Only the clean look can draw them: the classic card has words."""
    cfg = load_config()
    return bool(cfg.get("real_figures", True)) and (cfg.get("motion_look") or "clean") == "clean"


def _get(url: str, agent: str = "Mozilla/5.0") -> Any:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}), timeout=20) as r:
        return json.load(r)


def _day(text: str) -> dt.date:
    return dt.date.fromisoformat(text[:10])


# ---------- The business ----------

@functools.lru_cache(maxsize=64)
def _company(ticker: str) -> int:
    """The number the SEC files this company under, or 0."""
    hits = _get(f"https://efts.sec.gov/LATEST/search-index?keysTyped={ticker}", "research-script/1.0").get("hits", {}).get("hits") or []
    for h in hits:
        if ticker in re.split(r"[,\s]+", str(h.get("_source", {}).get("tickers") or "").upper()):
            return int(h["_id"])
    return 0


@functools.lru_cache(maxsize=16)
def _filings(ticker: str) -> dict:
    cik = _company(ticker)
    return _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", "research-script/1.0").get("facts", {}).get("us-gaap", {}) if cik else {}


def _rows(facts: dict, tag: str, unit: str = "USD", newest: bool = True) -> dict[tuple[dt.date, dt.date], tuple[float, dt.date]]:
    """{(start, end): (value, filed)}. A figure reported again later replaces the first one, unless the first is asked for."""
    out: dict = {}
    for r in sorted((facts.get(tag) or {}).get("units", {}).get(unit) or [], key=lambda r: r["filed"], reverse=not newest):
        if r.get("start"):
            out[_day(r["start"]), _day(r["end"])] = (float(r["val"]), _day(r["filed"]))
    return out


def _near(a: dt.date, b: dt.date, days: int = 10) -> bool:
    return abs((a - b).days) <= days


def twelve_months(rows: dict[tuple[dt.date, dt.date], tuple[float, dt.date]]) -> dict[dt.date, float]:
    """{end of quarter: the twelve months up to then}. Last year, plus this year so far, less the same stretch a year before."""
    years = {e: (s, v) for (s, e), (v, _) in rows.items() if 350 <= (e - s).days <= 380}
    out = {e: v for e, (_, v) in years.items()}
    for (s, e), (v, _) in sorted(rows.items(), key=lambda x: x[0][0], reverse=True):  # the longest stretch is taken last, so it counts
        if (e - s).days > 300 or e in years:
            continue
        full = next((y for end, (_, y) in years.items() if _near(end, s - dt.timedelta(days=1))), None)
        same = next((w for (a, b), (w, _) in rows.items() if _near(b, e - dt.timedelta(days=364)) and _near(a, s - dt.timedelta(days=364))), None)
        if full is not None and same is not None:
            out[e] = full + v - same
    return dict(sorted(out.items()))


def _from_filings(ticker: str, metric: str) -> dict[dt.date, float]:
    facts, best = _filings(ticker), {}
    for group in TAGS[metric]:
        found = [t for t in (twelve_months(_rows(facts, tag)) for tag in group) if t]
        if not found:
            continue
        newest = max(max(t) for t in found)
        # Of several revenue lines the biggest is the total: SoFi also reports only the part from customer contracts
        top = max((t for t in found if _near(max(t), newest)), key=lambda t: t[max(t)])
        if not best or max(top) > max(best) + dt.timedelta(days=10):
            best = top
    return best


def _from_yahoo(ticker: str, metric: str, filed: dict[dt.date, float]) -> dict[dt.date, float]:
    """Full years from the filings, and the last twelve months from four quarters on Yahoo. Only when both agree on the years they share."""
    got: dict[str, dict[dt.date, float]] = {}
    for kind in ("annual", "quarterly"):
        name = kind + YAHOO[metric]
        res = _get(f"https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{ticker}?symbol={ticker}&type={name}&period1=1500000000&period2={int(time.time()) + 86400}")
        rows = [x for r in res["timeseries"]["result"] or [] for x in r.get(name) or [] if x and x.get("currencyCode") == "USD"]
        got[kind] = {_day(x["asOfDate"]): float(x["reportedValue"]["raw"]) for x in rows}
    both = [(v, got["annual"][d]) for d, v in filed.items() if d in got["annual"]]
    if not both or any(abs(a - b) > 0.02 * abs(a) for a, b in both[-2:]):
        return {}
    last = sorted(got["quarterly"])[-4:]
    if len(last) < 4 or not 260 <= (last[-1] - last[0]).days <= 290:
        return {}
    return {**filed, last[-1]: sum(got["quarterly"][d] for d in last)}


def business(ticker: str, metric: str, today: dt.date) -> dict[dt.date, float]:
    figures = _from_filings(ticker, metric)
    if not figures:
        raise NoFigures(f"There are no company filings for {ticker} to take the figures from.")
    if (today - max(figures)).days > FRESH:
        figures = _from_yahoo(ticker, metric, figures) or figures
    if (today - max(figures)).days > FRESH:
        raise NoFigures(f"The latest {NAMES[metric].lower()} on file for {ticker} is from {max(figures):%B %Y}, which is too old.")
    return figures


# ---------- The share price ----------

def prices(ticker: str, start: dt.date, today: dt.date) -> tuple[list[tuple[dt.date, float]], list[tuple[dt.date, float]]]:
    """(closing prices since `start`, share splits). Prices from before a split are already in today's shares."""
    at = lambda d: int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
    res = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?period1={at(start)}&period2={at(today + dt.timedelta(days=1))}&interval=1d&events=split")["chart"]["result"][0]
    if str(res["meta"].get("currency") or "USD") != "USD":
        raise NoFigures(f"{ticker} isn't traded in dollars.")
    day = lambda s: dt.datetime.fromtimestamp(s, dt.timezone.utc).date()
    out = [(day(t), round(float(v), 4)) for t, v in zip(res.get("timestamp") or [], res["indicators"]["quote"][0].get("close") or []) if v]
    splits = [(day(s["date"]), s["numerator"] / s["denominator"]) for s in ((res.get("events") or {}).get("splits") or {}).values()]
    if len(out) < 40:
        raise NoFigures(f"{ticker} hasn't traded long enough to compare.")
    if (out[0][0] - start).days > 10:
        raise TooEarly(out[0][0])
    step = max(1.0, (len(out) - 1) / (POINTS - 1))
    return [out[round(i * step)] for i in range(min(len(out), POINTS))], splits


def more_shares(ticker: str, start: dt.date, splits: list[tuple[dt.date, float]]) -> Optional[float]:
    """How much the number of shares grew since `start`, splits aside. None when the filings don't say."""
    rows = {e: v for (s, e), v in _rows(_filings(ticker), "WeightedAverageNumberOfDilutedSharesOutstanding", "shares", newest=False).items() if 80 <= (e - s).days <= 100}
    then = min(rows, key=lambda e: abs((e - start).days), default=None)
    if then is None or not _near(then, start, 100) or max(rows) <= then:
        return None
    count = lambda e: rows[e][0] * functools.reduce(lambda a, s: a * s[1] if s[0] > rows[e][1] else a, splits, 1.0)
    return count(max(rows)) / count(then) - 1 if count(then) else None


# ---------- The card ----------

def _percent(v: float) -> str:
    return ("+" if v >= 0 else "\u2212") + f"{abs(v) * 100:.0f}%"


def build(ticker: str, metric: str, since: str = "", ahead: str = "business", today: Optional[dt.date] = None) -> dict:
    """{"props": what the card draws, "text": it in one line, "note": what he should know}. Raises NoFigures."""
    today = today or dt.date.today()
    all_figures = business(ticker, metric, today)
    m = re.match(r"(20\d\d)(?:-(\d\d))?", since or "")
    asked = dt.date(int(m[1]), min(12, max(1, int(m[2] or 1))), 15) if m else today - dt.timedelta(days=365 * YEARS)
    ends = [d for d in all_figures if (today - d).days <= 366 * 5]
    if len(ends) < 3:
        raise NoFigures(f"{ticker} hasn't reported often enough to compare.")
    start = min(ends[:-2], key=lambda d: abs((d - asked).days))  # at least three reports on the line
    try:
        line, splits = prices(ticker, start, today)
    except TooEarly as e:  # it went public since: begin with the first report after that
        later = [d for d in ends[:-2] if d >= e.args[0]]
        if not later:
            raise NoFigures(f"{ticker} hasn't traded long enough to compare.") from None
        start = later[0]
        line, splits = prices(ticker, start, today)
    figures = [(d, all_figures[d]) for d in ends if d >= start]
    if min(v for _, v in figures) <= 0:
        raise NoFigures(f"{ticker} made a loss in that time, so its profit can't be shown as growth.")
    grew, moved = figures[-1][1] / figures[0][1] - 1, line[-1][1] / line[0][1] - 1
    if max(grew, moved) > MOST:
        raise NoFigures("One of the two grew so much that the other would look flat.")
    name = NAMES[metric]
    text = f"{name} {_percent(grew)}, share price {_percent(moved)} since {start:%B %Y}"
    if ahead != ANY and 1 / 1.1 < (1 + grew) / (1 + moved) < 1.1:
        raise Contradiction(f"The real figures show hardly any gap: {text[0].lower()}{text[1:]}.")
    if ahead != ANY and (grew > moved) != (ahead != "price"):
        raise Contradiction(f"The real figures say the opposite of this card: {text[0].lower()}{text[1:]}.")
    extra = more_shares(ticker, start, splits)
    note = f"{ticker} has {extra * 100:.0f}% more shares than in {start:%B %Y}. Part of the gap comes from that." if extra and extra > 0.1 and grew > moved else ""
    return {"text": text, "note": note, "props": {
        "business": [{"date": d.isoformat(), "value": v} for d, v in figures], "businessName": f"{name}, last 12 months",
        "pricePoints": [v for _, v in line], "priceDates": [d.isoformat() for d, _ in line], "priceName": f"{ticker} share price",
        "figuresSub": f"Change since {start:%B %Y}. {name} through {figures[-1][0]:%B %Y}"}}


def wanted(props: dict) -> str:
    """Which figure a card compares with the share price, or "" when it's about something else."""
    if props.get("metric") in NAMES:
        return props["metric"]
    return ""


def clear(cue: dict) -> None:
    cue["props"] = {k: v for k, v in (cue.get("props") or {}).items() if k not in DATA}
    cue.pop("figures", None)


def own_title(cue: dict, before: dict) -> None:
    """A title he typed himself goes above the figures as he wrote it."""
    if str(cue["props"].get("title") or "") != str((before or {}).get("title") or ""):
        cue["props"].pop("figuresTitle", None)


def _asked(cue: dict) -> str:
    """What this card wants to know. The answer holds as long as this stays the same."""
    p = cue["props"]
    return " ".join([str(p.get("ticker") or "").strip().lstrip("$").upper(), wanted(p), str(p.get("since") or "-"), str(p.get("ahead") or "business")])


def _settled(cue: dict) -> bool:
    """Whether this card has its answer already: figures, or a reason to stay in words."""
    was = cue.get("figures") or {}
    return was.get("for") == _asked(cue) and not was.get("retry")


def fill(cues: Iterable[dict], missing: bool = False, only: Optional[set] = None, make: Optional[Callable[..., dict]] = None, today: Optional[dt.date] = None) -> int:
    """Put real figures on the cards that compare a share price with the business. Returns how many changed and need saving.

    `missing`: leave the cards that have their answer already, so a finished card isn't made again for a newer price.
    """
    changed = 0
    for cue in cues or []:
        if cue.get("template") != CARD or not isinstance(cue.get("props"), dict) or not wanted(cue["props"]) or (only and cue.get("id") not in only):
            continue
        if missing and _settled(cue) and (on() or not cue["props"].get("business")):
            continue
        stored = lambda: [json.dumps(cue.get(k), sort_keys=True) for k in ("props", "figures")]  # 35.0 and 35 are equal, but not the same once saved
        before = stored()
        _fill_one(cue, make or build, today)
        after = stored()
        if after[0] != before[0]:
            cue["status"] = "planned"
        changed += after != before
    return changed


def _fill_one(cue: dict, make: Callable[..., dict], today: Optional[dt.date]) -> None:
    clear(cue)
    p, asked = cue["props"], _asked(cue)
    ticker = asked.split(" ")[0]
    if cue.get("words_only") or not on() or not re.fullmatch(r"[A-Z]{1,5}", ticker):
        return
    try:
        got = make(ticker, wanted(p), str(p.get("since") or ""), str(p.get("ahead") or "business"), today)
    except NoFigures as e:
        cue["figures"] = {"for": asked, "why_not": str(e), **({"look": True} if isinstance(e, Contradiction) else {})}
        return
    except Exception as e:  # offline, or a site that is down: the card stays in words
        log.info("No figures for %s: %s", ticker, str(e)[:120])
        cue["figures"] = {"for": asked, "why_not": "The company figures couldn't be reached just now.", "retry": True}
        return
    cue["props"] = {**p, **got["props"]}
    if p.get("ahead") == ANY or re.search(r"\d\s*(?:%|x\b|[KMBT]\b)|\$\s*\d", str(p.get("title") or "")):  # the title could argue with the lines
        cue["props"]["figuresTitle"] = f"{ticker}: {NAMES[wanted(p)]} vs. Share Price"
    cue["figures"] = {"for": asked, "text": got["text"], **({"note": got["note"]} if got["note"] else {})}
