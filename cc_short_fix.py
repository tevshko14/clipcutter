"""Small fixes Tevis makes to one Short: add what he says next, or correct a graphic in his own words.

It also puts right two things ClipCutter got wrong by itself: doubled caption words, and number cards with no number.
"""
from __future__ import annotations

import base64
import copy
import io
import json
import re
from typing import Any, Optional

import cc_factlock as factlock
import cc_shorts as sh
from cc_db import with_db
from cc_log import log

# ---------- Captions ----------

SAME_WORD_SEC = 0.08


def _plain(word: Any) -> str:
    return re.sub(r"[^\w]+", "", str(word or "")).lower()


def _doubled(words: list[dict], i: int) -> bool:
    return i > 0 and bool(_plain(words[i].get("word"))) and _plain(words[i].get("word")) == _plain(words[i - 1].get("word"))


def keep_caption_edits(fresh: list[dict], before: list[dict], shift: float = 0.0) -> list[dict]:
    """Put his caption corrections back on freshly cut words.

    Each old word goes to one new word, the nearest in time. A word that only repeats the one before it was
    never his correction, so what he really said stays."""
    pairs = []
    for i, f in enumerate(fresh):
        for j, b in enumerate(before):
            apart = abs(float(f["start"]) - float(b.get("start") or 0) + shift)
            if apart <= SAME_WORD_SEC and str(b.get("word") or "").strip():
                pairs.append((apart, i, j))
    done, used = set(), set()
    for _, i, j in sorted(pairs):
        if i in done or j in used:
            continue
        done.add(i)
        used.add(j)
        if not _doubled(before, j) or _plain(before[j]["word"]) == _plain(fresh[i]["word"]):
            fresh[i]["word"] = before[j]["word"]
    return fresh


def undouble(words: list[dict], said: list[dict]) -> list[dict]:
    """Captions with every "a a" put back to what he said ("a few"). Real repeats and his own corrections stay."""
    out = [dict(w) for w in words]
    for i in range(len(out)):
        if _doubled(words, i):
            near = min(said, key=lambda s: abs(float(s["start"]) - float(words[i]["start"])), default=None)
            if near and abs(float(near["start"]) - float(words[i]["start"])) <= 0.03 and _plain(near["word"]) != _plain(words[i]["word"]):
                out[i]["word"] = near["word"]
    return out


# ---------- What he says next ----------

PAUSE_SEC = 0.9   # his own pauses shorter than this stay in
RING_SEC = 0.28   # how long the last word may ring out
LINES = 4


def _cut_starts(job: dict) -> list[float]:
    """When each word he cut from the rough cut starts, so an ending never runs into one."""
    if job.get("source_kind") != "roughcut":
        return []
    with with_db() as conn:
        row = conn.execute("SELECT analysis_json FROM roughcut_jobs WHERE id = ?", (job.get("source_id"),)).fetchone()
    try:
        units = json.loads(row["analysis_json"] or "{}").get("units") or [] if row else []
    except (TypeError, ValueError, AttributeError):
        return []
    gone = [u for u in units if isinstance(u, dict) and not u.get("keep")]
    return sorted(float(w.get("start") or 0) for u in gone for w in (u.get("words") or [u]))


def _after(job: dict) -> list[dict]:
    """The words after the Short's end that are still in the recording. `jump` marks one with a cut or long pause before it."""
    import cc_shorts_director as director

    segments = (job.get("spec") or {}).get("segments") or []
    if not segments:
        return []
    end = float(segments[-1]["end"])
    words, kept = director._load_source_words_and_kept_spans(job)

    def middle(w: dict) -> float:
        return (float(w["start"]) + float(w["end"])) / 2

    if kept:
        words = [w for w in words if any(a - 0.05 <= middle(w) <= b + 0.05 for a, b in kept)]
    cut = _cut_starts(job)
    out: list[dict] = []
    last = end
    for w in sorted((w for w in words if middle(w) > end), key=lambda w: float(w["start"])):
        start = float(w["start"])
        gone = next((c for c in cut if last - 0.02 <= c < start - 0.02), None)
        if out:
            out[-1]["room"] = (start if gone is None else gone) - float(out[-1]["end"])
        out.append({"word": str(w["word"]).strip(), "start": start, "end": float(w["end"]), "room": RING_SEC * 2,
                    "jump": gone is not None or start - last > PAUSE_SEC})
        last = float(w["end"])
    later = [c for c in cut if c >= last - 0.02]
    if out and later:
        out[-1]["room"] = min(later) - last
    return out


