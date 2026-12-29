"""Draft Shorts from the clips Tevis marked on a livestream.

He marks one conversation several times ("ant valuation", "ant 2", "ant 3") because one 5-minute clip can't hold it,
then merges those clips and cuts them to one good 2 to 2.5 minute Short. This does the first pass:

  groups()  which clips are one conversation, from their names and times
  join()    one continuous recording, with the overlaps lined up so nothing is said twice
  lines()   what was said, and which lines are his (cc_voice_id)
  write()   the cut, as a script made only of his own words
  segments_for()  that script as exact places in the recording

The draft waits with his other Short ideas; the background and graphics are added after his yes.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

import cc_cuts
import cc_short_rejects as rejects
import cc_shorts as sh
from cc_config import APP_DIR, load_config
from cc_db import rows_to_list, with_db
from cc_log import log
import cc_work

SOURCE_KIND = "live_draft"
MAX_GAP_SEC, MAX_GROUP_SEC = 90, 15 * 60
AIM_SEC, MOST_SEC, LEAST_SEC = (120, 150), 165, 25
LONG_PAUSE = 0.9
ENOUGH_SEC = 100          # without AI: his answers are added until there is this much
FILLER = {"um", "uh", "uhm", "erm", "you know", "i mean", "like", "so", "and", "but", "right", "okay", "ok", "yeah", "well", "look"}
_NUMBERED = re.compile(r"^([a-z&]{2,}?)-?([1-9])([a-z]*)$")
_RUN_LOCK = threading.Lock()


# ---------- Which clips belong together ----------

def _name(note: Any) -> tuple[list[str], bool]:
    """The words of a mark, and whether it says it carries on an earlier one ("ant 3", "circ2", "bmnr-cont")."""
    words, more = [], False
    tokens = re.findall(r"[a-z0-9&%]+", str(note or "").lower())
    for i, t in enumerate(tokens):
        m = _NUMBERED.match(t)
        if m and not re.fullmatch(r"(?:q|fy|h)[1-9]", t):
            words.append(m.group(1))
            more = True
        elif re.fullmatch(r"[1-9]", t) and i and i == len(tokens) - 1:
            more = True
        elif t in ("cont", "contd", "continued", "part", "pt"):
            more = True
        else:
            words.append(t)
    return words, more


def _short_for(a: str, b: str) -> bool:
    """circ / circular, oai / openai, antro / anthro."""
    a, b = sorted((a, b), key=len)
    if a == b or (len(a) >= 3 and b.startswith(a)):
        return True
    rest = iter(b)
    if len(a) >= 3 and a[0] == b[0] and all(ch in rest for ch in a):
        return True
    return min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def same_topic(first: Any, later: Any) -> bool:
    a, _ = _name(first)
    b, more = _name(later)
    if not a or not b:
        return False
    if a == b or difflib.SequenceMatcher(None, "".join(a), "".join(b)).ratio() >= 0.9:
        return True
    return more and any(_short_for(x, y) for x in a for y in b if len(x) > 1 and len(y) > 1)


def groups(clips: list[dict]) -> list[list[dict]]:
    """Clips in stream order, with the ones about the same thing (same name, touching or overlapping) together."""
    out: list[list[dict]] = []
    for c in sorted(clips, key=lambda c: (float(c["start_seconds"]), float(c["end_seconds"]))):
        for g in reversed(out):
            near = float(c["start_seconds"]) - max(float(x["end_seconds"]) for x in g) <= MAX_GAP_SEC
            fits = float(c["end_seconds"]) - float(g[0]["start_seconds"]) <= MAX_GROUP_SEC
            if near and fits and any(same_topic(x["note"], c["note"]) for x in g):
                g.append(c)
                break
        else:
            out.append([c])
    return out


# ---------- One recording ----------

def _sound(path: str, start: float, seconds: float, rate: int = 8000) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{seconds:.3f}", "-i", path,
                          "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"], capture_output=True, timeout=120).stdout
    return np.frombuffer(raw, "float32").astype("float64")


def starts_at(a: str, b: str, guess: float, shared: float) -> float:
    """Where in clip `a` clip `b` begins. The marks are only good to a second or so; the sound is exact."""
    rate = 8000
    lead = min(2.0, guess)  # skip the first moments of b, which can be a frozen or silent start
    x, y = _sound(a, guess - lead, 15 + 2 * lead), _sound(b, 1.0, min(10.0, shared - 3))
    if len(y) < 1.5 * rate or len(x) < len(y):
        return guess
    y = y - y.mean()
    n = 1 << int(np.ceil(np.log2(len(x) + len(y))))
    hit = np.fft.irfft(np.fft.rfft(x - x.mean(), n) * np.conj(np.fft.rfft(y, n)), n)[: len(x) - len(y) + 1]
    power = np.cumsum(np.concatenate([[0.0], x * x]))
    level = hit / np.sqrt(np.maximum(1e-9, (power[len(y):] - power[:-len(y)])[: len(hit)] * (y @ y)))
    k = int(level.argmax())
    return guess - lead + k / rate - 1.0 if level[k] > 0.6 else guess


def _file_of(clip: dict) -> str:
    """The untouched clip if it is still there; a file macOS won't let ClipCutter open counts as missing."""
    for key in ("raw_file", "export_file"):
        p = str(clip.get(key) or "")
        try:
            with open(p, "rb") as f:
                if f.read(16):
                    return p
        except OSError:
            continue
    raise FileNotFoundError(f"The video for “{clip.get('note') or 'this clip'}” isn't on this Mac any more.")


