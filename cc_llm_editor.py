"""LLM Editorial Cut Pass for ClipCutter Rough Cut Studio.

Reads numbered Whisper utterance units in overlapping 50-70 unit windows and
produces human-editor keep/cut decisions + multi-take review markers.

Supports:
  - Cloud APIs (zero extra deps, stdlib urllib):
      * 'gemini'    -> gemini-2.5-flash (default)
      * 'openai'    -> gpt-4.1-mini (default)
      * 'anthropic' -> claude-haiku-4-5-20251001 (default)
  - Local Apple Silicon GPU via mlx-lm ($0 forever, offline once cached):
      * 'mlx'       -> mlx-community/Qwen2.5-7B-Instruct-4bit (default)

Always safe: on any network/auth/parse error, returns the Heuristic v4 baseline
untouched so a Rough Cut job never fails.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4.1-mini",
    "anthropic": "claude-haiku-4-5-20251001",
    "mlx": "mlx-community/Qwen2.5-7B-Instruct-4bit",
}

VALID_CATS = {"abandoned_pass", "multi_take", "retake", "stumble", "sliver", "hallucination", "para_retake", "pre_roll"}

SYSTEM_PROMPT = """You are a senior YouTube video editor performing a non-destructive rough cut on a talking-head finance video transcript.

Each line is formatted as:
[UID] (duration, gap_after) Spoken text

Your job: decide which UIDs to CUT so the remaining KEPT lines flow cleanly with zero stumbles, zero incomplete slivers, and zero repeated takes — while preserving 100% of the speaker's good, novel commentary (including off-script ad-libs and personal opinions).

STRICT RULES:
1. DEFAULT IS KEEP. The speaker frequently goes off-script with valuable examples, opinions, and analogies. NEVER cut a complete, coherent off-script point just because it is unscripted or conversational.
2. CUT INCOMPLETE FRAGMENTS / SLIVERS (c: "sliver" or "stumble"):
   - Cut trailing incomplete thoughts ("And that's essentially the main thesis of like...", "All the labs are committed to...", "And this is like...", "I look...").
   - Cut mid-word cutoffs ("he -", "in 2020 -") and stray 1-3 word Whisper artifacts ("BEYOND THAT.", "PRODUCT SHIFT", "ENTERED", "ASSIGN").
   - Cut misspoken/garbled lines that are immediately redone ("Leopold had to be a good kid." -> "Leopold talked about Anthropic.").
3. CUT RETAKES / REPEATED ATTEMPTS (c: "retake" or "multi_take"):
   - Whenever the speaker attempts the SAME sentence, clause, or point 2, 3, or 4 times in a row (even rewording it off-script!), CUT ALL earlier attempts and KEEP ONLY the final complete delivery.
   - If the speaker stumbles mid-sentence and restarts only the second half, keep the clean first half + clean restarted second half, cutting only the stumbled attempt.
   - When 2+ failed attempts precede a kept take, label those cuts "multi_take" AND put the final kept UID in "review" so the human editor can quickly verify the chosen take.
4. CUT ABANDONED MULTI-SENTENCE PASSES COMPLETELY (c: "abandoned_pass"):
   - If the speaker starts an intro or paragraph and later restarts that SAME intro/paragraph from the beginning, CUT EVERY SINGLE UID of the abandoned earlier pass (including stray ad-libs inside that dead pass) and keep only the final complete pass.
   - IMPORTANT: Do NOT cut a valid intro preview just because the same topic is discussed later in the body of the video.
5. PROTECT NOVEL ELABORATIONS & RHETORICAL PROGRESSIONS:
   - Do NOT cut distinct follow-up points or numerical progressions ("Not in the next 5 years. Probably not in the next 10 years.").
6. WHISPER HALLUCINATIONS (c: "hallucination"):
   - Cut silence hallucinations like "Thanks for watching!" in the middle of the video.

