"""ClipCutter Channel Finance Whisper Glossary (Layered on TOP of mlx-whisper + WhisperX 20ms Alignment).

Never replaces WhisperX — preserves 100% of 20ms wav2vec2 word timestamps while fixing common
Whisper phonetic/spelling errors on niche finance, AI, and semiconductor names (e.g.
`EnScale` -> `Nscale`, `Navius`/`Nebeus` -> `Nebius`, `Core Weave` -> `CoreWeave`, `Sofie` -> `SoFi`).

Also supplies a concise natural-prose `initial_prompt` seed so Whisper gets these names right
on Pass 1 before post-alignment normalization even needs to intervene.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cc_config import APP_DIR, load_config
from cc_log import log

GLOSSARY_PATH = APP_DIR / "finance_glossary.json"

# Canonical default channel finance dictionary:
#   canonical -> list of common Whisper mishearings / variants (case-insensitive)
DEFAULT_GLOSSARY_ENTRIES: List[Dict[str, Any]] = [
    {"canonical": "Nscale", "aliases": ["enscale", "en scale", "inscale", "n scale", "n-scale"]},
    {"canonical": "Nebius", "aliases": [
        "navius", "nebeus", "nebius", "nebious", "nebyus", "neveus", "nevius", "nevis", "nebs",
        "nebby", "nebbys", "nebbies", "nebias", "neby", "nambias", "navias",
    ]},
    {"canonical": "CoreWeave", "aliases": [
        "core weave", "core-weave", "corweave", "cor weave", "cor-weave",
        "corewave", "core wave", "core-wave", "corwave", "cor wave",
        "core we've", "core weve", "korweave",
        "kor weave", "car weave", "court weave", "co-weave", "coweave",
        "core weaves", "corewaves", "core waves",
        "coree", "core e", "cor e", "core-e",
        "core reef", "core reefs", "cor reef", "core wreath", "core leaf",
        "core eve", "core brief", "core grief", "corrie", "corwee", "corvii",
    ]},
    {"canonical": "ClickHouse", "aliases": [
        "click house", "click-house", "clickhouse", "click houses",
        "clichouse", "clikhouse", "quick house", "click hows", "click how's",
        "click how", "clique house", "flick house", "clink house",
        "click now is", "click now's", "click nows", "clickouts", "clickout",
    ]},
    {"canonical": "Avride", "aliases": ["av ride", "av-ride", "a v ride", "abride", "avright"]},
    {"canonical": "Toloka", "aliases": ["to loka", "toloca", "ta loca", "tuloka"]},
    {"canonical": "TripleTen", "aliases": ["triple ten", "triple-ten", "triple 10"]},
    {"canonical": "CRWV", "aliases": ["c r w v", "cr wv"]},
    {"canonical": "Neocloud", "aliases": ["neo cloud", "neo-cloud", "neocloud"]},
    {"canonical": "Neoclouds", "aliases": ["neo clouds", "neo-clouds", "neoclouds"]},
    {"canonical": "SoFi", "aliases": ["sofie", "sofy", "so fi", "so-fi", "sophie", "sofa"]},
    {"canonical": "NVIDIA", "aliases": ["in vidia", "envidia", "nividia", "n vidia"]},
    {"canonical": "SpaceX", "aliases": ["space x", "space-x", "space next", "spacex"]},
    {"canonical": "BitMine", "aliases": ["bit mine", "bit-mine", "bitmine", "bitmind", "bit mind"]},
    {"canonical": "Rocket Lab", "aliases": ["rocketlab", "rocket lab", "rocklab"]},
    {"canonical": "Ondas", "aliases": ["ondus", "ondas"]},
    {"canonical": "Broadcom", "aliases": ["broad com", "broad-com", "broadcomm"]},
    {"canonical": "Credo", "aliases": ["creedo", "kredo", "credo"]},
    {"canonical": "Robinhood", "aliases": ["robin hood", "robin-hood"]},
    {"canonical": "Palantir", "aliases": ["palanteer", "palentir", "palantir"]},
    {"canonical": "TSMC", "aliases": ["tsm c", "t s m c"]},
    {"canonical": "ASML", "aliases": ["a s m l", "as ml"]},
    {"canonical": "Micron", "aliases": ["micro on", "mycron"]},
    {"canonical": "HBM", "aliases": ["h b m"]},
    {"canonical": "HBM3", "aliases": ["hbm 3", "h b m 3"]},
    {"canonical": "HBM3E", "aliases": ["hbm 3e", "hbm3 e", "h b m 3e"]},
    {"canonical": "HBM4", "aliases": ["hbm 4", "h b m 4"]},
    {"canonical": "NVLink", "aliases": ["nv link", "nv-link", "envy link", "n v link"]},
    {"canonical": "Blackwell", "aliases": ["black well", "black-well"]},
    {"canonical": "Rubin", "aliases": ["reuben", "ruben"]},
    {"canonical": "CapEx", "aliases": ["cap ex", "cap-ex", "capex", "cap x"]},
    {"canonical": "OpEx", "aliases": ["op ex", "op-ex", "opex"]},
    {"canonical": "EBITDA", "aliases": ["ebida", "ebit da", "e bit da", "ebita", "ebitda"]},
    {"canonical": "FCF", "aliases": ["f c f"]},
    {"canonical": "GAAP", "aliases": ["gaap"]},
    {"canonical": "Non-GAAP", "aliases": ["non gaap", "nongaap", "non-gaap"]},
    {"canonical": "10-Q", "aliases": ["10q", "10 q", "ten q", "ten-q", "tank queue", "tank q"]},
    {"canonical": "10-K", "aliases": ["10k", "10 k", "ten k", "ten-k", "tank k"]},
    {"canonical": "EPS", "aliases": ["e p s"]},
    {"canonical": "ARR", "aliases": ["a r r"]},
    {"canonical": "NRR", "aliases": ["n r r"]},
    {"canonical": "NVDA", "aliases": ["n v d a"]},
    {"canonical": "NBIS", "aliases": ["n b i s", "enbis"]},
    {"canonical": "AVGO", "aliases": ["a v g o", "av go"]},
    {"canonical": "CRDO", "aliases": ["c r d o"]},
    {"canonical": "HOOD", "aliases": []},
    {"canonical": "PLTR", "aliases": ["p l t r"]},
    {"canonical": "Fiscal AI", "aliases": ["fiscal a i", "fiscal.ai", "fiscale ai"]},
    {"canonical": "Power Hour", "aliases": []},
    {"canonical": "BMNR", "aliases": ["b m n r", "bimr"]},
    {"canonical": "BMNP", "aliases": ["b m n p", "bmmp"]},
    {"canonical": "mNAV", "aliases": ["m nav", "m-nav"]},
    {"canonical": "ByteDance", "aliases": ["byte dance", "bite dance", "byte-dance"]},
    {"canonical": "Lutnick", "aliases": ["lutnik", "lutnic", "ludnick"]},
    {"canonical": "Etisalat", "aliases": ["etiselet", "eti salat", "eti selet", "etisalad"]},
    {"canonical": "Crypto.com", "aliases": ["cryptocom", "crypto dot com"]},
    {"canonical": "OpenAI", "aliases": []},
    {"canonical": "xAI", "aliases": []},
    {"canonical": "Anthropic", "aliases": ["anthropik"]},
    {"canonical": "Tesla", "aliases": []},
    {"canonical": "Alibaba", "aliases": ["ali baba"]},
    {"canonical": "Starlink", "aliases": ["star link", "star-link"]},
    {"canonical": "GPUs", "aliases": ["g p us"]},
    {"canonical": "TPUs", "aliases": []},
    {"canonical": "Tevis", "aliases": ["teves", "tavis", "tevas", "travis", "tevis"]},
    {"canonical": "Bootleg Weekly", "aliases": ["boot leg weekly"]},
]

# Never part of a prompt, so a list of these is something he said: "Tesla, OpenAI, Anthropic, xAI".
_NEVER_ECHOED = {"BMNR", "BMNP", "mNAV", "ByteDance", "Lutnick", "Etisalat", "Crypto.com", "OpenAI", "xAI", "Anthropic", "Tesla", "Alibaba", "Starlink", "GPUs", "TPUs"}

# Ticker symbols / acronyms that should stay uppercase if spoken as exact tokens
_KEEP_UPPER_TOKENS = {
    "NVDA", "NBIS", "CRWV", "AVGO", "SOFI", "HOOD", "CRDO", "PLTR", "AMD", "TSMC",
    "ASML", "MU", "MSFT", "GOOGL", "META", "AMZN", "TSLA", "AAPL", "SPCX",
    "HBM", "HBM3", "HBM3E", "HBM4", "GPU", "GPUS", "TPU", "TPUS", "AI", "FCF", "EPS", "ARR", "NRR",
    "EBITDA", "GAAP", "CPI", "PCE", "FOMC", "IPO", "SEC", "ETF", "PE", "EV",
}


def _normalize_entries(raw: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen = set()
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        canon = str(item.get("canonical") or "").strip()
        if not canon:
            continue
        k = canon.lower()
        if k in seen:
            continue
        seen.add(k)
        raw_aliases = item.get("aliases") or []
        if isinstance(raw_aliases, str):
            raw_aliases = [x.strip() for x in raw_aliases.split(",")]
        aliases = []
        for a in raw_aliases:
            s = str(a or "").strip().lower()
            if s and s not in aliases:
                aliases.append(s)
        out.append({"canonical": canon, "aliases": aliases})
    return out


def load_glossary() -> List[Dict[str, Any]]:
    """Load persistent channel finance glossary (auto-merging any new built-in defaults & aliases)."""
    defaults = [dict(e, aliases=list(e["aliases"])) for e in DEFAULT_GLOSSARY_ENTRIES]
    if GLOSSARY_PATH.is_file():
        try:
            data = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
            entries = _normalize_entries(data.get("entries") if isinstance(data, dict) else data)
            if entries:
                by_key = {e["canonical"].lower(): e for e in entries}
                for d in defaults:
                    dk = d["canonical"].lower()
                    if dk not in by_key:
                        entries.append(d)
                        by_key[dk] = d
                    else:
                        existing_aliases = by_key[dk]["aliases"]
                        for a in d["aliases"]:
                            if a not in existing_aliases:
                                existing_aliases.append(a)
                return entries
        except Exception as e:
            log.debug("Finance glossary read fallback: %s", e)
    return defaults


def save_glossary(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Persist user-edited finance glossary entries cleanly to disk."""
    return _write(entries, right_as_is())


