"""ClipCutter Dual-Source Shorts Miner, Companion Short Assembler & 9:16 Resolve FCPXML Exporter.

Connects BOTH source pipelines into `cc_short_video.compose_vertical_short`:
  1. Studio Long-Form Rough Cuts (`mine_shorts_from_roughcut`):
     Reuses already-kept, WhisperX 20ms-aligned utterances + script context to mine 3-5
     self-contained 38-58s vertical mini-stories with pre-mapped 9:16 Remotion visual beats.
  2. Livestream Clips (`mine_shorts_from_clip`):
     Upgrades 5-min clips with `mlx-whisper` + `cc_align` 20ms word timestamps (cached to
     `<clip>.words.json`), detects 2-host split-screens via `cc_face`, defaults DeepFilterNet3
     voice polish ON, and mines 2-4 standalone Shorts.
  3. Same-Session Companion Shorts (`create_companion_short_job`):
     Turns a freshly recorded 50s Companion Short take—or splices a 5s recorded Hook Bridge onto
     an extracted long-form body segment—straight into a Vertical Short job.
  4. Optional Non-Destructive `1080x1920` DaVinci Resolve `.fcpxml` + synced `.srt` export.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

import cc_factlock as factlock
import cc_glossary as glossary
import cc_names
from cc_config import APP_DIR, load_config
from cc_db import row_to_dict, rows_to_list, with_db, safe_json as _safe_json
from cc_log import log
import cc_work

SHORTS_CACHE_DIR = APP_DIR / "shorts_cache"
SHORTS_OUT_DIR = Path.home() / "ClipCutter_Shorts"
SHORTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

_SHORT_RENDER_STATE: Dict[str, Dict[str, Any]] = {}

SHORT_MINER_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "shorts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "ticker": {"type": "string"},
                    "hook_line": {"type": "string"},
                    "why_standalone": {"type": "string"},
                    "recommended_layout": {"type": "string"},
                    "segments": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "start": {"type": "number"},
                                "end": {"type": "number"},
                                "role": {"type": "string"},
                            },
                            "required": ["start", "end"],
                        },
                    },
                    "banner": {
                        "type": "object",
                        "properties": {
                            "ticker": {"type": "string"},
                            "kicker": {"type": "string"},
                            "headline": {"type": "string"},
                            "badge": {"type": "string"},
                            "sentiment": {"type": "string"},
                        },
                    },
                    "beats": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "start": {"type": "number"},
                                "end": {"type": "number"},
                                "kind": {"type": "string"},
                                "template": {"type": "string"},
                                "props": {"type": "object"},
                            },
                            "required": ["start", "end", "kind"],
                        },
                    },
                    "optional_voice_hook": {"type": "string"},
                },
                "required": ["title", "ticker", "hook_line", "segments", "recommended_layout"],
            },
        }
    },
    "required": ["shorts"],
}


# ---------- Helpers ----------

def _sanitize_slug(raw: str, fallback: str = "SHORT") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", (raw or "").strip()).strip("_")
    return cleaned[:40] or fallback


VALID_SHORT_LIFECYCLE_STAGES = ("active", "scheduled", "posted", "archived", "idea", "passed", "rejected")
_NOT_YET_SHORTS = "COALESCE(lifecycle_stage, '') NOT IN ('idea', 'passed')"  # waiting for Tevis's yes, or got a no


# What is going on around posting an approved Short, until the app closes: {short_id: {"texts": {state, why}, "copy": {name, path}}}
POSTING: Dict[str, Dict[str, Any]] = {}
_PACKAGING_LOCK = threading.Lock()


def _hydrate_short_row(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    out = dict(row)
    out["spec"] = _safe_json(out.get("spec_json"), {})
    out["packaging"] = _safe_json(out.get("packaging_json"), {})
    out["render_meta"] = _safe_json(out.get("render_meta_json"), {})
    out["posted_yt"] = bool(out.get("posted_yt"))
    out["posted_ig"] = bool(out.get("posted_ig"))
    out["posted_tt"] = bool(out.get("posted_tt"))
    out["posted_x"] = bool(out.get("posted_x"))
    out["posting"] = POSTING.get(str(out.get("id"))) or {}
    ls = str(out.get("lifecycle_stage") or "").strip().lower()
    if ls not in VALID_SHORT_LIFECYCLE_STAGES:
        ls = "posted" if (out["posted_yt"] and out["posted_ig"] and out["posted_tt"]) else "active"
    out["lifecycle_stage"] = ls
    return out


# ---------- CRUD for `short_jobs` ----------

def list_short_jobs(
    source_kind: str = "",
    source_id: str = "",
    project_id: str = "",
    lifecycle_stage: str = "",
    limit: int = 80,
) -> List[Dict[str, Any]]:
    clauses: List[str] = []
    params: List[Any] = []
    if source_kind:
        clauses.append("source_kind = ?")
        params.append(source_kind)
    if source_id:
        clauses.append("source_id = ?")
        params.append(source_id)
    if project_id:
        clauses.append("project_id = ?")
        params.append(project_id)
    if lifecycle_stage and lifecycle_stage.strip().lower() in VALID_SHORT_LIFECYCLE_STAGES:
        clauses.append("COALESCE(NULLIF(lifecycle_stage, ''), 'active') = ?")
        params.append(lifecycle_stage.strip().lower())
    else:
        clauses.append(_NOT_YET_SHORTS)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    lim = max(1, min(500, int(limit or 80)))
    params.append(lim)
    with with_db() as conn:
        rows = rows_to_list(
            conn.execute(f"SELECT * FROM short_jobs{where} ORDER BY COALESCE(lifecycle_stage, '') = 'rejected', created_at DESC LIMIT ?", params).fetchall()
        )
    return [_hydrate_short_row(r) for r in rows if r]  # type: ignore[misc]


def short_words(spec: Dict[str, Any], short_id: str) -> List[Dict[str, Any]]:
    """The Short's aligned words; companion Shorts only have them in the cache, after their first render."""
    if spec.get("words"):
        return spec["words"]
    try:
        return json.loads((SHORTS_CACHE_DIR / short_id / "aligned_words.json").read_text(encoding="utf-8")).get("words") or []
    except (OSError, ValueError, AttributeError):
        return []


NEARBY_SEC = 30.0  # how far outside a Short his words still count as being about the same thing


