"""The channel's numbers: a YouTube Studio export comes in, is checked, and waits until Tevis presses Save.

What is certain is filled in. What isn't is shown to him with a suggestion. The finished file keeps his own columns,
because Ideas, Title Lab, Thumbnail Lab and the scorecard all read it.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import statistics
import threading
import time
import urllib.request
import uuid
import zipfile
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Iterable

import cc_logos
import cc_names
import cc_producer as prod
from cc_config import APP_DIR, VIEW_SHIFT_DATE
from cc_db import with_db
from cc_log import log

COLUMNS = ["Content", "Video title", "Ticker", "Type", "Video publish date", "Duration (mins)", "Duration (seconds)", "Views", "Watch time (hours)",
           "Subscribers", "Estimated revenue (USD)", "Impressions", "Impressions CTR (%)", "Month (Clean)", "Weekly Breakdown (as of Mon)", "Engaged views"]
# our name -> what YouTube Studio or his own sheet calls it
HEADS = {
    "id": ("Content",), "title": ("Video title",), "date": ("Video publish time", "Video publish date"), "sec": ("Duration", "Duration (seconds)"),
    "views": ("Views",), "watch": ("Watch time (hours)",), "subs": ("Subscribers",), "rev": ("Estimated revenue (USD)",),
    "imp": ("Thumbnail impressions", "Impressions"), "ctr": ("Thumbnail click-through rate (%)", "Impressions click-through rate (%)", "Impressions CTR (%)"),
    "engaged": ("Engaged views",), "type": ("Type",), "ticker": ("Ticker",),
}
NUMS = {"views": ("Views", "{:,.0f}"), "watch": ("Watch time (hours)", "{:.1f}"), "subs": ("Subscribers", "{:.0f}"),
        "rev": ("Estimated revenue (USD)", "${:.2f}"), "imp": ("Impressions", "{:,.0f}"), "ctr": ("Impressions CTR (%)", "{:.2f}%"),
        "engaged": ("Engaged views", "{:,.0f}")}  # only there when he adds the column in YouTube Studio
TYPES = ("Video", "Livestream", "Short")
SHIFT = VIEW_SHIFT_DATE.date()
KEEP_COPIES = 24
BIGGEST = 20_000_000  # bytes; a real export is well under one million
_LOCK = threading.RLock()


# ---------- reading ----------

def number(v: Any) -> float | None:
    s = re.sub(r"[,$%\s]", "", str(v or ""))
    try:
        return float(s)
    except ValueError:
        return None


def day(v: Any) -> dt.date | None:
    s = str(v or "").strip()
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def unpack(raw: bytes) -> str:
    """The table's text, also from the zip YouTube Studio downloads."""
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            tables = sorted((i for i in z.infolist() if i.filename.lower().endswith(".csv")), key=lambda i: "table data" not in i.filename.lower())
            if not tables:
                raise ValueError("That isn't a CSV file. In YouTube Studio, choose the comma-separated download.")
            if tables[0].file_size > BIGGEST:
                raise ValueError("That file is far too big to be a YouTube export.")
            raw = z.read(tables[0])
    return raw.decode("utf-8-sig", errors="replace")


def read_export(raw: bytes) -> list[dict]:
    """Every video in an export, or in a copy of his own sheet."""
    if len(raw) > BIGGEST:
        raise ValueError("That file is far too big to be a YouTube export.")
    try:
        table = csv.DictReader(io.StringIO(unpack(raw), newline=""))
        heads = [str(h or "").strip() for h in (table.fieldnames or [])]
        table.fieldnames = heads
        at = {k: next((h for h in names if h in heads), "") for k, names in HEADS.items()}
        missing = [HEADS[k][0] for k in ("id", "title", "date", "sec", "views", "watch", "imp", "ctr") if not at[k]]
        if missing:
            raise ValueError(f"That file has no {' or '.join(missing)} column, so it isn't the video table from YouTube Studio.")
        rows, seen = [], set()
        for r in table:
            vid, title, when = (r.get(at["id"]) or "").strip(), (r.get(at["title"]) or "").strip(), day(r.get(at["date"]))
            if not vid or not title or not when or vid in seen:  # the total on top, the note at the end
                continue
            seen.add(vid)
            row = {"id": vid, "title": title, "date": when.isoformat(), "sec": int(number(r.get(at["sec"])) or 0)}
            row.update({k: number(r.get(at[k])) if at[k] else None for k in NUMS})
            kind, ticker = (r.get(at["type"]) or "").strip() if at["type"] else "", (r.get(at["ticker"]) or "").strip().upper() if at["ticker"] else ""
            row.update(type=kind if kind in TYPES else "", ticker=ticker)
            rows.append(row)
    except (zipfile.BadZipFile, csv.Error) as e:
        raise ValueError("That file can't be read. Download it from YouTube Studio again.") from e
    if not rows:
        raise ValueError("There are no videos in that file.")
    return rows


def path() -> Path:
    return prod.get_neon_dir() / "Production" / "_Analytics" / "youtube_analytics_latest.csv"


def _sheet(text: str) -> tuple[list[str], list[dict]]:
    table = csv.DictReader(io.StringIO(text, newline=""))
    heads = list(table.fieldnames or [])
    return heads + [c for c in COLUMNS if c not in heads], [r for r in table if (r.get("Content") or "").strip() and (r.get("Video title") or "").strip()]


def _load() -> tuple[list[str], list[dict]]:
    p = path()
    return _sheet(p.read_text(encoding="utf-8-sig")) if p.is_file() else (list(COLUMNS), [])


def video(r: dict) -> dict:
    """One row of his file as numbers."""
    when = day(r.get("Video publish date"))
    return {"id": r["Content"].strip(), "title": r["Video title"].strip(), "ticker": (r.get("Ticker") or "").strip().upper(), "type": (r.get("Type") or "").strip(),
            "date": when.isoformat() if when else "", "sec": int(number(r.get("Duration (seconds)")) or 0), **{k: number(r.get(col)) for k, (col, _) in NUMS.items()}}


def videos() -> list[dict]:
    return [v for v in map(video, _load()[1]) if v["date"]]