def pieces(clips: list[dict]) -> list[tuple[str, float, float]]:
    """[(file, from, to)] that play as one recording. Each hand-over is in the middle of what two clips share."""
    import cc_short_video as sv

    out: list[tuple[str, float, float]] = []
    for c in sorted(clips, key=lambda c: float(c["start_seconds"])):
        path = _file_of(c)
        length = float(sv._probe_media(Path(path)).get("duration") or 0)
        if not out:
            out.append((path, 0.0, length))
            began, last_start = 0.0, float(c["start_seconds"])
            continue
        prev, a, b = out[-1]
        shift = float(c["start_seconds"]) - last_start  # how far into the previous clip this one starts
        if shift + length <= b + 1:
            continue  # nothing new in it
        if shift < b - 5:
            shift = starts_at(prev, path, shift, b - shift)
            meet = max(a + 0.5, (shift + b) / 2)
            out[-1] = (prev, a, meet)
            out.append((path, meet - shift, length))
        else:
            out.append((path, 0.0, length))
        last_start = float(c["start_seconds"])
    return out


def join(clips: list[dict], folder: Path) -> str:
    """The clips as one file. A single clip is used as it is."""
    import cc_short_video as sv

    parts = pieces(clips)
    if len(parts) == 1:
        return parts[0][0]
    stamp = json.dumps([[p, Path(p).stat().st_size, round(a, 2), round(b, 2)] for p, a, b in parts])
    out = folder / f"joined_{hashlib.sha1(stamp.encode()).hexdigest()[:12]}.mp4"
    if out.is_file():
        return str(out)
    folder.mkdir(parents=True, exist_ok=True)
    size = sv._probe_media(Path(parts[0][0]))
    w, h = int(size.get("width") or 1920), int(size.get("height") or 1080)
    args, graph = [], []
    for i, (p, a, b) in enumerate(parts):
        args += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", p]
        graph.append(f"[{i}:v]fps=30,scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:-1:-1,setsar=1,setpts=PTS-STARTPTS[v{i}];"
                     f"[{i}:a]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{i}]")
    graph.append("".join(f"[v{i}][a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=1[v][a]")
    part = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:6]}.mp4")
    try:
        res = subprocess.run(["ffmpeg", "-y", "-v", "error", *args, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
                              *sv._h264_encode_args(bitrate="4M", crf="20"), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(part)],
                             capture_output=True, text=True, timeout=1800)
        if res.returncode or not part.is_file():
            raise RuntimeError(f"The clips couldn't be joined: {(res.stderr or '')[-200:]}")
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)
    return str(out)


# ---------- What was said, and by whom ----------

def transcript(path: str, hint: str) -> list[dict]:
    """Every word with its exact place, worked out on this Mac. The app's full transcriber ends with a paid AI
    proofread, so this uses the quick one and then only the part that corrects the timings."""
    import cc_align
    import cc_roughcut as rc
    import cc_short_video as sv

    media = Path(path)
    saved = media.with_name(f"{media.stem}.words.json")
    words, how = sh._load_words_cache(media, saved)
    if not words or "wav2vec2" not in how:
        work = sh.SHORTS_CACHE_DIR / f"live_{hashlib.sha1(path.encode()).hexdigest()[:12]}"
        work.mkdir(parents=True, exist_ok=True)
        try:
            words, how = sv.align_short_transcript(media, work, initial_prompt=hint, fast_mine=True)
            wav = str(work / "live.wav")
            rc.extract_audio_16k(path, wav)
            sound = rc.load_audio_and_energy(wav)
            parts: list[dict] = []
            for w in words:
                if not parts or w["start"] - parts[-1]["words"][-1]["end"] > 0.35 or w["end"] - parts[-1]["words"][0]["start"] > 18:
                    parts.append({"id": len(parts), "words": []})
                parts[-1]["words"].append(w)
            for i, c in enumerate(parts):
                before = parts[i - 1]["words"][-1]["end"] if i else 0.0
                after = parts[i + 1]["words"][0]["start"] if i + 1 < len(parts) else sound["duration"]
                c["audio_start"] = max(before, c["words"][0]["start"] - 0.25)
                c["audio_end"] = min(max(after, c["words"][-1]["end"]), c["words"][-1]["end"] + 0.3)
            parts, _ = cc_align.align_chunks(sound, parts)
            words, how = [w for c in parts for w in c["words"]], f"{how} + wav2vec2-20ms"
        finally:
            shutil.rmtree(work, ignore_errors=True)
        sh._save_words_cache(media, saved, words, how)
    return sh._clean_words_for_mining(words)


def lines(words: list[dict], voice: Optional[tuple[np.ndarray, np.ndarray]]) -> list[dict]:
    """Sentences as {"words", "text", "start", "end", "me"}; `me` is None when nobody could tell."""
    if not words:
        return []
    mids = np.array([(float(w["start"]) + float(w["end"])) / 2 for w in words])
    me: list[Optional[bool]] = [None] * len(words)
    if voice is not None and len(voice[0]):
        at, mine = voice
        me = [bool(mine[int(np.abs(at - m).argmin())]) for m in mids]
    out, taken = [], 0
    for u in sh._words_to_sentence_units(words):
        mine_words = [i for i in range(taken, len(words)) if float(words[i]["start"]) <= float(u["end"]) - 0.001]
        if not mine_words:
            continue
        taken = mine_words[-1] + 1
        runs: list[list[int]] = [[mine_words[0]]]
        for i in mine_words[1:]:
            runs[-1].append(i) if me[i] == me[i - 1] else runs.append([i])
        # A change of voice inside a sentence is real only when it lasts; at the edges it is the window being 1.6 s wide.
        solid: list[list[int]] = []
        for r in runs:
            lasts = len(r) >= 4 and float(words[r[-1]]["end"]) - float(words[r[0]]["start"]) >= 1.4
            if solid and (not lasts or me[r[0]] == me[solid[-1][0]]):
                solid[-1] += r
            elif not solid and not lasts and len(runs) > 1:
                solid.append(r)
            elif solid and len(solid) == 1 and solid[0] is runs[0] and not (len(runs[0]) >= 4 and float(words[runs[0][-1]]["end"]) - float(words[runs[0][0]]["start"]) >= 1.4):
                r[:0] = solid.pop()
                solid.append(r)
            else:
                solid.append(r)
        for r in solid:
            who = [me[i] for i in r]
            ws = [words[i] for i in r]
            out.append({"words": ws, "text": " ".join(str(w["word"]).strip() for w in ws), "start": float(ws[0]["start"]), "end": float(ws[-1]["end"]),
                        "me": None if who[0] is None else who.count(True) * 2 >= len(who)})
    for before, l in zip(out, out[1:]):  # the last words of someone's sentence, heard as the next person
        if before["me"] is not l["me"] and before["text"][-1] not in ".?!" and l["text"][0].islower() and l["end"] - l["start"] < 2.5:
            l["me"] = before["me"]
    return out


