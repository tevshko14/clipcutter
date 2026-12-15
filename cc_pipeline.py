"""ClipCutter Unified Video Pipeline — Stages, Tags, Dual Upload/Generate Checklist & Automation Rules.

Single source of truth for video lifecycle across Planner, Producer, Rough Cut, and Title Lab:
  1. idea            -> Idea & Research
  2. scripting       -> Scripting
  3. ready_to_record -> Ready to Record
  4. editing         -> Editing (Rough Cut + Motion + Resolve)
  5. packaging       -> Packaging (Title Lab + Thumbnail + Description)
  6. published       -> Published (Live on YouTube — hidden from active queues by default)
  7. archived        -> Archived / Scrapped (Hidden from active queues)

Every deliverable on a card supports BOTH:
  - Upload / Link (e.g. ChatGPT script .txt/.md/.pdf, ChatGPT Phase 3 folder, raw video .mp4, thumbnail .png)
  - Generate inside ClipCutter (Producer AI Script/PDF, Rough Cut Studio, Title Lab Race, Thumbnail Lab)

Crossing off or uploading a deliverable automatically advances the card's Kanban stage and syncs
across `producer_projects`, `roughcut_jobs`, and `planner_slots`.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log

STAGES: List[Dict[str, str]] = [
    {"id": "idea", "label": "Idea", "short": "Idea", "tone": "warn"},
    {"id": "scripting", "label": "Scripting", "short": "Script", "tone": "info"},
    {"id": "ready_to_record", "label": "Ready to Record", "short": "Record", "tone": "ok"},
    {"id": "editing", "label": "Editing & Animations", "short": "Editing", "tone": "info"},
    {"id": "packaging", "label": "Packaging", "short": "Packaging", "tone": "warn"},
    {"id": "scheduled", "label": "Scheduled", "short": "Scheduled", "tone": "ok"},
    {"id": "published", "label": "Published", "short": "Published", "tone": "ok"},
    {"id": "archived", "label": "Archived", "short": "Archived", "tone": "muted"},
]

VALID_STAGES = {s["id"] for s in STAGES}
ACTIVE_STAGES = {"idea", "scripting", "ready_to_record", "editing", "packaging", "scheduled"}
STAGE_ORDER = {s["id"]: i for i, s in enumerate(STAGES)}

CHECKLIST_SPEC: List[Dict[str, Any]] = [
    {
        "key": "research",
        "label": "Brief / Angle",
        "stage": "idea",
        "next_stage": "scripting",
        "accept": "doc",
        "upload_label": "Upload / Link Notes",
        "gen_label": "Generate Angles",
        "step_tab": 1,
    },
    {
        "key": "script",
        "label": "Script Doc",
        "stage": "scripting",
        "next_stage": "ready_to_record",
        "accept": "script",
        "upload_label": "Upload ChatGPT Script",
        "gen_label": "Generate in CC",
        "step_tab": 2,
    },
    {
        "key": "visuals",
        "label": "Phase 3 Slides / Assets",
        "stage": "ready_to_record",
        "next_stage": "ready_to_record",
        "accept": "folder",
        "upload_label": "Link Phase 3 Folder",
        "gen_label": "Build Slides in CC",
        "step_tab": 2,
    },
    {
        "key": "raw_video",
        "label": "Raw Video Recording",
        "stage": "editing",
        "next_stage": "editing",
        "accept": "video",
        "upload_label": "Attach Raw Video",
        "gen_label": "Open Rough Cut",
        "step_tab": 3,
    },
    {
        "key": "roughcut_export",
        "label": "Rough Cut & Motion Export",
        "stage": "editing",
        "next_stage": "packaging",
        "accept": "manual",
        "upload_label": "Mark Cut Done",
        "gen_label": "Open Rough Cut",
        "step_tab": 3,
    },
    {
        "key": "title",
        "label": "Winning Title",
        "stage": "packaging",
        "next_stage": "packaging",
        "accept": "manual",
        "upload_label": "Mark Title Done",
        "gen_label": "Race in Title Lab",
        "step_tab": 4,
    },
    {
        "key": "thumbnail_desc",
        "label": "Thumbnail & Description",
        "stage": "packaging",
        "next_stage": "published",
        "accept": "image",
        "upload_label": "Upload Thumbnail",
        "gen_label": "Open Publish Kit",
        "step_tab": 4,
    },
]

CHECKLIST_BY_KEY = {item["key"]: item for item in CHECKLIST_SPEC}
CHECKLIST_ORDER = [item["key"] for item in CHECKLIST_SPEC]

# When a card's stage is manually moved forward (e.g. Kanban drag or Calendar Stage Tag),
# auto-complete checklist deliverables up through this milestone key (without overwriting existing attachments).
STAGE_COMPLETED_UP_TO_KEY = {
    "scripting": "research",        # 1/7
    "ready_to_record": "script",    # 2/7
    "editing": "raw_video",         # 4/7
    "packaging": "roughcut_export", # 5/7
    "scheduled": "thumbnail_desc",  # 7/7 (all done, queued on YouTube)
    "published": "thumbnail_desc",  # 7/7
}


def cascade_prior_steps(checklist: Dict[str, Dict[str, Any]], completed_key: str, now_iso: str = "") -> List[str]:
    """Mark every checklist step prior to `completed_key` as done by default (preserving existing attachments)."""
    if completed_key not in CHECKLIST_ORDER:
        return []
    idx = CHECKLIST_ORDER.index(completed_key)
    ts = now_iso or datetime.now().isoformat(timespec="seconds")
    auto_completed: List[str] = []
    for prior_key in CHECKLIST_ORDER[:idx]:
        cur = dict(checklist.get(prior_key) or {"key": prior_key, "done": False})
        if not cur.get("done"):
            cur["done"] = True
            if not cur.get("source"):
                cur["source"] = "auto"
            cur["updated_at"] = ts
            checklist[prior_key] = cur
            auto_completed.append(prior_key)
    return auto_completed


def compute_stage_from_checklist(checklist: Dict[str, Dict[str, Any]]) -> str:
    """Derive the canonical active stage strictly from the highest completed checklist deliverable."""
    if checklist.get("roughcut_export", {}).get("done") or checklist.get("title", {}).get("done") or checklist.get("thumbnail_desc", {}).get("done"):
        return "packaging"
    if checklist.get("raw_video", {}).get("done"):
        return "editing"
    if checklist.get("script", {}).get("done") or checklist.get("visuals", {}).get("done"):
        return "ready_to_record"
    if checklist.get("research", {}).get("done"):
        return "scripting"
    return "idea"

_LEGACY_STATUS_TO_STAGE = {
    "pitching": "idea",
    "idea": "idea",
    "scripting": "scripting",
    "ready_to_record": "ready_to_record",
    "visuals_building": "ready_to_record",
    "cutting": "editing",
    "editing": "editing",
    "packaging": "packaging",
    "scheduled": "scheduled",
    "published": "published",
    "archived": "archived",
}


def map_legacy_status_to_stage(status: str, has_script: bool = False, has_roughcut: bool = False, has_packaging: bool = False) -> str:
    st = (status or "").strip().lower()
    if st in _LEGACY_STATUS_TO_STAGE:
        return _LEGACY_STATUS_TO_STAGE[st]
    if has_packaging:
        return "packaging"
    if has_roughcut:
        return "editing"
    if has_script:
        return "scripting"
    return "idea"


def stage_to_legacy_status(stage: str) -> str:
    mapping = {
        "idea": "pitching",
        "scripting": "scripting",
        "ready_to_record": "ready_to_record",
        "editing": "cutting",
        "packaging": "packaging",
        "scheduled": "packaging",
        "published": "published",
        "archived": "published",
    }
    return mapping.get(stage, "pitching")


def _safe_json(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


def normalize_checklist(project_row: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Merge saved checklist_json with live project artifacts (script, slides, roughcut, title, thumbnail)."""
    saved = _safe_json(project_row.get("checklist_json"), {})
    if not isinstance(saved, dict):
        saved = {}

    pkg = _safe_json(project_row.get("packaging_json"), {})
    vis = _safe_json(project_row.get("visuals_summary_json"), {})
    has_script = bool((project_row.get("script_text") or "").strip())
    has_pdf = bool((project_row.get("recording_pdf_path") or "").strip())
    has_folder = bool((project_row.get("folder_path") or "").strip())
    has_visuals = (project_row.get("visuals_status") == "ready") or bool(vis.get("rendered_count"))
    has_rc = bool((project_row.get("roughcut_job_id") or "").strip())
    has_titles = bool((pkg.get("titles") or []))
    has_thumb = bool((project_row.get("thumbnail_path") or "").strip())
    has_desc = bool((pkg.get("desc_intro") or "").strip())
    stage = (project_row.get("stage") or "").strip().lower()
    is_pub = stage == "published" or (project_row.get("status") == "published")

    angles = _safe_json(project_row.get("angles_json"), [])
    has_angles = isinstance(angles, list) and len(angles) > 0
    inferred_done = {
        "research": bool(has_angles or (project_row.get("selected_angle_idx") is not None and int(project_row.get("selected_angle_idx") or -1) >= 0) or is_pub),
        "script": has_script or has_pdf or is_pub,
        "visuals": has_visuals or is_pub,
        "raw_video": has_rc or is_pub,
        "roughcut_export": stage in ("packaging", "published") or is_pub,
        "title": has_titles or is_pub,
        "thumbnail_desc": (has_thumb and has_desc) or is_pub,
    }
    inferred_paths = {
        "script": project_row.get("recording_pdf_path") or "",
        "visuals": project_row.get("folder_path") or "",
        "thumbnail_desc": project_row.get("thumbnail_path") or "",
    }

    out: Dict[str, Dict[str, Any]] = {}
    for spec in CHECKLIST_SPEC:
        k = spec["key"]
        cur = saved.get(k) if isinstance(saved.get(k), dict) else {}
        # Respect explicit user override if present; otherwise infer from real artifacts
        done = bool(cur["done"]) if "done" in cur else bool(inferred_done.get(k, False))
        path_or_url = str(cur.get("path_or_url") or inferred_paths.get(k) or "").strip()
        source = str(cur.get("source") or ("generated" if (done and not cur) else "")).strip()
        label = str(cur.get("label") or (Path(path_or_url).name if path_or_url and not path_or_url.startswith("http") else path_or_url)).strip()
        out[k] = {
            "key": k,
            "done": done,
            "source": source,
            "path_or_url": path_or_url,
            "label": label,
            "updated_at": str(cur.get("updated_at") or ""),
        }
    return out


