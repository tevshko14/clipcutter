"""Learn how Tevis edits from the videos he finished in DaVinci Resolve.

Once a video is published, his Resolve timeline is compared with the plan ClipCutter made for it: which cut
lines he put back, which takes he swapped, what else he took out, and which graphics he deleted. The next
rough cut and graphics plan use that. Resolve's files are only ever read.

What is used, and how sure we are:
- keep_sentence_starts(): a fixed rule found in his edits. Runs on every new cut, needs no AI.
- graphics_rules(): designs he keeps deleting are asked for less.
- examples(): his own corrections, for the AI that makes the cut. Off until `learn_ai_examples` is on.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Optional

import cc_resolve_read as rr
from cc_config import config_transaction, load_config, save_config
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log

CHECK_SEC = 900
_scan_lock = threading.Lock()

# The first words of a sentence, cut because they look like a false start. He put most of these back.
START_GAP_SEC = 0.4       # he runs straight on; after a real false start he stops first
START_REPEAT = 0.34       # share of its words said again in the lines that follow; higher means it's a retake
NO_PAUSE_SEC = 0.1        # not even a breath: the same sentence
START_CATS = {"sliver", "stumble", "retake", "para_retake", "abandoned_pass"}

OPENERS = re.compile(r"(however|first|second|third|meanwhile|[a-z]{4,}ly)$")
LONE_FILLERS = {"so", "well", "now", "like", "okay", "ok", "um", "uh"}
SMALL_WORDS = set("a an and as at be but by for from had has have he i if in into is it it's its me my of on or our so that the their there these "
                  "they this to was we were what when which who will with you your".split())

COMPARED_AS = 2  # raise it when compare() reads an edit better, and finished videos are compared again
GRAPHIC_MIN_USES, GRAPHIC_MIN_VIDEOS, GRAPHIC_KEPT_SHARE = 6, 4, 0.4
AD_MIN_VIDEOS, AD_MIN_SEC, AD_MAX_SEC, AD_LOOKBACK_DAYS = 3, 12, 120, 120
KINDS = ("start", "take", "back", "repeat", "cut")
TAUGHT = ("start", "take", "back", "repeat")  # a plain "cut" is about that one video, so it's counted but not taught


def ensure_tables() -> None:
    with with_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS edit_lessons (
                job_id TEXT PRIMARY KEY, project TEXT, path TEXT, mtime REAL, video TEXT, plan_at TEXT,
                compared_at REAL, result_json TEXT DEFAULT '{}');
            CREATE TABLE IF NOT EXISTS edit_lessons_off (item TEXT PRIMARY KEY, at REAL);
            CREATE TABLE IF NOT EXISTS edit_lessons_seen (path TEXT PRIMARY KEY, mtime REAL, clips_json TEXT DEFAULT '[]');
        """)
        conn.commit()


@config_transaction
def set_switches(switches: dict[str, bool]) -> None:
    cfg = load_config()
    cfg.update(switches)
    save_config(cfg)


# ---------- Words ----------

def _words(text: Any) -> list[str]:
    return re.findall(r"[a-z0-9']+", str(text or "").lower())


def _share(a: str, b: str) -> float:
    """How much of the shorter line is also in the other one."""
    x, y = set(_words(a)), set(_words(b))
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def _said_again(words: list[str], units: list[dict], i: int, near: int) -> float:
    """How much of `words` comes back at the start of one of the lines after line i. High means he started over."""
    return max((sum(w in line for w in words) / len(words) for v in units[i + 1:i + 7] if (line := _words(v.get("text"))[:near])), default=0.0)