def next_lines(job: dict) -> list[dict]:
    """The next sentences he says: {"text", "through", "seconds"}. Adding one adds the ones before it too."""
    lines: list[dict] = []
    text: list[str] = []
    seconds, words = 0.0, _after(job)
    last = float(job["spec"]["segments"][-1]["end"]) if words else 0.0
    for i, w in enumerate(words):
        text.append(w["word"])
        seconds += w["end"] - (w["start"] if w["jump"] else last)
        last = w["end"]
        if i + 1 == len(words) or words[i + 1]["jump"] or len(text) >= 40 or re.search(r"[.?!][\"'”’]?$", w["word"]):
            lines.append({"text": " ".join(text), "through": round(w["end"], 3), "seconds": round(max(0.1, seconds), 1)})
            text = []
            if len(lines) == LINES:
                break
    return lines


def extend_through(job: dict, segments: list[dict], through: float) -> list[dict]:
    """The Short's pieces with everything he says up to `through` added. His cut takes in between stay out."""
    out = [dict(s) for s in segments]
    for w in _after(job):
        if w["end"] > through + 0.01:
            break
        end = round(w["end"] + max(0.0, min(RING_SEC, w["room"] / 2)), 3)
        if w["jump"]:
            out.append({"start": round(max(w["start"] - 0.06, float(out[-1]["end"])), 3), "end": end, "role": "story"})
        else:
            out[-1]["end"] = max(end, float(out[-1]["end"]))
    return out


# ---------- Number cards with no number ----------

def _is_filler(beat: dict) -> bool:
    """A 0, a bare 1 or a round 100%: what the planner writes when he said no number."""
    p = beat.get("props") or {}
    if beat.get("template") != "short_stat_punch" or beat.get("user_edited") or factlock.exempt(beat):
        return False
    try:
        n = float(str(p.get("statNumber")).replace(",", ""))
    except ValueError:
        return False
    unit, sign = str(p.get("suffix") or "").strip().lower(), str(p.get("prefix") or "").strip()
    if re.fullmatch(r"[a-z]{3,}", unit):  # "0 Hikes" is a point of its own
        return False
    return n == 0 or (n == 1 and unit in ("", "x") and not sign) or (n == 100 and unit == "%")


def without_number(beat: dict) -> Optional[dict]:
    """The same card with its words as the big line. None when it has no words of its own."""
    was = beat.get("props") or {}
    p = {k: v for k, v in was.items() if k not in ("statNumber", "prefix", "suffix", "decimals", "statUnit", "sublabel", "value")}
    point = next((s for s in (str(was.get(k) or "").strip() for k in ("statUnit", "sublabel")) if s), "")
    point = point or str(p.pop("headline", "") or "").strip()
    return {**p, "statement": point} if point else None


def drop_fillers(beats: list[dict], spec: dict, words: list[dict]) -> int:
    """Turn number cards into plain statements when he said no such number around that moment."""
    evidence, approvals, changed = factlock.short_evidence(spec, words), spec.get("fact_approvals") or {}, 0
    for b in beats:
        if not isinstance(b, dict) or str(b.get("kind") or "motion").lower() != "motion" or not _is_filler(b):
            continue
        claims = factlock.check_cue(b, evidence, approvals)["claims"]
        props = without_number(b)
        if props and any(c["field"] == "statNumber" and c["verdict"] in factlock.HELD for c in claims):
            b.setdefault("cleaned_from", b.get("props"))
            b["props"] = props
            changed += 1
    return changed


def before_render(job: dict, spec: dict) -> dict:
    """The Short's plan with doubled captions and made-up number cards put right."""
    import cc_shorts_director as director

    out = {**spec}
    words = spec.get("words") or []
    if any(_doubled(words, i) for i in range(len(words))) and spec.get("segments"):
        try:
            source, _ = director._load_source_words_and_kept_spans({**job, "spec": spec})
            out["words"] = undouble(words, sh.remap_words_for_segments(source, spec["segments"]))
        except Exception as e:
            log.warning("Couldn't compare the captions with the recording: %s", e)
    beats = copy.deepcopy(spec.get("beats") or [])
    if drop_fillers(beats, {**out, "source_text": sh.short_sources(job)}, sh.short_words(out, job["id"])):
        out["beats"] = beats
    return out


# ---------- "What's wrong with it?" ----------

def _prompt(job: dict, beat: dict, note: str, near: str) -> str:
    import cc_shorts_director as director

    spec = job["spec"]
    everything = " ".join(str(w.get("word") or "") for w in sh.short_words(spec, job["id"]))
    card = {"template": beat.get("template"), "props": beat.get("props") or {}}
    return f"""You correct ONE graphic in a finance Short. Tevis watched it and says what is wrong. Do exactly what the note asks and change nothing else.

THE SHORT: {job.get('title') or ''} ({job.get('ticker') or 'no ticker'})
THE GRAPHIC NOW: {json.dumps(card, ensure_ascii=False)}
WHAT HE SAYS WHILE IT IS ON SCREEN: "{near}"
EVERYTHING HE SAYS IN THE SHORT: "{everything}"

HIS NOTE: "{note}"

Designs you can use, with their exact props:
{director.CARD_DESIGNS}

Rules:
- His note wins over everything else. If it gives exact words or numbers, use them as written.
- Keep the design unless the note, or the lack of a number, calls for another one.
- Use only numbers, names and quotes that he says above or writes in the note. Never fill in 0, 1 or 100%.
- With no number to show, use `short_stat_punch` with `statement` and leave `statNumber` out.
- Headlines 5 words or fewer. Plain, sharp finance language. No hype.

Reply with JSON only: {{"beats": [{{"template": "...", "props": {{...}}}}]}}"""


