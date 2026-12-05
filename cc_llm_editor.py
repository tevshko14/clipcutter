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
    "agy": "default",
    "gemini": "gemini-3.5-flash",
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
   - Whenever the speaker attempts the SAME sentence, clause, or core point 2, 3, or 4 times in a row — INCLUDING heavily paraphrased off-script retakes where they pause/reset and reword the exact same idea better — CUT ALL earlier attempts and KEEP ONLY the final complete delivery.
   - If the speaker stumbles mid-sentence and restarts only the second half, keep the clean first half + clean restarted second half, cutting only the stumbled attempt.
   - When 2+ failed attempts precede a kept take, label those cuts "multi_take" AND put the final kept UID in "review" so the human editor can quickly verify the chosen take.
4. CUT ABANDONED MULTI-SENTENCE PASSES COMPLETELY (c: "abandoned_pass"):
   - If the speaker starts an intro or paragraph and later restarts that SAME intro/paragraph from the beginning, CUT EVERY SINGLE UID of the abandoned earlier pass (including stray ad-libs inside that dead pass) and keep only the final complete pass.
   - IMPORTANT: Do NOT cut a valid intro preview just because the same topic is discussed later in the body of the video.
5. PROTECT MULTI-PART STATEMENTS, ENUMERATIONS & RHETORICAL PROGRESSIONS:
   - NEVER cut two halves of a multi-part statement or numbered list as retakes! Example: "Number one is the earnings that company generates." followed by "And number two is the multiple that investors are willing to assign to these earnings." -> KEEP BOTH!
   - Do NOT cut distinct follow-up points, contrasts ("On one hand..." / "On the other hand..."), or numerical progressions ("Not in the next 5 years. Probably not in the next 10 years.").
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

_AGY_CUT_SCHEMA = {
    "type": "object",
    "properties": {
        "cuts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "u": {"type": "integer"},
                    "c": {"type": "string"},
                    "r": {"type": "string"},
                },
                "required": ["u", "c", "r"],
            },
        },
        "review": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "u": {"type": "integer"},
                    "r": {"type": "string"},
                },
                "required": ["u", "r"],
            },
        },
    },
    "required": ["cuts", "review"],
}

_TAKE_VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "is_retake": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["id", "is_retake"],
            },
        }
    },
    "required": ["decisions"],
}

_TAKE_VERIFY_PROMPT = """You are a senior YouTube rough-cut editor verifying candidate Take 1 vs Take 2 pairs from a talking-head investing video.

For EACH candidate item below, decide `is_retake`:
- `is_retake: true` ONLY when Take 2 is a **replacement / redo** of the SAME point or sentence as Take 1 (even if the speaker paraphrased or reworded it off-script after a pause/stumble!). If both stayed in the final video, it would sound redundant or like a mistake.
- `is_retake: false` when Take 1 and Take 2 are **different points or two halves of the same thought/list** that BOTH belong in the final video!
  - Example (`false`): Take 1 = "Number one is the earnings that company generates." | Take 2 = "And number two is the multiple that investors are willing to assign to these earnings." -> Two halves of one statement -> `is_retake: false`!
  - Example (`false`): Take 1 = "Revenue grew 35% year over year." | Take 2 = "And operating margins expanded to 18%." -> Sequential facts -> `is_retake: false`!
  - Example (`true`): Take 1 = "SoFi grew its member base by 35% last quarter." | Take 2 = "Last quarter SoFi added over a third more members year over year." -> Paraphrased redo of the exact same fact -> `is_retake: true`!
  - Example (`true`): Take 1 = "The reason this stock is mispriced is because Wall Street..." | Take 2 = "The big reason Wall Street is mispricing this company is..." -> Restarted / reworded take -> `is_retake: true`!

IMPORTANT: Do NOT use any tools, do NOT inspect files, do NOT run commands. Return ONLY valid JSON matching the schema."""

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
    legacy_map = {
        "gemini-2.5-flash": "gemini-3.5-flash",
        "gemini-2.5-pro": "gemini-pro-latest",
        "gemini-2.5-flash-lite": "gemini-3.5-flash-lite",
    }
    first = legacy_map.get((model or "").strip(), (model or "gemini-3.5-flash").strip())
    chain = []
    for m in (first, "gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"):
        if m and m not in chain:
            chain.append(m)
    last_exc = None
    for mdl in chain:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
        try:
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
        except Exception as e:
            last_exc = e
            continue
    raise last_exc or RuntimeError("Gemini editorial request failed")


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


