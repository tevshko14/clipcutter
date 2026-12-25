"""The opening of each published video as it really went out, taken from his finished edit in DaVinci Resolve.

The rough cut is only the plan: he adds graphics, cuts lines and puts an ad in. His finished timeline says at which second
of the video each word and each graphic is. It is only read (see cc_resolve_read.py), once per saved version, and used
only when it is as long as the video on YouTube. No AI here.
"""

from __future__ import annotations

import json
import logging
import re
import statistics
from pathlib import Path
from typing import Any, Iterator

import cc_numbers as numbers
import cc_resolve_read as rr
from cc_advice import ENOUGH
from cc_db import with_db

log = logging.getLogger("clipcutter.opening")

READ_AS = 1     # goes up when an edit has to be read again
KEEP = 150      # seconds of words that are kept
SAME = 3        # the finished edit may differ this many seconds from the published video
NEAR = 45       # the subscribe line comes within this many seconds of the hand-over
NOT_A_CARD = re.compile(r"title.?card|subscribe", re.I)
ASK = re.compile(r"^(subscrib(e|ed|ing)|bell|notifications?)\W*$", re.I)
END = re.compile(r"[.!?][\"')]*$")


def linked(vs: list[dict]) -> Iterator[tuple[dict, dict]]:
    """Every published video that was cut here, with its rough cut."""
    others = numbers.cards()
    with with_db() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT p.id, p.title, p.ticker, p.published_at, j.id AS job, j.updated_at AS at, j.video_filename AS file "
            "FROM producer_projects p JOIN roughcut_jobs j ON j.id = p.roughcut_job_id WHERE p.published_at != ''").fetchall()]
    for r in rows:
        video, _ = numbers._find(r, vs, others)
        if video:
            yield video, r


# ---------- reading ----------

def place(units: list[dict], fps: float, tl: dict[str, Any], stem: str) -> dict[str, Any]:
    """The seconds of the finished video at which he says each word, and at which each graphic starts."""
    zero = min(c["start"] for c in tl["clips"])
    words = []
    for w in (w for u in units for w in u.get("words") or []):
        frame = float(w["start"]) * fps
        c = next((c for c in tl["talk"] if c["src"] <= frame < c["src"] + c["frames"]), None)
        if c and (at := (c["start"] - zero + frame - c["src"]) / fps) < KEEP:
            words.append([round(at, 2), str(w["word"]).strip()])
    starts: list[float] = []
    for at in sorted((c["start"] - zero) / fps for c in tl["clips"] if not c["audio"] and c["file"] and not rr.is_recording(c["file"], stem) and not NOT_A_CARD.search(c["file"])):
        if not starts or at - starts[-1] > 0.5:  # a card and its background start together
            starts.append(round(at, 2))
    return {"sec": round(max(c["start"] + c["frames"] for c in tl["clips"]) / fps - zero / fps, 1), "words": sorted(words), "on": starts}


def finished(job: str) -> dict[str, Any] | None:
    """What place() found in his finished edit. Kept, so it stays when he deletes the project."""
    with with_db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS finished_openings (job TEXT PRIMARY KEY, path TEXT, mtime REAL, read_as INTEGER, found TEXT)")
        have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE name = 'edit_lessons'").fetchall()}
        edit = conn.execute("SELECT path, mtime FROM edit_lessons WHERE job_id = ?", (job,)).fetchone() if have else None
        kept = conn.execute("SELECT * FROM finished_openings WHERE job = ?", (job,)).fetchone()
        if not edit or kept and (kept["path"], kept["mtime"], kept["read_as"]) == (edit["path"], edit["mtime"], READ_AS):
            return json.loads(kept["found"]) if kept else None
        j = conn.execute("SELECT video_filename, timeline_json, analysis_json FROM roughcut_jobs WHERE id = ?", (job,)).fetchone()
    try:
        stem, fps = Path(j["video_filename"] or "").stem, float(json.loads(j["timeline_json"] or "{}").get("fps") or 0)
        tl = rr.finished_timeline(rr.timelines(Path(edit["path"])), stem)
        found = place(json.loads(j["analysis_json"] or "{}").get("units") or [], fps, tl, stem) if tl and fps else None
    except Exception as e:  # moved, being saved right now, or from another version of Resolve
        log.info("The finished edit of %s couldn't be read: %s", job, str(e)[:120])
        found = None
    if found is None:
        return json.loads(kept["found"]) if kept else None
    with with_db() as conn:
        conn.execute("INSERT OR REPLACE INTO finished_openings VALUES (?,?,?,?,?)", (job, edit["path"], edit["mtime"], READ_AS, json.dumps(found)))
        conn.commit()
    return found


