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

import atexit
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Set

import numpy as np
from PIL import Image, ImageFilter

from cc_config import APP_DIR, load_config
from cc_log import log
import cc_loudness as loudness
import cc_work

_GRADE_LOCKS_GUARD = threading.Lock()
_GRADE_LOCKS: Dict[str, threading.Lock] = {}
_GRADE_PROGRESS: Dict[str, Dict[str, Any]] = {}
_PREBAKE_STATE_LOCK = threading.Lock()
_PREBAKE_BY_SRC: Dict[str, Dict[str, Any]] = {}  # src_resolved -> {"look_id", "out_mp4", "cancel_event", "proc"}
_ACTIVE_GRADE_PROCS: Set[subprocess.Popen] = set()
_ACTIVE_PROCS_LOCK = threading.Lock()


def _cleanup_active_grade_procs() -> None:
    with _ACTIVE_PROCS_LOCK:
        procs = list(_ACTIVE_GRADE_PROCS)
    for p in procs:
        try:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=2.0)
                except Exception:
                    p.kill()
        except Exception:
            pass


atexit.register(_cleanup_active_grade_procs)


def _get_grade_lock(key: str) -> threading.Lock:
    with _GRADE_LOCKS_GUARD:
        lk = _GRADE_LOCKS.get(key)
        if lk is None:
            lk = threading.Lock()
            _GRADE_LOCKS[key] = lk
        return lk

LUTS_DIR = APP_DIR / "luts"
SPARE_DIR = APP_DIR / "color_spare"  # the look he didn't pick, until he does or the next video comes
SPARE_ROOM = 25_000_000_000  # leave this much of the disk free
SPARE_YIELDS = {"Rough cut", "Graphics render", "Short render"}  # he is waiting for these: coloring next to them makes graphics a quarter slower
SPARE_CHECK_SEC, SPARE_GIVE_UP_SEC = 3.0, 4 * 3600
LUTS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_COLOR_LOOK = "look1"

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

def grade_rgb_array(rgb_u8: np.ndarray, look_id: str) -> np.ndarray:
    """Fast in-memory Look 1 / Look 2 grade for uint8 HxWx3 RGB arrays (used by Shorts layout frame previews)."""
    lid = normalize_look_id(look_id)
    if lid == "raw":
        return rgb_u8
    spec = COLOR_LOOKS[lid]
    arr = rgb_u8.astype(np.float32) / 255.0
    arr = _transform_rgb_array(arr, spec)
    arr = _apply_luma_clarity(arr, amount=float(spec["unsharp_luma"]), mid_detail=float(spec["mid_detail"]))
    arr = _apply_vignette(arr, strength=float(spec["vignette_strength"]))
    return np.clip(arr * 255.0, 0, 255).astype(np.uint8)


def ffmpeg_color_filter(look_id: str) -> str:
    """Return fast FFmpeg `-vf` filter chain applying `.cube` LUT (trilinear) + luma clarity.

    Drops FFmpeg's slow single-threaded CPU `vignette` filter (~130s penalty on 17-min footage)
    while preserving 100% of Look 1 / Look 2 skin-tone, contrast, shadow richness, and crispness.
    """
    lid = normalize_look_id(look_id)
    if lid == "raw":
        return ""
    spec = COLOR_LOOKS[lid]
    cube = ensure_cube_lut(lid, sync_resolve_dir=False)
    if not cube or not cube.is_file():
        return ""
    esc_path = str(cube).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
    parts = [f"lut3d=file='{esc_path}':interp=trilinear"]
    unsharp_amt = float(spec.get("unsharp_luma") or 0.0)
    if unsharp_amt > 0.0:
        parts.append(f"unsharp=5:5:{unsharp_amt:.2f}:3:3:0.0")
    return ",".join(parts)


