"""Graphics in a Short that say very little: finding them, and writing them again from what Tevis says."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any, Optional

import cc_factlock as factlock
import cc_own_words as own_words

log = logging.getLogger("clipcutter")

BEFORE_SEC, AFTER_SEC = 5.0, 3.0  # he says it just before, during or right after the graphic

# Words that fill a value without telling a viewer anything, unless he says them himself.
_FILLER = set("""high higher low lower strong stronger weak weaker active inactive core primary secondary standard normal positive negative rising
falling growing expanding accelerating slowing increased decreased increasing decreasing elevated minimal limited restricted regulated enforced mandatory strict
required requirement needed necessary locked intact complete completed achieved executed ongoing pending key critical major minor stable solid improving
bullish bearish bull bear conditional strategic risk risks yes no true false good bad fast slow single multi multiple debated expected unexpected
flexible scaling scaled fully very more less better worse private public common annual target focus priority status level impact factor potential""".split())
# "Catalyst A", "Factor 2": a label that names nothing. "Phase 2" and "Q3" are real names.
_PLACEHOLDER = re.compile(r"\b(?:catalyst|factor|reason|option|item|driver|scenario|metric|company|stock|side)\s+(?:[a-d]|[1-4])\b", re.I)
_PRICE_TALK = re.compile(r"\b(?:price|prices|priced|stock|stocks|share|shares|trad\w+|chart|drop\w*|fell|fall\w*|down|up|rall\w+|sell\w*|sold|high|highs|low|lows|valuation|multiples|discount|premium|ran|run|crash\w*|pull\w*|drawdown|percent|market|buy\w*|bought|trillion|worth|volatil\w+|\w*perform\w*)\b|%", re.I)
_CHARTS = ("short_stock_trace", "short_drawdown_chart")
_PAIRS = ("short_bars_compare", "short_slider_reveal")
_QUIET = {"ticker", "kicker", "sentiment", "mode", "badge", "prefix", "suffix", "decimals", "fromValue", "companyName", "timeframe", "highlightPhrase", "role", "direction"}


def _plain_words(text: Any) -> list[str]:
    return re.findall(r"[a-z][a-z'’-]*", str(text or "").lower())


def _texts(node: Any, key: str = "") -> list[str]:
    if key in _QUIET:
        return []
    if isinstance(node, dict):
        return [t for k, v in node.items() for t in _texts(v, k)]
    if isinstance(node, list):
        return [t for v in node for t in _texts(v)]
    return [str(node)] if isinstance(node, (str, int, float)) and str(node).strip() else []


def said_around(words: list[dict], start: float, end: float, before: float = BEFORE_SEC, after: float = AFTER_SEC) -> str:
    return " ".join(str(w.get("word") or "").strip() for w in words if start - before <= float(w.get("start") or 0) <= end + after)


def _is_empty(value: Any, said: set[str]) -> bool:
    text = str(value or "").strip()
    if not text or re.search(r"\d", text):
        return False
    parts = [w for w in _plain_words(text) if w not in own_words._STOP]
    return bool(parts) and all(w in _FILLER for w in parts) and not own_words._topic(text) & said


def problem(beat: dict, words: list[dict]) -> str:
    """Why this graphic says very little, in a few words Tevis would use. "" when it's fine or his own."""
    if not isinstance(beat, dict) or str(beat.get("kind") or "motion").lower() != "motion" or beat.get("user_edited") or factlock.exempt(beat):
        return ""
    p, template = beat.get("props") or {}, str(beat.get("template") or "")
    start = float(beat.get("start") or 0)
    near = said_around(words, start, float(beat.get("end") or start))
    if not near:
        return ""
    if template in _CHARTS:
        return "" if _PRICE_TALK.search(near) else "You don't talk about the price here"
    said = own_words._topic(near)
    texts = _texts(p)
    label = next((m.group(0) for t in texts for m in [_PLACEHOLDER.search(t)] if m and not re.search(rf"\b{re.escape(m.group(0))}\b", near, re.I)), "")
    if label:
        return f"“{label}” doesn't name anything"
    if template == "short_quote_card":
        return ""  # quotes have their own check, word for word
    if template == "short_checklist_save":
        values = [i.get("metric") for i in p.get("items") or [] if isinstance(i, dict)]
    elif template in _PAIRS:
        values = [p.get("leftValue"), p.get("rightValue")]
    else:
        values = [p.get("statement")]
    empty = [str(v).strip() for v in values if _is_empty(v, said)]
    if empty and len(empty) * 2 >= len(values):
        return f"“{empty[0]}” doesn't say anything specific" if len(empty) == 1 else f"“{empty[0]}” and “{empty[1]}” don't say anything specific"
    number = str(p.get("statNumber") if p.get("statNumber") is not None else "").strip()
    if template == "short_stat_punch" and re.fullmatch(r"20[2-3]\d", number) and not str(p.get("prefix") or "").strip():
        return f"{number} is only a year"
    topic = {w for w in own_words._topic(" ".join(texts)) if not w.isdigit()}
    if len(topic) >= 3 and len(topic & said) / len(topic) < MIN_SAID and not _figure_said(beat, words):
        return "It isn't what you say here"
    return ""


