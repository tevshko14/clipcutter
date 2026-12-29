"""The subscribe page: on "subscribe and hit the bell" the video shrinks into its own YouTube page, and the mouse clicks
Subscribe, the bell and Like on the words.

The page never shows the video's title, because he only picks one after the edit. The videos beside it are the same every
time and live in ~/.clipcutter/motion_assets/subscribe_page (his thumbnails, so they are never part of the code).
"""
import json
import re
import shutil
from pathlib import Path
from typing import Optional

import cc_must_have as must
import cc_title_reel as reel
from cc_config import APP_DIR

PAGE_DIR = APP_DIR / "motion_assets" / "subscribe_page"  # videos.json, its thumbnails, face.png, sample.mp4
KIND = "subscribe_page"
FPS = 30
LEAD = 4.4  # from the start of the zoom out to the click on Subscribe
MIN_LEAD = 2.6  # any later start and the click waits for the zoom
CLOSE = 1.5  # from the click on the bell until the page has closed, when there's no time for Like
EARLY = 1.0  # the most the clicks may run ahead of his words. A little early beats no page at all
NEVER = 99.0  # a like_at past the end: the page closes without that click
_WORD = re.compile(r"[^a-z']")


def _videos() -> list[dict]:
    try:
        rows = json.loads((PAGE_DIR / "videos.json").read_text())
        return [r for r in rows if (PAGE_DIR / str(r.get("image") or "?")).is_file()]
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def ready() -> bool:
    return all((PAGE_DIR / n).is_file() for n in ("sample.mp4", "face.png")) and len(_videos()) >= 5


def wanted(cfg: dict) -> bool:
    return cfg.get("subscribe_page") is not False and ready()


def find(units: Optional[list]) -> Optional[dict]:
    """When he asks: the last "subscribe" before the first "bell" that follows it closely. Kept words only."""
    words = [(_WORD.sub("", str(w.get("word") or "").lower()), float(w["start"]), u)
             for u in units or [] if u.get("keep") for w in u.get("words") or [] if w.get("start") is not None]
    for i, (w, at, _u) in enumerate(words):
        if w in ("bell", "bells"):
            for word, start, unit in reversed(words[max(0, i - 25):i]):
                if word.startswith("subscrib") and not word.startswith("subscriber") and 0 < at - start < 8:
                    return {"sub_sec": round(start, 3), "bell_sec": round(at, 3), "unit": unit}
    return None


def find_any(units: list, placements: list) -> Optional[dict]:
    """Every video has the page, also when he words it differently or never asks: then it plays early in the story."""
    if not must.is_video(units):
        return None
    words = [(_WORD.sub("", str(w.get("word") or "").lower()), float(w["start"]), u)
             for u in units if u.get("keep") for w in u.get("words") or [] if w.get("start") is not None]
    for i, (w, at, u) in enumerate(words[:900]):  # the first five or six minutes
        if w == "subscribe":
            then = next((s for x, s, _ in words[i + 1:i + 25] if x.startswith(("notif", "alert")) and s - at < 8), None)
            again = then is not None and any(x == "subscribe" and s < then for x, s, _ in words[i + 1:i + 25])
            if not again:
                return {"sub_sec": round(at, 3), "bell_sec": round(max(then or 0.0, at + 0.7) if then else at + 1.2, 3), "unit": u}
    title = next(iter(must.rows(placements, must.TITLE)), None)
    split = float(title.get("split_sec") or title.get("start_sec") or 0.0) if title else 60.0
    at = must.later(units, split, LEAD + 0.6)
    unit = next((u for u in units if u.get("keep") and at is not None and float(u["start"]) <= at <= float(u["end"])), None)
    return {"sub_sec": round(at, 3), "bell_sec": round(at + 1.2, 3), "unit": unit, "guessed": True} if unit else None


