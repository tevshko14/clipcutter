"""ClipCutter Studio Color Grade Engine (3D .cube LUTs + Per-Video Live Preview + Hardware Render).

Provides reusable broadcast studio color looks calibrated to Tevis's studio camera & lighting:
  - `raw`:   Untouched camera footage (off)
  - `look1`: Clean Broadcast Crisp (neutralizes subtle magenta skin cast, clean S-curve, light vignette)
  - `look2`: Rich Studio Contrast (deeper brick/foam shadows, clean warm-neutral skin, crisp eyes/sweater)

Generates standard 33x33x33 Adobe `.cube` 3D LUT files in `~/.clipcutter/luts/` (and mirrors them
into DaVinci Resolve's local LUT folder when present), supports instant per-video frame previews
before export, and renders non-destructive cached graded MP4s via Apple Silicon VideoToolbox.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
from PIL import Image, ImageFilter

from cc_config import APP_DIR

_GRADE_LOCKS_GUARD = threading.Lock()
_GRADE_LOCKS: Dict[str, threading.Lock] = {}


def _get_grade_lock(key: str) -> threading.Lock:
    with _GRADE_LOCKS_GUARD:
        lk = _GRADE_LOCKS.get(key)
        if lk is None:
            lk = threading.Lock()
            _GRADE_LOCKS[key] = lk
        return lk
from cc_log import log

LUTS_DIR = APP_DIR / "luts"
LUTS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_COLOR_LOOK = "look2"

COLOR_LOOKS: Dict[str, Dict[str, Any]] = {
    "raw": {
        "id": "raw",
        "label": "Raw (Off)",
        "short_label": "Raw",
        "subtitle": "Untouched camera footage — no color grade applied",
        "cube_name": "",
        "unsharp_luma": 0.0,
        "mid_detail": 0.0,
        "vignette_strength": 0.0,
        "vignette_angle": 0.0,
    },
    "look1": {
        "id": "look1",
        "label": "Look 1 · Clean Broadcast",
        "short_label": "Look 1 · Clean",
        "subtitle": "Neutral skin tone, subtle broadcast contrast, light studio vignette",
        "cube_name": "Fundamentals_Look1_CleanBroadcast.cube",
        "sh_rgb": (-0.004, 0.0, 0.004),
        "mid_rgb": (-0.010, 0.008, -0.006),
        "hi_rgb": (0.0, 0.0, 0.0),
        "s_strength": 0.14,
        "lift": -0.005,
        "gamma": 1.02,
        "highlight_roll": 0.04,
        "sat": 1.03,
        "vib": 0.05,
        "unsharp_luma": 0.30,
        "mid_detail": 0.08,
        "vignette_strength": 0.14,
        "vignette_angle": 0.24,  # ~PI/13 subtle studio edge falloff for ffmpeg vignette
    },
    "look2": {
        "id": "look2",
        "label": "Look 2 · Rich Studio Contrast",
        "short_label": "Look 2 · Rich Studio",
        "subtitle": "Deep moody shadows, clean warm-neutral skin, crisp eyes & sweater",
        "cube_name": "Fundamentals_Look2_RichStudio.cube",
        "sh_rgb": (-0.008, -0.001, 0.010),
        "mid_rgb": (-0.012, 0.009, -0.010),
        "hi_rgb": (0.004, 0.002, -0.004),
        "s_strength": 0.22,
        "lift": -0.012,
        "gamma": 1.01,
        "highlight_roll": 0.06,
        "sat": 1.06,
        "vib": 0.08,
        "unsharp_luma": 0.40,
        "mid_detail": 0.13,
        "vignette_strength": 0.21,
        "vignette_angle": 0.32,  # ~PI/10 rich studio edge falloff
    },
}


def normalize_look_id(look_id: Optional[str]) -> str:
    lid = (look_id or "").strip().lower()
    return lid if lid in COLOR_LOOKS else DEFAULT_COLOR_LOOK


def list_color_looks() -> list[Dict[str, str]]:
    return [
        {
            "id": v["id"],
            "label": v["label"],
            "short_label": v["short_label"],
            "subtitle": v["subtitle"],
        }
        for v in COLOR_LOOKS.values()
    ]


# ---------- Core Color Math (Shared by .cube LUT Generator & Instant Preview) ----------

def _transform_rgb_array(rgb: np.ndarray, spec: Dict[str, Any]) -> np.ndarray:
    """Apply 3-way Lift/Gamma/Gain + broadcast S-curve + vibrance to float32 RGB array in [0, 1]."""
    out = rgb.astype(np.float32, copy=True)

    # 1. 3-way Lift / Gamma / Gain balance (exact DaVinci Resolve Color Wheels equivalent)
    luma = (0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2])[..., None]
    w_sh = np.clip(1.0 - luma * 2.4, 0.0, 1.0) ** 1.6
    w_hi = np.clip((luma - 0.45) * 1.9, 0.0, 1.0) ** 1.5
    w_mid = np.clip(1.0 - w_sh - w_hi, 0.0, 1.0)
    sh_rgb = spec.get("sh_rgb", (0.0, 0.0, 0.0))
    mid_rgb = spec.get("mid_rgb", (0.0, 0.0, 0.0))
    hi_rgb = spec.get("hi_rgb", (0.0, 0.0, 0.0))
    for ch in range(3):
        out[..., ch] += w_sh[..., 0] * sh_rgb[ch] + w_mid[..., 0] * mid_rgb[ch] + w_hi[..., 0] * hi_rgb[ch]
    out = np.clip(out, 0.0, 1.0)

    # 2. Smooth broadcast S-curve + gentle highlight roll-off (protects neon highlights)
    lift = float(spec.get("lift", 0.0))
    gamma = float(spec.get("gamma", 1.0))
    strength = float(spec.get("s_strength", 0.0))
    hi_roll = float(spec.get("highlight_roll", 0.0))
    if abs(lift) > 1e-5:
        out = np.clip(out + lift * (1.0 - out) ** 2, 0.0, 1.0)
    if abs(gamma - 1.0) > 1e-4:
        out = np.power(np.clip(out, 1e-6, 1.0), 1.0 / gamma)
    if abs(strength) > 1e-5:
        pivot = 0.45
        out = out + strength * (out - pivot) * out * (1.0 - out) * 3.5
    if hi_roll > 0.0:
        hi = np.maximum(0.0, out - 0.84)
        out = out - hi * hi_roll * 1.8
    out = np.clip(out, 0.0, 1.0)

    # 3. Clean Saturation + Vibrance (protects already-vivid skin & neon)
    sat = float(spec.get("sat", 1.0))
    vib = float(spec.get("vib", 0.0))
    luma2 = (0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2])[..., None]
    cmax = np.max(out, axis=-1, keepdims=True)
    cmin = np.min(out, axis=-1, keepdims=True)
    eff_sat = sat + vib * (1.0 - np.clip((cmax - cmin) * 1.6, 0.0, 1.0))
    out = np.clip(luma2 + (out - luma2) * eff_sat, 0.0, 1.0)
    return out


def ensure_cube_lut(look_id: str, sync_resolve_dir: bool = True) -> Optional[Path]:
    """Generate (or reuse) a standard 33x33x33 `.cube` 3D LUT file for `look_id`."""
    lid = normalize_look_id(look_id)
    spec = COLOR_LOOKS[lid]
    cube_name = spec.get("cube_name") or ""
    if not cube_name:
        return None

    LUTS_DIR.mkdir(parents=True, exist_ok=True)
    cube_path = LUTS_DIR / cube_name
    if not cube_path.is_file() or cube_path.stat().st_size < 10_000:
        size = 33
        grid = np.linspace(0.0, 1.0, size, dtype=np.float32)
        # Adobe .cube ordering: R varies fastest, then G, then B
        b, g, r = np.meshgrid(grid, grid, grid, indexing="ij")
        pts = np.stack([r, g, b], axis=-1).reshape(-1, 3)
        mapped = _transform_rgb_array(pts, spec)
        lines = [
            f'TITLE "{spec["label"]}"',
            f"LUT_3D_SIZE {size}",
            "DOMAIN_MIN 0.0 0.0 0.0",
            "DOMAIN_MAX 1.0 1.0 1.0",
        ]
        lines.extend(f"{row[0]:.6f} {row[1]:.6f} {row[2]:.6f}" for row in mapped)
        cube_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if sync_resolve_dir:
        resolve_lut_root = Path.home() / "Library" / "Application Support" / "Blackmagic Design" / "DaVinci Resolve" / "LUT"
        if resolve_lut_root.is_dir():
            try:
                dst_dir = resolve_lut_root / "Fundamentals"
                dst_dir.mkdir(parents=True, exist_ok=True)
                dst = dst_dir / cube_name
                if not dst.is_file() or dst.stat().st_size != cube_path.stat().st_size:
                    shutil.copy2(cube_path, dst)
            except OSError:
                pass
    return cube_path


def ensure_all_luts(sync_resolve_dir: bool = True) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for lid in ("look1", "look2"):
        p = ensure_cube_lut(lid, sync_resolve_dir=sync_resolve_dir)
        if p:
            out[lid] = str(p)
    return out


# ---------- Instant Per-Video Frame Preview ----------

def _apply_luma_clarity(rgb: np.ndarray, amount: float = 0.35, mid_detail: float = 0.12) -> np.ndarray:
    if amount <= 0.0 and mid_detail <= 0.0:
        return rgb
    im8 = Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), "RGB")
    bf = np.asarray(im8.filter(ImageFilter.GaussianBlur(radius=1.5)), dtype=np.float32) / 255.0
    bm = np.asarray(im8.filter(ImageFilter.GaussianBlur(radius=12.0)), dtype=np.float32) / 255.0
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    lf = 0.2126 * bf[..., 0] + 0.7152 * bf[..., 1] + 0.0722 * bf[..., 2]
    lm = 0.2126 * bm[..., 0] + 0.7152 * bm[..., 1] + 0.0722 * bm[..., 2]
    mask = np.clip((luma - 0.05) * 6.0, 0.0, 1.0) * np.clip((0.95 - luma) * 5.0, 0.0, 1.0)
    delta = ((luma - lf) * amount + (luma - lm) * mid_detail) * mask
    return np.clip(rgb + delta[..., None], 0.0, 1.0)


def _apply_vignette(rgb: np.ndarray, strength: float = 0.18) -> np.ndarray:
    if strength <= 0.0:
        return rgb
    h, w = rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = (xx / max(1, w) - 0.5) * 1.15
    dy = (yy / max(1, h) - 0.46) * 1.35
    r2 = np.clip(dx * dx + dy * dy, 0.0, 2.0)
    vig = 1.0 - strength * np.clip((r2 - 0.16) / 0.85, 0.0, 1.0) ** 1.4
    return np.clip(rgb * vig[..., None], 0.0, 1.0)


def generate_color_preview_jpg(
    video_path: str | Path,
    look_id: str,
    cache_dir: str | Path,
    seek_sec: float = 15.0,
    max_width: int = 960,
) -> Path:
    """Extract a crisp frame from `video_path` (cached) and render a fast preview JPG for `look_id`."""
    lid = normalize_look_id(look_id)
    vid_p = Path(video_path)
    if not vid_p.is_file():
        raise FileNotFoundError(f"Video not found: {vid_p}")

    cdir = Path(cache_dir)
    cdir.mkdir(parents=True, exist_ok=True)

    st = vid_p.stat()
    sig = hashlib.md5(f"{vid_p.resolve()}|{st.st_size}|{int(st.st_mtime)}|{round(seek_sec, 1)}".encode()).hexdigest()[:10]
    raw_png = cdir / f"color_raw_{sig}.png"
    out_jpg = cdir / f"color_prev_{sig}_{lid}.jpg"
    if out_jpg.is_file() and out_jpg.stat().st_size > 2000:
        return out_jpg

    if not raw_png.is_file() or raw_png.stat().st_size < 2000:
        # Try requested seek_sec first; fall back to 2.0s if clip is shorter
        for t in (max(0.5, float(seek_sec)), 2.0, 0.0):
            r = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{t:.2f}", "-i", str(vid_p),
                    "-frames:v", "1",
                    "-vf", f"scale='min({max_width},iw)':-2",
                    str(raw_png),
                ],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if r.returncode == 0 and raw_png.is_file() and raw_png.stat().st_size > 2000:
                break
        if not raw_png.is_file():
            raise RuntimeError("Could not extract preview frame from video")

    im = Image.open(raw_png).convert("RGB")
    if lid != "raw":
        spec = COLOR_LOOKS[lid]
        arr = np.asarray(im, dtype=np.float32) / 255.0
        arr = _transform_rgb_array(arr, spec)
        arr = _apply_luma_clarity(arr, amount=float(spec["unsharp_luma"]), mid_detail=float(spec["mid_detail"]))
        arr = _apply_vignette(arr, strength=float(spec["vignette_strength"]))
        im = Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), "RGB")

    im.save(out_jpg, format="JPEG", quality=88, optimize=True)
    return out_jpg


# ---------- FFmpeg Filter & Hardware Graded MP4 Render (Long-Form + Shorts) ----------

def ffmpeg_color_filter(look_id: str) -> str:
    """Return FFmpeg `-vf` filter chain applying exact `.cube` LUT + luma clarity + subtle studio vignette."""
    lid = normalize_look_id(look_id)
    if lid == "raw":
        return ""
    spec = COLOR_LOOKS[lid]
    cube = ensure_cube_lut(lid, sync_resolve_dir=False)
    if not cube or not cube.is_file():
        return ""
    # Escape path characters for FFmpeg filtergraph
    esc_path = str(cube).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    parts = [f"lut3d=file='{esc_path}':interp=tetrahedral"]
    unsharp_amt = float(spec.get("unsharp_luma") or 0.0)
    if unsharp_amt > 0.0:
        parts.append(f"unsharp=5:5:{unsharp_amt:.2f}:3:3:0.0")
    vig_ang = float(spec.get("vignette_angle") or 0.0)
    if vig_ang > 0.0:
        parts.append(f"vignette=angle={vig_ang:.2f}:mode=forward")
    return ",".join(parts)


def render_graded_video_if_needed(
    src_video: str | Path,
    look_id: str,
    out_dir: Optional[str | Path] = None,
) -> str:
    """Non-destructively produce (or reuse cached) graded MP4 via Apple Silicon VideoToolbox hardware encode.

    - Returns `str(src_video)` untouched when `look_id == 'raw'`.
    - Preserves original audio stream bit-for-bit (`-c:a copy`) and never overwrites `src_video`.
    """
    lid = normalize_look_id(look_id)
    src_p = Path(src_video)
    if lid == "raw" or not src_p.is_file():
        return str(src_p)

    vf = ffmpeg_color_filter(lid)
    if not vf:
        return str(src_p)

    target_dir = Path(out_dir) if out_dir else src_p.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    st = src_p.stat()
    sig = hashlib.md5(f"{src_p.resolve()}|{st.st_size}|{int(st.st_mtime)}|{lid}".encode()).hexdigest()[:8]
    out_mp4 = target_dir / f"{src_p.stem}_{lid}_{sig}.mp4"
    with _get_grade_lock(str(out_mp4)):
        if out_mp4.is_file() and out_mp4.stat().st_size > 50_000:
            return str(out_mp4)

        tmp_mp4 = target_dir / f".{out_mp4.stem}_{os.getpid()}_{threading.get_ident()}_tmp.mp4"
        # Fast Apple Silicon hardware encode (~15-30x realtime on M4 Max) with high bitrate so Resolve has crisp source quality
        cmd_hw = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(src_p),
            "-vf", vf,
            "-c:v", "h264_videotoolbox", "-b:v", "22M", "-allow_sw", "1", "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(tmp_mp4),
        ]
        res = subprocess.run(cmd_hw, capture_output=True, text=True)
        if res.returncode != 0 or not tmp_mp4.is_file():
            # Clean software fallback if VideoToolbox ever fails
            cmd_sw = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(src_p),
                "-vf", vf,
                "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
                "-c:a", "copy",
                "-movflags", "+faststart",
                str(tmp_mp4),
            ]
            res2 = subprocess.run(cmd_sw, capture_output=True, text=True)
            if res2.returncode != 0 or not tmp_mp4.is_file():
                try:
                    tmp_mp4.unlink(missing_ok=True)
                except OSError:
                    pass
                raise RuntimeError(f"Color grade render failed: {(res2.stderr or res.stderr or '')[:260]}")

        os.replace(tmp_mp4, out_mp4)
        log.info("Studio Color Grade (%s) rendered -> %s", lid, out_mp4.name)
        return str(out_mp4)
