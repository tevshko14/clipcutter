"""ClipCutter Channel Finance Whisper Glossary (Layered on TOP of mlx-whisper + WhisperX 20ms Alignment).

Never replaces WhisperX — preserves 100% of 20ms wav2vec2 word timestamps while fixing common
Whisper phonetic/spelling errors on niche finance, AI, and semiconductor names (e.g.
`EnScale` -> `Nscale`, `Navius`/`Nebeus` -> `Nebius`, `Core Weave` -> `CoreWeave`, `Sofie` -> `SoFi`).

Also supplies a concise natural-prose `initial_prompt` seed so Whisper gets these names right
on Pass 1 before post-alignment normalization even needs to intervene.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cc_config import APP_DIR
from cc_log import log

GLOSSARY_PATH = APP_DIR / "finance_glossary.json"

# Canonical default channel finance dictionary:
#   canonical -> list of common Whisper mishearings / variants (case-insensitive)
DEFAULT_GLOSSARY_ENTRIES: List[Dict[str, Any]] = [
    {"canonical": "Nscale", "aliases": ["enscale", "en scale", "inscale", "in scale", "n scale", "n-scale"]},
    {"canonical": "Nebius", "aliases": ["navius", "nebeus", "nebius", "nebious", "nebyus", "neveus", "nevius", "nevis", "nebs"]},
    {"canonical": "CoreWeave", "aliases": ["core weave", "core-weave", "corweave", "corewave", "core wave"]},
    {"canonical": "Neocloud", "aliases": ["neo cloud", "neo-cloud", "neocloud"]},
    {"canonical": "Neoclouds", "aliases": ["neo clouds", "neo-clouds", "neoclouds"]},
    {"canonical": "SoFi", "aliases": ["sofie", "sofy", "so fi", "so-fi", "sophie", "sofa"]},
    {"canonical": "NVIDIA", "aliases": ["in vidia", "envidia", "nividia", "n vidia"]},
    {"canonical": "SpaceX", "aliases": ["space x", "space-x", "space next", "spacex"]},
    {"canonical": "BitMine", "aliases": ["bit mine", "bit-mine", "bitmine"]},
    {"canonical": "Rocket Lab", "aliases": ["rocketlab", "rocket lab"]},
    {"canonical": "Ondas", "aliases": ["ondus", "ondas"]},
    {"canonical": "Broadcom", "aliases": ["broad com", "broad-com", "broadcomm"]},
    {"canonical": "Credo", "aliases": ["creedo", "kredo", "credo"]},
    {"canonical": "Robinhood", "aliases": ["robin hood", "robin-hood"]},
    {"canonical": "Palantir", "aliases": ["palanteer", "palentir", "palantir"]},
    {"canonical": "TSMC", "aliases": ["tsm c", "t s m c"]},
    {"canonical": "ASML", "aliases": ["a s m l", "as ml"]},
    {"canonical": "Micron", "aliases": ["micro on", "mycron"]},
    {"canonical": "HBM", "aliases": ["h b m", "hbm3", "hbm3e", "hbm4"]},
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
    {"canonical": "Tevis", "aliases": ["teves", "tavis", "tevas", "travis", "tevis"]},
    {"canonical": "Bootleg Weekly", "aliases": ["boot leg weekly"]},
]

# Ticker symbols / acronyms that should stay uppercase if spoken as exact tokens
_KEEP_UPPER_TOKENS = {
    "NVDA", "NBIS", "AVGO", "SOFI", "HOOD", "CRDO", "PLTR", "AMD", "TSMC",
    "ASML", "MU", "MSFT", "GOOGL", "META", "AMZN", "TSLA", "AAPL", "SPCX",
    "HBM", "GPU", "GPUS", "TPU", "TPUS", "AI", "FCF", "EPS", "ARR", "NRR",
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
    """Load persistent channel finance glossary (auto-seeded with defaults on first load)."""
    if GLOSSARY_PATH.is_file():
        try:
            data = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
            entries = _normalize_entries(data.get("entries") if isinstance(data, dict) else data)
            if entries:
                return entries
        except Exception as e:
            log.debug("Finance glossary read fallback: %s", e)
    return [dict(e, aliases=list(e["aliases"])) for e in DEFAULT_GLOSSARY_ENTRIES]


def save_glossary(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Persist user-edited finance glossary entries cleanly to disk."""
    clean = _normalize_entries(entries)
    GLOSSARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    GLOSSARY_PATH.write_text(json.dumps({"entries": clean}, indent=2), encoding="utf-8")
    return clean


def reset_glossary() -> List[Dict[str, Any]]:
    return save_glossary(DEFAULT_GLOSSARY_ENTRIES)


def build_whisper_initial_prompt(extra_hint: str = "") -> str:
    """Build a concise natural-prose Whisper initial_prompt combining channel finance glossary + extra context."""
    entries = load_glossary()
    terms = [e["canonical"] for e in entries[:42]]
    base = f"Fundamentals of Investing with Tevis discussing {', '.join(terms)}."
    extra = str(extra_hint or "").strip()
    if not extra:
        return base
    # Keep prompt concise (<420 chars) so Whisper uses it as vocabulary conditioning without hallucinating
    combined = f"{extra} — {base}"
    return combined[:420]


