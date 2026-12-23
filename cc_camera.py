"""Keeps the host in the picture when a livestream changes its layout.

A stream switches between the host alone, two cameras side by side, and small cameras beside a shared screen. Cutting the
same part of the frame all the way through then shows the shared screen, or the guest, instead of him. `plan` finds his
camera box in every shot and `follow` writes a video of only that box. Local, no AI.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import uuid
from pathlib import Path
from typing import Any, Optional

import numpy as np

import cc_face
from cc_log import log

VERSION = 1
# Where his streaming tool puts the cameras, as shares of the frame.
USUAL = (
    (0, 0, 0.4985, 1), (0.5015, 0, 0.4985, 1),                                      # side by side
    (0.0205, 0.268, 0.4625, 0.4625), (0.5132, 0.268, 0.4625, 0.4625),                # side by side with a border
    (0.0052, 0.0037, 0.2859, 0.4926), (0.0052, 0.5019, 0.2859, 0.4926),              # above each other beside a shared screen
    (0.0055, 0.261, 0.175, 0.232), (0.0055, 0.5045, 0.175, 0.232),                   # the same, smaller
    (0.0045, 0.0045, 0.285, 0.991),                                                 # alone beside a shared screen
)
SLIDE = 9            # a shot this many frames or shorter is a layout on the move
NEW_SHOT = 0.12     # share of the picture that changes at once when a layout switches or a cut lands
TALL = 0.75          # a box narrower than this is shown whole, with room beside it: filling the width would cut his head off
Box = tuple[int, int, int, int]  # x, y, w, h


def _shots(path: str) -> tuple[list[tuple[int, int]], int]:
    """Runs of frames without a hard cut, and how many frames there are."""
    res = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-vf", "scale=128:72,format=gray", "-fps_mode", "passthrough", "-f", "rawvideo", "-"],
                         capture_output=True, timeout=900)
    small = np.frombuffer(res.stdout, np.uint8)
    small = small[:len(small) // 9216 * 9216].reshape(-1, 72, 128)
    n = len(small)
    if n < 2:
        return [(0, n)] if n else [], n
    jump = np.array([(np.abs(a.astype(np.int16) - b) > 25).mean() for a, b in zip(small, small[1:])])
    edges = [0, *(int(i) + 1 for i in np.where(jump > NEW_SHOT)[0]), n]
    return [(a, b) for a, b in zip(edges, edges[1:]) if b > a], n


def _faces(rgb: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Faces of any size, in pixels. The detector misses small ones in a whole frame, so parts are looked at as well."""
    import cv2

    h, w = rgb.shape[:2]
    found: list[tuple[float, tuple[float, float, float, float]]] = []
    spots = [(0, 0, w, h)] + [(int(w * a), int(h * b), w // 3, h // 2) for a in (0, 1 / 6, 1 / 3, 1 / 2, 2 / 3) for b in (0, 0.25, 0.5)]
    for x, y, cw, ch in spots:
        part = rgb[y:y + ch, x:x + cw]
        if cw > 640:
            part = cv2.resize(part, (640, int(640 * ch / cw)), interpolation=cv2.INTER_AREA)
        for f in cc_face.detect_faces_in_rgb(part):
            box = (x + f["x"] * cw, y + f["y"] * ch, f["w"] * cw, f["h"] * ch)
            if box[3] >= h * 0.05 and f["score"] >= 0.55:
                found.append((f["score"], box))
    kept: list[tuple[float, float, float, float]] = []
    for _, b in sorted(found, key=lambda s: -s[0]):
        cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
        if all(abs(cx - k[0] - k[2] / 2) > (b[2] + k[2]) * 0.4 or abs(cy - k[1] - k[3] / 2) > (b[3] + k[3]) * 0.4 for k in kept):
            kept.append(b)
    return kept


def _steps(frames: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Where brightness jumps in every frame, across and down. Pixels three apart: a border is soft after compression."""
    import cv2

    grey = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).astype(np.int16) for f in frames]
    return np.min([np.abs(g[:, 3:] - g[:, :-3]) for g in grey], axis=0), np.min([np.abs(g[3:, :] - g[:-3, :]) for g in grey], axis=0)


def _framed(steps: tuple[np.ndarray, np.ndarray], box: Box, w: int, h: int) -> float:
    """How much of a box's outline is really there, 0 to 1. Sides on the edge of the frame don't count."""
    across, down = steps
    x, y, bw, bh = box
    sides = []
    for at, size, lines in ((x, w, across[y + bh // 10:y + bh * 7 // 10] > 7), (x + bw, w, across[y + bh // 10:y + bh * 7 // 10] > 7)):
        if size * 0.012 < at < size * 0.988:
            sides.append(max((float(lines[:, i].mean()) for i in range(at - 9, min(at + 9, lines.shape[1]))), default=0.0))
    for at, size, lines in ((y, h, down[:, x + bw // 10:x + bw * 9 // 10] > 7), (y + bh, h, down[:, x + bw // 10:x + bw * 9 // 10] > 7)):
        if size * 0.012 < at < size * 0.988:
            sides.append(max((float(lines[i].mean()) for i in range(at - 9, min(at + 9, lines.shape[0]))), default=0.0))
    return float(np.mean(sides)) if sides else 0.0


def _box_around(steps: tuple[np.ndarray, np.ndarray], face: tuple[float, float, float, float], w: int, h: int) -> Box:
    """The camera box a face sits in: the nearest straight line on each side that is there in every frame."""
    across, down = steps
    x, y, fw, fh = face

    def line(strength: np.ndarray, near: float, away: int, size: int, need: float) -> int:
        """First line from `near` going out in direction `away`; the edge of the frame when there is none."""
        at = int(near)
        while 4 < at < size - 4:
            if at < len(strength) and strength[at] >= need:
                step = at
                while 0 <= step + away < len(strength) and strength[step + away] >= need:
                    step += away
                return (at if away > 0 else at + 3)
            at += away
        return size if away > 0 else 0

    rows = slice(max(0, int(y - fh * 0.9)), min(h, int(y + fh * 1.25)))
    straight = (across[rows] > 7).mean(0)
    left = line(straight, x - fw * 0.25, -1, w, 0.9)
    right = line(straight, x + fw * 1.25, 1, w, 0.9)
    cols = slice(left + (right - left) // 10, right - (right - left) // 10)
    flat = (down[:, cols] > 7).mean(1)
    top = line(flat, y - fh * 0.35, -1, h, 0.9)
    bottom = line(flat, y + fh * 1.3, 1, h, 0.9)
    return left, top, right - left, bottom - top


def _holds(box: Box, at: tuple[float, float]) -> bool:
    return box[0] <= at[0] <= box[0] + box[2] and box[1] <= at[1] <= box[1] + box[3]


def _usual(w: int, h: int) -> list[Box]:
    return [(int(a * w), int(b * h), int(c * w), int(d * h)) for a, b, c, d in USUAL]


def _tidy(box: Box, at: tuple[float, float], others: list[tuple[float, float]], w: int, h: int, steps: tuple[np.ndarray, np.ndarray], face_w: float) -> Box:
    """`box` as measured, corrected where a comment banner cut it short or a dark border hid the next camera."""
    x, y, bw, bh = box
    if any(_holds(box, o) for o in others):  # two people never share a camera
        alone = [u for u in _usual(w, h) if _holds(u, at) and not any(_holds(u, o) for o in others)]
        return max(alone, key=lambda u: _framed(steps, u, w, h)) if alone else box
    if bw >= w * 0.9 and bh >= h * 0.85:
        return _usual(w, h)[-1] if face_w > w * 0.1 and at[0] + face_w / 2 < w * 0.3 else (0, 0, w, h)

    def overlap(u: Box) -> float:
        inside = max(0, min(x + bw, u[0] + u[2]) - max(x, u[0])) * max(0, min(y + bh, u[1] + u[3]) - max(y, u[1]))
        return inside / (bw * bh + u[2] * u[3] - inside)

    near = max((u for u in _usual(w, h) if _holds(u, at)), key=overlap, default=box)
    near = near if overlap(near) > 0.55 else box
    # A smaller camera whose outline is plainly there, inside a box that isn't.
    real = max((u for u in _usual(w, h) if _holds(u, at)), key=lambda u: _framed(steps, u, w, h), default=near)
    return real if _framed(steps, real, w, h) > max(0.5, _framed(steps, near, w, h) + 0.25) else near


def _looks(frame: np.ndarray, box: Box) -> np.ndarray:
    """What a camera box looks like, coarse enough to survive him moving: his room and clothes."""
    import cv2

    x, y, w, h = middle(box)
    return cv2.resize(frame[y:y + h, x:x + w], (8, 9), interpolation=cv2.INTER_AREA).astype(np.float32)


def middle(box: Box) -> Box:
    """The upright 8:9 middle of a camera box, which is the part every layout shows."""
    x, y, w, h = box
    if w < h * TALL:
        return x, y, w - w % 2, h - h % 2
    if w * 9 >= h * 8:
        cw, ch = int(h * 8 / 9), h
    else:
        cw, ch = w, int(w * 9 / 8)
    cw, ch = cw - cw % 2, ch - ch % 2
    return x + (w - cw) // 2, y + h - ch if ch < h else y, cw, ch


def plan(path: str | Path, focus: str = "auto", only_him: bool = False) -> Optional[dict[str, Any]]:
    """His camera box per shot: {"size", "frames", "shots": [{"from", "to", "box"}]}. A box is None where he isn't on screen.

    None when there is nothing to follow: one camera fills the frame all the way through, or nobody was found.
    `focus` is the half he sits in when two cameras share the screen. On "auto" that is the right one, where he always sits,
    unless he is the only one talking (`only_him`) and it is clearly the left one's mouth that moves.
    """
    import cv2

    path = str(path)
    shots, total = _shots(path)
    cap = cv2.VideoCapture(path)
    seen: list[dict[str, Any]] = []
    try:
        for a, b in shots:
            n = min(6, max(1, (b - a) // 8))
            frames, pairs = [], []
            for at in np.linspace(a + (b - a) * 0.08, a + (b - a - 1) * 0.92, n).astype(int):
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(at))
                ok, one = cap.read()
                ok2, two = cap.read() if ok and at + 1 < b else (False, None)
                if ok:
                    frames.append(cv2.cvtColor(one, cv2.COLOR_BGR2RGB))
                    pairs.append(cv2.cvtColor(two, cv2.COLOR_BGR2RGB) if ok2 else None)
            if not frames:
                continue
            people: list[dict[str, Any]] = []
            h, w = frames[0].shape[:2]
            steps = _steps(frames)
            all_faces = [_faces(f) for f in frames]

            def stays(at: tuple[float, float], size: float) -> bool:
                """Someone who is there most of the time, not a poster taken for a face once."""
                return 2 * sum(any(abs(g[0] + g[2] / 2 - at[0]) < size and abs(g[1] + g[3] / 2 - at[1]) < size for g in fs) for fs in all_faces) > len(all_faces)

            for i, f in enumerate(frames):
                faces = all_faces[i]
                spots = [(face[0] + face[2] / 2, face[1] + face[3] / 2) for face in faces]
                for face, (cx, cy) in zip(faces, spots):
                    same = next((p for p in people if _holds(p["box"], (cx, cy))), None)
                    if same is None:
                        others = [o for o, g in zip(spots, faces) if g is not face and g[3] > f.shape[0] * 0.12 and abs(o[0] - cx) > f.shape[1] * 0.2 and stays(o, g[3])]
                        same = {"box": _tidy(_box_around(steps, face, w, h), (cx, cy), others, w, h, steps, face[2]), "hits": 0, "moves": [], "mouth": []}
                        people.append(same)
                    same["hits"] += 1
                    same.setdefault("at", (cx, cy))
                    x0, y0, x1, y1 = (int(v) for v in (face[0], face[1], face[0] + face[2], face[1] + face[3]))
                    if pairs[i] is not None:
                        still = np.abs(f[y0:y1, x0:x1].astype(np.int16) - pairs[i][y0:y1, x0:x1])
                        same["moves"].append(float(still.mean()) if still.size else 0.0)
                        spot = {"x": face[0] / w, "y": face[1] / h, "w": face[2] / w, "h": face[3] / h}
                        p, q = cc_face._extract_mouth_patch(f, spot), cc_face._extract_mouth_patch(pairs[i], spot)
                        if p is not None and q is not None:
                            same["mouth"].append(float(np.abs(p - q).mean()))
            # A picture of someone on the shared screen doesn't move; a camera always does, a little.
            live = [p for p in people if p["box"][2] >= w * 0.12 and p["box"][3] >= h * 0.12 and 0.45 <= p["box"][2] / p["box"][3] <= 2.1
                    and p["hits"] * 3 >= len(frames) and (not p["moves"] or max(p["moves"]) > 0.35)]
            for p in live:  # cameras above each other are the same size; a banner can hide where the lower one ends
                for q in live:
                    if q is not p and abs(p["box"][0] - q["box"][0]) < w * 0.02 and p["box"][2] < w * 0.4 and q["box"][3] < p["box"][3]:
                        p["box"] = _tidy((*p["box"][:3], q["box"][3]), p["at"], [], w, h, steps, 0)
            live.sort(key=lambda p: (p["box"][1] + p["box"][3] * 0.5 > h * 0.5 and p["box"][2] < w * 0.4, p["box"][0]))
            seen.append({"from": a, "to": b, "frame": frames[len(frames) // 2], "live": live, "size": (w, h)})
    finally:
        cap.release()
    if not any(s["live"] for s in seen):
        return None
    w, h = seen[0]["size"]

    steady_shots = [s for s in seen if s["to"] - s["from"] > SLIDE] or seen
    together = [s for s in steady_shots if len(s["live"]) == 2]
    if together:
        # Cameras keep their order: whoever is on the right side by side is the lower one beside a shared screen.
        last = {"left": 0, "right": 1}.get(cc_face.normalize_speaker_focus(focus))
        if last is None:
            talk = [float(np.median(m)) if (m := [v for s in together for v in s["live"][k]["mouth"]]) else 0.0 for k in (0, 1)]
            last = 0 if only_him and talk[0] > 2 * talk[1] else 1
        him = [_looks(s["frame"], s["live"][last]["box"]) for s in together]
        other = [_looks(s["frame"], s["live"][1 - last]["box"]) for s in together]
    else:
        last, him, other = 0, [_looks(s["frame"], s["live"][0]["box"]) for s in steady_shots if len(s["live"]) == 1], []
    if not him:
        return None

    def far(look: np.ndarray, known: list[np.ndarray]) -> float:
        return min((float(np.abs(look - k).mean()) for k in known), default=255.0)

    usual = _usual(w, h)
    sure = [s["live"][last]["box"] for s in together]
    for s in seen:
        if len(s["live"]) == 2 and together:
            s["box"] = s["live"][last]["box"]
            continue
        # A dark room beside a dark screen hides the border, so the box that shows the same room as elsewhere wins.
        found = []
        for p in s["live"]:
            fits = [b for b in [p["box"], *(sure + usual if together else [])] if _holds(b, p["at"])]
            for b in fits:
                look = _looks(s["frame"], b)
                d = far(look, him)
                if d < 38 and (not other or d < far(look, other)):  # further off is someone else, such as a photo on a web page
                    found.append((d + (4 if b is p["box"] else 0), b))  # a place cameras are known to be, unless it clearly isn't
        s["box"] = min(found, key=lambda t: t[0])[1] if found else None
    known: list[tuple[Box, np.ndarray]] = []
    for s in sorted((s for s in seen if s["box"]), key=lambda s: s["from"] - s["to"]):  # longest first: the best measured
        same = next((k for k, _ in known if all(abs(i - j) <= w * 0.015 for i, j in zip(k, s["box"]))), None)
        s["box"] = same or s["box"]
        if same is None:
            known.append((s["box"], _looks(s["frame"], s["box"])))
    for s in seen:  # a shot where he looks away or covers his face: the box is still where it was
        if not s["box"]:
            d, box = min(((float(np.abs(_looks(s["frame"], k) - look).mean()), k) for k, look in known), key=lambda t: t[0])
            s["box"] = box if d < 22 else None
    if all(s["box"] and s["box"][2] >= w * 0.9 and s["box"][3] >= h * 0.9 for s in seen):
        return None
    out: list[dict[str, Any]] = []
    for s in seen:
        if out and out[-1]["box"] == s["box"]:
            out[-1]["to"] = s["to"]
        else:
            out.append({"from": out[-1]["to"] if out else 0, "to": s["to"], "box": s["box"]})
    out[-1]["to"] = total
    # Some layouts slide into place over a few frames. His last steady picture stays up until the next one is there.
    steady: list[dict[str, Any]] = []
    waiting = 0
    for s in out:
        if s["to"] - s["from"] <= SLIDE:
            if steady:
                steady[-1]["hold"] = steady[-1].get("hold", 0) + s["to"] - s["from"]
            else:
                waiting += s["to"] - s["from"]
        elif steady and steady[-1]["box"] == s["box"] and not steady[-1].get("hold"):
            steady[-1]["to"] = s["to"]
        else:
            steady.append({**s, "from": s["from"] - waiting})
            waiting = 0
    out = steady or out
    return {"size": [w, h], "frames": total, "shots": out}


def follow(path: str | Path, focus: str, folder: Path, encode: list[str], only_him: bool = False) -> Optional[Path]:
    """A video of only him, 8:9, same frames as `path` and no sound. None when the frame can be used as it is."""
    src = Path(path)
    st = src.stat()
    key = hashlib.sha1(f"{VERSION}|{src.name}|{st.st_size}|{st.st_mtime_ns}|{focus}|{only_him}".encode()).hexdigest()[:12]
    note, out = folder / f"camera_{key}.json", folder / f"camera_{key}.mp4"
    if note.is_file():
        try:
            found = json.loads(note.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found = {}
        if found.get("none"):
            return None
        if found and out.is_file() and out.stat().st_size > 10_000:
            return out
    found = plan(src, focus, only_him)
    if not found:
        note.write_text(json.dumps({"none": True}), encoding="utf-8")
        return None
    w, h = found["size"]
    ch = h - h % 2
    cw = int(ch * 8 / 9)
    cw -= cw % 2
    graph = [f"[0:v]split={len(found['shots'])}" + "".join(f"[s{i}]" for i in range(len(found["shots"])))]
    for i, s in enumerate(found["shots"]):
        if s["box"]:
            x, y, bw, bh = middle(tuple(s["box"]))
            view = f"crop={bw}:{bh}:{x}:{y}," + (f"scale=-2:{ch}:flags=lanczos,pad={cw}:{ch}:(ow-iw)/2:0:color=0x020A2E" if bw < bh * TALL else f"scale={cw}:{ch}:flags=lanczos")
        else:  # he isn't on screen: show what is
            view = f"scale={cw}:-2,pad={cw}:{ch}:0:(oh-ih)/2:color=0x020A2E"
        graph.append(f"[s{i}]trim=start_frame={s['from']}:end_frame={s['to']},setpts=PTS-STARTPTS,{view},setsar=1"
                     + (f",tpad=stop_mode=clone:stop={s['hold']}" if s.get("hold") else "") + f"[v{i}]")
    graph.append("".join(f"[v{i}]" for i in range(len(found["shots"]))) + f"concat=n={len(found['shots'])}:v=1:a=0,format=yuv420p[v]")
    part = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:6]}.mp4")
    try:
        res = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(src), "-filter_complex", ";".join(graph), "-map", "[v]", *encode, "-an", str(part)],
                             capture_output=True, text=True, timeout=1800)
        if res.returncode or not part.is_file():
            raise RuntimeError(f"Following the camera failed: {(res.stderr or '')[-220:]}")
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)
    note.write_text(json.dumps(found), encoding="utf-8")
    log.info("Camera followed through %d layouts", len(found["shots"]))
    return out


def still(path: str | Path, at: float, frame: np.ndarray, focus: str = "auto") -> Optional[np.ndarray]:
    """`frame`, taken from `path` at `at` seconds, cut to only him in the shape `follow` uses. None when it can stay whole."""
    import tempfile

    import cv2

    with tempfile.TemporaryDirectory(prefix="cc_camera_") as tmp:
        bit = f"{tmp}/bit.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, at - 0.2):.3f}", "-t", "0.8", "-i", str(path), "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", bit],
                       capture_output=True, timeout=60)
        found = plan(bit, focus) if os.path.isfile(bit) else None
    box = next((s["box"] for s in (found or {}).get("shots", []) if s["box"]), None)
    if not box:
        return None
    x, y, w, h = middle(box)
    tall = frame.shape[0] - frame.shape[0] % 2
    wide = int(tall * 8 / 9)
    wide -= wide % 2
    cut = frame[y:y + h, x:x + w]
    if w < h * TALL:
        cut = cv2.resize(cut, (int(w * tall / h), tall), interpolation=cv2.INTER_AREA)
        out = np.full((tall, wide, 3), (2, 10, 46), dtype=np.uint8)
        left = (wide - cut.shape[1]) // 2
        out[:, left:left + cut.shape[1]] = cut
        return out
    return cv2.resize(cut, (wide, tall), interpolation=cv2.INTER_LANCZOS4)


def head(path: str | Path, spans: list[tuple[float, float]], focus: str = "auto") -> Optional[tuple[float, float]]:
    """Top of his hair and his chin during `spans`, as shares of the height. Nearly the highest and lowest they get."""
    import cv2

    total = sum(b - a for a, b in spans)
    if total <= 0:
        return None
    times = [a + t for a, b in spans for t in np.arange(0.3, max(0.31, b - a), max(0.7, total / 28))]
    tops, chins = [], []
    cap = cv2.VideoCapture(str(path))
    try:
        for t in times[:48]:
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            if frame.shape[1] > 640:
                frame = cv2.resize(frame, (640, int(640 * frame.shape[0] / frame.shape[1])), interpolation=cv2.INTER_AREA)
            faces = cc_face._filter_faces_by_focus(cc_face.detect_faces_in_rgb(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), focus)
            if faces:
                tops.append(faces[0]["y"] - 0.42 * faces[0]["h"])
                chins.append(faces[0]["y"] + 1.06 * faces[0]["h"])
    finally:
        cap.release()
    if not tops:
        return None
    return max(0.0, float(np.percentile(tops, 8))), min(1.0, float(np.percentile(chins, 92)))