MIN_SAID = 0.2


def _figure_said(beat: dict, words: list[dict]) -> bool:
    claims = factlock.check_cue(beat, factlock.short_evidence({"beats": [beat]}, words), {})["claims"]
    return any(c["kind"] == "number" and (c["verdict"] not in factlock.HELD or c["reason"].endswith("not its unit")) for c in claims)


def sign(beat: dict) -> str:
    """Changes when the graphic does, so "keep it" only covers the version he saw."""
    return hashlib.sha1(json.dumps([beat.get("template"), beat.get("props")], sort_keys=True, default=str).encode()).hexdigest()[:12]


def _graphics(spec: dict) -> dict[str, dict]:
    return {str(b.get("id") or f"b{i + 1}"): b for i, b in enumerate(spec.get("beats") or [])
            if isinstance(b, dict) and str(b.get("kind") or "motion").lower() == "motion"}


def weak(spec: dict, words: list[dict]) -> dict[str, str]:
    """{graphic id: what's wrong with it} for every graphic that says very little."""
    fine = set(spec.get("cards_ok") or [])
    found = {key: problem(b, words) for key, b in _graphics(spec).items() if sign(b) not in fine}
    return {key: why for key, why in found.items() if why}


# ---------- Writing them again ----------

_LONGEST = {"statement": 6, "headline": 7, "title": 7, "stamp": 4, "leftValue": 4, "rightValue": 4, "metric": 4, "verdict": 8}


def _prompt(title: str, ticker: str, spec: dict, words: list[dict], found: dict[str, str]) -> str:
    import cc_shorts_director as director

    rows, others = [], []
    for key, b in _graphics(spec).items():
        if key in found:
            start, end = float(b.get("start") or 0), float(b.get("end") or 0)
            rows.append(json.dumps({"id": key, "problem": found[key], "template": b.get("template"), "props": b.get("props"),
                                    "he_says": said_around(words, start, end)}, ensure_ascii=False))
        else:
            others.append("- " + " / ".join(_texts(b.get("props") or {})))
    everything = " ".join(str(w.get("word") or "") for w in words)
    listed = "\n".join(rows)
    rest = "\n".join(others) or "- none"
    return f"""You edit the graphics in a finance Short by Tevis. The ones listed below may say very little. Write each one again from what he says at that moment.

THE SHORT: {title} ({ticker or 'no ticker'})
EVERYTHING HE SAYS: "{everything}"

GRAPHICS TO LOOK AT, one per line:
{listed}

GRAPHICS THAT STAY. Never repeat their point:
{rest}

For each graphic choose one `decision`:
- "rewrite": the normal choice. Show the one thing he says there that a viewer should remember.
- "fine": the graphic already tells the viewer something specific that he says.
- "camera": only when he says nothing there worth reading. He fills the screen instead. This is rare.

Designs, with their exact props:
{director.CARD_DESIGNS}

Rules for a rewrite:
- Use the names, numbers and words in `he_says`. Never add a number, name or claim he doesn't say. Never fill in 0, 1 or 100%.
- Every label names the real thing: "New Partnerships" and "Microsoft Capacity", never "Catalyst A" and "Catalyst B".
- Every value tells the viewer something: a number, a name, a date, or what happened. Never a lone word such as High, Low, Active, Required, Positive, Core or Restricted.
- Someone who reads only this graphic, with the sound off, understands the point.
- Two things compared: `short_bars_compare` or `short_slider_reveal`. No number and no comparison: `short_stat_punch` with a short `headline` that leads into a `statement` of 1 to 5 words, close to his own words.
- Keep his meaning exactly, also how sure he is. "Could" stays "could".
- No stock charts. Headlines 5 words or fewer. Plain, sharp finance language. No hype.

Reply with JSON only, one entry for each graphic:
{{"beats": [{{"id": "...", "decision": "rewrite", "template": "...", "props": {{...}}}}]}}"""


def _wordy(props: dict) -> bool:
    fields = [*props.items(), *((k, v) for i in props.get("items") or [] if isinstance(i, dict) for k, v in i.items())]
    return any(len(v.split()) > _LONGEST[k] for k, v in fields if k in _LONGEST and isinstance(v, str))


def _usable(old: dict, answer: dict, spec: dict, words: list[dict], evidence: factlock.Evidence, others: list[dict]) -> Optional[dict]:
    """The new version of this graphic, or None when it's no better than the one it replaces."""
    import cc_director_v2 as director_v2
    import cc_short_video as sv

    template, props = str(answer.get("template") or old.get("template")), answer.get("props")
    if template not in sv.CLEAN_SHORT_TEMPLATES or template in sv.OVERLAY_SHORT_TEMPLATES or template in _CHARTS or not isinstance(props, dict):
        return None
    ticker = (old.get("props") or {}).get("ticker")
    new = {**old, "template": template, "props": {**({"ticker": ticker} if ticker else {}), **props}}
    if sign(new) == sign(old) or sv.nothing_to_show(new) or _wordy(props) or problem(new, words):
        return None
    if any(c["verdict"] in factlock.HELD for c in factlock.check_cue(new, evidence, spec.get("fact_approvals") or {}, whole_video=True)["claims"]):
        return None
    if any(director_v2.same_claim(director_v2._words_on(new), director_v2._words_on(o)) for o in others):
        return None
    return new


