"""ClipCutter Vertical Shorts Video Engine (9:16 Compositor, AI Virtual Green Screen, Remotion & External Video Inserts).

100% local, $0/video engine powering both Native Recorded Companion Shorts and Repurposed Shorts:
  1. AI Virtual Green Screen (`rvm_mobilenetv3_fp32.onnx` recurrent portrait matting on onnxruntime,
     with MediaPipe `ImageSegmenter` fallback) + instant Physical Chroma Key (`chromakey` + `despill`).
  2. Native 1080x1920 Remotion motion graphics & WhisperX 20ms kinetic captions (`DynamicShortClip`).
  3. 5 Vertical Format Templates:
       - `presenter_cutout`  : Tevis keyed cleanly over full-bleed 9:16 slides, charts, or B-roll video
       - `split_media_top`   : Top 1080x1080 external video / motion chart + Bottom 1080x840 face-tracked Tevis
       - `full_bleed_cutaway`: Full-bleed 9:16 talking head bridged by full-screen motion / B-roll cutaways
       - `dual_host_stack`   : Top/Bottom 2-host split-screen framed in Royal Navy for Bootleg Weekly streams
       - `floating_card`     : Full-bleed Tevis + top-third transparent Remotion proof cards
  4. External Video Insert support (`broll_muted`, `featured_clip`, `ducked`) for CEO clips, news, and B-roll.
  5. Optional DeepFilterNet3 voice polish chain (`cc_audio_clean.polish_video_audio`).
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Tuple

import numpy as np

import cc_factlock as factlock
from cc_config import APP_DIR, load_config
from cc_log import log
import cc_loudness as loudness
import cc_work

# ---------- Verified Official Local Matting Model URLs ----------

RVM_MODEL_URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx"
RVM_TORCHSCRIPT_URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.torchscript"
RVM_MODEL_DIR = APP_DIR / "models" / "rvm"
RVM_MODEL_PATH = RVM_MODEL_DIR / "rvm_mobilenetv3_fp32.onnx"
RVM_TORCHSCRIPT_PATH = RVM_MODEL_DIR / "rvm_mobilenetv3_fp32.torchscript"

MP_SEG_MODEL_URL = "https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite"
MP_SEG_MODEL_DIR = APP_DIR / "models" / "mediapipe"
MP_SEG_MODEL_PATH = MP_SEG_MODEL_DIR / "selfie_segmenter.tflite"

SHORT_W = 1080
SHORT_H = 1920
SHORT_FPS = 30

VALID_SHORT_LAYOUTS = (
    "presenter_cutout",
    "split_media_top",
    "full_bleed_cutaway",
    "dual_host_stack",
    "floating_card",
)

VALID_SHORT_TEMPLATES = {
    "short_hook_banner",
    "short_stock_trace",
    "short_drawdown_chart",
    "short_stat_punch",
    "short_bars_compare",
    "short_beat_bar",
    "short_company_slice",
    "short_exhibit_frame",
    "short_quote_card",
    "short_checklist_save",
    "short_video_frame",
    "short_captions_layer",
    "short_text_behind_head",
    "short_slider_reveal",
    "short_metric_counter",
    "short_verdict_stamp",
}

# Cards that have a clean version (motion_engine/src/CleanShorts.tsx).
CLEAN_SHORT_TEMPLATES = frozenset({
    "short_hook_banner",
    "short_stat_punch", "short_metric_counter", "short_bars_compare", "short_slider_reveal", "short_checklist_save",
    "short_quote_card", "short_verdict_stamp", "short_stock_trace", "short_drawdown_chart", "short_beat_bar", "short_company_slice",
})

OVERLAY_SHORT_TEMPLATES = {
    "short_hook_banner",
    "short_video_frame",
    "short_captions_layer",
    "short_text_behind_head",
}

_RVM_LOCK = threading.Lock()
_RVM_SESSION: Any = None
_RVM_PROVIDER: str = ""
_RVM_MPS_MODEL: Any = None
_RVM_MPS_DEVICE: Any = None
_FFMPEG_ENC_CACHE: Optional[set] = None


def _get_ffmpeg_encoders() -> set:
    global _FFMPEG_ENC_CACHE
    if _FFMPEG_ENC_CACHE is not None:
        return _FFMPEG_ENC_CACHE
    encs: set = set()
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=5)
        for ln in (r.stdout or "").splitlines():
            parts = ln.split()
            if len(parts) >= 2:
                encs.add(parts[1])
    except Exception:
        pass
    _FFMPEG_ENC_CACHE = encs
    return encs


def _h264_encode_args(bitrate: str = "14M", crf: str = "17") -> List[str]:
    """Use Apple Silicon hardware h264_videotoolbox when available (~6-8x faster), else libx264."""
    if os.environ.get("CC_DISABLE_VIDEOTOOLBOX") != "1" and "h264_videotoolbox" in _get_ffmpeg_encoders():
        return [
            "-c:v", "h264_videotoolbox",
            "-profile:v", "high",
            "-b:v", bitrate,
            "-allow_sw", "1",
            "-pix_fmt", "yuv420p",
        ]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", crf, "-pix_fmt", "yuv420p"]


def _prores_alpha_encode_args() -> List[str]:
    """Use Apple Silicon hardware prores_videotoolbox 4444 alpha when available, else prores_ks."""
    if os.environ.get("CC_DISABLE_VIDEOTOOLBOX") != "1" and "prores_videotoolbox" in _get_ffmpeg_encoders():
        return ["-c:v", "prores_videotoolbox", "-profile:v", "4444", "-pix_fmt", "bgra"]
    return ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-qscale:v", "9"]


# ---------- Status & Lazy Model Downloaders ----------

def get_short_video_status() -> Dict[str, Any]:
    """Report readiness of local matting (RVM + MediaPipe), Remotion 9:16, and FFmpeg."""
    ort_ok = False
    ort_providers: List[str] = []
    try:
        import onnxruntime as ort  # type: ignore

        ort_ok = True
        ort_providers = list(ort.get_available_providers() or [])
    except Exception:
        pass

    mp_seg_ok = False
    try:
        from mediapipe.tasks.python import vision  # type: ignore

        mp_seg_ok = hasattr(vision, "ImageSegmenter")
    except Exception:
        pass

    rvm_ready = (RVM_TORCHSCRIPT_PATH.is_file() and RVM_TORCHSCRIPT_PATH.stat().st_size > 5_000_000) or (
        RVM_MODEL_PATH.is_file() and RVM_MODEL_PATH.stat().st_size > 5_000_000
    )
    mp_ready = MP_SEG_MODEL_PATH.is_file() and MP_SEG_MODEL_PATH.stat().st_size > 50_000
    mps_ok = False
    try:
        import torch  # type: ignore

        mps_ok = bool(torch.backends.mps.is_available())
    except Exception:
        pass
    encs = _get_ffmpeg_encoders()

    import cc_motion as mot

    engine_dir = mot.find_motion_engine_dir()
    short_tpl_ok = bool(engine_dir and (engine_dir / "src" / "DynamicShortClip.tsx").is_file())

    return {
        "available": bool(shutil.which("ffmpeg") and short_tpl_ok),
        "ffmpeg_available": bool(shutil.which("ffmpeg")),
        "videotoolbox_available": "h264_videotoolbox" in encs,
        "remotion_shorts_ready": short_tpl_ok,
        "rvm_mps_available": mps_ok,
        "rvm_onnx_available": ort_ok,
        "rvm_weights_ready": rvm_ready,
        "rvm_providers": (["PyTorch-MPS"] if mps_ok else []) + ort_providers,
        "mediapipe_segmenter_available": mp_seg_ok,
        "mediapipe_weights_ready": mp_ready,
        "layouts": list(VALID_SHORT_LAYOUTS),
        "templates": sorted(VALID_SHORT_TEMPLATES),
    }


def _ensure_rvm_torchscript_model() -> Path:
    if RVM_TORCHSCRIPT_PATH.is_file() and RVM_TORCHSCRIPT_PATH.stat().st_size > 5_000_000:
        return RVM_TORCHSCRIPT_PATH
    RVM_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = RVM_TORCHSCRIPT_PATH.with_suffix(".torchscript.tmp")
    log.info("Shorts Matting: downloading rvm_mobilenetv3_fp32.torchscript (~15 MB) for M4 Max MPS GPU...")
    urllib.request.urlretrieve(RVM_TORCHSCRIPT_URL, str(tmp))
    tmp.replace(RVM_TORCHSCRIPT_PATH)
    return RVM_TORCHSCRIPT_PATH


def _get_rvm_mps_model():
    """Load RobustVideoMatting MobileNetV3 (fp32) on Apple Silicon PyTorch MPS GPU (~100+ fps)."""
    global _RVM_MPS_MODEL, _RVM_MPS_DEVICE
    with _RVM_LOCK:
        if _RVM_MPS_MODEL is not None:
            return _RVM_MPS_MODEL, _RVM_MPS_DEVICE
        import torch  # type: ignore

        if not torch.backends.mps.is_available():
            raise RuntimeError("PyTorch MPS unavailable")
        model_p = _ensure_rvm_torchscript_model()
        dev = torch.device("mps")
        model = torch.jit.load(str(model_p), map_location=dev).eval()
        _RVM_MPS_MODEL = model
        _RVM_MPS_DEVICE = dev
        log.info("Shorts RVM matting ready (PyTorch MPS fp32 GPU)")
        return _RVM_MPS_MODEL, _RVM_MPS_DEVICE


def _ensure_rvm_model() -> Path:
    if RVM_MODEL_PATH.is_file() and RVM_MODEL_PATH.stat().st_size > 5_000_000:
        return RVM_MODEL_PATH
    RVM_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = RVM_MODEL_PATH.with_suffix(".onnx.tmp")
    log.info("Shorts Matting: downloading rvm_mobilenetv3_fp32.onnx (~14 MB)...")
    urllib.request.urlretrieve(RVM_MODEL_URL, str(tmp))
    tmp.replace(RVM_MODEL_PATH)
    return RVM_MODEL_PATH


def _ensure_mp_segmenter_model() -> Path:
    if MP_SEG_MODEL_PATH.is_file() and MP_SEG_MODEL_PATH.stat().st_size > 50_000:
        return MP_SEG_MODEL_PATH
    MP_SEG_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MP_SEG_MODEL_PATH.with_suffix(".tflite.tmp")
    log.info("Shorts Matting: downloading MediaPipe selfie_segmenter.tflite...")
    urllib.request.urlretrieve(MP_SEG_MODEL_URL, str(tmp))
    tmp.replace(MP_SEG_MODEL_PATH)
    return MP_SEG_MODEL_PATH


def _get_rvm_session():
    global _RVM_SESSION, _RVM_PROVIDER
    with _RVM_LOCK:
        if _RVM_SESSION is not None:
            return _RVM_SESSION, _RVM_PROVIDER
        import onnxruntime as ort  # type: ignore

        model_p = _ensure_rvm_model()
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.intra_op_num_threads = min(8, max(2, (os.cpu_count() or 8) // 2))

        avail = list(ort.get_available_providers() or [])
        # CPUExecutionProvider on M4 Max ARM64 NEON is deterministic & ultra-fast for recurrent RVM;
        # CoreMLExecutionProvider can fall back on dynamic recurrent shapes, so prefer CPU with all NEON threads.
        providers = ["CPUExecutionProvider"]
        if "CoreMLExecutionProvider" in avail and os.environ.get("CC_RVM_COREML") == "1":
            providers = ["CoreMLExecutionProvider", "CPUExecutionProvider"]

        sess = ort.InferenceSession(str(model_p), sess_options=opts, providers=providers)
        _RVM_SESSION = sess
        _RVM_PROVIDER = (sess.get_providers() or ["CPUExecutionProvider"])[0]
        log.info("Shorts RVM matting ready (%s)", _RVM_PROVIDER)
        return _RVM_SESSION, _RVM_PROVIDER


# ---------- Video Probing & Segment Stitching ----------

def _partial_path(target: Path) -> Path:
    """Scratch name to write before os.replace() onto a cache path.

    Cache hits are judged by existence and size, so a file cut short by a crash or a kill must
    never sit under its final name.
    """
    return target.with_name(f".{target.stem}.{uuid.uuid4().hex[:8]}.part{target.suffix}")


def _probe_media(path: str | Path) -> Dict[str, Any]:
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {(res.stderr or '')[:200]}")
    data = json.loads(res.stdout or "{}")
    v = next((s for s in (data.get("streams") or []) if s.get("codec_type") == "video"), None)
    a = next((s for s in (data.get("streams") or []) if s.get("codec_type") == "audio"), None)
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    fps = 30.0
    if v and v.get("r_frame_rate") and "/" in str(v["r_frame_rate"]):
        try:
            n, d = map(int, str(v["r_frame_rate"]).split("/"))
            if d > 0:
                fps = n / d
        except Exception:
            pass
    return {
        "duration": dur,
        "width": int(v.get("width", 1920)) if v else 1920,
        "height": int(v.get("height", 1080)) if v else 1080,
        "fps": fps,
        "has_audio": a is not None,
    }


def _whole_frames(segs: List[Tuple[float, float, float]], fps: int) -> List[int]:
    """How many frames each piece gets, so the joined video never drifts from the plan by more than half a frame.

    Rounding every piece up made captions run ahead of his voice, 0.4 seconds after 24 cuts."""
    out, at, done = [], 0.0, 0
    for t0, t1, *_ in segs:
        at += t1 - t0
        out.append(max(1, round(at * fps) - done))
        done += out[-1]
    return out


def _extract_stitched_source(
    source_video: str | Path,
    segments: Optional[List[Dict[str, float]]],
    out_mp4: Path,
    fps: int = SHORT_FPS,
    clean_voice: bool = False,
    color_look: str = "look1",
) -> Tuple[Path, float, Dict[str, Any]]:
    """Trim and/or stitch one or more [start, end] segments into a clean 30fps CFR graded source MP4."""
    import cc_color as color_eng

    src_p = Path(source_video)
    if not src_p.is_file():
        raise FileNotFoundError(f"Source video not found: {src_p}")
    info = _probe_media(src_p)
    src_dur = float(info["duration"] or 0.0)
    look_id = color_eng.normalize_look_id(color_look or color_eng.DEFAULT_COLOR_LOOK)
    vf_color = color_eng.ffmpeg_color_filter(look_id) if look_id != "raw" else ""

    segs = []
    for s in (segments or []):
        t0 = max(0.0, float(s.get("start", 0.0)))
        t1 = min(src_dur, float(s.get("end", src_dur))) if src_dur > 0 else float(s.get("end", 0.0))
        if t1 > t0 + 0.15:
            segs.append((t0, t1, max(0.015, min(0.12, float(s.get("fade") or 0)))))
    if not segs:
        segs = [(0.0, min(src_dur, 60.0) if src_dur > 0 else 30.0, 0.015)]

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    # Smart stage cache: reuse already-stitched CFR source when source file, segments, color_look & clean_voice match!
    # v3: applies Studio Color Grade (Look 1 default) cleanly in the same single-pass stitch (zero extra encode pass).
    try:
        st_stat = src_p.stat()
        key_blob = json.dumps(
            {
                "v": 4,  # 4: pieces join on whole frames
                "src": str(src_p.resolve()),
                "sz": st_stat.st_size,
                "mt": int(st_stat.st_mtime),
                "segs": [[round(a, 3), round(b, 3), *([round(f, 3)] if f > 0.015 else [])] for a, b, f in segs],
                "fps": fps,
                "clean": bool(clean_voice),
                "look": look_id,
            },
            sort_keys=True,
        )
        stitch_sig = hashlib.md5(key_blob.encode("utf-8")).hexdigest()[:12]
        cached_mp4 = out_mp4.parent / f"stitched_{stitch_sig}.mp4"
        if cached_mp4.is_file() and cached_mp4.stat().st_size > 10_000:
            c_info = _probe_media(cached_mp4)
            if float(c_info.get("duration") or 0) > 0.2 and (not info.get("has_audio") or c_info.get("has_audio")):
                return cached_mp4, float(c_info["duration"]), c_info
        target_mp4 = cached_mp4
    except Exception:
        target_mp4 = out_mp4

    v_enc = _h264_encode_args(bitrate="14M", crf="16")
    has_audio = bool(info.get("has_audio", True))

    frames = _whole_frames(segs, fps)

    def _stitch_batch(batch_segs: List[Tuple[float, float, float]], dest_mp4: Path, batch_frames: List[int]) -> None:
        # Joining compressed sound pads every join, so the parts of a long list stay uncompressed (.mov).
        sound = ["-c:a", "pcm_s16le"] if dest_mp4.suffix == ".mov" else ["-c:a", "aac", "-b:a", "256k"]
        if len(batch_segs) == 1:
            t0, t1, _ = batch_segs[0]
            dur = max(0.05, t1 - t0)
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(src_p),
            ]
            if vf_color:
                cmd += ["-vf", vf_color]
            cmd += ["-r", str(fps), *v_enc]
            if has_audio:
                cmd += [*sound, "-ar", "48000", "-ac", "2"]
            else:
                cmd += ["-an"]
            cmd += ["-movflags", "+faststart", str(dest_mp4)]
        else:
            # Fast-seek each segment independently (-ss/-t before each -i) so 2-4 hour livestreams
            # never decode from t=0 or starve FFmpeg's concat filter audio buffers into silence!
            inputs: List[str] = []
            f_parts: List[str] = []
            concat_in: List[str] = []
            color_suffix = f",{vf_color}" if vf_color else ""
            for idx, (t0, t1, fade_out) in enumerate(batch_segs):
                seg_d = max(0.05, t1 - t0)
                fade_d = min(0.015, seg_d * 0.25)
                fade_out_d = min(fade_out, seg_d * 0.25)
                fade_out_st = max(0.0, seg_d - fade_out_d)
                n = batch_frames[idx]
                # A little extra is read, then picture and sound are cut to the same whole frames. The fade keeps the extra silent.
                inputs += ["-ss", f"{t0:.3f}", "-t", f"{seg_d + 0.1:.3f}", "-i", str(src_p)]
                f_parts.append(f"[{idx}:v]fps={fps},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame={n},setpts=PTS-STARTPTS{color_suffix}[v{idx}]")
                if has_audio:
                    # Smooth 15ms audio micro-ramps eliminate clicks/pops across tightened pause & filler cuts
                    f_parts.append(
                        f"[{idx}:a]aresample=48000:async=1:first_pts=0,aformat=channel_layouts=stereo,"
                        f"asetpts=PTS-STARTPTS,"
                        f"afade=t=in:st=0:d={fade_d:.3f},afade=t=out:st={fade_out_st:.3f}:d={fade_out_d:.3f},"
                        f"apad,atrim=end={n / fps:.6f}[a{idx}]"
                    )
                    concat_in.append(f"[v{idx}][a{idx}]")
                else:
                    concat_in.append(f"[v{idx}]")
            if has_audio:
                f_parts.append(f"{''.join(concat_in)}concat=n={len(batch_segs)}:v=1:a=1[vout][aout]")
                map_args = ["-map", "[vout]", "-map", "[aout]", *sound, "-ar", "48000", "-ac", "2"]
            else:
                f_parts.append(f"{''.join(concat_in)}concat=n={len(batch_segs)}:v=1:a=0[vout]")
                map_args = ["-map", "[vout]", "-an"]
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                *inputs,
                "-filter_complex", ";".join(f_parts),
                *map_args,
                *v_enc,
                "-movflags", "+faststart",
                str(dest_mp4),
            ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not dest_mp4.is_file():
            raise RuntimeError(f"Segment stitch failed: {(res.stderr or '')[:260]}")

    publish_mp4 = target_mp4
    target_mp4 = _partial_path(publish_mp4)

    if len(segs) <= 20:
        _stitch_batch(segs, target_mp4, frames)
    else:
        # For heavily tightened Shorts with >20 micro-cuts, stitch in fast-seeked batches of 20 then stream-copy concat
        part_files: List[Path] = []
        concat_txt = out_mp4.parent / f"stitch_concat_{uuid.uuid4().hex[:8]}.txt"
        try:
            for b_idx, start_i in enumerate(range(0, len(segs), 20)):
                p_mp4 = out_mp4.parent / f"stitch_part_{uuid.uuid4().hex[:6]}_{b_idx:02d}.mov"
                _stitch_batch(segs[start_i : start_i + 20], p_mp4, frames[start_i : start_i + 20])
                part_files.append(p_mp4)
            concat_txt.write_text(
                "\n".join(f"file '{str(p.resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in part_files) + "\n",
                encoding="utf-8",
            )
            c_cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "concat", "-safe", "0", "-i", str(concat_txt),
                "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
                str(target_mp4),
            ]
            c_res = subprocess.run(c_cmd, capture_output=True, text=True)
            if c_res.returncode != 0 or not target_mp4.is_file():
                raise RuntimeError(f"Batch segment concat failed: {(c_res.stderr or '')[:260]}")
        finally:
            for pf in part_files:
                try:
                    pf.unlink(missing_ok=True)
                except OSError:
                    pass
            try:
                concat_txt.unlink(missing_ok=True)
            except OSError:
                pass

    if clean_voice:
        polished = False
        try:
            import cc_audio_clean as aclean

            if aclean.get_audio_clean_status().get("available"):
                cleaned = target_mp4.with_name(f"{target_mp4.stem}_clean.mp4")
                aclean.polish_video_audio(target_mp4, cleaned, atten_lim_db=35.0, post_filter=True)
                if cleaned.is_file():
                    os.replace(cleaned, target_mp4)
                    polished = True
        except Exception as e:
            log.warning("Shorts DeepFilterNet3 voice polish skipped: %s", e)
        if not polished:
            publish_mp4 = out_mp4  # never cache an unpolished track under the "clean voice" key

    out_info = _probe_media(target_mp4)
    os.replace(target_mp4, publish_mp4)
    return publish_mp4, float(out_info["duration"]), out_info


# ---------- Auto Transcription + WhisperX 20ms Word Alignment ----------

def align_short_transcript(
    video_path: str | Path,
    work_dir: Path,
    initial_prompt: str = "",
    fast_mine: bool = False,
) -> Tuple[List[Dict[str, Any]], str]:
    """Transcribe a clip with word timestamps, then drop the scratch WAV (~115 MB per hour of video)."""
    try:
        return _align_short_transcript(video_path, work_dir, initial_prompt=initial_prompt, fast_mine=fast_mine)
    finally:
        try:
            (Path(work_dir) / "short_16k.wav").unlink(missing_ok=True)
        except OSError:
            pass


def _align_short_transcript(
    video_path: str | Path,
    work_dir: Path,
    initial_prompt: str = "",
    fast_mine: bool = False,
) -> Tuple[List[Dict[str, Any]], str]:
    """Transcribe a Short source clip with word timestamps.

    When `fast_mine=True` (used for 5-min Livestream Clip mining), runs a single-pass
    Apple Silicon GPU `mlx-whisper` (small) transcription (~5-10s instead of ~2m chunked
    + full-clip wav2vec2 alignment). Final 45s Short renders still use 20ms precision.
    """
    import cc_align as aligner
    import cc_glossary as glossary
    import cc_roughcut as rc

    # Never pass a long ticker list as initial_prompt (causes mlx-whisper prompt-echo loops on music/pauses).
    # Keep only a tiny natural topic hint; post-Whisper glossary fixes ticker spelling deterministically.
    prompt_seed = glossary.build_whisper_initial_prompt(initial_prompt)
    wav_path = str(work_dir / "short_16k.wav")
    rc.extract_audio_16k(str(video_path), wav_path)

    if fast_mine:
        try:
            import cc_gpu_mem as gpu_mem
            import mlx_whisper as _mlx  # type: ignore

            repo = rc.MLX_MODEL_REPOS.get("small", "mlx-community/whisper-small-mlx")
            with rc._TRANSCRIBE_LOCK:
                gpu_mem.configure_mlx_limits(cache_limit_mb=256)
                try:
                    res = _mlx.transcribe(
                        wav_path,
                        path_or_hf_repo=repo,
                        language="en",
                        word_timestamps=True,
                        condition_on_previous_text=False,
                        initial_prompt=prompt_seed or None,
                        verbose=False,
                    )
                finally:
                    gpu_mem.release_mlx_whisper()
            words: List[Dict[str, Any]] = []
            for seg in (res.get("segments") or []):
                for w in (seg.get("words") or []):
                    txt = (w.get("word") or "").strip()
                    if not txt:
                        continue
                    ws = float(w.get("start", 0.0))
                    we = float(w.get("end", ws + 0.12))
                    words.append({
                        "word": txt,
                        "start": round(ws, 3),
                        "end": round(max(ws + 0.04, we), 3),
                    })
            if words:
                words, n_echo = glossary.strip_prompt_echo_hallucinations(words)
                if n_echo:
                    log.info("Stripped %d Whisper prompt-echo hallucination word(s)", n_echo)
                words, n_fix = glossary.apply_glossary_to_words(words)
                if n_fix:
                    log.info("Finance glossary auto-corrected %d term(s) in fast transcript", n_fix)
                return words, "mlx-whisper (small-fast)"
        except Exception as e:
            log.info("Fast single-pass mlx-whisper fell back to standard aligner: %s", e)

    audio_info = rc.load_audio_and_energy(wav_path)
    chunks = rc.segment_utterances(audio_info)
    if not chunks:
        return [], ""

    cfg = load_config()
    model_size = "small" if fast_mine else (cfg.get("whisper_model", "small") or "small")
    chunks, backend = rc.transcribe_chunks(
        audio_info,
        chunks,
        model_size=model_size,
        initial_prompt="",
    )
    if not fast_mine:
        try:
            chunks, _stats = aligner.align_chunks(audio_info, chunks)
            backend = f"{backend} + wav2vec2-20ms"
        except Exception as e:
            log.warning("Short WhisperX CTC align skipped (%s); keeping Whisper words", e)

    words = []
    for c in chunks:
        for w in (c.get("words") or []):
            txt = (w.get("word") or "").strip()
            if txt:
                words.append({
                    "word": txt,
                    "start": round(float(w.get("start", 0.0)), 3),
                    "end": round(float(w.get("end", w.get("start", 0.0) + 0.12)), 3),
                })
    words, n_echo = glossary.strip_prompt_echo_hallucinations(words)
    if n_echo:
        log.info("Stripped %d Whisper prompt-echo hallucination word(s)", n_echo)
    words, n_fix = glossary.apply_glossary_to_words(words)
    if n_fix:
        log.info("Finance glossary auto-corrected %d term(s) while preserving 20ms WhisperX timing", n_fix)
    if not fast_mine and words:
        try:
            words, n_ai = glossary.ai_correct_transcript_words(words, title_hint=initial_prompt)
            if n_ai:
                log.info("AI context proofreader fixed %d phonetic finance term(s) while preserving 20ms timing", n_ai)
        except Exception as e:
            log.debug("AI context proofreader skipped: %s", e)
    return words, backend


# ---------- AI Virtual Green Screen (RVM + MediaPipe Fallback) & Physical Chroma Key ----------

def _compute_presenter_bust_crop(
    src_w: int,
    src_h: int,
    face_probe: Dict[str, Any],
    aspect_w_over_h: float = 0.92,
    speaker_focus: str = "auto",
) -> Tuple[int, int, int, int]:
    """Compute a tight head-and-shoulders crop (x, y, cw, ch) anchored cleanly to the bottom of the frame.

    When `speaker_focus` is `'left'` or `'right'` on a 2-host split-screen, the crop width & x-offset
    are strictly confined to that host's half so the co-host never bleeds into the Virtual Green Screen matte.
    """
    focus = str(speaker_focus or "auto").strip().lower()
    ch = src_h - (src_h % 2)
    cw = int(round(ch * aspect_w_over_h))
    cw = min(src_w - (src_w % 2), max(320, cw - (cw % 2)))
    default_cx = 0.25 if focus == "left" else (0.75 if focus == "right" else 0.5)
    cx_norm = float(face_probe.get("cx", default_cx)) if face_probe.get("detected") else default_cx

    if focus in ("left", "right") and src_w >= int(src_h * 1.25):
        half_w = (src_w // 2) - ((src_w // 2) % 2)
        cw = min(cw, max(320, half_w))
        cw -= cw % 2
        x = int(round(cx_norm * src_w - cw * 0.5))
        if focus == "left":
            x = max(0, min(max(0, half_w - cw), x))
        else:
            x = max(min(src_w - cw, half_w), min(src_w - cw, x))
    else:
        x = int(round(cx_norm * src_w - cw * 0.5))
        x = max(0, min(src_w - cw, x))
    x -= x % 2
    return x, 0, cw, ch


class Stopped(RuntimeError):
    """This step was told to stop because the one beside it failed."""


def side_by_side(beside: Callable[[], Any], here: Callable[[], Any], stop: threading.Event) -> Tuple[Any, Any]:
    """Run `beside` on its own thread while `here` runs on this one. If one fails, `stop` is set for the other, and both are over before this returns."""
    got: Dict[str, Any] = {}

    def run() -> None:
        try:
            got["value"] = beside()
        except BaseException as e:
            got["error"] = e
            stop.set()

    other = threading.Thread(target=run, daemon=True, name="short-beside")
    other.start()
    try:
        mine = here()
    except Stopped:
        other.join()
        raise got.get("error") or RuntimeError("The render was stopped.")
    except BaseException:
        stop.set()
        other.join()
        raise
    other.join()
    if "error" in got:
        raise got["error"]
    return got["value"], mine


def _read_ahead(items: Iterable[Any], size: int = 8) -> Iterator[Any]:
    """The same items in the same order, made on another thread a few ahead of where they're used."""
    ready: "queue.Queue[Tuple[str, Any]]" = queue.Queue(size)
    stop = threading.Event()

    def put(kind: str, value: Any) -> bool:
        while not stop.is_set():
            try:
                ready.put((kind, value), timeout=0.2)
                return True
            except queue.Full:
                pass
        return False

    def run() -> None:
        try:
            for item in items:
                if not put("item", item):
                    return
            put("end", None)
        except BaseException as e:
            put("error", e)

    reader = threading.Thread(target=run, daemon=True, name="frames-in")
    reader.start()
    try:
        while True:
            kind, value = ready.get()
            if kind == "error":
                raise value
            if kind == "end":
                return
            yield value
    finally:
        stop.set()
        reader.join()


