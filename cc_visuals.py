"""Phase 3 Editing Package parser & visual-to-speech aligner for ClipCutter.

Supports Tevis's ChatGPT v1.15 Master Prompt output folders out of the box:
  - Auto-discovers approved recording script (.txt / .pdf)
  - Recursively indexes all visual images (slides + manual Fiscal AI / X screenshots)
  - Parses Visual_Map.json (preferred), Visual_Map.md, Editing_Notes*.md,
    and Production_Table*.md
  - Aligns every visual cue + the signature Title Slide ("Without further ado,
    let's get into the news.") to exact spoken unit timestamps in the rough cut
  - Auto-suggests ticker-matched swaps from extra Fiscal AI charts in the folder
"""

from __future__ import annotations

import json
import math
import os
import re
import struct
import uuid
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional

import cc_must_have as must
from cc_roughcut import STOPWORDS, normalize_text, probe_video

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
DEFAULT_TITLE_CARD_PHRASES = [
    "without further ado",
    "let's get into the news",
    "let's get into the content",
    "let's get into it",
    "let's jump right in",
    "let's dive right in",
]

# Common ticker aliases for smart Fiscal AI swap suggestions
TICKER_ALIASES = {
    "GOOG": "GOOGL",
    "GOOGL": "GOOGL",
    "ALPHABET": "GOOGL",
    "GOOGLE": "GOOGL",
    "NBIS": "NBIS",
    "NEBIUS": "NBIS",
    "SOFI": "SOFI",
    "BMNR": "BMNR",
    "BITMINE": "BMNR",
    "ETH": "BMNR",
    "ETHEREUM": "BMNR",
    "MU": "MU",
    "MICRON": "MU",
    "ONDS": "ONDS",
    "ONDAS": "ONDS",
    "RKLB": "RKLB",
    "ROCKETLAB": "RKLB",
    "NOW": "NOW",
    "SERVICENOW": "NOW",
    "TTWO": "TTWO",
    "TAKETWO": "TTWO",
    "CLSK": "CLSK",
    "META": "META",
    "NVDA": "NVDA",
    "NVIDIA": "NVDA",
    "IREN": "IREN",
    "AMZN": "AMZN",
    "AMAZON": "AMZN",
    "MSFT": "MSFT",
    "MICROSOFT": "MSFT",
    "AAPL": "AAPL",
    "APPLE": "AAPL",
    "TSLA": "TSLA",
    "TESLA": "TSLA",
    "PLTR": "PLTR",
    "PALANTIR": "PLTR",
    "HOOD": "HOOD",
    "ROBINHOOD": "HOOD",
}


# ---------- Fast Pure-Python Image Dimension Reader ----------

