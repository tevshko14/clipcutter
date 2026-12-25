"""Fact lock: no number or quote reaches the screen unless Tevis said, scripted or approved it.

Shared by long-form motion cues and Shorts beats. Every displayed number is read the way a viewer
sees it ("$" + 5 + "T" is five trillion dollars) and matched on value and unit against the kept
transcript, the approved script and Tevis's own approvals. Text written by a model is never evidence.
A number also passes when it follows from two others on the same graphic that do ("$359M - $211M").

Verdicts: "verified" renders. "check" (unit missing, or said elsewhere in the video) and "blocked"
(not found) are flagged. In a Short they stay out until Tevis settles them. In a long video they are made anyway and
flagged, because he sees every graphic in Resolve.
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import re
from typing import Any, Iterable, Optional

HELD = ("check", "blocked")
_RANK = {"verified": 0, "check": 1, "blocked": 2}
WINDOW_SEC = 30.0
NEAR_NUMBER = 0.1  # how far off a graphic's number can be and still be a slip for the one he said
_SAYS_NOTHING = set("about above after almost around been below billio could from have into just less million more nearly only over percen "
                    "than that their them then there these they this times trilli under were when which will with would year years your".split())

# ---------- Reading numbers ----------

SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6,
         "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "trillion": 1e12}
ONES = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                "fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
BIG = ("hundred", "thousand", "million", "billion", "trillion")
NUMBER = re.compile(
    r"(?P<cur>[$€£])?\s?(?P<n>\d[\d,]*(?:\.\d+)?|\.\d+)\s?"
    r"(?P<scale>trillion|billion|million|thousand|bn|mm|[kmbt](?![a-z&]))?\+?\s?-?"
    r"(?P<unit>%|percent|per cent|percentage|bps|basis points|x(?![a-z])|times|gigawatts?|gw|megawatts?|mw|dollars?|bucks)?",
    re.I)
MONTH = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*$", re.I)
MONTH_AFTER = re.compile(r"^(?:st|nd|rd|th)?\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)
# H100, Q3, FY27, S&P 500, page references
NAME_BEFORE = re.compile(r"(?:[A-Za-z]|[A-Z]-|S&P |Nasdaq[- ]|Russell |\bp\. ?|\bpage |\bpp?\.? )$")
# 10-Q, 10K, 8-K, 13F, 20-F, 401(k), 5G
FORM_NAME = re.compile(r"\b24/7\b|\b(?:10-?[KQ]|8-?K|13-?[FDG]|20-?F|6-?K|S-?1|401\(?k\)?|[2-6]G)\b(?![a-z])", re.I)
_RANGE = re.compile(
    r"(between\s+|from\s+)?([$€£])?(?<![\d.,A-Za-z'’\-])(\d[\d,]*(?:\.\d+)?)(\s*(?:-|–|—|\bto\b|\bor\b|\band\b)\s*)([$€£])?"
    r"(\d[\d,]*(?:\.\d+)?)\s?(trillion|billion|million|thousand|bn|mm|[kmbt](?![a-z&]))?\s?"
    r"(%|percent|per cent|bps|basis points|x(?![a-z])|times)?(?![\d.,]*\d)", re.I)
_OUT_OF = re.compile(r"\d\s+(?:out\s+)?of\s+(?:the\s+)?(?:last\s+|past\s+)?$", re.I)
_YEARS = re.compile(r"\b(\d{1,2})(?:\s*(?:to|-|or)\s*(\d{1,2}))?[\s-]*years?\b", re.I)
# "a 28 earnings multiple", "a multiple of 28"
_MULTIPLE = re.compile(r"\b(\d+(?:\.\d+)?)\s+(?:(?:forward|trailing|earnings|sales|revenue|p/?e|price[ -]to[ -]earnings)\s+){0,3}multiple\b"
                       r"|\bmultiple\s+(?:of|to|at)\s+(?:about\s+|around\s+|roughly\s+)?(\d+(?:\.\d+)?)\b(?!\s?%)", re.I)
# Figures of speech that state an exact amount
SPOKEN_AMOUNTS = (
    (re.compile(r"\b(?:half|halved)\b", re.I), ((50.0, "%"),)),
    (re.compile(r"\b(?:double|doubled|doubles|doubling|twice)\b", re.I), ((2.0, "x"), (100.0, "%"))),
    (re.compile(r"\b(?:triple|tripled|triples|tripling)\b", re.I), ((3.0, "x"), (200.0, "%"))),
)


def words_to_digits(text: str) -> str:
    out, toks, i = [], re.findall(r"[A-Za-z]+|[^A-Za-z]+", text), 0
    while i < len(toks):
        w = toks[i].lower()
        a_big = w == "a" and i + 2 < len(toks) and toks[i + 2].lower() in BIG
        if not (w in ONES or w in TENS or a_big):
            out.append(toks[i])
            i += 1
            continue
        total, cur, j, last = 0, 0, i, i
        while j < len(toks):
            x = toks[j].lower()
            if x == "a" and j == i:
                cur = 1
            elif x in TENS:
                if cur % 100:
                    break
                cur += TENS[x]
            elif x in ONES:
                if cur % 10 or (cur % 100 and ONES[x] > 9):
                    break
                cur += ONES[x]
            elif x == "hundred":
                cur = max(cur, 1) * 100
            elif x == "thousand":
                total += max(cur, 1) * 1000
                cur = 0
            elif x == "and" and cur >= 100:
                pass
            elif re.fullmatch(r"[\s\-]+", toks[j]):
                j += 1
                continue
            else:
                break
            last = j
            j += 1
        out.append(str(total + cur))
        i = last + 1
    return "".join(out)


def _unit_kind(cur: Optional[str], unit: Optional[str]) -> str:
    u = (unit or "").lower()
    if cur or u.startswith(("dollar", "buck")):
        return "$"
    if u in ("%", "percent", "per cent", "percentage"):
        return "%"
    if u.startswith(("bps", "basis")):
        return "bps"
    if u in ("x", "times"):
        return "x"
    if u.startswith(("gw", "gigawatt")):
        return "gw"
    if u.startswith(("mw", "megawatt")):
        return "mw"
    return ""


def _finish_range(m: re.Match) -> str:
    """"between 45 and 50%" means 45% and 50%; "$40 to $45 billion" means $40 billion."""
    lead, cur, low, sep, cur2, high, scale, unit = (g or "" for g in m.groups())
    if sep.strip().lower() == "and" and not lead:
        return m.group(0)
    if float(low.replace(",", "")) >= float(high.replace(",", "")):
        return m.group(0)
    cur = cur or cur2
    tail = f"{' ' + scale if scale else ''}{' ' + unit if unit else ''}"
    return f"{lead}{cur}{low}{tail} {sep.strip()} {cur}{high}{tail} "


class Loosely(str):
    """The text of a number he said was rounded: "around 34%", "nearly $2 million"."""


_LOOSE = re.compile(r"\b(?:about|around|roughly|nearly|almost|approximately|approx|over|under|above|below|more than|less than|close to|north of|south of|some|like|"
                    r"just shy of|up to|at least|or so)\W*(?:an?\W+)?$|~\s*$", re.I)


def read_numbers(text: str, display: bool = False) -> list[tuple[float, str, float, str]]:
    """Return (value, unit, smallest step shown, original text) for each number in `text`."""
    text = re.sub(r"(\d)\s+\.\s*(\d)", r"\1.\2", text or "")  # Whisper writes "$6 .3 billion"
    text = re.sub(r"\b(\d{1,3}) 000\b", r"\1,000", text)  # and "45 000"
    text = words_to_digits(FORM_NAME.sub(" ", text))
    text = _RANGE.sub(_finish_range, text)
    out = []
    for m in NUMBER.finditer(text):
        before = text[:m.start("n")]
        if m.group("cur") is None and NAME_BEFORE.search(before[-12:]):
            continue
        if before[-1:] in ("'", "’"):  # '26
            continue
        raw = m.group("n").replace(",", "")
        value = float(raw)
        if display and value <= 31 and (MONTH.search(before[-12:]) or MONTH_AFTER.search(text[m.end("n"):])):
            continue
        unit = m.group("unit")
        if (unit or "").lower() == "times" and _OUT_OF.search(before):
            unit = None  # "6 of 10 times" counts occasions; it isn't a 10x
        letter = (m.group("scale") or "").lower()
        # "12M upside" is twelve months, not twelve million
        if letter == "m" and m.group("scale") == "M" and m.group("cur") is None and raw in ("1", "3", "6", "9", "12", "18", "24"):
            letter = ""
        scale = SCALE.get(letter, 1)
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        out.append((value * scale, _unit_kind(m.group("cur"), unit),
                    10 ** -decimals * scale, (Loosely if _LOOSE.search(text[max(0, m.start() - 24):m.start()]) else str)(m.group(0).strip(" -"))))
    return out


def read_evidence(text: str) -> list[tuple[float, str, float, str]]:
    nums = read_numbers(text)
    for pattern, values in SPOKEN_AMOUNTS:
        m = pattern.search(text or "")
        if m:
            nums.extend((v, u, 1.0, m.group(0)) for v, u in values)
    for m in _YEARS.finditer(words_to_digits(text or "")):  # "2 to 3 years" supports "24-36 months"
        nums.extend((float(y) * 12, "", 1.0, m.group(0)) for y in m.groups() if y)
    for m in _MULTIPLE.finditer(words_to_digits(text or "")):
        nums.append((float(m.group(1) or m.group(2)), "x", 1.0, m.group(0)))
    return nums


def match_number(shown: tuple, evidence: Iterable[tuple]) -> str:
    """verified | check (value matches but no unit was said) | blocked."""
    value, unit, step, _ = shown
    result = "blocked"
    for ev, ev_unit, ev_step, said in evidence:
        options = [(ev, ev_unit)]
        if ev_unit == "%":
            options.append((ev * 100, "bps"))
        elif ev_unit == "bps":
            options.append((ev / 100, "%"))
        elif ev_unit == "gw":
            options.append((ev * 1000, "mw"))
        for v, u in options:
            if abs(v - value) <= step * 0.5 + 1e-9 * abs(value):
                # "Tesla is 1.6 trillion": amounts this large are dollars even when he doesn't say so.
                if unit in ("", u) or (unit == "$" and u == "" and value >= 1e9):
                    return "verified"
                if u == "" and unit == "%" and step < 1 and ev_step < 1:
                    return "verified"  # "from 38.7 to 37.8": nobody says percent every time, and the decimals leave no doubt
                if u == "":
                    result = "check"
            elif unit and unit == u and v == ev and (_rounds_to(value, ev, ev_step, isinstance(said, Loosely)) or _round_figure(value, unit, ev, ev_step)):
                return "verified"
    return result


def _rounds_to(exact: float, said: float, step: float, loosely: bool) -> bool:
    """He says "around 34%" for 34.4% and "nearly $2 million" for $1.94M. The same number, rounded the way people talk.

    A flat "$2 billion investment" is the number itself, so $1.94B is a slip there, not a rounding."""
    off = abs(exact - said)
    return off <= min(step * 0.5, (0.05 if loosely else 0.015) * abs(exact)) + 1e-9 * abs(exact)


def _round_figure(exact: float, unit: str, said: float, step: float) -> bool:
    """"$800 billion" for $798.2B: a figure ending in zeros, within 1%. Not for percentages, where 100% and 99.3% differ."""
    return unit != "%" and said / step >= 10 and round(said / step) % 10 == 0 and abs(exact - said) <= 0.01 * abs(exact)


def _short(value: float, unit: str, step: float, like: str = "") -> str:
    """A number he said, written the way a graphic shows it: "2 billion dollars" as "$2B"."""
    size, letter = next(((s, l) for s, l in ((1e12, "T"), (1e9, "B"), (1e6, "M")) if abs(value) >= s), (1.0, ""))
    places = next((d for d in range(4) if step / size >= 0.999 * 10 ** -d), 3)
    word = {"T": " trillion", "B": " billion", "M": " million"}.get(letter, "")
    digits = f"{value / size:,.{places}f}" + (word if word and word.strip() in like.lower() else letter)
    return {"$": f"${digits}", "%": f"{digits}%", "x": f"{digits}x", "bps": f"{digits} bps", "gw": f"{digits} GW", "mw": f"{digits} MW"}.get(unit, digits)


# ---------- What a graphic shows ----------

# Never on screen, or not a factual claim.
_HIDDEN_KEYS = {
    "ticker", "logoPath", "imagePath", "originalImagePath", "imageUrl", "logoDataUri", "pricePoints",
    "priceDates", "dateLabels", "timeframe", "sentiment", "kind", "actionTone", "accent", "currency",
    "exchange", "priceSource", "variant", "mode", "severity", "status", "region", "winner", "overlaySide",
    "sourcePill", "highlightPhrase", "partNumber", "step", "unit", "speech",
    "business", "businessName", "priceName", "figuresTitle", "figuresSub", "since", "ahead",
}
# Numeric fields that only position or time things. `score` drives the gauge needle, `fromValue` the
# start of a count-up animation. Any numeric field not listed here is treated as shown on screen.
LAYOUT_NUMBERS = {
    "delaySec", "decimals", "lat", "lon", "from", "to", "fromValue", "score", "enterSec", "exitSec",
    "topY", "upscaledScale", "fontSize",
}
_NUMBER_FIELDS = ("toValue", "statNumber")
QUOTE_TEMPLATES = {"short_quote_card", "exec_quote_card", "quote_highlight"}
_RECAP_TEMPLATES = {"agenda_roadmap", "verdict_gauge", "money_flow", "price_math"}
OWN_NAMES = re.compile(r"tevis|fundamentals of investing|funofinvesting", re.I)


def _num_text(v: Any) -> str:
    return f"{v:.10g}" if isinstance(v, float) else str(v)


def _shown_texts(node: Any, path: str = "") -> Iterable[tuple[str, str, bool, dict]]:
    """Yield (field, text as displayed, came from a numeric field, containing dict)."""
    if isinstance(node, list):
        for i, item in enumerate(node):
            if isinstance(item, str):
                yield f"{path}[{i}]", item, False, {"text": item}
            else:
                yield from _shown_texts(item, f"{path}[{i}]")
        return
    if not isinstance(node, dict):
        return
    joined = set()
    number_field = next((k for k in _NUMBER_FIELDS if node.get(k) not in (None, "")), None)
    if number_field:
        joined = {"prefix", "suffix", "statUnit", "value", *_NUMBER_FIELDS}
        shown = f"{node.get('prefix') or ''}{_num_text(node[number_field])}{node.get('suffix') or ''} {node.get('statUnit') or ''}"
        yield f"{path}.{number_field}".lstrip("."), shown.strip(), True, node
    for key, val in node.items():
        field = f"{path}.{key}".lstrip(".")
        if key in joined or key in _HIDDEN_KEYS or key in LAYOUT_NUMBERS or isinstance(val, bool) or val is None:
            continue
        if isinstance(val, (int, float)):
            if key == "value" and str(node.get("display") or "").strip():
                continue  # bar height; chart_problem() checks it against `display`
            yield field, f"{_num_text(val)}%" if key == "weight" else _num_text(val), True, node
        elif isinstance(val, str):
            if val.strip():
                yield field, val, False, node
        else:
            yield from _shown_texts(val, field)


def _norm(text: Any) -> str:
    return " ".join(re.sub(r"[^a-z0-9%$. ]", " ", str(text or "").lower()).split())


def _quote_norm(text: Any) -> str:
    text = re.sub(r"['’]", "", str(text or "").lower())
    return " ".join(re.sub(r"[^a-z0-9]", " ", words_to_digits(text)).split())


def _claim_key(shown: str, node: dict, speaker: str = "") -> str:
    """Identity of one claim: its text plus everything displayed beside it, so new wording needs a new look."""
    beside = sorted(
        _norm(v) for k, v in node.items()
        if k not in _HIDDEN_KEYS and k not in LAYOUT_NUMBERS and isinstance(v, (str, int, float)) and not isinstance(v, bool)
    )
    return hashlib.sha1("|".join([_norm(shown), _norm(speaker), *beside]).encode("utf-8")).hexdigest()[:16]


def _quote_of(template: str, props: dict) -> tuple[str, str]:
    if template == "quote_highlight":
        text = " ".join(str(props.get(k) or "") for k in ("beforeText", "highlightText", "afterText"))
        return text.strip(), str(props.get("source") or "")
    return str(props.get("quote") or "").strip(), str(props.get("speaker") or "")


# Templates that draw built-in sample figures (invented ones, such as "$35.1B") when these are empty.
# Each entry: any of these fields, at least this many items, what to call it.
_NEEDED = {
    "stat_hero": [(("statNumber", "toValue"), 1, "number")],
    "short_stat_punch": [(("statNumber", "toValue", "statement", "statUnit"), 1, "number")],
    "short_metric_counter": [(("toValue",), 1, "number")],
    "lower_third_stat": [(("headline",), 1, "headline")],
    "time_rewind": [(("priceText",), 1, "price")],
    "pip_stat_frame": [(("heroValue", "statValue"), 1, "number")],
    "revenue_bars": [(("bars",), 2, "bars")],
    "timeline_milestones": [(("events",), 2, "events")],
    "valuation_ladder": [(("rows",), 1, "rows")],
    "waterfall_bridge": [(("steps",), 2, "steps")],
    "scenario_projector": [(("scenarios",), 3, "scenarios")],
    "ecosystem_flywheel": [(("nodes",), 2, "steps")],
    "earnings_scorecard": [(("metrics",), 1, "results")],
    "portfolio_allocation": [(("slices",), 1, "slices")],
    "exec_quote_card": [(("quote",), 1, "quote")],
    "short_quote_card": [(("quote",), 1, "quote")],
    "pip_versus_frame": [(("rows",), 1, "rows")],
    "money_flow": [(("hub",), 1, "main company"), (("parties",), 1, "companies around it")],
    "price_math": [(("cases",), 1, "cases")],
    "beat_bar": [(("expected",), 1, "expected figure"), (("actual",), 1, "result")],
    "company_slice": [(("sharesBefore", "change"), 1, "share count or change"), (("sharesAfter", "change"), 1, "share count or change")],
    "call_receipt": [(("quote",), 1, "quote"), (("saidOn",), 1, "date")],
    "short_beat_bar": [(("expected",), 1, "expected figure"), (("actual",), 1, "result")],
    "short_company_slice": [(("sharesBefore", "change"), 1, "share count or change"), (("sharesAfter", "change"), 1, "share count or change")],
    "short_bars_compare": [(("bars", "leftValue"), 1, "bars"), (("bars", "rightValue"), 1, "second value")],
    "short_slider_reveal": [(("leftValue", "beforeValue"), 1, "first value"), (("rightValue", "afterValue"), 1, "second value")],
}


def missing_data(template: str, props: dict) -> str:
    """Return why this graphic would show an empty or sample figure instead of a real one, or ""."""
    for fields, least, name in _NEEDED.get(template, []):
        def filled(v: Any) -> bool:
            return len(v) >= least if isinstance(v, list) else v is not None and str(v).strip() != ""
        if not any(filled(props.get(f)) for f in fields):
            return f"This graphic has no {name} yet"
    return ""


# ---------- Price target math and money flows ----------

# These two say more than their numbers do (whose money it is, which figure is the margin), so Tevis OKs each one.
REVIEWED = {"money_flow": "Is this who pays whom?", "price_math": "Is this the sum you mean?"}
_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(trillion|billion|million|thousand|bn|mm|[kmbt](?![a-z]))?", re.I)


def amount(v: Any, percent: bool = False) -> Optional[float]:
    """"$4.8B" as 4.8e9, "15x" as 15, and "20%" as 0.2 when a percentage is expected."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) / 100 if percent and abs(v) > 1 else float(v)
    m = _AMOUNT.search(str(v))
    if not m:
        return None
    n = float(m.group(1).replace(",", "")) * SCALE.get((m.group(2) or "").lower(), 1) / (100 if percent else 1)
    return -n if re.match(r"\s*\(?[-−–]", str(v)) else n