def _starts_sentence(units: list[dict], i: int) -> bool:
    """True when line i is the first part of a sentence that the next, kept line finishes."""
    u, nxt = units[i], units[i + 1] if i + 1 < len(units) else None
    if not nxt or not nxt.get("keep") or u.get("cut_category") not in START_CATS:
        return False
    words, text = _words(u.get("text")), str(u.get("text") or "").strip()
    if not words or re.search(r"[-–—]$", text) or (len(words) == 1 and words[0] in LONE_FILLERS):
        return False
    pause, near = float(nxt["start"]) - float(u["end"]), len(words) + 3
    again = _said_again(words, units, i, near)
    if len(words) > 1 and (pause < START_GAP_SEC and again < START_REPEAT or pause < NO_PAUSE_SEC and again <= 0.5):
        return True
    if len(words) == 1 and OPENERS.match(words[0]) and pause < 0.5 and again < START_REPEAT:
        return True
    # The line before is in the video, and this one leaves its sentence open.
    if not (i and units[i - 1].get("keep")) or (re.search(r"[.?!]$", text) and not text.endswith("...")):
        return False
    telling = [w for w in words if w not in SMALL_WORDS]  # "in" turning up again doesn't make "In Missouri" a retake
    if (_said_again(telling, units, i, near) if telling else again) >= START_REPEAT:
        return False
    goes_on = str(nxt.get("text") or "").lstrip(" -—…")[:1].islower()
    return pause < 0.62 if goes_on else len(words) > 1 and pause < 0.47


def keep_sentence_starts(units: list[dict]) -> int:
    """Put back sentence openings the cut removed by mistake. Returns how many."""
    if not load_config().get("keep_sentence_starts", True):
        return 0
    hits = [i for i in range(len(units)) if not units[i].get("keep") and _starts_sentence(units, i)]
    for i in hits:
        u = units[i]
        u.update(keep=True, auto_keep=True, kept_start=u.get("cut_category") or "sliver", cut_category="", cut_reason="")
    return len(hits)


# ---------- Comparing one video ----------

def _kept_share(u: dict, spans: list[tuple[float, float]]) -> float:
    words = u.get("words") or []
    if words:
        return sum(any(a - .05 <= (float(w["start"]) + float(w["end"])) / 2 <= b + .05 for a, b in spans) for w in words) / len(words)
    a0, b0 = float(u["start"]), float(u["end"])
    return sum(max(0.0, min(b, b0) - max(a, a0)) for a, b in spans) / max(0.01, b0 - a0)


def _runs(units: list[dict], want) -> list[list[int]]:
    out: list[list[int]] = []
    for i, u in enumerate(units):
        if want(u):
            if out and out[-1][-1] == i - 1:
                out[-1].append(i)
            else:
                out.append([i])
    return out


def compare(units: list[dict], fps: float, cues: Iterable[dict], tl: dict[str, Any]) -> dict[str, Any]:
    """What he changed. `units` and `cues` are the plan; `tl` is his finished timeline."""
    spans = [(a / fps, b / fps) for a, b in rr.merge((c["src"], c["src"] + c["frames"]) for c in tl["talk"])]
    units = [{**u, "his": _kept_share(u, spans)} for u in units]
    text = lambda ids: " ".join(str(units[i].get("text") or "").strip() for i in ids)[:320]
    back = _runs(units, lambda u: not u.get("keep") and u["his"] >= 0.6)
    gone = _runs(units, lambda u: bool(u.get("keep")) and u["his"] < 0.4)
    items: list[dict[str, Any]] = []
    used: set[int] = set()

    def add(kind: str, ids: list[int], **more: Any) -> None:
        items.append({"id": f"{units[ids[0]]['uid']}", "kind": kind, "at": round(float(units[ids[0]]["start"]), 1), **more})

    for run in back:
        near = [(_share(text(run), text(g)), n, g) for n, g in enumerate(gone)
                if n not in used and abs(float(units[g[0]]["start"]) - float(units[run[0]]["start"])) < 45]
        best = max(near, key=lambda x: x[0], default=(0, 0, []))
        if best[0] >= 0.5 and len(_words(text(run))) >= 4 and len(_words(text(best[2]))) >= 4:
            used.add(best[1])
            add("take", run, his=text(run), app=text(best[2]), later=run[0] > best[2][0])
            continue
        nxt = units[run[-1] + 1] if run[-1] + 1 < len(units) else None
        if nxt and nxt.get("keep") and nxt["his"] >= 0.6 and len(_words(text(run))) <= 14 \
                and float(nxt["start"]) - float(units[run[-1]]["end"]) < 0.9 and _share(text(run), nxt.get("text")) < 0.5:
            add("start", run, his=text(run), next=str(nxt.get("text") or "")[:160])
        else:
            add("back", run, his=text(run), why=units[run[0]].get("cut_category") or "")
    for n, run in enumerate(gone):
        if n in used:
            continue
        around = [v for v in units[max(0, run[0] - 6):run[-1] + 7] if v["his"] >= 0.6 and len(_words(v.get("text"))) > 3]
        twin = max(around, key=lambda v: _share(text(run), v.get("text")), default=None)
        if twin and len(_words(text(run))) > 3 and _share(text(run), twin.get("text")) >= 0.6:
            add("repeat", run, app=text(run), his=str(twin.get("text") or "")[:320])
        else:
            add("cut", run, app=text(run))

    fired = [u for i, u in enumerate(units) if u.get("kept_start") or (not u.get("keep") and _starts_sentence(units, i))]
    left = rr.graphics(tl)
    drawn = [c for c in cues if c.get("status") == "rendered" and c.get("enabled") is not False]
    return {
        "items": sorted(items, key=lambda x: x["at"]),
        "lines": {"kept": sum(bool(u.get("keep")) for u in units), "cut": sum(not u.get("keep") for u in units),
                  "back": sum(len(r) for r in back), "gone": sum(len(r) for r in gone)},
        "starts": {"right": sum(u["his"] >= 0.6 for u in fired), "all": len(fired)},
        "graphics": [{"design": c.get("template") or "", "label": str(c.get("label") or "")[:90], "kept": str(c.get("id")) in left} for c in drawn],
        "minutes": round(sum(b - a for a, b in spans) / 60, 1),
    }


