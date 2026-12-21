"""MediaPipe Local Face Tracking, Face-Safe Framing & 9:16 Vertical Shorts Reframer.

Uses Google's official MediaPipe Tasks `FaceDetector` (`blaze_face_short_range.tflite`,
224 KB, ~1.5ms/frame on Apple Silicon) for two high-lift ClipCutter workflows:

1. Face-Safe Motion Overlay Framing (Rough Cut):
   Samples 6 frames of a raw recording in ~0.15s to locate the speaker's face box
   and recommend `safe_overlay_side` ("left" or "right") so transparent Remotion
   overlays never cover Tevis's face.

2. 1-Click 9:16 Vertical Shorts Auto-Reframe (Livestream Clips):
   Tracks the active speaker's face across a 16:9 clip with EMA smoothing + deadzone
   hysteresis (zero jitter on head nods, smooth pans between speakers/angles), then
   exports a crisp 1080x1920 H.264 MP4 with lossless audio copy via FFmpeg.
"""

from __future__ import annotations

import math
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from cc_config import APP_DIR
from cc_log import log

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite"
MODEL_DIR = APP_DIR / "models" / "mediapipe"
MODEL_PATH = MODEL_DIR / "blaze_face_short_range.tflite"

_LOCK = threading.Lock()
_FACE_STATE: Dict[str, Any] = {
    "loaded": False,
    "detector": None,
    "version": "",
    "load_error": "",
    "load_sec": 0.0,
}


def get_face_status() -> Dict[str, Any]:
    """Return MediaPipe FaceDetector readiness without loading the model."""
    available = False
    version = ""
    reason = ""
    try:
        import cv2  # type: ignore  # noqa: F401
        import mediapipe as mp  # type: ignore
        from mediapipe.tasks.python import vision  # type: ignore  # noqa: F401

        available = True
        version = str(getattr(mp, "__version__", ""))
    except Exception as e:
        reason = str(e)
    model_ready = MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 50_000
    return {
        "available": available,
        "mediapipe_version": version,
        "model_ready": model_ready,
        "model_path": str(MODEL_PATH),
        "loaded": bool(_FACE_STATE["loaded"]),
        "load_sec": round(float(_FACE_STATE["load_sec"] or 0.0), 3),
        "error": _FACE_STATE["load_error"] or reason,
    }


def _ensure_model() -> Path:
    if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 50_000:
        return MODEL_PATH
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MODEL_PATH.with_suffix(".tflite.tmp")
    log.info("MediaPipe: downloading blaze_face_short_range.tflite (224 KB)...")
    urllib.request.urlretrieve(MODEL_URL, str(tmp))
    tmp.replace(MODEL_PATH)
    return MODEL_PATH


def _get_detector(min_confidence: float = 0.45):
    """Thread-safe lazy loader for MediaPipe Tasks FaceDetector."""
    with _LOCK:
        if _FACE_STATE["loaded"] and _FACE_STATE["detector"] is not None:
            return _FACE_STATE["detector"]

        t0 = time.time()
        try:
            import mediapipe as mp  # type: ignore
            from mediapipe.tasks import python as mp_py  # type: ignore
            from mediapipe.tasks.python import vision  # type: ignore

            m_path = _ensure_model()
            base_opts = mp_py.BaseOptions(model_asset_path=str(m_path))
            opts = vision.FaceDetectorOptions(
                base_options=base_opts,
                min_detection_confidence=min_confidence,
            )
            detector = vision.FaceDetector.create_from_options(opts)
            elapsed = time.time() - t0
            _FACE_STATE.update({
                "loaded": True,
                "detector": detector,
                "version": str(getattr(mp, "__version__", "")),
                "load_error": "",
                "load_sec": elapsed,
            })
            log.info("MediaPipe FaceDetector ready in %.3fs", elapsed)
            return detector
        except Exception as e:
            _FACE_STATE["load_error"] = str(e)
            log.warning("MediaPipe FaceDetector load failed: %s", e)
            raise