def pictures(spec: dict, short_id: str, **beats: dict) -> dict[str, str]:
    """A small picture of each graphic as it will look. One that can't be drawn is left out."""
    from PIL import Image

    import cc_short_video as sv

    out: dict[str, str] = {}
    try:
        layout = str(spec.get("layout") or "presenter_cutout")
        line = int(spec.get("caption_y") or sv._default_caption_y_for_layout(layout))
        floor = sv.caption_places(layout, line, None, None, sv.bust_height(spec, line, None))["floor"]
        jobs = [
            {"id": name, "template": str(b.get("template") or ""), "duration_sec": 5.0, "canvas_width": sv.SHORT_W, "canvas_height": sv.SHORT_H,
             "props": {"presenterSafe": True, **(b.get("props") or {}), "floorY": floor}}
            for name, b in beats.items() if not b.get("price_missing") and not sv.nothing_to_show(b)
        ]
        for name, path in sv.render_short_remotion_stills(jobs, sh.SHORTS_CACHE_DIR / short_id / "fix_stills").items():
            card = sv._still_on_backdrop(Image.open(path).convert("RGBA"), 12.0).convert("RGB")
            buf = io.BytesIO()
            card.crop((0, 90, 1080, 1090)).resize((540, 500), Image.Resampling.LANCZOS).save(buf, "JPEG", quality=86)
            out[name] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception as e:
        log.warning("Couldn't draw the graphic: %s", e)
    return out


def suggest(short_id: str, beat_id: str, note: str) -> dict:
    """A corrected version of one graphic from what he typed. Nothing is saved until he uses it."""
    import cc_short_video as sv
    import cc_shorts_director as director

    note = re.sub(r"\s+", " ", str(note or "")).strip()[:600]
    if not note:
        raise ValueError("Type what's wrong with it first.")
    job = sh.get_short_job(short_id)
    if not job:
        raise FileNotFoundError("This Short no longer exists.")
    spec = {**job["spec"], "source_text": sh.short_sources(job)}
    words = sh.short_words(spec, short_id)
    beat = next((b for i, b in enumerate(spec.get("beats") or []) if isinstance(b, dict) and str(b.get("id") or f"b{i + 1}") == beat_id), None)
    if not beat or str(beat.get("kind") or "motion").lower() != "motion":
        raise FileNotFoundError("This graphic is no longer in the Short.")
    start, end = float(beat.get("start") or 0), float(beat.get("end") or 0)
    near = " ".join(str(w.get("word") or "") for w in words if start - 2 <= float(w.get("start") or 0) <= end + 1)

    data, _ = director._call_director_llm(_prompt(job, beat, note, near))
    new = next((b for b in (data or {}).get("beats") or [] if isinstance(b, dict)), None)
    if not new:
        raise RuntimeError("The AI didn't answer. Try again, or change the words yourself.")
    template, props = str(new.get("template") or beat.get("template")), new.get("props")
    if template not in sv.CLEAN_SHORT_TEMPLATES or template in sv.OVERLAY_SHORT_TEMPLATES or not isinstance(props, dict):
        raise RuntimeError("The AI sent back a graphic ClipCutter can't draw. Try saying it another way.")
    if (beat.get("props") or {}).get("ticker"):
        props.setdefault("ticker", beat["props"]["ticker"])
    fixed, old = sv.load_beat_prices([{"kind": "motion", "start": start, "end": end, "template": template, "props": dict(props)}, beat])
    if fixed.get("price_missing"):
        raise RuntimeError("No price history was found for that chart. Try another graphic.")
    if sv.nothing_to_show(fixed):
        raise RuntimeError("The AI sent back an empty graphic. Try saying it another way.")

    # Only a heads up: a number he typed in the note is his, and using the new version confirms the rest.
    check = factlock.check_cue({"template": template, "start": start, "end": end, "props": props}, factlock.short_evidence(spec, words),
                               spec.get("fact_approvals") or {}, whole_video=True)
    unsaid = [c["shown"] for c in check["claims"] if c["verdict"] in factlock.HELD and _plain(c["found"] or c["shown"]) not in _plain(note)]
    return {"template": template, "props": props, "unsaid": unsaid, "pictures": pictures(spec, short_id, before=old, after=fixed)}