# ---------- Finding the finished edits ----------

def _other_clips(tl: dict[str, Any], stem: str) -> list[dict[str, Any]]:
    """Longer clips he drops in himself, such as an ad. Used to offer the ones he reuses."""
    total = max((c["start"] + c["frames"] for c in tl["clips"]), default=0)
    return [{"path": c["path"], "file": c["file"], "frames": c["frames"], "src": c["src"], "at": c["start"] / max(1.0, total - c["frames"])}
            for c in tl["clips"] if not c["audio"] and c["path"].startswith("/") and c["file"].lower().endswith((".mp4", ".mov", ".m4v"))
            and not rr.GRAPHIC_FILE.match(c["file"]) and not rr.is_recording(c["file"], stem) and "titlecard" not in c["file"].lower()]


def scan(roots: Optional[Iterable[Path]] = None) -> int:
    """Read projects saved since the last look and compare those that match a published video. Returns how many."""
    if not _scan_lock.acquire(blocking=False):
        return 0
    try:
        ensure_tables()
        with with_db() as conn:
            jobs = rows_to_list(conn.execute(
                "SELECT id, video_filename, stage, created_at, updated_at FROM roughcut_jobs WHERE status = 'ready'").fetchall())
            seen = {r["path"]: r["mtime"] for r in rows_to_list(conn.execute("SELECT path, mtime FROM edit_lessons_seen").fetchall())}
            done = {r["job_id"]: r for r in rows_to_list(conn.execute(
                "SELECT job_id, path, mtime, json_extract(result_json, '$.as') AS read_as FROM edit_lessons").fetchall())}
        published = [j for j in jobs if (j["stage"] or "") == "published"]
        again = {r["path"] for r in done.values() if (r["read_as"] or 1) < COMPARED_AS}
        oldest = time.time() - AD_LOOKBACK_DAYS * 86400
        count = 0
        for db in rr.project_files(roots):
            mtime = db.stat().st_mtime
            waiting = [j for j in published if j["id"] not in done]
            if mtime < oldest or (seen.get(str(db)) == mtime and not waiting and str(db) not in again):
                continue
            try:
                tls = rr.timelines(db)
            except Exception as e:  # a project from another Resolve version, or one being saved right now
                log.info("Edit lessons: could not read %s: %s", db.parent.name, e)
                continue
            hits = [(j, t) for j in jobs if (t := rr.finished_timeline(tls, Path(j["video_filename"] or "").stem))]
            job, tl = max(hits, key=lambda h: h[1]["talk_frames"], default=(None, None))
            clips = _other_clips(tl, Path(job["video_filename"]).stem) if tl else []
            with with_db() as conn:
                conn.execute("INSERT OR REPLACE INTO edit_lessons_seen VALUES (?,?,?)", (str(db), mtime, json.dumps(clips)))
                conn.commit()
            if not job or job not in published:
                continue
            was = done.get(job["id"])
            if was and (was["path"] != str(db) and (was["mtime"] or 0) >= mtime
                        or (was["path"], was["mtime"]) == (str(db), mtime) and str(db) not in again):
                continue
            with with_db() as conn:
                row = row_to_dict(conn.execute("SELECT analysis_json, timeline_json, motion_json FROM roughcut_jobs WHERE id = ?", (job["id"],)).fetchone())
            plan, timeline = json.loads(row["analysis_json"] or "{}"), json.loads(row["timeline_json"] or "{}")
            if not plan.get("units") or not timeline.get("fps"):
                continue
            result = compare(plan["units"], float(timeline["fps"]), json.loads(row["motion_json"] or "{}").get("cues") or [], tl)
            result["as"] = COMPARED_AS
            result["ai"] = str(plan.get("cut_engine") or "").startswith(("gemini", "openai", "anthropic", "agy", "mlx"))
            with with_db() as conn:
                conn.execute("INSERT OR REPLACE INTO edit_lessons VALUES (?,?,?,?,?,?,?,?)",
                             (job["id"], db.parent.name, str(db), mtime, job["video_filename"], job["created_at"], time.time(), json.dumps(result)))
                conn.commit()
            done[job["id"]] = {"job_id": job["id"], "path": str(db), "mtime": mtime, "read_as": COMPARED_AS}
            count += 1
        if count:
            log.info("Edit lessons: compared %d finished video(s)", count)
        return count
    finally:
        _scan_lock.release()