def detect_faces_in_rgb(rgb_np: np.ndarray) -> List[Dict[str, float]]:
    """Detect faces in an RGB uint8 numpy frame, returning normalized [0..1] boxes sorted by prominence."""
    import mediapipe as mp  # type: ignore

    if rgb_np is None or rgb_np.ndim != 3:
        return []
    h, w, _ = rgb_np.shape
    if w <= 0 or h <= 0:
        return []

    detector = _get_detector()
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb_np))
    with _LOCK:
        res = detector.detect(mp_img)

    faces: List[Dict[str, float]] = []
    for det in (res.detections or []):
        bb = det.bounding_box
        score = float(det.categories[0].score) if det.categories else 0.5
        nx = max(0.0, min(1.0, bb.origin_x / float(w)))
        ny = max(0.0, min(1.0, bb.origin_y / float(h)))
        nw = max(0.0, min(1.0 - nx, bb.width / float(w)))
        nh = max(0.0, min(1.0 - ny, bb.height / float(h)))
        faces.append({
            "x": round(nx, 4),
            "y": round(ny, 4),
            "w": round(nw, 4),
            "h": round(nh, 4),
            "cx": round(nx + nw * 0.5, 4),
            "cy": round(ny + nh * 0.5, 4),
            "area": round(nw * nh, 5),
            "score": round(score, 3),
        })
    faces.sort(key=lambda f: f["area"] * (0.5 + f["score"]), reverse=True)
    return faces


VALID_SPEAKER_FOCUS = ("auto", "left", "right")


def normalize_speaker_focus(raw: Optional[str]) -> str:
    val = str(raw or "auto").strip().lower()
    return val if val in VALID_SPEAKER_FOCUS else "auto"


def _filter_faces_by_focus(faces: List[Dict[str, float]], focus: str) -> List[Dict[str, float]]:
    """Restrict detected faces to the left or right half of a 2-host split-screen when host lock is enabled."""
    if not faces or focus == "auto":
        return faces
    if focus == "left":
        return [f for f in faces if float(f.get("cx", 0.5)) < 0.52]
    if focus == "right":
        return [f for f in faces if float(f.get("cx", 0.5)) > 0.48]
    return faces


def probe_video_speaker_face(
    video_path: str | Path,
    num_samples: int = 6,
    speaker_focus: str = "auto",
) -> Dict[str, Any]:
    """Quickly sample frames across a video (~0.15s) to locate the speaker's face & safe overlay side."""
    import cv2  # type: ignore

    focus = normalize_speaker_focus(speaker_focus)
    default_cx = 0.25 if focus == "left" else (0.75 if focus == "right" else 0.5)
    t0 = time.time()
    p = Path(video_path)
    if not p.is_file():
        return {"detected": False, "cx": default_cx, "speaker_focus": focus, "safe_overlay_side": "right", "error": f"Video not found: {p}"}

    cap = cv2.VideoCapture(str(p))
    if not cap.isOpened():
        # Fallback: probe via ffmpeg frame extraction (handles ProRes / 10-bit HEVC OpenCV may miss)
        return _probe_video_speaker_face_ffmpeg(p, num_samples=num_samples, t0=t0, speaker_focus=focus)

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        dur = (n_frames / fps) if (fps > 0 and n_frames > 0) else 0.0

        fracs = np.linspace(0.08, 0.85, max(2, num_samples))
        detected_boxes: List[Dict[str, float]] = []

        for frac in fracs:
            if n_frames > 10:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(n_frames * float(frac)))
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            # Downscale wide frames to 640px for ultra-fast detection (~1.2ms/frame)
            if bgr.shape[1] > 640:
                sc = 640.0 / float(bgr.shape[1])
                bgr = cv2.resize(bgr, (640, max(1, int(round(bgr.shape[0] * sc)))), interpolation=cv2.INTER_AREA)
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            faces = _filter_faces_by_focus(detect_faces_in_rgb(rgb), focus)
            if faces:
                detected_boxes.append(faces[0])
    finally:
        cap.release()

    elapsed = time.time() - t0
    if not detected_boxes:
        return {
            "detected": False,
            "cx": default_cx,
            "cy": 0.42,
            "speaker_focus": focus,
            "samples": num_samples,
            "hits": 0,
            "safe_overlay_side": "right",
            "video_size": [w, h],
            "duration_sec": round(dur, 2),
            "elapsed_sec": round(elapsed, 3),
        }

    med_cx = float(np.median([b["cx"] for b in detected_boxes]))
    med_cy = float(np.median([b["cy"] for b in detected_boxes]))
    med_w = float(np.median([b["w"] for b in detected_boxes]))
    med_h = float(np.median([b["h"] for b in detected_boxes]))
    med_score = float(np.median([b["score"] for b in detected_boxes]))

    # Place floating transparent overlays on the side with MORE open negative space away from the speaker's face
    if med_cx > 0.56:
        safe_side = "left"
    else:
        safe_side = "right"

    return {
        "detected": True,
        "samples": num_samples,
        "hits": len(detected_boxes),
        "cx": round(med_cx, 4),
        "cy": round(med_cy, 4),
        "w": round(med_w, 4),
        "h": round(med_h, 4),
        "score": round(med_score, 3),
        "safe_overlay_side": safe_side,
        "video_size": [w, h],
        "duration_sec": round(dur, 2),
        "elapsed_sec": round(elapsed, 3),
    }


