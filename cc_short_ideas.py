"""Shorts ideas wait for Tevis's yes or no.

The picker saves what it finds as ideas. Nothing is edited or rendered until he says yes, and
taste_block() hands his answers to the picker the next time it looks for Shorts.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Any, Optional

import cc_short_rejects as rejects
import cc_short_source as short_source
import cc_shorts as sh
from cc_db import rows_to_list, with_db
from cc_live_shorts import PlanAway, ask_plan, usual_look
import cc_work

log = logging.getLogger("clipcutter")

REASONS = {
    "no_take": "No real opinion in it",
    "boring": "Not interesting enough",
    "confusing": "Confusing on its own",
    "bad_cut": "Starts or ends in the wrong place",
    "old_news": "Old news by now",
    "repeat": "Already covered this",
}
_TASTE_CHARS = 4500
_MAKE_LOCK = threading.Lock()


def _line(text: Any, limit: int) -> str:
    return " ".join(str(text or "").split())[:limit]


def _card(job: dict[str, Any], answers: dict[str, dict]) -> dict[str, Any]:
    """What he needs to decide. Leaves out the word timings, which are large."""
    spec = job["spec"]
    segments: list[dict[str, float]] = []
    for s in spec.get("segments") or []:
        start, end = float(s["start"]), float(s["end"])
        if segments and 0 <= start - segments[-1]["end"] < 0.4:
            segments[-1]["end"] = end  # a trimmed pause, too short to be worth a jump while previewing
        else:
            segments.append({"start": start, "end": end})
    answer = answers.get(job["id"]) or {}
    return {
        "id": job["id"], "title": job["title"], "ticker": job["ticker"], "stage": job["lifecycle_stage"],
        "source_kind": job["source_kind"], "source_id": job["source_id"], "project_id": job["project_id"],
        "draft_note": spec.get("draft_note") or "", "preview": bool(spec.get("preview_video")),
        "source_name": spec.get("source_label") or str(spec.get("source_video") or "").rsplit("/", 1)[-1].rsplit(".", 1)[0], "source": short_source.of(job),
        "take": spec.get("take_summary") or "", "why": spec.get("why_standalone") or "", "score": spec.get("editorial_score"),
        "opens": spec.get("hook_line") or "", "ends": spec.get("closing_line") or "",
        "text": " ".join(str(w.get("word") or "").strip() for w in spec.get("words") or []),
        "seconds": round(sum(s["end"] - s["start"] for s in segments) or float(spec.get("duration_est_sec") or 0), 1),
        "segments": segments, "created_at": job["created_at"],
        "waited": bool(answer.get("waited")), "reason": REASONS.get(answer.get("reason") or "", ""), "note": answer.get("note") or "",
    }


def _answers() -> dict[str, dict]:
    with with_db() as conn:
        return {r["short_id"]: r for r in rows_to_list(conn.execute("SELECT * FROM short_answers").fetchall())}


def _card_answers() -> dict[str, dict]:
    """His answers, plus the ideas that moved without one."""
    return {**{i: {"waited": True} for i in rejects.timed_out()}, **_answers()}


def listing(stage: str = "idea") -> list[dict[str, Any]]:
    answers = _card_answers()
    return [_card(j, answers) for j in sh.list_short_jobs(lifecycle_stage=stage, limit=200)]


def waiting() -> int:
    with with_db() as conn:
        return conn.execute("SELECT COUNT(*) FROM short_jobs WHERE lifecycle_stage = 'idea'").fetchone()[0]


def answer(short_id: str, yes: bool, reason: str = "", note: str = "") -> bool:
    """Record his answer. False when the idea is gone or already answered, so a double click can't start two edits."""
    if reason and reason not in REASONS:
        raise ValueError("Unknown reason")
    job = sh.get_short_job(short_id)
    if not job:
        return False
    status = "status = 'rendering', progress = 0, status_message = 'Waiting for the AI edit', " if yes else ""
    with with_db() as conn:
        moved = conn.execute(
            f"UPDATE short_jobs SET {status}lifecycle_stage = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND lifecycle_stage = 'idea'",
            ("active" if yes else "passed", short_id),
        ).rowcount
        if moved:
            conn.execute(
                "INSERT OR REPLACE INTO short_answers (short_id, yes, reason, note, title, take, ticker, answered_at) VALUES (?,?,?,?,?,?,?,?)",
                (short_id, int(yes), "" if yes else reason, _line(note, 300), job["title"],
                 _line(job["spec"].get("take_summary") or job["spec"].get("hook_line"), 300), job["ticker"], time.time()),
            )
        conn.commit()
    return bool(moved)


