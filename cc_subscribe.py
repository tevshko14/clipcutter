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

import cc_title_reel as reel
from cc_config import APP_DIR

PAGE_DIR = APP_DIR / "motion_assets" / "subscribe_page"  # videos.json, its thumbnails, face.png, sample.mp4
KIND = "subscribe_page"
FPS = 30
LEAD = 4.4  # from the start of the zoom out to the click on Subscribe
MIN_LEAD = 2.6  # any later start and the click waits for the zoom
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


def _back(units: list, sec: float, by: float) -> float:
    """The second of the recording that plays `by` seconds before `sec` in the cut."""
    for u in sorted((u for u in units if u.get("keep") and float(u["start"]) < sec), key=lambda u: -float(u["start"])):
        a, b = float(u["start"]), min(sec, float(u["end"]))
        if b - a >= by:
            return b - by
        by, sec = by - max(0.0, b - a), a
    return sec


def apply(visuals: Optional[dict], units: Optional[list], cfg: dict) -> dict:
    """Keep the page's place in a video up to date with its cut. Safe to repeat; hiding it in one video sticks."""
    visuals = visuals if isinstance(visuals, dict) else {}
    rows = visuals.setdefault("placements", [])
    old = next((p for p in rows if p.get("kind") == KIND), None)
    spot = find(units) if wanted(cfg) else None
    rows[:] = [p for p in rows if p.get("kind") != KIND]
    if spot:
        start, u = round(_back(units, spot["sub_sec"], LEAD), 3), spot["unit"]
        end = round(spot["bell_sec"] + 2.7, 3)
        rows.append({
            "id": KIND, "kind": KIND, "enabled": bool(old.get("enabled", True)) if old else True,
            "file_path": str(PAGE_DIR / "sample.mp4"), "filename": "Subscribe page", "media_type": "video", "width": 1920, "height": 1080,
            "fps_num": FPS, "fps_den": 1, "has_audio": False, "start_uid": u.get("uid"), "end_uid": u.get("uid"),
            "start_sec": start, "end_sec": end, "duration_sec": round(end - start, 2), "native_duration_sec": round(end - start, 2),
            "sub_sec": spot["sub_sec"], "bell_sec": spot["bell_sec"], "cue_text": "", "matched_text": str(u.get("text") or "")[:110],
            "note": "This video shrinks into its YouTube page, and the mouse clicks Subscribe, the bell and Like. It's made when you export.",
            "tickers": [], "suggested_swaps": [],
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
    if sub is None:
        return {"error": "the sentence it follows isn't in the cut"}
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
        if count / FPS < like_at + 1.35:
            return {"error": "there isn't enough room after the sentence"}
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
    lines = [s.strip() for s in str(cfg.get("subscribe_about") or "").splitlines() if s.strip()]
    props = {
        "durationSec": spot["length"], "subAt": spot["sub_at"], "bellAt": spot["bell_at"], "likeAt": spot["like_at"], "channel": "Tevis",
        "subscribers": f"{str(cfg.get('subscribe_count') or '').strip()} subscribers".strip(), "headline": lines[0] if lines else "",
        "description": "\n".join(lines[1:]), "videos": videos,
    }
    files = [PAGE_DIR / "face.png", *(PAGE_DIR / v["image"] for v in videos)]

    def fill(stage: Path, tag: str) -> dict:
        n = 0
        for sec, count in spot["spans"]:
            reel.pictures(Path(source), stage / "now", sec, 1920, count, first=n + 1)
            n += count
        for i, f in enumerate(files):
            shutil.copy2(f, stage / f"{i}{f.suffix}")
        return {**props, "now": f"{tag}/now", "face": f"{tag}/0{files[0].suffix}",
                "videos": [{**v, "image": f"{tag}/{i}{files[i].suffix}"} for i, v in enumerate(videos, 1)]}

    return reel.render("SubscribePage", "titlecard_subscribe_page", source, (spot["spans"], props, [(f.name, f.stat().st_size) for f in files]),
                       spot["length"], out_dir, fill)
