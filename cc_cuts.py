"""Makes the cuts in a Short sound finished: a stuttered word is kept once, and a word is never cut off as it ends.

The transcript hides most stutters ("or or" comes out as "or"), so the sound is also written down letter by letter by the
word-timing model that is already on this Mac. Nothing here uses AI services.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from typing import Any, Callable, Optional

import numpy as np

import cc_align
from cc_log import log

RATE = 16000
SMALL = set("""a an the to of in on at for from with by and or but if so as is are was were be been it it's its i i'm i've i'd you you're he he's she we we're
they they're this these those there there's my your his our their not can could would will should do does don't have has what when where who which how why because than then into about just""".split())
MEANT = set("very really so no yes yeah bye had that many much way long far big go more again now never wait hey ha blah knock super ever over".split())
STOPS = re.compile(r"[.?!]$")
LEAST = 0.25   # no piece of the cut gets shorter than this
RING = 0.07    # how long the last sound may ring out after a cut


def _plain(word: Any) -> str:
    return re.sub(r"[^a-z0-9$%']+", "", str(word or "").lower()).strip("'")


def _load(path: str, start: float, end: float) -> np.ndarray:
    done = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{end - max(0.0, start):.3f}", "-i", path,
                          "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, timeout=120)
    if done.returncode:
        raise RuntimeError(done.stderr.decode(errors="replace")[-200:])
    return np.frombuffer(done.stdout, "float32")