def money_text(v: float) -> str:
    for size, letter in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(v) >= size:
            return f"${v / size:.3g}{letter}"
    return f"${v:,.2f}" if abs(v) < 10 else f"${v:,.0f}"


def price_cases(props: dict) -> list[dict]:
    """The sum behind each case. Profit, earnings a share and price are worked out here (and the same way in CleanNext.tsx)."""
    shares, rows = amount(props.get("shares")), []
    for c in [c for c in props.get("cases") or [] if isinstance(c, dict)][:3]:
        r = {"name": str(c.get("name") or "").strip(), "revenue": amount(c.get("revenue")), "margin": amount(c.get("margin"), True),
             "eps": amount(c.get("eps")), "multiple": amount(c.get("multiple")), "said": amount(c.get("price"))}
        r["profit"] = r["revenue"] * r["margin"] if r["revenue"] and r["margin"] else None
        r["shares"] = shares or (r["profit"] / r["eps"] if r["profit"] and r["eps"] else None)
        rows.append(r)
    known = next((r["shares"] for r in rows if r["shares"]), None)
    for r in rows:
        r["shares"] = r["shares"] or known
        r["said_eps"], r["eps"] = r["eps"], r["eps"] or (r["profit"] / r["shares"] if r["profit"] and r["shares"] else None)
        r["price"] = r["eps"] * r["multiple"] if r["eps"] and r["multiple"] else None
    return rows


