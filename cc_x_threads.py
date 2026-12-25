"""ClipCutter X Threads Producer Engine — Finance X Social Media Manager & Ghostwriter.

Surfaces ONLY eligible videos whose canonical Video Studio stage is:
  - `packaging`  (5. Packaging)
  - `scheduled`  (6. Scheduled)
  - `published`  (7. Published / Posted)

For any eligible video, synthesizes a full Finance X Producer recommendation via local
Antigravity CLI (`agy --json-schema`, $0 extra API cost):
  - Format recommendation: Standalone Long-Form X Post (X Premium) OR Tight 4–7 Post Thread
  - When to post (exact day + ET window aligned with FinTwit cycles & catalysts)
  - Posting frequency & spacing rules aware of your active X queue
  - Synthesized main points (thesis, anchor numbers, catalyst, counterargument)
  - Visual attachment picks (1–2 real slides from 04_Visual_Assets/PNGs or chart specs)
  - Ready-to-post copy calibrated to `Tevis_Voice_Style.md` (@FunOfInvesting voice)
  - Natural, non-spammy YouTube reply plug (keeps external links out of Post 1)
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import cc_producer as prod
from cc_db import row_to_dict, rows_to_list, with_db, x_thread_update
from cc_log import log
import cc_work

ELIGIBLE_STAGES = {"packaging", "scheduled", "published"}
VALID_X_STATUSES = {"not_started", "draft_ready", "scheduled_x", "posted_x"}
VALID_FORMATS = {"long_form", "thread"}

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

X_PRODUCER_PLAYBOOK: Dict[str, Any] = {
    "handle": "@FunOfInvesting",
    "target_cadence": "5–6 flagship posts / week (max 1 flagship post / day)",
    "rules": [
        {
            "id": "format",
            "title": "Format Decision Rule",
            "body": (
                "Do not force every video into a thread. Use a Standalone Long-Form Post (X Premium, "
                "1,100–1,800 chars, tight line breaks) for single-cohesive valuation math, CapEx teardowns, "
                "or candid portfolio reflections (highest bookmark rate). Use a Tight 4–7 Post Thread "
                "(<=280 chars each) when the thesis splits into distinct beats, scenario trees, or prediction lists."
            ),
        },
        {
            "id": "timing",
            "title": "Optimal FinTwit Windows (ET)",
            "body": (
                "Pre-Market (7:45–8:30 AM ET) for catalyst previews (FOMC, earnings, lock-ups, SEC filings). "
                "Post-Close (4:15–5:00 PM ET) for reaction teardowns and macro recaps. "
                "Sunday Prep (6:00–7:30 PM ET) for 2027 outlooks, scorecards, and deep-dive bookmarks."
            ),
        },
        {
            "id": "links",
            "title": "Zero-Throttle External Link Rule",
            "body": (
                "Never put a YouTube URL in Post 1. Wait 2–5 minutes after publishing, then post the YouTube "
                "link in a natural self-reply. Space flagship posts at least 18–24 hours apart, and avoid "
                "stacking two flagship posts on the same ticker within 72 hours."
            ),
        },
        {
            "id": "engagement",
            "title": "15-Minute Engagement Loop",
            "body": (
                "Reply to the first 5–8 substantive investor comments within 30 minutes of posting. "
                "At T+6 hours, quote-post Post 1 once with a single sharp chart/slide if early bookmark velocity is strong."
            ),
        },
    ],
}

SINGLE_POST_REWRITE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "text": {"type": "string"},
        "note": {"type": "string"},
    },
    "required": ["text"],
}

X_THREAD_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "recommended_format": {
            "type": "string",
            "enum": ["long_form", "thread"],
        },
        "format_label": {"type": "string"},
        "format_rationale": {"type": "string"},
        "priority_level": {
            "type": "string",
            "enum": ["urgent", "high", "normal", "evergreen"],
        },
        "catalyst_tag": {"type": "string"},
        "main_points": {
            "type": "array",
            "items": {"type": "string"},
        },
        "hook_variants": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "angle_tag": {"type": "string"},
                    "hook_text": {"type": "string"},
                    "why_it_works": {"type": "string"},
                },
                "required": ["angle_tag", "hook_text", "why_it_works"],
            },
        },
        "visual_picks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slide_filename": {"type": "string"},
                    "placement": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["slide_filename", "placement", "why"],
            },
        },
        "posts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "attachment_hint": {"type": "string"},
                    "attachments": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "text": {"type": "string"},
                },
                "required": ["label", "attachment_hint", "attachments", "text"],
            },
        },
        "reply_plug": {"type": "string"},
        "engagement_playbook": {"type": "string"},
    },
    "required": [
        "recommended_format",
        "format_label",
        "format_rationale",
        "priority_level",
        "catalyst_tag",
        "main_points",
        "hook_variants",
        "visual_picks",
        "posts",
        "reply_plug",
        "engagement_playbook",
    ],
}


# ---------- 4-Part High-Converting X Hook Scorecard ----------

_X_NUMBER_RE = re.compile(
    r"(?:\$\s?\d[\d,.]*\s*[KMBTkmbt]?|\b\d+(?:\.\d+)?\s*(?:%|x\b|X\b|B\b|M\b|K\b|T\b|bps|MW|GW|billion|million|trillion|thousand|shares|quarters|months|years|days|weeks)\b|\b\d{1,3}(?:,\d{3})+\b)",
    re.I,
)
_X_CLOCK_RE = re.compile(
    r"\b(?:202[4-9]|203\d|Q[1-4](?:\s*'?\d{2,4})?|next\s+\d+\s+(?:days|weeks|months|quarters|years)|"
    r"last\s+\d+\s+(?:days|weeks|months|quarters|years)|past\s+\d+\s+(?:days|weeks|months|years)|"
    r"by\s+20\d\d|within\s+\d+|over\s+the\s+next|this\s+(?:week|month|quarter|year)|"
    r"today|tomorrow|yesterday|tonight|earnings|lock-?up|10-?Q|10-?K|8-?K|FOMC|"
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
    r"Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|pre-?market|after\s+hours|\d+\s*(?:days|weeks|months|years)\s+(?:ago|out|left|away))\b",
    re.I,
)
_X_CLICK_REASON_RE = re.compile(
    r"(?:\?|:\s*$|\b(?:why|how|what|here'?s|missed|missing|wrong|backwards|catch|trap|mistake|real\s+story|"
    r"actually|nobody|most\s+investors|wall\s+street|consensus|math|breakdown|risk|asymmetry|hidden|"
    r"thread|look\s+closer|matters|ignores?|underestimat\w+|overlook\w+|mispric\w+|truth)\b)",
    re.I | re.M,
)
_X_SLOP_PHRASES = [
    ("let's dive in", 'Avoid cliché "Let\'s dive in"'),
    ("here's what you need to know", 'Avoid generic "Here\'s what you need to know"'),
    ("buckle up", 'Avoid hype filler "Buckle up"'),
    ("fast forward to today", 'Avoid LLM cliché "Fast forward to today"'),
    ("game changer", 'Avoid hype buzzword "game changer"'),
    ("a thread", 'Drop "a thread" label — let the hook pull readers in'),
]
_X_EMOJI_SPAM_RE = re.compile(r"[🔥🚨🧵👇🚀💥🤯💰⚡]")


def score_x_hook(text: str) -> Dict[str, Any]:
    """Deterministic 4-Part X Hook Scorecard:
      1. Real Concrete Number ($118B, 40%, 3x, 10M, etc.)
      2. Short Punchy Opening Line (<= 115 chars)
      3. Explicit Reason to Read / Curiosity Gap (contradiction, catch, math, ?)
      4. Concrete Clock / Timeframe / Catalyst (Q3, 2027, 10-Q, next 90 days, earnings)
    Plus anti-slop discipline (penalizes AI clichés & emoji spam).
    """
    raw = (text or "").strip()
    if not raw:
        return {
            "score": 0,
            "grade": "weak",
            "first_line_chars": 0,
            "checks": [
                {"id": "real_number", "label": "Concrete Number", "passed": False},
                {"id": "short_first_line", "label": "Punchy Opener", "passed": False},
                {"id": "click_reason", "label": "Reason to Read", "passed": False},
                {"id": "timeframe_clock", "label": "Clock / Horizon", "passed": False},
            ],
            "slop_warnings": [],
        }

    # Evaluate the opening hook block (first ~320 chars so long-form essays judge the scroll-stopper)
    hook_window = raw[:360]
    first_line = next((ln.strip() for ln in raw.splitlines() if ln.strip()), raw)
    first_line_chars = len(first_line)

    has_number = bool(_X_NUMBER_RE.search(hook_window))
    short_opener = 18 <= first_line_chars <= 115
    has_click_reason = bool(_X_CLICK_REASON_RE.search(hook_window))
    has_clock = bool(_X_CLOCK_RE.search(hook_window))

    lower = hook_window.lower()
    slop_warnings: List[str] = []
    for phrase, msg in _X_SLOP_PHRASES:
        if phrase in lower:
            slop_warnings.append(msg)
    if len(_X_EMOJI_SPAM_RE.findall(hook_window)) >= 2:
        slop_warnings.append("Too many hype emojis — keep Tevis's clean institutional tone")

    raw_score = (
        (25 if has_number else 0)
        + (25 if short_opener else 0)
        + (25 if has_click_reason else 0)
        + (25 if has_clock else 0)
        - (15 if slop_warnings else 0)
    )
    score = max(0, min(100, raw_score))
    grade = "strong" if score >= 75 else ("solid" if score >= 50 else "weak")
    return {
        "score": score,
        "grade": grade,
        "first_line_chars": first_line_chars,
        "checks": [
            {"id": "real_number", "label": "Concrete Number", "passed": has_number},
            {"id": "short_first_line", "label": "Punchy Opener", "passed": short_opener},
            {"id": "click_reason", "label": "Reason to Read", "passed": has_click_reason},
            {"id": "timeframe_clock", "label": "Clock / Horizon", "passed": has_clock},
        ],
        "slop_warnings": slop_warnings,
    }


# ---------- Helpers: Slides & Source Context ----------


def _candidate_slide_dirs(project: Dict[str, Any]) -> List[Path]:
    dirs: List[Path] = []
    fp = (project.get("folder_path") or "").strip()
    if fp:
        base = Path(fp)
        for sub in (base / "04_Visual_Assets" / "PNGs", base / "PNGs", base):
            if sub.is_dir():
                dirs.append(sub)
    vis_ref = ((project.get("checklist") or {}).get("visuals", {}).get("path_or_url") or "").strip()
    if vis_ref and not vis_ref.lower().startswith(("http://", "https://")):
        vp = Path(vis_ref)
        if vp.is_dir():
            for sub in (vp / "04_Visual_Assets" / "PNGs", vp / "PNGs", vp):
                if sub.is_dir() and sub not in dirs:
                    dirs.append(sub)
    return dirs


def discover_project_slides(project: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return sorted list of rendered slide PNGs/JPGs available for this project."""
    seen: set[str] = set()
    slides: List[Dict[str, Any]] = []
    for d in _candidate_slide_dirs(project):
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for p in entries:
            if not p.is_file():
                continue
            if p.suffix.lower() not in IMAGE_EXTS:
                continue
            name_upper = p.name.upper()
            if name_upper == "CONTACT_SHEET.PNG" or name_upper.startswith("THUMBNAIL_"):
                continue
            if p.name in seen:
                continue
            seen.add(p.name)
            try:
                sz = p.stat().st_size
            except OSError:
                sz = 0
            slides.append({
                "filename": p.name,
                "path": str(p),
                "size_bytes": sz,
            })
        if slides:
            break  # Prefer primary 04_Visual_Assets/PNGs directory when populated
    return slides


