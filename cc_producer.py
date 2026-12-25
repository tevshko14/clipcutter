"""ClipCutter Producer Studio backend — 1-Prompt Antigravity (`agy`) + Brand Engine Orchestrator.

Connects ClipCutter directly to:
  1. Local Antigravity CLI (`agy`) at $0 extra API cost using `--output-format json`,
     `--json-schema`, and `--resume <conversation_id>` so each video project keeps
     one persistent research/scripting brain across every button & toggle click.
  2. Local NeonProject `brand_engine` scripts (`build_video_kit.py`, `slide_renderer.py`)
     for instant Screen-2 Recording PDFs (auto-opened in macOS Preview), 1080p branded
     PNG slides + CONTACT_SHEET.png, verbatim Cue QA, and Sponsor-Toggled YouTube descriptions.
  3. Permanent on-disk Channel Continuity Memory (`Production/_Tickers/<TICKER>.md`)
     and Growth Experiment Log (`Production/_Analytics/Experiment_Tracker.md`).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cc_config import AGY_GO_ON, AGY_NO_COMMANDS, AGY_NO_TOOLS, AGY_RULES, load_config
from cc_db import producer_update, row_to_dict, rows_to_list, with_db
from cc_log import log
import cc_work

# ---------- Constants & Sponsor Boilerplate ----------

FISCAL_LINE = 'USE CODE "TEVIS" FOR 15% OFF FISCAL AI: OR USE THIS LINK https://fiscal.ai/?via=tevis'
KALSHI_LINE = "GET A $50 SIGN-UP BONUS THROUGH MY KALSHI REFERRAL LINK: https://kalshi.com/r/tevis"
SOCIAL_AND_DISCLAIMER = (
    "Follow me on:\n\n"
    "X - https://x.com/FunOfInvesting\n"
    "Instagram - https://www.instagram.com/funofinvestingclips/\n\n"
    "Disclaimer: This content is for education and entertainment purposes only. "
    "Tevis / The Fundamentals of Investing Podcast does not provide investment or tax advice. "
    "The information is being presented without consideration of the investment objectives, "
    "risk tolerance, or financial circumstances of any specific investor and might not be suitable "
    "for all investors. Past performance is not indicative of future results. All investing involves "
    "risk, including the possible loss of principal. People appearing on this channel are not your "
    "financial advisor and are not giving any financial advice or recommending that anybody buy or "
    "sell any stocks or stock derivatives or other potential investments discussed or highlighted on "
    "this channel, and people should consult their own financial advisor before investing, buying or "
    "selling any stock, derivatives or other investments."
)

# ---------- JSON Schemas for `agy --json-schema` ----------

PITCH_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "ticker": {"type": "string"},
        "topic_slug": {"type": "string"},
        "growth_tier": {"type": "string"},
        "research_cutoff": {"type": "string"},
        "continuity_summary": {"type": "array", "items": {"type": "string"}},
        "fact_ledger": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "detail": {"type": "string"},
                },
                "required": ["label", "detail"],
            },
        },
        "counterargument": {"type": "string"},
        "recommendation": {"type": "string"},
        "recommended_idx": {"type": "integer"},
        "options": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "label": {"type": "string"},
                    "title": {"type": "string"},
                    "thumbnail_hook": {"type": "string"},
                    "hook_30s": {"type": "string"},
                    "outline": {"type": "array", "items": {"type": "string"}},
                    "payoff": {"type": "string"},
                },
                "required": ["id", "label", "title", "thumbnail_hook", "hook_30s", "outline", "payoff"],
            },
        },
    },
    "required": [
        "ticker",
        "topic_slug",
        "growth_tier",
        "research_cutoff",
        "continuity_summary",
        "fact_ledger",
        "counterargument",
        "recommendation",
        "recommended_idx",
        "options",
    ],
}

SCRIPT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "script_markdown": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
        "companion_short": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "recommended_layout": {"type": "string"},
                "script_50s": {"type": "string"},
                "hook_bridge_5s": {"type": "string"},
                "bridge_target_section": {"type": "string"},
                "visual_beats": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    "required": ["title", "script_markdown", "sources"],
}

VISUAL_MAP_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "title_slide": {"type": "string"},
        "title_slide_spec": {"type": "object"},
        "cues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "start_cue": {"type": "string"},
                    "end_cue": {"type": "string"},
                    "note": {"type": "string"},
                    "slide": {"type": "object"},
                },
                "required": ["file", "start_cue", "end_cue"],
            },
        },
    },
    "required": ["title_slide", "title_slide_spec", "cues"],
}

PUBLISH_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "titles": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "thumbnail_hook": {"type": "string"},
                    "mechanism": {"type": "string"},
                    "recommended": {"type": "boolean"},
                },
                "required": ["title", "thumbnail_hook", "mechanism", "recommended"],
            },
        },
        "release_slot": {"type": "string"},
        "desc_intro": {"type": "string"},
        "hashtags": {"type": "string"},
        "exp_ids": {"type": "string"},
        "continuity_entry": {
            "type": "object",
            "properties": {
                "thesis_summary": {"type": "string"},
                "disclosed_position": {"type": "string"},
                "watch_items": {"type": "string"},
            },
            "required": ["thesis_summary", "disclosed_position", "watch_items"],
        },
    },
    "required": ["titles", "release_slot", "desc_intro", "hashtags", "exp_ids", "continuity_entry"],
}

THUMBNAIL_AUDIT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "overall_score": {"type": "integer"},
        "verdict": {"type": "string"},
        "scores": {
            "type": "object",
            "properties": {
                "mobile_legibility": {"type": "integer"},
                "title_synergy": {"type": "integer"},
                "visual_hierarchy": {"type": "integer"},
                "emotional_hook": {"type": "integer"},
            },
            "required": ["mobile_legibility", "title_synergy", "visual_hierarchy", "emotional_hook"],
        },
        "working": {"type": "array", "items": {"type": "string"}},
        "fixes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "priority": {"type": "string"},
                    "fix": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["priority", "fix", "why"],
            },
        },
        "title_synergy_note": {"type": "string"},
        "suggested_text_swap": {"type": "string"},
    },
    "required": [
        "overall_score",
        "verdict",
        "scores",
        "working",
        "fixes",
        "title_synergy_note",
        "suggested_text_swap",
    ],
}

VOICE_CALIBRATION_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "kept_strengths": {"type": "array", "items": {"type": "string"}},
        "trimmed_patterns": {"type": "array", "items": {"type": "string"}},
        "proposed_rules": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "kept_strengths", "trimmed_patterns", "proposed_rules"],
}

# ---------- Toggle Recipes (Aligned with Tevis_Voice_Style.md) ----------

REWRITE_INSTRUCTIONS: Dict[str, str] = {
    "shorter": (
        "REWRITE MODE: SHORTER (-20%). Trim roughly 20% of spoken words by removing secondary examples "
        "and tightening transitions while keeping every core argument, anchor number, and all 4 required "
        "signature framing beats intact. Keep total narration strictly under 1,750 words."
    ),
    "less_ai": (
        "REWRITE MODE: LESS AI / MORE CONVERSATIONAL. Rewrite any essay-like, stiff, or theatrical sentences "
        "into natural spoken Tevis dialogue bridges ('So if you think about that...', 'You might be asking yourself...', "
        "'So why are we back at these prices?', 'And then you have the financials, right?'). Delete every AI cliché "
        "and LinkedIn mic-drop one-liner. Enforce max 2-3 anchor numbers per spoken beat—offload dense lists to slides "
        "and spend the spoken sentences explaining the investor context behind them."
    ),
    "cut_fluff": (
        "REWRITE MODE: CUT FLUFF. Strip setup paragraphs, throat-clearing, repeated takeaways, and generic framing. "
        "Jump straight into the core thesis, concrete numbers, and investor logic while keeping Tevis's relatable voice "
        "and all 4 signature framing beats."
    ),
    "bullet_riff": (
        "REWRITE MODE: BULLET-RIFF HYBRID. Keep the Opening Hook (ending with 'Without further ado, let's get into the news.'), "
        "the post-title subscribe beat, key data beats, and the final sign-off fully scripted. Convert personal opinion "
        "and commentary sections into crisp, natural 2-3 line spoken anchor prompts so Tevis can riff naturally on camera "
        "without sounding like he is reading an essay word-for-word."
    ),
    "deeper": (
        "REWRITE MODE: EXPANDED DEEP DIVE (RARE · 18–22 MIN). Expand the fundamental filing analysis, "
        "bull vs. bear mechanics, and scenario math to roughly 2,200–2,500 spoken words (still tight and "
        "digestible—avoid dragging past 22 min), keeping Tevis's conversational context-first voice with zero filler."
    ),
}

# ---------- Helpers: Paths, Python Binary, Script Stats ----------

_CACHED_BRAND_PYTHON: Optional[str] = None


def get_neon_dir() -> Path:
    cfg = load_config()
    p = Path(cfg.get("neon_project_dir") or "/Users/Tevis_1/Claude Projects/NeonProject").expanduser()
    return p


def get_agy_bin() -> str:
    cfg = load_config()
    cand = (cfg.get("agy_bin") or "").strip()
    if cand and Path(cand).expanduser().exists():
        return str(Path(cand).expanduser())
    for p in (
        str(Path.home() / ".local" / "bin" / "agy"),
        "/opt/homebrew/bin/agy",
        "/usr/local/bin/agy",
        shutil.which("agy") or "",
    ):
        if p and Path(p).exists():
            return p
    return "agy"


def find_brand_engine_python() -> str:
    """Locate a Python interpreter that has `playwright` and `PIL` installed for brand_engine scripts."""
    global _CACHED_BRAND_PYTHON
    if _CACHED_BRAND_PYTHON:
        return _CACHED_BRAND_PYTHON

    candidates = [
        "/Library/Frameworks/Python.framework/Versions/3.8/bin/python3",
        shutil.which("python3") or "",
        "/opt/homebrew/bin/python3.12",
        "/opt/homebrew/bin/python3.11",
        "/usr/local/bin/python3",
    ]
    seen = set()
    for py in candidates:
        if not py or py in seen or not Path(py).exists():
            continue
        seen.add(py)
        try:
            r = subprocess.run(
                [py, "-c", "import playwright, PIL"],
                capture_output=True,
                timeout=6,
            )
            if r.returncode == 0:
                _CACHED_BRAND_PYTHON = py
                return py
        except Exception:
            continue
    return shutil.which("python3") or "python3"


def sanitize_slug(raw: str, fallback: str = "VIDEO") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", (raw or "").strip()).strip("_")
    return cleaned[:42] or fallback


def compute_script_stats(raw_text: str) -> Dict[str, Any]:
    """Mirror brand_engine/build_video_kit.py word count & 1.2x Tevis runtime estimator."""
    # Exclude optional '## COMPANION SHORT' appendix from long-form word count
    raw_main = re.split(
        r"(?mi)^(?:#{1,3}\s*|---\s*)(?:COMPANION\s+SHORT|SAME-SESSION\s+SHORTS?)\b.*$",
        raw_text or "",
        maxsplit=1,
    )[0]
    lines = [ln.rstrip() for ln in raw_main.splitlines()]
    spoken_parts: List[str] = []
    first_nonempty = True
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            first_nonempty = False
            continue
        if first_nonempty and len(s) < 90 and not s.endswith((".", "?", "!")):
            first_nonempty = False
            continue
        if re.match(r"^(Recording script|Research cutoff)\b", s, flags=re.IGNORECASE):
            continue
        if s.isupper() and len(s) < 85 and not re.search(r"[.?!]$", s):
            first_nonempty = False
            continue
        first_nonempty = False
        spoken_parts.append(s)

    spoken_text = " ".join(spoken_parts)
    words = spoken_text.split()
    word_count = len(words)
    compact_nums = re.findall(r"(?:\$\d[\d,.]*[MB]?|\b\d+(?:\.\d+)?(?:%|[MB]\b))", spoken_text)
    effective_words = word_count + int(len(compact_nums) * 2.2)
    low_min = effective_words / 138.0
    high_min = effective_words / 118.0
    return {
        "word_count": word_count,
        "compact_numerals": len(compact_nums),
        "effective_words": effective_words,
        "est_range_min": f"{low_min:.1f}–{high_min:.1f} min",
        "spoken_text": spoken_text,
    }


def _norm_words(text: str) -> List[Tuple[str, str]]:
    """Return list of (normalized_token, original_token) for fuzzy verbatim cue snapping."""
    out: List[Tuple[str, str]] = []
    for tok in (text or "").split():
        n = re.sub(r"[^a-z0-9$%]+", "", tok.lower())
        if n:
            out.append((n, tok))
    return out


def snap_cue_to_script(cue: str, spoken_text: str) -> str:
    """Ensure a Visual_Map cue matches verbatim inside spoken_text; fuzzy-snap if slightly drifted."""
    cue = (cue or "").strip()
    if not cue or not spoken_text:
        return cue
    # Exact case-insensitive match already valid
    if cue.lower() in spoken_text.lower():
        m = re.search(re.escape(cue), spoken_text, flags=re.IGNORECASE)
        return m.group(0) if m else cue

    cue_toks = _norm_words(cue)
    script_toks = _norm_words(spoken_text)
    if not cue_toks or len(script_toks) < 4:
        return cue

    win = max(5, min(len(cue_toks), 10))
    cue_str = " ".join(t[0] for t in cue_toks)
    best_score = 0.0
    best_slice: Optional[List[Tuple[str, str]]] = None

    for i in range(0, len(script_toks) - win + 1):
        cand_slice = script_toks[i : i + win]
        cand_str = " ".join(t[0] for t in cand_slice)
        score = SequenceMatcher(None, cue_str, cand_str).ratio()
        if score > best_score:
            best_score = score
            best_slice = cand_slice

    if best_slice and best_score >= 0.58:
        return " ".join(t[1] for t in best_slice)
    return cue


def repair_visual_map_cues(vmap: Dict[str, Any], spoken_text: str) -> Dict[str, Any]:
    """Auto-snap every start_cue and end_cue verbatim into spoken_text so Cue QA passes cleanly."""
    cues = vmap.get("cues") or []
    fixed_cues = []
    for c in cues:
        item = dict(c)
        item["start_cue"] = snap_cue_to_script(item.get("start_cue", ""), spoken_text)
        item["end_cue"] = snap_cue_to_script(item.get("end_cue", ""), spoken_text)
        fixed_cues.append(item)
    vmap["cues"] = fixed_cues
    return vmap


def build_full_description(
    intro_text: str,
    hashtags: str,
    fiscal: bool = True,
    kalshi: bool = True,
    custom_sponsor: str = "",
) -> str:
    parts: List[str] = [intro_text.strip()]
    if hashtags and hashtags.strip():
        parts.append(hashtags.strip())
    if custom_sponsor and custom_sponsor.strip():
        parts.append(custom_sponsor.strip())
    if fiscal:
        parts.append(FISCAL_LINE)
    if kalshi:
        parts.append(KALSHI_LINE)
    parts.append(SOCIAL_AND_DISCLAIMER)
    return "\n\n".join(p for p in parts if p)


def copy_to_clipboard(text: str) -> bool:
    try:
        r = subprocess.run(["pbcopy"], input=text.encode("utf-8"), timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def open_file_macos(path: str) -> bool:
    if not path or not Path(path).exists():
        return False
    try:
        subprocess.Popen(["open", str(path)])
        return True
    except Exception:
        return False


# ---------- Headless Antigravity (`agy`) Bridge ($0 Extra API) ----------


def _extract_json_fallback(raw: str) -> Optional[Dict[str, Any]]:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    # Scan for last valid JSON object in output
    m = re.search(r"\{[\s\S]*\}", raw)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


class EmptyAnswer(RuntimeError):
    """The AI finished without an answer. It can go on from `conversation_id`."""

    def __init__(self, message: str, conversation_id: str = ""):
        super().__init__(message)
        self.conversation_id = conversation_id


def call_agy(
    prompt: str,
    schema: Dict[str, Any],
    conversation_id: str = "",
    timeout_sec: int = 360,
    all_in_prompt: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    """`_call_agy_once`, and what to do when it comes back empty: it stops there when it tries a file or command it may not use.

    It is first told to go on with what it has read. `all_in_prompt` is for questions that hold everything needed: those get
    one more try away from any folder, where there is nothing to go looking for.
    """
    try:
        return _call_agy_once(prompt + AGY_RULES, schema, conversation_id, timeout_sec)
    except EmptyAnswer as e:
        stopped = e.conversation_id
    time.sleep(3)
    if stopped:
        try:
            return _call_agy_once(AGY_GO_ON, schema, stopped, timeout_sec)
        except EmptyAnswer:
            if not all_in_prompt:
                raise
        except RuntimeError as e:
            log.warning("Antigravity couldn't go on where it stopped, asking again: %s", e)
        time.sleep(3)
    if all_in_prompt:
        return _call_agy_once(prompt + AGY_NO_TOOLS, schema, "", timeout_sec, alone=True)
    return _call_agy_once(prompt + AGY_NO_COMMANDS, schema, conversation_id, timeout_sec)


def _call_agy_once(prompt: str, schema: Dict[str, Any], conversation_id: str, timeout_sec: int, alone: bool = False) -> Tuple[str, Dict[str, Any]]:
    """Run local `agy` CLI in non-interactive JSON-schema mode.

    Returns (conversation_id, structured_output_dict). Raises RuntimeError on failure. `alone` starts it in an empty folder.
    """
    agy_bin = get_agy_bin()
    neon_dir = get_neon_dir()
    cfg = load_config()
    model = (cfg.get("producer_model") or "").strip()

    schema_fd, schema_path = tempfile.mkstemp(prefix="cc_agy_schema_", suffix=".json")
    empty = tempfile.TemporaryDirectory(prefix="cc_agy_") if alone else None
    try:
        with os.fdopen(schema_fd, "w", encoding="utf-8") as f:
            json.dump(schema, f)

        cmd = [
            agy_bin,
            "--output-format",
            "json",
            "--json-schema",
            schema_path,
            "--mode",
            "plan",
            "--sandbox",
            "--disable-slash-commands",
        ]
        if neon_dir.exists() and not alone:
            cmd.extend(["--add-dir", str(neon_dir)])
        if model:
            cmd.extend(["--model", model])
        if conversation_id:
            cmd.extend(["--resume", conversation_id])

        # Important: `agy` requires prompt attached directly to `-p=...`
        cmd.append(f"-p={prompt}")

        log.info("Producer calling agy (resume=%s, len=%d, timeout=%ds)", conversation_id[:8] if conversation_id else "new", len(prompt), timeout_sec)
        env = dict(os.environ)
        env["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{Path.home() / '.local/bin'}:{env.get('PATH', '')}"

        try:
            proc = subprocess.run(
                cmd,
                cwd=empty.name if empty else str(neon_dir) if neon_dir.exists() else None,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                env=env,
            )
        except subprocess.TimeoutExpired:
            raise RuntimeError(
                f"Antigravity CLI timed out after {timeout_sec}s — click Retry to run cleanly."
            )
        except FileNotFoundError:
            raise RuntimeError(
                f"Antigravity CLI (`agy`) not found at '{agy_bin}'. Verify it is installed in ~/.local/bin/agy."
            )

        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()

        if proc.returncode != 0:
            err_tail = (stderr or stdout)[-500:]
            raise RuntimeError(f"Antigravity CLI failed (exit {proc.returncode}): {err_tail}")

        envelope = _extract_json_fallback(stdout)
        if not envelope:
            raise RuntimeError(f"Antigravity CLI returned non-JSON output: {stdout[:300]}")

        cid = str(envelope.get("conversation_id") or conversation_id or "").strip()
        structured = envelope.get("structured_output")
        if not isinstance(structured, dict):
            # Fallback: try parsing envelope["response"] as JSON
            structured = _extract_json_fallback(str(envelope.get("response") or ""))
        if not isinstance(structured, dict):
            said = {k: v for k, v in envelope.items() if k != "json_schema"}  # the schema is long and hides the rest
            log.warning("Antigravity gave no answer: %s", json.dumps(said, default=str)[:600])
            raise EmptyAnswer("The AI came back without an answer. Try again in a minute.", cid)

        return cid, structured
    finally:
        if empty:
            empty.cleanup()
        try:
            os.unlink(schema_path)
        except OSError:
            pass


# ---------- Local Brand Engine Runners (Recording PDF + 1080p Slides) ----------


def build_recording_pdf(
    script_txt_path: Path,
    folder_path: Path,
    dark_mode: bool = False,
    auto_open: bool = True,
    companion_short_path: Optional[Path] = None,
) -> Path:
    """Generate the Screen-2 Recording PDF via brand_engine/build_video_kit.py."""
    neon_dir = get_neon_dir()
    kit_script = neon_dir / "brand_engine" / "build_video_kit.py"
    py = find_brand_engine_python()

    cmd = [
        py,
        str(kit_script),
        "--script",
        str(script_txt_path),
        "--out",
        str(folder_path),
    ]
    cs_path = companion_short_path
    if cs_path is None:
        # Auto-discover companion short JSON sitting alongside the script in 02_Script/
        cands = sorted((folder_path / "02_Script").glob("*_Companion_Short.json"))
        if cands:
            cs_path = cands[0]
    if cs_path and Path(cs_path).is_file():
        cmd += ["--companion-short", str(cs_path)]
    if dark_mode:
        cmd.append("--dark")

    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"Recording PDF build failed: {(r.stderr or r.stdout)[-400:]}")

    pdf_path = folder_path / "02_Script" / f"{script_txt_path.stem}.pdf"
    if auto_open and pdf_path.exists():
        open_file_macos(str(pdf_path))
    return pdf_path


def render_visual_map_slides(
    script_txt_path: Path,
    visual_map_path: Path,
    folder_path: Path,
) -> Dict[str, Any]:
    """Validate cues and render all 1920x1080 branded PNG slides + CONTACT_SHEET.png."""
    neon_dir = get_neon_dir()
    kit_script = neon_dir / "brand_engine" / "build_video_kit.py"
    py = find_brand_engine_python()

    cmd = [
        py,
        str(kit_script),
        "--script",
        str(script_txt_path),
        "--visual-map",
        str(visual_map_path),
        "--out",
        str(folder_path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    if r.returncode != 0:
        raise RuntimeError(f"Slide rendering failed: {out[-500:]}")

    vmap = json.loads(visual_map_path.read_text(encoding="utf-8"))
    png_dir = folder_path / "04_Visual_Assets" / "PNGs"
    rendered_pngs = sorted(
        p.name for p in png_dir.glob("*.png") if p.name != "CONTACT_SHEET.png"
    ) if png_dir.exists() else []

    external_slots = []
    for c in vmap.get("cues", []):
        if not c.get("slide"):
            external_slots.append({"file": c.get("file", ""), "note": c.get("note", "External capture")})

    cue_warnings = [
        ln.strip().lstrip("! ").strip()
        for ln in out.splitlines()
        if ln.strip().startswith("!")
    ]

    cs = png_dir / "CONTACT_SHEET.png"
    return {
        "rendered_count": len(rendered_pngs),
        "rendered_files": rendered_pngs,
        "external_slots": external_slots,
        "cue_warnings": cue_warnings,
        "contact_sheet_path": str(cs) if cs.exists() else "",
    }


# ---------- Project Serialization & Auto-Discovery ----------


def _serialize_project(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    import cc_pipeline as pipe
    import cc_motion as mot
    p = dict(row)
    checklist = pipe.normalize_checklist(row)
    cur_stage = (p.get("stage") or "").strip().lower()
    if cur_stage not in pipe.VALID_STAGES:
        cur_stage = pipe.map_legacy_status_to_stage(
            p.get("status") or "",
            has_script=bool((p.get("script_text") or "").strip()),
            has_roughcut=bool((p.get("roughcut_job_id") or "").strip()),
            has_packaging=bool(p.get("packaging_json") and '"titles"' in str(p.get("packaging_json"))),
        )
    for key, default in (
        ("continuity_json", {}),
        ("angles_json", []),
        ("script_stats_json", {}),
        ("visuals_summary_json", {}),
        ("packaging_json", {}),
        ("sponsors_json", {"fiscal": True, "kalshi": True, "custom": ""}),
        ("thumbnail_audit_json", {}),
        ("voice_calibration_json", {}),
        ("tags_json", []),
    ):
        raw = p.pop(key, "")
        short = key[:-5]  # strip _json
        try:
            p[short] = json.loads(raw) if raw else default
        except Exception:
            p[short] = default
    p.pop("checklist_json", None)
    p["stage"] = cur_stage
    p["checklist"] = checklist
    p["checklist_done"] = sum(1 for v in checklist.values() if v.get("done"))
    p["checklist_total"] = len(pipe.CHECKLIST_SPEC)
    preprod_keys = ("research", "script", "visuals")
    p["preprod_done"] = sum(1 for k in preprod_keys if checklist.get(k, {}).get("done"))
    p["preprod_total"] = len(preprod_keys)
    p["has_script_source"] = bool(
        (p.get("pdf_path") or "").strip()
        or (p.get("script_path") or "").strip()
        or (p.get("script_text") or "").strip()
        or (p.get("folder_path") or "").strip()
        or (checklist.get("script", {}).get("path_or_url") or "").strip()
    )
    p["target_date"] = (p.get("target_date") or "").strip()
    p["busy"] = bool(p.get("busy"))
    p["pdf_dark"] = bool(p.get("pdf_dark"))
    p["kalshi_ad"] = bool(p.get("kalshi_ad"))
    # Expose Rough Cut disk cache size for post-publish manual cleanup hint
    rc_id = (p.get("roughcut_job_id") or "").strip()
    if rc_id:
        cdir = mot.APP_DIR / "roughcut" / rc_id
        cbytes = mot.compute_job_cache_bytes(cdir) if cdir.is_dir() else 0
        p["cache_bytes"] = cbytes
        p["cache_label"] = mot.format_bytes(cbytes) if cbytes > 0 else ""
    else:
        p["cache_bytes"] = 0
        p["cache_label"] = ""
    return p


def list_projects() -> List[Dict[str, Any]]:
    """Every card. A limit here hides older published videos from the calendar and its monthly counts."""
    with with_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM producer_projects ORDER BY updated_at DESC"
            ).fetchall()
        )
    return [_serialize_project(r) for r in rows]


def get_project(project_id: str) -> Optional[Dict[str, Any]]:
    with with_db() as conn:
        row = row_to_dict(
            conn.execute("SELECT * FROM producer_projects WHERE id = ?", (project_id,)).fetchone()
        )
    return _serialize_project(row)


def sync_existing_production_folders() -> int:
    """Import any existing NeonProject/Production/YYYY-MM-DD_* folders not yet tracked in SQLite."""
    prod_root = get_neon_dir() / "Production"
    if not prod_root.exists():
        return 0
    with with_db() as conn:
        existing_paths = {
            r["folder_path"]
            for r in conn.execute("SELECT folder_path FROM producer_projects WHERE folder_path != ''").fetchall()
        }

    dismissed_paths: set[str] = set()
    try:
        from cc_config import load_config as _load_cfg
        dismissed_paths = {
            str(p).strip() for p in (_load_cfg().get("dismissed_production_folders") or []) if str(p).strip()
        }
    except Exception:
        dismissed_paths = set()

    added = 0
    for child in sorted(prod_root.iterdir(), reverse=True):
        if not child.is_dir() or child.name.startswith("_") or child.name.startswith("."):
            continue
        fpath = str(child.resolve())
        if fpath in existing_paths or fpath in dismissed_paths:
            continue

        # Infer ticker from YYYY-MM-DD_<TICKER>
        parts = child.name.split("_", 1)
        ticker = parts[1].upper() if len(parts) > 1 else child.name.upper()
        script_dir = child / "02_Script"
        script_txts = sorted(script_dir.glob("*.txt")) if script_dir.exists() else []
        script_pdfs = sorted(script_dir.glob("*.pdf")) if script_dir.exists() else []
        vmap_file = child / "Visual_Map.json"
        png_dir = child / "04_Visual_Assets" / "PNGs"

        script_text = script_txts[0].read_text(encoding="utf-8") if script_txts else ""
        stats = compute_script_stats(script_text) if script_text else {}
        title = ""
        for ln in script_text.splitlines():
            if ln.strip().startswith("# "):
                title = ln.strip()[2:].strip()
                break

        vis_summary: Dict[str, Any] = {}
        vis_status = "pending"
        if vmap_file.exists():
            try:
                vm = json.loads(vmap_file.read_text(encoding="utf-8"))
                pngs = sorted(p.name for p in png_dir.glob("*.png") if p.name != "CONTACT_SHEET.png") if png_dir.exists() else []
                ext = [{"file": c.get("file", ""), "note": c.get("note", "")} for c in vm.get("cues", []) if not c.get("slide")]
                cs = png_dir / "CONTACT_SHEET.png"
                vis_summary = {
                    "rendered_count": len(pngs),
                    "rendered_files": pngs,
                    "external_slots": ext,
                    "cue_warnings": [],
                    "contact_sheet_path": str(cs) if cs.exists() else "",
                }
                if pngs:
                    vis_status = "ready"
            except Exception:
                pass

        pkg_file = child / "05_Packaging" / "YouTube_Description_APPROVED.txt"
        status = "published" if pkg_file.exists() else ("ready_to_record" if script_text else "idle")
        pid = uuid.uuid4().hex[:12]

        with with_db() as conn:
            conn.execute(
                "INSERT INTO producer_projects (id, ticker, title, folder_path, status, script_text, "
                "script_stats_json, script_path, pdf_path, visual_map_path, visuals_status, visuals_summary_json, "
                "status_message) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    pid,
                    ticker[:18],
                    title or child.name,
                    fpath,
                    status,
                    script_text,
                    json.dumps({k: v for k, v in stats.items() if k != "spoken_text"}),
                    str(script_txts[0]) if script_txts else "",
                    str(script_pdfs[0]) if script_pdfs else "",
                    str(vmap_file) if vmap_file.exists() else "",
                    vis_status,
                    json.dumps(vis_summary),
                    "Imported from Production folder",
                ),
            )
            conn.commit()
        added += 1
    return added


# ---------- Prompt Builders ----------


def _context_file_paths() -> str:
    neon = get_neon_dir()
    return (
        f"- Master Prompt: `{neon / 'brand_engine' / 'Master_Prompt_v2_0.md'}`\n"
        f"- Tevis Voice Style Guide (CRITICAL — follow strictly!): `{neon / 'brand_engine' / 'Tevis_Voice_Style.md'}`\n"
        f"- Channel Playbook: `{neon / 'brand_engine' / 'Channel_Analytics_Playbook_2026Q4.md'}`\n"
        f"- Monthly Scorecard: `{neon / 'Production' / '_Analytics' / 'Monthly_Scorecard_LATEST.md'}`\n"
        f"- Experiment Tracker: `{neon / 'Production' / '_Analytics' / 'Experiment_Tracker.md'}`\n"
        f"- Ticker Continuity Folder: `{neon / 'Production' / '_Tickers'}`"
    )


def _build_pitch_prompt(pitch_text: str, runtime_tier: str) -> str:
    tier_desc = (
        "Rare Deep Dive (18–22 min, 2,200–2,500 words)"
        if runtime_tier == "deep"
        else "Standard Under-20-Min Video (12–18 min, 1,600–2,050 words — digestible, never bloated)"
    )
    return (
        "You are Tevis's Fundamentals of Investing Producer executing Domino 1 (Packaging-First Research, Continuity & 3 Angles).\n"
        "FIRST read these local workspace files as needed:\n"
        f"{_context_file_paths()}\n\n"
        "TASK:\n"
        f"Tevis pitched this video idea (often via voice-to-text, so normalize obvious speech-to-text typos like 'BMR'->'BMNR' or 'organization'->'tokenization'):\n"
        f"\"\"\"{pitch_text}\"\"\"\n\n"
        f"Target runtime preference: {tier_desc}.\n"
        "1. Identify the primary ticker (or PORTFOLIO/MACRO if multi-stock) and check `_Tickers/<TICKER>.md` + `youtube_analytics_latest.csv` + `Monthly_Scorecard_LATEST.md` for Prior Channel Continuity and Growth Tier.\n"
        "2. Use web search to verify current primary facts (prices, SEC filings, press releases, dates, macro/catalysts) as of today.\n"
        "3. PACKAGING FIRST: Because the Title, Thumbnail Hook, and Opening 30-Second Spoken Hook shape the entire script, craft 3 genuinely distinct video options (A, B, C) with declarative open-loop titles (prefer declarative tension over '?', 2-3 punchy ALL-CAPS words max), complementary 2-4 word thumbnail hooks (never repeating the title), tight natural 30-second spoken hooks in Tevis's voice that immediately pay off the click promise, clear section outlines, and viewer payoff.\n"
        "4. Include the strongest material counterargument and a crisp 2-sentence producer recommendation.\n"
        "Return ONLY valid JSON matching the required schema."
    )


def _build_script_prompt(
    project: Dict[str, Any],
    angle: Dict[str, Any],
    tweak_note: str = "",
    locked_title: str = "",
    locked_thumbnail_hook: str = "",
    locked_hook_30s: str = "",
) -> str:
    tier = project.get("runtime_tier") or "tight"
    word_band = (
        "2,200 to 2,500 words (18–22 min rare deep dive)"
        if tier == "deep"
        else "1,650 to 2,050 words (13–18 min standard under-20-min video; strict ceiling 2,150 words)"
    )
    final_title = (locked_title or angle.get("title") or "").strip()
    final_thumb = (locked_thumbnail_hook or angle.get("thumbnail_hook") or "").strip()
    final_hook = (locked_hook_30s or angle.get("hook_30s") or "").strip()
    extra = f"\nTevis added this extra steering note: \"\"\"{tweak_note}\"\"\"\n" if tweak_note else ""
    return (
        "Execute Domino 2: Write the full pre-cleaned recording script engineered to pay off the locked Phase 1 packaging.\n"
        f"Approved Angle: {angle.get('id', 'A')}\n"
        f"LOCKED WORKING TITLE (shape narrative around this promise): {final_title}\n"
        f"LOCKED THUMBNAIL HOOK (visual curiosity the intro must satisfy): {final_thumb}\n"
        f"LOCKED OPENING 30-SECOND HOOK DIRECTION (open with this exact energy/promise before the signature line): {final_hook}\n"
        f"Outline: {json.dumps(angle.get('outline', []))}\n"
        f"Target length: {word_band}.\n"
        f"{extra}\n"
        "MANDATORY VOICE & QUALITY RULES (re-read `brand_engine/Tevis_Voice_Style.md` if needed):\n"
        "1. Sound 100% like an educated, relatable investor talking naturally to a friend—NOT an AI essay or news anchor reading a press release.\n"
        "2. SLIDE CARRIES DATA, TEVIS CARRIES CONTEXT: Max 2-3 anchor numbers per spoken beat. Never rattle off 6+ chronological figures in one paragraph—let the upcoming slide carry the table/bars while your narration unpacks WHY the shift matters.\n"
        "3. Use Tevis's real spoken dialogue bridges ('So why are we back at these prices?', 'You might be asking yourself...', 'So if you think about that...', 'And then you have the financials, right?').\n"
        "4. ZERO AI clichés ('tore through', 'Wall Street plumbing', LinkedIn mic-drop 1-liners) and ZERO defensive lawyer crutches ('I'm not saying...', 'That does not mean...', 'To be clear...', 'Nothing is guaranteed...').\n"
        "5. Include ALL 4 signature beats:\n"
        "   - End Opening Hook with exact line: `Without further ado, let's get into the news.`\n"
        "   - Post-title subscribe beat tied to this topic (`Let's get into the content. But first, if you're not already subscribed...`)\n"
        "   - Specific viewer comment prompt near the end\n"
        "   - Final exact sign-off: `For right now, thanks so much for watching, and I'll see you in the next one.`\n"
        "6. Format script_markdown cleanly with `# <Title>`, `## <Section>` headings, plain spoken paragraphs, compact numeric shorthand (`$2.5B`, `4.5%`, `$1,670`), and ZERO URLs, citations, or stage directions inside narration. Put concise sources in the `sources` array.\n"
        "7. ALSO populate `companion_short` engineered for YouTube Shorts + Instagram Reels algorithm wins right after filming:\n"
        "   - `title`: Punchy <=45-char Shorts title (zero emojis, zero 'Part 1/2/3', zero 'Why...' openers)\n"
        "   - `recommended_layout`: `'presenter_cutout'` (virtual green screen slideshow), `'full_bleed_cutaway'`, `'split_media_top'`, or `'floating_card'`\n"
        "   - `script_50s`: Ultra-tight 65–95 word spoken Short (~22–34 seconds — every second earns the next!). MUST start in second 0–1 with the result or sharpest claim (zero intro/throat-clearing), focus on ONE single idea with a saveable numeric breakdown in the middle, and end with a crisp payoff line that loops naturally back into the opening sentence.\n"
        "   - `hook_bridge_5s`: One crisp 8–14 word spoken hook sentence Tevis can read to splice cleanly onto a standalone body section\n"
        "   - `bridge_target_section`: Exact `## Section` heading from the long-form script that `hook_bridge_5s` pairs with\n"
        "   - `visual_beats`: 5–6 rapid timed 9:16 visual beats (1 every 4–6s, e.g. `'0-5s: Live NBIS 1Y Yahoo trace + $80 level'`, `'15-20s: Saveable 3-bullet breakdown card'`)\n"
        "Return ONLY valid JSON matching the required schema."
    )


def _build_visual_map_prompt(script_text: str, ticker: str) -> str:
    today_tag = datetime.now().strftime("%b %d, %Y").upper()
    word_count = len((script_text or "").split())
    est_min = max(4.0, word_count / 155.0)
    designed_lo = max(8, round(est_min * 1.25))
    designed_hi = max(designed_lo + 3, round(est_min * 1.55))
    ext_lo = 2 if est_min < 9.0 else 3
    ext_hi = 3 if est_min < 9.0 else (4 if est_min < 15.0 else 5)
    total_lo = designed_lo + ext_lo
    total_hi = designed_hi + ext_hi

    return (
        "Execute Domino 3 (Phase 3): Build `Visual_Map.json` for this exact approved recording script.\n"
        f"Primary Ticker: {ticker or 'MARKET'} · Date Tag: {today_tag} · Script Length: ~{word_count} words (~{est_min:.1f} min)\n\n"
        "FAST EXECUTION RULE (CRITICAL):\n"
        "- Return ONLY JSON matching the schema. DO NOT run shell commands, DO NOT read external files, DO NOT write files to disk, "
        "and DO NOT run slide_renderer.py or build_video_kit.py — ClipCutter renders all 1080p PNGs locally right after you return JSON.\n\n"
        "SLIDE TEMPLATE CHEAT-SHEET (every `slide` object uses: `template`, `ticker`, `kicker`, `title` <=48 chars, `subtitle`, `date_tag`, optional `source_tag`/`source`/`source_tone`, and `data`):\n"
        "- `title_card` (`title_slide_spec` for `00_Title_Slide.png`): data={kicker, line1, line2, subtitle, accent('green'|'cyan'|'amber'|'red'), tickers:[ticker]}\n"
        "- `kpi_cards`: data={cards:[{label, value, tone, note, prior?, prior_label?}]} (2-3 cards)\n"
        "- `then_vs_now`: data={columns:['Metric','Then','Now','Change'], rows:[{metric, then, now, change, tone}]}\n"
        "- `catalyst_grid`: data={accent, items:[{title, tag, detail, tone}]}\n"
        "- `pipeline_flow`: data={steps:[{title, detail}], targets:[{label, value, tone}]}\n"
        "- `sensitivity_matrix`: data={col_headers:[...], rows:[{label, cells:[{value, highlight?:'green'|'cyan'|'amber'|'red'}]}]}\n"
        "- `callout_split`: data={hero:{label, value, sub, tone}, list_title, items:[string]}\n"
        "- `event_timeline`: data={events:[{date, title, detail, tag, tone}]}\n"
        "- `bar_chart`: data={metric_label, unit_badge, bars:[{label, sub?, numeric, display, tone}]}\n\n"
        "VISUAL DENSITY & PACING RULES (HIGH-RETENTION CADENCE):\n"
        f"1. DYNAMIC TARGET COUNT: Output **{total_lo} to {total_hi} visuals** in strict chronological script order: **{designed_lo}-{designed_hi} designed branded slides** (`01_...png` ..) + **{ext_lo}-{ext_hi} authentic external capture slots** (Fiscal AI price/valuation/financial charts or real article/filing screenshots — omit `slide` and supply a crisp `note` for external slots).\n"
        "2. PACING RHYTHM: Aim for ~1 visual beat every **90-120 script words (~30-40s)** across the body of the script. Never leave a gap longer than ~130 words (~45s) without a visual reset (keep the opening 10-15s hook and closing personal portfolio/sign-off as pure talking head).\n"
        "3. WHAT DESERVES A DESIGNED SLIDE ('slide carries data, Tevis carries context'):\n"
        "   - Any stat cluster or guidance beat (2+ numbers) -> `kpi_cards` or `bar_chart`\n"
        "   - Any Then vs. Now / Bull vs. Bear / Market vs. Reality contrast -> `then_vs_now`\n"
        "   - Any multi-step causal chain or macro transmission (A -> B -> C) -> `pipeline_flow`\n"
        "   - Any valuation / EPS x multiple / scenario math -> `sensitivity_matrix` or `bar_chart`\n"
        "   - Any numbered breakdown, mental model, or risk list ('Two components...', '3 catalysts...') -> `catalyst_grid` or `callout_split`\n"
        "   - Any sequence of dates, earnings, or FOMC catalysts -> `event_timeline`\n"
        "   - Any section thesis anchor (1 punchy hero stat + 2-3 crisp bullets) -> `callout_split`\n"
        "4. TEMPLATE VARIETY: Never place two identical templates back-to-back; rotate templates so the deck feels dynamic and editorial.\n"
        "5. Always set `ticker` on each slide so cached official logos render. Keep slide headlines crisp (1 line, <=48 chars) and numbers clean.\n"
        "6. Include `source_tag` + `source` ONLY for real primary filings/releases (`SEC 10-Q`, `SEC 10-K`, `PR NEWSWIRE`, `CREATOR SCENARIO` with `source_tone: 'amber'`). Zero filler.\n"
        "7. CRITICAL: Every `start_cue` and `end_cue` MUST be an EXACT verbatim contiguous 6-10 word substring copied straight from the script below, with `start_cue` appearing before `end_cue`.\n\n"
        "APPROVED SCRIPT:\n"
        f"\"\"\"\n{script_text}\n\"\"\"\n\n"
        "Return ONLY valid JSON matching the required Visual_Map schema."
    )


PUBLISH_SCRIPT_CHARS = 40000  # his scripts run to 14,000; with only a part of it the AI goes looking for the file, and may not open it


def _build_publish_prompt(project: Dict[str, Any], phase4_summary: str = "") -> str:
    dev_block = (
        f"\nACTUAL POST-CUT RECORDING DEVIATIONS FROM CLIPCUTTER:\n\"\"\"\n{phase4_summary[:4000]}\n\"\"\"\n"
        if phase4_summary
        else "\nRecording matched the approved script.\n"
    )
    script_excerpt = ""
    if not (project.get("agy_conversation_id") or "").strip():
        src_txt = (project.get("script_text") or project.get("pitch_text") or "").strip()
        if src_txt:
            script_excerpt = f"\nVIDEO SCRIPT / NOTES CONTEXT ({'the first part' if len(src_txt) > PUBLISH_SCRIPT_CHARS else 'complete'}):\n\"\"\"\n{src_txt[:PUBLISH_SCRIPT_CHARS]}\n\"\"\"\n"
    return (
        "Execute Domino 4 (Phase 4 Publish Kit): Generate final YouTube packaging grounded in the actual recording.\n"
        f"Ticker: {project.get('ticker', '')} · Working Title: {project.get('title', '')}\n"
        f"{script_excerpt}"
        f"{dev_block}\n"
        "DELIVERABLES:\n"
        "1. `titles`: 5 distinct declarative open-loop candidates (avoid passive '?' titles; max 2-3 punchy ALL-CAPS words; mark exactly 1 `recommended: true`), each with a complementary 2-4 word `thumbnail_hook` that NEVER repeats the title, plus `mechanism`.\n"
        "2. `release_slot`: Best release day recommendation favoring Thu/Sat/Sun/Tue and avoiding same-day double-uploads.\n"
        "3. `desc_intro`: 80-150 words across 2 crisp paragraphs opening directly with company name + ticker, central tension, and viewer payoff. No chapters, no timestamps, no fluff.\n"
        "4. `hashtags`: Single line of 2-4 relevant `#` hashtags (e.g., `#BMNR #Ethereum #CryptoStocks #Investing`).\n"
        "5. `exp_ids`: Applicable experiment tags from `Experiment_Tracker.md` (e.g., `EXP-P1, EXP-P2, EXP-P4`).\n"
        "6. `continuity_entry`: Crisp thesis_summary, disclosed_position, and watch_items to append to `_Tickers/<TICKER>.md`.\n"
        "Return ONLY valid JSON matching the required schema."
    )


# ---------- Background Workers ----------


def start_pitch_worker(project_id: str, pitch_text: str, runtime_tier: str = "tight") -> None:
    def _run():
        try:
            producer_update(
                project_id,
                busy=1,
                status="pitching",
                status_message="Antigravity researching continuity, filings & building 3 angles…",
                error_text="",
            )
            cid, data = call_agy(_build_pitch_prompt(pitch_text, runtime_tier), PITCH_SCHEMA)

            ticker = sanitize_slug(data.get("ticker") or "VIDEO", "VIDEO").upper()[:16]
            slug = sanitize_slug(data.get("topic_slug") or ticker, ticker)
            today = datetime.now().strftime("%Y-%m-%d")
            folder = get_neon_dir() / "Production" / f"{today}_{slug}"
            # Avoid colliding with a prior project folder of the same slug on same day
            if folder.exists() and (folder / "02_Script").exists():
                folder = get_neon_dir() / "Production" / f"{today}_{slug}_{project_id[:4]}"
            (folder / "02_Script").mkdir(parents=True, exist_ok=True)
            (folder / "04_Visual_Assets" / "PNGs").mkdir(parents=True, exist_ok=True)
            (folder / "04_Raw_Video").mkdir(parents=True, exist_ok=True)
            (folder / "05_Packaging").mkdir(parents=True, exist_ok=True)

            continuity = {
                "growth_tier": data.get("growth_tier", ""),
                "research_cutoff": data.get("research_cutoff", ""),
                "continuity_summary": data.get("continuity_summary", []),
                "fact_ledger": data.get("fact_ledger", []),
                "counterargument": data.get("counterargument", ""),
                "recommendation": data.get("recommendation", ""),
                "recommended_idx": int(data.get("recommended_idx", 0) or 0),
            }
            options = data.get("options") or []
            rec_idx = continuity["recommended_idx"]
            default_title = options[rec_idx]["title"] if 0 <= rec_idx < len(options) else (options[0]["title"] if options else ticker)

            producer_update(
                project_id,
                busy=0,
                status="angles_ready",
                ticker=ticker,
                title=default_title,
                folder_path=str(folder),
                agy_conversation_id=cid,
                continuity_json=json.dumps(continuity),
                angles_json=json.dumps(options),
                status_message="3 angles ready — click an angle card to auto-build script, PDF & slides",
            )
        except Exception as e:
            cc_work.failed()
            log.exception("Producer pitch failed: %s", e)
            producer_update(
                project_id,
                busy=0,
                status="error",
                error_text=str(e)[:600],
                status_message="Pitch failed",
            )

    threading.Thread(target=cc_work.timed("Video angles", _run, project_id), daemon=True).start()


@cc_work.timed("Script, recording PDF and slides")
def _cascade_script_pdf_and_visuals(
    project_id: str,
    prompt: str,
    selected_angle_idx: Optional[int] = None,
    auto_open_pdf: bool = True,
) -> None:
    """Shared automated cascade:
      1. Generate/rewrite voice-calibrated script via `agy --resume`
      2. Save `.txt` + generate & auto-open Screen-2 Recording PDF immediately
      3. Without pausing, auto-generate `Visual_Map.json`, snap cues verbatim, and render all 1080p PNGs!
    """
    proj = get_project(project_id)
    if not proj:
        return
    try:
        update_kw: Dict[str, Any] = {
            "busy": 1,
            "status": "scripting",
            "status_message": "Writing script in your voice (Tevis_Voice_Style.md)…",
            "error_text": "",
        }
        if selected_angle_idx is not None:
            update_kw["selected_angle_idx"] = selected_angle_idx
        producer_update(project_id, **update_kw)

        cid = proj.get("agy_conversation_id") or ""
        cid, sdata = call_agy(prompt, SCRIPT_SCHEMA, conversation_id=cid)

        script_md = (sdata.get("script_markdown") or "").strip()
        title = (sdata.get("title") or proj.get("title") or proj.get("ticker") or "Video").strip()
        if not script_md:
            raise RuntimeError("Antigravity returned an empty script.")

        folder = Path(proj["folder_path"])
        (folder / "02_Script").mkdir(parents=True, exist_ok=True)
        slug = sanitize_slug(proj.get("ticker") or "VIDEO", "VIDEO")
        script_txt = folder / "02_Script" / f"{slug}_Recording_Script_APPROVED.txt"
        script_txt.write_text(script_md + "\n", encoding="utf-8")

        # Save sources outside narration for reference
        sources = sdata.get("sources") or []
        if sources:
            (folder / "02_Script" / f"{slug}_Sources.md").write_text(
                "# Compact Source List\n\n" + "\n".join(f"- {s}" for s in sources) + "\n",
                encoding="utf-8",
            )

        # Save optional Same-Session Companion Short + 5s Hook Bridge alongside the script
        comp_short = sdata.get("companion_short")
        comp_short_path: Optional[Path] = None
        if isinstance(comp_short, dict) and (comp_short.get("script_50s") or comp_short.get("hook_bridge_5s")):
            comp_short_path = folder / "02_Script" / f"{slug}_Companion_Short.json"
            comp_short_path.write_text(json.dumps(comp_short, indent=2), encoding="utf-8")

        stats = compute_script_stats(script_md)
        spoken_text = stats.pop("spoken_text", "")

        producer_update(
            project_id,
            agy_conversation_id=cid,
            title=title,
            script_text=script_md,
            script_stats_json=json.dumps(stats),
            script_path=str(script_txt),
            status_message="Building & opening Screen-2 Recording PDF…",
        )

        # Step 2: Build & immediately open Screen-2 Recording PDF (with Companion Short appendix if generated)
        pdf_path = build_recording_pdf(
            script_txt,
            folder,
            dark_mode=bool(proj.get("pdf_dark")),
            auto_open=auto_open_pdf,
            companion_short_path=comp_short_path,
        )

        # Immediately unlock PDF viewing & show live progress while visuals build automatically!
        producer_update(
            project_id,
            pdf_path=str(pdf_path),
            status="visuals_building",
            visuals_status="building",
            status_message="Recording PDF open! Auto-building Phase 3 Visual_Map.json & 1080p slides…",
        )

        # Step 3: AUTOMATIC Phase 3 Visual Mapping + Local 1080p Slide Render (fresh fast agy call — no resume context bloat!)
        _, vmap = call_agy(
            _build_visual_map_prompt(script_md, proj.get("ticker") or ""),
            VISUAL_MAP_SCHEMA,
            conversation_id="",
            timeout_sec=300,
        )
        vmap = repair_visual_map_cues(vmap, spoken_text)
        vmap_path = folder / "Visual_Map.json"
        vmap_path.write_text(json.dumps(vmap, indent=2), encoding="utf-8")

        producer_update(
            project_id,
            visual_map_path=str(vmap_path),
            status_message="Validating cues & rendering 1920×1080 branded PNG slides…",
        )

        vis_summary = render_visual_map_slides(script_txt, vmap_path, folder)
        producer_update(
            project_id,
            busy=0,
            status="ready_to_record",
            visuals_status="ready",
            visuals_summary_json=json.dumps(vis_summary),
            status_message=(
                f"Ready to record! PDF open · {vis_summary['rendered_count']} slides rendered · "
                f"{len(vis_summary['external_slots'])} Fiscal AI / screenshot slots queued"
            ),
        )
    except Exception as e:
        cc_work.failed()
        log.exception("Producer script/visuals cascade failed: %s", e)
        cur = get_project(project_id) or {}
        has_script_and_pdf = bool(cur.get("script_text") and cur.get("pdf_path"))
        producer_update(
            project_id,
            busy=0,
            status="ready_to_record" if has_script_and_pdf else "error",
            visuals_status="error",
            error_text=str(e)[:600],
            status_message="Script & PDF ready — slide build failed (click Retry Slides)" if has_script_and_pdf else "Build failed",
        )


def start_approve_angle_worker(
    project_id: str,
    angle_idx: int,
    tweak_note: str = "",
    locked_title: str = "",
    locked_thumbnail_hook: str = "",
    locked_hook_30s: str = "",
) -> None:
    proj = get_project(project_id)
    if not proj:
        return
    angles = proj.get("angles") or []
    if not (0 <= angle_idx < len(angles)):
        raise ValueError("Invalid angle index")
    chosen = dict(angles[angle_idx])
    if locked_title:
        chosen["title"] = locked_title
    if locked_thumbnail_hook:
        chosen["thumbnail_hook"] = locked_thumbnail_hook
    if locked_hook_30s:
        chosen["hook_30s"] = locked_hook_30s
    angles[angle_idx] = chosen
    producer_update(project_id, angles_json=json.dumps(angles), title=chosen.get("title") or proj.get("title") or "")
    prompt = _build_script_prompt(
        proj,
        chosen,
        tweak_note=tweak_note,
        locked_title=locked_title,
        locked_thumbnail_hook=locked_thumbnail_hook,
        locked_hook_30s=locked_hook_30s,
    )
    threading.Thread(
        target=_cascade_script_pdf_and_visuals,
        args=(project_id, prompt, angle_idx, True),
        daemon=True,
    ).start()


def start_rewrite_worker(project_id: str, mode: str, custom_note: str = "") -> None:
    proj = get_project(project_id)
    if not proj:
        return
    recipe = REWRITE_INSTRUCTIONS.get(mode, "")
    extra = f"\nAdditional user note: {custom_note.strip()}" if custom_note.strip() else ""
    if not recipe and not extra:
        raise ValueError("Unknown rewrite mode")

    prompt = (
        f"Revise the current recording script for {proj.get('ticker', '')} (`{proj.get('title', '')}`).\n"
        f"{recipe}{extra}\n\n"
        "Keep ALL factual numbers accurate, keep all 4 signature framing beats intact, and return the complete "
        "revised script in `script_markdown` (clean to read aloud, zero citations/stage directions).\n"
        "CURRENT SCRIPT:\n"
        f"\"\"\"\n{proj.get('script_text', '')}\n\"\"\"\n\n"
        "Return ONLY valid JSON matching the required schema."
    )
    threading.Thread(
        target=_cascade_script_pdf_and_visuals,
        args=(project_id, prompt, None, True),
        daemon=True,
    ).start()


def start_rebuild_visuals_worker(project_id: str, script_override: str = "") -> None:
    """Generate Visual_Map.json & render 1080p branded slides directly from the provided/current script.

    100% standalone — never depends on Phase 1 angles or prior conversations.
    """
    def _run():
        proj = get_project(project_id)
        if not proj:
            return
        try:
            script_md = (script_override or proj.get("script_text") or "").strip()
            if not script_md:
                raise ValueError("Upload or paste a script first before generating slides.")

            tk = infer_ticker_from_text(script_md, proj.get("ticker") or "")
            folder = ensure_project_folder(project_id, ticker=tk, topic_slug=tk)
            slug = sanitize_slug(tk, "VIDEO")
            script_txt = folder / "02_Script" / f"{slug}_Recording_Script_APPROVED.txt"
            script_txt.write_text(script_md + "\n", encoding="utf-8")

            stats = compute_script_stats(script_md)
            spoken_text = stats.pop("spoken_text", "")

            producer_update(
                project_id,
                busy=1,
                ticker=tk,
                folder_path=str(folder),
                script_text=script_md,
                script_stats_json=json.dumps(stats),
                script_path=str(script_txt),
                status="visuals_building",
                visuals_status="building",
                status_message="Analyzing your script & building 1080p slides…",
                error_text="",
            )

            _, vmap = call_agy(
                _build_visual_map_prompt(script_md, tk),
                VISUAL_MAP_SCHEMA,
                conversation_id="",
                timeout_sec=300,
            )
            vmap = repair_visual_map_cues(vmap, spoken_text)
            vmap_path = folder / "Visual_Map.json"
            vmap_path.write_text(json.dumps(vmap, indent=2), encoding="utf-8")

            producer_update(
                project_id,
                visual_map_path=str(vmap_path),
                status_message="Rendering 1920×1080 branded PNG slides…",
            )

            vis_summary = render_visual_map_slides(script_txt, vmap_path, folder)
            producer_update(
                project_id,
                busy=0,
                visual_map_path=str(vmap_path),
                status="ready_to_record",
                visuals_status="ready",
                visuals_summary_json=json.dumps(vis_summary),
                status_message=f"Slides ready — {vis_summary['rendered_count']} branded 1080p slides rendered from your script",
            )
        except Exception as e:
            cc_work.failed()
            log.exception("Producer visuals rebuild failed: %s", e)
            cur = get_project(project_id) or {}
            producer_update(
                project_id,
                busy=0,
                status="ready_to_record" if cur.get("script_text") else "error",
                visuals_status="error",
                error_text=str(e)[:600],
                status_message="Slide build failed — click Retry Slides",
            )

    threading.Thread(target=cc_work.timed("Script slides", _run, project_id), daemon=True).start()


_PUBLISH_KITS: set = set()  # projects whose texts are being written right now
_PUBLISH_KITS_LOCK = threading.Lock()


def start_publish_kit_worker(project_id: str, phase4_summary: str = "") -> bool:
    """Write the titles and description in the background. False when that's already happening for this project."""
    with _PUBLISH_KITS_LOCK:
        if project_id in _PUBLISH_KITS:
            return False
        _PUBLISH_KITS.add(project_id)
    try:
        _start_publish_kit(project_id, phase4_summary)
    except BaseException:
        _PUBLISH_KITS.discard(project_id)
        raise
    return True