class _WriteBehind:
    """Hands frames to `write` on another thread, in order. An error there is raised by the next put() or by close()."""

    def __init__(self, write: Callable[[Any], Any], size: int = 8):
        self._write, self._todo, self._error = write, queue.Queue(size), None
        self._thread = threading.Thread(target=self._run, daemon=True, name="frames-out")
        self._thread.start()

    def _run(self) -> None:
        while (item := self._todo.get()) is not None:
            if self._error is None:  # after an error the rest is only taken off the queue, so put() never hangs
                try:
                    self._write(item)
                except BaseException as e:
                    self._error = e

    def put(self, item: Any) -> None:
        if self._error is not None:
            raise self._error
        self._todo.put(item)

    def close(self, check: bool = True) -> None:
        self._todo.put(None)
        self._thread.join()
        if check and self._error is not None:
            raise self._error


def matte_presenter_video(
    src_video: str | Path,
    out_alpha_mov: str | Path,
    matting_mode: str = "rvm",
    target_h: int = 860,
    chroma_color: str = "0x00b140",
    chroma_similarity: float = 0.18,
    chroma_blend: float = 0.08,
    speaker_focus: str = "auto",
    progress_cb: Optional[Callable[[float, str], None]] = None,
    stop: Optional[threading.Event] = None,
) -> Dict[str, Any]:
    """Generate a crisp transparent RGBA `.mov` of the presenter (AI Virtual Green Screen OR Physical Chroma Key).

    - `matting_mode="rvm"` (default): Recurrent Robust Video Matting (`rvm_mobilenetv3_fp32.onnx`)
      giving temporally smooth, flicker-free hair-strand alpha matting + foreground color decontamination
      directly from Tevis's normal studio background (no physical green screen required).
    - `matting_mode="mediapipe"`: Fast MediaPipe `ImageSegmenter` fallback with temporal EMA alpha smoothing.
    - `matting_mode="chromakey"`: Instant FFmpeg `chromakey` + `despill` for physical green screen shoots.
    """
    import cc_face as face_tracker

    t0 = time.time()
    src_p = Path(src_video)
    out_p = Path(out_alpha_mov)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if not src_p.is_file():
        raise FileNotFoundError(f"Presenter video not found: {src_p}")

    info = _probe_media(src_p)
    src_w, src_h = int(info["width"]), int(info["height"])
    fps = float(info["fps"] or SHORT_FPS)
    face_probe = face_tracker.probe_video_speaker_face(src_p, num_samples=6, speaker_focus=speaker_focus)
    cx, cy, cw, ch = _compute_presenter_bust_crop(
        src_w, src_h, face_probe, aspect_w_over_h=min(0.92, SHORT_W / max(1, target_h)), speaker_focus=speaker_focus
    )

    out_h = max(360, int(target_h) - (int(target_h) % 2))
    out_w = max(320, int(round(out_h * (cw / float(max(1, ch))))))
    out_w -= out_w % 2

    mode = (matting_mode or "rvm").strip().lower()

    # Fast Path: Physical Green Screen Chroma Key (FFmpeg native)
    if mode == "chromakey":
        if progress_cb:
            progress_cb(20.0, "Keying physical green screen (FFmpeg chromakey + despill)…")
        vf = (
            f"crop={cw}:{ch}:{cx}:{cy},"
            f"scale={out_w}:{out_h}:flags=lanczos,"
            f"format=rgba,"
            f"chromakey=color={chroma_color}:similarity={chroma_similarity:.2f}:blend={chroma_blend:.2f},"
            f"despill=type=green:mix=0.45:expand=0.05"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(src_p),
            "-vf", vf,
            *_prores_alpha_encode_args(),
            "-an",
            str(out_p),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_p.is_file():
            raise RuntimeError(f"Chroma key failed: {(res.stderr or '')[:240]}")
        elapsed = time.time() - t0
        return {
            "ok": True,
            "engine": "ffmpeg-chromakey",
            "output_path": str(out_p),
            "size": [out_w, out_h],
            "elapsed_sec": round(elapsed, 2),
        }

    # AI Virtual Green Screen Path: PyTorch MPS GPU (~100fps) -> ONNX CPU -> MediaPipe fallback
    import cv2  # type: ignore

    use_rvm = mode == "rvm"
    rvm_mps_model = None
    rvm_mps_dev = None
    rvm_sess = None
    rvm_prov = ""
    if use_rvm:
        try:
            rvm_mps_model, rvm_mps_dev = _get_rvm_mps_model()
            rvm_prov = "PyTorch-MPS-fp32"
        except Exception as e_mps:
            log.info("RVM PyTorch MPS skipped (%s); trying ONNX Runtime", e_mps)
            try:
                rvm_sess, rvm_prov = _get_rvm_session()
            except Exception as e:
                log.warning("RVM unavailable (%s); falling back to MediaPipe ImageSegmenter", e)
                use_rvm = False

    mp_segmenter = None
    if not use_rvm:
        import mediapipe as mp  # type: ignore
        from mediapipe.tasks import python as mp_py  # type: ignore
        from mediapipe.tasks.python import vision  # type: ignore

        seg_model = _ensure_mp_segmenter_model()
        seg_opts = vision.ImageSegmenterOptions(
            base_options=mp_py.BaseOptions(model_asset_path=str(seg_model)),
            output_confidence_masks=True,
            output_category_mask=False,
        )
        mp_segmenter = vision.ImageSegmenter.create_from_options(seg_opts)

    cap = cv2.VideoCapture(str(src_p))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open presenter video: {src_p}")

    total_frames = max(1, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or round(info["duration"] * fps)))
    fps_out = float(cap.get(cv2.CAP_PROP_FPS) or fps or SHORT_FPS)

    # Stream raw RGBA frames directly into hardware ProRes 4444 alpha .mov (zero temp PNG disk bloat!)
    enc_cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgba",
        "-s", f"{out_w}x{out_h}",
        "-r", f"{fps_out:.4f}",
        "-i", "pipe:0",
        *_prores_alpha_encode_args(),
        "-an",
        str(out_p),
    ]
    enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert enc.stdin is not None

    # RVM recurrent states (initialized cleanly for frame 0)
    r1 = np.zeros((1, 1, 1, 1), dtype=np.float32)
    r2 = np.zeros((1, 1, 1, 1), dtype=np.float32)
    r3 = np.zeros((1, 1, 1, 1), dtype=np.float32)
    r4 = np.zeros((1, 1, 1, 1), dtype=np.float32)
    ds_val = float(min(0.6, max(0.32, 340.0 / float(max(out_w, out_h)))))
    ds_ratio = np.array([ds_val], dtype=np.float32)

    prev_pha: Optional[np.ndarray] = None
    # Soft side-border edge polish
    side_fade = np.ones((out_h, out_w), dtype=np.float32)
    edge_px = 14
    ramp = np.linspace(0.0, 1.0, edge_px, dtype=np.float32)
    side_fade[:, :edge_px] *= ramp[None, :]
    side_fade[:, -edge_px:] *= ramp[::-1][None, :]

    mps_rec: List[Any] = [None, None, None, None]
    side_fade_t = None
    torch_mod = None
    if use_rvm and rvm_mps_model is not None:
        import torch as _torch  # type: ignore

        torch_mod = _torch
        side_fade_t = _torch.from_numpy(side_fade).to(device=rvm_mps_dev, dtype=_torch.float32)

    def _crops() -> Iterator[np.ndarray]:
        while True:
            ok, bgr = cap.read()
            if not ok or bgr is None:
                return
            crop = bgr[cy : cy + ch, cx : cx + cw]
            if crop.shape[1] != out_w or crop.shape[0] != out_h:
                crop = cv2.resize(crop, (out_w, out_h), interpolation=cv2.INTER_AREA)
            yield cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)

    frames_written = 0
    # Reading and saving each have their own thread, so the cutout itself never waits for either.
    frames, saver = _read_ahead(_crops()), _WriteBehind(lambda rgba: enc.stdin.write(rgba.tobytes()))
    finished = False
    try:
        for rgb in frames:
            if stop is not None and stop.is_set():
                raise Stopped("The cutout was stopped.")

            if use_rvm and rvm_mps_model is not None and torch_mod is not None:
                with torch_mod.no_grad():
                    src_t = (
                        torch_mod.from_numpy(rgb)
                        .to(device=rvm_mps_dev, dtype=torch_mod.float32)
                        .permute(2, 0, 1)
                        .unsqueeze(0)
                        .mul_(1.0 / 255.0)
                    )
                    fgr_t, pha_t, mps_rec[0], mps_rec[1], mps_rec[2], mps_rec[3] = rvm_mps_model(
                        src_t, mps_rec[0], mps_rec[1], mps_rec[2], mps_rec[3], ds_val
                    )
                    pha_2d_t = pha_t[0, 0].clamp_(0.0, 1.0)
                    pha_2d_t = torch_mod.where(pha_2d_t < 0.07, torch_mod.zeros_like(pha_2d_t), pha_2d_t)
                    pha_2d_t = ((pha_2d_t - 0.05) / 0.90).clamp_(0.0, 1.0) * side_fade_t
                    rgba_t = torch_mod.cat(
                        [
                            (fgr_t[0].permute(1, 2, 0).clamp_(0.0, 1.0) * 255.0),
                            (pha_2d_t.unsqueeze(-1) * 255.0),
                        ],
                        dim=-1,
                    ).to(torch_mod.uint8)
                    rgba = rgba_t.cpu().numpy()
            elif use_rvm and rvm_sess is not None:
                src_in = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
                fgr, pha, r1, r2, r3, r4 = rvm_sess.run(
                    None,
                    {
                        "src": src_in,
                        "r1i": r1,
                        "r2i": r2,
                        "r3i": r3,
                        "r4i": r4,
                        "downsample_ratio": ds_ratio,
                    },
                )
                # RVM outputs clean background-decontaminated foreground (fgr) + continuous hair alpha (pha)
                fgr_u8 = np.clip(fgr[0].transpose(1, 2, 0) * 255.0, 0, 255).astype(np.uint8)
                pha_2d = np.clip(pha[0, 0], 0.0, 1.0)
                # Gently suppress faint background haze (<0.08) while preserving soft hair wisps
                pha_2d = np.where(pha_2d < 0.07, 0.0, pha_2d)
                pha_2d = np.clip((pha_2d - 0.05) / 0.90, 0.0, 1.0) * side_fade
                alpha_u8 = (pha_2d * 255.0).astype(np.uint8)
                rgba = np.dstack([fgr_u8, alpha_u8])
            else:
                import mediapipe as mp  # type: ignore

                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
                seg_res = mp_segmenter.segment(mp_img)
                conf = seg_res.confidence_masks[0].numpy_view()
                if conf.shape[:2] != (out_h, out_w):
                    conf = cv2.resize(conf, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
                pha_2d = np.clip(conf.astype(np.float32), 0.0, 1.0)
                if prev_pha is not None:
                    pha_2d = 0.68 * pha_2d + 0.32 * prev_pha
                prev_pha = pha_2d
                pha_2d = cv2.GaussianBlur(pha_2d, (5, 5), 0.9) * side_fade
                alpha_u8 = (np.clip(pha_2d, 0.0, 1.0) * 255.0).astype(np.uint8)
                rgba = np.dstack([rgb, alpha_u8])

            saver.put(rgba)
            frames_written += 1

            if use_rvm and frames_written % 150 == 0:
                try:
                    import cc_gpu_mem as _gm
                    _gm.clear_mps_cache()
                except Exception:
                    pass
            if progress_cb and (frames_written % 30 == 0 or frames_written == total_frames):
                pct = min(98.0, 100.0 * frames_written / float(total_frames))
                progress_cb(pct, f"Matting presenter ({frames_written}/{total_frames} frames)…")
        saver.close()
        finished = True
    finally:
        frames.close()  # the reader is done with `cap` before it is released
        cap.release()
        if not finished:
            enc.kill()
            saver.close(check=False)
        try:
            enc.stdin.close()
        except Exception:
            pass
        if not finished:
            enc.wait()
            enc.stderr.close()
        if mp_segmenter is not None:
            try:
                mp_segmenter.close()
            except Exception:
                pass
        try:
            import cc_gpu_mem as _gm
            _gm.clear_mps_cache()
        except Exception:
            pass

    err_bytes = enc.stderr.read() if enc.stderr else b""
    rc_code = enc.wait()
    if rc_code != 0 or not out_p.is_file():
        raise RuntimeError(f"Alpha video encode failed: {err_bytes.decode('utf-8', errors='replace')[:260]}")

    elapsed = time.time() - t0
    eff_fps = frames_written / max(0.05, elapsed)
    engine_lbl = f"rvm-mobilenetv3 ({rvm_prov})" if use_rvm else "mediapipe-selfie-segmenter"
    log.info(
        "Shorts matting (%s): %d frames (%dx%d) in %.2fs (%.1f fps)",
        engine_lbl, frames_written, out_w, out_h, elapsed, eff_fps,
    )
    return {
        "ok": True,
        "engine": engine_lbl,
        "output_path": str(out_p),
        "size": [out_w, out_h],
        "frames": frames_written,
        "fps_processed": round(eff_fps, 1),
        "elapsed_sec": round(elapsed, 2),
    }


# ---------- Remotion 9:16 Batch Renderer Bridge ----------

def _enrich_short_cue_props(template: str, props: Dict[str, Any]) -> Dict[str, Any]:
    """Enrich short_stock_trace with live Yahoo Finance history & inline local images as data URIs."""
    import base64
    import mimetypes

    p = dict(props or {})
    if template in ("short_stock_trace", "short_drawdown_chart"):
        pts = p.get("pricePoints")
        if not (isinstance(pts, list) and len(pts) >= 4):
            tk = str(p.get("ticker") or "").strip().upper()
            if not tk:
                return p
            tf = str(p.get("timeframe") or "1Y").strip().upper()
            try:
                import cc_motion as mot

                hist = mot.fetch_ticker_history(tk, timeframe=tf)
                if hist and len(hist.get("pricePoints") or []) >= 4:
                    p["pricePoints"] = hist["pricePoints"]
                    p["priceSource"] = "Yahoo Finance"
                    if hist.get("currency") and not p.get("currency"):
                        p["currency"] = hist["currency"]
                    if hist.get("dateLabels") and not p.get("dateLabels"):
                        p["dateLabels"] = hist["dateLabels"]
                    if hist.get("priceDates") and not p.get("priceDates"):
                        p["priceDates"] = hist["priceDates"]
                    if not p.get("companyName"):
                        p["companyName"] = hist.get("companyName") or tk
            except Exception as e:
                log.debug("Short Yahoo fetch fallback for %s: %s", tk, e)
    if template == "short_exhibit_frame":
        img_ref = str(p.get("imageUrl") or "").strip()
        if img_ref and not img_ref.startswith(("data:", "http://", "https://")):
            img_p = Path(img_ref).expanduser()
            if img_p.is_file():
                mime, _ = mimetypes.guess_type(str(img_p))
                mime = mime or "image/png"
                b64 = base64.b64encode(img_p.read_bytes()).decode("ascii")
                p["imageUrl"] = f"data:{mime};base64,{b64}"
    import cc_logos

    logos = cc_logos.for_props(p)
    if logos:
        p["logos"] = logos
    return p


def load_beat_prices(beats: Any) -> List[Any]:
    """Give each price chart its real prices. One without any gets `price_missing`, so Tevis is on camera there."""
    out: List[Any] = []
    for b in beats or []:
        tpl = b.get("template") if isinstance(b, dict) else None
        if tpl in ("short_stock_trace", "short_drawdown_chart") and str(b.get("kind") or "motion").lower() == "motion":
            props = _enrich_short_cue_props(tpl, b.get("props") or {})
            pts = props.get("pricePoints")
            b = {**b, "props": props}
            b.pop("price_missing", None)
            if not (isinstance(pts, list) and len(pts) >= 4):
                b["price_missing"] = True
        out.append(b)
    return out


# What each card is about. Without it there is nothing true to draw.
_CARD_POINT = {
    "short_stat_punch": ("statNumber", "leftValue", "statement", "statUnit"), "short_metric_counter": ("toValue",), "short_quote_card": ("quote",),
    "short_bars_compare": ("leftValue", "bars", "statNumber"), "short_slider_reveal": ("leftValue", "beforeValue"),
    "short_beat_bar": ("expected", "actual"), "short_company_slice": ("sharesBefore", "change"),
    "short_checklist_save": ("items", "bullets"), "short_verdict_stamp": ("stamp", "verdict"),
}


def nothing_to_show(beat: Any) -> bool:
    """True for a graphic whose own content is missing. The classic cards filled that gap with example numbers."""
    if not isinstance(beat, dict) or str(beat.get("kind") or "motion").lower() != "motion":
        return False
    props = beat.get("props") or {}
    keys = _CARD_POINT.get(str(beat.get("template") or "short_stat_punch"))
    return bool(keys) and all(props.get(k) in (None, "", []) for k in keys)


def missing_prices_text(held: Any) -> str:
    names = [h.get("ticker") or "a chart with no ticker" for h in held or [] if h.get("no_prices")]
    if not names:
        return ""
    return f"{len(names)} price chart{'s' if len(names) != 1 else ''} left out: no prices found for {', '.join(dict.fromkeys(names))}"


def _short_look(template: str) -> str:
    """The look chosen in Settings, shared with long videos. Empty for classic and for layers with one design."""
    clean = str(load_config().get("motion_look") or "clean") == "clean"
    return "clean" if clean and template in CLEAN_SHORT_TEMPLATES else ""


_SHORT_REMOTION_BUNDLE_LOCK = threading.Lock()


def _short_remotion_src_fingerprint(engine_dir: Path) -> str:
    """Hash sources, not mtimes. Copied builds and restored timestamps are common."""
    digest = hashlib.sha256()
    paths = [engine_dir / f for f in ("package.json", "package-lock.json", "remotion.config.ts",
                                     "batch_render.mjs", "node_modules/remotion/package.json")]
    paths.extend(sorted((engine_dir / "src").rglob("*")))
    for path in paths:
        if path.is_file():
            digest.update(str(path.relative_to(engine_dir)).encode("utf-8") + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:16]


def _short_asset_key(version, props, frame=None):
    payload = json.dumps([version, props, frame], sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _get_cached_short_remotion_bundle(
    engine_dir: Path,
    base_cmd: List[str],
    env: Dict[str, str],
) -> Path:
    """Return a persistent pre-built Remotion bundle directory, rebuilding ONLY when src/*.tsx changes."""
    fp = _short_remotion_src_fingerprint(engine_dir)
    cache_dir = engine_dir / ".remotion-bundle-shorts"
    stamp_file = cache_dir / ".src_fingerprint"

    with _SHORT_REMOTION_BUNDLE_LOCK:
        if (cache_dir / "index.html").is_file() and stamp_file.is_file():
            try:
                if stamp_file.read_text(encoding="utf-8").strip() == fp:
                    return cache_dir
            except OSError:
                pass

        tmp_b = engine_dir / f".remotion-bundle-shorts-tmp-{uuid.uuid4().hex[:6]}"
        try:
            bres = subprocess.run(
                base_cmd + ["bundle", "src/index.ts", f"--out-dir={tmp_b}"],
                cwd=str(engine_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if bres.returncode != 0 or not (tmp_b / "index.html").is_file():
                raise RuntimeError(f"Remotion bundle failed: {(bres.stderr or bres.stdout or '')[-260:]}")
            (tmp_b / ".src_fingerprint").write_text(fp, encoding="utf-8")
            if cache_dir.exists():
                shutil.rmtree(cache_dir, ignore_errors=True)
            try:
                os.replace(tmp_b, cache_dir)
            except OSError:
                # A second ClipCutter process published the same bundle first: use that one.
                if not stamp_file.is_file() or stamp_file.read_text(encoding="utf-8").strip() != fp:
                    raise
                shutil.rmtree(tmp_b, ignore_errors=True)
            return cache_dir
        except Exception:
            shutil.rmtree(tmp_b, ignore_errors=True)
            raise


def render_short_remotion_clips(
    jobs: List[Dict[str, Any]],
    out_dir: Path,
    motion_style: Optional[Dict[str, Any]] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    stop: Optional[threading.Event] = None,
) -> Dict[str, str]:
    """Render one or more `DynamicShortClip` jobs (opaque H.264 MP4 or transparent ProRes 4444 MOV) via warm Remotion worker.

    Each job dict:
      {"id": str, "template": str, "duration_sec": float, "props": dict,
       "transparent": bool (optional), "canvas_width": 1080, "canvas_height": 1920}
    Returns mapping {job_id: rendered_file_path}.
    """
    import cc_motion as mot

    if not jobs:
        return {}
    engine_dir = mot.find_motion_engine_dir()
    if not engine_dir:
        raise RuntimeError("Local Remotion motion_engine not found")

    out_dir.mkdir(parents=True, exist_ok=True)
    results: Dict[str, str] = {}
    pending: List[Tuple[str, str, float, bool, Dict[str, Any], Path, str]] = []

    version = _short_remotion_src_fingerprint(engine_dir)
    # 1. Cache-first pre-check: skip Webpack bundling & headless Chrome completely on 100% cache hit!
    for job in jobs:
        jid = str(job["id"])
        tpl = str(job.get("template") or "short_stat_punch")
        if tpl not in VALID_SHORT_TEMPLATES:
            tpl = "short_stat_punch"
        is_overlay = bool(job.get("transparent")) or (tpl in OVERLAY_SHORT_TEMPLATES)
        dur = max(1.0, min(210.0, float(job.get("duration_sec") or 4.5)))
        cw = int(job.get("canvas_width") or SHORT_W)
        ch = int(job.get("canvas_height") or SHORT_H)
        props = _enrich_short_cue_props(tpl, job.get("props") or {})

        input_props: Dict[str, Any] = {
            "template": tpl,
            "durationSec": round(dur, 3),
            "transparent": is_overlay,
            "canvasWidth": cw,
            "canvasHeight": ch,
            "props": props,
        }
        if motion_style:
            input_props["style"] = motion_style
        if _short_look(tpl):
            input_props["look"] = "clean"

        ext = ".mov" if is_overlay else ".mp4"
        h = _short_asset_key(version, input_props)
        out_file = out_dir / f"short_{jid}_{tpl}_{h}{ext}"
        if out_file.is_file() and out_file.stat().st_size > 10_000:
            results[jid] = str(out_file)
        else:
            pending.append((jid, tpl, dur, is_overlay, input_props, out_file, ext))

    if not pending:
        if progress_cb:
            progress_cb(100.0, f"Reused {len(results)} cached 9:16 graphics (0s)!")
        return results

    base_cmd, env = mot._build_remotion_runtime(engine_dir)
    concurrency = mot._optimal_remotion_concurrency()
    worker = None

    try:
        if progress_cb:
            progress_cb(5.0, "Preparing local 9:16 Remotion Shorts engine…")
        bundle_dir = _get_cached_short_remotion_bundle(engine_dir, base_cmd, env)

        batch_cmd = mot._build_node_batch_cmd(engine_dir, base_cmd, str(bundle_dir), concurrency)
        if not batch_cmd:
            raise RuntimeError("Remotion batch_render.mjs unavailable")

        worker = mot._PersistentRemotionWorker(batch_cmd, cwd=engine_dir, env=env)
        if not worker.start(timeout=35.0):
            raise RuntimeError("Remotion warm Chrome worker failed to start")

        total = len(pending)
        for idx, (jid, tpl, dur, is_overlay, input_props, out_file, ext) in enumerate(pending):
            if stop is not None and stop.is_set():
                raise Stopped("The graphics were stopped.")
            if progress_cb:
                progress_cb(15.0 + 80.0 * (idx / float(total)), f"Rendering 9:16 graphic {idx + 1}/{total} ({tpl})…")

            tmp_out = out_file.with_name(f"{out_file.stem}.rendering{ext}")
            payload = {
                "id": jid,
                "compositionId": "DynamicShortClip",
                "outputLocation": str(tmp_out),
                "inputProps": input_props,
                "isOverlay": is_overlay,
                "concurrency": concurrency,
            }
            st, detail = worker.render_clip(payload, timeout=max(120.0, dur * 8.0))
            if st != "ok" or not tmp_out.is_file():
                raise RuntimeError(f"Remotion Short render failed ({jid}): {detail or st}")
            os.replace(tmp_out, out_file)
            results[jid] = str(out_file)

        if progress_cb:
            progress_cb(100.0, f"Rendered {len(results)} vertical graphics!")
        return results
    finally:
        if worker is not None:
            worker.close()


# ---------- Helper: Normalize Any Visual / External Video Beat Into Exact Dimensions ----------

def _extract_audio_track(src: Path, out_m4a: Path, start: float = 0.0, dur: Optional[float] = None) -> Path:
    """Write one clip's audio as 48 kHz stereo AAC."""
    cmd = ["ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src)]
    if dur is not None:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-vn", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", str(out_m4a)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_m4a.is_file():
        raise RuntimeError(f"Insert audio extract failed ({src.name}): {(res.stderr or '')[:220]}")
    return out_m4a


# Where an uploaded image / clip sits in `floating_card`: upper third, clear of the speaker's face.
FLOAT_CARD_BOX_W, FLOAT_CARD_BOX_H, FLOAT_CARD_Y = 960, 620, 230


def build_floating_card_clip(
    beat: Dict[str, Any],
    dur_sec: float,
    out_mov: Path,
    rendered_motion_map: Optional[Dict[str, str]] = None,
    fps: int = SHORT_FPS,
) -> Path:
    """Build one `floating_card` beat as a full-canvas 1080x1920 ProRes 4444 clip with alpha.

    Motion cards hold their last frame for beats longer than the Remotion render. Uploaded images
    and clips become a card over the camera, keeping any transparency of their own.
    """
    kind = str(beat.get("kind") or "motion").strip().lower()
    bid = str(beat.get("id") or "beat")
    src_str = str(beat.get("video_path") or beat.get("image_path") or beat.get("file_path") or "").strip()
    if kind == "motion":
        src_str = (rendered_motion_map or {}).get(bid) or str(beat.get("file_path") or "")
    if not src_str or not Path(src_str).is_file():
        raise FileNotFoundError(f"Visual for beat {bid} not found: {src_str or 'no file selected'}")
    is_still = Path(src_str).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")

    cmd = ["ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error"]
    if is_still:
        cmd += ["-loop", "1", "-framerate", str(fps)]
    elif kind != "motion":
        cmd += ["-ss", f"{max(0.0, float(beat.get('video_start') or 0.0)):.3f}"]
    cmd += ["-i", src_str]
    vf = "format=rgba,"
    if kind != "motion":
        vf += (
            f"scale={FLOAT_CARD_BOX_W}:{FLOAT_CARD_BOX_H}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={SHORT_W}:{SHORT_H}:(ow-iw)/2:{FLOAT_CARD_Y}:color=black@0,"
        )
    vf += f"fps={fps},setsar=1"
    if kind == "motion":
        vf += f",tpad=stop_mode=clone:stop_duration={dur_sec + 1.0:.1f}"
    part = _partial_path(out_mov)
    try:
        res = subprocess.run(
            [*cmd, "-t", f"{dur_sec:.3f}", "-vf", vf, "-an",
             "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", str(part)],
            capture_output=True, text=True,
        )
        if res.returncode != 0 or not part.is_file():
            raise RuntimeError(f"Floating card build failed ({bid}): {(res.stderr or '')[:220]}")
        os.replace(part, out_mov)
    finally:
        part.unlink(missing_ok=True)
    return out_mov

def _normalize_beat_media(
    beat: Dict[str, Any],
    target_w: int,
    target_h: int,
    dur_sec: float,
    out_mp4: Path,
    fps: int = SHORT_FPS,
    rendered_motion_map: Optional[Dict[str, str]] = None,
) -> Tuple[Path, bool]:
    """Return (normalized_mp4_path, has_usable_audio) for a single visual/video/motion beat."""
    kind = str(beat.get("kind") or "motion").strip().lower()
    bid = str(beat.get("id") or "beat")
    # Guard against a video file (.mov/.mp4) accidentally tagged kind='image'
    _raw_media_p = str(beat.get("video_path") or beat.get("image_path") or beat.get("file_path") or "").strip()
    if kind == "image" and _raw_media_p and Path(_raw_media_p).suffix.lower() in (".mp4", ".mov", ".m4v", ".webm", ".mkv"):
        kind = "video"

    if kind == "motion":
        m_path = (rendered_motion_map or {}).get(bid) or str(beat.get("file_path") or "")
        if not m_path or not Path(m_path).is_file():
            raise FileNotFoundError(f"Rendered motion clip missing for beat {bid}")
        # Trim or freeze-extend (tpad clone) to exact beat duration + ensure exact target_w x target_h
        pad_extra = max(3.0, dur_sec + 1.0)
        vf = (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=#050B2F,"
            f"tpad=stop_mode=clone:stop_duration={pad_extra:.1f},fps={fps},setsar=1"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", m_path,
            "-t", f"{dur_sec:.3f}",
            "-vf", vf,
            *_h264_encode_args(bitrate="14M", crf="17"),
            "-an",
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_mp4.is_file():
            raise RuntimeError(f"Motion beat normalize failed ({bid}): {(res.stderr or '')[:220]}")
        return out_mp4, False

    if kind == "video":
        v_src = Path(str(beat.get("video_path") or beat.get("file_path") or ""))
        if not v_src.is_file():
            raise FileNotFoundError(f"External insert video not found: {v_src}")
        v_start = max(0.0, float(beat.get("video_start", 0.0)))
        v_info = _probe_media(v_src)
        fit = str(beat.get("fit") or "contain").lower()  # 'contain' (preserve 16:9 data/slides) or 'cover' (fill frame)
        # Composite onto a Royal Navy (#050B2F) canvas via RGBA overlay so transparent alpha .mov
        # Motion Graphic Studio exports NEVER turn transparent backgrounds black!
        # In 9:16 vertical mode, place horizontal 'contain' graphics cleanly in the upper showcase zone
        # so they sit above the bottom-44% Virtual Green Screen presenter cutout.
        if fit == "contain":
            y_expr = "if(lt(h,H*0.65),max(140,(H*0.58-h)/2),(H-h)/2)" if target_h > target_w else "(H-h)/2"
            fc = (
                f"color=c=#050B2F:s={target_w}x{target_h}:r={fps}:d={dur_sec:.3f},format=rgba[bg];"
                f"[0:v]scale=w={target_w}:h={target_h}:force_original_aspect_ratio=decrease,"
                f"fps={fps},format=rgba[fg];"
                f"[bg][fg]overlay=x=(W-w)/2:y='{y_expr}':eof_action=pass,format=yuv420p,setsar=1[vout]"
            )
        else:
            fc = (
                f"color=c=#050B2F:s={target_w}x{target_h}:r={fps}:d={dur_sec:.3f},format=rgba[bg];"
                f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},fps={fps},format=rgba[fg];"
                f"[bg][fg]overlay=x=0:y=0:eof_action=pass,format=yuv420p,setsar=1[vout]"
            )
        want_audio = str(beat.get("audio_mode") or "broll_muted").lower() in ("featured_clip", "ducked")
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{v_start:.3f}", "-i", str(v_src),
            "-t", f"{dur_sec:.3f}",
            "-filter_complex", fc,
            "-map", "[vout]",
            *_h264_encode_args(bitrate="14M", crf="17"),
        ]
        if want_audio and v_info.get("has_audio"):
            cmd += ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2"]
        else:
            cmd += ["-an"]
        cmd.append(str(out_mp4))
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_mp4.is_file():
            raise RuntimeError(f"External video beat normalize failed ({bid}): {(res.stderr or '')[:220]}")
        return out_mp4, bool(want_audio and v_info.get("has_audio"))

    if kind == "image":
        img_src = Path(str(beat.get("image_path") or beat.get("file_path") or ""))
        if not img_src.is_file():
            raise FileNotFoundError(f"Image beat not found: {img_src}")
        fit = str(beat.get("fit") or "contain").lower()
        if fit == "cover":
            fc = (
                f"color=c=#050B2F:s={target_w}x{target_h}:r={fps}:d={dur_sec:.3f},format=rgba[bg];"
                f"[0:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                f"crop={target_w}:{target_h},fps={fps},format=rgba[fg];"
                f"[bg][fg]overlay=x=0:y=0:shortest=1,format=yuv420p,setsar=1[vout]"
            )
        else:
            y_expr = "if(lt(h,H*0.65),max(140,(H*0.58-h)/2),(H-h)/2)" if target_h > target_w else "(H-h)/2"
            fc = (
                f"color=c=#050B2F:s={target_w}x{target_h}:r={fps}:d={dur_sec:.3f},format=rgba[bg];"
                f"[0:v]scale=w={target_w}:h={target_h}:force_original_aspect_ratio=decrease,"
                f"fps={fps},format=rgba[fg];"
                f"[bg][fg]overlay=x=(W-w)/2:y='{y_expr}':shortest=1,format=yuv420p,setsar=1[vout]"
            )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-t", f"{dur_sec:.3f}", "-i", str(img_src),
            "-filter_complex", fc,
            "-map", "[vout]",
            *_h264_encode_args(bitrate="12M", crf="17"),
            "-an",
            str(out_mp4),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not out_mp4.is_file():
            raise RuntimeError(f"Image beat normalize failed ({bid}): {(res.stderr or '')[:220]}")
        return out_mp4, False

    raise ValueError(f"Unsupported beat kind: {kind}")


def _make_navy_backdrop_video(target_w: int, target_h: int, dur_sec: float, out_mp4: Path, fps: int = SHORT_FPS) -> Path:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c=#050B2F:s={target_w}x{target_h}:r={fps}:d={dur_sec:.3f}",
        *_h264_encode_args(bitrate="6M", crf="18"),
        "-an",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Backdrop gen failed: {(res.stderr or '')[:200]}")
    return out_mp4


# What sits behind Tevis and his cards: made by scripts/make_short_backdrop.py, 32 seconds that repeat.
BACKDROP = Path(__file__).resolve().parent / "brand_assets" / "short_backdrop.mp4"
BACKDROP_LOOP_SEC = 32
_NAVY_YUV = (27, 145, 123)  # what #050B2F is in the finished reel


def _backdrop_start(short_id: str) -> int:
    """Where in the loop a Short starts, so they don't all open on the same piece of line."""
    return int(hashlib.sha1(str(short_id).encode("utf-8")).hexdigest()[:6], 16) % BACKDROP_LOOP_SEC


def _backdrop_filter(beats: List[Dict[str, Any]], start: int = 0, reel: str = "[0:v]", loop: str = "[2:v]", out: str = "[bg]") -> str:
    """Swap the reel's plain navy for the moving backdrop and leave what is drawn on it alone.

    Only the difference from plain navy is added, so white text stays white. Pictures and clips he
    added fill the screen themselves, so nothing is drawn over them. The start is cut here and not with
    -ss, which would also repeat from there and make the line jump."""
    y, u, v = (128 - n for n in _NAVY_YUV)
    own = [(float(b.get("start") or 0.0), float(b.get("end") or 0.0)) for b in beats if str(b.get("kind") or "motion").lower() in ("video", "image")]
    enable = f":enable='not({_during(own)})'" if own else ""
    return (
        f"{loop}trim=start={start},setpts=PTS-STARTPTS,fps={SHORT_FPS},lutyuv=y='clip(val{y:+d},0,255)':u='clip(val{u:+d},0,255)':v='clip(val{v:+d},0,255)',setsar=1[lift];"
        f"{reel}format=yuv420p,setsar=1[plain];[plain][lift]blend=all_mode=grainmerge:shortest=1{enable}{out};"
    )


def _still_on_backdrop(card: Any, at_sec: float) -> Any:
    """One frame of what _backdrop_filter does, for the layout pictures."""
    from PIL import Image

    back = _extract_single_frame_rgb(BACKDROP, at_sec) if BACKDROP.is_file() else None
    if back is None or back.shape[:2] != (card.height, card.width):
        return card
    lift = back.astype(np.int16) - np.array([5, 11, 47], dtype=np.int16)
    rgb = np.clip(np.array(card.convert("RGB")).astype(np.int16) + lift, 0, 255).astype(np.uint8)
    return Image.fromarray(rgb).convert("RGBA")


def _build_beat_reel(
    beats: List[Dict[str, Any]],
    total_dur: float,
    target_w: int,
    target_h: int,
    work_dir: Path,
    rendered_motion_map: Dict[str, str],
    fallback_video: Optional[Path] = None,
    fps: int = SHORT_FPS,
    whip_pan: bool = False,
) -> Tuple[Path, List[Dict[str, Any]]]:
    """Assemble a continuous target_w x target_h video reel covering [0..total_dur] from timed beats.

    When `whip_pan=True` and there are 2..16 slices, bridges consecutive visual beats with a subtle
    160ms directional `smoothleft` wipe while padding each pre-transition slice by +0.16s so total
    duration and 20ms WhisperX caption sync remain 100% exact.
    """
    sorted_beats = sorted(
        [b for b in (beats or []) if float(b.get("end", 0)) > float(b.get("start", 0)) + 0.1],
        key=lambda b: float(b.get("start", 0.0)),
    )

    # Build contiguous timeline slices covering [0.0 .. total_dur]
    slices: List[Tuple[float, float, Optional[Dict[str, Any]]]] = []
    cursor = 0.0
    for b in sorted_beats:
        bs = max(cursor, float(b.get("start", 0.0)))
        be = min(total_dur, float(b.get("end", total_dur)))
        if be <= bs + 0.1:
            continue
        if bs > cursor + 0.05:
            slices.append((cursor, bs, None))
        slices.append((bs, be, b))
        cursor = be
    if cursor < total_dur - 0.05:
        slices.append((cursor, total_dur, None))
    if not slices:
        slices = [(0.0, total_dur, None)]

    use_whip = bool(whip_pan) and 2 <= len(slices) <= 16 and all((s1 - s0) >= 0.45 for s0, s1, _ in slices)
    xfade_d = 0.16 if use_whip else 0.0

    # Content-hash cache for the assembled beat reel (0s on re-renders when beats haven't changed!)
    def _file_sig(fp: Optional[str]) -> Tuple[str, int, int]:
        if not fp:
            return ("", 0, 0)
        p = Path(fp)
        if not p.is_file():
            return (str(fp), 0, 0)
        try:
            st = p.stat()
            return (str(p.resolve()), st.st_size, st.st_mtime_ns)
        except OSError:
            return (str(fp), 0, 0)

    slice_sig_items = []
    for s0, s1, beat in slices:
        if beat is None:
            slice_sig_items.append((round(s0, 3), round(s1, 3), "none"))
        else:
            bid = str(beat.get("id") or "")
            kind = str(beat.get("kind") or "motion").lower()
            m_sig = _file_sig((rendered_motion_map or {}).get(bid) or str(beat.get("file_path") or ""))
            slice_sig_items.append((
                round(s0, 3), round(s1, 3), kind, bid, m_sig,
                str(beat.get("audio_mode") or ""),
                # Everything _normalize_beat_media() reads, or an edited beat replays the old reel.
                _file_sig(str(beat.get("video_path") or "")),
                _file_sig(str(beat.get("image_path") or "")),
                round(float(beat.get("video_start") or 0.0), 3),
                str(beat.get("fit") or "contain").lower(),
            ))
    fb_sig = _file_sig(str(fallback_video)) if fallback_video else ("", 0, 0)
    reel_sig = hashlib.sha1(
        json.dumps(
            {
                "v": 2, "w": target_w, "h": target_h, "fps": fps,
                "dur": round(total_dur, 3), "whip": use_whip, "fb": fb_sig, "slices": slice_sig_items,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:12]
    reel_out = work_dir / f"beat_reel_{target_w}x{target_h}_{reel_sig}.mp4"
    reel_aud_json = work_dir / f"beat_reel_{target_w}x{target_h}_{reel_sig}.audio.json"
    if reel_out.is_file() and reel_out.stat().st_size > 10_000 and reel_aud_json.is_file():
        try:
            cached_aud = json.loads(reel_aud_json.read_text(encoding="utf-8"))
            if isinstance(cached_aud, list) and all(Path(str(ev.get("path") or "")).is_file() for ev in cached_aud):
                return reel_out, cached_aud
        except Exception:
            pass

    slice_durs: List[float] = [max(0.1, s1 - s0) for s0, s1, _ in slices]
    reel_part = _partial_path(reel_out)

    def _build_one_slice(args: Tuple[int, float, float, Optional[Dict[str, Any]]]) -> Tuple[int, Path, Optional[Dict[str, Any]]]:
        idx, s0, s1, beat = args
        base_dur = max(0.1, s1 - s0)
        # Pad non-final slices by xfade_d so the 160ms xfade overlap yields exact total_dur!
        dur = base_dur + (xfade_d if (use_whip and idx < len(slices) - 1) else 0.0)
        p_out = work_dir / f"reel_part_{reel_sig}_{idx:03d}.mp4"
        aud_ev: Optional[Dict[str, Any]] = None
        if beat is None or str(beat.get("kind") or "").lower() == "camera":
            if fallback_video and fallback_video.is_file():
                vf = (
                    f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,"
                    f"crop={target_w}:{target_h},fps={fps},setsar=1"
                )
                cmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{s0:.3f}", "-t", f"{dur:.3f}", "-i", str(fallback_video),
                    "-vf", vf,
                    *_h264_encode_args(bitrate="14M", crf="17"),
                    "-an",
                    str(p_out),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0 or not p_out.is_file():
                    raise RuntimeError(f"Camera slice failed: {(res.stderr or '')[:220]}")
            else:
                _make_navy_backdrop_video(target_w, target_h, dur, p_out, fps=fps)
        else:
            _, has_aud = _normalize_beat_media(
                beat,
                target_w=target_w,
                target_h=target_h,
                dur_sec=dur,
                out_mp4=p_out,
                fps=fps,
                rendered_motion_map=rendered_motion_map,
            )
            if has_aud:
                # The video parts are deleted once joined; the final mix still needs this audio.
                aud_out = work_dir / f"reel_aud_{reel_sig}_{idx:03d}.m4a"
                _extract_audio_track(p_out, aud_out)
                aud_ev = {
                    "start": s0,
                    "end": s1,
                    "path": str(aud_out),
                    "audio_mode": str(beat.get("audio_mode") or "featured_clip").lower(),
                }
        return idx, p_out, aud_ev

    # Normalize beat slices in parallel (up to 4 hardware encodes at once — ~3x faster on multi-beat Shorts!)
    tasks = [(idx, s0, s1, beat) for idx, (s0, s1, beat) in enumerate(slices)]
    if len(tasks) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(tasks))) as pool:
            built = list(pool.map(_build_one_slice, tasks))
    else:
        built = [_build_one_slice(tasks[0])]
    built.sort(key=lambda x: x[0])

    part_paths: List[Path] = [p for _, p, _ in built]
    audio_events: List[Dict[str, Any]] = [ev for _, _, ev in built if ev is not None]

    def _save_reel_meta() -> None:
        try:
            reel_aud_json.write_text(json.dumps(audio_events), encoding="utf-8")
        except OSError:
            pass

    if len(part_paths) == 1:
        os.replace(part_paths[0], reel_out)
        _save_reel_meta()
        return reel_out, audio_events

    if use_whip:
        try:
            xf_inputs: List[str] = []
            for p in part_paths:
                xf_inputs += ["-i", str(p)]
            xf_parts: List[str] = [f"[{i}:v]fps={fps},format=yuv420p,settb=AVTB[s{i}]" for i in range(len(part_paths))]
            prev_lbl = "[s0]"
            acc_offset = 0.0
            for i in range(1, len(part_paths)):
                acc_offset += slice_durs[i - 1]
                out_lbl = f"[xf{i}]" if i < len(part_paths) - 1 else "[vout]"
                xf_parts.append(
                    f"{prev_lbl}[s{i}]xfade=transition=smoothleft:duration={xfade_d:.3f}:offset={max(0.05, acc_offset):.3f}{out_lbl}"
                )
                prev_lbl = out_lbl
            xf_cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                *xf_inputs,
                "-filter_complex", ";".join(xf_parts),
                "-map", "[vout]",
                *_h264_encode_args(bitrate="14M", crf="17"),
                "-an",
                str(reel_part),
            ]
            xf_res = subprocess.run(xf_cmd, capture_output=True, text=True)
            if xf_res.returncode == 0 and reel_part.is_file() and reel_part.stat().st_size > 10_000:
                os.replace(reel_part, reel_out)
                _save_reel_meta()
                for _p in part_paths:
                    try:
                        _p.unlink(missing_ok=True)
                    except OSError:
                        pass
                return reel_out, audio_events
            log.info("Whip-pan xfade fell back to clean concat: %s", (xf_res.stderr or "")[:160])
        except Exception as xe:
            log.info("Whip-pan xfade fallback: %s", xe)

    list_txt = work_dir / f"concat_{target_w}x{target_h}_{reel_sig}.txt"

    def _cleanup_reel_parts():
        for _p in part_paths:
            try:
                _p.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            list_txt.unlink(missing_ok=True)
        except OSError:
            pass
    list_txt.write_text(
        "\n".join(f"file '{str(p.resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in part_paths),
        encoding="utf-8",
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(list_txt),
        *_h264_encode_args(bitrate="14M", crf="17"),
        "-an",
        str(reel_part),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not reel_part.is_file():
        reel_part.unlink(missing_ok=True)
        raise RuntimeError(f"Beat reel concat failed: {(res.stderr or '')[:240]}")
    os.replace(reel_part, reel_out)
    _save_reel_meta()
    _cleanup_reel_parts()
    return reel_out, audio_events


def _detect_head_top_y_from_alpha(fg_alpha_u8: Any) -> Optional[int]:
    """Return pixel Y of the top crown of the presenter's head from an RVM alpha mask (H x W uint8)."""
    if fg_alpha_u8 is None or getattr(fg_alpha_u8, "ndim", 0) != 2:
        return None
    h, w = fg_alpha_u8.shape
    if h < 16 or w < 16:
        return None
    x0, x1 = int(w * 0.16), int(w * 0.84)
    band = fg_alpha_u8[:, x0:x1]
    min_cols = max(8, int(round((x1 - x0) * 0.04)))
    row_counts = np.count_nonzero(band >= 140, axis=1)
    ys = np.where(row_counts >= min_cols)[0]
    if ys.size == 0:
        return None
    return int(ys[0])


def _compute_tbh_head_offset_y(
    head_top_y: Optional[int],
    text_alpha_u8: Any,
    canvas_h: int,
    overlap_ratio: float = 0.22,
) -> int:
    """Compute vertical pixel shift `dy` so Text Behind Head stays ~78% readable above the hair
    while tucking ONLY the bottom ~22% behind the presenter's crown (magazine-cover 3D depth)."""
    if head_top_y is None or text_alpha_u8 is None or getattr(text_alpha_u8, "ndim", 0) != 2:
        return 0
    # Use high alpha threshold (>=140) so soft outer drop-shadows don't distort true letter bounds
    row_has_ink = np.max(text_alpha_u8, axis=1) >= 140
    ys = np.where(row_has_ink)[0]
    if ys.size < 8:
        return 0
    text_top_y = int(ys[0])
    text_bot_y = int(ys[-1])

    # Isolate the bottom contiguous band (the giant headline, ignoring any small subtext pill above it)
    headline_top_y = text_top_y
    for y in range(text_bot_y, text_top_y, -1):
        if not row_has_ink[y]:
            headline_top_y = y + 1
            break
    headline_h = max(32, text_bot_y - headline_top_y)

    # Tuck only ~22% of the giant headline height (clamped 22..52px) behind the top of the head
    overlap_px = int(round(max(20.0, min(52.0, headline_h * overlap_ratio))))
    desired_bot_y = int(head_top_y) + overlap_px
    dy = desired_bot_y - text_bot_y

    # Never clip the top of the text/subtext off the top safe margin of the frame
    min_top_y = int(round(canvas_h * 0.036))
    if text_top_y + dy < min_top_y:
        dy = min_top_y - text_top_y
    return int(dy)


def _probe_mov_alpha_frame(mov_path: Path, w: int, h: int, at_sec: float = 0.75) -> Optional[Any]:
    """Extract a single RGBA frame's alpha channel (H x W uint8) from an alpha-encoded MOV via FFmpeg."""
    try:
        r = subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{max(0.0, at_sec):.2f}", "-i", str(mov_path),
                "-vframes", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1",
            ],
            capture_output=True,
            timeout=15,
        )
        expected = w * h * 4
        if r.returncode == 0 and len(r.stdout) >= expected:
            arr = np.frombuffer(r.stdout[:expected], dtype=np.uint8).reshape((h, w, 4))
            return arr[:, :, 3]
    except Exception:
        pass
    return None


def composite_text_behind_head_intro(
    camera_mp4: Path,
    text_overlay_mov: Path,
    out_mp4: Path,
    duration_sec: float = 2.5,
    matting_mode: str = "rvm",
) -> bool:
    """Composite a 3-layer Text Behind Head depth clip (Camera -> Giant Text -> Full-Frame RVM Keyed Presenter).

    Works on BOTH 9:16 Shorts (1080x1920) AND 16:9 Long-Form (1920x1080)!
    Only runs RVM matting on the short `duration_sec` (~75 frames -> ~1.1s on M4 MPS GPU).
    """
    import cv2  # type: ignore

    if not camera_mp4.is_file() or not text_overlay_mov.is_file():
        return False

    info = _probe_media(camera_mp4)
    w, h = int(info["width"] or SHORT_W), int(info["height"] or SHORT_H)
    fps = float(info["fps"] or SHORT_FPS)
    dur = max(0.5, min(float(info["duration"] or duration_sec), float(duration_sec)))

    work_dir = out_mp4.parent
    trim_cam = work_dir / f"tbh_cam_trim_{uuid.uuid4().hex[:6]}.mp4"
    fg_alpha = work_dir / f"tbh_fg_alpha_{uuid.uuid4().hex[:6]}.mov"

    try:
        # 1. Trim exact opening clip matching text duration
        r_tr = subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", "0", "-t", f"{dur:.3f}", "-i", str(camera_mp4),
                "-r", str(int(round(fps))), *_h264_encode_args(bitrate="14M", crf="16"),
                "-an", str(trim_cam),
            ],
            capture_output=True, text=True,
        )
        if r_tr.returncode != 0 or not trim_cam.is_file():
            return False

        # 2. Full-frame RVM PyTorch MPS / ONNX portrait matting (~75 frames -> ~1s)
        rvm_mps_model = None
        rvm_mps_dev = None
        rvm_sess = None
        try:
            rvm_mps_model, rvm_mps_dev = _get_rvm_mps_model()
        except Exception:
            rvm_mps_model = None
        if rvm_mps_model is None:
            try:
                rvm_sess, _ = _get_rvm_session()
            except Exception:
                rvm_sess = None
        if rvm_mps_model is None and rvm_sess is None:
            return False

        cap = cv2.VideoCapture(str(trim_cam))
        enc = subprocess.Popen(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", f"{fps:.3f}", "-i", "pipe:0",
                *_prores_alpha_encode_args(), "-an", str(fg_alpha),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        ds_val = float(min(1.0, 512.0 / float(max(w, h))))
        mps_rec: List[Any] = [None, None, None, None]
        torch_mod = None
        if rvm_mps_model is not None:
            import torch as _torch  # type: ignore

            torch_mod = _torch
        else:
            r1 = np.zeros((1, 1, 1, 1), dtype=np.float32)
            r2 = np.zeros((1, 1, 1, 1), dtype=np.float32)
            r3 = np.zeros((1, 1, 1, 1), dtype=np.float32)
            r4 = np.zeros((1, 1, 1, 1), dtype=np.float32)
            ds_ratio = np.array([ds_val], dtype=np.float32)

        written = 0
        head_top_samples: List[int] = []
        try:
            while True:
                ok, bgr = cap.read()
                if not ok or bgr is None:
                    break
                if bgr.shape[1] != w or bgr.shape[0] != h:
                    bgr = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                if rvm_mps_model is not None and torch_mod is not None:
                    with torch_mod.no_grad():
                        src_t = (
                            torch_mod.from_numpy(rgb)
                            .to(device=rvm_mps_dev, dtype=torch_mod.float32)
                            .permute(2, 0, 1).unsqueeze(0).mul_(1.0 / 255.0)
                        )
                        fgr_t, pha_t, mps_rec[0], mps_rec[1], mps_rec[2], mps_rec[3] = rvm_mps_model(
                            src_t, mps_rec[0], mps_rec[1], mps_rec[2], mps_rec[3], ds_val
                        )
                        pha_2d_t = pha_t[0, 0].clamp_(0.0, 1.0)
                        pha_2d_t = torch_mod.where(pha_2d_t < 0.08, torch_mod.zeros_like(pha_2d_t), pha_2d_t)
                        pha_2d_t = ((pha_2d_t - 0.06) / 0.88).clamp_(0.0, 1.0)
                        rgba_t = torch_mod.cat(
                            [(fgr_t[0].permute(1, 2, 0).clamp_(0.0, 1.0) * 255.0), (pha_2d_t.unsqueeze(-1) * 255.0)],
                            dim=-1,
                        ).to(torch_mod.uint8)
                        rgba = rgba_t.cpu().numpy()
                else:
                    src_in = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
                    fgr, pha, r1, r2, r3, r4 = rvm_sess.run(
                        None, {"src": src_in, "r1i": r1, "r2i": r2, "r3i": r3, "r4i": r4, "downsample_ratio": ds_ratio}
                    )
                    fgr_u8 = np.clip(fgr[0].transpose(1, 2, 0) * 255.0, 0, 255).astype(np.uint8)
                    pha_2d = np.clip(pha[0, 0], 0.0, 1.0)
                    pha_2d[pha_2d < 0.08] = 0.0
                    pha_2d = np.clip((pha_2d - 0.06) / 0.88, 0.0, 1.0)
                    rgba = np.dstack([fgr_u8, np.clip(pha_2d * 255.0, 0, 255).astype(np.uint8)])
                if written < 18 and (written % 2 == 0):
                    ht = _detect_head_top_y_from_alpha(rgba[:, :, 3])
                    if ht is not None:
                        head_top_samples.append(ht)
                assert enc.stdin is not None
                enc.stdin.write(rgba.tobytes())
                written += 1
        finally:
            cap.release()
            if enc.stdin:
                enc.stdin.close()
            enc.wait()
        if written < 2 or not fg_alpha.is_file():
            return False

        # Auto-align text vertically to the presenter's actual hairline (~22% subtle overlap behind hair, ~78% crisp & readable above!)
        text_dy = 0
        if head_top_samples:
            med_head_y = int(round(float(np.median(head_top_samples))))
            text_alpha = _probe_mov_alpha_frame(text_overlay_mov, w, h, at_sec=min(0.85, dur * 0.45))
            if text_alpha is not None:
                text_dy = _compute_tbh_head_offset_y(med_head_y, text_alpha, h, overlap_ratio=0.22)
                log.info("Text Behind Head auto-align: head_top_y=%d -> text_dy=%+d px", med_head_y, text_dy)

        # 3. 3-Layer Depth Composite: Camera -> Auto-Aligned Text Behind Head -> RVM Keyed Presenter on Top!
        r_comp = subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(trim_cam),
                "-i", str(text_overlay_mov),
                "-i", str(fg_alpha),
                "-filter_complex", f"[0:v][1:v]overlay=0:{text_dy}:shortest=1[mid];[mid][2:v]overlay=0:0:shortest=1,format=yuv420p[vout]",
                "-map", "[vout]",
                *_h264_encode_args(bitrate="14M", crf="16"),
                "-an", str(out_mp4),
            ],
            capture_output=True, text=True,
        )
        return r_comp.returncode == 0 and out_mp4.is_file()
    finally:
        for p in (trim_cam, fg_alpha):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


