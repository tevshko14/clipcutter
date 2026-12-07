"""Real-ESRGAN 4x Local AI Super-Resolution Engine (Native Apple Silicon MPS GPU).

Implements xinntao/Real-ESRGAN's official `RRDBNet` architecture directly in
PyTorch (`torch 2.11.0` on MPS GPU) using the official `RealESRGAN_x4plus.pth`
weights (~64 MB), with ZERO `basicsr` / Python 3.12 dependency conflicts.

Key features:
- Lazy-loaded on first upscale request (0s ClipCutter startup overhead)
- Seamless tiled inference (handles both tiny 250px CEO crops & 1080p Fiscal.ai charts)
- Full RGBA alpha-channel preservation with edge-bleed protection (safe on SAM 2 cutouts!)
- Supports `scale=2` (4x SR -> crisp 2x downscale) and `scale=4` (full 4x SR, capped at 4K)
- 100% non-destructive (never modifies source files in place unless explicitly requested)
"""

from __future__ import annotations

import io
import math
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image, ImageFilter

from cc_config import APP_DIR
from cc_log import log

WEIGHTS_URL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth"
WEIGHTS_DIR = APP_DIR / "models" / "realesrgan"
WEIGHTS_PATH = WEIGHTS_DIR / "RealESRGAN_x4plus.pth"

_LOCK = threading.Lock()
_UPSCALE_STATE: Dict[str, Any] = {
    "loaded": False,
    "model_id": "RealESRGAN_x4plus",
    "device": "",
    "dtype": "",
    "model": None,
    "load_error": "",
    "load_sec": 0.0,
}


def get_upscale_status() -> Dict[str, Any]:
    """Return Real-ESRGAN MPS readiness without triggering a model load or download."""
    available = False
    mps = False
    reason = ""
    try:
        import torch  # type: ignore

        available = True
        mps = bool(torch.backends.mps.is_available())
    except Exception as e:
        reason = str(e)
    weights_ready = WEIGHTS_PATH.is_file() and WEIGHTS_PATH.stat().st_size > 10_000_000
    return {
        "available": available,
        "weights_ready": weights_ready,
        "weights_path": str(WEIGHTS_PATH),
        "loaded": bool(_UPSCALE_STATE["loaded"]),
        "model_id": _UPSCALE_STATE["model_id"],
        "device": _UPSCALE_STATE["device"] or ("mps" if mps else "cpu"),
        "mps_available": mps,
        "load_sec": round(float(_UPSCALE_STATE["load_sec"] or 0.0), 2),
        "error": _UPSCALE_STATE["load_error"] or reason,
    }