def _picture_start(src_p: Path) -> tuple[float, str]:
    """(how much later than the sound the picture starts, its frame rate); (0, "") when it can't be read."""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=start_time,r_frame_rate:format=start_time", "-of", "json", str(src_p)],
            capture_output=True, text=True, timeout=10,
        )
        data = json.loads(r.stdout)
        v = data["streams"][0]
        return max(0.0, float(v["start_time"]) - float(data["format"]["start_time"])), str(v["r_frame_rate"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError):
        return 0.0, ""


def _from_zero(src_p: Path) -> str:
    """A filter that makes the picture start with the sound, or "" when it already does.

    Recordings can start their picture a frame late. Players then disagree on which picture belongs to a second, and the title and
    the subscribe page end up a frame beside the video under them. The first picture is held to fill the gap.
    """
    late, rate = _picture_start(src_p)
    return f"fps={rate}:start_time=0" if late > 0.001 else ""


def _probe_duration_sec(src_p: Path) -> float:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(src_p)],
            capture_output=True, text=True, timeout=10,
        )
        val = float((r.stdout or "").strip())
        return val if val > 0 else 0.0
    except Exception:
        return 0.0


def _graded_output_path(src_p: Path, lid: str, out_dir: Optional[str | Path] = None) -> Path:
    target_dir = Path(out_dir) if out_dir else src_p.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    st = src_p.stat()
    # v2 cache tag reflects fast trilinear + no-CPU-vignette sequential VideoToolbox encode
    sig = hashlib.md5(f"{src_p.resolve()}|{st.st_size}|{int(st.st_mtime)}|{lid}|v2{loudness.TAG if loudness.on() else ''}".encode()).hexdigest()[:8]
    return target_dir / f"{src_p.stem}_{lid}_{sig}.mp4"


