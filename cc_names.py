"""Company, ticker and people names spelled right in a Short's captions, titles and graphics. Local, no AI.

Three steps. The glossary fixes known mishearings. A word that is in no dictionary, and sounds like a name used in the
same Short, is fixed too. Everything else that looks wrong is shown to Tevis once, and his answer is remembered.
A name he typed in a script is right. A ticker nobody knows is never changed without asking: two real ones can be
a letter apart.
"""

from __future__ import annotations

import difflib
import functools
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Iterator

import cc_db
import cc_glossary as glossary
from cc_db import with_db

DICTIONARY = Path("/usr/share/dict/words")
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-&.'’][A-Za-z0-9]+)*")
# Text on a graphic that isn't words on the screen
NOT_TEXT = {"id", "template", "kind", "accent", "icon", "color", "tone", "sentiment", "direction", "style", "date", "url", "src", "path", "file", "image",
            "rendered_path", "timeframe", "since", "ahead", "businessName", "priceName", "figuresSub", "look", "cta", "asset", "layout", "handle"}

# Said on the channel, but missing from the Mac's (old) dictionary
FINE = set("""
adj alloc altman amodei anth anymore aoc api asic asics ath aths atm auth backroom baird bankability baseline benchmark bofa bps btc buildout buyback buybacks cagr capex
cashflow cbs ceo ceos cfo cheerleading chokepoint clampdown cli comms cooperation coordination counterparty cpi cpu cpus crossfire crosshairs crypto cyber cyberattacks
cybersecurity cyclicality dario datacenter datacenters doj downcycle dso duv ebitda eps escalation etf etfs eth ethereum euv exp faa fbi fcf fda fintech fintechs fomc ftc
fud fwd gaap gangnam gdp gigawatt gigawatts gitex gonna google gotta gpu gpus headwind headwinds hype hyperscaler hyperscalers icloud intel ipo ipos jensen kneejerk korea
kpi kyc laggard llm llms karp lithography mega megawatt megawatts mena meltdown mgmt mgr mispriced mispricing moonshot multi nasdaq noto nsa nyse okay onboard online openai
outperformance paid paywall payout payouts pce pocahontas podcast ppi preorder proactive qoq qqq qtr rallied repo rollout roadmap robotics rooftops saas saveable scalability
scorecard sec selloff selloffs seoul smartphone soundbite spacecraft standalone startup startups steamroller subprime sustainability tailwind tailwinds takeaway takeaways
telecom telecoms timeline timelines tokenization tokenize tradeoff tradeoffs uae underperformance upfront upside usd vc wanna watchlist website wipeout workaround workflow
worldwide xai yoy youtube youtuber ytd inc est dec nov oct sep aug jul jun feb jan qtd tbd fy inflows outflows livestream onchain blockchain bitcoin stablecoin stablecoins
aws nav occam occams fuck fucking fucked fricking shit shitty bullshit dude yeah nope lol bro ish etc repost reposted runup inflection monetize monetizing monetization
aecs agentic aforementioned affordability anytime asia automate backstory bandwidth bezos bloomberg broadband buyout chatbot chatbots chatgpt classify cloudflare coinbase colocation
contextualize cryptocurrency cryptocurrencies crowdstrike disinflationary europe expertise fabless favourable favourite gigabit gigafactories gigafactory goldman gridlock huang huawei
hynix internet kalshi macroeconomic mastercard meantime mexico microsoft midpoint midterm midterms mindshare misaligned mizuho morgan overpaid payback payload payloads powell pushback
rankings reevaluating reuters robotaxi robotaxis sachs samsung satoshi screenshot screenshots singapore solana taiwan terabit terabytes tranches underperformed urls validator validators
visa vmware warsh whistleblower wyoming zscaler
has became using stat stats propel propels arguably shipped repriced reprice
unprofitable reinvest reinvesting reaccelerate reaccelerating deleveraging overbought oversold multibagger breakeven tariffs airbnb uber netflix spotify costco walmart
""".split())
TICKERS = set("""
AAPL AEHR AMD AMZN ANET APLD APP ARM ASML ASTS AVGO BABA BMNP BMNR BTC CIFR CLS CLSK COIN CORZ COST CRDO CRM CRWD CRWV DDOG DELL DUOL ETH GOOG GOOGL HIMS HOOD INTC IREN JPM LLY
META MRVL MSFT MSTR MU NBIS NFLX NOW NVDA NVO ONDS ORCL PLTR PYPL QCOM QQQ RDDT RKLB SHOP SMCI SMH SNOW SOFI SPCX SPOT SPY TSLA TSM TSMC TTWO UBER UNH VRT VST WMT WULF
""".split())


