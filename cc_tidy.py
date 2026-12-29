"""Once a video, Short or clip is published, put its big working files in the Trash.

Only copies ClipCutter made and no longer needs go: rendered graphics, a Short's render folder, and the raw
download of a clip whose finished copy is complete. Recordings, finished videos, transcripts, scripts and
pictures Tevis uploaded never move. Nothing is deleted for good here; the space comes back when he empties
the Trash. Taking something out of Published puts its files back while the Trash still has them.

A week passes first, because an open Resolve timeline still points at the graphics. Whatever was already
published when this first ran waits for him to say yes.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

import cc_live_shorts
import cc_short_rejects as rejects
from cc_config import APP_DIR, config_transaction, load_config, save_config
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log

WAIT_DAYS = 7
CHECK_SEC = 1800
MIN_BYTES = 1_000_000  # not worth an item in the Trash
OLD, WAITING, MOVED = "old", "waiting", "moved"
RENDERED = re.compile(r"^m_[0-9a-f]+_.+\.(mp4|mov|webm)$", re.I)
SHORTS_OUT = Path.home() / "ClipCutter_Shorts"

_lock = threading.Lock()


def ensure_table() -> None:
    with with_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS tidy (
            kind TEXT NOT NULL, item_id TEXT NOT NULL, state TEXT NOT NULL, since REAL NOT NULL,
            moved_json TEXT DEFAULT '[]', bytes INTEGER DEFAULT 0, PRIMARY KEY (kind, item_id))""")
        conn.commit()


def is_on() -> bool:
    return bool(load_config().get("trash_after_publish", True))


@config_transaction
def set_on(on: bool) -> None:
    cfg = load_config()
    cfg["trash_after_publish"] = bool(on)
    save_config(cfg)


def _bytes(p: Path) -> int:
    try:
        return p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink())
    except OSError:
        return 0