def resolve_slide_path(project_id: str, filename: str) -> Optional[Path]:
    """Safely resolve a slide filename belonging to project_id (blocks path traversal)."""
    clean_name = Path(filename or "").name
    if not clean_name or clean_name != filename or clean_name in (".", ".."):
        return None
    proj = prod.get_project(project_id)
    if not proj:
        return None
    for s in discover_project_slides(proj):
        if s["filename"] == clean_name:
            p = Path(s["path"])
            if p.is_file():
                return p
    return None


def _read_text_safe(path: Path, max_chars: int = 24000) -> str:
    try:
        if path.is_file():
            txt = path.read_text(encoding="utf-8", errors="replace").strip()
            return txt[:max_chars]
    except OSError:
        pass
    return ""


def _load_project_source_material(project: Dict[str, Any]) -> Dict[str, Any]:
    """Gather script text, packaging intro, continuity memory, and voice style guide."""
    script_text = (project.get("script_text") or "").strip()
    source_note = "db_script"

    # Try linked script file if DB script is empty
    if not script_text:
        for cand_str in (
            (project.get("script_path") or "").strip(),
            ((project.get("checklist") or {}).get("script", {}).get("path_or_url") or "").strip(),
        ):
            if cand_str and not cand_str.lower().startswith(("http://", "https://")):
                txt = _read_text_safe(Path(cand_str))
                if txt:
                    script_text = txt
                    source_note = Path(cand_str).name
                    break

    # Try folder_path/02_Script/*.txt or 05_Packaging/Source_Notes.txt
    fp = (project.get("folder_path") or "").strip()
    desc_text = ""
    if fp:
        base = Path(fp)
        if not script_text:
            sdir = base / "02_Script"
            if sdir.is_dir():
                for cand in sorted(sdir.glob("*.txt")) + sorted(sdir.glob("*.md")):
                    txt = _read_text_safe(cand)
                    if txt:
                        script_text = txt
                        source_note = cand.name
                        break
        if not script_text:
            sn = base / "05_Packaging" / "Source_Notes.txt"
            txt = _read_text_safe(sn)
            if txt:
                script_text = txt
                source_note = sn.name
        for dname in ("YouTube_Description_APPROVED.md", "YouTube_Description_APPROVED.txt"):
            dt = _read_text_safe(base / "05_Packaging" / dname, max_chars=4000)
            if dt:
                desc_text = dt
                break

    pkg = project.get("packaging") or {}
    if not desc_text and pkg.get("desc_intro"):
        desc_text = str(pkg.get("desc_intro") or "").strip()

    # Continuity log from NeonProject/Production/_Tickers/<TICKER>.md
    neon_dir = prod.get_neon_dir()
    ticker = (project.get("ticker") or "").strip().upper()
    continuity_md = ""
    if ticker and neon_dir.exists():
        tfile = neon_dir / "Production" / "_Tickers" / f"{ticker}.md"
        continuity_md = _read_text_safe(tfile, max_chars=8000)

    voice_style = ""
    if neon_dir.exists():
        voice_style = _read_text_safe(neon_dir / "brand_engine" / "Tevis_Voice_Style.md", max_chars=5000)

    return {
        "script_text": script_text[:24000],
        "script_source": source_note,
        "desc_text": desc_text[:3000],
        "continuity_md": continuity_md,
        "voice_style": voice_style,
    }