def _probe_video_speaker_face_ffmpeg(
    video_path: Path,
    num_samples: int,
    t0: float,
    speaker_focus: str = "auto",
) -> Dict[str, Any]:
    """FFmpeg fallback for codecs OpenCV cannot decode directly."""
    import io
    from PIL import Image

    focus = normalize_speaker_focus(speaker_focus)
    default_cx = 0.25 if focus == "left" else (0.75 if focus == "right" else 0.5)

    try:
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration",
             "-of", "default=nw=1", str(video_path)],
            capture_output=True, text=True, timeout=10,
        )
        w, h, dur = 1920, 1080, 0.0
        for line in (pr.stdout or "").splitlines():
            if line.startswith("width="):
                w = int(line.split("=", 1)[1])
            elif line.startswith("height="):
                h = int(line.split("=", 1)[1])
            elif line.startswith("duration="):
                try:
                    dur = float(line.split("=", 1)[1])
                except ValueError:
                    pass
        if dur <= 0.2:
            return {"detected": False, "safe_overlay_side": "right", "error": "Could not probe video"}
        detected_boxes = []
        for frac in np.linspace(0.10, 0.82, max(2, num_samples)):
            ts = dur * float(frac)
            res = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", f"{ts:.2f}", "-i", str(video_path),
                 "-vframes", "1", "-vf", "scale=640:-2", "-f", "image2pipe", "-vcodec", "png", "-"],
                capture_output=True, timeout=10,
            )
            if res.returncode == 0 and res.stdout:
                with Image.open(io.BytesIO(res.stdout)) as im:
                    faces = _filter_faces_by_focus(detect_faces_in_rgb(np.asarray(im.convert("RGB"), dtype=np.uint8)), focus)
                if faces:
                    detected_boxes.append(faces[0])
        elapsed = time.time() - t0
        if not detected_boxes:
            return {"detected": False, "cx": default_cx, "cy": 0.42, "speaker_focus": focus, "samples": num_samples, "hits": 0, "safe_overlay_side": "right", "video_size": [w, h], "duration_sec": round(dur, 2), "elapsed_sec": round(elapsed, 3)}
        med_cx = float(np.median([b["cx"] for b in detected_boxes]))
        med_cy = float(np.median([b["cy"] for b in detected_boxes]))
        return {
            "detected": True,
            "samples": num_samples,
            "hits": len(detected_boxes),
            "cx": round(med_cx, 4),
            "cy": round(med_cy, 4),
            "w": round(float(np.median([b["w"] for b in detected_boxes])), 4),
            "h": round(float(np.median([b["h"] for b in detected_boxes])), 4),
            "score": round(float(np.median([b["score"] for b in detected_boxes])), 3),
            "safe_overlay_side": "left" if med_cx > 0.56 else "right",
            "video_size": [w, h],
            "duration_sec": round(dur, 2),
            "elapsed_sec": round(elapsed, 3),
        }
    except Exception as e:
        return {"detected": False, "safe_overlay_side": "right", "error": str(e)}