def _math_problem(props: dict) -> str:
    for r in price_cases(props):
        name = f"{r['name']}: " if r["name"] else ""
        if not r["multiple"]:
            return f"{name}there's no earnings multiple"
        if r["profit"] is None and r["eps"] is None:
            return f"{name}it needs revenue and a profit margin, or earnings per share"
        if r["price"] is None:
            return f"{name}it needs the share count, or the earnings per share you said, to get to a price"
        if r["price"] <= 0:
            return f"{name}a loss times a multiple doesn't give a price"
        if r["profit"] and r["said_eps"] and abs(r["profit"] / r["shares"] / r["said_eps"] - 1) > 0.02:
            return f"{name}the share count gives {money_text(r['profit'] / r['shares'])} a share, not {money_text(r['said_eps'])}"
        if r["said"] and abs(r["said"] / r["price"] - 1) > 0.02:
            return f"{name}this comes to {money_text(r['price'])} a share, not {money_text(r['said'])}"
    return ""


def _flow_problem(props: dict) -> str:
    parties = [p for p in props.get("parties") or [] if isinstance(p, dict)]
    if len(parties) > 3:
        return "This design holds three companies at most"
    if any(not str(p.get("name") or "").strip() or not str(p.get("gives") or "").strip() for p in parties):
        return "Every company needs a name and what it gets"
    return ""


