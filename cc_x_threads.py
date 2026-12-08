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
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import cc_producer as prod
from cc_db import row_to_dict, rows_to_list, with_db, x_thread_update
from cc_log import log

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

X_THREAD_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "recommended_format": {
            "type": "string",
            "enum": ["long_form", "thread"],
        },
        "format_label": {"type": "string"},
        "format_rationale": {"type": "string"},
        "when_to_post": {"type": "string"},
        "timing_rationale": {"type": "string"},
        "frequency_and_cadence": {"type": "string"},
        "priority_level": {
            "type": "string",
            "enum": ["urgent", "high", "normal", "evergreen"],
        },
        "catalyst_tag": {"type": "string"},
        "main_points": {
            "type": "array",
            "items": {"type": "string"},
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
                    "text": {"type": "string"},
                },
                "required": ["label", "attachment_hint", "text"],
            },
        },
        "reply_plug": {"type": "string"},
        "engagement_playbook": {"type": "string"},
    },
    "required": [
        "recommended_format",
        "format_label",
        "format_rationale",
        "when_to_post",
        "timing_rationale",
        "frequency_and_cadence",
        "priority_level",
        "catalyst_tag",
        "main_points",
        "visual_picks",
        "posts",
        "reply_plug",
        "engagement_playbook",
    ],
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
Act as an elite FinTwit producer whose recommendations Tevis will follow directly for:
1. WHETHER to publish this as a Standalone Long-Form X Post (X Premium) OR a Tight 4–7 Post Thread
2. WHEN to post it (exact day + ET time window — e.g., Pre-Market 7:45–8:30 AM ET, Post-Close 4:15–5:00 PM ET, or Sunday 6:00–7:30 PM ET — factoring in catalysts and avoiding overlap with his other X posts)
3. HOW FREQUENTLY to post & spacing rules relative to his current queue
4. WHICH 1–2 slides/charts from the video to attach for visual stopping power
5. WHAT each post should say verbatim in Tevis's authentic voice — plus a natural, non-spammy self-reply plugging the full YouTube video (never put external links in Post 1 so X does not throttle reach).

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

            cid, structured = prod.call_agy(prompt, X_THREAD_SCHEMA, conversation_id="", timeout_sec=300)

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
                clean_posts.append({
                    "label": str(p.get("label") or (f"Post {idx}/{len(raw_posts)}" if rec_fmt == "thread" else "Standalone Long-Form Post (X Premium)")).strip(),
                    "attachment_hint": str(p.get("attachment_hint") or "").strip(),
                    "text": txt,
                })
            if not clean_posts:
                raise RuntimeError("X Producer returned no post copy — click Retry to run again.")
            structured["posts"] = clean_posts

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
            log.exception("X Threads synthesis failed for %s", project_id)
            x_thread_update(
                project_id,
                status="error",
                status_message="Synthesis failed",
                error_text=str(e),
            )

    threading.Thread(target=_run, daemon=True, name=f"xthread-{project_id[:8]}").start()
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
            clean_posts.append({
                "label": str(p.get("label") or "").strip(),
                "attachment_hint": str(p.get("attachment_hint") or "").strip(),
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
