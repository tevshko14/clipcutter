"""ClipCutter Shorts Visual QA (9-Frame Contact Sheet + Defect Audit) & Reference Short Blueprint Analyzer.

1. Visual QA (`run_short_visual_qa`):
   - Builds a fast (~0.3s) 3x3 timestamped 9-frame contact sheet PNG from any rendered 9:16 Short MP4.
   - Runs instant deterministic checks (audio presence/silence/parity, blank/dimmed frame luminance,
     intro banner/TBH overlap with Beat #1, caption safe zone, broken $/number caption splits).
   - Optionally runs 1 fast multimodal Gemini Vision call on the single 3x3 contact sheet PNG to catch
     overlapping graphics, clipped text, matting halos, or readability defects before Tevis even hits Play.

2. Reference Short Blueprint Analyzer (`analyze_reference_short`, inspired by `rea-video`):
   - Accepts a YouTube Shorts / Instagram Reels / TikTok URL (via local `yt-dlp`) OR a local MP4/MOV file.
   - Extracts exact shot-cut cadence via FFmpeg scene detection, builds a 9-frame contact sheet,
     measures spoken WPM + opening 0-5s hook via local Whisper, and synthesizes a reusable Blueprint
     stored in SQLite (`short_reference_blueprints`).
   - Activating any saved Reference Blueprint feeds its exact hook timing, beat cadence, layout hint,
     and retention directives directly into `cc_shorts_director.py`!
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

import cc_factlock as factlock
import cc_loudness as loudness
from cc_config import APP_DIR, load_config
from cc_db import row_to_dict, rows_to_list, with_db
from cc_log import log

REFS_CACHE_DIR = APP_DIR / "shorts_cache" / "references"


# ---------- Shared Media & Contact-Sheet Utilities ----------

def _probe_short_media(video_path: Path) -> Dict[str, Any]:
    """Probe duration, dimensions, video/audio streams & exact stream durations via ffprobe."""
    out: Dict[str, Any] = {
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "fps": 30.0,
        "has_video": False,
        "has_audio": False,
        "video_duration": 0.0,
        "audio_duration": 0.0,
    }
    if not video_path.is_file():
        return out
    try:
        res = subprocess.run(
            [
                "ffprobe", "-v", "quiet", "-print_format", "json",
                "-show_format", "-show_streams", str(video_path),
            ],
            capture_output=True, text=True, timeout=12,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return out
        data = json.loads(res.stdout)
        fmt_dur = float((data.get("format") or {}).get("duration") or 0.0)
        out["duration"] = fmt_dur
        for s in (data.get("streams") or []):
            ctype = str(s.get("codec_type") or "")
            if ctype == "video" and not out["has_video"]:
                out["has_video"] = True
                out["width"] = int(s.get("width") or 0)
                out["height"] = int(s.get("height") or 0)
                out["video_duration"] = float(s.get("duration") or fmt_dur or 0.0)
                rfps = str(s.get("r_frame_rate") or "30/1")
                if "/" in rfps:
                    a, b = rfps.split("/", 1)
                    try:
                        out["fps"] = float(a) / max(1.0, float(b))
                    except Exception:
                        pass
            elif ctype == "audio" and not out["has_audio"]:
                out["has_audio"] = True
                out["audio_duration"] = float(s.get("duration") or fmt_dur or 0.0)
        if out["duration"] <= 0.0:
            out["duration"] = max(out["video_duration"], out["audio_duration"])
    except Exception as e:
        log.debug("ffprobe failed on %s: %s", video_path, e)
    return out


def _check_audio_mean_volume_db(video_path: Path) -> Optional[float]:
    """Quick FFmpeg volumedetect on first 20s to catch completely silent renders."""
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-t", "20", "-i", str(video_path),
                "-af", "volumedetect", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=12,
        )
        m = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", res.stderr or "")
        if m:
            return float(m.group(1))
    except Exception:
        pass
    return None


def compute_contact_sheet_timestamps(duration_sec: float, count: int = 9) -> List[float]:
    """Pick 9 strategic timestamps emphasizing the critical 0-4s intro/handoff plus evenly spaced body/ending."""
    dur = max(0.5, float(duration_sec or 0.0))
    if count <= 1:
        return [round(dur * 0.5, 2)]
    safe_end = max(0.15, dur - 0.35)
    if dur <= 6.0:
        step = (safe_end - 0.15) / float(max(1, count - 1))
        return [round(0.15 + i * step, 2) for i in range(count)]

    # First 3 frames inspect: (0) Hook/Banner entrance, (1) Mid-Hook, (2) Right after Hook Banner handoff (~3.7s)
    t0 = min(0.45, safe_end * 0.08)
    t1 = min(1.9, safe_end * 0.22)
    t2 = min(3.75, safe_end * 0.36)
    body_count = count - 3
    body_start = min(safe_end - 0.5, t2 + max(1.2, (safe_end - t2) / float(body_count + 1)))
    if body_count <= 1 or body_start >= safe_end:
        body_ts = [round(safe_end, 2)]
    else:
        step = (safe_end - body_start) / float(body_count - 1)
        body_ts = [round(body_start + i * step, 2) for i in range(body_count)]

    ts = [round(t0, 2), round(t1, 2), round(t2, 2)] + body_ts
    # Enforce strictly increasing timestamps within [0.05, safe_end]
    cleaned: List[float] = []
    for t in ts[:count]:
        val = max(0.05, min(safe_end, float(t)))
        if cleaned and val <= cleaned[-1] + 0.05:
            val = min(safe_end, round(cleaned[-1] + 0.1, 2))
        cleaned.append(round(val, 2))
    return cleaned


def _fmt_ts_badge(sec: float) -> str:
    s = max(0.0, float(sec))
    mins = int(s // 60)
    rem = s - mins * 60
    return f"{mins}:{rem:04.1f}"


def generate_9frame_contact_sheet(
    video_path: str | Path,
    out_png: str | Path,
    *,
    duration_sec: float = 0.0,
    tile_w: int = 320,
) -> Dict[str, Any]:
    """Extract 9 strategic frames in parallel & composite a crisp 3x3 timestamped contact sheet PNG (~0.3s)."""
    from PIL import Image, ImageDraw, ImageStat

    vid_p = Path(video_path)
    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if not vid_p.is_file():
        raise FileNotFoundError(f"Video not found: {vid_p}")

    probe = _probe_short_media(vid_p)
    dur = float(duration_sec or probe.get("duration") or 0.0)
    if dur <= 0.1:
        dur = 5.0
    timestamps = compute_contact_sheet_timestamps(dur, count=9)

    tmp_dir = Path(tempfile.mkdtemp(prefix="cc_csheet_"))
    try:
        def _grab(idx_ts: Tuple[int, float]) -> Tuple[int, float, Optional[Path]]:
            idx, ts = idx_ts
            fp = tmp_dir / f"f_{idx:02d}.png"
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.3f}", "-i", str(vid_p),
                "-frames:v", "1",
                "-vf", f"scale={int(tile_w)}:-2",
                str(fp),
            ]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            return idx, ts, (fp if r.returncode == 0 and fp.is_file() else None)

        with ThreadPoolExecutor(max_workers=4) as pool:
            grabs = list(pool.map(_grab, list(enumerate(timestamps))))
        grabs.sort(key=lambda x: x[0])

        valid_imgs: List[Tuple[int, float, Optional[Image.Image]]] = []
        ref_w, ref_h = int(tile_w), int(round(tile_w * 16 / 9))
        for idx, ts, fp in grabs:
            if fp and fp.is_file():
                try:
                    im = Image.open(fp).convert("RGB")
                    ref_w, ref_h = im.size
                    valid_imgs.append((idx, ts, im))
                    continue
                except Exception:
                    pass
            valid_imgs.append((idx, ts, None))

        gap = 10
        pad = 14
        cols, rows = 3, 3
        sheet_w = pad * 2 + cols * ref_w + (cols - 1) * gap
        sheet_h = pad * 2 + rows * ref_h + (rows - 1) * gap
        sheet = Image.new("RGB", (sheet_w, sheet_h), (5, 11, 32))
        draw = ImageDraw.Draw(sheet)

        frame_stats: List[Dict[str, Any]] = []
        for idx, ts, im in valid_imgs:
            r_i = idx // cols
            c_i = idx % cols
            x0 = pad + c_i * (ref_w + gap)
            y0 = pad + r_i * (ref_h + gap)
            if im is None:
                im = Image.new("RGB", (ref_w, ref_h), (12, 16, 36))
                mean_luma, std_luma = 0.0, 0.0
                top_luma = 0.0
            else:
                if im.size != (ref_w, ref_h):
                    im = im.resize((ref_w, ref_h), Image.Resampling.LANCZOS)
                gray = im.convert("L")
                st = ImageStat.Stat(gray)
                mean_luma = round(float(st.mean[0]), 1)
                std_luma = round(float(st.stddev[0]), 1)
                top_crop = gray.crop((0, 0, ref_w, max(1, int(ref_h * 0.45))))
                top_luma = round(float(ImageStat.Stat(top_crop).mean[0]), 1)

            sheet.paste(im, (x0, y0))
            # Crisp border + timestamp pill in top-left of each tile
            draw.rectangle([x0, y0, x0 + ref_w - 1, y0 + ref_h - 1], outline=(56, 72, 118), width=1)
            badge = f"#{idx + 1} · {_fmt_ts_badge(ts)}"
            bx1 = x0 + 8
            by1 = y0 + 8
            bw = max(86, len(badge) * 7 + 14)
            draw.rounded_rectangle([bx1, by1, bx1 + bw, by1 + 22], radius=5, fill=(5, 11, 47), outline=(227, 173, 91), width=1)
            draw.text((bx1 + 7, by1 + 5), badge, fill=(243, 204, 126))
            frame_stats.append({
                "index": idx + 1,
                "timestamp": ts,
                "mean_luma": mean_luma,
                "std_luma": std_luma,
                "top_luma": top_luma,
            })

        sheet.save(out_p, format="PNG", optimize=True)
        return {
            "ok": True,
            "contact_sheet_path": str(out_p),
            "timestamps": timestamps,
            "frame_stats": frame_stats,
            "probe": probe,
            "sheet_size": [sheet_w, sheet_h],
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _call_gemini_vision_json(image_path: Path, prompt: str, *, timeout: int = 35) -> Tuple[Optional[Dict[str, Any]], str]:
    """Send a single PNG contact sheet + structured prompt to Gemini Flash Vision. Returns (json_dict, model_name)."""
    cfg = load_config()
    api_key = (
        (cfg.get("title_lab_gemini_api_key") or "").strip()
        or (cfg.get("gemini_api_key") or "").strip()
        or (os.environ.get("GEMINI_API_KEY") or "").strip()
    )
    if not api_key or not image_path.is_file():
        return None, ""

    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    pref_model = (cfg.get("title_lab_gemini_model") or "gemini-2.5-flash").strip()
    candidates = []
    for m in (pref_model, "gemini-2.5-flash", "gemini-2.0-flash"):
        if m and m not in candidates and "lite" not in m.lower():
            candidates.append(m)

    payload = json.dumps({
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inlineData": {"mimeType": "image/png", "data": b64}},
            ]
        }],
        "generationConfig": {
            "temperature": 0.15,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")

    for model in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
            raw_txt = "".join(str(p.get("text") or "") for p in parts).strip()
            if not raw_txt:
                continue
            raw_txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_txt).strip()
            parsed = json.loads(raw_txt)
            if isinstance(parsed, dict):
                return parsed, model
        except Exception as e:
            log.debug("Gemini Vision QA (%s) skipped: %s", model, str(e)[:160])
            continue
    return None, ""


# ---------- 1. Automated Shorts Visual QA ("Watch Its Own Work") ----------

def _audit_short_spec_deterministically(
    spec: Optional[Dict[str, Any]],
    probe: Dict[str, Any],
    frame_stats: List[Dict[str, Any]],
    mean_vol_db: Optional[float],
    held: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Run zero-latency deterministic checks covering every real Shorts failure mode."""
    issues: List[Dict[str, Any]] = []
    sp = spec if isinstance(spec, dict) else {}

    # 1. Audio presence, duration parity & non-silence check
    if not probe.get("has_audio"):
        issues.append({
            "timestamp": "0:00.0",
            "severity": "fail",
            "category": "audio",
            "description": "Rendered Short has NO audio track.",
            "fix": "Re-render Short and verify source audio stream.",
        })
    else:
        vid_d = float(probe.get("video_duration") or probe.get("duration") or 0.0)
        aud_d = float(probe.get("audio_duration") or 0.0)
        if vid_d > 2.0 and aud_d > 0.1 and abs(vid_d - aud_d) > 2.0:
            issues.append({
                "timestamp": _fmt_ts_badge(min(vid_d, aud_d)),
                "severity": "warn",
                "category": "audio",
                "description": f"Audio length ({aud_d:.1f}s) differs from video length ({vid_d:.1f}s).",
                "fix": "Check segment trim bounds and re-render.",
            })
        if mean_vol_db is not None and mean_vol_db < -68.0:
            issues.append({
                "timestamp": "0:00.0",
                "severity": "fail",
                "category": "audio",
                "description": f"Audio track appears completely silent ({mean_vol_db:.1f} dB mean).",
                "fix": "Verify source clip audio track and re-render.",
            })

    # 2. Resolution check (must be 1080x1920 vertical 9:16)
    w, h = int(probe.get("width") or 0), int(probe.get("height") or 0)
    if w > 0 and h > 0 and (w != 1080 or h != 1920):
        issues.append({
            "timestamp": "0:00.0",
            "severity": "warn",
            "category": "format",
            "description": f"Unexpected Short dimensions {w}x{h} (expected 1080x1920).",
            "fix": "Re-render with standard 9:16 preset.",
        })

    # 3. Blank / dimmed / faded-out frame luminance check across the 9 sampled frames
    for fs in frame_stats:
        ml = float(fs.get("mean_luma") or 0.0)
        sl = float(fs.get("std_luma") or 0.0)
        ts_str = _fmt_ts_badge(float(fs.get("timestamp") or 0.0))
        if ml < 7.0 and sl < 6.0:
            issues.append({
                "timestamp": ts_str,
                "severity": "fail",
                "category": "blank_frame",
                "description": f"Frame #{fs['index']} at {ts_str} appears black/blank (luma {ml}).",
                "fix": "Check beat transition or template render at this timestamp.",
            })
        elif ml < 16.0 and sl < 12.0:
            issues.append({
                "timestamp": ts_str,
                "severity": "warn",
                "category": "faded_or_dim",
                "description": f"Frame #{fs['index']} at {ts_str} looks unusually dark/dimmed (luma {ml}, contrast {sl}).",
                "fix": "Re-render to clear any stale faded graphic cache.",
            })

    # 4. Intro Banner / TBH vs Beat #1 overlap check on saved spec
    tbh = sp.get("text_behind_head") if isinstance(sp.get("text_behind_head"), dict) else {}
    ban = sp.get("banner") if isinstance(sp.get("banner"), dict) else {}
    tbh_on = bool(tbh.get("enabled")) and bool(str(tbh.get("text") or "").strip())
    ban_on = (not tbh_on) and bool(ban.get("headline") or ban.get("kicker") or ban.get("ticker"))
    hold = float(tbh.get("duration_sec") or 2.5) if tbh_on else (min(3.6, float(ban.get("exitSec") or 3.4)) if ban_on else 0.0)
    beats = sp.get("beats") if isinstance(sp.get("beats"), list) else []
    if hold > 0.5 and beats and held is None:  # videos made since then move the first graphic past the opening title
        first_s = min(float(b.get("start") or 0.0) for b in beats if isinstance(b, dict))
        if first_s < hold - 0.15:
            issues.append({
                "timestamp": _fmt_ts_badge(first_s),
                "severity": "warn",
                "category": "overlap",
                "description": f"Spec Beat #1 starts at {first_s:.1f}s while opening banner/hook runs until {hold:.1f}s (auto-shifted on re-render).",
                "fix": "Click Re-Render 9:16 MP4 to apply clean non-overlapping intro timing.",
            })

    # A graphic the fact check rejects, and that this render did not hold back, is in the video.
    left_out = {str(h.get("id")) for h in (held or [])}
    for h in held or []:
        if h.get("no_prices"):
            issues.append({
                "timestamp": _fmt_ts_badge(float(h.get("start") or 0.0)),
                "severity": "warn",
                "category": "missing_prices",
                "description": f"{h.get('reason')}, so you're on camera there instead of the chart.",
                "fix": "Correct the chart's ticker or remove it, then re-render.",
            })
    for i, b in enumerate(factlock.lock_short_spec(sp)["beats"]):
        if not (isinstance(b, dict) and factlock.is_held(b)) or str(b.get("id") or f"b{i + 1}") in left_out:
            continue
        claim = next(c for c in b["fact"]["claims"] if c["verdict"] in factlock.HELD)
        issues.append({
            "timestamp": _fmt_ts_badge(float(b.get("start") or 0.0)),
            "severity": "fail",
            "category": "unverified_fact",
            "description": f"Shows \"{claim['shown'][:80]}\". {claim['reason']}.",
            "fix": "Mark it correct, edit it or remove it, then re-render.",
        })

    # 5. Caption safe-zone check
    cap_y = sp.get("caption_y")
    if cap_y is not None:
        cy = int(cap_y)
        if cy < 220 or cy > 1580:
            issues.append({
                "timestamp": "0:00.0",
                "severity": "warn",
                "category": "safe_zone",
                "description": f"Caption Y={cy}px is close to YT Shorts / IG / TikTok UI chrome zone.",
                "fix": "Keep caption_y between 220px and 1580px.",
            })

    # 6. Split currency/number token check in captions
    words = sp.get("words") if isinstance(sp.get("words"), list) else []
    for i in range(len(words) - 1):
        w1 = str((words[i] or {}).get("word") or "").strip()
        w2 = str((words[i + 1] or {}).get("word") or "").strip()
        if w1 in ("$", "$1.", "$2.", "$3.") or (w1.endswith(".") and re.match(r"^\$?\d+\.$", w1) and re.match(r"^\d+", w2)):
            issues.append({
                "timestamp": _fmt_ts_badge(float((words[i] or {}).get("start") or 0.0)),
                "severity": "warn",
                "category": "caption_break",
                "description": f"Split currency/decimal token detected in captions: '{w1}' + '{w2}'.",
                "fix": "Run Glossary / Caption fix or edit caption text cleanly.",
            })
            break

    return issues


