"""SAM 2.1 Local Subject Cutout Engine (Apple Silicon MPS GPU Accelerated).

Uses Meta's official `facebook/sam2.1-hiera-small` built natively into `transformers`
running on PyTorch MPS (Apple Silicon GPU) for studio-grade transparent PNG cutouts
of headshots, CEO portraits, and foreground props (~0.35-0.5s warm on M4 Max, $0 local).

Designed to be 100% additive and non-destructive:
- Lazy-loads model on first cutout request (zero ClipCutter startup latency)
- Falls back gracefully if model/MPS is unavailable
- Supports both 0-click automatic portrait/object cutouts AND interactive point refinement
"""

from __future__ import annotations

import io
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

from cc_log import log

DEFAULT_SAM2_MODEL_ID = "facebook/sam2.1-hiera-small"

_LOCK = threading.Lock()
_SAM2_STATE: Dict[str, Any] = {
    "loaded": False,
    "model_id": DEFAULT_SAM2_MODEL_ID,
    "device": "",
    "model": None,
    "processor": None,
    "load_error": "",
    "load_sec": 0.0,
}


def get_cutout_status() -> Dict[str, Any]:
    """Return current SAM 2 engine readiness without triggering a heavy model download."""
    available = False
    mps = False
    reason = ""
    try:
        import torch  # type: ignore
        import torchvision  # type: ignore  # noqa: F401
        from transformers import Sam2Model, Sam2Processor  # type: ignore  # noqa: F401

        available = True
        mps = bool(torch.backends.mps.is_available())
    except Exception as e:
        reason = str(e)
    return {
        "available": available,
        "loaded": bool(_SAM2_STATE["loaded"]),
        "model_id": _SAM2_STATE["model_id"],
        "device": _SAM2_STATE["device"] or ("mps" if mps else "cpu"),
        "mps_available": mps,
        "load_sec": round(float(_SAM2_STATE["load_sec"] or 0.0), 2),
        "error": _SAM2_STATE["load_error"] or reason,
    }


def _get_sam2(model_id: str = DEFAULT_SAM2_MODEL_ID):
    """Thread-safe lazy loader for SAM 2.1 on Apple Silicon MPS (or CPU fallback)."""
    with _LOCK:
        if _SAM2_STATE["loaded"] and _SAM2_STATE["model"] is not None and _SAM2_STATE["model_id"] == model_id:
            return _SAM2_STATE["model"], _SAM2_STATE["processor"], _SAM2_STATE["device"]

        t0 = time.time()
        try:
            import torch  # type: ignore
            from transformers import Sam2Model, Sam2Processor  # type: ignore

            device = "mps" if torch.backends.mps.is_available() else "cpu"
            log.info("SAM 2: loading %s on %s...", model_id, device)
            processor = Sam2Processor.from_pretrained(model_id)
            model = Sam2Model.from_pretrained(model_id).to(device).eval()
            elapsed = time.time() - t0
            _SAM2_STATE.update({
                "loaded": True,
                "model_id": model_id,
                "device": device,
                "model": model,
                "processor": processor,
                "load_error": "",
                "load_sec": elapsed,
            })
            log.info("SAM 2: ready on %s in %.2fs", device, elapsed)
            return model, processor, device
        except Exception as e:
            _SAM2_STATE["load_error"] = str(e)
            log.warning("SAM 2 load failed: %s", e)
            raise


def image_has_transparency(img_or_path: Any, min_transparent_ratio: float = 0.03) -> bool:
    """Return True if an image already has meaningful alpha transparency (>3% transparent pixels)."""
    try:
        if isinstance(img_or_path, (str, Path)):
            p = Path(img_or_path)
            if not p.is_file():
                return False
            with Image.open(p) as im:
                if im.mode not in ("RGBA", "LA", "PA"):
                    return False
                rgba = im.convert("RGBA")
        else:
            im = img_or_path
            if im.mode not in ("RGBA", "LA", "PA"):
                return False
            rgba = im.convert("RGBA")
        # Fast downsample check
        rgba.thumbnail((256, 256))
        alpha = np.asarray(rgba.getchannel("A"), dtype=np.uint8)
        return float((alpha < 240).mean()) >= min_transparent_ratio
    except Exception:
        return False