def _start_publish_kit(project_id: str, phase4_summary: str) -> None:
    # Mark busy synchronously before starting thread so immediate UI redirects see live progress with zero race.
    producer_update(
        project_id,
        busy=1,
        status="packaging",
        status_message="Generating Title Test Set, Thumbnail Hooks & YouTube Description…",
        error_text="",
    )

    def _run():
        proj = get_project(project_id)
        if not proj:
            return
        try:
            cid, pdata = call_agy(
                _build_publish_prompt(proj, phase4_summary=phase4_summary),
                PUBLISH_SCHEMA,
                conversation_id=proj.get("agy_conversation_id") or "",
                all_in_prompt=not proj.get("agy_conversation_id"),
            )
            titles = pdata.get("titles") or []
            rec_idx = next((i for i, t in enumerate(titles) if t.get("recommended")), 0)
            pdata["selected_title_idx"] = rec_idx

            # Save initial description immediately with current sponsor toggles
            sponsors = proj.get("sponsors") or {"fiscal": True, "kalshi": True, "custom": ""}
            full_desc = build_full_description(
                pdata.get("desc_intro", ""),
                pdata.get("hashtags", ""),
                fiscal=bool(sponsors.get("fiscal", True)),
                kalshi=bool(sponsors.get("kalshi", True)),
                custom_sponsor=str(sponsors.get("custom") or ""),
            )
            fp = (proj.get("folder_path") or "").strip()
            if fp:
                folder = Path(fp)
            else:
                today = datetime.now().strftime("%Y-%m-%d")
                slug = sanitize_slug(proj.get("ticker") or proj.get("title") or "video", "video")
                folder = get_neon_dir() / "Production" / f"{today}_{slug}"
                folder.mkdir(parents=True, exist_ok=True)
                producer_update(project_id, folder_path=str(folder))
            pkg_dir = folder / "05_Packaging"
            pkg_dir.mkdir(parents=True, exist_ok=True)
            (pkg_dir / "YouTube_Description_APPROVED.txt").write_text(full_desc, encoding="utf-8")
            (pkg_dir / "YouTube_Description_APPROVED.md").write_text(full_desc, encoding="utf-8")

            # Preserve any winning title already picked in Title Lab when generating the YouTube description
            existing_pkg = proj.get("packaging") if isinstance(proj.get("packaging"), dict) else {}
            if existing_pkg.get("titles"):
                pdata["titles"] = existing_pkg["titles"]
                if "selected_title_idx" in existing_pkg:
                    pdata["selected_title_idx"] = existing_pkg["selected_title_idx"]

            producer_update(
                project_id,
                busy=0,
                agy_conversation_id=cid,
                status="packaging",
                packaging_json=json.dumps(pdata),
                status_message="YouTube description ready — review sponsors & thumbnail CTR, then Schedule when done",
                error_text="",
            )
        except Exception as e:
            cc_work.failed()
            log.exception("Producer publish kit failed: %s", e)
            producer_update(
                project_id,
                busy=0,
                status="error",
                error_text=f"The YouTube description wasn't written. {e}"[:600],
                status_message="Publish Kit failed",
            )

    def _guarded():
        try:
            _run()
        finally:
            _PUBLISH_KITS.discard(project_id)

    threading.Thread(target=cc_work.timed("YouTube description", _guarded, project_id), daemon=True).start()


