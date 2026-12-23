"""The moving background behind full-screen slides, and the small tag with Tevis's picture on a few of them."""

import base64
import io
import logging
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

from cc_config import APP_DIR

log = logging.getLogger("clipcutter")

BACKGROUND = "paper"
HANDLE = "@FunOfInvesting"  # the same name on X and YouTube
FACE_FILE = APP_DIR / "motion_assets" / "subscribe_page" / "face.png"  # stays on his Mac, never in the code

# Where the tag goes, with breathing room around it, on a 1920x1080 slide. The first empty one wins.
CORNERS = {"br": (1180, 893, 1840, 1062), "tr": (1090, 38, 1840, 200)}
# A slide builds up as he talks, so a corner has to stay empty all the way through.
LOOK_AT = (0.4, 0.7, 0.97)

# On every slide the tag turns into wallpaper and its red button fights with the numbers, so a video gets a few.
MOST = 3
APART = 150.0  # seconds between two of them
AWAY = 60.0  # seconds from the title and the subscribe page, which already ask
CALM = {"chapter_bumper", "quote_highlight", "exec_quote_card", "news_callout", "agenda_roadmap"}
PLAIN = {"timeline_milestones", "price_vs_fundamentals", "verdict_gauge", "bull_bear_matrix", "ecosystem_flywheel", "geo_map_story", "media_showcase"}


def _face_sig() -> str:
    try:
        st = FACE_FILE.stat()
    except OSError:
        return ""
    return f"{st.st_size}:{int(st.st_mtime)}"


@lru_cache(maxsize=2)
def _face(sig: str) -> str:
    from PIL import Image

    out = io.BytesIO()
    with Image.open(FACE_FILE) as im:
        im.convert("RGB").resize((180, 180), Image.LANCZOS).save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def stamp(cue: dict) -> str:
    """Which background and picture a slide is drawn with. Part of the render hash. Empty for graphics over his video."""
    if cue.get("look") != "clean" or cue.get("transparent"):
        return ""
    return f"{BACKGROUND}:{_face_sig()}"


def free_corner(pictures: list) -> str:
    """The first corner that is empty in every picture of the slide, or nothing. Expects slides on a flat background."""
    from PIL import Image, ImageChops

    free = list(CORNERS)
    for picture in pictures:
        with Image.open(picture) as im:
            im = im.convert("RGB")
        for name in list(free):
            part = im.crop(CORNERS[name])
            # The middle of the top edge is always bare background.
            r, g, b = ImageChops.difference(part, Image.new("RGB", part.size, im.getpixel((960, 12)))).split()
            if sum(ImageChops.lighter(ImageChops.lighter(r, g), b).histogram()[15:]) > 40:
                free.remove(name)
    return free[0] if pictures and free else ""


def find_corner(cue: dict, inputs: dict, still: Callable[[dict, int, Path], bool], tmp: Path) -> str:
    """Draw the slide on a flat background at a few moments and return a corner that stays empty, or nothing.

    `still(inputs, frame, path)` draws one picture of the slide.
    """
    pictures = [tmp / f"{cue['id']}_corner{i}.png" for i in range(len(LOOK_AT))]
    try:
        frames = float(inputs.get("durationSec") or 5.0) * 30
        if all(still({**inputs, "backdrop": None}, int(frames * at), p) and p.is_file() for at, p in zip(LOOK_AT, pictures)):
            return free_corner(pictures)
    except Exception as e:  # a slide without the tag beats no slide
        log.warning("No tag on %s: %s", cue.get("label") or cue.get("id"), e)
    finally:
        for p in pictures:
            p.unlink(missing_ok=True)
    return ""


def _middle(cue: dict) -> float:
    return (float(cue.get("start_sec") or 0) + float(cue.get("end_sec") or cue.get("start_sec") or 0)) / 2


def _rank(cue: dict) -> int:
    return 0 if cue.get("template") in CALM else 1 if cue.get("template") in PLAIN else 2


def pick(to_render: list[dict], everything: list[dict], around: Optional[list], corner: Callable[[dict], str]) -> None:
    """Choose which slides get his tag, and note the corner on them as `tag`: at most MOST in a video, calm slides first, well spread out.

    `around` holds the (start, end) times of the title and the subscribe page. None means this is one graphic on its own:
    it keeps a tag it already had if there is still room, and never gets a new one. Finished slides with a tag count.
    """
    now = {id(c) for c in to_render}
    had = [c for c in to_render if c.pop("tag", None)]
    if not _face_sig():
        return
    # Slides that zoom around a page have no corner that stays empty.
    fits = [c for c in (had if around is None else to_render) if c.get("backdrop") and not ((c.get("props") or {}).get("speech") or {}).get("focus")]
    if around is None:
        for c in fits:
            c["tag"] = corner(c)
        return
    fits = [c for c in fits if all(_middle(c) < a - AWAY or _middle(c) > b + AWAY for a, b in around)]
    taken = [_middle(c) for c in everything if c.get("tag") and id(c) not in now]
    checks = MOST * 4
    while len(taken) < MOST and checks:
        fits = [c for c in fits if all(abs(_middle(c) - t) >= APART for t in taken)]
        if not fits:
            return
        busy = taken + [t for span in around for t in span]
        best = min(fits, key=lambda c: (_rank(c), -min([abs(_middle(c) - t) for t in busy] or [0]), _middle(c)))
        fits.remove(best)
        checks -= 1
        at = corner(best)
        if at:
            best["tag"] = at
            taken.append(_middle(best))


def dress(cue: dict, inputs: dict) -> dict:
    """Add the background, and his tag on the slides picked for it, to what the engine draws."""
    if not cue.get("backdrop"):
        return inputs
    back = {"kind": str(cue["backdrop"]).split(":")[0]}
    if cue.get("tag") and _face_sig():
        back["tag"] = {"at": cue["tag"], "face": _face(_face_sig()), "handle": HANDLE}
    return {**inputs, "backdrop": back}