def _detect_auto_mode(work: Image.Image) -> str:
    """Distinguish a floating centered object/logo from a portrait bust touching the bottom edge."""
    w, h = work.size
    aspect = w / float(max(1, h))
    small = np.asarray(work.resize((96, 96), Image.BILINEAR), dtype=np.float32)

    # Sample top corners (background reference), bottom-center strip, and center subject
    top_corners = np.concatenate([
        small[:8, :8].reshape(-1, 3),
        small[:8, -8:].reshape(-1, 3),
    ], axis=0)
    top_bg = np.median(top_corners, axis=0)

    bot_row = small[-6:, :, :].reshape(-1, 3)
    bot_center = small[-10:, 28:68, :].reshape(-1, 3)
    center_box = small[30:66, 30:66, :].reshape(-1, 3)

    bot_row_dist = float(np.linalg.norm(np.median(bot_row, axis=0) - top_bg))
    bot_row_std = float(np.std(bot_row))
    bot_center_dist = float(np.linalg.norm(np.median(bot_center, axis=0) - top_bg))
    center_dist = float(np.linalg.norm(np.median(center_box, axis=0) - top_bg))

    # If the bottom edge is uniform background matching the top corners while center differs,
    # the subject is floating (e.g. product, GPU, icon, logo) rather than a bust touching the bottom.
    if (bot_row_dist < 20.0 and bot_row_std < 18.0 and center_dist > 18.0) or (
        bot_center_dist < 16.0 and center_dist > 24.0
    ):
        return "object"
    return "portrait" if aspect <= 1.25 else "wide_portrait"


def _trim_rgba(im: Image.Image, pad: int = 4) -> Image.Image:
    """Crop empty transparent margins cleanly while preserving a tiny breathing border."""
    rgba = im.convert("RGBA")
    alpha = rgba.getchannel("A")
    bbox = alpha.point(lambda a: 255 if a > 12 else 0).getbbox()
    if not bbox:
        return rgba
    w, h = rgba.size
    x0 = max(0, bbox[0] - pad)
    y0 = max(0, bbox[1] - pad)
    x1 = min(w, bbox[2] + pad)
    y1 = min(h, bbox[3] + pad)
    return rgba.crop((x0, y0, x1, y1))


def _norm_points(raw_pts: Optional[List[Any]], w: int, h: int) -> List[List[int]]:
    """Convert normalized (0..1) or pixel (x, y) coordinates into integer pixel pairs."""
    out: List[List[int]] = []
    for pt in (raw_pts or []):
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            continue
        try:
            fx, fy = float(pt[0]), float(pt[1])
        except (TypeError, ValueError):
            continue
        px = int(round(fx * w)) if 0.0 <= fx <= 1.0 else int(round(fx))
        py = int(round(fy * h)) if 0.0 <= fy <= 1.0 else int(round(fy))
        out.append([max(0, min(w - 1, px)), max(0, min(h - 1, py))])
    return out