class Sound:
    """How loud it is, in dB every 10 ms, for the stretch from `start`."""

    def __init__(self, wave: np.ndarray, start: float):
        self.wave, self.start = wave, max(0.0, start)
        n = RATE // 100
        frames = wave[: len(wave) // n * n].reshape(-1, n)
        level = 20 * np.log10(np.sqrt((frames.astype("float64") ** 2).mean(1)) + 1e-6) if len(frames) else np.array([-120.0])
        self.db = np.convolve(np.pad(level, 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
        quiet, voice = np.percentile(self.db, 5), np.percentile(self.db, 80)
        self.still = quiet + 0.45 * max(0.0, voice - quiet)  # below this nothing is being said

    def at(self, a: float, b: float) -> np.ndarray:
        i = max(0, min(len(self.db) - 1, int(round((a - self.start) * 100))))
        return self.db[i: max(i + 1, int(round((b - self.start) * 100)))]

    def unfinished(self, t: float) -> bool:
        """Whether a cut here lands in the middle of a sound, instead of in the dip after a word."""
        level = float(self.at(t - 0.01, t + 0.02).min())
        return level > self.still and float(self.at(t - 0.08, t).max()) - level < 22

    def quietest(self, a: float, b: float, last: bool = False) -> tuple[float, float]:
        """(when, how loud) at the quietest moment between a and b."""
        x = self.at(a, b)
        k = np.flatnonzero(x <= x.min() + 1.5)
        return max(a, min(max(a, b), a + (k[-1] if last else k[0]) * 0.01 + 0.005)), float(x.min())


def _repeats(texts: list[str], plain: list[str]) -> list[tuple[int, int, int]]:
    """Stutters as (first word, words in the phrase, times said)."""
    out, i = [], 0
    while i < len(plain):
        for size in (3, 2, 1):
            phrase = plain[i:i + size]
            if len(phrase) < size or not all(phrase) or any(re.search(r"\d", w) for w in phrase):
                continue
            times = 1
            while plain[i + times * size:i + (times + 1) * size] == phrase:
                times += 1
            if times == 1:
                continue
            between = [texts[i + (k + 1) * size - 1] for k in range(times - 1)]
            if any(STOPS.search(t) for t in between) or phrase[0] in MEANT:
                continue
            if phrase[0] in SMALL or (size == 1 and not any(t.endswith(",") for t in between)):
                out.append((i, size, times))
                i += times * size - 1
                break
        i += 1
    return out


def _best(options: list[tuple[int, float, float]], sound: Sound) -> tuple[int, float, float]:
    """Of several ways to take the repeats out, the one that cuts where it is quietest: (which copy stays, from, to)."""
    return min(options, key=lambda o: sum(max(float(sound.at(t - 0.01, t + 0.01).mean()), sound.still) for t in o[1:]))


Cut = tuple[float, float, set[int], dict[int, tuple[float, float]]]  # from, to, words that go with it, words whose other copy stays


def _said_twice(words: list[dict], sound: Sound) -> list[Cut]:
    """Stutters the transcript shows."""
    gone: list[Cut] = []
    texts = [str(w["word"]).strip() for w in words]
    for i, size, times in _repeats(texts, [_plain(t) for t in texts]):
        first, end = i, i + size * times
        before = words[i - 1]["end"] if i else words[i]["start"] - 0.05
        after = words[end]["start"] if end < len(words) else words[end - 1]["end"] + 0.05
        copies = [(words[first + k * size]["start"], words[first + (k + 1) * size - 1]["end"]) for k in range(times)]
        leave_first = (0, sound.quietest(copies[0][1] - 0.01, max(copies[0][1] + 0.01, copies[1][0]))[0],
                       sound.quietest(min(after - 0.01, max(copies[-1][1], after - 0.12)), after, last=True)[0])
        leave_last = (times - 1, sound.quietest(min(before, copies[0][0] - 0.01), copies[0][0], last=True)[0],
                      sound.quietest(max(copies[-2][1], copies[-1][0] - 0.12), copies[-1][0], last=True)[0])
        extra = after - copies[-1][1] > 0.12 and int((sound.at(copies[-1][1] + 0.03, after - 0.03) > sound.still).sum()) >= 3
        # A sound left between the last copy and the next word is one more try that the transcript didn't write down.
        stays, a, b = leave_first if extra else _best([leave_first, leave_last], sound)
        if b - a > 0.03:
            gone.append((a, b, {k for k in range(first, end) if not first + stays * size <= k < first + (stays + 1) * size}, {}))
    return gone


def _heard_twice(words: list[dict], heard: list[dict], sound: Sound) -> list[Cut]:
    """Stutters only the sound shows."""
    gone: list[Cut] = []
    for a, b, c in zip(heard, heard[1:], heard[2:]):
        w = _plain(a["word"])
        if w != _plain(b["word"]) or w not in SMALL or min(a["sure"], b["sure"]) < 0.6 or b["start"] - a["end"] > 1.2:
            continue
        near = [i for i, x in enumerate(words) if x["start"] < b["end"] + 0.08 and x["end"] > a["start"] - 0.08 and _plain(x["word"]) == w]
        inside = [x for x in words if a["end"] - 0.02 < (x["start"] + x["end"]) / 2 < b["start"] + 0.02 and _plain(x["word"]) != w]
        if len(near) != 1 or inside:
            continue  # both copies are written down, or the two hearings don't agree
        cut_a = sound.quietest(a["start"] - 0.08, a["start"] + 0.01, last=True)[0]
        cut_b = sound.quietest(max(a["end"], b["start"] - 0.1), b["start"] + 0.01, last=True)[0]
        cut_c = sound.quietest(a["end"] - 0.01, max(a["end"] + 0.01, min(b["start"], a["end"] + 0.1)))[0]
        cut_d = sound.quietest(max(b["end"], c["start"] - 0.1), max(b["end"] + 0.01, c["start"] + 0.01), last=True)[0]
        stays, x, y = _best([(1, cut_a, cut_b), (0, cut_c, cut_d)], sound)
        if 0.05 < y - x < 1.5:
            keep = b if stays else a
            gone.append((x, y, set(), {near[0]: (keep["start"], max(keep["end"], keep["start"] + 0.06))}))
    return gone


def signature(segments: list[dict]) -> str:
    return hashlib.sha1(json.dumps([[round(float(s["start"]), 2), round(float(s["end"]), 2)] for s in segments]).encode()).hexdigest()[:12]


def finish(path: str, words: list[dict], segments: list[dict], stutters: bool = True,
           listen: Optional[Callable[[np.ndarray, float], list[dict]]] = None) -> tuple[list[dict], list[dict], int]:
    """(words, segments, stutters taken out), all in the recording's own time. `words` are the ones the Short uses."""
    listen = listen or cc_align.hear
    words = [dict(w, start=float(w["start"]), end=float(w["end"])) for w in words]
    out: list[dict] = []
    drop: set[int] = set()
    count = 0
    for s in segments:
        a, b = float(s["start"]), float(s["end"])
        wave = _load(path, a - 0.4, b + 0.4)
        if len(wave) < RATE // 5:
            out.append(dict(s))
            continue
        sound = Sound(wave, a - 0.4)
        here = [i for i, w in enumerate(words) if a <= (w["start"] + w["end"]) / 2 <= b]
        gone: list[Cut] = []
        if stutters and here:
            mine = [words[i] for i in here]
            gone = _said_twice(mine, sound)
            try:
                heard = listen(wave, sound.start)
            except Exception as e:  # the model isn't there: the stutters in the transcript are still taken out
                log.warning("Couldn't listen for stutters: %s", e)
                heard = []
            gone += _heard_twice(mine, heard, sound)
        parts, at = [], a
        for x, y, lost, moved in sorted(gone, key=lambda g: g[0]):
            before, after = x - at, b - y
            if y <= at or not (before >= LEAST or before < 0.12) or not (after >= LEAST or after < 0.12):
                continue  # it would leave a scrap too short to be heard
            if before >= LEAST:
                parts.append((at, x))
            at, b = y, (x if after < 0.12 else b)
            count += 1
            drop.update(here[i] for i in lost)
            for i, (start, end) in moved.items():
                words[here[i]].update(start=start, end=end)
        if at < b:
            parts.append((at, b))
        for k, (x, y) in enumerate(parts):
            piece = {**{key: v for key, v in s.items() if key != "fade"}, "start": round(x, 3), "end": round(y, 3)}
            if k:
                piece["role"] = "story"
            nxt = next((w for w in words if (w["start"] + w["end"]) / 2 > y), None)
            if sound.unfinished(y):  # he talks straight on: let the last sound ring out
                room = min(RING, ((nxt["start"] + nxt["end"]) / 2 - 0.01 - y) if nxt else RING)
                if room > 0.01:
                    piece["end"] = round(y + room, 3)
                    piece["fade"] = round(room + 0.02, 3)
            out.append(piece)
    return [w for i, w in enumerate(words) if i not in drop], out, count


def _to_source(t: float, segments: list[dict]) -> float:
    for s in segments:
        d = float(s["end"]) - float(s["start"])
        if t <= d or s is segments[-1]:
            return float(s["start"]) + min(t, d)
        t -= d
    return t


def _to_short(t: float, segments: list[dict]) -> float:
    """Where a moment of the recording plays in the Short; a moment that was cut lands on the cut."""
    at = 0.0
    best: Optional[tuple[float, float]] = None
    for s in segments:
        a, b = float(s["start"]), float(s["end"])
        if a <= t <= b:
            return at + t - a
        for edge, place in ((a, at), (b, at + b - a)):
            if best is None or abs(edge - t) < best[0]:
                best = (abs(edge - t), place)
        at += b - a
    return best[1] if best else t


def finish_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """The fields of a saved Short that change once its cuts are finished; {} when there is nothing to do.

    Graphics and captions move along with the cuts. A Short is only looked at again after its cuts change."""
    import cc_shorts as sh

    segments = [dict(s) for s in spec.get("segments") or [] if float(s["end"]) - float(s["start"]) > sh.MIN_STITCH_SEGMENT_SEC]
    said = spec.get("words") or []
    if not segments or not said or spec.get("cuts_finished") == signature(segments):
        return {}
    words = []
    for w in said:  # his own spelling fixes are in these, so they are used rather than the transcript
        mid = _to_source((float(w["start"]) + float(w["end"])) / 2, segments)
        half = (float(w["end"]) - float(w["start"])) / 2
        words.append({**w, "start": round(mid - half, 3), "end": round(mid + half, 3)})
    words, new, count = finish(str(spec["source_video"]), words, segments, stutters=not spec.get("cut_by_hand"))
    total = round(sum(s["end"] - s["start"] for s in new), 2)

    def moved(t: Any) -> float:
        return round(min(total, _to_short(_to_source(float(t), segments), new)), 3)

    old_total = sum(float(s["end"]) - float(s["start"]) for s in segments)
    beats = []
    for b in spec.get("beats") or []:
        end = float(b.get("end") or 0)
        beats.append({**b, "start": moved(b.get("start") or 0), "end": total if end >= old_total - 0.05 else moved(end)})
    return {"segments": new, "original_segments": [dict(s) for s in new], "words": sh.remap_words_for_segments(words, new), "beats": beats,
            "duration_est_sec": total, "cuts_finished": signature(new), "stutters_removed": count}