def finalize_and_archive_memory(
    project_id: str,
    selected_title_idx: int,
    sponsors: Dict[str, Any],
    desc_intro_override: Optional[str] = None,
    hashtags_override: Optional[str] = None,
    mark_published: bool = False,
) -> Dict[str, Any]:
    """Assemble final sponsor-toggled description, copy to macOS clipboard, and save packaging memory.

    Never auto-marks a project as `published` unless `mark_published=True` is explicitly requested.
    """
    proj = get_project(project_id)
    if not proj:
        raise ValueError("Project not found")

    pkg = proj.get("packaging") or {}
    titles = pkg.get("titles") or []
    chosen_title = proj.get("title") or proj.get("ticker") or "Video"
    if 0 <= selected_title_idx < len(titles):
        chosen_title = titles[selected_title_idx].get("title") or chosen_title
        pkg["selected_title_idx"] = selected_title_idx

    intro = desc_intro_override if desc_intro_override is not None else pkg.get("desc_intro", "")
    hashtags = hashtags_override if hashtags_override is not None else pkg.get("hashtags", "")
    pkg["desc_intro"] = intro
    pkg["hashtags"] = hashtags

    full_desc = build_full_description(
        intro,
        hashtags,
        fiscal=bool(sponsors.get("fiscal", True)),
        kalshi=bool(sponsors.get("kalshi", True)),
        custom_sponsor=str(sponsors.get("custom") or ""),
    )

    # A card without its own folder has nowhere to put the files. Path("") would be the app's folder.
    desc_txt = ""
    if proj.get("folder_path"):
        pkg_dir = Path(proj["folder_path"]) / "05_Packaging"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        desc_txt = pkg_dir / "YouTube_Description_APPROVED.txt"
        desc_txt.write_text(full_desc, encoding="utf-8")
        (pkg_dir / "YouTube_Description_APPROVED.md").write_text(full_desc, encoding="utf-8")

    copied = copy_to_clipboard(full_desc)

    # Append to Production/_Tickers/<TICKER>.md (idempotent by date + title)
    neon = get_neon_dir()
    today = datetime.now().strftime("%Y-%m-%d")
    ticker = sanitize_slug(proj.get("ticker") or "", "").upper()
    continuity_logged = False
    if ticker and ticker not in ("VIDEO", "PORTFOLIO", "MACRO"):
        tickers_dir = neon / "Production" / "_Tickers"
        tickers_dir.mkdir(parents=True, exist_ok=True)
        tfile = tickers_dir / f"{ticker}.md"
        if not tfile.exists():
            tfile.write_text(
                f"# {ticker} — Channel Continuity Log\n\n"
                "> Auto-maintained by ClipCutter Producer Studio & `produce-video`. "
                "Preserves prior predictions, disclosed positions, and watch items across videos.\n",
                encoding="utf-8",
            )
        existing_txt = tfile.read_text(encoding="utf-8")
        heading = f"## {today} — {chosen_title}"
        if heading not in existing_txt:
            ce = pkg.get("continuity_entry") or {}
            rel_script = proj.get("script_path", "")
            try:
                rel_script = str(Path(rel_script).relative_to(neon))
            except Exception:
                pass
            entry = (
                f"\n{heading}\n"
                f"- **Script:** `{rel_script}`\n"
                f"- **Core Thesis / Predictions:** {ce.get('thesis_summary') or next(iter(intro.strip().splitlines()), 'See script')}\n"
                f"- **Disclosed Position / Trades:** {ce.get('disclosed_position') or 'See script'}\n"
                f"- **Key Risks / Watch Items:** {ce.get('watch_items') or 'See script'}\n"
            )
            tfile.write_text(existing_txt.rstrip() + "\n" + entry, encoding="utf-8")
            continuity_logged = True

    # Append to Production/_Analytics/Experiment_Tracker.md (idempotent)
    tracker = neon / "Production" / "_Analytics" / "Experiment_Tracker.md"
    tracker_logged = False
    if tracker.exists():
        t_content = tracker.read_text(encoding="utf-8")
        if chosen_title not in t_content:
            tier = (proj.get("continuity") or {}).get("growth_tier") or "Tier 1 Core"
            exp_ids = pkg.get("exp_ids") or "EXP-P1, EXP-P2"
            est = (proj.get("script_stats") or {}).get("est_range_min") or "~16m"
            day_short = datetime.now().strftime("%a")
            row_line = (
                f"| {today} | {ticker or 'VIDEO'} | {tier[:24]} | {exp_ids} | "
                f"{chosen_title} | {est} | {day_short} | TBD | TBD | TBD | Pending |\n"
            )
            tracker.write_text(t_content.rstrip() + "\n" + row_line, encoding="utf-8")
            tracker_logged = True

    cur_stage = (proj.get("stage") or "").strip().lower()
    next_status = "published" if mark_published else ("published" if cur_stage == "published" else "packaging")
    upd_kwargs: Dict[str, Any] = {
        "title": chosen_title,
        "status": next_status,
        "packaging_json": json.dumps(pkg),
        "sponsors_json": json.dumps(sponsors),
        "status_message": (
            "Published! Description copied to clipboard & continuity memory saved"
            if mark_published
            else "Packaging saved & YouTube description copied to clipboard"
        ),
    }
    if mark_published:
        upd_kwargs["published_at"] = datetime.now().isoformat(timespec="seconds")
    producer_update(project_id, **upd_kwargs)

    return {
        "ok": True,
        "copied": copied,
        "description": full_desc,
        "desc_path": str(desc_txt),
        "continuity_logged": continuity_logged,
        "tracker_logged": tracker_logged,
    }