def side(path: str, said: list[dict]) -> str:
    """Which half of a split screen he is in: the one whose mouth moves while he talks and rests while others do."""
    import cv2

    import cc_face

    if not any(l["me"] is False for l in said):
        return "auto"
    moves: dict[tuple[str, bool], list[float]] = {}
    cap = cv2.VideoCapture(path)
    try:
        for mine in (True, False):
            spots = [l for l in said if l["me"] is mine and l["end"] - l["start"] > 2]
            for l in spots[:: max(1, len(spots) // 14)][:14]:
                patches: list[dict[str, np.ndarray]] = []
                cap.set(cv2.CAP_PROP_POS_MSEC, (l["start"] + l["end"]) * 500)
                for _ in range(4):
                    ok, frame = cap.read()
                    if ok:
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        found = cc_face.detect_faces_in_rgb(rgb) if not patches else None
                        boxes = {("left" if f["cx"] < 0.5 else "right"): f for f in found} if found is not None else boxes
                        patches.append({k: p for k, f in boxes.items() if (p := cc_face._extract_mouth_patch(rgb, f)) is not None})
                for a, b in zip(patches, patches[1:]):
                    for k in a.keys() & b.keys():
                        moves.setdefault((k, mine), []).append(float(np.abs(a[k] - b[k]).mean()))
    finally:
        cap.release()
    score = {k: np.median(moves[(k, True)]) / max(0.05, np.median(moves[(k, False)])) for k in ("left", "right") if moves.get((k, True)) and moves.get((k, False))}
    if len(score) < 2 or max(score.values()) < 1.25 * min(score.values()):
        return "auto"
    return max(score, key=score.get)


# ---------- The cut ----------

def _norm(word: Any) -> str:
    return re.sub(r"[^a-z0-9$%]+", "", str(word or "").lower())


def _alike(a: str, b: str) -> bool:
    """The same word misheard ("anthropoc" for "Anthropic"). Numbers are never treated as misheard."""
    return not re.search(r"\d", a + b) and min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.7


def pick_words(line: dict, say: str) -> list[list[dict]]:
    """The stretches of this line that `say` keeps. Words that were never spoken are ignored, and a single word
    left out mid-sentence is put back: a hole that small sounds like a glitch, not an edit. A name the transcript
    misspelled takes the spelling in `say`, since it ends up in the captions."""
    words = line["words"]
    said = [w for w in str(say or "").replace("-", " ").split() if _norm(w)]
    want, have = [_norm(w) for w in said], [_norm(w["word"]) for w in words]
    if not want:
        return []
    keep = [False] * len(words)
    matched = 0
    for tag, a, b, c, d in difflib.SequenceMatcher(None, have, want, autojunk=False).get_opcodes():
        if tag == "equal":
            matched += b - a
            keep[a:b] = [True] * (b - a)
        elif tag == "replace":
            for i in range(a, b):
                j = next((j for j in range(c, d) if _alike(have[i], want[j])), None)
                if j is not None:
                    keep[i], c, matched = True, j + 1, matched + 1
                    if said[j][0].isupper() and i:
                        words[i]["word"] = re.sub(r"[.,?!;:]+$", "", said[j]) + (re.search(r"[.,?!;:]*$", str(words[i]["word"]).strip()) or [""])[0]
    if matched < 0.6 * len(want):
        return []
    on = [i for i, k in enumerate(keep) if k]
    for i in range(on[0], on[-1] + 1):
        if not keep[i] and keep[i - 1] and keep[i + 1] and have[i] not in FILLER:
            keep[i] = True
    runs: list[list[dict]] = []
    for i, k in enumerate(keep):
        if k and i and keep[i - 1]:
            runs[-1].append(words[i])
        elif k:
            runs.append([words[i]])
    whole = len(runs) == 1
    return [r for r in runs if whole or len(r) >= 3 or float(r[-1]["end"]) - float(r[0]["start"]) >= 0.8]


def segments_for(cut: list[dict], said: list[dict], sound: Optional[np.ndarray] = None, rate: int = 8000) -> list[dict]:
    """The script as places in the recording, in the script's order. Each cut lands in the quietest spot beside the word."""
    everything = [w for l in said for w in l["words"]]
    index = {id(w): i for i, w in enumerate(everything)}
    out: list[dict] = []
    used: set[int] = set()
    for piece in cut:
        n = piece.get("line")
        if not isinstance(n, int) or not 0 <= n < len(said):
            continue
        for run in pick_words(said[n], piece.get("say") or said[n]["text"]):
            a, b = index[id(run[0])], index[id(run[-1])]
            if any(i in used for i in range(a, b + 1)):
                continue
            used.update(range(a, b + 1))
            if out and out[-1]["_last"] == a - 1 and float(run[0]["start"]) - float(everything[a - 1]["end"]) < 0.6:
                out[-1].update(_last=b)
            else:
                out.append({"_first": a, "_last": b})
    for s in out:
        first, last = everything[s["_first"]], everything[s["_last"]]
        before = float(everything[s["_first"] - 1]["end"]) if s["_first"] else 0.0
        after = float(everything[s["_last"] + 1]["start"]) if s["_last"] + 1 < len(everything) else float(last["end"]) + 0.3
        s["start"] = _quietest(sound, rate, max(before, float(first["start"]) - 0.16), float(first["start"]) + 0.02, late=True)
        s["end"] = _quietest(sound, rate, float(last["end"]) - 0.02, min(max(after, float(last["end"])), float(last["end"]) + 0.24), late=False)
        s["start"], s["end"] = round(max(0.0, s["start"]), 3), round(s["end"], 3)
    tidy = [{"start": s["start"], "end": s["end"], "role": "hook" if not i else "story"} for i, s in enumerate(out) if s["end"] - s["start"] > 0.2]
    return tidy


def _quietest(sound: Optional[np.ndarray], rate: int, a: float, b: float, late: bool) -> float:
    if b <= a:
        return a
    if sound is None or b * rate > len(sound):
        return b - 0.05 if late else a + min(0.08, b - a)
    step = int(0.01 * rate)
    x = sound[int(a * rate): int(b * rate)]
    level = np.array([np.abs(x[i:i + 2 * step]).mean() for i in range(0, max(1, len(x) - step), step)])
    k = np.flatnonzero(level <= level.min() * 1.15 + 1e-5)
    return a + (k[-1] if late else k[0]) * 0.01 + 0.01


def seconds(segments: list[dict]) -> float:
    return sum(s["end"] - s["start"] for s in segments)


def without_pauses(said: list[dict], segments: list[dict]) -> list[dict]:
    """The same parts without "um" and without long pauses. In the Shorts he cut himself he left alone every pause under
    0.6 seconds and most up to 0.9; trimming tighter than that turned his 6 cuts into 52."""
    words = [w for l in said for w in l["words"]]
    out: list[dict] = []
    for s in segments:
        inside = [w for w in words if s["start"] <= (float(w["start"]) + float(w["end"])) / 2 <= s["end"]]
        keep = [w for w in inside if _norm(w["word"]) not in ("um", "uh", "uhm", "erm")]
        if not keep:
            continue
        part = dict(s)
        if keep[0] is not inside[0]:
            part["start"] = round(float(keep[0]["start"]) - 0.04, 3)
        for a, b in zip(keep, keep[1:]):
            end, start = float(a["end"]), float(b["start"])
            um = inside.index(b) - inside.index(a) > 1
            if um or start - end > LONG_PAUSE:
                room = 0.05 if um else 0.2
                out.append({**part, "end": round(end + min(room, (start - end) / 2), 3)})
                part = {**part, "start": round(start - min(room, (start - end) / 2), 3)}
        if keep[-1] is not inside[-1]:
            part["end"] = round(float(keep[-1]["end"]) + 0.05, 3)
        out.append(part)
    return [s for s in out if s["end"] - s["start"] > 0.2]


def turns(said: list[dict]) -> list[list[int]]:
    """His answers: runs of his lines, ignoring a few words from someone else in the middle."""
    out: list[list[int]] = []
    for i, l in enumerate(said):
        if l["me"] is False:
            continue
        if out and sum(said[k]["end"] - said[k]["start"] for k in range(out[-1][-1] + 1, i)) < 4:
            out[-1].append(i)
        else:
            out.append([i])
    return [t for t in out if sum(said[i]["end"] - said[i]["start"] for i in t) >= 8]


def _drop_warm_up(text: str) -> str:
    """'Yeah, so I think first and foremost, let's establish…' starts at 'let's establish'."""
    m = re.match(r"(?:(?:yeah|yes|okay|ok|right|well|so|and|but|look|um|uh|i mean|you know|i think(?! that\b)|first and foremost|like)[,.]*\s+)+", text, re.I)
    rest = text[m.end():] if m else text
    return rest if len(rest.split()) >= 4 else text


def plain_cut(said: list[dict]) -> list[dict]:
    """The cut without any AI: his longest answers, whole and in order, until there is enough. The long answers are
    what he marked the moment for; the short ones around them are chat."""
    def length(t: list[int]) -> float:
        return sum(said[i]["end"] - said[i]["start"] for i in t)

    chosen: list[list[int]] = []
    for t in sorted(turns(said), key=length, reverse=True):
        if sum(map(length, chosen)) < ENOUGH_SEC and (not chosen or length(t) >= 15):
            chosen.append(t)
    chosen.sort()
    over = sum(map(length, chosen)) - MOST_SEC
    if len(chosen) > 1:  # too long together: the front of the first answer is where the last topic is still ending
        while over > 0 and len(chosen[0]) > 1:
            over -= length(chosen[0][:1])
            chosen[0] = chosen[0][1:]
    cut, total = [], 0.0
    for t in chosen:
        for i in t:
            total += said[i]["end"] - said[i]["start"]
            if total > MOST_SEC and cut:
                return cut
            cut.append({"line": i, "say": _drop_warm_up(said[i]["text"]) if i == t[0] else said[i]["text"]})
    return cut


PROMPT = """You are cutting one YouTube Short for Tevis, an investing YouTuber, from a livestream he hosts with other people.
He marked this conversation as: {names}

You write the final script using ONLY words he actually said. You may leave words out and you may move his lines into a
different order. You may not add, change or paraphrase a single word: every word is matched to the recording, and
anything he didn't say is thrown away.

How he cuts these himself:
- Only his own answers. {others}
- His reasoning stays whole. He removes his warm-ups ("Yeah, so I think first and foremost"), repeats, side remarks to the
  chat or the co-host, and points he makes twice. He keeps his numbers, dates and names.
- The first line makes sense to someone who never saw the stream: it says what this is about, with the company or topic
  named, and it is one of his strongest lines. It never starts with "that", "this", "they" or "it" pointing at something
  unsaid. If the best opening comes later in the recording, move it to the front.
- When he answers the same question again later, he joins the best parts so it plays as one argument.
- It ends on his verdict: what he thinks happens next, or what he would do. Nothing after it.
- One topic. Leave out anything about another company or question unless it supports this one.
- Every join must read as natural speech. Read your script back as one text before you answer.

Length: {length}
{examples}{lessons}
THE RECORDING. Lines with a number are his. Lines marked "other" are someone else, for context only.
{said}

Return ONLY JSON:
{{"title": "the Short's title, at most 45 characters, no emoji, no quotation marks",
 "ticker": "main ticker, or empty",
 "take": "his opinion in one sentence",
 "cut": [{{"line": 12, "say": "the exact words kept from line 12"}}, {{"line": 14, "say": "..."}}]}}
Use each line at most once. "say" is that line's own words, with the left-out words simply missing."""


def _numbered(said: list[dict]) -> str:
    out = []
    for i, l in enumerate(said):
        if l["me"] is False:
            text = l["text"]
            out.append(f"other: {text[:220]}{'…' if len(text) > 220 else ''}")
        else:
            out.append(f"[{i}] ({l['end'] - l['start']:.0f}s) {l['text']}")
    return "\n".join(out)


def prompt_for(said: list[dict], names: list[str], examples: list[str] = (), wrong: str = "", lessons: str = "") -> str:
    mine = sum(l["end"] - l["start"] for l in said if l["me"] is not False)
    known = any(l["me"] is not None for l in said)
    length = (f"{AIM_SEC[0]} to {AIM_SEC[1]} seconds. He talks for {mine:.0f} seconds here, so choose." if mine > AIM_SEC[1]
              else f"he only talks for {mine:.0f} seconds here, so keep nearly all of it. Never pad.")
    others = ("Nothing anyone else says." if known else
              "The voices couldn't be told apart here, so work out from the words who is answering, and leave out the co-host.")
    text = PROMPT.format(names=", ".join(names) or "(no name)", others=others, length=length, said=_numbered(said), lessons=lessons,
                         examples="".join(f"\nA CUT HE MADE HIMSELF, to show his taste:\n{e}\n" for e in examples))
    return f"{text}\n\nYour last answer had a problem: {wrong}\nFix that and answer again in the same JSON." if wrong else text


class PlanAway(Exception):
    """His Claude plan didn't answer, and this draft may not use a paid key instead."""


def plan_json(prompt: str, schema: dict, timeout_sec: int = 180) -> tuple[dict, str]:
    """An answer from his Claude plan and nothing else."""
    import cc_title_lab as tlab

    claude = tlab._find_cli_bin("claude", [load_config().get("claude_bin") or ""])
    if not claude or not tlab._is_claude_cli_logged_in(claude):
        raise PlanAway("Claude isn't signed in on this Mac.")
    try:
        return tlab._call_claude_cli_json(prompt, schema, claude, timeout_sec=timeout_sec)
    except Exception as e:  # over its limit, offline, too slow
        raise PlanAway(str(e)[:200]) from e


def ask_plan(prompt: str) -> tuple[dict, str]:
    data, model = plan_json(prompt, SCHEMA)
    if isinstance(data, dict) and isinstance(data.get("cut"), list) and data["cut"]:
        return data, model
    raise RuntimeError("The AI's answer had no cut in it.")


def ask(prompt: str) -> tuple[dict, str]:
    """The best AI he has set up: his Claude plan first (no extra cost), then his API keys."""
    import cc_title_lab as tlab

    cfg = load_config()
    keys = tlab._get_provider_keys(cfg)
    claude = tlab._find_cli_bin("claude", [cfg.get("claude_bin") or ""])
    tries: list[Callable[[], tuple[dict, str]]] = []
    if claude and tlab._is_claude_cli_logged_in(claude):
        tries.append(lambda: tlab._call_claude_cli_json(prompt, SCHEMA, claude, timeout_sec=180))
    if keys.get("claude"):
        tries.append(lambda: tlab._call_anthropic_api_json(prompt, keys["claude"], cfg.get("title_lab_claude_model") or ""))
    if keys.get("openai"):
        tries.append(lambda: tlab._call_openai_api_json(prompt, keys["openai"], cfg.get("title_lab_openai_model") or "gpt-4.1"))
    if keys.get("gemini"):
        tries.append(lambda: sh._call_shorts_gemini_json(prompt, keys["gemini"], models=["gemini-pro-latest", "gemini-2.5-pro", "gemini-flash-latest"],
                                                         thinking_budget=4096, temperature=0.3, timeout_sec=150))
    problem = "No AI is set up."
    for call in tries:
        try:
            data, model = call()
            if isinstance(data, dict) and isinstance(data.get("cut"), list) and data["cut"]:
                return data, model
            problem = "The AI's answer had no cut in it."
        except Exception as e:  # each service fails in its own way; the next one may work
            problem = re.sub(r"key=[\w-]+", "key=…", str(e))[:200]
            log.info("Live Short: one AI didn't answer: %s", problem)
    raise RuntimeError(problem)


SCHEMA = {
    "type": "object", "required": ["title", "cut"],
    "properties": {
        "title": {"type": "string"}, "ticker": {"type": "string"}, "take": {"type": "string"},
        "cut": {"type": "array", "items": {"type": "object", "required": ["line", "say"], "properties": {"line": {"type": "integer"}, "say": {"type": "string"}}}},
    },
}


def problem_with(cut: list[dict], segments: list[dict], said: list[dict]) -> str:
    """What is wrong with a cut, in words the AI can act on, or ""."""
    mine = sum(l["end"] - l["start"] for l in said if l["me"] is not False)
    used = [p.get("line") for p in cut if isinstance(p, dict)]
    theirs = [n for n in used if isinstance(n, int) and 0 <= n < len(said) and said[n]["me"] is False]
    if theirs:
        return "you used a line someone else said"
    total = seconds(without_pauses(said, segments))
    if total > MOST_SEC:
        return f"it runs {total:.0f} seconds. Take out the weakest points until it is under {AIM_SEC[1]}"
    if total < min(75, 0.55 * mine):
        return f"it is only {total:.0f} seconds. Keep more of his reasoning and numbers"
    return ""


def write(said: list[dict], names: list[str], sound: Optional[np.ndarray] = None, examples: list[str] = (),
          asker: Callable[[str], tuple[dict, str]] = ask, lessons: str = "") -> dict:
    """{"title", "ticker", "take", "segments", "engine", "note"}. Falls back to his whole answers when the AI can't help."""
    if not turns(said):
        raise ValueError("You barely talk in this one, so there is nothing to cut.")
    note, best = "", None
    wrong = ""
    try:
        for _ in range(2):
            data, model = asker(prompt_for(said, names, examples, wrong, lessons))
            cut = [p for p in data["cut"] if isinstance(p, dict)]
            cut = [p for p in cut if isinstance(p.get("line"), int) and 0 <= p["line"] < len(said) and said[p["line"]]["me"] is not False] if wrong else cut
            segments = segments_for([p for p in cut if not (isinstance(p.get("line"), int) and 0 <= p["line"] < len(said) and said[p["line"]]["me"] is False)], said, sound)
            wrong = problem_with(cut, segments, said)
            if segments and seconds(segments) >= LEAST_SEC and (best is None or not wrong):
                best = {"title": str(data.get("title") or ""), "ticker": str(data.get("ticker") or ""), "take": str(data.get("take") or ""),
                        "segments": segments, "engine": model}
            if not wrong:
                break
    except RuntimeError as e:
        note = f"No AI helped with this one ({e})"
    if best is None:
        segments = segments_for(plain_cut(said), said, sound)
        best = {"title": "", "ticker": "", "take": "", "segments": segments, "engine": "",
                "note": f"{note or 'The AI cut did not work out'}. This is your full answer, only trimmed."}
    if not best["segments"]:
        raise ValueError("Nothing usable was left after cutting.")
    return {"note": "", **best}


# ---------- Saving a draft ----------

LOOK = ("layout", "caption_style", "caption_font_size", "caption_letter_spacing", "caption_word_gap", "caption_y", "max_words_per_line", "color_look",
        "clean_voice", "motion_density", "matting_mode")


def preview(path: str, segments: list[dict], where: str, out: Path) -> str:
    """A small video of the cut itself, framed on him, so he can judge how it plays. "" when it couldn't be made."""
    args, graph = [], []
    for i, s in enumerate(segments):
        fade = float(s.get("fade") or 0.015)
        args += ["-ss", f"{s['start']:.3f}", "-t", f"{s['end'] - s['start']:.3f}", "-i", path]
        graph.append(f"[{i}:v]fps=30,scale=-2:720,setsar=1,setpts=PTS-STARTPTS[v{i}];[{i}:a]aresample=48000,asetpts=PTS-STARTPTS,"
                     f"afade=t=out:st={max(0.0, s['end'] - s['start'] - fade):.3f}:d={fade:.3f}[a{i}]")
    graph.append("".join(f"[v{i}][a{i}]" for i in range(len(segments))) + f"concat=n={len(segments)}:v=1:a=1[v][a]")
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:6]}.mp4")
    try:
        res = subprocess.run(["ffmpeg", "-y", "-v", "error", *args, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset",
                              "veryfast", "-crf", "24", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(part)],
                             capture_output=True, text=True, timeout=600)
        if res.returncode == 0 and part.is_file():
            _only_him(part, where)
            part.replace(out)
            return str(out)
        log.warning("Draft preview failed: %s", (res.stderr or "")[-200:])
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Draft preview failed: %s", e)
    finally:
        part.unlink(missing_ok=True)
    return ""