def apply(visuals: Optional[dict], units: Optional[list], cfg: dict) -> dict:
    """Keep the page's place in a video up to date with its cut. Safe to repeat; hiding it in one video sticks."""
    visuals = visuals if isinstance(visuals, dict) else {}
    rows = visuals.setdefault("placements", [])
    old = next((p for p in rows if p.get("kind") == KIND), None)
    spot = (find(units) or find_any(units or [], rows)) if wanted(cfg) else None
    rows[:] = [p for p in rows if p.get("kind") != KIND]
    if spot:
        start, u = round(reel.back(units, spot["sub_sec"], LEAD), 3), spot["unit"]
        end = round(spot["bell_sec"] + 2.7, 3)
        rows.append({
            "id": KIND, "kind": KIND, "enabled": bool(old.get("enabled", True)) if old else True,
            "file_path": str(PAGE_DIR / "sample.mp4"), "filename": "Subscribe page", "media_type": "video", "width": 1920, "height": 1080,
            "fps_num": FPS, "fps_den": 1, "has_audio": False, "start_uid": u.get("uid"), "end_uid": u.get("uid"),
            "start_sec": start, "end_sec": end, "duration_sec": round(end - start, 2), "native_duration_sec": round(end - start, 2),
            "sub_sec": spot["sub_sec"], "bell_sec": spot["bell_sec"], "cue_text": "", "matched_text": str(u.get("text") or "")[:110],
            "note": "This video shrinks into its YouTube page, and the mouse clicks Subscribe, the bell and Like. It's made when you export."
            + (" You never ask to subscribe here, so its place is a best guess." if spot.get("guessed") else ""),
            "tickers": [], "suggested_swaps": [], **({"guessed": True} if spot.get("guessed") else {}),
        })
        rows.sort(key=lambda p: (0 if p.get("start_uid") is not None else 1, p.get("start_sec") or 0))
    elif old and not old.get("enabled", True):
        rows.append(old)  # remember that he hid it, also while the line is cut
    return visuals


def plan(clips: list[tuple[int, int, int]], runs: list[tuple[int, int]], fps: float, sub_sec: float, bell_sec: float) -> dict:
    """Where the page goes in the finished timeline, and which pictures of the recording it shows.

    `clips` are (first frame, end frame, place in the timeline); `runs` are the stretches with no pause in them.
    Returns {"error"} when it doesn't fit, else start, frames, count, spans [(second, pictures)], sub_at, bell_at, like_at, length.
    """
    def place(sec: float) -> Optional[float]:
        f = sec * fps
        return next((off + f - a for a, b, off in clips if a <= f < b), None)

    sub, bell = place(sub_sec), place(bell_sec)
    spot = _lay(clips, runs, fps, sub, bell) if sub is not None else {"error": "the sentence it follows isn't in the cut"}
    if "error" in spot:  # every video has it, so it plays in the next stretch that is long enough
        for a, b in runs:
            at = max(a, sub or 0) + LEAD * fps
            if b - at >= (0.7 + CLOSE + 0.1) * fps:
                return {**_lay(clips, runs, fps, at, at + 1.2 * fps), "moved": spot["error"]}
    return spot


