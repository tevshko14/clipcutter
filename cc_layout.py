"""Looks over a finished graphic for mistakes a viewer would see: words on top of each other, past the edge, cut off,
too dark to read, or a number shown rounded. It only leaves a note. Nothing is held back because of it.

The positions come from motion_engine/src/LayoutCheck.tsx, twice a second while the graphic is drawn.
"""

import logging
import re
import subprocess
from typing import Callable, Iterable, Optional

import numpy as np

import cc_factlock as factlock

log = logging.getLogger("clipcutter")

WIDTH, HEIGHT = 1920, 1080
LASTS = 1.0  # seconds; shorter than this is one thing sliding past another
CLEAR = 0.6  # how visible words have to be to count
TINY = 18  # letters smaller than this on a 1920 wide picture are gone on a phone; the clean cards start at 24
FAINT = 1.9  # contrast between words and what is behind them; 1 is the same color
WORDS, LEFT, TOP, RIGHT, BOTTOM, SHOWN, SIZE, CUT = range(8)


def _same_spot(a: list, b: list) -> bool:
    """Whether the letters of two texts run into each other."""
    across = min(a[RIGHT], b[RIGHT]) - max(a[LEFT], b[LEFT])
    down = min(a[BOTTOM], b[BOTTOM]) - max(a[TOP], b[TOP])
    small = max(1, min(a[SIZE], b[SIZE]))
    return across > max(6, small * 0.25) and down > max(3, small * 0.12)


def _short(text: str) -> str:
    return text if len(text) <= 42 else text[:40].rstrip() + "…"


def _lasting(seen: dict) -> list[tuple]:
    """Keep what was there for at least LASTS seconds in a row. {key: [seconds]} -> [(key, first second)]"""
    out = []
    for key, times in seen.items():
        start = last = times[0]
        for t in times[1:] + [None]:
            if t is not None and t - last <= 0.51:
                last = t
                continue
            if last - start >= LASTS - 0.01:
                out.append((key, start))
                break
            start = last = t
    return out


def _places(samples: list[dict], clean: bool) -> list[dict]:
    """Two texts together, a text past the edge, one that is cut off, and one that shrank to fit until nobody can read it."""
    over, edge, cut, tiny = {}, {}, {}, {}
    for s in samples:
        texts = [t for t in s["t"] if t[SHOWN] >= CLEAR and t[RIGHT] > 0 and t[LEFT] < WIDTH and t[BOTTOM] > 0 and t[TOP] < HEIGHT]
        for i, a in enumerate(texts):
            if not re.search(r"\w", a[WORDS]):
                continue
            if a[CUT]:
                cut.setdefault(a[WORDS], []).append(s["s"])
            elif min(a[LEFT], a[TOP]) < -2 or a[RIGHT] > WIDTH + 2 or a[BOTTOM] > HEIGHT + 2:
                edge.setdefault(a[WORDS], []).append(s["s"])
            if clean and 0 < a[SIZE] < TINY:
                tiny.setdefault(a[WORDS], []).append(s["s"])
            for b in texts[i + 1:]:
                # The same words twice is a shadow or a glow behind them.
                if a[WORDS] != b[WORDS] and re.search(r"\w", b[WORDS]) and _same_spot(a, b):
                    over.setdefault((a[WORDS], b[WORDS]), []).append(s["s"])
    notes = [{"kind": "overlap", "text": f"“{_short(a)}” and “{_short(b)}” are on top of each other", "at": at} for (a, b), at in _lasting(over)]
    notes += [{"kind": "edge", "text": f"“{_short(w)}” runs off the edge", "at": at} for w, at in _lasting(edge)]
    notes += [{"kind": "tiny", "text": f"“{_short(w)}” is too small to read", "at": at} for w, at in _lasting(tiny)]
    return notes + [{"kind": "cut", "text": f"“{_short(w)}” is cut off", "at": at} for w, at in _lasting(cut)]