def _smooth_crop_track(
    raw_points: List[Tuple[float, float]],
    ema_alpha: float = 0.20,
    deadzone: float = 0.032,
) -> List[Tuple[float, float]]:
    """Smooth normalized horizontal face centers (t, cx) with EMA + deadzone hysteresis."""
    if not raw_points:
        return [(0.0, 0.5)]
    out: List[Tuple[float, float]] = []
    cur = raw_points[0][1]
    for t, target in raw_points:
        diff = target - cur
        if abs(diff) <= deadzone:
            # Stay tripod-locked inside deadzone (eliminates head-nod micro-jitter)
            nxt = cur
        elif abs(diff) >= 0.22:
            # Fast camera cut / speaker switch across split screen -> snap cleanly in 1 step
            nxt = target
        else:
            nxt = cur + ema_alpha * diff
        cur = max(0.0, min(1.0, nxt))
        out.append((round(t, 3), round(cur, 4)))
    return out


def _compress_keyframes(
    track_px: List[Tuple[float, int]],
    min_delta_px: int = 16,
    max_keyframes: int = 44,
) -> List[Tuple[float, int]]:
    """Reduce dense crop x samples into compact piecewise-linear keyframes while preserving steady holds."""
    if len(track_px) <= 1:
        return track_px or [(0.0, 0)]

    kept = [track_px[0]]
    prev_t, prev_x = track_px[0]
    for t, x in track_px[1:-1]:
        if abs(x - kept[-1][1]) >= min_delta_px:
            # Preserve pre-transition hold point so steady segments don't slowly drift before a cut
            if prev_t > kept[-1][0] + 0.45:
                kept.append((prev_t, kept[-1][1]))
            kept.append((t, x))
        prev_t, prev_x = t, x

    end_t, end_x = track_px[-1]
    if abs(end_x - kept[-1][1]) >= min_delta_px:
        if prev_t > kept[-1][0] + 0.45:
            kept.append((prev_t, kept[-1][1]))
        kept.append((end_t, end_x))
    elif len(kept) == 1:
        kept.append((end_t, end_x))

    # Cap total segments for ultra-fast FFmpeg crop expression evaluation
    while len(kept) > max_keyframes:
        best_i = 1
        best_err = 1e9
        for i in range(1, len(kept) - 1):
            err = abs(kept[i][1] - 0.5 * (kept[i - 1][1] + kept[i + 1][1]))
            if err < best_err:
                best_err = err
                best_i = i
        kept.pop(best_i)
    return kept