def week(d: dt.date) -> str:
    """Like WEEKNUM(date, 2) in his sheet: weeks start on Monday, week 1 holds January 1."""
    return f"{d:%y}-{(d.timetuple().tm_yday - 1 + dt.date(d.year, 1, 1).weekday()) // 7 + 1:02d}"


def _cells(e: dict) -> dict:
    return {col: fmt.format(e[k]) for k, (col, fmt) in NUMS.items() if e.get(k) is not None}


def _row(e: dict) -> dict:
    d = dt.date.fromisoformat(e["date"])
    return {**dict.fromkeys(COLUMNS, ""), "Content": e["id"], "Video title": e["title"], "Ticker": e["ticker"], "Type": e["type"], "Video publish date": f"{d:%b} {d.day}, {d.year}",
            "Duration (mins)": f"{e['sec'] / 60:.1f}", "Duration (seconds)": str(e["sec"]), "Month (Clean)": f"{d:%b}, {d:%y}", "Weekly Breakdown (as of Mon)": week(d), **_cells(e)}


# ---------- can the numbers be trusted ----------

SHRUNK = 0.9    # a total under this share of the saved one isn't a correction, the export left views out
WHOLE = 5       # so many known videos have to be complete before the start of an export is believed
AUTO = "Straight from YouTube"
SLACK = 0.02    # YouTube takes this much back afterwards without anything being wrong
SETTLED = 7     # days after which a video's public count barely moves


def counts_from(rows: list[dict], saved: dict[str, dict]) -> str:
    """The first day this export counts fully, or "" when it counts everything.

    An export made for the last 90 days still lists older videos, with only the views of those 90 days. The file
    doesn't say so. It shows in the videos we already know: before some day nearly all of them shrank.
    """
    known = sorted((e["date"], e["views"] is None or e["views"] < SHRUNK * saved[e["id"]]["views"]) for e in rows if (saved.get(e["id"], {}).get("views") or 0) >= 20)
    if len(known) < WHOLE:
        raise ValueError("Too few of these videos are in your numbers yet to tell whether the export is complete. Export again with the dates set to Lifetime.")
    if not any(s for _, s in known):
        return ""
    best, cost = "", sum(shrank for _, shrank in known)  # "" = everything counts, and every shrunken one is an exception
    for start in sorted({d for d, _ in known}):
        wrong = sum(shrank if d >= start else not shrank for d, shrank in known)
        if wrong < cost or (wrong == cost and best):
            best, cost = start, wrong
    after = [shrank for d, shrank in known if d >= best]
    if after.count(False) < max(WHOLE, after.count(True)):
        raise ValueError("This export starts counting after your last update, so numbers would be missing. Export again with the dates set to Lifetime.")
    return best


def impossible(e: dict) -> str:
    if e["views"] is None:
        return "The export has no views for it"
    if e["views"] < 0 or (e["watch"] or 0) < 0 or (e["imp"] or 0) < 0 or not 0 <= (e["ctr"] or 0) <= 100:
        return "A number is below zero or over 100%"
    if (e["imp"] or 0) * (e["ctr"] or 0) / 100 > e["views"] * 1.02 + 2:
        return "More clicks than views"
    if (e.get("engaged") or 0) > e["views"] * 1.02 + 2:
        return "More engaged views than views"
    if e["sec"] and (e["watch"] or 0) * 3600 > e["views"] * e["sec"] * (3 if e["sec"] <= 180 else 1.05) + 60:  # Shorts loop
        return "Watched for longer than the video lasts"
    return ""


def doubt(e: dict, old: dict | None, public: dict[str, int], newest: str, slack: float = 0) -> str:
    """Why this number can't be saved without him, or nothing. slack: the small corrections YouTube makes afterwards."""
    why = impossible(e)
    if why:
        return why
    seen = public.get(e["id"])
    if seen is not None and (e["views"] > seen * 1.1 + 50 or ((dt.date.fromisoformat(newest) - dt.date.fromisoformat(e["date"])).days >= SETTLED and e["views"] < seen * 0.9 - 50)):
        return f"YouTube's public page says {seen:,} views"
    if old:
        if (old["views"] or 0) * (1 - slack) - 100 * slack > e["views"]:
            return "Fewer views than last time"
        if e["imp"] is not None and (old["imp"] or 0) * 0.98 > e["imp"]:
            return "Fewer impressions than last time"
        if (old["watch"] or 0) * 0.95 - 1 > (e["watch"] or 0):
            return "Less watch time than last time"
        if e["rev"] is not None and (old["rev"] or 0) * 0.85 - 2 > e["rev"]:
            return "A lot less revenue than last time"
    return ""


def _get(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}), timeout=8) as r:
        return r.read(8_000_000).decode("utf-8", "replace")


def channel_id(channel_url: str, get: Callable[[str], str] = _get) -> str:
    """The channel's own number, looked up once."""
    channel = _state("channel_id")
    if not channel:
        found = re.search(r'"(?:externalId|channelId)":"(UC[\w-]{22})"', get(re.sub(r"/(streams|videos|shorts)/?$", "", channel_url)))
        if not found:
            return ""
        channel = found.group(1)
        _state("channel_id", channel)
    return channel


def public_views(channel_url: str, get: Callable[[str], str] = _get) -> dict[str, int]:
    """The view counts anyone can see on the channel's 15 newest long videos. No key, no login."""
    channel = channel_id(channel_url, get)
    if not channel:
        return {}
    feed = get(f"https://www.youtube.com/feeds/videos.xml?playlist_id=UULF{channel[2:]}")
    out = {}
    for entry in feed.split("<entry>")[1:]:
        vid, views = re.search(r"<yt:videoId>([\w-]+)<", entry), re.search(r'views="(\d+)"', entry)
        if vid and views:
            out[vid.group(1)] = int(views.group(1))
    return out


# ---------- what kind of video, and about which stock ----------

SHOWS = ((r"POWER ?HOUR", "POWER HOUR"), (r"BOOTLEG|\bBTLG\b", "BOOTLEG WEEKLY"), (r"SIESTA|FIESTA", "FIESTA FRIDAY"), (r"FINTECH FRIDAYS?\b", "FINTECH FRIDAY"),
         (r"UNFILTERED", "STOCK MARKET UNFILTERED"), (r"STOCK TANK\b", "STOCK TANK"), (r"BEFORE THE BELL|\bB4TB\b", "BEFORE THE BELL"), (r"DATA CENTER MONTHLY", "DATA CENTER MONTHLY"))
