"""Cut a Short out of a long video the way Tevis cuts his own.

The search finds a moment, usually one run of sentences. That makes a clip, not a story: the results are told
elsewhere in the video, or his verdict is. After his yes the AI reads the whole video and writes the script from
his own words, like the livestream drafts do (cc_live_shorts.py). When that doesn't work out, the found cut stays.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Optional

import cc_live_shorts as live
import cc_short_rejects as rejects
import cc_shorts as sh
import cc_shorts_director as sdir
from cc_db import rows_to_list, with_db
from cc_log import log

KINDS = ("roughcut", "edited_video")  # his own long videos, with only him talking
AIM_SEC, LEAST_SEC, MOST_SEC = (80, 150), 55, 165
MOST_CHARS = 32_000
SAME_PASSAGE_SEC, MOST_PASSAGES = 12, 5  # his own Micron Short is 3 passages; an AI left alone made 9 from the same video

_VIDEO_TALK = re.compile(r"\b(?:in (?:this|today's) video|today i(?:'m| am)? (?:want|going)|as i (?:said|mentioned)|like i (?:said|mentioned)|"
                         r"(?:later|earlier) in (?:this|the) video|see you in the next|(?:like|subscribe|comment)s? (?:button|below|to the channel))\b", re.I)
_POINTS = re.compile(r"^(?:and |but |so |now )*(?:they|them|their|it|its|it's|these|those|he|she|that's|that is|this is|which)\b", re.I)
_LOOSE_START = {"of", "to", "than", "which", "whose", "by"}
_TURNS = {"but", "however", "yet"}  # after a comma these start a new thought, so nothing is broken

PROMPT = """You are cutting one YouTube Short for Tevis, an investing YouTuber, out of a long video he recorded alone.
The Short he said yes to: {title}
His point in it: {take}

You write the final script using ONLY words he actually said. You may leave words out and you may take lines from anywhere
in the video, in any order. You may not add, change or paraphrase a single word: every word is matched to the recording,
and anything he didn't say is thrown away.

How he cuts these himself:
- It tells one complete story: what happened, the numbers that prove it, why it matters, and what he thinks about it.
- He takes a few long passages and lets each one run: usually two to four in the whole Short, most of them 20 to 80
  seconds, and in the order of the video. He does not collect single sentences from everywhere. Inside a passage he
  only drops a repeat or a side remark. Find the passages that already tell this story, then join those.
- The first line is the news itself, with the company named, so someone who never saw the video knows what this is about.
  It never starts with "that", "this", "they" or "it" pointing at something unsaid.
- The facts come right after the news. When he gives a set of results, the whole set stays: the figure, what it is
  compared with, what Wall Street expected, the guidance, and how the stock reacted now and in the past.
- He leaves out the teaching parts: made-up examples ("let's say a company..."), what a product or term is,
  and general theory. In a Short the facts and what he makes of them are enough.