def run_short_visual_qa(
    video_path: str | Path,
    *,
    spec: Optional[Dict[str, Any]] = None,
    work_dir: Optional[str | Path] = None,
    use_vision: bool = True,
    held: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Generate 9-frame contact sheet & run deterministic + optional Gemini Vision QA on a rendered Short."""
    vid_p = Path(video_path)
    if not vid_p.is_file():
        raise FileNotFoundError(f"Rendered Short MP4 not found: {vid_p}")

    out_dir = Path(work_dir) if work_dir else vid_p.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet_png = out_dir / "visual_qa_sheet.png"

    cs = generate_9frame_contact_sheet(vid_p, sheet_png, tile_w=320)
    probe = cs["probe"]
    mean_vol_db = _check_audio_mean_volume_db(vid_p) if probe.get("has_audio") else None
    issues = _audit_short_spec_deterministically(spec, probe, cs["frame_stats"], mean_vol_db, held)
    sound = loudness.check(vid_p) if probe.get("has_audio") else {}
    if sound.get("note"):
        issues.append({"timestamp": "", "severity": "warn", "category": "sound", "description": sound["note"], "fix": "Make this Short again."})

    vision_used = False
    vision_model = ""
    vision_summary = ""
    if use_vision and sheet_png.is_file():
        v_prompt = (
            "You are a ruthless Broadcast Visual QA Director inspecting a 3x3 9-frame contact sheet "
            "from a 9:16 vertical finance Short (Fundamentals of Investing, host Tevis).\n"
            "Inspect EVERY ONE of the 9 numbered tiles (#1..#9) strictly for REAL visible defects:\n"
            "1. overlap: Top hook banner or text card colliding on top of another motion graphic, number, or the host's face.\n"
            "2. faded_or_dim: A graphic tile that looks dimmed, washed out, or mid-dissolve/fading away.\n"
            "3. safe_zone_clip: Text, numbers, or charts clipped off left/right edges or colliding with bottom/right TikTok/IG UI.\n"
            "4. caption_break: Broken currency/number wraps across caption lines (like '$1.' on one line and '53' on the next) or unreadable captions.\n"
            "5. cheap_artifact: Cheap yellow/gold top border strip, broken green-screen cutout halo, or garbled text.\n\n"
            "ONLY report genuine defects you clearly see in the image (do NOT invent nitpicks!).\n"
            "Return ONLY valid JSON:\n"
            '{"summary":"1 crisp sentence verdict","issues":[{"tile":1,"timestamp":"0:00.4","severity":"fail|warn","category":"overlap|faded_or_dim|safe_zone_clip|caption_break|cheap_artifact","description":"what is wrong","fix":"concrete fix"}]}'
        )
        v_data, v_model = _call_gemini_vision_json(sheet_png, v_prompt)
        if isinstance(v_data, dict):
            vision_used = True
            vision_model = v_model
            vision_summary = str(v_data.get("summary") or "").strip()
            existing_keys = {(it["category"], it["timestamp"]) for it in issues}
            for raw_it in (v_data.get("issues") or [])[:8]:
                if not isinstance(raw_it, dict):
                    continue
                desc = str(raw_it.get("description") or "").strip()
                if not desc:
                    continue
                cat = str(raw_it.get("category") or "visual").strip().lower()
                sev = "fail" if str(raw_it.get("severity") or "").lower() in ("fail", "error", "high") else "warn"
                ts = str(raw_it.get("timestamp") or "").strip()
                if not ts and isinstance(raw_it.get("tile"), int):
                    t_idx = max(0, min(len(cs["timestamps"]) - 1, raw_it["tile"] - 1))
                    ts = _fmt_ts_badge(cs["timestamps"][t_idx])
                key = (cat, ts)
                if key in existing_keys:
                    continue
                existing_keys.add(key)
                issues.append({
                    "timestamp": ts or "0:00.0",
                    "severity": sev,
                    "category": cat,
                    "description": desc,
                    "fix": str(raw_it.get("fix") or "Review frame and re-render.").strip(),
                    "source": "vision",
                })

    fail_cnt = sum(1 for it in issues if it.get("severity") == "fail")
    warn_cnt = sum(1 for it in issues if it.get("severity") != "fail")
    score = max(10, min(100, 100 - fail_cnt * 24 - warn_cnt * 9))
    status = "fail" if fail_cnt > 0 else ("warn" if warn_cnt > 0 else "pass")
    if not vision_summary:
        if status == "pass":
            vision_summary = f"All 9 frames crisp, audio verified, zero visual defects ({score}/100)."
        else:
            vision_summary = f"Flagged {len(issues)} issue(s) across 9 sampled frames ({fail_cnt} critical, {warn_cnt} warning)."

    return {
        "ok": True,
        "status": status,
        "score": score,
        "summary": vision_summary,
        "issues": issues,
        "timestamps": cs["timestamps"],
        "frame_stats": cs["frame_stats"],
        "contact_sheet_path": str(sheet_png),
        "vision_used": vision_used,
        "vision_model": vision_model,
        "audio_ok": bool(probe.get("has_audio")) and (mean_vol_db is None or mean_vol_db >= -68.0),
        "mean_volume_db": mean_vol_db,
        "sound": sound,
        "duration_sec": round(float(probe.get("duration") or 0.0), 2),
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# ---------- 2. Reference Short Blueprint Analyzer (`rea-video`-style Viral Swipe File) ----------

def _detect_scene_cuts(video_path: Path, threshold: float = 0.28) -> List[float]:
    """Detect visual shot/cut timestamps via FFmpeg scene change filter."""
    cuts: List[float] = []
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-i", str(video_path),
                "-vf", f"select='gt(scene,{threshold:.2f})',showinfo",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=45,
        )
        for m in re.finditer(r"pts_time:(\d+(?:\.\d+)?)", res.stderr or ""):
            t = round(float(m.group(1)), 2)
            if t > 0.25 and (not cuts or t - cuts[-1] >= 0.35):
                cuts.append(t)
    except Exception as e:
        log.debug("Scene cut detection skipped for %s: %s", video_path, e)
    return cuts


def _download_reference_url(url: str, out_dir: Path) -> Tuple[Path, str]:
    """Download a reference Short/Reel/TikTok locally via yt-dlp."""
    out_dir.mkdir(parents=True, exist_ok=True)
    yt_bin = shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"
    if not Path(yt_bin).exists() and not shutil.which("yt-dlp"):
        raise RuntimeError("yt-dlp is not installed (run `brew install yt-dlp` to analyze URLs, or pick a local MP4 file).")

    title_str = ""
    try:
        t_res = subprocess.run(
            [yt_bin, "--no-playlist", "--get-title", "--", url],
            capture_output=True, text=True, timeout=20,
        )
        if t_res.returncode == 0 and t_res.stdout.strip():
            title_str = t_res.stdout.strip().splitlines()[0][:90]
    except Exception:
        pass

    out_tpl = str(out_dir / "ref_video.%(ext)s")
    cmd = [
        yt_bin, "--no-playlist",
        "-f", "bv*[height<=1920][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format", "mp4",
        "-o", out_tpl,
        "--", url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"yt-dlp download failed: {(res.stderr or res.stdout or '')[:240]}")
    mp4s = sorted(out_dir.glob("ref_video.*"))
    if not mp4s:
        raise RuntimeError("yt-dlp finished but no video file was produced.")
    return mp4s[0], title_str


def _extract_reference_transcript(video_path: Path, work_dir: Path) -> Tuple[str, str, int]:
    """Extract spoken transcript & opening 0-5s hook using ClipCutter's local Whisper/WhisperX engine if available."""
    try:
        import cc_short_video as sv

        words, _backend = sv.align_short_transcript(video_path, work_dir)
        if not words:
            return "", "", 0
        full_txt = " ".join(str(w.get("word") or "").strip() for w in words if str(w.get("word") or "").strip()).strip()
        hook_words = [str(w.get("word") or "").strip() for w in words if float(w.get("start") or 0.0) <= 5.2]
        hook_txt = " ".join(w for w in hook_words if w).strip()
        return full_txt, hook_txt, len(words)
    except Exception as e:
        log.debug("Reference transcript extraction skipped: %s", e)
        return "", "", 0


def analyze_reference_short(
    *,
    url: str = "",
    video_path: str = "",
    title: str = "",
    use_llm: bool = True,
    transcribe: bool = True,
) -> Dict[str, Any]:
    """Reverse-engineer a viral reference Short into a reusable pacing/visual Blueprint & save to SQLite."""
    ref_id = uuid.uuid4().hex[:10]
    ref_dir = REFS_CACHE_DIR / ref_id
    ref_dir.mkdir(parents=True, exist_ok=True)

    src_url = str(url or "").strip()
    src_path_in = str(video_path or "").strip()
    fetched_title = ""

    if src_url:
        local_vid, fetched_title = _download_reference_url(src_url, ref_dir)
    elif src_path_in:
        p = Path(src_path_in).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"Reference video not found: {p}")
        local_vid = p
        fetched_title = p.stem.replace("_", " ").replace("-", " ").strip()
    else:
        raise ValueError("Provide a reference video URL (YouTube Shorts / IG / TikTok) or local video file path.")

    probe = _probe_short_media(local_vid)
    dur = max(1.0, float(probe.get("duration") or 0.0))
    cuts = _detect_scene_cuts(local_vid, threshold=0.28)
    cut_count = len(cuts)
    cuts_first_5s = sum(1 for t in cuts if t <= 5.0)
    avg_shot_sec = round(dur / float(max(1, cut_count + 1)), 2)

    sheet_png = ref_dir / "ref_contact_sheet.png"
    cs = generate_9frame_contact_sheet(local_vid, sheet_png, duration_sec=dur, tile_w=320)

    full_txt, hook_0_5s, word_cnt = ("", "", 0)
    if transcribe and probe.get("has_audio"):
        full_txt, hook_0_5s, word_cnt = _extract_reference_transcript(local_vid, ref_dir)
    wpm = int(round((word_cnt / max(1.0, dur)) * 60.0)) if word_cnt > 0 else 0

    # Heuristic defaults derived strictly from measured pacing & cuts
    rec_beat_cadence = round(max(2.6, min(6.5, avg_shot_sec if cut_count >= 2 else 4.5)), 1)
    default_layout = "full_bleed_cutaway" if avg_shot_sec <= 3.5 else "presenter_cutout"
    default_hook_dur = round(min(3.5, cuts[0]) if (cuts and 1.2 <= cuts[0] <= 4.0) else 2.8, 1)

    blueprint: Dict[str, Any] = {
        "hook_type": "Context-First Premise + Contrast",
        "hook_duration_sec": default_hook_dur,
        "opening_visual": "text_behind_head" if cuts_first_5s >= 2 else "hook_banner",
        "recommended_layout": default_layout,
        "beat_cadence_sec": rec_beat_cadence,
        "avg_shot_sec": avg_shot_sec,
        "cut_count": cut_count,
        "cuts_first_5s": cuts_first_5s,
        "cut_timestamps": cuts[:24],
        "words_per_min": wpm,
        "opening_hook_text": hook_0_5s[:240],
        "transcript_excerpt": full_txt[:1400],
        "caption_style_notes": "High-contrast 2-3 word burst captions centered in safe zone with key numbers emphasized.",
        "why_it_retains": [
            f"Fast visual rhythm: {cut_count} scene cuts (~{avg_shot_sec:.1f}s average shot length, {cuts_first_5s} cuts in first 5s).",
            f"Spoken tempo: ~{wpm} WPM." if wpm > 0 else "Clean visual beat transitions keep eyes locked.",
            f"Recommended ClipCutter beat switch cadence: every ~{rec_beat_cadence:.1f}s.",
        ],
        "director_directives": [
            f"Target visual beat changes every {rec_beat_cadence:.1f}s (matching reference {avg_shot_sec:.1f}s shot rhythm).",
            f"Keep opening hook visual tight ({default_hook_dur:.1f}s) before Beat #1 enters cleanly.",
            f"Prefer '{default_layout}' layout with sharp visual proof cards.",
        ],
        "analysis_engine": "deterministic",
    }

    if use_llm and sheet_png.is_file():
        b_prompt = (
            "You are reverse-engineering a viral vertical Short/Reel for a finance creator (Tevis, @FunOfInvesting).\n"
            f"MEASURED TELEMETRY:\n"
            f"- Duration: {dur:.1f}s | Detected visual cuts: {cut_count} | Avg shot length: {avg_shot_sec:.1f}s | Cuts in first 5s: {cuts_first_5s}\n"
            f"- Spoken WPM: {wpm or 'unknown'} | Opening 0-5s spoken hook: \"{hook_0_5s[:220] or '(no transcript)'}\"\n"
            f"- Full transcript excerpt: \"{full_txt[:900] or '(no transcript)'}\"\n\n"
            "Look at the attached 9-frame contact sheet (#1..#9) and reverse-engineer HOW this video holds retention.\n"
            "Map it cleanly to ClipCutter's layouts: presenter_cutout | full_bleed_cutaway | split_media_top | floating_card.\n"
            "Return ONLY valid JSON:\n"
            "{\n"
            '  "short_label": "4-6 word descriptive label of this reference style",\n'
            '  "hook_type": "e.g. Premise + Contrarian Twist | Shock Number + Proof | Split-Screen Reveal",\n'
            '  "hook_duration_sec": 2.8,\n'
            '  "opening_visual": "hook_banner | text_behind_head | clean_camera | split_screen",\n'
            '  "recommended_layout": "presenter_cutout | full_bleed_cutaway | split_media_top | floating_card",\n'
            '  "beat_cadence_sec": 4.0,\n'
            '  "caption_style_notes": "1 crisp sentence describing caption placement, size, and emphasis",\n'
            '  "why_it_retains": ["Bullet 1", "Bullet 2", "Bullet 3"],\n'
            '  "director_directives": ["Actionable rule 1 for Shorts Director", "Actionable rule 2", "Actionable rule 3"]\n'
            "}"
        )
        ai_bp, v_model = _call_gemini_vision_json(sheet_png, b_prompt, timeout=40)
        if isinstance(ai_bp, dict):
            blueprint["analysis_engine"] = f"vision:{v_model}"
            if ai_bp.get("hook_type"):
                blueprint["hook_type"] = str(ai_bp["hook_type"]).strip()[:80]
            if ai_bp.get("hook_duration_sec") is not None:
                try:
                    blueprint["hook_duration_sec"] = round(max(1.5, min(4.0, float(ai_bp["hook_duration_sec"]))), 1)
                except Exception:
                    pass
            if str(ai_bp.get("opening_visual") or "") in ("hook_banner", "text_behind_head", "clean_camera", "split_screen"):
                blueprint["opening_visual"] = str(ai_bp["opening_visual"])
            if str(ai_bp.get("recommended_layout") or "") in ("presenter_cutout", "full_bleed_cutaway", "split_media_top", "floating_card"):
                blueprint["recommended_layout"] = str(ai_bp["recommended_layout"])
            if ai_bp.get("beat_cadence_sec") is not None:
                try:
                    blueprint["beat_cadence_sec"] = round(max(2.2, min(8.0, float(ai_bp["beat_cadence_sec"]))), 1)
                except Exception:
                    pass
            if ai_bp.get("caption_style_notes"):
                blueprint["caption_style_notes"] = str(ai_bp["caption_style_notes"]).strip()[:220]
            if isinstance(ai_bp.get("why_it_retains"), list) and ai_bp["why_it_retains"]:
                blueprint["why_it_retains"] = [str(x).strip()[:180] for x in ai_bp["why_it_retains"][:4] if str(x).strip()]
            if isinstance(ai_bp.get("director_directives"), list) and ai_bp["director_directives"]:
                blueprint["director_directives"] = [str(x).strip()[:200] for x in ai_bp["director_directives"][:5] if str(x).strip()]
            if not title and ai_bp.get("short_label"):
                fetched_title = str(ai_bp["short_label"]).strip()[:80]

    final_title = (str(title or "").strip() or fetched_title or f"Reference Short ({ref_id[:6]})")[:90]
    with with_db() as conn:
        conn.execute(
            "INSERT INTO short_reference_blueprints "
            "(id, title, source_url, source_path, duration_sec, contact_sheet_path, blueprint_json, active) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (ref_id, final_title, src_url, str(local_vid), round(dur, 2), str(sheet_png), json.dumps(blueprint)),
        )
        conn.commit()

    rec = get_reference_blueprint(ref_id)
    return {"ok": True, "reference": rec}


