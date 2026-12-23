"""Time a graphic to what Tevis says while it is on screen.

Three designs move with his words: his own exhibits (the camera goes to the line or bar he reads), `money_flow`
(each company arrives as he names it) and `price_math` (each number arrives as he says it). The times are worked
out from the transcript's word timings, never by a model, and saved in the graphic's hidden `speech` field.

The export plays a graphic in recording time and cuts it wherever it cuts him, so a word's time is simply its
place in the recording minus the start of the graphic.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable, Optional

import cc_exhibit_focus as ef
import cc_factlock as factlock

log = logging.getLogger(__name__)
_VERSION = 1


def _words(units: Iterable[dict], start: float, end: float) -> list[dict]:
    """His kept words while the graphic is up, timed from its start."""
    out = []
    for u in units or []:
        if not u.get("keep") or float(u.get("end") or 0) < start or float(u.get("start") or 0) > end:
            continue
        for i, w in enumerate(u.get("words") or []):
            at = float(w.get("start") or 0.0)
            if start - 0.3 <= at < end:
                out.append({"word": str(w.get("word") or ""), "start": round(max(0.0, at - start), 2), "line": i == 0})
    return out


def _next_line(words: list[dict], after: float) -> Optional[float]:
    return next((w["start"] for w in words if w["line"] and w["start"] >= after), None)


# ---------- Exhibits ----------

def _light(path: str) -> bool:
    from PIL import Image, ImageStat

    with Image.open(path) as im:
        im = im.convert("L")
        im.thumbnail((200, 200))
        return ImageStat.Stat(im).median[0] > 140


def _exhibit(path: str, words: list[dict], duration: float) -> dict:
    from PIL import Image

    # Read a private copy: the text reader is a separate program and may not be allowed into Downloads itself.
    with tempfile.TemporaryDirectory(prefix="cc_exhibit_") as d:
        copy = Path(d) / f"page{Path(path).suffix.lower() or '.png'}"
        shutil.copyfile(path, copy)
        focus = [f for f in ef.find_focus(ef.read_page(copy), words, path=copy) if f["at"] < duration - 2.0]
        if not focus:
            return {}
        with Image.open(copy) as im:
            w, h = im.size
        return {"focus": [{k: f[k] for k in ("at", "end", "kind", "text", "boxes") if k in f} for f in focus],
                "imageRatio": round(w / h, 4), "lightPage": _light(str(copy))}


# ---------- Follow the money ----------

def _named(words: list[dict], name: str) -> Optional[float]:
    want = [t for t in re.findall(r"[a-z0-9]+", name.lower().replace("'s", "")) if t not in ("the", "inc", "corp", "company")]
    said = [re.sub(r"[^a-z0-9]", "", re.sub(r"['’]s?$", "", w["word"].strip().lower().rstrip(".,?!"))) for w in words]
    for n in range(len(want), 0, -1):  # the whole name first, then just its first word
        if n < len(want) and len(want[0]) < 4:
            break
        for i in range(len(said) - n + 1):
            if said[i:i + n] == want[:n]:
                return words[i]["start"]
        if n > 1 and want[:n] and "".join(want[:n]) in said:  # "SoftBank" for "Soft Bank"
            return words[said.index("".join(want[:n]))]["start"]
    return None


def _money_flow(props: dict, words: list[dict], duration: float) -> dict:
    parties = [p for p in props.get("parties") or [] if isinstance(p, dict)][:3]
    found = [_named(words, str(p.get("name") or "")) for p in parties]
    if not any(f is not None for f in found):
        return {}
    times: list[float] = []
    for i, f in enumerate(found):
        before = times[-1] if times else 0.0
        later = next((x for x in found[i + 1:] if x is not None and x > before), None)
        guess = before + 1.6 if later is None else (before + later) / 2
        times.append(round(max(0.3, (f if f is not None else guess) - 0.2), 2))
    last = max(times)
    line = _next_line(words, last + 0.4)  # his next line, once the last company has settled
    turn = min(max(line, last + 1.0) if line is not None else last + 2.5, max(last + 0.8, duration - 2.5))
    return {"at": times, "turnAt": round(turn, 2)}


# ---------- Price target math ----------

def _price_math(props: dict, words: list[dict], duration: float) -> dict:
    cases, spoken = factlock.price_cases(props), ef._spoken_numbers(words)

    def said(value: Optional[float], pct: bool, after: float) -> Optional[float]:
        if value is None:
            return None
        want = value * 100 if pct else value
        for n in spoken:
            if n["at"] >= after and n["pct"] == pct and abs(n["v"] * n["scale"] - want) <= max(1e-9, abs(want) * 1e-6):
                return n["at"]
        return None

    out, cursor = [], 0.0
    for i, c in enumerate(cases):
        at = {"revenue": said(c["revenue"], False, cursor), "margin": said(c["margin"], True, cursor), "eps": said(c["eps"], False, cursor),
              "multiple": said(c["multiple"], False, cursor), "price": said(c["said"], False, cursor)}
        heard = [v for v in at.values() if v is not None]
        if not heard:
            return {}
        first = min(heard)
        lines = [w["start"] for w in words if w["line"] and w["start"] <= first]
        start = max(lines[-1] if lines else first, cursor + 0.6 if i else 0.0)
        last = start
        for key in ("revenue", "margin", "multiple"):  # one he skipped arrives just after the one before it
            at[key] = round(max(start + 0.1, at[key] if at[key] is not None else last + 0.6), 2)
            last = at[key] if c[key] is not None else last
        profit = said(c["profit"], False, cursor)
        inputs = max(at["revenue"], at["margin"]) + 0.5 if c["margin"] is not None else at["eps"] if at["eps"] is not None else start + 0.2
        price = max(at["price"] if at["price"] is not None else 0.0, last + 0.4)
        out.append({"start": round(start, 2), "revenue": at["revenue"], "margin": at["margin"], "multiple": at["multiple"],
                    "profit": round(min(max(profit or 0.0, inputs), max(inputs, at["multiple"])), 2), "price": round(price, 2)})
        cursor = price
    line = _next_line(words, cursor + 0.3)
    end = max(line, cursor + 1.8) if line is not None else cursor + 2.5
    return {"at": out, "endAt": round(min(end, max(cursor + 1.8, duration - 1.5)), 2)}


# ---------- The bar to clear, and your slice ----------

def _first_said(words: list[dict], value: Optional[float], pct: bool, after: float = 0.0) -> Optional[float]:
    want = (value or 0.0) * (100 if pct else 1)
    for n in ef._spoken_numbers(words) if want else []:
        if n["at"] >= after and n["pct"] == pct and abs(n["v"] * n["scale"] - want) <= max(1e-9, abs(want) * 1e-6):
            return n["at"]
    return None


def _bar(props: dict, words: list[dict], duration: float) -> dict:
    """The line when he says what was expected, the bar when he says the result. The line always comes first."""
    said = {k: _first_said(words, factlock.amount(props.get(k), "%" in str(props.get(k))), "%" in str(props.get(k))) for k in ("expected", "actual")}
    if said["actual"] is None and said["expected"] is None:
        return {}
    line = 0.5 if said["expected"] is None or (said["actual"] is not None and said["expected"] > said["actual"]) else max(0.3, said["expected"] - 0.2)
    bar = max(line + 1.0, (said["actual"] if said["actual"] is not None else line + 1.6) - 0.2)
    return {"expected": round(min(line, duration * 0.4), 2), "actual": round(min(bar, max(1.2, duration - 3.5)), 2)}


def _slice(props: dict, words: list[dict], duration: float) -> dict:
    after = _first_said(words, factlock.amount(props.get("sharesAfter")), False)
    if after is None:
        after = _first_said(words, factlock.amount(props.get("change"), True), True)
    return {} if after is None else {"after": round(min(max(1.2, after - 0.2), max(1.2, duration - 3.5)), 2)}


# ---------- All of them ----------

_FACTS = {"money_flow": _money_flow, "price_math": _price_math, "beat_bar": _bar, "company_slice": _slice}


def _wants(cue: dict) -> str:
    props = cue.get("props") or {}
    if cue.get("template") == "media_showcase":
        path = str(props.get("imagePath") or "")
        return path if cue.get("look") == "clean" and not cue.get("hold_still") and path and os.path.isfile(path) else ""
    return "facts" if cue.get("template") in _FACTS else ""


def sync(cues: list[dict], units: list[dict], only_cue_ids: Optional[Iterable[str]] = None, exhibits: bool = True) -> int:
    """Set `speech` on graphics that are about to be drawn. Returns how many changed and need saving."""
    wanted, todo, changed = set(only_cue_ids or ()), [], 0
    for c in cues or []:
        if not isinstance(c.get("props"), dict) or not c.get("enabled") or (wanted and c.get("id") not in wanted):
            continue
        exhibit = c.get("template") == "media_showcase"
        what = _wants(c)
        if not what:
            if exhibit and c["props"].pop("speech", None):
                c["status"], changed = "planned", changed + 1
            c.pop("speech_sig", None)
            continue
        if exhibit and not exhibits:
            continue
        start, end = float(c.get("start_sec") or 0.0), float(c.get("end_sec") or 0.0)
        words = _words(units, start, end)
        stat = [os.stat(what).st_size, int(os.stat(what).st_mtime)] if exhibit else []
        facts = {k: v for k, v in c["props"].items() if k != "speech"} if not exhibit else what
        sig = hashlib.sha1(json.dumps([_VERSION, facts, stat, start, end, words], sort_keys=True, default=str).encode()).hexdigest()[:12]
        kept = c.get("speech_sig") or ""
        if kept.rstrip("+") != sig or (kept.endswith("+") and not c["props"].get("speech")):
            todo.append((c, what, words, end - start, sig))

    def work(job: tuple) -> dict:
        c, what, words, duration, _ = job
        try:
            if c["template"] == "media_showcase":
                return _exhibit(what, words, duration) if words else {}
            return _FACTS[c["template"]](c["props"], words, duration)
        except Exception as e:  # the graphic still works without it
            log.warning("Couldn't time “%s” to his words: %s", c.get("label"), e)
            return {}

    if todo:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for (c, *_rest, sig), speech in zip(todo, ex.map(work, todo)):
                c["speech_sig"], changed = sig + ("+" if speech else ""), changed + 1
                if speech == (c["props"].get("speech") or {}):
                    continue
                c["props"] = {k: v for k, v in c["props"].items() if k != "speech"}
                if speech:
                    c["props"]["speech"] = speech
                c["status"] = "planned"
    return changed