def _bar_problem(props: dict) -> str:
    kinds, sizes = [], []
    for k in ("expected", "actual"):
        text = str(props.get(k) or "")
        v = amount(text)
        if not v or v <= 0:
            return "Both figures have to be above zero for this design"
        kinds.append("%" if "%" in text else "$" if "$" in text else "x" if re.search(r"\dx\b", text, re.I) else "")
        sizes.append(v)
    if kinds[0] != kinds[1]:
        return "What was expected and the result have to be in the same unit"
    return "The two figures are too far apart to be the same measure" if max(sizes) > 10 * min(sizes) else ""


def _slice_problem(props: dict) -> str:
    before, after, change = amount(props.get("sharesBefore")), amount(props.get("sharesAfter")), amount(props.get("change"), True)
    fewer = str(props.get("direction") or "").strip().lower() == "fewer"
    if before and after:
        if before <= 0 or after <= 0 or before == after:
            return "The share counts before and after have to be different"
        if props.get("direction") and (after < before) != fewer:
            return "The share counts go the other way from what the graphic says"
        if change and abs(abs(after / before - 1) - abs(change)) > 0.02:
            return f"The share counts changed by {abs(after / before - 1) * 100:.3g}%, not {abs(change) * 100:.3g}%"
        return "The two share counts are too far apart to be right" if max(before, after) > 20 * min(before, after) else ""
    if before or after:
        return "It needs the share count before and after, or the percentage it changed by"
    if not change or change < 0 or (fewer and change >= 0.9):
        return "It needs the percentage the share count changed by"
    return ""


def review_text(template: str, props: dict) -> str:
    """What the graphic claims, one line per row, with the same figures it draws, so Tevis can check it."""
    if template == "price_math":
        out = []
        for r in price_cases(props):
            sum_ = f"{money_text(r['revenue'])} × {r['margin'] * 100:.3g}%" if r["profit"] else f"{money_text(r['eps'] or 0)} a share"
            out.append(f"{r['name'] or 'Case'}: {sum_} × {r['multiple'] or 0:.3g} = {money_text(r['said'] or r['price'] or 0)} a share")
        return "\n".join(out)
    hub, out = str(props.get("hub") or "").strip(), []
    for p in [p for p in props.get("parties") or [] if isinstance(p, dict)]:
        back = f", {'expected to come' if p.get('planned') else 'comes'} back to {hub}" if p.get("returns") else ""
        out.append(f"{hub} to {p.get('name')}: {p.get('gives')} ({'planned, not paid yet' if p.get('planned') else 'already happening'}){back}")
    return "\n".join(out)