def seen(video: dict, job: str) -> dict[str, Any] | None:
    """His finished edit, when it is this video: a version of another length would put everything in the wrong place."""
    found = finished(job)
    return found if found and video.get("sec") and abs(found["sec"] - video["sec"]) <= SAME else None


# ---------- the moments ----------

def moments(found: dict[str, Any]) -> list[dict[str, Any]]:
    """[{key, sec}]: the first graphic, the hand-over, the subscribe line and where the story starts. Only what is really there."""
    words, out = found["words"], []
    if found["on"] and 1 <= found["on"][0] < KEEP:  # one that is there from the first second is no moment
        out.append({"key": "graphic", "sec": found["on"][0]})
    bare = [re.sub(r"\W", "", w).lower() for _, w in words]
    i = next((i for i in range(1, len(bare)) if bare[i] == "ado" and bare[i - 1] == "further"), None)
    if i is None:
        return out
    over = words[i - 2 if i > 1 and bare[i - 2] == "without" else i - 1][0]
    out.append({"key": "over", "sec": over})
    asks = [k for k in range(i, len(words)) if words[k][0] < over + NEAR and ASK.match(words[k][1])]
    if asks:
        out.append({"key": "ask", "sec": words[asks[0]][0]})
    # Without a subscribe line the story starts after "let's get into the news" or "the content"
    last = asks[-1] if asks else max((k for k in range(i, min(i + 25, len(bare))) if bare[k] in ("news", "content", "it", "in") and END.search(words[k][1])), default=None)
    end = next((k for k in range(last, min(last + 40, len(words) - 1)) if END.search(words[k][1])), None) if last is not None else None
    if end is not None:
        out.append({"key": "story", "sec": words[end + 1][0]})
    return sorted(out, key=lambda m: m["sec"])


def level(curve: list[float], sec: float, length: float) -> float:
    """How many are watching at a second, between the two nearest of YouTube's steps."""
    x = min(max(sec / length * len(curve) - 0.5, 0), len(curve) - 1)
    i = min(int(x), len(curve) - 2)
    return curve[i] + (curve[i + 1] - curve[i]) * (x - i)


def cost(curve: list[float], length: float, over: float, story: float) -> tuple[float, float] | None:
    """(lost, normal): the share that leaves from the hand-over to the story, and in the same time right before and after it."""
    d = story - over
    if d < length / len(curve) or over < d or story + d > length:  # shorter than one of YouTube's steps says nothing
        return None
    a, b, c, e = (level(curve, s, length) for s in (over - d, over, story, story + d))
    return (1 - c / b, ((1 - b / a) + (1 - e / c)) / 2) if a > 0 and b > 0 and c > 0 else None


def add(uploads: list[dict], vs: list[dict]) -> dict[str, Any] | None:
    """Put "opening" on every upload that has one, with its first minutes second by second. Returns what the hand-over usually costs."""
    by, costs = {u["id"]: u for u in uploads}, []
    for video, r in linked(vs):
        u = by.get(video["id"])
        found = seen(video, r["job"]) if u else None
        marks = moments(found) if found else []
        if not marks:
            continue
        at = {m["key"]: m["sec"] for m in marks}
        rest = [(o["curve"], o["sec"]) for o in uploads if o is not u]

        def usual(sec: float) -> float | None:
            xs = [level(c, sec, n) for c, n in rest if sec < n]
            return statistics.median(xs) if len(xs) >= ENOUGH else None
        until, step = min(max(90, marks[-1]["sec"] + 30), u["sec"]), u["sec"] / len(u["curve"])
        secs = [(i + 0.5) * step for i in range(len(u["curve"])) if (i + 0.5) * step <= until + step]
        paid = cost(u["curve"], u["sec"], at["over"], at["story"]) if "over" in at and "story" in at else None
        if paid:
            costs.append(paid)
        u["opening"] = {"marks": [{**m, "here": level(u["curve"], m["sec"], u["sec"]), "usual": usual(m["sec"])} for m in marks], "until": until,
                        "line": [{"sec": s, "here": level(u["curve"], s, u["sec"]), "usual": usual(s)} for s in secs], "lost": paid and paid[0], "normal": paid and paid[1]}
    return {"lost": statistics.median(c[0] for c in costs), "normal": statistics.median(c[1] for c in costs), "n": len(costs), "more": sum(c[0] > c[1] for c in costs)} if len(costs) >= ENOUGH else None
