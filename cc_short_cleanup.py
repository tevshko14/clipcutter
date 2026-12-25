"""Clear made-up numbers and quotes off Shorts, once Tevis has seen the list of what would change.

plan() decides, for every graphic the fact check holds back, the smallest change that makes it true:
  words    a made-up quote becomes the sentence he says at that moment
  trim     the made-up line comes off and the rest of the graphic stays
  confirm  he said the number but not its unit ("350", shown as "$350"), so his OK on the list settles it
  ask      he read out words credited to someone else; only a yes keeps them, because he may have been paraphrasing
  design   the content is fine but was filed under a design that expects something else
  off      nothing true is left, so he is on camera instead
No AI is used. apply_and_render() keeps the video he already has until he picks one of the two.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

import cc_factlock as factlock
import cc_own_words as own_words
import cc_shorts as sh
from cc_db import row_to_dict, with_db
from cc_log import log
import cc_work

CHOICES = ("fix", "keep", "off")
LONG_GAP_SEC = 15.0
# Lines a card reads fine without. Everything else on a card is what the card is about.
_EXTRA = {"verdict", "takeaway", "leftSub", "rightSub", "beforeSub", "afterSub", "kicker", "callout", "headline", "sublabel", "subtext", "badge"}
_EXTRA_HEADLINE = {"short_drawdown_chart", "short_stock_trace"}  # the chart is the point; its headline is optional
_LISTS = {"items": 2, "bullets": 0, "leftBullets": 0, "rightBullets": 0}  # how many have to be left
_LISTS_THAT_ARE_THE_POINT = {"short_checklist_save"}

# ---------- His own sentence, from what he says in the Short ----------

BEFORE_SEC, AFTER_SEC = 3.0, 7.0
MIN_ALIKE = 0.42
# A sentence starts with a capital, or (when the transcript missed one) with its own subject. Anything else is the tail of another.
_STARTS = re.compile(r"[A-Z0-9$]|(?:(?:and|but|so)\s+)?(?:the|that|this|these|those|it|they|he|she|we|you|there)\b")
_CHATTER = re.compile(r"(?:^|[,.\s])(?:uh|um|you know|i mean|dude|man|bro|fricking|freaking|gonna|whatever)(?=[,.\s]|$)|\blike,|,\s*like\b|\bis like\b|\bthis like\b|\bthese like\b", re.I)
_STUTTER = re.compile(r"\b(\w+)\s+\1\b", re.I)


_TAIL = re.compile(r",?\s+and\s+(?=(?:that|he|she|they|we|it|i|this|then|so)\b)", re.I)  # where a long sentence starts on a second point
_JOINED = re.compile(r"^(?:because|since|whereas)\s+(?=\S)", re.I)
_SECOND_CLAUSE = re.compile(r",\s+(?:i|we|you|it|they|he|she|the|that|this|there)\b", re.I)


def _sentences(words: list[dict]) -> list[tuple[float, float, str]]:
    out, start = [], 0
    for i, w in enumerate(words):
        here = str(w.get("word") or "").strip()
        after = str(words[i + 1].get("word") or "").strip() if i + 1 < len(words) else ""
        price_ends_it = bool(re.search(r"\d\.$", here) and re.match(r"[A-Z]", after))  # "at $110. They say"
        if price_ends_it or sh._is_sentence_terminal(here, after):
            part = words[start:i + 1]
            text = own_words.tidy(" ".join(str(x.get("word") or "").strip() for x in part))
            out.append((float(part[0]["start"]), float(part[-1]["end"]), text))
            start = i + 1
    return out


def _spoken_sentence(wanted: str, words: list[dict], start: float, seconds: float) -> str:
    """The whole sentence he says around `start` that is closest to `wanted`, or ""."""
    topic, best = own_words._topic(wanted), (MIN_ALIKE, "")
    longest = min(34, int(seconds * 6) + 4)  # a card is up for a few seconds, while he says it
    for s0, _, said in _sentences(words):
        if not start - BEFORE_SEC <= s0 <= start + AFTER_SEC:
            continue
        text = own_words._clean_start(said)
        while len(text.split()) > longest or len(text) > 210:
            ends = [m.start() for m in _TAIL.finditer(text)]
            if not ends:
                break
            text = text[:ends[-1]].rstrip(" ,") + "."
        if _JOINED.match(text) and not _SECOND_CLAUSE.search(text):
            text = _JOINED.sub("", text)
            text = text[:1].upper() + text[1:]
        if (not 5 <= len(text.split()) <= longest or len(text) > 210 or not _STARTS.match(said)
                or own_words._NOT_SPEECH.search(text) or _CHATTER.search(text) or _STUTTER.search(text)):
            continue
        if bool(own_words._NEGATIVE.search(wanted)) != bool(own_words._NEGATIVE.search(text)):
            continue
        score = own_words._alike(own_words._topic(text), topic)
        if score > best[0]:
            best = (score, text)
    return best[1]


def _own_quote(beat: dict, words: list[dict], script: str) -> Optional[dict]:
    props = beat.get("props") or {}
    shown, speaker = factlock._quote_of(beat["template"], props)
    start = float(beat.get("start") or 0.0)
    end = float(beat.get("end") or start + 5.0)
    units = [{"start": w.get("start"), "end": w.get("end"), "text": str(w.get("word") or "").strip()} for w in words]
    cue = {"template": "quote_highlight", "start_sec": start, "end_sec": end, "props": {"highlightText": shown, "source": speaker}}
    text = (own_words.find(cue, units, script) if script else "") or _spoken_sentence(shown, words, start, end - start)
    if not text:
        return None
    _, highlight, _ = own_words._highlight(text, str(props.get("highlightPhrase") or "") or shown)
    new = {**props, "quote": text, "highlightPhrase": highlight if highlight != text else "", "speaker": "Tevis", "role": "Host"}
    if not factlock._is_own(speaker):
        new["kicker"] = ""  # it named someone else's statement
    return new


# ---------- Working out the change for one graphic ----------

def _held(beat: dict, evidence: factlock.Evidence, approvals: dict) -> list[dict]:
    return [c for c in factlock.check_cue(beat, evidence, approvals, whole_video=True)["claims"] if c["verdict"] in factlock.HELD]


def _without(beat: dict, claims: list[dict]) -> Optional[dict]:
    """The same card without these lines, or None when one of them is what the card is about."""
    template, props = str(beat.get("template") or ""), copy.deepcopy(beat.get("props") or {})
    gone: dict[str, set[int]] = {}
    for c in claims:
        item = re.match(r"^(\w+)\[(\d+)\]", c["field"])
        if item and item.group(1) in _LISTS:
            gone.setdefault(item.group(1), set()).add(int(item.group(2)))
        elif c["field"] in _EXTRA and (c["field"] != "headline" or template in _EXTRA_HEADLINE):
            props[c["field"]] = ""
        else:
            return None
    for name, at in gone.items():
        props[name] = [x for i, x in enumerate(props[name]) if i not in at]
        need = max(_LISTS[name], 2 if template in _LISTS_THAT_ARE_THE_POINT else 0)
        if len(props[name]) < need:
            return None
    return {**beat, "props": props}


def _text_of(template: str, props: dict) -> str:
    """The card in one line, for the list."""
    if template == "short_quote_card":
        who = str(props.get("speaker") or "").strip()
        return f"\u201C{str(props.get('quote') or '').strip()}\u201D" + (f" ({who})" if who and not factlock._is_own(who) else "")
    parts = [t.strip() for f, t, _, _ in factlock._shown_texts(props) if f not in ("kicker", "badge", "role", "speaker", "fromValue", "decimals", "companyName")]
    return " \u00B7 ".join(p for p in parts if p)[:220]


def _change(item_id: str, beat: dict, spec: dict, words: list[dict], evidence: factlock.Evidence, approvals: dict, used: set[str]) -> Optional[dict]:
    """`used` holds the sentences of his already on another card in this Short."""
    import cc_short_video as sv

    held = _held(beat, evidence, approvals)
    if not held or factlock.exempt(beat):
        return None
    props = beat.get("props") or {}
    template = _right_design(str(beat.get("template") or ""), props)
    if template != beat.get("template"):
        beat = {**beat, "template": template}
        held = _held(beat, evidence, approvals)
    row = {
        "id": item_id, "start": round(float(beat.get("start") or 0.0), 1), "seconds": round(float(beat.get("end") or 0) - float(beat.get("start") or 0), 1),
        "template": template, "was": _text_of(template, props), "why": [c["reason"] for c in held],
        "wrong": [c["shown"] for c in held if c["kind"] != "chart"], 
        "can_keep": all(not c.get("empty") for c in held),
        "keys": [], "props": None, "now": "", "kind": "off",
    }

    def only_unit_missing(c: dict) -> bool:
        """He said this number close by, without "dollars" or "percent". A round 100% is filler far more often than a fact."""
        return c["kind"] == "number" and c["verdict"] == "check" and c["reason"].endswith("not its unit") and not re.fullmatch(r"100\s?%.*", c["found"])

    def settle(kind: str, new: dict) -> bool:
        left = _held(new, evidence, approvals)
        if not all(only_unit_missing(c) for c in left) or sv.nothing_to_show(new):
            return False
        row.update(kind=kind, props=new["props"], now=_text_of(template, new["props"]), keys=[c["key"] for c in left])
        return True

    if not held:
        settle("design", beat)
    elif all(only_unit_missing(c) for c in held):
        settle("confirm", beat)
    elif template == "short_quote_card":
        own = None if spec.get("is_multi_host") else _own_quote(beat, words, evidence.script)
        if own and own["quote"] not in used and settle("words", {**beat, "props": own}):
            used.add(own["quote"])
        elif all(evidence.said(c["shown"]) for c in held if c["kind"] == "quote") and not factlock._is_own(str(props.get("speaker") or "")):
            row.update(kind="ask", why=[f"You read this out. Are these {str(props['speaker']).strip()}'s exact words?"])
    else:
        fewer = _without(beat, [c for c in held if not only_unit_missing(c)])
        if fewer:
            settle("trim", fewer)
    row["sign"] = hashlib.sha1(json.dumps([row["kind"], row["was"], row["now"], row["keys"]], sort_keys=True).encode()).hexdigest()[:12]
    return row


def _right_design(template: str, props: dict) -> str:
    """The planner sometimes files one number under the comparison card, or a comparison under the number card."""
    has = lambda *keys: any(props.get(k) not in (None, "", []) for k in keys)
    if template == "short_bars_compare" and has("statNumber") and not has("leftValue", "bars"):
        return "short_stat_punch"
    if template == "short_stat_punch" and has("leftValue") and not has("statNumber", "toValue"):
        return "short_bars_compare"
    return template


def _is_graphic(beat: Any) -> bool:
    return isinstance(beat, dict) and str(beat.get("kind") or "motion").lower() == "motion"


def _longest_gap(beats: list[dict], total: float) -> float:
    """The longest stretch with no graphic, ignoring the opening."""
    at, longest = 0.0, 0.0
    for b in sorted((b for b in beats if isinstance(b, dict) and str(b.get("kind") or "motion").lower() != "camera"), key=lambda b: float(b.get("start") or 0)):
        longest = max(longest, float(b.get("start") or 0) - at)
        at = max(at, float(b.get("end") or 0))
    return max(longest, total - at)


def plan(job: dict, cache: Optional[dict] = None) -> Optional[dict]:
    """Every change this Short needs, or None when nothing on it is held back."""
    spec = {**job["spec"], "source_text": sh.short_sources(job, cache)}
    words = sh.short_words(spec, job["id"])
    evidence, approvals = factlock.short_evidence(spec, words), spec.get("fact_approvals") or {}
    beats, used = spec.get("beats") or [], set()
    changes = [c for i, b in enumerate(beats) if _is_graphic(b) for c in [_change(str(b.get("id") or f"b{i + 1}"), b, spec, words, evidence, approvals, used)] if c]
    for name in ("banner", "text_behind_head"):
        block = spec.get(name)
        if isinstance(block, dict) and (name == "banner" or block.get("enabled")):
            c = _change(name, {**factlock.text_block(name, block), "start": 0.0, "end": 3.0}, spec, words, evidence, approvals, used)
            if c:
                changes.append(c)
    if not changes:
        return None
    total = float(spec.get("duration_est_sec") or 0) or max((float(b.get("end") or 0) for b in beats if isinstance(b, dict)), default=0.0)
    after = _apply(job["spec"], changes, {})
    gap = _longest_gap(after["beats"], total)
    return {
        "id": job["id"], "title": job["title"], "ticker": job["ticker"], "created_at": job.get("created_at") or "", "seconds": round(total), "changes": sorted(changes, key=lambda c: c["start"]),
        "graphics": sum(_is_graphic(b) for b in beats), "left": sum(_is_graphic(b) for b in after["beats"]),
        "gap": round(gap) if gap > LONG_GAP_SEC and gap > _longest_gap(beats, total) + 0.5 else 0,
    }


def _apply(spec: dict, changes: list[dict], choices: dict[str, str]) -> dict:
    """A copy of the Short's plan with each change made, or left alone where he chose to keep the graphic."""
    out = copy.deepcopy({k: v for k, v in spec.items() if k != "source_text"})
    approvals = dict(out.get("fact_approvals") or {})
    by_id = {c["id"]: c for c in changes}
    ids = sh._graphics_by_id(out)

    def settle(change: dict, choice: str, item: dict) -> str:
        """"on", or "off" when the graphic goes."""
        if choice == "keep" and change["can_keep"]:
            if "template" in item:
                item["template"] = change["template"]
            keys = [c["key"] for c in factlock.find_claims(item)]
            for key in keys:
                approvals.setdefault(key, factlock._approval(change["was"], "kept in the Shorts clean-up"))
            return "on"
        if choice == "off" or change["kind"] in ("off", "ask"):
            return "off"
        if "template" in item:
            item["template"] = change["template"]
        item["props"] = copy.deepcopy(change["props"])
        for key in change["keys"]:
            approvals.setdefault(key, factlock._approval(change["now"], "unit confirmed in the Shorts clean-up"))
        return "on"

    beats = []
    for i, b in enumerate(out.get("beats") or []):
        change = by_id.get(str(b.get("id") or f"b{i + 1}")) if _is_graphic(b) else None
        if change:
            before = b.get("props")
            if settle(change, choices.get(change["id"], "fix"), b) == "off":
                b = {**b, "kind": "camera", "taken_off": True}  # he fills the screen; Adjust can put the graphic back
            elif b.get("props") != before:
                b["cleaned_from"] = before
        beats.append(b)
    out["beats"] = beats
    for name in ("banner", "text_behind_head"):
        change = by_id.get(name)
        if not change:
            continue
        item = ids[name]
        if settle(change, choices.get(name, "fix"), item) == "off":
            if name == "banner":
                out[name] = {**out[name], "headline": "", "kicker": "", "ticker": "", "taken_off": {k: out[name].get(k) for k in ("headline", "kicker", "ticker")}}
            else:
                out[name] = {**out[name], "enabled": False}
        else:
            out[name] = {**out[name], **item["props"]}
    out["fact_approvals"] = approvals
    return out