def compute_auto_stage(current_stage: str, checklist: Dict[str, Dict[str, Any]], just_completed_key: str = "") -> str:
    """Apply clean forward-only automation rules when a deliverable is completed or attached."""
    cur = current_stage if current_stage in VALID_STAGES else "idea"
    if cur in ("published", "archived"):
        return cur

    # Direct trigger from the item just checked/uploaded
    if just_completed_key and just_completed_key in CHECKLIST_BY_KEY:
        spec = CHECKLIST_BY_KEY[just_completed_key]
        target = spec["next_stage"]
        if just_completed_key == "thumbnail_desc":
            # Only auto-jump to published if title is ALSO done; otherwise stay in packaging
            if checklist.get("title", {}).get("done"):
                target = "packaging"  # Let user click final Publish explicitly rather than disappearing mid-edit
            else:
                target = "packaging"
        if STAGE_ORDER.get(target, 0) > STAGE_ORDER.get(cur, 0):
            return target

    # General forward checks
    derived = compute_stage_from_checklist(checklist)
    if STAGE_ORDER.get(derived, 0) > STAGE_ORDER.get(cur, 0):
        return derived
    return cur


def backfill_and_sync_stages() -> Dict[str, int]:
    """Idempotently populate `stage` on existing producer_projects & roughcut_jobs and sync linked statuses."""
    updated_proj = 0
    updated_rc = 0
    with with_db() as conn:
        # 1. Ensure every producer_project has a canonical stage
        prows = rows_to_list(conn.execute("SELECT * FROM producer_projects").fetchall())
        rc_stage_from_proj: Dict[str, str] = {}
        for p in prows:
            cur_stage = (p.get("stage") or "").strip().lower()
            if cur_stage not in VALID_STAGES:
                pkg = _safe_json(p.get("packaging_json"), {})
                derived = map_legacy_status_to_stage(
                    p.get("status") or "",
                    has_script=bool((p.get("script_text") or "").strip()),
                    has_roughcut=bool((p.get("roughcut_job_id") or "").strip()),
                    has_packaging=bool(pkg.get("titles")),
                )
                conn.execute("UPDATE producer_projects SET stage = ? WHERE id = ?", (derived, p["id"]))
                cur_stage = derived
                updated_proj += 1
            rc_id = (p.get("roughcut_job_id") or "").strip()
            if rc_id:
                rc_stage_from_proj[rc_id] = cur_stage

        # 2. Ensure every roughcut_job has a canonical stage (inheriting linked project stage!)
        rrows = rows_to_list(conn.execute("SELECT id, stage, fcpxml_path, status FROM roughcut_jobs").fetchall())
        for r in rrows:
            cur_r_stage = (r.get("stage") or "").strip().lower()
            linked_stage = rc_stage_from_proj.get(r["id"])
            if linked_stage in VALID_STAGES and cur_r_stage != linked_stage:
                conn.execute("UPDATE roughcut_jobs SET stage = ? WHERE id = ?", (linked_stage, r["id"]))
                updated_rc += 1
            elif cur_r_stage not in VALID_STAGES:
                # Standalone Rough Cut: if already exported to Resolve, it's waiting on Packaging (Title/Thumb); else Editing
                has_export = bool((r.get("fcpxml_path") or "").strip())
                default_st = "packaging" if has_export else "editing"
                conn.execute("UPDATE roughcut_jobs SET stage = ? WHERE id = ?", (default_st, r["id"]))
                updated_rc += 1

        conn.commit()

        # 3. Unify planner_slots with producer_projects so every scheduled slot IS a real Video Card
        slots = rows_to_list(conn.execute("SELECT * FROM planner_slots ORDER BY day_iso DESC").fetchall())
        for sl in slots:
            day_iso = (sl.get("day_iso") or "").strip()
            pid = (sl.get("producer_project_id") or "").strip()
            if pid:
                p_row = row_to_dict(conn.execute("SELECT id, target_date FROM producer_projects WHERE id = ?", (pid,)).fetchone())
                if p_row and not (p_row.get("target_date") or "").strip() and day_iso:
                    conn.execute("UPDATE producer_projects SET target_date = ? WHERE id = ?", (day_iso, pid))
                    updated_proj += 1
            elif day_iso:
                # Promote unlinked planner slot into a real unified Video Card (preserving tier tag & schedule!)
                import uuid
                new_pid = uuid.uuid4().hex[:12]
                tk = (sl.get("ticker") or "VIDEO").strip().upper()[:18]
                ttl = (sl.get("title") or tk).strip()
                st_raw = (sl.get("status") or "planned").strip().lower()
                card_stage = "published" if st_raw == "done" else ("scripting" if st_raw == "in_progress" else "idea")
                legacy_st = stage_to_legacy_status(card_stage)
                tier_tag = (sl.get("tier") or "").strip()
                tags = [tier_tag] if tier_tag else []
                conn.execute(
                    "INSERT INTO producer_projects (id, ticker, title, status, stage, tags_json, target_date, busy, status_message) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'Scheduled on Weekly Calendar')",
                    (new_pid, tk, ttl, legacy_st, card_stage, json.dumps(tags), day_iso),
                )
                conn.execute("UPDATE planner_slots SET producer_project_id = ? WHERE id = ?", (new_pid, sl["id"]))
                updated_proj += 1

        conn.commit()
    auto_pub = auto_publish_due_scheduled()
    return {"updated_projects": updated_proj + len(auto_pub), "updated_roughcuts": updated_rc, "auto_published": auto_pub}


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def auto_publish_due_scheduled(
    today_iso: Optional[str] = None,
    project_ids: Optional[List[str]] = None,
) -> List[str]:
    """Automatically flip any card in `scheduled` stage whose `target_date` has arrived (<= today) to `published`.

    Syncs Producer card, linked Rough Cut job, and Planner slot atomically.
    Respects `auto_publish_paused_on == today` if the user manually moved a due card back to `scheduled` today.
    """
    today = (today_iso or date.today().isoformat()).strip()[:10]
    if not _ISO_DATE_RE.match(today):
        today = date.today().isoformat()

    scope_ids = {str(x).strip() for x in (project_ids or []) if str(x or "").strip()}
    due_ids: List[str] = []
    with with_db() as conn:
        try:
            rows = rows_to_list(
                conn.execute(
                    "SELECT id, target_date, auto_publish_paused_on FROM producer_projects "
                    "WHERE LOWER(TRIM(stage)) = 'scheduled' AND target_date != ''"
                ).fetchall()
            )
        except Exception:
            rows = rows_to_list(
                conn.execute(
                    "SELECT id, target_date FROM producer_projects "
                    "WHERE LOWER(TRIM(stage)) = 'scheduled' AND target_date != ''"
                ).fetchall()
            )
    for r in rows:
        if scope_ids and r["id"] not in scope_ids:
            continue
        td = (r.get("target_date") or "").strip()[:10]
        if not _ISO_DATE_RE.match(td):
            continue
        paused_on = (r.get("auto_publish_paused_on") or "").strip()[:10]
        if paused_on == today:
            continue
        if td <= today:
            due_ids.append(r["id"])

    flipped: List[str] = []
    for pid in due_ids:
        try:
            result = sync_stage_everywhere("published", project_id=pid, scheduled_as_of=today)
            if result.get("skipped"):
                continue
            flipped.append(pid)
            log.info("Auto-published scheduled card %s (schedule date <= %s)", pid, today)
        except Exception as e:
            log.warning("Auto-publish skipped for %s: %s", pid, e)
    return flipped


