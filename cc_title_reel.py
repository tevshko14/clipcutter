"""The film reel title: the video being edited pulls back into a reel of earlier clips, then the channel card lands on it.

Only the middle picture changes from video to video. The ten clips around it are fixed and live in
~/.clipcutter/motion_assets/title_reel (they're his footage, so they are never part of the code).
"""
import hashlib
import logging
import os
import shutil
import threading
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

import cc_must_have as must
from cc_config import APP_DIR

log = logging.getLogger("clipcutter")

REEL_DIR = APP_DIR / "motion_assets" / "title_reel"
SIDES = {"left": ["left1", "left2", "left3", "left4"], "right": ["right1", "right2", "right3", "right4"], "middle": ["middle1", "middle2"]}
SAMPLE = REEL_DIR / "sample.mp4"  # stands in on the review screen, where the real one isn't made yet
LENGTH = 7.4
OVER = 0.8  # how much of it plays over the end of the hook, with the voice going on under it
BEAT = 0.1  # dark pause before the video goes on
FPS = 30
_KEEP = ("start_sec", "file_path", "filename", "media_type", "width", "height", "duration_sec", "end_sec", "gap_sec", "lead_in_sec",
         "native_duration_sec", "fps_num", "fps_den", "has_audio", "note")


class TitleFailed(RuntimeError):
    """The film reel title couldn't be made, so the export uses the ordinary title card."""


def ready() -> bool:
    return SAMPLE.is_file() and (REEL_DIR / "face.png").is_file() and all((REEL_DIR / f"{n}.mp4").is_file() for s in SIDES.values() for n in s)


def wanted(cfg: dict) -> bool:
    return (cfg.get("title_style") or "reel") == "reel" and ready()


def card_cfg(cfg: dict) -> dict:
    """The title settings used to find its place in a video."""
    path = (cfg.get("title_card_path") or "").strip()
    if wanted(cfg) and not os.path.isfile(os.path.expanduser(path)):
        path = str(SAMPLE)
    return {
        "path": path,
        "duration_sec": float(cfg.get("title_card_duration") or 3.0),
        "gap_sec": float(cfg.get("title_card_gap_sec") if cfg.get("title_card_gap_sec") is not None else 1.5),
        "phrases": (cfg.get("title_card_phrases") or "").strip(),
    }


def back(units: list, sec: float, by: float) -> float:
    """The second of the recording that plays `by` seconds before `sec` in the cut."""
    for u in sorted((u for u in units if u.get("keep") and float(u["start"]) < sec), key=lambda u: -float(u["start"])):
        a, b = float(u["start"]), min(sec, float(u["end"]))
        if b - a >= by:
            return b - by
        by, sec = by - max(0.0, b - a), a
    return sec


def apply(visuals: Optional[dict], cfg: dict, units: Optional[list] = None) -> dict:
    """Give a video's title the style chosen in Settings. Safe to repeat; a title swapped for a file of their own is left alone."""
    visuals = visuals if isinstance(visuals, dict) else {}
    if must.is_video(units) and not must.rows(visuals.get("placements"), must.TITLE):
        _add(visuals, cfg, units)
    for p in visuals.get("placements") or []:
        if p.get("kind") != "title_card":
            continue
        if wanted(cfg) and not p.get("own_title"):
            _use(p, units)
        elif p.get("reel"):
            plain(p)
    return visuals


def _add(visuals: dict, cfg: dict, units: list) -> None:
    """A video without a title gets one: made before titles were set up, or the row was lost."""
    import cc_visuals as vis

    card = card_cfg(cfg)
    if card["path"] and os.path.isfile(os.path.expanduser(card["path"])):
        end = max(float(u["end"]) for u in units)
        visuals["placements"] = vis.align_visuals_to_roughcut(None, units, end, title_card_cfg=card)["placements"] + list(visuals.get("placements") or [])