# ---------- Thumbnail Lab (Mobile Feed Preview + AI Packaging Audit) ----------

THUMBNAIL_EXTS = (".png", ".jpg", ".jpeg", ".webp")


def save_thumbnail_draft(project_id: str, source_path: str) -> Dict[str, Any]:
    """Copy a user-selected or dropped thumbnail image into the project's 05_Packaging folder."""
    proj = get_project(project_id)
    if not proj:
        raise ValueError("Project not found")
    src = Path(source_path).expanduser().resolve()
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"Thumbnail file not found: {source_path}")
    ext = src.suffix.lower()
    if ext not in THUMBNAIL_EXTS:
        raise ValueError(f"Unsupported image type '{ext}'. Use PNG, JPG, or WEBP.")

    folder_str = (proj.get("folder_path") or "").strip()
    if folder_str and Path(folder_str).exists():
        pkg_dir = Path(folder_str) / "05_Packaging"
    else:
        pkg_dir = get_neon_dir() / "Production" / "_Drafts" / project_id
    pkg_dir.mkdir(parents=True, exist_ok=True)

    dest = pkg_dir / f"Thumbnail_Draft{ext}"
    if src != dest:
        shutil.copy2(src, dest)

    producer_update(
        project_id,
        thumbnail_path=str(dest),
        status_message=f"Thumbnail loaded ({dest.name}) — ready for feed preview & audit",
    )
    return get_project(project_id) or {}