def _only_him(video: Path, where: str) -> None:
    """Reframe a preview on his own camera, through every layout of the stream. Leaves it as it is when that fails."""
    import cc_camera

    folder = video.with_name(video.stem + "_camera")
    try:
        folder.mkdir()
        him = cc_camera.follow(video, where, folder, ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-pix_fmt", "yuv420p"], only_him=True)
        if him:
            both = folder / "both.mp4"
            res = subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(him), "-i", str(video), "-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", str(both)],
                                 capture_output=True, text=True, timeout=300)
            if res.returncode == 0 and both.is_file():
                both.replace(video)
    except Exception as e:
        log.warning("Preview couldn't follow his camera: %s", e)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def usual_look() -> dict[str, Any]:
    """The look of the last Short he finished himself and brought in, so a draft comes out like his own."""
    with with_db() as conn:
        rows = conn.execute("SELECT spec_json FROM short_jobs WHERE source_kind = 'edited_short' ORDER BY created_at DESC LIMIT 1").fetchall()
    spec = json.loads(rows[0][0] or "{}") if rows else {}
    return {**{"layout": "presenter_cutout", "matting_mode": "rvm", "color_look": "look1", "caption_style": "clean_bold", "clean_voice": False},
            **{k: spec[k] for k in LOOK if spec.get(k) not in (None, "")}}