SAID = {"NVDA": "jensen", "SOFI": "noto", "BMNR": "tom lee", "TTWO": "gta", "BULL": "webull", "ANT": "claude", "RKLB": "rocket ?lab", "NBIS": "nebius", "GOOGL": "google", "HIMS": "hims"}
AS_LABEL = {"ANTHROPIC": "ANT", "ANTH": "ANT", "GOOG": "GOOGL", "ETH": "BMNR"}
PRIVATE = {"OPENAI", "PERPLEXITY", "CLICKHOUSE", "XAI", "SAMSUNG"}     # named, but not a stock he labels
ANALYSTS = {"BAIRD", "CANTOR", "GS", "MS", "BAC", "WFC", "JPM", "C"}   # "Baird cut Nebius" is about Nebius
EVERYDAY = (cc_logos._WORDS | cc_logos._UNCLEAR | {"BULL", "OPEN", "OTHER", "BUYS", "SOLO", "PORTFOLIO"}) - {"META", "HIMS", "HOOD", "UBER", "ANT"}  # his titles shout, so "BUY NOW" isn't ServiceNow
CARD_WORDS = {"MACRO": "MACRO NEWS", "PORTFOLIO": "MY BUYS"}
NO_TICKER = {"", "VIDEO", "VID", "NEW", "OTHER", "CRYPTO", "PKGQA"}

# rule -> (part, what he reads, trusted from the start)
RULES = {
    "short": ("type", "3 minutes or less is a Short", True),
    "live": ("type", "A show's name in the title and 20 minutes or more is a livestream", True),
    "video": ("type", "Under 30 minutes without a show's name is a video", True),
    "long": ("type", "30 minutes or more without a show's name", False),
    "brief_show": ("type", "A show's name in the title, but only a few minutes long", False),
    "show": ("ticker", "The show's name in a livestream's title", True),
    "card": ("ticker", "The ticker on the video's card in ClipCutter", True),
    "five": ("ticker", "Five stocks in the title", False),
    "dollar": ("ticker", "One $TICKER in the title", False),
    "one": ("ticker", "One company in the title", False),
    "ending": ("ticker", "The title ends like earlier ones with the same label", False),
    "card_like": ("ticker", "A card with a similar title", False),
    "several": ("ticker", "Several companies in the title, the first one is suggested", False),
    "none": ("ticker", "No show or company in the title", False),
}
EARNED = 50  # approvals in a row before a rule may fill in by itself


