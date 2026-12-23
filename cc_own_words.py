"""Replace made-up wording on a quote graphic with what Tevis actually said there.

Only whole sentences of his script that he also read out are used. The transcript alone isn't good enough to
put on screen as his words: Whisper mishears names and breaks sentences in the wrong places.

The graphics planner tends to paraphrase, or to credit its paraphrase to someone else ("Tom Lee · October
Guidance"). The fact check holds those back. Here the closest passage of his own is found and shown as his.
If nothing he said is close enough, or it could be someone else speaking, the graphic is left held for him.
"""
from __future__ import annotations

import copy
import difflib
import re
from typing import Iterable, Optional

import cc_factlock as factlock

OWN_SOURCE = "Fundamentals of Investing"
NEAR_SEC = 12.0
MAX_CHARS, MIN_WORDS = 240, 7
MIN_SAID = 0.7  # how much of a script passage he has to have read out, in order. He rewords a little as he reads
MIN_ALIKE = 0.42  # how close a passage has to be to what the graphic was trying to say
MIN_ALIKE_ASKED = 0.25  # he pressed the button, sees the result and can put it back
_STOP = set("a an the and or but so of to in on at for from by with as is are was were be been being it its this that these those "
            "there here have has had do does did will would can could should may might not no if then than into over about just very "
            "more most also now well which who what when where how their they them he she his her you your i we our my me us".split())
_LEAD_IN = re.compile(r"^(?:(?:now|so|and|well|again|look|okay|right|but|yet|basically)\b[,\s]*)+", re.I)
# Starts that point back at something the viewer can't see
_POINTS_BACK = re.compile(r"^(?:he|she|his|her|they|they're|their|it|it's|its|this|that|these|those|which|who|or|to|of|in that)\b", re.I)
_FIRST_PERSON = re.compile(r"\b(?:i|i'm|i've|i'd|we|we're|we've|our|my|us|me)\b", re.I)
_BREAK = re.compile(r"(?<=[,;:.!?])\s+|(?<!\bat)(?<!\bin)(?<!\bof)(?<!\bto)(?<!\bfor)\s+(?=(?:that|because|but|which|where|while|if|when|how|what|without|instead)\b)|(?<=\band)\s+", re.I)
_NEGATIVE = re.compile(r"\b(?:not|never|no|none|nobody|nothing|cannot)\b|n['’]t\b", re.I)
_LOOSE_END = re.compile(r"\b(?:and|or|but|the|a|an|of|to|in|at|for|with|that|which|is|are)$|\b(?:the|a|an)\s+\S+,$", re.I)
_NOT_SPEECH = re.compile(r"[“”\"|\[\]\f]|\.\.\.|…|https?:")  # quotes from others, page footers, stage directions


def _words(text: str) -> list[str]:
    return factlock._quote_norm(text).split()


def _stem(word: str) -> str:
    return re.sub(r"(?:ing|ed|es|s|ly)$", "", word) if len(word) > 4 else word


def _topic(text: str) -> set[str]:
    return {_stem(w) for w in _words(text) if w not in _STOP}


def _alike(a: set, b: set) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def tidy(text: str) -> str:
    """Undo Whisper's stray spaces: "$1 .5", "5 ,000", "10 %", "long -term"."""
    text = re.sub(r"(\d)\s+([.,])\s*(\d)", r"\1\2\3", text)
    text = re.sub(r"(\d)\s+%", r"\1%", text)
    text = re.sub(r"(\w)\s+-\s?(\w)", r"\1-\2", text)
    return " ".join(text.split())


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])[”\"]?\s+(?=[A-Z$\d“\"])", text) if s.strip()]


def _runs(sentences: list[str]) -> Iterable[str]:
    for i in range(len(sentences)):
        for j in range(i + 1, min(i + 3, len(sentences)) + 1):
            text = " ".join(sentences[i:j])
            if len(text) > MAX_CHARS:
                break
            yield text