# ---------- Serialization & Queue Queries ----------


def _serialize_x_row(row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not row:
        return {
            "id": "",
            "status": "idle",
            "status_message": "",
            "error_text": "",
            "x_status": "not_started",
            "scheduled_for": "",
            "posted_url": "",
            "recommended_format": "",
            "strategy": {},
            "user_notes": "",
            "generated_at": "",
            "updated_at": "",
        }
    out = dict(row)
    raw = out.pop("strategy_json", "")
    try:
        out["strategy"] = json.loads(raw) if raw else {}
    except Exception:
        out["strategy"] = {}
    if not isinstance(out["strategy"], dict):
        out["strategy"] = {}
    out.pop("agy_conversation_id", None)
    return out


def _enrich_project_item(proj: Dict[str, Any], x_row: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    slides = discover_project_slides(proj)
    x_data = _serialize_x_row(x_row)
    strat = x_data.get("strategy")
    if isinstance(strat, dict) and isinstance(strat.get("posts"), list) and strat["posts"]:
        # Only auto-populate attachments for legacy rows where `attachments` key wasn't stored yet
        if any("attachments" not in p for p in strat["posts"] if isinstance(p, dict)):
            _resolve_post_attachments(
                strat["posts"],
                strat.get("visual_picks") or [],
                slides,
            )
        # Always compute live 4-Part Hook Scorecard on Post 1 & hook_variants (even for existing drafts)
        first_txt = str((strat["posts"][0] or {}).get("text") or "") if isinstance(strat["posts"][0], dict) else ""
        strat["hook_audit"] = score_x_hook(first_txt)
        if isinstance(strat.get("hook_variants"), list):
            for hv in strat["hook_variants"]:
                if isinstance(hv, dict) and hv.get("hook_text"):
                    hv["hook_audit"] = score_x_hook(str(hv.get("hook_text") or ""))
    pkg = proj.get("packaging") or {}
    titles = pkg.get("titles") or []
    rec_title = ""
    if isinstance(titles, list):
        for t in titles:
            if isinstance(t, dict) and t.get("recommended") and t.get("title"):
                rec_title = str(t["title"]).strip()
                break
        if not rec_title and titles and isinstance(titles[0], dict):
            rec_title = str(titles[0].get("title") or "").strip()

    display_title = (proj.get("title") or "").strip() or rec_title or f"{proj.get('ticker') or 'Video'} Breakdown"
    sort_date = (
        (proj.get("target_date") or "").strip()[:10]
        or (proj.get("published_at") or "").strip()[:10]
        or (proj.get("created_at") or "").strip()[:10]
    )
    stats = proj.get("script_stats") or {}
    word_count = int(stats.get("words") or 0)
    if not word_count and (proj.get("script_text") or "").strip():
        word_count = len((proj.get("script_text") or "").split())

    return {
        "project_id": proj["id"],
        "ticker": (proj.get("ticker") or "").strip().upper() or "MACRO",
        "title": display_title,
        "stage": proj.get("stage") or "packaging",
        "target_date": (proj.get("target_date") or "").strip(),
        "published_at": (proj.get("published_at") or "").strip(),
        "sort_date": sort_date,
        "updated_at": proj.get("updated_at") or "",
        "created_at": proj.get("created_at") or "",
        "folder_path": proj.get("folder_path") or "",
        "has_script": bool(proj.get("has_script_source")),
        "word_count": word_count,
        "desc_intro": str(pkg.get("desc_intro") or "").strip(),
        "slides": slides,
        "slides_count": len(slides),
        "x_thread": x_data,
    }


def list_eligible_library(sync_folders: bool = False) -> Dict[str, Any]:
    """Return ONLY projects in `packaging`, `scheduled`, or `published` stages,
    enriched with their persisted X Threads strategy & available slides."""
    if sync_folders:
        try:
            prod.sync_existing_production_folders()
        except Exception as e:
            log.warning("X Threads folder sync warning: %s", e)

    with with_db() as conn:
        proj_rows = rows_to_list(
            conn.execute(
                "SELECT * FROM producer_projects ORDER BY updated_at DESC LIMIT 200"
            ).fetchall()
        )
        x_rows = rows_to_list(conn.execute("SELECT * FROM x_threads").fetchall())

    x_map = {r["project_id"]: r for r in x_rows}
    items: List[Dict[str, Any]] = []
    for raw in proj_rows:
        proj = prod._serialize_project(raw)
        if not proj:
            continue
        if proj.get("stage") not in ELIGIBLE_STAGES:
            continue
        items.append(_enrich_project_item(proj, x_map.get(proj["id"])))

    # Default sort: newest sort_date first, then updated_at
    items.sort(key=lambda it: (it.get("sort_date") or "", it.get("updated_at") or ""), reverse=True)

    counts = {
        "total": len(items),
        "packaging": sum(1 for i in items if i["stage"] == "packaging"),
        "scheduled": sum(1 for i in items if i["stage"] == "scheduled"),
        "published": sum(1 for i in items if i["stage"] == "published"),
        "synthesized": sum(1 for i in items if i["x_thread"]["status"] == "ready"),
        "generating": sum(1 for i in items if i["x_thread"]["status"] == "generating"),
        "scheduled_x": sum(1 for i in items if i["x_thread"]["x_status"] == "scheduled_x"),
        "posted_x": sum(1 for i in items if i["x_thread"]["x_status"] == "posted_x"),
        "needs_x": sum(1 for i in items if i["x_thread"]["x_status"] in ("not_started", "draft_ready")),
    }
    return {"items": items, "counts": counts, "playbook": X_PRODUCER_PLAYBOOK}


def get_library_item(project_id: str) -> Optional[Dict[str, Any]]:
    proj = prod.get_project(project_id)
    if not proj or proj.get("stage") not in ELIGIBLE_STAGES:
        return None
    with with_db() as conn:
        x_row = row_to_dict(
            conn.execute("SELECT * FROM x_threads WHERE project_id = ?", (project_id,)).fetchone()
        )
    return _enrich_project_item(proj, x_row)


def _ensure_x_row(project_id: str) -> Dict[str, Any]:
    with with_db() as conn:
        row = row_to_dict(
            conn.execute("SELECT * FROM x_threads WHERE project_id = ?", (project_id,)).fetchone()
        )
        if row:
            return row
        xid = f"xt_{uuid.uuid4().hex[:10]}"
        conn.execute(
            "INSERT INTO x_threads (id, project_id, status, x_status) VALUES (?, ?, 'idle', 'not_started')",
            (xid, project_id),
        )
        conn.commit()
        return row_to_dict(
            conn.execute("SELECT * FROM x_threads WHERE project_id = ?", (project_id,)).fetchone()
        )


def _recent_queue_context(exclude_project_id: str) -> str:
    """Summarize existing scheduled/posted/draft X threads so the Producer enforces cadence spacing."""
    lib = list_eligible_library(sync_folders=False)
    lines: List[str] = []
    for it in lib["items"][:14]:
        if it["project_id"] == exclude_project_id:
            continue
        xt = it["x_thread"]
        st = xt.get("x_status") or "not_started"
        slot = xt.get("scheduled_for") or (xt.get("strategy") or {}).get("when_to_post") or "unscheduled"
        fmt = xt.get("recommended_format") or "pending"
        lines.append(
            f"- ${it['ticker']} ({it['stage']}, {it['sort_date']}): {it['title'][:75]} "
            f"[X={st}, format={fmt}, slot={slot}]"
        )
    return "\n".join(lines) if lines else "(No other videos currently queued on X.)"


# ---------- Prompt Builder & Background Synthesis Worker ----------


def _build_x_producer_prompt(
    project: Dict[str, Any],
    material: Dict[str, Any],
    slides: List[Dict[str, Any]],
    queue_ctx: str,
    format_override: str = "auto",
    custom_direction: str = "",
) -> str:
    now_str = datetime.now().strftime("%A, %b %d, %Y at %I:%M %p")
    ticker = (project.get("ticker") or "").strip().upper() or "MACRO"
    title = (project.get("title") or "").strip() or f"{ticker} Video"
    stage = project.get("stage") or "packaging"
    target_date = (project.get("target_date") or "").strip() or (project.get("published_at") or "").strip()[:10] or "unset"

    if format_override == "long_form":
        format_instruction = (
            "FORMAT OVERRIDE: Tevis specifically requested a **Standalone Long-Form Post (X Premium)** "
            "(`recommended_format = 'long_form'`). Return exactly 1 post in `posts[]` (1,100–1,800 chars, "
            "scannable with crisp line breaks, bullet points where helpful, and concrete numbers)."
        )
    elif format_override == "thread":
        format_instruction = (
            "FORMAT OVERRIDE: Tevis specifically requested a **Tight 4–7 Post Thread** "
            "(`recommended_format = 'thread'`). Return 4 to 7 posts in `posts[]`, where EVERY SINGLE POST "
            "is strictly <= 280 characters so there is zero truncation in the X feed."
        )
    else:
        format_instruction = (
            "FORMAT DECISION (PRODUCER CALL): Do NOT force everything into a multi-tweet thread. "
            "Choose whichever fits this video's thesis best:\n"
            "- Choose `'long_form'` (1 post in `posts[]`, ~1,100–1,800 chars, X Premium style) when the thesis is "
            "a tight valuation teardown, single-arc CapEx/macro essay, or candid portfolio reflection.\n"
            "- Choose `'thread'` (4–7 posts in `posts[]`, EVERY post strictly <= 280 characters) when the thesis "
            "breaks naturally into distinct chronological beats, scenario trees, or numbered predictions."
        )

    slide_list_str = (
        "\n".join(f"  - {s['filename']}" for s in slides[:20])
        if slides
        else "  (No rendered PNG slides found in folder — recommend 1–2 specific chart/slide visuals Tevis should capture from Fiscal AI or his deck.)"
    )

    custom_block = (
        f"\nUSER STEERING DIRECTION (honor closely):\n{custom_direction.strip()}\n"
        if custom_direction.strip()
        else ""
    )

    script_excerpt = material["script_text"] or "(Full script text not stored — synthesize strictly from description & ticker continuity notes below; never invent numbers.)"

    return f"""You are the dedicated Finance X (Twitter) Content Strategist, Social Media Manager, and Producer for Tevis's channel Fundamentals of Investing (@FunOfInvesting).

CURRENT LOCAL DATE/TIME: {now_str} (Eastern Time context)

YOUR ROLE:
Act as an elite FinTwit content strategist & ghostwriter for @FunOfInvesting:
1. Decide WHETHER this video works best as a Standalone Long-Form X Post (X Premium) OR a Tight 4–7 Post Thread, and give a crisp justification for why that format wins for this thesis.
2. Synthesize the 3–5 sharpest main points (core thesis, concrete numbers, catalyst, strongest counterargument/risk).
3. Pick the 1–2 strongest rendered slides from AVAILABLE RENDERED SLIDES ON DISK to attach for visual stopping power. Put exact matching filenames into each post's `attachments` array (e.g. `["05_Dec9_Buyback_Unlock_Float_Math.png"]`, or `[]` if that post has no image).
4. Engineer **3 distinct, high-converting Opening Hook Variants** in `hook_variants[]` using the **4-PART VIRAL X HOOK ENGINE** below, then lead Post 1 with the single sharpest hook.
5. Write every post verbatim in Tevis's authentic voice — plus a natural, non-spammy self-reply plugging the full YouTube video (never put external links in Post 1 so X does not throttle reach).

4-PART HIGH-CONVERTING X HOOK ENGINE (MANDATORY FOR POST 1 & ALL 3 `hook_variants`):
Every opening hook MUST hit all 4 levers without sounding clickbaity:
  1. REAL CONCRETE NUMBER: Lead with a verified dollar figure, %, multiple, share count, or filing stat from the script (`$118B`, `40%`, `3.2x`, `1M`).
  2. ONE SHORT PUNCHY FIRST LINE: Line 1 MUST be <= 105 characters so it hits like a headline in the feed before the line break.
  3. EXPLICIT REASON TO READ: Create a crisp curiosity/stakes gap (a contradiction, hidden catch, mispriced math, or why consensus is reading the headline backwards).
  4. A CLOCK / TIMEFRAME / CATALYST: Anchor a real horizon or date (`in Q3`, `by 2027`, `over the next 12 months`, `before earnings`, `in this 10-Q`).

REQUIRED `hook_variants[]` (EXACTLY 3 DISTINCT ANGLES):
  - Variant 1 (`angle_tag: "Contradiction Twist"`): Challenges consensus or shows why investors are panicking/celebrating for the wrong reason.
  - Variant 2 (`angle_tag: "Hard-Number Take"`): Leads with the single sharpest verified number from the script/filing and translates it into plain-English reality.
  - Variant 3 (`angle_tag: "Catalyst Clock"`): Anchors the thesis to an upcoming date, quarter, filing, or multi-year clock investors are overlooking.
Each `hook_text` must be ready to drop directly into Post 1 (`<= 260 chars` if `thread`, or a crisp 2–3 line scroll-stopping opener if `long_form`).

{format_instruction}

STRICT VOICE & FACTUAL GUARDRAILS:
- Match Tevis's authentic investor voice: educated friend thinking out loud, institutional clarity, concrete numbers translated into plain-English reality, honest risk/reward & strongest counterargument.
- ZERO hype, ZERO clickbait, ZERO emojis spam ("🔥", "🚨", "🧵👇"), ZERO "Let's dive in", ZERO "Here's what you need to know", ZERO LLM clichés ("Fast forward to today", "Real Wall Street plumbing"), and ZERO defensive lawyer hedges ("I'm not saying...", "That does not mean...", "To be clear...", "Nothing is guaranteed...").
- NEVER invent numbers, quotes, prices, dates, or Tevis's personal positions/trades. Only state facts supported by the video materials below.
- If `recommended_format == "thread"`, EVERY post's `text` MUST be <= 280 characters. Count carefully!
{custom_block}
=== VOICE STYLE GUIDE ===
{material['voice_style'] or '(Match calm, direct fundamental investor voice — zero hype, zero AI clichés.)'}

=== TARGET VIDEO METADATA ===
- Ticker: ${ticker}
- Title: {title}
- ClipCutter Stage: {stage}
- Target / Publish Date: {target_date}
- Script Source: {material['script_source']}

=== AVAILABLE RENDERED SLIDES ON DISK ===
{slide_list_str}

=== ACTIVE X QUEUE / OTHER ELIGIBLE VIDEOS (FOR CADENCE & SPACING) ===
{queue_ctx}

=== PACKAGING / YOUTUBE DESCRIPTION ===
{material['desc_text'] or '(None stored)'}

=== TICKER CONTINUITY MEMORY ===
{material['continuity_md'] or '(None stored)'}

=== VIDEO SCRIPT / SOURCE NOTES ===
{script_excerpt}

Return ONLY valid JSON matching the provided schema."""


def _match_slide_filename(raw_ref: str, slides: List[Dict[str, Any]]) -> str:
    if not raw_ref or not slides:
        return ""
    needle = raw_ref.strip().lower()
    for s in slides:
        if s["filename"].lower() == needle:
            return s["filename"]
    for s in slides:
        fn = s["filename"].lower()
        if fn in needle or needle in fn:
            return s["filename"]
    return ""


def _resolve_post_attachments(
    posts: List[Dict[str, Any]],
    visual_picks: List[Dict[str, Any]],
    slides: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Ensure each post carries clean matched slide filenames in `attachments[]`."""
    import re as _re
    for p in posts:
        raw_atts = p.get("attachments") if isinstance(p.get("attachments"), list) else []
        matched: List[str] = []
        for a in raw_atts:
            fn = _match_slide_filename(str(a or ""), slides)
            if fn and fn not in matched:
                matched.append(fn)
        # Also inspect attachment_hint for any mentioned slide filename
        hint = str(p.get("attachment_hint") or "")
        if hint and slides:
            for s in slides:
                if s["filename"].lower() in hint.lower() and s["filename"] not in matched:
                    matched.append(s["filename"])
        p["attachments"] = matched[:4]

    # If no post has explicit attachments yet, map visual_picks by placement ("Post 1", "Post 3", etc.)
    if slides and visual_picks and not any(p.get("attachments") for p in posts):
        for vp in visual_picks:
            if not isinstance(vp, dict):
                continue
            fn = _match_slide_filename(str(vp.get("slide_filename") or ""), slides)
            if not fn:
                continue
            placement = str(vp.get("placement") or "")
            m = _re.search(r"post\s*(\d+)", placement, _re.I)
            idx = (int(m.group(1)) - 1) if m else 0
            if idx < 0 or idx >= len(posts):
                idx = 0
            if fn not in posts[idx]["attachments"] and len(posts[idx]["attachments"]) < 4:
                posts[idx]["attachments"].append(fn)
    return posts


def start_synthesize_worker(
    project_id: str,
    format_override: str = "auto",
    custom_direction: str = "",
) -> Dict[str, Any]:
    """Launch background Antigravity synthesis for an eligible video."""
    proj = prod.get_project(project_id)
    if not proj:
        raise ValueError("Video project not found.")
    if proj.get("stage") not in ELIGIBLE_STAGES:
        raise ValueError(
            f"Video is in stage '{proj.get('stage')}' — X Threads only accepts Packaging, Scheduled, or Published videos."
        )

    fmt = (format_override or "auto").strip().lower()
    if fmt not in ("auto", "long_form", "thread"):
        fmt = "auto"

    existing = _ensure_x_row(project_id)
    if existing.get("status") == "generating":
        return get_library_item(project_id) or {}

    x_thread_update(
        project_id,
        status="generating",
        status_message="Synthesizing Finance X Producer strategy & posts via Antigravity…",
        error_text="",
    )

    def _run():
        try:
            fresh_proj = prod.get_project(project_id)
            if not fresh_proj:
                raise RuntimeError("Project no longer exists.")
            slides = discover_project_slides(fresh_proj)
            material = _load_project_source_material(fresh_proj)
            queue_ctx = _recent_queue_context(project_id)
            prompt = _build_x_producer_prompt(
                fresh_proj,
                material,
                slides,
                queue_ctx,
                format_override=fmt,
                custom_direction=custom_direction,
            )

            cid, structured = prod.call_agy(prompt, X_THREAD_SCHEMA, conversation_id="", timeout_sec=300, all_in_prompt=True)

            rec_fmt = str(structured.get("recommended_format") or "thread").strip().lower()
            if rec_fmt not in VALID_FORMATS:
                rec_fmt = "long_form" if len(structured.get("posts") or []) == 1 else "thread"
            structured["recommended_format"] = rec_fmt

            # Normalize posts array cleanly
            raw_posts = structured.get("posts") or []
            clean_posts = []
            for idx, p in enumerate(raw_posts, start=1):
                if not isinstance(p, dict):
                    continue
                txt = str(p.get("text") or "").strip()
                if not txt:
                    continue
                raw_att = p.get("attachments") if isinstance(p.get("attachments"), list) else []
                clean_posts.append({
                    "label": str(p.get("label") or (f"Post {idx}/{len(raw_posts)}" if rec_fmt == "thread" else "Standalone Long-Form Post (X Premium)")).strip(),
                    "attachment_hint": str(p.get("attachment_hint") or "").strip(),
                    "attachments": [str(a).strip() for a in raw_att if str(a or "").strip()],
                    "text": txt,
                })
            if not clean_posts:
                raise RuntimeError("X Producer returned no post copy — click Retry to run again.")
            clean_posts = _resolve_post_attachments(clean_posts, structured.get("visual_picks") or [], slides)
            structured["posts"] = clean_posts

            # Normalize 3 selectable opening hook variants + deterministic 4-Part Hook Scorecard
            raw_hooks = structured.get("hook_variants") or []
            clean_hooks: List[Dict[str, Any]] = []
            for h_idx, hv in enumerate(raw_hooks[:4]):
                if not isinstance(hv, dict):
                    continue
                htxt = str(hv.get("hook_text") or "").strip()
                if not htxt:
                    continue
                clean_hooks.append({
                    "angle_tag": str(hv.get("angle_tag") or f"Angle {h_idx + 1}").strip()[:40],
                    "hook_text": htxt,
                    "why_it_works": str(hv.get("why_it_works") or "").strip(),
                    "hook_audit": score_x_hook(htxt),
                })
            structured["hook_variants"] = clean_hooks
            structured["hook_audit"] = score_x_hook(clean_posts[0]["text"])

            # Preserve existing x_status if already scheduled_x or posted_x; otherwise set draft_ready
            cur_x = _ensure_x_row(project_id)
            next_x_status = cur_x.get("x_status") or "not_started"
            if next_x_status == "not_started":
                next_x_status = "draft_ready"
            next_sched = (cur_x.get("scheduled_for") or "").strip() or str(structured.get("when_to_post") or "").strip()

            x_thread_update(
                project_id,
                status="ready",
                status_message="Producer brief & posts ready",
                error_text="",
                x_status=next_x_status,
                scheduled_for=next_sched,
                recommended_format=rec_fmt,
                strategy_json=json.dumps(structured, ensure_ascii=False),
                agy_conversation_id=cid,
                generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
            log.info("X Threads synthesized %s (%s, %d posts)", project_id, rec_fmt, len(clean_posts))
        except Exception as e:
            cc_work.failed()
            log.exception("X Threads synthesis failed for %s", project_id)
            x_thread_update(
                project_id,
                status="error",
                status_message="Synthesis failed",
                error_text=str(e),
            )

    threading.Thread(target=cc_work.timed("X thread", _run, project_id), daemon=True, name=f"xthread-{project_id[:8]}").start()
    return get_library_item(project_id) or {}


def update_x_thread(project_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
    """Persist inline edits to X status, schedule slot, URL, notes, posts, or reply plug."""
    proj = prod.get_project(project_id)
    if not proj or proj.get("stage") not in ELIGIBLE_STAGES:
        raise ValueError("Eligible video project not found.")

    row = _ensure_x_row(project_id)
    cur_data = _serialize_x_row(row)
    strategy = dict(cur_data.get("strategy") or {})
    updates: Dict[str, Any] = {}

    if "x_status" in patch:
        xs = str(patch["x_status"] or "").strip()
        if xs not in VALID_X_STATUSES:
            raise ValueError(f"Invalid x_status: {xs}")
        updates["x_status"] = xs
    if "scheduled_for" in patch:
        updates["scheduled_for"] = str(patch["scheduled_for"] or "").strip()
    if "posted_url" in patch:
        updates["posted_url"] = str(patch["posted_url"] or "").strip()
    if "user_notes" in patch:
        updates["user_notes"] = str(patch["user_notes"] or "")

    strategy_dirty = False
    if "posts" in patch and isinstance(patch["posts"], list):
        clean_posts = []
        for p in patch["posts"]:
            if not isinstance(p, dict):
                continue
            raw_att = p.get("attachments") if isinstance(p.get("attachments"), list) else []
            clean_posts.append({
                "label": str(p.get("label") or "").strip(),
                "attachment_hint": str(p.get("attachment_hint") or "").strip(),
                "attachments": [str(a).strip() for a in raw_att if str(a or "").strip()][:4],
                "text": str(p.get("text") or ""),
            })
        strategy["posts"] = clean_posts
        strategy_dirty = True
    if "reply_plug" in patch:
        strategy["reply_plug"] = str(patch["reply_plug"] or "")
        strategy_dirty = True
    if "when_to_post" in patch:
        strategy["when_to_post"] = str(patch["when_to_post"] or "").strip()
        strategy_dirty = True
    if "recommended_format" in patch:
        rf = str(patch["recommended_format"] or "").strip().lower()
        if rf in VALID_FORMATS:
            strategy["recommended_format"] = rf
            updates["recommended_format"] = rf
            strategy_dirty = True

    if strategy_dirty:
        updates["strategy_json"] = json.dumps(strategy, ensure_ascii=False)

    if updates:
        x_thread_update(project_id, **updates)

    return get_library_item(project_id) or {}


def clear_error(project_id: str) -> Dict[str, Any]:
    row = _ensure_x_row(project_id)
    cur = _serialize_x_row(row)
    has_strategy = bool((cur.get("strategy") or {}).get("posts"))
    x_thread_update(
        project_id,
        status="ready" if has_strategy else "idle",
        status_message="",
        error_text="",
    )
    return get_library_item(project_id) or {}


def _save_rewrite_if_current(project_id, expected_json, strategy, conversation_id):
    # Do not hold a write transaction across a slow model call.
    with with_db() as conn:
        result = conn.execute(
            "UPDATE x_threads SET strategy_json=?, agy_conversation_id=?, updated_at=CURRENT_TIMESTAMP "
            "WHERE project_id=? AND strategy_json IS ?",
            (json.dumps(strategy, ensure_ascii=False), conversation_id, project_id, expected_json),
        )
        if result.rowcount != 1:
            raise ValueError("Thread changed during rewrite. Refresh and retry. Your saved edits were kept.")
        conn.commit()


def rewrite_single_post(
    project_id: str,
    target: Any,
    instruction: str,
    current_text: str = "",
) -> Dict[str, Any]:
    """Rewrite ONLY a single post (index 0..N-1) or the 'reply' plug via local `agy`,
    preserving all other posts and attached slide images."""
    proj = prod.get_project(project_id)
    if not proj or proj.get("stage") not in ELIGIBLE_STAGES:
        raise ValueError("Eligible video project not found.")

    clean_inst = (instruction or "").strip()
    if not clean_inst:
        raise ValueError("Please enter an instruction for how to improve this post.")

    row = _ensure_x_row(project_id)
    cur_data = _serialize_x_row(row)
    strategy = dict(cur_data.get("strategy") or {})
    posts = list(strategy.get("posts") or [])
    rec_fmt = (cur_data.get("recommended_format") or strategy.get("recommended_format") or "thread").strip().lower()

    is_reply = str(target).strip().lower() == "reply"
    post_idx = -1
    if not is_reply:
        try:
            post_idx = int(target)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid target post: {target}")
        if post_idx < 0 or post_idx >= len(posts):
            raise ValueError(f"Post index {post_idx} out of range.")

    draft_now = (current_text if current_text is not None and str(current_text).strip() != "" else (
        str(strategy.get("reply_plug") or "") if is_reply else str(posts[post_idx].get("text") or "")
    ))

    material = _load_project_source_material(proj)
    ticker = (proj.get("ticker") or "").strip().upper() or "MACRO"
    title = (proj.get("title") or "").strip() or f"{ticker} Video"

    thread_context = "\n\n".join(
        f"[{p.get('label') or f'Post {i + 1}/{len(posts)}'}]{' (TARGET POST BEING REWRITTEN)' if (not is_reply and i == post_idx) else ''}\n{p.get('text') or ''}"
        for i, p in enumerate(posts)
    )

    if is_reply:
        target_desc = "the Self-Reply YouTube Plug (posted 2–5 min after the main post; natural, non-spammy, preserves [Paste YouTube URL] placeholder unless a real URL is already present)"
        length_rule = "Keep it crisp and natural (under 240 characters, 1–2 short lines + URL placeholder)."
    elif rec_fmt == "thread":
        lbl = posts[post_idx].get("label") or f"Post {post_idx + 1}/{len(posts)}"
        atts = posts[post_idx].get("attachments") or []
        att_note = f" Attached slide(s) shown directly under this post: {', '.join(atts)}." if atts else ""
        target_desc = f"ONLY {lbl} of this {len(posts)}-post thread.{att_note}"
        length_rule = "STRICT LENGTH: Must stay <= 280 characters so there is zero truncation in the X feed (unless the user explicitly asks to exceed 280 chars)."
    else:
        atts = posts[post_idx].get("attachments") or []
        att_note = f" Attached slide(s) shown directly under this post: {', '.join(atts)}." if atts else ""
        target_desc = f"ONLY this Standalone Long-Form X Premium post.{att_note}"
        length_rule = "Keep crisp X Premium scannability (tight line breaks, concrete numbers, ~1,000–1,900 chars unless the user asks for shorter/longer)."

    prompt = f"""You are Tevis's Finance X Ghostwriter for Fundamentals of Investing (@FunOfInvesting).

Rewrite {target_desc}

USER INSTRUCTION FOR THIS SINGLE TEXT BOX:
{clean_inst}

CURRENT TEXT IN THIS BOX:
{draft_now}

RULES:
- {length_rule}
- Match Tevis's exact voice (educated friend thinking out loud, concrete numbers translated into plain English, zero hype/clickbait, zero emojis spam, zero "Let's dive in", zero LLM clichés, zero defensive lawyer hedges like "I'm not saying..." or "Nothing is guaranteed...").
- NEVER invent numbers, prices, quotes, or positions. Every fact must come strictly from the verified video materials below.
- Do NOT rewrite or output other posts — return ONLY the improved text for this single box in `text`.

=== VOICE STYLE GUIDE ===
{material['voice_style'][:3500]}

=== FULL THREAD / POST CONTEXT (FOR FLOW ONLY) ===
{thread_context}

=== VIDEO METADATA ===
Ticker: ${ticker} | Title: {title}

=== VERIFIED VIDEO SOURCE / SCRIPT ===
{(material['script_text'] or material['desc_text'] or material['continuity_md'])[:16000]}

Return ONLY valid JSON matching the schema."""

    cid = str(row.get("agy_conversation_id") or "").strip()
    new_cid, structured = prod.call_agy(prompt, SINGLE_POST_REWRITE_SCHEMA, conversation_id="", timeout_sec=180, all_in_prompt=True)
    new_text = str(structured.get("text") or "").strip()
    if not new_text:
        raise RuntimeError("AI returned an empty rewrite — please try again.")

    if is_reply:
        strategy["reply_plug"] = new_text
    else:
        posts[post_idx] = dict(posts[post_idx])
        posts[post_idx]["text"] = new_text
        strategy["posts"] = posts

    _save_rewrite_if_current(project_id, row.get("strategy_json"), strategy, new_cid or cid)
    return {
        "text": new_text,
        "note": str(structured.get("note") or "").strip(),
        "item": get_library_item(project_id) or {},
    }
