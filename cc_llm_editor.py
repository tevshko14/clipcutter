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

_SURVIVING_REPEAT_AUDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "earlier_uids": {"type": "array", "items": {"type": "integer"}},
                    "kept_uids": {"type": "array", "items": {"type": "integer"}},
                    "confidence": {"type": "string", "enum": ["high", "possible"]},
                    "kind": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["earlier_uids", "kept_uids", "confidence", "reason"],
            },
        }
    },
    "required": ["findings"],
}

_SURVIVING_REPEAT_AUDIT_PROMPT = """You are a senior YouTube rough-cut editor doing a FINAL REPETITION AUDIT on the surviving kept lines of a talking-head finance/investing video before export to DaVinci Resolve.

Every line below is CURRENTLY KEPT in the timeline:
[UID] (mm:ss | dur | gap_before) Spoken text

Your SINGLE mission: find EVERY leftover repetition, retake, or redo that slipped past the first rough-cut pass so the creator doesn't have to hunt for them manually in DaVinci Resolve.

SPECIFIC PATTERNS TO CATCH (even across multiple lines or longer pauses!):
1. MULTI-SENTENCE / PARAGRAPH REDOS: The speaker delivers 2-4 consecutive lines, pauses or resets, and re-delivers the same multi-sentence thought more cleanly (e.g. earlier_uids=[41,42,43], kept_uids=[45,46,47]).
2. BRIDGED RETAKES: The speaker says a point, utters a short meta-comment or false transition ("Wait, hold on.", "Let me rephrase that.", "Sorry.", "Actually no..."), and redoes the point. Include BOTH the earlier attempt AND the bridge/meta-comment in earlier_uids!
3. LONG-PAUSE RETAKES: The speaker pauses 10-45 seconds to check slides/notes, then repeats the same point cleanly.
4. UNEQUAL-LENGTH / PARAPHRASED RETAKES: Take 1 is a rough/shorter or differently worded version of Take 2 (or Take 1 trails off weakly and Take 2 nails the exact same point).
5. REDUNDANT RESTATED POINTS (within ~90 seconds): The speaker accidentally says the exact same takeaway twice in nearby lines so a viewer would think "didn't he just say that?"

STRICT PROTECTIONS (DO NOT FLAG!):
- NEVER flag numbered lists or multi-part enumerations ("Number one is earnings..." followed by "And number two is the multiple...").
- NEVER flag contrasts ("On one hand..." / "On the other hand...") or rhetorical progressions ("Not in 5 years. Probably not in 10 years.").
- NEVER flag a valid intro hook/preview just because the topic is covered deeply 2+ minutes later in the body, or a genuine outro recap at the very end.
- NEVER flag a follow-up sentence that adds meaningful NEW numbers, proof, or a new angle.

CONFIDENCE TIERS:
- "high": Clearly an accidental retake, stumble redo, bridged retake, or multi-sentence restart — definitely should be cut from the final video.
- "possible": Borderline paraphrased repetition where the two takes make a very similar point nearby and the creator might want to cut the weaker/earlier one in 1 click (safe review item — kept by default unless the creator clicks Cut).

RULES FOR UIDs:
- `earlier_uids` MUST all appear chronologically before `kept_uids` and MUST NOT overlap.
- Use ONLY exact integer UIDs from the transcript below.
- Return JSON ONLY: {"findings": [{"earlier_uids": [...], "kept_uids": [...], "confidence": "high"|"possible", "kind": "retake"|"multi_sentence_redo"|"bridged_retake"|"paraphrased_repeat", "reason": "brief explanation"}]}
- If the cut is already 100% repetition-free, return {"findings": []}."""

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


