"""Read Tevis's finished edits out of DaVinci Resolve's own project files. Never writes to them.

Resolve keeps every project of a disk library as an SQLite file. They are opened as immutable, so nothing
is locked or journaled even while Resolve has the project open.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import quote, unquote

DB_LIST = Path.home() / "Library/Preferences/Blackmagic Design/DaVinci Resolve/dblist.conf"
# As cc_motion._cue_file_prefix names them; "-clean" is the new look.
GRAPHIC_FILE = re.compile(r"^((?:m|p\d|opt)_[0-9a-f]{8})_([a-z_]+)(?:-clean)?_[0-9a-f]{12}\.(?:mp4|mov|webm)$", re.I)
SAFETY_NET = re.compile(r"\[(?:Auto-Cut|Deferred Take)", re.I)  # names our own export gives the spare clips on track 2

_ITEMS = """SELECT i.Name, i.Start, i.Duration, i."In", i.MediaFilePath, t.Type, a.DbOwner, a.DbIndex
            FROM Sm2TiItem i JOIN Sm2TiTrack t ON t.Sm2TiTrack_id = i.Sm2TiTrack_id
            JOIN Sm2SequenceContainer_Sm2TiTrack a ON a.DbAssociate = t.Sm2TiTrack_id"""
_CREATED = """SELECT c.Sm2SequenceContainer_id, t.Name, t.CreateTimeInSecs FROM Sm2SequenceContainer c
              JOIN Sm2Sequence s ON s.Sm2Sequence_id = c.Sm2Sequence_id
              JOIN Sm2Timeline t ON t.Sm2Timeline_id = s.Sm2Timeline_id OR t.Sequence = s.Sm2Sequence_id"""


def libraries() -> list[Path]:
    """The disk libraries Resolve lists, skipping any that aren't there."""
    try:
        lines = DB_LIST.read_text(errors="ignore").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        parts = line.split(":")
        if len(parts) > 2 and parts[-1].strip().upper() == "DISK" and parts[1].startswith("/"):
            p = Path(parts[1])
            if p.is_dir() and p not in out:
                out.append(p)
    return out


def project_files(roots: Optional[Iterable[Path]] = None) -> list[Path]:
    found = []
    for root in (libraries() if roots is None else roots):
        found += [p for p in Path(root).glob("Resolve Projects/Users/*/Projects/**/Project.db")]
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def _num(v: Any) -> float:
    try:
        return float(str(v).split("|")[0]) if v not in (None, "") else 0.0
    except ValueError:
        return 0.0


def merge(ranges: Iterable[tuple[float, float]], slack: float = 1.0) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1] + slack:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def timelines(db: Path) -> list[dict[str, Any]]:
    """Every timeline in a project: its clips in timeline order, newest timeline first."""
    conn = sqlite3.connect(f"file:{quote(str(db))}?mode=ro&immutable=1", uri=True)
    try:
        names = {r[0]: (r[1] or "", _num(r[2])) for r in conn.execute(_CREATED)}
        by: dict[str, list[dict]] = {}
        for name, start, dur, src_in, path, kind, owner, track in conn.execute(_ITEMS):
            by.setdefault(owner, []).append({
                "name": name or "", "file": os.path.basename(unquote(path or "")), "path": path or "",
                "start": _num(start), "frames": _num(dur), "src": _num(src_in),
                "audio": int(kind or 0) == 1, "track": int(track or 0),
            })
    finally:
        conn.close()
    out = [{"name": names.get(k, ("", 0))[0], "created": names.get(k, ("", 0))[1], "clips": sorted(v, key=lambda c: c["start"])}
           for k, v in by.items()]
    return sorted(out, key=lambda t: t["created"], reverse=True)


def is_recording(file_name: str, stem: str) -> bool:
    """783 - bmnr.mp4 comes back from an export as 783 - bmnr_synced+300ms_look2_3daba500.mp4."""
    return bool(stem) and re.match(re.escape(stem) + r"(_synced|_cfr|_look\d|_level_|\.)", file_name) is not None


def finished_timeline(tls: list[dict[str, Any]], stem: str) -> Optional[dict[str, Any]]:
    """The timeline he finished: the newest one that holds most of the talking and isn't an untouched import."""
    best = []
    for t in tls:
        talk = [c for c in t["clips"] if c["audio"] and is_recording(c["file"], stem)]
        if not talk:  # sound detached or missing: fall back to the picture
            talk = [c for c in t["clips"] if not c["audio"] and is_recording(c["file"], stem)]
        spare = sum(1 for c in talk if SAFETY_NET.search(c["name"]))
        frames = sum(c["frames"] for c in talk)
        if len(talk) >= 5 and frames and spare <= 2:
            best.append({**t, "talk": talk, "talk_frames": frames})
    if not best:
        return None
    most = max(t["talk_frames"] for t in best)
    return next(t for t in best if t["talk_frames"] >= most * 0.6)


def graphics(tl: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Our graphics still in the timeline, by cue id."""
    out: dict[str, dict[str, Any]] = {}
    for c in tl["clips"]:
        m = None if c["audio"] else GRAPHIC_FILE.match(c["file"])
        if m:
            out.setdefault(m[1], {"template": m[2], **c})
    return out