def _rounded(cue: dict, samples: list[dict]) -> list[dict]:
    """A number on the card with a decimal, shown only without it. 11.5x drawn as 12x makes a sum that doesn't work."""
    if not samples:
        return []
    drawn = " \n ".join({t[WORDS] for s in samples for t in s["t"]}).replace("×", "x")
    shown = {(round(v, 6), unit) for v, unit, _, _ in factlock.read_numbers(drawn, display=True)}
    notes, told = [], set()
    for claim in factlock.find_claims(cue):
        for value, unit, _, raw in claim.get("numbers") or []:
            digits = re.search(r"\d[\d,]*\.(\d+)", raw)
            if not digits or raw in told or (round(value, 6), unit) in shown or digits.group(0) in drawn or not digits.group(1).strip("0"):
                continue
            size = value / float(digits.group(0).replace(",", "")) if float(digits.group(0).replace(",", "")) else 1
            whole = round(value / size) if size else 0
            if (round(whole * size, 6), unit) in shown:
                told.add(raw)
                notes.append({"kind": "rounded", "text": f"{raw.strip()} is shown as {raw.strip().replace(digits.group(0), str(whole))}", "at": 0})
    return notes


def _light(rgb):
    """How bright each color looks, 0 to 1."""
    c = np.asarray(rgb, dtype=np.float64)[..., :3] / 255
    return np.where(c <= 10 / 255, c / 12.92, ((c + 0.055) / 1.055) ** 2.4) @ np.array([0.2126, 0.7152, 0.0722])


def contrast(picture, box: Iterable[int]) -> Optional[float]:
    """The biggest difference in brightness inside a text's box, as a contrast ratio. None where the video shows through."""
    l, t, r, b = (int(v) for v in box)
    l, t, r, b = max(0, l), max(0, t), min(WIDTH, r), min(HEIGHT, b)
    if r - l < 4 or b - t < 4:
        return None
    part = picture.crop((l, t, r, b)).convert("RGBA")
    part.thumbnail((400, 400))
    pixels = np.asarray(part).reshape(-1, 4)
    if (pixels[:, 3] > 230).sum() < len(pixels) * 0.9:
        return None
    lights = np.sort(_light(pixels))
    # Not the very darkest and brightest dot, so a thin line behind the words doesn't pass for letters.
    low, high = lights[int(len(lights) * 0.04)], lights[int(len(lights) * 0.96)]
    return (high + 0.05) / (low + 0.05)


def _dark(samples: list[dict], picture_at: Callable) -> list[dict]:
    """Words that barely stand out, looked at once each, in as few pictures as possible."""
    best: dict[str, dict] = {}
    for s in samples:
        for t in s["t"]:
            if t[SHOWN] >= 0.95 and not t[CUT] and len(re.findall(r"\w", t[WORDS])) > 1:
                best.setdefault(t[WORDS], {})[s["s"]] = t
    notes = []
    while best:
        times: dict[float, int] = {}
        for spots in best.values():
            for s in spots:
                times[s] = times.get(s, 0) + 1
        when = max(times, key=lambda s: (times[s], s))
        picture = picture_at(when)
        for words in [w for w, spots in best.items() if when in spots]:
            spot = best.pop(words)[when]
            level = contrast(picture, spot[LEFT:BOTTOM + 1]) if picture is not None else None
            if level is not None and level < FAINT:
                notes.append({"kind": "dark", "text": f"“{_short(words)}” is hard to read against its background", "at": when})
    return notes


def frame_of(path: str) -> Callable:
    """Reads single pictures out of a rendered graphic."""
    def picture_at(second: float):
        from PIL import Image

        out = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{second:.3f}", "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                             capture_output=True, timeout=30).stdout
        return Image.frombytes("RGBA", (WIDTH, HEIGHT), out) if len(out) == WIDTH * HEIGHT * 4 else None

    return picture_at


def look_over(cue: dict, samples: list[dict], picture_at: Callable) -> list[dict]:
    """The notes for one graphic, in the order a viewer would see them. Never raises: a check must not cost him a render."""
    try:
        samples = sorted((s for s in samples or [] if s.get("t")), key=lambda s: s["s"])
        notes = _places(samples, cue.get("look") == "clean") + _rounded(cue, samples) + _dark(samples, picture_at)
        return sorted(notes, key=lambda n: n["at"])[:6]
    except Exception as e:
        log.warning("Couldn't look over %s: %s", cue.get("label") or cue.get("template"), e)
        return []