def _build_thumbnail_audit_prompt(
    proj: Dict[str, Any],
    thumb_path: str,
    active_title: str,
    active_hook: str,
) -> str:
    ticker = proj.get("ticker") or ""
    tier = (proj.get("continuity") or {}).get("growth_tier") or ""
    return (
        "You are Tevis's YouTube CTR & Packaging Director for *Fundamentals of Investing*.\n"
        f"Inspect the actual thumbnail image file at this exact path: `{thumb_path}`\n"
        "(Use your file/image reading tool to inspect the real pixels before scoring.)\n\n"
        f"VIDEO CONTEXT:\n"
        f"- Ticker: {ticker} ({tier})\n"
        f"- Active Working / Selected Title: {active_title}\n"
        f"- Planned Step-1 Thumbnail Hook: {active_hook or '(none specified)'}\n\n"
        "CHANNEL PACKAGING RULES (from real YouTube Studio data):\n"
        "1. Target CTR: >=6.0% (6.5%+ on Core/Validation). Mobile home feed displays thumbnails at ~168px wide.\n"
        "2. Zero Title <-> Thumbnail duplication: The thumbnail should create visual tension/emotion that "
        "COMPLEMENTS the title rather than repeating the same words.\n"
        "3. Visual hierarchy: Max 3 focal elements (Host face + 1 unmistakable chart/visual prop + 2-4 giant words).\n"
        "4. Color & contrast discipline: Badges/pills should match the emotional valence (don't use bright green pill "
        "on a red/warning bear thesis unless intentionally contrasting); charts must be thick, bold, and readable at phone size.\n"
        "5. Avoid bottom-right corner clutter (YouTube's timestamp badge covers bottom-right).\n\n"
        "Return ONLY valid JSON matching the required schema with honest, specific, pixel-level feedback:\n"
        "- `overall_score` (1-10) and `scores` (mobile_legibility, title_synergy, visual_hierarchy, emotional_hook each 1-10)\n"
        "- `verdict`: short label like 'Ship Ready', 'Strong — 2 Quick Tweaks', or 'Needs Redesign'\n"
        "- `working`: 2-3 specific things that already work well\n"
        "- `fixes`: top 3 highest-ROI concrete edits (`priority`: P1/P2/P3, `fix`: exact visual change, `why`: CTR reason)\n"
        "- `title_synergy_note`: 1-2 sentences evaluating how the title and thumbnail work together\n"
        "- `suggested_text_swap`: either keep current text if strong, or propose a sharper 2-4 word overlay.\n"
    )