def _build_ffmpeg_crop_x_expr(keyframes: List[Tuple[float, int]], max_x: int) -> str:
    """Build a compact FFmpeg piecewise-linear `x` expression from (t_sec, x_px) keyframes."""
    if not keyframes:
        return str(max(0, max_x // 2))
    xs = [k[1] for k in keyframes]
    if max(xs) - min(xs) <= 14:
        return str(int(round(float(np.median(xs)))))

    # Nested if(lt(t, t1), lerp, ...) with sharp cut when jump > 160px or smooth glide otherwise
    expr = str(keyframes[-1][1])
    for i in range(len(keyframes) - 2, -1, -1):
        t0, x0 = keyframes[i]
        t1, x1 = keyframes[i + 1]
        dt = max(0.05, t1 - t0)
        if abs(x1 - x0) <= 2:
            seg = str(x0)
        elif abs(x1 - x0) >= 160 and dt <= 0.75:
            # Instant shot switch between split-screen speakers
            seg = str(x0)
        else:
            slope = (x1 - x0) / dt
            seg = f"({x0}+({slope:.2f})*(t-{t0:.2f}))"
        expr = f"if(lt(t,{t1:.2f}),{seg},{expr})"
    return expr


def _extract_mouth_patch(rgb_np: np.ndarray, box: Dict[str, float]) -> Optional[np.ndarray]:
    """Extract a normalized 32x24 grayscale mouth-region patch for ultra-fast active-speaker motion scoring."""
    import cv2  # type: ignore

    h, w = rgb_np.shape[:2]
    x0 = max(0, int((box["x"] + box["w"] * 0.22) * w))
    x1 = min(w, int((box["x"] + box["w"] * 0.78) * w))
    y0 = max(0, int((box["y"] + box["h"] * 0.60) * h))
    y1 = min(h, int((box["y"] + box["h"] * 0.92) * h))
    if (x1 - x0) < 6 or (y1 - y0) < 4:
        return None
    roi = rgb_np[y0:y1, x0:x1]
    gray = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
    patch = cv2.resize(gray, (32, 24), interpolation=cv2.INTER_AREA).astype(np.float32)
    # Zero-mean normalize so global lighting flickers never look like speech
    patch -= float(patch.mean())
    return patch


def _select_active_speaker_face(
    faces: List[Dict[str, float]],
    rgb_np: np.ndarray,
    speaker_tracks: Dict[str, Dict[str, Any]],
    t_sec: float,
    active_slot: Optional[str],
    last_switch_t: float,
    min_hold_sec: float = 1.4,
) -> Tuple[Dict[str, float], Optional[str], float, bool]:
    """Select the active speaking face across multi-host frames via mouth-ROI motion + hold hysteresis.

    Returns (chosen_face, new_active_slot, new_last_switch_t, did_switch).
    """
    if len(faces) == 1:
        f0 = faces[0]
        slot = "L" if f0["cx"] < 0.5 else "R"
        patch = _extract_mouth_patch(rgb_np, f0)
        tr = speaker_tracks.setdefault(slot, {"prev_patch": None, "ema_motion": 0.0, "cx": f0["cx"]})
        if patch is not None and tr["prev_patch"] is not None:
            diff = float(np.mean(np.abs(patch - tr["prev_patch"])))
            tr["ema_motion"] = 0.55 * diff + 0.45 * tr["ema_motion"]
        tr["prev_patch"] = patch
        tr["cx"] = f0["cx"]
        return f0, slot, last_switch_t, False

    # Multi-face frame (e.g. 2-host Bootleg Weekly split-screen): assign top-2 horizontal faces to L / R slots
    top2 = sorted(faces[:2], key=lambda f: f["cx"])
    slot_faces: Dict[str, Dict[str, float]] = {"L": top2[0], "R": top2[1]}
    scores: Dict[str, float] = {}

    for slot, f in slot_faces.items():
        patch = _extract_mouth_patch(rgb_np, f)
        tr = speaker_tracks.setdefault(slot, {"prev_patch": None, "ema_motion": 0.0, "cx": f["cx"]})
        if patch is not None and tr["prev_patch"] is not None and abs(f["cx"] - tr["cx"]) < 0.16:
            diff = float(np.mean(np.abs(patch - tr["prev_patch"])))
            # Cap extreme camera-cut spikes so mouth motion stays in realistic [0..25] band
            diff = min(25.0, diff)
            tr["ema_motion"] = 0.50 * diff + 0.50 * tr["ema_motion"]
        tr["prev_patch"] = patch
        tr["cx"] = f["cx"]
        scores[slot] = float(tr["ema_motion"])

    cur_slot = active_slot if active_slot in slot_faces else max(
        slot_faces.keys(),
        key=lambda s: slot_faces[s]["area"] * (0.6 + slot_faces[s]["score"]),
    )
    other_slot = "R" if cur_slot == "L" else "L"

    # Switch only when the other host's mouth motion clearly dominates & hold window has elapsed
    did_switch = False
    if (
        (t_sec - last_switch_t) >= min_hold_sec
        and scores[other_slot] >= 2.2
        and scores[other_slot] > scores[cur_slot] * 1.35 + 0.6
    ):
        cur_slot = other_slot
        last_switch_t = t_sec
        did_switch = True

    return slot_faces[cur_slot], cur_slot, last_switch_t, did_switch


def track_video_face_crop(
    video_path: str | Path,
    sample_fps: float = 2.5,
    max_duration_sec: Optional[float] = None,
    active_speaker_mode: bool = True,
    speaker_focus: str = "auto",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, Any]:
    """Analyze a 16:9 video with MediaPipe FaceDetector + mouth-motion active-speaker scoring (or locked Left/Right host focus)."""
    import cv2  # type: ignore

    focus = normalize_speaker_focus(speaker_focus)
    t0 = time.time()
    p = Path(video_path)
    if not p.is_file():
        raise FileNotFoundError(f"Video not found: {p}")

    cap = cv2.VideoCapture(str(p))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {p}")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
        src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
        dur = (n_frames / fps) if (fps > 0 and n_frames > 0) else 0.0
        eff_dur = min(dur, float(max_duration_sec)) if max_duration_sec else dur

        # Compute exact 9:16 crop box inside source frame (even dimensions required by H.264)
        crop_h = src_h - (src_h % 2)
        crop_w = int(round(crop_h * 9.0 / 16.0))
        crop_w -= crop_w % 2
        if crop_w > src_w:
            crop_w = src_w - (src_w % 2)
            crop_h = int(round(crop_w * 16.0 / 9.0))
            crop_h = min(src_h - (src_h % 2), crop_h - (crop_h % 2))
        max_x = max(0, src_w - crop_w)
        center_x = max_x // 2

        step_sec = 1.0 / max(0.5, float(sample_fps))
        sample_times = np.arange(0.0, max(0.1, eff_dur), step_sec)
        total_samples = max(1, len(sample_times))

        raw_pts: List[Tuple[float, float]] = []
        raw_boxes: List[Optional[Dict[str, float]]] = []
        last_cx = 0.25 if focus == "left" else (0.75 if focus == "right" else 0.5)
        hits = 0
        multi_face_hits = 0
        speaker_switches = 0
        speaker_tracks: Dict[str, Dict[str, Any]] = {}
        active_slot: Optional[str] = None
        last_switch_t = -10.0

        for idx, t_sec in enumerate(sample_times):
            cap.set(cv2.CAP_PROP_POS_MSEC, float(t_sec) * 1000.0)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                continue
            if bgr.shape[1] > 640:
                sc = 640.0 / float(bgr.shape[1])
                bgr = cv2.resize(bgr, (640, max(1, int(round(bgr.shape[0] * sc)))), interpolation=cv2.INTER_AREA)
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            all_faces = detect_faces_in_rgb(rgb)
            if len(all_faces) >= 2:
                multi_face_hits += 1
            faces = _filter_faces_by_focus(all_faces, focus)
            if faces:
                hits += 1
                if active_speaker_mode and focus == "auto":
                    best, active_slot, last_switch_t, did_sw = _select_active_speaker_face(
                        faces, rgb, speaker_tracks, float(t_sec), active_slot, last_switch_t
                    )
                    if did_sw:
                        speaker_switches += 1
                else:
                    best = max(
                        faces,
                        key=lambda f: (f["area"] * (0.6 + f["score"])) * (1.25 if abs(f["cx"] - last_cx) < 0.18 else 1.0),
                    )
                last_cx = best["cx"]
                raw_pts.append((float(t_sec), best["cx"]))
                raw_boxes.append(best)
            else:
                raw_pts.append((float(t_sec), last_cx))
                raw_boxes.append(None)

            if progress_cb and (idx % 10 == 0 or idx == total_samples - 1):
                progress_cb(50.0 * (idx + 1) / total_samples, f"Tracking active speaker ({idx + 1}/{total_samples})…")
    finally:
        cap.release()

    # Clamp crop strictly inside chosen half on split-screen when speaker_focus is 'left' or 'right'
    half_w = src_w // 2
    if focus == "left" and crop_w <= half_w:
        min_x_bound, max_x_bound = 0, max(0, half_w - crop_w)
    elif focus == "right" and crop_w <= half_w:
        min_x_bound, max_x_bound = min(max_x, half_w), max_x
    else:
        min_x_bound, max_x_bound = 0, max_x

    smoothed = _smooth_crop_track(raw_pts)
    track_px: List[Tuple[float, int]] = []
    for t_s, cx_norm in smoothed:
        x_px = int(round(cx_norm * src_w - crop_w * 0.5))
        x_px = max(min_x_bound, min(max_x_bound, x_px))
        track_px.append((t_s, x_px))

    keyframes = _compress_keyframes(track_px)
    x_expr = _build_ffmpeg_crop_x_expr(keyframes, max_x=max_x)
    xs = [x for _, x in track_px] or [center_x]
    mean_x = int(round(float(np.mean(xs))))
    max_shift_from_center = int(max(abs(x - center_x) for x in xs))
    multi_face_pct = round(100.0 * multi_face_hits / max(1, len(raw_pts)), 1)

    return {
        "video_size": [src_w, src_h],
        "duration_sec": round(eff_dur, 2),
        "crop_size": [crop_w, crop_h],
        "max_x": max_x,
        "static_center_x": center_x,
        "tracked_mean_x": mean_x,
        "max_shift_from_center_px": max_shift_from_center,
        "frames_analyzed": len(raw_pts),
        "faces_detected": hits,
        "faces_detected_pct": round(100.0 * hits / max(1, len(raw_pts)), 1),
        "multi_face_pct": multi_face_pct,
        "is_multi_host": multi_face_pct >= 35.0,
        "speaker_focus": focus,
        "speaker_switches": speaker_switches,
        "keyframes": keyframes,
        "crop_x_expr": x_expr,
        "sample_boxes": raw_boxes,
        "track_elapsed_sec": round(time.time() - t0, 3),
    }


def reframe_video_to_916(
    src_path: str | Path,
    out_path: str | Path,
    sample_fps: float = 2.5,
    out_w: int = 1080,
    out_h: int = 1920,
    max_duration_sec: Optional[float] = None,
    layout: str = "active_speaker",
    speaker_focus: str = "auto",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, Any]:
    """Export a 16:9 clip as a face-tracked 1080x1920 9:16 vertical Short MP4 via MediaPipe + FFmpeg.

    `layout`:
      - `'active_speaker'` (default): Mouth-motion active-speaker 9:16 crop tracking
      - `'dual_host_stack'`: Top/bottom stacked 2-host split-screen framed in Royal Navy
    """
    t0 = time.time()
    src = Path(src_path)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    if str(layout or "").strip().lower() == "dual_host_stack":
        import cc_short_video as sv

        if progress_cb:
            progress_cb(25.0, "Building 2-host stacked 9:16 split-screen…")
        sv._build_dual_host_stack_video(src, out)
        if progress_cb:
            progress_cb(100.0, "2-host stacked 9:16 Short ready!")
        return {
            "ok": True,
            "engine": "mediapipe-dual-host-stack",
            "output_path": str(out),
            "output_size": [out_w, out_h],
            "layout": "dual_host_stack",
            "elapsed_sec": round(time.time() - t0, 2),
            "file_size_mb": round(out.stat().st_size / (1024 * 1024), 2),
        }

    track = track_video_face_crop(
        src,
        sample_fps=sample_fps,
        max_duration_sec=max_duration_sec,
        active_speaker_mode=(normalize_speaker_focus(speaker_focus) == "auto"),
        speaker_focus=speaker_focus,
        progress_cb=progress_cb,
    )
    cw, ch = track["crop_size"]
    x_expr = track["crop_x_expr"]

    if progress_cb:
        progress_cb(55.0, "Rendering 1080×1920 vertical Short (H.264)…")

    vf = f"crop={cw}:{ch}:'{x_expr}':0,scale={out_w}:{out_h}:flags=lanczos,setsar=1"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src),
    ]
    if max_duration_sec:
        cmd += ["-t", f"{float(max_duration_sec):.2f}"]
    cmd += [
        "-vf", vf,
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-movflags", "+faststart",
        str(out),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out.is_file():
        raise RuntimeError(f"FFmpeg 9:16 export failed: {(res.stderr or '')[:300]}")

    if progress_cb:
        progress_cb(100.0, "9:16 vertical Short ready!")

    total_sec = time.time() - t0
    return {
        "ok": True,
        "engine": "mediapipe-blazeface-916",
        "output_path": str(out),
        "output_size": [out_w, out_h],
        "crop_size": [cw, ch],
        "static_center_x": track["static_center_x"],
        "tracked_mean_x": track["tracked_mean_x"],
        "max_shift_from_center_px": track["max_shift_from_center_px"],
        "faces_detected_pct": track["faces_detected_pct"],
        "multi_face_pct": track["multi_face_pct"],
        "is_multi_host": track["is_multi_host"],
        "speaker_switches": track["speaker_switches"],
        "keyframes_count": len(track["keyframes"]),
        "track_elapsed_sec": track["track_elapsed_sec"],
        "elapsed_sec": round(total_sec, 2),
        "file_size_mb": round(out.stat().st_size / (1024 * 1024), 2),
    }