def sync_stage_everywhere(
    stage: str,
    project_id: str = "",
    roughcut_id: str = "",
    cascade_checklist: bool = True,
    scheduled_as_of: Optional[str] = None,
) -> Dict[str, Any]:
    """Atomically update stage across Producer project, linked Rough Cut job, and linked Planner slot.
    When advancing forward, also cascades prior checklist steps so progress stays in sync with stage.
    """
    st = (stage or "").strip().lower()
    if st not in VALID_STAGES:
        raise ValueError(f"Invalid stage: {stage}")

    with with_db() as conn:
        if scheduled_as_of is not None:
            # The user can reschedule, pause or move a card after the initial scan.
            conn.execute("BEGIN IMMEDIATE")
            card = row_to_dict(conn.execute(
                "SELECT * FROM producer_projects WHERE id=?", (project_id,)
            ).fetchone()) or {}
            try:
                due = date.fromisoformat((card.get("target_date") or "").strip()[:10])
                today = date.fromisoformat(scheduled_as_of)
            except ValueError:
                return {"skipped": True}
            if (st != "published" or (card.get("stage") or "").strip().lower() != "scheduled"
                    or due > today or (card.get("auto_publish_paused_on") or "").strip()[:10] == scheduled_as_of):
                return {"skipped": True}
        # Resolve cross-links if only one ID was passed
        if project_id and not roughcut_id:
            row = row_to_dict(conn.execute("SELECT roughcut_job_id FROM producer_projects WHERE id = ?", (project_id,)).fetchone())
            if row and row.get("roughcut_job_id"):
                roughcut_id = row["roughcut_job_id"]
        elif roughcut_id and not project_id:
            row = row_to_dict(conn.execute("SELECT id FROM producer_projects WHERE roughcut_job_id = ? LIMIT 1", (roughcut_id,)).fetchone())
            if row and row.get("id"):
                project_id = row["id"]

        if project_id:
            proj_row = row_to_dict(conn.execute("SELECT * FROM producer_projects WHERE id = ?", (project_id,)).fetchone())
            prev_stage = (proj_row.get("stage") or "").strip().lower() if proj_row else ""
            checklist_json_update = None
            if cascade_checklist and proj_row and st in STAGE_COMPLETED_UP_TO_KEY:
                if STAGE_ORDER.get(st, 0) > STAGE_ORDER.get(prev_stage, -1):
                    cl = normalize_checklist(proj_row)
                    milestone_key = STAGE_COMPLETED_UP_TO_KEY[st]
                    now_iso = datetime.now().isoformat(timespec="seconds")
                    m_item = dict(cl.get(milestone_key) or {"key": milestone_key})
                    if not m_item.get("done"):
                        m_item["done"] = True
                        if not m_item.get("source"):
                            m_item["source"] = "auto"
                        m_item["updated_at"] = now_iso
                        cl[milestone_key] = m_item
                    cascade_prior_steps(cl, milestone_key, now_iso)
                    checklist_json_update = json.dumps(cl)

            legacy = stage_to_legacy_status(st)
            if st == "published":
                conn.execute(
                    "UPDATE producer_projects SET stage = ?, status = 'published', "
                    "published_at = CASE WHEN published_at = '' THEN ? ELSE published_at END, "
                    "updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (st, datetime.now().isoformat(timespec="seconds"), project_id),
                )
            else:
                conn.execute(
                    "UPDATE producer_projects SET stage = ?, status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (st, legacy, project_id),
                )
            if checklist_json_update is not None:
                conn.execute(
                    "UPDATE producer_projects SET checklist_json = ? WHERE id = ?",
                    (checklist_json_update, project_id),
                )
            # Sync linked Planner slot
            planner_status = "done" if st == "published" else ("in_progress" if st in ACTIVE_STAGES else "planned")
            conn.execute(
                "UPDATE planner_slots SET status = ? WHERE producer_project_id = ?",
                (planner_status, project_id),
            )

        if roughcut_id:
            conn.execute(
                "UPDATE roughcut_jobs SET stage = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (st, roughcut_id),
            )

        conn.commit()
    return {"stage": st, "project_id": project_id, "roughcut_id": roughcut_id}