def _build_rrdbnet():
    """Construct the exact RealESRGAN_x4plus RRDBNet(3, 3, 64, 23, 32, scale=4) architecture."""
    import torch  # type: ignore
    import torch.nn as nn  # type: ignore
    import torch.nn.functional as F  # type: ignore

    class ResidualDenseBlock(nn.Module):
        def __init__(self, num_feat: int = 64, num_grow_ch: int = 32):
            super().__init__()
            self.conv1 = nn.Conv2d(num_feat, num_grow_ch, 3, 1, 1)
            self.conv2 = nn.Conv2d(num_feat + num_grow_ch, num_grow_ch, 3, 1, 1)
            self.conv3 = nn.Conv2d(num_feat + 2 * num_grow_ch, num_grow_ch, 3, 1, 1)
            self.conv4 = nn.Conv2d(num_feat + 3 * num_grow_ch, num_grow_ch, 3, 1, 1)
            self.conv5 = nn.Conv2d(num_feat + 4 * num_grow_ch, num_feat, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

        def forward(self, x):
            x1 = self.lrelu(self.conv1(x))
            x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
            x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
            x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
            x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
            return x5 * 0.2 + x

    class RRDB(nn.Module):
        def __init__(self, num_feat: int = 64, num_grow_ch: int = 32):
            super().__init__()
            self.rdb1 = ResidualDenseBlock(num_feat, num_grow_ch)
            self.rdb2 = ResidualDenseBlock(num_feat, num_grow_ch)
            self.rdb3 = ResidualDenseBlock(num_feat, num_grow_ch)

        def forward(self, x):
            out = self.rdb1(x)
            out = self.rdb2(out)
            out = self.rdb3(out)
            return out * 0.2 + x

    class RRDBNet(nn.Module):
        def __init__(self, num_in_ch=3, num_out_ch=3, num_feat=64, num_block=23, num_grow_ch=32):
            super().__init__()
            self.conv_first = nn.Conv2d(num_in_ch, num_feat, 3, 1, 1)
            self.body = nn.Sequential(*[RRDB(num_feat, num_grow_ch) for _ in range(num_block)])
            self.conv_body = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_up1 = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_up2 = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_hr = nn.Conv2d(num_feat, num_feat, 3, 1, 1)
            self.conv_last = nn.Conv2d(num_feat, num_out_ch, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

        def forward(self, x):
            feat = self.conv_first(x)
            body_feat = self.conv_body(self.body(feat))
            feat = feat + body_feat
            feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
            feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
            out = self.conv_last(self.lrelu(self.conv_hr(feat)))
            return out

    return RRDBNet()


def _ensure_weights() -> Path:
    """Ensure RealESRGAN_x4plus.pth exists in ~/.clipcutter/models/realesrgan/."""
    if WEIGHTS_PATH.is_file() and WEIGHTS_PATH.stat().st_size > 10_000_000:
        return WEIGHTS_PATH
    WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = WEIGHTS_PATH.with_suffix(".pth.tmp")
    log.info("Real-ESRGAN: downloading RealESRGAN_x4plus.pth (~64 MB)...")
    urllib.request.urlretrieve(WEIGHTS_URL, str(tmp))
    tmp.replace(WEIGHTS_PATH)
    return WEIGHTS_PATH


def _get_upscaler():
    """Thread-safe lazy loader for RealESRGAN_x4plus on Apple Silicon MPS GPU."""
    with _LOCK:
        if _UPSCALE_STATE["loaded"] and _UPSCALE_STATE["model"] is not None:
            return _UPSCALE_STATE["model"], _UPSCALE_STATE["device"], _UPSCALE_STATE["dtype"]

        t0 = time.time()
        try:
            import torch  # type: ignore

            w_path = _ensure_weights()
            device = "mps" if torch.backends.mps.is_available() else "cpu"
            use_half = device == "mps"
            dtype = torch.float16 if use_half else torch.float32

            log.info("Real-ESRGAN: loading %s on %s (%s)...", w_path.name, device, "fp16" if use_half else "fp32")
            model = _build_rrdbnet()
            ckpt = torch.load(str(w_path), map_location="cpu", weights_only=True)
            state_dict = ckpt.get("params_ema") or ckpt.get("params") or ckpt
            model.load_state_dict(state_dict, strict=True)
            model = model.to(device=device, dtype=dtype).eval()

            elapsed = time.time() - t0
            _UPSCALE_STATE.update({
                "loaded": True,
                "device": device,
                "dtype": dtype,
                "model": model,
                "load_error": "",
                "load_sec": elapsed,
            })
            log.info("Real-ESRGAN: ready on %s in %.2fs", device, elapsed)
            return model, device, dtype
        except Exception as e:
            _UPSCALE_STATE["load_error"] = str(e)
            log.warning("Real-ESRGAN load failed: %s", e)
            raise


def _inpaint_transparent_edges(rgba: Image.Image) -> Image.Image:
    """Fill fully transparent RGB pixels with nearest opaque color to prevent halo fringes during 4x SR."""
    arr = np.asarray(rgba, dtype=np.uint8).copy()
    alpha = arr[:, :, 3]
    if bool((alpha == 255).all()):
        return rgba.convert("RGB")
    from scipy import ndimage  # type: ignore

    mask = alpha < 8
    if not bool(mask.any()) or bool(mask.all()):
        return rgba.convert("RGB")
    _, inds = ndimage.distance_transform_edt(mask, return_indices=True)
    rgb = arr[:, :, :3]
    rgb[mask] = rgb[inds[0][mask], inds[1][mask]]
    return Image.fromarray(rgb, mode="RGB")


def _run_rrdb_tiled(
    rgb_im: Image.Image,
    model,
    device: str,
    dtype,
    tile_size: int = 384,
    tile_pad: int = 16,
) -> Image.Image:
    """Run 4x Real-ESRGAN seamlessly across tiled regions (or single pass for small images)."""
    import torch  # type: ignore

    arr = np.asarray(rgb_im, dtype=np.float32) / 255.0  # H, W, 3
    h, w, _ = arr.shape
    scale = 4

    # Single-pass fast path when image fits inside one tile
    if w <= tile_size and h <= tile_size:
        t_in = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0).to(device=device, dtype=dtype)
        with torch.no_grad():
            t_out = model(t_in).float().clamp_(0.0, 1.0)[0].cpu().numpy()
        out_u8 = (t_out.transpose(1, 2, 0) * 255.0).round().astype(np.uint8)
        return Image.fromarray(out_u8, mode="RGB")

    out = np.zeros((h * scale, w * scale, 3), dtype=np.float32)
    tiles_x = math.ceil(w / tile_size)
    tiles_y = math.ceil(h / tile_size)

    for ty in range(tiles_y):
        for tx in range(tiles_x):
            ofs_x = tx * tile_size
            ofs_y = ty * tile_size
            in_x0 = ofs_x
            in_x1 = min(ofs_x + tile_size, w)
            in_y0 = ofs_y
            in_y1 = min(ofs_y + tile_size, h)

            pad_x0 = max(in_x0 - tile_pad, 0)
            pad_x1 = min(in_x1 + tile_pad, w)
            pad_y0 = max(in_y0 - tile_pad, 0)
            pad_y1 = min(in_y1 + tile_pad, h)

            tile_np = arr[pad_y0:pad_y1, pad_x0:pad_x1, :]
            t_in = torch.from_numpy(tile_np.transpose(2, 0, 1)).unsqueeze(0).to(device=device, dtype=dtype)
            with torch.no_grad():
                t_out = model(t_in).float().clamp_(0.0, 1.0)[0].cpu().numpy().transpose(1, 2, 0)

            crop_x0 = (in_x0 - pad_x0) * scale
            crop_x1 = (in_x1 - pad_x0) * scale
            crop_y0 = (in_y0 - pad_y0) * scale
            crop_y1 = (in_y1 - pad_y0) * scale

            out[in_y0 * scale:in_y1 * scale, in_x0 * scale:in_x1 * scale, :] = t_out[crop_y0:crop_y1, crop_x0:crop_x1, :]

    out_u8 = (out * 255.0).round().astype(np.uint8)
    return Image.fromarray(out_u8, mode="RGB")


def upscale_pil(
    image: Image.Image,
    scale: int = 4,
    max_output_side: int = 3840,
    tile_size: int = 384,
) -> Tuple[Image.Image, Dict[str, Any]]:
    """Super-resolve an RGB or RGBA PIL image via RealESRGAN_x4plus on Apple Silicon MPS.

    Args:
        image: Input PIL image (RGB or RGBA).
        scale: Target output scale factor (2 or 4).
        max_output_side: Caps the longest output edge (default 3840 = 4K UHD) to keep assets snappy.
        tile_size: Tile size for seamless inference on larger frames.
    """
    t0 = time.time()
    req_scale = 2 if int(scale) <= 2 else 4
    orig_w, orig_h = image.size
    has_alpha = image.mode in ("RGBA", "LA", "PA")

    # Prevent absurd input sizes from blowing RAM before 4x SR
    work = image
    max_in = max(64, max_output_side // 2)  # <= 1920px input max
    if max(orig_w, orig_h) > max_in:
        ratio = max_in / float(max(orig_w, orig_h))
        work = image.resize((max(1, int(round(orig_w * ratio))), max(1, int(round(orig_h * ratio)))), Image.LANCZOS)

    if has_alpha:
        rgba = work.convert("RGBA")
        alpha_ch = rgba.getchannel("A")
        rgb_in = _inpaint_transparent_edges(rgba)
    else:
        alpha_ch = None
        rgb_in = work.convert("RGB")

    model, device, dtype = _get_upscaler()
    sr_rgb = _run_rrdb_tiled(rgb_in, model, device, dtype, tile_size=tile_size)

    # Target output dimensions (respecting req_scale & max_output_side)
    target_w = int(round(orig_w * req_scale))
    target_h = int(round(orig_h * req_scale))
    if max(target_w, target_h) > max_output_side:
        cap_ratio = max_output_side / float(max(target_w, target_h))
        target_w = max(1, int(round(target_w * cap_ratio)))
        target_h = max(1, int(round(target_h * cap_ratio)))

    if sr_rgb.size != (target_w, target_h):
        sr_rgb = sr_rgb.resize((target_w, target_h), Image.LANCZOS)

    if alpha_ch is not None:
        sr_alpha = alpha_ch.resize((target_w, target_h), Image.LANCZOS)
        # Gentle sharpen on upscaled alpha boundary so cutouts remain razor-crisp
        sr_alpha = sr_alpha.filter(ImageFilter.UnsharpMask(radius=1.0, percent=110, threshold=2))
        out_im = sr_rgb.convert("RGBA")
        out_im.putalpha(sr_alpha)
    else:
        out_im = sr_rgb

    elapsed = time.time() - t0
    meta = {
        "engine": "RealESRGAN_x4plus",
        "device": device,
        "scale": req_scale,
        "preserved_alpha": bool(has_alpha),
        "input_size": [orig_w, orig_h],
        "output_size": list(out_im.size),
        "elapsed_sec": round(elapsed, 3),
    }
    return out_im, meta


def upscale_image_bytes(
    image_bytes: bytes,
    scale: int = 4,
    max_output_side: int = 3840,
) -> Tuple[bytes, Dict[str, Any]]:
    """Run Real-ESRGAN on raw image bytes and return (PNG_bytes, meta)."""
    with Image.open(io.BytesIO(image_bytes)) as im:
        out_im, meta = upscale_pil(im, scale=scale, max_output_side=max_output_side)
    buf = io.BytesIO()
    out_im.save(buf, format="PNG")
    return buf.getvalue(), meta


def upscale_image_file(
    src_path: str | Path,
    dest_path: str | Path,
    scale: int = 4,
    max_output_side: int = 3840,
) -> Dict[str, Any]:
    """Run Real-ESRGAN on a local image file and save crisp PNG to dest_path."""
    with Image.open(src_path) as im:
        out_im, meta = upscale_pil(im, scale=scale, max_output_side=max_output_side)
    out_p = Path(dest_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_im.save(out_p, format="PNG")
    meta["output_path"] = str(out_p)
    return meta