def chart_problem(template: str, props: dict) -> str:
    """Return why a chart would mislead, or "" when its shapes match the numbers it shows."""
    if template == "price_math":
        return _math_problem(props)
    if template == "money_flow":
        return _flow_problem(props)
    if template in ("beat_bar", "short_beat_bar"):
        return _bar_problem(props)
    if template in ("company_slice", "short_company_slice"):
        return _slice_problem(props)
    if template == "portfolio_allocation":
        weights = [s.get("weight") for s in props.get("slices") or [] if isinstance(s, dict)]
        weights = [float(w) for w in weights if isinstance(w, (int, float))]
        if weights and abs(sum(weights) - 100.0) > 1.0:
            return f"The slices add up to {_num_text(round(sum(weights), 1))}%, not 100%"
        return ""
    rows = props.get("bars") if template in ("revenue_bars", "short_bars_compare") else (
        props.get("steps") if template == "waterfall_bridge" else None)
    units, ratios = set(), []
    for row in rows or []:
        if not isinstance(row, dict) or not isinstance(row.get("value"), (int, float)):
            continue
        shown = read_numbers(str(row.get("display") or ""))
        if not shown:
            continue
        units.add(shown[0][1])
        if row["value"] and shown[0][0]:
            ratios.append(abs(shown[0][0] / float(row["value"])))
    if len(units - {""}) > 1:
        return "The bars mix different units on one scale"
    if ratios and max(ratios) > min(ratios) * 1.25:
        return "The bar sizes don't match the numbers shown"
    return ""


def find_claims(cue: dict) -> list[dict]:
    """Every number and quote a viewer would see on this graphic."""
    template, props = str(cue.get("template") or ""), cue.get("props") or {}
    claims: list[dict] = []
    if not isinstance(props, dict):
        return claims
    if props.get("business"):  # drawn from company filings: of his words only the title is left on it
        props = {} if props.get("figuresTitle") else {"title": props.get("title")}
    is_quote = template in QUOTE_TEMPLATES
    if is_quote:
        quote, speaker = _quote_of(template, props)
        if quote:
            claims.append({"field": "quote", "kind": "quote", "shown": quote, "speaker": speaker,
                           "key": _claim_key(quote, {}, speaker), "numbers": []})
    for field, shown, numeric, node in _shown_texts(props):
        if is_quote and field in ("quote", "beforeText", "highlightText", "afterText"):
            if template != "quote_highlight":
                continue  # the quote itself is checked word for word
        numbers = []
        for n in read_numbers(shown, display=True):
            value, unit, _, raw = n
            has_unit = bool(unit) or bool(re.search(r"[kmbt+]", raw, re.I))
            if not numeric and not has_unit and (value <= 10 or re.fullmatch(r"(?:19|20)\d\d\s?-?", raw)):
                continue  # list numbering, "3 reasons"; years have their own check
            numbers.append(n)
        if numbers:
            beside = " ".join(str(node.get(k) or "") for k in ("label", "metric", "title", "name")) if "[" in field else ""
            claims.append({"field": field, "kind": "number", "shown": shown, "numbers": numbers, "beside": beside,
                           "key": _claim_key(shown, node)})
    problem = missing_data(template, props) or chart_problem(template, props)
    if problem:
        claims.append({"field": "chart", "kind": "chart", "shown": problem, "numbers": [], "empty": bool(missing_data(template, props)),
                       "key": _claim_key(problem, {"p": repr([props.get(k) for k in ("slices", "bars", "steps", "cases", "parties", "expected", "actual", "sharesBefore", "sharesAfter", "change") if props.get(k)])})})
    elif template in REVIEWED:
        shown = review_text(template, props)
        claims.append({"field": "review", "kind": "review", "shown": shown, "ask": REVIEWED[template], "numbers": [], "key": _claim_key(shown, {"for": template})})
    return claims


# ---------- Sums worked out from numbers he said ----------

_UP = re.compile(r"\+|\b(?:up|rose|rises?|rising|grew|grow\w*|increas\w*|gain\w*|expan\w*|beat|higher|jump\w*|ramp|surg\w*|extension)\b", re.I)
_DOWN = re.compile(r"(?:^|[\s(])[-−–]\s?\$?\d|\b(?:down|fell|falls?|falling|declin\w*|drop\w*|decreas\w*|lower|loss|lost|shrank|shrink\w*|drain|discount\w*|reduc\w*|cuts?|slash\w*)\b", re.I)
_POINTS = re.compile(r"\b(?:points?|pts?|pp)\b", re.I)
_PART = re.compile(r"\b(?:yield|margin|stake|portion)\b|%\s+(?:of|on)\b", re.I)
_TOTAL = re.compile(r"\b(?:total|combined|together)\b", re.I)
_REST = re.compile(r"\b(?:rest|remain\w*|existing|others?)\b", re.I)
_PER_SHARE = re.compile(r"/\s?sh(?:are)?\b|\b(?:per|a) share\b|\bshare price\b", re.I)
_PLACE = re.compile(r"^(left|right|before|after)|^(?:bars|steps|events)\[(\d+)\]", re.I)


def _place(field: str) -> Optional[int]:
    """Where a number sits in time: left before right, first bar before the next. None when the design doesn't say."""
    m = _PLACE.search(field)
    if not m:
        return None
    return int(m.group(2)) if m.group(2) else 0 if m.group(1).lower() in ("left", "before") else 1