def _use(p: dict, units: Optional[list]) -> None:
    if not p.get("reel"):
        p["plain"] = {k: p[k] for k in _KEEP if k in p}
        p["reel"] = True
        if p.pop("no_other_title", None):
            p["enabled"] = True
    own = p["plain"]
    own.setdefault("start_sec", float(p.get("start_sec") or 0.0))  # rows from before the title moved over the hook
    split = float(p["split_sec"] if p.get("split_sec") is not None else own["start_sec"] + float(own.get("lead_in_sec") or 0.9))
    lead = min(split, LENGTH * OVER)
    start = back(units, split, lead) if units else split - lead
    p.update({
        "file_path": str(SAMPLE), "filename": "Film reel title", "media_type": "video", "width": 1920, "height": 1080,
        "start_sec": round(start, 3), "duration_sec": LENGTH, "native_duration_sec": LENGTH, "fps_num": FPS, "fps_den": 1, "has_audio": False,
        "lead_in_sec": round(lead, 3), "gap_sec": round(LENGTH - lead + BEAT, 2),
        # The rest plays in the pause, so only the words under it are taken
        "end_sec": round(split + BEAT, 3),
        "note": "This video zooms out into your film reel while you finish the sentence. It's made when you export."
        + (" You never say your line here, so its place is a best guess." if p.get("guessed") else ""),
    })


def plain(p: dict) -> None:
    """Back to the ordinary title card."""
    own = {"start_sec": p.get("start_sec"), **(p.pop("plain", None) or {})}
    for k in _KEEP:
        p.pop(k, None)
    p.update(own)
    p.pop("reel", None)
    if p.get("file_path") == str(SAMPLE):  # he never had another title
        p.update(enabled=False, no_other_title=True)


def on_picture(source: str, shown: list[tuple[float, int]]) -> list[tuple[float, int]]:
    """`shown` in the recording's own clock. DaVinci counts from the first picture, which some recordings start a frame late."""
    import cc_color

    late = cc_color._picture_start(Path(source))[0]
    return [(s + late, n) for s, n in shown] if late > 0.001 else shown


def pictures(src: Path, folder: Path, at: float, width: int, count: int, first: int = 1) -> None:
    """Numbered pictures at 30 a second, from number `first`. If the recording ends first, its last picture stays."""
    folder.mkdir(parents=True, exist_ok=True)
    vf = f"fps={FPS},tpad=stop_mode=clone:stop={count},scale={width}:-2:in_color_matrix=bt709:out_color_matrix=bt601:out_range=pc,format=yuvj420p"
    r = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{max(0.0, at - 0.002):.4f}",  # a hair early, or rounding can skip the first picture
         "-t", f"{count / FPS + 0.5:.3f}", "-i", str(src),
         "-an", "-vf", vf, "-frames:v", str(count), "-start_number", str(first), "-q:v", "2", str(folder / "%d.jpg")],
        capture_output=True, text=True, timeout=120,
    )
    if r.returncode != 0 or not (folder / f"{first + count - 1}.jpg").is_file():
        raise TitleFailed(f"Couldn't read {src.name}: {(r.stderr or 'no picture there').strip()[-160:]}")


def spans(clips: list[tuple[int, int, int]], start: int, fps: float) -> list[tuple[float, int]]:
    """Which pictures of the recording the title shows when it starts on frame `start` of the timeline: [(second, pictures)].

    `clips` are (first frame, end frame, place in the timeline), in order. The title follows their cuts, so the picture stays with
    the voice under it; once the last one ends, its recording just plays on.
    """
    out: list[list] = []
    for i in range(round(LENGTH * FPS)):
        t = start + int(i * fps / FPS + 1e-6)
        a, _b, off = next((c for c in clips if c[2] <= t < c[2] + c[1] - c[0]), clips[-1])
        if out and out[-1][2] == off:
            out[-1][1] += 1
        else:
            out.append([(a + t - off) / fps, 1, off])
    return [(s, n) for s, n, _ in out]