def _plain(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", re.sub(r"['’]s$", "", word.lower()))


@functools.lru_cache(maxsize=1)
def _dictionary() -> frozenset[str]:
    try:
        return frozenset(w.strip().lower() for w in DICTIONARY.read_text(encoding="utf-8").splitlines())
    except OSError:
        return frozenset()


@functools.lru_cache(maxsize=2)
def _script_words(_version: tuple) -> frozenset[str]:
    with with_db() as conn:
        rows = conn.execute("SELECT script_text FROM producer_projects WHERE COALESCE(script_text, '') != ''").fetchall()
    return frozenset(_plain(m.group()) for r in rows for m in TOKEN.finditer(r[0]))


def his_words() -> frozenset[str]:
    """Every word in the scripts he has saved, for any video. Spelled right there, so right everywhere."""
    try:
        with with_db() as conn:
            version = tuple(conn.execute("SELECT COUNT(*), MAX(updated_at) FROM producer_projects").fetchone())
        return _script_words((str(cc_db.DB_PATH), *version))
    except sqlite3.Error:
        return frozenset()


def _is_word(plain: str) -> bool:
    words = _dictionary()
    if plain in words or plain in FINE:
        return True
    for end in ("s", "es", "ed", "d", "ing", "er", "est", "ly", "ies", "ied", "ier", "iest", "able", "ness", "less"):
        stem = plain[:-len(end)] if plain.endswith(end) else ""
        if end[0] == "i" and end != "ing":  # "easier" comes from "easy"; "poutier" from nothing
            if len(stem) > 1 and stem + "y" in words:
                return True
            continue
        if len(stem) > 2 and (stem in words or stem in FINE or stem + "e" in words or stem + "y" in words or (stem[-1] == stem[-2] and stem[:-1] in words)):
            return True
    for start in ("un", "re", "over", "under", "pre", "non", "out", "mis", "de"):
        if plain.startswith(start) and len(plain) > len(start) + 3 and plain[len(start):] in words:
            return True
    return False


def _sound(plain: str) -> str:
    """How a word sounds, roughly: consonants only, with the ones that get mixed up written the same."""
    s = plain
    for a, b in (("ph", "f"), ("ck", "k"), ("qu", "kw"), ("x", "ks"), ("wh", "w"), ("tch", "ch"), ("sch", "sh"), ("c", "k"), ("q", "k"), ("z", "s"), ("v", "f"), ("b", "p"), ("d", "t"), ("m", "n"), ("g", "k")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s[:1] + re.sub(r"[aeiouyhw]", "", s[1:]))


def alike(a: str, b: str) -> float:
    """0 to 1: how likely it is that `a` is `b` misheard or mistyped."""
    a, b = _plain(a), _plain(b)
    if not a or not b or abs(len(a) - len(b)) > 4:
        return 0.0
    letters = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
    sounds = difflib.SequenceMatcher(None, _sound(a), _sound(b), autojunk=False).ratio()
    return round(0.6 * letters + 0.4 * sounds - (0.1 if _sound(a)[:1] != _sound(b)[:1] else 0), 3)


def _texts(node: Any, key: str = "") -> Iterator[str]:
    if isinstance(node, str):
        if key not in NOT_TEXT and not _is_path(node):
            yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from _texts(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _texts(v, key)


def _is_path(text: str) -> bool:
    return bool(re.match(r"(?:/|~|https?:|data:|#[0-9a-fA-F]{3,8}$)", text)) or bool(re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)+", text))


def _changed(node: Any, fix: Any, key: str = "") -> Any:
    if isinstance(node, str):
        return node if key in NOT_TEXT or _is_path(node) else fix(node)
    if isinstance(node, dict):
        return {k: _changed(v, fix, k) for k, v in node.items()}
    if isinstance(node, list):
        return [_changed(v, fix, key) for v in node]
    return node


GRAPHIC_TEXT = ("banner", "text_behind_head")


def _screen(spec: dict[str, Any], title: str) -> list[str]:
    """Everything written on the screen or in the title, but not the captions."""
    out = [title] + [t for k in GRAPHIC_TEXT for t in _texts(spec.get(k) or {})] + list(_texts(spec.get("hook_banner") or ""))
    return out + [t for b in spec.get("beats") or [] if isinstance(b, dict) for t in _texts(b.get("props") or {})]


class Names:
    """What is known about names in one Short."""

    def __init__(self, spec: dict[str, Any], title: str = "", script: str = "") -> None:
        self.entries = glossary.load_glossary()
        self.keep = {_plain(w) for w in [*(spec.get("names_ok") or []), *glossary.right_as_is()]}
        self.fine = his_words()
        known = {_plain(e["canonical"]): e["canonical"] for e in self.entries}
        # In a script he typed: capitals inside a sentence, or a word the dictionary doesn't have
        typed = {m.group() for m in TOKEN.finditer(script or "") if m.group()[0].isupper() and not _is_word(_plain(m.group()))}
        for w in typed:
            known.setdefault(_plain(w), re.sub(r"['’]s$", "", w) if w != w.upper() or len(w) < 6 else w.title())
        self.typed = {_plain(w) for w in typed}
        self.parts = {_plain(p) for name in known.values() for p in re.split(r"[ .-]", name)}  # "Astera" of "Astera Labs"
        self.known = {k: v for k, v in known.items() if len(k) > 2}
        single, multi = glossary._build_lookup_maps(self.entries)
        self.single = {k: v for k, v in single.items() if _plain(k) not in self.keep and _plain(k) not in self.typed | {_plain(v)}}
        self.multi = {k: v for k, v in multi.items() if "".join(map(_plain, k)) not in self.keep}
        said = " ".join(str(w.get("word") or "") for w in spec.get("words") or [])
        self.here = {_plain(m.group()) for t in [said, script or "", *_screen(spec, title)] for m in TOKEN.finditer(t)}
        self.spoken = {p for m in TOKEN.finditer(said) if len(p := _plain(m.group())) > 5 and _is_word(p)}

    def odd(self, word: str) -> bool:
        p = _plain(word)
        parts = re.split(r"[-&.]", word)
        if re.search(r"['’](?!s$)", word) or (len(parts) > 1 and all(len(x) < 3 or not self.odd(x) for x in parts)):  # "they've", "per-share"
            return False
        if len(p) < 3 or not p.isalpha() or p in self.keep or p in self.fine or p in self.known or p in self.parts or p in self.single or word.upper() in TICKERS or _is_word(p):
            return False
        # "BMNRs": a known name with an s
        return not (p.endswith("s") and (p[:-1] in self.known or p[:-1].upper() in TICKERS))

    def guess(self, word: str, graphic: bool = False) -> tuple[str, bool]:
        """(the likely right spelling or "", whether it's certain enough to change without asking)."""
        p = _plain(word)
        ticker = word.isupper() and len(p) <= 5 and not graphic
        best = max(((alike(p, k), k) for k in self.known if p[:3] != k or len(k) > 3), default=(0.0, ""))
        if not ticker and len(p) > 6:  # a typo of an ordinary word: "Preffered"
            typo = max(((difflib.SequenceMatcher(None, p, w, autojunk=False).ratio(), w) for w in self.spoken | FINE if w[0] == p[0] and abs(len(w) - len(p)) < 3), default=(0.0, ""))
            if graphic and typo[0] >= 0.86 and typo[0] >= best[0]:
                return typo[1], True
        if best[0] < (0.7 if ticker else 0.64):
            return "", False
        return self.known[best[1]], best[0] >= 0.75 and best[1] in self.here and len(p) > 4 and not ticker

    def sure(self, spec: dict[str, Any], title: str) -> dict[str, str]:
        """Unknown words that are certain to be a name (or a word) used in this Short."""
        out: dict[str, str] = {}
        for graphic, texts in ((False, [str(w.get("word") or "") for w in spec.get("words") or []]), (True, _screen(spec, title))):
            for t in texts:
                for m in TOKEN.finditer(t):
                    p = _plain(m.group())
                    if p not in out and self.odd(m.group()):
                        right, certain = self.guess(m.group(), graphic)
                        if certain:
                            out[p] = right
        return out

    def text(self, text: str, sure: dict[str, str]) -> str:
        """`text` with its names spelled right, in the same capitals. Anything else stays as it is."""
        found = list(TOKEN.finditer(text))
        shouted = text == text.upper()
        out, last, i = [], 0, 0
        while i < len(found):
            for n in range(min(3, len(found) - i), 0, -1):
                part = found[i:i + n]
                if any(not re.fullmatch(r"[ \-]", text[a.end():b.start()]) for a, b in zip(part, part[1:])):
                    continue
                core, own = glossary._strip_possessive(part[-1].group())
                keys = tuple(glossary._norm_lookup_token(x) for x in [*(m.group() for m in part[:-1]), core])
                right = self.multi.get(keys) if n > 1 else self.single.get(keys[0]) or sure.get(_plain(core))
                old = text[part[0].start():part[-1].end()]
                # A difference in capitals alone is the design's business.
                if not right or old[:len(old) - len(own)].lower() == right.lower():
                    continue
                if shouted or (right.islower() and core.isupper()):
                    right, own = right.upper(), own.upper()
                elif right.islower() and core[:1].isupper():
                    right = right[:1].upper() + right[1:]
                out += [text[last:part[0].start()], right, own]
                last, i = part[-1].end(), i + n - 1
                break
            i += 1
        return "".join(out) + text[last:]


def _whole_tickers(words: list[dict]) -> list[dict]:
    """ "BM" "&R" is how BMNR gets written down: the N is heard as "and". Put back together when that makes a real ticker."""
    out: list[dict] = []
    for w in words:
        for both in ([out[-1], w], [w]) if out else ([w],):
            text = "".join(str(x.get("word") or "").strip() for x in both)
            m = re.fullmatch(r"([A-Z]{1,3})&([A-Z]{1,2})((?:['’]s)?[.,?!;:]*)", text)
            if m and f"{m[1]}N{m[2]}" in TICKERS:
                out[len(out) - len(both) + 1:] = [{**both[0], "word": f"{m[1]}N{m[2]}{m[3]}", "end": w.get("end")}]
                break
        else:
            out.append(w)
    return out


def fix(spec: dict[str, Any], title: str = "", script: str = "", captions: bool = True) -> tuple[dict[str, Any], str, int]:
    """(spec, title, how many words changed). Changes only what is certain, and nothing he typed himself."""
    whole = _whole_tickers(spec.get("words") or []) if captions else []
    joined = whole != (spec.get("words") or []) if captions else False
    if joined:
        spec = {**spec, "words": whole}
    names = Names(spec, title, script)
    sure = names.sure(spec, title)
    out, count = dict(spec), int(joined)

    def text(t: str) -> str:
        nonlocal count
        new = names.text(t, sure)
        count += new != t
        return new

    if captions and spec.get("words"):
        entries = [{"canonical": e["canonical"], "aliases": [a for a in e["aliases"] if _plain(a) not in names.keep | names.typed]} for e in names.entries]
        entries += [{"canonical": right, "aliases": [wrong]} for wrong, right in sure.items() if right.lower() != wrong and not any(right == e["canonical"] for e in entries)]
        for e in entries:
            e["aliases"] = [*e["aliases"], *(w for w, right in sure.items() if right == e["canonical"])]
        words, n = glossary.apply_glossary_to_words(spec["words"], entries=entries)
        if n:
            out["words"], count = words, count + n
    for key in (*GRAPHIC_TEXT, "hook_banner"):
        if spec.get(key):
            out[key] = _changed(spec[key], text)
    if spec.get("beats"):
        out["beats"] = [{**b, "props": _changed(b["props"], text)} if isinstance(b, dict) and isinstance(b.get("props"), dict) else b for b in spec["beats"]]
    return out, text(title), count


def fix_text(node: Any, spec: dict[str, Any], title: str = "", script: str = "") -> Any:
    """Any other text about this Short, such as its description."""
    names = Names(spec, title, script)
    sure = names.sure(spec, title)
    return _changed(node, lambda t: names.text(t, sure))


def typed(before: Iterable[str], after: Iterable[str]) -> list[str]:
    """Words he just typed that the glossary would change. They stay the way he wrote them, in this Short."""
    old = {_plain(m.group()) for t in before for m in TOKEN.finditer(t)}
    single, _ = glossary._build_lookup_maps(glossary.load_glossary())
    new = {_plain(m.group()) for t in after for m in TOKEN.finditer(t)} - old
    return sorted(p for p in new if (p in single and _plain(single[p]) != p) or (len(p) > 2 and p.isalpha() and not _is_word(p)))


def to_check(spec: dict[str, Any], title: str = "", script: str = "") -> list[dict[str, str]]:
    """Words that look wrong but could be right: [{"word", "guess", "where", "around"}]."""
    if not _dictionary():
        return []
    spec, title, _ = fix(spec, title, script)  # what gets fixed by itself is no question
    names, out = Names(spec, title, script), {}
    said = [str(w.get("word") or "") for w in spec.get("words") or []]
    for i, t in enumerate(said):
        for m in TOKEN.finditer(t):
            p = _plain(m.group())
            if p not in out and names.odd(m.group()):
                right, certain = names.guess(m.group())
                # Alone, these say too little to bother him: a short form like no other, or a small word the old dictionary lacks.
                weak = m.group().isupper() or (m.group().islower() and (len(p) < 7 or p.endswith("ly")))
                if not certain and (right and len(p) > 3 or not weak):
                    out[p] = {"word": re.sub(r"['’]s$", "", m.group()), "guess": right, "where": "captions", "around": " ".join(said[max(0, i - 4):i + 5])}
    for t in _screen(spec, title):
        for m in TOKEN.finditer(t):
            p = _plain(m.group())
            if p not in out and names.odd(m.group()):
                right, certain = names.guess(m.group(), True)
                if right and not certain:
                    out[p] = {"word": re.sub(r"['’]s$", "", m.group()), "guess": right, "where": "title" if t == title else "graphic", "around": t[:90]}
    return list(out.values())


def replace(spec: dict[str, Any], title: str, wrong: str, right: str) -> tuple[dict[str, Any], str]:
    """`wrong` written as `right` everywhere in this Short, after he said so."""
    p = _plain(wrong)

    def text(t: str) -> str:
        def one(m: re.Match) -> str:
            core, own = glossary._strip_possessive(m.group())
            return ((right.upper() if t == t.upper() and len(t) > len(core) else right) + own) if _plain(core) == p else m.group()
        return TOKEN.sub(one, t)

    out = dict(spec)
    if spec.get("words"):
        out["words"] = [{**w, "word": text(str(w.get("word") or ""))} for w in spec["words"]]
    for key in (*GRAPHIC_TEXT, "hook_banner"):
        if spec.get(key):
            out[key] = _changed(spec[key], text)
    if spec.get("beats"):
        out["beats"] = [{**b, "props": _changed(b["props"], text)} if isinstance(b, dict) and isinstance(b.get("props"), dict) else b for b in spec["beats"]]
    return out, text(title)