# ---------- 2-Host Split-Screen Reframer (Bootleg Weekly / Guest Livestreams) ----------

def _build_dual_host_stack_video(
    src_video: Path,
    out_mp4: Path,
    fps: int = SHORT_FPS,
) -> Path:
    """Stack left host (top) and right host (bottom) from a 16:9 split-screen stream into crisp 1080x1920 cards."""
    info = _probe_media(src_video)
    sw, sh = int(info["width"]), int(info["height"])
    half_w = (sw // 2) - ((sw // 2) % 2)
    card_w, card_h = 1000, 680  # Crisp framed host panels with Royal Navy surround + top/center/bottom safe space

    vf = (
        f"color=c=#050B2F:s={SHORT_W}x{SHORT_H}:r={fps}[bg];"
        f"[0:v]split=2[left_raw][right_raw];"
        f"[left_raw]crop={half_w}:{sh}:0:0,scale={card_w}:{card_h}:force_original_aspect_ratio=increase,"
        f"crop={card_w}:{card_h},drawbox=x=0:y=0:w=iw:h=ih:color=#E3AD5B@0.75:t=4[top_host];"
        f"[right_raw]crop={half_w}:{sh}:{half_w}:0,scale={card_w}:{card_h}:force_original_aspect_ratio=increase,"
        f"crop={card_w}:{card_h},drawbox=x=0:y=0:w=iw:h=ih:color=#E3AD5B@0.45:t=3[bot_host];"
        f"[bg][top_host]overlay=x={(SHORT_W - card_w) // 2}:y=220:shortest=1[s1];"
        f"[s1][bot_host]overlay=x={(SHORT_W - card_w) // 2}:y=1010:shortest=1,fps={fps},setsar=1[vout]"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src_video),
        "-filter_complex", vf,
        "-map", "[vout]", "-map", "0:a?",
        *_h264_encode_args(bitrate="14M", crf="17"),
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
        "-shortest",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_mp4.is_file():
        raise RuntimeError(f"Dual-host stack build failed: {(res.stderr or '')[:240]}")
    return out_mp4


# ---------- Main 5-Template Vertical Short Compositor ----------

def _default_caption_y_for_layout(layout: str) -> int:
    if layout == "presenter_cutout":
        return 1120  # Between the graphic and the top of his head. Lower lands on his face.
    if layout == "split_media_top":
        return 1015  # Right across the gold divider seam between top media and bottom Tevis
    if layout == "dual_host_stack":
        return 905   # Centered cleanly between top host and bottom host
    if layout == "floating_card":
        return 1380  # Chest level below top-third floating card & face
    return 1380      # Classic Shorts sweet spot (safely below face & above YT/IG/TT bottom UI)


BADGE_SIZE = (544, 140)
BADGE_XY = (14, 1740)


def _render_channel_subscribe_badge_png(out_png: Path) -> Path:
    """The Subscribe / @FunOfInvesting badge. It also covers the name tag OBS leaves in the bottom left of his cutout."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    W, H = 460, 118
    pad = 12
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # Grounded drop shadow
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.rounded_rectangle([pad, pad + 4, W - pad, H - pad + 4], radius=24, fill=(0, 0, 0, 185))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=7))
    im = Image.alpha_composite(im, sh)

    # Dark obsidian glass pill body (100% opaque so zero OBS name-tag pixels can bleed through!)
    pill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)
    pd.rounded_rectangle(
        [pad, pad, W - pad, H - pad],
        radius=22,
        fill=(9, 13, 24, 250),
        outline=(255, 255, 255, 44),
        width=2,
    )

    # Crisp YouTube Red Play Icon on left
    ix0, iy0 = pad + 20, pad + 21
    iw, ih = 74, 52
    pd.rounded_rectangle([ix0, iy0, ix0 + iw, iy0 + ih], radius=14, fill=(230, 32, 32, 255))
    # Sharp white centered play triangle
    tri = [
        (ix0 + 29, iy0 + 13),
        (ix0 + 29, iy0 + ih - 13),
        (ix0 + 53, iy0 + ih // 2),
    ]
    pd.polygon(tri, fill=(255, 255, 255, 255))

    # Load Option D Barlow Condensed Black for SUBSCRIBE + clean sans for @FunOfInvesting
    barlow = Path(__file__).resolve().parent / "frontend" / "src" / "assets" / "fonts" / "BarlowCondensed-Black.ttf"
    font_sub = None
    for fp in (str(barlow), "/System/Library/Fonts/Supplemental/Impact.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        if os.path.isfile(fp):
            try:
                font_sub = ImageFont.truetype(fp, 44)
                break
            except Exception:
                continue
    font_sub = font_sub or ImageFont.load_default()

    font_handle = None
    for fp in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        if os.path.isfile(fp):
            try:
                font_handle = ImageFont.truetype(fp, 22)
                break
            except Exception:
                continue
    font_handle = font_handle or ImageFont.load_default()

    tx = ix0 + iw + 20
    pd.text((tx, pad + 12), "SUBSCRIBE", font=font_sub, fill=(255, 255, 255, 255))
    pd.text((tx + 1, pad + 60), "@FunOfInvesting", font=font_handle, fill=(243, 204, 126, 240))

    im = Image.alpha_composite(im, pill).resize(BADGE_SIZE, Image.Resampling.LANCZOS)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, "PNG")
    return out_png


def _publish_short(cmd, output):
    """Keep the last completed Short intact until its replacement passes a probe."""
    tmp = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.mp4")
    try:
        res = subprocess.run([*cmd[:-1], str(tmp)], capture_output=True, text=True)
        if res.returncode != 0 or not tmp.is_file() or not tmp.stat().st_size:
            raise RuntimeError(f"Final 9:16 Short render failed: {(res.stderr or '')[:320]}")
        info = _probe_media(tmp)
        if (info["width"], info["height"]) != (SHORT_W, SHORT_H) or info["duration"] <= 0:
            raise RuntimeError("Final Short did not pass the duration and dimensions check.")
        os.replace(tmp, output)
        return info
    finally:
        tmp.unlink(missing_ok=True)


def _enforce_intro_and_beat_non_overlap(
    beats: List[Dict[str, Any]],
    *,
    intro_hold_sec: float,
    total_dur: float,
    extend_final_to_end: bool = True,
) -> List[Dict[str, Any]]:
    """Guarantee ZERO graphic overlap with the opening Hook Banner / Text Behind Head and ZERO beat-to-beat overlap."""
    hold = max(0.0, min(float(intro_hold_sec or 0.0), max(0.0, total_dur - 1.5)))
    raw = sorted(
        [dict(b) for b in (beats or []) if float(b.get("end", 0.0)) > float(b.get("start", 0.0)) + 0.1],
        key=lambda b: float(b.get("start", 0.0)),
    )
    if not raw:
        return []

    cleaned: List[Dict[str, Any]] = []
    for idx, b in enumerate(raw):
        bs = max(0.0, float(b.get("start", 0.0)))
        be = min(total_dur, float(b.get("end", total_dur)))
        if hold > 0.05 and bs < hold:
            if be > hold + 1.2:
                bs = hold
            elif not cleaned:
                next_s = float(raw[idx + 1].get("start", total_dur)) if idx + 1 < len(raw) else total_dur
                avail = min(total_dur, next_s) - hold
                if avail >= 1.8:
                    bs = hold
                    be = min(total_dur, next_s, hold + max(3.0, min(5.5, be - float(b.get("start", 0.0)))))
                else:
                    continue
            else:
                continue

        if cleaned and bs < float(cleaned[-1]["end"]):
            prev_s = float(cleaned[-1]["start"])
            if bs - prev_s >= 1.2:
                cleaned[-1]["end"] = round(bs, 2)
            else:
                bs = float(cleaned[-1]["end"])

        if be <= bs + 0.8:
            continue
        b["start"] = round(bs, 2)
        b["end"] = round(be, 2)
        cleaned.append(b)

    if cleaned and extend_final_to_end and float(cleaned[-1]["end"]) < total_dur - 0.15:
        cleaned[-1]["end"] = round(total_dur, 2)
    return cleaned


def _stage_clean_voice(
    stitched_src: Path,
    has_voice: bool,
    audio_events: List[Dict[str, Any]],
    total_dur: float,
    out_m4a: Path,
) -> Path:
    """Write the Short's speech plus insert-clip audio, without SFX or music.

    Fast Re-Mix rebuilds from this file, so turning sound design off is exact and turning it on
    twice never stacks effects.
    """
    inputs = ["-i", str(stitched_src)]
    voice = "[0:a]" if has_voice else ""
    duck = "+".join(
        f"between(t,{float(ev['start']):.3f},{float(ev['end']):.3f})"
        for ev in audio_events if ev["audio_mode"] == "featured_clip"
    )
    if not has_voice:
        parts = [f"anullsrc=r=48000:cl=stereo,atrim=0:{total_dur:.3f}[amain]"]
    elif duck:
        parts = [f"{voice}volume='if({duck},0.05,1.0)':eval=frame[amain]"]
    else:
        parts = [f"{voice}anull[amain]"]
    labels = "[amain]"
    for i, ev in enumerate(audio_events, start=1):
        inputs += ["-i", str(ev["path"])]
        delay_ms = int(round(float(ev["start"]) * 1000))
        vol = "1.0" if ev["audio_mode"] == "featured_clip" else "0.22"
        parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms},volume={vol},apad[ae{i}]")
        labels += f"[ae{i}]"
    parts.append(f"{labels}amix=inputs={1 + len(audio_events)}:duration=first:normalize=0[aout]")
    res = subprocess.run(
        ["ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error", *inputs,
         "-filter_complex", ";".join(parts), "-map", "[aout]",
         "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", str(out_m4a)],
        capture_output=True, text=True,
    )
    if res.returncode != 0 or not out_m4a.is_file():
        raise RuntimeError(f"Clean voice backup failed: {(res.stderr or '')[:220]}")
    return out_m4a


def plan_intro_and_beats(
    short_spec: Dict[str, Any], total_dur: float, layout: str, words: Optional[List[Dict[str, Any]]] = None
) -> Dict[str, Any]:
    """Resolve which opening hook runs, and where each beat lands after it.

    Shared by the MP4 render and the Resolve export so both place every layer at the same time.
    A graphic whose number or quote isn't verified becomes a `camera` beat: Tevis is on screen there.
    `words` are the Short's aligned words when the spec doesn't hold them yet.
    """
    short_spec = factlock.lock_short_spec(short_spec, words)
    held: List[Dict[str, Any]] = []

    def _hold(item_id: str, item: Dict[str, Any], start: float) -> None:
        claim = next((c for c in item["fact"]["claims"] if c["verdict"] in factlock.HELD), {})
        held.append({"id": item_id, "start": round(start, 2), "shown": claim.get("shown", ""), "reason": claim.get("reason", "")})

    tbh_raw = short_spec.get("text_behind_head")
    tbh_cfg = tbh_raw if isinstance(tbh_raw, dict) else {}
    tbh_enabled = bool(tbh_cfg.get("enabled")) and bool(str(tbh_cfg.get("text") or "").strip())
    if tbh_enabled and factlock.is_held(tbh_cfg):
        _hold("text_behind_head", tbh_cfg, 0.0)
        tbh_enabled = False
    tbh_dur = min(total_dur, max(1.4, min(4.0, float(tbh_cfg.get("duration_sec") or 2.5)))) if tbh_enabled else 0.0

    # Skip the banner while the Text Behind Head hook owns the opening.
    banner = short_spec.get("banner")
    banner_enabled = (
        not tbh_enabled
        and isinstance(banner, dict)
        and bool(banner.get("headline") or banner.get("kicker") or banner.get("ticker"))
        and total_dur > 4.2
    )
    if banner_enabled and factlock.is_held(banner):
        _hold("banner", banner, 0.0)
        banner_enabled = False
    banner_exit = banner_dur = 0.0
    if banner_enabled:
        banner_exit = max(2.0, min(3.6, float(banner.get("exitSec") or 3.4)))
        banner_dur = min(total_dur, banner_exit + 0.25)

    beats = [dict(b, id=str(b.get("id") or f"b{i+1}")) for i, b in enumerate(short_spec.get("beats") or [])]
    between = bool(short_spec.get("camera_between_beats"))  # director v2: Tevis fills the time no graphic does
    # Guarantee Beat #1 NEVER collides underneath the opening Hook Banner or Text Behind Head!
    beats = _enforce_intro_and_beat_non_overlap(
        beats,
        intro_hold_sec=tbh_dur if tbh_enabled else banner_dur,
        total_dur=total_dur,
        extend_final_to_end=not between and (
            layout in ("presenter_cutout", "split_media_top") and not bool(short_spec.get("custom_assets_only"))
        ),
    )
    for i, b in enumerate(beats):
        if str(b.get("kind") or "").lower() == "camera":  # a graphic he took off
            beats[i] = {"id": b["id"], "kind": "camera", "start": 0.0 if i == 0 else b["start"], "end": b["end"]}
        elif b.get("price_missing"):
            ticker = str((b.get("props") or {}).get("ticker") or "").strip().upper()
            held.append({"id": b["id"], "start": round(float(b["start"]), 2), "shown": f"{ticker} price chart".strip(),
                         "reason": f"No price history was found for {ticker or 'this chart'}", "no_prices": True, "ticker": ticker})
            beats[i] = {"id": b["id"], "kind": "camera", "start": 0.0 if i == 0 else b["start"], "end": b["end"]}
        elif nothing_to_show(b):
            held.append({"id": b["id"], "start": round(float(b["start"]), 2), "shown": "Empty graphic", "reason": "This graphic has nothing to show", "empty": True})
            beats[i] = {"id": b["id"], "kind": "camera", "start": 0.0 if i == 0 else b["start"], "end": b["end"]}
        elif factlock.is_held(b):
            _hold(b["id"], b, float(b["start"]))
            # Held first graphic: stay on camera from the start instead of cutting in after the hook.
            beats[i] = {"id": b["id"], "kind": "camera", "start": 0.0 if i == 0 else b["start"], "end": b["end"]}
    if between:
        edges = [0.0, *(t for b in beats for t in (float(b["start"]), float(b["end"]))), total_dur]
        gaps = [{"id": f"camera_{i}", "kind": "camera", "start": a, "end": b}
                for i, (a, b) in enumerate(zip(edges[::2], edges[1::2])) if b - a > 0.1]
        beats = sorted([*beats, *gaps], key=lambda b: float(b["start"]))
    return {
        "tbh_cfg": tbh_cfg, "tbh_enabled": tbh_enabled, "tbh_dur": tbh_dur,
        "banner_enabled": banner_enabled, "banner_exit": banner_exit, "banner_dur": banner_dur,
        "beats": beats, "held": held,
    }


def camera_spans(beats: List[Dict[str, Any]], total_dur: float) -> List[Tuple[float, float]]:
    """Times when Tevis should fill the screen instead of a graphic."""
    spans: List[Tuple[float, float]] = []
    for b in beats:
        if str(b.get("kind") or "motion").lower() != "camera":
            continue
        s0, s1 = max(0.0, float(b["start"])), min(total_dur, float(b["end"]))
        if spans and s0 - spans[-1][1] < 0.05:
            spans[-1] = (spans[-1][0], s1)
        elif s1 > s0:
            spans.append((s0, s1))
    return spans


def host_camera(stitched_src: Path, work_dir: Path, short_spec: Dict[str, Any], layout: str) -> Tuple[Path, str]:
    """The picture to cut him from, and which half he is in. Follows him when a livestream changes its layout."""
    import cc_camera
    import cc_face as face_tracker

    focus = face_tracker.normalize_speaker_focus(short_spec.get("speaker_focus"))
    only_him = bool(short_spec.get("live_clips"))
    # The other layouts switch between two people as they talk, unless he picked a side.
    if layout == "dual_host_stack" or not (only_him or focus != "auto" or layout in ("presenter_cutout", "split_media_top")):
        return stitched_src, focus
    try:
        him = cc_camera.follow(stitched_src, focus, work_dir, _h264_encode_args(bitrate="14M", crf="16"), only_him=only_him)
    except Exception as e:
        log.warning("Couldn't follow the camera through this Short: %s", e)
        him = None
    return (him, "auto") if him else (stitched_src, focus)


CAPTION_HALF = 58      # half the height of a caption, which is always one line
CAPTION_GAP = 18
CAPTION_SET = 114      # caption_y is set for this much between its middle and the card; a caption one line high sits closer
HEAD_GAP = 44          # between the captions and his hair
BUST = (0.44, 0.66)    # how tall his cutout may be, as a share of the screen
CARD_ROOM = 760        # the least height a graphic needs above the captions


def caption_half(spec: Dict[str, Any]) -> int:
    return max(CAPTION_HALF, int(round(int(spec.get("caption_font_size") or 60) * 0.62 + 21)))


def bust_height(spec: Dict[str, Any], caption_y: int, head_in_cutout: Optional[Tuple[float, float]]) -> int:
    """How tall to draw his cutout: his hair comes just under the captions, so no empty band is left between them."""
    low, high = BUST
    share = low
    if spec.get("presenter_scale"):
        share = max(0.32, min(0.7, float(spec["presenter_scale"])))
    elif head_in_cutout:
        half = caption_half(spec)
        under = caption_places("presenter_cutout", caption_y, None, None, 0, half=half)["graphic"] + half + HEAD_GAP
        share = max(low, min(high, (SHORT_H - under) / (SHORT_H * max(0.2, 1 - head_in_cutout[0]))))
    return int(round(SHORT_H * share)) // 2 * 2


def caption_places(layout: str, caption_y: int, head_in_cutout: Optional[Tuple[float, float]],
                   head_full: Optional[Tuple[float, float]], bust_h: int, title_on_camera: bool = False, half: int = CAPTION_HALF) -> Dict[str, int]:
    """Where captions sit: {"graphic", "camera"} centres, and "floor", the lowest line a graphic may reach.

    Over a graphic they stay where he put them, above his head and below the card. While he fills the screen they go under
    his chin, or above his hair when there is no room before the buttons the apps draw at the bottom.
    """
    clear = half + CAPTION_GAP
    top = 290 if layout == "full_bleed_cutaway" else 180
    graphic = caption_y
    if layout == "presenter_cutout":
        graphic -= max(0, CAPTION_SET - clear)
    if layout == "presenter_cutout" and head_in_cutout:
        graphic = min(graphic, int(SHORT_H - bust_h * (1 - head_in_cutout[0])) - clear)
    if layout in ("presenter_cutout", "full_bleed_cutaway"):
        graphic = max(graphic, top + CARD_ROOM + clear)
    low = _default_caption_y_for_layout("full_bleed_cutaway")
    on_camera = max(low, caption_y) if layout != "full_bleed_cutaway" else (caption_y if caption_y > 1200 else low)
    if head_full:
        under, above = int(head_full[1] * SHORT_H) + clear, int(head_full[0] * SHORT_H) - half - HEAD_GAP
        if on_camera < under:
            on_camera = under if under <= 1500 or layout == "floating_card" or above < (620 if title_on_camera else 330) else above
    return {"graphic": graphic, "camera": min(on_camera, 1640), "floor": graphic - clear}


TITLE_H = 1060


def _title_floor(places: Dict[str, int], head_full: Optional[Tuple[float, float]], on_camera: bool, layout: str, half: int = CAPTION_HALF) -> int:
    """The lowest line the opening title may reach: above the captions, and above his hair when he fills the screen."""
    if layout == "split_media_top":
        return 900
    if not on_camera:
        return places["floor"]
    floor = places["camera"] - half - CAPTION_GAP
    return max(330, min(floor, int(head_full[0] * SHORT_H) - CAPTION_GAP if head_full else 620, 760))


def caption_top_expr(places: Dict[str, int], camera: List[Tuple[float, float]], strip_h: int = 340) -> str:
    """ffmpeg expression for the top of the caption strip."""
    at = {k: max(0, min(SHORT_H - strip_h, int(places[k]) - strip_h // 2)) for k in ("graphic", "camera")}
    return f"if({_during(camera)},{at['camera']},{at['graphic']})" if camera and at["camera"] != at["graphic"] else str(at["graphic"])


def on_camera_spans(beats: List[Dict[str, Any]], total_dur: float, layout: str) -> List[Tuple[float, float]]:
    """Every moment he fills the screen, whatever the layout."""
    if layout == "floating_card":
        return [(0.0, total_dur)]
    if layout == "full_bleed_cutaway":
        shown = sorted((float(b["start"]), float(b["end"])) for b in beats if str(b.get("kind") or "motion").lower() != "camera")
        edges = [0.0, *(t for s in shown for t in s), total_dur]
        return [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a > 0.02]
    return camera_spans(beats, total_dur) if layout in ("presenter_cutout", "split_media_top") else []


def _full_screen_camera(stitched_src: Path, work_dir: Path, speaker_focus: str) -> Path:
    """Face-tracked 9:16 camera for full-screen moments in the cutout and split layouts (cached)."""
    import cc_face as face_tracker

    st = stitched_src.stat()
    sig = hashlib.sha1(f"{stitched_src.name}|{st.st_size}|{st.st_mtime_ns}|{speaker_focus}".encode("utf-8")).hexdigest()[:12]
    out = work_dir / f"gap_camera_{sig}.mp4"
    if not (out.is_file() and out.stat().st_size > 10_000):
        part = _partial_path(out)
        face_tracker.reframe_video_to_916(
            stitched_src, part, sample_fps=2.0, out_w=SHORT_W, out_h=SHORT_H, speaker_focus=speaker_focus,
        )
        os.replace(part, out)
    return out


def _during(spans: List[Tuple[float, float]]) -> str:
    """ffmpeg expression that is true inside `spans`, half-open on frame edges so cuts land exactly."""
    return "+".join(
        f"gte(t,{round(s0 * SHORT_FPS) / SHORT_FPS - 0.01:.3f})*lt(t,{round(s1 * SHORT_FPS) / SHORT_FPS - 0.01:.3f})"
        for s0, s1 in spans
    )


def _show_camera_during(base: Path, camera: Path, spans: List[Tuple[float, float]], out: Path) -> Path:
    """Cover `base` with the full-screen camera during `spans`."""
    part = _partial_path(out)
    res = subprocess.run(
        [
            "ffmpeg", "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-i", str(base), "-i", str(camera),
            "-filter_complex",
            f"[1:v]scale={SHORT_W}:{SHORT_H},setsar=1[cam];"
            f"[0:v][cam]overlay=0:0:eof_action=pass:enable='{_during(spans)}',format=yuv420p[v]",
            "-map", "[v]", *_h264_encode_args(bitrate="14M", crf="16"), "-an", str(part),
        ],
        capture_output=True, text=True,
    )
    if res.returncode != 0 or not part.is_file():
        raise RuntimeError(f"Full-screen camera step failed: {(res.stderr or '')[:220]}")
    os.replace(part, out)
    return out


def compose_vertical_short(
    short_spec: Dict[str, Any],
    out_mp4: str | Path,
    work_dir: Optional[str | Path] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, Any]:
    """Build a complete, ready-to-post 1080x1920 vertical Short MP4 from a declarative `short_spec`.

    Handles:
      1. Segment trim/stitch + optional DeepFilterNet3 voice polish
      2. Auto WhisperX 20ms word alignment (if `words` not already supplied)
      3. Remotion 9:16 batch render of motion beats + transparent kinetic captions/context banner
      4. Layout compositing (`presenter_cutout`, `split_media_top`, `full_bleed_cutaway`,
         `dual_host_stack`, `floating_card`) with AI Virtual Green Screen (RVM) or Chroma Key
      5. External video insert mixing (muted B-roll or featured audio clip) + H.264/AAC export
    """
    import cc_face as face_tracker

    t0 = time.time()
    out_p = Path(out_mp4).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)

    layout = str(short_spec.get("layout") or "presenter_cutout").strip().lower()
    if layout not in VALID_SHORT_LAYOUTS:
        raise ValueError(f"Unknown layout '{layout}'. Valid: {VALID_SHORT_LAYOUTS}")

    matting_mode = str(short_spec.get("matting_mode") or "rvm").strip().lower()
    source_video = short_spec.get("source_video") or ""
    segments = short_spec.get("segments")
    clean_voice = bool(short_spec.get("clean_voice", False))
    color_look = str(short_spec.get("color_look") or "look1").strip().lower()
    caption_style = str(short_spec.get("caption_style") or "clean_bold").strip().lower()
    caption_y = int(short_spec.get("caption_y") or _default_caption_y_for_layout(layout))
    banner = short_spec.get("banner")
    motion_style = short_spec.get("motion_style")
    presenter_x = str(short_spec.get("presenter_x") or "center").strip().lower()

    owns_tmp = work_dir is None
    wdir = Path(work_dir) if work_dir is not None else Path(tempfile.mkdtemp(prefix="cc_short_build_"))
    wdir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Trim / stitch clean 30fps CFR spoken source track (with Studio Color Grade — Look 1 default)
        if progress_cb:
            progress_cb(5.0, f"Preparing 30fps spoken source ({color_look})…")
        stitched_src, total_dur, _src_info = _extract_stitched_source(
            source_video,
            segments=segments,
            out_mp4=wdir / "stitched_source.mp4",
            fps=SHORT_FPS,
            clean_voice=clean_voice,
            color_look=color_look,
        )

        # 2. Word-level 20ms WhisperX timestamps (reuse supplied words or run locally)
        words = short_spec.get("words")
        align_backend = "supplied"
        needs_evidence = any(
            factlock.find_claims(b) for b in (short_spec.get("beats") or []) if isinstance(b, dict)
        )
        if not words and (caption_style != "off" or needs_evidence):
            if progress_cb:
                progress_cb(16.0, "Running WhisperX 20ms forced word alignment…")
            try:
                words, align_backend = align_short_transcript(
                    stitched_src,
                    wdir,
                    initial_prompt=str(short_spec.get("initial_prompt") or ""),
                )
            except Exception as e:
                if caption_style != "off":
                    raise
                log.warning("No transcript to check this Short's graphics against: %s", e)
            try:
                (wdir / "aligned_words.json").write_text(
                    json.dumps({"backend": align_backend, "words": words}),
                    encoding="utf-8",
                )
            except OSError:
                pass

        # The rest of the picture work reads from this: only him, whatever the stream showed around him.
        if progress_cb:
            progress_cb(22.0, "Finding your camera in the recording…")
        camera_src, camera_focus = host_camera(stitched_src, wdir, short_spec, layout)

        # 3. Prepare all Remotion 9:16 render jobs in ONE warm Chrome batch!
        remotion_jobs: List[Dict[str, Any]] = []
        split_top_h = 1080  # Top 1080x1080 square media zone in split_media_top

        # Optional 0-2.5s "Text Behind Head" Hook Layer (Camera -> Giant Text -> Full-Frame RVM Keyed Presenter!)
        # and the compact Top Context Banner (never both). See plan_intro_and_beats().
        short_spec = {**short_spec, "beats": load_beat_prices(short_spec.get("beats"))}
        intro = plan_intro_and_beats(short_spec, total_dur, layout, words=words)
        tbh_cfg, tbh_enabled, tbh_dur = intro["tbh_cfg"], intro["tbh_enabled"], intro["tbh_dur"]
        banner_enabled, b_exit_clamped, banner_dur = intro["banner_enabled"], intro["banner_exit"], intro["banner_dur"]
        beats = intro["beats"]

        import cc_camera

        cam_spans = on_camera_spans(beats, total_dur, layout)
        try:
            head_full = cc_camera.head(camera_src, cam_spans, camera_focus) if cam_spans else None
            shown = [(float(b["start"]), float(b["end"])) for b in beats if str(b.get("kind") or "motion").lower() != "camera"]
            head_in_cutout = cc_camera.head(camera_src, shown or [(0.0, total_dur)], camera_focus) if layout == "presenter_cutout" else None
        except Exception as e:
            log.warning("Couldn't measure where his head is: %s", e)
            head_full = head_in_cutout = None
        opens_on_camera = bool(cam_spans) and cam_spans[0][0] < 0.1
        bust_h, half = bust_height(short_spec, caption_y, head_in_cutout), caption_half(short_spec)
        places = caption_places(layout, caption_y, head_in_cutout, head_full, bust_h, title_on_camera=banner_enabled and opens_on_camera, half=half)

        for b in beats:
            b_kind = str(b.get("kind") or "motion").lower()
            b_dur = max(1.0, float(b.get("end", total_dur)) - float(b.get("start", 0.0)))
            if b_kind == "motion":
                b_props = dict(b.get("props") or {})
                if layout in ("presenter_cutout", "floating_card"):
                    b_props.setdefault("presenterSafe", True)
                if layout in ("presenter_cutout", "full_bleed_cutaway") and caption_style != "off":
                    b_props["floorY"] = places["floor"]
                remotion_jobs.append({
                    "id": b["id"],
                    "template": str(b.get("template") or "short_stat_punch"),
                    # Motion cards finish animating within ~4.5s and hold static; cap Remotion render to 5.5s & let FFmpeg tpad hold cleanly!
                    "duration_sec": min(b_dur, 5.5),
                    "transparent": layout == "floating_card",
                    "canvas_width": SHORT_W,
                    "canvas_height": split_top_h if layout == "split_media_top" else SHORT_H,
                    "props": b_props,
                })
            elif b_kind == "video" and b.get("source_label"):
                # Optional crisp broadcast source badge overlay for external video inserts
                remotion_jobs.append({
                    "id": f"{b['id']}_chrome",
                    "template": "short_video_frame",
                    "duration_sec": b_dur,
                    "transparent": True,
                    "canvas_width": SHORT_W,
                    "canvas_height": split_top_h if layout == "split_media_top" else SHORT_H,
                    "props": {
                        "sourceLabel": b.get("source_label"),
                        "ticker": b.get("ticker", ""),
                        "caption": b.get("caption", ""),
                        "topY": 64 if layout == "split_media_top" else 148,
                    },
                })

        if tbh_enabled:
            remotion_jobs.append({
                "id": "_tbh_overlay",
                "template": "short_text_behind_head",
                "duration_sec": tbh_dur,
                "transparent": True,
                "canvas_width": SHORT_W,
                "canvas_height": SHORT_H,
                "props": {
                    "text": str(tbh_cfg.get("text") or "").strip(),
                    "subtext": str(tbh_cfg.get("subtext") or "").strip(),
                    "accent": str(tbh_cfg.get("accent") or "white").strip().lower(),
                    "layoutV": 2,
                },
            })

        title_clean = bool(_short_look("short_hook_banner"))
        if banner_enabled:
            remotion_jobs.append({
                "id": "_banner_overlay",
                "template": "short_hook_banner",
                "duration_sec": banner_dur,
                "transparent": True,
                "canvas_width": SHORT_W,
                "canvas_height": TITLE_H if title_clean else 380,
                "props": {**banner, "exitSec": b_exit_clamped, "topY": int(banner.get("topY") or 92),
                          **({"overCamera": opens_on_camera, "floorY": _title_floor(places, head_full, opens_on_camera, layout, half)} if title_clean else {})},
            })

        # Compact 1080x340 WhisperX 20ms Kinetic Caption Strip (caption_y = exact vertical center in 0..1920)
        caption_strip_h = 340
        if caption_style != "off" and bool(words):
            default_max_words = 1 if caption_style == "word_cut" else 3
            default_font_size = 70 if caption_style == "word_cut" else 60
            remotion_jobs.append({
                "id": "_captions_overlay",
                "template": "short_captions_layer",
                "duration_sec": total_dur,
                "transparent": True,
                "canvas_width": SHORT_W,
                "canvas_height": caption_strip_h,
                "props": {
                    "words": words or [],
                    "compactStrip": True,
                    "captionY": caption_y,
                    "captionStyle": caption_style,
                    "fontSize": int(short_spec.get("caption_font_size") or default_font_size),
                    "maxWordsPerLine": int(short_spec.get("max_words_per_line") or default_max_words),
                    "maxCharsPerLine": int(short_spec.get("max_chars_per_line") or (14 if caption_style == "word_cut" else 22)),
                    "wordGap": int(short_spec.get("caption_word_gap") or 26),
                    "letterSpacingEm": float(
                        short_spec.get("caption_letter_spacing")
                        if short_spec.get("caption_letter_spacing") is not None
                        else 0.025
                    ),
                },
            })

        stop = threading.Event()

        def _render_graphics() -> Dict[str, str]:
            with cc_work.work("Short step: graphics", wdir.name):
                return render_short_remotion_clips(remotion_jobs, out_dir=wdir / "remotion_cache", motion_style=motion_style, stop=stop)

        if layout != "presenter_cutout":  # there the graphics are made while he is cut out, below
            if progress_cb:
                progress_cb(28.0, f"Rendering {len(remotion_jobs)} native 9:16 Remotion clips…")
            rendered_map = _render_graphics()

        # 4. Layout-Specific Base Video Construction
        matting_meta: Optional[Dict[str, Any]] = None
        audio_events: List[Dict[str, Any]] = []
        base_video = wdir / "base_1080x1920.mp4"

        use_whip_pan = bool(short_spec.get("whip_pan", True))
        # The cutout and split layouts have no full-screen camera of their own to fall back to.
        full_cam_spans = camera_spans(beats, total_dur) if layout in ("presenter_cutout", "split_media_top") else []
        if full_cam_spans:
            use_whip_pan = False  # the wipe would smear the empty backdrop in as the camera ends

        if layout == "presenter_cutout":
            def _backdrop() -> Tuple[Dict[str, str], Path, List[Dict[str, Any]]]:
                """Layer 0: the graphics, joined into one full-size reel. Then the full-screen camera, which only needs the recording."""
                rendered = _render_graphics()
                with cc_work.work("Short step: graphics reel", wdir.name):
                    reel, events = _build_beat_reel(
                        beats,
                        total_dur=total_dur,
                        target_w=SHORT_W,
                        target_h=SHORT_H,
                        work_dir=wdir,
                        rendered_motion_map=rendered,
                        fallback_video=None,
                        fps=SHORT_FPS,
                        whip_pan=use_whip_pan,
                    )
                if full_cam_spans and not stop.is_set():
                    with cc_work.work("Short step: full-screen camera", wdir.name):
                        _full_screen_camera(camera_src, wdir, camera_focus)  # kept, and picked up further down
                return rendered, reel, events

            # Layer 1: Keyed presenter foreground (cached across banner/caption/beat re-renders -> 0s on tweaks!)
            chroma_col = str(short_spec.get("chroma_color") or "0x00b140")
            chroma_sim = float(short_spec.get("chroma_similarity") or 0.18)
            chroma_bld = float(short_spec.get("chroma_blend") or 0.08)
            matte_sig = hashlib.md5(
                json.dumps(
                    {
                        "src": str(camera_src.resolve()),
                        "sz": camera_src.stat().st_size if camera_src.is_file() else 0,
                        "mode": matting_mode,
                        "h": bust_h,
                        "focus": camera_focus,
                        "c": [chroma_col, round(chroma_sim, 3), round(chroma_bld, 3)],
                    },
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest()[:12]
            alpha_mov = wdir / f"presenter_alpha_{matte_sig}.mov"
            if alpha_mov.is_file() and alpha_mov.stat().st_size > 10_000:
                a_info = _probe_media(alpha_mov)
                matting_meta = {
                    "ok": True,
                    "engine": f"cached-{matting_mode}",
                    "output_path": str(alpha_mov),
                    "size": [int(a_info["width"]), int(a_info["height"])],
                    "elapsed_sec": 0.0,
                    "cached": True,
                }
                if progress_cb:
                    progress_cb(28.0, f"Making {len(remotion_jobs)} graphics (your cutout is kept from last time)…")
                rendered_map, bg_reel, audio_events = _backdrop()
            else:
                if progress_cb:
                    progress_cb(28.0, f"Cutting you out and making {len(remotion_jobs)} graphics at the same time…")
                alpha_part = _partial_path(alpha_mov)

                def _cut_out() -> Dict[str, Any]:
                    with cc_work.work("Short step: cutout", wdir.name):
                        meta = matte_presenter_video(
                            camera_src,
                            alpha_part,
                            matting_mode=matting_mode,
                            target_h=bust_h,
                            chroma_color=chroma_col,
                            chroma_similarity=chroma_sim,
                            chroma_blend=chroma_bld,
                            speaker_focus=camera_focus,
                            stop=stop,
                        )
                    os.replace(alpha_part, alpha_mov)  # kept even if a graphic fails, so a retry is quick
                    if progress_cb:
                        progress_cb(65.0, "You're cut out, finishing the rest of the picture…")
                    return meta

                try:
                    (rendered_map, bg_reel, audio_events), matting_meta = side_by_side(_backdrop, _cut_out, stop)
                finally:
                    alpha_part.unlink(missing_ok=True)
                matting_meta["output_path"] = str(alpha_mov)
            pw, ph = matting_meta["size"]
            if presenter_x == "left":
                px = 20
            elif presenter_x == "right":
                px = max(0, SHORT_W - pw - 20)
            else:
                px = max(0, (SHORT_W - pw) // 2)
            py = SHORT_H - ph

            # Cache presenter-over-slides base video so caption / TBH / badge tweaks skip this encode completely (0s)!
            base_sig = hashlib.sha1(
                json.dumps(
                    {
                        "bg": [str(bg_reel.name), bg_reel.stat().st_size if bg_reel.is_file() else 0],
                        "fg": [str(alpha_mov.name), alpha_mov.stat().st_size if alpha_mov.is_file() else 0],
                        "xy": [px, py],
                        "back": [BACKDROP.stat().st_size, _backdrop_filter(beats, _backdrop_start(wdir.name))] if BACKDROP.is_file() else None,
                    },
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest()[:12]
            cached_base = wdir / f"base_presenter_{base_sig}.mp4"
            if cached_base.is_file() and cached_base.stat().st_size > 10_000:
                base_video = cached_base
                if progress_cb:
                    progress_cb(82.0, "Reusing cached presenter composite (0s)…")
            else:
                if progress_cb:
                    progress_cb(80.0, "Compositing presenter over 9:16 slides & captions…")
                fc, back_in = f"[0:v][1:v]overlay=x={px}:y={py}:shortest=1,format=yuv420p[vbase]", []
                if BACKDROP.is_file():
                    fc = _backdrop_filter(beats, _backdrop_start(wdir.name)) + fc.replace("[0:v]", "[bg]")
                    back_in = ["-stream_loop", "-1", "-i", str(BACKDROP)]
                base_part = _partial_path(cached_base)
                cmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(bg_reel),
                    "-i", str(alpha_mov),
                    *back_in,
                    "-filter_complex", fc,
                    "-map", "[vbase]",
                    *_h264_encode_args(bitrate="14M", crf="16"),
                    "-an",
                    str(base_part),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0 or not base_part.is_file():
                    raise RuntimeError(f"Presenter composite failed: {(res.stderr or '')[:260]}")
                os.replace(base_part, cached_base)
                base_video = cached_base

        elif layout == "split_media_top":
            # Top 1080x1080: External video / chart / exhibit reel
            if progress_cb:
                progress_cb(55.0, "Building top media panel & bottom face-tracked speaker…")
            top_reel, audio_events = _build_beat_reel(
                beats,
                total_dur=total_dur,
                target_w=SHORT_W,
                target_h=split_top_h,
                work_dir=wdir,
                rendered_motion_map=rendered_map,
                fallback_video=None,
                fps=SHORT_FPS,
            )
            # Bottom 1080x840: Face-tracked Tevis with gold divider line (strictly confined to chosen half if camera_focus is left/right)
            bot_h = SHORT_H - split_top_h  # 840
            face_probe = face_tracker.probe_video_speaker_face(camera_src, num_samples=6, speaker_focus=camera_focus)
            src_info = _probe_media(camera_src)
            sw, sh = int(src_info["width"]), int(src_info["height"])
            crop_h = sh - (sh % 2)
            crop_w = min(sw - (sw % 2), int(round(crop_h * (SHORT_W / float(bot_h)))))
            crop_w -= crop_w % 2
            default_cx = 0.25 if camera_focus == "left" else (0.75 if camera_focus == "right" else 0.5)
            cx_norm = float(face_probe.get("cx", default_cx)) if face_probe.get("detected") else default_cx
            crop_y = 0
            if camera_focus in ("left", "right") and sw >= int(sh * 1.25):
                half_w = (sw // 2) - ((sw // 2) % 2)
                crop_w = min(crop_w, max(320, half_w))
                crop_w -= crop_w % 2
                crop_h = min(sh - (sh % 2), max(240, int(round(crop_w * (bot_h / float(SHORT_W))))))
                crop_h -= crop_h % 2
                crop_x = int(round(cx_norm * sw - crop_w * 0.5))
                if camera_focus == "left":
                    crop_x = max(0, min(max(0, half_w - crop_w), crop_x))
                else:
                    crop_x = max(min(sw - crop_w, half_w), min(sw - crop_w, crop_x))
                cy_norm = float(face_probe.get("cy", 0.42)) if face_probe.get("detected") else 0.42
                crop_y = max(0, min(sh - crop_h, int(round(cy_norm * sh - crop_h * 0.42))))
                crop_y -= crop_y % 2
            else:
                crop_x = max(0, min(sw - crop_w, int(round(cx_norm * sw - crop_w * 0.5))))
            crop_x -= crop_x % 2

            fc = (
                f"[0:v]scale={SHORT_W}:{split_top_h},setsar=1[topv];"
                f"[1:v]crop={crop_w}:{crop_h}:{crop_x}:{crop_y},scale={SHORT_W}:{bot_h}:flags=lanczos,setsar=1[botv];"
                f"[topv][botv]vstack=inputs=2,"
                f"drawbox=x=0:y={split_top_h - 3}:w={SHORT_W}:h=6:color=#E3AD5B:t=fill[vbase]"
            )
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(top_reel),
                "-i", str(camera_src),
                "-filter_complex", fc,
                "-map", "[vbase]",
                *_h264_encode_args(bitrate="14M", crf="16"),
                "-an",
                str(base_video),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0 or not base_video.is_file():
                raise RuntimeError(f"Split-screen composite failed: {(res.stderr or '')[:260]}")

        elif layout == "dual_host_stack":
            if progress_cb:
                progress_cb(60.0, "Building 2-host stacked split-screen…")
            _build_dual_host_stack_video(stitched_src, base_video, fps=SHORT_FPS)

        elif layout == "floating_card":
            if progress_cb:
                progress_cb(55.0, "Reframing speaker & compositing floating cards…")
            cam_916 = wdir / "cam_916.mp4"
            face_tracker.reframe_video_to_916(
                camera_src,
                cam_916,
                sample_fps=2.0,
                out_w=SHORT_W,
                out_h=SHORT_H,
                speaker_focus=camera_focus,
            )
            # Overlay any transparent floating motion cards onto cam_916 at their exact [start, end]
            cur_v = cam_916
            prev_temp: Optional[Path] = None
            for idx, b in enumerate(beats):
                bs = float(b.get("start", 0.0))
                be = float(b.get("end", total_dur))
                card_dur = max(0.1, be - bs)
                b_kind = str(b.get("kind") or "motion").strip().lower()
                if b_kind == "camera":
                    continue
                if b_kind != "motion" and not (b.get("video_path") or b.get("image_path") or b.get("file_path")):
                    log.warning("Floating card beat %s has no file yet; skipped", b["id"])
                    continue
                mov_p = rendered_map.get(b["id"])
                card_mov: Optional[Path] = None
                # Uploaded visuals need a card built; motion renders stop at 5.5s and must be held.
                if b_kind != "motion" or not mov_p or _probe_media(mov_p)["duration"] < card_dur - 0.05:
                    card_mov = build_floating_card_clip(
                        b, card_dur, wdir / f"float_card_{idx}.mov", rendered_motion_map=rendered_map
                    )
                    mov_p = str(card_mov)
                audio_mode = str(b.get("audio_mode") or "broll_muted").lower()
                insert_src = str(b.get("video_path") or b.get("file_path") or "")
                if (
                    b_kind == "video" and audio_mode in ("featured_clip", "ducked")
                    and _probe_media(insert_src)["has_audio"]
                ):
                    audio_events.append({
                        "start": bs, "end": be, "audio_mode": audio_mode,
                        "path": str(_extract_audio_track(
                            Path(insert_src), wdir / f"float_aud_{idx}.m4a",
                            start=max(0.0, float(b.get("video_start") or 0.0)), dur=card_dur,
                        )),
                    })
                nxt_v = wdir / f"float_step_{idx}.mp4"
                fc = (
                    f"[1:v]setpts=PTS+{bs:.3f}/TB[ov];"
                    f"[0:v][ov]overlay=0:0:enable='between(t,{bs:.3f},{be:.3f})':eof_action=pass[vout]"
                )
                r_ov = subprocess.run(
                    [
                        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(cur_v), "-i", mov_p,
                        "-filter_complex", fc, "-map", "[vout]",
                        *_h264_encode_args(bitrate="14M", crf="16"),
                        "-an", str(nxt_v),
                    ],
                    capture_output=True, text=True,
                )
                if card_mov is not None:
                    card_mov.unlink(missing_ok=True)
                if r_ov.returncode != 0 or not nxt_v.is_file():
                    raise RuntimeError(f"Floating card overlay failed ({b['id']}): {(r_ov.stderr or '')[:220]}")
                if prev_temp is not None:
                    try:
                        prev_temp.unlink(missing_ok=True)
                    except OSError:
                        pass
                prev_temp = nxt_v
                cur_v = nxt_v
            if prev_temp is not None and cur_v == prev_temp:
                os.replace(cur_v, base_video)
            else:
                shutil.copy2(cur_v, base_video)

        else:  # full_bleed_cutaway
            if progress_cb:
                progress_cb(55.0, "Face-tracking 9:16 camera & splicing motion cutaways…")
            cam_916 = wdir / "cam_916.mp4"
            face_tracker.reframe_video_to_916(
                camera_src,
                cam_916,
                sample_fps=2.0,
                out_w=SHORT_W,
                out_h=SHORT_H,
                speaker_focus=camera_focus,
            )
            if beats:
                reel_v, audio_events = _build_beat_reel(
                    beats,
                    total_dur=total_dur,
                    target_w=SHORT_W,
                    target_h=SHORT_H,
                    work_dir=wdir,
                    rendered_motion_map=rendered_map,
                    fallback_video=cam_916,
                    fps=SHORT_FPS,
                    whip_pan=use_whip_pan,
                )
                shutil.copy2(reel_v, base_video)
            else:
                shutil.copy2(cam_916, base_video)

        if full_cam_spans:
            if progress_cb:
                progress_cb(82.0, "Showing you full screen where a graphic was held back…")
            base_video = _show_camera_during(
                base_video, _full_screen_camera(camera_src, wdir, camera_focus), full_cam_spans,
                wdir / "base_with_camera.mp4",
            )

        # 4b. Optional 0-2.5s Text Behind Head Depth Hook (trimmed to ONLY first tbh_dur+0.35s — 30x faster — & overlaid in Step 5's single final pass!)
        tbh_mov = rendered_map.get("_tbh_overlay")
        tbh_intro_path: Optional[Path] = None
        if tbh_enabled and tbh_mov and Path(tbh_mov).is_file():
            try:
                tbh_mov_p = Path(tbh_mov)
                tbh_sig = hashlib.sha1(
                    json.dumps(
                        {
                            "v": 2,
                            "src": [str(camera_src.name), camera_src.stat().st_size if camera_src.is_file() else 0],
                            "mov": [str(tbh_mov_p.name), tbh_mov_p.stat().st_size, tbh_mov_p.stat().st_mtime_ns],
                            "dur": round(tbh_dur, 3),
                            "mode": matting_mode,
                            "focus": camera_focus,
                        },
                        sort_keys=True,
                    ).encode("utf-8")
                ).hexdigest()[:12]
                tbh_intro = wdir / f"tbh_intro_{tbh_sig}.mp4"
                if tbh_intro.is_file() and tbh_intro.stat().st_size > 10_000:
                    tbh_intro_path = tbh_intro
                    if progress_cb:
                        progress_cb(85.0, "Reusing cached Text Behind Head hook (0s)…")
                else:
                    if progress_cb:
                        progress_cb(83.0, "Compositing 2.5s Text Behind Head depth hook (RVM GPU)…")
                    # Trim ONLY the opening ~2.85s BEFORE face-tracking & 9:16 reframe (cuts ~35s -> ~1.2s on 2-3m Shorts!)
                    tbh_src_trim = wdir / f"tbh_src_trim_{tbh_sig}.mp4"
                    trim_len = min(total_dur, tbh_dur + 0.35)
                    r_tr_src = subprocess.run(
                        [
                            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                            "-ss", "0", "-t", f"{trim_len:.3f}", "-i", str(camera_src),
                            *_h264_encode_args(bitrate="14M", crf="16"),
                            "-an", str(tbh_src_trim),
                        ],
                        capture_output=True, text=True,
                    )
                    src_for_tbh = tbh_src_trim if (r_tr_src.returncode == 0 and tbh_src_trim.is_file()) else camera_src
                    tbh_cam = wdir / f"tbh_cam_916_{tbh_sig}.mp4"
                    face_tracker.reframe_video_to_916(
                        src_for_tbh,
                        tbh_cam,
                        sample_fps=2.0,
                        out_w=SHORT_W,
                        out_h=SHORT_H,
                        speaker_focus=camera_focus,
                    )
                    tbh_part = _partial_path(tbh_intro)
                    ok_tbh = composite_text_behind_head_intro(
                        tbh_cam,
                        tbh_mov_p,
                        tbh_part,
                        duration_sec=tbh_dur,
                        matting_mode=matting_mode,
                    )
                    if ok_tbh and tbh_part.is_file():
                        os.replace(tbh_part, tbh_intro)
                        tbh_intro_path = tbh_intro
                    for _tmp in (tbh_src_trim, tbh_cam, tbh_part):
                        try:
                            _tmp.unlink(missing_ok=True)
                        except OSError:
                            pass
            except Exception as te:
                log.warning("Shorts Text Behind Head hook skipped: %s", te)

        # 5. Composite Text Behind Head Hook + External Video Chrome Badges + Kinetic Captions / Top Context Banner + Audio Mix (SINGLE final pass!)
        if progress_cb:
            progress_cb(88.0, "Burning 20ms kinetic captions, badges & audio mix…")

        inputs = ["-i", str(base_video), "-i", str(stitched_src)]
        v_chain = "[0:v]"
        next_in = 2
        f_parts: List[str] = []

        # Overlay 0-2.5s Text Behind Head depth hook directly in Step 5 (eliminates redundant full-length H.264 re-encode!)
        if tbh_intro_path and tbh_intro_path.is_file():
            inputs += ["-i", str(tbh_intro_path)]
            out_lbl = f"[vtbh{next_in}]"
            f_parts.append(
                f"{v_chain}[{next_in}:v]overlay=0:0:enable='between(t,0,{tbh_dur:.3f})':eof_action=pass{out_lbl}"
            )
            v_chain = out_lbl
            next_in += 1

        # Overlay any external video chrome badges
        for b in beats:
            chrome_path = rendered_map.get(f"{b['id']}_chrome")
            if chrome_path and Path(chrome_path).is_file():
                bs = float(b.get("start", 0.0))
                be = float(b.get("end", total_dur))
                inputs += ["-i", chrome_path]
                ov_in = f"[{next_in}:v]"
                ov_shifted = f"[ch{next_in}]"
                out_lbl = f"[vc{next_in}]"
                f_parts.append(f"{ov_in}setpts=PTS+{bs:.3f}/TB{ov_shifted}")
                f_parts.append(f"{v_chain}{ov_shifted}overlay=0:0:enable='between(t,{bs:.3f},{be:.3f})':eof_action=pass{out_lbl}")
                v_chain = out_lbl
                next_in += 1

        # Overlay compact 5s Top Context Banner (1080x420) if present
        ban_mov = rendered_map.get("_banner_overlay")
        if ban_mov and Path(ban_mov).is_file():
            inputs += ["-i", ban_mov]
            out_lbl = f"[vban{next_in}]"
            f_parts.append(
                f"{v_chain}[{next_in}:v]overlay=0:0:enable='between(t,0,{banner_dur:.3f})':eof_action=pass{out_lbl}"
            )
            v_chain = out_lbl
            next_in += 1

        # Overlay branded Subscribe / @FunOfInvesting badge over bottom-left OBS name-tag cutout blob (defaults ON for presenter_cutout & split_media_top)
        default_sub_badge = layout in ("presenter_cutout", "split_media_top")
        show_sub_badge = bool(short_spec.get("show_subscribe_badge", default_sub_badge))
        if show_sub_badge:
            badge_png = _render_channel_subscribe_badge_png(wdir / "subscribe_badge_overlay.png")
            inputs += ["-i", str(badge_png)]
            out_lbl = f"[vsub{next_in}]"
            f_parts.append(f"{v_chain}[{next_in}:v]overlay={BADGE_XY[0]}:{BADGE_XY[1]}{out_lbl}")
            v_chain = out_lbl
            next_in += 1

        # Overlay compact 1080x300 WhisperX kinetic caption strip at exact safe-zone Y
        cap_mov = rendered_map.get("_captions_overlay")
        if cap_mov and Path(cap_mov).is_file():
            inputs += ["-i", cap_mov]
            out_lbl = "[vfinal]"
            cap_expr = caption_top_expr(places, cam_spans, caption_strip_h)
            f_parts.append(f"{v_chain}[{next_in}:v]overlay=0:'{cap_expr}':eof_action=pass,format=yuv420p{out_lbl}")
            v_chain = out_lbl
            next_in += 1
        else:
            f_parts.append(f"{v_chain}format=yuv420p[vfinal]")
            v_chain = "[vfinal]"

        # Audio track handling: preserve Tevis's speech by default; mix/switch cleanly for featured external clips
        # Optional Milestone 1 Sound Design (strictly opt-in: sfx_mode='off', music_mode='off' by default)
        import cc_short_audio as short_audio

        audio_design_stems = short_audio.build_audio_stems_for_short(short_spec, total_dur, wdir)
        sfx_wav = audio_design_stems.get("sfx_wav")
        music_wav = audio_design_stems.get("music_wav")

        # The voice track Fast Re-Mix reverts to. It is staged here and swapped in only after the
        # new MP4 is published: until then the old MP4 still needs its own backup.
        voice_backup = short_audio.clean_voice_backup_path(out_p)
        staged_voice: Optional[Path] = None

        a_map = "1:a?"
        if audio_events or sfx_wav or music_wav:
            # Build duck/switch audio filter if any external video beat has featured_clip or ducked audio
            main_duck_expr_terms = []
            mix_inputs = []
            for ev in audio_events:
                s0, s1 = float(ev["start"]), float(ev["end"])
                if ev["audio_mode"] == "featured_clip":
                    main_duck_expr_terms.append(f"between(t,{s0:.3f},{s1:.3f})")
                inputs += ["-i", ev["path"]]
                delay_ms = int(round(s0 * 1000))
                vol = "1.0" if ev["audio_mode"] == "featured_clip" else "0.22"
                f_parts.append(
                    f"[{next_in}:a]adelay={delay_ms}|{delay_ms},volume={vol},apad[ae{next_in}]"
                )
                mix_inputs.append(f"[ae{next_in}]")
                next_in += 1
            if sfx_wav and Path(sfx_wav).is_file():
                inputs += ["-i", str(sfx_wav)]
                mix_inputs.append(f"[{next_in}:a]")
                next_in += 1
            if music_wav and Path(music_wav).is_file():
                inputs += ["-i", str(music_wav)]
                mix_inputs.append(f"[{next_in}:a]")
                next_in += 1
            if not _src_info.get("has_audio", True):
                f_parts.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{total_dur:.3f}[amain]")
            elif main_duck_expr_terms:
                cond = "+".join(main_duck_expr_terms)
                f_parts.append(f"[1:a]volume='if({cond},0.05,1.0)':eval=frame[amain]")
            else:
                f_parts.append("[1:a]volume=1.0[amain]")
            all_a = "[amain]" + "".join(mix_inputs)
            if sfx_wav or music_wav:
                f_parts.append(
                    f"{all_a}amix=inputs={1 + len(mix_inputs)}:duration=first:normalize=0,alimiter=limit=0.95:attack=5:release=50[afinal]"
                )
            else:
                f_parts.append(f"{all_a}amix=inputs={1 + len(mix_inputs)}:duration=first:normalize=0[afinal]")
            a_map = "[afinal]"

        if sfx_wav or music_wav:
            staged_voice = _stage_clean_voice(
                stitched_src, bool(_src_info.get("has_audio", True)), audio_events, total_dur,
                wdir / "clean_voice_staged.m4a",
            )

        final_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            *inputs,
            "-filter_complex", ";".join(f_parts),
            "-map", v_chain,
            "-map", a_map,
            *_h264_encode_args(bitrate="9M", crf="17"),
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
            "-movflags", "+faststart",
            "-shortest",
            str(out_p),
        ]
        out_info = _publish_short(final_cmd, out_p)
        # Without sound design the MP4's own audio *is* the clean voice; a remix snapshots it itself.
        voice_backup.unlink(missing_ok=True)
        if staged_voice is not None:
            tmp_backup = voice_backup.with_name(f".{voice_backup.stem}.{uuid.uuid4().hex[:8]}.m4a")
            shutil.copy2(staged_voice, tmp_backup)
            os.replace(tmp_backup, voice_backup)
        if loudness.on() and loudness.plan(out_p)["filter"]:
            # Sound effects and music are mixed for the voice as it was recorded, so that is what a remix has to start from.
            if short_audio.ensure_clean_voice_backup(out_p):
                loudness.level_in_place(out_p)
        elapsed = time.time() - t0
        if progress_cb:
            progress_cb(100.0, f"Short ready ({round(out_p.stat().st_size / (1024 * 1024), 1)} MB in {elapsed:.1f}s)")

        return {
            "ok": True,
            "layout": layout,
            "output_path": str(out_p),
            "size": [out_info["width"], out_info["height"]],
            "duration_sec": round(float(out_info["duration"]), 2),
            "file_size_mb": round(out_p.stat().st_size / (1024 * 1024), 2),
            "words_count": len(words or []),
            "align_backend": align_backend,
            "caption_strip": str(cap_mov) if cap_mov and Path(cap_mov).is_file() else "",
            "caption_strip_y": max(0, min(SHORT_H - caption_strip_h, places["graphic"] - caption_strip_h // 2)),
            "caption_strip_move": caption_top_expr(places, cam_spans, caption_strip_h),
            "tbh_intro_path": str(tbh_intro_path) if tbh_intro_path and Path(tbh_intro_path).is_file() else "",
            "base_video_path": str(base_video) if base_video and Path(base_video).is_file() else "",
            "matting": matting_meta,
            "beats_rendered": sum(1 for b in beats if str(b.get("kind") or "motion").lower() != "camera"),
            "held": intro["held"],
            "elapsed_sec": round(elapsed, 2),
        }
    finally:
        if owns_tmp:
            shutil.rmtree(wdir, ignore_errors=True)
        try:
            import cc_gpu_mem as _gm
            _gm.clear_all_gpu_caches(unload_mlx=True)
        except Exception:
            pass


# ---------- Fast Multi-Layout Still Frame Previewer (Compare Layouts Before Full Render) ----------

def render_short_remotion_stills(
    jobs: List[Dict[str, Any]],
    out_dir: Path,
    motion_style: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """Render 1-frame PNG stills of `DynamicShortClip` beats via warm Remotion worker (~0.35s/still)."""
    import cc_motion as mot

    if not jobs:
        return {}
    engine_dir = mot.find_motion_engine_dir()
    if not engine_dir:
        return {}

    out_dir.mkdir(parents=True, exist_ok=True)
    base_cmd, env = mot._build_remotion_runtime(engine_dir)
    concurrency = mot._optimal_remotion_concurrency()

    version = _short_remotion_src_fingerprint(engine_dir)
    # Check cache first — skip bundling/Chrome entirely if all stills are already cached!
    results: Dict[str, str] = {}
    pending: List[Tuple[Dict[str, Any], Dict[str, Any], Path, int]] = []
    for job in jobs:
        jid = str(job["id"])
        tpl = str(job.get("template") or "short_stat_punch")
        if tpl not in VALID_SHORT_TEMPLATES:
            tpl = "short_stat_punch"
        is_overlay = bool(job.get("transparent")) or (tpl in OVERLAY_SHORT_TEMPLATES)
        dur = max(1.5, min(12.0, float(job.get("duration_sec") or 4.5)))
        cw = int(job.get("canvas_width") or SHORT_W)
        ch = int(job.get("canvas_height") or SHORT_H)
        frame_idx = int(job.get("frame", min(int(dur * SHORT_FPS) - 5, 48)))
        props = _enrich_short_cue_props(tpl, job.get("props") or {})
        input_props: Dict[str, Any] = {
            "template": tpl,
            "durationSec": round(dur, 3),
            "transparent": is_overlay,
            "canvasWidth": cw,
            "canvasHeight": ch,
            "props": props,
        }
        if motion_style:
            input_props["style"] = motion_style
        if _short_look(tpl):
            input_props["look"] = "clean"
            frame_idx = int(dur * SHORT_FPS) - 2  # the finished card: it builds up for about four seconds
        h = _short_asset_key(version, input_props, frame_idx)
        out_png = out_dir / f"still_{jid}_{tpl}_{h}.png"
        if out_png.is_file() and out_png.stat().st_size > 2_000:
            results[jid] = str(out_png)
        else:
            pending.append((job, input_props, out_png, frame_idx))

    if not pending:
        return results

    worker = None
    try:
        bundle_dir = _get_cached_short_remotion_bundle(engine_dir, base_cmd, env)
        batch_cmd = mot._build_node_batch_cmd(engine_dir, base_cmd, str(bundle_dir), concurrency)
        if not batch_cmd:
            return results
        worker = mot._PersistentRemotionWorker(batch_cmd, cwd=engine_dir, env=env)
        if not worker.start(timeout=30.0):
            return results

        for job, input_props, out_png, frame_idx in pending:
            jid = str(job["id"])
            tmp_out = out_png.with_name(f"{out_png.stem}.rendering.png")
            payload = {
                "id": jid,
                "compositionId": "DynamicShortClip",
                "outputLocation": str(tmp_out),
                "inputProps": input_props,
                "still": True,
                "frame": frame_idx,
                "isOverlay": bool(input_props.get("transparent")),
                "concurrency": concurrency,
            }
            st, _detail = worker.render_clip(payload, timeout=45.0)
            if st == "ok" and tmp_out.is_file():
                os.replace(tmp_out, out_png)
                results[jid] = str(out_png)
        return results
    except Exception as e:
        log.debug("Remotion still preview fallback: %s", e)
        return results
    finally:
        if worker is not None:
            worker.close()


def _map_local_time_to_source_time(t_local: float, segments: List[Dict[str, Any]], src_dur: float) -> float:
    """Map a stitched Short timeline timestamp back to the exact timestamp in the original source video."""
    if not segments:
        return max(0.0, min(max(0.0, src_dur - 0.1), t_local))
    cursor = 0.0
    for seg in segments:
        s0 = max(0.0, float(seg.get("start", 0.0)))
        s1 = max(s0 + 0.05, float(seg.get("end", s0 + 0.05)))
        seg_d = s1 - s0
        if t_local <= cursor + seg_d or seg is segments[-1]:
            offset = max(0.0, min(seg_d - 0.04, t_local - cursor))
            return max(0.0, min(max(0.0, src_dur - 0.05) if src_dur > 0 else s1, s0 + offset))
        cursor += seg_d
    return max(0.0, float(segments[0].get("start", 0.0)))


def _extract_single_frame_rgb(src_video: Path, t_sec: float) -> Optional[np.ndarray]:
    """Fast-seek extract 1 RGB frame from any video (even 2-4h livestreams) in ~0.08s."""
    from PIL import Image

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_png = Path(tf.name)
    try:
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{max(0.0, t_sec):.3f}", "-i", str(src_video),
            "-vframes", "1", "-q:v", "2", str(tmp_png),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if res.returncode != 0 or not tmp_png.is_file() or tmp_png.stat().st_size < 100:
            return None
        with Image.open(tmp_png) as im:
            return np.array(im.convert("RGB"))
    finally:
        try:
            tmp_png.unlink(missing_ok=True)
        except OSError:
            pass


def _matte_single_frames_rgba(
    frames_rgb: List[np.ndarray],
    crop_box: Tuple[int, int, int, int],
    target_h: int = 860,
    matting_mode: str = "rvm",
) -> List[Any]:
    """Run fast RVM MPS / ONNX / MediaPipe portrait matting on 1–3 still frames (~0.25s total)."""
    from PIL import Image

    cx, cy, cw, ch = crop_box
    out_h = max(360, int(target_h) - (int(target_h) % 2))
    out_w = max(320, int(round(out_h * (cw / float(max(1, ch))))))
    out_w -= out_w % 2

    side_fade = np.ones((out_h, out_w), dtype=np.float32)
    edge_px = 14
    ramp = np.linspace(0.0, 1.0, edge_px, dtype=np.float32)
    side_fade[:, :edge_px] *= ramp[None, :]
    side_fade[:, -edge_px:] *= ramp[::-1][None, :]

    rvm_mps_model = None
    rvm_mps_dev = None
    rvm_sess = None
    mode = (matting_mode or "rvm").strip().lower()
    if mode != "chromakey":
        try:
            rvm_mps_model, rvm_mps_dev = _get_rvm_mps_model()
        except Exception:
            rvm_mps_model = None
        if rvm_mps_model is None:
            try:
                rvm_sess, _ = _get_rvm_session()
            except Exception:
                rvm_sess = None

    ds_val = float(min(1.0, 512.0 / float(max(out_w, out_h))))
    results: List[Any] = []
    for rgb_full in frames_rgb:
        crop = rgb_full[cy : cy + ch, cx : cx + cw]
        crop_im = Image.fromarray(crop).resize((out_w, out_h), Image.Resampling.LANCZOS)
        rgb = np.array(crop_im)
        rgba: Optional[np.ndarray] = None

        if rvm_mps_model is not None:
            try:
                import torch as _torch  # type: ignore

                side_fade_t = _torch.from_numpy(side_fade).to(device=rvm_mps_dev, dtype=_torch.float32)
                src_t = (
                    _torch.from_numpy(rgb)
                    .to(device=rvm_mps_dev, dtype=_torch.float32)
                    .permute(2, 0, 1)
                    .unsqueeze(0)
                    .mul_(1.0 / 255.0)
                )
                r1 = r2 = r3 = r4 = None
                with _torch.no_grad():
                    # 3 quick warm-up passes lock RVM's recurrent state for crisp hair edges on stills
                    for _ in range(3):
                        fgr_t, pha_t, r1, r2, r3, r4 = rvm_mps_model(src_t, r1, r2, r3, r4, ds_val)
                    pha_2d_t = pha_t[0, 0].clamp_(0.0, 1.0)
                    pha_2d_t = _torch.where(pha_2d_t < 0.07, _torch.zeros_like(pha_2d_t), pha_2d_t)
                    pha_2d_t = ((pha_2d_t - 0.05) / 0.90).clamp_(0.0, 1.0) * side_fade_t
                    rgba_t = _torch.cat(
                        [
                            (fgr_t[0].permute(1, 2, 0).clamp_(0.0, 1.0) * 255.0),
                            (pha_2d_t.unsqueeze(-1) * 255.0),
                        ],
                        dim=-1,
                    ).to(_torch.uint8)
                    rgba = rgba_t.cpu().numpy()
            except Exception:
                rgba = None
        elif rvm_sess is not None:
            try:
                src_in = (rgb.astype(np.float32) / 255.0).transpose(2, 0, 1)[None, ...]
                ds_ratio = np.array([ds_val], dtype=np.float32)
                r1 = np.zeros((1, 1, 1, 1), dtype=np.float32)
                r2 = np.zeros((1, 1, 1, 1), dtype=np.float32)
                r3 = np.zeros((1, 1, 1, 1), dtype=np.float32)
                r4 = np.zeros((1, 1, 1, 1), dtype=np.float32)
                for _ in range(3):
                    fgr, pha, r1, r2, r3, r4 = rvm_sess.run(
                        None,
                        {"src": src_in, "r1i": r1, "r2i": r2, "r3i": r3, "r4i": r4, "downsample_ratio": ds_ratio},
                    )
                fgr_u8 = np.clip(fgr[0].transpose(1, 2, 0) * 255.0, 0, 255).astype(np.uint8)
                pha_2d = np.clip(pha[0, 0], 0.0, 1.0)
                pha_2d[pha_2d < 0.07] = 0.0
                pha_2d = np.clip((pha_2d - 0.05) / 0.90, 0.0, 1.0) * side_fade
                alpha_u8 = np.clip(pha_2d * 255.0, 0, 255).astype(np.uint8)
                rgba = np.dstack([fgr_u8, alpha_u8])
            except Exception:
                rgba = None

        if rgba is None:
            # Soft elliptical bust fallback if neither MPS nor ONNX is available
            yy, xx = np.ogrid[:out_h, :out_w]
            mask = (((xx - out_w * 0.5) / (out_w * 0.45)) ** 2 + ((yy - out_h * 0.58) / (out_h * 0.52)) ** 2) <= 1.0
            alpha_u8 = (mask.astype(np.float32) * side_fade * 255.0).astype(np.uint8)
            rgba = np.dstack([rgb, alpha_u8])
        results.append(Image.fromarray(rgba, "RGBA"))
    return results


def _draw_preview_caption_strip(
    canvas_rgba: Any,
    text_words: List[str],
    caption_y: int,
    caption_style: str = "clean_bold",
) -> Any:
    """Overlay a faithful preview of our kinetic caption strip at the exact safe-zone Y."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    if caption_style == "off":
        return canvas_rgba

    words = [w.strip().upper() for w in (text_words or []) if w.strip()][:4]
    if not words:
        words = ["WATCH", "THIS", "KEY", "LEVEL"]

    barlow = Path(__file__).resolve().parent / "frontend" / "src" / "assets" / "fonts" / "BarlowCondensed-Black.ttf"
    font = None
    for fp in (str(barlow), "/System/Library/Fonts/Supplemental/Impact.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        if os.path.isfile(fp):
            try:
                font = ImageFont.truetype(fp, 74)
                break
            except Exception:
                continue
    font = font or ImageFont.load_default()

    overlay = Image.new("RGBA", canvas_rgba.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    highlight_idx = min(len(words) - 1, 1)

    widths = []
    gap = 18
    for w in words:
        bb = od.textbbox((0, 0), w, font=font)
        widths.append(bb[2] - bb[0])
    total_w = sum(widths) + gap * max(0, len(words) - 1)
    cy = max(140, min(SHORT_H - 140, int(caption_y)))

    # Only draw the boxed pill when explicitly using legacy `gold_box`; default `clean_bold` is plain text + crisp shadow!
    if caption_style == "gold_box":
        sh = Image.new("RGBA", canvas_rgba.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sd.rounded_rectangle(
            [SHORT_W // 2 - total_w // 2 - 34, cy - 18, SHORT_W // 2 + total_w // 2 + 34, cy + 92],
            radius=22,
            fill=(5, 9, 32, 200),
            outline=(227, 173, 91, 110),
            width=2,
        )
        sh = sh.filter(ImageFilter.GaussianBlur(radius=3))
        canvas_rgba = Image.alpha_composite(canvas_rgba, sh)

    x = (SHORT_W - total_w) // 2
    for idx, (w, ww) in enumerate(zip(words, widths)):
        is_hi = idx == highlight_idx
        if is_hi and caption_style == "gold_box":
            od.rounded_rectangle([x - 10, cy - 4, x + ww + 10, cy + 78], radius=12, fill=(243, 204, 126, 255))
            od.text((x, cy), w, font=font, fill=(5, 11, 47, 255))
        else:
            fill = (243, 204, 126, 255) if is_hi else (255, 255, 255, 255)
            od.text((x + 4, cy + 6), w, font=font, fill=(0, 0, 0, 235))
            od.text((x, cy), w, font=font, fill=fill, stroke_width=4, stroke_fill=(6, 10, 20, 245))
        x += ww + gap

    return Image.alpha_composite(canvas_rgba, overlay)


def _crop_cover_rgba(rgb_arr: np.ndarray, target_w: int, target_h: int, cx_norm: float = 0.5) -> Any:
    """Face-centered cover crop of an RGB frame to (target_w, target_h) RGBA PIL Image."""
    from PIL import Image

    sh, sw = rgb_arr.shape[:2]
    target_ar = target_w / float(max(1, target_h))
    src_ar = sw / float(max(1, sh))
    if src_ar > target_ar:
        cw = int(round(sh * target_ar))
        ch = sh
        x0 = int(round(cx_norm * sw - cw * 0.5))
        x0 = max(0, min(sw - cw, x0))
        y0 = 0
    else:
        cw = sw
        ch = int(round(sw / target_ar))
        x0 = 0
        y0 = max(0, (sh - ch) // 3)
    crop = rgb_arr[y0 : y0 + ch, x0 : x0 + cw]
    return Image.fromarray(crop).resize((target_w, target_h), Image.Resampling.LANCZOS).convert("RGBA")


def _fallback_navy_card(w: int, h: int, title: str = "", ticker: str = "", transparent: bool = False) -> Any:
    """Clean branded Royal Navy backdrop/card fallback if Remotion still is skipped/offline."""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGBA", (w, h), (0, 0, 0, 0) if transparent else (8, 17, 34, 255))
    d = ImageDraw.Draw(im)
    if not transparent:
        # Subtle grid lines
        for gx in range(0, w, 90):
            d.line([(gx, 0), (gx, h)], fill=(255, 255, 255, 10), width=1)
        for gy in range(0, h, 90):
            d.line([(0, gy), (w, gy)], fill=(255, 255, 255, 10), width=1)
    card_y0 = 150 if h <= 1100 else 275
    card_y1 = min(h - 90, card_y0 + 540)
    d.rounded_rectangle([72, card_y0, w - 72, card_y1], radius=28, fill=(14, 24, 46, 232), outline=(227, 173, 91, 160), width=3)
    barlow = Path(__file__).resolve().parent / "frontend" / "src" / "assets" / "fonts" / "BarlowCondensed-Black.ttf"
    f_big = ImageFont.truetype(str(barlow), 76) if barlow.is_file() else ImageFont.load_default()
    f_sm = ImageFont.truetype(str(barlow), 42) if barlow.is_file() else ImageFont.load_default()
    if ticker:
        d.text((116, card_y0 + 44), f"${ticker}", font=f_sm, fill=(227, 173, 91, 255))
    lbl = (title or "KEY INSIGHT")[:34].upper()
    d.text((116, card_y0 + 120), lbl, font=f_big, fill=(255, 255, 255, 255))
    return im


def render_short_layout_previews(
    short_spec: Dict[str, Any],
    out_dir: str | Path,
    layouts: Optional[List[str]] = None,
    use_remotion: bool = True,
) -> Dict[str, Any]:
    """Generate 3 real 9:16 preview frames (Hook / Mid / Closing) for each layout variant in ~3-5 seconds.

    Lets Tevis visually compare `Virtual Green Screen`, `Split-Screen Media`, `Full-Bleed Cutaway`,
    `Floating Proof Card` (and `Dual-Host Stack`) side-by-side BEFORE committing to a full video render!
    """
    from PIL import Image, ImageDraw
    import cc_color as color_eng
    import cc_face as face_tracker

    t0 = time.time()
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)

    src_video = Path(str(short_spec.get("source_video") or ""))
    if not src_video.is_file():
        raise FileNotFoundError(f"Source video not found: {src_video}")

    color_look = color_eng.normalize_look_id(str(short_spec.get("color_look") or color_eng.DEFAULT_COLOR_LOOK))
    caption_style = str(short_spec.get("caption_style") or "clean_bold").strip().lower()

    info = _probe_media(src_video)
    src_w, src_h = int(info["width"] or 1920), int(info["height"] or 1080)
    src_dur = float(info["duration"] or 0.0)
    segments = short_spec.get("segments") or []
    total_dur = sum(max(0.05, float(s.get("end", 0)) - float(s.get("start", 0))) for s in segments) if segments else min(src_dur, 60.0)
    total_dur = max(3.0, total_dur)

    is_multi_host = bool(short_spec.get("is_multi_host"))
    if layouts:
        target_layouts = [l for l in layouts if l in VALID_SHORT_LAYOUTS]
    else:
        target_layouts = ["presenter_cutout", "split_media_top", "full_bleed_cutaway", "floating_card"]
        if is_multi_host or str(short_spec.get("layout") or "") == "dual_host_stack":
            target_layouts.append("dual_host_stack")

    # Pick 3 meaningful moments: Hook (early), Mid-Story (middle), Closing (late)
    locked = factlock.lock_short_spec(short_spec)
    if factlock.is_held(locked.get("text_behind_head")):
        locked["text_behind_head"] = {}
    if factlock.is_held(locked.get("banner")):
        locked["hook_banner"] = ""
    short_spec = locked
    beats = [{**b, "kind": "camera"} if factlock.is_held(b) else b for b in (short_spec.get("beats") or [])]
    moment_specs = [
        {"idx": 0, "label": "Hook", "t_local": min(2.6, total_dur * 0.14)},
        {"idx": 1, "label": "Mid", "t_local": total_dur * 0.48},
        {"idx": 2, "label": "Closing", "t_local": max(min(total_dur - 2.5, total_dur * 0.82), total_dur * 0.65)},
    ]

    # Map each moment to its matching beat (if any) & extract source video frames
    frames_rgb: List[np.ndarray] = []
    moment_beats: List[Optional[Dict[str, Any]]] = []
    moment_words: List[List[str]] = []
    all_words = short_spec.get("words") or []

    for m in moment_specs:
        t_loc = m["t_local"]
        t_src = _map_local_time_to_source_time(t_loc, segments, src_dur)
        m["t_src"] = round(t_src, 2)
        rgb = _extract_single_frame_rgb(src_video, t_src)
        if rgb is None:
            rgb = np.full((src_h, src_w, 3), 18, dtype=np.uint8)
        elif color_look != "raw":
            try:
                rgb = color_eng.grade_rgb_array(rgb, color_look)
            except Exception:
                pass
        frames_rgb.append(rgb)

        # Find beat active at t_loc (or nearest beat)
        matched_b = None
        for b in beats:
            if float(b.get("start", 0)) <= t_loc <= float(b.get("end", 0)):
                matched_b = b
                break
        if matched_b is None and short_spec.get("camera_between_beats"):
            matched_b = {"kind": "camera"}
        elif matched_b is None and beats:
            matched_b = beats[min(len(beats) - 1, m["idx"])]
        moment_beats.append(matched_b)

        # Grab ~4 spoken words around t_loc for authentic caption preview
        w_slice = [
            str(w.get("word") or "")
            for w in all_words
            if (t_loc - 0.5) <= float(w.get("start", -99)) <= (t_loc + 1.4)
        ]
        moment_words.append(w_slice[:4])

    # Detect speaker face center on Frame 0 (respecting speaker_focus lock if set!)
    preview_focus = face_tracker.normalize_speaker_focus(short_spec.get("speaker_focus"))
    head_full: Optional[Tuple[float, float]] = None
    whole_frames = list(frames_rgb)  # both hosts, for the stacked layout
    if short_spec.get("live_clips") or preview_focus != "auto" or str(short_spec.get("layout") or "") in ("presenter_cutout", "split_media_top"):
        try:
            import cc_camera

            alone = [cc_camera.still(src_video, m["t_src"], f, preview_focus) for m, f in zip(moment_specs, frames_rgb)]
            if any(a is not None for a in alone):
                shape = next(a.shape for a in alone if a is not None)
                frames_rgb = [a if a is not None else np.asarray(_crop_cover_rgba(f, shape[1], shape[0]).convert("RGB")) for a, f in zip(alone, frames_rgb)]
                preview_focus = "auto"
        except Exception as e:
            log.warning("Previews couldn't follow the camera: %s", e)
    default_cx = 0.25 if preview_focus == "left" else (0.75 if preview_focus == "right" else 0.5)
    face_probe: Dict[str, Any] = {"detected": False, "cx": default_cx}
    try:
        if frames_rgb[0].shape[:2] == (src_h, src_w):
            face_probe = face_tracker.probe_video_speaker_face(src_video, num_samples=2, speaker_focus=preview_focus)
        else:
            found = [f[0] for f in (face_tracker.detect_faces_in_rgb(np.ascontiguousarray(rgb)) for rgb in frames_rgb) if f]
            if found:
                face_probe = {"detected": True, "cx": float(np.median([f["cx"] for f in found])), "cy": float(np.median([f["cy"] for f in found]))}
                head_full = (min(f["y"] - 0.42 * f["h"] for f in found), max(f["y"] + 1.06 * f["h"] for f in found))
    except Exception:
        pass
    cx_norm = float(face_probe.get("cx", default_cx)) if face_probe.get("detected") else default_cx

    own_layout = str(short_spec.get("layout") or "presenter_cutout")
    bust_h, half = bust_height(short_spec, int(short_spec.get("caption_y") or _default_caption_y_for_layout("presenter_cutout")), head_full), caption_half(short_spec)

    # Matte presenter bust for the 3 frames (~0.25s total on MPS) if presenter_cutout is included
    matted_busts: List[Any] = []
    if "presenter_cutout" in target_layouts:
        crop_box = _compute_presenter_bust_crop(
            frames_rgb[0].shape[1],
            frames_rgb[0].shape[0],
            face_probe,
            aspect_w_over_h=min(0.92, SHORT_W / bust_h),
            speaker_focus=preview_focus,
        )
        matted_busts = _matte_single_frames_rgba(
            frames_rgb,
            crop_box,
            target_h=bust_h,
            matting_mode=str(short_spec.get("matting_mode") or "rvm"),
        )

    # Render Remotion still PNGs for our 3 moments in ONE fast batch!
    still_jobs: List[Dict[str, Any]] = []
    stills_dir = out_p / "remotion_stills"
    ticker = str(short_spec.get("ticker") or "")
    title = str(short_spec.get("title") or "")
    hook_banner_text = str(short_spec.get("hook_banner") or "").strip()

    preview_places = caption_places(own_layout, int(short_spec.get("caption_y") or _default_caption_y_for_layout(own_layout)), head_full, head_full, bust_h, half=half)
    if use_remotion:
        moment_beats = [
            {**b, "kind": "camera"} if b and (b.get("price_missing") or nothing_to_show(b)) else b for b in load_beat_prices(moment_beats)
        ]
        for idx, b in enumerate(moment_beats):
            if not b or str(b.get("kind") or "motion").lower() != "motion":
                continue
            tpl = str(b.get("template") or "short_stat_punch")
            b_props = dict(b.get("props") or {})
            # 1) Full 9:16 presenterSafe still (presenter_cutout + full_bleed_cutaway)
            if any(l in target_layouts for l in ("presenter_cutout", "full_bleed_cutaway")):
                p_safe = dict(b_props)
                p_safe.setdefault("presenterSafe", True)
                p_safe["floorY"] = preview_places["floor"]
                still_jobs.append({
                    "id": f"m{idx}_full",
                    "template": tpl,
                    "duration_sec": 4.5,
                    "frame": 48,
                    "transparent": False,
                    "canvas_width": SHORT_W,
                    "canvas_height": SHORT_H,
                    "props": p_safe,
                })
            # 2) Top 1080x1080 square still (split_media_top)
            if "split_media_top" in target_layouts:
                still_jobs.append({
                    "id": f"m{idx}_sq",
                    "template": tpl,
                    "duration_sec": 4.5,
                    "frame": 48,
                    "transparent": False,
                    "canvas_width": SHORT_W,
                    "canvas_height": 1080,
                    "props": dict(b_props),
                })
            # 3) Transparent 9:16 floating card still (floating_card — top-third presenterSafe card over live camera!)
            if "floating_card" in target_layouts:
                p_float = dict(b_props)
                p_float.setdefault("presenterSafe", True)
                still_jobs.append({
                    "id": f"m{idx}_float",
                    "template": tpl,
                    "duration_sec": 4.5,
                    "frame": 48,
                    "transparent": True,
                    "canvas_width": SHORT_W,
                    "canvas_height": SHORT_H,
                    "props": p_float,
                })
        tbh_cfg = short_spec.get("text_behind_head") if isinstance(short_spec.get("text_behind_head"), dict) else {}
        tbh_enabled = bool(tbh_cfg.get("enabled")) and bool(str(tbh_cfg.get("text") or "").strip())
        if tbh_enabled:
            still_jobs.append({
                "id": "tbh_hook",
                "template": "short_text_behind_head",
                "duration_sec": 2.5,
                "frame": 28,
                "transparent": True,
                "canvas_width": SHORT_W,
                "canvas_height": SHORT_H,
                "props": {
                    "text": str(tbh_cfg.get("text") or "").strip(),
                    "subtext": str(tbh_cfg.get("subtext") or "").strip(),
                    "accent": str(tbh_cfg.get("accent") or "white").strip().lower(),
                    "layoutV": 2,
                },
            })
        elif hook_banner_text:
            still_jobs.append({
                "id": "hook_banner",
                "template": "short_hook_banner",
                "duration_sec": 4.5,
                "frame": 30,
                "transparent": True,
                "canvas_width": SHORT_W,
                "canvas_height": TITLE_H if _short_look("short_hook_banner") else 360,
                "props": {**(short_spec["banner"] if isinstance(short_spec.get("banner"), dict) else {}), "headline": hook_banner_text, "ticker": ticker, "subtitle": "", "exitSec": 4.5,
                          "overCamera": own_layout != "presenter_cutout", "floorY": _title_floor(preview_places, head_full, own_layout != "presenter_cutout", own_layout)},
            })

    rendered_stills = render_short_remotion_stills(still_jobs, stills_dir) if still_jobs else {}

    # Pre-compute 1-frame full-bleed 9:16 RVM foreground matte for Frame 0 when Text Behind Head is active!
    tbh_cfg = short_spec.get("text_behind_head") if isinstance(short_spec.get("text_behind_head"), dict) else {}
    tbh_enabled = bool(tbh_cfg.get("enabled")) and bool(str(tbh_cfg.get("text") or "").strip())
    tbh_text_im = None
    tbh_fg_im = None
    if tbh_enabled and frames_rgb:
        if rendered_stills.get("tbh_hook") and Path(rendered_stills["tbh_hook"]).is_file():
            try:
                tbh_text_im = Image.open(rendered_stills["tbh_hook"]).convert("RGBA").resize((SHORT_W, SHORT_H), Image.Resampling.LANCZOS)
            except Exception:
                tbh_text_im = None
        if tbh_text_im is None:
            # Fast PIL fallback if Remotion still was skipped in offline mode
            tbh_text_im = _fallback_navy_card(SHORT_W, SHORT_H, title=str(tbh_cfg.get("text") or ""), ticker="", transparent=True)
        try:
            full_cam0 = np.array(_crop_cover_rgba(frames_rgb[0], SHORT_W, SHORT_H, cx_norm=cx_norm).convert("RGB"))
            tbh_fg_list = _matte_single_frames_rgba(
                [full_cam0],
                (0, 0, SHORT_W, SHORT_H),
                target_h=SHORT_H,
                matting_mode=str(short_spec.get("matting_mode") or "rvm"),
            )
            if tbh_fg_list:
                tbh_fg_im = tbh_fg_list[0].resize((SHORT_W, SHORT_H), Image.Resampling.LANCZOS)
        except Exception:
            tbh_fg_im = None

    # Load Subscribe badge once if needed
    badge_im = None
    try:
        bp = _render_channel_subscribe_badge_png(out_p / "subscribe_badge_preview.png")
        badge_im = Image.open(bp).convert("RGBA")
    except Exception:
        badge_im = None

    banner_im = None
    if rendered_stills.get("hook_banner") and Path(rendered_stills["hook_banner"]).is_file():
        try:
            banner_im = Image.open(rendered_stills["hook_banner"]).convert("RGBA")
        except Exception:
            banner_im = None

    def _load_still_or_fallback(key: str, w: int, h: int, transparent: bool = False) -> Any:
        fp = rendered_stills.get(key)
        if fp and Path(fp).is_file():
            try:
                return Image.open(fp).convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
            except Exception:
                pass
        return _fallback_navy_card(w, h, title=title, ticker=ticker, transparent=transparent)

    # Composite 3 frames per layout & save crisp 540x960 JPEGs
    previews_by_layout: Dict[str, List[Dict[str, Any]]] = {}
    for layout in target_layouts:
        default_sub = layout in ("presenter_cutout", "split_media_top")
        show_sub = bool(short_spec.get("show_subscribe_badge", default_sub))
        cap_y = int(short_spec.get("caption_y") or _default_caption_y_for_layout(layout))
        frames_out: List[Dict[str, Any]] = []

        for idx, m in enumerate(moment_specs):
            rgb = frames_rgb[idx]
            on_camera = str((moment_beats[idx] or {}).get("kind") or "").lower() == "camera"
            if on_camera and layout != "dual_host_stack":
                canvas = _crop_cover_rgba(rgb, SHORT_W, SHORT_H, cx_norm=cx_norm)
            elif layout == "presenter_cutout":
                canvas = _load_still_or_fallback(f"m{idx}_full", SHORT_W, SHORT_H, transparent=False)
                if str((moment_beats[idx] or {}).get("kind") or "motion").lower() not in ("video", "image"):
                    canvas = _still_on_backdrop(canvas, idx * 5.0)
                if idx < len(matted_busts):
                    bust = matted_busts[idx]
                    px = max(0, (SHORT_W - bust.width) // 2)
                    py = SHORT_H - bust.height
                    canvas.alpha_composite(bust, (px, py))
            elif layout == "split_media_top":
                canvas = Image.new("RGBA", (SHORT_W, SHORT_H), (8, 17, 34, 255))
                top_im = _load_still_or_fallback(f"m{idx}_sq", SHORT_W, 1080, transparent=False)
                bot_im = _crop_cover_rgba(rgb, SHORT_W, 840, cx_norm=cx_norm)
                canvas.alpha_composite(top_im, (0, 0))
                canvas.alpha_composite(bot_im, (0, 1080))
                cd = ImageDraw.Draw(canvas)
                cd.rectangle([0, 1078, SHORT_W, 1082], fill=(227, 173, 91, 255))
            elif layout == "dual_host_stack":
                canvas = Image.new("RGBA", (SHORT_W, SHORT_H), (8, 17, 34, 255))
                rgb = whole_frames[idx]
                sh_f, sw_f = rgb.shape[:2]
                half_w = sw_f // 2
                card_w, card_h = 1020, 720
                top_h = _crop_cover_rgba(rgb[:, :half_w], card_w, card_h, cx_norm=0.5)
                bot_h = _crop_cover_rgba(rgb[:, half_w:], card_w, card_h, cx_norm=0.5)
                canvas.alpha_composite(top_h, ((SHORT_W - card_w) // 2, 220))
                canvas.alpha_composite(bot_h, ((SHORT_W - card_w) // 2, 1010))
                cd = ImageDraw.Draw(canvas)
                cd.rectangle([(SHORT_W - card_w) // 2, 220, (SHORT_W + card_w) // 2, 220 + card_h], outline=(227, 173, 91, 200), width=4)
                cd.rectangle([(SHORT_W - card_w) // 2, 1010, (SHORT_W + card_w) // 2, 1010 + card_h], outline=(227, 173, 91, 140), width=3)
            elif layout == "floating_card":
                canvas = _crop_cover_rgba(rgb, SHORT_W, SHORT_H, cx_norm=cx_norm)
                fl_im = _load_still_or_fallback(f"m{idx}_float", SHORT_W, SHORT_H, transparent=True)
                canvas.alpha_composite(fl_im, (0, 0))
            else:  # full_bleed_cutaway
                # Show face-tracked full-bleed speaker on Hook & Closing, and full-bleed motion cutaway on Mid!
                if idx == 1 and moment_beats[idx] is not None:
                    canvas = _load_still_or_fallback(f"m{idx}_full", SHORT_W, SHORT_H, transparent=False)
                else:
                    canvas = _crop_cover_rgba(rgb, SHORT_W, SHORT_H, cx_norm=cx_norm)

            # Frame 0 Text Behind Head 3-layer depth override (Camera -> Auto-Aligned Giant Text -> RVM Keyed Presenter!)
            if idx == 0 and tbh_enabled and tbh_text_im is not None and layout != "dual_host_stack":
                canvas = _crop_cover_rgba(rgb, SHORT_W, SHORT_H, cx_norm=cx_norm)
                tbh_dy = 0
                if tbh_fg_im is not None:
                    head_y = _detect_head_top_y_from_alpha(np.array(tbh_fg_im.split()[3]))
                    tbh_dy = _compute_tbh_head_offset_y(head_y, np.array(tbh_text_im.split()[3]), SHORT_H, overlap_ratio=0.22)
                if tbh_dy != 0:
                    shifted_tbh = Image.new("RGBA", (SHORT_W, SHORT_H), (0, 0, 0, 0))
                    shifted_tbh.paste(tbh_text_im, (0, tbh_dy))
                    canvas.alpha_composite(shifted_tbh, (0, 0))
                else:
                    canvas.alpha_composite(tbh_text_im, (0, 0))
                if tbh_fg_im is not None:
                    canvas.alpha_composite(tbh_fg_im, (0, 0))
            # Hook Top Context Banner on Frame 0 (when Text Behind Head is not active)
            elif idx == 0 and banner_im is not None:
                canvas.alpha_composite(banner_im, (0, 0))

            # Subscribe badge over bottom-left OBS name-tag when enabled
            if show_sub and badge_im is not None:
                canvas.alpha_composite(badge_im, BADGE_XY)

            # Authentic sample kinetic caption at layout's exact safe-zone Y (respecting clean_bold vs gold_box vs off)
            if layout != "dual_host_stack":
                spots = caption_places(layout, cap_y, head_full, head_full, bust_h, half=half)
                filling = on_camera or layout == "floating_card" or (layout == "full_bleed_cutaway" and idx != 1)
                shown_y = spots["camera" if filling else "graphic"]
            else:
                shown_y = cap_y
            canvas = _draw_preview_caption_strip(canvas, moment_words[idx], shown_y, caption_style=caption_style)

            # Save crisp 540x960 preview JPEG
            fname = f"preview_{layout}_f{idx}.jpg"
            fpath = out_p / fname
            canvas.convert("RGB").resize((540, 960), Image.Resampling.LANCZOS).save(fpath, "JPEG", quality=88, optimize=True)
            frames_out.append({
                "idx": idx,
                "label": m["label"],
                "t_local": round(m["t_local"], 1),
                "filename": fname,
                "path": str(fpath),
            })

        previews_by_layout[layout] = frames_out

    manifest = {
        "ok": True,
        "generated_at": time.time(),
        "elapsed_sec": round(time.time() - t0, 2),
        "layouts": target_layouts,
        "moments": [{"idx": m["idx"], "label": m["label"], "t_local": round(m["t_local"], 1)} for m in moment_specs],
        "previews": previews_by_layout,
    }
    try:
        (out_p / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    except OSError:
        pass
    return manifest