def _sum_behind(shown: tuple, claim: dict, known: list[tuple]) -> str:
    """The sum that gives `shown` from two other numbers on this graphic, both of which he said, or "".

    Two numbers can give a third by chance, so the words have to call for that sum: a change needs a direction,
    a share needs "margin" or "of", and the difference between two percentages is points, never percent.
    """
    value, unit, step, raw = shown
    words = f"{claim['shown']} {claim.get('beside') or ''}"
    up, down = bool(_UP.search(words)), bool(_DOWN.search(words))
    if len(raw_digits(raw)) < 2:
        return ""

    def fits(result: float, slack: float = 0.5) -> bool:
        return abs(result - value) <= step * slack + 1e-9 * abs(value)

    if unit == "%" and _REST.search(words) and not claim["field"].startswith("slices"):
        for (b, bu, _, braw), _, _ in known:
            if bu == "%" and 0 < b < 100 and fits(100 - b):
                return f"100% − {braw} = {raw}"
    for i, (a_num, a_field, a_words) in enumerate(known):
        for j, (b_num, b_field, b_words) in enumerate(known):
            (a, au, _, a_raw), (b, bu, _, b_raw) = a_num, b_num
            if i == j or a <= b or b <= 0:
                continue  # a is always the larger one
            same = au == bu and au != ""
            if same and up != down:
                first, second = _place(a_field), _place(b_field)
                if first is not None and second is not None and first != second and (first > second) != up:
                    continue  # it says "up" but the graphic goes down, or the other way round
                old, old_raw = (b, b_raw) if up else (a, a_raw)
                new_raw = a_raw if up else b_raw
                if unit == "%" and not _POINTS.search(words) and fits((a - b) / old * 100):
                    return f"{old_raw} to {new_raw} = {raw}"
                points = au == "%" and (unit == "bps" or (unit == "%" and _POINTS.search(words)))
                if (unit == au and au != "%" or points) and fits((a - b) * (100 if unit == "bps" and au == "%" else 1)):
                    return f"{a_raw} − {b_raw} = {raw}"
            if same and unit == "x" and au != "x" and fits(a / b):
                return f"{a_raw} ÷ {b_raw} = {raw}"
            if au == bu == "$":
                if unit == "%" and _PART.search(words) and fits(b / a * 100):
                    return f"{b_raw} ÷ {a_raw} = {raw}"
                if unit == "$" and _TOTAL.search(words) and fits(a + b):
                    return f"{a_raw} + {b_raw} = {raw}"
                if unit == "" and re.search(r"\bshares\b", words, re.I) and _PER_SHARE.search(b_words) and fits(a / b, 1.0):
                    return f"{a_raw} ÷ {b_raw} = {raw} shares"
    return ""


def raw_digits(raw: str) -> str:
    """The digits that carry information: "$15M" has two, "2x" has one, "0.59" has two."""
    return re.sub(r"\D", "", (re.search(r"\d[\d,.]*|\.\d+", raw) or [""])[0]).lstrip("0")


def _bridge_sum(props: dict, value: float, step: float, known_values: list[float]) -> str:
    """For a bridge chart: the start, plus and minus each step, has to come to the end. Exactly one figure may be worked out."""
    rows, unsaid = [], 0
    for row in props.get("steps") or []:
        nums = read_numbers(str((row or {}).get("display") or ""), display=True) if isinstance(row, dict) else []
        if len(nums) != 1 or nums[0][1] != "$":
            return ""
        rows.append((str(row.get("kind") or ""), nums[0]))
        unsaid += not any(abs(nums[0][0] - k) <= 1e-9 * k for k in known_values)
    if len(rows) < 3 or unsaid != 1 or rows[0][0] != "start" or rows[-1][0] != "total" or not any(
            abs(n[0] - value) <= 1e-9 * value for _, n in rows):
        return ""
    if any(kind not in ("add", "sub") for kind, _ in rows[1:-1]):
        return ""
    end = rows[0][1][0] + sum(n[0] if kind == "add" else -n[0] for kind, n in rows[1:-1])
    if abs(end - rows[-1][1][0]) > step * 0.5 + 1e-9 * abs(end):
        return ""
    text = lambda n: n[3].lstrip("-−– ")
    return text(rows[0][1]) + "".join(f" {'+' if kind == 'add' else '−'} {text(n)}" for kind, n in rows[1:-1]) + f" = {text(rows[-1][1])}"


# ---------- Evidence and verdicts ----------

class Evidence:
    """What Tevis said and scripted, searchable by time."""

    def __init__(self, units: Iterable[dict], script: str = "", elsewhere: str = ""):
        self.units = [
            (float(u.get("start") or 0.0), float(u.get("end") or 0.0), str(u.get("text") or u.get("word") or "").strip())
            for u in (units or [])
        ]
        self.script = script or ""
        self.script_numbers = read_evidence(self.script)
        self.transcript = " ".join(t for _, _, t in self.units)
        self.all_numbers = read_evidence(self.transcript) + self.script_numbers
        self.far_numbers = read_evidence(elsewhere)  # said in the same recording, too far away to be about this
        self._spoken = f" {_quote_norm(self.transcript)} "
        self._scripted = f" {_quote_norm(self.script)} "
        self._script_quotes = [
            f" {_quote_norm(q)} " for q in re.findall(r"[“\"]([^”\"]{8,900})[”\"]", self.script)
        ]

    def numbers_near(self, start: float, end: float) -> list[tuple]:
        text = " ".join(t for s, e, t in self.units if e >= start - WINDOW_SEC and s <= end + WINDOW_SEC)
        return read_evidence(text) + self.script_numbers

    def closest(self, shown: tuple, about: str, start: float, end: float) -> dict:
        """What he said, and what the script has, for the number a graphic shows: {"you_said", "script_says", "change_to"}.

        A number that is merely near in size is often about something else, so it also has to be said next to a word of `about`."""
        value, unit, _, raw = shown
        topic = _about(about)
        text = " ".join(t for s, e, t in self.units if e >= start - WINDOW_SEC and s <= end + WINDOW_SEC)
        out: dict[str, str] = {}
        for name, nums in (("you_said", read_numbers(text)), ("script_says", read_numbers(self.script))):
            near = [n for n in nums if unit and n[1] == unit and value and abs(n[0] - value) <= NEAR_NUMBER * abs(value)
                    and len(topic & _about(_beside(text if name == "you_said" else self.script, n[3]))) >= (1 if name == "you_said" else 2)]
            if near:
                best = min(near, key=lambda n: abs(n[0] - value))
                out[name] = best[3]
                if name == "you_said":
                    out["change_to"] = _short(best[0], unit, best[2], raw)
        return out

    def nearest_line(self, start: float, end: float) -> str:
        text = " ".join(t for s, e, t in self.units if e >= start - 1.0 and s <= end + 1.0)
        return text if len(text) <= 180 else text[:180].rsplit(" ", 1)[0] + "…"

    def said(self, quote: str) -> bool:
        """Word for word in what he said or in the script he approved. Transcripts often miss an opening "the"."""
        words = _quote_norm(quote)
        q = f" {re.sub(r'^(?:the|an?) ', '', words) if words.count(' ') > 3 else words} "
        return q in self._spoken or q in self._scripted

    def quoted_in_script(self, quote: str) -> bool:
        q = f" {_quote_norm(quote)} "
        return any(q in s for s in self._script_quotes)