def start() -> None:
    def loop() -> None:
        time.sleep(45)
        while True:
            try:
                if load_config().get("learn_from_edits", True):
                    scan()
            except Exception as e:
                log.warning("Edit lessons: %s", e)
            time.sleep(CHECK_SEC)

    threading.Thread(target=loop, daemon=True).start()


# ---------- What was learned ----------

def _videos() -> list[dict[str, Any]]:
    ensure_tables()
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM edit_lessons ORDER BY plan_at DESC").fetchall())
    return [{**r, **json.loads(r.pop("result_json") or "{}")} for r in rows]


def _off() -> set[str]:
    ensure_tables()
    with with_db() as conn:
        return {r[0] for r in conn.execute("SELECT item FROM edit_lessons_off").fetchall()}


def set_off(item: str, off: bool) -> None:
    ensure_tables()
    with with_db() as conn:
        if off:
            conn.execute("INSERT OR REPLACE INTO edit_lessons_off VALUES (?,?)", (item[:120], time.time()))
        else:
            conn.execute("DELETE FROM edit_lessons_off WHERE item = ?", (item[:120],))
        conn.commit()


def _designs(videos: list[dict]) -> list[dict[str, Any]]:
    """Designs he deletes most of the time, across enough videos to mean something."""
    by: dict[str, list] = {}
    for v in videos:
        for g in v.get("graphics") or []:
            by.setdefault(g["design"], []).append((v["job_id"], g["kept"]))
    out = []
    for design, uses in by.items():
        kept = sum(k for _, k in uses)
        if len(uses) >= GRAPHIC_MIN_USES and len({j for j, _ in uses}) >= GRAPHIC_MIN_VIDEOS and kept / len(uses) <= GRAPHIC_KEPT_SHARE:
            out.append({"id": f"design:{design}", "design": design, "kept": kept, "made": len(uses)})
    return sorted(out, key=lambda d: d["kept"] / d["made"])


def report() -> dict[str, Any]:
    cfg, videos, off = load_config(), _videos(), _off()
    total = lambda part, key: sum((v.get(part) or {}).get(key, 0) for v in videos)
    shown = [{
        "job_id": v["job_id"], "project": v["project"], "lines": v["lines"], "ai": v.get("ai"),
        "graphics": {"kept": sum(g["kept"] for g in v["graphics"]), "made": len(v["graphics"]),
                     "deleted": [g["label"] for g in v["graphics"] if not g["kept"]]},
        "items": [{**i, "id": f"{v['job_id']}:{i['id']}", "off": f"{v['job_id']}:{i['id']}" in off} for i in v["items"] if i["kind"] in TAUGHT],
        "only_here": sum(i["kind"] == "cut" for i in v["items"]),
    } for v in videos]
    return {
        "on": bool(cfg.get("learn_from_edits", True)), "starts_on": bool(cfg.get("keep_sentence_starts", True)),
        "ai_on": bool(cfg.get("learn_ai_examples", False)), "found": bool(rr.libraries()), "videos": shown,
        "totals": {"cut": total("lines", "cut"), "back": total("lines", "back"), "kept": total("lines", "kept"), "gone": total("lines", "gone"),
                   "graphics": sum(v["graphics"]["made"] for v in shown), "graphics_kept": sum(v["graphics"]["kept"] for v in shown)},
        "starts": {"right": total("starts", "right"), "all": total("starts", "all")},
        "designs": [{**d, "off": d["id"] in off} for d in _designs(videos)],
    }