def tidy_new_plan(beats: list[dict], spec: dict, words: list[dict]) -> int:
    """For a plan the AI just wrote: fix what can be fixed. What can't stays held, so he can still correct it."""
    evidence, approvals = factlock.short_evidence(spec, words), spec.get("fact_approvals") or {}
    import cc_short_fix as short_fix

    fixed, used = short_fix.drop_fillers(beats, spec, words), set()
    for i, b in enumerate(beats):
        if _is_graphic(b) and not b.get("user_edited"):
            change = _change(str(b.get("id") or f"b{i + 1}"), b, spec, words, evidence, approvals, used)
            if change and change["kind"] in ("words", "trim", "design") and not change["keys"]:
                if change["props"] != b.get("props"):
                    b["cleaned_from"] = b.get("props")
                b.update(props=change["props"], template=change["template"])
                fixed += 1
    return fixed


# ---------- The video he had, kept until he picks one ----------

_ROW = ("spec_json", "layout", "matting_mode", "status", "progress", "status_message", "error_text", "render_meta_json", "output_mp4_path", "fcpxml_path", "srt_path")


def _table(conn: Any) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS short_versions (short_id TEXT PRIMARY KEY, state TEXT NOT NULL, before_json TEXT NOT NULL, "
                 "applied_spec TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP)")