def short_sources(job: Dict[str, Any], cache: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """What backs up a Short's graphics besides its own words: the script, and what he said around it in the recording.

    Passed along as spec["source_text"] while checking or rendering, and never saved with the Short.
    `cache` keeps the rough cuts already read when many Shorts are checked in one go.
    """
    cache = {} if cache is None else cache
    cut_id = job.get("source_id") if job.get("source_kind") == "roughcut" else ""
    scripts = []
    with with_db() as conn:
        if job.get("project_id"):
            row = conn.execute("SELECT roughcut_job_id, script_text FROM producer_projects WHERE id = ?", (job["project_id"],)).fetchone()
            if row:
                scripts.append(row["script_text"] or "")
        if cut_id and cut_id not in cache:
            row = conn.execute("SELECT script_text, analysis_json FROM roughcut_jobs WHERE id = ?", (cut_id,)).fetchone()
            units = _safe_units(row["analysis_json"]) if row else []
            cache[cut_id] = ((row["script_text"] or "") if row else "", units)
    script, units = cache.get(cut_id, ("", []))
    scripts.insert(0, script)
    spans = [(float(s.get("start") or 0), float(s.get("end") or 0)) for s in (job.get("spec") or {}).get("segments") or []]
    near, far = [], []
    for start, end, text in units:
        close = any(end >= a - NEARBY_SEC and start <= b + NEARBY_SEC for a, b in spans)
        (near if close else far).append(text)
    return {"script": "\n\n".join(dict.fromkeys(s.strip() for s in scripts if s.strip())), "near": " ".join(near), "elsewhere": " ".join(far)}


def _safe_units(analysis_json: Any) -> List[Tuple[float, float, str]]:
    try:
        units = json.loads(analysis_json or "{}").get("units") or []
    except (TypeError, ValueError, AttributeError):
        return []
    return [(float(u.get("start") or 0), float(u.get("end") or 0), str(u.get("text") or "")) for u in units if isinstance(u, dict) and u.get("keep", True)]


def short_fact_check(spec: Dict[str, Any], short_id: str, sources: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Which graphics a render would show, keyed by beat id plus `banner` and `text_behind_head`."""
    if sources:
        spec = {**spec, "source_text": sources}
    locked = factlock.lock_short_spec(spec, short_words(spec, short_id))
    items = {str(b.get("id") or f"b{i + 1}"): b.get("fact") for i, b in enumerate(locked["beats"]) if isinstance(b, dict)}
    for name in ("banner", "text_behind_head"):
        block = locked.get(name)
        if isinstance(block, dict) and (name == "banner" or block.get("enabled")):
            items[name] = block.get("fact")
    items = {k: f for k, f in items.items() if f and f["claims"]}
    return {"items": items, "held": sum(1 for f in items.values() if f["verdict"] in factlock.HELD)}


def names_to_check(job: Dict[str, Any]) -> List[Dict[str, str]]:
    """Names in this Short that look misspelled, for Tevis to settle."""
    try:
        return cc_names.to_check(job.get("spec") or {}, job.get("title") or "", short_sources(job).get("script") or "")
    except Exception as e:
        log.warning("Couldn't check the names in a Short: %s", e)
        return []


def spell_names(job: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """(spec, title) with the names that are certain spelled right. A problem here never stops a Short."""
    spec, title = job.get("spec") or {}, job.get("title") or ""
    try:
        spec, title, _ = cc_names.fix(spec, title, short_sources(job).get("script") or "")
    except Exception as e:
        log.warning("Couldn't fix the names in a Short: %s", e)
    return spec, title


def finish_cuts(job: Dict[str, Any]) -> Dict[str, Any]:
    """A Short cut from a livestream, with stutters said once and no word cut off as it ends. A problem here never stops it."""
    import cc_cuts

    spec = job.get("spec") or {}
    if not (spec.get("live_clips") or job.get("source_kind") == "clip"):
        return job
    try:
        return {**job, "spec": {**spec, **cc_cuts.finish_spec(spec)}}
    except Exception as e:
        log.warning("Couldn't finish the cuts of a Short: %s", e)
        return job


def answer_name(short_id: str, wrong: str, right: str) -> Optional[Dict[str, Any]]:
    """His answer about one name. The same word both times means it's right as it is. Remembered for every later video."""
    wrong, right = wrong.strip()[:60], re.sub(r"\s+", " ", right).strip()[:60]
    if not wrong or not right:
        raise ValueError("Type the right spelling first.")
    job = get_short_job(short_id)
    if not job:
        return None
    if wrong == right:
        glossary.mark_right(wrong)
        return job
    glossary.add_mishearing(right, wrong)
    spec, title = cc_names.replace(job["spec"], job["title"], wrong, right)
    return patch_short_job_spec(short_id, {k: v for k, v in spec.items() if v != job["spec"].get(k)}, title=title)


def get_short_job(short_id: str) -> Optional[Dict[str, Any]]:
    with with_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM short_jobs WHERE id = ?", (short_id,)).fetchone())
    job = _hydrate_short_row(row)
    if job:
        job["fact_check"] = short_fact_check(job["spec"], short_id, short_sources(job))
    return job


def create_short_job(
    *,
    source_kind: str,
    source_id: str = "",
    project_id: str = "",
    ticker: str = "",
    title: str = "Untitled Short",
    layout: str = "presenter_cutout",
    matting_mode: str = "rvm",
    spec: Optional[Dict[str, Any]] = None,
    packaging: Optional[Dict[str, Any]] = None,
    lifecycle_stage: str = "active",
) -> Dict[str, Any]:
    sid = f"sh_{uuid.uuid4().hex[:10]}"
    spec_obj = dict(spec or {})
    spec_obj.setdefault("layout", layout)
    spec_obj.setdefault("matting_mode", matting_mode)
    spec_obj, title = spell_names({"source_kind": source_kind, "source_id": source_id, "project_id": project_id, "spec": spec_obj, "title": title or "Untitled Short"})
    with with_db() as conn:
        conn.execute(
            "INSERT INTO short_jobs (id, source_kind, source_id, project_id, ticker, title, layout, matting_mode, "
            "status, progress, status_message, spec_json, packaging_json, lifecycle_stage) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', 0.0, 'Ready to render', ?, ?, ?)",
            (
                sid,
                source_kind,
                source_id,
                project_id,
                (ticker or "").strip().upper()[:16],
                (title or "Untitled Short").strip()[:140],
                layout,
                matting_mode,
                json.dumps(spec_obj),
                json.dumps(packaging or {}),
                lifecycle_stage,
            ),
        )
        conn.commit()
    return get_short_job(sid) or {"id": sid}


def update_short_job(short_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    allowed = {
        "title", "ticker", "layout", "matting_mode", "status", "progress",
        "status_message", "error_text", "spec_json", "packaging_json",
        "render_meta_json", "output_mp4_path", "fcpxml_path", "srt_path",
        "posted_yt", "posted_ig", "posted_tt", "posted_x", "lifecycle_stage", "posted_at",
    }
    updates: Dict[str, Any] = {}
    for k, v in fields.items():
        if k == "spec" and isinstance(v, dict):
            updates["spec_json"] = json.dumps(v)
            if v.get("layout"):
                updates["layout"] = str(v["layout"])
            if v.get("matting_mode"):
                updates["matting_mode"] = str(v["matting_mode"])
        elif k == "packaging" and isinstance(v, dict):
            updates["packaging_json"] = json.dumps(v)
        elif k == "render_meta" and isinstance(v, dict):
            updates["render_meta_json"] = json.dumps(v)
        elif k == "lifecycle_stage":
            ls = str(v or "active").strip().lower()
            if ls in VALID_SHORT_LIFECYCLE_STAGES:
                updates["lifecycle_stage"] = ls
        elif k in allowed:
            updates[k] = int(bool(v)) if k.startswith("posted_") and k != "posted_at" else v
    if not updates:
        return get_short_job(short_id)

    sets = ", ".join(f"{k} = ?" for k in updates.keys()) + ", updated_at = CURRENT_TIMESTAMP"
    if "lifecycle_stage" in updates and "posted_at" not in updates:  # the day he marks it as posted, kept while it stays there
        sets += ", posted_at = " + ("CASE WHEN lifecycle_stage = 'posted' AND COALESCE(posted_at, '') != '' THEN posted_at ELSE CURRENT_TIMESTAMP END"
                                    if updates["lifecycle_stage"] == "posted" else "''")
    vals = list(updates.values()) + [short_id]
    with with_db() as conn:
        conn.execute(f"UPDATE short_jobs SET {sets} WHERE id = ?", vals)
        conn.commit()
    return get_short_job(short_id)


def posted_not_listed(listed: List[str]) -> Dict[str, int]:
    """{"2026-12": 3} for posted Shorts outside a list that was cut off, so the count of a month is always whole."""
    with with_db() as conn:
        rows = conn.execute("SELECT id, strftime('%Y-%m', posted_at, 'localtime') AS month FROM short_jobs WHERE lifecycle_stage = 'posted'").fetchall()
    return dict(Counter(r["month"] or "" for r in rows if r["id"] not in set(listed)))


def short_spoken(job: Dict[str, Any]) -> str:
    """Everything he says in a Short, as one text."""
    spec = job.get("spec") or {}
    said = " ".join(str(w.get("word") or "") for w in spec.get("words") or []).strip()
    return said or str(spec.get("companion_script") or spec.get("hook_line") or job.get("title") or "").strip()


def said_key(job: Dict[str, Any]) -> str:
    """Changes when he says something else in it, so texts written for an earlier cut can be told apart."""
    return hashlib.sha1(short_spoken(job).encode()).hexdigest()[:12]


def merge_packaging(short_id: str, change: Dict[str, Any] | Callable[[Dict[str, Any]], Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Change some of a Short's texts and leave the rest, as several of them can be written at the same time."""
    with _PACKAGING_LOCK:
        job = get_short_job(short_id)
        if not job:
            return None
        now = dict(job.get("packaging") or {})
        return update_short_job(short_id, packaging={**now, **(change(now) if callable(change) else change)})


def _graphics_by_id(spec: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out = {
        str(b.get("id") or f"b{i + 1}"): b
        for i, b in enumerate(spec.get("beats") or []) if isinstance(b, dict)
    }
    for name in ("banner", "text_behind_head"):
        if isinstance(spec.get(name), dict):
            out[name] = factlock.text_block(name, spec[name])
    return out


def approve_short_claims(
    short_id: str, item_id: str, keys: List[str]
) -> Optional[Dict[str, Any]]:
    """Record Tevis's "Keep as written" on a held graphic. Raises ValueError when it can't be approved as is."""
    with with_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT spec_json FROM short_jobs WHERE id = ?", (short_id,)).fetchone()
        if not row:
            return None
        spec = json.loads(row["spec_json"] or "{}")
        item = _graphics_by_id(spec).get(item_id)
        if item is None:
            raise ValueError("That graphic is no longer in this Short.")
        approvals = dict(spec.get("fact_approvals") or {})
        factlock.approve(item, approvals, keys)
        spec["fact_approvals"] = approvals
        conn.execute(
            "UPDATE short_jobs SET spec_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (json.dumps(spec), short_id)
        )
        conn.commit()
    return get_short_job(short_id)


def patch_short_job_spec(
    short_id: str, spec_patch: Dict[str, Any], typed_ids: Optional[List[str]] = None, **fields: Any
) -> Optional[Dict[str, Any]]:
    """Merge top-level spec keys into the stored spec inside one write transaction.

    Callers may send only the keys they changed. Replacing the whole document would erase the
    Short's segments, words and beats, or undo whatever another request saved meanwhile.
    `typed_ids` names the graphics whose text Tevis typed himself; that text counts as approved.
    """
    # Approvals are only ever written by approve_short_claims() and by the typed edits below.
    spec_patch = {k: v for k, v in spec_patch.items() if k != "fact_approvals"}
    with with_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT spec_json FROM short_jobs WHERE id = ?", (short_id,)).fetchone()
        if not row:
            return None
        before = json.loads(row["spec_json"] or "{}")
        spec = {**before, **spec_patch}
        if typed_ids:
            old, new = _graphics_by_id(before), _graphics_by_id(spec)
            spec["names_ok"] = sorted({*(before.get("names_ok") or []), *cc_names.typed(
                [t for i in typed_ids for t in cc_names._texts(old.get(i) or {})], [t for i in typed_ids for t in cc_names._texts(new.get(i) or {})])})
            approvals = dict(spec.get("fact_approvals") or {})
            for item_id in typed_ids:
                if item_id in old and item_id in new:
                    factlock.approve_edits(old[item_id], new[item_id], approvals)
            spec["fact_approvals"] = approvals
        # layout / matting_mode live both on the row and in the spec; an explicit value wins.
        for key in ("layout", "matting_mode"):
            if fields.get(key) and key not in spec_patch:
                spec[key] = fields[key]
        conn.execute(
            "UPDATE short_jobs SET spec_json = ?, layout = COALESCE(NULLIF(?, ''), layout), "
            "matting_mode = COALESCE(NULLIF(?, ''), matting_mode), updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (json.dumps(spec), str(spec.get("layout") or ""), str(spec.get("matting_mode") or ""), short_id),
        )
        conn.commit()
    rest = {k: v for k, v in fields.items() if k not in ("layout", "matting_mode")}
    return update_short_job(short_id, **rest)


def delete_short_job(short_id: str) -> bool:
    with with_db() as conn:
        cur = conn.execute("DELETE FROM short_jobs WHERE id = ?", (short_id,))
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'short_versions'").fetchone():
            conn.execute("DELETE FROM short_versions WHERE short_id = ?", (short_id,))
        conn.commit()
    return cur.rowcount > 0


# ---------- Word Slice Remapping for Multi-Segment / Reordered Shorts ----------

# The stitcher (cc_short_video._extract_stitched_source) drops segments this short or shorter.
# Word remapping must drop exactly the same ones or every later caption drifts.
MIN_STITCH_SEGMENT_SEC = 0.15


def remap_words_for_segments(
    all_words: List[Dict[str, Any]],
    segments: List[Dict[str, float]],
) -> List[Dict[str, Any]]:
    """Map source-timeline 20ms WhisperX words into exact post-stitch Short timeline coordinates."""
    out: List[Dict[str, Any]] = []
    tl_offset = 0.0
    for seg in (segments or []):
        s0 = float(seg.get("start", 0.0))
        s1 = float(seg.get("end", s0))
        dur = max(0.0, s1 - s0)
        if dur <= MIN_STITCH_SEGMENT_SEC:
            continue
        for w in (all_words or []):
            ws = float(w.get("start", 0.0))
            we = float(w.get("end", ws))
            mid = 0.5 * (ws + we)
            if mid < s0 or mid > s1:
                continue
            txt = (w.get("word") or "").strip()
            if not txt:
                continue
            out.append({
                "word": txt,
                "start": round(tl_offset + max(0.0, ws - s0), 3),
                "end": round(tl_offset + min(dur, max(0.04, we - s0)), 3),
            })
        tl_offset += dur
    return out


_WHISPER_HALLUCINATION_PHRASES = (
    ("thanks", "for", "watching"),
    ("thank", "you", "for", "watching"),
    ("please", "subscribe"),
    ("thanks", "for", "listening"),
    ("thank", "you", "for", "listening"),
)


def _strip_whisper_hallucinations(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove known Whisper silence-hallucination artifacts (e.g. 'Thanks for watching!') from word lists."""
    if not words:
        return []
    norms = [re.sub(r"[^a-z0-9]+", "", str(w.get("word") or "").lower()) for w in words]
    drop = [False] * len(words)
    for i in range(len(words)):
        if drop[i]:
            continue
        for phrase in _WHISPER_HALLUCINATION_PHRASES:
            plen = len(phrase)
            if i + plen <= len(words) and tuple(norms[i : i + plen]) == phrase:
                for k in range(i, i + plen):
                    drop[k] = True
                break
    return [w for i, w in enumerate(words) if not drop[i]]


def _is_sentence_terminal(word_txt: str, next_word_txt: str = "") -> bool:
    """True when `word_txt` genuinely ends a sentence (never splits decimals like '$3.' + '5' or '1.' + '6')."""
    wt = (word_txt or "").strip()
    if not wt:
        return False
    if not re.search(r"[.?!][\"')\]]*$", wt):
        return False
    # Never split decimals/numbers split across tokens (e.g. '1' '.' '6' or '$3.' '5')
    nxt = (next_word_txt or "").strip()
    if wt.endswith(".") and (re.match(r"^\.?\d", nxt) or re.match(r"^\$?\d+\.$", wt)):
        return False
    # Common abbreviations
    low = wt.rstrip("\"'.)]").lower()
    if low in ("mr", "mrs", "ms", "dr", "vs", "u.s", "st", "inc", "co", "approx", "est", "e.g", "i.e"):
        return False
    return True


LEADING_FILLER_PHRASES: List[Tuple[str, ...]] = [
    ("so", "now", "let's"),
    ("now", "keep", "in", "mind", "that"),
    ("now", "keep", "in", "mind"),
    ("keep", "in", "mind", "that"),
    ("so", "that's", "the", "high", "level", "news", "around"),
    ("that's", "the", "high", "level", "news", "around"),
    ("so", "that's", "what", "happened", "with"),
    ("and", "once", "the", "applicable", "guarantees", "become", "effective"),
    ("once", "the", "applicable", "guarantees", "become", "effective"),
    ("and", "as", "we", "know"),
    ("as", "we", "know"),
    ("well", "look"),
    ("so", "look"),
    ("and", "overall"),
    ("overall",),
    ("and", "so"),
    ("so",),
    ("now",),
    ("and",),
    ("well",),
    ("um",),
    ("uh",),
]

META_TALK_RE = re.compile(
    r"\b(?:in this video|later on the stream|on the stream|thanks for watching|thank you for watching|"
    r"let me see if i can find|subscribe to the channel|hit the like button|in the comments below|"
    r"welcome back to the channel)\b",
    re.I,
)

DANGLING_OPENER_RE = re.compile(
    r"^(?:their|they|them|this|that|these|those|it|its|he|she|his|her|"
    r"so\s+(?:when|what\s+this|basically|if\s+you)|"
    r"(?:and\s+)?(?:that'?s\s+why|which\s+means|because\s+of\s+this|on\s+top\s+of\s+that)|"
    r"(?:now\s+)?(?:when|if)\s+you\s+look\s+at)\b",
    re.I,
)


def _words_to_sentence_units(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group word timestamps into TRUE complete spoken sentences (V2: merges WhisperX spurious lowercase periods, drops alignment glitches & filler ticks)."""
    cleaned = _strip_whisper_hallucinations(words or [])
    filtered = []
    for w in cleaned:
        txt = (w.get("word") or "").strip()
        if txt:
            filtered.append({"word": txt, "start": float(w["start"]), "end": float(w["end"])})

    units: List[Dict[str, Any]] = []
    cur: List[Dict[str, Any]] = []

    def _flush() -> None:
        nonlocal cur
        if not cur:
            return
        text = " ".join(x["word"] for x in cur).strip()
        dur = float(cur[-1]["end"]) - float(cur[0]["start"])
        norm = re.sub(r"[^a-z0-9\s]+", "", text.lower()).strip()
        if not norm or norm in ("bye", "so", "um", "uh", "yeah", "okay", "ok"):
            cur = []
            return
        # Drop collapsed WhisperX alignment glitches (4+ words squeezed into <0.12s)
        if len(cur) >= 4 and dur < 0.12:
            cur = []
            return
        units.append({
            "uid": len(units),
            "start": round(float(cur[0]["start"]), 3),
            "end": round(float(cur[-1]["end"]), 3),
            "text": text,
            "keep": True,
            "words": list(cur),
            "has_meta": bool(META_TALK_RE.search(text)),
        })
        cur = []

    for w in filtered:
        txt = w["word"]
        if cur:
            gap = float(w["start"]) - float(cur[-1]["end"])
            dur = float(w["end"]) - float(cur[0]["start"])
            prev_word = cur[-1]["word"]
            # WhisperX occasionally drops a spurious period before a lowercase continuation ("entity. would be")
            next_starts_lower = bool(txt and txt[0].islower() and not txt.startswith(("i'", "i ")))
            punct_end = _is_sentence_terminal(prev_word, txt) and not next_starts_lower
            pause_break = gap >= 2.0 or (gap >= 1.15 and not next_starts_lower and len(cur) >= 4)
            long_runon = dur >= 20.0 and (gap >= 0.30 or prev_word.endswith((",", ";", "—", "-")))
            if (punct_end and len(cur) >= 3) or pause_break or long_runon:
                _flush()
        cur.append(w)
    _flush()
    return units


def _trim_leading_filler_start(seg: Dict[str, Any], all_words: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], str]:
    """Trim weak leading filler phrases ('So', 'Now keep in mind that', 'Well look') cleanly off t=0.0s."""
    if not all_words:
        return seg, ""
    s0, s1 = float(seg["start"]), float(seg["end"])
    sw = [
        w for w in all_words
        if 0.5 * (float(w["start"]) + float(w["end"])) >= s0
        and 0.5 * (float(w["start"]) + float(w["end"])) <= s1
    ]
    sw.sort(key=lambda x: float(x["start"]))
    if len(sw) < 4:
        return seg, ""
    norm = [re.sub(r"[^a-z0-9']+", "", (w.get("word") or "").lower()) for w in sw[:9]]
    for phrase in LEADING_FILLER_PHRASES:
        plen = len(phrase)
        if len(sw) - plen >= 3 and tuple(norm[:plen]) == phrase:
            new_start = max(s0, float(sw[plen]["start"]) - 0.04)
            if new_start < s1 - 0.8:
                out = dict(seg)
                out["start"] = round(new_start, 3)
                return out, " ".join(str(w.get("word") or "") for w in sw[:plen])
    return seg, ""


def _ensure_no_dangling_opener_pronoun(
    hook_ids: List[int],
    body_ids: List[int],
    kept_units: List[Dict[str, Any]],
) -> Tuple[List[int], List[int]]:
    """If sentence #1 opens with a dangling pronoun ('Their...', 'This...', 'It...'), prepend the immediately preceding context line."""
    ordered = hook_ids if hook_ids else body_ids
    if not ordered:
        return hook_ids, body_ids
    first_id = ordered[0]
    if first_id <= 0 or first_id >= len(kept_units):
        return hook_ids, body_ids
    first_txt = (kept_units[first_id].get("text") or "").strip()
    if not DANGLING_OPENER_RE.match(first_txt):
        return hook_ids, body_ids
    prev_id = first_id - 1
    if prev_id in set(hook_ids) or prev_id in set(body_ids):
        return hook_ids, body_ids
    prev_u = kept_units[prev_id]
    prev_dur = float(prev_u.get("end", 0.0)) - float(prev_u.get("start", 0.0))
    if prev_u.get("has_meta") or prev_dur > 14.0:
        return hook_ids, body_ids
    if hook_ids:
        return [prev_id] + hook_ids, body_ids
    return hook_ids, [prev_id] + body_ids


# ---------- Story Editor V4 (Tevis Opinion-Backed Take Engine: 4-Beat Formula + Claude Executive Kill Gate) ----------

SHORT_QUALITY_MIN_SCORE = 74

_FALLBACK_SHORTS_PHILOSOPHY = """TEVIS'S 4-BEAT OPINION-BACKED SHORT FORMULA ("Fundamentals of Investing"):
1. CONTEXT-FIRST PREMISE IN SENTENCES 1–2 (WHO / WHAT / WHERE BEFORE ANALYSIS): The first 1–2 sentences MUST clearly state what happened / what this Short is about (the concrete company, deal, news, or filing premise — e.g., "Nvidia gave Amazon a full year to pay for their deal and Meta 90 days to pay back their deal") BEFORE jumping into the analysis! NEVER start halfway through a topic straight on the analysis where a cold viewer has no context and clicks away. Only skip true non-topic fluff (greetings, "welcome back", chat/tax banter, housekeeping, verbal stumbles like "Oh yes, so okay...").
2. WHY IT MATTERS (Data & Mechanism): Immediately after establishing the 1–2 sentence premise, anchor the analysis in concrete numbers, multiples, revenue shifts, SEC filings, or business-model contrast.
3. TEVIS'S TAKE (NON-NEGOTIABLE CORE — Opinion / Judgment / "Where We Go From Here"): Every Short MUST include Tevis's actual opinion, pushback, conviction, or forward-looking prediction. Pure news-headline recitation with ZERO opinion from Tevis = INSTANT KILL.
4. TOPIC-PURE COMPLETE LANDING: Never cut off before Tevis finishes explaining his main point and lands his closing verdict (40s to 165s / <3m all allowed!). The INSTANT his verdict lands and he pivots to another stock, another viewer's chat question, or banter, STOP HARD — NEVER glue unrelated topics together just to pad duration."""

_TOPIC_SHIFT_OPENER_RE = re.compile(
    r"^(?:next\s+question|another\s+question|moving\s+on|let'?s\s+(?:talk|look|move|switch)\s+(?:about|at|to|on)|"
    r"do\s+you\s+think|what\s+do\s+you\s+think|should\s+(?:we|i)\s+(?:buy|sell|hold)|"
    r"is\s+[a-z]+\s+down\s+because|how\s+much\s+of\s+a\s+headwind|can'?t\s+do\s+my\s+taxes|"
    r"thank\s+you\s+for\s+the\s+super\s*chat|appreciate\s+the\s+super\s*chat)\b",
    re.I,
)

_TRAILING_CONJUNCTION_RE = re.compile(
    r"\b(?:and|but|or|because|so|which|that|where|when|while|if|as|than|to|of|for|with|in|on)\s*$",
    re.I,
)

_KNOWN_FINANCE_ENTITIES = (
    "nvidia", "nvda", "nebius", "nbis", "sofi", "robinhood", "hood", "coreweave",
    "tesla", "tsla", "spacex", "apple", "aapl", "amazon", "amzn", "google", "googl",
    "meta", "microsoft", "msft", "broadcom", "avgo", "palantir", "pltr", "amd",
    "dell", "affirm", "apld", "applied digital", "nscale", "micron", "tsmc", "asml",
    "credo", "crdo", "bitmine", "bmnr", "rocket lab", "rklb", "ondas", "onds", "iren",
    "federal reserve", "fed", "bitcoin", "ethereum", "crypto", "openai", "anthropic",
)

_STOPWORDS_SIMPLE = {
    "the", "a", "an", "and", "or", "but", "if", "so", "to", "of", "in", "on", "at",
    "for", "with", "is", "are", "was", "were", "be", "been", "being", "it", "its",
    "this", "that", "these", "those", "they", "them", "their", "we", "our", "you",
    "your", "i", "my", "me", "he", "she", "his", "her", "as", "by", "from", "have",
    "has", "had", "do", "does", "did", "will", "would", "could", "should", "can",
    "just", "like", "really", "very", "more", "most", "some", "about", "into", "out",
    "up", "down", "now", "then", "here", "there", "what", "when", "where", "why", "how",
    "not", "no", "yes", "yeah", "okay", "ok", "well", "think", "going", "gonna", "actually",
}


def _load_shorts_philosophy_rules() -> str:
    """Load Tevis's editable Shorts philosophy doc from NeonProject/brand_engine if available."""
    try:
        cfg = load_config()
        nd = Path(str(cfg.get("neon_project_dir") or "/Users/Tevis_1/Claude Projects/NeonProject"))
        doc = nd / "brand_engine" / "Tevis_Shorts_Philosophy.md"
        if doc.is_file():
            txt = doc.read_text(encoding="utf-8", errors="ignore").strip()
            if len(txt) >= 200:
                return txt[:5500]
    except Exception:
        pass
    return _FALLBACK_SHORTS_PHILOSOPHY


def _rules_and_taste() -> str:
    from cc_short_ideas import taste_block

    return f"{_load_shorts_philosophy_rules()}\n\n{taste_block()}".rstrip()


def _clean_words_for_mining(words: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run Channel Finance Glossary + broken-number merging BEFORE sentence splitting & LLM mining."""
    if not words:
        return []
    try:
        import cc_glossary as gl

        cleaned, _hits = gl.apply_glossary_to_words(words)
        if cleaned:
            return cleaned
    except Exception as e:
        log.debug("Pre-mine glossary cleanup skipped: %s", e)
    return list(words)


def _fmt_mmss(sec: float) -> str:
    s = max(0, int(round(float(sec or 0.0))))
    return f"{s // 60:02d}:{s % 60:02d}"


def _format_units_for_miner(
    units: List[Dict[str, Any]],
    indices: Optional[List[int]] = None,
    id_offset: int = 0,
    max_chars: int = 24000,
    show_pause_cues: bool = True,
) -> Tuple[str, float]:
    """Render numbered transcript lines with [S{id}], MM:SS timestamp, duration, and optional [PAUSE] topic-shift cues (for livestreams)."""
    if indices is None:
        indices = list(range(len(units)))
    lines: List[str] = []
    total_sec = 0.0
    prev_end: Optional[float] = None
    prev_idx: Optional[int] = None
    for idx in indices:
        if idx < 0 or idx >= len(units):
            continue
        u = units[idx]
        s = float(u.get("start", 0.0))
        e = float(u.get("end", s))
        dur = max(0.2, e - s)
        total_sec += dur
        if show_pause_cues and prev_end is not None and prev_idx is not None and idx == prev_idx + 1:
            gap = s - prev_end
            if gap >= 1.8:
                lines.append(f"--- [PAUSE {gap:.1f}s — POSSIBLE TOPIC/Q&A SHIFT] ---")
        flag = " [META-AVOID]" if u.get("has_meta") or META_TALK_RE.search(u.get("text") or "") else ""
        lines.append(f"[S{id_offset + idx}] ({_fmt_mmss(s)} · {dur:4.1f}s){flag} {(u.get('text') or '').strip()}")
        prev_end = e
        prev_idx = idx
    return "\n".join(lines)[:max_chars], total_sec


def _extract_first_last_spoken_sentences(words: List[Dict[str, Any]], fallback_text: str = "") -> Tuple[str, str]:
    """Return (literal_first_sentence, literal_last_sentence) from spoken words so UI & auditor see exact audio bounds."""
    full = " ".join(str(w.get("word") or "").strip() for w in (words or []) if str(w.get("word") or "").strip()).strip()
    if not full:
        full = (fallback_text or "").strip()
    if not full:
        return "", ""
    sents = [s.strip() for s in re.split(r"(?<=[.?!])\s+(?=[A-Z0-9$])", full) if s.strip()]
    if not sents:
        return full[:220], full[-220:]
    return sents[0][:240], sents[-1][:240]


def _compute_dynamic_short_ceiling(total_source_sec: float, requested_count: Optional[int]) -> Tuple[int, bool]:
    """Return (max_shorts_ceiling, is_auto_mode). `count <= 0` or None activates 100% script-driven dynamic count."""
    try:
        req = int(requested_count) if requested_count is not None else 0
    except (TypeError, ValueError):
        req = 0
    if req > 0:
        return max(1, min(12, req)), False
    # Dynamic Auto mode: generous length-aware ceiling so AI decides purely from script quality (0, 1, 2, ... up to ceiling)
    mins = max(0.0, float(total_source_sec) / 60.0)
    if mins < 3.0:
        return 1, True
    if mins < 7.0:
        return 2, True
    if mins < 16.0:
        return 4, True
    if mins < 35.0:
        return 6, True
    if mins < 75.0:
        return 9, True
    return 12, True


def _build_miner_prompt(
    units: List[Dict[str, Any]],
    ticker: str,
    topic: str,
    count: Optional[int],
    is_multi_host: bool,
    source_kind: str,
    id_offset: int = 0,
    chapter_label: str = "",
) -> str:
    """Pass 1 Story Hunter V4: hunts strictly for single-topic, opinion-backed mini-analyses matching Tevis's exact taste."""
    kept = [u for u in units if u.get("keep", True) and (u.get("text") or "").strip()]
    is_rc = str(source_kind or "").strip().lower() == "roughcut"
    transcript_block, total_source_sec = _format_units_for_miner(
        kept[:280], id_offset=id_offset, max_chars=24000, show_pause_cues=not is_rc
    )

    default_layout = "dual_host_stack" if is_multi_host else "presenter_cutout"
    max_shorts, is_auto = _compute_dynamic_short_ceiling(total_source_sec, count)
    scope_note = f" ({chapter_label})" if chapter_label else ""
    philosophy_block = _rules_and_taste()

    if is_auto:
        qty_rule = (
            f"STRICT QUALITY OVER QUANTITY ({total_source_sec / 60:.1f} min{scope_note}): "
            "Read the ENTIRE transcript and select ONLY genuinely strong, standalone, opinion-backed takes! "
            f"Output anywhere from 0 up to {max_shorts} Shorts — returning `[]` is GREAT if this section is pure banter, Q&A housekeeping, or dry news reading with no opinion from Tevis. "
            "NEVER pad a weak fragment or glue two topics together just to return more Shorts!"
        )
    else:
        qty_rule = (
            f"This transcript is {total_source_sec / 60:.1f} minutes{scope_note}. "
            f"Output ONLY genuinely strong, ZERO-OVERLAP, opinion-backed takes (up to max {max_shorts}; "
            "output 0 or 1 if the transcript only contains 0 or 1 real take — NEVER invent weak clips or mix two topics!)."
        )

    return f"""You are the Senior Short-Form Producer for Tevis ("Fundamentals of Investing", @FunOfInvesting).
Current calendar year: 2026 (NEVER backdate recent news to 2025 unless explicitly spoken as 2025).
Your ONLY job in Pass 1 is FINDING TEVIS'S SHARPEST OPINION-BACKED TAKES & EXACT SENTENCE BOUNDARIES (ZERO graphics JSON!).

SOURCE: {source_kind} | Primary Ticker: {ticker or 'Detect from transcript'} | Topic: {topic or 'Investing breakdown'}
QUANTITY RULE: {qty_rule}
DEFAULT LAYOUT: "{default_layout}"

{philosophy_block}

CRITICAL BOUNDARY & SELECTION RULES (ZERO EXCEPTIONS):
1. **MUST HAVE TEVIS'S OPINION / TAKE ("WHERE WE GO FROM HERE"):**
   - Every Short MUST contain Tevis's clear opinion, judgment, contrarian pushback, or forward-looking prediction backed by data/news.
   - If Tevis ONLY reads a headline or earnings press release without giving his own take, **SKIP IT**.
2. **EXACT START — CONTEXT-FIRST PREMISE (1–2 SETUP SENTENCES BEFORE ANALYSIS):**
   - The first 1–2 sentences (`hook_ids`) MUST clearly state **what this Short is about** — naming the company/ticker and the concrete event, deal, or catalyst (e.g., *"Nvidia gave Amazon a full year to pay their deal and Meta 90 days to pay back their deal"*) **BEFORE** going into the analysis!
   - **NEVER start mid-topic** straight on an analysis sentence (*"When you look at receivables..."*, *"So what this tells us..."*) where a cold viewer has no idea what deal or catalyst Tevis is analyzing!
   - Only skip genuine non-topic fluff: greetings, `"welcome back"`, pre-topic chat banter (tax jokes, housekeeping), verbal stumbles (`"Oh yes, so okay..."`), `"we talked yesterday..."`, or unanchored questions without naming the stock.
3. **EXACT END — COMPLETE THE THOUGHT, NEVER CROSS A TOPIC BOUNDARY:**
   - Let Tevis finish explaining his reasoning and land his closing opinion/verdict (38s to 165s / <3 min all allowed — NEVER cut off before he gets to his main point!).
   - The INSTANT he finishes his verdict and switches to another ticker, reads the next viewer's chat question, or jokes with chat, **STOP HARD** — even if the Short is 42s!
4. **ZERO OVERLAP & STRICT ORDER:**
   - `body_ids` MUST be strictly ascending, NEVER duplicate `hook_ids`, and different Shorts MUST share ZERO sentence IDs.
   - Prefer clean chronological flow (`hook_ids` immediately followed by `body_ids`). Never include `[META-AVOID]` lines.

NUMBERED COMPLETE-SENTENCE TRANSCRIPT:
\"\"\"
{transcript_block}
\"\"\"

Return ONLY valid JSON (no markdown fences, no commentary) using this EXACT shape:
{{
  "editorial_decision": "1-2 sentences explaining which opinion-backed takes cleared the bar and what banter/dry-recap sections were skipped",
  "shorts": [
    {{
      "title": "Curiosity / tension Short title (<=45 chars, zero emojis)",
      "ticker": "NVDA",
      "take_summary": "1-sentence statement of Tevis's actual opinion / forward call in this clip",
      "story_angle": "Who/What happened + Why it matters + Tevis's take",
      "recommended_layout": "{default_layout}",
      "hook_ids": [10],
      "body_ids": [11, 12, 13, 14, 15, 16],
      "initial_score": 86,
      "why_standalone": "1-sentence reason a cold viewer immediately understands the news, data, and Tevis's take",
      "narrative_arc": {{
        "hook": "Who/what happened (opening catalyst)",
        "body": "Why it matters (data & mechanism)",
        "closing": "Tevis's take / where we go from here"
      }}
    }}
  ]
}}"""


def _build_script_doctor_prompt(
    drafts: List[Dict[str, Any]],
    kept_units: List[Dict[str, Any]],
    ticker: str,
    source_kind: str = "",
) -> str:
    """Pass 2 Executive Shorts Producer & Script Doctor V4: inspects BEFORE/DRAFT/AFTER context, trims throat-clearing, completes cut-off thoughts, stops hard at topic boundaries, and KILLS weak/no-take clips."""
    philosophy_block = _rules_and_taste()
    show_pauses = str(source_kind or "").strip().lower() != "roughcut"

    draft_blocks: List[str] = []
    for i, d in enumerate(drafts, 1):
        hids = [int(x) for x in (d.get("hook_ids") or []) if isinstance(x, int) and 0 <= x < len(kept_units)]
        bids = [int(x) for x in (d.get("body_ids") or []) if isinstance(x, int) and 0 <= x < len(kept_units)]
        all_ids = hids + bids
        if not all_ids:
            continue
        min_id = min(all_ids)
        max_id = max(all_ids)
        before_ids = list(range(max(0, min_id - 12), min_id))
        after_ids = list(range(max_id + 1, min(len(kept_units), max_id + 13)))

        before_txt, _ = _format_units_for_miner(kept_units, indices=before_ids, max_chars=3200, show_pause_cues=show_pauses) if before_ids else ("(Start of recording)", 0.0)
        draft_txt, draft_spoken_sec = _format_units_for_miner(kept_units, indices=all_ids, max_chars=5200, show_pause_cues=show_pauses)
        after_txt, _ = _format_units_for_miner(kept_units, indices=after_ids, max_chars=3200, show_pause_cues=show_pauses) if after_ids else ("(End of recording)", 0.0)

        est_dur = draft_spoken_sec if not show_pauses else float(d.get("raw_dur", 0.0))
        first_line = kept_units[all_ids[0]].get("text", "").strip()
        last_line = kept_units[all_ids[-1]].get("text", "").strip()
        draft_blocks.append(
            f"================ CANDIDATE #{i}: \"{d.get('title', '')}\" ================\n"
            f"Ticker: {d.get('ticker') or ticker or 'MARKET'} | Est Spoken Dur: {est_dur:.1f}s | hook_ids={hids} | body_ids={bids}\n"
            f"Claimed Take: {d.get('take_summary') or d.get('story_angle') or '(none given)'}\n"
            f"LITERAL FIRST SPOKEN LINE: \"{first_line}\"\n"
            f"LITERAL LAST SPOKEN LINE:  \"{last_line}\"\n"
            f"--- BEFORE CONTEXT (DO NOT INCLUDE BANTER; MUST PREPEND 1-2 CLEAN PREMISE SENTENCES IF DRAFT STARTED MID-TOPIC!) ---\n{before_txt}\n"
            f"--- CURRENT DRAFT SENTENCES ---\n{draft_txt}\n"
            f"--- AFTER CONTEXT (EXTEND ONLY if Tevis hasn't finished his main point/verdict; STOP HARD before any new ticker/chat question/banter!) ---\n{after_txt}"
        )

    return f"""PASS 2 — EXECUTIVE SHORTS PRODUCER & SCRIPT DOCTOR for Tevis ("Fundamentals of Investing", {ticker or 'Markets'}).

You are the FINAL QUALITY GATE auditing {len(draft_blocks)} candidate Shorts.
Tevis has told us his #1 pain point: **too many weak, rambling, multi-topic, or opinion-less takes are getting through.**
Your job is to be RUTHLESS and SURGICAL. You are REWARDED for **KILLING** weak takes (returning 1–3 bangers is 10x better than returning 6 mediocre clips — and returning `shorts: []` is 100% valid if NONE clear the bar!).

{philosophy_block}

SURGICAL AUDIT CHECKLIST (RUN ON EVERY CANDIDATE):
1. **KILL TEST FIRST (Set `verdict: "kill"` if ANY apply):**
   - Does Tevis actually give an **opinion, judgment, or forward prediction** ("where we go from here")? If it's just dry news recitation with zero opinion -> **KILL**.
   - Is it rambling banter, stream housekeeping, or missing essential context ("we talked yesterday", unanchored "What's the core thesis?" with no company mentioned even in BEFORE context)? -> **KILL**.
   - Even after surgical trimming, is the take weak, generic, or forgettable (`score < {SHORT_QUALITY_MIN_SCORE}`)? -> **KILL**.
2. **CONTEXT-FIRST OPENING AUDIT (CRITICAL — DO NOT START MID-TOPIC!):**
   - Read `LITERAL FIRST SPOKEN LINE` as a cold viewer scrolling TikTok/Reels/Shorts!
   - **CHECK FOR MISSING PREMISE / MID-TOPIC START:** Does the draft jump straight into analysis (*"When you look at receivables..."*, *"So what this means..."*) without first telling the viewer **what happened / what this Short is about** (e.g., *"Nvidia gave Amazon a full year to pay and Meta 90 days..."*)?
     - If `BEFORE CONTEXT` contains the 1–2 clean setup/premise sentences that establish the concrete news, deal, or catalyst (with zero banter/greetings), **PREPEND those 1–2 sentences to `hook_ids`** so viewers get crystal-clear context in the first 1–2 sentences BEFORE the analysis!
   - **DROP** ONLY true non-topic fluff at the start: greetings (`"Welcome back"`), unrelated chat banter (taxes, jokes, housekeeping), stumbling (`"Oh yes... so, okay..."`), or `"we talked yesterday"`.
   - If the opener starts with a dangling pronoun (`"They"`, `"It"`, `"This"`) or unnamed question AND `BEFORE CONTEXT` has no clean setup sentence naming the company/premise -> **KILL**.
3. **SMART THOUGHT COMPLETION + HARD TOPIC-BOUNDARY STOP:**
   - Read `LITERAL LAST SPOKEN LINE` and `AFTER CONTEXT`:
     - **If cut off early** before Tevis finishes explaining his data/reasoning or landing his opinion/verdict -> **EXTEND `body_ids`** using `AFTER CONTEXT` until the exact sentence where his verdict lands (up to 165s / <3 min is fine for a single deep thesis!).
     - **If it bled past his verdict** into a new ticker, a new viewer chat question (e.g. "Should we buy APLD?", "Is Nebius down because...?"), or chat jokes (couch cushions, random stocks) -> **TRIM `body_ids`** cleanly right at his closing verdict sentence — even if the Short becomes 40–55s! NEVER pad with unrelated talk!
     - If already >60s and the main opinion has landed cleanly, do NOT add fluff.
4. **100-POINT SCORECARD (BE HONEST — DO NOT INFLATE SCORES):**
   - `take_strength` (0–30): Clear opinion / pushback / "where we go from here" call from Tevis
   - `catalyst_clarity` (0–20): Company + news/question crystal clear in sentence #1
   - `data_backing` (0–20): Specific numbers, filings, multiples, or real business-model mechanics
   - `topic_purity` (0–20): 100% single topic from first word to last word; clean finish; zero topic bleed
   - `hook_punch` (0–10): Immediate scroll-stopping tension/clarity in first 3 seconds
   - `score` = sum of all 5 (0–100). Anything `< {SHORT_QUALITY_MIN_SCORE}` MUST be placed in `killed`, NOT in `shorts`!
5. **STRICT ID HYGIENE:**
   - Keep `body_ids` strictly ascending, never duplicate any ID from `hook_ids`, never reuse IDs across different Shorts, never include `[META-AVOID]` lines.

CANDIDATES TO AUDIT:
{chr(10).join(draft_blocks)}

Return ONLY valid JSON (no markdown fences, no commentary):
{{
  "doctor_fixes": ["Short concrete bullet of each trim, extension, or kill decision"],
  "killed": [
    {{
      "title": "Rejected candidate title",
      "score": 52,
      "reason": "Concrete reason killed (e.g. Pure news readout with zero opinion from Tevis / Mixed W2 tax banter with SoFi)"
    }}
  ],
  "shorts": [
    {{
      "title": "Final sharp title (<=45 chars, zero emojis)",
      "ticker": "{ticker or 'MARKET'}",
      "verdict": "keep",
      "score": 88,
      "score_breakdown": {{
        "take_strength": 27,
        "catalyst_clarity": 18,
        "data_backing": 17,
        "topic_purity": 18,
        "hook_punch": 8
      }},
      "take_summary": "1-sentence distillation of Tevis's actual opinion / forward call",
      "story_angle": "Who/What + Why it matters + Tevis's take",
      "recommended_layout": "presenter_cutout",
      "hook_ids": [10],
      "body_ids": [11, 12, 13, 14, 15, 16],
      "why_standalone": "1-sentence reason this stands completely on its own",
      "narrative_arc": {{
        "hook": "Opening Who/What catalyst",
        "body": "Data & mechanism",
        "closing": "Tevis's verdict / where we go from here"
      }}
    }}
  ]
}}"""


def _unit_clamped_bounds(kept_units: List[Dict[str, Any]], i0: int, i1: int) -> Tuple[float, float]:
    """Compute exact [t0, t1] for kept_units[i0..i1] with clean breath padding that NEVER bleeds into adjacent sentences."""
    raw_t0 = float(kept_units[i0]["start"])
    raw_t1 = float(kept_units[i1]["end"])
    prev_end = float(kept_units[i0 - 1]["end"]) if i0 > 0 else 0.0
    next_start = float(kept_units[i1 + 1]["start"]) if (i1 + 1) < len(kept_units) else (raw_t1 + 0.25)
    t0 = max(0.0, raw_t0 - 0.05)
    if i0 > 0 and prev_end < raw_t0:
        t0 = max(t0, 0.5 * (prev_end + raw_t0))
    t1 = raw_t1 + 0.14
    if (i1 + 1) < len(kept_units) and next_start > raw_t1:
        t1 = min(t1, raw_t1 + min(0.14, max(0.02, 0.5 * (next_start - raw_t1))))
    elif (i1 + 1) < len(kept_units):
        t1 = raw_t1
    return round(t0, 3), round(t1, 3)


def _extract_raw_segments(
    raw: Dict[str, Any],
    units: Optional[List[Dict[str, Any]]] = None,
    all_words: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Extract clean segment spans from an LLM Short dict, prioritizing V3 `hook_ids`/`body_ids`, then `unit_ranges`, then snapped float timestamps."""
    kept_units = [u for u in (units or []) if u.get("keep", True) and (u.get("text") or "").strip()]
    clean_segs: List[Dict[str, Any]] = []

    # 0. V3 Primary Path: exact sentence-ID arrays (`hook_ids` + strictly ascending `body_ids`) with automatic pronoun guard!
    raw_hids = raw.get("hook_ids")
    raw_bids = raw.get("body_ids")
    if (isinstance(raw_hids, list) or isinstance(raw_bids, list)) and kept_units:
        max_uid = len(kept_units) - 1
        hook_ids: List[int] = []
        for x in (raw_hids or []):
            try:
                xi = int(x)
                if 0 <= xi <= max_uid and xi not in hook_ids:
                    hook_ids.append(xi)
            except (TypeError, ValueError):
                continue
        body_set = set(hook_ids)
        body_ids_raw: List[int] = []
        for x in (raw_bids or []):
            try:
                xi = int(x)
                if 0 <= xi <= max_uid and xi not in body_set:
                    body_set.add(xi)
                    body_ids_raw.append(xi)
            except (TypeError, ValueError):
                continue
        body_ids = sorted(body_ids_raw)
        hook_ids, body_ids = _ensure_no_dangling_opener_pronoun(hook_ids, body_ids, kept_units)
        ordered = [(sid, "hook") for sid in hook_ids] + [(sid, "body") for sid in body_ids]
        if ordered:
            r0 = r1 = role = None
            for sid, r in ordered:
                if r0 is None:
                    r0 = r1 = sid
                    role = r
                elif sid == r1 + 1:
                    r1 = sid
                    if r != role:
                        role = "story"
                else:
                    t0, t1 = _unit_clamped_bounds(kept_units, r0, r1)
                    if t1 > t0 + 0.35:
                        clean_segs.append({"start": t0, "end": t1, "role": role})
                    r0 = r1 = sid
                    role = r
            if r0 is not None:
                t0, t1 = _unit_clamped_bounds(kept_units, r0, r1)
                if t1 > t0 + 0.35:
                    clean_segs.append({"start": t0, "end": t1, "role": role})

    # 1. Legacy Path: exact sentence-index ranges (`unit_ranges`) -> mathematically impossible to cut mid-sentence!
    raw_ur = raw.get("unit_ranges") or raw.get("sentence_ranges") or []
    if not clean_segs and isinstance(raw_ur, list) and kept_units:
        for r in raw_ur[:4]:
            if not isinstance(r, dict):
                continue
            try:
                i0 = int(r.get("start_id", r.get("start_unit", -1)))
                i1 = int(r.get("end_id", r.get("end_unit", i0)))
            except (TypeError, ValueError):
                continue
            if i0 < 0 or i0 >= len(kept_units):
                continue
            i1 = max(i0, min(len(kept_units) - 1, i1))
            t0, t1 = _unit_clamped_bounds(kept_units, i0, i1)
            if t1 > t0 + 0.5:
                role = str(r.get("act") or r.get("role") or "story").strip().lower()
                clean_segs.append({"start": t0, "end": t1, "role": role})

    # 2. Fallback path: raw float timestamps (`segments` / `clips` / top-level `start`/`end`) -> snap to complete sentence units!
    if not clean_segs:
        raw_segs = raw.get("segments") or raw.get("clips") or raw.get("spans") or []
        parsed_floats: List[Dict[str, Any]] = []
        if isinstance(raw_segs, list):
            for s in raw_segs[:4]:
                if not isinstance(s, dict):
                    continue
                try:
                    t0 = max(0.0, float(s.get("start", s.get("start_sec", s.get("start_time", 0.0)))))
                    t1 = float(s.get("end", s.get("end_sec", s.get("end_time", 0.0))))
                except (TypeError, ValueError):
                    continue
                if t1 > t0 + 0.5:
                    parsed_floats.append({"start": round(t0, 2), "end": round(t1, 2), "role": str(s.get("role") or "story")})
        if not parsed_floats:
            try:
                t0 = max(0.0, float(raw.get("start", raw.get("start_sec", raw.get("start_time", 0.0)))))
                t1 = float(raw.get("end", raw.get("end_sec", raw.get("end_time", 0.0))))
                if t1 > t0 + 5.0:
                    parsed_floats.append({"start": round(t0, 2), "end": round(t1, 2), "role": "story"})
            except (TypeError, ValueError):
                pass

        if kept_units and parsed_floats:
            for seg in parsed_floats:
                s0, s1 = seg["start"], seg["end"]
                start_idx: Optional[int] = None
                end_idx: Optional[int] = None
                for ui, u in enumerate(kept_units):
                    us, ue = float(u["start"]), float(u["end"])
                    if ue <= s0 + 0.15:
                        continue
                    if start_idx is None:
                        if s0 - us <= 3.5 or us >= s0 - 0.5:
                            start_idx = ui
                        else:
                            continue
                    if us < s1 - 0.15:
                        end_idx = ui
                    elif us >= s1:
                        break
                if start_idx is not None and end_idx is not None and end_idx >= start_idx:
                    t0, t1 = _unit_clamped_bounds(kept_units, start_idx, end_idx)
                    if t1 > t0 + 0.5:
                        clean_segs.append({"start": t0, "end": t1, "role": seg["role"]})
                        continue
                clean_segs.append(seg)
        else:
            clean_segs = parsed_floats

    # Merge touching chronological segments (<= 0.45s gap) while preserving out-of-order Cold Open hooks!
    merged: List[Dict[str, Any]] = []
    for seg in clean_segs:
        if merged and seg["start"] >= merged[-1]["start"] and seg["start"] <= merged[-1]["end"] + 0.45:
            merged[-1]["end"] = round(max(merged[-1]["end"], seg["end"]), 3)
        else:
            merged.append(dict(seg))

    # Word-level leading filler trim off t=0.0s ("So...", "Now keep in mind that...")
    if merged and all_words:
        merged[0], _trimmed = _trim_leading_filler_start(merged[0], all_words)
    return merged


def _spans_overlap_ratio(segs_a: List[Dict[str, Any]], segs_b: List[Dict[str, Any]]) -> float:
    """Return fraction (0..1) of the shorter Short's timeline that overlaps with another Short."""
    dur_a = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in segs_a)
    dur_b = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in segs_b)
    denom = min(dur_a, dur_b)
    if denom <= 0.1:
        return 0.0
    ov = 0.0
    for a in segs_a:
        for b in segs_b:
            inter = min(float(a["end"]), float(b["end"])) - max(float(a["start"]), float(b["start"]))
            if inter > 0:
                ov += inter
    return min(1.0, ov / denom)


def _extract_entities_lower(text: str) -> set:
    low = (text or "").lower()
    found = set()
    for ent in _KNOWN_FINANCE_ENTITIES:
        if re.search(rf"\b{re.escape(ent)}\b", low):
            found.add(ent)
    return found


def _content_tokens_lower(text: str) -> set:
    toks = set(re.findall(r"[a-z]{3,}", (text or "").lower()))
    return toks - _STOPWORDS_SIMPLE


def _extend_short_segments_to_target(
    segs: List[Dict[str, Any]],
    units: List[Dict[str, Any]],
    occupied_spans: List[List[Dict[str, Any]]],
    min_raw_sec: float = 48.0,
    max_raw_sec: float = 165.0,
) -> List[Dict[str, Any]]:
    """Topic-pure thought completion: finishes cut-off thoughts (<50s or dangling clause) WITHOUT ever crossing a topic/Q&A boundary."""
    kept_units = [u for u in (units or []) if u.get("keep", True) and (u.get("text") or "").strip()]
    if not segs or not kept_units:
        return segs
    out = [dict(s) for s in segs]
    cur_dur = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in out)

    # Collect existing spoken text & entities in this Short so we never bleed into an unrelated ticker/topic
    cur_texts: List[str] = []
    for seg in out:
        s0, s1 = float(seg["start"]), float(seg["end"])
        for u in kept_units:
            um = 0.5 * (float(u["start"]) + float(u["end"]))
            if s0 <= um <= s1:
                cur_texts.append((u.get("text") or "").strip())
    cur_joined = " ".join(cur_texts)
    cur_entities = _extract_entities_lower(cur_joined)
    cur_tokens = _content_tokens_lower(cur_joined)
    last_text = cur_texts[-1] if cur_texts else ""
    ends_mid_clause = bool(last_text and (_TRAILING_CONJUNCTION_RE.search(last_text) or not re.search(r"[.?!][\"')\]]*$", last_text)))

    # If Short is already >= 60s and ends on a clean sentence, NEVER pad it further!
    if cur_dur >= 60.0 and not ends_mid_clause:
        return out
    if cur_dur >= min_raw_sec and not ends_mid_clause:
        return out

    last_end = float(out[-1]["end"])
    added_sentences = 0
    max_extra_sentences = 1 if cur_dur >= 55.0 else 3

    for ui, u in enumerate(kept_units):
        if added_sentences >= max_extra_sentences:
            break
        if cur_dur >= 60.0 and not ends_mid_clause:
            break
        if u.get("has_meta"):
            break
        us, ue = float(u["start"]), float(u["end"])
        if us < last_end - 0.25:
            continue
        gap = us - last_end
        # A 1.25s+ pause in a livestream strongly signals a chat/topic shift -> STOP HARD!
        if gap > (0.85 if ends_mid_clause and cur_dur >= 55.0 else 1.25):
            break
        nxt_txt = (u.get("text") or "").strip()
        if not nxt_txt:
            continue
        # Hard topic-shift & chat-question guards
        if _TOPIC_SHIFT_OPENER_RE.match(nxt_txt):
            break
        nxt_entities = _extract_entities_lower(nxt_txt)
        if nxt_entities and cur_entities and not (nxt_entities & cur_entities):
            # Introduces a brand-new stock/company not discussed in this Short -> topic boundary!
            break
        if nxt_txt.endswith("?") and not ends_mid_clause and (not cur_entities or (nxt_entities and not (nxt_entities & cur_entities))):
            # Viewer chat question starting a new subject -> never end a Short on an unanswered question!
            break
        # Require genuine lexical/pronoun continuity unless we're finishing a literal dangling clause
        if not ends_mid_clause:
            nxt_tokens = _content_tokens_lower(nxt_txt)
            starts_continuation = bool(re.match(r"^(?:so|and|but|because|that|this|they|their|it|its|which|if|when|as|while|however|therefore|ultimately)\b", nxt_txt, re.I))
            has_overlap = bool((nxt_tokens & cur_tokens) or (nxt_entities & cur_entities))
            if not (has_overlap or starts_continuation):
                break

        _, clamped_end = _unit_clamped_bounds(kept_units, ui, ui)
        add_dur = clamped_end - last_end
        if add_dur <= 0.1:
            continue
        if cur_dur + add_dur > max_raw_sec:
            break
        cand_seg = [{"start": last_end, "end": clamped_end}]
        if any(_spans_overlap_ratio(cand_seg, occ) > 0.15 for occ in occupied_spans):
            break

        out[-1]["end"] = clamped_end
        last_end = out[-1]["end"]
        cur_dur += add_dur
        added_sentences += 1
        cur_entities |= nxt_entities
        cur_tokens |= _content_tokens_lower(nxt_txt)
        ends_mid_clause = bool(_TRAILING_CONJUNCTION_RE.search(nxt_txt) or not re.search(r"[.?!][\"')\]]*$", nxt_txt))
        if cur_dur >= min_raw_sec and not ends_mid_clause:
            break
    return out


def _call_shorts_gemini_json(
    prompt: str,
    api_key: str,
    *,
    models: List[str],
    thinking_budget: int = 1024,
    temperature: float = 0.30,
    timeout_sec: int = 65,
) -> Tuple[Dict[str, Any], str]:
    """Dedicated Shorts Producer Gemini caller with real thinking enabled & disciplined editorial temperature."""
    import urllib.error
    import urllib.request
    import cc_title_lab as tlab

    seen: List[str] = []
    last_err = "Gemini Shorts request failed"
    for mdl in models:
        if not mdl or mdl in seen:
            continue
        seen.append(mdl)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
        gen_cfg: Dict[str, Any] = {
            "temperature": float(temperature),
            "responseMimeType": "application/json",
            "maxOutputTokens": 8192,
        }
        if "lite" not in mdl.lower() and thinking_budget > 0:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": int(thinking_budget)}
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen_cfg}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            parsed = tlab._extract_json_obj(text)
            if parsed:
                return parsed, f"Gemini ({mdl})"
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")[:200]
            last_err = f"Gemini HTTP {e.code}: {err_body}"
            if e.code in (401, 403):
                raise RuntimeError(last_err)
        except Exception as e:
            last_err = str(e)
    raise RuntimeError(last_err)


def _call_short_miner_llm(
    prompt: str,
    units: Optional[List[Dict[str, Any]]] = None,
    *,
    tier: str = "discover",
    allow_empty_shorts: bool = False,
    plan_only: bool = False,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """2-tier Shorts Producer LLM router (plan_only: his Claude plan and nothing else, or cc_live_shorts.PlanAway):
    - `tier="editorial"` (Pass 2 Executive Producer / single-video discovery): Claude Paid Sub CLI -> Anthropic API -> OpenAI API -> Gemini Pro (thinking=2048) -> Gemini Flash (thinking=1024) -> Codex -> AGY.
    - `tier="discover"` (parallel multi-chapter scan on long 2h streams): Gemini Flash (thinking=1024) -> Claude API -> OpenAI API -> Claude CLI -> Codex -> AGY.
    """
    import cc_live_shorts as live
    import cc_title_lab as tlab

    cfg = load_config()
    keys = tlab._get_provider_keys(cfg)

    cbin = tlab._find_cli_bin("claude", [cfg.get("claude_bin") or ""])
    claude_cli_ok = bool(cbin and tlab._is_claude_cli_logged_in(cbin))
    codex_bin = tlab._find_cli_bin("codex", [cfg.get("codex_bin") or ""])
    codex_cli_ok = bool(codex_bin and tlab._is_codex_cli_logged_in(codex_bin))
    agy_bin = tlab._find_cli_bin("agy", [cfg.get("agy_bin") or ""])

    attempts: List[Tuple[str, Callable[[], Tuple[Dict[str, Any], str]]]] = []
    if plan_only:
        attempts.append(("claude_plan", lambda: live.plan_json(prompt, SHORT_MINER_SCHEMA)))
    elif tier == "editorial":
        # Quality-first editorial brain: Claude Paid Sub / Sonnet first, then GPT-4.1, then Gemini Pro with thinking!
        if claude_cli_ok:
            attempts.append(("claude_cli", lambda: tlab._call_claude_cli_json(prompt, SHORT_MINER_SCHEMA, cbin, timeout_sec=95)))
        if keys.get("claude"):
            attempts.append(("claude_api", lambda: tlab._call_anthropic_api_json(prompt, keys["claude"], cfg.get("title_lab_claude_model") or "")))
        if keys.get("openai"):
            attempts.append(("openai_api", lambda: tlab._call_openai_api_json(prompt, keys["openai"], cfg.get("title_lab_openai_model") or "gpt-4.1")))
        if keys.get("gemini"):
            attempts.append((
                "gemini_pro",
                lambda: _call_shorts_gemini_json(
                    prompt,
                    keys["gemini"],
                    models=["gemini-pro-latest", "gemini-2.5-pro", cfg.get("title_lab_gemini_model") or "gemini-3.5-flash", "gemini-flash-latest"],
                    thinking_budget=2048,
                    temperature=0.25,
                    timeout_sec=75,
                ),
            ))
        if codex_cli_ok:
            attempts.append(("codex_cli", lambda: tlab._call_codex_cli_json(prompt, codex_bin)))
        if agy_bin:
            attempts.append(("agy_cli", lambda: tlab._call_agy_json(prompt, SHORT_MINER_SCHEMA, agy_bin)))
    else:
        # Fast parallel chapter discovery with real thinking enabled (no zero-thinking hallucinations!)
        if keys.get("gemini"):
            attempts.append((
                "gemini_think",
                lambda: _call_shorts_gemini_json(
                    prompt,
                    keys["gemini"],
                    models=[cfg.get("title_lab_gemini_model") or "gemini-3.5-flash", "gemini-2.5-flash", "gemini-flash-latest", "gemini-pro-latest"],
                    thinking_budget=1024,
                    temperature=0.35,
                    timeout_sec=60,
                ),
            ))
        if keys.get("claude"):
            attempts.append(("claude_api", lambda: tlab._call_anthropic_api_json(prompt, keys["claude"], cfg.get("title_lab_claude_model") or "")))
        if keys.get("openai"):
            attempts.append(("openai_api", lambda: tlab._call_openai_api_json(prompt, keys["openai"], cfg.get("title_lab_openai_model") or "gpt-4.1")))
        if claude_cli_ok:
            attempts.append(("claude_cli", lambda: tlab._call_claude_cli_json(prompt, SHORT_MINER_SCHEMA, cbin, timeout_sec=90)))
        if codex_cli_ok:
            attempts.append(("codex_cli", lambda: tlab._call_codex_cli_json(prompt, codex_bin)))
        if agy_bin:
            attempts.append(("agy_cli", lambda: tlab._call_agy_json(prompt, SHORT_MINER_SCHEMA, agy_bin)))

    for name, fn in attempts:
        try:
            data, model_lbl = fn()
            if not isinstance(data, dict):
                continue
            cand_list = data.get("shorts")
            if not isinstance(cand_list, list):
                for alias in ("clips", "candidates", "items"):
                    if isinstance(data.get(alias), list):
                        cand_list = data[alias]
                        data["shorts"] = cand_list
                        break
            if isinstance(cand_list, list):
                has_valid = any(isinstance(x, dict) and _extract_raw_segments(x, units) for x in cand_list)
                if has_valid:
                    return data, model_lbl
                # Intentional empty-list rejection (e.g. pure banter chapter or Pass 2 killed all weak candidates)
                if allow_empty_shorts and len(cand_list) == 0 and (
                    isinstance(data.get("killed"), list)
                    or isinstance(data.get("doctor_fixes"), list)
                    or bool(str(data.get("editorial_decision") or "").strip())
                ):
                    return data, model_lbl
            log.warning("Short miner provider %s returned JSON with 0 valid timed segments; falling through", name)
        except live.PlanAway:
            raise
        except Exception as e:
            log.info("Short miner provider %s skipped: %s", name, str(e)[:140])
            continue
    if plan_only:
        raise live.PlanAway("Its answer couldn't be used.")
    return None, ""


def _heuristic_mine_shorts(
    units: List[Dict[str, Any]],
    ticker: str,
    topic: str,
    count: Optional[int] = 0,
    is_multi_host: bool = False,
) -> List[Dict[str, Any]]:
    """Deterministic offline fallback: scores non-overlapping 55-74s windows by numeric & conviction density."""
    kept = [u for u in units if u.get("keep", True) and (u.get("text") or "").strip()]
    if not kept:
        return []
    total_sec = sum(max(0.0, float(u.get("end", 0.0)) - float(u.get("start", 0.0))) for u in kept)
    max_picks, is_auto = _compute_dynamic_short_ceiling(total_sec, count)
    if is_auto:
        max_picks = min(max_picks, 4)

    # Build candidate complete-sentence contiguous windows (~60-120s raw — all 3 platforms allow up to 3 minutes!)
    cands: List[Tuple[float, float, float, str, int, int]] = []
    for i in range(len(kept)):
        t0 = float(kept[i]["start"])
        j = i
        while j + 1 < len(kept) and (float(kept[j + 1]["end"]) - t0) <= 120.0:
            j += 1
        t1 = float(kept[j]["end"])
        dur = t1 - t0
        if dur < 22.0 and len(kept) > 3:
            continue
        txt = " ".join(u["text"].strip() for u in kept[i : j + 1])
        nums = len(re.findall(r"(?:\$\d|\d+%|\d+\s*(?:billion|million|trillion|x\b))", txt, re.I))
        hooks = len(re.findall(r"\b(?:bought|sold|ceo|earnings|mispriced|discount|crash|growth|backlog|margin|deal|short|merger)\b", txt, re.I))
        tk_bonus = 3.0 if (ticker and ticker.lower() in txt.lower()) else 0.0
        dur_score = 6.0 if 55.0 <= dur <= 125.0 else (3.5 if dur >= 46.0 else 0.5)
        score = nums * 2.2 + hooks * 1.5 + tk_bonus + dur_score
        cands.append((score, t0, t1, txt, i, j))

    if not cands:
        t0, t1 = float(kept[0]["start"]), min(float(kept[-1]["end"]), float(kept[0]["start"]) + 50.0)
        cands = [(1.0, t0, t1, " ".join(u["text"] for u in kept), 0, len(kept) - 1)]

    cands.sort(key=lambda x: x[0], reverse=True)
    picked: List[Dict[str, Any]] = []
    used_spans: List[Tuple[float, float]] = []
    tk = (ticker or "MARKET").upper()
    default_layout = "dual_host_stack" if is_multi_host else "presenter_cutout"

    for _score, t0, t1, txt, _i, _j in cands:
        if any(min(t1, u1) - max(t0, u0) > 8.0 for u0, u1 in used_spans):
            continue
        used_spans.append((t0, t1))
        dur = max(1.0, round(t1 - t0, 2))
        first_sent = re.split(r"(?<=[.?!])\s+", txt.strip())[0][:90]
        short_title = f"{tk}: {topic[:34]}".strip(": ") if topic else f"{tk} Key Breakdown #{len(picked) + 1}"
        mid = round(dur * 0.45, 1)
        picked.append({
            "title": short_title[:48],
            "ticker": tk,
            "hook_line": first_sent,
            "why_standalone": "High numeric/thesis density window selected automatically.",
            "recommended_layout": default_layout,
            "segments": [{"start": round(t0, 2), "end": round(t1, 2), "role": "story"}],
            "banner": {
                "ticker": tk if tk != "MARKET" else "",
                "kicker": "KEY TAKEAWAY",
                "headline": short_title[:38].upper(),
                "badge": "BREAKDOWN",
                "sentiment": "gold",
                "enterSec": 0.0,
                "exitSec": 4.5,
            },
            "beats": [
                {
                    "id": "b1",
                    "start": 0.0,
                    "end": mid,
                    "kind": "motion",
                    "template": "short_stock_trace",
                    "props": {
                        "ticker": tk if tk != "MARKET" else "SPY",
                        "timeframe": "1Y",
                        "headline": short_title[:36],
                        "callout": "1Y Price Action",
                    },
                },
                {
                    "id": "b2",
                    "start": mid,
                    "end": dur,
                    "kind": "motion",
                    "template": "short_stat_punch",
                    "props": {
                        "ticker": tk if tk != "MARKET" else "",
                        "kicker": "INVESTOR LOGIC",
                        "headline": first_sent[:42],
                        "prefix": "",
                        "statNumber": 1,
                        "suffix": " KEY",
                        "statUnit": "Core Takeaway",
                        "sentiment": "gold",
                    },
                },
            ],
            "optional_voice_hook": "",
        })
        if len(picked) >= max_picks:
            break
    return picked


def _normalize_mined_short(
    raw: Dict[str, Any],
    *,
    source_video: str,
    all_words: List[Dict[str, Any]],
    fallback_ticker: str,
    is_multi_host: bool,
    clean_voice: bool,
    units: Optional[List[Dict[str, Any]]] = None,
    occupied_spans: Optional[List[List[Dict[str, Any]]]] = None,
) -> Dict[str, Any]:
    import cc_short_video as sv

    tk = re.sub(r"[^A-Za-z0-9.-]", "", str(raw.get("ticker") or fallback_ticker or "").upper())[:12]
    layout = str(raw.get("recommended_layout") or ("dual_host_stack" if is_multi_host else "presenter_cutout")).strip().lower()
    if layout not in sv.VALID_SHORT_LAYOUTS:
        layout = "dual_host_stack" if is_multi_host else "presenter_cutout"

    clean_segs = _extract_raw_segments(raw, units=units, all_words=all_words)
    if not clean_segs:
        return {}

    # Topic-pure thought completion ONLY (finishes cut-off <48s thoughts or trailing clauses; never crosses topic shifts!)
    if units:
        clean_segs = _extend_short_segments_to_target(
            clean_segs,
            units,
            occupied_spans=occupied_spans or [],
            min_raw_sec=48.0,
            max_raw_sec=165.0,
        )

    total_dur = round(sum(s["end"] - s["start"] for s in clean_segs), 2)
    cleaned_all_words = _strip_whisper_hallucinations(all_words)
    remapped_words = remap_words_for_segments(cleaned_all_words, clean_segs)

    # Derive literal spoken opener & closer sentences directly from audio words (or unit text fallback)
    unit_fallback_txt = ""
    if not remapped_words and units:
        kept_u = [u for u in units if u.get("keep", True) and (u.get("text") or "").strip()]
        u_parts: List[str] = []
        for seg in clean_segs:
            s0, s1 = float(seg["start"]), float(seg["end"])
            for u in kept_u:
                um = 0.5 * (float(u["start"]) + float(u["end"]))
                if s0 <= um <= s1:
                    u_parts.append((u.get("text") or "").strip())
        unit_fallback_txt = " ".join(u_parts)
    spoken_first, spoken_last = _extract_first_last_spoken_sentences(remapped_words, fallback_text=unit_fallback_txt)

    # Parse editorial scorecard if supplied by Producer V4
    raw_score = raw.get("score", raw.get("initial_score"))
    editorial_score: Optional[int] = None
    if raw_score is not None and raw_score != "":
        try:
            editorial_score = max(0, min(100, int(round(float(raw_score)))))
        except (TypeError, ValueError):
            editorial_score = None
    raw_bd = raw.get("score_breakdown") if isinstance(raw.get("score_breakdown"), dict) else {}
    score_breakdown: Dict[str, int] = {}
    for bk in ("take_strength", "catalyst_clarity", "data_backing", "topic_purity", "hook_punch"):
        if bk in raw_bd:
            try:
                score_breakdown[bk] = max(0, int(round(float(raw_bd[bk]))))
            except (TypeError, ValueError):
                pass
    if editorial_score is None and score_breakdown:
        editorial_score = max(0, min(100, sum(score_breakdown.values())))

    take_summary = str(raw.get("take_summary") or raw.get("story_angle") or "").strip()

    raw_banner = raw.get("banner") if isinstance(raw.get("banner"), dict) else {}
    banner = {
        "ticker": str(raw_banner.get("ticker") or tk).replace("$", "").upper(),
        "kicker": str(raw_banner.get("kicker") or "KEY BREAKDOWN").upper()[:30],
        "headline": str(raw_banner.get("headline") or raw.get("title") or "MARKET TAKEAWAY").upper()[:46],
        "badge": str(raw_banner.get("badge") or "").upper()[:20],
        "sentiment": str(raw_banner.get("sentiment") or "gold").lower(),
        "enterSec": float(raw_banner.get("enterSec") or 0.0),
        "exitSec": float(raw_banner.get("exitSec") or min(4.8, total_dur)),
    }

    clean_beats: List[Dict[str, Any]] = []
    for idx, b in enumerate((raw.get("beats") or [])[:6]):
        if not isinstance(b, dict):
            continue
        bs = max(0.0, float(b.get("start", 0.0)))
        be = min(total_dur, float(b.get("end", total_dur)))
        if be <= bs + 0.8:
            continue
        kind = str(b.get("kind") or "motion").strip().lower()
        tpl = str(b.get("template") or "short_stat_punch").strip()
        if kind == "motion" and tpl not in sv.VALID_SHORT_TEMPLATES:
            tpl = "short_stat_punch"
        clean_beats.append({
            "id": str(b.get("id") or f"b{idx + 1}"),
            "start": round(bs, 2),
            "end": round(be, 2),
            "kind": kind,
            "template": tpl,
            "props": b.get("props") if isinstance(b.get("props"), dict) else {},
        })

    # Guard against LLM returning overlapping full-duration beats (e.g. all 3 at 0..60s): spread cleanly sequentially!
    if len(clean_beats) > 1:
        has_overlap = any(
            clean_beats[i]["start"] < clean_beats[i - 1]["end"] - 0.5
            for i in range(1, len(clean_beats))
        )
        if has_overlap:
            slice_dur = total_dur / float(len(clean_beats))
            for i, cb in enumerate(clean_beats):
                cb["start"] = round(i * slice_dur, 2)
                cb["end"] = round(total_dur if i == len(clean_beats) - 1 else (i + 1) * slice_dur, 2)

    return {
        "title": str(raw.get("title") or f"{tk or 'Market'} Short").strip()[:60],
        "ticker": tk,
        "layout": layout,
        "matting_mode": "rvm",
        "editorial_score": editorial_score,
        "spec": {
            "source_video": source_video,
            "segments": clean_segs,
            "duration_est_sec": total_dur,
            "layout": layout,
            "matting_mode": "rvm",
            "color_look": "look1",
            "clean_voice": bool(clean_voice),
            "caption_style": "clean_bold",
            "banner": banner,
            "beats": clean_beats,
            "words": remapped_words,
            "hook_line": spoken_first or str(raw.get("hook_line") or "").strip(),
            "closing_line": spoken_last,
            "take_summary": take_summary,
            "editorial_score": editorial_score,
            "score_breakdown": score_breakdown,
            "why_standalone": str(raw.get("why_standalone") or "").strip(),
            "narrative_arc": raw.get("narrative_arc") if isinstance(raw.get("narrative_arc"), dict) else {},
            "optional_voice_hook": str(raw.get("optional_voice_hook") or "").strip(),
        },
    }


def _passes_editorial_quality_gate(item: Dict[str, Any]) -> Tuple[bool, str, Optional[int]]:
    """Enforce Pass 2 kill gate: reject explicit `verdict: kill` or scored takes below SHORT_QUALITY_MIN_SCORE."""
    verdict = str(item.get("verdict") or "").strip().lower()
    raw_score = item.get("score")
    score_val: Optional[int] = None
    if raw_score is not None and raw_score != "":
        try:
            score_val = max(0, min(100, int(round(float(raw_score)))))
        except (TypeError, ValueError):
            score_val = None
    if verdict in ("kill", "reject", "drop", "skip"):
        return False, str(item.get("kill_reason") or item.get("reason") or "Filtered by Executive Producer kill gate"), score_val
    if score_val is not None and score_val < SHORT_QUALITY_MIN_SCORE:
        return False, str(item.get("kill_reason") or f"Score {score_val}/100 below {SHORT_QUALITY_MIN_SCORE} quality bar"), score_val
    return True, "", score_val


def mine_shorts_from_units(
    *,
    source_kind: str,
    source_id: str,
    source_video: str,
    units: List[Dict[str, Any]],
    all_words: List[Dict[str, Any]],
    project_id: str = "",
    ticker: str = "",
    topic: str = "",
    count: Optional[int] = 0,
    is_multi_host: bool = False,
    clean_voice: bool = False,
    use_llm: bool = True,
    progress_cb: Optional[Callable[[str], None]] = None,
    plan_only: bool = False,
) -> Dict[str, Any]:
    """Core dual-source miner V4: Opinion-Backed Take Engine + Claude Executive Producer kill gate."""
    from concurrent.futures import ThreadPoolExecutor

    kept_units = [u for u in (units or []) if u.get("keep", True) and (u.get("text") or "").strip()]
    total_source_sec = sum(max(0.0, float(u.get("end", 0.0)) - float(u.get("start", 0.0))) for u in kept_units)
    max_shorts, is_auto = _compute_dynamic_short_ceiling(total_source_sec, count)

    raw_shorts: List[Dict[str, Any]] = []
    editorial_notes: List[str] = []
    killed_takes: List[Dict[str, Any]] = []
    engine_used = "heuristic-miner"
    llm_evaluated_source = False

    if use_llm and kept_units:
        # Full-recording coverage: for long streams (>260 sentences), scan overlapping 240-sentence chapters IN PARALLEL
        if len(kept_units) > 260:
            chunk_size = 240
            stride = 220  # 20-sentence overlap so a 2-min story straddling a chapter seam is never cut in half!
            chunks: List[Tuple[int, List[Dict[str, Any]]]] = []
            off = 0
            while off < len(kept_units) and len(chunks) < 20:
                chunks.append((off, kept_units[off : off + chunk_size]))
                if off + chunk_size >= len(kept_units):
                    break
                off += stride
            total_ch = len(chunks)
            per_ch_cap = 0 if is_auto else max(1, (max_shorts + total_ch - 1) // total_ch)
            if progress_cb:
                progress_cb(f"Pass 1: Scanning {total_ch} chapters across {total_source_sec / 60:.0f}-min recording for opinion-backed takes…")

            def _scan_chapter(args: Tuple[int, int, List[Dict[str, Any]]]) -> Tuple[int, Optional[Dict[str, Any]], str]:
                ch_idx, offset, ch_units = args
                ch_prompt = _build_miner_prompt(
                    ch_units,
                    ticker,
                    topic,
                    per_ch_cap,
                    is_multi_host,
                    source_kind,
                    id_offset=offset,
                    chapter_label=f"Part {ch_idx}/{total_ch}",
                )
                ch_data, ch_model = _call_short_miner_llm(
                    ch_prompt, units=kept_units, tier="discover", allow_empty_shorts=True, plan_only=plan_only
                )
                return ch_idx, ch_data, ch_model

            ch_tasks = [(i + 1, off_i, u_i) for i, (off_i, u_i) in enumerate(chunks)]
            with ThreadPoolExecutor(max_workers=min(4, total_ch)) as pool:
                results = list(pool.map(_scan_chapter, ch_tasks))
            results.sort(key=lambda r: r[0])
            for ch_idx, ch_data, ch_model in results:
                if ch_data:
                    llm_evaluated_source = True
                    if ch_model:
                        engine_used = ch_model
                    ed = str(ch_data.get("editorial_decision") or "").strip()
                    if ed:
                        editorial_notes.append(f"Part {ch_idx}: {ed}")
                    if isinstance(ch_data.get("shorts"), list):
                        raw_shorts.extend(ch_data["shorts"])
        else:
            if progress_cb:
                progress_cb("Pass 1: Hunting for opinion-backed takes (Claude / Executive Brain)…")
            prompt = _build_miner_prompt(kept_units, ticker, topic, 0 if is_auto else max_shorts, is_multi_host, source_kind)
            # Single-video / clip fits in one pass -> use quality-first editorial brain directly!
            llm_data, model_lbl = _call_short_miner_llm(
                prompt, units=kept_units, tier="editorial", allow_empty_shorts=True, plan_only=plan_only
            )
            if llm_data:
                llm_evaluated_source = True
                if model_lbl:
                    engine_used = model_lbl
                if isinstance(llm_data.get("shorts"), list):
                    raw_shorts = llm_data["shorts"]
                ed = str(llm_data.get("editorial_decision") or "").strip()
                if ed:
                    editorial_notes.append(ed)

        if raw_shorts:
            # Pre-deduplicate overlapping chapter candidates before Pass 2 Executive Producer!
            deduped_raw: List[Dict[str, Any]] = []
            seen_spans: List[List[Dict[str, Any]]] = []
            for item in raw_shorts:
                if not isinstance(item, dict):
                    continue
                d_segs = _extract_raw_segments(item, units=kept_units, all_words=all_words)
                if not d_segs:
                    continue
                if any(_spans_overlap_ratio(d_segs, sp) > 0.20 for sp in seen_spans):
                    continue
                seen_spans.append(d_segs)
                deduped_raw.append(item)
            if deduped_raw:
                raw_shorts = deduped_raw

            has_v3_ids = any(
                isinstance(x, dict) and (isinstance(x.get("hook_ids"), list) or isinstance(x.get("body_ids"), list))
                for x in raw_shorts
            )
            if has_v3_ids and len(kept_units) >= 6:
                # Audit slightly more candidates than max_shorts so Pass 2 can kill weak ones and still surface the best!
                audit_cap = min(len(raw_shorts), max(max_shorts + 4, 14))
                if progress_cb:
                    progress_cb(f"Pass 2: Executive Shorts Producer auditing & scoring {audit_cap} candidates (Claude)…")
                doctored_all: List[Dict[str, Any]] = []
                batch_sz = 5
                capped_raw = raw_shorts[:audit_cap]
                p2_ran_cleanly = False
                for b0 in range(0, len(capped_raw), batch_sz):
                    batch_items = capped_raw[b0 : b0 + batch_sz]
                    drafts_for_doctor: List[Dict[str, Any]] = []
                    for item in batch_items:
                        d_segs = _extract_raw_segments(item, units=kept_units, all_words=all_words)
                        if not d_segs:
                            continue
                        d_words = remap_words_for_segments(all_words, d_segs) if all_words else []
                        stitched_txt = " ".join(str(w.get("word") or "") for w in d_words).strip()
                        if not stitched_txt:
                            ids_all = [int(i) for i in (item.get("hook_ids") or []) + (item.get("body_ids") or []) if isinstance(i, int) and 0 <= i < len(kept_units)]
                            stitched_txt = " ".join(kept_units[i]["text"] for i in ids_all)
                        drafts_for_doctor.append({
                            "title": item.get("title", ""),
                            "ticker": item.get("ticker", ""),
                            "take_summary": item.get("take_summary", ""),
                            "story_angle": item.get("story_angle", ""),
                            "hook_ids": item.get("hook_ids") or [],
                            "body_ids": item.get("body_ids") or [],
                            "raw_dur": round(sum(max(0.0, s["end"] - s["start"]) for s in d_segs), 1),
                            "stitched_text": stitched_txt,
                        })
                    if not drafts_for_doctor:
                        continue
                    try:
                        p2_prompt = _build_script_doctor_prompt(drafts_for_doctor, kept_units, ticker, source_kind=source_kind)
                        p2_data, p2_model = _call_short_miner_llm(
                            p2_prompt, units=kept_units, tier="editorial", allow_empty_shorts=True, plan_only=plan_only
                        )
                        if p2_data and isinstance(p2_data.get("shorts"), list):
                            p2_ran_cleanly = True
                            if isinstance(p2_data.get("killed"), list):
                                for k in p2_data["killed"]:
                                    if isinstance(k, dict):
                                        killed_takes.append({
                                            "title": str(k.get("title") or "Untitled").strip()[:80],
                                            "score": k.get("score"),
                                            "reason": str(k.get("reason") or "Did not clear Shorts quality bar").strip()[:180],
                                        })
                            if isinstance(p2_data.get("doctor_fixes"), list) and p2_data["doctor_fixes"]:
                                editorial_notes.append("; ".join(str(x) for x in p2_data["doctor_fixes"][:3]))
                            for cand in p2_data["shorts"]:
                                if not isinstance(cand, dict):
                                    continue
                                ok_q, k_reason, k_score = _passes_editorial_quality_gate(cand)
                                if not ok_q:
                                    killed_takes.append({
                                        "title": str(cand.get("title") or "Untitled").strip()[:80],
                                        "score": k_score,
                                        "reason": k_reason[:180],
                                    })
                                    continue
                                doctored_all.append(cand)
                            engine_used = f"{p2_model or engine_used} (2-Pass Producer V4)"
                        else:
                            doctored_all.extend(batch_items)
                    except Exception as e:
                        log.info("Short miner Pass 2 Executive Producer batch skipped: %s", str(e)[:120])
                        doctored_all.extend(batch_items)
                if p2_ran_cleanly:
                    raw_shorts = doctored_all
                elif doctored_all:
                    raw_shorts = doctored_all

    # Only fall back to offline heuristic when NO LLM evaluated the transcript (offline / error / use_llm=False)
    if not raw_shorts and not llm_evaluated_source:
        raw_shorts = _heuristic_mine_shorts(units, ticker, topic, count=0 if is_auto else max_shorts, is_multi_host=is_multi_host)

    # Rank strongest takes first when scored!
    if raw_shorts and any(isinstance(x, dict) and x.get("score") is not None for x in raw_shorts):
        raw_shorts.sort(
            key=lambda x: float(x.get("score") or x.get("initial_score") or 0) if isinstance(x, dict) else 0.0,
            reverse=True,
        )

    from cc_short_ideas import answered_spans

    created_jobs: List[Dict[str, Any]] = []
    accepted_spans: List[List[Dict[str, Any]]] = []
    seen_spans = answered_spans(source_kind, source_id)
    seen_count = 0

    def _try_accept(item_list: List[Dict[str, Any]]):
        nonlocal seen_count
        for item in item_list:
            if len(created_jobs) >= max_shorts:
                break
            ok_q, k_reason, k_score = _passes_editorial_quality_gate(item)
            if not ok_q:
                killed_takes.append({
                    "title": str(item.get("title") or "Untitled").strip()[:80],
                    "score": k_score,
                    "reason": k_reason[:180],
                })
                continue
            norm = _normalize_mined_short(
                item,
                source_video=source_video,
                all_words=all_words,
                fallback_ticker=ticker,
                is_multi_host=is_multi_host,
                clean_voice=clean_voice,
                units=units,
                occupied_spans=accepted_spans,
            )
            if not norm:
                continue
            cand_segs = (norm.get("spec") or {}).get("segments") or []
            if any(_spans_overlap_ratio(cand_segs, seen) > 0.5 for seen in seen_spans):
                seen_count += 1
                continue
            if any(_spans_overlap_ratio(cand_segs, prev) > 0.20 for prev in accepted_spans):
                log.info("Short miner skipped overlapping duplicate %r (>20%% overlap with earlier Short)", norm.get("title"))
                continue
            accepted_spans.append(cand_segs)
            spec_with_engine = dict(norm["spec"])
            spec_with_engine["editorial_engine"] = engine_used
            job = create_short_job(
                source_kind=source_kind,
                source_id=source_id,
                project_id=project_id,
                ticker=norm["ticker"],
                title=norm["title"],
                layout=norm["layout"],
                matting_mode=norm["matting_mode"],
                spec=spec_with_engine,
                lifecycle_stage="idea",
            )
            created_jobs.append(job)

    _try_accept(raw_shorts)

    # Heuristic fallback ONLY if LLM failed to produce usable timed segments (never when LLM intentionally filtered everything out!)
    if not created_jobs and not seen_count and units and not (llm_evaluated_source and (killed_takes or editorial_notes)):
        fallback_items = _heuristic_mine_shorts(units, ticker, topic, count=0 if is_auto else max_shorts, is_multi_host=is_multi_host)
        engine_used = f"{engine_used} -> heuristic-fallback" if engine_used != "heuristic-miner" else "heuristic-miner"
        _try_accept(fallback_items)

    summary_note = " | ".join(editorial_notes)[:420]
    if killed_takes:
        prefix = f"Kept {len(created_jobs)} strong take(s), filtered out {len(killed_takes)} weak/no-opinion clip(s)."
        summary_note = f"{prefix} {summary_note}".strip()[:460]

    if seen_count:
        summary_note = f"Skipped {seen_count} you've already seen. {summary_note}".strip()[:460]

    return {
        "ok": True,
        "engine": engine_used,
        "count_mode": "auto" if is_auto else "fixed",
        "already_seen": seen_count,
        "editorial_decision": summary_note,
        "killed_count": len(killed_takes),
        "killed_takes": killed_takes[:20],
        "is_multi_host": is_multi_host,
        "count": len(created_jobs),
        "jobs": created_jobs,
    }


def mine_shorts_from_roughcut(
    job_id: str,
    count: Optional[int] = 0,
    use_llm: bool = True,
    plan_only: bool = False,
) -> Dict[str, Any]:
    """Dynamically mine standalone vertical Shorts directly from an analyzed Studio Rough Cut job (zero re-transcription)."""
    with with_db() as conn:
        job = row_to_dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (job_id,)).fetchone())
        proj = row_to_dict(
            conn.execute("SELECT id, ticker, title FROM producer_projects WHERE roughcut_job_id = ?", (job_id,)).fetchone()
        )
    if not job:
        raise FileNotFoundError(f"Rough Cut job not found: {job_id}")

    src_vid = (job.get("cfr_path") or job.get("video_path") or "").strip()
    if not src_vid or not Path(src_vid).is_file():
        raise FileNotFoundError(f"Rough Cut video file missing: {src_vid}")

    analysis = _safe_json(job.get("analysis_json"), {})
    units = analysis.get("units") or []
    if not units:
        raise ValueError("Rough Cut job has no analyzed transcript units yet.")

    all_words: List[Dict[str, Any]] = []
    for u in units:
        if u.get("keep"):
            all_words.extend(u.get("words") or [])

    # Apply Channel Finance Glossary + broken-number merge BEFORE mining so tickers & numbers are spotless!
    all_words = _clean_words_for_mining(all_words)

    # Rebuild clean V2 complete-sentence units from kept words when available (fixes WhisperX lowercase period splits & alignment glitches)
    story_units = _words_to_sentence_units(all_words) if len(all_words) >= 12 else units

    # Strictly intersect mined segments against Rough Cut's final kept timeline so ZERO outtakes slip through!
    import cc_shorts_director as sdir

    kept_spans = sdir.extract_kept_timeline_spans(job)

    ticker = (proj.get("ticker") if proj else "") or ""
    topic = (proj.get("title") if proj else "") or Path(src_vid).stem
    if not ticker:
        try:
            import cc_motion as mot

            ticker = mot.detect_primary_stock_ticker([u for u in story_units if u.get("keep")], topic) or ""
        except Exception:
            pass

    res = mine_shorts_from_units(
        source_kind="roughcut",
        source_id=job_id,
        source_video=src_vid,
        units=story_units,
        all_words=all_words,
        project_id=proj["id"] if proj else "",
        ticker=ticker,
        topic=topic,
        count=count,
        is_multi_host=False,
        clean_voice=False,
        use_llm=use_llm,
        plan_only=plan_only,
    )
    # Apply strict outtake guard + automatic filler/pause tightening on every mined Rough Cut Short!
    if kept_spans and res.get("jobs"):
        cleaned_jobs: List[Dict[str, Any]] = []
        for mj in res["jobs"]:
            spec = dict(mj.get("spec") or {})
            raw_segs = spec.get("segments") or []
            guarded = sdir.clip_segments_to_kept_spans(raw_segs, kept_spans) or raw_segs
            spec["original_segments"] = [dict(s) for s in guarded]
            ti = sdir.tighten_short_words_and_spans(all_words, guarded)
            spec["segments"] = ti["tight_segments"] or guarded
            spec["words"] = ti["tight_words"] or remap_words_for_segments(all_words, spec["segments"])
            spec["duration_est_sec"] = ti["tight_dur_sec"]
            spec["tightened_mode"] = True
            sp_first, sp_last = _extract_first_last_spoken_sentences(spec["words"])
            if sp_first:
                spec["hook_line"] = sp_first
            if sp_last:
                spec["closing_line"] = sp_last
            spec["redline"] = {
                "raw_dur_sec": ti["raw_dur_sec"],
                "tight_dur_sec": ti["tight_dur_sec"],
                "saved_sec": ti["saved_sec"],
                "fillers_removed": ti["fillers_removed"],
                "pauses_trimmed": ti["pauses_trimmed"],
                "tokens": ti["redline"][:450],
            }
            updated = update_short_job(mj["id"], spec=spec)
            cleaned_jobs.append(updated or mj)
        res["jobs"] = cleaned_jobs
    return res


def mine_shorts_from_video_file(
    video_path: str,
    *,
    project_id: str = "",
    ticker: str = "",
    topic: str = "",
    count: Optional[int] = 0,
    use_llm: bool = True,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Mine Shorts directly from ANY raw or finished MP4/MOV/MKV (including 2-4 hour livestreams!) using GPU mlx-whisper + cached words."""
    import cc_face as face_tracker
    import cc_short_video as sv

    vid_p = Path(video_path)
    if not vid_p.is_file():
        raise FileNotFoundError(f"Video file not found: {vid_p}")

    cache_json = vid_p.with_name(f"{vid_p.stem}.words.json")
    words, _ = _load_words_cache(vid_p, cache_json)
    if words and progress_cb:
        progress_cb(f"Loaded cached transcript ({len(words)} words) — cleaning finance terms & scanning…")
    if not words:
        if progress_cb:
            progress_cb(f"Transcribing {vid_p.name} on Apple Silicon GPU (mlx-whisper — cached for future runs)…")
        wdir = SHORTS_CACHE_DIR / f"vid_align_{uuid.uuid4().hex[:8]}"
        wdir.mkdir(parents=True, exist_ok=True)
        try:
            words, backend = sv.align_short_transcript(vid_p, wdir, initial_prompt=topic or ticker, fast_mine=True)
        finally:
            shutil.rmtree(wdir, ignore_errors=True)  # nothing reads this folder afterwards
        _save_words_cache(vid_p, cache_json, words, backend)

    # Clean Whisper finance mishearings (SoFi, Nebius, 10-Q, SpaceX, $1.53) BEFORE sentence splitting & LLM mining!
    words = _clean_words_for_mining(words)

    # Quick 10s check for 2-host split-screen livestreams (e.g. Bootleg Weekly)
    is_multi_host = False
    try:
        tr = face_tracker.track_video_face_crop(str(vid_p), sample_fps=1.0, max_duration_sec=10.0)
        is_multi_host = bool(tr.get("is_multi_host"))
    except Exception:
        pass

    units = _words_to_sentence_units(words)
    return mine_shorts_from_units(
        source_kind="edited_video",
        source_id=vid_p.name,
        source_video=str(vid_p),
        units=units,
        all_words=words,
        project_id=project_id,
        ticker=ticker,
        topic=topic or vid_p.stem,
        count=count,
        is_multi_host=is_multi_host,
        clean_voice=is_multi_host,
        use_llm=use_llm,
        progress_cb=progress_cb,
    )


def _media_fingerprint(media: Path) -> str:
    st = media.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def _load_words_cache(media: Path, cache_json: Path) -> Tuple[List[Dict[str, Any]], str]:
    """Return a sidecar transcript only if it still describes this exact file.

    Re-exporting a video under the same name must not replay the previous cut's words. Sidecars
    written before fingerprints existed count while they are newer than the media.
    """
    try:
        cached = json.loads(cache_json.read_text(encoding="utf-8"))
        words = cached.get("words") if isinstance(cached, dict) else None
        if not words:
            return [], ""
        sig = cached.get("media_sig")
        fresh = sig == _media_fingerprint(media) if sig else cache_json.stat().st_mtime >= media.stat().st_mtime
        return (words, str(cached.get("backend") or "")) if fresh else ([], "")
    except (OSError, ValueError):
        return [], ""


def _save_words_cache(media: Path, cache_json: Path, words: List[Dict[str, Any]], backend: str) -> None:
    tmp = cache_json.with_name(f".{cache_json.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(
            json.dumps({"backend": backend, "media_sig": _media_fingerprint(media), "words": words}),
            encoding="utf-8",
        )
        os.replace(tmp, cache_json)
    except OSError as e:
        log.debug("Transcript cache not written for %s: %s", media.name, e)
    finally:
        tmp.unlink(missing_ok=True)


def ensure_clip_whisperx_words(clip_id: str) -> Tuple[str, List[Dict[str, Any]], str]:
    """Upgrade a Livestream Clip with cached mlx-whisper + WhisperX 20ms word timestamps (`<clip>.words.json`)."""
    import cc_short_video as sv

    with with_db() as conn:
        clip = row_to_dict(conn.execute("SELECT id, export_file, raw_file, note FROM clips WHERE id = ?", (clip_id,)).fetchone())
    if not clip:
        raise FileNotFoundError(f"Clip not found: {clip_id}")

    def _has_valid_audio(path_str: str) -> bool:
        if not path_str:
            return False
        p = Path(path_str)
        if not p.is_file() or p.stat().st_size < 32_768:
            return False
        try:
            pr = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(p)],
                capture_output=True, text=True, timeout=12,
            )
            return pr.returncode == 0 and "audio" in (pr.stdout or "")
        except Exception:
            return False

    exp_src = (clip.get("export_file") or "").strip()
    raw_src = (clip.get("raw_file") or "").strip()
    src = ""
    if _has_valid_audio(exp_src):
        src = exp_src
    elif _has_valid_audio(raw_src):
        src = raw_src
    if not src:
        raise FileNotFoundError(
            "This clip's file is empty or missing audio (YouTube hadn't finished processing the livestream VOD when it downloaded). "
            "Re-download/Retry the clip in Live Show and try again."
        )

    src_p = Path(src)
    cache_json = src_p.with_name(f"{src_p.stem}.words.json")
    words, backend = _load_words_cache(src_p, cache_json)
    if words:
        return src, words, backend or "cached-wav2vec2-20ms"

    work_dir = SHORTS_CACHE_DIR / f"clip_align_{clip_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    words, backend = sv.align_short_transcript(src_p, work_dir, initial_prompt=str(clip.get("note") or ""), fast_mine=True)
    _save_words_cache(src_p, cache_json, words, backend)
    return src, words, backend


def mine_shorts_from_clip(
    clip_id: str,
    count: Optional[int] = 0,
    use_llm: bool = True,
) -> Dict[str, Any]:
    """Dynamically mine standalone Shorts from a Livestream Clip (WhisperX 20ms + active-speaker multi-host check + DeepFilterNet3)."""
    import cc_face as face_tracker

    with with_db() as conn:
        clip = row_to_dict(conn.execute("SELECT id, note, export_file, raw_file FROM clips WHERE id = ?", (clip_id,)).fetchone())
    if not clip:
        raise FileNotFoundError(f"Clip not found: {clip_id}")

    src, words, _backend = ensure_clip_whisperx_words(clip_id)
    words = _clean_words_for_mining(words)
    units = _words_to_sentence_units(words)

    # Quick 10s MediaPipe check to see if this livestream clip is a 2-host split-screen (e.g. Bootleg Weekly)
    is_multi_host = False
    try:
        tr = face_tracker.track_video_face_crop(src, sample_fps=1.5, max_duration_sec=10.0)
        is_multi_host = bool(tr.get("is_multi_host"))
    except Exception as e:
        log.debug("Clip multi-host probe skipped: %s", e)

    note = (clip.get("note") or "").strip()
    ticker = ""
    try:
        import cc_motion as mot

        ticker = mot.detect_primary_stock_ticker(units, note) or ""
    except Exception:
        pass

    return mine_shorts_from_units(
        source_kind="clip",
        source_id=clip_id,
        source_video=src,
        units=units,
        all_words=words,
        project_id="",
        ticker=ticker,
        topic=note or Path(src).stem,
        count=count,
        is_multi_host=is_multi_host,
        clean_voice=True,  # Always polish livestream mic audio via DeepFilterNet3 by default!
        use_llm=use_llm,
    )


def create_companion_short_job(
    *,
    video_path: str,
    project_id: str = "",
    ticker: str = "",
    title: str = "",
    layout: str = "presenter_cutout",
    matting_mode: str = "rvm",
    segments: Optional[List[Dict[str, float]]] = None,
    beats: Optional[List[Dict[str, Any]]] = None,
    banner: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Create a Vertical Short job from a freshly recorded 50s Companion Short take or spliced 5s Hook Bridge."""
    vid_p = Path(video_path)
    if not vid_p.is_file():
        raise FileNotFoundError(f"Recorded Short video not found: {vid_p}")

    # Auto-load Companion Short metadata if linked to a Producer project folder
    comp_meta: Dict[str, Any] = {}
    if project_id:
        with with_db() as conn:
            proj = row_to_dict(conn.execute("SELECT id, ticker, title, folder_path FROM producer_projects WHERE id = ?", (project_id,)).fetchone())
        if proj:
            ticker = ticker or (proj.get("ticker") or "")
            folder = Path(proj.get("folder_path") or "")
            if folder.is_dir():
                cands = sorted((folder / "02_Script").glob("*_Companion_Short.json"))
                if cands:
                    try:
                        comp_meta = json.loads(cands[0].read_text(encoding="utf-8"))
                    except Exception:
                        pass

    eff_title = title or str(comp_meta.get("title") or vid_p.stem)
    eff_layout = layout or str(comp_meta.get("recommended_layout") or "presenter_cutout")
    spec = {
        "source_video": str(vid_p),
        "segments": segments or [],
        "layout": eff_layout,
        "matting_mode": matting_mode,
        "color_look": "look1",
        "clean_voice": False,
        "caption_style": "clean_bold",
        "banner": banner,
        "beats": beats or [],
        "companion_script": str(comp_meta.get("script_50s") or ""),
        "hook_bridge_5s": str(comp_meta.get("hook_bridge_5s") or ""),
    }
    return create_short_job(
        source_kind="companion",
        source_id=project_id,
        project_id=project_id,
        ticker=ticker,
        title=eff_title,
        layout=eff_layout,
        matting_mode=matting_mode,
        spec=spec,
    )


# ---------- Non-Destructive 1080x1920 DaVinci Resolve FCPXML + Synced SRT ----------

def _fmt_srt_time(sec: float) -> str:
    total_ms = int(round(max(0.0, float(sec)) * 1000))  # round once so 59.9996 carries to 01:00,000
    s, ms = divmod(total_ms, 1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def export_short_srt(words: List[Dict[str, Any]], out_srt: str | Path, max_words: int = 3) -> str:
    """Export crisp 2-4 word mobile-paced .srt captions from 20ms WhisperX words."""
    try:
        from cc_glossary import merge_split_financial_tokens

        words, _ = merge_split_financial_tokens(list(words or []))
    except Exception:
        pass
    cues: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    for w in (words or []):
        txt = (w.get("word") or "").strip()
        if not txt:
            continue
        is_num_unit = bool(
            cur
            and re.search(r"\d", cur[-1]["word"])
            and not cur[-1]["word"].endswith((".", "?", "!"))
            and re.match(r"^(?:percent|billion|million|trillion|thousand|dollars?|cents?|bps|basis|points?)[.,?!:;]?$", txt, re.I)
            and (float(w["start"]) - float(cur[-1]["end"])) <= 0.35
        )
        if cur and not is_num_unit and (len(cur) >= max_words or (float(w["start"]) - float(cur[-1]["end"])) > 0.42 or cur[-1]["word"].endswith((".", "?", "!"))):
            cues.append(cur)
            cur = []
        cur.append({"word": txt, "start": float(w["start"]), "end": float(w["end"])})
    if cur:
        cues.append(cur)

    lines: List[str] = []
    for idx, grp in enumerate(cues, start=1):
        t0 = _fmt_srt_time(grp[0]["start"])
        t1 = _fmt_srt_time(max(grp[-1]["end"], grp[0]["start"] + 0.25))
        lines.append(f"{idx}\n{t0} --> {t1}\n{' '.join(x['word'] for x in grp)}\n")

    out_p = Path(out_srt)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text("\n".join(lines), encoding="utf-8")
    return str(out_p)


def export_short_fcpxml(
    *,
    base_video_path: str | Path,
    duration_sec: float,
    out_fcpxml: str | Path,
    timeline_name: str = "ClipCutter Vertical Short (9:16)",
    v2_overlays: Optional[List[Dict[str, Any]]] = None,
    v3_presenter_mov: Optional[str | Path] = None,
    camera_clips: Optional[List[Dict[str, Any]]] = None,
    v_tbh_mov: Optional[str | Path] = None,
    v_tbh_dur_sec: float = 2.5,
    v3_captions_mov: Optional[str | Path] = None,
    v4_banner_mov: Optional[str | Path] = None,
    v4_banner_dur_sec: float = 3.5,
    fps: int = 30,
) -> str:
    """Export a true multi-track non-destructive 1080x1920 vertical DaVinci Resolve FCPXML v1.9 timeline.

    Track layout in DaVinci Resolve (1080x1920 vertical timeline):
      - V1/A1 (spine)   : Clean 1080x1920 Royal Navy backdrop (or camera) + synced voice audio
      - V2    (lane=1)  : Every Remotion motion graphic, uploaded video, & uploaded image as independent movable clips
      - V3    (lane=2)  : Transparent alpha Virtual Green Screen presenter cutout (when presenter_cutout)
      - next  (own lane): Full-screen camera over the backdrop and cutout where a graphic was held back
      - V4    (lane=3)  : Transparent alpha WhisperX kinetic captions (or lane=2 when no separate presenter cutout)
      - V5    (lane=4)  : Optional transparent alpha opening Hook Banner (or lane=3 when no separate presenter cutout)
    """
    abs_base = os.path.abspath(str(base_video_path))
    dur_f = max(1, int(round(float(duration_sec) * fps)))
    frame_dur = f"1/{fps}s"
    dur_str = f"{dur_f}/{fps}s"

    fcpxml = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(fcpxml, "resources")

    # Vertical 1080x1920 sequence format
    ET.SubElement(
        resources, "format",
        id="r1",
        name=f"FFVideoFormat1080x1920p{fps}",
        frameDuration=frame_dur,
        width="1080",
        height="1920",
    )

    base_asset = ET.SubElement(
        resources, "asset",
        id="r2",
        name=Path(abs_base).name,
        start="0s",
        duration=dur_str,
        hasVideo="1",
        hasAudio="1",
        audioSources="1",
        audioChannels="2",
        audioRate="48000",
        format="r1",
    )
    ET.SubElement(base_asset, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(abs_base))

    res_idx = 3
    v2_refs: List[Tuple[str, Dict[str, Any]]] = []
    for ov in [*(v2_overlays or []), *({**c, "camera": True} for c in (camera_clips or []))]:
        fp = str(ov.get("file_path") or "").strip()
        if not fp or not os.path.isfile(fp):
            continue
        abs_ov = os.path.abspath(fp)
        aid = f"r{res_idx}"
        res_idx += 1
        ov_dur_s = max(0.5, float(ov.get("end", duration_sec)) - float(ov.get("start", 0.0)))
        ov_dur_f = max(1, int(round(ov_dur_s * fps)))
        media_dur_s = max(ov_dur_s, float(ov.get("media_duration_sec") or ov_dur_s))
        media_dur_f = max(ov_dur_f, int(round(media_dur_s * fps)))
        clip_label = str(ov.get("name") or Path(abs_ov).stem).strip() or Path(abs_ov).stem
        a_el = ET.SubElement(
            resources, "asset",
            id=aid,
            name=Path(abs_ov).name,
            start="0s",
            duration=f"{media_dur_f}/{fps}s",
            hasVideo="1",
            format="r1",
        )
        ET.SubElement(a_el, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(abs_ov))
        v2_refs.append((aid, {**ov, "abs_path": abs_ov, "clip_label": clip_label, "dur_f": ov_dur_f}))

    pres_aid: Optional[str] = None
    if v3_presenter_mov and os.path.isfile(str(v3_presenter_mov)):
        abs_pres = os.path.abspath(str(v3_presenter_mov))
        pres_aid = f"r{res_idx}"
        res_idx += 1
        pres_el = ET.SubElement(
            resources, "asset",
            id=pres_aid,
            name=Path(abs_pres).name,
            start="0s",
            duration=dur_str,
            hasVideo="1",
            format="r1",
        )
        ET.SubElement(pres_el, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(abs_pres))

    tbh_aid: Optional[str] = None
    tbh_dur_f = max(1, min(dur_f, int(round(float(v_tbh_dur_sec or 2.5) * fps))))
    if v_tbh_mov and os.path.isfile(str(v_tbh_mov)):
        abs_tbh = os.path.abspath(str(v_tbh_mov))
        tbh_aid = f"r{res_idx}"
        res_idx += 1
        tbh_el = ET.SubElement(
            resources, "asset",
            id=tbh_aid,
            name=Path(abs_tbh).name,
            start="0s",
            duration=f"{tbh_dur_f}/{fps}s",
            hasVideo="1",
            format="r1",
        )
        ET.SubElement(tbh_el, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(abs_tbh))

    cap_aid: Optional[str] = None
    if v3_captions_mov and os.path.isfile(str(v3_captions_mov)):
        abs_cap = os.path.abspath(str(v3_captions_mov))
        cap_aid = f"r{res_idx}"
        res_idx += 1
        cap_el = ET.SubElement(
            resources, "asset",
            id=cap_aid,
            name=Path(abs_cap).name,
            start="0s",
            duration=dur_str,
            hasVideo="1",
            format="r1",
        )
        ET.SubElement(cap_el, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(abs_cap))

    ban_aid: Optional[str] = None
    ban_dur_f = max(1, min(dur_f, int(round(float(v4_banner_dur_sec or 3.5) * fps))))
    if v4_banner_mov and os.path.isfile(str(v4_banner_mov)):
        abs_ban = os.path.abspath(str(v4_banner_mov))
        ban_aid = f"r{res_idx}"
        res_idx += 1
        ban_el = ET.SubElement(
            resources, "asset",
            id=ban_aid,
            name=Path(abs_ban).name,
            start="0s",
            duration=f"{ban_dur_f}/{fps}s",
            hasVideo="1",
            format="r1",
        )
        ET.SubElement(ban_el, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(abs_ban))

    library = ET.SubElement(fcpxml, "library")
    event = ET.SubElement(library, "event", name="ClipCutter Vertical Shorts")
    project = ET.SubElement(event, "project", name=timeline_name)
    sequence = ET.SubElement(
        project, "sequence",
        format="r1",
        duration=dur_str,
        tcStart="0s",
        tcFormat="NDF",
        audioLayout="stereo",
        audioRate="48k",
    )
    spine = ET.SubElement(sequence, "spine")
    main_clip = ET.SubElement(
        spine, "asset-clip",
        name=Path(abs_base).stem,
        ref="r2",
        offset="0s",
        start="0s",
        duration=dur_str,
        tcFormat="NDF",
    )

    next_lane = 2 + bool(pres_aid)
    camera_lane = next_lane
    next_lane += any(ov.get("camera") for _, ov in v2_refs)
    for aid, ov in v2_refs:
        off_f = max(0, min(dur_f - 1, int(round(float(ov.get("start", 0.0)) * fps))))
        clip_dur_f = max(1, min(int(ov["dur_f"]), dur_f - off_f))
        ET.SubElement(
            main_clip, "asset-clip",
            name=ov["clip_label"],
            ref=aid,
            lane=str(camera_lane if ov.get("camera") else int(ov.get("lane", 1))),
            offset=f"{off_f}/{fps}s",
            start="0s",
            duration=f"{clip_dur_f}/{fps}s",
            tcFormat="NDF",
        )

    if pres_aid:
        ET.SubElement(
            main_clip, "asset-clip",
            name="Virtual Green Screen Presenter",
            ref=pres_aid,
            lane="2",
            offset="0s",
            start="0s",
            duration=dur_str,
            tcFormat="NDF",
        )

    if tbh_aid:
        ET.SubElement(
            main_clip, "asset-clip",
            name="Text Behind Head Hook",
            ref=tbh_aid,
            lane=str(next_lane),
            offset="0s",
            start="0s",
            duration=f"{tbh_dur_f}/{fps}s",
            tcFormat="NDF",
        )
        next_lane += 1

    if cap_aid:
        ET.SubElement(
            main_clip, "asset-clip",
            name="WhisperX Kinetic Captions",
            ref=cap_aid,
            lane=str(next_lane),
            offset="0s",
            start="0s",
            duration=dur_str,
            tcFormat="NDF",
        )
        next_lane += 1

    if ban_aid:
        ET.SubElement(
            main_clip, "asset-clip",
            name="Opening Hook Banner",
            ref=ban_aid,
            lane=str(next_lane),
            offset="0s",
            start="0s",
            duration=f"{ban_dur_f}/{fps}s",
            tcFormat="NDF",
        )

    ET.indent(fcpxml, space="  ")
    xml_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(fcpxml, encoding="utf-8")
    out_p = Path(out_fcpxml)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(xml_bytes)
    return str(out_p)


# ---------- Background Short Render & Resolve Export Orchestrator ----------

def _is_dir_writable(p: Path) -> bool:
    """Fast write probe to detect macOS TCC-blocked folders (e.g. ~/Downloads from background daemons)."""
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / f".cc_probe_{os.getpid()}"
        probe.write_bytes(b"ok")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _resolve_short_output_dir(job: Dict[str, Any]) -> Path:
    proj_id = (job.get("project_id") or "").strip()
    if proj_id:
        with with_db() as conn:
            proj = row_to_dict(conn.execute("SELECT folder_path FROM producer_projects WHERE id = ?", (proj_id,)).fetchone())
        if proj and proj.get("folder_path"):
            fp = Path(proj["folder_path"])
            # Avoid macOS TCC-protected ~/Downloads or ~/Desktop when a subprocess (ffmpeg) can be denied
            resolved_s = str(fp.expanduser())
            tcc_dirs = (str(Path.home() / "Downloads"), str(Path.home() / "Desktop"))
            in_tcc = any(resolved_s.startswith(d) for d in tcc_dirs)
            if not in_tcc and fp.is_dir():
                out = fp / "06_Shorts"
                if _is_dir_writable(out):
                    return out
    SHORTS_OUT_DIR.mkdir(parents=True, exist_ok=True)
    return SHORTS_OUT_DIR


def _place_on_canvas(x: int, y: int, move: str = "") -> str:
    """ffmpeg filter that puts a strip on a clear 1080x1920 canvas. `move` is its top as an expression of time, when it changes."""
    if move and not move.isdigit():  # slide a window over a taller canvas
        return f"pad=1080:ih+3840:{max(0, int(x))}:1920:color=black@0,crop=1080:1920:0:'1920-({move})'"
    return f"pad=1080:1920:{max(0, int(x))}:{max(0, int(y))}:color=black@0"


def _export_caption_asset(meta, out_mp4):
    """Materialize the exact compact strip at the same position as the MP4."""
    strip = meta.get("caption_strip")
    if not strip:
        return None
    if not Path(strip).is_file():
        raise FileNotFoundError("Caption strip missing. Render again before exporting.")
    y = max(0, min(1620, int(meta["caption_strip_y"])))
    path = out_mp4.with_name(f"{out_mp4.stem}_captions.mov")
    tmp = path.with_name(f".{path.stem}_{uuid.uuid4().hex}.mov")
    try:
        res = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(strip),
             "-vf", f"format=yuva444p10le,{_place_on_canvas(0, y, str(meta.get('caption_strip_move') or ''))}",
             "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
             "-an", str(tmp)], capture_output=True, text=True, timeout=1800,
        )
        if res.returncode or not tmp.is_file() or not tmp.stat().st_size:
            raise RuntimeError("Caption track export failed: " + (res.stderr or "")[-250:])
        os.replace(tmp, path)
        return path
    finally:
        tmp.unlink(missing_ok=True)


def _resolve_xml_tracks(meta, out_mp4):
    # Older renders and stale cache folders have no authoritative layer pair.
    # Use the finished MP4, which already contains its captions.
    base = meta.get("resolve_base")
    track = meta.get("resolve_captions")
    if base and Path(base).is_file() and (not track or Path(track).is_file()):
        return Path(base), Path(track) if track else None
    return out_mp4, None


_CACHE_USERS: Dict[str, int] = {}
_CACHE_USERS_LOCK = threading.Lock()


def _uses_short_cache(fn):
    """Mark a Short's work folder as busy so prune_shorts_cache() never deletes it mid-job."""
    @functools.wraps(fn)
    def _wrapped(short_id: str, *args, **kwargs):
        with _CACHE_USERS_LOCK:
            _CACHE_USERS[short_id] = _CACHE_USERS.get(short_id, 0) + 1
        try:
            return fn(short_id, *args, **kwargs)
        finally:
            with _CACHE_USERS_LOCK:
                _CACHE_USERS[short_id] -= 1
                if _CACHE_USERS[short_id] <= 0:
                    _CACHE_USERS.pop(short_id, None)
    return _wrapped


@_uses_short_cache
def render_short_job_sync(
    short_id: str,
    also_export_fcpxml: bool = True,
    use_vision: bool = True,
) -> Dict[str, Any]:
    """Synchronously render a Short job's ready-to-post 1080x1920 MP4 (+ optional Resolve FCPXML & SRT)."""
    import cc_short_cleanup as cleanup
    import cc_short_fix as short_fix
    import cc_short_video as sv

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    spec, title = spell_names(finish_cuts(job))
    spec = short_fix.before_render(job, spec)
    changed = {k: v for k, v in spec.items() if v != job["spec"].get(k)}
    if changed or title != job["title"]:
        fixed = patch_short_job_spec(short_id, changed, title=title)
        if fixed:
            cleanup.own_fixes(short_id, job["spec"], fixed["spec"])
    spec = dict(spec)
    spec["layout"] = job.get("layout") or spec.get("layout") or "presenter_cutout"
    spec["matting_mode"] = job.get("matting_mode") or spec.get("matting_mode") or "rvm"
    spec["source_text"] = short_sources(job)

    out_dir = _resolve_short_output_dir(job)
    slug = _sanitize_slug(f"{job.get('ticker') or 'SHORT'}_{job.get('title') or short_id}", short_id)
    out_mp4 = out_dir / f"{slug}_{short_id[-4:]}.mp4"
    kept = cleanup.previous(short_id)
    if kept and kept["output_mp4_path"] == str(out_mp4):  # he hasn't picked yet, so don't write over the version he had
        out_mp4 = out_mp4.with_name(f"{out_mp4.stem}_new.mp4")
    work_dir = SHORTS_CACHE_DIR / short_id
    work_dir.mkdir(parents=True, exist_ok=True)

    def _cb(pct: float, msg: str):
        update_short_job(short_id, status="rendering", progress=round(float(pct), 1), status_message=msg, error_text="")

    update_short_job(short_id, status="rendering", progress=2.0, status_message="Starting 9:16 Short render…", error_text="")
    try:
        prune_shorts_cache(max_dirs=3, keep_id=short_id)
        meta = sv.compose_vertical_short(spec, out_mp4, work_dir=work_dir, progress_cb=_cb)

        # Save synced mobile .srt captions alongside MP4 (including newly aligned Companion Short words)
        srt_path = ""
        words = short_words(spec, short_id)
        if words:
            srt_path = export_short_srt(words, out_mp4.with_suffix(".srt"))

        fcpxml_path = ""
        if also_export_fcpxml:
            # Build instant lossless V1/A1 Resolve base (-c copy ~0.2s); pad full-height ProRes 4444 captions LAZILY on explicit Resolve XML export so normal MP4 renders stay fast & lean!
            clean_base_str = str(meta.get("base_video_path") or "").strip()
            clean_base = Path(clean_base_str) if clean_base_str else (work_dir / "base_1080x1920.mp4")
            if clean_base.is_file():
                clean_av = out_mp4.with_name(f"{out_mp4.stem}_clean_base_av.mp4")
                r_mux = subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(clean_base),
                        "-i", str(out_mp4),
                        "-map", "0:v:0", "-map", "1:a?",
                        "-c", "copy", "-movflags", "+faststart", "-shortest",
                        str(clean_av),
                    ],
                    capture_output=True, text=True,
                )
                if r_mux.returncode == 0 and clean_av.is_file():
                    meta["resolve_base"] = str(clean_av)
                    meta["resolve_captions"] = ""
            # Default XML references the finished MP4 (already has exact captions baked); explicit Resolve Export lazily materializes separate V2 alpha captions.
            fcpxml_path = export_short_fcpxml(
                base_video_path=out_mp4,
                duration_sec=float(meta.get("duration_sec") or 30.0),
                out_fcpxml=out_mp4.with_suffix(".fcpxml"),
                timeline_name=f"{job.get('title') or slug} (9:16 Short)",
                v3_captions_mov=None,
            )

        # Automated 9-Frame Contact Sheet + Visual Defect QA ("watch its own work" before Tevis previews!)
        try:
            import cc_shorts_qa as sqa

            _cb(96.0, "Running 9-frame Visual QA check…")
            meta["visual_qa"] = sqa.run_short_visual_qa(
                out_mp4,
                spec={**spec, "words": words},
                work_dir=work_dir,
                use_vision=use_vision,
                held=meta["held"],
            )
        except Exception as qae:
            log.debug("Auto Shorts Visual QA skipped for %s: %s", short_id, qae)

        updated = update_short_job(
            short_id,
            status="ready",
            progress=100.0,
            status_message=" · ".join(filter(None, [
                f"Short ready ({meta['file_size_mb']} MB in {meta['elapsed_sec']}s)", factlock.held_text(sum(1 for h in meta["held"] if not (h.get("no_prices") or h.get("empty")))),
                sv.missing_prices_text(meta["held"]),
            ])),
            output_mp4_path=str(out_mp4),
            fcpxml_path=fcpxml_path,
            srt_path=srt_path,
            render_meta=meta,
        )
        prune_shorts_cache(max_dirs=3, keep_id=short_id)
        return {"ok": True, "job": updated, "meta": meta}
    except Exception as e:
        log.exception("Short render failed for %s", short_id)
        update_short_job(short_id, status="error", error_text=str(e)[:400], status_message=f"Failed: {str(e)[:120]}")
        raise


@_uses_short_cache
def run_visual_qa_for_short_job(short_id: str, *, use_vision: bool = True) -> Dict[str, Any]:
    """Run (or re-run) 9-frame contact sheet Visual QA on an already-rendered Short job and persist into render_meta."""
    import cc_shorts_qa as sqa

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")
    mp4 = str(job.get("output_mp4_path") or "").strip()
    if not mp4 or not Path(mp4).is_file():
        raise FileNotFoundError("Render the 9:16 Short MP4 first before running Visual QA.")
    work_dir = SHORTS_CACHE_DIR / short_id
    work_dir.mkdir(parents=True, exist_ok=True)
    spec = job.get("spec") if isinstance(job.get("spec"), dict) else {}
    meta = dict(job.get("render_meta") or {})
    qa_res = sqa.run_short_visual_qa(
        mp4,
        spec={**spec, "words": short_words(spec, short_id), "source_text": short_sources(job)},
        work_dir=work_dir,
        use_vision=use_vision,
        held=meta.get("held"),
    )
    meta["visual_qa"] = qa_res
    updated = update_short_job(short_id, render_meta=meta)
    return {"ok": True, "visual_qa": qa_res, "job": updated}


def prune_shorts_cache(max_dirs: int = 3, keep_id: str = "", max_total_gb: float = 12.0) -> int:
    """Keep ~/.clipcutter/shorts_cache lean so ProRes/float_step temp files never fill the SSD.

    - Cleans disposable scratch files (`float_step_*.mp4`, `reel_part_*.mp4`) and superseded
      duplicate caches inside active `sh_*` dirs (keeping only the latest copy of each).
    - Removes oldest `sh_*` dirs beyond `max_dirs` or when total size exceeds `max_total_gb`.
    """
    if not SHORTS_CACHE_DIR.is_dir():
        return 0
    dirs = [d for d in SHORTS_CACHE_DIR.iterdir() if d.is_dir() and d.name.startswith("sh_")]
    dirs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    with _CACHE_USERS_LOCK:
        busy = set(_CACHE_USERS)

    # Leftovers from interrupted video scans: scratch only, never read back.
    for d in SHORTS_CACHE_DIR.glob("vid_align_*"):
        try:
            if d.is_dir() and time.time() - d.stat().st_mtime > 86400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass

    # First sweep superseded duplicates & scratch files inside every Short cache dir
    for d in dirs:
        if d.name in busy:
            continue
        for pat in ("float_step_*.mp4", "float_card_*.mov", "reel_part_*.mp4", "concat_*.txt", ".*.part*"):
            for f in d.glob(pat):
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass
        for pat in ("base_presenter_*.mp4", "gap_camera_*.mp4", "beat_reel_*.mp4", "beat_reel_*.audio.json"):
            files = sorted(d.glob(pat), key=lambda x: x.stat().st_mtime, reverse=True)
            for f in files[1:]:
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass
        rc = d / "remotion_cache"
        if rc.is_dir():
            for pat in ("short__captions_overlay_*.mov", "short__banner_overlay_*.mov"):
                files = sorted(rc.glob(pat), key=lambda x: x.stat().st_mtime, reverse=True)
                for f in files[1:]:
                    try:
                        f.unlink(missing_ok=True)
                    except OSError:
                        pass

    removed = 0
    kept: List[Path] = []
    for idx, d in enumerate(dirs):
        if idx >= max_dirs and d.name != keep_id and d.name not in busy:
            try:
                shutil.rmtree(d, ignore_errors=True)
                removed += 1
            except OSError:
                pass
        else:
            kept.append(d)

    # Also enforce a hard disk-budget cap across remaining Short cache dirs
    def _dir_bytes(p: Path) -> int:
        tot = 0
        try:
            for f in p.rglob("*"):
                if f.is_file():
                    tot += f.stat().st_size
        except OSError:
            pass
        return tot

    limit_bytes = int(max(2.0, float(max_total_gb)) * (1024 ** 3))
    sizes = [(d, _dir_bytes(d)) for d in kept]
    total_b = sum(sz for _, sz in sizes)
    for d, sz in reversed(sizes):
        if total_b <= limit_bytes:
            break
        if d.name == keep_id or d.name in busy:
            continue
        try:
            shutil.rmtree(d, ignore_errors=True)
            total_b -= sz
            removed += 1
        except OSError:
            pass

    # Sweep unreferenced Short uploads/user_assets/filmstrips older than 14 days (NEVER deleting anything referenced by a Short!)
    try:
        prune_unreferenced_short_uploads(max_age_days=14)
    except Exception:
        pass

    return removed


def prune_unreferenced_short_uploads(max_age_days: int = 14) -> int:
    """Remove old files in shorts_cache/{uploads,user_assets,filmstrips} that no Short job references."""
    if not SHORTS_CACHE_DIR.is_dir():
        return 0
    cutoff = time.time() - max(1, int(max_age_days)) * 86400
    referenced: set[str] = set()
    try:
        with with_db() as conn:
            rows = conn.execute("SELECT spec_json FROM short_jobs").fetchall()
        for r in rows:
            raw = str(r["spec_json"] or "")
            if not raw:
                continue
            try:
                spec = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(spec, dict):
                continue
            for k in ("source_video", "filmstrip_path"):
                v = str(spec.get(k) or "").strip()
                if v:
                    referenced.add(str(Path(v).resolve()))
                    referenced.add(Path(v).name)
            for b in (spec.get("beats") or []):
                if isinstance(b, dict):
                    for k in ("video_path", "image_path", "file_path"):
                        v = str(b.get(k) or "").strip()
                        if v:
                            referenced.add(str(Path(v).resolve()))
                            referenced.add(Path(v).name)
            for a in (spec.get("custom_assets") or []):
                if isinstance(a, dict):
                    for k in ("path", "video_path", "image_path"):
                        v = str(a.get(k) or "").strip()
                        if v:
                            referenced.add(str(Path(v).resolve()))
                            referenced.add(Path(v).name)
    except Exception:
        # If DB cannot be queried, refuse to delete any user upload
        return 0

    removed = 0
    for sub in ("uploads", "user_assets", "filmstrips"):
        sub_dir = SHORTS_CACHE_DIR / sub
        if not sub_dir.is_dir():
            continue
        for f in sub_dir.iterdir():
            if not f.is_file():
                continue
            try:
                if f.stat().st_mtime >= cutoff:
                    continue
                if str(f.resolve()) in referenced or f.name in referenced:
                    continue
                f.unlink(missing_ok=True)
                removed += 1
            except OSError:
                pass
    return removed


def _export_media_sig(src: Path, params: Dict[str, Any]) -> str:
    st = src.stat()
    blob = json.dumps([str(src.resolve()), st.st_size, st.st_mtime_ns, params], sort_keys=True)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def _read_export_sigs(media_dir: Path) -> Dict[str, str]:
    try:
        data = json.loads((media_dir / ".media_sigs.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _export_media_stale(dst: Path, src: Path, params: Dict[str, Any]) -> bool:
    """True when an exported Resolve clip must be rebuilt.

    Clip names stay the same between exports so timelines already in Resolve keep their links.
    File dates alone miss edits such as a new duration, start offset, fit or caption position.
    """
    if not dst.is_file() or dst.stat().st_size <= 1024:
        return True
    return _read_export_sigs(dst.parent).get(dst.name) != _export_media_sig(src, params)


def _mark_export_media(dst: Path, src: Path, params: Dict[str, Any]) -> None:
    sigs = _read_export_sigs(dst.parent)
    sigs[dst.name] = _export_media_sig(src, params)
    tmp = dst.parent / f".media_sigs.{uuid.uuid4().hex[:8]}.tmp"
    try:
        tmp.write_text(json.dumps(sigs), encoding="utf-8")
        os.replace(tmp, dst.parent / ".media_sigs.json")
    except OSError as e:
        log.debug("Export signature not saved: %s", e)
    finally:
        tmp.unlink(missing_ok=True)


def _pad_alpha_mov_to_1080x1920(
    src_mov: Path,
    out_mov: Path,
    *,
    x: int = 0,
    y: int = 0,
    move: str = "",
) -> Path:
    """Pad a smaller transparent RGBA `.mov` onto a full 1080x1920 ProRes 4444 alpha canvas for DaVinci Resolve."""
    out_mov.parent.mkdir(parents=True, exist_ok=True)
    placed: Dict[str, Any] = {"x": int(x), "y": int(y)}
    if move:
        placed["move"] = move
    if not _export_media_stale(out_mov, src_mov, placed):
        return out_mov
    tmp = out_mov.with_name(f".{out_mov.stem}_{uuid.uuid4().hex[:8]}.mov")
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-i", str(src_mov),
                "-vf", f"format=yuva444p10le,{_place_on_canvas(x, y, move)}",
                "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                "-an", str(tmp),
            ],
            capture_output=True, text=True, timeout=1800,
        )
        if res.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 1024:
            raise RuntimeError(f"Alpha track pad failed ({src_mov.name}): {(res.stderr or '')[-240:]}")
        os.replace(tmp, out_mov)
        _mark_export_media(out_mov, src_mov, placed)
        return out_mov
    finally:
        tmp.unlink(missing_ok=True)


def _find_cached_remotion_clip(remotion_cache: Path, prefix: str) -> Optional[Path]:
    """Return newest cached Remotion render matching `prefix*` (>10KB)."""
    if not remotion_cache.is_dir():
        return None
    cands = [
        p for p in remotion_cache.iterdir()
        if p.is_file() and p.name.startswith(prefix) and p.stat().st_size > 10_000
    ]
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


def _build_split_top_clip(
    beat: Dict[str, Any], dur_sec: float, out_mov: Path, rendered_motion_map: Optional[Dict[str, str]] = None
) -> Path:
    """Build a `split_media_top` beat: opaque in the top 1080x1080, transparent over the speaker."""
    import cc_short_video as sv

    top = out_mov.with_name(f".{out_mov.stem}_{uuid.uuid4().hex[:8]}_top.mp4")
    part = out_mov.with_name(f".{out_mov.stem}_{uuid.uuid4().hex[:8]}.mov")
    try:
        sv._normalize_beat_media(
            beat, target_w=1080, target_h=1080, dur_sec=dur_sec, out_mp4=top, fps=30,
            rendered_motion_map=rendered_motion_map,
        )
        res = subprocess.run(
            [
                "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(top),
                "-vf", "format=rgba,pad=1080:1920:0:0:color=black@0",
                "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                "-c:a", "pcm_s16le", str(part),
            ],
            capture_output=True, text=True, timeout=1800,
        )
        if res.returncode != 0 or not part.is_file():
            raise RuntimeError(f"Split-screen clip build failed: {(res.stderr or '')[-240:]}")
        os.replace(part, out_mov)
        return out_mov
    finally:
        top.unlink(missing_ok=True)
        part.unlink(missing_ok=True)


@_uses_short_cache
def export_short_job_fcpxml(
    short_id: str,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, Any]:
    """Export a true multi-track, real-time editable 1080x1920 DaVinci Resolve project bundle (.fcpxml + .srt + Media/ + Originals/).

    Every layer lands on its own track in Resolve:
      - V1/A1: Clean 1080x1920 Royal Navy backdrop (or camera) + synced audio (ZERO baked graphics!)
      - V2   : Every Remotion motion graphic, uploaded video clip, and uploaded image as independent movable clips
      - V3   : Transparent Virtual Green Screen presenter cutout (for `presenter_cutout` — graphics on V2 slide BEHIND you!)
      - V4   : Transparent WhisperX kinetic captions (repositionable/mutable in Resolve)
      - V5   : Optional transparent Opening Hook Banner
    """
    import cc_short_video as sv

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    def _p(pct: float, msg: str):
        if progress_cb:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass

    spec = dict(job.get("spec") or {})
    meta = dict(job.get("render_meta") or {})
    layout = str(job.get("layout") or spec.get("layout") or "presenter_cutout").strip().lower()
    out_dir = _resolve_short_output_dir(job)
    slug = _sanitize_slug(f"{job.get('ticker') or 'SHORT'}_{job.get('title') or short_id}", short_id)
    out_mp4_str = (job.get("output_mp4_path") or "").strip()
    out_mp4 = Path(out_mp4_str) if out_mp4_str and Path(out_mp4_str).is_file() else (out_dir / f"{slug}_{short_id[-4:]}.mp4")

    work_dir = SHORTS_CACHE_DIR / short_id
    remotion_cache = work_dir / "remotion_cache"

    # Dedicated self-contained Resolve project folder so every file stays neatly together
    bundle_dir = out_dir / f"{slug}_{short_id[-4:]}_Resolve"
    media_dir = bundle_dir / "Media"
    originals_dir = bundle_dir / "Originals"
    media_dir.mkdir(parents=True, exist_ok=True)
    originals_dir.mkdir(parents=True, exist_ok=True)

    dur_sec = float(meta.get("duration_sec") or 0.0)
    if dur_sec <= 0.1 and out_mp4.is_file():
        try:
            dur_sec = float(sv._probe_media(out_mp4).get("duration") or 0.0)
        except Exception:
            pass
    if dur_sec <= 0.1:
        segs = spec.get("segments") or []
        if segs:
            dur_sec = sum(max(0.0, float(s.get("end", 0)) - float(s.get("start", 0))) for s in segs)
    if dur_sec <= 0.1:
        dur_sec = 30.0

    # Locate synced audio source (prefer final rendered MP4, else stitched source, else raw source video)
    audio_src: Optional[Path] = None
    if out_mp4.is_file():
        audio_src = out_mp4
    else:
        stitched = sorted(work_dir.glob("stitched_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True) if work_dir.is_dir() else []
        if stitched:
            audio_src = stitched[0]
        elif spec.get("source_video") and Path(str(spec["source_video"])).is_file():
            audio_src = Path(str(spec["source_video"]))

    # 1. Track V1 / A1 + Track V3 (Virtual Green Screen Presenter Alpha Cutout)
    v3_presenter_mov: Optional[Path] = None
    base_video: Optional[Path] = None

    if layout == "presenter_cutout":
        # Find already-keyed presenter alpha .mov from meta or shorts_cache
        mat_path_str = str((meta.get("matting") or {}).get("output_path") or "").strip()
        raw_alpha = Path(mat_path_str) if (mat_path_str and Path(mat_path_str).is_file()) else None
        if raw_alpha is None and work_dir.is_dir():
            alphas = sorted(work_dir.glob("presenter_alpha_*.mov"), key=lambda p: p.stat().st_mtime, reverse=True)
            if alphas:
                raw_alpha = alphas[0]

        if raw_alpha is not None and raw_alpha.is_file():
            _p(12.0, "Building clean V1 Royal Navy backdrop + synced audio…")
            navy_av = media_dir / "00_Navy_Backdrop_Audio.mp4"
            cmd_bg = [
                "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"color=c=#050B2F:s=1080x1920:r=30:d={dur_sec:.3f}",
            ]
            if audio_src and audio_src.is_file():
                cmd_bg += ["-i", str(audio_src), "-map", "0:v:0", "-map", "1:a?", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2"]
            else:
                cmd_bg += ["-map", "0:v:0", "-an"]
            cmd_bg += [*sv._h264_encode_args(bitrate="6M", crf="18"), "-shortest", "-movflags", "+faststart", str(navy_av)]
            r_bg = subprocess.run(cmd_bg, capture_output=True, text=True)
            if r_bg.returncode == 0 and navy_av.is_file():
                base_video = navy_av

            _p(25.0, "Exporting Virtual Green Screen presenter cutout (V3 alpha ProRes 4444)…")
            a_info = sv._probe_media(raw_alpha)
            pw = int(a_info.get("width") or 750)
            ph = int(a_info.get("height") or 844)
            presenter_x = str(spec.get("presenter_x") or "center").strip().lower()
            if presenter_x == "left":
                px = 20
            elif presenter_x == "right":
                px = max(0, 1080 - pw - 20)
            else:
                px = max(0, (1080 - pw) // 2)
            py = max(0, 1920 - ph)
            v3_presenter_mov = _pad_alpha_mov_to_1080x1920(
                raw_alpha,
                media_dir / "01_Presenter_Cutout_Alpha.mov",
                x=px,
                y=py,
            )

    # Fallback V1/A1 for non-cutout layouts (or if presenter matte not yet generated)
    if base_video is None or not base_video.is_file():
        cam_916 = work_dir / "cam_916.mp4"
        if cam_916.is_file() and audio_src and audio_src.is_file():
            cam_av = media_dir / "00_Camera_916_Audio.mp4"
            r_m = subprocess.run(
                [
                    "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-i", str(cam_916), "-i", str(audio_src),
                    "-map", "0:v:0", "-map", "1:a?", "-c", "copy", "-shortest", "-movflags", "+faststart",
                    str(cam_av),
                ],
                capture_output=True, text=True,
            )
            if r_m.returncode == 0 and cam_av.is_file():
                base_video = cam_av
    if base_video is None or not base_video.is_file():
        rb = meta.get("resolve_base")
        if rb and Path(str(rb)).is_file():
            base_video = Path(str(rb))
        elif out_mp4.is_file():
            base_video = out_mp4
        elif spec.get("source_video") and Path(str(spec["source_video"])).is_file():
            base_video = Path(str(spec["source_video"]))
        else:
            raise FileNotFoundError("Render the Short or attach a valid source video before exporting to Resolve.")

    # 2. Track V2: Every Motion Graphic, Uploaded Video, and Uploaded Image as independent movable clips!
    _p(48.0, "Packaging every motion graphic, video clip & uploaded image for V2…")
    # Same placement rules as the MP4: beats start after the opening hook and never overlap.
    no_prices = {h.get("id") for h in meta.get("held") or [] if h.get("no_prices")}
    intro = sv.plan_intro_and_beats(
        {**spec, "source_text": short_sources(job), "beats": [
            {**b, "price_missing": True} if str(b.get("id") or f"b{i + 1}") in no_prices else b
            for i, b in enumerate(b for b in (spec.get("beats") or []) if isinstance(b, dict))
        ]}, dur_sec, layout,
        words=short_words(spec, short_id),
    )
    beats = intro["beats"]
    v2_overlays: List[Dict[str, Any]] = []
    copied_originals: set = set()

    def _copy_original(src_p: Path, prefix: str = ""):
        if not src_p.is_file():
            return
        key = str(src_p.resolve())
        if key in copied_originals:
            return
        copied_originals.add(key)
        clean_name = re.sub(r"^ua_[0-9a-f]{8}_", "", src_p.name)
        dst = originals_dir / (f"{prefix}{clean_name}" if prefix else clean_name)
        if not dst.exists():
            try:
                shutil.copy2(src_p, dst)
            except Exception:
                pass

    total_beats = max(1, len(beats))
    for idx, b in enumerate(beats):
        _p(48.0 + 30.0 * (idx / float(total_beats)), f"Preparing V2 asset {idx + 1}/{total_beats}…")
        bid = str(b.get("id") or f"b{idx + 1}")
        b_start = max(0.0, float(b.get("start") or 0.0))
        b_end = max(b_start + 0.5, float(b.get("end") or (b_start + 4.0)))
        # Clamp slightly to next beat's start so V2 has zero collisions in Resolve
        if idx + 1 < len(beats):
            nxt_s = float(beats[idx + 1].get("start") or b_end)
            if nxt_s > b_start + 0.35 and b_end > nxt_s:
                b_end = nxt_s
        b_dur = max(0.5, b_end - b_start)

        raw_kind = str(b.get("kind") or "motion").strip().lower()
        raw_media_str = str(b.get("video_path") or b.get("image_path") or b.get("file_path") or "").strip()
        raw_media_p = Path(raw_media_str) if raw_media_str else None
        if raw_kind == "image" and raw_media_p and raw_media_p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
            raw_kind = "video"

        if raw_kind == "motion":
            tpl = str(b.get("template") or "short_stat_punch").strip()
            cached_clip = _find_cached_remotion_clip(remotion_cache, f"short_{bid}_{tpl}_") or _find_cached_remotion_clip(remotion_cache, f"short_{bid}_")
            if cached_clip and cached_clip.is_file():
                c_dur = float(sv._probe_media(cached_clip).get("duration") or 0.0)
                held = c_dur < b_dur - 0.15  # Remotion renders stop at 5.5s; longer beats hold the last frame
                media_dur = b_dur if held else c_dur
                params = {"dur": round(media_dur, 3), "held": held, "layout": layout}
                if layout == "floating_card" and held:
                    dst_clip = media_dir / f"{idx + 1:02d}_{bid}_{tpl}_ext.mov"  # keep the camera visible
                    if _export_media_stale(dst_clip, cached_clip, params):
                        sv.build_floating_card_clip(b, media_dur, dst_clip, rendered_motion_map={bid: str(cached_clip)})
                        _mark_export_media(dst_clip, cached_clip, params)
                elif layout == "split_media_top":
                    # The clip fills only the top 1080x1080; leave the speaker below uncovered.
                    dst_clip = media_dir / f"{idx + 1:02d}_{bid}_{tpl}_top.mov"
                    if _export_media_stale(dst_clip, cached_clip, params):
                        _build_split_top_clip({**b, "kind": "motion"}, media_dur, dst_clip, {bid: str(cached_clip)})
                        _mark_export_media(dst_clip, cached_clip, params)
                elif held:
                    dst_clip = media_dir / f"{idx + 1:02d}_{bid}_{tpl}_ext.mp4"
                    if _export_media_stale(dst_clip, cached_clip, params):
                        sv._normalize_beat_media(
                            b, target_w=1080, target_h=1920, dur_sec=media_dur, out_mp4=dst_clip, fps=30,
                            rendered_motion_map={bid: str(cached_clip)},
                        )
                        _mark_export_media(dst_clip, cached_clip, params)
                else:
                    dst_clip = media_dir / f"{idx + 1:02d}_{bid}_{tpl}{cached_clip.suffix}"
                    if _export_media_stale(dst_clip, cached_clip, params):
                        shutil.copy2(cached_clip, dst_clip)
                        _mark_export_media(dst_clip, cached_clip, params)
                c_dur = media_dur
                v2_overlays.append({
                    "file_path": str(dst_clip),
                    "start": b_start,
                    "end": b_end,
                    "media_duration_sec": max(b_dur, c_dur),
                    "name": f"{idx + 1:02d} {tpl.replace('short_', '').replace('_', ' ').title()}",
                    "lane": 1,
                })
        elif raw_kind in ("video", "image") and raw_media_p and raw_media_p.is_file():
            _copy_original(raw_media_p, prefix=f"{idx + 1:02d}_")
            clean_stem = re.sub(r"^ua_[0-9a-f]{8}_", "", raw_media_p.stem)
            clean_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", clean_stem).strip("_")[:42] or bid
            over_camera = layout in ("floating_card", "split_media_top")  # needs alpha so the camera shows
            dst_clip = media_dir / f"{idx + 1:02d}_{bid}_{clean_stem}{'.mov' if over_camera else '.mp4'}"
            # Give image clips extra source duration (min 12s) so Tevis can easily drag handles longer in Resolve!
            norm_dur = max(b_dur, 12.0) if raw_kind == "image" else max(b_dur, 1.0)
            beat_media = {**b, "kind": raw_kind, ("video_path" if raw_kind == "video" else "image_path"): str(raw_media_p)}
            params = {
                "dur": round(norm_dur, 3), "layout": layout, "fit": str(b.get("fit") or "contain"),
                "video_start": round(float(b.get("video_start") or 0.0), 3),
                "audio_mode": str(b.get("audio_mode") or ""),
            }
            if _export_media_stale(dst_clip, raw_media_p, params):
                try:
                    if layout == "floating_card":
                        sv.build_floating_card_clip(beat_media, norm_dur, dst_clip)
                    elif layout == "split_media_top":
                        _build_split_top_clip(beat_media, norm_dur, dst_clip)
                    else:
                        sv._normalize_beat_media(
                            beat_media, target_w=1080, target_h=1920, dur_sec=norm_dur, out_mp4=dst_clip, fps=30,
                        )
                    _mark_export_media(dst_clip, raw_media_p, params)
                except Exception as ne:
                    log.warning("Resolve V2 beat normalize skipped (%s): %s", bid, ne)
                    continue
            if dst_clip.is_file():
                v2_overlays.append({
                    "file_path": str(dst_clip),
                    "start": b_start,
                    "end": b_end,
                    "media_duration_sec": norm_dur,
                    "name": f"{idx + 1:02d} {clean_stem}",
                    "lane": 1,
                })

    # Where a graphic was held back, the full-screen camera covers both the backdrop and the cutout.
    v_camera: List[Dict[str, Any]] = []
    spans = sv.camera_spans(beats, dur_sec) if v3_presenter_mov else []
    stitched = sorted(work_dir.glob("stitched_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True) if spans else []
    if spans and not stitched:
        raise FileNotFoundError("A graphic was held back since the last render. Render the Short again, then export.")
    gap_cam = None
    if spans:
        host_src, host_focus = sv.host_camera(stitched[0], work_dir, spec, layout)
        gap_cam = sv._full_screen_camera(host_src, work_dir, host_focus)
    for i, (c0, c1) in enumerate(spans, start=1):
        dst_cam = media_dir / f"04_Full_Screen_Camera_{i:02d}.mp4"
        params = {"start": round(c0, 3), "dur": round(c1 - c0, 3)}
        if _export_media_stale(dst_cam, gap_cam, params):
            r_cam = subprocess.run(
                ["ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", f"{c0:.3f}", "-t", f"{c1 - c0:.3f}",
                 "-i", str(gap_cam), *sv._h264_encode_args(bitrate="14M", crf="17"), "-an", str(dst_cam)],
                capture_output=True, text=True,
            )
            if r_cam.returncode != 0:
                raise RuntimeError(f"Camera clip for Resolve failed: {(r_cam.stderr or '')[:200]}")
            _mark_export_media(dst_cam, gap_cam, params)
        v_camera.append({"file_path": str(dst_cam), "start": c0, "end": c1, "media_duration_sec": c1 - c0, "name": "Full-screen camera"})

    # Copy EVERY uploaded custom asset (even if removed/unplaced) into Originals/ so nothing is ever lost!
    for a_idx, asset in enumerate(spec.get("custom_assets") or [], start=1):
        if isinstance(asset, dict):
            ap = str(asset.get("path") or asset.get("video_path") or asset.get("image_path") or "").strip()
            if ap and Path(ap).is_file():
                _copy_original(Path(ap), prefix=f"uploaded_{a_idx:02d}_")

    # 3. Track V4: Transparent WhisperX Kinetic Captions (ProRes 4444 alpha 1080x1920)
    v3_cap: Optional[Path] = None
    cap_strip = str(meta.get("caption_strip") or "").strip()
    if not (cap_strip and Path(cap_strip).is_file()):
        found_cap = _find_cached_remotion_clip(remotion_cache, "short__captions_overlay_")
        if found_cap:
            cap_strip = str(found_cap)
    if cap_strip and Path(cap_strip).is_file():
        _p(82.0, "Exporting transparent WhisperX captions track (ProRes 4444 alpha)…")
        cap_y = max(0, min(1620, int(meta.get("caption_strip_y") if meta.get("caption_strip_y") is not None else 944)))
        v3_cap = _pad_alpha_mov_to_1080x1920(
            Path(cap_strip),
            media_dir / "02_Captions_Alpha.mov",
            x=0,
            y=cap_y,
            move=str(meta.get("caption_strip_move") or ""),
        )
        meta["resolve_captions"] = str(v3_cap)

    # 4. Track V5: Optional Opening Hook (Banner alpha OR Text Behind Head intro clip)
    v4_ban: Optional[Path] = None
    v4_ban_dur = 3.5
    found_ban = _find_cached_remotion_clip(remotion_cache, "short__banner_overlay_")
    # The cache can still hold a banner the user has since removed or replaced with the TBH hook.
    if intro["banner_enabled"] and found_ban and found_ban.is_file():
        _p(90.0, "Exporting opening Hook Banner alpha track…")
        try:
            v4_ban_dur = float(sv._probe_media(found_ban).get("duration") or 3.5)
        except Exception:
            v4_ban_dur = 3.5
        v4_ban = _pad_alpha_mov_to_1080x1920(
            found_ban,
            media_dir / "03_Hook_Banner_Alpha.mov",
            x=0,
            y=0,  # the MP4 overlays this strip at the very top; its own topY prop sets the inset
        )

    v_tbh: Optional[Path] = None
    v_tbh_dur = float(intro.get("tbh_dur") or 2.5)
    if intro["tbh_enabled"]:
        tbh_src_str = str(meta.get("tbh_intro_path") or "").strip()
        tbh_src = Path(tbh_src_str) if (tbh_src_str and Path(tbh_src_str).is_file()) else None
        if tbh_src is None and work_dir.is_dir():
            tbh_cands = sorted(work_dir.glob("tbh_intro_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
            if tbh_cands:
                tbh_src = tbh_cands[0]
        if tbh_src is not None and tbh_src.is_file():
            _p(91.0, "Exporting Text Behind Head opening hook track…")
            try:
                probed_d = float(sv._probe_media(tbh_src).get("duration") or 0.0)
                if probed_d > 0.2:
                    v_tbh_dur = min(v_tbh_dur, probed_d)
            except Exception:
                pass
            dst_tbh = media_dir / "03_Text_Behind_Head_Intro.mp4"
            tbh_params = {"dur": round(v_tbh_dur, 3)}
            if _export_media_stale(dst_tbh, tbh_src, tbh_params):
                shutil.copy2(tbh_src, dst_tbh)
                _mark_export_media(dst_tbh, tbh_src, tbh_params)
            v_tbh = dst_tbh

    _p(95.0, "Writing multi-track 1080×1920 DaVinci Resolve .fcpxml + .srt…")
    fcpxml_out = bundle_dir / f"{slug}_{short_id[-4:]}_Resolve.fcpxml"
    fcpxml_path = export_short_fcpxml(
        base_video_path=base_video,
        duration_sec=dur_sec,
        out_fcpxml=fcpxml_out,
        timeline_name=f"{job.get('title') or slug} (9:16 Editable)",
        v2_overlays=v2_overlays,
        v3_presenter_mov=v3_presenter_mov,
        camera_clips=v_camera,
        v_tbh_mov=v_tbh,
        v_tbh_dur_sec=v_tbh_dur,
        v3_captions_mov=v3_cap,
        v4_banner_mov=v4_ban,
        v4_banner_dur_sec=v4_ban_dur,
    )

    srt_path = job.get("srt_path") or ""
    words = spec.get("words") or []
    if words:
        srt_path = export_short_srt(words, bundle_dir / f"{slug}_{short_id[-4:]}_Resolve.srt")

    updated = update_short_job(short_id, fcpxml_path=fcpxml_path, srt_path=srt_path, render_meta=meta)
    _p(100.0, "Multi-track Resolve project ready!")
    return {
        "ok": True,
        "fcpxml_path": fcpxml_path,
        "bundle_dir": str(bundle_dir),
        "originals_dir": str(originals_dir),
        "srt_path": srt_path,
        "tracks": {
            "v1_base": str(base_video),
            "v2_clips_count": len(v2_overlays),
            "v3_presenter_alpha": str(v3_presenter_mov) if v3_presenter_mov else "",
            "v4_captions_alpha": str(v3_cap) if v3_cap else "",
            "v5_banner_alpha": str(v4_ban) if v4_ban else "",
            "tbh_intro_clip": str(v_tbh) if v_tbh else "",
            "originals_copied": len(copied_originals),
        },
        "job": updated,
    }


def generate_short_voice_hook(
    short_id: str,
    text: str,
    ref_source: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate an optional 2s local Chatterbox voice-hook WAV in Tevis's exact voice for a Short lacking a clean intro."""
    import cc_voice_patch as voice_patch

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")
    spec = dict(job.get("spec") or {})
    ref = (ref_source or spec.get("source_video") or "").strip()
    if not ref or not Path(ref).is_file():
        raise FileNotFoundError("A source video/audio file is required as the voice reference.")

    out_dir = _resolve_short_output_dir(job)
    out_wav = out_dir / f"voice_hook_{short_id}.wav"
    meta = voice_patch.generate_voice_patch(text=text, out_wav=out_wav, ref_source=ref)
    spec["voice_hook"] = {
        "text": meta["text"],
        "wav_path": meta["output_path"],
        "duration_sec": meta.get("duration_sec", 0.0),
    }
    updated = update_short_job(short_id, spec=spec)
    return {"ok": True, "voice_hook": meta, "job": updated}


def generate_short_packaging(
    short_id: str,
    use_llm: bool = True,
    long_form_url: str = "",
    plan_only: bool = False,
) -> Dict[str, Any]:
    """Generate & persist a 3-Platform Packaging Pack (YT Shorts, IG Reels, TikTok + Cover brief) for a Short job."""
    import cc_title_lab as tlab

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    spec = dict(job.get("spec") or {})
    transcript = short_spoken(job)
    pack = tlab.generate_shorts_packaging_pack(
        transcript=transcript,
        ticker=job.get("ticker") or "",
        topic=job.get("title") or "",
        hook_line=str(spec.get("hook_line") or ""),
        banner=spec.get("banner") if isinstance(spec.get("banner"), dict) else None,
        long_form_url=long_form_url,
        use_llm=use_llm,
        plan_only=plan_only,
    )
    pack = cc_names.fix_text(pack, spec, job.get("title") or "", short_sources(job).get("script") or "")

    updated = merge_packaging(short_id, {**pack, "texts_for": said_key(job), "texts_edited": False})
    return {"ok": True, "packaging": pack, "job": updated}


def render_short_cover(
    short_id: str,
    *,
    headline: str = "",
    kicker: str = "",
    stat_badge: str = "",
    sentiment: str = "",
    palette_id: str = "",
    headshot_id: str = "",
    headshot_path: str = "",
    include_sparkline: bool = False,
    ai_polish: bool = False,
) -> Dict[str, Any]:
    """Render a 1080x1920 Vertical Cover (+ IG 4:5 center crop + Safe-Zone Guide, with optional Nano Banana 3 AI Polish) for a Short job."""
    import cc_thumbnail_studio as tstudio

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    spec = dict(job.get("spec") or {})
    pkg = dict(job.get("packaging") or {})
    cb = dict(pkg.get("cover_brief") or {})
    ban = dict(spec.get("banner") or {})

    eff_ticker = (job.get("ticker") or ban.get("ticker") or "").strip().upper()
    eff_hl = (headline or cb.get("headline") or ban.get("headline") or job.get("title") or "MARKET SIGNAL").strip()
    eff_kicker = (kicker or cb.get("kicker") or ban.get("kicker") or (f"{eff_ticker} BREAKDOWN" if eff_ticker else "MARKET SIGNAL")).strip()
    eff_stat = (stat_badge if stat_badge is not None and stat_badge != "" else (cb.get("stat_badge") or ban.get("badge") or "")).strip()
    eff_sent = (sentiment or cb.get("sentiment") or ban.get("sentiment") or "neutral").strip().lower()
    eff_pal = (palette_id or cb.get("recommended_palette") or ("sofi_teal" if eff_ticker == "SOFI" else "royal_navy_gold")).strip()

    out_dir = _resolve_short_output_dir(job)
    slug = _sanitize_slug(f"{eff_ticker or 'SHORT'}_{job.get('title') or short_id}", short_id)

    res = tstudio.render_short_cover_916(
        headline=eff_hl,
        ticker=eff_ticker,
        kicker=eff_kicker,
        stat_badge=eff_stat,
        sentiment=eff_sent,
        palette_id=eff_pal,
        headshot_id=headshot_id,
        headshot_path=headshot_path,
        include_sparkline=include_sparkline,
        ai_polish=ai_polish,
        out_dir=out_dir,
        stem=f"{slug}_{short_id[-4:]}",
        render_guide=True,
        render_ig45_crop=True,
    )

    brief = {
        **cb,
        "headline": res["headline"],
        "kicker": res["kicker"],
        "stat_badge": res["stat_badge"],
        "sentiment": eff_sent,
        "recommended_palette": res["palette_id"],
    }
    updated = merge_packaging(short_id, {"cover": res, "cover_brief": brief})
    return {"ok": True, "cover": res, "job": updated}


_MINE_TASKS: Dict[str, Dict[str, Any]] = {}
_MINE_TASKS_LOCK = threading.Lock()
_MINE_EXEC_LOCK = threading.Lock()
_RENDER_EXEC_LOCK = threading.Lock()


def _prune_finished_tasks(keep: int = 60) -> None:
    """Drop the oldest finished tasks (each holds full job documents). Caller holds the lock."""
    done = [t for t in _MINE_TASKS.values() if t.get("status") != "running"]
    done.sort(key=lambda t: float(t.get("started_at") or 0.0))
    for t in done[:max(0, len(done) - keep)]:
        _MINE_TASKS.pop(t["task_id"], None)


def start_mine_shorts_task(
    source_kind: str,
    target_id: str | Path,
    count: Optional[int] = 0,
    use_llm: bool = True,
    project_id: str = "",
    ticker: str = "",
    topic: str = "",
) -> Dict[str, Any]:
    """Run Shorts mining in a serialized background queue (prevents Numba/MLX multi-thread SIGABRT & WKWebView 60s timeout)."""
    target_id_str = str(target_id)
    with _MINE_TASKS_LOCK:
        # Deduplicate repeated clicks on the same source while it is still queued or running
        for existing in _MINE_TASKS.values():
            if (
                existing.get("status") == "running"
                and existing.get("source_kind") == source_kind
                and existing.get("target_id") == target_id_str
            ):
                return {
                    "ok": True,
                    "async": True,
                    "task_id": existing["task_id"],
                    "status": "running",
                    "message": existing.get("message") or "Already mining this clip…",
                }
        _prune_finished_tasks()
        active_other = sum(
            1
            for existing in _MINE_TASKS.values()
            if existing.get("status") == "running" and existing.get("source_kind") in ("clip", "edited_video", "roughcut")
        )
        tid = f"mine_{uuid.uuid4().hex[:10]}"
        running_msg = (
            "Transcribing & mining Shorts (Gemini Flash + auto-fallback)…"
            if source_kind in ("clip", "edited_video")
            else "Mining standalone Shorts (Gemini Flash + auto-fallback)…"
        )
        init_msg = (
            f"Queued (#{active_other + 1}) — waiting for active clip to finish…"
            if active_other > 0
            else running_msg
        )
        task: Dict[str, Any] = {
            "task_id": tid,
            "source_kind": source_kind,
            "target_id": target_id_str,
            "status": "running",
            "message": init_msg,
            "started_at": time.time(),
            "result": None,
            "error": "",
        }
        _MINE_TASKS[tid] = task

    def _worker():
        try:
            with _MINE_EXEC_LOCK, cc_work.work("Shorts ideas", target_id_str):
                def _prog(msg: str) -> None:
                    task["message"] = msg

                task["message"] = running_msg
                if source_kind == "clip":
                    res = mine_shorts_from_clip(target_id_str, count=count, use_llm=use_llm)
                elif source_kind == "edited_video":
                    res = mine_shorts_from_video_file(
                        target_id_str,
                        project_id=project_id,
                        ticker=ticker,
                        topic=topic,
                        count=count,
                        use_llm=use_llm,
                        progress_cb=_prog,
                    )
                else:
                    res = mine_shorts_from_roughcut(target_id_str, count=count, use_llm=use_llm)

                task["status"] = "done"
                task["result"] = res
                n_found = len(res.get("jobs") or [])
                task["message"] = f"Found {n_found} idea{'' if n_found == 1 else 's'} for you to pick from"
        except Exception as e:
            log.warning("Background Short mine (%s:%s) failed: %s", source_kind, target_id, e)
            task["status"] = "error"
            task["error"] = str(e)[:300]
            task["message"] = f"Failed: {str(e)[:120]}"

    threading.Thread(target=_worker, daemon=True).start()
    return {
        "ok": True,
        "async": True,
        "task_id": tid,
        "status": "running",
        "message": task["message"],
    }


def start_direct_short_task(
    short_id: str,
    *,
    use_llm: bool = True,
    auto_apply_layout: bool = True,
    tighten_script: bool = True,
    motion_density: Optional[str] = None,
    director: Optional[str] = None,
) -> Dict[str, Any]:
    """Run AI Shorts Producer & Visual Director asynchronously (immune to WKWebView 60s HTTP timeout)."""
    with _MINE_TASKS_LOCK:  # a second click joins the run already in progress
        for existing in _MINE_TASKS.values():
            if (
                existing.get("status") == "running"
                and existing.get("source_kind") == "direct"
                and existing.get("target_id") == short_id
            ):
                return {
                    "ok": True, "async": True, "task_id": existing["task_id"],
                    "status": "running", "message": existing["message"],
                }
        _prune_finished_tasks()
    tid = f"dir_{uuid.uuid4().hex[:10]}"
    task: Dict[str, Any] = {
        "task_id": tid,
        "source_kind": "direct",
        "target_id": short_id,
        "status": "running",
        "message": "AI Shorts Producer tightening script & directing word-synced visuals…",
        "started_at": time.time(),
        "result": None,
        "error": "",
    }
    with _MINE_TASKS_LOCK:
        _MINE_TASKS[tid] = task

    def _worker():
        try:
            import cc_shorts_director as sdir

            with cc_work.work("Short AI edit", short_id):
                res = sdir.direct_short_job(
                    short_id,
                    use_llm=use_llm,
                    auto_apply_layout=auto_apply_layout,
                    tighten_script=tighten_script,
                    motion_density=motion_density,
                    director=director,
                    say=lambda message: task.update(message=message),
                )
            task["status"] = "done"
            task["result"] = res
            task["message"] = f"Directed {res.get('producer_brief', {}).get('beats_count', 0)} dynamic beats ({res.get('engine', 'AI')})"
        except Exception as e:
            log.warning("AI Shorts Director failed for %s: %s", short_id, e)
            task["status"] = "error"
            task["error"] = str(e)[:300]
            task["message"] = f"Failed: {str(e)[:120]}"

    threading.Thread(target=_worker, daemon=True).start()
    return {
        "ok": True,
        "async": True,
        "task_id": tid,
        "status": "running",
        "message": task["message"],
    }


def get_mine_shorts_task(task_id: str) -> Optional[Dict[str, Any]]:
    t = _MINE_TASKS.get(task_id)
    if not t:
        return None
    out = dict(t)
    out["elapsed_sec"] = round(time.time() - float(t.get("started_at") or time.time()), 1)
    return out


def start_render_short_job(short_id: str, also_export_fcpxml: bool = True) -> Dict[str, Any]:
    """Kick off background render of a Short job."""
    with with_db() as conn:
        claim = conn.execute(
            "UPDATE short_jobs SET status='rendering', progress=1.0, status_message=?, "
            "error_text='', updated_at=CURRENT_TIMESTAMP WHERE id=? AND status != 'rendering'",
            ("Queued for 9:16 render…", short_id),
        )
        conn.commit()
    if not claim.rowcount:
        job = get_short_job(short_id)
        if not job:
            raise FileNotFoundError(f"Short job not found: {short_id}")
        return {"ok": True, "job": job}

    def fail_if_active(exc):
        with with_db() as conn:
            conn.execute(
                "UPDATE short_jobs SET status='error', error_text=?, status_message='Render failed', "
                "updated_at=CURRENT_TIMESTAMP WHERE id=? AND status='rendering'",
                (str(exc)[:400], short_id),
            )
            conn.commit()

    def _run():
        try:
            with _RENDER_EXEC_LOCK, cc_work.work("Short render", short_id):
                render_short_job_sync(short_id, also_export_fcpxml=also_export_fcpxml)
        except Exception as exc:
            fail_if_active(exc)

    try:
        threading.Thread(target=_run, daemon=True).start()
    except Exception as exc:
        fail_if_active(exc)
        raise
    return {"ok": True, "job": get_short_job(short_id)}


def update_short_words(
    short_id: str,
    words: List[Dict[str, Any]],
    *,
    also_rerender: bool = False,
) -> Dict[str, Any]:
    """Save inline caption/transcript word edits while preserving exact 20ms WhisperX timestamps.

    Because stitched source video, RVM alpha matting, and all Remotion motion beats remain 100% cached,
    re-rendering after a caption edit ONLY re-burns the compact 1080x300 Caption Strip (~10-15s)!
    """
    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    cleaned: List[Dict[str, Any]] = []
    for w in (words or []):
        if not isinstance(w, dict):
            continue
        txt = str(w.get("word") or "").strip()
        if not txt:
            continue
        s = max(0.0, float(w.get("start") or 0.0))
        e = max(s + 0.04, float(w.get("end") or (s + 0.2)))
        cleaned.append({"word": txt, "start": round(s, 3), "end": round(e, 3)})

    spec = dict(job.get("spec") or {})
    before = [str(w.get("word") or "") for w in spec.get("words") or []]
    spec["words"] = cleaned
    spec["names_ok"] = sorted({*(spec.get("names_ok") or []), *cc_names.typed(before, [w["word"] for w in cleaned])})

    # Immediately refresh synced .srt file if one already exists on disk
    srt_path = (job.get("srt_path") or "").strip()
    if srt_path and cleaned:
        try:
            export_short_srt(cleaned, Path(srt_path))
        except Exception:
            pass

    updated = update_short_job(short_id, spec=spec)
    if also_rerender and updated:
        start_render_short_job(short_id, also_export_fcpxml=True)
        updated = get_short_job(short_id)
    return {"ok": True, "words_count": len(cleaned), "rerender_started": bool(also_rerender), "job": updated}


def adjust_short_bounds(
    short_id: str,
    *,
    delta_start_sec: float = 0.0,
    delta_end_sec: float = 0.0,
    extend_to_sentence_end: bool = False,
    through_sec: float = 0.0,
) -> Dict[str, Any]:
    """Extend or trim the opening/closing edge of a Short WITHOUT regenerating beats or re-mining!

    - Preserves 100% of directed visual beats, thesis, layout, banner, and cover.
    - Remaps WhisperX caption words from the parent Rough Cut / clip to cover the added tail/head,
      while preserving any manual caption edits Tevis already made to earlier words.
    - When `extend_to_sentence_end=True`, snaps the end cleanly to the next sentence boundary (. ? !)
      plus a crisp 0.28s breath so cut-off last sentences finish naturally.
    - `through_sec` adds everything he says up to that moment of the recording (see cc_short_fix.next_lines).
    """
    import cc_short_fix as short_fix
    import cc_shorts_director as sdir
    import cc_short_video as sv

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    spec = dict(job.get("spec") or {})
    segs = [
        {"start": float(s.get("start", 0.0)), "end": float(s.get("end", 0.0)), **({k: v for k, v in s.items() if k not in ("start", "end")})}
        for s in (spec.get("segments") or [])
        if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
    ]
    if not segs:
        cur_d = float(spec.get("duration_est_sec") or 30.0)
        segs = [{"start": 0.0, "end": cur_d, "role": "story"}]

    old_dur = round(sum(max(0.0, s["end"] - s["start"]) for s in segs), 2)
    old_start = segs[0]["start"]
    old_end = segs[-1]["end"]

    # Determine source video max duration safely
    src_dur = 0.0
    src_v = str(spec.get("source_video") or "").strip()
    if src_v and os.path.isfile(src_v):
        try:
            src_dur = float(sv._probe_media(src_v).get("duration") or 0.0)
        except Exception:
            src_dur = 0.0

    # Load full parent WhisperX words for automatic caption extension & sentence-end snapping
    source_words, _ = sdir._load_source_words_and_kept_spans(job)
    if source_words:
        max_w_end = max(float(w.get("end") or 0.0) for w in source_words)
        if src_dur <= 0.0:
            src_dur = max_w_end + 1.0

    new_start = old_start
    new_end = old_end
    snapped_note = ""

    if through_sec:
        longer = short_fix.extend_through(job, segs, float(through_sec))
        if longer[-1]["end"] <= old_end:
            raise ValueError("That line is already in this Short.")
        segs, new_end = longer, longer[-1]["end"]
    elif extend_to_sentence_end:
        # Case A: Look for completion of a cut-off sentence right after old_end (within 14s, no outtake gap)
        found_end = None
        next_kept_seg = None
        if source_words:
            trailing = [
                w for w in source_words
                if float(w.get("end") or 0.0) >= old_end - 0.12
                and float(w.get("start") or 0.0) <= old_end + 14.0
            ]
            # Only treat as continuous tail if the first trailing word begins within 2.5s of old_end
            if trailing and float(trailing[0].get("start") or 0.0) <= old_end + 2.5:
                for w in trailing:
                    wt = str(w.get("word") or "").strip()
                    we = float(w.get("end") or 0.0)
                    if we > old_end + 0.08 and wt.endswith((".", "?", "!")):
                        found_end = we + 0.28
                        break
                if found_end is None:
                    near_end = [float(w.get("end") or 0.0) for w in trailing if float(w.get("end") or 0.0) <= old_end + 4.5]
                    if near_end:
                        found_end = max(near_end) + 0.28
            else:
                # Case B (Rough Cut): old_end landed right before a cut-outtake gap!
                # Jump cleanly over the cut outtakes and append the NEXT kept sentence from the Rough Cut!
                after_gap = [w for w in source_words if float(w.get("start") or 0.0) > old_end + 0.15]
                if after_gap:
                    s_next = max(0.0, float(after_gap[0].get("start") or 0.0) - 0.08)
                    e_next = float(after_gap[0].get("end") or (s_next + 1.0))
                    for w in after_gap[:40]:
                        ws_t = float(w.get("start") or 0.0)
                        we_t = float(w.get("end") or 0.0)
                        if ws_t > s_next + 12.0:
                            break
                        e_next = we_t
                        if str(w.get("word") or "").strip().endswith((".", "?", "!")) and (e_next - s_next) >= 0.8:
                            break
                    next_kept_seg = {"start": round(s_next, 2), "end": round(e_next + 0.25, 2), "role": "story"}

        if next_kept_seg is not None:
            segs.append(next_kept_seg)
            new_end = next_kept_seg["end"]
            snapped_note = f"Added next kept sentence (+{round(next_kept_seg['end'] - next_kept_seg['start'], 1)}s)"
        elif found_end is not None and found_end > old_end + 0.15:
            new_end = round(found_end, 2)
            snapped_note = f"Extended +{round(new_end - old_end, 2)}s to finish last sentence"
        else:
            new_end = round(old_end + 2.0, 2)
            snapped_note = "Extended end +2.0s"
    else:
        if delta_start_sec:
            new_start = round(max(0.0, old_start + float(delta_start_sec)), 2)
        if delta_end_sec:
            new_end = round(old_end + float(delta_end_sec), 2)

    # Clamp safely so first/last segments stay valid
    if len(segs) == 1:
        if new_start >= new_end - 0.8:
            new_start = max(0.0, round(new_end - 0.8, 2))
    else:
        if new_start >= segs[0]["end"] - 0.4:
            new_start = max(0.0, round(segs[0]["end"] - 0.4, 2))
        if new_end <= segs[-1]["start"] + 0.4:
            new_end = round(segs[-1]["start"] + 0.4, 2)

    if src_dur > 0.5:
        new_end = min(round(src_dur, 2), new_end)

    actual_delta_start = round(new_start - old_start, 3)
    segs[0]["start"] = round(new_start, 2)
    segs[-1]["end"] = round(new_end, 2)
    new_dur = round(sum(max(0.0, s["end"] - s["start"]) for s in segs), 2)

    # Preserve any manual caption word edits Tevis already made before remapping!
    prev_words = list(spec.get("words") or [])
    if source_words:
        remapped = remap_words_for_segments(source_words, segs)
        if prev_words and remapped:
            remapped = short_fix.keep_caption_edits(remapped, prev_words, actual_delta_start)
        new_words = remapped if remapped else prev_words
    else:
        # If no source transcript, shift existing words cleanly if start moved
        new_words = []
        for w in prev_words:
            ns = round(float(w.get("start", 0.0)) - actual_delta_start, 3)
            ne = round(float(w.get("end", 0.0)) - actual_delta_start, 3)
            if ne > 0.0 and ns < new_dur:
                new_words.append({"word": w["word"], "start": max(0.0, ns), "end": min(new_dur, ne)})

    added_words = max(0, len(new_words) - len(prev_words))

    # Keep ALL directed visual beats intact! Just shift if start moved & extend/clamp final beat to new_dur.
    beats = [dict(b) for b in (spec.get("beats") or [])]
    if beats:
        if abs(actual_delta_start) > 0.01:
            for idx_b, b in enumerate(beats):
                if idx_b == 0:
                    b["start"] = 0.0
                    b["end"] = round(max(1.5, float(b.get("end", 4.0)) - actual_delta_start), 2)
                else:
                    b["start"] = round(max(0.0, float(b.get("start", 0.0)) - actual_delta_start), 2)
                    b["end"] = round(max(b["start"] + 1.0, float(b.get("end", b["start"] + 3.0)) - actual_delta_start), 2)
        # Keep motion beats extending cleanly to new_dur (preserve video inserts separately)
        motion_beats = [b for b in beats if str(b.get("kind") or "motion").lower() not in ("video", "image")]
        if motion_beats:
            motion_beats[-1]["end"] = round(max(float(motion_beats[-1].get("start", 0.0)) + 1.0, new_dur), 2)

    # Keep the untightened baseline in step, or the next re-direct / tighten toggle undoes this edit.
    prev_segs = spec.get("segments") or []
    baseline = [dict(s) for s in (spec.get("original_segments") or [])]
    if baseline and prev_segs and segs:
        if abs(float(segs[0]["start"]) - float(prev_segs[0]["start"])) > 0.01:
            baseline[0]["start"] = segs[0]["start"]
        if abs(float(segs[-1]["end"]) - float(prev_segs[-1]["end"])) > 0.01:
            baseline[-1]["end"] = segs[-1]["end"]
        baseline = [s for s in baseline if float(s["end"]) - float(s["start"]) > MIN_STITCH_SEGMENT_SEC]
        if baseline:
            spec["original_segments"] = baseline

    spec["segments"] = segs
    spec["words"] = new_words
    spec["duration_est_sec"] = new_dur
    spec["beats"] = beats
    # Keep tightening state consistent if active
    if isinstance(spec.get("tightening"), dict) and spec["tightening"].get("enabled"):
        spec["tightening"]["tight_segments"] = segs
        spec["tightening"]["tight_dur_sec"] = new_dur

    updated = update_short_job(short_id, spec=spec)
    tail_preview = " ".join(w["word"] for w in new_words[-10:]) if new_words else ""
    if abs(new_dur - old_dur) < 0.05 and delta_end_sec > 0:
        msg = f"Already at end of source video ({src_dur:.1f}s) — cannot extend further"
    elif added_words > 0:
        msg = f"{snapped_note or f'Updated ({old_dur:.1f}s -> {new_dur:.1f}s)'} · +{added_words} words added!"
    elif delta_end_sec > 0:
        msg = f"Extended +{round(new_dur - old_dur, 1)}s (no spoken words in that silence — try 'Finish / Next Sentence' to pull the next kept line)"
    else:
        msg = snapped_note or f"Updated clip bounds ({old_dur:.1f}s -> {new_dur:.1f}s)"
    return {
        "ok": True,
        "old_dur_sec": old_dur,
        "new_dur_sec": new_dur,
        "added_words": added_words,
        "start_sec": segs[0]["start"],
        "end_sec": segs[-1]["end"],
        "tail_preview": tail_preview,
        "message": msg,
        "job": updated,
    }


VALID_CAPTION_STYLES = ("word_cut", "clean_bold", "marker_sweep", "karaoke", "gold_box", "off")


def _normalize_manual_segments(
    raw_segments: Optional[List[Dict[str, Any]]],
    total_dur: float,
) -> List[Dict[str, Any]]:
    """Validate & sort user-supplied keep segments within [0.0, total_dur]."""
    if not raw_segments or not isinstance(raw_segments, list):
        return [{"start": 0.0, "end": round(total_dur, 2), "role": "story"}]
    cleaned: List[Dict[str, Any]] = []
    for seg in raw_segments:
        if not isinstance(seg, dict):
            continue
        try:
            s0 = max(0.0, min(total_dur, float(seg.get("start", 0.0))))
            s1 = max(0.0, min(total_dur, float(seg.get("end", total_dur))))
        except (TypeError, ValueError):
            continue
        if s1 - s0 >= 0.25:
            cleaned.append({
                "start": round(s0, 2),
                "end": round(s1, 2),
                "role": str(seg.get("role") or "story"),
            })
    if not cleaned:
        return [{"start": 0.0, "end": round(total_dur, 2), "role": "story"}]
    cleaned.sort(key=lambda x: (x["start"], x["end"]))
    # Merge any overlapping/touching segments cleanly
    merged: List[Dict[str, Any]] = [cleaned[0]]
    for seg in cleaned[1:]:
        if seg["start"] <= merged[-1]["end"] + 0.05:
            merged[-1]["end"] = max(merged[-1]["end"], seg["end"])
        else:
            merged.append(seg)
    return merged


def import_edited_short_video(
    video_path: str | Path,
    *,
    project_id: str = "",
    ticker: str = "",
    title: str = "",
    layout: str = "presenter_cutout",
    matting_mode: str = "rvm",
    allow_ai_cuts: bool = False,
    auto_direct: bool = True,
    auto_render: bool = False,
    use_llm: bool = True,
    segments: Optional[List[Dict[str, Any]]] = None,
    caption_style: str = "clean_bold",
    caption_font_size: Optional[int] = None,
    caption_word_gap: Optional[int] = None,
    caption_letter_spacing: Optional[float] = None,
    max_words_per_line: Optional[int] = None,
    caption_y: Optional[int] = None,
    motion_density: str = "high",
    custom_assets: Optional[List[Dict[str, Any]]] = None,
    research_notes: str = "",
    speaker_focus: str = "auto",
) -> Dict[str, Any]:
    """Import an ALREADY-EDITED DaVinci Resolve Short MP4 (or manually trimmed/cut clip) directly into Shorts Studio.

    - Supports 3 OpusClip-style workflows:
      * As-Is (`allow_ai_cuts=False`, no `segments`): keeps 100% of `[0.0, duration]` untouched.
      * Manual Trim/Cut (`allow_ai_cuts=False`, custom `segments`): keeps exact user-trimmed/cut ranges
        and remaps 20ms WhisperX words cleanly across every kept segment.
      * AI Tightening (`allow_ai_cuts=True`): lets AI Producer tighten dead air/fillers while preserving
        `original_segments` so the user can toggle back to uncut anytime.
    """
    import cc_short_video as sv
    import cc_shorts_director as sdir

    vp = Path(video_path).expanduser().resolve()
    if not vp.is_file():
        raise FileNotFoundError(f"Edited Short MP4 not found: {vp}")

    info = sv._probe_media(vp)
    dur = round(float(info.get("duration") or 0.0), 2)
    if dur < 1.5:
        raise ValueError("Video duration is too short (<1.5s) to import as a Short.")

    # Transcribe + 20ms WhisperX word alignment (serialized safely with MLX/Numba lock)
    words: List[Dict[str, Any]] = []
    cache_sig = hashlib.md5(f"{vp}|{vp.stat().st_size}|{int(vp.stat().st_mtime)}".encode()).hexdigest()[:12]
    align_dir = SHORTS_CACHE_DIR / f"edited_align_{cache_sig}"
    align_dir.mkdir(parents=True, exist_ok=True)
    cached_json = align_dir / "aligned_words.json"
    if cached_json.is_file():
        try:
            words = json.loads(cached_json.read_text(encoding="utf-8")).get("words") or []
        except Exception:
            words = []

    if not words:
        with _MINE_EXEC_LOCK:
            words, _backend = sv.align_short_transcript(
                vp,
                align_dir,
                initial_prompt=(title or ticker or vp.stem),
                fast_mine=False,
            )
        if words:
            words = _clean_words_for_mining(words)
            try:
                cached_json.write_text(json.dumps({"backend": _backend, "words": words}), encoding="utf-8")
            except Exception:
                pass
    else:
        words = _clean_words_for_mining(words)

    clean_title = (title or vp.stem.replace("_", " ").replace("-", " ").strip()).strip()[:90]
    clean_ticker = re.sub(r"[^A-Za-z0-9.\-]", "", (ticker or "").strip().upper().lstrip("$"))
    use_layout = layout if layout in sv.VALID_SHORT_LAYOUTS else "presenter_cutout"
    use_matting = matting_mode if matting_mode in ("rvm", "chromakey", "mediapipe") else "rvm"
    raw_cap_style = str(caption_style or "clean_bold").strip().lower()
    use_cap_style = raw_cap_style if raw_cap_style in VALID_CAPTION_STYLES else "clean_bold"

    segs = _normalize_manual_segments(segments, dur)
    is_custom_cut = bool(segments) and (
        len(segs) > 1 or segs[0]["start"] > 0.15 or segs[0]["end"] < dur - 0.15
    )
    kept_dur = round(sum(max(0.0, float(s["end"]) - float(s["start"])) for s in segs), 2)
    if kept_dur < 1.0:
        raise ValueError("Kept timeline duration must be at least 1 second.")

    remapped_words = remap_words_for_segments(words, segs) if is_custom_cut else words

    spec: Dict[str, Any] = {
        "source_video": str(vp),
        "segments": segs,
        "original_segments": [dict(s) for s in segs],
        "tightened_mode": bool(allow_ai_cuts),
        "keep_full_cut": not bool(allow_ai_cuts),
        "allow_ai_cuts": bool(allow_ai_cuts),
        "words": remapped_words,
        "duration_est_sec": kept_dur,
        "layout": use_layout,
        "matting_mode": use_matting,
        "color_look": "look1",
        "caption_style": use_cap_style,
        "motion_density": sdir.normalize_motion_density(motion_density),
        "clean_voice": False,
        "banner": {
            "ticker": clean_ticker,
            "kicker": "KEY BREAKDOWN",
            "headline": clean_title.upper()[:42],
            "badge": "",
            "sentiment": "gold",
            "enterSec": 0.0,
            "exitSec": min(3.5, kept_dur),
        },
        "beats": [],
    }
    if custom_assets:
        spec["custom_assets"] = [dict(a) for a in custom_assets if isinstance(a, dict)]
    if (research_notes or "").strip():
        spec["research_notes"] = str(research_notes).strip()[:8000]
    norm_focus = str(speaker_focus or "auto").strip().lower()
    spec["speaker_focus"] = norm_focus if norm_focus in ("auto", "left", "right") else "auto"
    if caption_font_size is not None:
        spec["caption_font_size"] = max(38, min(92, int(caption_font_size)))
    if caption_word_gap is not None:
        spec["caption_word_gap"] = max(14, min(48, int(caption_word_gap)))
    if caption_letter_spacing is not None:
        spec["caption_letter_spacing"] = round(max(0.0, min(0.1, float(caption_letter_spacing))), 4)
    if max_words_per_line is not None:
        spec["max_words_per_line"] = max(1, min(5, int(max_words_per_line)))
    if caption_y is not None:
        spec["caption_y"] = max(320, min(1700, int(caption_y)))

    job = create_short_job(
        source_kind="edited_short",
        source_id=cache_sig,
        project_id=project_id,
        title=clean_title,
        ticker=clean_ticker,
        layout=use_layout,
        matting_mode=use_matting,
        spec=spec,
    )
    sid = job["id"]

    director_problem = ""
    if auto_direct or custom_assets:
        only_custom = (not auto_direct) and bool(custom_assets)
        try:
            sdir.direct_short_job(
                sid,
                use_llm=use_llm,
                auto_apply_layout=False,  # Respect the layout selected on import (AI suggestion stays in brief)
                tighten_script=bool(allow_ai_cuts),
                motion_density=motion_density,
                custom_assets_only=only_custom,
            )
            job = get_short_job(sid) or job
        except Exception as e:
            log.warning("Auto-direct on imported edited Short %s skipped: %s", sid, e)
            director_problem = f" No graphics were added: {e}"

    if auto_render:
        try:
            start_render_short_job(sid, also_export_fcpxml=True)
            job = get_short_job(sid) or job
        except Exception as e:
            log.warning("Auto-render on imported edited Short %s skipped: %s", sid, e)

    final_dur = float((job.get("spec") or {}).get("duration_est_sec") or kept_dur)
    if allow_ai_cuts:
        saved = max(0.0, round(kept_dur - final_dur, 1))
        msg = (
            f"Created Short ({kept_dur:.1f}s -> {final_dur:.1f}s, saved {saved:.1f}s via AI) "
            f"with {len(remapped_words)} aligned words & motion graphics!"
        )
    elif is_custom_cut:
        msg = (
            f"Created Short from {len(segs)} kept segment(s) ({final_dur:.1f}s, {len(remapped_words)} words) "
            f"& directed motion graphics!"
        )
    else:
        msg = (
            f"Created Short ({dur:.1f}s, {len(remapped_words)} words) — kept 100% of your exact cut "
            f"& directed motion graphics!"
        )
    if director_problem:
        msg = msg.replace(" & directed motion graphics!", ".").replace(" & motion graphics!", ".") + director_problem

    return {
        "ok": True,
        "job": job,
        "duration_sec": final_dur,
        "source_duration_sec": dur,
        "allow_ai_cuts": bool(allow_ai_cuts),
        "words_count": len(remapped_words),
        "message": msg,
    }


def _short_layout_preview_dir(short_id: str) -> Path:
    return SHORTS_CACHE_DIR / short_id / "layout_previews"


def _attach_preview_urls(short_id: str, manifest: Dict[str, Any]) -> Dict[str, Any]:
    ts = int(manifest.get("generated_at") or time.time())
    previews_out: Dict[str, List[Dict[str, Any]]] = {}
    for layout, frames in (manifest.get("previews") or {}).items():
        items = []
        for f in (frames or []):
            fname = str(f.get("filename") or "")
            items.append({
                "idx": f.get("idx", 0),
                "label": f.get("label", ""),
                "t_local": f.get("t_local", 0.0),
                "filename": fname,
                "url": f"/api/shorts/jobs/{short_id}/layout-preview/{fname}?v={ts}" if fname else "",
            })
        previews_out[layout] = items
    return {
        "ok": True,
        "cached": True,
        "generated_at": manifest.get("generated_at"),
        "elapsed_sec": manifest.get("elapsed_sec", 0.0),
        "layouts": manifest.get("layouts") or list(previews_out.keys()),
        "moments": manifest.get("moments") or [],
        "previews": previews_out,
    }


def get_short_layout_previews(short_id: str) -> Dict[str, Any]:
    """Return cached multi-layout frame previews for a Short if already generated."""
    pdir = _short_layout_preview_dir(short_id)
    mfile = pdir / "manifest.json"
    if not mfile.is_file():
        return {"ok": True, "cached": False, "layouts": [], "moments": [], "previews": {}}
    try:
        manifest = json.loads(mfile.read_text(encoding="utf-8"))
        # Verify at least one file still exists on disk
        any_ok = any(
            (pdir / str(f.get("filename") or "")).is_file()
            for flist in (manifest.get("previews") or {}).values()
            for f in (flist or [])
        )
        if not any_ok:
            return {"ok": True, "cached": False, "layouts": [], "moments": [], "previews": {}}
        return _attach_preview_urls(short_id, manifest)
    except Exception:
        return {"ok": True, "cached": False, "layouts": [], "moments": [], "previews": {}}


@_uses_short_cache
def generate_short_layout_previews(
    short_id: str,
    *,
    include_dual_host: bool = False,
    use_remotion: bool = True,
) -> Dict[str, Any]:
    """Generate 3 real 9:16 preview frames (Hook / Mid / Closing) across all layout variants in ~3-5s."""
    import cc_short_video as sv

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")
    spec = dict(job.get("spec") or {})
    spec.setdefault("layout", job.get("layout") or "presenter_cutout")
    spec.setdefault("matting_mode", job.get("matting_mode") or "rvm")
    spec.setdefault("ticker", job.get("ticker") or "")
    spec.setdefault("title", job.get("title") or "")
    if not spec.get("hook_banner") and isinstance(spec.get("banner"), dict):
        spec["hook_banner"] = str(spec["banner"].get("headline") or "").strip()
    spec["source_text"] = short_sources(job)

    layouts = ["presenter_cutout", "split_media_top", "full_bleed_cutaway", "floating_card"]
    if include_dual_host or bool(spec.get("is_multi_host")) or spec.get("layout") == "dual_host_stack":
        layouts.append("dual_host_stack")

    pdir = _short_layout_preview_dir(short_id)
    manifest = sv.render_short_layout_previews(
        spec,
        pdir,
        layouts=layouts,
        use_remotion=use_remotion,
    )
    return _attach_preview_urls(short_id, manifest)


# ---------- Descript-Style Text-Based Script Cut Editor (Sentence & Word-Level Cut / Restore) ----------

def _project_short_words_to_source_time(
    short_words: List[Dict[str, Any]],
    segments: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Fallback when parent source transcript is unavailable: map local Short words back to source-video timestamps."""
    if not short_words:
        return []
    segs = [
        {"start": float(s.get("start", 0.0)), "end": float(s.get("end", 0.0))}
        for s in (segments or [])
        if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
    ]
    if not segs:
        return [
            {"word": str(w.get("word") or "").strip(), "start": round(float(w.get("start", 0.0)), 3), "end": round(float(w.get("end", 0.0)), 3)}
            for w in short_words
            if str(w.get("word") or "").strip()
        ]
    # Build cumulative timeline map: local_offset -> (seg_start, seg_dur)
    ranges: List[Tuple[float, float, float]] = []
    acc = 0.0
    for seg in segs:
        d = seg["end"] - seg["start"]
        ranges.append((acc, acc + d, seg["start"]))
        acc += d
    out: List[Dict[str, Any]] = []
    for w in short_words:
        txt = str(w.get("word") or "").strip()
        if not txt:
            continue
        ws = float(w.get("start", 0.0))
        we = float(w.get("end", ws + 0.1))
        mid = 0.5 * (ws + we)
        mapped = None
        for r0, r1, seg_s in ranges:
            if mid <= r1 + 0.05:
                src_s = seg_s + max(0.0, ws - r0)
                src_e = seg_s + max(0.04, we - r0)
                mapped = {"word": txt, "start": round(src_s, 3), "end": round(src_e, 3)}
                break
        if mapped is None:
            r0, _r1, seg_s = ranges[-1]
            mapped = {"word": txt, "start": round(seg_s + max(0.0, ws - r0), 3), "end": round(seg_s + max(0.04, we - r0), 3)}
        out.append(mapped)
    out.sort(key=lambda x: float(x["start"]))
    return out


def _load_script_editor_source_words(job: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Tuple[float, float]], bool]:
    """Return (source_words_sorted, kept_spans, has_full_parent_context) for Descript-style script cut editing."""
    import cc_shorts_director as sdir

    spec = dict(job.get("spec") or {})
    segs = [
        {"start": float(s.get("start", 0.0)), "end": float(s.get("end", 0.0))}
        for s in (spec.get("segments") or [])
        if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
    ]
    source_words, kept_spans = sdir._load_source_words_and_kept_spans(job)
    has_parent = bool(source_words)
    if not source_words:
        source_words = _project_short_words_to_source_time(spec.get("words") or [], segs)
    cleaned = _strip_whisper_hallucinations(source_words)
    cleaned = [
        {
            "word": str(w.get("word") or "").strip(),
            "start": round(float(w.get("start", 0.0)), 3),
            "end": round(max(float(w.get("start", 0.0)) + 0.02, float(w.get("end", 0.0))), 3),
        }
        for w in cleaned
        if str(w.get("word") or "").strip()
    ]
    cleaned.sort(key=lambda x: (x["start"], x["end"]))
    return cleaned, kept_spans, has_parent


def _word_mid_in_segments(w: Dict[str, Any], segs: List[Dict[str, Any]]) -> bool:
    mid = 0.5 * (float(w["start"]) + float(w["end"]))
    for seg in segs:
        if float(seg["start"]) - 0.02 <= mid <= float(seg["end"]) + 0.02:
            return True
    return False


def get_short_script_editor(
    short_id: str,
    *,
    pad_before: int = 12,
    pad_after: int = 12,
) -> Dict[str, Any]:
    """Build Descript-style sentence & word-level script editor payload showing kept, cut-in-between, before & after context."""
    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    spec = dict(job.get("spec") or {})
    segs = [
        {"start": float(s.get("start", 0.0)), "end": float(s.get("end", 0.0))}
        for s in (spec.get("segments") or [])
        if float(s.get("end", 0.0)) > float(s.get("start", 0.0))
    ]
    source_words, _kept_spans, has_parent = _load_script_editor_source_words(job)
    if not source_words:
        return {
            "ok": True,
            "short_id": short_id,
            "has_parent_context": False,
            "total_sentences": 0,
            "sentences": [],
            "kept_dur_sec": float(spec.get("duration_est_sec") or 0.0),
            "has_more_before": False,
            "has_more_after": False,
        }

    # Assign stable `wid` index to every word BEFORE grouping into sentences
    indexed_words = [dict(w, wid=i) for i, w in enumerate(source_words)]
    units = _words_to_sentence_units(indexed_words)
    # Re-attach exact `wid` onto each unit's words by sequential pointer (1:1 order-preserving)
    w_ptr = 0
    enriched_units: List[Dict[str, Any]] = []
    for u in units:
        u_words: List[Dict[str, Any]] = []
        for uw in (u.get("words") or []):
            while w_ptr < len(indexed_words) and indexed_words[w_ptr]["start"] < float(uw["start"]) - 0.015:
                w_ptr += 1
            matched_wid = w_ptr if w_ptr < len(indexed_words) else None
            if matched_wid is not None:
                w_obj = indexed_words[matched_wid]
                u_words.append({
                    "wid": matched_wid,
                    "word": w_obj["word"],
                    "start": w_obj["start"],
                    "end": w_obj["end"],
                    "kept": _word_mid_in_segments(w_obj, segs) if segs else True,
                })
                w_ptr += 1
        if not u_words:
            continue
        kept_cnt = sum(1 for x in u_words if x["kept"])
        state = "kept" if kept_cnt == len(u_words) else ("partial" if kept_cnt > 0 else "cut")
        enriched_units.append({
            "sid": len(enriched_units),
            "start": u_words[0]["start"],
            "end": u_words[-1]["end"],
            "dur": round(max(0.1, u_words[-1]["end"] - u_words[0]["start"]), 2),
            "state": state,
            "kept_count": kept_cnt,
            "total_words": len(u_words),
            "words": u_words,
        })

    if not enriched_units:
        return {
            "ok": True,
            "short_id": short_id,
            "has_parent_context": has_parent,
            "total_sentences": 0,
            "sentences": [],
            "kept_dur_sec": float(spec.get("duration_est_sec") or 0.0),
            "has_more_before": False,
            "has_more_after": False,
        }

    kept_sids = [u["sid"] for u in enriched_units if u["kept_count"] > 0]
    first_kept = kept_sids[0] if kept_sids else 0
    last_kept = kept_sids[-1] if kept_sids else (len(enriched_units) - 1)

    pb = max(0, min(200, int(pad_before)))
    pa = max(0, min(200, int(pad_after)))
    win_start = max(0, first_kept - pb)
    win_end = min(len(enriched_units) - 1, last_kept + pa)

    out_sentences: List[Dict[str, Any]] = []
    for u in enriched_units[win_start : win_end + 1]:
        sid = u["sid"]
        region = "before" if sid < first_kept else ("after" if sid > last_kept else "inside")
        out_sentences.append({**u, "region": region})

    return {
        "ok": True,
        "short_id": short_id,
        "has_parent_context": has_parent,
        "total_sentences": len(enriched_units),
        "total_source_words": len(indexed_words),
        "first_kept_sid": first_kept,
        "last_kept_sid": last_kept,
        "window_start_sid": win_start,
        "window_end_sid": win_end,
        "has_more_before": win_start > 0,
        "has_more_after": win_end < len(enriched_units) - 1,
        "kept_dur_sec": round(sum(max(0.0, s["end"] - s["start"]) for s in segs), 2) if segs else float(spec.get("duration_est_sec") or 0.0),
        "sentences": out_sentences,
    }


def apply_short_script_cuts(
    short_id: str,
    *,
    kept_wids: Optional[List[int]] = None,
    also_rerender: bool = False,
) -> Dict[str, Any]:
    """Re-clip a Short's exact source segments & synced captions from Tevis's word/sentence-level script cuts."""
    import cc_shorts_director as sdir

    job = get_short_job(short_id)
    if not job:
        raise FileNotFoundError(f"Short job not found: {short_id}")

    source_words, kept_spans, _has_parent = _load_script_editor_source_words(job)
    if not source_words:
        raise ValueError("No source transcript words available for this Short.")

    max_wid = len(source_words) - 1
    clean_wids = sorted({
        int(w) for w in (kept_wids or [])
        if isinstance(w, (int, float, str)) and str(w).lstrip("-").isdigit() and 0 <= int(w) <= max_wid
    })
    if not clean_wids:
        raise ValueError("Keep at least 1 word or sentence in the Short before saving.")

    # Group kept word IDs into contiguous runs (every skipped wid becomes a real audio/video cut!)
    runs: List[Tuple[int, int]] = []
    r0 = r1 = clean_wids[0]
    for wid in clean_wids[1:]:
        if wid == r1 + 1:
            r1 = wid
        else:
            runs.append((r0, r1))
            r0 = r1 = wid
    runs.append((r0, r1))

    # Convert each word run into non-bleeding source-time [t0, t1] segment bounds
    new_segs: List[Dict[str, Any]] = []
    for i0, i1 in runs:
        raw_s = float(source_words[i0]["start"])
        raw_e = float(source_words[i1]["end"])
        t0 = max(0.0, raw_s - 0.05)
        if i0 > 0:
            prev_e = float(source_words[i0 - 1]["end"])
            if prev_e < raw_s:
                t0 = max(t0, 0.5 * (prev_e + raw_s))
            else:
                t0 = raw_s
        t1 = raw_e + 0.12
        if i1 + 1 < len(source_words):
            nxt_s = float(source_words[i1 + 1]["start"])
            if nxt_s > raw_e:
                t1 = min(t1, 0.5 * (raw_e + nxt_s))
            else:
                t1 = raw_e
        if t1 <= t0 + 0.04:
            t1 = t0 + 0.08
        new_segs.append({"start": round(t0, 3), "end": round(t1, 3), "role": "story"})

    # For Studio Rough Cuts, strictly intersect against kept_spans so deleted camera retakes stay 100% excluded!
    if kept_spans:
        guarded = sdir.clip_segments_to_kept_spans(new_segs, kept_spans)
        if guarded:
            new_segs = guarded

    if not new_segs:
        raise ValueError("Selected words produced no valid video segments.")

    new_dur = round(sum(max(0.0, float(s["end"]) - float(s["start"])) for s in new_segs), 2)
    new_words = remap_words_for_segments(source_words, new_segs)
    if not new_words:
        # Ultra-short single-word edge case: build direct timeline from selected source_words
        acc = 0.0
        for s in new_segs:
            d = float(s["end"]) - float(s["start"])
            for wid in clean_wids:
                w = source_words[wid]
                mid = 0.5 * (float(w["start"]) + float(w["end"]))
                if float(s["start"]) - 0.05 <= mid <= float(s["end"]) + 0.05:
                    new_words.append({
                        "word": w["word"],
                        "start": round(acc + max(0.0, float(w["start"]) - float(s["start"])), 3),
                        "end": round(acc + min(d, max(0.04, float(w["end"]) - float(s["start"]))), 3),
                    })
            acc += d

    spec = dict(job.get("spec") or {})
    old_dur = round(float(spec.get("duration_est_sec") or 0.0), 2)

    # Preserve existing directed visual beats cleanly scaled/clamped to new_dur!
    beats = [dict(b) for b in (spec.get("beats") or [])]
    if beats and new_dur > 0.5:
        if old_dur > 0.5 and abs(new_dur - old_dur) > 1.5:
            scale = new_dur / old_dur
            for b in beats:
                bs = round(max(0.0, float(b.get("start", 0.0)) * scale), 2)
                be = round(min(new_dur, max(bs + 1.0, float(b.get("end", new_dur)) * scale)), 2)
                b["start"] = bs
                b["end"] = be
        motion_beats = [b for b in beats if str(b.get("kind") or "motion").lower() not in ("video", "image")]
        if motion_beats:
            motion_beats[-1]["end"] = round(max(float(motion_beats[-1].get("start", 0.0)) + 0.8, new_dur), 2)
        beats = [b for b in beats if float(b.get("end", 0.0)) > float(b.get("start", 0.0)) + 0.4]

    sp_first, sp_last = _extract_first_last_spoken_sentences(new_words)
    spec["segments"] = new_segs
    spec["original_segments"] = [dict(s) for s in new_segs]
    spec["words"] = new_words
    spec["duration_est_sec"] = new_dur
    spec["beats"] = beats
    spec["tightened_mode"] = False
    spec["cut_by_hand"] = True  # a word he left in twice is there on purpose
    if sp_first:
        spec["hook_line"] = sp_first
    if sp_last:
        spec["closing_line"] = sp_last
    if isinstance(spec.get("banner"), dict):
        spec["banner"] = dict(spec["banner"], exitSec=min(float(spec["banner"].get("exitSec") or 4.8), new_dur))

    updated = update_short_job(short_id, spec=spec)
    if also_rerender:
        start_render_short_job(short_id, also_export_fcpxml=True)
        updated = get_short_job(short_id)

    return {
        "ok": True,
        "old_dur_sec": old_dur,
        "new_dur_sec": new_dur,
        "segments_count": len(new_segs),
        "kept_words_count": len(new_words),
        "rerender_started": bool(also_rerender),
        "message": f"Applied custom script cuts ({old_dur:.1f}s → {new_dur:.1f}s · {len(new_segs)} clip{'s' if len(new_segs) != 1 else ''})"
        + (" — re-rendering now!" if also_rerender else ""),
        "job": updated,
    }