def _strip_edge_punct(tok: str) -> Tuple[str, str, str]:
    """Split token into (leading_punct, core, trailing_punct)."""
    m = re.match(r"^([^A-Za-z0-9$]*)(.*?)([^A-Za-z0-9%]*)$", tok)
    if not m:
        return "", tok, ""
    return m.group(1), m.group(2), m.group(3)


def _build_lookup_maps(entries: List[Dict[str, Any]]) -> Tuple[Dict[str, str], Dict[Tuple[str, ...], str]]:
    """Build single-word and multi-word alias lookup maps."""
    single_map: Dict[str, str] = {}
    multi_map: Dict[Tuple[str, ...], str] = {}
    for e in entries:
        canon = e["canonical"]
        # Exact lowercase canonical also normalizes casing (e.g. "nebius" -> "Nebius", "capex" -> "CapEx")
        c_parts = tuple(re.sub(r"[^a-z0-9-]+", "", p.lower()) for p in canon.split() if p.strip())
        if len(c_parts) == 1 and c_parts[0]:
            single_map[c_parts[0]] = canon
        elif len(c_parts) > 1:
            multi_map[c_parts] = canon

        for a in (e.get("aliases") or []):
            a_parts = tuple(re.sub(r"[^a-z0-9-]+", "", p.lower()) for p in a.split() if p.strip())
            if len(a_parts) == 1 and a_parts[0]:
                single_map[a_parts[0]] = canon
            elif len(a_parts) > 1:
                multi_map[a_parts] = canon
    return single_map, multi_map


def apply_glossary_to_words(
    words: List[Dict[str, Any]],
    entries: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """Normalize finance terms in WhisperX word list while preserving 100% of 20ms start/end timestamps!

    - Multi-word mishearings (e.g. "Core" + "Weave" -> "CoreWeave", "cap" + "ex" -> "CapEx")
      are merged cleanly into a single timed word spanning [first.start, last.end] (or split cleanly
      if the canonical itself has spaces like "Fiscal AI").
    - Single-word mishearings (e.g. "EnScale" -> "Nscale", "Navius" -> "Nebius") preserve exact
      punctuation and timestamps.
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

        # 1. Try longest multi-word phrase match first (e.g. "Core" + "Weave", "ten" + "Q")
        matched_multi = False
        if max_n > 1:
            for span in range(min(max_n, n - i), 1, -1):
                cores = []
                valid_span = True
                for k in range(span):
                    _, core_k, _ = _strip_edge_punct(str(words[i + k].get("word") or "").strip())
                    ck = re.sub(r"[^a-z0-9-]+", "", core_k.lower())
                    if not ck:
                        valid_span = False
                        break
                    cores.append(ck)
                if not valid_span:
                    continue
                canon = multi_map.get(tuple(cores))
                if canon:
                    lead, _, _ = _strip_edge_punct(str(words[i].get("word") or "").strip())
                    _, _, trail = _strip_edge_punct(str(words[i + span - 1].get("word") or "").strip())
                    t_start = float(words[i].get("start", 0.0))
                    t_end = float(words[i + span - 1].get("end", t_start + 0.12))
                    canon_parts = canon.split()
                    if len(canon_parts) == 1:
                        new_tok = f"{lead}{canon}{trail}"
                        item = dict(words[i])
                        item["word"] = new_tok
                        item["start"] = round(t_start, 3)
                        item["end"] = round(max(t_start + 0.04, t_end), 3)
                        out.append(item)
                    else:
                        # Distribute timestamps evenly across multi-word canonical (e.g. "Fiscal AI")
                        step = max(0.04, (t_end - t_start) / float(len(canon_parts)))
                        for pi, part in enumerate(canon_parts):
                            tok_p = f"{lead if pi == 0 else ''}{part}{trail if pi == len(canon_parts) - 1 else ''}"
                            item = dict(words[i])
                            item["word"] = tok_p
                            item["start"] = round(t_start + pi * step, 3)
                            item["end"] = round(t_start + (pi + 1) * step if pi < len(canon_parts) - 1 else max(t_start + (pi + 1) * step, t_end), 3)
                            out.append(item)
                    orig_joined = " ".join(str(words[i + k].get("word") or "").strip() for k in range(span))
                    if orig_joined != f"{lead}{canon}{trail}":
                        fixes += 1
                    i += span
                    matched_multi = True
                    break
        if matched_multi:
            continue

        # 2. Single-word match (handles possessive "'s" cleanly too, e.g. "Navius's" -> "Nebius's")
        lead, core, trail = _strip_edge_punct(raw_txt)
        poss = ""
        core_base = core
        if core_base.lower().endswith("'s") or core_base.lower().endswith("’s"):
            poss = core_base[-2:]
            core_base = core_base[:-2]
        ck = re.sub(r"[^a-z0-9-]+", "", core_base.lower())
        new_core = single_map.get(ck)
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
                elif (re.search(r"\d,$", p_txt) and re.match(r"^\d{3}(?:[.,?!:;]|[%kmbtx])?$", txt, re.I)) or (
                    re.search(r"\d$", p_txt) and re.match(r"^,\d{3}", txt)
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


def apply_glossary_to_text(text: str, entries: Optional[List[Dict[str, Any]]] = None) -> str:
    """Apply the same channel finance glossary cleanly to plain transcript text strings."""
    if not text:
        return text
    toks = text.split()
    pseudo = [{"word": tok, "start": 0.0, "end": 0.1} for tok in toks]
    fixed, _ = apply_glossary_to_words(pseudo, entries=entries)
    return " ".join(str(w["word"]) for w in fixed)