def past_cuts(limit: int = 1) -> list[str]:
    """Scripts of Shorts he cut by hand, to show the AI his taste."""
    with with_db() as conn:
        rows = conn.execute("SELECT spec_json FROM short_jobs WHERE source_kind = 'edited_short' ORDER BY created_at DESC LIMIT 12").fetchall()
    out = []
    for r in rows:
        spec = json.loads(r[0] or "{}")
        text = " ".join(str(w.get("word") or "").strip() for w in spec.get("words") or [])
        if spec.get("keep_full_cut") and 80 <= float(spec.get("duration_est_sec") or 0) <= 200 and len(text) > 500:
            out.append(text[:3500])
    return out[:limit]


def drafts(session_id: str) -> list[dict]:
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT id, title, lifecycle_stage, spec_json FROM short_jobs WHERE source_kind = ? AND source_id = ?",
                                         (SOURCE_KIND, session_id)).fetchall())
    return [{"id": r["id"], "title": r["title"], "stage": r["lifecycle_stage"], "clips": (json.loads(r["spec_json"] or "{}")).get("live_clips") or []} for r in rows]


def _clips(session_id: str) -> list[dict]:
    with with_db() as conn:
        return rows_to_list(conn.execute("SELECT id, session_id, note, start_seconds, end_seconds, status, raw_file, export_file, posted, rejected "
                                         "FROM clips WHERE session_id = ? AND COALESCE(rejected, 0) = 0", (session_id,)).fetchall())


