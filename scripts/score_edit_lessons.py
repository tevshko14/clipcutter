"""Would his own corrections make the AI cut closer to how he edits? Re-cuts finished videos both ways and compares.

    ~/.clipcutter/venv/bin/python scripts/score_edit_lessons.py            what it would do, no AI
    ~/.clipcutter/venv/bin/python scripts/score_edit_lessons.py --go 6     run it on 6 videos (2 AI calls each, on his key)

Each video is cut with the examples from every OTHER video, never its own. Only reads the app's data; writes nothing.
"""
import copy
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cc_db  # noqa: E402
import cc_edit_lessons as el  # noqa: E402
import cc_llm_editor as llm  # noqa: E402
import cc_resolve_read as rr  # noqa: E402
import cc_roughcut as rc  # noqa: E402
from cc_config import load_config  # noqa: E402

CENTS_A_CALL = 1.5


def before_ai(job: dict, plan: dict) -> list[dict]:
    """The lines as they were when the AI first saw them: the built-in pass, run again on the saved words."""
    import numpy as np
    cache = Path(job["wav_path"] or "/none").parent / "energy.npz"
    by: dict[int, list[dict]] = {}
    for u in plan["units"]:
        by.setdefault(int(u.get("chunk_id", u["uid"])), []).append(u)
    chunks = [{"id": k, "start": v[0]["start"], "end": v[-1]["end"], "words": [w for u in v for w in u.get("words") or []],
               "text": " ".join(u["text"] for u in v)} for k, v in sorted(by.items())]
    long = float(json.loads(job["video_info_json"] or "{}").get("duration") or chunks[-1]["end"])
    if Path(job["wav_path"] or "/none").exists():
        audio = rc.load_audio_and_energy(job["wav_path"])
    else:
        db = np.load(cache)["db"] if cache.exists() else np.full(int(long * 100) + 1, -20.0)
        audio = {"duration": long, "db": db, "thresh_db": float(plan.get("energy_thresh_db", -40)),
                 "noise_floor_db": float(plan.get("noise_floor_db", -55)), "speech_level_db": float(plan.get("speech_level_db", -20))}
    return rc.analyze_roughcut(chunks, audio, script_text=job["script_text"] or "")["units"]


def score(units: list[dict], tl: dict, fps: float) -> dict[str, int]:
    r = el.compare(units, fps, [], tl)
    return {"put back": r["lines"]["back"], "taken out": r["lines"]["gone"]}


def main() -> None:
    go = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == "--go" else 0
    cfg = load_config()
    provider = (cfg.get("llm_editor_provider") or "off").lower()
    conn = sqlite3.connect(f"file:{cc_db.DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    learned = [dict(r) for r in conn.execute("SELECT * FROM edit_lessons ORDER BY plan_at DESC")]
    learned = [r for r in learned if json.loads(r["result_json"]).get("ai")]
    print(f"{len(learned)} finished videos were cut by AI. Provider now: {provider}.")
    if not go:
        text = el.examples(force=True)
        print(f"The examples add about {len(text) // 4} tokens to each cut.\n\n{text}\n\n6 videos would be 12 AI calls, about {12 * CENTS_A_CALL:.0f} cents.")
        return
    total = {"without": [0, 0], "with": [0, 0]}
    for r in learned[:go]:
        job = dict(conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (r["job_id"],)).fetchone())
        plan, fps = json.loads(job["analysis_json"]), float(json.loads(job["timeline_json"])["fps"])
        tl = rr.finished_timeline(rr.timelines(Path(r["path"])), Path(job["video_filename"]).stem)
        start = before_ai(job, plan)
        for arm, text in (("without", ""), ("with", el.examples(skip_jobs=[r["job_id"]], force=True))):
            units, engine = llm.refine_cuts_with_llm(copy.deepcopy(start), provider=provider, api_key=cfg.get("llm_editor_api_key") or "",
                                                     model=cfg.get("llm_editor_model") or "", script_text=job["script_text"] or "", lessons=text)
            if engine.startswith("heuristic"):
                sys.exit(f"The AI didn't answer for {r['project']} ({engine}). Stopped.")
            el.keep_sentence_starts(units)
            s = score(units, tl, fps)
            total[arm][0] += s["put back"]
            total[arm][1] += s["taken out"]
            print(f"{r['project'][:22]:22} {arm:8} {s}")
    print("Lines he would have had to fix by hand (lower is better):", {k: sum(v) for k, v in total.items()}, total)


if __name__ == "__main__":
    main()
