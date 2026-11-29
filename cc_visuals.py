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

from cc_roughcut import STOPWORDS, normalize_text

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
SIGNATURE_TITLE_CUE = "without further ado let s get into the news"

# Common ticker aliases for smart Fiscal AI swap suggestions
TICKER_ALIASES = {
    "GOOG": "GOOGL",
    "GOOGL": "GOOGL",
    "ALPHABET": "GOOGL",
    "GOOGLE": "GOOGL",
    "NBIS": "NBIS",
    "NEBIUS": "NBIS",
    "SOFI": "SOFI",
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


def _find_signature_title_unit(kept_units: list[dict]) -> Optional[dict]:
    """Locate 'Without further ado, let's get into the news.' in kept units."""
    best = None
    for u in kept_units[:35]:  # Always near the opening hook
        low = " ".join(normalize_text(u["text"]))
        if "without further ado" in low or "into the news" in low:
            return u
        ratio = SequenceMatcher(None, SIGNATURE_TITLE_CUE, low).ratio()
        if ratio >= 0.55 and (best is None or ratio > best[0]):
            best = (ratio, u)
    return best[1] if best else None


def align_visuals_to_roughcut(
    package: dict,
    units: list[dict],
    duration: float,
) -> dict:
    """Map Phase 3 visual cues to exact spoken timestamps on the raw/synced video."""
    kept_units = [u for u in units if u.get("keep")]
    extra_assets = package.get("extra_assets") or []
    placements = []

    # 1. Signature Title Slide (right after "Without further ado, let's get into the news.")
    ts_img = package.get("title_slide")
    if ts_img:
        sig_u = _find_signature_title_unit(kept_units)
        if sig_u:
            # Place right at the end of "let's get into the news." for 3.0s
            t0 = round(float(sig_u["end"]), 3)
            t1 = round(min(duration, t0 + 3.0), 3)
            placements.append({
                "id": uuid.uuid4().hex[:8],
                "kind": "title_slide",
                "file_path": ts_img["path"],
                "filename": ts_img["filename"],
                "width": ts_img["width"],
                "height": ts_img["height"],
                "enabled": True,
                "start_uid": sig_u["uid"],
                "end_uid": sig_u["uid"],
                "start_sec": t0,
                "end_sec": t1,
                "duration_sec": round(t1 - t0, 2),
                "cue_text": 'After "Without further ado, let\'s get into the news."',
                "matched_text": sig_u["text"][:100],
                "note": "Signature title slide",
                "tickers": ts_img.get("tickers", []),
                "suggested_swaps": [],
            })

    # 2. Mapped content visual cues
    last_uid = -1
    for c in package.get("cues") or []:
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
            after_start = [u for u in kept_units if u["uid"] >= u_start["uid"] and u["start"] <= t_start + 35.0]
            m_end = _match_cue_to_units(c["end_cue"], after_start, min_uid=u_start["uid"])
            if m_end:
                u_end = m_end["unit"]
                t_end = float(u_end["end"])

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
    matched.sort(key=lambda p: (p["start_sec"], 0 if p["kind"] == "title_slide" else 1))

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
        "package_dir": package.get("package_dir", ""),
        "map_source": package.get("map_source", ""),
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