def update_checklist_item(
    project_id: str,
    item_key: str,
    done: Optional[bool] = None,
    source: str = "",
    path_or_url: str = "",
    label: str = "",
    auto_advance: bool = True,
    cascade_prior: bool = True,
) -> Dict[str, Any]:
    """Update a checklist deliverable, cascade-complete all prior steps when marked done, and sync Kanban stage."""
    if item_key not in CHECKLIST_BY_KEY:
        raise ValueError(f"Unknown checklist item: {item_key}")

    with with_db() as conn:
        proj = row_to_dict(conn.execute("SELECT * FROM producer_projects WHERE id = ?", (project_id,)).fetchone())
        if not proj:
            raise ValueError("Project not found")

        now_iso = datetime.now().isoformat(timespec="seconds")
        checklist = normalize_checklist(proj)
        cur_item = dict(checklist[item_key])
        if done is not None:
            cur_item["done"] = bool(done)
        if source:
            cur_item["source"] = source
        if path_or_url:
            cur_item["path_or_url"] = path_or_url
            if not label:
                cur_item["label"] = path_or_url if path_or_url.startswith("http") else Path(path_or_url).name
        if label:
            cur_item["label"] = label
        cur_item["updated_at"] = now_iso
        checklist[item_key] = cur_item

        auto_completed: List[str] = []
        if cur_item["done"] and cascade_prior:
            auto_completed = cascade_prior_steps(checklist, item_key, now_iso)

        cur_stage = (proj.get("stage") or "").strip().lower()
        if cur_stage not in VALID_STAGES:
            cur_stage = map_legacy_status_to_stage(proj.get("status") or "")

        next_stage = cur_stage
        advanced = False
        if auto_advance and cur_stage not in ("published", "archived"):
            if cur_item["done"]:
                candidate = compute_auto_stage(cur_stage, checklist, just_completed_key=item_key)
                if candidate != cur_stage:
                    next_stage = candidate
                    advanced = True
            elif done is False:
                # If the user unchecks a deliverable, keep stage aligned with the highest remaining done step
                candidate = compute_stage_from_checklist(checklist)
                if candidate != cur_stage:
                    next_stage = candidate
                    advanced = True

        conn.execute(
            "UPDATE producer_projects SET checklist_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (json.dumps(checklist), project_id),
        )
        conn.commit()

    if advanced:
        sync_stage_everywhere(next_stage, project_id=project_id, cascade_checklist=False)

    return {
        "checklist": checklist,
        "stage": next_stage,
        "previous_stage": cur_stage,
        "advanced": advanced,
        "auto_completed_keys": auto_completed,
    }


