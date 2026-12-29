"""His rule: every video has the title card and the subscribe clip. An export that lacks one stops before DaVinci opens."""
import re
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

LONG = 240.0  # seconds of cut speech. Under it, it's a recording for Shorts, which has neither
TITLE, SUBSCRIBE = "title card", "subscribe clip"
_KINDS = {TITLE: ("title_card", "title_slide"), SUBSCRIBE: ("subscribe_page",)}
_MADE = {TITLE: "titlecard_film_reel", SUBSCRIBE: "titlecard_subscribe_page"}
_HANDOVER = re.compile(r"\bbut first\b|\bget (right )?into\b", re.I)


def is_video(units: Optional[list]) -> bool:
    return sum(float(u["end"]) - float(u["start"]) for u in units or [] if u.get("keep")) >= LONG


def rows(placements: Optional[list], what: str) -> list[dict]:
    return [p for p in placements or [] if p.get("kind") in _KINDS[what]]


def guess_title(kept: list[dict]) -> Optional[dict]:
    """The sentence the title follows when he never says his line: the one before he asks to subscribe, else one about a minute in."""
    for i, u in enumerate(kept[:55]):
        if re.search(r"\bsubscribed?\b", str(u.get("text") or ""), re.I):
            while i > 0 and _HANDOVER.search(str(kept[i - 1].get("text") or "")):
                i -= 1
            if i > 0 and float(kept[i - 1]["end"]) > 5:
                return kept[i - 1]
            break
    best, played = None, 0.0
    for u, after in zip(kept, kept[1:]):
        played += float(u["end"]) - float(u["start"])
        if 25 <= played <= 110 and str(u.get("text") or "").strip().endswith((".", "!", "?")):
            pause = min(2.0, max(0.0, float(after["start"]) - float(u["end"])))
            score = abs(played - 60) - 8 * pause
            if best is None or score < best[0]:
                best = (score, u)
    return best[1] if best else next((u for u in kept if float(u["end"]) > 25), None)


def later(units: list, sec: float, by: float) -> Optional[float]:
    """The second of the recording that plays `by` seconds after `sec` in the cut."""
    for u in sorted((u for u in units if u.get("keep") and float(u["end"]) > sec), key=lambda u: float(u["start"])):
        a, b = max(sec, float(u["start"])), float(u["end"])
        if b - a > by:
            return a + by
        by -= b - a
    return None


def missing(placements: Optional[list], units: Optional[list], cfg: dict, xml: str = "", why: Optional[dict] = None) -> list[dict]:
    """[{what, why}] for each one this video lacks. With `xml`, what counts is what is really in the finished timeline."""
    if not is_video(units):
        return []
    played = _files(xml) if xml else set()
    out = []
    for what in (TITLE, SUBSCRIBE):
        mine = rows(placements, what)
        shown = [p for p in mine if p.get("enabled", True)]
        if xml:
            own = {str(Path(str(p.get("file_path") or "?")).absolute()) for p in shown if not p.get("reel")} if what == TITLE else set()
            if any(f in own or Path(f).name.startswith(_MADE[what]) for f in played):
                continue
        elif shown:
            continue
        if what == SUBSCRIBE and cfg.get("subscribe_page") is False:
            reason = "it's switched off in Settings"
        elif mine and not shown and not all(p.get("no_other_title") for p in mine):
            reason = "it's hidden in this video"
        else:
            reason = (why or {}).get(what) or ("it didn't make it into the timeline" if xml else "its files are missing on this Mac")
        out.append({"what": what, "why": reason})
    return out


def _files(xml: str) -> set[str]:
    """Every file that plays somewhere in this timeline."""
    root = ET.parse(xml).getroot()
    src = {a.get("id"): m.get("src") or "" for a in root.iter("asset") for m in a.findall("media-rep")}
    used = {e.get("ref") for tag in ("asset-clip", "video") for e in root.iter(tag)}
    return {urllib.parse.unquote(src[i]).removeprefix("file://") for i in used if i in src}


def say(gone: list[dict]) -> str:
    return " ".join(f"This export has no {g['what']}: {g['why']}." for g in gone)