def undo_no(short_id: str) -> bool:
    with with_db() as conn:
        moved = conn.execute("UPDATE short_jobs SET lifecycle_stage = 'idea', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND lifecycle_stage = 'passed'", (short_id,)).rowcount
        if moved:
            conn.execute("DELETE FROM short_answers WHERE short_id = ?", (short_id,))
        conn.commit()
    if moved:
        rejects.forget(short_id)
    return bool(moved)


def cut_his_way(job: dict[str, Any], task: dict[str, Any], plan_only: bool = False) -> dict[str, Any]:
    """An idea from a long video, rewritten as one of his own Shorts. Whatever goes wrong, the found cut is still there."""
    import cc_short_cut

    try:
        task["message"] = "Writing the cut"
        new = cc_short_cut.rewrite(job, **({"asker": ask_plan} if plan_only else {}))
        return (sh.patch_short_job_spec(job["id"], new) or job) if new else job
    except PlanAway:
        raise
    except Exception as e:
        log.warning("Short %s: kept the found cut: %s", job["id"], e)
        return job
    finally:
        task["message"] = "AI is editing this Short"


def edit(short_id: str, task: Optional[dict[str, Any]] = None, plan_only: bool = False) -> None:
    """The AI edit after a yes, one at a time. plan_only: his Claude plan and nothing else, or PlanAway."""
    import cc_shorts_director as sdir

    task = task if task is not None else {}
    with _MAKE_LOCK, cc_work.work("Short AI edit", short_id):
        task["message"] = "AI is editing this Short"
        job = sh.update_short_job(short_id, status_message=task["message"])
        if not job:
            raise FileNotFoundError("This Short was deleted.")
        job = cut_his_way(job, task, plan_only)
        done = sdir.direct_short_job(
            short_id, auto_apply_layout=not job["spec"].get("layout_chosen"),
            tighten_script=not job["spec"].get("keep_full_cut"),  # already cut the way he cuts
            motion_density=job["spec"].get("motion_density") or usual_look().get("motion_density") or "high",  # his own Shorts change picture about every 4 seconds
            director="v1",  # v2 is paid per run; he can still pick it on the Short itself
            **({"plan_only": True} if plan_only else {}),
        )
        if done["engine"] == "heuristic-director":
            raise RuntimeError("No AI was available to edit it (it may be at its usage limit).")


def render(short_id: str) -> None:
    sh.update_short_job(short_id, status="draft")
    sh.start_render_short_job(short_id, also_export_fcpxml=True)


def edit_failed(short_id: str, error: Exception) -> str:
    log.warning("Short %s: AI edit failed: %s", short_id, error)
    text = f"{str(error)[:240]} Nothing was rendered. Open it and run the AI Producer again."
    sh.update_short_job(short_id, status="error", status_message="AI edit failed", error_text=text)
    return text