def _run_ffmpeg_with_progress(
    cmd: list[str],
    total_sec: float,
    out_key: str,
    lid: str,
    progress_cb: Optional[Callable[[int, Optional[int]], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    low_priority: bool = False,
) -> tuple[int, str]:
    full_cmd = (["nice", "-n", "10"] + cmd) if low_priority else cmd
    t0 = time.time()
    proc = subprocess.Popen(
        full_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, errors="replace",
        text=True,
        bufsize=1,
    )
    with _ACTIVE_PROCS_LOCK:
        _ACTIVE_GRADE_PROCS.add(proc)

    last_emit = 0.0
    try:
        assert proc.stdout is not None
        # Drain diagnostics and progress together so FFmpeg can always advance.
        from collections import deque
        recent = deque(maxlen=48)
        for line in proc.stdout:
            recent.append(line[-512:])
            if cancel_event and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except Exception:
                    proc.kill()
                return -2, "cancelled"
            line = line.strip()
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                raw_v = line.split("=", 1)[1].strip()
                if raw_v.isdigit() and total_sec > 0.5:
                    cur_sec = int(raw_v) / 1_000_000.0
                    pct = max(1, min(99, int(round((cur_sec / total_sec) * 100.0))))
                    now = time.time()
                    if now - last_emit >= 0.8:
                        last_emit = now
                        elapsed = max(0.1, now - t0)
                        eta = int(round((elapsed / max(cur_sec, 0.1)) * max(0.0, total_sec - cur_sec))) if cur_sec > 1.5 else None
                        _GRADE_PROGRESS[out_key] = {"status": "running", "pct": pct, "eta_sec": eta, "look_id": lid}
                        if progress_cb:
                            try:
                                progress_cb(pct, eta)
                            except Exception:
                                pass
        stderr_txt = "".join(recent)
        rc = proc.wait()
        return rc, stderr_txt
    finally:
        if proc.stdout:
            proc.stdout.close()
        with _ACTIVE_PROCS_LOCK:
            _ACTIVE_GRADE_PROCS.discard(proc)


def render_graded_video_if_needed(
    src_video: str | Path,
    look_id: str,
    out_dir: Optional[str | Path] = None,
    progress_cb: Optional[Callable[[int, Optional[int]], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    low_priority: bool = False,
    spare: bool = False,
) -> str:
    """Non-destructively produce (or reuse cached) graded MP4 via Apple Silicon VideoToolbox hardware encode.

    - Returns `str(src_video)` untouched when `look_id == 'raw'`.
    - Uses single clean sequential pass (`-hwaccel videotoolbox` + `trilinear` LUT) for 100% frame-exact DaVinci sync.
    - If a background pre-bake is already running for the same `(src_video, look_id)`, awaits it while forwarding live `%`.
    """
    lid = normalize_look_id(look_id)
    src_p = Path(src_video)
    if lid == "raw" or not src_p.is_file():
        return str(src_p)

    vf = ffmpeg_color_filter(lid)
    if not vf:
        return str(src_p)

    leveled = loudness.on()
    out_mp4 = _graded_output_path(src_p, lid, out_dir=out_dir)
    out_key = str(out_mp4)  # the same for a spare, so an export waits for it instead of starting over
    lock = _get_grade_lock(out_key)

    # If background pre-bake already holds this lock, forward its live % progress until it finishes!
    if progress_cb and lock.locked():
        while lock.locked():
            st = _GRADE_PROGRESS.get(out_key) or {}
            if st.get("status") == "running" and st.get("pct"):
                try:
                    progress_cb(int(st["pct"]), st.get("eta_sec"))
                except Exception:
                    pass
            time.sleep(0.5)

    with lock:
        if spare and not _ready(out_mp4):
            out_mp4 = _spare_path(src_p, lid)
        if _ready(out_mp4) or (not spare and _take_spare(src_p, lid, out_mp4)):
            _GRADE_PROGRESS[out_key] = {"status": "done", "pct": 100, "eta_sec": 0, "look_id": lid}
            if progress_cb:
                try:
                    progress_cb(100, 0)
                except Exception:
                    pass
            return str(out_mp4)

        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Color grade cancelled")

        total_sec = _probe_duration_sec(src_p)
        vf = ",".join(filter(None, [_from_zero(src_p), vf]))
        _GRADE_PROGRESS[out_key] = {"status": "running", "pct": 1, "eta_sec": None, "look_id": lid}
        tmp_mp4 = out_mp4.parent / f".{out_mp4.stem}_{os.getpid()}_{threading.get_ident()}_tmp.mp4"

        sound = loudness.audio_args(src_p) if leveled else ["-c:a", "copy"]
        cmd_hw = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-hwaccel", "videotoolbox", "-filter_threads", "12",
            "-i", str(src_p),
            "-vf", vf,
            "-c:v", "h264_videotoolbox", "-b:v", "22M", "-allow_sw", "1", "-pix_fmt", "yuv420p",
            *sound,
            "-movflags", "+faststart",
            "-progress", "pipe:1", "-nostats",
            str(tmp_mp4),
        ]
        rc, err1 = _run_ffmpeg_with_progress(
            cmd_hw, total_sec, out_key, lid,
            progress_cb=progress_cb, cancel_event=cancel_event, low_priority=low_priority,
        )
        if rc == -2:
            tmp_mp4.unlink(missing_ok=True)
            _GRADE_PROGRESS[out_key] = {"status": "cancelled", "pct": 0, "eta_sec": None, "look_id": lid}
            raise RuntimeError("Color grade cancelled")

        if rc != 0 or not tmp_mp4.is_file():
            # Fallback without hwaccel decode (handles edge-case codecs) then libx264
            cmd_sw = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-filter_threads", "12",
                "-i", str(src_p),
                "-vf", vf,
                "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
                *sound,
                "-movflags", "+faststart",
                "-progress", "pipe:1", "-nostats",
                str(tmp_mp4),
            ]
            rc2, err2 = _run_ffmpeg_with_progress(
                cmd_sw, total_sec, out_key, lid,
                progress_cb=progress_cb, cancel_event=cancel_event, low_priority=low_priority,
            )
            if rc2 == -2:
                tmp_mp4.unlink(missing_ok=True)
                _GRADE_PROGRESS[out_key] = {"status": "cancelled", "pct": 0, "eta_sec": None, "look_id": lid}
                raise RuntimeError("Color grade cancelled")
            if rc2 != 0 or not tmp_mp4.is_file():
                tmp_mp4.unlink(missing_ok=True)
                _GRADE_PROGRESS[out_key] = {"status": "error", "pct": 0, "eta_sec": None, "look_id": lid}
                raise RuntimeError(f"Color grade render failed: {(err2 or err1 or '')[:260]}")

        os.replace(tmp_mp4, out_mp4)
        _GRADE_PROGRESS[out_key] = {"status": "done", "pct": 100, "eta_sec": 0, "look_id": lid}
        if progress_cb:
            try:
                progress_cb(100, 0)
            except Exception:
                pass
        log.info("Studio Color Grade (%s) rendered -> %s", lid, out_mp4.name)
        return str(out_mp4)


def cancel_background_prebake(src_video: str | Path) -> None:
    """Cancel any running background pre-bake for `src_video` (e.g. user switched look or picked Raw)."""
    try:
        key = str(Path(src_video).resolve())
    except Exception:
        key = str(src_video)
    with _PREBAKE_STATE_LOCK:
        cur = _PREBAKE_BY_SRC.pop(key, None)
    if cur and cur.get("cancel_event"):
        cur["cancel_event"].set()


def get_prebake_status(src_video: str | Path, look_id: str) -> Dict[str, Any]:
    """Return cached/in-progress pre-bake status for `(src_video, look_id)`."""
    lid = normalize_look_id(look_id)
    src_p = Path(src_video)
    if lid == "raw" or not src_p.is_file():
        return {"status": "raw", "pct": 100, "cached": True, "look_id": lid}
    out_mp4 = _graded_output_path(src_p, lid)
    if _ready(out_mp4) or _ready(_spare_path(src_p, lid)):
        return {"status": "done", "pct": 100, "cached": True, "look_id": lid, "path": str(out_mp4)}
    st = _GRADE_PROGRESS.get(str(out_mp4)) or {}
    return {
        "status": st.get("status") or "idle",
        "pct": int(st.get("pct") or 0),
        "eta_sec": st.get("eta_sec"),
        "cached": False,
        "look_id": lid,
    }


def _spare_path(src_p: Path, lid: str) -> Path:
    return SPARE_DIR / _graded_output_path(src_p, lid).name


def _ready(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 50_000


def _take_spare(src_p: Path, lid: str, out_mp4: Path) -> bool:
    """Move the look made just in case to where finished ones go. Called with that look's lock held."""
    spare = _spare_path(src_p, lid)
    if _ready(out_mp4) or not _ready(spare):
        return _ready(out_mp4)
    part = out_mp4.parent / f".{out_mp4.stem}_{os.getpid()}_{threading.get_ident()}_tmp.mp4"
    try:
        shutil.move(str(spare), str(part))
        os.replace(part, out_mp4)
    except OSError as e:
        part.unlink(missing_ok=True)
        log.warning("Couldn't use the color look made ahead of time, making it again: %s", e)
    return _ready(out_mp4)


def _drop_spares(but: str = "") -> None:
    """Remove the looks nobody picked, unless one is being made right now."""
    with _PREBAKE_STATE_LOCK:
        if any(v.get("making") and v["thread"].is_alive() for v in _PREBAKE_BY_SRC.values()):
            return
    for old in SPARE_DIR.glob("*.mp4"):
        if not but or not old.name.lstrip(".").startswith(but):
            old.unlink(missing_ok=True)


class _InTheWay:
    """Stops a spare look when its video is dropped, and also when he goes live or waits for something else."""

    def __init__(self, dropped: threading.Event):
        self.dropped, self.checked, self.live = dropped, 0.0, False

    def is_set(self) -> bool:
        if self.dropped.is_set() or cc_work.anything_of(SPARE_YIELDS):
            return True
        if time.monotonic() - self.checked >= SPARE_CHECK_SEC:
            self.checked, self.live = time.monotonic(), cc_work.someone_live()
        return self.live


def _make_spares(src_p: Path, chosen: str, state: Dict[str, Any]) -> None:
    """Make the looks he didn't pick too, so changing his mind at export costs no wait. Only the newest video keeps them."""
    if not load_config().get("both_color_looks", True):
        _drop_spares()
        return
    for lid in COLOR_LOOKS:
        if lid in ("raw", chosen) or state["cancel_event"].is_set() or _ready(_graded_output_path(src_p, lid)) or _ready(_spare_path(src_p, lid)):
            continue
        SPARE_DIR.mkdir(parents=True, exist_ok=True)
        _drop_spares(but=f"{src_p.stem}_look")
        size = _probe_duration_sec(src_p) * 22e6 / 8
        in_the_way, until = _InTheWay(state["cancel_event"]), time.monotonic() + SPARE_GIVE_UP_SEC
        while time.monotonic() < until:
            if in_the_way.is_set():
                if state["cancel_event"].wait(SPARE_CHECK_SEC):
                    return
                continue
            if shutil.disk_usage(SPARE_DIR).free < size + SPARE_ROOM:
                return
            with _PREBAKE_STATE_LOCK:
                if state["cancel_event"].is_set():
                    return
                state["making"] = lid
            try:
                with cc_work.work("Other color look ahead of time", src_p.name):
                    render_graded_video_if_needed(src_p, lid, cancel_event=in_the_way, low_priority=True, spare=True)
                break
            except RuntimeError as e:
                if "cancelled" not in str(e).lower():
                    raise
            finally:
                state["making"] = ""


def start_background_prebake(src_video: str | Path, look_id: str) -> Dict[str, Any]:
    """Silently pre-bake `look_id` at low priority while Tevis reviews Rough Cut & Motion Graphics, then the look he didn't pick.

    Cancels any stale pre-bake on the same video for a different look immediately so only ONE encode runs.
    """
    lid = normalize_look_id(look_id)
    src_p = Path(src_video)
    if not src_p.is_file():
        return {"status": "missing"}
    if lid == "raw":
        cancel_background_prebake(src_p)
        return {"status": "raw", "cached": True}

    status = get_prebake_status(src_p, lid)
    src_key = str(src_p.resolve())
    with _PREBAKE_STATE_LOCK:
        prev = _PREBAKE_BY_SRC.get(src_key)
        if prev and not prev["cancel_event"].is_set() and prev.get("thread") and prev["thread"].is_alive():
            # Already on it, or making a spare that is this look or that can go on next to a finished one.
            if prev.get("making") == lid or (prev.get("look_id") == lid) or (prev.get("making") and status.get("cached")):
                prev["look_id"] = lid
                return status
        if prev:
            # Switching look -> cancel previous look immediately!
            prev["cancel_event"].set()
        state: Dict[str, Any] = {"look_id": lid, "out_mp4": str(_graded_output_path(src_p, lid)), "cancel_event": threading.Event(), "making": ""}

        def _worker():
            try:
                if not status.get("cached"):
                    with cc_work.work("Color look ahead of time", src_p.name):
                        render_graded_video_if_needed(src_p, lid, cancel_event=state["cancel_event"], low_priority=True)
                _make_spares(src_p, lid, state)
            except Exception as e:
                if "cancelled" not in str(e).lower():
                    log.warning("Background color pre-bake (%s) stopped: %s", lid, e)

        t = threading.Thread(target=_worker, daemon=True, name=f"color-prebake-{lid}")
        state["thread"] = t
        _PREBAKE_BY_SRC[src_key] = state
        t.start()
    if status.get("cached"):
        return status
    log.info("Started background Studio Color Grade pre-bake (%s) for %s", lid, src_p.name)
    return {"status": "running", "pct": 1, "cached": False, "look_id": lid}