def _call_agy(user_msg: str, system_prompt: str = SYSTEM_PROMPT, schema: Optional[dict] = None, timeout_sec: int = 75) -> str:
    import cc_producer as prod
    full_prompt = (
        f"{system_prompt}\n\n"
        "IMPORTANT: Do NOT call any tools, do NOT run shell commands, and do NOT read or write files. "
        "Respond directly with JSON only.\n\n"
        f"{user_msg}"
    )
    _, data = prod.call_agy(full_prompt, schema or _AGY_CUT_SCHEMA, timeout_sec=timeout_sec)
    return json.dumps(data)


def _agy_available() -> bool:
    try:
        import shutil
        import cc_producer as prod
        b = prod.get_agy_bin()
        return bool(b and (os.path.exists(b) or shutil.which(b)))
    except Exception:
        return False


def _call_provider_custom(
    prov: str,
    system_prompt: str,
    user_msg: str,
    api_key: str = "",
    model: str = "",
    schema: Optional[dict] = None,
) -> str:
    mdl = (model or "").strip() or DEFAULT_MODELS.get(prov, "")
    if prov == "agy":
        return _call_agy(user_msg, system_prompt=system_prompt, schema=schema, timeout_sec=65)
    if prov == "openai":
        data = _http_post_json(
            "https://api.openai.com/v1/chat/completions",
            {
                "model": mdl,
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_msg},
                ],
            },
            headers={"Authorization": f"Bearer {api_key.strip()}"},
        )
        return data["choices"][0]["message"]["content"]
    if prov == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key.strip()}"
        data = _http_post_json(
            url,
            {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            },
            headers={},
        )
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    if prov == "anthropic":
        data = _http_post_json(
            "https://api.anthropic.com/v1/messages",
            {
                "model": mdl,
                "max_tokens": 2048,
                "temperature": 0.0,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_msg}],
            },
            headers={"x-api-key": api_key.strip(), "anthropic-version": "2023-06-01"},
        )
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    if prov == "mlx":
        os.environ["HF_HUB_DISABLE_XET"] = "1"
        from mlx_lm import load, generate
        from mlx_lm.sample_utils import make_sampler
        if mdl not in _mlx_cache:
            _mlx_cache[mdl] = load(mdl)
        m_obj, tok = _mlx_cache[mdl]
        prompt = tok.apply_chat_template(
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_msg}],
            tokenize=False,
            add_generation_prompt=True,
        )
        return generate(m_obj, tok, prompt=prompt, max_tokens=1200, sampler=make_sampler(temp=0.0), verbose=False)
    raise ValueError(f"Unsupported provider: {prov}")