def extract_text_from_uploaded_doc(file_path: str) -> str:
    """Extract clean text from an uploaded ChatGPT script/research doc (.txt, .md, .srt, .pdf, .docx)."""
    p = Path(file_path)
    if not p.is_file():
        return ""
    ext = p.suffix.lower()
    if ext in (".txt", ".md", ".srt"):
        try:
            return p.read_text(encoding="utf-8", errors="replace").strip()
        except Exception:
            return ""
    if ext == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(str(p))
            return "\n\n".join((pg.extract_text() or "").strip() for pg in reader.pages).strip()
        except Exception:
            pass
        try:
            import subprocess
            res = subprocess.run(["pdftotext", str(p), "-"], capture_output=True, text=True, timeout=15)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            pass
    if ext == ".docx":
        try:
            import zipfile
            import xml.etree.ElementTree as ET
            with zipfile.ZipFile(str(p)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            paras = []
            for para in root.iter():
                if para.tag.endswith("}p"):
                    texts = [t.text for t in para.iter() if t.tag.endswith("}t") and t.text]
                    if texts:
                        paras.append("".join(texts))
            return "\n\n".join(paras).strip()
        except Exception:
            pass
    return ""


def scan_phase3_folder_summary(folder_path: str) -> Dict[str, Any]:
    """Count visual assets / PNG slides / Visual_Map.json inside an uploaded/linked ChatGPT Phase 3 folder."""
    fp = Path(folder_path)
    if not fp.is_dir():
        return {"exists": False, "asset_count": 0, "has_visual_map": False}
    img_exts = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov"}
    assets = [
        x for x in fp.rglob("*")
        if x.is_file() and x.suffix.lower() in img_exts and not x.name.startswith(".") and "contact_sheet" not in x.name.lower()
    ]
    has_vmap = (fp / "Visual_Map.json").is_file() or any(fp.glob("*Visual_Map*.json"))
    found_script = find_script_in_phase3_folder(folder_path)
    return {
        "exists": True,
        "folder_name": fp.name,
        "asset_count": len(assets),
        "has_visual_map": has_vmap,
        "script_pdf_path": found_script.get("pdf_path", ""),
        "script_doc_path": found_script.get("doc_path", ""),
    }


def find_script_in_phase3_folder(folder_path: str) -> Dict[str, str]:
    """Discover a Script PDF or Script text/doc (.txt/.md/.docx) inside a Phase 3 or Production folder.

    Returns {"pdf_path": "...", "doc_path": "..."} — either or both may be populated.
    Ignores non-script artifacts like Visual_Map.json, CONTACT_SHEET, YouTube_Description, Sources, README.
    """
    fp = Path(folder_path or "")
    if not folder_path or not fp.is_dir():
        return {"pdf_path": "", "doc_path": ""}

    ignore_tokens = (
        "contact_sheet", "visual_map", "youtube_description", "desc_intro",
        "source_notes", "sources", "readme", "manifest", "packaging", "prompt",
        "thumbnail", "briefing", "market_brief", "checklist",
    )
    script_tokens = (
        "script", "recording", "teleprompter", "approved", "spoken",
        "phase2", "phase_2", "phase 2", "narration", "read_aloud", "screen2", "screen_2",
    )

    pdf_candidates: List[tuple[int, str]] = []
    doc_candidates: List[tuple[int, str]] = []

    try:
        all_files = list(fp.rglob("*"))
    except Exception:
        return {"pdf_path": "", "doc_path": ""}

    for f in all_files:
        if not f.is_file():
            continue
        if f.name.startswith(".") or "__MACOSX" in f.parts:
            continue
        ext = f.suffix.lower()
        if ext not in (".pdf", ".txt", ".md", ".docx"):
            continue
        rel_low = str(f.relative_to(fp)).lower()
        name_low = f.name.lower()
        if any(tok in name_low for tok in ignore_tokens):
            continue

        score = 0
        if any(tok in name_low for tok in script_tokens):
            score += 50
        if "02_script" in rel_low or "/script" in rel_low or rel_low.startswith("script"):
            score += 40
        if "approved" in name_low or "final" in name_low:
            score += 15
        if ext == ".pdf":
            # Prefer script-named PDFs; still allow a single general PDF if not a contact sheet/slide deck
            if "slide" in name_low or "deck" in name_low:
                score -= 20
            pdf_candidates.append((score, str(f)))
        else:
            # Prefer larger text/md/docx docs when script keywords aren't explicit
            try:
                sz = f.stat().st_size
            except OSError:
                sz = 0
            if sz >= 800:
                score += 10
            elif sz < 120:
                score -= 30
            doc_candidates.append((score, str(f)))

    pdf_candidates.sort(key=lambda x: (-x[0], x[1]))
    doc_candidates.sort(key=lambda x: (-x[0], x[1]))

    best_pdf = pdf_candidates[0][1] if (pdf_candidates and pdf_candidates[0][0] >= 0) else ""
    best_doc = doc_candidates[0][1] if (doc_candidates and doc_candidates[0][0] > 0) else ""
    return {"pdf_path": best_pdf, "doc_path": best_doc}