def _hydrate_ref_row(r: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not r:
        return None
    out = dict(r)
    try:
        out["blueprint"] = json.loads(out.pop("blueprint_json", "{}") or "{}")
    except Exception:
        out["blueprint"] = {}
    out["active"] = bool(out.get("active"))
    out["has_sheet"] = bool(out.get("contact_sheet_path") and Path(str(out["contact_sheet_path"])).is_file())
    return out


def list_reference_blueprints(limit: int = 30) -> List[Dict[str, Any]]:
    with with_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM short_reference_blueprints ORDER BY active DESC, created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )
    return [x for x in (_hydrate_ref_row(r) for r in rows) if x is not None]


def get_reference_blueprint(ref_id: str) -> Optional[Dict[str, Any]]:
    with with_db() as conn:
        r = row_to_dict(
            conn.execute("SELECT * FROM short_reference_blueprints WHERE id = ?", (ref_id,)).fetchone()
        )
    return _hydrate_ref_row(r)


def set_active_reference_blueprint(ref_id: str, active: bool = True) -> Optional[Dict[str, Any]]:
    with with_db() as conn:
        exists = conn.execute("SELECT id FROM short_reference_blueprints WHERE id = ?", (ref_id,)).fetchone()
        if not exists:
            return None
        if active:
            conn.execute("UPDATE short_reference_blueprints SET active = 0")
            conn.execute("UPDATE short_reference_blueprints SET active = 1 WHERE id = ?", (ref_id,))
        else:
            conn.execute("UPDATE short_reference_blueprints SET active = 0 WHERE id = ?", (ref_id,))
        conn.commit()
    return get_reference_blueprint(ref_id)