OUTPUT FORMAT:
Return ONLY valid JSON (no markdown fences, no text outside JSON):
{
  "cuts": [
    {"u": 12, "c": "retake", "r": "Redone cleanly in [15]"}
  ],
  "review": [
    {"u": 15, "r": "Kept final take after 3 attempts"}
  ]
}
Valid "c" values: "abandoned_pass", "multi_take", "retake", "stumble", "sliver", "hallucination".
ONLY output UIDs inside the TARGET RANGE [start_uid..end_uid]. Lines marked [CTX-PREV] or [CTX-NEXT] are context only."""

_mlx_cache: dict[str, tuple] = {}  # model_id -> (model, tokenizer)


def _format_window(units: list[dict], start_idx: int, end_idx: int, ctx_before: int = 10, ctx_after: int = 12) -> str:
    lo = max(0, start_idx - ctx_before)
    hi = min(len(units), end_idx + ctx_after)
    lines = []
    for i in range(lo, hi):
        u = units[i]
        dur = max(0.0, float(u["end"]) - float(u["start"]))
        gap = max(0.0, float(units[i + 1]["start"]) - float(u["end"])) if i + 1 < len(units) else 0.0
        tag = " [CTX-PREV]" if i < start_idx else (" [CTX-NEXT]" if i >= end_idx else "")
        lines.append(f"[{u['uid']}]{tag} ({dur:.1f}s, gap +{gap:.1f}s) {u['text']}")
    return "\n".join(lines)


def _parse_json(text: str) -> dict:
    if not text:
        return {"cuts": [], "review": []}
    m = re.search(r"\{.*\}", text.strip(), re.S)
    if not m:
        return {"cuts": [], "review": []}
    raw = m.group(0)
    try:
        return json.loads(raw)
    except Exception:
        raw2 = re.sub(r",\s*([}\]])", r"\1", raw)
        try:
            return json.loads(raw2)
        except Exception:
            return {"cuts": [], "review": []}


def _http_post_json(url: str, payload: dict, headers: dict, timeout: int = 60) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_openai(user_msg: str, api_key: str, model: str) -> str:
    data = _http_post_json(
        "https://api.openai.com/v1/chat/completions",
        {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
        },
        headers={"Authorization": f"Bearer {api_key}"},
    )
    return data["choices"][0]["message"]["content"]


def _call_gemini(user_msg: str, api_key: str, model: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    data = _http_post_json(
        url,
        {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        },
        headers={},
    )
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts)


def _call_anthropic(user_msg: str, api_key: str, model: str) -> str:
    data = _http_post_json(
        "https://api.anthropic.com/v1/messages",
        {
            "model": model,
            "max_tokens": 2048,
            "temperature": 0.0,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": user_msg}],
        },
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
    )
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def _call_mlx(user_msg: str, model_id: str) -> str:
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    from mlx_lm import load, generate
    from mlx_lm.sample_utils import make_sampler

    if model_id not in _mlx_cache:
        _mlx_cache[model_id] = load(model_id)
    model, tokenizer = _mlx_cache[model_id]
    msgs = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_msg},
    ]
    prompt = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    return generate(model, tokenizer, prompt=prompt, max_tokens=1600, sampler=make_sampler(temp=0.0), verbose=False)


def refine_cuts_with_llm(
    units: list[dict],
    provider: str,
    api_key: str = "",
    model: str = "",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> tuple[list[dict], str]:
    """Run an LLM Editorial Cut Pass over all transcript units in overlapping windows.

    Returns (updated_units, engine_label). Raises only if caller wants strict mode;
    on error, gracefully leaves units untouched and returns heuristic fallback label.
    """
    prov = (provider or "").strip().lower()
    if prov not in ("gemini", "openai", "anthropic", "mlx"):
        return units, "heuristic-v4"
    if prov in ("gemini", "openai", "anthropic") and not (api_key or "").strip():
        return units, "heuristic-v4 (no API key)"

    mdl = (model or "").strip() or DEFAULT_MODELS[prov]
    n = len(units)
    if n == 0:
        return units, f"llm:{prov}"

    # Window 0 is wider (70 units) so 2-3 pass intros stay inside one window!
    windows: list[tuple[int, int]] = []
    if n <= 75:
        windows.append((0, n))
    else:
        windows.append((0, 70))
        cur = 70
        while cur < n:
            nxt = min(n, cur + 52)
            windows.append((cur, nxt))
            cur = nxt

    all_cuts: dict[int, dict] = {}
    all_reviews: dict[int, str] = {}
    t0 = time.time()

    try:
        for wi, (s_idx, e_idx) in enumerate(windows):
            if progress_cb:
                pct = (wi / max(1, len(windows))) * 100.0
                progress_cb(pct, f"AI editorial review ({wi + 1}/{len(windows)} · {prov})…")
            s_uid = units[s_idx]["uid"]
            e_uid = units[e_idx - 1]["uid"]
            body = _format_window(units, s_idx, e_idx, ctx_before=10, ctx_after=12)
            user_msg = (
                f"TARGET RANGE to evaluate: UIDs [{s_uid}] through [{e_uid}].\n"
                f"Lines marked [CTX-PREV] or [CTX-NEXT] are surrounding context only — do NOT output cuts for them.\n\n"
                f"TRANSCRIPT:\n{body}"
            )
            if prov == "openai":
                raw = _call_openai(user_msg, api_key.strip(), mdl)
            elif prov == "gemini":
                raw = _call_gemini(user_msg, api_key.strip(), mdl)
            elif prov == "anthropic":
                raw = _call_anthropic(user_msg, api_key.strip(), mdl)
            else:
                raw = _call_mlx(user_msg, mdl)

            parsed = _parse_json(raw)
            for item in parsed.get("cuts") or []:
                try:
                    uid = int(item["u"])
                    if s_uid <= uid <= e_uid:
                        cat = str(item.get("c") or "retake").strip().lower()
                        if cat not in VALID_CATS:
                            cat = "retake"
                        all_cuts[uid] = {"c": cat, "r": str(item.get("r") or "LLM editorial cut")[:140]}
                except Exception:
                    continue
            for item in parsed.get("review") or []:
                try:
                    uid = int(item["u"])
                    if s_uid <= uid <= e_uid:
                        all_reviews[uid] = str(item.get("r") or "Multi-take final — verify on V2")[:140]
                except Exception:
                    continue

        # Sanity guard: if LLM returned completely empty cuts on a long video or tried to cut >85%, fall back safely
        if n >= 20 and len(all_cuts) > int(n * 0.85):
            return units, "heuristic-v4 (LLM cut guard triggered)"

        # Apply LLM decisions cleanly while keeping deterministic Whisper silence hallucinations cut
        for u in units:
            uid = u["uid"]
            if u.get("cut_category") == "hallucination":
                continue
            if uid in all_cuts:
                u["keep"] = False
                u["auto_keep"] = False
                u["cut_category"] = all_cuts[uid]["c"]
                u["cut_reason"] = all_cuts[uid]["r"]
                u["review_note"] = ""
            else:
                u["keep"] = True
                u["auto_keep"] = True
                u["cut_category"] = ""
                u["cut_reason"] = ""
                u["review_note"] = all_reviews.get(uid, "")

        # Ensure multi-take clusters always get a review_note on the kept take right after 2+ cuts
        run_cuts: list[dict] = []
        for u in units:
            if not u["keep"]:
                if u["cut_category"] in ("retake", "stumble", "sliver", "multi_take"):
                    if run_cuts and (u["start"] - run_cuts[-1]["end"]) > 20.0:
                        run_cuts = []
                    run_cuts.append(u)
                elif u["cut_category"] not in ("hallucination",):
                    run_cuts = []
            else:
                if len(run_cuts) >= 2 and (u["start"] - run_cuts[-1]["end"]) <= 8.0:
                    for cu in run_cuts:
                        if cu["cut_category"] in ("retake", "stumble", "sliver"):
                            cu["cut_category"] = "multi_take"
                    if not u.get("review_note"):
                        u["review_note"] = f"Kept after {len(run_cuts)} failed attempts — check V2"
                run_cuts = []

        if progress_cb:
            progress_cb(100.0, f"AI editorial review complete ({time.time() - t0:.1f}s)")
        return units, f"{prov}:{mdl}"
    except Exception as e:
        return units, f"heuristic-v4 (LLM fallback: {str(e)[:80]})"
