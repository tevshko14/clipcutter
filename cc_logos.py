"""Company logos on graphics: which company a label names, and the picture that goes beside it.

Only logos Tevis has confirmed are drawn: the files in `motion_assets/custom_logos`, on his Mac and never in the
code. A label that names two companies gets none, and a company without a file just shows its name.
The engine looks a label up with `logoOf` in motion_engine/src/cleanKit.tsx; `_key` must match its `logoKey`.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
from functools import lru_cache
from typing import Any, Iterator, Optional

# Names as they are said, next to the ones cc_motion already knows. Companies without a logo are listed too:
# "Palantir / Anthropic" names two companies, so it must not get Palantir's logo.
_NAMES = {
    "META": ("meta",), "AMD": ("amd",), "INTC": ("(?<!market )intel",), "BTC": ("bitcoin",), "DELL": ("dell",), "CRDO": ("credo",),
    "PANW": ("palo alto", "palo alto networks"), "TTWO": ("take[- ]two", "take 2"), "LMND": ("lemonade",), "PPL": ("ppl",),
    "DXYZ": ("destiny tech ?100",), "SPCX": ("space ?x",), "OPENAI": ("openai",), "ANTHROPIC": ("anthropic",),
    "CLICKHOUSE": ("clickhouse",), "NOW": ("servicenow",), "ONDS": ("ondas",), "BMNR": ("bitmine",), "XAI": ("xai",),
    "BAIRD": ("baird",), "IRDM": ("iridium",), "APLD": ("applied digital",), "SAMSUNG": ("samsung",), "GS": ("goldman(?: sachs)?",),
    "MS": ("morgan stanley",), "CANTOR": ("cantor(?: fitzgerald)?",), "ETH": ("ethereum",), "PERPLEXITY": ("perplexity",),
    # Chips and hardware
    "ARM": ("arm holdings",), "MRVL": ("marvell",), "ANET": ("arista",), "TXN": ("texas instruments",), "AMAT": ("applied materials",), "LRCX": ("lam research",),
    "KLAC": ("kla",), "SNDK": ("sandisk",), "WDC": ("western digital",), "STX": ("seagate",), "IBM": ("ibm",), "CSCO": ("cisco",), "HPE": ("hpe", "hewlett packard enterprise"),
    "ALAB": ("astera(?: labs)?",), "LITE": ("lumentum",), "CLS": ("celestica",),
    # Software and internet
    "ADBE": ("adobe",), "INTU": ("intuit",), "MDB": ("mongodb",), "ZS": ("zscaler",), "FTNT": ("fortinet",), "APP": ("applovin",), "DIS": ("disney",), "RBLX": ("roblox",),
    "RDDT": ("reddit",), "PINS": ("pinterest",), "SNAP": ("snapchat", "snap inc"), "ZM": ("zoom (?:communications|video)",), "U": ("unity software", r"unity(?= \(u\))"), "PATH": ("uipath",),
    "AI": (r"c3\.?ai", "c3 ai"), "SOUN": ("soundhound(?: ai)?",),
    # Data centers, crypto, space and defense
    "CIFR": ("cipher (?:mining|digital)",), "WULF": ("terawulf",), "MSTR": ("microstrategy",), "MARA": ("mara holdings", "marathon digital"), "RIOT": ("riot (?:platforms|blockchain)",),
    "ASTS": ("ast spacemobile",), "LUNR": ("intuitive machines",), "ACHR": ("archer aviation",), "JOBY": ("joby",), "LMT": ("lockheed(?: martin)?",), "BA": ("boeing",),
    "GE": ("general electric", "ge aerospace"), "GEV": ("ge vernova",),
    # Banks and payments
    "JPM": (r"j\.?p\.? ?morgan(?: chase)?",), "BAC": ("bank of america", "bofa"), "WFC": ("wells fargo",), "C": ("citi(?:group|bank)?",), "V": ("visa inc", r"visa(?= \(v\))"), "MA": ("mastercard",),
    "AXP": ("american express", "amex"), "PYPL": ("paypal",), "XYZ": ("block inc",), "AFRM": ("affirm holdings",), "UPST": ("upstart holdings",), "NU": ("nubank", "nu holdings"),
    "BLK": ("blackrock",), "BRK-B": ("berkshire hathaway",),
    # Health and consumer
    "LLY": ("lilly",), "NVO": ("novo",), "UNH": ("united ?health(?:care)?",), "TEM": ("tempus(?: ai)?",), "JNJ": ("johnson and johnson", "j&j"), "PFE": ("pfizer",), "MRK": ("merck",),
    "ABBV": ("abbvie",), "TGT": ("target corp(?:oration)?", r"target(?= \(tgt\))"), "HD": ("home depot",), "MCD": ("mcdonald[\u2019']?s",), "SBUX": ("starbucks",), "KO": ("coca[- ]cola",),
    "PEP": ("pepsi(?:co)?",), "NKE": ("nike",), "CMG": ("chipotle",),
    # Energy, cars, China and quantum
    "XOM": ("exxon(?: ?mobil)?",), "CVX": ("chevron",), "VST": ("vistra",), "CEG": ("constellation energy",), "OKLO": ("oklo",), "SMR": ("nuscale",), "CCJ": ("cameco",),
    "NEE": ("nextera",), "BABA": ("alibaba",), "PDD": ("pdd", "pinduoduo"), "RIVN": ("rivian",), "LCID": ("lucid (?:motors|group)",), "F": ("ford",), "GM": ("general motors",),
    "IONQ": ("ionq",), "RGTI": ("rigetti",), "QBTS": ("d-wave",),
}
# Names that are also everyday words ("price target", "the strategy", "zoom in"): only when the label is just the name.
# "Target", "Strategy" and "Block" are not here at all: his cards say "Target" about prices far too often.
_ALONE = {"arm": "ARM", "snap": "SNAP", "zoom": "ZM", "unity": "U", "cipher": "CIFR", "riot": "RIOT", "archer": "ACHR", "visa": "V", "affirm": "AFRM", "upstart": "UPST", "lucid": "LCID", "ast": "ASTS", "nu": "NU"}
_ALIASES = {"GOOG": "GOOGL", "ANTH": "ANTHROPIC", "ANT": "ANTHROPIC", "SPACEX": "SPCX", "BITCOIN": "BTC", "GOOGLE": "GOOGL", "NEBIUS": "NBIS", "NVIDIA": "NVDA",
            "BMNP": "BMNR", "ETHEREUM": "ETH", "ETHUSD": "ETH", "BTCUSD": "BTC", "SQ": "XYZ", "BRK": "BRK-B", "BRK.B": "BRK-B"}
# Tickers that are also words: "NET INCOME" is not Cloudflare. These count only alone, as $NET or as (NET).
_WORDS = {"NET", "NOW", "SNOW", "COIN", "HOOD", "ARM", "APP", "SHOP", "SPOT", "COST", "UBER", "GS", "MS", "HIMS", "CRM", "META", "ALL", "GM", "F", "T", "V", "ON", "BE", "IT", "ANT", "KEY", "LOW", "CAT", "GE", "HD", "NU", "DIS", "SNAP", "PINS", "RIOT", "MARA", "LITE", "TEM", "BA"}
# Tickers that mean something else even when they stand alone: a moving average (MA), small modular reactors (SMR), a
# copyright sign, plain "AI" or "COST". These count as $MA, or where the card says it is the ticker.
_UNCLEAR = {"AI", "MA", "SMR", "C", "F", "T", "U", "V", "COST", "APP", "SPOT", "PATH", "TGT"}
# And these are topics on his cards even there, so they need the company's name on the same graphic.
_TOPICS = {"AI", "SMR"}
_COINS = {"BTC", "ETH"}
# The long-video designs that show a company's name or ticker (motion_engine/src/Clean*.tsx).
DRAWN = frozenset({
    "metric_compare", "revenue_bars", "stock_price_trace", "stock_drawdown_chart", "pip_chart_frame", "pip_versus_frame",
    "ticker_bug_overlay", "portfolio_allocation", "earnings_scorecard", "valuation_ladder", "money_flow",
})


# Two names in one label: "SB Energy & OpenAI", "Amazon / Big Tech".
_PAIR = re.compile(r"\s[/&+]\s|\s(?:vs\.?|versus)\s", re.I)
# One company with an "&" in its name.
_AMPERSAND = ((re.compile(r"johnson & johnson", re.I), "J&J"), (re.compile(r"hims & hers", re.I), "Hims"))
# Files, pictures and dates: never a label.
_NOT_LABELS = {"logos", "logoPath", "logoDataUri", "logoStageFile", "imagePath", "originalImagePath", "imageUrl", "stageFile", "clipPath", "clipUrl", "priceDates", "dateLabels", "pricePoints", "speech"}


def _key(text: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


@lru_cache(maxsize=1)
def _names() -> tuple[tuple[str, Any], ...]:
    import cc_motion as mot

    both = [(sym, n) for sym, names in _NAMES.items() for n in names]
    both += [(sym, re.escape(n)) for n, sym in mot._COMPANY_TO_TICKER.items() if n not in ("intel",)]
    return tuple((sym, re.compile(rf"(?<![a-z0-9]){n}(?![a-z0-9])", re.I)) for sym, n in both)


def symbol(text: Any) -> str:
    """The name a logo is filed under, from a ticker or a company's name."""
    raw = str(text or "").strip().upper().lstrip("$^").removesuffix("-USD")
    if raw in _ALIASES:
        return _ALIASES[raw]
    for rx, short in _AMPERSAND:
        raw = rx.sub(short, raw)
    found = {sym for sym, rx in _names() if rx.fullmatch(raw)} | {_ALONE.get(raw.lower())} - {None}
    return found.pop() if len(found) == 1 else re.sub(r"[^A-Z0-9.\-]", "", raw)