def start_thumbnail_audit_worker(
    project_id: str,
    title_override: str = "",
    hook_override: str = "",
) -> None:
    """Run an Antigravity (`agy`) visual packaging critique on the saved thumbnail draft."""
    def _run():
        proj = get_project(project_id)
        if not proj:
            return
        thumb_path = (proj.get("thumbnail_path") or "").strip()
        if not thumb_path or not Path(thumb_path).exists():
            producer_update(
                project_id,
                busy=0,
                error_text="Attach a thumbnail image first before running an audit.",
            )
            return
        try:
            producer_update(
                project_id,
                busy=1,
                status_message="Auditing thumbnail contrast, mobile legibility & title synergy…",
                error_text="",
            )
            pkg = proj.get("packaging") or {}
            titles = pkg.get("titles") or []
            sel_idx = int(pkg.get("selected_title_idx", 0) or 0)
            pkg_title = titles[sel_idx].get("title", "") if 0 <= sel_idx < len(titles) else ""
            pkg_hook = titles[sel_idx].get("thumbnail_hook", "") if 0 <= sel_idx < len(titles) else ""

            angles = proj.get("angles") or []
            a_idx = int(proj.get("selected_angle_idx", -1) if proj.get("selected_angle_idx") is not None else -1)
            ang_hook = angles[a_idx].get("thumbnail_hook", "") if 0 <= a_idx < len(angles) else ""

            active_title = (title_override or pkg_title or proj.get("title") or proj.get("ticker") or "").strip()
            active_hook = (hook_override or pkg_hook or ang_hook or "").strip()

            prompt = _build_thumbnail_audit_prompt(proj, thumb_path, active_title, active_hook)
            _, audit = call_agy(
                prompt,
                THUMBNAIL_AUDIT_SCHEMA,
                conversation_id="",
                timeout_sec=180,
            )
            audit["audited_at"] = datetime.now().isoformat(timespec="seconds")
            audit["audited_title"] = active_title
            audit["audited_file"] = Path(thumb_path).name

            producer_update(
                project_id,
                busy=0,
                thumbnail_audit_json=json.dumps(audit),
                status_message=f"Thumbnail audit ready — {audit.get('overall_score', '?')}/10 ({audit.get('verdict', '')})",
            )
        except Exception as e:
            cc_work.failed()
            log.exception("Thumbnail audit failed: %s", e)
            producer_update(
                project_id,
                busy=0,
                error_text=f"Thumbnail audit failed: {str(e)[:450]}",
                status_message="Thumbnail audit failed",
            )

    threading.Thread(target=cc_work.timed("Thumbnail check", _run, project_id), daemon=True).start()


# ---------- Self-Learning Voice & Runtime Calibration ----------


