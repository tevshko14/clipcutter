"""
Graphics director v2 (ENGINE_SPEC.md, Part 2). Off unless `motion_director_version` is "v2".

One plan for the whole video: a model reads all of it and proposes moments, code picks which ones get a
graphic at the pace Tevis likes (about one every 12 seconds, as v1 gives him), the model designs the chosen
set together, the fact lock checks it, and the model looks at a still of each graphic before Tevis does.

Every model call goes through `ask(step, prompt, images)` so tests can stand in for the model.
"""
from __future__ import annotations

import base64
import io
import json
import re
import subprocess
import time
import urllib.error
import urllib.request
from bisect import bisect_right
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import cc_factlock as factlock
import cc_labels as labels
import cc_motion as mot
import cc_speech_sync as speech_sync
from cc_edit_lessons import DELETED_NOTE, often_deleted
from cc_log import log

PROMPT_VERSION = "v2.1"
# Gemini Helium has a free tier. Carbon and Neon don't.
DEFAULT_MODELS = {"gemini": "gemini-helium", "anthropic": "claude-opus-5-6"}

# Fields each signature design may fill in. Anything else (badges, fake report covers, bullets) is dropped.
_FIELDS = {
    "stock_price_trace": {"ticker", "companyName", "timeframe"},
    "stat_hero": {"pill", "prefix", "statNumber", "suffix", "statUnit", "sentiment"},
    "news_callout": {"sourcePill", "headline", "highlight", "snippet", "sentiment"},
    "revenue_bars": {"pill", "title", "subtitle", "positive", "bars"},
    "metric_compare": {"pill", "title", "leftTitle", "leftValue", "rightTitle", "rightValue"},
    "timeline_milestones": {"pill", "title", "events"},
    "lower_third_stat": {"kicker", "ticker", "headline", "subline", "sentiment"},
    "money_flow": {"title", "turn", "hub", "hubNote", "parties"},
    "price_math": {"title", "today", "shares", "cases"},
    "beat_bar": {"title", "label", "expected", "actual", "expectedLabel", "actualLabel"},
    "company_slice": {"title", "sharesBefore", "sharesAfter", "beforeLabel", "afterLabel", "change", "direction"},
    "pip_stat_frame": {"ticker", "kicker", "title", "heroValue", "heroLabel", "sentiment", "metrics"},
    "pip_bullets_frame": {"ticker", "kicker", "title", "items"},
    "pip_versus_frame": {"ticker", "kicker", "title", "leftLabel", "rightLabel", "rows"},
    "pip_chart_frame": {"ticker", "companyName", "timeframe", "headline", "callout"},
    "checklist_overlay": {"pill", "items"},
    "risk_alert_overlay": {"kicker", "ticker", "headline", "detail", "severity"},
    "stock_drawdown_chart": {"ticker", "companyName", "timeframe"},
    "quote_highlight": {"source", "beforeText", "highlightText", "afterText"},
    "exec_quote_card": {"speaker", "role", "source", "ticker", "quote", "highlightPhrase"},
    "agenda_roadmap": {"heading", "items"},
    "ecosystem_flywheel": {"kicker", "title", "nodes", "cycleNote"},
    "earnings_scorecard": {"ticker", "quarter", "metrics", "headlineNote"},
    "waterfall_bridge": {"kicker", "ticker", "title", "unit", "steps", "summaryNote"},
    "valuation_ladder": {"kicker", "title", "columns", "rows"},
    "scenario_projector": {"kicker", "ticker", "title", "horizon", "currentPrice", "scenarios"},
    "bull_bear_matrix": {"kicker", "ticker", "title", "bullPoints", "bearPoints", "verdictNote"},
    "portfolio_allocation": {"kicker", "title", "actionBadge", "slices"},
    "geo_map_story": {"kicker", "ticker", "title", "subtitle", "region", "stops", "routes"},
    "time_rewind": {"targetDate", "ticker", "companyName", "priceText", "subLabel"},
}
_ROW_FIELDS = {"bars": {"label", "value", "display", "highlight"}, "events": {"date", "title", "sentiment"},
               "parties": {"name", "sub", "gives", "note", "planned", "returns"},
               "cases": {"name", "revenue", "margin", "eps", "multiple", "price"},
               "items": {"text", "positive", "title", "subtitle"},
               "metrics": {"label", "value", "highlight", "actual", "estimate", "delta", "status"},
               "rows": {"metric", "leftVal", "rightVal", "winner", "ticker", "name", "values", "highlight"},
               "nodes": {"title", "subtitle", "metric"}, "steps": {"label", "value", "display", "kind"},
               "scenarios": {"tier", "target", "upside", "assumption", "highlight"}, "slices": {"label", "weight", "note"},
               "stops": {"name", "lat", "lon", "metric", "detail", "sentiment"}, "routes": {"from", "to", "label"}}

# density -> (seconds of kept video per graphic, most of the video covered, least time between two graphics).
# "high" is what Tevis's last 12 videos had with v1: one every 9 to 14 seconds, up for 51% to 75% of the video.
# It aims a little higher than that because some graphics don't pass their checks.
_PACE = {"balanced": (32.0, 0.40, 4.0), "high": (11.0, 0.68, 1.5)}
HOOK_SEC, HOOK_MAX = 60.0, 6
MIN_SEC, MAX_SEC = 5.6, 9.0  # normalize_and_enrich_cues() stretches anything under 5.5
MAX_CANDIDATES = 120
# Moments he needs a while to explain, where the graphic builds as he talks.
LONG_KINDS = {"money": "money_flow", "target": "price_math"}


class DirectorError(RuntimeError):
    """The run cannot finish. The message is shown to Tevis; the previous plan is left alone."""


# ---------- Model calls ----------