def rewrite(title: str, ticker: str, spec: dict, words: list[dict], plan_only: bool = False) -> dict[str, dict]:
    """One AI call for all the weak graphics in a Short: {id: {"why", "new": graphic, or None to stay on camera}}.

    `fine` marks one the AI would leave as it is. One it couldn't improve isn't in the answer. Nothing is saved.
    """
    import cc_shorts_director as director

    found = weak(spec, words)
    if not found:
        return {}
    data, _ = director._call_director_llm(_prompt(title, ticker, spec, words, found), plan_only)
    if not data:
        raise RuntimeError("The AI didn't answer. Try again in a minute.")
    graphics, evidence = _graphics(spec), factlock.short_evidence(spec, words)
    showing, out = dict(graphics), {}
    may_come_off = max(1, len(graphics) // 6)  # he wants graphics often: most are written again, few come off
    for answer in data.get("beats") or []:
        key = str(answer.get("id") or "") if isinstance(answer, dict) else ""
        if key not in found or key in out:
            continue
        old, decision = graphics[key], str(answer.get("decision") or "rewrite").strip().lower()
        if decision == "fine":
            out[key] = {"why": found[key], "fine": True}
        elif decision == "camera":
            if may_come_off:
                may_come_off -= 1
                del showing[key]
                out[key] = {"why": found[key], "new": None}
        else:
            new = _usable(old, answer, spec, words, evidence, [b for k, b in showing.items() if k != key])
            if new:
                showing[key] = new
                out[key] = {"why": found[key], "new": new}
    return out


def improve_plan(title: str, ticker: str, beats: list[dict], spec: dict, words: list[dict], plan_only: bool = False) -> list[str]:
    """For a plan the AI just wrote: put the better versions in. Returns the signs of the graphics that are fine as they are."""
    try:
        answers = rewrite(title, ticker, {**spec, "beats": beats}, words, plan_only)
    except Exception as e:
        log.warning("Kept the graphics as planned: %s", e)
        return []
    fine = []
    for i, b in enumerate(beats):
        key = str(b.get("id") or f"b{i + 1}")
        answer = answers.get(key)
        if not answer:
            continue
        if answer.get("fine"):
            fine.append(sign(b))
        elif answer["new"]:
            b.update(cleaned_from=b.get("cleaned_from") or b.get("props"), template=answer["new"]["template"], props=answer["new"]["props"])
        else:
            beats[i] = {"id": key, "kind": "camera", "start": b.get("start"), "end": b.get("end")}
    return fine


# ---------- In Fix, on a Short he already has ----------

def _job(short_id: str) -> tuple[dict, dict, list[dict]]:
    import cc_shorts as sh

    job = sh.get_short_job(short_id)
    if not job:
        raise FileNotFoundError("This Short no longer exists.")
    return job, {**job["spec"], "source_text": sh.short_sources(job)}, sh.short_words(job["spec"], short_id)


def weak_in(short_id: str) -> dict[str, str]:
    _, spec, words = _job(short_id)
    return weak(spec, words)


def keep(short_id: str, signs: list[str]) -> None:
    """These graphics stay as they are, and aren't brought up again unless they change."""
    import cc_shorts as sh

    job, _, _ = _job(short_id)
    sh.patch_short_job_spec(short_id, {"cards_ok": sorted({*(job["spec"].get("cards_ok") or []), *(str(s) for s in signs)})})


def suggest_all(short_id: str) -> dict:
    """Better versions of every weak graphic in this Short, with pictures. Nothing changes until he picks them."""
    import cc_short_fix as short_fix
    import cc_short_video as sv

    job, spec, words = _job(short_id)
    answers = rewrite(job.get("title") or "", job.get("ticker") or "", spec, words)
    graphics = _graphics(spec)
    fine = [sign(graphics[k]) for k, a in answers.items() if a.get("fine")]
    if fine:
        keep(short_id, fine)
    ideas = {k: a for k, a in answers.items() if not a.get("fine")}
    before = dict(zip(ideas, sv.load_beat_prices([graphics[k] for k in ideas])))
    shown = {**{f"{k}_before": b for k, b in before.items()}, **{f"{k}_after": a["new"] for k, a in ideas.items() if a["new"]}}
    drawn = short_fix.pictures(spec, short_id, **shown) if shown else {}
    return {
        "fine": len(fine),
        "ideas": [{
            "id": k, "why": a["why"], "sign": sign(graphics[k]),
            "new": {f: a["new"][f] for f in ("template", "props")} if a["new"] else None,
            "pictures": {side: drawn[f"{k}_{side}"] for side in ("before", "after") if f"{k}_{side}" in drawn},
        } for k, a in ideas.items()],
    }
