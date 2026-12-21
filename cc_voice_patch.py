"""Chatterbox Local Voice Patcher (Isolated Sidecar Venv on Apple Silicon MPS).

Synthesizes short 2-6 second B-roll voice patches in Tevis's own voice (cloned
directly from the Rough Cut's studio recording or a saved voice reference) for
fixing a misspoken number, ticker, or quarter under a full-screen chart without
re-setting up the camera & mic.

Architecture guarantees:
- Runs inside `~/.clipcutter/chatterbox_venv` (100% isolated from main venv)
- Lazy subprocess execution: 0 MB idle RAM, 0s ClipCutter startup overhead
- Auto-selects the cleanest 10-second active-speech reference window from the Rough Cut WAV
- Loudness-matches the generated patch to the Rough Cut's exact speech dBFS and exports
  a broadcast 48 kHz 16-bit WAV ready to drop under B-roll in DaVinci Resolve
- 100% non-destructive & opt-in (never touches source video or timeline audio)
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

from cc_config import APP_DIR
from cc_log import log

SIDECAR_VENV = APP_DIR / "chatterbox_venv"
SIDECAR_PYTHON = SIDECAR_VENV / "bin" / "python"
VOICE_REFS_DIR = APP_DIR / "voice_refs"
DEFAULT_VOICE_REF = VOICE_REFS_DIR / "default_voice.wav"


def _worker_script_path() -> Path:
    here = Path(__file__).resolve().parent / "cc_chatterbox_worker.py"
    if here.is_file():
        return here
    alt = APP_DIR / "cc_chatterbox_worker.py"
    return alt if alt.is_file() else here


def get_voice_patch_status() -> Dict[str, Any]:
    """Return isolated Chatterbox sidecar readiness without loading heavy weights."""
    py_ok = SIDECAR_PYTHON.is_file()
    worker_ok = _worker_script_path().is_file()
    available = False
    device = "cpu"
    torch_ver = ""
    err = ""
    if py_ok:
        env = dict(os.environ)
        env.pop("__PYVENV_LAUNCHER__", None)
        try:
            res = subprocess.run(
                [
                    str(SIDECAR_PYTHON),
                    "-c",
                    "import torch, chatterbox; print(torch.__version__, 'mps' if torch.backends.mps.is_available() else 'cpu')",
                ],
                capture_output=True,
                text=True,
                timeout=12,
                env=env,
            )
            if res.returncode == 0:
                parts = (res.stdout or "").strip().split()
                torch_ver = parts[0] if parts else ""
                device = parts[1] if len(parts) > 1 else "cpu"
                available = worker_ok
            else:
                err = (res.stderr or res.stdout or "sidecar import failed").strip()[:200]
        except Exception as e:
            err = str(e)
    else:
        err = f"Sidecar venv not found at {SIDECAR_VENV}"

    return {
        "available": available,
        "engine": "chatterbox-tts-sidecar",
        "sidecar_python": str(SIDECAR_PYTHON),
        "worker_path": str(_worker_script_path()),
        "torch_version": torch_ver,
        "device": device,
        "has_default_ref": DEFAULT_VOICE_REF.is_file(),
        "error": err,
    }


def _read_wav_mono_f32(wav_path: Path) -> tuple[np.ndarray, int]:
    from scipy.io import wavfile  # type: ignore

    sr, data = wavfile.read(str(wav_path))
    if data.dtype == np.int16:
        arr = data.astype(np.float32) / 32768.0
    elif data.dtype == np.int32:
        arr = data.astype(np.float32) / 2147483648.0
    else:
        arr = data.astype(np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    return arr, int(sr)


def _measure_speech_dbfs(wav_path: Path) -> float:
    """Measure active voice level (90th-percentile 20ms frame RMS in dBFS)."""
    arr, sr = _read_wav_mono_f32(wav_path)
    if len(arr) < max(1, sr // 10):
        return -20.0
    win = max(1, int(sr * 0.02))
    n = len(arr) // win
    rms = np.sqrt(np.mean(arr[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)
    db = 20.0 * np.log10(np.maximum(rms, 1e-6))
    return float(np.percentile(db, 90))


def extract_clean_voice_ref(
    source_audio_or_video: str | Path,
    out_ref_wav: str | Path,
    ref_sec: float = 10.0,
) -> Dict[str, Any]:
    """Automatically locate and extract the cleanest active-speech 10s voice reference WAV."""
    src = Path(source_audio_or_video)
    out = Path(out_ref_wav)
    if not src.is_file():
        raise FileNotFoundError(f"Reference source not found: {src}")
    out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="cc_vref_") as td:
        full_wav = Path(td) / "full_24k.wav"
        r_ext = subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(src), "-vn", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(full_wav),
            ],
            capture_output=True, text=True,
        )
        if r_ext.returncode != 0 or not full_wav.is_file():
            raise RuntimeError(f"Could not extract reference audio: {(r_ext.stderr or '')[:220]}")

        arr, sr = _read_wav_mono_f32(full_wav)
        dur = len(arr) / float(sr)
        if dur <= ref_sec + 1.0:
            best_start = 0.0
            clip_dur = dur
        else:
            # Score 10s candidate windows across [8%..75%] for steady continuous speech (high active ratio, low clipping)
            hop_sec = 0.2
            hop = int(sr * hop_sec)
            n_hops = len(arr) // hop
            frames = arr[: n_hops * hop].reshape(n_hops, hop)
            f_rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
            f_db = 20.0 * np.log10(np.maximum(f_rms, 1e-6))
            speech_thresh = float(np.percentile(f_db, 85)) - 14.0

            win_hops = max(5, int(round(ref_sec / hop_sec)))
            i_min = int(n_hops * 0.08)
            i_max = max(i_min + 1, int(n_hops * 0.75) - win_hops)
            best_i = i_min
            best_score = -1e9
            for i in range(i_min, i_max, 5):
                seg_db = f_db[i : i + win_hops]
                active_ratio = float(np.mean(seg_db >= speech_thresh))
                consistency = -float(np.std(seg_db[seg_db >= speech_thresh])) if np.any(seg_db >= speech_thresh) else -20.0
                score = active_ratio * 10.0 + consistency * 0.15
                if score > best_score:
                    best_score = score
                    best_i = i
            best_start = best_i * hop_sec
            clip_dur = ref_sec

        s0 = int(round(best_start * sr))
        s1 = min(len(arr), int(round((best_start + clip_dur) * sr)))
        ref_arr = arr[s0:s1]
        pcm = np.clip(ref_arr * 32767.0, -32768, 32767).astype(np.int16)
        tmp_out = out.with_name(f".{out.stem}_{os.getpid()}_{time.time_ns()}.wav")
        try:
            with wave.open(str(tmp_out), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(pcm.tobytes())
            os.replace(tmp_out, out)
        finally:
            tmp_out.unlink(missing_ok=True)

        speech_db = _measure_speech_dbfs(out)
        return {
            "ref_path": str(out),
            "start_sec": round(best_start, 2),
            "duration_sec": round(len(ref_arr) / float(sr), 2),
            "target_speech_dbfs": round(speech_db, 1),
        }


def generate_voice_patch(
    text: str,
    out_wav: str | Path,
    ref_source: str | Path,
    exaggeration: float = 0.42,
    cfg_weight: float = 0.50,
    match_loudness: bool = True,
    timeout_sec: int = 240,
) -> Dict[str, Any]:
    """Synthesize a loudness-matched 48 kHz studio voice patch in the speaker's voice via Chatterbox sidecar."""
    clean_text = " ".join((text or "").strip().split())
    if not clean_text:
        raise ValueError("Please enter the corrected spoken line to generate.")
    if len(clean_text) > 500:
        raise ValueError("Keep B-roll voice patches concise (under 500 characters / ~25 seconds).")
    if not SIDECAR_PYTHON.is_file():
        raise RuntimeError(f"Chatterbox sidecar venv not installed at {SIDECAR_VENV}")

    t0 = time.time()
    out_p = Path(out_wav).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    ref_src_p = Path(ref_source).expanduser().resolve()
    if not ref_src_p.is_file():
        raise FileNotFoundError(f"Voice reference source not found: {ref_src_p}")

    with tempfile.TemporaryDirectory(prefix="cc_cbox_") as td:
        td_p = Path(td)
        ref_wav = td_p / "ref_10s.wav"
        raw_patch = td_p / "raw_patch_24k.wav"

        ref_info = extract_clean_voice_ref(ref_src_p, ref_wav, ref_sec=10.0)
        target_db = float(ref_info["target_speech_dbfs"])

        env = dict(os.environ)
        env.pop("__PYVENV_LAUNCHER__", None)
        cmd = [
            str(SIDECAR_PYTHON),
            str(_worker_script_path()),
            "--text", clean_text,
            "--ref-wav", str(ref_wav),
            "--out-wav", str(raw_patch),
            "--exaggeration", f"{max(0.15, min(0.85, float(exaggeration))):.2f}",
            "--cfg-weight", f"{max(0.20, min(0.80, float(cfg_weight))):.2f}",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec, env=env)
        if res.returncode != 0 or not raw_patch.is_file():
            err_tail = ((res.stderr or "") + "\n" + (res.stdout or "")).strip()[-360:]
            raise RuntimeError(f"Chatterbox synthesis failed: {err_tail}")

        worker_meta: Dict[str, Any] = {}
        for line in (res.stdout or "").splitlines():
            if line.startswith("CHATTERBOX_JSON:"):
                try:
                    worker_meta = json.loads(line.split("CHATTERBOX_JSON:", 1)[1])
                except Exception:
                    pass

        # Loudness-match generated patch to the Rough Cut's exact voice dBFS & export broadcast 48 kHz WAV
        patch_db_before = _measure_speech_dbfs(raw_patch)
        gain_db = 0.0
        if match_loudness:
            gain_db = max(-14.0, min(14.0, target_db - patch_db_before))

        af = f"volume={gain_db:+.2f}dB,alimiter=limit=0.89:attack=5:release=50"
        tmp_out_p = out_p.with_name(f".{out_p.stem}_{os.getpid()}_{time.time_ns()}.wav")
        try:
            r_conv = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(raw_patch),
                    "-af", af,
                    "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le",
                    str(tmp_out_p),
                ],
                capture_output=True, text=True, timeout=180,
            )
            if r_conv.returncode != 0 or not tmp_out_p.is_file():
                raise RuntimeError(f"FFmpeg 48k WAV loudness match failed: {(r_conv.stderr or '')[:220]}")
            os.replace(tmp_out_p, out_p)
        finally:
            tmp_out_p.unlink(missing_ok=True)

        patch_db_after = _measure_speech_dbfs(out_p)

    elapsed = time.time() - t0
    meta = {
        "ok": True,
        "engine": "chatterbox-tts",
        "device": worker_meta.get("device", "mps"),
        "text": clean_text,
        "output_path": str(out_p),
        "sample_rate": 48000,
        "duration_sec": worker_meta.get("duration_sec", 0.0),
        "ref_start_sec": ref_info["start_sec"],
        "target_speech_dbfs": round(target_db, 1),
        "patch_dbfs_before": round(patch_db_before, 1),
        "patch_dbfs_after": round(patch_db_after, 1),
        "gain_applied_db": round(gain_db, 1),
        "load_sec": worker_meta.get("load_sec", 0.0),
        "gen_sec": worker_meta.get("gen_sec", 0.0),
        "elapsed_sec": round(elapsed, 2),
        "file_size_kb": round(out_p.stat().st_size / 1024.0, 1),
    }
    log.info(
        "Chatterbox generated %.2fs voice patch in %.2fs on %s | loudness matched %.1f -> %.1f dBFS (target %.1f)",
        meta["duration_sec"], elapsed, meta["device"],
        meta["patch_dbfs_before"], meta["patch_dbfs_after"], meta["target_speech_dbfs"],
    )
    return meta
