"""DeepFilterNet3 Local Studio Voice Polish Engine (Standalone Native Apple Silicon Binary).

Uses the official compiled Rust `deep-filter` binary (`Rikorose/DeepFilterNet` v0.5.6,
native `aarch64-apple-darwin`, 48 kHz DeepFilterNet3 weights baked in) with:
- ZERO Python dependency conflicts (does not touch torch/torchaudio/numpy)
- Delay compensation (`-D`) so cleaned voice stays 100% lip-synced with video
- Lossless video remux (`-c:v copy`) — zero video quality loss
- 100% non-destructive sidecar output (`<stem>_clean_voice.mp4` or `.wav`)
- Opt-in only (never double-processes solo videos headed to DaVinci Resolve Voice Isolation)
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import tempfile
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import numpy as np

from cc_config import APP_DIR
from cc_log import log

DF_VERSION = "0.5.6"
BIN_DIR = APP_DIR / "bin"
DF_BIN_PATH = BIN_DIR / "deep-filter"


def _download_url_for_arch() -> str:
    arch = platform.machine().lower()
    if arch in ("arm64", "aarch64"):
        asset = f"deep-filter-{DF_VERSION}-aarch64-apple-darwin"
    else:
        asset = f"deep-filter-{DF_VERSION}-x86_64-apple-darwin"
    return f"https://github.com/Rikorose/DeepFilterNet/releases/download/v{DF_VERSION}/{asset}"


def _find_binary() -> Optional[Path]:
    if DF_BIN_PATH.is_file() and DF_BIN_PATH.stat().st_size > 1_000_000:
        return DF_BIN_PATH
    which = shutil.which("deep-filter")
    if which:
        return Path(which)
    return None


def get_audio_clean_status() -> Dict[str, Any]:
    """Return DeepFilterNet3 native binary readiness."""
    bin_p = _find_binary()
    version = ""
    err = ""
    if bin_p is not None:
        try:
            res = subprocess.run([str(bin_p), "--version"], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                version = (res.stdout or res.stderr or "").strip()
        except Exception as e:
            err = str(e)
    return {
        "available": bin_p is not None and bool(version),
        "binary_path": str(bin_p or DF_BIN_PATH),
        "version": version,
        "engine": "deepfilternet3-native",
        "error": err,
    }


def _ensure_binary() -> Path:
    bin_p = _find_binary()
    if bin_p is not None:
        return bin_p
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DF_BIN_PATH.with_suffix(".tmp")
    url = _download_url_for_arch()
    log.info("DeepFilterNet: downloading standalone binary from %s...", url)
    urllib.request.urlretrieve(url, str(tmp))
    tmp.chmod(0o755)
    tmp.replace(DF_BIN_PATH)
    return DF_BIN_PATH


def _measure_wav_metrics(wav_path: Path) -> Dict[str, float]:
    """Measure noise floor (p10), speech level (p90), and effective SNR (dB) on a PCM16 WAV."""
    with wave.open(str(wav_path), "rb") as wf:
        n_ch = wf.getnchannels()
        sr = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_ch > 1:
        samples = samples.reshape(-1, n_ch).mean(axis=1)
    if len(samples) < max(1, sr // 10):
        return {"duration_sec": 0.0, "noise_floor_db": -90.0, "speech_level_db": -20.0, "snr_db": 0.0}

    # 20ms frame RMS in dBFS
    win = max(1, int(sr * 0.02))
    n_win = len(samples) // win
    frames = samples[: n_win * win].reshape(n_win, win)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    db = 20.0 * np.log10(np.maximum(rms, 1e-6))

    # Clamp extreme digital silence at -90 dBFS (16-bit PCM floor is -96 dB) without dropping cleaned pauses
    db_clamped = np.maximum(db, -90.0)
    noise_floor = float(np.percentile(db_clamped, 15))
    speech_lvl = float(np.percentile(db_clamped, 90))
    snr = max(0.0, speech_lvl - noise_floor)
    return {
        "duration_sec": round(len(samples) / float(sr), 2),
        "noise_floor_db": round(noise_floor, 1),
        "speech_level_db": round(speech_lvl, 1),
        "snr_db": round(snr, 1),
    }


def clean_wav_file(
    src_wav: str | Path,
    out_wav: str | Path,
    atten_lim_db: float = 35.0,
    post_filter: bool = True,
) -> Dict[str, Any]:
    """Denoise a WAV file using native DeepFilterNet3 (48 kHz, delay-compensated) and return SNR stats."""
    t0 = time.time()
    bin_p = _ensure_binary()
    src = Path(src_wav)
    out = Path(out_wav)
    if not src.is_file():
        raise FileNotFoundError(f"Audio file not found: {src}")
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cc_df_") as td:
        td_p = Path(td)
        in_48k = td_p / "input_48k.wav"
        df_out_dir = td_p / "df_out"
        df_out_dir.mkdir(parents=True, exist_ok=True)

        # Normalize to 48 kHz 16-bit PCM WAV (DeepFilterNet3 native sample rate)
        r_prep = subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
             "-i", str(src), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(in_48k)],
            capture_output=True, text=True, timeout=600,
        )
        if r_prep.returncode != 0 or not in_48k.is_file():
            raise RuntimeError(f"FFmpeg 48k WAV prep failed: {(r_prep.stderr or '')[:240]}")

        before_m = _measure_wav_metrics(in_48k)

        cmd = [
            str(bin_p),
            "-D",  # Compensate STFT + lookahead delay for exact lip-sync
            "-a", f"{float(atten_lim_db):.1f}",
            "-o", str(df_out_dir),
        ]
        if post_filter:
            cmd.append("--pf")
        cmd.append(str(in_48k))

        t_df0 = time.time()
        r_df = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        df_sec = time.time() - t_df0
        cleaned = df_out_dir / in_48k.name
        if r_df.returncode != 0 or not cleaned.is_file():
            raise RuntimeError(f"DeepFilterNet failed: {(r_df.stderr or r_df.stdout or '')[:280]}")

        after_m = _measure_wav_metrics(cleaned)
        shutil.copy2(cleaned, out)

    elapsed = time.time() - t0
    dur = max(0.01, before_m["duration_sec"])
    return {
        "ok": True,
        "engine": "deepfilternet3-native",
        "output_path": str(out),
        "atten_lim_db": float(atten_lim_db),
        "post_filter": bool(post_filter),
        "duration_sec": before_m["duration_sec"],
        "noise_floor_before_db": before_m["noise_floor_db"],
        "noise_floor_after_db": after_m["noise_floor_db"],
        "noise_reduction_db": round(before_m["noise_floor_db"] - after_m["noise_floor_db"], 1),
        "speech_level_before_db": before_m["speech_level_db"],
        "speech_level_after_db": after_m["speech_level_db"],
        "snr_before_db": before_m["snr_db"],
        "snr_after_db": after_m["snr_db"],
        "snr_gain_db": round(after_m["snr_db"] - before_m["snr_db"], 1),
        "df_elapsed_sec": round(df_sec, 3),
        "elapsed_sec": round(elapsed, 3),
        "realtime_factor": round(dur / max(0.05, df_sec), 1),
    }


def polish_video_audio(
    src_video: str | Path,
    out_video: str | Path,
    atten_lim_db: float = 35.0,
    post_filter: bool = True,
    max_duration_sec: Optional[float] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, Any]:
    """Polish a video's voice track with DeepFilterNet3 while losslessly copying video frames (-c:v copy)."""
    t0 = time.time()
    src = Path(src_video)
    out = Path(out_video)
    if not src.is_file():
        raise FileNotFoundError(f"Video file not found: {src}")
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cc_dfv_") as td:
        td_p = Path(td)
        raw_wav = td_p / "raw_48k.wav"
        clean_wav = td_p / "clean_48k.wav"

        if progress_cb:
            progress_cb(12.0, "Extracting 48 kHz voice track…")
        ext_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src)]
        if max_duration_sec:
            ext_cmd += ["-t", f"{float(max_duration_sec):.2f}"]
        ext_cmd += ["-vn", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(raw_wav)]
        r_ext = subprocess.run(ext_cmd, capture_output=True, text=True, timeout=600)
        if r_ext.returncode != 0 or not raw_wav.is_file():
            raise RuntimeError(f"Audio extraction failed: {(r_ext.stderr or '')[:240]}")

        if progress_cb:
            progress_cb(35.0, "Running DeepFilterNet3 studio voice denoise…")
        stats = clean_wav_file(raw_wav, clean_wav, atten_lim_db=atten_lim_db, post_filter=post_filter)

        if progress_cb:
            progress_cb(82.0, "Remuxing polished voice onto lossless video…")
        mux_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-i", str(clean_wav)]
        if max_duration_sec:
            mux_cmd += ["-t", f"{float(max_duration_sec):.2f}"]
        mux_cmd += [
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
            "-movflags", "+faststart",
            "-shortest",
            str(out),
        ]
        r_mux = subprocess.run(mux_cmd, capture_output=True, text=True, timeout=600)
        if r_mux.returncode != 0 or not out.is_file():
            raise RuntimeError(f"FFmpeg lossless video remux failed: {(r_mux.stderr or '')[:240]}")

    if progress_cb:
        progress_cb(100.0, "Studio voice polish ready!")

    total_sec = time.time() - t0
    stats.update({
        "output_path": str(out),
        "elapsed_sec": round(total_sec, 2),
        "file_size_mb": round(out.stat().st_size / (1024 * 1024), 2),
        "video_lossless_copy": True,
    })
    log.info(
        "DeepFilterNet3 polished %s in %.2fs (%.1fx RT) | noise floor %.1f -> %.1f dB | SNR +%.1f dB",
        src.name, total_sec, stats["realtime_factor"],
        stats["noise_floor_before_db"], stats["noise_floor_after_db"], stats["snr_gain_db"],
    )
    return stats