def _plain(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def show_in(title: str) -> str:
    return next((name for rx, name in SHOWS if re.search(rx, title, re.I)), "")


def kind_of(title: str, sec: int) -> tuple[str, str]:
    show = show_in(title)
    if 0 < sec <= 180:
        return "Short", "short"
    if show and sec >= 1200:
        return "Livestream", "live"
    if show:
        return "Video", "brief_show"
    if 0 < sec < 1800:
        return "Video", "video"
    return ("Livestream" if sec > 3900 or re.search(r"\bLIVE\b|\bSTREAM\b", title) else "Video"), "long"


def stocks_in(title: str, his: Iterable[str] = ()) -> list[str]:
    """The stocks a title names, in the order they come."""
    found: dict[str, int] = {}

    def add(sym: str, at: int) -> None:
        sym = AS_LABEL.get(sym, sym)
        found[sym] = min(at, found.get(sym, at))

    for sym, rx in cc_logos._names():
        for m in rx.finditer(title):
            add(sym, m.start())
    for sym, rx in SAID.items():
        for m in re.finditer(rf"(?<![A-Za-z0-9]){rx}(?![A-Za-z0-9])", title, re.I):
            add(sym, m.start())
    known = (cc_names.TICKERS | set(his)) - EVERYDAY
    for m in re.finditer(r"(?<![A-Za-z0-9])(\$?)([A-Z]{2,5})(?![A-Za-z0-9])", title):
        if m.group(1) or m.group(2) in known:
            add(m.group(2), m.start())
    if len(set(found) - ANALYSTS) > 0:
        found = {k: v for k, v in found.items() if k not in ANALYSTS}
    return sorted(found, key=found.get)


def about(title: str, kind: str, cards: list[dict], endings: dict[str, str], his: set[str], date: str = "") -> tuple[str, str]:
    """(label, the rule that says so)."""
    if kind == "Livestream" and show_in(title):
        return show_in(title), "show"
    named = stocks_in(title, his)
    if kind != "Livestream":
        same = [c for c in cards if _plain(c["title"]) == _plain(title)]
        for c in same:
            t = CARD_WORDS.get(c["ticker"], c["ticker"])
            if t not in NO_TICKER and t == c["ticker"] and (not named or t in named):
                return t, "card"
        if re.search(r"\b(five|5) stocks\b|\bthese 5\b", title, re.I):
            return "5 STOCKS", "five"
        near = [c for c in cards if date and c["date"] and abs((dt.date.fromisoformat(c["date"]) - dt.date.fromisoformat(date)).days) <= 3
                and SequenceMatcher(None, _plain(c["title"]), _plain(title)).ratio() >= 0.72]
        for c in same + near:
            t = CARD_WORDS.get(c["ticker"], c["ticker"])
            if t not in NO_TICKER and (not named or t in named):
                return t, "card_like"
    dollars = {AS_LABEL.get(t, t) for t in re.findall(r"\$([A-Z]{2,5})\b", title)}
    if len(dollars) == 1 and set(named) == dollars:
        return named[0], "dollar"
    end = endings.get(_ending(title))
    if end:
        return end, "ending"
    stocks = [t for t in named if t not in PRIVATE]
    if stocks:
        return stocks[0], "one" if len(named) == 1 else "several"
    return "", "none"


def _ending(title: str) -> str:
    return _plain(title.rsplit("|", 1)[1]) if "|" in title else ""


def endings_of(saved: Iterable[dict]) -> dict[str, str]:
    """How his show titles end, learned from what he labeled: three or more, always the same."""
    by: dict[str, Counter] = defaultdict(Counter)
    for v in saved:
        if _ending(v["title"]) and v["ticker"]:
            by[_ending(v["title"])][v["ticker"]] += 1
    return {e: c.most_common(1)[0][0] for e, c in by.items() if len(c) == 1 and sum(c.values()) >= 3}


def his_tickers(saved: Iterable[dict]) -> set[str]:
    return {v["ticker"] for v in saved if v["type"] != "Livestream" and re.fullmatch(r"[A-Z]{2,5}", v["ticker"])}


def cards() -> list[dict]:
    out = []
    for p in prod.list_projects():
        when = str(p.get("published_at") or "")[:10]
        if when and (p.get("stage") == "published" or p.get("status") == "published"):
            out.append({"id": p["id"], "title": p.get("title") or "", "ticker": (p.get("ticker") or "").strip().upper(), "date": when if day(when) else ""})
    return out


# ---------- what is kept ----------

def _tables() -> None:
    with with_db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS channel_state (name TEXT PRIMARY KEY, value TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS channel_saves (id INTEGER PRIMARY KEY, at REAL, file TEXT, added INTEGER, updated INTEGER, starts TEXT, copy TEXT, draft TEXT, undone INTEGER DEFAULT 0)")
        conn.execute("CREATE TABLE IF NOT EXISTS channel_labels (id INTEGER PRIMARY KEY, video TEXT, part TEXT, rule TEXT, said TEXT, chosen TEXT, how TEXT, save_id INTEGER, at REAL)")
        conn.commit()


def _state(name: str, value: str | None = None) -> str:
    _tables()
    with with_db() as conn:
        if value is not None:
            conn.execute("INSERT INTO channel_state (name, value) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value = excluded.value", (name, value))
            conn.commit()
            return value
        row = conn.execute("SELECT value FROM channel_state WHERE name = ?", (name,)).fetchone()
        return row["value"] if row else ""


def draft() -> dict | None:
    raw = _state("draft")
    return json.loads(raw) if raw else None


def _keep(d: dict | None) -> None:
    _state("draft", json.dumps(d, ensure_ascii=False) if d else "")


def trusted() -> set[str]:
    """The rules that may fill in by themselves. One correction and a rule asks again, until it is right 50 times in a row."""
    _tables()
    out = set()
    with with_db() as conn:
        for rule, (_, _, from_start) in RULES.items():
            wrong = conn.execute("SELECT MAX(id) AS n FROM channel_labels WHERE rule = ? AND how = 'no'", (rule,)).fetchone()["n"]
            right = conn.execute("SELECT COUNT(*) AS n FROM channel_labels WHERE rule = ? AND how = 'yes' AND id > ?", (rule, wrong or 0)).fetchone()["n"]
            if rule != "none" and ((from_start and not wrong) or right >= EARNED):
                out.add(rule)
    return out


# ---------- an export comes in ----------

# ---------- videos only members can see ----------

def members_out() -> bool:
    return _state("members_in") != "yes"


def _members() -> set[str]:
    return set(json.loads(_state("members") or "[]"))


def read_members(page: str) -> tuple[set[str], int]:
    """The videos on YouTube's own list of members-only videos, and how many it says there are. A page shows the newest hundred."""
    said = re.search(r'"numVideosText":\{"runs":\[\{"text":"([\d,]+)"', page)
    ids = set(re.findall(r'"contentId":"([\w-]{11})"', page)) or set(re.findall(r'"playlistVideoRenderer":\{"videoId":"([\w-]{11})"', page))
    return ids, int(said.group(1).replace(",", "")) if said else 0


def _apart(d: dict) -> dict:
    """Members-only videos go to a list of their own in the draft. Their few views say nothing about how a stock or a show does."""
    out = _members() if members_out() else set()
    every = [*d["new"], *d.get("members", [])]
    d["new"] = sorted((n for n in every if n["id"] not in out), key=lambda n: n["date"], reverse=True)
    d["members"] = sorted((n for n in every if n["id"] in out), key=lambda n: n["date"], reverse=True)
    return d


def look_for_members(get: Callable[[str], str] = _get) -> int:
    """Read YouTube's list and take them out of what waits. A list that couldn't be read changes nothing."""
    channel = _state("channel_id")
    if not channel:
        return 0
    ids, said = read_members(get(f"https://www.youtube.com/playlist?list=UUMO{channel[2:]}"))
    if not ids or not said:
        return 0
    with _LOCK:
        if len(ids) < said:  # a long list only shows its newest, so the older ones stay known. A whole one replaces the last, so a video that was opened for everyone comes in.
            ids |= _members()
        with with_db() as conn:  # what is on the public lists can be seen by everyone, whatever that page says
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'channel_uploads'").fetchone():
                ids -= {r["video"] for r in conn.execute("SELECT video FROM channel_uploads").fetchall()}
        _state("members", json.dumps(sorted(ids)))
        _state("members_read", str(time.time()))
        d = draft()
        if d:
            _apart(d)
            _keep(d if d["new"] or d["held"] or d["changed"] else None)
    return len(ids)


def leave_members_out(on: bool) -> None:
    with _LOCK:
        _state("members_in", "" if on else "yes")
        d = draft()
        if d:
            _keep(_apart(d))


def begin(raw: bytes, name: str, channel_url: str = "", look: Callable[..., dict[str, int]] = public_views) -> dict:
    """Read and check an export. Nothing reaches his numbers before save()."""
    rows = read_export(raw)
    with _LOCK:
        saved = {v["id"]: v for v in videos()}
        starts = counts_from(rows, saved)
    public, looked = {}, False
    if channel_url:
        try:
            public = look(channel_url)
            looked = bool(public)
        except Exception as e:  # no internet: the other checks still stand
            log.info("Couldn't see the public view counts: %s", str(e)[:160])
    return _sort(rows, name, starts, public if looked else None)


def take(rows: list[dict], public: dict[str, int], through: str, first: bool) -> dict | None:
    """The same, for numbers that came straight from YouTube. first: he looks at them before they are used at all."""
    return _sort(rows, AUTO, "", public, {"auto": True, "through": through, "first": first}) if rows else None


def _sort(rows: list[dict], name: str, starts: str, public: dict[str, int] | None, auto: dict | None = None) -> dict:
    """What is new, what changed, and what has to wait for him."""
    looked, public = public is not None, public or {}
    slack, kept = (SLACK, json.loads(_state("auto_kept") or "{}")) if auto else (0, {})
    with _LOCK:
        saved = {v["id"]: v for v in videos()}
        ok, known, ends, his, newest = trusted(), cards(), endings_of(saved.values()), his_tickers(saved.values()), max(e["date"] for e in rows)
        out = {"id": uuid.uuid4().hex[:10], "at": time.time(), "file": name[:120], "starts": starts, "newest": newest, "seen": len(rows), "public": sum(e["id"] in public for e in rows) if looked else None,
               "engaged": any(e["engaged"] is not None for e in rows), **(auto or {}),
               "new": [], "changed": [], "held": [], "same": 0, "left": [], "missed": []}
        for e in rows:
            old = saved.get(e["id"])
            if starts and e["date"] < starts:
                out["left" if old else "missed"].append({"id": e["id"], "title": e["title"], "date": e["date"]})
                continue
            why = doubt(e, old, public, newest, slack)
            no, n = kept.get(e["id"]), e["views"] or 0
            if old and why and no is not None and no * (1 - SLACK) - 2 <= n <= max(old["views"] or 0, no * (1 + SLACK) + 2):
                out["same"] += 1  # he already said to keep the old one, and it is still the higher one
                continue
            if old:
                fresh = {**e, **{k: old[k] for k in NUMS if e[k] is None}, "type": old["type"], "ticker": old["ticker"]}  # an empty cell never wipes a number
                if why:
                    out["held"].append({"id": e["id"], "why": why, "old": old, "new": fresh, "use": None})
                elif all(_cells(fresh).get(NUMS[k][0]) == _cells(old).get(NUMS[k][0]) for k in NUMS) and fresh["title"] == old["title"]:
                    out["same"] += 1
                else:
                    out["changed"].append({"id": e["id"], "old": old, "new": fresh})
            else:
                out["new"].append({**label(e, known, ends, his, ok), "why": why, "use": None})
        before = draft()
        here = {e["id"] for e in rows} | set(saved)
        if before:  # what still waited from the last export keeps waiting, and labels he approved stay approved
            said = {n["id"]: n for n in [*before["new"], *before.get("members", [])] if n["ok"]}
            reason = lambda n: re.sub(r"[\d,]+", "", n["why"])  # a view count in it moves every day
            use = {n["id"]: (reason(n), n["use"]) for n in [*before["new"], *before["held"]]}
            for n in [*out["new"], *out["held"]]:
                if n["why"] and use.get(n["id"], ("",))[0] == reason(n):
                    n["use"] = use[n["id"]][1]
            for n in out["new"]:
                if n["id"] in said:
                    n.update({k: said[n["id"]][k] for k in ("type", "ticker", "ok")})
            out["new"] += [n for n in before["new"] if n["id"] not in here]
        _keep(_apart(out))
        return out


def label(e: dict, known: list[dict], ends: dict[str, str], his: set[str], ok: set[str]) -> dict:
    """Type and ticker for a new video. His own sheet already has them, and then they stand."""
    kind, kind_rule = (e["type"], "his") if e["type"] else kind_of(e["title"], e["sec"])
    tick, tick_rule = (e["ticker"], "his") if e["ticker"] else about(e["title"], kind, known, ends, his, e["date"])
    return {**e, "type": kind, "ticker": tick, "said": {"type": kind, "ticker": tick}, "rule": {"type": kind_rule, "ticker": tick_rule},
            "sure": {"type": kind_rule == "his" or kind_rule in ok, "ticker": bool(tick) and (tick_rule == "his" or tick_rule in ok)}, "ok": False}


def ready(n: dict) -> bool:
    """A new video that can be saved: labels sure or approved, and its numbers fine or accepted."""
    return bool(n["type"] and n["ticker"]) and (n["ok"] or all(n["sure"].values())) and (not n["why"] or n["use"] is True)


def open_questions(d: dict | None) -> int:
    """How many videos still need his answer. Numbers that came by themselves also count while they only need Save, or he wouldn't know."""
    if not d:
        return 0
    n = sum(not ready(n) and n["use"] is not False for n in d["new"]) + sum(h["use"] is None for h in d["held"])
    return n or (sum(map(ready, d["new"])) or int(d["first"]) if d.get("auto") else 0)


def _clean_label(kind: Any, ticker: Any) -> tuple[str, str]:
    kind, ticker = str(kind or "").strip(), re.sub(r"\s+", " ", str(ticker or "")).strip().upper().lstrip("$")
    if kind not in TYPES:
        raise ValueError("Pick Video, Livestream or Short.")
    if not ticker:
        raise ValueError("Type a ticker or a show name first.")
    if len(ticker) > 40:
        raise ValueError("That label is too long.")
    return kind, ticker


def answer(items: list[dict]) -> dict:
    """His word on videos that wait: {id, type, ticker} approves the labels, {id, use} settles a number, {id, ok: false} takes it back."""
    with _LOCK:
        d = draft()
        if not d:
            raise ValueError("There's nothing to check any more.")
        new, held = {n["id"]: n for n in d["new"]}, {h["id"]: h for h in d["held"]}
        for i in items:
            n = new.get(str(i.get("id")))
            if n is None and str(i.get("id")) not in held:
                raise ValueError("That video isn't waiting any more.")
            if "use" in i:
                (n or held[str(i["id"])])["use"] = i["use"] if isinstance(i["use"], bool) else None
            if n and i.get("ok") is False:
                n["ok"] = False
            elif n and ("type" in i or "ticker" in i or i.get("ok")):
                n["type"], n["ticker"] = _clean_label(i.get("type", n["type"]), i.get("ticker", n["ticker"]))
                n["ok"] = True
        _keep(d)
        return d


def discard() -> None:
    with _LOCK:
        _keep(None)


# ---------- saving, and taking it back ----------

def _mark(p: Path) -> str:
    return hashlib.sha1(p.read_bytes()).hexdigest() if p.is_file() else ""


def _write(heads: list[str], rows: list[dict]) -> None:
    rows = sorted(rows, key=lambda r: day(r.get("Video publish date")) or dt.date.min, reverse=True)
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, heads, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    _put(out.getvalue().encode("utf-8"))


def _put(data: bytes) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def _copy(when: str = "before", keep: int = KEEP_COPIES) -> str:
    """The file as it is now, set aside so this save can be undone."""
    folder = APP_DIR / "channel_numbers"
    folder.mkdir(parents=True, exist_ok=True)
    p = path()
    to = folder / f"{when} {dt.datetime.now():%Y-%m-%d %H.%M.%S} {uuid.uuid4().hex[:4]}.csv"
    to.write_bytes(p.read_bytes() if p.is_file() else b"")
    for old in sorted(folder.glob(f"{when} *.csv"))[:-keep]:
        old.unlink(missing_ok=True)
    return str(to)


def save() -> dict:
    """Put everything that is settled into his numbers. The rest keeps waiting."""
    with _LOCK:
        d = draft()
        if not d:
            raise ValueError("There's nothing to save.")
        heads, rows = _load()
        at = {r["Content"].strip(): r for r in rows}
        add = [n for n in d["new"] if ready(n) and n["id"] not in at]
        change = [c["new"] for c in d["changed"] if c["id"] in at] + [h["new"] for h in d["held"] if h["use"] is True and h["id"] in at]
        settled = {h["id"] for h in d["held"] if h["use"] is not None} | {n["id"] for n in d["new"] if n["why"] and n["use"] is False}
        if not (add or change or settled):
            raise ValueError("Nothing is settled yet. Approve a video first.")
        copy = _copy()
        for e in change:
            at[e["id"]].update({"Video title": e["title"], **_cells(e)})
        _write(heads, [*map(_row, add), *rows])
        _state("mark", _mark(path()))
        now = time.time()
        with with_db() as conn:
            sid = conn.execute("INSERT INTO channel_saves (at, file, added, updated, starts, copy, draft) VALUES (?,?,?,?,?,?,?)",
                               (now, d["file"], len(add), len(change), d["starts"], copy, json.dumps(d, ensure_ascii=False))).lastrowid
            for n in add:
                for part in ("type", "ticker"):
                    rule, said, chosen = n["rule"][part], n["said"][part], n[part]
                    if rule != "his":
                        how = "no" if said and chosen != said else "auto" if n["sure"][part] and not n["ok"] else "yes" if said else "typed"
                        conn.execute("INSERT INTO channel_labels (video, part, rule, said, chosen, how, save_id, at) VALUES (?,?,?,?,?,?,?,?)", (n["id"], part, rule, said, chosen, how, sid, now))
            conn.execute("UPDATE channel_saves SET draft = '' WHERE id <= ?", (sid - KEEP_COPIES,))
            conn.commit()
        done = {n["id"] for n in add} | settled
        d["new"] = [n for n in d["new"] if n["id"] not in done]
        d["held"] = [h for h in d["held"] if h["id"] not in done]
        d["changed"] = []
        if d.get("auto"):  # he looked at them and saved: from now on they keep themselves up to date
            no = {h["id"]: h["new"]["views"] for h in json.loads(last_save()["draft"])["held"] if h["use"] is False}
            _state("auto_kept", json.dumps({**json.loads(_state("auto_kept") or "{}"), **no}))
            _state("auto_through", d["through"])
            _state("auto", "on")
            d["first"] = False
        _keep(d if d["new"] or d["held"] else None)
        return {"added": len(add), "updated": len(change), "waiting": len(d["new"]) + len(d["held"])}


def refresh() -> int:
    """New numbers for the videos he has, straight from YouTube. Nothing is added, and what doesn't look right waits."""
    with _LOCK:
        d = draft()
        if not d or not d.get("auto"):
            return 0
        heads, rows = _load()
        at = {r["Content"].strip(): r for r in rows}
        change = [c["new"] for c in d["changed"] if c["id"] in at]
        if change:
            ours = _mark(path()) == _state("mark")
            _copy("daily", 7)
            for e in change:
                at[e["id"]].update({"Video title": e["title"], **_cells(e)})
            _write(heads, rows)
            if ours:  # otherwise an undo would lose what changed outside ClipCutter
                _state("mark", _mark(path()))
        _state("auto_through", d["through"])
        d["changed"] = []
        _keep(d if d["new"] or d["held"] else None)
        return len(change)


def last_export() -> dict | None:
    """The last export he saved."""
    _tables()
    with with_db() as conn:
        row = conn.execute("SELECT id, at, starts, draft FROM channel_saves WHERE undone = 0 AND file != ? ORDER BY id DESC LIMIT 1", (AUTO,)).fetchone()
    return dict(row) if row else None


def export_waits() -> bool:
    """An export he brought in and didn't save yet goes first."""
    d, s = draft(), last_save()
    return bool(d and not d.get("auto") and not (s and s["draft"] and json.loads(s["draft"])["id"] == d["id"]))


def last_save() -> dict | None:
    _tables()
    with with_db() as conn:
        row = conn.execute("SELECT id, at, file, added, updated, copy, draft FROM channel_saves WHERE undone = 0 ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def undo() -> None:
    """Take back the last save. What came out of that export waits again, and labels he changed since then stay changed."""
    with _LOCK:
        s = last_save()
        if not s or not s["draft"] or not Path(s["copy"]).is_file():
            raise ValueError("There's nothing to undo.")
        if _mark(path()) != _state("mark"):
            raise ValueError("Your numbers file was changed outside ClipCutter since then, so undoing would lose that change.")
        _put(Path(s["copy"]).read_bytes())
        was = json.loads(s["draft"])
        _state("auto_through", "")  # the copy may be from before the last daily update
        if was.get("first"):
            _state("auto", "")
        with with_db() as conn:
            later = conn.execute("SELECT video, part, chosen FROM channel_labels WHERE save_id IS NULL AND at > ? ORDER BY id", (s["at"],)).fetchall()
            conn.execute("DELETE FROM channel_labels WHERE save_id = ?", (s["id"],))
            conn.execute("UPDATE channel_saves SET undone = 1 WHERE id = ?", (s["id"],))
            conn.commit()
        heads, rows = _load()
        at = {r["Content"].strip(): r for r in rows}
        for e in later:
            if e["video"] in at:
                at[e["video"]][{"type": "Type", "ticker": "Ticker"}[e["part"]]] = e["chosen"]
        if later:
            _write(heads, rows)
        _state("mark", _mark(path()))
        now = draft()
        if not now or now["id"] == was["id"]:  # a newer export that waits is the one that counts
            _state("draft", s["draft"])


def set_label(vid: str, kind: str, ticker: str) -> dict:
    """He corrects a saved video. A rule that got it wrong asks from now on."""
    kind, ticker = _clean_label(kind, ticker)
    with _LOCK:
        heads, rows = _load()
        r = next((r for r in rows if r["Content"].strip() == vid), None)
        if r is None:
            raise ValueError("That video isn't in your numbers.")
        ours = _mark(path()) == _state("mark")
        now = time.time()
        _tables()
        with with_db() as conn:
            for part, col, new in (("type", "Type", kind), ("ticker", "Ticker", ticker)):
                if (r.get(col) or "").strip() == new:
                    continue
                by = conn.execute("SELECT rule, said FROM channel_labels WHERE video = ? AND part = ? AND save_id IS NOT NULL ORDER BY id DESC LIMIT 1", (vid, part)).fetchone()
                wrong = by and by["said"] and by["said"] != new
                conn.execute("INSERT INTO channel_labels (video, part, rule, said, chosen, how, save_id, at) VALUES (?,?,?,?,?,?,NULL,?)",
                             (vid, part, by["rule"] if wrong else "", by["said"] if wrong else "", new, "no" if wrong else "typed", now))
                r[col] = new
            conn.commit()
        _write(heads, rows)
        if ours:  # otherwise an undo would lose what changed outside ClipCutter
            _state("mark", _mark(path()))
        return video(r)


# ---------- the charts ----------

def _mean(xs: Iterable[float | None]) -> float | None:
    xs = [x for x in xs if x is not None]  # like AVERAGE in his sheet, empty cells don't count
    return statistics.fmean(xs) if xs else None


def _sum_up(vs: list[dict]) -> dict:
    """Exact on purpose: the page adds some of these up, and rounds only what it shows."""
    total = lambda k: sum(v.get(k) or 0 for v in vs)
    return {"n": len(vs), **{k: _mean(v.get(k) for v in vs) for k in ("views", "engaged", "watch", "rev", "ctr", "subs")},
            "all": {"watch": total("watch"), "rev": total("rev"), "subs": total("subs")}}


def taken(vs: list[dict]) -> dt.date | None:
    """The day the saved numbers were read from YouTube."""
    if not vs:
        return None
    s, days = last_export(), [dt.date.fromisoformat(max(v["date"] for v in vs))]
    if s and s["draft"]:
        days.append(dt.date.fromtimestamp(json.loads(s["draft"])["at"]))
    if _state("auto_through"):
        days.append(dt.date.fromisoformat(_state("auto_through")))
    return max(days)


def new_count(v: dict) -> bool:
    return v["date"] >= SHIFT.isoformat()


def _unfinished(month: str, read: dt.date, today: dt.date) -> str:
    """Why a month's numbers will still move: it is running, or was when they were read."""
    y, m = map(int, month.split("-"))
    after = dt.date(y + m // 12, m % 12 + 1, 1)
    return "running" if today < after else "early" if (read - after).days < SETTLED - 1 else ""


def _by_month(vs: list[dict]) -> list[tuple[str, list[dict]]]:
    by: dict[str, list[dict]] = defaultdict(list)
    for v in vs:
        by[v["date"][:7]].append(v)
    return sorted(by.items())


def _period(key: str, label: str, vs: list[dict], core: list[str], read: dt.date, today: dt.date, whole: bool = False) -> dict:
    """One stretch of time in which every view was counted the same way, each kind of video on its own. whole: the year of the change in one piece."""
    kinds = {}
    for t in TYPES:
        mine = [v for v in vs if v["type"] == t]
        groups: dict[str, list[dict]] = defaultdict(list)
        for v in mine:
            groups[v["ticker"] or "NO LABEL"].append(v)
        by = sorted(({"ticker": k, **_sum_up(g)} for k, g in groups.items()), key=lambda r: (-r["n"], -(r["views"] or 0)))
        lines = core if t == "Video" else [r["ticker"] for r in by if r["n"] >= 3][:3] if t == "Livestream" else []
        kinds[t] = {**_sum_up(mine), "by": by, "lines": lines}
    months = []
    for m, of in _by_month(vs):
        by = {t: [v for v in of if v["type"] == t] for t in TYPES}
        months.append({"month": m, "open": _unfinished(m, read, today), "part": (("from" if new_count(of[0]) else "to") if m == f"{SHIFT:%Y-%m}" and not whole else ""),
                       "kinds": {t: {**_sum_up(by[t]), "lines": {c: _sum_up([v for v in by[t] if v["ticker"] == c]) for c in kinds[t]["lines"]}} for t in TYPES}})
    long = [v["views"] or 0 for v in vs if v["type"] == "Video"]
    return {"key": key, "label": label, "new": not whole and new_count(vs[0]), "kinds": kinds, "all": _sum_up(vs), "months": months,
            "thin": bool(long) and statistics.median(long) < 100}  # saved from exports that didn't count everything


def overview(vs: list[dict], core: Iterable[str], today: dt.date | None = None, read: dt.date | None = None) -> dict:
    """His pivot tables, from the same rows. No period mixes the old and the new way of counting views, except the whole year he can switch to."""
    today, core, last = today or dt.date.today(), list(core), max((v["date"] for v in vs), default="")
    read = read or (dt.date.fromisoformat(last) if last else today)
    cut = f"{SHIFT:%b} {SHIFT.day}"
    parts: dict[tuple[int, bool], list[dict]] = defaultdict(list)
    for v in vs:
        parts[(int(v["date"][:4]), new_count(v))].append(v)
    years = []
    for (y, new), of in sorted(parts.items(), reverse=True):
        name = str(y) if y != SHIFT.year else f"{y} since {cut}" if new else f"{y} to {SHIFT - dt.timedelta(days=1):%b} {(SHIFT - dt.timedelta(days=1)).day}"
        years.append(_period(f"{y}{'new' if new and y == SHIFT.year else ''}", name, of, core, read, today))
    fresh = [v for v in vs if new_count(v)]
    since = [_period("new", f"Since {cut}, {SHIFT.year}", fresh, core, read, today)] if fresh else []
    only = sum(p["new"] for p in years) == 1  # until 2027 has videos, that year is the whole new count
    recent = _by_month([v for v in vs if v["type"] in TYPES])[-13:]
    both = [v for v in vs if v["date"][:4] == str(SHIFT.year)] if {(SHIFT.year, True), (SHIFT.year, False)} <= set(parts) else []
    whole = _period(f"{SHIFT.year}whole", str(SHIFT.year), both, core, read, today, whole=True) if both else None
    # Engaged views are counted alike before and after. They stand in for views only when every video has them.
    return {"whole": whole, "alike": all(v.get("engaged") is not None or not v["views"] for v in vs), "periods": since + [p for p in years if not (only and p["new"])], "years": [{k: p[k] for k in ("key", "label", "new", "kinds", "all", "thin")} for p in years],
            "long": [{"month": m, "open": _unfinished(m, read, today), "kinds": {t: _sum_up([v for v in of if v["type"] == t]) for t in TYPES}} for m, of in recent],
            "since": SHIFT.isoformat(), "read": read.isoformat() if vs else "", "through": last, "videos": len(vs), "engaged": any(v.get("engaged") is not None for v in vs)}


def track_record(vs: list[dict]) -> list[dict]:
    """How often each rule says what he said, on the last year of his own labels."""
    if not vs:
        return []
    since = (dt.date.fromisoformat(max(v["date"] for v in vs)) - dt.timedelta(days=365)).isoformat()
    his, ends, known, ok = his_tickers(vs), endings_of(vs), [], trusted()
    with with_db() as conn:
        machine = {r["video"] for r in conn.execute("SELECT DISTINCT video FROM channel_labels WHERE how = 'auto'").fetchall()}  # its own answers prove nothing
    n: Counter = Counter()
    hit: Counter = Counter()
    for v in vs:
        if v["date"] < since or v["id"] in machine or not v["type"] or not v["ticker"]:
            continue
        kind, rule = kind_of(v["title"], v["sec"])
        n[rule] += 1
        hit[rule] += kind == v["type"]
        tick, rule = about(v["title"], v["type"], known, ends, his)
        n[rule] += 1
        hit[rule] += tick == v["ticker"]
    return [{"rule": k, "part": part, "says": says, "auto": k in ok, "right": hit[k], "of": n[k]} for k, (part, says, _) in RULES.items()]


def labeler(vs: list[dict]) -> Callable[[str, str, str], str]:
    """The label a new upload would get by itself: (title, kind, day) -> stock or show, nothing when a rule isn't sure."""
    known, ends, his, ok = cards(), endings_of(vs), his_tickers(vs), trusted()

    def label(title: str, kind: str, date: str) -> str:
        said, rule = about(title, kind, known, ends, his, date)
        return said if rule in ok else ""
    return label


# ---------- how one video did, for its card ----------

def _alike(a: str, b: str) -> float:
    a, b = _plain(a), _plain(b)
    return 1.0 if a == b else SequenceMatcher(None, a, b).ratio()


def _find(project: dict, vs: list[dict], others: list[dict]) -> tuple[dict | None, bool]:
    """The video a card became, and whether its title says so. A title he changed on YouTube leaves the stock and the day."""
    title, when = project.get("title") or "", day(str(project.get("published_at") or "")[:10])
    if not _plain(title) or not when:
        return None, False
    apart = lambda v: abs((dt.date.fromisoformat(v["date"]) - when).days)
    near = [v for v in vs if v["type"] == "Video" and apart(v) <= 3]
    best = max(near, key=lambda v: _alike(v["title"], title), default=None)
    if best and _alike(best["title"], title) >= 0.72:
        return best, True
    ticker = (project.get("ticker") or "").strip().upper()
    ticker = CARD_WORDS.get(ticker, ticker)
    taken = lambda v: any(c["id"] != project.get("id") and _alike(c["title"], v["title"]) >= 0.72 for c in others)
    same = [v for v in near if ticker not in NO_TICKER and v["ticker"] == ticker and apart(v) <= 1 and not taken(v)]
    return (same[0], False) if len(same) == 1 else (None, False)


ENOUGH = 5  # with fewer videos there is no usual one yet


def result(project: dict, vs: list[dict], others: list[dict], read: dt.date | None = None) -> dict | None:
    """The numbers of the video a card became, next to the usual video of the half year before it, counted the same way."""
    best, by_title = _find(project, vs, others)
    if not best:
        return None
    d = dt.date.fromisoformat(best["date"])
    usual = [v for v in vs if v["type"] == "Video" and v["id"] != best["id"] and 0 <= (d - dt.date.fromisoformat(v["date"])).days <= 180 and new_count(v) == new_count(best)]
    usual = usual if len(usual) >= ENOUGH else []
    mid = lambda f: (lambda xs: round(statistics.median(xs), 2) if xs else None)([x for x in map(f, usual) if x is not None])
    held = lambda v: v["watch"] * 60 / v["views"] if v["watch"] is not None and v["views"] else None
    return {"id": best["id"], "title": best["title"], "date": best["date"], "of": len(usual), "by_title": by_title,
            "views": best["views"], "ctr": best["ctr"], "minutes": round(held(best), 2) if held(best) else None, "subs": best["subs"],
            "usual": {"views": mid(lambda v: v["views"]), "ctr": mid(lambda v: v["ctr"]), "minutes": mid(held), "subs": mid(lambda v: v["subs"])},
            "early": ((read or dt.date.fromisoformat(max(v["date"] for v in vs))) - d).days < SETTLED, "since": SHIFT.isoformat() if new_count(best) and (d - SHIFT).days < 180 else ""}