def _files() -> dict[str, tuple[str, int, int]]:
    """Every confirmed logo: name -> (path, size, time changed)."""
    import cc_motion as mot

    out = {}
    if mot.CUSTOM_LOGOS_DIR.is_dir():
        for p in sorted(mot.CUSTOM_LOGOS_DIR.iterdir()):
            if p.suffix.lower() in (".png", ".webp", ".jpg", ".jpeg") and p.is_file():
                st = p.stat()
                out[p.stem.upper()] = (str(p), st.st_size, st.st_mtime_ns)
    return out


@lru_cache(maxsize=256)
def _picture(path: str, size: int, changed: int) -> tuple[str, str]:
    """(what is in the file, the picture at drawing size as a data address). Nothing when the file can't be read."""
    from PIL import Image

    try:
        with Image.open(path) as im:
            im = im.convert("RGBA")
            im.thumbnail((256, 256), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "PNG", optimize=True)
    except Exception:
        return "", ""
    raw = buf.getvalue()
    return hashlib.sha1(raw).hexdigest()[:8], "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def company(text: Any, extra: Any = (), is_ticker: bool = False) -> str:
    """The one company a label names, or nothing when it names none or more than one."""
    t = str(text or "").strip()
    for rx, short in _AMPERSAND:
        t = rx.sub(short, t)
    if not t or _PAIR.search(t):
        return ""
    found = {sym for sym, rx in _names() if rx.search(t)} | {_ALONE.get(t.lower())} - {None}
    tickers = {sym: sym for sym, _ in _names()} | {s: s for s in extra} | _ALIASES
    alone = t.upper().lstrip("$^").removesuffix("-USD")
    if alone in tickers and (t == t.upper() or alone not in _WORDS | _UNCLEAR) and (alone not in _UNCLEAR or t[0] == "$" or (is_ticker and alone not in _TOPICS)):
        found.add(tickers[alone])
    for w in re.findall(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]{1,9}(?![A-Za-z0-9])", t):
        if w in tickers and (w not in _WORDS | _UNCLEAR or (f"({w})" in t and w not in _UNCLEAR) or f"${w}" in t):
            found.add(tickers[w])
    if len(found) > 1:
        found -= _COINS  # "BMNR ETH Holdings" is about BitMine
    return found.pop() if len(found) == 1 else ""