def _about(text: str) -> set[str]:
    """What a few words are about: "investment" and "invested" count as the same."""
    return {w[:6] for w in re.findall(r"[a-z]{4,}", text.lower())} - _SAYS_NOTHING


def _beside(text: str, number: str) -> str:
    """The words either side of a number, everywhere it was said."""
    text = words_to_digits(text)
    return " ".join(text[max(0, m.start() - 45):m.end() + 45] for m in re.finditer(re.escape(number), text))


def _is_own(speaker: str) -> bool:
    return not speaker.strip() or bool(OWN_NAMES.search(speaker))


def _judge(claim: dict, near: list, evidence: Evidence, known: Iterable[tuple] = (), props: Optional[dict] = None) -> tuple[str, str]:
    """(verdict, why). For a verified number that he didn't say himself, why is the sum it comes from."""
    if claim["kind"] == "chart":
        return "blocked", claim["shown"]
    if claim["kind"] == "review":
        return "check", claim["ask"]
    if claim["kind"] == "quote":
        if evidence.quoted_in_script(claim["shown"]):
            return "verified", ""
        if _is_own(claim["speaker"]):
            if evidence.said(claim["shown"]):
                return "verified", ""
            return "blocked", "This isn't word for word what you said"
        return "blocked", f"No source shows {claim['speaker'].strip()} saying this"
    worst, reason, sums = "verified", "", []
    for n in claim["numbers"]:
        verdict, why = match_number(n, near), ""
        if verdict != "verified":
            known = list(known)
            sum_ = _sum_behind(n, claim, known) or _bridge_sum(props or {}, n[0], n[2], [k[0][0] for k in known])
            if sum_:
                sums.append(sum_)
                continue
        if verdict == "check":
            why = f"You said the number in {n[3]}, but not its unit"
        elif verdict == "blocked":
            if match_number(n, evidence.all_numbers + evidence.far_numbers) != "blocked":
                verdict, why = "check", f"You said {n[3]} in another part of the video"
            else:
                why = f"{n[3]} isn't in what you said or in the script"
        if _RANK[verdict] > _RANK[worst]:
            worst, reason = verdict, why
    return worst, reason or "; ".join(dict.fromkeys(sums))


def check_cue(cue: dict, evidence: Evidence, approvals: Optional[dict] = None, whole_video: bool = False) -> dict:
    """Return {"verdict", "claims": [...]} for one graphic. Never trusts a stored verdict."""
    approvals = approvals if isinstance(approvals, dict) else {}
    start = float(cue.get("start_sec", cue.get("start")) or 0.0)
    end = float(cue.get("end_sec", cue.get("end")) or start + 5.0)
    everywhere = whole_video or cue.get("template") in _RECAP_TEMPLATES
    near = evidence.all_numbers if everywhere else evidence.numbers_near(start, end)
    verdict, results, claims = "verified", [], find_claims(cue)
    # Numbers on this graphic that he said or approved. Only these can be used to work out another one.
    known = [(n, c["field"], f"{c['shown']} {c.get('beside') or ''}") for c in claims for n in c["numbers"]
             if (n[1] or not 1900 <= n[0] <= 2100) and (c["key"] in approvals or match_number(n, near) == "verified")]
    for claim in claims:
        if claim["key"] in approvals:
            state, reason = "verified", ""
        else:
            state, reason = _judge(claim, near, evidence, known, cue.get("props"))
        results.append({
            "key": claim["key"], "field": claim["field"], "kind": claim["kind"], "shown": claim["shown"][:1000],
            "found": next((n[3] for n in claim["numbers"] if n[3] in reason), ""),
            "verdict": state, "reason": reason, "approved": claim["key"] in approvals,
            **({"sum": reason} if state == "verified" and reason else {}),
            **({"empty": True} if claim.get("empty") else {}),
            **(_other_numbers(claim, reason, evidence, start, end) if claim["kind"] == "number" and state == "blocked" else {}),
        })
        if _RANK[state] > _RANK[verdict]:
            verdict = state
    fact = {"verdict": verdict, "claims": results}
    if verdict in HELD:
        fact["said"] = evidence.nearest_line(start, end)
    return fact


def _other_numbers(claim: dict, reason: str, evidence: Evidence, start: float, end: float) -> dict:
    """For a number nobody said: the one he did say, and the graphic's text with that one in it."""
    found = [n for n in claim["numbers"] if n[3] in reason]
    if not found:
        return {}
    out = evidence.closest(found[0], f"{claim['shown']} {claim.get('beside') or ''}", start, end)
    if len(claim["numbers"]) > 1 or "change_to" not in out:
        out.pop("change_to", None)
    elif not re.search(r"(?:toValue|statNumber)$", claim["field"]):  # a big number is stored on its own, without its label
        out["new_text"] = claim["shown"].replace(found[0][3], out["change_to"], 1)
    else:
        out["new_text"] = out["change_to"]
    return out


_STEP = re.compile(r"[^.\[\]]+")


def with_text(props: dict, field: str, text: str) -> dict:
    """A copy of `props` with the text at `field` ("parties[0].gives") replaced. Bars keep matching the number on them."""
    out = copy.deepcopy(props)
    *way, last = _STEP.findall(field)
    node: Any = out
    for k in way:
        node = node[int(k)] if isinstance(node, list) else node[k]
    if last in _NUMBER_FIELDS:
        m = re.match(r"([^\d.]*)(\d[\d,]*(?:\.\d+)?)\s*(.*)$", text)
        digits = m.group(2).replace(",", "")
        node[last] = float(digits) if "." in digits else int(digits)
        node.update(prefix=m.group(1), suffix=m.group(3), decimals=len(digits.partition(".")[2]))
    elif isinstance(node, list):
        node[int(last)] = text
    else:
        old, new = read_numbers(str(node.get(last) or ""), display=True), read_numbers(text, display=True)
        if last == "display" and isinstance(node.get("value"), (int, float)) and old and new and old[0][0]:
            node["value"] = node["value"] * new[0][0] / old[0][0]
        elif isinstance(node.get(last), (int, float)) and new:
            node[last] = new[0][0]
            return out
        node[last] = text
    return out