def sam2_cutout_pil(
    image: Image.Image,
    mode: str = "auto",
    include_points: Optional[List[Any]] = None,
    exclude_points: Optional[List[Any]] = None,
    box: Optional[List[float]] = None,
    trim: bool = True,
    max_side: int = 1600,
) -> Tuple[Image.Image, Dict[str, Any]]:
    """Segment the primary subject using SAM 2.1 on M4 Max MPS GPU and return (RGBA_Image, meta)."""
    import torch  # type: ignore
    from scipy import ndimage  # type: ignore

    model, processor, device = _get_sam2()

    rgb = image.convert("RGB")
    orig_w, orig_h = rgb.size
    work = rgb
    if max(orig_w, orig_h) > max_side:
        scale = max_side / float(max(orig_w, orig_h))
        work = rgb.resize((max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))), Image.LANCZOS)
    w, h = work.size
    aspect = w / float(max(1, h))

    inc_pts = _norm_points(include_points, w, h)
    exc_pts = _norm_points(exclude_points, w, h)
    has_manual_prompt = bool(inc_pts or exc_pts or (isinstance(box, (list, tuple)) and len(box) == 4))

    if has_manual_prompt:
        input_boxes = None
        if isinstance(box, (list, tuple)) and len(box) == 4:
            bx = [float(v) for v in box]
            if all(0.0 <= v <= 1.0 for v in bx):
                bx = [bx[0] * w, bx[1] * h, bx[2] * w, bx[3] * h]
            input_boxes = [[[int(round(bx[0])), int(round(bx[1])), int(round(bx[2])), int(round(bx[3]))]]]
        pts = inc_pts + exc_pts
        lbls = ([1] * len(inc_pts)) + ([0] * len(exc_pts))
        if not pts:
            # Box-only prompt: add box center as positive guide
            b = input_boxes[0][0]
            pts = [[(b[0] + b[2]) // 2, (b[1] + b[3]) // 2]]
            lbls = [1]
        eff_mode = "interactive"
    else:
        eff_mode = (mode or "auto").strip().lower()
        if eff_mode == "auto":
            eff_mode = _detect_auto_mode(work)

        if eff_mode == "portrait":
            # Tight portrait headshot / CEO photo: cover head + chest + both shoulders, exclude top corners
            input_boxes = [[[int(w * 0.02), int(h * 0.02), int(w * 0.98), int(h * 0.995)]]]
            pts = [
                [int(w * 0.50), int(h * 0.35)],
                [int(w * 0.50), int(h * 0.78)],
                [int(w * 0.26), int(h * 0.86)],
                [int(w * 0.74), int(h * 0.86)],
                [int(w * 0.03), int(h * 0.04)],
                [int(w * 0.97), int(h * 0.04)],
            ]
            lbls = [1, 1, 1, 1, 0, 0]
        elif eff_mode == "wide_portrait":
            # 16:9 camera frame or horizontal CEO interview still
            input_boxes = [[[int(w * 0.16), int(h * 0.03), int(w * 0.84), int(h * 0.995)]]]
            pts = [
                [int(w * 0.50), int(h * 0.36)],
                [int(w * 0.50), int(h * 0.74)],
                [int(w * 0.36), int(h * 0.86)],
                [int(w * 0.64), int(h * 0.86)],
                [int(w * 0.04), int(h * 0.08)],
                [int(w * 0.96), int(h * 0.08)],
                [int(w * 0.04), int(h * 0.85)],
                [int(w * 0.96), int(h * 0.85)],
            ]
            lbls = [1, 1, 1, 1, 0, 0, 0, 0]
        else:
            # General floating foreground object (product, GPU, rocket, icon)
            input_boxes = [[[int(w * 0.06), int(h * 0.06), int(w * 0.94), int(h * 0.94)]]]
            pts = [
                [int(w * 0.50), int(h * 0.50)],
                [int(w * 0.03), int(h * 0.03)],
                [int(w * 0.97), int(h * 0.03)],
                [int(w * 0.03), int(h * 0.97)],
                [int(w * 0.97), int(h * 0.97)],
                [int(w * 0.50), int(h * 0.03)],
                [int(w * 0.50), int(h * 0.97)],
            ]
            lbls = [1, 0, 0, 0, 0, 0, 0]

    t0 = time.time()
    proc_kwargs: Dict[str, Any] = {
        "images": work,
        "input_points": [[pts]],
        "input_labels": [[lbls]],
        "return_tensors": "pt",
    }
    if input_boxes is not None:
        proc_kwargs["input_boxes"] = input_boxes

    inputs = processor(**proc_kwargs).to(device)
    with torch.no_grad():
        outputs = model(**inputs)

    soft_masks = processor.post_process_masks(
        outputs.pred_masks.cpu(), inputs["original_sizes"], binarize=False
    )[0]
    scores = outputs.iou_scores.cpu()[0, 0]

    candidates = []
    for idx in range(soft_masks.shape[1]):
        m_prob = torch.sigmoid(soft_masks[0, idx]).numpy()
        cov = float((m_prob > 0.5).mean())
        candidates.append((idx, float(scores[idx]), cov, m_prob))

    max_iou = max(c[1] for c in candidates)
    if has_manual_prompt:
        chosen = max(candidates, key=lambda c: c[1])
    else:
        # Prefer whole-person / whole-object granularity among masks near top IoU (avoids face-only partial masks!)
        near_top = [c for c in candidates if c[1] >= max_iou - 0.12 and c[2] <= 0.94]
        chosen = max(near_top or candidates, key=lambda c: c[2])

    m_prob = chosen[3]
    binary = m_prob > 0.45
    binary = ndimage.binary_fill_holes(binary)

    # Keep the dominant subject component (+ any substantial secondary part >= 8% of primary)
    labeled, ncomp = ndimage.label(binary)
    if ncomp > 1:
        sizes = np.asarray(ndimage.sum(binary, labeled, range(1, ncomp + 1)), dtype=np.float64)
        max_sz = float(sizes.max()) if sizes.size else 0.0
        keep_ids = [i + 1 for i, sz in enumerate(sizes) if sz >= max_sz * 0.08]
        binary = np.isin(labeled, keep_ids)

    # Soft probability alpha edge without haloing or interior holes
    alpha_f = np.where(binary, np.clip(m_prob * 1.15, 0.88, 1.0), np.clip(m_prob * 0.35, 0.0, 0.20))
    alpha_u8 = (np.clip(alpha_f, 0.0, 1.0) * 255.0).astype(np.uint8)
    alpha_im = Image.fromarray(alpha_u8, mode="L").filter(ImageFilter.GaussianBlur(radius=0.75))

    rgba = work.convert("RGBA")
    rgba.putalpha(alpha_im)
    if trim:
        rgba = _trim_rgba(rgba, pad=4)

    elapsed = time.time() - t0
    meta = {
        "engine": "sam2.1-hiera-small",
        "device": device,
        "mode": eff_mode,
        "iou": round(chosen[1], 4),
        "fg_pct": round(float(binary.mean()) * 100.0, 1),
        "elapsed_sec": round(elapsed, 3),
        "input_size": [orig_w, orig_h],
        "output_size": list(rgba.size),
    }
    return rgba, meta


def cutout_image_bytes(
    image_bytes: bytes,
    mode: str = "auto",
    include_points: Optional[List[Any]] = None,
    exclude_points: Optional[List[Any]] = None,
    box: Optional[List[float]] = None,
    trim: bool = True,
) -> Tuple[bytes, Dict[str, Any]]:
    """Run SAM 2.1 on raw image bytes and return (PNG_bytes, meta)."""
    with Image.open(io.BytesIO(image_bytes)) as im:
        rgba, meta = sam2_cutout_pil(
            im,
            mode=mode,
            include_points=include_points,
            exclude_points=exclude_points,
            box=box,
            trim=trim,
        )
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    return buf.getvalue(), meta


def cutout_image_file(
    src_path: str | Path,
    dest_path: str | Path,
    mode: str = "auto",
    include_points: Optional[List[Any]] = None,
    exclude_points: Optional[List[Any]] = None,
    box: Optional[List[float]] = None,
    trim: bool = True,
) -> Dict[str, Any]:
    """Run SAM 2.1 on a local image file and save a transparent PNG to dest_path."""
    with Image.open(src_path) as im:
        rgba, meta = sam2_cutout_pil(
            im,
            mode=mode,
            include_points=include_points,
            exclude_points=exclude_points,
            box=box,
            trim=trim,
        )
    out_p = Path(dest_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(out_p, format="PNG")
    meta["output_path"] = str(out_p)
    return meta