def graphics_rules(rules: Optional[dict]) -> dict:
    """His graphics settings, plus the designs he keeps deleting. A design he set up himself is left alone."""
    out = dict(rules or {})
    if not load_config().get("learn_from_edits", True):
        return out
    try:
        off = _off()
        for d in _designs(_videos()):
            own = out.get(d["design"]) or {}
            if d["id"] not in off and own.get("enabled", True) and not own.get("max_per_video"):
                out[d["design"]] = {"max_per_video": 1, "often_deleted": True}
    except Exception as e:
        log.warning("Edit lessons: graphics left as they were: %s", e)
    return out


def often_deleted(rules: Optional[dict]) -> set[str]:
    return {t for t, r in (rules or {}).items() if isinstance(r, dict) and r.get("often_deleted")}


DELETED_NOTE = "[Tevis usually deletes this one. Use another design unless this is the only way to show the facts]"


def examples(skip_jobs: Iterable[str] = (), limit: int = 36, force: bool = False) -> str:
    """His corrections, newest first, for the AI that makes the cut. Empty unless he switched it on."""
    if not force and not (load_config().get("learn_ai_examples", False) and load_config().get("learn_from_edits", True)):
        return ""
    off, skip = _off(), set(skip_jobs)
    lines: dict[str, list[str]] = {k: [] for k in TAUGHT}
    clip = lambda s: " ".join(str(s or "").split())[:170]
    for v in _videos():
        if v["job_id"] in skip or not v.get("ai"):
            continue
        for i in v["items"]:
            if i["kind"] not in TAUGHT or f"{v['job_id']}:{i['id']}" in off:
                continue
            if i["kind"] == "start":
                lines["start"].append(f'- KEEP "{clip(i["his"])}" because the next line finishes it: "{clip(i["next"])}"')
            elif i["kind"] == "take":
                lines["take"].append(f'- He used the {"later" if i.get("later") else "earlier"} one: "{clip(i["his"])}" and not "{clip(i["app"])}"')
            elif i["kind"] == "repeat":
                lines["repeat"].append(f'- CUT "{clip(i["app"])}" since he kept "{clip(i["his"])}"')
            elif len(_words(i["his"])) >= 5:
                lines["back"].append(f'- KEEP "{clip(i["his"])}"')
    if not any(lines.values()):
        return ""
    heads = {"start": "The start of a sentence is not a stumble:", "take": "Which take he picked:",
             "back": "Lines that were cut and he put back:", "repeat": "Repeats that were missed and he cut:"}
    share = {"start": 12, "take": 10, "back": 8, "repeat": 6}
    body = "\n".join(f"{heads[k]}\n" + "\n".join(lines[k][:share[k] * limit // 36]) for k in TAUGHT if lines[k])
    return ("TEVIS'S OWN CORRECTIONS on earlier videos. They show how he edits, and win over the general rules above when they disagree. "
            f"They are examples only: never match them to this transcript word for word.\n{body}")


# ---------- The ad he drops in ----------

def ads() -> list[dict[str, Any]]:
    """Clips he has used in several videos and that are still where he left them, most recent first."""
    ensure_tables()
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT path, mtime, clips_json FROM edit_lessons_seen ORDER BY mtime DESC").fetchall())
    by: dict[str, dict] = {}
    for r in rows:
        for c in {c["file"]: c for c in json.loads(r["clips_json"] or "[]")}.values():
            a = by.setdefault(c["file"], {"path": c["path"], "name": Path(c["file"]).stem, "seconds": 0.0, "src": 0.0, "spots": [], "uses": 0, "last": r["mtime"]})
            a["uses"] += 1
            a["spots"].append(c["at"])
            if a["uses"] == 1:
                a["frames"], a["src_frames"] = c["frames"], c["src"]
    folders = {os.path.dirname(a["path"]) for a in by.values() if a["uses"] >= AD_MIN_VIDEOS}  # one he reuses vouches for its folder
    out = []
    for a in by.values():
        seconds = a["frames"] / 30.0
        if os.path.dirname(a["path"]) in folders and AD_MIN_SEC <= seconds <= AD_MAX_SEC and _there(a["path"]):
            out.append({"path": a["path"], "name": a["name"], "seconds": round(seconds, 1), "frames": a["frames"],
                        "src_frames": a["src_frames"], "uses": a["uses"], "spots": a["spots"], "last": a["last"]})
    return sorted(out, key=lambda a: a["last"], reverse=True)


def _there(path: str) -> bool:
    """macOS lets us see that a file in Documents exists without letting us read it. That is enough here."""
    try:
        os.stat(path)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def ad_spots(units: list[dict], usual: float, want: int = 5, busy: Iterable[tuple[float, float]] = ()) -> list[dict[str, Any]]:
    """Breaks between two finished sentences near where he usually puts the ad, best first."""
    kept = [u for u in units if u.get("keep")]
    total = sum(float(u["end"]) - float(u["start"]) for u in kept)
    if len(kept) < 12 or total < 120:
        return []
    out, played, busy = [], 0.0, list(busy)
    for a, b in zip(kept, kept[1:]):
        played += float(a["end"]) - float(a["start"])
        at, before, after = played / total, str(a.get("text") or "").strip(), str(b.get("text") or "").strip()
        if not 0.3 <= at <= 0.92 or not re.search(r"[.!?]$", before) or before.endswith("...") or after[:1].islower() or len(_words(before)) < 4:
            continue
        score = abs(at - usual)
        if a.get("para_idx") is not None and b.get("para_idx") is not None and a["para_idx"] != b["para_idx"]:
            score -= 0.06
        if re.match(r"(now|so|well|next|let's|stock number|number|the (first|second|third|next|last)|secondly|finally|but)\b", after, re.I):
            score -= 0.05
        if re.match(r"(and|that|this|it|they|because|which|or)\b", after, re.I):
            score += 0.05
        if float(b["start"]) - float(a["end"]) > 0.8:
            score -= 0.02
        if any(s + 0.3 < float(a["end"]) < e - 0.3 for s, e in busy):
            score += 0.05  # a graphic is on screen here and would be cut short
        out.append({"uid": a["uid"], "at": round(at, 3), "seconds": round(played), "before": before[-90:], "after": after[:90], "score": score})
    picked: list[dict] = []
    for s in sorted(out, key=lambda s: s["score"]):
        if all(abs(s["seconds"] - p["seconds"]) >= 12 for p in picked):
            picked.append(s)
        if len(picked) == want:
            break
    return picked


def ad_choices(units: list[dict], cues: Iterable[dict] = ()) -> dict[str, Any]:
    clips = ads()
    usual = statistics.median([s for a in clips for s in a["spots"]]) if clips else 0.62
    return {"ads": [{k: a[k] for k in ("path", "name", "seconds", "uses")} for a in clips],
            "spots": ad_spots(units, usual, busy=[(float(c["start_sec"]), float(c["end_sec"])) for c in cues if c.get("enabled") is not False and c.get("status") == "rendered"]),
            "usual": round(usual, 2)}


def ad_for_export(units: list[dict], choice: Any) -> Optional[dict[str, Any]]:
    """The clip and place he picked, ready for the timeline. None when there is no ad; ValueError when it can't be used."""
    if not isinstance(choice, dict) or not choice.get("path"):
        return None
    clip = next((a for a in ads() if a["path"] == choice["path"]), None)
    if not clip:
        raise ValueError("That ad isn't where it was any more. Pick another one, or No ad.")
    unit = next((u for u in units if str(u.get("uid")) == str(choice.get("uid")) and u.get("keep")), None)
    if not unit:
        raise ValueError("The line before the ad isn't in the video any more. Pick the spot again.")
    end, nxt = float(unit["end"]), min((float(u["start"]) for u in units if float(u["start"]) >= float(unit["end"])), default=float(unit["end"]) + 1)
    return {"path": clip["path"], "seconds": clip["frames"] / 30.0, "src_seconds": clip["src_frames"] / 30.0,
            "after_sec": min(end + 0.09, (end + nxt) / 2)}  # let the last word ring out, without catching the next one