def _labels(v: Any, key: str = "") -> Iterator[tuple[str, bool]]:
    """Every label on a graphic, and whether the graphic itself calls it a ticker."""
    if isinstance(v, str):
        if v.strip() and len(v) <= 70:
            yield v, key in ("ticker", "symbol")
    elif isinstance(v, dict):
        for k, x in v.items():
            if k not in _NOT_LABELS:
                yield from _labels(x, k)
    elif isinstance(v, list):
        for x in v[:40]:
            yield from _labels(x, key)


def _marks(props: dict) -> tuple[dict[str, str], dict[str, tuple[str, int, int]]]:
    """Label -> company, for each label naming a company that has a confirmed logo."""
    files = _files()
    if not files:
        return {}, {}
    marks, topics = {}, set()
    for label, is_ticker in _labels(props or {}):
        sym = company(label, files, is_ticker)
        if sym in files:
            marks[_key(label)] = sym
            marks.setdefault(_key(re.sub(r"-USD$", "", label.upper())), sym)
        elif is_ticker and label.strip() in _TOPICS:
            topics.add(label.strip())
    for t in topics & set(marks.values()):
        marks[_key(t)] = t
    return marks, files


def for_props(props: dict) -> Optional[dict]:
    """What the engine needs to draw the logos on this graphic, or nothing."""
    marks, files = _marks(props)
    pictures = {sym: _picture(*files[sym])[1] for sym in set(marks.values())}
    marks = {k: sym for k, sym in marks.items() if pictures[sym]}
    return {"marks": marks, "files": {s: p for s, p in sorted(pictures.items()) if p}} if marks else None


def stamp(cue: dict) -> str:
    """Which logos a long-video graphic shows, and which picture of each. Part of the render hash."""
    if cue.get("look") != "clean" or cue.get("template") not in DRAWN:
        return ""
    marks, files = _marks(cue.get("props") or {})
    return ",".join(f"{s}:{_picture(*files[s])[0]}" for s in sorted(set(marks.values())))