def previous(short_id: str) -> Optional[dict]:
    """The version from before the clean-up: {"state": "making" | "made", ...its columns}."""
    with with_db() as conn:
        _table(conn)
        row = row_to_dict(conn.execute("SELECT * FROM short_versions WHERE short_id = ?", (short_id,)).fetchone())
    return {**json.loads(row["before_json"]), "state": row["state"], "applied_spec": row["applied_spec"]} if row else None


def waiting() -> list[str]:
    """Shorts with a new version he hasn't picked for or against."""
    with with_db() as conn:
        _table(conn)
        return [r["short_id"] for r in conn.execute("SELECT short_id FROM short_versions WHERE state = 'made'").fetchall()]


def _put_back(short_id: str, before: dict, applied_spec: str = "") -> None:
    """Restore the old version. Keeps his newer edits if he changed the Short after the clean-up began."""
    with with_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT spec_json FROM short_jobs WHERE id = ?", (short_id,)).fetchone()
        if row:
            columns = [c for c in _ROW if c != "spec_json" or not applied_spec or row["spec_json"] == applied_spec]
            conn.execute(f"UPDATE short_jobs SET {', '.join(f'{c} = ?' for c in columns)}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                         [*(before[c] for c in columns), short_id])
        conn.execute("DELETE FROM short_versions WHERE short_id = ?", (short_id,))
        conn.commit()


def own_fixes(short_id: str, before: dict, after: dict) -> None:
    """The video maker fixed names or cuts by itself. That is part of the clean-up, not a newer edit of his."""
    was = previous(short_id)
    if was and was["state"] == "making" and json.loads(was["applied_spec"]) == before:
        with with_db() as conn:
            conn.execute("UPDATE short_versions SET applied_spec = ? WHERE short_id = ?", (json.dumps(after), short_id))
            conn.commit()


def recover() -> int:
    """After a restart: a Short whose new version was never finished goes back to the video it had."""
    with with_db() as conn:
        _table(conn)
        ids = [r["short_id"] for r in conn.execute("SELECT short_id FROM short_versions WHERE state = 'making'").fetchall()]
    for short_id in ids:
        was = previous(short_id)
        _put_back(short_id, was, was["applied_spec"])
    return len(ids)


def files_of(row: dict) -> list[Path]:
    mp4 = str(row.get("output_mp4_path") or "")
    if not mp4:
        return []
    p = Path(mp4)
    sides = [p, *(p.with_name(p.stem + end) for end in ("_clean_base_av.mp4", "_captions.mov", "_clean_voice.m4a")), *(Path(row[k]) for k in ("fcpxml_path", "srt_path") if row.get(k))]
    return [f for f in dict.fromkeys(sides) if f.is_file()]


def choose(short_id: str, version: str, trash: Callable[[str], Any]) -> Optional[dict]:
    """He picked "new" or "old". The files of the other one go to the Trash. Returns the version from before."""
    was = previous(short_id)
    if not was or was["state"] != "made":
        return None
    with with_db() as conn:
        now = row_to_dict(conn.execute("SELECT * FROM short_jobs WHERE id = ?", (short_id,)).fetchone())
        if version == "new":
            conn.execute("DELETE FROM short_versions WHERE short_id = ?", (short_id,))
            conn.commit()
    if version == "old":
        _put_back(short_id, was)
    keep, drop = (now or {}, was) if version == "new" else (was, now or {})
    kept = {str(f) for f in files_of(keep)}
    for f in files_of(drop):
        if str(f) not in kept:
            trash(str(f))
    return was


# ---------- Doing the approved list ----------

_LOCK = threading.Lock()
_RUN: dict[str, Any] = {"running": False, "stop": False, "todo": [], "now": "", "done": [], "failed": [], "skipped": [], "started_at": 0.0}


def progress() -> dict:
    with _LOCK:
        return copy.deepcopy(_RUN)


def candidates() -> list[dict]:
    """Finished Shorts he hasn't decided on, that show something nobody confirmed."""
    open_versions, cache, out = set(waiting()), {}, []
    for job in sh.list_short_jobs(lifecycle_stage="active", limit=500):
        if job["status"] != "ready" or not job.get("output_mp4_path") or job["id"] in open_versions:
            continue
        found = plan(job, cache)
        if found and any(c["kind"] != "design" for c in found["changes"]):
            out.append(found)
    return out


def _begin(short_id: str, choices: dict[str, str], signs: dict[str, str], edited: bool) -> bool:
    """Save the version he has, then write the cleaned plan. False when the Short changed since he saw the list."""
    job = sh.get_short_job(short_id)
    found = plan(job) if job else None
    if not found or {c["id"]: c["sign"] for c in found["changes"]} != signs:
        return False
    spec = json.dumps(_apply(job["spec"], found["changes"], choices))
    with with_db() as conn:
        _table(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = row_to_dict(conn.execute("SELECT * FROM short_jobs WHERE id = ?", (short_id,)).fetchone())
        busy = conn.execute("SELECT 1 FROM short_versions WHERE short_id = ?", (short_id,)).fetchone()
        if not row or busy or row["status"] != "ready" or json.loads(row["spec_json"]) != job["spec"]:
            conn.rollback()
            return False
        conn.execute("INSERT INTO short_versions (short_id, state, before_json, applied_spec) VALUES (?, 'making', ?, ?)",
                     (short_id, json.dumps({**{k: row[k] for k in _ROW}, "edited": edited}), spec))
        conn.execute("UPDATE short_jobs SET spec_json = ?, status = 'rendering', progress = 1, status_message = 'Making the cleaned-up version', "
                     "error_text = '', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (spec, short_id))
        conn.commit()
    return True


def apply_and_render(short_id: str, choices: dict[str, str], signs: dict[str, str], edited: bool = False) -> bool:
    """Make the cleaned version. `edited`: he had already changed the Short since its video was made."""
    if not _begin(short_id, choices, signs, edited):
        return False
    try:
        with sh._RENDER_EXEC_LOCK:
            sh.render_short_job_sync(short_id, use_vision=False)  # the picture check costs an AI call
    except Exception:
        was = previous(short_id)
        if was:
            _put_back(short_id, was, was["applied_spec"])
        raise
    with with_db() as conn:
        conn.execute("UPDATE short_versions SET state = 'made' WHERE short_id = ?", (short_id,))
        conn.commit()
    return True


def start(shorts: list[dict]) -> bool:
    """Work through the approved list, one Short at a time. False when a run is already going."""
    with _LOCK:
        if _RUN["running"]:
            return False
        _RUN.update(running=True, stop=False, todo=[s["id"] for s in shorts], now="", done=[], failed=[], skipped=[], started_at=time.time())

    def work() -> None:
        try:
            for s in shorts:
                with _LOCK:
                    if _RUN["stop"]:
                        break
                    _RUN["now"] = s["id"]
                    _RUN["todo"].remove(s["id"])
                try:
                    with cc_work.work("Short clean-up", s["id"]):
                        where = "done" if apply_and_render(s["id"], s.get("choices") or {}, s.get("signs") or {}, bool(s.get("edited"))) else "skipped"
                    entry: Any = s["id"]
                except Exception as e:
                    log.warning("Shorts clean-up: %s kept its old video: %s", s["id"], e)
                    where, entry = "failed", {"id": s["id"], "error": str(e)[:240]}
                with _LOCK:
                    _RUN[where].append(entry)
        finally:
            with _LOCK:
                _RUN.update(running=False, now="", todo=[])

    threading.Thread(target=work, daemon=True, name="shorts-cleanup").start()
    return True


def stop() -> None:
    """Finish the Short being made, then stop."""
    with _LOCK:
        _RUN["stop"] = True