def _extract_roughcut_spoken_metrics(roughcut_job_id: str) -> Tuple[str, float]:
    """Return (spoken_transcript_text, final_kept_duration_seconds) from a roughcut_jobs row."""
    with with_db() as conn:
        job = row_to_dict(
            conn.execute("SELECT * FROM roughcut_jobs WHERE id = ?", (roughcut_job_id,)).fetchone()
        )
    if not job:
        raise ValueError("Linked Rough Cut job not found.")

    spoken_parts: List[str] = []
    duration_s = 0.0

    # Prefer kept timeline clips (reflects the actual edited recording)
    raw_tl = job.get("timeline_json") or ""
    if raw_tl:
        try:
            tl = json.loads(raw_tl)
            clips = tl.get("clips") if isinstance(tl, dict) else (tl if isinstance(tl, list) else [])
            for c in clips or []:
                if not isinstance(c, dict):
                    continue
                if c.get("keep", True) is False or c.get("deleted") is True:
                    continue
                st = float(c.get("start") or c.get("in") or 0.0)
                en = float(c.get("end") or c.get("out") or 0.0)
                if en > st:
                    duration_s += (en - st)
                txt = (c.get("text") or "").strip()
                if txt:
                    spoken_parts.append(txt)
        except Exception:
            pass

    # Fallback to SRT file if timeline clips didn't carry text
    srt_path = (job.get("srt_path") or "").strip()
    if not spoken_parts and srt_path and Path(srt_path).exists():
        lines = Path(srt_path).read_text(encoding="utf-8", errors="replace").splitlines()
        for ln in lines:
            s = ln.strip()
            if not s or s.isdigit() or "-->" in s:
                continue
            spoken_parts.append(s)

    # Fallback to analysis_json units
    raw_an = job.get("analysis_json") or ""
    if (not spoken_parts or duration_s <= 0) and raw_an:
        try:
            an = json.loads(raw_an)
            units = an.get("units") or an.get("segments") or []
            for u in units:
                if not isinstance(u, dict):
                    continue
                if u.get("status") in ("cut", "retake", "silence"):
                    continue
                txt = (u.get("text") or "").strip()
                if txt and not spoken_parts:
                    spoken_parts.append(txt)
                st = float(u.get("start") or 0.0)
                en = float(u.get("end") or 0.0)
                if en > st and duration_s <= 0:
                    duration_s += (en - st)
        except Exception:
            pass

    # Fallback duration from video_info_json
    if duration_s <= 0 and job.get("video_info_json"):
        try:
            vi = json.loads(job["video_info_json"])
            duration_s = float(vi.get("duration") or 0.0)
        except Exception:
            pass

    spoken_text = " ".join(spoken_parts).strip()
    if not spoken_text:
        raise ValueError("Rough Cut transcript is not ready yet. Finish Rough Cut transcription first.")
    return spoken_text, duration_s


def compute_recording_vs_script_metrics(script_text: str, spoken_text: str, duration_s: float) -> Dict[str, Any]:
    """Deterministic pacing & adherence comparison between approved script and real recording."""
    stats = compute_script_stats(script_text or "")
    clean_script = stats.get("spoken_text") or (script_text or "")
    script_words = len(re.findall(r"\b[\w']+\b", clean_script))
    spoken_words = len(re.findall(r"\b[\w']+\b", spoken_text or ""))

    runtime_min = round(duration_s / 60.0, 1) if duration_s > 0 else round(spoken_words / 145.0, 1)
    actual_wpm = int(round(spoken_words / (duration_s / 60.0))) if duration_s > 15 else 0

    norm_s = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", clean_script.lower())).strip()
    norm_r = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", (spoken_text or "").lower())).strip()
    # Cap length for fast SequenceMatcher comparison on long transcripts
    sim = SequenceMatcher(None, norm_s[:14000], norm_r[:14000]).ratio() if norm_s and norm_r else 0.0
    delta_pct = round(((spoken_words - script_words) / script_words) * 100.0, 1) if script_words > 0 else 0.0

    return {
        "script_words": script_words,
        "spoken_words": spoken_words,
        "actual_runtime_min": runtime_min,
        "actual_wpm": actual_wpm,
        "adherence_pct": round(sim * 100.0, 1),
        "word_delta_pct": delta_pct,
        "under_20m": runtime_min <= 20.0,
    }


def start_voice_calibration_worker(project_id: str) -> None:
    """Compare Tevis's actual Rough Cut transcript vs. the approved script and propose
    concrete voice/pacing updates for `brand_engine/Tevis_Voice_Style.md`."""
    def _run():
        proj = get_project(project_id)
        if not proj:
            return
        rc_id = (proj.get("roughcut_job_id") or "").strip()
        if not rc_id:
            producer_update(project_id, busy=0, error_text="Attach a Rough Cut recording first to calibrate voice.")
            return
        try:
            producer_update(
                project_id,
                busy=1,
                status_message="Comparing your actual recording vs. script to calibrate voice & WPM…",
                error_text="",
            )
            spoken_text, duration_s = _extract_roughcut_spoken_metrics(rc_id)
            script_text = proj.get("script_text") or ""
            metrics = compute_recording_vs_script_metrics(script_text, spoken_text, duration_s)

            voice_file = get_neon_dir() / "brand_engine" / "Tevis_Voice_Style.md"
            current_voice = voice_file.read_text(encoding="utf-8", errors="replace")[:3500] if voice_file.exists() else ""

            prompt = (
                "You are calibrating Tevis's personal scriptwriting style guide (`Tevis_Voice_Style.md`) "
                "using a real side-by-side diff of what was SCRIPTED vs. what Tevis ACTUALLY SPOKE on camera.\n\n"
                f"PACING METRICS:\n"
                f"- Scripted words: {metrics['script_words']} | Spoken words: {metrics['spoken_words']} ({metrics['word_delta_pct']:+}%)\n"
                f"- Actual runtime: {metrics['actual_runtime_min']} min | Actual WPM: {metrics['actual_wpm']} | Script adherence: {metrics['adherence_pct']}%\n\n"
                f"CURRENT VOICE GUIDE EXCERPT:\n\"\"\"\n{current_voice}\n\"\"\"\n\n"
                f"APPROVED SCRIPT (excerpt):\n\"\"\"\n{script_text[:6500]}\n\"\"\"\n\n"
                f"ACTUAL SPOKEN TRANSCRIPT (from Rough Cut):\n\"\"\"\n{spoken_text[:6500]}\n\"\"\"\n\n"
                "Analyze what Tevis naturally changed, cut, or improvised on camera:\n"
                "1. `summary`: 2 crisp sentences on pacing (<20m target) and delivery fit.\n"
                "2. `kept_strengths`: 2-3 specific phrasing habits/transitions Tevis delivered smoothly.\n"
                "3. `trimmed_patterns`: 2-3 script habits Tevis skipped, simplified, or softened on camera.\n"
                "4. `proposed_rules`: 3-4 ultra-specific, non-redundant bullet rules we can append to "
                "`Tevis_Voice_Style.md` so future scripts sound even more effortless and stay cleanly under 20 min.\n"
                "Return ONLY valid JSON matching the required schema."
            )
            _, cal = call_agy(
                prompt,
                VOICE_CALIBRATION_SCHEMA,
                conversation_id="",
                timeout_sec=180,
            )
            cal["metrics"] = metrics
            cal["calibrated_at"] = datetime.now().isoformat(timespec="seconds")
            cal["applied"] = False

            producer_update(
                project_id,
                busy=0,
                voice_calibration_json=json.dumps(cal),
                status_message=f"Voice calibrated — {metrics['actual_runtime_min']}m @ {metrics['actual_wpm']} WPM",
            )
        except Exception as e:
            cc_work.failed()
            log.exception("Voice calibration failed: %s", e)
            producer_update(
                project_id,
                busy=0,
                error_text=f"Voice calibration failed: {str(e)[:450]}",
                status_message="Voice calibration failed",
            )

    threading.Thread(target=cc_work.timed("Voice check", _run, project_id), daemon=True).start()


def apply_voice_calibration_rules(project_id: str, rules: List[str]) -> Dict[str, Any]:
    """Append approved calibration rules to `NeonProject/brand_engine/Tevis_Voice_Style.md`."""
    proj = get_project(project_id)
    if not proj:
        raise ValueError("Project not found")
    clean_rules = [str(r).strip().lstrip("-• ").strip() for r in (rules or []) if str(r).strip()]
    if not clean_rules:
        raise ValueError("No rules selected to save.")

    voice_file = get_neon_dir() / "brand_engine" / "Tevis_Voice_Style.md"
    voice_file.parent.mkdir(parents=True, exist_ok=True)
    existing = voice_file.read_text(encoding="utf-8") if voice_file.exists() else "# Tevis Voice & Style Guide\n"

    section_hdr = "## Learned From Recordings (Auto-Calibrated)"
    if section_hdr not in existing:
        existing = existing.rstrip() + f"\n\n---\n\n{section_hdr}\n"

    today = datetime.now().strftime("%Y-%m-%d")
    ticker = proj.get("ticker") or "VIDEO"
    cal = proj.get("voice_calibration") or {}
    m = cal.get("metrics") or {}
    meta = f" ({m.get('actual_runtime_min', '?')}m · {m.get('actual_wpm', '?')} WPM)" if m else ""

    added = 0
    lines_to_add: List[str] = []
    for r in clean_rules:
        if r.lower() not in existing.lower():
            lines_to_add.append(f"- **[{today} · {ticker}{meta}]** {r}")
            added += 1

    if lines_to_add:
        voice_file.write_text(existing.rstrip() + "\n" + "\n".join(lines_to_add) + "\n", encoding="utf-8")

    cal["applied"] = True
    cal["applied_at"] = datetime.now().isoformat(timespec="seconds")
    producer_update(
        project_id,
        voice_calibration_json=json.dumps(cal),
        status_message=f"Saved {added} voice rule{'s' if added != 1 else ''} to Tevis_Voice_Style.md",
    )
    return {"ok": True, "added": added, "voice_file": str(voice_file), "project": get_project(project_id)}


# ---------- Modular / Interchangeable Entry Workers (Research -> Angles/Script, Script -> PDF & Slides, Publish Only) ----------

KNOWN_TICKERS = (
    "SOFI", "BMNR", "NBIS", "MU", "ONDS", "RKLB", "NOW", "TTWO", "IREN",
    "NVDA", "MSFT", "AMZN", "GOOGL", "GOOG", "META", "TSLA", "PLTR", "HOOD",
    "AAPL", "AVGO", "CRWV", "CLSK", "COIN", "SPCX", "UBER", "APP", "VST",
    "RDDT", "AEHR", "BTC", "ETH", "SPY", "QQQ",
)


def infer_ticker_from_text(text: str, explicit: str = "") -> str:
    """Resolve ticker from explicit input, $TICKER mention, or known channel tickers."""
    exp = sanitize_slug(explicit or "", "").upper()
    if exp and exp not in ("NEW", "VIDEO"):
        return exp[:16]
    head = (text or "")[:1200]
    m = re.search(r"\$([A-Z]{2,5})\b", head)
    if m:
        return m.group(1).upper()
    up_head = head.upper()
    for tk in KNOWN_TICKERS:
        if re.search(rf"\b{tk}\b", up_head):
            return "GOOGL" if tk == "GOOG" else tk
    return "VIDEO"


def infer_title_from_script(script_text: str, fallback: str = "") -> str:
    for ln in (script_text or "").splitlines()[:15]:
        s = ln.strip()
        if s.startswith("# "):
            return s[2:].strip()
    for ln in (script_text or "").splitlines()[:8]:
        s = ln.strip()
        if s and not s.startswith("##") and len(s) <= 110:
            return s
    return (fallback or "Video").strip()


def ensure_project_folder(project_id: str, ticker: str = "", topic_slug: str = "") -> Path:
    """Guarantee a valid Production/YYYY-MM-DD_<SLUG> folder + standard subfolders for any project."""
    proj = get_project(project_id) or {}
    existing = (proj.get("folder_path") or "").strip()
    if existing and Path(existing).exists():
        folder = Path(existing)
    else:
        slug = sanitize_slug(topic_slug or ticker or proj.get("ticker") or "VIDEO", "VIDEO")
        today = datetime.now().strftime("%Y-%m-%d")
        folder = get_neon_dir() / "Production" / f"{today}_{slug}"
        if folder.exists() and (folder / "02_Script").exists():
            folder = get_neon_dir() / "Production" / f"{today}_{slug}_{project_id[:4]}"
    (folder / "02_Script").mkdir(parents=True, exist_ok=True)
    (folder / "04_Visual_Assets" / "PNGs").mkdir(parents=True, exist_ok=True)
    (folder / "04_Raw_Video").mkdir(parents=True, exist_ok=True)
    (folder / "05_Packaging").mkdir(parents=True, exist_ok=True)
    if not existing or str(folder) != existing:
        producer_update(project_id, folder_path=str(folder))
    return folder