def draft(session_id: str, clip_ids: list[str], say: Callable[[str], None] = lambda text: None, use_ai: bool = True, plan_only: bool = False) -> dict:
    """Make one draft from these clips and leave it with his Short ideas."""
    from cc_voice_id import who

    clips = [c for c in _clips(session_id) if c["id"] in set(clip_ids)]
    if not clips:
        raise FileNotFoundError("These clips aren't there any more.")
    clips.sort(key=lambda c: float(c["start_seconds"]))
    names = list(dict.fromkeys(str(c["note"] or "").strip() for c in clips if str(c["note"] or "").strip()))
    say("Joining the clips" if len(clips) > 1 else "Opening the clip")
    path = join(clips, APP_DIR / "sessions" / session_id / "joined")
    say("Writing down what was said")
    words = transcript(path, ", ".join(names))
    say("Finding your voice")
    said = lines(words, who(path))
    say("Choosing the cut")
    sound = _sound(path, 0, 24 * 3600)
    cut = write(said, names, sound, past_cuts(), asker=(ask_plan if plan_only else ask) if use_ai else _no_ai, lessons=rejects.lessons("cut"))
    say("Tidying the pauses")
    everything, cut["segments"], stutters = finish_cuts(path, [w for l in said for w in l["words"]], without_pauses(said, cut["segments"]))
    media = Path(path)  # the graphics and captions read this file again, so it keeps the names he'd want and one copy of a stutter
    sh._save_words_cache(media, media.with_name(f"{media.stem}.words.json"), everything, "mlx-whisper + wav2vec2-20ms")
    spec = spec_for(path, everything, cut, side(path, said), [c["id"] for c in clips])
    spec["stutters_removed"] = stutters
    spec["source_label"] = " + ".join(names)
    say("Making the preview")
    home = APP_DIR / "sessions" / session_id / "joined"
    spec["preview_video"] = preview(path, spec["segments"], spec["speaker_focus"], home / f"preview_{hashlib.sha1('|'.join(sorted(spec['live_clips'])).encode()).hexdigest()[:12]}.mp4")
    title = _title(cut["title"], names)
    waiting = next((d for d in drafts(session_id) if d["stage"] == "idea" and set(d["clips"]) == set(spec["live_clips"])), None)
    if waiting:  # made again: replaces the one he hasn't answered yet
        return sh.update_short_job(waiting["id"], title=title, ticker=cut["ticker"], spec=spec) or {}
    return sh.create_short_job(source_kind=SOURCE_KIND, source_id=session_id, ticker=cut["ticker"], title=title, layout=spec["layout"],
                               matting_mode=spec["matting_mode"], spec=spec, lifecycle_stage="idea")