def delete_reference_blueprint(ref_id: str) -> bool:
    rec = get_reference_blueprint(ref_id)
    if not rec:
        return False
    with with_db() as conn:
        conn.execute("DELETE FROM short_reference_blueprints WHERE id = ?", (ref_id,))
        conn.commit()
    ref_dir = REFS_CACHE_DIR / ref_id
    if ref_dir.is_dir():
        shutil.rmtree(ref_dir, ignore_errors=True)
    return True


def get_active_reference_blueprint_prompt_block() -> str:
    """Return a concise prompt block for `cc_shorts_director.py` when Tevis has an active Reference Blueprint."""
    try:
        with with_db() as conn:
            r = row_to_dict(
                conn.execute(
                    "SELECT * FROM short_reference_blueprints WHERE active = 1 ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
            )
    except Exception:
        return ""
    rec = _hydrate_ref_row(r)
    if not rec:
        return ""
    bp = rec.get("blueprint") or {}
    dirs = "\n".join(f"  - {d}" for d in (bp.get("director_directives") or [])[:4])
    return (
        f"\nACTIVE REFERENCE SHORT BLUEPRINT (MODEL PACING & VISUAL RHYTHM AFTER THIS SWIPE FILE — \"{rec.get('title', '')}\"):\n"
        f"- Hook Style: {bp.get('hook_type', 'Context-First')} (~{bp.get('hook_duration_sec', 3.0)}s opening visual: {bp.get('opening_visual', 'hook_banner')})\n"
        f"- Target Visual Beat Cadence: switch visual every ~{bp.get('beat_cadence_sec', 4.2)}s (reference avg shot: {bp.get('avg_shot_sec', 4.0)}s, cuts in first 5s: {bp.get('cuts_first_5s', 1)})\n"
        f"- Preferred Layout Hint: {bp.get('recommended_layout', 'presenter_cutout')}\n"
        f"{dirs}\n"
    )