def seconds_long(path: str) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True, timeout=30).stdout
        return float(out.strip() or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def finished_copy_is_complete(clip: dict) -> bool:
    raw, done = str(clip.get("raw_file") or ""), str(clip.get("export_file") or "")
    try:
        if not raw or not done or not Path(done).is_file() or Path(done).samefile(raw):
            return False
    except OSError:
        return False
    a, b = seconds_long(raw), seconds_long(done)
    return a > 0 and abs(a - b) < 1.5


def published() -> dict[tuple[str, str], dict]:
    """Everything published right now: {(kind, id): {title, when, row}}."""
    unanswered = rejects.timed_out()  # he may still want these ideas
    found: dict[tuple[str, str], dict] = {}
    with with_db() as conn:
        projects = {p["roughcut_job_id"]: p for p in rows_to_list(conn.execute(
            "SELECT roughcut_job_id, title, status, published_at FROM producer_projects WHERE roughcut_job_id != ''").fetchall())}
        jobs = rows_to_list(conn.execute("SELECT id, video_filename, stage, updated_at, motion_json FROM roughcut_jobs").fetchall())
        shorts = rows_to_list(conn.execute("SELECT id, title, updated_at, output_mp4_path FROM short_jobs WHERE lifecycle_stage = 'posted'").fetchall())
        clips = rows_to_list(conn.execute("SELECT id, note, created_at, raw_file, export_file FROM clips WHERE posted = 1 AND raw_file != ''").fetchall())
        sources = {str((json.loads(r[0] or "{}") or {}).get("source_video") or "") for r in conn.execute("SELECT spec_json, lifecycle_stage, id FROM short_jobs").fetchall()
                   if r["lifecycle_stage"] != "passed" or r["id"] in unanswered}
    for j in jobs:
        p = projects.get(j["id"])
        if (p["status"] if p else j["stage"]) == "published":
            found[("video", j["id"])] = {"title": Path(j["video_filename"] or "video").stem, "when": (p or {}).get("published_at") or j["updated_at"], "row": j}
    for s in shorts:
        found[("short", s["id"])] = {"title": s["title"], "when": s["updated_at"], "row": s}
    for c in clips:
        if c["raw_file"] not in sources:
            found[("clip", c["id"])] = {"title": c["note"] or "clip", "when": c["created_at"], "row": c}
    return found


def _inside(p: Path, root: Path) -> bool:
    return not p.is_symlink() and p.exists() and p.resolve().parent == root.resolve()


def files_for(kind: str, item_id: str, row: dict) -> list[Path]:
    if kind == "video":
        folder = APP_DIR / "roughcut" / item_id / "motion"
        return sorted(f for f in folder.glob("m_*") if RENDERED.match(f.name) and _inside(f, folder)) if _inside(folder, folder.parent) else []
    if kind == "short":
        done = Path(row.get("output_mp4_path") or "")
        if not done.is_file():  # without the finished Short, the render folder is all there is
            return []
        files = [APP_DIR / "shorts_cache" / item_id]
        clean = done.with_name(f"{done.stem}_clean_base_av.mp4")
        timelines = "".join(t.read_text(encoding="utf-8", errors="ignore") for t in [done.with_suffix(".fcpxml")] if t.is_file())
        if done.parent.resolve() == SHORTS_OUT.resolve() and clean.stem not in timelines and not (done.parent / f"{done.stem}_Resolve").exists():
            files.append(clean)
        return [f for f in files if _inside(f, f.parent)]
    raw = Path(row.get("raw_file") or "/")
    inside = (APP_DIR / "sessions").resolve() in raw.resolve().parents and not raw.is_symlink()
    return [raw] if inside and raw.is_file() and finished_copy_is_complete(row) else []


class Tidier:
    def __init__(self, trash: Callable[[str], Optional[str]], restore: Callable[[str, str], bool],
                 busy: Callable[[str, str], bool], now: Callable[[], float] = time.time):
        self.trash, self.restore, self.busy, self.now = trash, restore, busy, now
        self._started = False

    def _rows(self) -> dict[tuple[str, str], dict]:
        ensure_table()
        with with_db() as conn:
            return {(r["kind"], r["item_id"]): r for r in rows_to_list(conn.execute("SELECT * FROM tidy").fetchall())}

    def _put(self, kind: str, item_id: str, state: str, since: float, moved: Any = (), size: int = 0) -> None:
        with with_db() as conn:
            conn.execute("INSERT OR REPLACE INTO tidy (kind, item_id, state, since, moved_json, bytes) VALUES (?, ?, ?, ?, ?, ?)",
                         (kind, item_id, state, since, json.dumps(moved or []), size))
            conn.commit()

    def _notice(self) -> dict[tuple[str, str], dict]:
        """Write down what is newly published, and put back what no longer is."""
        rows, live = self._rows(), published()
        first = ("", "started") not in rows
        for key, row in rows.items():
            if key[0] and key not in live:
                self._put_back(row)
        for key in live:
            if key not in rows:
                self._put(*key, OLD if first else WAITING, self.now())
        if first:
            self._put("", "started", OLD, self.now())
        return live

    def tick(self) -> None:
        with _lock:
            live = self._notice()
            if not is_on():
                return
            for key, row in self._rows().items():
                if row["state"] == WAITING and key in live and self.now() - row["since"] >= WAIT_DAYS * 86400:
                    self._move(key, row, live[key])
            for f in cc_live_shorts.unused_joins(self.now() - WAIT_DAYS * 86400):
                self.trash(str(f))
                f.with_name(f"{f.stem}.words.json").unlink(missing_ok=True)

    def ready(self) -> list[dict]:
        """What he can clear now, biggest first."""
        with _lock:
            live, out = self._notice(), []
            for key, row in self._rows().items():
                if row["state"] in (OLD, WAITING) and key in live:
                    size = sum(_bytes(f) for f in files_for(*key, live[key]["row"]))
                    if size >= MIN_BYTES:
                        out.append({"kind": key[0], "id": key[1], "title": live[key]["title"], "published": str(live[key]["when"] or "")[:10],
                                    "bytes": size, "waiting": row["state"] == WAITING})
        return sorted(out, key=lambda i: -i["bytes"])

    def move(self, items: list[tuple[str, str]]) -> int:
        """He said yes to these. Returns how many bytes went to the Trash."""
        with _lock:
            live, rows = self._notice(), self._rows()
            return sum(self._move(k, rows[k], live[k]) for k in dict.fromkeys(items) if k in live and k in rows and rows[k]["state"] != MOVED)

    def _move(self, key: tuple[str, str], row: dict, item: dict) -> int:
        kind, item_id = key
        if self.busy(kind, item_id):
            return 0
        files = files_for(kind, item_id, item["row"])
        sizes = {str(f): _bytes(f) for f in files}
        if sum(sizes.values()) < MIN_BYTES:
            return 0
        moved: list[dict] = []
        if kind == "video":  # one named folder in the Trash instead of dozens of loose files
            home = files[0].parent
            bundle = home.parent / f"{re.sub(r'[/:]', '-', item['title'])} graphics (ClipCutter)"
            bundle.mkdir(exist_ok=True)
            for f in files:
                f.rename(bundle / f.name)
            went = self.trash(str(bundle))
            if went:
                moved = [{"from": str(home / f.name), "to": str(Path(went) / f.name), "bytes": sizes[str(f)]} for f in files]
                self._forget_renders(item_id)
            else:
                for f in files:
                    (bundle / f.name).rename(home / f.name)
                bundle.rmdir()
        else:
            for f in files:
                went = self.trash(str(f))
                if went:
                    moved.append({"from": str(f), "to": went, "bytes": sizes[str(f)]})
        total = sum(m["bytes"] for m in moved)
        if moved:
            self._put(kind, item_id, MOVED, self.now(), moved, total)
            log.info("Published clean-up: %s %s, %.2f GB to the Trash", kind, item["title"], total / 1e9)
        return total

    @staticmethod
    def _forget_renders(job_id: str) -> None:
        """The graphics are planned again rather than ready, so rendering them later works as normal."""
        with with_db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = row_to_dict(conn.execute("SELECT motion_json FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
            motion = json.loads((row or {}).get("motion_json") or "{}")
            for c in motion.get("cues") or []:
                if c.get("rendered_path") and not Path(c["rendered_path"]).exists():
                    c["trashed_render"] = [c["rendered_path"], c.get("render_hash") or "", c.get("status") or ""]
                    c.update(rendered_path="", render_hash="", status="planned")
            conn.execute("UPDATE roughcut_jobs SET motion_json = ? WHERE id = ?", (json.dumps(motion), job_id))
            conn.commit()

    @staticmethod
    def _remember_renders(job_id: str) -> None:
        with with_db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = row_to_dict(conn.execute("SELECT motion_json FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
            if row:
                motion = json.loads(row["motion_json"] or "{}")
                for c in motion.get("cues") or []:
                    was = c.pop("trashed_render", None)
                    if was and not c.get("rendered_path") and Path(was[0]).exists():
                        c.update(rendered_path=was[0], render_hash=was[1], status=was[2])
                conn.execute("UPDATE roughcut_jobs SET motion_json = ? WHERE id = ?", (json.dumps(motion), job_id))
            conn.commit()

    def _put_back(self, row: dict) -> None:
        for m in json.loads(row["moved_json"] or "[]"):
            self.restore(m["to"], m["from"])
        if row["state"] == MOVED and row["kind"] == "video":
            self._remember_renders(row["item_id"])
        with with_db() as conn:
            conn.execute("DELETE FROM tidy WHERE kind = ? AND item_id = ?", (row["kind"], row["item_id"]))
            conn.commit()

    def start(self) -> None:
        if self._started:
            return
        self._started = True

        def loop() -> None:
            time.sleep(90)
            while True:
                try:
                    self.tick()
                except Exception:
                    log.exception("Published clean-up failed")
                time.sleep(CHECK_SEC)

        threading.Thread(target=loop, daemon=True, name="tidy").start()