def make(source: str, shown: list[tuple[float, int]], out_dir: Path) -> str:
    """Make the title with those pictures of `source` (from `spans`) in the middle. Reuses an earlier one. Returns its path."""
    if not ready():
        raise TitleFailed("The film reel clips are missing")
    count, shown = round(LENGTH * FPS), on_picture(source, shown)

    def middle(folder: Path) -> None:
        n = 0
        for sec, some in shown:
            pictures(Path(source), folder, sec, 1920, some, first=n + 1)
            n += some

    def fill(stage: Path, tag: str) -> dict:
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(middle, stage / "now")]
            jobs += [pool.submit(pictures, REEL_DIR / f"{n}.mp4", stage / n, 0.0, 800, count) for s in SIDES.values() for n in s]
            for j in jobs:
                j.result()
        shutil.copy2(REEL_DIR / "face.png", stage / "face.png")
        return {"now": f"{tag}/now", "face": f"{tag}/face.png", "durationSec": LENGTH, **{k: [f"{tag}/{n}" for n in s] for k, s in SIDES.items()}}

    clips = sorted((f.name, f.stat().st_size) for f in REEL_DIR.iterdir() if f.is_file())
    return render("ReelTitle", "titlecard_film_reel", source, ([(round(s, 3), n) for s, n in shown], clips), LENGTH, out_dir, fill)


_RENDERING = threading.Lock()


def render(*args) -> str:
    """`_render`, one at a time: two exports of the same video once wrote to the same file and one lost its subscribe page."""
    with _RENDERING:
        return _render(*args)


def _render(composition: str, name: str, source: str, made_from: tuple, length: float, out_dir: Path, fill: Callable[[Path, str], dict]) -> str:
    """Render one of the channel's own graphics over `source`, or reuse it when nothing it was made from changed.

    `fill(folder, tag)` puts its pictures in the folder and returns its props. "titlecard" in the name keeps it out of the lessons
    from finished edits.
    """
    import cc_motion as mot
    from cc_short_video import _get_cached_short_remotion_bundle, _short_remotion_src_fingerprint

    engine_dir = mot.find_motion_engine_dir()
    if not engine_dir:
        raise TitleFailed("The graphics engine is missing")
    st = os.stat(source)
    key = hashlib.sha1(repr((source, st.st_size, int(st.st_mtime), made_from, _short_remotion_src_fingerprint(engine_dir))).encode()).hexdigest()[:12]
    out = Path(out_dir) / f"{name}_{key}.mp4"
    if out.is_file() and mot._probe_video_duration_sec(str(out)) > length - 0.2:
        return str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    base_cmd, env = mot._build_remotion_runtime(engine_dir)
    bundle = _get_cached_short_remotion_bundle(engine_dir, base_cmd, env)
    public = bundle / "public"
    root = public if public.is_dir() else bundle
    tag = f"stage/title_{uuid.uuid4().hex[:8]}"
    stage, tmp = root / tag, out.with_name(out.stem + ".rendering.mp4")
    worker = None
    try:
        props = fill(stage, tag)
        concurrency = mot._optimal_remotion_concurrency()
        cmd = mot._build_node_batch_cmd(engine_dir, base_cmd, str(bundle), concurrency)
        worker = mot._PersistentRemotionWorker(cmd, cwd=engine_dir, env=env) if cmd else None
        if worker is None or not worker.start():
            raise TitleFailed("The graphics engine didn't start")
        status, detail = worker.render_clip({
            "id": "title", "compositionId": composition, "outputLocation": str(tmp), "inputProps": props,
            "isOverlay": False, "concurrency": concurrency, "colorSpace": "bt709",  # so its picture matches the video under it
        }, timeout=240.0)
        if status != "ok" or mot._probe_video_duration_sec(str(tmp)) < length - 0.2:
            raise TitleFailed(detail or "It came out too short")
        os.replace(tmp, out)
        return str(out)
    except (OSError, subprocess.SubprocessError) as e:
        raise TitleFailed(str(e)[:200]) from e
    finally:
        if worker is not None:
            worker.close()
        shutil.rmtree(stage, ignore_errors=True)
        tmp.unlink(missing_ok=True)