def _http_post_json(url: str, payload: dict, headers: dict, timeout: int = 95) -> dict:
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
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent"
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
                headers={"x-goog-api-key": api_key.strip()},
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
            "max_tokens": 4096,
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
        legacy_map = {
            "gemini-2.5-flash": "gemini-3.5-flash",
            "gemini-2.5-pro": "gemini-pro-latest",
            "gemini-2.5-flash-lite": "gemini-3.5-flash-lite",
        }
        first = legacy_map.get(mdl, mdl or "gemini-3.5-flash")
        chain = []
        for m in (first, "gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"):
            if m and m not in chain:
                chain.append(m)
        last_exc = None
        for g_mdl in chain:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{g_mdl}:generateContent"
            try:
                data = _http_post_json(
                    url,
                    {
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                    },
                    headers={"x-goog-api-key": api_key.strip()},
                )
                parts = data["candidates"][0]["content"]["parts"]
                return "".join(p.get("text", "") for p in parts)
            except Exception as e:
                last_exc = e
                continue
        raise last_exc or RuntimeError("Gemini custom request failed")
    if prov == "anthropic":
        data = _http_post_json(
            "https://api.anthropic.com/v1/messages",
            {
                "model": mdl,
                "max_tokens": 4096,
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


def _fmt_mmss(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60:02d}:{s % 60:02d}"


def audit_surviving_repetitions_with_ai(
    units: list[dict],
    script_text: str = "",
    provider: str = "",
    api_key: str = "",
    model: str = "",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> tuple[bool, list[dict], str]:
    """Pass 2 — Whole-Video Surviving-Cut Repetition Hunter.

    Reads ONLY the surviving kept transcript from top to bottom (1 single call for videos up to 260 kept lines)
    alongside the attached script, catching multi-sentence redos, bridged retakes, long-pause retakes, and
    paraphrased duplicates that slipped past Pass 1.

    - `high` confidence findings -> auto-cut earlier_uids AND return cluster spec for Take Selector.
    - `possible` confidence findings -> keep earlier_uids=True (zero false cuts!) AND return a
      `Possible Repeat` review cluster spec so the creator can nuke real repeats in 1 click before Resolve.

    Returns (units_changed, ai_repeat_clusters, note).
    """
    import cc_roughcut as rc

    prov = (provider or "").strip().lower()
    if prov in ("", "off"):
        if _agy_available():
            prov = "agy"
        else:
            return False, [], "repeat-audit skipped (no AI provider)"
    if prov in ("gemini", "openai", "anthropic") and not (api_key or "").strip():
        if _agy_available():
            prov = "agy"
        else:
            return False, [], "repeat-audit skipped (no API key)"
    if prov not in ("agy", "gemini", "openai", "anthropic", "mlx"):
        return False, [], "repeat-audit skipped"

    kept = [u for u in units if u.get("keep")]
    if len(kept) < 4:
        return False, [], "repeat-audit skipped (too short)"

    uid_map = {int(u["uid"]): u for u in units}
    kept_idx_by_uid = {int(u["uid"]): idx for idx, u in enumerate(kept)}

    # Build clean whole-video windows (260 kept units = ~25-35 min video in 1 single call!)
    win_size = 90 if prov == "mlx" else 260
    overlap = 20
    windows: list[tuple[int, int]] = []
    if len(kept) <= win_size:
        windows.append((0, len(kept)))
    else:
        cur = 0
        while cur < len(kept):
            nxt = min(len(kept), cur + win_size)
            windows.append((cur, nxt))
            if nxt >= len(kept):
                break
            cur = max(cur + 1, nxt - overlap)

    script_snippet = (script_text or "").strip()
    if len(script_snippet) > 12000:
        script_snippet = script_snippet[:12000] + "\n... [script truncated]"

    raw_findings: list[dict] = []
    try:
        for wi, (s_i, e_i) in enumerate(windows):
            if progress_cb:
                progress_cb(
                    round(96.5 + (wi / max(1, len(windows))) * 2.5, 1),
                    f"Hunting surviving repetitions ({wi + 1}/{len(windows)} · {prov})…",
                )
            lines = []
            for k in range(s_i, e_i):
                u = kept[k]
                dur = max(0.0, float(u["end"]) - float(u["start"]))
                gap_before = max(0.0, float(u["start"]) - float(kept[k - 1]["end"])) if k > 0 else 0.0
                lines.append(
                    f"[{u['uid']}] ({_fmt_mmss(float(u['start']))} | {dur:.1f}s | gap_before={gap_before:.1f}s) {u['text']}"
                )
            parts = []
            if script_snippet:
                parts.append(f"REFERENCE SCRIPT (intended structure — if two nearby blocks cover the same script point, the earlier one is likely a retake):\n{script_snippet}\n")
            parts.append(f"SURVIVING KEPT TRANSCRIPT ({e_i - s_i} lines):\n" + "\n".join(lines))
            user_msg = "\n".join(parts)

            raw = _call_provider_custom(
                prov,
                _SURVIVING_REPEAT_AUDIT_PROMPT,
                user_msg,
                api_key=api_key,
                model=model,
                schema=_SURVIVING_REPEAT_AUDIT_SCHEMA,
            )
            parsed = _parse_json(raw)
            for f in (parsed.get("findings") or []):
                if isinstance(f, dict):
                    raw_findings.append(f)
    except Exception as e:
        return False, [], f"repeat-audit fallback ({str(e)[:60]})"

    # Validate, deduplicate, and enforce safety rails
    seen_earlier: set[int] = set()
    validated: list[dict] = []
    max_high_cut_units = max(4, int(len(kept) * 0.35))
    high_cut_count = 0

    for f in raw_findings:
        try:
            e_uids = sorted({int(x) for x in (f.get("earlier_uids") or []) if int(x) in kept_idx_by_uid})
            k_uids = sorted({int(x) for x in (f.get("kept_uids") or []) if int(x) in kept_idx_by_uid})
        except Exception:
            continue
        if not e_uids or not k_uids:
            continue
        if set(e_uids) & set(k_uids):
            continue
        if max(e_uids) >= min(k_uids):
            continue
        if any(uid in seen_earlier for uid in e_uids):
            continue

        e_units = [uid_map[u] for u in e_uids]
        k_units = [uid_map[u] for u in k_uids]
        span_gap = max(0.0, float(k_units[0]["start"]) - float(e_units[-1]["end"]))
        # Guard against flagging a legitimate intro preview vs deep-dive body >120s apart
        if span_gap > 120.0:
            continue

        e_txt = " ".join(u["text"] for u in e_units).strip()
        k_txt = " ".join(u["text"] for u in k_units).strip()
        if rc._is_sequential_continuation(e_txt, k_txt, span_gap):
            continue

        conf = str(f.get("confidence") or "possible").strip().lower()
        if conf not in ("high", "possible"):
            conf = "possible"
        kind = str(f.get("kind") or "retake").strip().lower()
        reason = str(f.get("reason") or "Repeated point detected").strip()[:140]

        if conf == "high":
            if high_cut_count + len(e_uids) > max_high_cut_units:
                conf = "possible"
            else:
                high_cut_count += len(e_uids)

        for uid in e_uids:
            seen_earlier.add(uid)
        validated.append({
            "earlier_uids": e_uids,
            "kept_uids": k_uids,
            "confidence": conf,
            "kind": kind,
            "reason": reason,
        })

    changed = False
    n_high = 0
    n_possible = 0
    for item in validated:
        if item["confidence"] == "high":
            n_high += 1
            for uid in item["earlier_uids"]:
                u = uid_map.get(uid)
                if u and u.get("keep"):
                    u["keep"] = False
                    u["auto_keep"] = False
                    u["cut_category"] = "retake"
                    u["cut_reason"] = f"AI repeat audit ({item['reason']})"
                    changed = True
        else:
            n_possible += 1

    return changed, validated, f"repeat-audit:{prov} (high_cut={n_high}, possible={n_possible})"


def refine_cuts_with_llm(
    units: list[dict],
    provider: str,
    api_key: str = "",
    model: str = "",
    progress_cb: Optional[Callable[[float, str], None]] = None,
    script_text: str = "",
    lessons: str = "",
) -> tuple[list[dict], str]:
    """Run an LLM Editorial Cut Pass over all transcript units (whole-video for cloud models + script context).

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

    # Cloud models (Gemini/Claude/OpenAI/AGY) handle entire 20-25 min videos in 1 single pass (up to 240 units),
    # eliminating 52-unit boundary blind spots! Local 7B MLX keeps tighter 52-unit windows.
    windows: list[tuple[int, int]] = []
    if prov == "mlx":
        if n <= 75:
            windows.append((0, n))
        else:
            windows.append((0, 70))
            cur = 70
            while cur < n:
                nxt = min(n, cur + 52)
                windows.append((cur, nxt))
                cur = nxt
    else:
        if n <= 240:
            windows.append((0, n))
        else:
            cur = 0
            while cur < n:
                nxt = min(n, cur + 180)
                windows.append((cur, nxt))
                cur = nxt

    script_snippet = (script_text or "").strip()
    if len(script_snippet) > 14000:
        script_snippet = script_snippet[:14000] + "\n... [script truncated]"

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
            ctx_n = 10 if prov == "mlx" else 22
            body = _format_window(units, s_idx, e_idx, ctx_before=ctx_n, ctx_after=ctx_n)
            script_hdr = (
                f"REFERENCE SCRIPT (use to recognize multi-sentence retakes / repeated passes of the same section; "
                f"still KEEP good off-script commentary):\n{script_snippet}\n\n"
                if script_snippet else ""
            )
            user_msg = (
                f"TARGET RANGE to evaluate: UIDs [{s_uid}] through [{e_uid}].\n"
                f"Lines marked [CTX-PREV] or [CTX-NEXT] are surrounding context only — do NOT output cuts for them.\n\n"
                f"{script_hdr}"
                f"{lessons + chr(10) * 2 if lessons else ''}"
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