def _no_ai(prompt: str) -> tuple[dict, str]:
    raise RuntimeError("AI is off")


def _title(text: str, names: list[str]) -> str:
    text = " ".join(str(text or "").replace('"', "").split())[:70]
    return text or (names[0][:1].upper() + names[0][1:] if names else "Livestream Short")


def finish_cuts(path: str, words: list[dict], segments: list[dict]) -> tuple[list[dict], list[dict], int]:
    """Stutters said once and no word cut off. The draft is still made when that can't be worked out."""
    try:
        return cc_cuts.finish(path, words, segments)
    except Exception as e:
        log.warning("Couldn't finish the cuts of a draft: %s", e)
        return words, segments, 0


def spec_for(path: str, words: list[dict], cut: dict, where: str, clip_ids: list[str]) -> dict:
    segments = cut["segments"]
    said = sh.remap_words_for_segments(words, segments)
    texts = re.split(r"(?<=[.?!])\s+", " ".join(str(w["word"]).strip() for w in said))
    return {
        **usual_look(), "source_video": path, "segments": segments, "original_segments": [dict(s) for s in segments], "words": said,
        "duration_est_sec": round(seconds(segments), 2), "speaker_focus": where, "banner": {}, "beats": [], "take_summary": cut["take"],
        "draft_note": cut["note"], "hook_line": texts[0], "closing_line": texts[-1], "editorial_engine": cut["engine"] or "no AI", "live_clips": clip_ids, "keep_full_cut": True,
        "cuts_finished": cc_cuts.signature(segments),
        "layout_chosen": True,  # his own look, so the AI doesn't pick another one
    }