def _lay(clips: list, runs: list, fps: float, sub: float, bell: Optional[float]) -> dict:
    """The page with its click on Subscribe on frame `sub` of the timeline."""
    first, last = next((r for r in runs if r[0] <= sub < r[1]), (0, 0))
    start = max(first, round(sub - LEAD * fps))
    sub_at = max(MIN_LEAD, (sub - start) / fps + 0.05)
    bell_at = max(sub_at + 0.7, (bell - start) / fps + 0.05 if bell is not None and sub < bell < last else sub_at + 1.2)
    like_at = bell_at + 0.95
    count = round((like_at + 1.85) * FPS)
    frames = round(count * fps / FPS)
    if start + frames > last:  # a pause or the end comes first: close a little sooner
        frames = last - start
        count = int(frames * FPS / fps)
        room = count / FPS
        if room < like_at + 1.35:  # he retook the next line, so there's a gap right after this one: no Like, and a quicker bell
            early = max(0.0, sub_at + 0.7 + CLOSE - room)
            if early > EARLY or sub_at - early < MIN_LEAD - 1e-6:
                return {"error": "there isn't enough room after the sentence"}
            sub_at, bell_at, like_at = sub_at - early, min(bell_at, room - CLOSE), NEVER
    spans: list[list] = []
    for i in range(count):
        t = start + int(i * fps / FPS + 1e-6)
        a, _b, off = next(c for c in clips if c[2] <= t < c[2] + c[1] - c[0])
        if spans and spans[-1][2] == off:
            spans[-1][1] += 1
        else:
            spans.append([(a + t - off) / fps, 1, off])
    return {"start": start, "frames": frames, "count": count, "spans": [(s, n) for s, n, _ in spans], "length": count / FPS,
            "sub_at": round(sub_at, 3), "bell_at": round(bell_at, 3), "like_at": round(like_at, 3)}


def make_room(items: list[dict], start: int, end: int, fps: float, runs: list[tuple[int, int]]) -> list[dict]:
    """Graphics that would play over the page end before it or wait until it closes. Returns the ones with no room left.

    A graphic that waits is marked "waits": its place in the recording has to be looked up again.
    """
    out, least = [], round(1.5 * fps)
    items.sort(key=lambda x: x["tl_pos"])
    for n, it in enumerate(list(items)):
        a, b = it["tl_pos"], it["tl_pos"] + it["dur_f"]
        if b <= start or a >= end:
            continue
        if a < start:
            it["dur_f"] = start - 2 - a
        else:
            later = next((x["tl_pos"] for x in items if x["tl_pos"] > a and x["tl_pos"] >= end), None)
            stop = min(next((r[1] for r in runs if r[0] <= end < r[1]), end), later - 2 if later is not None else 1 << 60)
            it.update(tl_pos=end + 1, waits=True)
            it["dur_f"] = min(max(b - end - 1, min(b - a, round(3 * fps))), stop - end - 1)
        if it["dur_f"] < least:
            items.remove(it)
            out.append(it)
    return out


def make(source: str, spot: dict, cfg: dict, out_dir: Path) -> str:
    """Make the page for this exact spot. Reuses an earlier one. Raises reel.TitleFailed when it can't."""
    videos = _videos()
    if not ready():
        raise reel.TitleFailed("its thumbnails are missing")
    shown = reel.on_picture(source, spot["spans"])
    lines = [s.strip() for s in str(cfg.get("subscribe_about") or "").splitlines() if s.strip()]
    props = {
        "durationSec": spot["length"], "subAt": spot["sub_at"], "bellAt": spot["bell_at"], "likeAt": spot["like_at"], "channel": "Tevis",
        "subscribers": f"{str(cfg.get('subscribe_count') or '').strip()} subscribers".strip(), "headline": lines[0] if lines else "",
        "description": "\n".join(lines[1:]), "videos": videos,
    }
    files = [PAGE_DIR / "face.png", *(PAGE_DIR / v["image"] for v in videos)]

    def fill(stage: Path, tag: str) -> dict:
        n = 0
        for sec, count in shown:
            reel.pictures(Path(source), stage / "now", sec, 1920, count, first=n + 1)
            n += count
        for i, f in enumerate(files):
            shutil.copy2(f, stage / f"{i}{f.suffix}")
        return {**props, "now": f"{tag}/now", "face": f"{tag}/0{files[0].suffix}",
                "videos": [{**v, "image": f"{tag}/{i}{files[i].suffix}"} for i, v in enumerate(videos, 1)]}

    return reel.render("SubscribePage", "titlecard_subscribe_page", source, (shown, props, [(f.name, f.stat().st_size) for f in files]),
                       spot["length"], out_dir, fill)