def _said_share(passage: list[str], spoken: list[str]) -> float:
    """How much of a passage he read out, in order. "5 days" and "five days" are the same."""
    passage, spoken = ([str(factlock.ONES.get(w, w)) for w in words] for words in (passage, spoken))
    blocks = difflib.SequenceMatcher(None, passage, spoken, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks if b.size >= 2) / max(1, len(passage))


def _paragraphs(script: str) -> list[str]:
    """The script with wrapped lines joined back together. A new sentence on its own line stays in the same paragraph."""
    return [" ".join(p.split("\n")) for p in re.split(r"\n\s*\n", (script or "").replace("\r", ""))]


def _passages(units: list[dict], script: str, start: float, end: float) -> list[str]:
    """Whole sentences of the script that he read out around this moment."""
    near = [u for u in units if float(u.get("end") or 0) >= start - NEAR_SEC and float(u.get("start") or 0) <= end + NEAR_SEC]
    heard = tidy(" ".join(str(u.get("text") or "") for u in near))
    spoken, numbers = _words(heard), factlock.Evidence(near).all_numbers
    vocabulary = set(spoken)
    out = []
    for paragraph in _paragraphs(script):
        for run in _runs(_sentences(tidy(paragraph))):
            words = _words(run)
            if len(words) >= MIN_WORDS and len(vocabulary & set(words)) >= 0.6 * len(set(words)) and _said_share(words, spoken) >= MIN_SAID:
                if _NEGATIVE.search(run) and not _NEGATIVE.search(heard):
                    continue  # he said the opposite, or left the "not" out
                if all(factlock.match_number(n, numbers) == "verified" for n in factlock.read_numbers(run)):
                    out.append(run)
    return out


def _clean_start(passage: str) -> str:
    text = _LEAD_IN.sub("", passage)
    return text[:1].upper() + text[1:]


def _highlight(passage: str, wanted: str) -> tuple[str, str, str]:
    """Split a passage into (before, highlighted phrase, after), on the phrase closest to `wanted`."""
    cuts = [0, *(m.end() for m in _BREAK.finditer(passage)), len(passage)]
    topic, best = _topic(wanted), (0.0, 0, len(passage))
    for i, a in enumerate(cuts):
        for b in cuts[i + 1:]:
            phrase = passage[a:b].strip()
            if 2 <= len(phrase.split()) <= 14 and not _LOOSE_END.search(phrase):
                score = _alike(_topic(phrase), topic)
                if score > best[0] + 1e-9:
                    best = (score, a, b)
    _, a, b = best
    return passage[:a].strip(), passage[a:b].strip(), passage[b:].strip()


def find(cue: dict, units: list[dict], script: str = "", asked: bool = False) -> str:
    """The passage of his that this quote graphic was getting at, or ""."""
    props = cue.get("props") or {}
    shown, speaker = factlock._quote_of("quote_highlight", props)
    someone_else = not factlock._is_own(speaker)
    topic, best = _topic(shown), (MIN_ALIKE_ASKED if asked else MIN_ALIKE, "")
    start = float(cue.get("start_sec") or 0.0)
    for passage in _passages(units, script, start, float(cue.get("end_sec") or start + 5.0)):
        text = _clean_start(passage)
        if (len(text.split()) < MIN_WORDS or _POINTS_BACK.search(text) or _NOT_SPEECH.search(passage)
                or not re.match(r"[A-Z0-9$]", passage) or not re.search(r"[.!?]$", text)):
            continue
        if someone_else and not asked and _FIRST_PERSON.search(text):
            continue  # "we want to bring online 1 gigawatt" may be the other person talking
        parts = [_topic(s) for s in _sentences(text)]
        if not asked and any(len(p & topic) < 0.3 * len(p) for p in parts):
            continue  # a neighbouring sentence about something else
        score = _alike(_topic(text), topic)
        if score > best[0]:
            best = (score, text)
    return best[1]