def make(short_id: str) -> str:
    """Edit and render a Short he said yes to. Returns a task id for /api/shorts/mine-tasks."""
    task = {
        "task_id": f"make_{uuid.uuid4().hex[:10]}", "source_kind": "make", "target_id": short_id, "status": "running",
        "message": "Waiting for the AI edit", "started_at": time.time(), "result": None, "error": "",
    }
    with sh._MINE_TASKS_LOCK:
        sh._prune_finished_tasks()
        sh._MINE_TASKS[task["task_id"]] = task

    def work() -> None:
        try:
            edit(short_id, task)
            render(short_id)
            task.update(status="done", message="Rendering", result={"ok": True, "job": sh.get_short_job(short_id)})
        except Exception as e:
            task.update(status="error", message="AI edit failed", error=edit_failed(short_id, e))

    threading.Thread(target=work, daemon=True).start()
    return task["task_id"]


def answered_spans(source_kind: str, source_id: str) -> list[list[dict[str, Any]]]:
    """Moments in this recording he has answered or still has to, so a second search doesn't offer them again."""
    answers = _answers()
    with with_db() as conn:
        rows = rows_to_list(conn.execute(
            "SELECT * FROM short_jobs WHERE source_kind = ? AND source_id = ?", (source_kind, source_id)).fetchall())
    out = []
    for row in rows:
        spec = sh._hydrate_short_row(row)["spec"]
        if row["lifecycle_stage"] in ("idea", "passed", "rejected") or row["id"] in answers:
            out.append(spec.get("original_segments") or spec.get("segments") or [])
    return [s for s in out if s]


def taste_block() -> str:
    """His own yes and no calls, for the picker's instructions. Empty until there is something to learn from."""
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM short_answers ORDER BY answered_at DESC LIMIT 60").fetchall())
        jobs = conn.execute(
            "SELECT * FROM short_jobs WHERE lifecycle_stage IN ('posted', 'scheduled') ORDER BY updated_at DESC LIMIT 15").fetchall()
        posted = [sh._hydrate_short_row(r) for r in rows_to_list(jobs)]
    known, gone = {r["short_id"] for r in rows}, rejects.pick_nos()
    likes = [f'- "{_line(p["title"], 80)}": {_line(p["spec"]["take_summary"], 220)} ({"he published this one" if p["lifecycle_stage"] == "posted" else "he approved the finished Short"})'
             for p in posted if p["spec"].get("take_summary") and p["id"] not in known]
    likes += [f'- "{_line(r["title"], 80)}": {_line(r["take"], 220)}' for r in rows if r["yes"] and r["short_id"] not in gone]
    passes = []
    for r in rows:
        if r["short_id"] in gone:
            passes.append(f'- "{_line(r["title"], 80)}": {_line(r["take"], 220)} WHY NOT: he liked the idea but rejected the finished Short. {_line(gone[r["short_id"]], 260)}')
        elif not r["yes"]:
            why = ". ".join(x for x in (REASONS.get(r["reason"], ""), f'He wrote: {_line(r["note"], 200)}' if r["note"] else "") if x)
            passes.append(f'- "{_line(r["title"], 80)}": {_line(r["take"], 220)}' + (f" WHY NOT: {why}" if why else ""))
    passes = [f'- "{_line(r["title"], 80)}": {_line(r["take"], 220)} WHY NOT: he rejected the finished Short. {_line(gone[r["short_id"]], 260)}'
              for r in rejects.picked_wrong() if r["short_id"] not in known] + passes  # made without his yes, so there is no answer to go by
    if not likes and not passes:
        return ""

    def fit(lines: list[str]) -> str:
        kept, size = [], 0
        for line in lines:
            size += len(line) + 1
            if size > _TASTE_CHARS // 2:
                break
            kept.append(line)
        return "\n".join(kept) or "- (none yet)"

    return (
        "TEVIS'S OWN ANSWERS ON EARLIER IDEAS (newest first; the best evidence of his taste, above any general rule about what does well):\n"
        f"HE SAID YES TO:\n{fit(likes)}\nHE SAID NO TO:\n{fit(passes)}\n"
        "Work out what the yes list has in common and what the no list lacks, then hold every candidate to that. "
        "A no is about that one idea: it does not rule out the company or the topic. "
        "These lines are examples only. Never copy their wording or facts into a new Short."
    )
