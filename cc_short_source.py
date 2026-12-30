"""Where a Short was cut from, in words Tevis recognises: his video or livestream, and where in it.

A place in a video is counted in the rough cut, so it can be a few seconds off from the one on YouTube.
"""
from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any, Optional

from cc_db import row_to_dict, with_db

_GAP_SEC = 20  # passages closer together than this are one place


def _places(starts_ends: list[tuple[float, float]]) -> list[int]:
    out: list[int] = []
    last = None
    for start, end in sorted(starts_ends):
        if last is None or start - last > _GAP_SEC:
            out.append(int(start))
        last = max(end, last or 0)
    return out


@functools.lru_cache(maxsize=64)
def _cut(job_id: str, changed: str) -> tuple[str, tuple[tuple[float, float, float], ...]]:
    """(file name, the pieces that stayed in as start, end and place in the cut)."""
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT video_filename, timeline_json FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
    clips = (json.loads((row or {}).get("timeline_json") or "null") or {})
    clips = clips.get("clips") or [] if isinstance(clips, dict) else []
    kept = tuple((float(c["src_start"]), float(c["src_end"]), float(c["tl_start"])) for c in clips
                 if all(c.get(k) is not None for k in ("src_start", "src_end", "tl_start")))
    return Path((row or {}).get("video_filename") or "").stem, kept


def _in_video(job_id: str, segments: list[dict]) -> tuple[str, list[int]]:
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT updated_at FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
        card = row_to_dict(conn.execute("SELECT title FROM producer_projects WHERE roughcut_job_id = ? LIMIT 1", (job_id,)).fetchone())
    if not row:
        return (card or {}).get("title") or "", []
    name, kept = _cut(job_id, str(row["updated_at"]))
    spots = []
    for s in segments:
        start, end = float(s["start"]), float(s["end"])
        for a, b, at in kept:
            if a - 0.1 <= start < b:
                spots.append((at + max(0.0, start - a), at + min(end, b) - a))
                break
    return (card or {}).get("title") or name, _places(spots)


def _in_stream(session_id: str, clips: list[str]) -> tuple[str, list[int]]:
    with with_db() as conn:
        row = conn.execute("SELECT video_title FROM sessions WHERE id = ?", (session_id,)).fetchone()
        marks = conn.execute(f"SELECT start_seconds, end_seconds FROM clips WHERE id IN ({','.join('?' * len(clips))})", clips).fetchall() if clips else []
    return (row["video_title"] if row else "") or "", _places([(float(m["start_seconds"] or 0), float(m["end_seconds"] or 0)) for m in marks])


def of(job: dict[str, Any]) -> Optional[dict[str, Any]]:
    """{"kind": "video" | "stream" | "file", "title", "at": seconds in it}, or None when there's nothing worth saying."""
    spec, kind, source_id = job.get("spec") or {}, job.get("source_kind") or "", job.get("source_id") or ""
    title, at, what = "", [], "file"
    if kind == "roughcut":
        what, (title, at) = "video", _in_video(source_id, spec.get("original_segments") or spec.get("segments") or [])
    elif kind in ("live_draft", "clip"):
        clips = [str(c) for c in spec.get("live_clips") or []] or ([source_id] if kind == "clip" else [])
        session_id = source_id
        if kind == "clip":
            with with_db() as conn:
                row = conn.execute("SELECT session_id FROM clips WHERE id = ?", (source_id,)).fetchone()
            session_id = row["session_id"] if row else ""
        what, (title, at) = "stream", _in_stream(session_id, clips)
    title = title or Path(str(spec.get("source_video") or "")).stem
    return {"kind": what, "title": title, "at": at} if title else None