def verify_take_clusters_with_ai(
    units: list[dict],
    prevet_data: dict,
    provider: str = "",
    api_key: str = "",
    model: str = "",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> tuple[bool, str]:
    """Fast 1-shot semantic verification of multi-take clusters + missed paraphrased retakes.

    - Vetoes false-positive clusters (e.g. "Number one..." + "And number two..." -> restores both to keep=True).
    - Catches missed off-script paraphrased retakes separated by a reset pause or topic overlap.
    - Non-fatal: returns (False, reason) on any error or when no AI provider is available.
    """
    import cc_roughcut as rc

    prov = (provider or "").strip().lower()
    if prov in ("", "off"):
        if _agy_available():
            prov = "agy"
        else:
            return False, "skipped (no AI provider)"
    if prov in ("gemini", "openai", "anthropic") and not (api_key or "").strip():
        if _agy_available():
            prov = "agy"
        else:
            return False, "skipped (no API key)"
    if prov not in ("agy", "gemini", "openai", "anthropic", "mlx"):
        return False, "skipped"

    uid_map = {int(u["uid"]): u for u in units}
    items: list[dict] = []
    cluster_meta: dict[str, dict] = {}
    missed_meta: dict[str, tuple[dict, dict]] = {}

    # Set A: Verify existing candidate clusters (skip opening pre-roll)
    clustered_uids: set[int] = set()
    for cl in (prevet_data.get("take_clusters") or []):
        if cl.get("is_preroll"):
            continue
        takes = cl.get("takes") or []
        if len(takes) < 2:
            continue
        for t in takes:
            for uid in (t.get("unit_ids") or []):
                clustered_uids.add(int(uid))
        cid = f"C_{cl['id']}"
        cluster_meta[cid] = cl
        t_first = takes[0]
        t_last = takes[-1]
        gap = max(0.0, float(t_last["start"]) - float(t_first["end"]))
        items.append({
            "id": cid,
            "kind": "verify_cluster",
            "before": (cl.get("before_text") or "")[-80:],
            "take1": t_first.get("text", "")[:220],
            "gap_sec": round(gap, 2),
            "take2": t_last.get("text", "")[:220],
            "after": (cl.get("after_text") or "")[:80],
        })

    # Set B: Scan consecutive kept pairs for missed paraphrased off-script retakes
    kept_units = [u for u in units if u.get("keep") and int(u["uid"]) not in clustered_uids]
    missed_cands: list[tuple[float, dict, dict, float]] = []
    for k in range(len(kept_units) - 1):
        u = kept_units[k]
        v = kept_units[k + 1]
        du = float(u["end"]) - float(u["start"])
        dv = float(v["end"]) - float(v["start"])
        if du < 1.8 or dv < 1.8:
            continue
        if min(du, dv) / max(du, dv, 0.1) < 0.42:
            continue
        ut = rc.normalize_text(u.get("text", ""))
        vt = rc.normalize_text(v.get("text", ""))
        if len(ut) < 5 or len(vt) < 5:
            continue
        gap = max(0.0, float(v["start"]) - float(u["end"]))
        if gap > 12.0:
            continue
        if rc._is_sequential_continuation(u.get("text", ""), v.get("text", ""), gap):
            continue
        sem_sh, sem_jacc, _ = rc._semantic_overlap_stats(ut, vt)
        # Candidate if there's a reset pause (>=0.70s) OR meaningful topic hint (sem_sh >= 1 within 6s)
        if gap >= 0.70 or (sem_sh >= 1 and gap <= 6.0):
            score = (sem_jacc * 3.0) + (0.6 if sem_sh >= 1 else 0.0) + min(1.2, gap * 0.35)
            missed_cands.append((score, u, v, gap))

    missed_cands.sort(key=lambda x: x[0], reverse=True)
    for idx_m, (_, u, v, gap) in enumerate(missed_cands[:14]):
        mid = f"M_{idx_m + 1}"
        missed_meta[mid] = (u, v)
        items.append({
            "id": mid,
            "kind": "check_paraphrased_retake",
            "take1": (u.get("text") or "")[:220],
            "gap_sec": round(gap, 2),
            "take2": (v.get("text") or "")[:220],
        })

    if not items:
        return False, "no candidates"

    if progress_cb:
        progress_cb(96.0, f"Verifying {len(items)} take pairs with AI ({prov})…")

    lines = []
    for it in items:
        ctx_b = f" | Before: {it['before']}" if it.get("before") else ""
        ctx_a = f" | After: {it['after']}" if it.get("after") else ""
        lines.append(
            f"- ID={it['id']} (gap {it['gap_sec']}s){ctx_b}\n"
            f"  Take 1: \"{it['take1']}\"\n"
            f"  Take 2: \"{it['take2']}\"{ctx_a}"
        )
    user_msg = (
        f"Evaluate these {len(items)} pairs and return JSON {{\"decisions\": [{{\"id\": ..., \"is_retake\": true|false, \"reason\": ...}}]}}:\n\n"
        + "\n".join(lines)
    )

    try:
        raw = _call_provider_custom(
            prov,
            _TAKE_VERIFY_PROMPT,
            user_msg,
            api_key=api_key,
            model=model,
            schema=_TAKE_VERIFY_SCHEMA,
        )
        parsed = _parse_json(raw)
        decs = parsed.get("decisions") or []
        if not decs:
            return False, f"{prov}: empty response"

        changed = False
        vetoed = 0
        caught = 0
        for d in decs:
            did = str(d.get("id") or "")
            is_ret = bool(d.get("is_retake"))
            reason = str(d.get("reason") or "")[:120]

            if did in cluster_meta and not is_ret:
                # Veto false-positive cluster -> restore all earlier takes in this cluster to keep=True!
                cl = cluster_meta[did]
                for t in (cl.get("takes") or []):
                    for uid in (t.get("unit_ids") or []):
                        u = uid_map.get(int(uid))
                        if u and not u.get("keep"):
                            u["keep"] = True
                            u["auto_keep"] = True
                            u["cut_category"] = ""
                            u["cut_reason"] = ""
                            changed = True
                vetoed += 1
            elif did in missed_meta and is_ret:
                u1, u2 = missed_meta[did]
                if u1.get("keep") and u2.get("keep"):
                    u1["keep"] = False
                    u1["auto_keep"] = False
                    u1["cut_category"] = "retake"
                    u1["cut_reason"] = f"AI retake ({reason or 'paraphrased redo'})"
                    changed = True
                    caught += 1

        return changed, f"take-verify:{prov} (vetoed={vetoed}, caught={caught})"
    except Exception as e:
        return False, f"take-verify fallback ({str(e)[:60]})"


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
    if prov not in ("agy", "gemini", "openai", "anthropic", "mlx"):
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
            if prov == "agy":
                raw = _call_agy(user_msg, system_prompt=SYSTEM_PROMPT, schema=_AGY_CUT_SCHEMA, timeout_sec=75)
            elif prov == "openai":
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