# ---------- What the screen shows, and the queue ----------

def plan(session_id: str) -> list[dict]:
    """The conversations in this stream and what has been made from them."""
    made = drafts(session_id)
    out = []
    for g in groups(_clips(session_id)):
        ids = [c["id"] for c in g]
        mine = [d for d in made if set(d["clips"]) & set(ids)]
        out.append({
            "clips": ids, "names": [str(c["note"] or "Untitled clip") for c in g], "start": g[0]["start_seconds"],
            "seconds": max(c["end_seconds"] for c in g) - g[0]["start_seconds"], "ready": all(c["status"] in ("exported", "ready") for c in g),
            "drafts": [{"id": d["id"], "title": d["title"], "stage": d["stage"]} for d in mine],
        })
    return out


_ai_seen: dict[str, Any] = {}


def ai_in_use() -> dict[str, str]:
    """Who would write the cuts and what one costs, for the screen."""
    import cc_title_lab as tlab

    if time.time() - _ai_seen.get("at", 0) > 600:
        cfg = load_config()
        keys = tlab._get_provider_keys(cfg)
        claude = tlab._find_cli_bin("claude", [cfg.get("claude_bin") or ""])
        name = next((n for k, n in (("claude", "Claude"), ("openai", "OpenAI"), ("gemini", "Gemini")) if keys.get(k)), "")
        if claude and tlab._is_claude_cli_logged_in(claude):
            _ai_seen.update(name="your Claude plan", cost="no extra cost")
        else:
            _ai_seen.update(name=f"your {name} key" if name else "", cost="usually under 10 cents each" if name else "")
        _ai_seen["at"] = time.time()
    return {"name": _ai_seen["name"], "cost": _ai_seen["cost"]}


def running(session_id: str) -> Optional[dict]:
    with sh._MINE_TASKS_LOCK:
        mine = [t for t in sh._MINE_TASKS.values() if t.get("source_kind") == SOURCE_KIND and t.get("target_id") == session_id]
        return dict(max(mine, key=lambda t: t["started_at"])) if mine else None


def start(session_id: str, wanted: list[list[str]], use_ai: bool = True, plan_only: bool = False) -> str:
    """Make these drafts one after another in the background. Returns a task id for /api/shorts/mine-tasks."""
    now = running(session_id)
    if now and now["status"] == "running":
        return now["task_id"]
    task = {"task_id": f"live_{uuid.uuid4().hex[:10]}", "source_kind": SOURCE_KIND, "target_id": session_id, "status": "running",
            "message": "Waiting for another job to finish", "started_at": time.time(), "result": None, "error": "", "wanted": wanted, "now": []}
    with sh._MINE_TASKS_LOCK:
        sh._prune_finished_tasks()
        sh._MINE_TASKS[task["task_id"]] = task

    def work() -> None:
        made, failed = [], []
        with _RUN_LOCK, sh._MINE_EXEC_LOCK:
            for n, ids in enumerate(wanted, 1):
                head = f"{n} of {len(wanted)}: " if len(wanted) > 1 else ""
                task["now"] = ids

                def say(text: str) -> None:
                    task["message"] = head + text

                try:
                    with cc_work.work("Short draft from a stream", session_id):
                        made.append(draft(session_id, ids, say, use_ai, plan_only)["id"])
                except PlanAway as e:  # the others would get the same answer
                    log.warning("Live Shorts are waiting for the Claude plan: %s", e)
                    failed += [{"clips": w, "why": f"Your Claude plan didn't answer. {e}"[:240], "plan": True} for w in wanted[n - 1:]]
                    break
                except Exception as e:  # one bad clip must not stop the others
                    log.warning("Live Short from %s failed: %s", ids, e)
                    failed.append({"clips": ids, "why": str(e)[:240]})
        task["result"] = {"made": made, "failed": failed}
        done = f"{len(made)} draft{'' if len(made) == 1 else 's'} ready in Shorts ideas"
        task.update(status="done" if made or not failed else "error", message=done if made else "No draft was made", error="" if made else (failed[0]["why"] if failed else ""))

    threading.Thread(target=work, daemon=True, name="live-shorts").start()
    return task["task_id"]


def unused_joins(older_than: float) -> list[Path]:
    """Joined recordings (and previews) no Short needs any more: every Short made from them is posted or got a no, and that was a while ago."""
    out = []
    files = [f for f in (APP_DIR / "sessions").glob("*/joined/*.mp4") if not f.is_symlink() and f.stat().st_mtime < older_than]
    if not files:
        return out
    with with_db() as conn:
        rows = rows_to_list(conn.execute("SELECT id, spec_json, lifecycle_stage, strftime('%s', updated_at) AS at FROM short_jobs WHERE source_kind = ?", (SOURCE_KIND,)).fetchall())
    needed: set[str] = set()
    unanswered = rejects.timed_out()
    for r in rows:
        if r["lifecycle_stage"] not in ("posted", "passed") or r["id"] in unanswered or float(r["at"] or 0) >= older_than:
            spec = json.loads(r["spec_json"] or "{}")
            needed |= {str(spec.get("source_video") or ""), str(spec.get("preview_video") or "")}
    return [f for f in files if str(f) not in needed]