def read_image_size(path: str) -> tuple[int, int]:
    """Read (width, height) from PNG/JPEG/WEBP headers in <0.5ms without Pillow."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            # PNG
            if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
                w, h = struct.unpack(">II", head[16:24])
                return int(w), int(h)
            # WEBP (VP8 / VP8L / VP8X)
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                chunk = head[12:16]
                if chunk == b"VP8X" and len(head) >= 30:
                    w = 1 + int.from_bytes(head[24:27], "little")
                    h = 1 + int.from_bytes(head[27:30], "little")
                    return w, h
                if chunk == b"VP8 " and len(head) >= 30:
                    w, h = struct.unpack("<HH", head[26:30])
                    return w & 0x3FFF, h & 0x3FFF
                if chunk == b"VP8L" and len(head) >= 25:
                    b0, b1, b2, b3 = head[21:25]
                    w = 1 + (((b1 & 0x3F) << 8) | b0)
                    h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
                    return w, h
            # JPEG
            if head[:2] == b"\xff\xd8":
                f.seek(2)
                while True:
                    b = f.read(1)
                    if not b:
                        break
                    if b != b"\xff":
                        continue
                    marker = f.read(1)
                    while marker == b"\xff":
                        marker = f.read(1)
                    if not marker:
                        break
                    m = marker[0]
                    if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                        f.read(3)
                        h, w = struct.unpack(">HH", f.read(4))
                        return int(w), int(h)
                    ln_bytes = f.read(2)
                    if len(ln_bytes) < 2:
                        break
                    ln = struct.unpack(">H", ln_bytes)[0]
                    f.seek(max(0, ln - 2), os.SEEK_CUR)
    except Exception:
        pass
    return 1920, 1080


def extract_tickers_from_name(name: str) -> set[str]:
    """Detect stock ticker / company identifiers inside a filename."""
    found = set()
    for tok in re.findall(r"[A-Za-z]+", name):
        up = tok.upper()
        if up in TICKER_ALIASES:
            found.add(TICKER_ALIASES[up])
    return found


# ---------- Phase 3 Package Scanner ----------

def _find_best_script(root: Path) -> Optional[Path]:
    """Pick the best approved recording script inside a Phase 3 package folder."""
    candidates = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext not in (".txt", ".pdf"):
            continue
        low = p.name.lower()
        if "script" not in low:
            continue
        score = 0
        if "recording_script" in low:
            score += 50
        if "approved" in low:
            score += 30
        if "fact_checked" in low:
            score += 20
        if ext == ".txt":
            score += 10  # clean UTF-8 text preferred over PDF extraction
        candidates.append((score, p.name, p))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (-x[0], x[1]))
    return candidates[0][2]


def _index_images(root: Path) -> list[dict]:
    """Recursively index all usable visual PNG/JPG/WEBP images (skipping contact sheets)."""
    imgs = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if p.name.startswith("."):
            continue
        if p.suffix.lower() not in IMAGE_EXTS:
            continue
        low = p.name.lower()
        if "contact_sheet" in low or "contact sheet" in low:
            continue
        w, h = read_image_size(str(p))
        imgs.append({
            "path": str(p.resolve()),
            "rel_path": str(p.relative_to(root)),
            "filename": p.name,
            "width": w,
            "height": h,
            "tickers": sorted(extract_tickers_from_name(p.stem)),
        })
    return imgs


def _resolve_image_ref(ref: str, images: list[dict]) -> Optional[dict]:
    """Match a filename / relative path / numeric prefix like 'Asset 03' to an indexed image."""
    if not ref:
        return None
    clean = ref.strip().strip("`*\"'").replace("\\", "/")
    base = os.path.basename(clean).lower()
    # 1. Exact relative path or basename match
    for img in images:
        if img["rel_path"].lower() == clean.lower() or img["filename"].lower() == base:
            return img
    # 2. Numeric prefix match (e.g. "03" or "Asset 03")
    m = re.search(r"\b(\d{2})\b", clean)
    if m:
        pref = m.group(1) + "_"
        for img in images:
            if img["filename"].startswith(pref):
                return img
    return None


def _parse_visual_map_json(root: Path, images: list[dict]) -> Optional[dict]:
    """Parse standardized Visual_Map.json (Master Prompt v1.16+ format)."""
    candidates = sorted(root.rglob("Visual_Map*.json")) + sorted(root.rglob("visual_map*.json"))
    if not candidates:
        return None
    data = json.loads(candidates[0].read_text(encoding="utf-8", errors="replace"))
    title_slide = _resolve_image_ref(data.get("title_slide") or "", images)
    cues = []
    for idx, item in enumerate(data.get("cues") or []):
        img = _resolve_image_ref(item.get("file") or "", images)
        cues.append({
            "order": idx,
            "file": item.get("file") or "",
            "img": img,
            "start_cue": (item.get("start_cue") or "").strip(),
            "end_cue": (item.get("end_cue") or "").strip(),
            "default_duration_s": float(item.get("default_duration_s") or 8.0),
            "note": (item.get("note") or item.get("replace_with") or "").strip(),
            "optional": bool(item.get("optional", False)),
        })
    return {"source": str(candidates[0].name), "title_slide": title_slide, "cues": cues}


def _parse_visual_map_md(root: Path, images: list[dict]) -> Optional[dict]:
    """Parse Portfolio Discounts style Visual_Map.md (| File | Narration cue |)."""
    candidates = sorted(root.rglob("Visual_Map*.md")) + sorted(root.rglob("visual_map*.md"))
    if not candidates:
        return None
    text = candidates[0].read_text(encoding="utf-8", errors="replace")
    title_slide = next((img for img in images if "title_slide" in img["filename"].lower() or img["filename"].startswith("00_")), None)
    cues = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|") or s.startswith("|---") or s.startswith("| ---"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 2:
            continue
        c0, c1 = cells[0], cells[1]
        if c0.lower() in ("file", "filename", "asset") or set(c0.replace("-", "").strip()) == set():
            continue
        # Only rows that reference an image file
        if not any(c0.lower().endswith(ext) for ext in IMAGE_EXTS):
            continue
        img = _resolve_image_ref(c0, images)
        is_opt = "optional reference only" in c1.lower()
        cues.append({
            "order": len(cues),
            "file": c0,
            "img": img,
            "start_cue": "" if is_opt else c1,
            "end_cue": "",
            "default_duration_s": 8.0,
            "note": c1 if is_opt else "",
            "optional": is_opt,
        })
    if not cues:
        return None
    return {"source": str(candidates[0].name), "title_slide": title_slide, "cues": cues}


def _parse_production_table_and_notes(root: Path, images: list[dict]) -> Optional[dict]:
    """Fallback parser for NBIS style (*Production_Table*.md + *Editing_Notes*.md)."""
    tables = sorted(root.rglob("*Production_Table*.md")) + sorted(root.rglob("*production_table*.md"))
    notes = sorted(root.rglob("*Editing_Notes*.md")) + sorted(root.rglob("*editing_notes*.md"))
    if not tables and not notes:
        return None

    title_slide = next((img for img in images if "title_slide" in img["filename"].lower() or img["filename"].startswith("00_")), None)

    # First gather spoken cues from Editing_Notes ("- Asset 02 on “For Q3, my official revenue prediction…”")
    notes_by_num: dict[str, tuple[str, str]] = {}
    if notes:
        ntext = notes[0].read_text(encoding="utf-8", errors="replace")
        for line in ntext.splitlines():
            m = re.search(r"Asset\s+(\d{1,2})\s+(?:on|at|during)\s+(.+)", line, re.I)
            if m:
                num = m.group(1).zfill(2)
                raw_desc = m.group(2).strip()
                # Prefer quoted spoken cue inside “...” or "..."
                qm = re.search(r"[\u201c\"]([^\u201d\"]+)[\u201d\"]", raw_desc)
                cue = qm.group(1).strip() if qm else raw_desc
                notes_by_num[num] = (cue, raw_desc)

    cues = []
    if tables:
        ttext = tables[0].read_text(encoding="utf-8", errors="replace")
        for line in ttext.splitlines():
            s = line.strip()
            if not s.startswith("|") or "---" in s[:10]:
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) < 2:
                continue
            # Find image path inside either column
            joined = " ".join(cells)
            fm = re.search(r"([A-Za-z0-9_./ -]+\.(?:png|jpg|jpeg|webp))", joined, re.I)
            if not fm:
                continue
            fname = fm.group(1).strip()
            img = _resolve_image_ref(fname, images)
            num_m = re.search(r"\b(\d{2})_", os.path.basename(fname))
            num = num_m.group(1) if num_m else ""
            beat_col = re.sub(r"[*`]", "", cells[0]).strip()
            desc_col = re.sub(r"[*`]", "", cells[1]).strip()
            if num and num in notes_by_num:
                cue_txt, note_txt = notes_by_num[num]
            else:
                # Fall back to beat header + short description words
                cue_txt = f"{beat_col} {desc_col[:120]}".strip()
                note_txt = desc_col[:140]
            cues.append({
                "order": len(cues),
                "file": os.path.basename(fname),
                "img": img,
                "start_cue": cue_txt,
                "end_cue": "",
                "default_duration_s": 8.5,
                "note": note_txt,
                "optional": False,
            })

    if not cues and notes_by_num:
        for num in sorted(notes_by_num.keys()):
            img = _resolve_image_ref(num, images)
            cue_txt, note_txt = notes_by_num[num]
            cues.append({
                "order": len(cues),
                "file": img["filename"] if img else f"Asset {num}",
                "img": img,
                "start_cue": cue_txt,
                "end_cue": "",
                "default_duration_s": 8.5,
                "note": note_txt,
                "optional": False,
            })

    if not cues:
        return None
    src = tables[0].name if tables else notes[0].name
    return {"source": src, "title_slide": title_slide, "cues": cues}


def scan_phase3_package(folder_path: str) -> dict:
    """Inspect a ChatGPT Phase 3 folder and extract script, mapped cues, and extra images."""
    root = Path(folder_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Package folder not found: {folder_path}")

    script_path = _find_best_script(root)
    images = _index_images(root)

    parsed = (
        _parse_visual_map_json(root, images)
        or _parse_visual_map_md(root, images)
        or _parse_production_table_and_notes(root, images)
        or {"source": "numbered_pngs", "title_slide": None, "cues": []}
    )

    used_paths = set()
    if parsed.get("title_slide"):
        used_paths.add(parsed["title_slide"]["path"])
    for c in parsed["cues"]:
        if c.get("img"):
            used_paths.add(c["img"]["path"])

    # Extra manual images dumped in the folder (e.g. Fiscal AI charts, X screenshots)
    extra_assets = [img for img in images if img["path"] not in used_paths]

    return {
        "package_dir": str(root),
        "script_path": str(script_path) if script_path else "",
        "map_source": parsed["source"],
        "title_slide": parsed.get("title_slide"),
        "cues": parsed["cues"],
        "extra_assets": extra_assets,
        "all_images": images,
    }


# ---------- Speech-to-Visual Alignment ----------

def _match_cue_to_units(cue_text: str, kept_units: list[dict], min_uid: int = -1) -> Optional[dict]:
    """Find the kept spoken unit best matching a narration cue (phrase or topic)."""
    cue_toks = normalize_text(cue_text)
    if not cue_toks or not kept_units:
        return None
    cue_content = [t for t in cue_toks if t not in STOPWORDS]

    # Build token document frequency across kept units so rare words (tickers, numbers) dominate
    df: dict[str, int] = {}
    unit_toks_cache: list[tuple[dict, list[str], set[str]]] = []
    for u in kept_units:
        ut = normalize_text(u["text"])
        uset = set(ut)
        unit_toks_cache.append((u, ut, uset))
        for tk in uset:
            df[tk] = df.get(tk, 0) + 1

    def weight(tk: str) -> float:
        if tk in STOPWORDS:
            return 0.15
        return 1.0 / (1.0 + 0.35 * math.log1p(df.get(tk, 1)))

    cue_tw = sum(weight(t) for t in cue_toks)
    best = None

    for idx, (u, ut, uset) in enumerate(unit_toks_cache):
        # Also allow matching across u + next kept unit (in case a cue straddles a brief pause)
        nxt_ut = unit_toks_cache[idx + 1][1] if idx + 1 < len(unit_toks_cache) else []
        window_toks = ut + nxt_ut[:10]
        if not window_toks:
            continue

        sm = SequenceMatcher(None, cue_toks, window_toks, autojunk=False)
        mw = 0.0
        mc = 0
        for bl in sm.get_matching_blocks():
            for k in range(bl.size):
                tk = cue_toks[bl.a + k]
                mw += weight(tk)
                if tk not in STOPWORDS:
                    mc += 1

        # Also add unordered content overlap (handles slightly reworded live delivery)
        u_content = set(t for t in ut if t not in STOPWORDS)
        bag_c = sum(1 for t in set(cue_content) if t in u_content)
        cov = mw / max(1e-6, cue_tw)
        score = mw * (0.6 + 0.4 * cov) + 0.35 * bag_c
        # Mild bonus for monotonic progression (staying after previous slide)
        if min_uid >= 0 and u["uid"] >= min_uid:
            score *= 1.12

        if (mc >= 2 or bag_c >= 2 or (len(cue_toks) <= 4 and cov >= 0.55)) and (best is None or score > best["score"]):
            best = {"unit": u, "score": score, "cov": cov, "mc": mc}

    return best


def parse_title_card_phrases(phrases_raw) -> list[str]:
    """Parse comma- or newline-separated trigger phrases into clean normalized strings."""
    if not phrases_raw:
        return list(DEFAULT_TITLE_CARD_PHRASES)
    if isinstance(phrases_raw, (list, tuple)):
        items = [str(x).strip() for x in phrases_raw if str(x).strip()]
    else:
        items = [s.strip() for s in re.split(r"[,;\n]+", str(phrases_raw)) if s.strip()]
    return items or list(DEFAULT_TITLE_CARD_PHRASES)


def _inspect_media_asset(path: str, default_duration_sec: float = 4.5) -> Optional[dict]:
    """Inspect an image or video file for use as a title card or visual aid."""
    if not path:
        return None
    p = Path(path).expanduser()
    if not p.exists() or not p.is_file():
        return None
    abs_p = str(p.resolve())
    ext = p.suffix.lower()
    if ext in VIDEO_EXTS:
        info = probe_video(abs_p)
        nat_dur = float(info.get("duration") or default_duration_sec)
        return {
            "path": abs_p,
            "filename": p.name,
            "media_type": "video",
            "width": int(info.get("width") or 1920),
            "height": int(info.get("height") or 1080),
            "duration_sec": round(max(1.0, min(30.0, nat_dur)), 3),
            "native_duration_sec": round(nat_dur, 3),
            "fps_num": int(info.get("fps_num") or 30),
            "fps_den": int(info.get("fps_den") or 1),
            "has_audio": bool(info.get("has_audio", False)),
            "audio_rate": int(info.get("audio_rate") or 48000),
            "audio_channels": int(info.get("audio_channels") or 2),
            "tickers": [],
        }
    w, h = read_image_size(abs_p)
    return {
        "path": abs_p,
        "filename": p.name,
        "media_type": "image",
        "width": w,
        "height": h,
        "duration_sec": round(max(1.0, min(30.0, float(default_duration_sec or 4.5))), 2),
        "tickers": sorted(extract_tickers_from_name(p.stem)),
    }


def _find_phrase_word_start(unit: dict, phrase_toks: list[str]) -> Optional[float]:
    """If a unit is long (>4.5s), locate the exact word start where the trigger phrase begins."""
    words = unit.get("words") or []
    if not words or not phrase_toks:
        return None
    norm_words = []
    for w in words:
        toks = normalize_text(w.get("word") or "")
        for tk in toks:
            norm_words.append((tk, float(w.get("start", unit["start"]))))
    if not norm_words:
        return None
    first_tok = phrase_toks[0]
    for idx, (tk, ts) in enumerate(norm_words):
        if tk == first_tok:
            window = [x[0] for x in norm_words[idx : idx + len(phrase_toks) + 3]]
            hits = sum(1 for pt in phrase_toks if pt in window)
            if hits >= max(2, math.ceil(len(phrase_toks) * 0.75)):
                return ts
    return None


def _find_after_ado_start(unit: dict) -> Optional[float]:
    """If 'ado' appears inside `unit` followed by more words (e.g. 'without further ado, let's get into the news'),
    return the exact WhisperX onset of the word immediately after 'ado'."""
    words = unit.get("words") or []
    if not words:
        return None
    for idx, w in enumerate(words):
        toks = normalize_text(w.get("word") or "")
        if "ado" in toks:
            if idx + 1 < len(words):
                nxt_start = float(words[idx + 1].get("start", unit["start"]))
                ado_end = float(w.get("end", nxt_start))
                return round(max(ado_end + 0.02, nxt_start - 0.04), 3)
            return None
    return None


def _is_intro_handoff_tail(unit: dict) -> bool:
    """Return True if `unit` is a short continuation clause like "let's get into the news" right after "without further ado"."""
    txt = (unit.get("text") or "").strip().lower()
    dur = float(unit.get("end", 0.0)) - float(unit.get("start", 0.0))
    if not txt or dur > 4.5 or len(txt) > 90:
        return False
    return bool(re.search(r"\b(let'?s|get into|dive in|jump right|get started|news|content|video|story|breakdown)\b", txt))


def _find_signature_title_unit(
    kept_units: list[dict],
    phrases: Optional[list[str]] = None,
) -> Optional[tuple[dict, str, float]]:
    """Locate the intro-to-body transition phrase in the opening kept units.

    Returns (unit, matched_phrase, trigger_start_sec) or None.
    """
    phrase_list = parse_title_card_phrases(phrases)
    norm_phrases = [(p, normalize_text(p), " ".join(normalize_text(p))) for p in phrase_list]
    norm_phrases = [x for x in norm_phrases if x[1]]

    # Scan the opening ~50 kept units (covers up to ~3 min of intro) in chronological order
    # so the first real intro->body transition wins.
    search_units = kept_units[:55]
    fuzzy_best = None

    for idx, u in enumerate(search_units):
        utoks = normalize_text(u["text"])
        if not utoks:
            continue
        low = " ".join(utoks)
        # Also peek a few tokens into the next unit in case the phrase straddles a tiny pause
        nxt_toks = normalize_text(search_units[idx + 1]["text"])[:8] if idx + 1 < len(search_units) else []
        combined = " ".join(utoks + nxt_toks)

        # 1. Exact phrase match (fast & highest confidence)
        for orig_p, ptoks, pstr in norm_phrases:
            if pstr in low or (len(ptoks) >= 3 and pstr in combined and ptoks[0] in utoks):
                u_dur = float(u["end"]) - float(u["start"])
                t_start = float(u["start"])
                if u_dur > 4.5:
                    ws = _find_phrase_word_start(u, ptoks)
                    if ws is not None:
                        t_start = ws
                return u, orig_p, t_start

        # 2. Flexible ordered-token match (catches "without any further ado", "let's get right into the content")
        for orig_p, ptoks, pstr in norm_phrases:
            if len(ptoks) < 3:
                continue
            # Check ordered subsequence with up to 2 extra filler words inserted
            pos = 0
            first_hit = -1
            last_hit = -1
            for wi, wtok in enumerate(utoks + nxt_toks):
                if pos < len(ptoks) and wtok == ptoks[pos]:
                    if first_hit < 0:
                        first_hit = wi
                    last_hit = wi
                    pos += 1
            if pos == len(ptoks) and first_hit < len(utoks) and (last_hit - first_hit) <= len(ptoks) + 2:
                u_dur = float(u["end"]) - float(u["start"])
                t_start = float(u["start"])
                if u_dur > 4.5:
                    ws = _find_phrase_word_start(u, ptoks)
                    if ws is not None:
                        t_start = ws
                return u, orig_p, t_start

        # 3. SequenceMatcher fallback for slight transcription slips
        for orig_p, ptoks, pstr in norm_phrases:
            if len(ptoks) < 3:
                continue
            ratio = SequenceMatcher(None, pstr, low).ratio()
            if ratio >= 0.62 and (fuzzy_best is None or ratio > fuzzy_best[0]):
                fuzzy_best = (ratio, u, orig_p, float(u["start"]))

    if fuzzy_best:
        _, u, orig_p, t_start = fuzzy_best
        return u, orig_p, t_start
    return None


def align_visuals_to_roughcut(
    package: Optional[dict],
    units: list[dict],
    duration: float,
    title_card_cfg: Optional[dict] = None,
) -> dict:
    """Map persistent Channel Title Card + Phase 3 visual cues to exact spoken timestamps."""
    pkg = package or {"package_dir": "", "map_source": "", "title_slide": None, "cues": [], "extra_assets": []}
    kept_units = [u for u in units if u.get("keep")]
    extra_assets = list(pkg.get("extra_assets") or [])
    placements = []

    # 1. Persistent Channel Title Card (preferred) OR Phase 3 package 00_Title_Slide.png fallback
    tc_cfg = title_card_cfg or {}
    tc_asset = _inspect_media_asset(tc_cfg.get("path") or "", float(tc_cfg.get("duration_sec") or 4.5))
    tc_phrases = parse_title_card_phrases(tc_cfg.get("phrases"))

    title_asset = None
    title_note = ""
    if tc_asset:
        title_asset = tc_asset
        title_note = "Auto Channel Title Card"
        # If Phase 3 folder also had a ChatGPT 00_Title_Slide.png, keep it in extra_assets rather than duplicating
        pkg_ts = pkg.get("title_slide")
        if pkg_ts and pkg_ts.get("path") != tc_asset["path"]:
            if not any(ex["path"] == pkg_ts["path"] for ex in extra_assets):
                extra_assets.insert(0, pkg_ts)
    elif pkg.get("title_slide"):
        pkg_ts = pkg["title_slide"]
        title_asset = {
            **pkg_ts,
            "media_type": "image",
            "duration_sec": 3.5,
        }
        title_note = "Phase 3 Title Slide"

    if title_asset:
        hit = _find_signature_title_unit(kept_units, phrases=tc_phrases)
        guess = must.guess_title(kept_units) if not hit and must.is_video(units) else None  # every video gets one
        if guess:
            hit = (guess, "", max(float(guess["start"]), float(guess["end"]) - 1.0))
        if hit:
            sig_u, matched_phrase, t_trigger = hit
            dur_s = float(title_asset.get("duration_sec") or 3.0)
            cfg_gap_s = float(tc_cfg.get("gap_sec") if tc_cfg.get("gap_sec") is not None else 1.5)

            # Never split "Without further ado, let's get into the news." in half!
            # Keep "Without further ado" on camera, launch the Title Card right at "let's get into the news"
            # (overlapping that spoken line on V1/A1), then insert a clean 1.3-2.2s pause AFTER the sentence finishes.
            sig_idx = next((i for i, ku in enumerate(kept_units) if ku.get("uid") == sig_u.get("uid")), -1)
            end_u = sig_u
            matched_display = sig_u["text"]
            after_ado_t = _find_after_ado_start(sig_u) if "ado" in matched_phrase.lower() else None

            if after_ado_t is not None:
                # Combined single unit: "without further ado, let's get into the news."
                t0 = after_ado_t
                split_s = round(float(sig_u["end"]), 3)
            elif (
                "ado" in matched_phrase.lower()
                and sig_idx >= 0
                and sig_idx + 1 < len(kept_units)
                and (float(kept_units[sig_idx + 1]["start"]) - float(sig_u["end"])) <= 1.25
                and _is_intro_handoff_tail(kept_units[sig_idx + 1])
            ):
                # Two adjacent kept units: uid N ("without further ado,") + uid N+1 ("let's get into the news.")
                nxt_u = kept_units[sig_idx + 1]
                end_u = nxt_u
                matched_display = f"{sig_u['text'].strip()} {nxt_u['text'].strip()}"
                t0 = round(max(float(sig_u["end"]) + 0.03, float(nxt_u["start"]) - 0.05), 3)
                split_s = round(float(nxt_u["end"]), 3)
            else:
                # Direct match on "let's get into the news" / "let's dive in" etc.
                ptoks = normalize_text(matched_phrase)
                ws = _find_phrase_word_start(sig_u, ptoks)
                t0 = round(ws if ws is not None else float(t_trigger), 3)
                split_s = round(float(sig_u["end"]), 3)

            lead_in_s = round(max(0.35, min(max(0.5, dur_s - 0.4), split_s - t0)), 3)
            t0 = round(max(0.0, split_s - lead_in_s), 3)
            # Clean 1.35-2.25s post-sentence pause so Title Card finishes solo + brief beat before main video begins
            solo_tail_s = max(0.0, dur_s - lead_in_s)
            gap_s = round(min(2.25, max(cfg_gap_s, solo_tail_s + 0.20)), 2)
            t1 = round(min(duration, t0 + dur_s), 3)
            pl = {
                "id": uuid.uuid4().hex[:8],
                "kind": "title_card" if tc_asset else "title_slide",
                "media_type": title_asset.get("media_type", "image"),
                "file_path": title_asset["path"],
                "filename": title_asset["filename"],
                "width": title_asset["width"],
                "height": title_asset["height"],
                "enabled": True,
                "start_uid": sig_u["uid"],
                "end_uid": end_u["uid"],
                "start_sec": t0,
                "end_sec": t1,
                "split_sec": split_s,
                "lead_in_sec": lead_in_s,
                "gap_sec": round(max(0.0, gap_s), 2),
                "duration_sec": round(dur_s, 2),
                "cue_text": "Best guess" if guess else f'Auto-matched "{matched_phrase}"',
                **({"guessed": True} if guess else {}),
                "matched_text": matched_display[:120],
                "note": title_note,
                "tickers": title_asset.get("tickers", []),
                "suggested_swaps": [],
            }
            if title_asset.get("media_type") == "video":
                pl["native_duration_sec"] = title_asset.get("native_duration_sec", dur_s)
                pl["fps_num"] = title_asset.get("fps_num", 30)
                pl["fps_den"] = title_asset.get("fps_den", 1)
                pl["has_audio"] = False
                pl["audio_rate"] = int(title_asset.get("audio_rate", 48000))
                pl["audio_channels"] = int(title_asset.get("audio_channels", 2))
            placements.append(pl)

    # 2. Mapped content visual cues
    last_uid = -1
    for c in pkg.get("cues") or []:
        img = c.get("img")
        if not img:
            continue
        if c.get("optional"):
            # Include disabled by default so user can toggle on if desired
            placements.append({
                "id": uuid.uuid4().hex[:8],
                "kind": "slide",
                "file_path": img["path"],
                "filename": img["filename"],
                "width": img["width"],
                "height": img["height"],
                "enabled": False,
                "start_uid": None,
                "end_uid": None,
                "start_sec": 0.0,
                "end_sec": 0.0,
                "duration_sec": 0.0,
                "cue_text": c.get("start_cue") or "",
                "matched_text": "",
                "note": c.get("note") or "Optional reference",
                "tickers": img.get("tickers", []),
                "suggested_swaps": [],
            })
            continue

        m_start = _match_cue_to_units(c.get("start_cue") or "", kept_units, min_uid=last_uid)
        if not m_start:
            # Unmatched cue — keep in list as disabled so user can assign manually
            placements.append({
                "id": uuid.uuid4().hex[:8],
                "kind": "slide",
                "file_path": img["path"],
                "filename": img["filename"],
                "width": img["width"],
                "height": img["height"],
                "enabled": False,
                "start_uid": None,
                "end_uid": None,
                "start_sec": 0.0,
                "end_sec": 0.0,
                "duration_sec": float(c.get("default_duration_s") or 8.0),
                "cue_text": c.get("start_cue") or "",
                "matched_text": "Not matched — click a transcript line to place",
                "note": c.get("note") or "",
                "tickers": img.get("tickers", []),
                "suggested_swaps": [],
            })
            continue

        u_start = m_start["unit"]
        # Update monotonic anchor (allow minor backward jitter if cues in Visual_Map were slightly out of order)
        if u_start["uid"] > last_uid:
            last_uid = u_start["uid"]

        t_start = float(u_start["start"])
        u_end = u_start
        t_end = None

        if c.get("end_cue"):
            after_start = [u for u in kept_units if u["uid"] >= u_start["uid"] and u["start"] <= t_start + 24.0]
            m_end = _match_cue_to_units(c["end_cue"], after_start, min_uid=u_start["uid"])
            if m_end:
                u_end = m_end["unit"]
                t_end = min(t_start + 22.0, float(u_end["end"]))

        if t_end is None or t_end <= t_start + 1.5:
            # Span cleanly over the spoken sentence + immediate continuation up to default_duration_s (~8s)
            target_dur = float(c.get("default_duration_s") or 8.0)
            t_end = float(u_start["end"])
            # Extend to adjacent kept units within target_dur (max ~11s) so visual doesn't cut mid-clause
            start_pos = next((k for k, x in enumerate(kept_units) if x["uid"] == u_start["uid"]), None)
            if start_pos is not None:
                for nxt in kept_units[start_pos + 1 : start_pos + 4]:
                    if nxt["end"] - t_start <= target_dur + 2.5 and nxt["start"] - t_end < 1.5:
                        u_end = nxt
                        t_end = float(nxt["end"])
                    else:
                        break
            t_end = max(t_start + 4.5, min(t_start + 12.0, t_end))

        t_end = min(duration, t_end)

        # Smart ticker-based Fiscal AI swap suggestions from extra_assets
        slide_tickers = set(img.get("tickers") or [])
        swaps = [
            ex["path"] for ex in extra_assets
            if slide_tickers and (slide_tickers & set(ex.get("tickers") or []))
        ]

        placements.append({
            "id": uuid.uuid4().hex[:8],
            "kind": "slide",
            "file_path": img["path"],
            "filename": img["filename"],
            "width": img["width"],
            "height": img["height"],
            "enabled": True,
            "start_uid": u_start["uid"],
            "end_uid": u_end["uid"],
            "start_sec": round(t_start, 3),
            "end_sec": round(t_end, 3),
            "duration_sec": round(t_end - t_start, 2),
            "cue_text": c.get("start_cue") or "",
            "matched_text": u_start["text"][:110],
            "note": c.get("note") or "",
            "tickers": sorted(slide_tickers),
            "suggested_swaps": swaps,
        })

    # 3. Sort matched placements chronologically & prevent overlap between consecutive enabled visuals
    matched = [p for p in placements if p["start_uid"] is not None]
    unmatched = [p for p in placements if p["start_uid"] is None]
    matched.sort(key=lambda p: (p["start_sec"], 0 if p["kind"] in ("title_card", "title_slide") else 1))

    for i in range(len(matched) - 1):
        a, b = matched[i], matched[i + 1]
        if a["enabled"] and b["enabled"]:
            if abs(b["start_sec"] - a["start_sec"]) < 1.0:
                # Two visuals mapped to the exact same cue — place back-to-back cleanly on V3
                half = max(3.0, round(min(a["duration_sec"], 8.0) * 0.5, 2))
                a["end_sec"] = round(min(duration, a["start_sec"] + half), 3)
                a["duration_sec"] = round(a["end_sec"] - a["start_sec"], 2)
                b["start_sec"] = round(min(duration, a["end_sec"] + 0.05), 3)
                b["end_sec"] = round(min(duration, b["start_sec"] + half), 3)
                b["duration_sec"] = round(b["end_sec"] - b["start_sec"], 2)
            elif a["end_sec"] > b["start_sec"] - 0.15:
                a["end_sec"] = round(max(a["start_sec"] + 1.5, b["start_sec"] - 0.15), 3)
                a["duration_sec"] = round(a["end_sec"] - a["start_sec"], 2)

    return {
        "package_dir": pkg.get("package_dir", ""),
        "map_source": pkg.get("map_source", "") or ("title_card" if tc_asset else ""),
        "placements": matched + unmatched,
        "extra_assets": extra_assets,
    }


def build_phase4_summary(units: list[dict], timeline: dict, script_sentence_count: int) -> str:
    """Build a concise post-cut recording summary ready to paste into ChatGPT Phase 4."""
    kept_u = [u for u in units if u.get("keep")]
    kept_sids = {u["sid"] for u in kept_u if u.get("sid") is not None}
    adlibs = [u for u in kept_u if u.get("sid") is None and len(u["text"].split()) >= 8]

    def _fmt(sec: float) -> str:
        m = int(sec // 60)
        s = int(round(sec % 60))
        return f"{m}:{s:02d}"

    lines = [
        "Recording complete — ready for Phase 4 (final titles & thumbnail packaging).",
        f"- Actual edited spoken runtime: ~{_fmt(timeline.get('kept_duration', 0))} (from {_fmt(timeline.get('raw_duration', 0))} raw, {timeline.get('cut_pct', 0)}% retakes/pauses trimmed).",
    ]
    if script_sentence_count > 0:
        cov = round(100.0 * len(kept_sids) / max(1, script_sentence_count))
        lines.append(f"- Script coverage: followed the approved script closely (~{cov}% of script sentences spoken & kept).")
    if adlibs:
        lines.append("- Notable unscripted additions/elaborations kept in the recording:")
        for a in adlibs[:6]:
            lines.append(f"  * \"{a['text'][:140]}\"")
    else:
        lines.append("- No major departures from the approved script.")
    return "\n".join(lines)
