"""Looks at the words ClipCutter wrote around his numbers: the ticker, the quarter and odd wording.

The fact lock checks numbers and quotes. It never looked at labels: in the Forgent video nine cards carried FORG when
the script says FPS (hidden, because the clean look doesn't draw the ticker there), and "Dect Margin" was on screen.
A ticker that is certain to be wrong is put right before the graphic is made. When it shows, the list says so with a
button to put it back. Anything less certain only leaves a note. Nothing is held back.
"""

from __future__ import annotations

import copy
import functools
import json
import logging
import re
import urllib.error
import urllib.request
from collections import Counter
from typing import Any, Callable, Iterable, Optional

import cc_names as names
from cc_config import load_config

log = logging.getLogger("clipcutter")

NEAR = 45.0   # seconds around a graphic that count as "here"
LINE = 3.0    # seconds around a graphic that count as the line it is about
PRICES = {  # carry share prices, so another ticker means other prices
    "stock_price_trace", "stock_drawdown_chart", "pip_chart_frame", "catalyst_chart", "ticker_bug_overlay"}
# The clean designs that draw the ticker. The rest only carry it (tests/test_labels.py reads this from the designs)
SHOWN = PRICES | {"earnings_scorecard", "time_rewind", "call_receipt"}
QUOTES = {"quote_highlight", "exec_quote_card", "media_showcase"}  # someone else's words, or his own picture
# Companies he covers that cc_motion's list leaves out
MORE = {"spacex": "SPCX", "anthropic": "ANT", "bitmine": "BMNR", "credo": "CRDO", "marvell": "MRVL", "facebook": "META", "meta": "META", "reddit": "RDDT",
        "applied digital": "APLD", "cipher": "CIFR", "arm holdings": "ARM", "dell": "DELL", "paypal": "PYPL", "microstrategy": "MSTR", "unitedhealth": "UNH"}