def exempt(cue: dict) -> bool:
    """Exhibits and graphics Tevis supplied himself are his to vouch for."""
    return bool(cue.get("user_custom")) or (cue.get("template") == "media_showcase" and bool(cue.get("source_placement_id")))


def is_held(item: Optional[dict]) -> bool:
    return bool(item) and (item.get("fact") or {}).get("verdict") in HELD


def left_out(cue: Optional[dict]) -> bool:
    """Long-form graphics are made even when a number needs a look: he sees each one in Resolve before anything goes out.

    Only one with nothing to show stays out, because it would show a sample figure."""
    return any(c.get("empty") and c["verdict"] in HELD for c in ((cue or {}).get("fact") or {}).get("claims") or [])


def as_he_said(cue: dict, approvals: dict) -> int:
    """Put the numbers he said on this graphic. He read the rest of its note too, so that counts as fine. Returns how many changed."""
    changes = [c for c in (cue.get("fact") or {}).get("claims") or [] if c["verdict"] in HELD and c.get("new_text")]
    for c in changes:
        cue["props"] = with_text(cue.get("props") or {}, c["field"], c["new_text"])
    if changes:
        keep(cue, approvals)
    return len(changes)


def keep(cue: dict, approvals: dict) -> int:
    """He wants this graphic the way it is, whatever is on it. Never ask him why. Only a graphic with nothing to show can't be kept."""
    mine = [c["key"] for c in find_claims(cue) if c["key"] not in approvals and not c.get("empty")]
    return approve(cue, approvals, mine) if mine else 0


# ---------- Approvals (stored beside the plan as {claim key: record}) ----------

def _approval(shown: str, how: str) -> dict:
    return {
        "by": "tevis", "how": how, "shown": shown[:200],
        "at": datetime.datetime.now().isoformat(timespec="seconds"),
    }


def approve(cue: dict, approvals: dict, keys: Iterable[str]) -> int:
    """Record Tevis's "Keep as written" on claims of this graphic. His word is enough, for quotes too."""
    wanted, count = set(keys or []), 0
    for claim in find_claims(cue):
        if claim["key"] not in wanted or claim["key"] in approvals:
            continue
        if claim.get("empty"):
            raise ValueError(f"{claim['shown']}. Edit the graphic to add it.")
        approvals[claim["key"]] = _approval(claim["shown"], "kept as written")
        count += 1
    if not count:
        raise ValueError("That graphic has changed. Check it again.")
    return count


def approve_edits(before: dict, after: dict, approvals: dict) -> int:
    """Text Tevis typed into a graphic counts as his; claims he left alone keep the standing they had."""
    old = find_claims(before)
    old_keys = {c["key"] for c in old}
    old_texts: dict[str, list[str]] = {}
    for c in old:
        old_texts.setdefault(_norm(c["shown"]), []).append(c["key"])
    count = 0
    for claim in find_claims(after):
        if claim["kind"] == "chart" or claim["key"] in old_keys or claim["key"] in approvals:
            continue
        if claim["kind"] == "review" and not any(c["kind"] == "review" and c["key"] in approvals for c in old):
            continue  # changing one word isn't an OK for the whole thing
        same_text = old_texts.get(_norm(claim["shown"]))
        if same_text is None or any(k in approvals for k in same_text):
            approvals[claim["key"]] = _approval(claim["shown"], "typed")
            count += 1
    return count


def needs_fixing(fact: dict) -> list[dict]:
    """Claims a designer has to put right. A graphic Tevis reviews anyway goes to him with its open questions."""
    claims = fact.get("claims") or []
    fine = ("verified", "check") if any(c["kind"] == "review" for c in claims) else ("verified",)
    return [c for c in claims if c["verdict"] not in fine]


# ---------- Shorts ----------

def short_evidence(spec: dict, words: Optional[list] = None) -> Evidence:
    words = words or spec.get("words") or []
    if not words and spec.get("companion_script"):  # script Tevis read, not transcribed yet
        words = [{"start": 0.0, "end": 0.0, "word": spec["companion_script"]}]
    source = spec.get("source_text") if isinstance(spec.get("source_text"), dict) else {}  # see cc_shorts.short_sources
    if source.get("near"):
        words = [*words, {"start": 0.0, "end": 0.0, "text": source["near"]}]
    script = "\n\n".join(filter(None, [str(spec.get("research_notes") or ""), str(source.get("script") or "")]))
    return Evidence(words, script, str(source.get("elsewhere") or ""))


def lock_short_spec(spec: dict, words: Optional[list] = None) -> dict:
    """Return a copy of a Short's spec with a fresh verdict on every graphic, its banner and its hook text."""
    out = dict(spec)
    evidence, approvals = short_evidence(spec, words), spec.get("fact_approvals")
    out["beats"] = [
        {**b, "fact": check_cue(b, evidence, approvals, whole_video=True)}
        if isinstance(b, dict) and str(b.get("kind") or "motion").lower() == "motion" else b
        for b in (spec.get("beats") or [])
    ]
    for name in ("banner", "text_behind_head"):
        if isinstance(spec.get(name), dict):
            fact = check_cue(text_block(name, spec[name]), evidence, approvals, whole_video=True)
            out[name] = {**spec[name], "fact": fact}
    return out


def text_block(name: str, block: dict) -> dict:
    """A Short's banner or hook text in the shape check_cue() reads."""
    return {"template": name, "props": {k: block[k] for k in ("kicker", "headline", "badge", "text", "subtext") if k in block}}


def check_text(count: int) -> str:
    return f"{count} graphic{'s have' if count != 1 else ' has'} something to check" if count else ""


def left_out_text(count: int) -> str:
    return f"{count} graphic{'s' if count != 1 else ''} left out: nothing to show yet" if count else ""


def notes(cues: Iterable[dict]) -> str:
    on = [c for c in cues or [] if isinstance(c, dict) and c.get("enabled")]
    out = [c for c in on if left_out(c)]
    return " · ".join(filter(None, [check_text(sum(is_held(c) for c in on) - len(out)), left_out_text(len(out))]))


def held_text(count: int) -> str:
    return f"{count} graphic{'s' if count != 1 else ''} held back until you confirm the number or quote" if count else ""