- His reasoning stays whole. He removes repeats, warm-ups and lines about the video itself ("today I want to", "after going
  through the report", "there are arguments on both sides"), because nobody watching the Short sees the rest.
- It ends on his own view: what he thinks happens next, what he is watching, or what he would do. If his
  passages don't get there, add one more short passage from elsewhere in the video where he says it about this same point.
  If he never does, end on the strongest consequence he names. Never stop halfway through an explanation, and put nothing
  after the ending.
- One point. The title is the promise: a passage about another part of the story, such as a site, a lawsuit or another
  company, stays out, however good it is.
- Every join must read as natural speech. Read your script back as one text before you answer.

Length: {length}
{others}{examples}{lessons}
THE VIDEO, line by line, with the time each line starts. Lines marked * are the moment that was found. Use as many or as few of them as the story needs.
{said}

Return ONLY JSON:
{{"title": "the Short's title, at most 45 characters, no emoji, no quotation marks",
 "take": "his opinion in one sentence",
 "cut": [{{"line": 12, "say": "the exact words kept from line 12"}}, {{"line": 48, "say": "..."}}]}}
Use each line at most once. "say" is that line's own words, with the left-out words simply missing."""


def _inside(line: dict, segments: list[dict]) -> bool:
    middle = (line["start"] + line["end"]) / 2
    return any(float(s["start"]) <= middle <= float(s["end"]) for s in segments)


def video_lines(words: list[dict], found: list[dict]) -> list[dict]:
    """What he says in the video, as sentences. A very long video is read around the moment that was found."""
    said = [{**u, "me": None, "found": _inside(u, found)} for u in sh._words_to_sentence_units(words)]
    at = [i for i, l in enumerate(said) if l["found"]] or [0]
    first, last, size = at[0], at[-1], sum(len(l["text"]) for l in said[at[0]:at[-1] + 1])
    while first > 0 or last < len(said) - 1:
        for i in ([first - 1] if first > 0 else []) + ([last + 1] if last < len(said) - 1 else []):
            size += len(said[i]["text"])
            if size > MOST_CHARS:
                return said[first:last + 1]
            first, last = min(first, i), max(last, i)
    return said


def prompt_for(job: dict, said: list[dict], others: list[str], examples: list[str], wrong: str = "", lessons: str = "") -> str:
    text = PROMPT.format(
        title=job.get("title") or "", take=(job.get("spec") or {}).get("take_summary") or "work it out from the marked lines",
        length=f"as long as this one story needs, usually {AIM_SEC[0]} to {AIM_SEC[1]} seconds and never under {LEAST_SEC + 5}. When the point is made, stop. Never add a side story to get longer.",
        others="".join(["\nOther Shorts from this video, so leave their point to them:\n", *(f"- {o}\n" for o in others)]) if others else "",
        examples="".join(f"\nA SHORT HE CUT HIMSELF, to show his taste (its facts are not for this one):\n{e}\n" for e in examples),
        lessons=lessons, said="\n".join(f"[{i}]{'*' if l['found'] else ''} {sh._fmt_mmss(l['start'])} ({l['end'] - l['start']:.0f}s) {l['text']}" for i, l in enumerate(said)))
    return f"{text}\n\nYour last answer had a problem: {wrong}\nFix that and answer again in the same JSON." if wrong else text


def _heard(segments: list[dict], words: list[dict]) -> list[list[int]]:
    """Which words each part plays."""
    return [[i for i, w in enumerate(words) if s["start"] <= (float(w["start"]) + float(w["end"])) / 2 <= s["end"]] for s in segments]


def with_his_rhythm(segments: list[dict], said: list[dict], kept: list[tuple[float, float]]) -> list[dict]:
    """Sentences that follow each other in the video keep the pause between them, as they do in his rough cut."""
    words = [w for l in said for w in l["words"]]
    out: list[dict] = []
    last = None
    for s, inside in zip(segments, _heard(segments, words)):
        follows = inside and last is not None and inside[0] == last + 1 and s["start"] >= out[-1]["end"] - 0.05
        if follows and (kept or s["start"] - out[-1]["end"] <= live.LONG_PAUSE):
            out[-1]["end"] = max(out[-1]["end"], s["end"])
        else:
            out.append(dict(s))
        last = inside[-1] if inside else last
    return sdir.clip_segments_to_kept_spans(out, kept) if kept else out


def passages(segments: list[dict]) -> int:
    """How many different places of the video this cut jumps between."""
    return bool(segments) + sum(not -1 <= b["start"] - a["end"] <= SAME_PASSAGE_SEC for a, b in zip(segments, segments[1:]))


def problems(segments: list[dict], said: list[dict]) -> list[str]:
    """What a viewer would trip over in this cut, in words the AI can act on."""
    words = [w for l in said for w in l["words"]]
    runs: list[list[int]] = []
    for inside in _heard(segments, words):
        if inside and runs and inside[0] == runs[-1][-1] + 1:
            runs[-1] += inside
        elif inside:
            runs.append(inside)
    if not runs:
        return ["none of your lines were found in the recording"]
    text = lambda run: " ".join(str(words[i]["word"]).strip() for i in run)
    line_of = {id(w): n for n, l in enumerate(said) for w in l["words"]}
    whole, out, total = " ".join(map(text, runs)), [], live.seconds(segments)
    if total > MOST_SEC:
        out.append(f"it runs {total:.0f} seconds. Take out the weakest points until it is under {AIM_SEC[1]}")
    if total < LEAST_SEC:
        out.append(f"it is only {total:.0f} seconds. Add the facts and the reasoning he gives on this point elsewhere in the video")
    if (jumps := passages(segments)) > MOST_PASSAGES:
        out.append(f"it is put together from {jumps} different places in the video. Use two to four longer passages and let each one run")
    if m := _VIDEO_TALK.search(whole):
        out.append(f'"{m[0]}" is about the long video. Leave that out')
    if _POINTS.match(whole):
        out.append(f'it opens with "{" ".join(whole.split()[:6])}", which points at something nobody heard. Open on the news')
    if not re.search(r"[.?!][\"')]*$", whole) or whole.endswith("..."):
        out.append(f'it stops in the middle of a sentence: "{" ".join(whole.split()[-8:])}"')
    for a, b in zip(runs, runs[1:]):
        first = re.sub(r"\W", "", str(words[b[0]]["word"]).lower())
        done = bool(re.search(r"[.?!][\"')]*$", text(a))) or (text(a).endswith(",") and first in _TURNS)
        same_line = line_of[id(words[a[-1]])] == line_of[id(words[b[0]])]
        if not same_line and (not done or first in _LOOSE_START):
            out.append(f'this join breaks a sentence: "{" ".join(text(a).split()[-6:])} | {" ".join(text(b).split()[:6])}"')
    return out


def _others(job: dict) -> list[str]:
    with with_db() as conn:
        rows = rows_to_list(conn.execute(
            "SELECT * FROM short_jobs WHERE source_kind = ? AND source_id = ? AND id != ? AND COALESCE(lifecycle_stage, '') NOT IN ('passed', 'rejected') ORDER BY created_at DESC LIMIT 8",
            (job["source_kind"], job["source_id"], job["id"])).fetchall())
    return [f"{r['title']}: {(sh._hydrate_short_row(r)['spec'].get('take_summary') or '')[:200]}" for r in rows]


def rewrite(job: dict, asker: Optional[Callable[[str], tuple[dict, str]]] = None, examples: Optional[list[str]] = None) -> Optional[dict[str, Any]]:
    """The parts of the Short's spec that change. Without a usable answer from the AI the found cut stays, with his pauses.
    None when this Short isn't from a long video of his, or was already cut his way."""
    spec, asker = job.get("spec") or {}, asker or live.ask
    if job.get("source_kind") not in KINDS or spec.get("keep_full_cut"):
        return None
    found = spec.get("original_segments") or spec.get("segments") or []
    words, kept = sdir._load_source_words_and_kept_spans(job)
    if not found or len(words) < 80:
        return None
    said = video_lines(words, found)
    path = str(spec.get("source_video") or "")
    sound = live._sound(path, 0, 24 * 3600) if Path(path).is_file() else None
    examples, others = live.past_cuts(3) if examples is None else examples, _others(job)
    best: Optional[tuple[list[str], list[dict], dict, str]] = None
    wrong = ""
    try:
        for _ in range(2):
            data, model = asker(prompt_for(job, said, others, examples, wrong, rejects.lessons("cut")))
            cut = [p for p in data.get("cut") or [] if isinstance(p, dict)]
            segments = with_his_rhythm(live.without_pauses(said, live.segments_for(cut, said, sound)), said, kept)
            bad = problems(segments, said)
            if LEAST_SEC <= live.seconds(segments) <= MOST_SEC and (best is None or len(bad) < len(best[0])):
                best = (bad, segments, data, model)
            if not bad:
                break
            wrong = ". ".join(bad)
    except RuntimeError as e:
        wrong = str(e)
    if best is None:
        log.info("Short %s: the AI's cut didn't work out (%s), keeping the found one", job.get("id"), wrong)
        best = ([], with_his_rhythm(live.without_pauses(said, found), said, kept) or found, {}, "")
    _, segments, data, model = best
    heard = sh.remap_words_for_segments(words, segments)
    first, last = sh._extract_first_last_spoken_sentences(heard)
    return {
        "segments": segments, "original_segments": [dict(s) for s in segments], "found_segments": [dict(s) for s in found], "words": heard,
        "duration_est_sec": round(live.seconds(segments), 2), "take_summary": str(data.get("take") or "") or spec.get("take_summary") or "",
        "hook_line": first, "closing_line": last, "editorial_engine": model or spec.get("editorial_engine") or "",
        "keep_full_cut": True, "tightened_mode": False, "redline": None,
    }