def _build_research_to_angles_prompt(research_text: str, ticker_hint: str, runtime_tier: str) -> str:
    tier_desc = (
        "Rare Deep Dive (18–22 min, 2,200–2,500 words)"
        if runtime_tier == "deep"
        else "Standard Under-20-Min Video (12–18 min, 1,600–2,050 words — digestible, never bloated)"
    )
    tk_line = f"Primary Ticker Hint: {ticker_hint}\n" if ticker_hint and ticker_hint != "VIDEO" else ""
    return (
        "You are Tevis's Fundamentals of Investing Producer executing Domino 1 from USER-SUPPLIED RESEARCH.\n"
        f"{tk_line}"
        f"Target runtime preference: {tier_desc}.\n\n"
        "IMPORTANT — SKIP REDUNDANT WEB SEARCH:\n"
        "- Tevis has ALREADY gathered the primary research/notes/transcript below. Treat it as your authoritative factual foundation.\n"
        "- You may quickly check local `_Tickers/<TICKER>.md` and `Monthly_Scorecard_LATEST.md` for Prior Channel Continuity and Growth Tier, "
        "but do NOT burn minutes re-researching facts already present below.\n\n"
        "SUPPLIED RESEARCH / NOTES:\n"
        f"\"\"\"\n{research_text[:24000]}\n\"\"\"\n\n"
        "DELIVERABLES (JSON matching required schema):\n"
        "1. Identify primary ticker, topic_slug, growth_tier, research_cutoff, continuity_summary, structured fact_ledger distilled from the supplied research, and strongest counterargument.\n"
        "2. Craft 3 genuinely distinct Packaging-First video options (A, B, C) with declarative open-loop titles (2-3 punchy ALL-CAPS words max, avoid passive '?'), complementary 2-4 word thumbnail hooks (never repeating title words), natural 30-second spoken hooks in Tevis's voice, clear outlines, and viewer payoff.\n"
        "Return ONLY valid JSON matching the required schema."
    )


def _build_research_direct_script_prompt(research_text: str, ticker_hint: str, runtime_tier: str) -> str:
    word_band = (
        "2,200 to 2,500 words (18–22 min rare deep dive)"
        if runtime_tier == "deep"
        else "1,650 to 2,050 words (13–18 min standard under-20-min video; strict ceiling 2,150 words)"
    )
    return (
        "Execute Domino 2 DIRECTLY from Tevis's supplied research notes (skipping angle selection).\n"
        f"Primary Ticker: {ticker_hint}\n"
        f"Target length: {word_band}.\n\n"
        "SUPPLIED RESEARCH / NOTES (authoritative facts — do NOT invent figures outside this research):\n"
        f"\"\"\"\n{research_text[:24000]}\n\"\"\"\n\n"
        "MANDATORY VOICE & QUALITY RULES (aligned with `brand_engine/Tevis_Voice_Style.md`):\n"
        "1. Sound 100% like Tevis talking naturally to an educated friend—NOT an AI essay or news anchor.\n"
        "2. SLIDE CARRIES DATA, TEVIS CARRIES CONTEXT: Max 2-3 anchor numbers per spoken beat.\n"
        "3. Use natural spoken bridges ('So why are we back at these prices?', 'You might be asking yourself...', 'So if you think about that...').\n"
        "4. ZERO AI clichés and ZERO defensive lawyer crutches.\n"
        "5. Include ALL 4 signature beats: Opening hook ending with `Without further ado, let's get into the news.`, post-title subscribe beat, viewer comment prompt, and exact sign-off `For right now, thanks so much for watching, and I'll see you in the next one.`\n"
        "6. Format cleanly with `# <Title>`, `## <Section>` headings, plain spoken paragraphs, ZERO URLs/citations/stage directions inside narration. Put sources in `sources`.\n"
        "Return ONLY valid JSON matching the required schema."
    )


def start_from_research_worker(
    project_id: str,
    research_text: str,
    ticker_hint: str = "",
    runtime_tier: str = "tight",
    direct_to_script: bool = False,
) -> None:
    """Interchangeable Entry Mode 2: Start from pasted/imported research notes, ChatGPT deep dive, or transcript."""
    def _run():
        try:
            inferred_tk = infer_ticker_from_text(research_text, ticker_hint)
            folder = ensure_project_folder(project_id, ticker=inferred_tk, topic_slug=inferred_tk)
            (folder / "01_Research_Input.md").write_text(research_text.strip() + "\n", encoding="utf-8")

            if direct_to_script:
                producer_update(
                    project_id,
                    ticker=inferred_tk,
                    folder_path=str(folder),
                    busy=1,
                    status="scripting",
                    status_message="Writing voice-calibrated script directly from your research…",
                    error_text="",
                )
                prompt = _build_research_direct_script_prompt(research_text, inferred_tk, runtime_tier)
                _cascade_script_pdf_and_visuals(project_id, prompt, selected_angle_idx=None, auto_open_pdf=True)
                return

            producer_update(
                project_id,
                ticker=inferred_tk,
                folder_path=str(folder),
                busy=1,
                status="pitching",
                status_message="Distilling your research & continuity into 3 Packaging-First angles…",
                error_text="",
            )
            cid, data = call_agy(
                _build_research_to_angles_prompt(research_text, inferred_tk, runtime_tier),
                PITCH_SCHEMA,
                timeout_sec=300,
            )
            ticker = sanitize_slug(data.get("ticker") or inferred_tk, inferred_tk).upper()[:16]
            continuity = {
                "growth_tier": data.get("growth_tier", ""),
                "research_cutoff": data.get("research_cutoff", ""),
                "continuity_summary": data.get("continuity_summary", []),
                "fact_ledger": data.get("fact_ledger", []),
                "counterargument": data.get("counterargument", ""),
                "recommendation": data.get("recommendation", ""),
                "recommended_idx": int(data.get("recommended_idx", 0) or 0),
            }
            options = data.get("options") or []
            rec_idx = continuity["recommended_idx"]
            default_title = (
                options[rec_idx]["title"]
                if 0 <= rec_idx < len(options)
                else (options[0]["title"] if options else ticker)
            )
            producer_update(
                project_id,
                busy=0,
                status="angles_ready",
                ticker=ticker,
                title=default_title,
                agy_conversation_id=cid,
                continuity_json=json.dumps(continuity),
                angles_json=json.dumps(options),
                status_message="3 angles built from your research — lock hook to auto-build script, PDF & slides",
            )
        except Exception as e:
            cc_work.failed()
            log.exception("Producer research entry failed: %s", e)
            producer_update(
                project_id,
                busy=0,
                status="error",
                error_text=str(e)[:600],
                status_message="Research import failed",
            )

    threading.Thread(target=cc_work.timed("Video angles", _run, project_id), daemon=True).start()


def start_from_script_worker(
    project_id: str,
    script_text: str,
    ticker_hint: str = "",
    title_hint: str = "",
    build_pdf: bool = True,
    build_slides: bool = True,
    polish_voice: bool = False,
) -> None:
    """Interchangeable Entry Mode 3: Start directly from a finished/draft script -> Screen-2 PDF & 1080p Slides."""
    def _run():
        try:
            tk = infer_ticker_from_text(script_text, ticker_hint)
            title = (title_hint or "").strip() or infer_title_from_script(script_text, fallback=tk)
            folder = ensure_project_folder(project_id, ticker=tk, topic_slug=tk)

            if polish_voice:
                producer_update(
                    project_id,
                    ticker=tk,
                    title=title,
                    folder_path=str(folder),
                    busy=1,
                    status="scripting",
                    status_message="Polishing your script in Tevis's voice before building PDF & slides…",
                    error_text="",
                )
                prompt = (
                    "Lightly polish the supplied recording script in Tevis's conversational voice (`brand_engine/Tevis_Voice_Style.md`).\n"
                    "Keep EVERY fact, number, ticker, and structural beat intact — only tighten essay-like phrasing, strip AI clichés, "
                    "and ensure clean spoken flow with zero citations or stage directions.\n\n"
                    f"SUPPLIED SCRIPT:\n\"\"\"\n{script_text}\n\"\"\"\n\n"
                    "Return ONLY valid JSON matching the required schema."
                )
                _cascade_script_pdf_and_visuals(project_id, prompt, selected_angle_idx=None, auto_open_pdf=build_pdf)
                return

            slug = sanitize_slug(tk, "VIDEO")
            script_txt = folder / "02_Script" / f"{slug}_Recording_Script_APPROVED.txt"
            script_txt.write_text(script_text.strip() + "\n", encoding="utf-8")

            stats = compute_script_stats(script_text)
            spoken_text = stats.pop("spoken_text", "")

            producer_update(
                project_id,
                ticker=tk,
                title=title,
                folder_path=str(folder),
                script_text=script_text.strip(),
                script_stats_json=json.dumps(stats),
                script_path=str(script_txt),
                busy=1 if (build_pdf or build_slides) else 0,
                status="visuals_building" if build_slides else "ready_to_record",
                visuals_status="building" if build_slides else "pending",
                status_message="Building & opening Screen-2 Recording PDF…" if build_pdf else "Script saved!",
                error_text="",
            )

            pdf_path_str = ""
            if build_pdf:
                proj_now = get_project(project_id) or {}
                pdf_path = build_recording_pdf(
                    script_txt,
                    folder,
                    dark_mode=bool(proj_now.get("pdf_dark")),
                    auto_open=True,
                )
                pdf_path_str = str(pdf_path)
                producer_update(
                    project_id,
                    pdf_path=pdf_path_str,
                    status_message=(
                        "Screen-2 PDF open! Building Phase 3 Visual_Map.json & 1080p slides…"
                        if build_slides
                        else "Script saved & Screen-2 Recording PDF ready!"
                    ),
                )

            if not build_slides:
                producer_update(
                    project_id,
                    busy=0,
                    status="ready_to_record",
                    status_message="Script & Screen-2 PDF ready! Click Rebuild Slides whenever you want visuals.",
                )
                return

            _, vmap = call_agy(
                _build_visual_map_prompt(script_text, tk),
                VISUAL_MAP_SCHEMA,
                conversation_id="",
                timeout_sec=300,
            )
            vmap = repair_visual_map_cues(vmap, spoken_text)
            vmap_path = folder / "Visual_Map.json"
            vmap_path.write_text(json.dumps(vmap, indent=2), encoding="utf-8")

            producer_update(
                project_id,
                visual_map_path=str(vmap_path),
                status_message="Validating cues & rendering 1920×1080 branded PNG slides…",
            )
            vis_summary = render_visual_map_slides(script_txt, vmap_path, folder)
            producer_update(
                project_id,
                busy=0,
                status="ready_to_record",
                visuals_status="ready",
                visuals_summary_json=json.dumps(vis_summary),
                status_message=(
                    f"Ready to record! {vis_summary['rendered_count']} slides rendered · "
                    f"{len(vis_summary['external_slots'])} Fiscal AI / screenshot slots queued"
                ),
            )
        except Exception as e:
            cc_work.failed()
            log.exception("Producer script-to-slides entry failed: %s", e)
            cur = get_project(project_id) or {}
            has_script = bool(cur.get("script_text"))
            producer_update(
                project_id,
                busy=0,
                status="ready_to_record" if has_script else "error",
                visuals_status="error",
                error_text=str(e)[:600],
                status_message="Script saved — slide build failed (click Retry Slides)" if has_script else "Script import failed",
            )

    threading.Thread(target=cc_work.timed("Script slides", _run, project_id), daemon=True).start()


def init_publish_only_project(
    project_id: str,
    ticker_hint: str = "",
    title_hint: str = "",
    notes_text: str = "",
    auto_generate: bool = True,
) -> Dict[str, Any]:
    """Interchangeable Entry Mode 4: Jump straight to Step 4 Publish Kit + Thumbnail Lab."""
    tk = infer_ticker_from_text(f"{title_hint}\n{notes_text}", ticker_hint)
    title = (title_hint or "").strip() or infer_title_from_script(notes_text, fallback=tk)
    folder = ensure_project_folder(project_id, ticker=tk, topic_slug=tk)
    if notes_text.strip():
        (folder / "05_Packaging" / "Source_Notes.txt").write_text(notes_text.strip() + "\n", encoding="utf-8")

    producer_update(
        project_id,
        ticker=tk,
        title=title,
        folder_path=str(folder),
        script_text=notes_text.strip(),
        status="packaging",
        busy=0,
        status_message="Publish Kit & Thumbnail Lab ready",
        error_text="",
    )
    if auto_generate and (notes_text.strip() or title_hint.strip()):
        start_publish_kit_worker(project_id)
    return get_project(project_id) or {}
