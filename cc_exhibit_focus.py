"""Find what Tevis is reading on one of his exhibits, so the camera can move to it.

The page is read on this Mac with Apple's own text recognition: nothing is uploaded and nothing is installed.
A place is only returned when it is clear. An unclear match returns nothing, and the exhibit stays whole.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

_OCR = r"""
ObjC.import('Vision'); ObjC.import('Foundation');
function run(argv) {
  const h = $.VNImageRequestHandler.alloc.initWithURLOptions($.NSURL.fileURLWithPath(argv[0]), $({}));
  const r = $.VNRecognizeTextRequest.alloc.init; r.recognitionLevel = 0; r.usesLanguageCorrection = false;
  h.performRequestsError($([r]), null);
  const box = (b) => [b.origin.x, 1 - b.origin.y - b.size.height, b.size.width, b.size.height].map((v) => +v.toFixed(4)), out = [];
  for (let i = 0; i < r.results.count; i++) {
    const o = r.results.objectAtIndex(i), t = o.topCandidates(1).objectAtIndex(0), s = ObjC.unwrap(t.string), words = [];
    for (const m of s.matchAll(/\S+/g)) {
      const w = t.boundingBoxForRangeError($.NSMakeRange(m.index, m[0].length), null);
      words.push({ t: m[0], b: box(w.boundingBox) });
    }
    out.push({ t: s, b: box(o.boundingBox), words });
  }
  return JSON.stringify(out);
}
"""

_COMMON = set("a an and are as at be been but by for from had has have he her his i if in is it its just let me my of on or our "
              "she so that the their them there these they this those to was we were what when which who will with you your about "
              "now well like really very actually basically going know look right think said say says".split())
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9, "t": 1e12, "trillion": 1e12}
_NUM = re.compile(r"[-−–(]?[$€£]?(\d[\d,]*(?:\.\d+)?)(%|[kmbt]\b)?", re.I)


def read_page(path: str | Path, timeout: float = 30) -> list[dict]:
    """Every line of text on the image, with the box of each word as fractions of the page. [] if it can't be read."""
    try:
        r = subprocess.run(["osascript", "-l", "JavaScript", "-", str(path)], input=_OCR, capture_output=True, text=True, timeout=timeout)
        return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def _plain(w: str) -> str:
    w = re.sub(r"[^a-z0-9.%]", "", w.lower().replace("’", "'")).strip(".")
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def _spoken_numbers(words: list[dict]) -> list[dict]:
    out = []
    for i, w in enumerate(words):
        text, end = str(w.get("word", "")).strip(), i
        # Speech to text writes "$1.5 billion" as "$1" ".5" "billion".
        while end + 1 < len(words) and re.match(r"^\s*\.\d", str(words[end + 1].get("word", ""))) and re.search(r"\d$", text):
            end += 1
            text += str(words[end]["word"]).strip()
        m = _NUM.search(text)
        if not m or str(w.get("word", "")).strip().startswith("."):
            continue
        num, after = m.group(1).replace(",", ""), [re.sub(r"\W", "", str(x.get("word", "")).lower()) for x in words[end + 1:end + 2]]
        pct = m.group(2) == "%" or text.endswith("%") or str((words[end + 1:end + 2] or [{}])[0].get("word", "")).strip()[:1] == "%" or after[:1] == ["percent"]
        scale = _SCALE.get((m.group(2) or "").lower()) or _SCALE.get((after or [""])[0], 1)
        out.append({"v": float(num), "scale": 1 if pct else scale, "pct": pct, "step": 10 ** -len(num.partition(".")[2]), "at": float(w.get("start") or 0),
                    "digits": len(num.replace(".", "").strip("0"))})
    return out


def _page_scale(lines: list[dict]) -> float:
    t = " ".join(l["t"] for l in lines).lower()
    return 1e6 if re.search(r"\bmillions?\b|\$ ?m\b", t) else 1e9 if re.search(r"\bbillions?\b|\$ ?b\b", t) else 1e3 if "thousands" in t else 1


def _union(boxes: list[list[float]]) -> list[float]:
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    return [round(v, 4) for v in (x, y, max(b[0] + b[2] for b in boxes) - x, max(b[1] + b[3] for b in boxes) - y)]


def with_bar(path: str | Path, box: list[float]) -> list[float]:
    """Stretch the box of a chart label over the bar standing under it, if there is one."""
    from PIL import Image

    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((1200, 1200))
        W, H = im.size
        px = im.load()

    def at(i, j):
        return px[min(W - 1, max(0, i)), min(H - 1, max(0, j))]

    def far(a, b):
        return sum(abs(i - j) for i, j in zip(a, b))

    x, top = int((box[0] + box[2] / 2) * W), int((box[1] + box[3]) * H)
    back = at(x, int(box[1] * H) - 3)
    y = next((j for j in range(top, top + int(0.03 * H)) if far(at(x, j), back) > 90 and far(at(x, j), at(x, j + 4)) < 30), None)
    if y is None:
        return box
    fill, end, miss = at(x, y + 4), y, 0
    for j in range(y, H):
        if far(at(x, j), fill) < 45:
            end, miss = j, 0
        else:
            miss += 1
            if miss > 0.035 * H:
                break
    left = right = x
    while left > 0 and far(at(left - 1, y + 4), fill) < 45:
        left -= 1
    while right < W - 1 and far(at(right + 1, y + 4), fill) < 45:
        right += 1
    if end - y < 0.02 * H or right - left > 0.12 * W:
        return box
    return _union([box, [left / W, y / H, (right - left + 1) / W, (end - y + 1) / H]])