# Stand for a market or a topic, not for one company
BROAD = set("SPY QQQ DIA IWM VOO SMH VIX TNX US10Y DXY GSPC IXIC DJI BTC ETH SOL XRP GLD BTC-USD ETH-USD ETHUSD BTCUSD MACRO MARKET FOMC FED".split())
ORDER = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}
MONTHS = {m: i // 3 + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
QUARTER = re.compile(r"\bQ([1-4])\b(\s*(?:FY|fiscal)\s*'?(?:20)?\d\d)?", re.I)
SPAN = re.compile(r"\bQ[1-4]\s*(?:-|\u2013|to|through)\s*Q?[1-4]\b", re.I)  # "Q2-Q4 average": a stretch, not a quarter he has to name
CUT = re.compile(r"(?:JAN|FEB|MAR|APR|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]")  # "DECT": what is left of "DEC QTR"
STUCK = re.compile(r"\$\d[\d,.]*[A-Za-z]{1,2}\d\S*")  # "$1.5H2": two things run together
TWICE = re.compile(r"\b([A-Za-z]{4,})(\s+)\1\b", re.I)


def on() -> bool:
    return bool(load_config().get("check_labels", True))


# ---------- What a ticker is ----------

@functools.lru_cache(maxsize=1)
def companies() -> dict[str, str]:
    import cc_motion
    return {**cc_motion._COMPANY_TO_TICKER, **MORE}


@functools.lru_cache(maxsize=256)
def _ask_yahoo(ticker: str) -> str:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=5d&interval=1d"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as r:
            meta = json.load(r)["chart"]["result"][0]["meta"]
        return str(meta.get("longName") or meta.get("shortName") or ticker)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise


def listed(ticker: str) -> Optional[str]:
    """The company behind a ticker, "" when there is no such ticker, None when it can't be looked up right now."""
    try:
        return _ask_yahoo(ticker)
    except Exception as e:  # offline or busy: say nothing about this ticker. Not kept, so the next time asks again
        log.info("Ticker lookup skipped for %s: %s", ticker, str(e)[:80])
        return None


def _is_ticker(text: Any) -> bool:
    t = str(text or "")
    return bool(re.fullmatch(r"[A-Z]{2,5}", t)) and t not in BROAD


def _first_word(company: str) -> str:
    """"Forgent" of "Forgent Power Solutions, Inc."."""
    return next((w for w in re.findall(r"[A-Za-z]+", company) if len(w) > 3 and w.lower() != "the"), "")


def _shortens(ticker: str, word: str) -> bool:
    """FORG and FRGT both look like Forgent."""
    rest = iter(word.upper())
    return len(ticker) > 2 and word[:1].upper() == ticker[0] and all(ch in rest for ch in ticker)


# ---------- What he said ----------

class Words:
    """The script and everything he kept, to hold the labels against."""

    def __init__(self, units: Iterable[dict], script: str = "") -> None:
        self.units = [u for u in units or [] if u.get("text") and u.get("status") != "cut" and u.get("keep", True)]
        self.script = script or ""
        self.all = self.script + "\n" + " ".join(u["text"] for u in self.units)
        self.low = self.all.lower()
        self.quarters = quarters_in(self.all)
        self.tickers = set(re.findall(r"\b[A-Z]{2,5}\b", self.all))

    def around(self, cue: dict, sec: float) -> str:
        a, b = float(cue.get("start_sec") or 0), float(cue.get("end_sec") or 0)
        return " ".join(u["text"] for u in self.units if float(u.get("end") or 0) >= a - sec and float(u.get("start") or 0) <= b + sec)

    def names(self, ticker: str, text: Optional[str] = None) -> bool:
        """Whether he says this ticker, or the company it stands for."""
        low = self.low if text is None else text.lower()
        said = ticker in self.tickers if text is None else re.search(rf"\b{re.escape(ticker)}\b", text)
        return bool(said) or any(_mentions(low, c) for c, t in companies().items() if t == ticker)

    @functools.cached_property
    def subject(self) -> str:
        """The company he names most, if it is clearly ahead."""
        n = Counter()
        for c, t in companies().items():
            n[t] += len(re.findall(rf"\b{re.escape(c)}\b", self.low))
        top = n.most_common(2)
        return top[0][0] if top and top[0][1] >= 5 and (len(top) < 2 or top[0][1] >= 1.3 * top[1][1]) else ""

    @functools.cached_property
    def spelling(self) -> names.Names:
        return names.Names({"words": [{"word": w} for u in self.units for w in u["text"].split()]}, script=self.script)


    def written(self, ticker: str) -> str:
        """The company the way he writes it: "SpaceX", not "Spacex"."""
        for c, t in companies().items():
            if t == ticker and (m := re.search(rf"\b{re.escape(c)}\b", self.all, re.I)):
                return m[0]
        return next((c.title() for c, t in companies().items() if t == ticker), ticker)


def _mentions(low: str, company: str) -> bool:
    return company in low and bool(re.search(rf"\b{re.escape(company)}\b", low))


def only_one(text: str) -> str:
    """The ticker of the company a sentence names, or "" when it names none or several."""
    named = {t for c, t in companies().items() if _mentions(text.lower(), c)}
    return named.pop() if len(named) == 1 else ""


def quarters_in(text: str) -> set[int]:
    """Every quarter named in a text: "Q3", "fiscal second-quarter", "the September quarter"."""
    out = {int(m[1]) for m in QUARTER.finditer(text)}
    out |= {ORDER[m[1].lower()] for m in re.finditer(r"\b(first|second|third|fourth|[1-4](?:st|nd|rd|th))(?:\s+fiscal)?[\s-]+quarter", text, re.I)}
    return out | {MONTHS[m[1].lower()] for m in re.finditer(r"\b(" + "|".join(MONTHS) + r")[\s-]+quarter", text, re.I)}


def told(script: str) -> dict[str, str]:
    """Tickers the script spells out, with the words in front: "Forgent Power Solutions, trading under the ticker FPS"."""
    out = {}
    for m in re.finditer(r"\bticker(?:\s+symbol)?(?:\s+is|\s+of|:)?\s+\$?([A-Z]{1,5})\b|\((?:NYSE|NASDAQ|Nasdaq)\s*:\s*([A-Z]{1,5})\)", script or ""):
        out.setdefault(m[1] or m[2], script[max(0, m.start() - 80):m.start()])
    return out


def for_director(script: str) -> str:
    """The rule for the AI that writes the graphics, so a wrong ticker isn't written in the first place."""
    known = ", ".join(told(script))
    return ("TICKERS AND QUARTERS:\n"
            + (f"- The script gives {'this ticker' if ',' not in known else 'these tickers'}: {known}. Use exactly that, on every graphic about that company.\n" if known else "")
            + "- Never work out a ticker from a company's name. If you aren't certain of it, leave \"ticker\" empty.\n"
              "- The ticker is the company the graphic is about, not another one in the video.\n"
              "- Name a quarter the way he does. If he says fiscal second quarter, never turn it into another quarter or year.\n")


# ---------- The check ----------

def _texts(cue: dict) -> list[str]:
    return list(names._texts({k: v for k, v in (cue.get("props") or {}).items() if k not in ("ticker", "companyName", "logoPath", "imagePath", "speech")}))


def _main(cues: list[dict], words: Words) -> str:
    """The ticker this video is about: on at least half of the graphics that have one, and in his words."""
    n = Counter(t for c in cues if _is_ticker(t := (c.get("props") or {}).get("ticker")) and words.names(t))
    top = n.most_common(1)
    if not top:  # every graphic has it wrong, so go by the script
        given = list(told(words.script))
        return given[0] if len(given) == 1 else ""
    return top[0][0] if top[0][1] * 2 >= sum(n.values()) else ""


def _own_name(main: str, words: Words, look: Callable[[str], Optional[str]]) -> str:
    """The word people shorten into a ticker: "Forgent"."""
    if not main:
        return ""
    in_script = re.findall(r"\b[A-Z][a-z]{3,}\b", told(words.script).get(main, ""))
    return _first_word(look(main) or "") or (in_script[-1] if len(in_script) == 1 else next(iter(in_script), ""))


def _ticker(cue: dict, words: Words, main: str, own: str, look: Callable[[str], Optional[str]]) -> tuple[str, str]:
    """(the right ticker if it's certain, what to say). Both empty when nothing is wrong."""
    t = (cue.get("props") or {}).get("ticker")
    if not _is_ticker(t):
        return "", ""
    shown = " ".join(_texts(cue))
    # The ticker in the graphic's own headline proves nothing: the same AI wrote both
    if not words.names(t) and not any(_mentions(shown.lower(), c) for c, k in companies().items() if k == t):
        known = t in companies().values() or t in names.TICKERS
        if not known and names._is_word(t.lower()):  # "SPACE", "CYBER": a topic, not a ticker
            return "", ""
        company = "" if known else look(t)
        if known:
            company = words.written(t)
        elif company is None:
            return "", ""
        first = _first_word(company)
        if first and _mentions(words.low + " " + shown.lower(), first.lower()):
            return "", ""
        if not company and main and own and _shortens(t, own):  # there is no such stock, and it's made from the name of the one he covers
            return main, f"The ticker said {t}. {own} is {main}."
        if not company:
            return "", f"There is no stock with the ticker {t}."
        return "", f"The ticker is {t}{f' ({company})' if company != t else ''}, and you don't name it in this video."
    # The video is about another company, and so is this card
    subject = words.subject
    if subject and subject != t and words.names(subject, shown) and not words.names(t, shown) and not words.names(t, words.around(cue, LINE)):
        return subject, f"The ticker said {t}. This one is about {words.written(subject)}, which is {subject}."
    return "", ""


def _quarter(cue: dict, words: Words) -> list[str]:
    out = {}
    near = quarters_in(words.around(cue, NEAR))
    for text in _texts(cue):
        for m in QUARTER.finditer(SPAN.sub("", text)):
            q = int(m[1])
            if q not in words.quarters and (near or m[2]):
                said = [f"Q{n}" for n in sorted(words.quarters)]
                out.setdefault(q, f"It says {m[0]}, and you never name that quarter." + (f" You say {' and '.join(said)}." if said else ""))
    return list(out.values())


def _typo(word: str, words: Words) -> str:
    """The word this is one letter away from, or "". A word that is only missing from the Mac's old dictionary has none."""
    w = names._plain(word)
    if len(w) < 6 or not words.spelling.odd(word):
        return ""
    az = "abcdefghijklmnopqrstuvwxyz"
    cuts = [(w[:i], w[i:]) for i in range(1, len(w) + 1)]  # the first letter is never the wrong one
    near = {a + b[1:] for a, b in cuts if b} | {a + c + b for a, b in cuts for c in az} | {a + c + b[1:] for a, b in cuts if b for c in az} | {a + b[1] + b[0] + b[2:] for a, b in cuts if len(b) > 1}
    said = near & words.spelling.here
    # Only words people use: he said it, or it's in one of his scripts or the list of ours
    return min(said or near & (names.his_words() | names.FINE), default="", key=len)


def _wording(cue: dict, words: Words) -> dict[str, Optional[dict]]:
    """Each note about odd wording, with what to change when the right word is known."""
    out: dict[str, Optional[dict]] = {}
    for text in _texts(cue):
        for m in STUCK.finditer(text):
            if m[0] not in words.all:
                out[f"\u201c{m[0]}\u201d looks like two things run together."] = None
        for m in names.TOKEN.finditer(text):
            w = m[0]
            if not w.isalpha() or names._plain(w) in words.spelling.here:
                continue
            if right := _typo(w, words):
                out[f"\u201c{w}\u201d looks like a typo of \u201c{right.upper() if w.isupper() else right}\u201d."] = {
                    "was": w, "now": right.upper() if w.isupper() else right[:1].upper() + right[1:] if w[:1].isupper() else right}
            elif CUT.fullmatch(w) and words.spelling.odd(w):
                out[f"\u201c{w}\u201d isn't a word."] = None
    return out


def _draws(cue: dict) -> bool:
    """Whether this graphic shows its ticker on screen."""
    import cc_motion
    clean = cue.get("look") == "clean" or (not cue.get("look") and cue.get("status") != "rendered" and cue.get("template") in cc_motion.CLEAN_TEMPLATES
                                           and str(load_config().get("motion_look") or "clean") == "clean")
    return not clean or cue.get("template") in SHOWN or bool((cue.get("props") or {}).get("business"))


def _swap(cue: dict, old: str, new: str, why: str) -> bool:
    """Put `new` in place of `old` everywhere on the graphic, and keep what was there. False when the new prices can't be had."""
    import cc_motion
    was, label = cue["props"], str(cue.get("label") or "")
    word = re.compile(rf"\b{re.escape(old)}\b")
    p = names._changed(copy.deepcopy(was), lambda s: word.sub(new, s))
    if p.get("ticker") == old:
        p["ticker"] = new
    if cue.get("template") in PRICES and p.get("ticker") == new:
        found = cc_motion.fetch_ticker_history(new, timeframe=str(p.get("timeframe") or "1Y"))
        if not found:
            return False
        for k in ("pricePoints", "priceDates", "dateLabels", "exchange", "companyName"):
            if found.get(k):
                p[k] = found[k]
        if cue["template"] == "ticker_bug_overlay":
            p["price"] = f"${found['latestPrice']:.2f}"
        cue["has_real_prices"] = True
    if p.get("logoPath"):
        p["logoPath"] = cc_motion.fetch_ticker_logo(new)
    cue["props"], cue["label"] = p, word.sub(new, label)
    cue["label_fixed"] = {"was": old, "now": new, "text": why, "label": label,
                          "props": {k: was.get(k) for k in p.keys() | was.keys() if was.get(k) != p.get(k)}}
    return True


def _open(cue: Any) -> bool:
    return isinstance(cue, dict) and cue.get("enabled", True) and not cue.get("optional_slot") and isinstance(cue.get("props"), dict)


def fix(cues: list[dict], units: Iterable[dict], script: str = "", only: Optional[set] = None, look: Callable[[str], Optional[str]] = listed) -> int:
    """Put right what is certain, before the graphics are made. His own edits and what he put back stay as they are."""
    if not on():
        return 0
    words, changed = Words(units, script), 0
    here = [c for c in cues or [] if _open(c)]
    main = _main(here, words)
    own = _own_name(main, words, look)
    for cue in here:
        if cue.get("user_edited") or cue.get("user_custom") or cue.get("source_placement_id") or (only and cue.get("id") not in only):
            continue
        old, ok, touched = cue["props"].get("ticker"), cue.get("labels_ok") or [], False
        right, why = ("", "") if old in ok else _ticker(cue, words, main, own, look)
        cue.pop("ticker_note", None)
        # A price graphic with a real ticker shows that stock's prices, and its words may be about them: only say so
        if right and not _draws(cue) and cue.get("status") == "rendered" and not re.search(rf"\b{re.escape(old)}\b", " ".join(_texts(cue))):
            pass  # it's made already, and the wrong ticker isn't on it
        elif right and (cue.get("template") not in PRICES or look(old) == "") and _swap(cue, old, right, why):
            touched = True
            if not _draws(cue) and cue["label_fixed"]["props"].keys() <= {"ticker", "logoPath"}:
                del cue["label_fixed"]  # nothing he can see has changed
        elif why:
            cue["ticker_note"] = {"for": old, "text": why.replace("The ticker said", "The ticker says"), **({"to": right} if right else {})}
        if cue.get("template") not in QUOTES and (twice := [m[1] for s in _texts(cue) for m in TWICE.finditer(s)]):
            cue["props"] = names._changed(cue["props"], lambda s: TWICE.sub(lambda m: m[1], s))
            cue["word_fixed"], touched = f"\u201c{twice[0]}\u201d was there twice.", True
        if touched:
            cue["status"] = "planned"
            changed += 1
    return changed


def put_back(cue: dict) -> bool:
    was = cue.pop("label_fixed", None)
    if not was:
        return False
    p = {**cue["props"], **was["props"]}
    cue["props"], cue["label"] = {k: v for k, v in p.items() if v is not None}, was["label"]
    cue["labels_ok"] = sorted({*(cue.get("labels_ok") or []), was["was"]})
    cue["status"] = "planned"
    return True


def mend(cue: dict) -> bool:
    """He pressed the button that makes the change a note already knows. False when there is none, or the new prices can't be had."""
    todo = cue.get("label_fixes") or []
    if not todo:
        return False
    spelled = [f for f in todo if not f.get("ticker")]

    def right(text: str) -> str:
        for f in spelled:
            text = re.sub(rf"\b{re.escape(f['was'])}\b", lambda _: f["now"], text)
        return text

    if spelled:
        cue["props"], cue["label"] = names._changed(copy.deepcopy(cue["props"]), right), right(str(cue.get("label") or ""))
        if was := cue.get("label_fixed"):  # putting an earlier ticker back doesn't bring the typo back
            cue["label_fixed"] = {**was, "label": right(was["label"]), "props": names._changed(was["props"], right)}
        cue["words_fixed"] = [*(cue.get("words_fixed") or []), *({"was": f["was"], "now": f["now"]} for f in spelled)]
    for f in todo:
        if f.get("ticker"):
            if not _swap(cue, f["was"], f["now"], (cue.get("ticker_note") or {}).get("text", "").replace("The ticker says", "The ticker said")):
                return False
            cue.pop("ticker_note", None)
    for k in ("label_fixes", "label_notes"):
        cue.pop(k, None)
    cue["status"] = "planned"
    return True


def fine(cue: dict) -> None:
    """He says it's right as it is, so don't bring it up again."""
    cue["labels_ok"] = sorted({*(cue.get("labels_ok") or []), *(cue.get("label_notes") or []), *([cue["ticker_note"]["for"]] if cue.get("ticker_note") else [])})


def review(cues: list[dict], units: Iterable[dict], script: str = "") -> None:
    """Set cue["label_notes"], and cue["label_fixes"] for those with a known answer. Runs every time a video is opened, so it never goes online."""
    words, looking = None, on()
    for cue in cues or []:
        if isinstance(cue, dict):
            cue.pop("label_notes", None)
            cue.pop("label_fixes", None)
        if not looking or not _open(cue) or cue.get("user_custom") or cue.get("source_placement_id"):
            continue
        words = words or Words(units, script)
        ok, note = cue.get("labels_ok") or [], cue.get("ticker_note") or {}
        out: dict[str, Optional[dict]] = {}
        if note.get("for") and note["for"] == cue["props"].get("ticker") and note["for"] not in ok and _draws(cue):
            out[note["text"]] = {"was": note["for"], "now": note["to"], "ticker": True} if note.get("to") else None
        if cue.get("template") not in QUOTES:
            out.update({**dict.fromkeys(_quarter(cue, words)), **_wording(cue, words)})
        if out := {t: f for t, f in out.items() if t not in ok}:
            cue["label_notes"] = list(out)
        if known := [f for f in out.values() if f]:
            cue["label_fixes"] = known


def count(cues: Iterable[dict]) -> int:
    return sum(1 for c in cues or [] if _open(c) and c.get("label_notes"))


def text(cues: Iterable[dict]) -> str:
    n = count(cues)
    return f"{n} graphic{'s have' if n != 1 else ' has'} a ticker, quarter or word to check" if n else ""