def call_model(provider: str, api_key: str, model: str, prompt: str, images: Iterable[bytes] = (),
               timeout: float = 1200.0) -> tuple[str, dict]:
    """One JSON answer from the chosen model, with thinking on. Never falls back to another model."""
    encoded = [base64.b64encode(i).decode("ascii") for i in images]
    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        headers = {"x-goog-api-key": api_key}
        body: dict = {
            "contents": [{"role": "user", "parts": [
                *({"inline_data": {"mime_type": "image/jpeg", "data": d}} for d in encoded), {"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 65536,
                                 "thinkingConfig": {"thinkingLevel": "HIGH"}},
        }
    elif provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
        body = {
            "model": model, "max_tokens": 64000,
            "thinking": {"type": "adaptive"}, "output_config": {"effort": "high"},
            "messages": [{"role": "user", "content": [
                *({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": d}} for d in encoded),
                {"type": "text", "text": prompt}]}],
        }
    else:
        raise DirectorError("The new director works with Gemini or Claude. Choose one in Settings.")

    data = _post(url, {**headers, "Content-Type": "application/json"}, body, model, timeout)
    if provider == "gemini":
        cand = (data.get("candidates") or [{}])[0]
        stop = cand.get("finishReason") or (data.get("promptFeedback") or {}).get("blockReason") or "no answer"
        text = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts") or [] if not p.get("thought"))
        used = data.get("usageMetadata") or {}
        tokens = {"input": used.get("promptTokenCount") or 0,
                  "output": (used.get("candidatesTokenCount") or 0) + (used.get("thoughtsTokenCount") or 0)}
        finished = stop == "STOP"
    else:
        stop = data.get("stop_reason") or "no answer"
        text = "".join(b.get("text", "") for b in data.get("content") or [] if b.get("type") == "text")
        used = data.get("usage") or {}
        tokens = {"input": used.get("input_tokens") or 0, "output": used.get("output_tokens") or 0}
        finished = stop == "end_turn"
    if not finished or not text.strip():
        raise DirectorError(f"{model} stopped before it finished its answer ({stop}).")
    return text, tokens


def _post(url: str, headers: dict, body: dict, model: str, timeout: float) -> dict:
    payload = json.dumps(body).encode("utf-8")
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = said = e.read().decode("utf-8", errors="replace")
            try:
                detail = json.loads(detail)["error"]["message"]
            except (ValueError, KeyError, TypeError):
                pass
            if e.code == 429 and re.search(r"per_?day", said, re.I):
                raise DirectorError(f"Today's allowance for {model} is used up. Try again tomorrow, or use the quick director (v1).") from e
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < 2:
                asked = re.search(r'"retryDelay":\s*"([\d.]+)s"', said)  # free keys have a per-minute limit
                time.sleep(min(70.0, float(asked.group(1)) + 1.0) if asked else 4.0 * (attempt + 1))
                continue
            if e.code in (401, 403):
                raise DirectorError(f"The API key was refused for {model}. Check it in Settings.") from e
            raise DirectorError(f"{model} returned an error ({e.code}): {str(detail)[:180]}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise DirectorError(f"Couldn't reach {model}: {getattr(e, 'reason', e)}") from e
    raise DirectorError(f"{model} is not responding.")


def _answer(text: str, key: str) -> dict:
    """Parse the JSON object a step returned; `key` must hold a list."""
    raw = text.strip()
    lo, hi = raw.find("{"), raw.rfind("}")
    try:
        data = json.loads(raw[lo:hi + 1])
    except ValueError as e:
        raise DirectorError("The AI's answer couldn't be read.") from e
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise DirectorError("The AI's answer was missing its list.")
    data[key] = [x for x in data[key] if isinstance(x, dict)]
    return data


# ---------- The kept video ----------

class Timeline:
    """Kept transcript units, and time measured on the edited video instead of the recording."""

    def __init__(self, units: Iterable[dict]):
        self.units = sorted((u for u in units or [] if u.get("keep") and str(u.get("text") or "").strip()),
                            key=lambda u: float(u["start"]))
        self.ids = [f"u{u['uid']}" if u.get("uid") is not None else f"n{i}" for i, u in enumerate(self.units)]
        self.index = {uid: i for i, uid in enumerate(self.ids)}
        self._starts = [float(u["start"]) for u in self.units]
        self._before = []
        self.total = 0.0
        for u in self.units:
            self._before.append(self.total)
            self.total += max(0.0, float(u["end"]) - float(u["start"]))

    def kept(self, t: float) -> float:
        i = bisect_right(self._starts, t) - 1
        if i < 0:
            return 0.0
        return self._before[i] + min(max(0.0, t - self._starts[i]), float(self.units[i]["end"]) - self._starts[i])

    def source(self, kept: float) -> float:
        i = max(0, bisect_right(self._before, kept) - 1)
        return min(float(self.units[i]["end"]), self._starts[i] + kept - self._before[i])

    def window(self, unit_ids: list[str], kind: str = "") -> tuple[float, float]:
        """Where a graphic about these units sits, long enough to read."""
        rows = [self.units[self.index[u]] for u in unit_ids]
        start = float(rows[0]["start"])
        most = MAX_SEC
        if kind in LONG_KINDS:
            # A clip runs in recording time, so a long cut between two lines counts too.
            most = mot.max_seconds(LONG_KINDS[kind])
            rows = [r for r in rows if float(r["end"]) - start <= most] or rows[:1]
        k = self.kept(start)
        length = min(most, max(MIN_SEC, self.kept(float(rows[-1]["end"])) - k))
        return round(start, 2), round(max(start + MIN_SEC, self.source(min(self.total, k + length))), 2)

    def said(self, unit_ids: list[str], around: int = 0) -> str:
        spots = [self.index[u] for u in unit_ids if u in self.index]
        if not spots:
            return ""
        return " ".join(str(u["text"]).strip() for u in self.units[max(0, min(spots) - around):max(spots) + 1 + around])

    def near(self, start: float, end: float) -> list[str]:
        return [uid for uid, u in zip(self.ids, self.units) if float(u["end"]) > start and float(u["start"]) < end]


# ---------- Claims ----------

_SMALL_WORDS = set(
    "the and for that this with from have has had was were are its his her their they you your our what when which "
    "than then into over about after before just more most only per now will would could been being not but all "
    "company shares stock share".split()
)


def _facts_in(text: str) -> tuple[set, set]:
    numbers = {(round(v, 4), unit) for v, unit, _, raw in factlock.read_numbers(text, display=True)
               if not re.fullmatch(r"(?:19|20)\d\d", raw)}
    words = {re.sub(r"(?:'s|s)$", "", w) for w in re.findall(r"[a-z][a-z']{2,}", text.lower())} - _SMALL_WORDS
    return numbers, words


def same_claim(a: str, b: str) -> bool:
    """Whether two graphics would tell the viewer the same thing."""
    (na, wa), (nb, wb) = _facts_in(a), _facts_in(b)
    if na and nb:
        return bool(na <= nb or nb <= na) and bool(wa & wb)
    shared = len(wa & wb)
    return shared >= 2 and shared / min(len(wa), len(wb)) >= 0.6


def _words_on(cue: dict) -> str:
    """The text a viewer reads on a graphic."""
    texts = [t for _, t, _, _ in factlock._shown_texts(cue.get("props") or {})]
    return " ".join(texts) or str(cue.get("label") or "")


# ---------- Step 1: read ----------

def _transcript(tl: Timeline) -> str:
    return "\n".join(f"[{uid} · {int(tl.kept(float(u['start']))) // 60}:{int(tl.kept(float(u['start']))) % 60:02d}] "
                     f"{str(u['text']).strip()}" for uid, u in zip(tl.ids, tl.units))


def _script_block(script: str) -> str:
    if not script.strip():
        return ""
    return ("\n<script>\nThe script Tevis recorded from. Where he rounded a figure out loud, the script has the exact one.\n"
            f"{script.strip()[:60000]}\n</script>\n")


def _own_block(own: list[dict]) -> str:
    if not own:
        return ""
    return ("\n<already_placed>\nVisuals Tevis already has in this video. They stay. Don't propose another graphic for the same point.\n"
            + "\n".join(f"- [{', '.join(o['unit_ids'][:3]) or 'between lines'}] {o['text'][:160]}" for o in own)
            + "\n</already_placed>\n")


def read_prompt(tl: Timeline, script: str, own: list[dict], density: str,
                gaps: Iterable[tuple[float, float]] = (), others: Iterable[str] = ()) -> str:
    """Ask for moments across the video, or with `gaps`, only for the stretches that still have none."""
    clock = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"  # noqa: E731
    gaps = list(gaps)
    most = limits(density, tl.total)[0]
    every = HOOK_SEC / HOOK_MAX if density == "hook_only" else _PACE.get(density, _PACE["high"])[0]
    if gaps:
        want = sum(1 + round((b - a) / every) for a, b in gaps)
        scope = ("You already chose moments for this video. These stretches still have no graphic, and that is too long without one:\n"
                 + "\n".join(f"- {clock(a)} to {clock(b)}" for a, b in gaps)
                 + f"\nFind about {want} more moments, all inside those stretches, with at least two in each. That is more than will be used, so there is a choice.")
    elif density == "hook_only":
        want = HOOK_MAX + 3
        scope = f"Only propose moments in the first {HOOK_SEC:.0f} seconds. Give about {want}."
    else:
        want = min(MAX_CANDIDATES, max(4, round(max(0, most - len(own)) * 1.6)))
        scope = (f"The video is {clock(tl.total)} long. Give about {want} moments, spread from start to finish, with 6 to 8 of them in the first "
                 f"minute. That is more than will be used, so there is a choice. Leave no stretch longer than {2 * every:.0f} seconds without one.")
    taken = "".join(f"\n- {o[:160]}" for o in others)
    return f"""You are the graphics director for Fundamentals of Investing, a YouTube channel where Tevis talks to camera about technology and AI stocks. Below is the complete edited transcript of one video.

Find the moments that get a graphic. This channel is known for its graphics: one comes up about every {every:.0f} seconds, and they make the video look professional and easy to follow. Some fill the screen, for charts, comparisons and timelines. Others sit beside Tevis while he stays on camera, for a figure, a risk or a short list of points. So a moment can be big (several numbers, a before and after, a shape over time, a source he cites) or light (the one figure, name or point in a line that a viewer should catch).

Every moment has to add something: a figure, a name, a date, or his point in fewer words than he uses. Each one makes a different point. If he comes back to a point, choose the place where it matters most, or find what is new the second time.

{scope}
{_own_block(own)}{f'{chr(10)}Points that already have a graphic, not to be repeated:{taken}{chr(10)}' if taken else ''}{_script_block(script)}
<transcript>
Each line is [line id · time in the edited video] what he says.
{_transcript(tl)}
</transcript>

Return one JSON object:
{{
  "thesis": "the video's argument in one sentence",
  "sections": [{{"title": "...", "from": "line id"}}],
  "candidates": [
    {{
      "unit_ids": ["consecutive line ids the graphic should sit on, starting with the line it supports"],
      "why": "what the viewer gets that speech alone doesn't give",
      "kind": "number | comparison | trend | source | sequence | list | risk | quote | money | target",
      "priority": 1,
      "claim": "the one point the graphic makes, with its figures"
    }}
  ]
}}
Kind "money" is him explaining one company funding, lending to or paying others. Kind "target" is him working out a share price out loud from revenue, margin or earnings and a multiple. For those two, list every line from the first figure or company to the last, because the graphic builds as he talks. For every other kind, list only the one to three lines it sits on.
Priority 1 is a moment the video is weaker without; 2 is a clear help; 3 is a light touch that keeps the pace."""


def _candidates(rows: list[dict], tl: Timeline, prefix: str = "m") -> list[dict]:
    out = []
    for i, row in enumerate(rows[:MAX_CANDIDATES]):
        ids = row.get("unit_ids")
        ids = [str(u).strip("[] ") for u in ids] if isinstance(ids, list) else []
        ids = sorted({u for u in ids if u in tl.index}, key=tl.index.get)
        claim = str(row.get("claim") or "").strip()
        if not ids or not claim:
            continue  # it pointed at words that aren't in the video
        # Lines far apart aren't one moment: keep the run that starts at the first line it named.
        run = [ids[0]]
        for u in ids[1:]:
            if tl.index[u] - tl.index[run[-1]] <= 2:
                run.append(u)
        try:
            priority = min(3, max(1, int(row.get("priority") or 3)))
        except (TypeError, ValueError):
            priority = 3
        kind = str(row.get("kind") or "").strip().lower()[:20]
        start, end = tl.window(run, kind)
        out.append({"id": f"{prefix}{i + 1}", "unit_ids": run, "claim": claim[:300], "why": str(row.get("why") or "")[:300],
                    "kind": kind, "priority": priority, "start_sec": start, "end_sec": end})
    return out


# ---------- Step 2: choose (no model) ----------

def limits(density: str, kept_sec: float) -> tuple[int, float]:
    """(most graphics, most seconds covered) for this video, including Tevis's own exhibits."""
    if density == "hook_only":
        return HOOK_MAX, HOOK_SEC
    every, share, _ = _PACE.get(density, _PACE["high"])
    return max(1, round(kept_sec / every)), kept_sec * share


def quiet_stretches(placed: Iterable[dict], tl: Timeline, density: str, times: float = 2.0) -> list[tuple[float, float]]:
    """Stretches of the edited video that go more than `times` the usual time without a graphic."""
    if density == "hook_only":
        return []
    longest, at, out = times * _PACE.get(density, _PACE["high"])[0], 0.0, []
    for a, b in [*sorted((tl.kept(x["start_sec"]), tl.kept(x["end_sec"])) for x in placed), (tl.total, tl.total)]:
        if a - at > longest:
            out.append((at, a))
        at = max(at, b)
    return out


# What a moment is worth when two can't both fit. A strong one beats two light ones; 0 is his slide or the price chart.
_WORTH = {0: 1000.0, 1: 5.0, 2: 2.0, 3: 1.5}
_LATE_SEC = (0.0, 1.0, 2.0, 3.0)  # a graphic may come in a little after its line starts, if he is still saying it


def choose(cands: list[dict], own: list[dict], tl: Timeline, density: str, blocked: Iterable[tuple[float, float]] = (),
           fixed: Iterable[dict] = ()) -> tuple[list[dict], list[dict]]:
    """Fit in as many good moments as the pace allows, then thin them out evenly if there are too many.

    `fixed` are graphics already in the plan. Returns (chosen, left out with a reason).
    """
    most, most_sec = limits(density, tl.total)
    gap = _PACE.get(density, _PACE["high"])[2]
    span = lambda x: (tl.kept(x["start_sec"]), tl.kept(x["end_sec"]))  # noqa: E731
    stays = [*own, *fixed]
    taken = [span(x) for x in stays]
    counted = [s for s in taken if density != "hook_only" or s[0] < HOOK_SEC]
    title_cards = [(tl.kept(a), tl.kept(b)) for a, b in blocked]
    left: list[dict] = []
    open_: list[dict] = []
    for c in sorted(cands, key=lambda c: c["priority"]):
        a, b = span(c)
        twin = next((x for x in [*stays, *open_] if same_claim(c["claim"], x.get("claim") or x["text"])), None)
        if density == "hook_only" and a >= HOOK_SEC:
            left.append({**c, "reason": "Outside the first minute"})
        elif twin:
            left.append({**c, "reason": f"Makes the same point as “{(twin.get('claim') or twin['text'])[:80]}”"})
        elif any(a < y and b > x for x, y in title_cards):
            left.append({**c, "reason": "The title card or subscribe page is on screen here"})
        else:
            open_.append(c)

    # Every place each moment could go: (end, start, worth, which moment). Two places for one moment always overlap.
    places = []
    for i, c in enumerate(open_):
        a, b = span(c)
        whole = c["priority"] == 0 or c["kind"] in LONG_KINDS
        said_until = max(tl.kept(float(tl.units[tl.index[u]]["end"])) for u in c["unit_ids"])
        for late in _LATE_SEC[:1] if whole else _LATE_SEC:
            start = a + late
            end = b if whole else start + MIN_SEC
            if (late and start + 2.0 > said_until) or end > tl.total + 0.01 and late:
                continue
            if not any(start < y + gap and end > x - gap for x, y in taken):
                places.append((end, start, _WORTH[c["priority"]] - late * 0.05, i))
    places.sort()
    ends = [p[0] for p in places]
    best: list[tuple[float, Optional[tuple]]] = [(0.0, None)]  # (worth so far, (place, where to carry on from))
    for n, (_, start, worth, _) in enumerate(places):
        before = bisect_right(ends, start - gap + 1e-6, 0, n)
        total = worth + best[before][0]
        best.append((total, (n, before)) if total > best[n][0] else (best[n][0], None))
    picked, n = [], len(places)
    while n:
        step = best[n][1]
        if step:
            picked.append(places[step[0]])
            n = step[1]
        else:
            n -= 1
    picked.sort(key=lambda p: p[1])
    dropped = {i: "Too close to another graphic" for i in range(len(open_))}

    def until(p: tuple) -> float:
        """When this graphic goes: at its natural length, or sooner if the next one is due."""
        a, b = span(open_[p[3]])
        nearest = min([x for x, _ in taken if x > p[1]] + [q[1] for q in picked if q[1] > p[1]], default=tl.total + gap)
        return max(p[0], min(p[1] + b - a, nearest - gap, max(p[0], tl.total)))

    def spare() -> tuple:
        """The one to lose first: the least valuable, and among those the most crowded."""
        starts = sorted([x for x, _ in taken] + [p[1] for p in picked] + [0.0, tl.total])

        def crowded(p: tuple) -> float:
            at = bisect_right(starts, p[1])
            return starts[min(at, len(starts) - 1)] - starts[max(0, at - 2)]
        return min(picked, key=lambda p: (round(p[2], 0) if p[2] >= 5 else 0, crowded(p) * p[2]))

    while picked:
        if len(counted) + len(picked) > most:
            reason = f"Over the limit of {most} for this setting"
        elif sum(b - a for a, b in counted) + sum(until(p) - p[1] for p in picked) > most_sec:
            reason = "Graphics would cover too much of the video"
        else:
            break
        worst = spare()
        picked.remove(worst)
        dropped[worst[3]] = reason
    chosen = []
    for p in picked:
        c = open_[p[3]]
        a, b = span(c)
        start = c["start_sec"] if abs(p[1] - a) < 0.01 else round(tl.source(p[1]), 2)
        end = c["end_sec"] if start == c["start_sec"] and abs(until(p) - b) < 0.01 else round(max(start + MIN_SEC, tl.source(until(p))), 2)
        chosen.append({**c, "start_sec": start, "end_sec": end})
        del dropped[p[3]]
    left += [{**open_[i], "reason": reason} for i, reason in dropped.items()]
    return chosen, left


def _price_chart(tl: Timeline, own: list[dict], video_filename: str) -> list[dict]:
    """The stock chart every stock video gets. It takes a place under the ceiling like any other graphic."""
    if any(o.get("template") == "stock_price_trace" for o in own):
        return []
    ticker, mentioned = mot.detect_primary_stock_ticker([], tl.units, video_filename=video_filename)
    if not ticker:
        return []
    out = []
    for i, uid in enumerate(tl.ids):
        if float(tl.units[i]["end"]) <= mentioned or tl.kept(float(tl.units[i]["start"])) < 4.0:
            continue
        start, end = tl.window([uid])
        out.append({"id": "price", "unit_ids": [uid], "claim": f"{ticker} share price", "why": "Every stock video shows its chart",
                    "kind": "trend", "priority": 0, "start_sec": start, "end_sec": end, "ticker": ticker})
    return out


# ---------- Step 3: design ----------

_DESIGNS = """- stat_hero: one big number beside Tevis, who stays on camera. {"pill": "whose figure and for when, e.g. NVIDIA Q3 FY26", "prefix": "$", "statNumber": 45.2, "suffix": "B", "statUnit": "finishes the sentence the number starts", "sentiment": "gold|bullish|bearish"}. statNumber is a plain number.
- revenue_bars: the same measure over 3 to 6 periods, full screen. {"pill": "company", "title": "the takeaway", "subtitle": "optional, one short line", "positive": true, "bars": [{"label": "Q1 FY26", "value": 26.0, "display": "$26.0B"}]}. Every bar in the same unit, value equal to the figure in display.
- metric_compare: one measure before and after, or two things side by side, full screen. {"pill": "company or measure", "title": "the takeaway", "leftTitle": "Q3 last year", "leftValue": "$10B", "rightTitle": "Q3 this year", "rightValue": "$45B"}.
- timeline_milestones: 3 or 4 dated events in order, full screen. {"pill": "company", "title": "the takeaway", "events": [{"date": "Dec 9", "title": "2 to 5 words", "sentiment": "gold|bullish|bearish"}]}.
- news_callout: a real headline or filing he cites, full screen. {"sourcePill": "the publication or filing he names", "headline": "...", "highlight": "exact 2 to 5 word phrase from the headline", "snippet": "optional, one short line", "sentiment": "gold|bullish|bearish"}. Only when the video names the source.
- stock_price_trace: a live price chart, full screen. {"ticker": "NVDA", "companyName": "NVIDIA", "timeframe": "1M|3M|6M|YTD|1Y|5Y"}. The app fills in real prices.
- lower_third_stat: a small ribbon while Tevis stays on camera, for one figure in passing. {"kicker": "company or period", "ticker": "NVDA", "headline": "$35.1B quarterly revenue", "subline": "optional, one short line", "sentiment": "gold|bullish|bearish"}.
- money_flow: one company funding, lending to or paying one to three others, full screen, each arriving as he names it. {"title": "the takeaway", "turn": "optional closing line in his words", "hub": "NVIDIA", "hubNote": "2 to 4 words", "parties": [{"name": "Oracle", "sub": "optional, who the lender is", "gives": "$15.7B loan facility", "note": "optional, 1 to 3 words", "planned": true, "returns": false}]}. gives is what that company gets. planned is true for anything proposed, in talks or not paid yet. returns is true only if he says the money comes back to the hub.
- price_math: a price target worked out on screen, full screen, each figure arriving as he says it. {"title": "the takeaway", "today": "$90", "shares": "optional, 205M", "cases": [{"name": "Bear", "revenue": "$3B", "margin": "20%", "eps": "$2.93", "multiple": "15x", "price": "$44"}]}. One to three cases. Give the figures he says and leave the others out. The app works out profit and price, and rejects the graphic if his price doesn't match the sum.
- beat_bar: what was expected against what came in, full screen: a line, and a bar that clears it or falls short. {"title": "the takeaway", "label": "NVIDIA Q3 revenue", "expected": "$33.2B", "actual": "$35.1B", "expectedLabel": "Wall Street expected", "actualLabel": "Reported or Company guided"}. Only when he gives both figures for one measure where higher is better. Never write the difference: the app works it out.
- company_slice: what dilution or a buyback does to one share, full screen. {"title": "the takeaway", "sharesBefore": "205M", "sharesAfter": "250M", "beforeLabel": "a year ago", "afterLabel": "today", "change": "only if he gives no counts: the percentage the share count changed by", "direction": "more|fewer"}. direction is fewer for a buyback. Never write how much smaller a holding gets: the app works it out.
- pip_stat_frame: one main figure with one to three supporting figures, beside Tevis, who stays on camera. {"kicker": "company or measure", "title": "the takeaway", "heroValue": "75.2%", "heroLabel": "Gross margin, Q3", "sentiment": "gold|bullish|bearish", "metrics": [{"label": "Operating margin", "value": "62.4%"}]}. Only when he gives at least two figures.
- pip_bullets_frame: two to four reasons or drivers, beside Tevis. {"kicker": "company or topic", "title": "the takeaway", "items": [{"title": "2 to 4 words", "subtitle": "optional, one short line"}]}.
- pip_versus_frame: two sides compared on two to four points, beside Tevis. {"kicker": "company or topic", "title": "the takeaway", "leftLabel": "Demand", "rightLabel": "Supply", "rows": [{"metric": "what is compared", "leftVal": "1 to 3 words or a figure", "rightVal": "1 to 3 words or a figure", "winner": "left|right"}]}. Leave winner out unless he picks a side.
- pip_chart_frame: a live price chart beside Tevis. {"ticker": "NVDA", "companyName": "NVIDIA", "timeframe": "1M|3M|6M|YTD|1Y|5Y", "headline": "his point about the price", "callout": "optional, one short line"}. The app fills in real prices.
- checklist_overlay: two to four short points beside Tevis, each arriving as he says it. {"pill": "what the list is", "items": [{"text": "6 words at most", "positive": true}]}. positive is false for a risk or a downside.
- risk_alert_overlay: one risk or date to watch, in a banner while Tevis stays on camera. {"kicker": "what kind of risk", "ticker": "NVDA", "headline": "the risk in 6 words at most", "detail": "optional, one short line", "severity": "bearish|gold|bullish"}.
- stock_drawdown_chart: how far a stock is below its high, live, full screen. {"ticker": "NVDA", "companyName": "NVIDIA", "timeframe": "6M|1Y|5Y"}. Only when he talks about a fall. The app fills in real prices.
- quote_highlight: a sentence worth remembering, full screen, with the key part marked. {"source": "who said it", "beforeText": "optional, the words just before", "highlightText": "the words to mark", "afterText": "optional, the words just after"}. Copy the words exactly as they are in the transcript or script. When it's his own line, source is "Tevis".
- exec_quote_card: a quote he reads from a named person, full screen. {"speaker": "...", "role": "optional", "source": "where they said it", "quote": "the exact words he reads", "highlightPhrase": "4 to 7 words from the quote"}.
- agenda_roadmap: what the video will cover, full screen. {"heading": "In this video", "items": [{"title": "2 to 5 words", "subtitle": "optional"}]}. Only where he lists it himself, near the start.
- ecosystem_flywheel: three or four steps that lead into each other, full screen. {"kicker": "company or topic", "title": "the takeaway", "nodes": [{"title": "2 to 4 words", "subtitle": "optional, one short line", "metric": "optional figure"}], "cycleNote": "optional closing line"}.
- earnings_scorecard: reported results against estimates, full screen. {"ticker": "NVDA", "quarter": "Q3 FY26", "metrics": [{"label": "Revenue", "actual": "$35.1B", "estimate": "$33.2B", "delta": "optional", "status": "beat|miss|raised|inline"}], "headlineNote": "optional"}. Leave out any estimate he doesn't give.
- waterfall_bridge: a total broken into its parts, full screen. {"kicker": "company", "title": "the takeaway", "unit": "$B", "steps": [{"label": "Total capex", "value": 45, "display": "$45B", "kind": "start|add|sub|total"}], "summaryNote": "optional"}. The parts have to add up, using figures he gives.
- valuation_ladder: two to five companies on the same measures, full screen. {"title": "the takeaway", "columns": ["Forward P/E"], "rows": [{"ticker": "NVDA", "name": "NVIDIA", "values": ["28x"], "highlight": true}]}.
- scenario_projector: his bear, base and bull targets, full screen. {"ticker": "NVDA", "title": "the takeaway", "horizon": "2028", "currentPrice": "$38", "scenarios": [{"tier": "Bear", "target": "$32", "upside": "optional", "assumption": "optional, one short line"}]}.
- bull_bear_matrix: the case for and against, full screen. {"ticker": "NVDA", "title": "the takeaway", "bullPoints": ["6 words at most"], "bearPoints": ["6 words at most"], "verdictNote": "optional"}.
- portfolio_allocation: his own position sizes, full screen. {"title": "the takeaway", "actionBadge": "optional, what he did", "slices": [{"label": "NVIDIA", "weight": 38, "note": "optional"}]}. Only weights he says.
- geo_map_story: one to four real places he names, on a map, full screen. {"title": "the takeaway", "region": "world|us|europe|asia|transatlantic|pacific", "stops": [{"name": "Kansas City", "lat": 39.1, "lon": -94.6, "metric": "optional figure", "detail": "optional"}], "routes": []}.
- time_rewind: a past date and the share price then, full screen. {"targetDate": "MAR 2026", "ticker": "NBIS", "companyName": "Nebius", "priceText": "$80", "subLabel": "per share"}. Only when he gives both.
"""
# These leave Tevis in the picture.
_PRICE_CHARTS = {"stock_price_trace", "stock_drawdown_chart", "pip_chart_frame"}


def design_prompt(moments: list[dict], tl: Timeline, script: str, thesis: str, own: list[dict],
                  allowed: Iterable[str], notes: Optional[dict] = None, others: Iterable[str] = (),
                  avoid: Iterable[str] = ()) -> str:
    """Ask for finished graphics. With `notes`, ask again for the ones that failed a check."""
    allowed = set(allowed)
    avoid = set(avoid)
    designs = "\n".join(f"{line} {DELETED_NOTE}" if line[2:].split(":")[0] in avoid else line
                        for line in _DESIGNS.splitlines() if line[2:].split(":")[0] in allowed)
    rows = []
    for m in moments:
        row = (f"<moment id=\"{m['id']}\" lines=\"{', '.join(m['unit_ids'])}\" seconds=\"{m['end_sec'] - m['start_sec']:.0f}\">\n"
               f"He says: {tl.said(m['unit_ids'])}\nAround it: {tl.said(m['unit_ids'], around=3)}\n"
               f"Point to make: {m['claim']}\nWhy it helps: {m['why']}")
        if notes and m["id"] in notes:
            row += f"\nYour last version: {json.dumps(notes[m['id']]['was'])}\nWhat was wrong: {notes[m['id']]['problem']}"
        rows.append(row + "\n</moment>")
    task = ("These graphics came back with a problem. Fix each one, or skip it if it can't be made honestly."
            if notes else "Design one graphic for each moment below, in the order they appear. You see them all at once so the set works together. Never make the same point twice, and never use the same design for two in a row. "
                  "Move between designs that fill the screen and designs that sit beside Tevis, with no more than two full screens in a row. Use the plainest design that fits the facts: a chart or table only when he gives the figures for it.")
    already = "".join(f"\n- {t[:160]}" for t in others)
    return f"""You are the graphics designer for Fundamentals of Investing, a YouTube channel where Tevis talks to camera about technology and AI stocks. {task}

The video argues: {thesis or 'not stated'}

Each graphic has one headline, one focal point and at most one short supporting line. A viewer on a phone gets a few seconds with it. Write the way a financial newspaper labels a chart. Leave optional fields out when they add nothing.

Every number, date, name and quote must come from the transcript or the script. Use the script's exact figure when he rounds. Never work out a new figure yourself, and never fill a gap with a guess: the app checks each number against what was said nearby and removes the graphic if it can't find it. Don't write notes to the editor on the graphic.

Designs:
{designs}
{_own_block(own)}{f'{chr(10)}Other graphics in the set, not to be repeated:{already}{chr(10)}' if already else ''}{_script_block(script)}
{labels.for_director(script)}
{chr(10).join(rows)}

Return one JSON object:
{{"cues": [{{"moment": "m1", "template": "...", "label": "short name for the edit list", "unit_ids": ["the line ids that contain these facts"], "props": {{}}}}]}}
Skip a moment only when nothing true can be put on screen for it: {{"moment": "m1", "skip": "why"}}."""


def _tidy(template: str, props: Any) -> dict:
    """Only the fields this design uses, so nothing decorative or unchecked gets on screen."""
    out = {k: v for k, v in (props.items() if isinstance(props, dict) else ()) if k in _FIELDS[template] and v not in (None, "")}
    for key, fields in _ROW_FIELDS.items():
        if key in out:
            rows = out[key] if isinstance(out[key], list) else []
            out[key] = [{k: v for k, v in r.items() if k in fields} for r in rows if isinstance(r, dict)]
    return out


class Checker:
    """Turns the model's designs into cues and says what is wrong with each one."""

    def __init__(self, tl: Timeline, script: str, approvals: Optional[dict], allowed: Iterable[str],
                 template_rules: Optional[dict] = None):
        self.tl, self.approvals, self.allowed, self.rules = tl, approvals, set(allowed), template_rules
        self.caps = mot.get_effective_template_caps(template_rules)
        self.evidence = factlock.Evidence(tl.units, script)
        self.vocabulary = set(re.findall(r"[a-z0-9]{2,}", f"{self.evidence.transcript} {script}".lower()))

    def build(self, moment: dict, row: dict) -> tuple[Optional[dict], str]:
        """(cue or None, what is wrong with it or "")."""
        template = str(row.get("template") or "").strip()
        if template not in self.allowed:
            return None, f"“{template or 'no design'}” isn't one of the designs"
        if moment["kind"] in LONG_KINDS and template not in mot.TALK_ALONG:  # an ordinary graphic doesn't stay up that long
            start, end = self.tl.window(moment["unit_ids"])
            moment = {**moment, "start_sec": start, "end_sec": end}
        props = _tidy(template, row.get("props"))
        if template == "stat_hero" and not isinstance(props.get("statNumber"), (int, float)):
            try:
                props["statNumber"] = float(str(props.get("statNumber")).replace(",", ""))
            except ValueError:
                return None, "statNumber has to be a plain number"
        built = mot.normalize_and_enrich_cues(
            [{"template": template, "label": row.get("label") or moment["claim"][:72], "props": props,
              "start_sec": moment["start_sec"], "end_sec": moment["end_sec"]}], self.tl.units,
            template_rules=self.rules)
        if not built:
            return None, "There isn't room for a graphic here"
        mot.apply_look(built)
        speech_sync.sync(built, self.tl.units, exhibits=False)
        cue = built[0]
        ids = row.get("unit_ids")
        ids = [str(u).strip("[] ") for u in ids] if isinstance(ids, list) else []
        cue.update({"director": "v2", "moment": moment["id"], "priority": moment["priority"],
                    "evidence": {"unit_ids": [u for u in ids if u in self.tl.index]}, "claim": moment["claim"]})
        if not ids or len(cue["evidence"]["unit_ids"]) != len(ids):
            return cue, "unit_ids must name lines from the transcript that contain these facts"
        return cue, self.problem(cue)

    def problem(self, cue: dict) -> str:
        props = cue["props"]
        if cue["template"] in _PRICE_CHARTS and not cue.get("has_real_prices"):
            return f"No price history was found for {props.get('ticker') or 'this ticker'}"
        if cue["template"] == "news_callout":
            named = set(re.findall(r"[a-z0-9]{3,}", str(props.get("sourcePill") or "").lower())) - {"news", "market", "report", "today"}
            if not named or not named & self.vocabulary:
                return "A headline needs the source he names in the video. Use another design if he doesn't name one"
        cue["fact"] = factlock.check_cue(cue, self.evidence, self.approvals)
        wrong = [f"{c['shown']}: {c['reason']}" if c["shown"] != c["reason"] else c["reason"] for c in factlock.needs_fixing(cue["fact"])]
        return "; ".join(wrong)[:400]


def _leave_out(moment: dict, reason: str, cue: Optional[dict] = None) -> dict:
    out = {k: moment[k] for k in ("id", "unit_ids", "claim", "why", "kind", "priority", "start_sec", "end_sec")}
    if cue:
        out["cue"] = {k: v for k, v in cue.items() if k != "fact"}
    return {**out, "reason": reason}


def _overused(cues: list[dict], caps: dict) -> dict[str, str]:
    """{moment: problem} for graphics beyond what a design may appear in one video."""
    seen: dict[str, int] = {}
    out = {}
    for c in cues:
        seen[c["template"]] = seen.get(c["template"], 0) + 1
        most = caps.get(c["template"])
        if most and seen[c["template"]] > most:
            out[c["moment"]] = f"{c['template']} can be used {'once' if most == 1 else f'{most} times'} in a video. Use another design"
    return out


def _same_as_last(cues: list[dict]) -> dict[str, str]:
    """{moment: problem} for graphics with the same design as the one before."""
    out: dict[str, str] = {}
    for before, c in zip(cues, cues[1:]):
        if c["template"] == before["template"] and before["moment"] not in out:
            out[c["moment"]] = f"The graphic before it is also {c['template']}. Use another design"
    return out


def _design(ask: Callable, checker: Checker, moments: list[dict], context: dict, *, notes: Optional[dict] = None,
            retry: bool = True, step: str = "design", placed: Iterable[dict] = ()) -> tuple[list[dict], list[dict]]:
    """Design `moments`; anything that fails a check gets one more try, then is left out.

    `placed` are graphics already in the plan. One that only repeats its neighbour's design stays if the second try is no better.
    """
    if not moments:
        return [], []
    placed = list(placed)
    prompt = design_prompt(moments, checker.tl, notes=notes, allowed=checker.allowed, avoid=often_deleted(checker.rules), **context)
    rows = {str(r.get("moment")): r for r in _answer(ask(step, prompt, []), "cues")["cues"]}
    by_id = {m["id"]: m for m in moments}
    good, left, again, spare = [], [], {}, {}

    def redo(moment_id: str, problem: str) -> None:
        again[moment_id] = {"was": {k: rows[moment_id].get(k) for k in ("template", "props", "unit_ids")}, "problem": problem}

    for m in moments:
        row = rows.get(m["id"])
        if not row or row.get("skip") or not row.get("template"):
            left.append(_leave_out(m, str((row or {}).get("skip") or "The designer left this one out")[:200]))
            continue
        cue, problem = checker.build(m, row)
        if not problem:
            good.append(cue)
        elif retry:
            redo(m["id"], problem)
        else:
            left.append(_leave_out(m, problem, cue))
    # Graphics already in the plan come first, so it's always a new one that has to change.
    for moment_id, problem in _overused([*placed, *good], checker.caps).items():
        cue = next((c for c in good if c["moment"] == moment_id), None)
        if cue:
            good.remove(cue)
            if retry:
                redo(moment_id, problem)
            else:
                left.append(_leave_out(by_id[moment_id], problem, cue))
    if retry:
        for moment_id, problem in _same_as_last(sorted([*placed, *good], key=lambda c: c["start_sec"])).items():
            cue = next((c for c in good if c["moment"] == moment_id), None)
            if cue:
                good.remove(cue)
                spare[moment_id] = cue
                redo(moment_id, problem)
    if again:
        redone = [m for m in moments if m["id"] in again]
        try:
            more, dropped = _design(ask, checker, redone, {**context, "others": [*context["others"], *(_words_on(c) for c in good)]},
                                    notes=again, retry=False, step="correct", placed=[*placed, *good])
        except DirectorError as e:  # don't lose the graphics that passed over the few that didn't
            log.warning("Director v2 couldn't correct %d graphics: %s", len(redone), e)
            more, dropped = [], [_leave_out(m, again[m["id"]]["problem"]) for m in redone]
        done = {c["moment"] for c in more}
        good += more + [c for moment_id, c in spare.items() if moment_id not in done]
        left += [x for x in dropped if x["id"] not in spare]
    return good, left


def _drop_repeats(cues: list[dict], own: list[dict], moments: dict) -> tuple[list[dict], list[dict]]:
    chart = lambda c: (c["props"].get("ticker"), c["props"].get("timeframe")) if c["template"] in _PRICE_CHARTS else None  # noqa: E731
    kept: list[dict] = []
    left = []
    for c in sorted(cues, key=lambda c: c["priority"]):
        text = _words_on(c)
        if chart(c):  # two price charts share a name, so compare what they plot
            twin = next((_words_on(k) for k in kept if k["template"] == c["template"] and chart(k) == chart(c)), None)
        else:
            twin = next((t for t in [*(o["text"] for o in own), *(_words_on(k) for k in kept if not chart(k))] if same_claim(text, t)), None)
        if twin:
            left.append(_leave_out(moments[c["moment"]], f"Makes the same point as “{twin[:80]}”", c))
        else:
            kept.append(c)
    return sorted(kept, key=lambda c: c["start_sec"]), left


# ---------- Step 5: look at the result ----------

def review_prompt(cues: list[dict], tl: Timeline, own: list[dict]) -> str:
    rows = "\n".join(f"{i}. ({c['end_sec'] - c['start_sec']:.0f} s on screen) He says: {tl.said(tl.near(c['start_sec'], c['end_sec']))}"
                     for i, c in enumerate(cues, 1))
    return f"""These are stills from the graphics planned for one YouTube video, numbered in the order they appear. Tevis, the host, is on camera whenever a graphic isn't. You are the last person to see them before he does. Judge what is actually in each picture.

For each one ask:
1. Could someone read all of it on a phone in the time it's on screen?
2. Does it make one point?
3. Does it match what he is saying at that moment?
4. If it's a chart, do the sizes match the numbers, all in the same unit?
5. If he is in the picture, does it cover his face? A plain grey background means the video frame wasn't available: he sits there, so don't mark the graphic down for the grey.
6. Is there an editor's note, a placeholder or an empty field showing?
7. Does it repeat another graphic here?
{_own_block(own)}
What he says during each:
{rows}

Answer "keep" when it's ready. Answer "fix" when new wording, other figures from the video or another design would solve it, and say exactly what to change. Answer "drop" only when it's wrong and can't be fixed, or when it repeats a stronger graphic. The channel shows a graphic about this often on purpose, so don't drop one because he would also be fine on camera.

Return one JSON object with a verdict for every number from 1 to {len(cues)}:
{{"verdicts": [{{"n": 1, "verdict": "keep | fix | drop", "reason": "one sentence"}}]}}"""


NO_FRAME = (112, 112, 112, 255)


def video_frame(video: str, t: float) -> Optional[bytes]:
    """One 960-wide frame of the recording, for showing an overlay where it will really sit."""
    try:
        res = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", video, "-frames:v", "1",
                              "-vf", "scale=960:540:force_original_aspect_ratio=increase,crop=960:540",
                              "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, timeout=60)
        return res.stdout or None
    except (OSError, subprocess.SubprocessError):
        return None


def contact_sheets(cues: list[dict], stills: dict[str, str], video: str, per_sheet: int = 6) -> list[bytes]:
    """Numbered stills, two across, with overlays placed on the real frame."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=30)
    sheets = []
    for at in range(0, len(cues), per_sheet):
        group = cues[at:at + per_sheet]
        sheet = Image.new("RGB", (1940, 590 * ((len(group) + 1) // 2)), "white")
        draw = ImageDraw.Draw(sheet)
        for i, cue in enumerate(group):
            with Image.open(stills[cue["id"]]) as im:
                still = im.convert("RGBA").resize((960, 540))
            if cue.get("transparent"):
                frame = video_frame(video, (cue["start_sec"] + cue["end_sec"]) / 2) if video else None
                # macOS can keep the app out of Downloads and Desktop. The graphic can still be checked without him behind it.
                under = Image.open(io.BytesIO(frame)).convert("RGBA") if frame else Image.new("RGBA", (960, 540), NO_FRAME)
                under.alpha_composite(still)
                still = under
            x, y = 980 * (i % 2), 590 * (i // 2)
            draw.text((x + 8, y + 4), str(at + i + 1), fill="black", font=font)
            sheet.paste(still.convert("RGB"), (x, y + 44))
        buf = io.BytesIO()
        sheet.save(buf, "JPEG", quality=88)
        sheets.append(buf.getvalue())
    return sheets


def _review(ask: Callable, pictures: list[bytes], cues: list[dict], tl: Timeline, own: list[dict]) -> tuple[dict, int]:
    """({cue id: (verdict, reason)}, how many the reviewer didn't answer for)."""
    rows = _answer(ask("review", review_prompt(cues, tl, own), pictures), "verdicts")["verdicts"]
    found = {}
    for r in rows:
        verdict = str(r.get("verdict") or "").strip().lower()
        if str(r.get("n")).isdigit() and 1 <= int(r["n"]) <= len(cues) and verdict in ("keep", "fix", "drop"):
            found[cues[int(r["n"]) - 1]["id"]] = (verdict, str(r.get("reason") or "").strip()[:300])
    if not found:
        raise DirectorError("The reviewer's answer couldn't be read.")
    return found, len(cues) - len(found)


# ---------- The whole run ----------

def _allowed(template_rules: Optional[dict]) -> set:
    return set(_FIELDS) - set(mot.get_disabled_templates(template_rules))


def own_visuals(tl: Timeline, hybrid: dict, survivors: Iterable[dict]) -> tuple[list[dict], list[dict]]:
    """(everything of Tevis's that stays, the slides he asked to have redrawn as graphics)."""
    own, redraw = [], []
    for it in hybrid.get("phase3_items") or []:
        if it["mode"] == "skip" or it["end_sec"] <= it["start_sec"] + 0.4:
            continue
        row = {"start_sec": it["start_sec"], "end_sec": it["end_sec"], "text": it.get("caption") or it.get("filename") or "exhibit",
               "unit_ids": tl.near(it["start_sec"], it["end_sec"]), "template": "media_showcase"}
        own.append(row)
        if it["mode"] == "upgrade_motion" and row["unit_ids"]:
            redraw.append({"id": f"s{len(redraw) + 1}", "unit_ids": row["unit_ids"], "priority": 0, "kind": "slide",
                           "claim": row["text"], "why": f"Tevis made a slide for this moment. {it.get('note') or ''}".strip(),
                           "start_sec": it["start_sec"], "end_sec": round(min(it["end_sec"], it["start_sec"] + 16.0), 2)})
    for c in survivors:
        if c.get("enabled", True) and not c.get("source_placement_id"):
            own.append({"start_sec": float(c["start_sec"]), "end_sec": float(c["end_sec"]), "text": _words_on(c),
                        "unit_ids": tl.near(float(c["start_sec"]), float(c["end_sec"])), "template": c.get("template")})
    return own, redraw


def plan(units: list[dict], *, ask: Callable[[str, str, list], str], sheets: Callable[[list[dict]], list[bytes]],
         hybrid: dict, survivors: Iterable[dict] = (), density: str = "high", script: str = "", video_filename: str = "",
         approvals: Optional[dict] = None, template_rules: Optional[dict] = None,
         say: Callable[[str], None] = lambda _m: None) -> dict:
    """Plan the video's graphics. Returns {"cues", "left_out", "run"}; raises DirectorError if a step fails."""
    tl = Timeline(units)
    if not tl.units:
        raise DirectorError("There's no kept speech in this video yet.")
    own, redraw = own_visuals(tl, hybrid, survivors)
    checker = Checker(tl, script, approvals, _allowed(template_rules), template_rules)

    say("Step 1 of 4: reading the whole video…")
    seen = _answer(ask("read", read_prompt(tl, script, own, density), []), "candidates")
    thesis = str(seen.get("thesis") or "")[:400]
    cands = _candidates(seen["candidates"], tl)

    title_cards = [(w["start_sec"], w["end_sec"]) for w in hybrid.get("reserved_windows") or [] if w.get("label") in ("Auto Title Card", "Subscribe page")]
    price, left = None, []
    if "stock_price_trace" in checker.allowed:
        spots = _price_chart(tl, own, video_filename)
        for spot in spots:
            if not choose([spot], own, tl, density, title_cards)[0]:
                continue
            price, problem = checker.build(spot, {
                "template": "stock_price_trace", "unit_ids": spot["unit_ids"], "label": f"{spot['ticker']} price chart",
                "props": {"ticker": spot["ticker"], "timeframe": mot.infer_context_timeframe(tl.units)}})
            if problem:
                price = None
                left.append(_leave_out(spot, problem))
            else:
                cands = [spot, *cands]
            break
        else:
            if spots:
                left.append(_leave_out(spots[0], choose(spots[:1], own, tl, density, title_cards)[1][0]["reason"]))
    chosen, over = choose(cands, own, tl, density, title_cards)
    rounds, dry = 0, False

    def look_again(own_now: list[dict], placed: list[dict]) -> list[dict]:
        """More moments for the stretches that are still thin, or none if the video already has its usual pace."""
        nonlocal cands, over, rounds, dry
        gaps = quiet_stretches([*own_now, *placed], tl, density, 0.85)
        if dry or not gaps or len(own_now) + len(placed) >= 0.95 * limits(density, tl.total)[0]:
            return []
        rounds, dry = rounds + 1, True  # asking again only helps if this finds something
        try:
            prompt = read_prompt(tl, script, own_now, density, gaps, [c["claim"] for c in placed])
            more = _candidates(_answer(ask("fill", prompt, []), "candidates")["candidates"], tl, "fgh"[rounds - 1])
        except DirectorError as e:  # the plan is still good, only thinner there
            log.warning("Director v2 couldn't fill the quiet stretches: %s", e)
            return []
        found, too_many = choose(more, own_now, tl, density, title_cards, fixed=placed)
        cands, over, dry = [*cands, *more], [*over, *too_many], not found
        return found

    say("Step 1 of 4: filling the quiet stretches…")
    chosen = sorted([*chosen, *look_again(own, chosen)], key=lambda c: c["start_sec"])
    moments = {m["id"]: m for m in [*redraw, *chosen]}
    to_design = sorted((m for m in moments.values() if m["id"] != "price"), key=lambda m: m["start_sec"])

    say(f"Step 2 of 4: designing {len(to_design)} graphics together…")
    others = [f"{price['props']['ticker']} share price chart"] if price else []
    # A slide Tevis asked to have redrawn is in `own` too. Leave it out here, or its graphic would "repeat" it.
    redrawn = {m["claim"] for m in redraw}
    context = {"script": script, "thesis": thesis, "own": [o for o in own if o["text"] not in redrawn], "others": others}
    cues, dropped = _design(ask, checker, to_design, context)
    left += dropped
    cues, repeats = _drop_repeats([*cues, *([price] if price else [])], context["own"], moments)
    left += repeats
    # Some designs don't survive the checks. Moments that lost their place only for lack of room take over, then new ones.
    kept_own = context["own"]
    spares, _ = choose([c for c in over if "same point" not in c["reason"]], kept_own, tl, density, title_cards, fixed=cues)
    spares += look_again(kept_own, [*cues, *spares])
    if spares:
        say(f"Step 2 of 4: designing {len(spares)} more…")
        moments.update({m["id"]: m for m in spares})
        try:
            more, dropped = _design(ask, checker, sorted(spares, key=lambda m: m["start_sec"]),
                                    {**context, "others": others + [_words_on(c) for c in cues]}, step="more", placed=cues)
        except DirectorError as e:
            log.warning("Director v2 couldn't design the spare moments: %s", e)
            more, dropped = [], [_leave_out(m, "The designer didn't answer for this one") for m in spares]
        left += dropped
        cues, repeats = _drop_repeats([*cues, *more], kept_own, moments)
        left += repeats
    left += [_leave_out(c, c["reason"]) for c in over if c["id"] not in moments]

    unreviewed = 0
    if cues:
        say(f"Step 3 of 4: drawing {len(cues)} stills…")
        pictures = sheets(cues)
        say("Step 4 of 4: checking how they look…")
        verdicts, unreviewed = _review(ask, pictures, cues, tl, context["own"])
        ready, fix, notes = [], [], {}
        for c in cues:
            verdict, reason = verdicts.get(c["id"], ("keep", ""))
            moment = moments[c["moment"]]
            if verdict == "drop":
                left.append(_leave_out(moment, reason or "The reviewer took it out", c))
            elif verdict == "fix" and c["moment"] != "price":
                fix.append(moment)
                notes[moment["id"]] = {"was": {"template": c["template"], "props": c["props"], "unit_ids": c["evidence"]["unit_ids"]},
                                       "problem": reason}
            elif verdict == "fix":  # its data comes from Yahoo Finance, so there's no wording to fix
                left.append(_leave_out(moment, reason, c))
            else:
                ready.append(c)
        if fix:
            say(f"Step 4 of 4: fixing {len(fix)} graphics…")
            fixed, dropped = _design(ask, checker, fix, {**context, "others": others + [_words_on(c) for c in ready]},
                                     notes=notes, retry=False, step="fix", placed=ready)
            left += dropped
            ready, repeats = _drop_repeats([*ready, *fixed], context["own"], moments)
            left += repeats
        cues = ready

    # Slides he placed a few seconds apart: each one ends when the next is due.
    cues = sorted(cues, key=lambda c: c["start_sec"])
    for c in cues:
        due = min((x["start_sec"] for x in [*kept_own, *cues] if x["start_sec"] > c["start_sec"]), default=c["end_sec"])
        if c["start_sec"] + 2.5 <= due < c["end_sec"]:
            c.update({"end_sec": round(due, 2), "duration_sec": round(due - c["start_sec"], 2)})

    return {
        "cues": cues,
        "left_out": sorted(left, key=lambda x: x["start_sec"]),
        "run": {"version": "v2", "prompt_version": PROMPT_VERSION, "density": density, "thesis": thesis,
                "limit": limits(density, tl.total)[0], "own": len(own), "minutes": round(tl.total / 60, 1),
                "quiet": len(quiet_stretches([*kept_own, *cues], tl, density)), "considered": len(cands), "unreviewed": unreviewed},
    }


def design_one(units: list[dict], item: dict, *, ask: Callable[[str, str, list], str], script: str = "",
               approvals: Optional[dict] = None, template_rules: Optional[dict] = None, own: Optional[list[dict]] = None) -> dict:
    """Make the graphic for a moment Tevis added from the left-out list. It comes back even if the fact lock holds it."""
    tl = Timeline(units)
    ids = [u for u in item.get("unit_ids") or [] if u in tl.index]
    if not ids:
        raise DirectorError("Those words are no longer in the edit.")
    moment = {**item, "unit_ids": ids}
    moment["start_sec"], moment["end_sec"] = tl.window(ids, moment.get("kind") or "")
    checker = Checker(tl, script, approvals, _allowed(template_rules), template_rules)
    prompt = design_prompt([moment], tl, script, "", own or [], checker.allowed, avoid=often_deleted(template_rules))
    rows = _answer(ask("design", prompt, []), "cues")["cues"]
    if not rows or not rows[0].get("template"):
        raise DirectorError(str((rows or [{}])[0].get("skip") or "The designer couldn't make a graphic for this moment.")[:200])
    cue, problem = checker.build(moment, rows[0])
    if not cue:
        raise DirectorError(problem)
    return cue


def make_ask(provider: str, api_key: str, models: dict[str, str], used: dict) -> Callable[[str, str, list], str]:
    """An `ask` that calls the real models and adds up what they used."""
    used.update({"provider": provider, "model": models["plan"], "review_model": models["review"], "calls": 0, "input_tokens": 0, "output_tokens": 0})

    def ask(step: str, prompt: str, images: list) -> str:
        model = models["review" if step == "review" else "plan"]
        text, tokens = call_model(provider, api_key, model, prompt, images)
        used["calls"] += 1
        used["input_tokens"] += tokens["input"]
        used["output_tokens"] += tokens["output"]
        log.info("Director v2 %s (%s): %d in, %d out", step, model, tokens["input"], tokens["output"])
        return text

    return ask


def director_key(cfg: dict, provider: str = "", api_key: str = "") -> tuple[str, str]:
    """(provider, API key) for the graphics director."""
    provider = (provider or cfg.get("motion_director_provider") or "gemini").strip().lower()
    # Only borrow the editor's key when it belongs to the same provider.
    editor_key = cfg.get("llm_editor_api_key") if (cfg.get("llm_editor_provider") or "").strip().lower() == provider else ""
    return provider, next((k.strip() for k in (api_key, cfg.get("motion_director_api_key"), editor_key) if (k or "").strip()), "")


def pick_models(cfg: dict, provider: str) -> dict[str, str]:
    plan_model = str(cfg.get("motion_director_v2_model") or "").strip() or DEFAULT_MODELS.get(provider, "")
    return {"plan": plan_model, "review": str(cfg.get("motion_review_model") or "").strip() or plan_model}


def draw_stills(cues: list[dict], out_dir: Path, video: str, motion_style: Optional[dict] = None) -> list[bytes]:
    stills = mot.render_motion_stills(cues, out_dir, motion_style=motion_style)
    missing = [c for c in cues if c["id"] not in stills]
    if missing:
        raise DirectorError(f"Couldn't draw “{missing[0].get('label') or missing[0]['template']}” to check it.")
    return contact_sheets(cues, stills, video)