def _number_focus(lines: list[dict], words: list[dict]) -> list[dict]:
    unit, page = _page_scale(lines), []
    for l in lines:
        toks = l["words"]
        if len(toks) > 4:
            continue
        for w in toks:
            m = _NUM.fullmatch(w["t"].strip("()+*"))
            if m:
                pct = m.group(2) == "%"
                page.append({"v": float(m.group(1).replace(",", "")) * (1 if pct else _SCALE.get((m.group(2) or "").lower(), unit)), "pct": pct, "b": w["b"], "t": w["t"]})
    # The scale down the side of a chart is not a data point: three or more numbers in one straight column.
    def axis(p):
        same = [q for q in page if abs((q["b"][0]) - p["b"][0]) < 0.004 or abs(q["b"][0] + q["b"][2] - p["b"][0] - p["b"][2]) < 0.004]
        ys = sorted(q["b"][1] for q in same)
        gaps = [b - a for a, b in zip(ys, ys[1:])]
        return p["b"][0] > 0.8 and len(ys) >= 3 and max(gaps) - min(gaps) < 0.02
    page, out = [p for p in page if not axis(p)], []
    for n in _spoken_numbers(words):
        if n["digits"] < 2 and not n["pct"]:
            continue
        want, slack = n["v"] * n["scale"], n["step"] * n["scale"] / 2 * 1.0001
        near = [p for p in page if p["pct"] == n["pct"] and abs(p["v"] - want) <= slack]
        exact = [p for p in near if abs(p["v"] - want) < 1e-6 * max(1, abs(want))]
        hits = exact or near
        # One place on the page, or the same bar labelled twice.
        if hits and max(p["b"][0] for p in hits) - min(p["b"][0] for p in hits) < 0.015:
            top = min(hits, key=lambda p: p["b"][1])
            out.append({"at": n["at"], "kind": "number", "text": top["t"], "boxes": [top["b"]], "score": 1.0})
    return out


def _phrase_focus(lines: list[dict], words: list[dict]) -> list[dict]:
    page = [{"k": _plain(w["t"]), "b": w["b"], "line": i, "t": w["t"]} for i, l in enumerate(lines) if len(l["words"]) >= 5 for w in l["words"]]
    said = [{"k": _plain(str(w.get("word", ""))), "at": float(w.get("start") or 0)} for w in words]
    P = [i for i, w in enumerate(page) if w["k"] and w["k"] not in _COMMON]
    S = [i for i, w in enumerate(said) if w["k"] and w["k"] not in _COMMON]
    # Longest run of the same content words in the same order, allowing small gaps on both sides.
    best: dict[tuple[int, int], tuple[float, list]] = {}
    for a, si in enumerate(S):
        for b, pi in enumerate(P):
            if said[si]["k"] != page[pi]["k"]:
                continue
            top = (0.0, [])
            for da in range(1, 6):
                for db in range(1, 5):
                    prev = best.get((a - da, b - db))
                    if prev and prev[0] - 0.25 * (da + db - 2) > top[0]:
                        top = (prev[0] - 0.25 * (da + db - 2), prev[1])
            best[(a, b)] = (top[0] + 1, top[1] + [(si, pi)])
    def sentences(path):
        part = [path[0]]
        for prev, cur in zip(path, path[1:]):
            if any(re.search(r"[.?!][\"”’)]?$", page[i]["t"]) for i in range(prev[1], cur[1])):
                yield part
                part = []
            part.append(cur)
        yield part

    runs, used = [], set()
    for score, path in sorted(best.values(), key=lambda v: -v[0]):
        if score < 3 or any(p in used for _, p in path):
            continue
        used.update(range(path[0][1] - 1, path[-1][1] + 2))
        runs += [part for part in sentences(path) if len(part) >= 3]
    # Three matching words are only enough beside a longer match on the same page.
    if not any(len(run) >= 4 for run in runs):
        return []
    out = []
    for path in runs:
        lo, hi = path[0][1], path[-1][1]
        rows: dict[int, list] = {}
        for w in page[lo:hi + 1]:
            rows.setdefault(w["line"], []).append(w["b"])
        out.append({"at": said[path[0][0]]["at"], "end": said[path[-1][0]]["at"], "kind": "text", "text": " ".join(w["t"] for w in page[lo:hi + 1]),
                    "boxes": [_union(b) for _, b in sorted(rows.items())], "score": float(len(path))})
    return out


def find_focus(lines: list[dict], words: list[dict], start: float = 0.0, limit: int = 3, path: str | Path = "") -> list[dict]:
    """The places he reads, in the order he says them. Times are seconds after `start`."""
    text, nums = _phrase_focus(lines, words), _number_focus(lines, words)
    found = sorted(text or nums, key=lambda f: -f["score"])[:limit]
    out: list[dict] = []
    for f in sorted(found, key=lambda f: f["at"]):
        if out and out[-1]["boxes"] == f["boxes"]:
            continue
        if path and f["kind"] == "number":
            f = {**f, "boxes": [with_bar(path, f["boxes"][0])]}
        out.append({**f, "at": round(max(0.0, f["at"] - start), 2), **({"end": round(f["end"] - start, 2)} if "end" in f else {})})
    return out