def right_as_is() -> List[str]:
    """Unknown words he said are spelled right, in lower case. They are never asked about again."""
    try:
        data = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
        return [str(w) for w in data.get("right_as_is") or []] if isinstance(data, dict) else []
    except (OSError, ValueError):
        return []


def mark_right(word: str) -> None:
    kept = right_as_is()
    if word.lower() not in kept:
        _write(load_glossary(), [*kept, word.lower()])


def add_mishearing(right: str, wrong: str) -> None:
    """Remember that `wrong` is how `right` gets misheard."""
    entries = load_glossary()
    entry = next((e for e in entries if e["canonical"].lower() == right.lower()), None)
    if entry is None:
        entries.append(entry := {"canonical": right, "aliases": []})
    entry["canonical"] = right
    if wrong.lower() not in entry["aliases"]:
        entry["aliases"].append(wrong.lower())
    save_glossary(entries)


def _write(entries: List[Dict[str, Any]], right: List[str]) -> List[Dict[str, Any]]:
    clean = _normalize_entries(entries)
    GLOSSARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = GLOSSARY_PATH.with_name(f".{GLOSSARY_PATH.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"entries": clean, "right_as_is": right}, indent=2), encoding="utf-8")
    os.replace(tmp, GLOSSARY_PATH)
    return clean


def reset_glossary() -> List[Dict[str, Any]]:
    return save_glossary(DEFAULT_GLOSSARY_ENTRIES)


def build_whisper_initial_prompt(extra_hint: str = "") -> str:
    """Build a short, natural-prose Whisper context hint (NEVER a long comma-separated ticker list).

    Long comma-separated ticker lists in Whisper `initial_prompt` cause mlx-whisper / faster-whisper
    to hallucinate and repeat the prompt verbatim on quiet/music segments. Canonical ticker spelling
    (Nscale, Nebius, CoreWeave, SoFi, CapEx, 10-Q, etc.) is applied deterministically AFTER
    transcription via `apply_glossary_to_words()`.
    """
    extra = re.sub(r"\s+", " ", str(extra_hint or "")).strip()
    # Avoid double-wrapping if already formatted
    if "fundamentals of investing" in extra.lower():
        return ""
    if extra:
        clean = extra.rstrip(".,;:—- ")
        return f"This is an investing breakdown about {clean}."[:140]
    return ""


def strip_prompt_echo_hallucinations(words: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """Remove known Whisper initial_prompt echo loops (e.g. 'Tevis discussing Nscale, Nebius, CoreWeave...')."""
    if not words:
        return [], 0
    glossary_canon = {
        re.sub(r"[^a-z0-9]+", "", str(e.get("canonical") or "").lower())
        for e in load_glossary()
        if e.get("canonical") and e["canonical"] not in _NEVER_ECHOED
    }
    glossary_canon.update({"neocouds", "neoclouds", "nscale", "nebius", "coreweave", "sofi", "nvidia", "broadcom", "apm", "npr", "arq", "tevis"})

    n = len(words)
    drop = [False] * n
    norms = [re.sub(r"[^a-z0-9]+", "", str(w.get("word") or "").lower()) for w in words]

    i = 0
    while i < n:
        # Pattern 1: "Fundamentals of Investing with Tevis ..." or "Tevis discussing/talking ..."
        is_foi = (
            i + 4 < n
            and norms[i] == "fundamentals"
            and norms[i + 1] == "of"
            and norms[i + 2] == "investing"
            and norms[i + 3] == "with"
            and norms[i + 4] == "tevis"
        )
        is_tevis_disc = (
            i + 2 < n
            and norms[i] == "tevis"
            and norms[i + 1] in ("discussing", "talking", "comparing")
            and norms[i + 2] in glossary_canon | {"to", "about"}
        )
        if is_foi or is_tevis_disc:
            j = i + (5 if is_foi else 2)
            # Consume trailing comma-separated glossary/ticker hallucination chain
            while j < n:
                raw_w = str(words[j].get("word") or "").strip()
                nw = norms[j]
                if nw in glossary_canon or nw in ("to", "and", "with", "discussing", "talking", "comparing"):
                    j += 1
                    continue
                if raw_w.endswith(",") and len(nw) <= 6:
                    j += 1
                    continue
                break
            for k in range(i, j):
                drop[k] = True
            i = j
            continue

        # Pattern 2: Run of >= 4 consecutive comma-terminated glossary terms
        if str(words[i].get("word") or "").strip().endswith(",") and norms[i] in glossary_canon:
            j = i
            while j < n and (
                (norms[j] in glossary_canon)
                or (str(words[j].get("word") or "").strip().endswith(",") and len(norms[j]) <= 6)
            ):
                j += 1
            if j - i >= 4:
                for k in range(i, j):
                    drop[k] = True
                i = j
                continue
        i += 1

    removed = sum(1 for d in drop if d)
    if not removed:
        return list(words), 0
    return [w for w, d in zip(words, drop) if not d], removed


def _strip_edge_punct(tok: str) -> Tuple[str, str, str]:
    """Split token into (leading_punct, core, trailing_punct)."""
    m = re.match(r"^([^A-Za-z0-9$]*)(.*?)([^A-Za-z0-9%]*)$", tok)
    if not m:
        return "", tok, ""
    return m.group(1), m.group(2), m.group(3)


def _strip_possessive(core: str) -> Tuple[str, str]:
    """Split trailing English possessive ('s / ’s) so 'CoreWeave's' or 'Click House's' matches canonicals cleanly."""
    if len(core) > 2 and core.lower().endswith(("'s", "\u2019s")):
        return core[:-2], core[-2:]
    return core, ""


def _norm_lookup_token(core: str) -> str:
    """Normalize a word core for glossary lookup (preserving apostrophes like we've, stripping edge hyphens)."""
    return re.sub(r"[^a-z0-9'-]+", "", core.lower()).strip("-")


def _build_lookup_maps(entries: List[Dict[str, Any]]) -> Tuple[Dict[str, str], Dict[Tuple[str, ...], str]]:
    """Build single-word and multi-word alias lookup maps."""
    single_map: Dict[str, str] = {}
    multi_map: Dict[Tuple[str, ...], str] = {}
    for e in entries:
        canon = e["canonical"]
        # Exact lowercase canonical also normalizes casing (e.g. "nebius" -> "Nebius", "capex" -> "CapEx")
        c_parts = tuple(_norm_lookup_token(p) for p in canon.split() if _norm_lookup_token(p))
        if len(c_parts) == 1 and c_parts[0]:
            single_map[c_parts[0]] = canon
        elif len(c_parts) > 1:
            multi_map[c_parts] = canon

        for a in (e.get("aliases") or []):
            a_parts = tuple(_norm_lookup_token(p) for p in a.split() if _norm_lookup_token(p))
            if len(a_parts) == 1 and a_parts[0]:
                single_map[a_parts[0]] = canon
                if "-" in a_parts[0]:
                    hyph_parts = tuple(p for p in a_parts[0].split("-") if p)
                    if len(hyph_parts) > 1:
                        multi_map[hyph_parts] = canon
            elif len(a_parts) > 1:
                multi_map[a_parts] = canon
    return single_map, multi_map


def apply_glossary_to_words(
    words: List[Dict[str, Any]],
    entries: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """Normalize finance terms in WhisperX word list while preserving 100% of 20ms start/end timestamps!

    - Multi-word mishearings (e.g. "Core" + "Weave's" -> "CoreWeave's", "Click" + "House" -> "ClickHouse")
      are merged cleanly into a single atomic timed word spanning [first.start, last.end] so captions
      NEVER cut them halfway across lines or 1-word pops!
    - Single-word mishearings (e.g. "EnScale" -> "Nscale", "Navius" -> "Nebius") preserve exact
      punctuation, possessives, and timestamps.
    """
    if not words:
        return [], 0
    ents = entries if entries is not None else load_glossary()
    single_map, multi_map = _build_lookup_maps(ents)
    max_n = max((len(k) for k in multi_map), default=1)

    out: List[Dict[str, Any]] = []
    fixes = 0
    i = 0
    n = len(words)

    while i < n:
        w = words[i]
        raw_txt = str(w.get("word") or "").strip()
        if not raw_txt:
            i += 1
            continue

        # 1. Try longest multi-word phrase match first (e.g. "Core" + "Weave's", "Click" + "-house", "ten" + "Q")
        matched_multi = False
        if max_n > 1:
            for span in range(min(max_n, n - i), 1, -1):
                cores = []
                valid_span = True
                poss = ""
                for k in range(span):
                    _, core_k, trail_k = _strip_edge_punct(str(words[i + k].get("word") or "").strip())
                    if k < span - 1 and re.search(r"[.!?]", trail_k):
                        valid_span = False  # never fuse the end of one sentence with the next
                        break
                    if k == span - 1:
                        core_k, poss = _strip_possessive(core_k)
                    ck = _norm_lookup_token(core_k)
                    if not ck:
                        valid_span = False
                        break
                    cores.append(ck)
                if not valid_span:
                    continue
                canon = multi_map.get(tuple(cores))
                if not canon and poss:
                    last_raw = _norm_lookup_token(_strip_edge_punct(str(words[i + span - 1].get("word") or "").strip())[1])
                    alt_cores = cores[:-1] + [last_raw]
                    canon = multi_map.get(tuple(alt_cores))
                    if canon:
                        poss = ""
                if canon:
                    lead, _, _ = _strip_edge_punct(str(words[i].get("word") or "").strip())
                    _, _, trail = _strip_edge_punct(str(words[i + span - 1].get("word") or "").strip())
                    t_start = float(words[i].get("start", 0.0))
                    t_end = float(words[i + span - 1].get("end", t_start + 0.12))
                    canon_parts = canon.split()
                    if len(canon_parts) == 1:
                        new_tok = f"{lead}{canon}{poss}{trail}"
                        item = dict(words[i])
                        item["word"] = new_tok
                        item["start"] = round(t_start, 3)
                        item["end"] = round(max(t_start + 0.04, t_end), 3)
                        out.append(item)
                    else:
                        # Distribute timestamps evenly across multi-word canonical (e.g. "Fiscal AI")
                        step = max(0.04, (t_end - t_start) / float(len(canon_parts)))
                        for pi, part in enumerate(canon_parts):
                            tok_p = f"{lead if pi == 0 else ''}{part}{poss + trail if pi == len(canon_parts) - 1 else ''}"
                            item = dict(words[i])
                            item["word"] = tok_p
                            item["start"] = round(t_start + pi * step, 3)
                            item["end"] = round(t_start + (pi + 1) * step if pi < len(canon_parts) - 1 else max(t_start + (pi + 1) * step, t_end), 3)
                            out.append(item)
                    orig_joined = " ".join(str(words[i + k].get("word") or "").strip() for k in range(span))
                    if orig_joined != f"{lead}{canon}{poss}{trail}":
                        fixes += 1
                    i += span
                    matched_multi = True
                    break
        if matched_multi:
            continue

        # 2. Single-word match (handles possessive "'s" cleanly too, e.g. "Navius's" -> "Nebius's")
        lead, core, trail = _strip_edge_punct(raw_txt)
        core_base, poss = _strip_possessive(core)
        ck = _norm_lookup_token(core_base)
        new_core = single_map.get(ck)
        if not new_core and poss:
            new_core = single_map.get(_norm_lookup_token(core))
            if new_core:
                poss = ""
        if not new_core and ck.upper() in _KEEP_UPPER_TOKENS and core_base != ck.upper():
            new_core = ck.upper()

        item = dict(w)
        if new_core and new_core != core_base:
            item["word"] = f"{lead}{new_core}{poss}{trail}"
            fixes += 1
        out.append(item)
        i += 1

    out, num_fixes = merge_split_financial_tokens(out)
    return out, fixes + num_fixes


_CURRENCY_PREFIX_RE = re.compile(r"^[+\-~]?[$€£]$")
_SPLIT_DEC_NEXT_RE = re.compile(r"^\.?\d+(?:[%kmbtx]|bps)?[.,?!:;]?$", re.I)
_LEADING_DEC_RE = re.compile(r"^\.\d+(?:[%kmbtx]|bps)?[.,?!:;]?$", re.I)
_DETACHED_NUM_SUFFIX_RE = re.compile(r"^(?:%|bps|[kmbtx])[.,?!:;]?$", re.I)


def merge_split_financial_tokens(words: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """Rejoin WhisperX-split financial tokens so '$1.' + '.53', '$' + '1.53', '40' + '%',
    '$100,' + '000', or '$118' + 'B' stay atomic and never break across caption lines."""
    if not words:
        return [], 0
    merged: List[Dict[str, Any]] = []
    fixes = 0
    for w in words:
        txt = str(w.get("word") or "").strip()
        if not txt:
            continue
        t_start = float(w.get("start", 0.0))
        t_end = float(w.get("end", t_start + 0.08))
        if merged:
            prev = merged[-1]
            p_txt = str(prev.get("word") or "").strip()
            gap = t_start - float(prev.get("end", 0.0))
            if gap <= 0.45:
                joined: Optional[str] = None
                if _CURRENCY_PREFIX_RE.match(p_txt) and txt[0].isdigit():
                    joined = f"{p_txt}{txt}"
                elif re.search(r"\d\.$", p_txt) and _SPLIT_DEC_NEXT_RE.match(txt):
                    joined = f"{p_txt}{txt[1:] if txt.startswith('.') else txt}"
                elif re.search(r"\d$", p_txt) and (txt == "." or _LEADING_DEC_RE.match(txt)):
                    joined = f"{p_txt}{txt}"
                # Only a real thousands group joins: "$100," + "000" yes, "2025," + "300" no.
                elif (re.search(r"(?:^|[^\d,.])\d{1,3}(?:,\d{3})*,$", p_txt) and re.match(r"^\d{3}(?:[.,?!:;]|[%kmbtx])?$", txt, re.I)) or (
                    re.search(r"(?:^|[^\d,.])\d{1,3}(?:,\d{3})*$", p_txt) and re.match(r"^,\d{3}", txt)
                ):
                    joined = f"{p_txt}{txt}"
                elif re.search(r"\d$", p_txt) and _DETACHED_NUM_SUFFIX_RE.match(txt):
                    joined = f"{p_txt}{txt}"
                if joined is not None:
                    prev["word"] = joined
                    prev["end"] = round(max(float(prev.get("end", t_end)), t_end), 3)
                    fixes += 1
                    continue
        item = dict(w)
        item["word"] = txt
        merged.append(item)
    return merged, fixes


def build_whisper_hotwords(entries: Optional[List[Dict[str, Any]]] = None) -> str:
    """Build a space-separated `hotwords` hint for faster-whisper (probability bias only — never causes prompt-echo)."""
    items = entries if entries is not None else load_glossary()
    seen: List[str] = []
    for e in items:
        c = str(e.get("canonical") or "").strip()
        if c and c not in seen:
            seen.append(c)
    return " ".join(seen[:40])


def apply_glossary_to_text(text: str, entries: Optional[List[Dict[str, Any]]] = None) -> str:
    """Apply the same channel finance glossary cleanly to plain transcript text strings."""
    if not text:
        return text
    toks = text.split()
    pseudo = [{"word": tok, "start": 0.0, "end": 0.1} for tok in toks]
    fixed, _ = apply_glossary_to_words(pseudo, entries=entries)
    return " ".join(str(w["word"]) for w in fixed)


# ---------- AI Context-Aware Transcript Proofreader (Gemini Flash, 20ms Timestamp-Safe) ----------

def _resolve_glossary_gemini_creds() -> Tuple[str, str]:
    """Return (api_key, model) from ClipCutter config / env without adding new config keys."""
    cfg = load_config()

    def _gemini_only(prefix: str) -> str:
        """These slots can hold another vendor's key; never send that one to Google."""
        provider = str(cfg.get(f"{prefix}_provider") or "").strip().lower()
        return str(cfg.get(f"{prefix}_api_key") or "").strip() if provider == "gemini" else ""

    api_key = (
        _gemini_only("motion_director")
        or _gemini_only("llm_editor")
        or str(cfg.get("title_lab_gemini_api_key") or "").strip()
        or os.environ.get("GEMINI_API_KEY", "").strip()
    )
    model = (
        str(cfg.get("motion_director_model") or "").strip()
        or str(cfg.get("title_lab_gemini_model") or "").strip()
        or "gemini-2.5-flash"
    )
    return api_key, model


def _apply_word_edits(
    words: List[Dict[str, Any]],
    edits: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], int]:
    """Deterministically apply sparse index-based word edits while preserving exact WhisperX 20ms timestamps."""
    if not words or not edits:
        return list(words), 0
    n = len(words)
    valid: List[Tuple[int, int, List[str]]] = []
    for ed in edits:
        if not isinstance(ed, dict):
            continue
        try:
            start = int(ed.get("start"))
            count = int(ed.get("count", 1))
        except (TypeError, ValueError):
            continue
        rep_raw = ed.get("words")
        if isinstance(rep_raw, str):
            rep_raw = [x for x in rep_raw.split() if x]
        if not isinstance(rep_raw, list):
            continue
        rep = [str(x).strip() for x in rep_raw if str(x).strip()]
        if start < 0 or count < 1 or count > 4 or start + count > n:
            continue
        if not rep or len(rep) > 4:
            continue
        orig_slice = [str(words[k].get("word") or "").strip() for k in range(start, start + count)]
        if orig_slice == rep:
            continue
        valid.append((start, count, rep))

    if not valid:
        return list(words), 0

    valid.sort(key=lambda x: x[0])
    # Filter overlapping edits and enforce sanity cap (<= 25% of tokens touched)
    non_overlap: List[Tuple[int, int, List[str]]] = []
    last_end = -1
    touched = 0
    for start, count, rep in valid:
        if start < last_end:
            continue
        non_overlap.append((start, count, rep))
        last_end = start + count
        touched += count

    if not non_overlap or (n >= 12 and touched > max(6, int(n * 0.25))):
        return list(words), 0

    edit_by_start = {s: (c, r) for s, c, r in non_overlap}
    out: List[Dict[str, Any]] = []
    i = 0
    applied = 0
    while i < n:
        if i in edit_by_start:
            count, rep = edit_by_start[i]
            t_start = float(words[i].get("start", 0.0))
            t_end = float(words[i + count - 1].get("end", t_start + 0.12))
            total_dur = max(0.04 * len(rep), t_end - t_start)
            if len(rep) == 1:
                item = dict(words[i])
                item["word"] = rep[0]
                item["start"] = round(t_start, 3)
                item["end"] = round(max(t_start + 0.04, t_end), 3)
                out.append(item)
            else:
                weights = [max(1, len(tok)) for tok in rep]
                w_sum = float(sum(weights))
                cur = t_start
                for pi, tok in enumerate(rep):
                    seg_dur = total_dur * (weights[pi] / w_sum)
                    nxt = t_end if pi == len(rep) - 1 else min(t_end, cur + max(0.04, seg_dur))
                    item = dict(words[i])
                    item["word"] = tok
                    item["start"] = round(cur, 3)
                    item["end"] = round(max(cur + 0.04, nxt), 3)
                    out.append(item)
                    cur = nxt
            applied += 1
            i += count
        else:
            out.append(dict(words[i]))
            i += 1
    return out, applied


def _call_gemini_transcript_patch(
    indexed_text: str,
    canonical_terms: List[str],
    api_key: str,
    model: str,
    title_hint: str = "",
) -> List[Dict[str, Any]]:
    """Call Gemini Flash (temp=0, JSON mode) to identify ONLY phonetic proper-noun/finance Whisper mishearings."""
    glossary_csv = ", ".join(canonical_terms[:80])
    hint_line = f"Video/clip topic hint: {title_hint.strip()}\n" if title_hint.strip() else ""
    prompt = (
        "You are a surgical speech-to-text proofreader for the YouTube channel 'Fundamentals of Investing' (host: Tevis).\n"
        "The transcript below was produced by Whisper and has indexed tokens `index:word`.\n"
        f"{hint_line}"
        f"Known channel companies, subsidiaries, tickers, and finance terms (exact preferred spelling):\n{glossary_csv}\n\n"
        "TASK:\n"
        "Identify ONLY high-confidence Whisper phonetic mishearings of company names, subsidiaries, tickers, "
        "Wall Street firms, people, or financial terms — using surrounding sentence context.\n"
        "Common examples of Whisper phonetic drift to catch:\n"
        "- 'CoreE's' or 'Core Reef's' or 'Core we've' -> ['CoreWeave's']\n"
        "- 'Click now' or 'Click now is' (when talking about the company/subsidiary) -> ['ClickHouse'] or ['ClickHouse', 'has']\n"
        "- 'Nebby says' (when talking about Nebius) -> ['Nebius', 'has']\n"
        "- 'N scale' / 'in scale' -> ['Nscale']\n"
        "- 'half ride' / 'AV ride' -> ['Avride']\n\n"
        "STRICT RULES:\n"
        "1. NEVER paraphrase, summarize, remove filler words ('like', 'so', 'and then'), or fix casual spoken grammar.\n"
        "2. NEVER alter numbers, dollar figures, percentages, or ordinary English words that aren't part of a misheard brand/term.\n"
        "3. Keep compound brand names as ONE single atomic word (e.g. 'ClickHouse', 'CoreWeave', 'CoreWeave's', 'ClickHouse's', 'Nebius', 'SoFi', 'CapEx', 'OpEx', 'SpaceX', 'TripleTen').\n"
        "4. Preserve trailing punctuation (.,?!) and possessives ('s) from the original span.\n"
        "5. If a phrase like 'click now' is literally 'click now to subscribe', do NOT change it. Only fix it when context proves it refers to ClickHouse.\n"
        "6. Return ONLY valid JSON: {\"edits\": [{\"start\": <int>, \"count\": <int>, \"words\": [\"...\"]}]}. Return {\"edits\": []} if nothing needs fixing.\n\n"
        f"INDEXED TRANSCRIPT:\n{indexed_text}"
    )

    models = [model, "gemini-2.5-flash", "gemini-flash-latest"]
    seen: List[str] = []
    for mdl in models:
        if not mdl or mdl in seen:
            continue
        seen.append(mdl)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}:generateContent?key={api_key}"
        gen_cfg: Dict[str, Any] = {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "maxOutputTokens": 2048,
        }
        if "lite" not in mdl.lower():
            gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen_cfg}
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
            raw_txt = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if not raw_txt:
                continue
            m = re.search(r"\{.*\}", raw_txt, re.S)
            parsed = json.loads(m.group(0) if m else raw_txt)
            if isinstance(parsed, dict) and isinstance(parsed.get("edits"), list):
                return parsed["edits"]
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                log.debug("AI glossary proofreader auth error (%s); skipping", e.code)
                return []
        except Exception as e:
            log.debug("AI glossary proofreader fallback on %s: %s", mdl, e)
    return []


def ai_correct_transcript_words(
    words: List[Dict[str, Any]],
    entries: Optional[List[Dict[str, Any]]] = None,
    title_hint: str = "",
) -> Tuple[List[Dict[str, Any]], int]:
    """Context-aware Gemini Flash pass that catches creative Whisper phonetic mishearings
    (e.g. 'CoreE's', 'Core Reef's', 'Click now is', 'Nebby says') while preserving 20ms timings.
    Gracefully returns `(words, 0)` if offline or unconfigured.
    """
    if not words or len(words) < 4:
        return list(words or []), 0
    api_key, model = _resolve_glossary_gemini_creds()
    if not api_key:
        return list(words), 0

    items = entries if entries is not None else load_glossary()
    canon_terms = [str(e.get("canonical") or "").strip() for e in items if str(e.get("canonical") or "").strip()]

    # Process in <=380-word chunks so long transcripts stay fast and within output budget
    chunk_size = 380
    out_all: List[Dict[str, Any]] = []
    total_edits = 0
    idx = 0
    n = len(words)
    while idx < n:
        end = min(n, idx + chunk_size)
        # Prefer splitting at a sentence-ending punctuation mark near the boundary
        if end < n:
            for probe in range(end, max(idx + 240, end - 60), -1):
                tok = str(words[probe - 1].get("word") or "").strip()
                if tok.endswith((".", "?", "!")):
                    end = probe
                    break
        sub = words[idx:end]
        indexed = " ".join(f"{k}:{str(w.get('word') or '').strip()}" for k, w in enumerate(sub))
        edits = _call_gemini_transcript_patch(
            indexed,
            canon_terms,
            api_key=api_key,
            model=model,
            title_hint=title_hint,
        )
        patched, n_ed = _apply_word_edits(sub, edits)
        out_all.extend(patched)
        total_edits += n_ed
        idx = end

    if total_edits > 0:
        # Final deterministic normalization guarantees canonical casing & merged financial tokens
        out_all, extra_fixes = apply_glossary_to_words(out_all, entries=items)
        return out_all, total_edits + extra_fixes
    return out_all, 0