def _exact_quote(shown: str, units: list[dict], script: str, start: float, end: float) -> str:
    """The real quote, from the quotation marks in his script, when a graphic shows a reworded version of one he read out here."""
    spoken = _words(" ".join(str(u.get("text") or "") for u in units
                             if float(u.get("end") or 0) >= start - NEAR_SEC and float(u.get("start") or 0) <= end + NEAR_SEC))
    topic, best = _topic(shown), (MIN_ALIKE, "")
    for quote in re.findall(r"[“\"]([^”\"]{8,900})[”\"]", script or ""):
        quote = " ".join(quote.split())
        if MIN_WORDS <= len(quote.split()) and len(quote) <= MAX_CHARS and _said_share(_words(quote), spoken) >= MIN_SAID:
            score = _alike(_topic(quote), topic)
            if score > best[0]:
                best = (score, quote)
    return best[1]


def _reworded(cue: dict, units: list[dict], script: str, approvals: Optional[dict], evidence: factlock.Evidence, asked: bool) -> Optional[dict]:
    """The graphic's props with real words on it: the exact quote when his script has it, else his own sentence."""
    old = cue.get("props") or {}
    shown, speaker = factlock._quote_of("quote_highlight", old)
    start = float(cue.get("start_sec") or 0.0)
    exact = "" if factlock._is_own(speaker) else _exact_quote(shown, units, script, start, float(cue.get("end_sec") or start + 5.0))
    passage = exact or find(cue, units, script, asked)
    if not passage:
        return None
    before, highlight, after = _highlight(passage, str(old.get("highlightText") or shown))
    props = {**copy.deepcopy(old), "beforeText": before, "highlightText": highlight, "afterText": after}
    if not exact and (not factlock._is_own(speaker) or not speaker.strip()):
        props.update(source=OWN_SOURCE, pill="KEY POINT")  # the old label named someone else's document
    return props if factlock.check_cue({**cue, "props": props}, evidence, approvals)["verdict"] == "verified" else None


def suggestion(cue: dict, units: list[dict], script: str, approvals: Optional[dict], evidence: factlock.Evidence) -> str:
    """What "Change it to how I said it" would put on this quote graphic, or ""."""
    if cue.get("template") != "quote_highlight" or not any(c["kind"] == "quote" and c["verdict"] in factlock.HELD for c in cue["fact"]["claims"]):
        return ""
    props = _reworded(cue, units, script, approvals, evidence, True)
    return factlock._quote_of("quote_highlight", props)[0] if props else ""


def fix(cue: dict, units: list[dict], script: str = "", approvals: Optional[dict] = None,
        evidence: Optional[factlock.Evidence] = None, asked: bool = False) -> bool:
    """Put his own words on a held quote graphic. True if it changed. What it replaces is kept in cue["own_words"].

    Unless he `asked` for it, a graphic he edited or put back himself is left alone.
    """
    if cue.get("template") != "quote_highlight" or factlock.exempt(cue):
        return False
    if not asked and (cue.get("user_edited") or cue.get("own_words_off")):
        return False
    evidence = evidence or factlock.Evidence(units, script)
    fact = factlock.check_cue(cue, evidence, approvals)
    if not any(c["kind"] == "quote" and c["verdict"] in factlock.HELD for c in fact["claims"]):
        return False
    old = cue.get("props") or {}
    shown, speaker = factlock._quote_of("quote_highlight", old)
    props = _reworded(cue, units, script, approvals, evidence, asked)
    if not props:
        return False
    cue.update(props=props, status="planned", rendered_path="", render_hash="",
               own_words={"was": shown[:600], "credited": "" if props.get("source") == old.get("source") else speaker.strip()[:120], "props": copy.deepcopy(old)})
    cue.pop("own_words_off", None)
    return True


def undo(cue: dict) -> bool:
    """Put the planner's wording back. The fact check will flag it again."""
    kept = cue.get("own_words")
    if not isinstance(kept, dict) or not isinstance(kept.get("props"), dict):
        return False
    cue.update(props=kept["props"], status="planned", rendered_path="", render_hash="", own_words_off=True)
    del cue["own_words"]
    return True
