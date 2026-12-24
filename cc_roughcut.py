"""Script-guided local rough-cut engine for ClipCutter (Phase 1).

100% local, $0 API cost pipeline:
  1. Probe video (convert to CFR only if VFR; never duplicate already-CFR files).
  2. Extract 16kHz mono WAV and split into silence-separated utterance chunks
     (prevents Whisper from swallowing/deduplicating repeated takes).
  3. Transcribe chunks locally via mlx-whisper (Apple Silicon GPU) with
     automatic fallback to faster-whisper (CPU int8).
  4. Align spoken units to the written script (PDF or text) and run 3-layer
     take selection:
       - Pre-roll / mic-check / aborted opening trim
       - Paragraph / multi-sentence pass retake detection (+ out-of-order
         re-recorded section detection)
       - Sentence retakes, ad-lib retakes, mid-word stumbles, and dead air
  5. Snap clip boundaries to exact audio energy onset/offset + configurable
     pre/post padding (default ~85ms/90ms) and export non-destructive
     DaVinci Resolve FCPXML v1.9 + synced post-cut SRT captions.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
import time
import urllib.parse
import wave
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable, Optional
from xml.etree import ElementTree as ET

import numpy as np

import cc_subscribe as subscribe
import cc_title_reel as title_reel
from cc_log import log

# ---------- Constants & Dictionaries ----------

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "at", "for",
    "with", "by", "is", "are", "was", "were", "be", "been", "that", "this",
    "it", "its", "i", "we", "you", "they", "he", "she", "so", "now", "well",
    "just", "actually", "really", "very", "about", "as", "if", "from", "into",
    "has", "have", "had", "not", "no", "also", "then", "than", "here", "there",
    "what", "when", "which", "who", "how", "why", "all", "can", "will", "would",
    "could", "should", "do", "does", "did", "my", "our", "your", "their", "them",
    "up", "out", "over", "more", "some", "these", "those", "like", "right",
    "back", "today", "going", "got", "get", "getting", "okay", "ok", "let", "lets",
}

# Generic structural list/discourse frame words that shouldn't count as shared topic identity on their own
_FRAME_WORDS = {
    "number", "point", "thing", "things", "part", "step", "reason", "reasons",
    "piece", "item", "component", "components", "factor", "factors", "way",
    "ways", "section", "question", "example", "aspect", "element", "side",
}

_ORDINAL_MAP = {
    "one": 1, "first": 1, "firstly": 1, "1": 1, "1st": 1,
    "two": 2, "second": 2, "secondly": 2, "2": 2, "2nd": 2,
    "three": 3, "third": 3, "thirdly": 3, "3": 3, "3rd": 3,
    "four": 4, "fourth": 4, "fourthly": 4, "4": 4, "4th": 4,
    "five": 5, "fifth": 5, "5": 5, "5th": 5,
    "six": 6, "sixth": 6, "6": 6,
    "seven": 7, "seventh": 7, "7": 7,
    "eight": 8, "eighth": 8, "8": 8,
    "nine": 9, "ninth": 9, "9": 9,
    "ten": 10, "tenth": 10, "10": 10,
}

_NUMBER_WORDS = {
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "twenty", "thirty", "forty", "fifty", "hundred", "thousand", "million", "billion",
    "first", "second", "third", "fourth", "fifth",
}

_CONTINUATION_OPENERS = (
    "and number two", "and number three", "and number four", "and number five",
    "number two", "number three", "number four", "number five",
    "and second", "and third", "and fourth", "and finally", "and lastly",
    "secondly", "thirdly", "fourthly", "finally", "lastly",
    "on the other hand", "in contrast", "conversely", "meanwhile",
    "however", "furthermore", "moreover", "in addition", "additionally",
    "which means", "which is why", "because of that", "as a result",
    "part two", "part three", "step two", "step three",
    "point two", "point three", "reason two", "reason three",
    "the second", "the third", "the fourth", "the next", "the other",
)

HALLUCINATIONS = {
    "thank you", "thanks", "thanks for watching", "thank you for watching",
    "you", "bye", "uh", "um", "hmm", "subtitles by", "amara org",
}

MLX_MODEL_REPOS = {
    "tiny": "mlx-community/whisper-tiny-mlx",
    "base": "mlx-community/whisper-base-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "turbo": "mlx-community/whisper-large-v3-turbo",
}

DEFAULT_SETTINGS = {
    "pre_pad_ms": 85,
    "post_pad_ms": 115,
    "min_silence_ms": 720,
    "reorder_to_script": False,
    "audio_sync_ms": 300,  # +9 frames @ 30fps (StreamYard default; 0 = no shift)
}


# ---------- 1. Video Probe & CFR Normalization ----------

def _parse_rate(rate_str: str) -> tuple[float, int, int]:
    try:
        num, den = map(int, rate_str.split("/"))
        if den > 0:
            return num / den, num, den
    except Exception:
        pass
    return 30.0, 30, 1


def probe_video(input_path: str) -> dict:
    """Probe video/audio metadata via ffprobe."""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", input_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {res.stderr[:240]}")

    data = json.loads(res.stdout)
    v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v_stream:
        raise RuntimeError("No video stream found in file.")

    r_fps, r_num, r_den = _parse_rate(v_stream.get("r_frame_rate", "30/1"))
    avg_fps, _, _ = _parse_rate(v_stream.get("avg_frame_rate", "30/1"))
    is_vfr = abs(r_fps - avg_fps) > 1.0

    # Canonical clean rational frame rate for FCPXML (strict 0.01 tolerance so 30.0 stays 30/1, not 29.97!)
    if abs(r_fps - 30000 / 1001) < 0.01:
        fps_num, fps_den = 30000, 1001
    elif abs(r_fps - 24000 / 1001) < 0.01:
        fps_num, fps_den = 24000, 1001
    elif abs(r_fps - 60000 / 1001) < 0.01:
        fps_num, fps_den = 60000, 1001
    else:
        fps_num, fps_den = max(1, int(round(r_fps))), 1

    return {
        "duration": float(data.get("format", {}).get("duration", 0.0)),
        "fps": fps_num / fps_den,
        "fps_num": fps_num,
        "fps_den": fps_den,
        "width": int(v_stream.get("width", 1920)),
        "height": int(v_stream.get("height", 1080)),
        "is_vfr": is_vfr,
        "has_audio": a_stream is not None,
        "audio_rate": int(a_stream.get("sample_rate", 48000)) if a_stream else 48000,
        "audio_channels": int(a_stream.get("channels", 2)) if a_stream else 2,
        "size_mb": round(os.path.getsize(input_path) / (1024 * 1024), 1),
    }


def ensure_cfr(
    input_path: str,
    info: dict,
    progress_cb: Optional[Callable[[float], None]] = None,
    target_fps: int = 30,
    audio_sync_ms: int = 0,
) -> tuple[str, dict]:
    """Return a CFR (and optionally A/V-synced) video path.

    - If already CFR and audio_sync_ms == 0: returns input_path directly (zero copy).
    - If already CFR and audio_sync_ms != 0: lossless video stream-copy (-c:v copy) with
      audio shifted by audio_sync_ms (e.g. +300ms = +9 frames for StreamYard) in ~5-10s.
    - If VFR: converts to CFR (and applies audio_sync_ms in the same pass if non-zero).
    """
    needs_vfr = bool(info.get("is_vfr"))
    needs_sync = bool(audio_sync_ms)

    if not needs_vfr and not needs_sync:
        if progress_cb:
            progress_cb(100.0)
        return input_path, info

    p = Path(input_path)
    if needs_vfr and needs_sync:
        out_path = str(p.with_name(f"{p.stem}_cfr_sync{audio_sync_ms:+d}ms{p.suffix}"))
    elif needs_vfr:
        out_path = str(p.with_name(f"{p.stem}_cfr{p.suffix}"))
    else:
        out_path = str(p.with_name(f"{p.stem}_synced{audio_sync_ms:+d}ms{p.suffix}"))

    if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
        if progress_cb:
            progress_cb(100.0)
        return out_path, probe_video(out_path)

    # The result is reused whenever it exists, so an interrupted run must not leave one behind.
    part_path = str(Path(out_path).with_name(f".{Path(out_path).stem}.{os.getpid()}-{threading.get_ident()}.part{p.suffix}"))
    duration_us = max(1.0, info["duration"] * 1_000_000)
    cmd = ["ffmpeg", "-y", "-i", input_path]

    if needs_vfr:
        cmd += ["-fps_mode", "cfr", "-r", str(target_fps), "-c:v", "libx264", "-preset", "fast", "-crf", "16"]
    else:
        cmd += ["-c:v", "copy"]

    if needs_sync:
        if audio_sync_ms > 0:
            # Delay audio right by +audio_sync_ms (e.g. +300ms = +9 frames @ 30fps)
            cmd += ["-af", f"adelay={int(audio_sync_ms)}:all=1", "-c:a", "aac", "-b:a", "192k"]
        else:
            trim_s = abs(audio_sync_ms) / 1000.0
            cmd += ["-af", f"atrim=start={trim_s:.4f},asetpts=PTS-STARTPTS", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-c:a", "copy"]

    cmd += ["-movflags", "+faststart", "-progress", "pipe:1", part_path]

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace", text=True)
    assert proc.stdout is not None
    # Drain diagnostics and progress together so FFmpeg can always advance.
    from collections import deque
    recent = deque(maxlen=48)
    for line in proc.stdout:
        recent.append(line[-512:])
        line = line.strip()
        if line.startswith("out_time_us=") and progress_cb:
            try:
                pct = min(99.0, float(line.split("=", 1)[1]) / duration_us * 100.0)
                progress_cb(pct)
            except ValueError:
                pass
    proc.stdout.close()
    proc.wait()
    if proc.returncode != 0:
        err = "".join(recent)
        if os.path.exists(part_path):
            os.remove(part_path)
        raise RuntimeError(f"Media prep (CFR/sync) failed: {err[-300:]}")
    os.replace(part_path, out_path)

    if progress_cb:
        progress_cb(100.0)
    return out_path, probe_video(out_path)


# ---------- 2. Audio Extraction & Silence-Split Chunking ----------

def extract_audio_16k(video_path: str, wav_path: str) -> str:
    """Extract 16kHz mono 16-bit PCM WAV for energy analysis + Whisper."""
    Path(wav_path).parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", video_path,
        "-vn", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16",
        wav_path,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Audio extraction failed: {res.stderr[:300]}")
    return wav_path


def load_audio_and_energy(wav_path: str) -> dict:
    """Load 16kHz mono WAV and compute 10ms RMS dB envelope + adaptive thresholds."""
    with wave.open(wav_path, "rb") as w:
        sr = w.getframerate()
        if sr != 16000:
            raise RuntimeError(f"Expected 16kHz WAV, got {sr}Hz")
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

    dur = len(raw) / sr
    hop = 160  # 10ms
    n_frames = len(raw) // hop
    if n_frames <= 0:
        raise RuntimeError("Audio track is empty or too short to analyze (no audible frames found).")
    frames = raw[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-12)
    db = 20.0 * np.log10(rms)

    noise_floor = float(np.percentile(db, 10))
    speech_lvl = float(np.percentile(db, 85))
    # Clamp so digital-zero noise gates (-83dB) never drag threshold too low
    thresh_db = max(speech_lvl - 20.0, min(-34.0, noise_floor + 8.0))

    return {
        "sr": sr,
        "raw": raw,
        "duration": dur,
        "db": db,
        "n_frames": n_frames,
        "noise_floor_db": round(noise_floor, 1),
        "speech_level_db": round(speech_lvl, 1),
        "thresh_db": round(thresh_db, 1),
    }


def segment_utterances(audio_info: dict, min_gap_s: float = 0.30, max_chunk_s: float = 24.0) -> list[dict]:
    """Split audio into utterance chunks separated by >= min_gap_s pauses.

    Transcribing each utterance chunk independently guarantees Whisper never
    silently swallows/deduplicates a repeated take across a pause.
    """
    db = audio_info["db"]
    n_frames = audio_info["n_frames"]
    dur = audio_info["duration"]
    thresh_db = audio_info["thresh_db"]
    speech_lvl = audio_info["speech_level_db"]

    active = db > thresh_db
    runs = []
    in_run = False
    s_idx = 0
    for i, a in enumerate(active):
        if a and not in_run:
            in_run = True
            s_idx = i
        elif not a and in_run:
            in_run = False
            runs.append([s_idx, i])
    if in_run:
        runs.append([s_idx, n_frames])

    min_gap_frames = int(round(min_gap_s * 100))
    merged = []
    for r in runs:
        if merged and (r[0] - merged[-1][1]) < min_gap_frames:
            merged[-1][1] = r[1]
        else:
            merged.append(r)

    # Drop tiny noise clicks/blips
    clean = []
    for s_i, e_i in merged:
        peak = float(np.max(db[s_i:e_i]))
        if (e_i - s_i) < 12 and peak < speech_lvl - 8.0:
            continue
        if (e_i - s_i) < 6:
            continue
        clean.append([s_i, e_i])

    # Split very long fluent runs (> max_chunk_s) at quietest 100ms dip
    max_frames = int(round(max_chunk_s * 100))
    final_runs = []
    for s_i, e_i in clean:
        cur_s = s_i
        while (e_i - cur_s) > max_frames:
            lo = cur_s + 1000
            hi = min(e_i - 300, cur_s + max_frames - 200)
            if hi <= lo:
                break
            sub = db[lo:hi]
            win = np.convolve(sub, np.ones(10) / 10.0, mode="valid")
            split_at = lo + int(np.argmin(win)) + 5
            final_runs.append([cur_s, split_at])
            cur_s = split_at
        final_runs.append([cur_s, e_i])

    chunks = []
    for idx, (s_i, e_i) in enumerate(final_runs):
        speech_s = s_i / 100.0
        speech_e = e_i / 100.0
        prev_e = (final_runs[idx - 1][1] / 100.0) if idx > 0 else 0.0
        next_s = (final_runs[idx + 1][0] / 100.0) if idx + 1 < len(final_runs) else dur
        pad_s = max(0.0, speech_s - min(0.12, 0.45 * (speech_s - prev_e)))
        pad_e = min(dur, speech_e + min(0.12, 0.45 * (next_s - speech_e)))
        chunks.append({
            "id": idx,
            "speech_start": round(speech_s, 3),
            "speech_end": round(speech_e, 3),
            "audio_start": round(pad_s, 3),
            "audio_end": round(pad_e, 3),
            "gap_before": round(speech_s - prev_e, 3) if idx > 0 else round(speech_s, 3),
            "gap_after": round(next_s - speech_e, 3) if idx + 1 < len(final_runs) else round(dur - speech_e, 3),
        })
    return chunks


def extract_prompt_vocab(script_text: str, max_terms: int = 15) -> str:
    """Pull distinctive proper nouns / tickers from the script as a natural-prose Whisper initial_prompt.

    IMPORTANT: Never pass a bare comma-separated Title-Case list ("Nebius, December, November, ..."),
    because mlx-whisper mimics the prompt style by inserting commas between every word and entering
    month-repetition hallucination loops. Wrapping true proper nouns in a normal sentence prevents that.
    """
    if not script_text or not script_text.strip():
        return ""
    skip_words = {
        "the", "and", "but", "now", "this", "that", "here", "there", "today", "back",
        "what", "when", "with", "from", "for", "also", "even", "just", "more", "some",
        "these", "those", "recording", "script", "approved", "intro", "body", "outro",
        "section", "slide", "chart", "note", "final", "phase", "video", "youtube",
        "january", "february", "march", "april", "may", "june", "july", "august",
        "september", "october", "november", "december",
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    }
    terms: list[str] = []
    seen: set[str] = set()
    # Prefer ALL-CAPS tickers/acronyms (NBIS, CRWV, NVDA, AI) or mid-sentence Proper Nouns
    for m in re.finditer(r"(?<=[a-z0-9,;:\s])\b([A-Z]{2,6}|[A-Z][a-z]+(?:[A-Z][a-zA-Z]*|[a-z]{2,}))\b", script_text):
        tok = m.group(1)
        low = tok.lower()
        if low in STOPWORDS or low in seen or low in skip_words or len(tok) < 3:
            continue
        seen.add(low)
        terms.append(tok)
        if len(terms) >= max_terms:
            break
    if not terms:
        return ""
    if len(terms) == 1:
        return f"In this video we discuss {terms[0]}."
    return f"In this video we discuss {', '.join(terms[:-1])}, and {terms[-1]}."


# ---------- 3. Chunked Transcription (mlx-whisper GPU -> faster-whisper fallback) ----------

from cc_gpu_mem import MLX_WHISPER_LOCK as _TRANSCRIBE_LOCK


def transcribe_chunks(
    audio_info: dict,
    chunks: list[dict],
    model_size: str = "small",
    initial_prompt: str = "",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> tuple[list[dict], str]:
    """Transcribe each utterance chunk independently.

    Uses mlx-whisper (Apple Silicon GPU) when available; falls back to faster-whisper.
    Serialized via `_TRANSCRIBE_LOCK` because mlx-whisper's Numba DTW `workqueue` layer
    aborts the process (`SIGABRT`) if entered concurrently from multiple Python threads.
    Returns (chunks_with_words, backend_used).
    """
    if _TRANSCRIBE_LOCK.locked() and progress_cb:
        progress_cb(1.0, "Queued behind active Whisper GPU transcription…")
    try:
        import cc_glossary as glossary

        # Only use caller's explicit script prompt; never inject a 42-ticker list into every short audio chunk
        eff_prompt = (initial_prompt or "").strip()
    except Exception:
        glossary = None
        eff_prompt = (initial_prompt or "").strip()
    with _TRANSCRIBE_LOCK:
        out_chunks, backend = _transcribe_chunks_locked(
            audio_info,
            chunks,
            model_size=model_size,
            initial_prompt=eff_prompt,
            progress_cb=progress_cb,
        )
    if glossary is not None:
        total_fixes = 0
        for c in out_chunks:
            if c.get("words"):
                fixed_w, nf = glossary.apply_glossary_to_words(c["words"])
                if nf:
                    c["words"] = fixed_w
                    c["text"] = " ".join(str(w.get("word") or "").strip() for w in fixed_w if str(w.get("word") or "").strip())
                    total_fixes += nf
            elif c.get("text"):
                c["text"] = glossary.apply_glossary_to_text(c["text"])
        if total_fixes:
            log.info("Finance glossary auto-corrected %d term(s) in Rough Cut transcript", total_fixes)
    return out_chunks, backend


def _transcribe_chunks_locked(
    audio_info: dict,
    chunks: list[dict],
    model_size: str = "small",
    initial_prompt: str = "",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> tuple[list[dict], str]:
    raw = audio_info["raw"]
    sr = audio_info["sr"]
    total = max(1, len(chunks))

    # Try mlx-whisper first (5-10x faster on Apple Silicon GPU)
    mlx_whisper = None
    try:
        import mlx_whisper as _mlx  # type: ignore
        mlx_whisper = _mlx
    except Exception:
        mlx_whisper = None

    if mlx_whisper is not None:
        import cc_gpu_mem as gpu_mem

        repo = MLX_MODEL_REPOS.get(model_size, MLX_MODEL_REPOS["small"])
        if progress_cb:
            progress_cb(2.0, f"Loading mlx-whisper ({model_size}) on GPU…")
        try:
            gpu_mem.configure_mlx_limits(cache_limit_mb=256)
            for idx, c in enumerate(chunks):
                a0 = int(c["audio_start"] * sr)
                a1 = int(c["audio_end"] * sr)
                seg_audio = raw[a0:a1]
                res = mlx_whisper.transcribe(
                    seg_audio,
                    path_or_hf_repo=repo,
                    language="en",
                    word_timestamps=True,
                    condition_on_previous_text=False,
                    initial_prompt=initial_prompt or None,
                    verbose=False,
                )
                c_words = []
                texts = []
                for seg in res.get("segments", []):
                    t = (seg.get("text") or "").strip()
                    if t:
                        texts.append(t)
                    for w in seg.get("words") or []:
                        ws = float(w.get("start", 0.0))
                        we = float(w.get("end", ws))
                        c_words.append({
                            "word": w.get("word", ""),
                            "start": round(c["audio_start"] + ws, 3),
                            "end": round(c["audio_start"] + we, 3),
                            "prob": round(float(w.get("probability", 1.0)), 3),
                            "chunk_id": c["id"],
                        })
                c["text"] = " ".join(texts).strip()
                c["words"] = c_words
                if idx % 10 == 9:
                    gpu_mem.clear_mlx_cache()
                if progress_cb and (idx % 3 == 0 or idx == total - 1):
                    pct = 5.0 + 95.0 * (idx + 1) / total
                    progress_cb(pct, f"Transcribing chunk {idx + 1}/{total} (GPU)…")
            return chunks, f"mlx-whisper ({model_size})"
        except Exception as e:
            # Fall back cleanly to faster-whisper if mlx fails (e.g. offline first run)
            if progress_cb:
                progress_cb(5.0, f"mlx-whisper unavailable ({str(e)[:60]}), using faster-whisper…")
        finally:
            gpu_mem.release_mlx_whisper()

    # Fallback: faster-whisper (CPU int8)
    from faster_whisper import WhisperModel  # type: ignore

    if progress_cb:
        progress_cb(5.0, f"Loading faster-whisper ({model_size})…")
    try:
        model = WhisperModel(model_size, device="cpu", compute_type="int8", local_files_only=True)
    except Exception:
        model = WhisperModel(model_size, device="cpu", compute_type="int8")

    hotwords = ""
    try:
        import cc_glossary as _gl
        hotwords = _gl.build_whisper_hotwords()
    except Exception:
        hotwords = ""

    for idx, c in enumerate(chunks):
        a0 = int(c["audio_start"] * sr)
        a1 = int(c["audio_end"] * sr)
        seg_audio = raw[a0:a1]
        try:
            segs, _ = model.transcribe(
                seg_audio,
                language="en",
                word_timestamps=True,
                vad_filter=False,
                condition_on_previous_text=False,
                initial_prompt=initial_prompt or None,
                hotwords=hotwords or None,
                beam_size=1,
            )
        except TypeError:
            segs, _ = model.transcribe(
                seg_audio,
                language="en",
                word_timestamps=True,
                vad_filter=False,
                condition_on_previous_text=False,
                initial_prompt=initial_prompt or None,
                beam_size=1,
            )
        c_words = []
        texts = []
        for seg in segs:
            t = seg.text.strip()
            if t:
                texts.append(t)
            if seg.words:
                for w in seg.words:
                    c_words.append({
                        "word": w.word,
                        "start": round(c["audio_start"] + float(w.start), 3),
                        "end": round(c["audio_start"] + float(w.end), 3),
                        "prob": round(float(w.probability), 3),
                        "chunk_id": c["id"],
                    })
        c["text"] = " ".join(texts).strip()
        c["words"] = c_words
        if progress_cb and (idx % 2 == 0 or idx == total - 1):
            pct = 5.0 + 95.0 * (idx + 1) / total
            progress_cb(pct, f"Transcribing chunk {idx + 1}/{total} (CPU)…")

    return chunks, f"faster-whisper ({model_size})"


# ---------- 4. Script Parsing & Normalization ----------

def extract_script_from_file(script_path: str) -> str:
    """Read a script from .pdf (via pdftotext), .txt, or .md."""
    p = Path(script_path)
    if not p.exists():
        raise FileNotFoundError(f"Script file not found: {script_path}")
    ext = p.suffix.lower()
    if ext == ".pdf":
        for bin_name in ("/opt/homebrew/bin/pdftotext", "/usr/local/bin/pdftotext", "pdftotext"):
            try:
                res = subprocess.run([bin_name, str(p), "-"], capture_output=True, text=True)
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout
            except FileNotFoundError:
                continue
        # Fallback: pypdf if installed
        try:
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(str(p))
            return "\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as e:
            raise RuntimeError(f"Cannot extract PDF text (install poppler/pdftotext): {e}")
    return p.read_text(encoding="utf-8", errors="replace")


def normalize_text(text: str) -> list[str]:
    """Normalize text for finance/markets speech-to-script matching."""
    t = text.lower()
    t = re.sub(r"\$(\d+(?:\.\d+)?)\s*b\b", r"\1 billion", t)
    t = re.sub(r"\$(\d+(?:\.\d+)?)\s*m\b", r"\1 million", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*b\b", r"\1 billion", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*m\b", r"\1 million", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*gw\b", r"\1 gigawatt", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*mw\b", r"\1 megawatt", t)
    t = re.sub(r"(\d+)%", r"\1 percent", t)
    # Common finance ASR phonetic variants
    for src, dst in (
        ("nevious", "nebius"), ("nevis", "nebius"), ("nebia", "nebius"),
        ("nabias", "nebius"), ("nambi", "nebius"), ("metta", "meta"),
        ("sofi's", "sofi"), ("iron", "iren"), ("i ran", "iren"),
        ("city", "citi"), ("aorq", "arr"), ("ar", "arr"),
    ):
        t = re.sub(rf"\b{re.escape(src)}\b", dst, t)
    t = t.replace("'", "").replace("\u2019", "")
    return re.findall(r"[a-z0-9]+", t)


def _semantic_tokens(tokens: list[str]) -> list[str]:
    """Content words excluding generic list/discourse frame words ('number', 'point', 'thing', etc.)."""
    return [t for t in tokens if t not in STOPWORDS and t not in _FRAME_WORDS and len(t) >= 2]


def _semantic_overlap_stats(toks_a: list[str], toks_b: list[str]) -> tuple[int, float, float]:
    """Return (fuzzy_shared_semantic_count, jaccard, min_side_coverage) between two token lists."""
    sa = set(_semantic_tokens(toks_a))
    sb = set(_semantic_tokens(toks_b))
    if not sa or not sb:
        return 0, 0.0, 0.0
    shared = sum(1 for a in sa if any(_tok_sim(a, b) >= 0.78 for b in sb))
    union = max(1, len(sa) + len(sb) - shared)
    min_sz = max(1, min(len(sa), len(sb)))
    return shared, shared / union, shared / min_sz


def _is_sequential_continuation(u_txt: str, v_txt: str, gap_sec: float = 1.0) -> bool:
    """True when v is clearly the next part of a multi-part statement/list rather than a retake of u.

    Protects pairs like:
      - "Number one is the earnings that company generates." -> "And number two is the multiple..."
      - "First, revenue grew 30%." -> "Second, operating margins doubled."
      - "Not in the next 5 years." -> "Probably not in the next 10 years."
      - Clean punctuated sentence flowing straight (<0.65s) into "And/But/Which..." with novel content.
    """
    su = (u_txt or "").strip()
    sv = (v_txt or "").strip()
    if not su or not sv:
        return False
    # Never protect clearly aborted / mid-word cutoffs
    if su.endswith(("-", "–", "—", "...", "…")):
        return False
    ut = normalize_text(su)
    vt = normalize_text(sv)
    if len(ut) < 4 or len(vt) < 4:
        return False

    _, sem_jacc, sem_cov = _semantic_overlap_stats(ut, vt)
    # If the two deliveries share >=50% semantic Jaccard (or >=65% of the shorter one's semantic words),
    # they're saying the same thing -> allow retake detection!
    if sem_jacc >= 0.50 or sem_cov >= 0.68:
        return False

    # 1. Explicit ordinal progression in opening 5 tokens ("number one" -> "and number two", "first" -> "second")
    ord_u = next((_ORDINAL_MAP[t] for t in ut[:5] if t in _ORDINAL_MAP), None)
    ord_v = next((_ORDINAL_MAP[t] for t in vt[:5] if t in _ORDINAL_MAP), None)
    if ord_u is not None and ord_v is not None and ord_v > ord_u and (ord_v - ord_u) <= 2:
        return True

    ul = " ".join(ut)
    vl = " ".join(vt)

    # 2. Classic paired rhetorical frames
    if ("on one hand" in ul and "on the other hand" in vl) or ("not only" in ul and "but also" in vl):
        return True

    clean_u_end = su.endswith((".", "?", "!"))

    # 3. Forward-continuation opener on Take 2 right after a clean complete Take 1
    if clean_u_end and sem_jacc < 0.42:
        if any(vl == op or vl.startswith(op + " ") for op in _CONTINUATION_OPENERS):
            return True

    # 4. Distinct numerical/year progression across two clean sentences ("5 years" -> "10 years", "2025" -> "2026")
    #    Only fires when both have pure digits/years or matching quantitative units (never blocks "35%" vs "a third"!)
    if clean_u_end and sem_jacc < 0.48:
        dig_u = [t for t in ut if t.isdigit() or re.match(r"^\d+(\.\d+)?%?$", t)]
        dig_v = [t for t in vt if t.isdigit() or re.match(r"^\d+(\.\d+)?%?$", t)]
        if dig_u and dig_v and set(dig_u) != set(dig_v):
            return True

    # 5. Seamless flowing speech (<0.65s gap) from a complete sentence into a coordinating continuation with novel content
    if clean_u_end and len(ut) >= 5 and gap_sec < 0.65 and sem_jacc < 0.30:
        if vt[0] in ("and", "but", "so", "which", "because", "while", "whereas", "then", "plus"):
            return True

    return False


def _same_script_clause_progression(u_toks: list[str], v_toks: list[str], s_toks: list[str]) -> bool:
    """True if u cleanly covers an earlier clause of s_toks and v covers a later clause (not a restart)."""
    sm1 = SequenceMatcher(None, u_toks, s_toks, autojunk=False).get_matching_blocks()
    sm2 = SequenceMatcher(None, v_toks, s_toks, autojunk=False).get_matching_blocks()
    p1 = [bl.b + k for bl in sm1 for k in range(bl.size) if s_toks[bl.b + k] not in STOPWORDS and s_toks[bl.b + k] not in _FRAME_WORDS]
    p2 = [bl.b + k for bl in sm2 for k in range(bl.size) if s_toks[bl.b + k] not in STOPWORDS and s_toks[bl.b + k] not in _FRAME_WORDS]
    if not p1 or not p2:
        return False
    # Compare unique token positions (ignoring a repeated topic noun like "earnings" appearing in both clauses)
    u_sem = set(_semantic_tokens(u_toks))
    v_sem = set(_semantic_tokens(v_toks))
    p1_uniq = [idx for idx in p1 if s_toks[idx] in (u_sem - v_sem)] or p1
    p2_uniq = [idx for idx in p2 if s_toks[idx] in (v_sem - u_sem)] or p2
    med1 = sorted(p1_uniq)[len(p1_uniq) // 2]
    med2 = sorted(p2_uniq)[len(p2_uniq) // 2]
    _, sem_jacc, _ = _semantic_overlap_stats(u_toks, v_toks)
    return (med2 >= med1 + 3) and (max(p1_uniq) <= min(p2_uniq) + 1) and sem_jacc < 0.35


def _tok_sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if len(a) >= 4 and len(b) >= 4:
        if a.startswith(b[:4]) or b.startswith(a[:4]):
            return max(0.75, SequenceMatcher(None, a, b).ratio())
        return SequenceMatcher(None, a, b).ratio()
    return 0.0


def parse_script(raw_script: str) -> tuple[list[str], list[dict]]:
    """Strip PDF headers/footers/page numbers and split script into sentences."""
    if not raw_script or not raw_script.strip():
        return [], []

    lines = []
    for line in raw_script.splitlines():
        s = line.replace("\x0c", "").strip()
        if not s:
            lines.append("")
            continue
        if re.match(r"^\d+$", s):
            continue
        if any(marker in s for marker in ("Recording script", "Approved v", "APPROVED v", "Research cutoff:")):
            continue
        lines.append(s)

    text = "\n".join(lines)
    paras = [re.sub(r"\s+", " ", p.strip()) for p in re.split(r"\n\s*\n", text) if p.strip()]
    sents_out = []
    full_tokens = []

    for p_idx, p in enumerate(paras):
        # Skip non-spoken section headers (e.g. "THE Q3 NUMBERS - REVENUE..." or "Nebius — NBIS")
        if p.isupper() and len(p.split()) <= 16:
            continue
        if " \u2014 " in p and len(p.split()) <= 5:
            continue
        for s in re.split(r"(?<=[.!?])\s+", p):
            toks = normalize_text(s)
            if not toks:
                continue
            ts = len(full_tokens)
            full_tokens.extend(toks)
            sents_out.append({
                "sid": len(sents_out),
                "para_idx": p_idx,
                "text": s,
                "tok_start": ts,
                "tok_end": len(full_tokens),
                "tokens": toks,
                "content": [x for x in toks if x not in STOPWORDS],
            })
    return full_tokens, sents_out


# ---------- 5. Script-Guided 3-Layer Take Selection ----------

def _build_units(chunks: list[dict], db: np.ndarray, speech_lvl: float) -> list[dict]:
    """Split utterance chunks into atomic sentence/clause units and split tail/intra restarts."""
    n_frames = len(db)
    units = []
    for ck in chunks:
        words = ck.get("words") or []
        if not words:
            continue
        splits = [0]
        for i in range(len(words) - 1):
            w_txt = words[i]["word"].strip()
            gap = words[i + 1]["start"] - words[i]["end"]
            if (w_txt.endswith((".", "?", "!")) and not re.match(r"^\$?\d+\.$", w_txt)) or w_txt.endswith("-"):
                splits.append(i + 1)
            elif gap >= 0.35:
                splits.append(i + 1)
        splits.append(len(words))
        splits = sorted(set(splits))

        for a, b in zip(splits, splits[1:]):
            if b <= a:
                continue
            u_words = words[a:b]
            txt = " ".join(w["word"].strip() for w in u_words).strip()
            toks = normalize_text(txt)
            if not toks:
                continue
            i0 = max(0, int(u_words[0]["start"] * 100))
            i1 = min(n_frames, int(u_words[-1]["end"] * 100) + 1)
            peak_db = float(np.max(db[i0:i1])) if i1 > i0 else -99.0
            norm_str = " ".join(toks)
            is_halluc = (
                norm_str in HALLUCINATIONS
                and (u_words[-1]["end"] - u_words[0]["start"]) < 1.2
                and (peak_db < speech_lvl - 6.0 or len(words) <= 3)
            )
            units.append({
                "uid": len(units),
                "chunk_id": ck["id"],
                "start": round(float(u_words[0]["start"]), 3),
                "end": round(float(u_words[-1]["end"]), 3),
                "text": txt,
                "tokens": toks,
                "content": [x for x in toks if x not in STOPWORDS],
                "words": u_words,
                "cutoff": (txt.endswith("-") or txt.endswith(" -")) and not re.search(r"[a-z]{3,}-$", txt.lower()),
                "halluc": is_halluc,
            })

    # Split cross-unit tail restarts & intra-unit false starts (exact, fuzzy 2-word + micro-pause, or restart cues)
    _IDIOM_BRIDGE = {"over", "by", "after", "and", "or", "to", "for", "versus", "vs", "than", "of"}
    _RESTART_CUES = {"wait", "sorry", "scratch", "redo"}

    def _find_intra_split(ws_in: list[dict], flat_in: list[tuple[int, str]]) -> int | None:
        if len(flat_in) < 5:
            return None
        # 1. Exact or fuzzy 3-token repeat inside the same Whisper unit
        for k in range(len(flat_in) - 3):
            for j in range(k + 2, min(len(flat_in) - 2, k + 18)):
                if (
                    _tok_sim(flat_in[k][1], flat_in[j][1]) >= 0.85
                    and _tok_sim(flat_in[k + 1][1], flat_in[j + 1][1]) >= 0.85
                    and _tok_sim(flat_in[k + 2][1], flat_in[j + 2][1]) >= 0.85
                ):
                    wi = flat_in[j][0]
                    if wi > 0 and not ws_in[wi - 1]["word"].strip().endswith(","):
                        return wi

        # 2. 2-token repeat (with >=1 content word) accompanied by a micro-pause (>=0.12s), dash, or restart cue
        for k in range(len(flat_in) - 2):
            for j in range(k + 2, min(len(flat_in) - 1, k + 14)):
                if (
                    _tok_sim(flat_in[k][1], flat_in[j][1]) >= 0.85
                    and _tok_sim(flat_in[k + 1][1], flat_in[j + 1][1]) >= 0.85
                ):
                    # Guard against idioms ("year over year", "more and more", "quarter to quarter")
                    if j == k + 2 and flat_in[k + 1][1] in _IDIOM_BRIDGE:
                        continue
                    has_content = (
                        (flat_in[k][1] not in STOPWORDS and len(flat_in[k][1]) >= 3)
                        or (flat_in[k + 1][1] not in STOPWORDS and len(flat_in[k + 1][1]) >= 3)
                    )
                    if not has_content:
                        continue
                    wi = flat_in[j][0]
                    if wi < 2 or wi >= len(ws_in):
                        continue
                    prev_w = ws_in[wi - 1]
                    prev_txt = prev_w["word"].strip()
                    if prev_txt.endswith(","):
                        continue
                    micro_gap = float(ws_in[wi]["start"]) - float(prev_w["end"])
                    has_dash = prev_txt.endswith(("-", "–", "—", "...", "…"))
                    between_toks = {t for _, t in flat_in[k + 1:j]}
                    has_cue = bool(between_toks & _RESTART_CUES)
                    if micro_gap >= 0.12 or has_dash or has_cue:
                        return wi

        # 3. Explicit mid-unit self-correction ("... wait, ..." / "... sorry, ..." + micro-pause >=0.15s)
        for idx_f in range(2, len(flat_in) - 2):
            wi, tk = flat_in[idx_f]
            if tk in _RESTART_CUES and 2 <= wi < len(ws_in) - 2:
                gap_before = float(ws_in[wi]["start"]) - float(ws_in[wi - 1]["end"])
                gap_after = float(ws_in[wi + 1]["start"]) - float(ws_in[wi]["end"])
                if gap_before >= 0.14 or gap_after >= 0.14:
                    return wi + 1
        return None

    def _make_sub_unit(chunk_id: int, part_ws: list[dict], uid_val: int) -> dict | None:
        txt = " ".join(w["word"].strip() for w in part_ws).strip()
        toks = normalize_text(txt)
        if not toks:
            return None
        return {
            "uid": uid_val,
            "chunk_id": chunk_id,
            "start": round(float(part_ws[0]["start"]), 3),
            "end": round(float(part_ws[-1]["end"]), 3),
            "text": txt,
            "tokens": toks,
            "content": [x for x in toks if x not in STOPWORDS],
            "words": part_ws,
            "cutoff": (txt.endswith("-") or txt.endswith(" -")) and not re.search(r"[a-z]{3,}-$", txt.lower()),
            "halluc": False,
        }

    refined = []
    for idx, u in enumerate(units):
        ws = u["words"]
        toks_per_w = [normalize_text(w["word"]) for w in ws]
        flat = [(wi, tk) for wi, tks in enumerate(toks_per_w) for tk in tks]
        split_w_idx = None

        if idx + 1 < len(units) and (units[idx + 1]["start"] - u["end"]) <= 5.0 and len(ws) >= 6:
            nxt_toks = units[idx + 1]["tokens"]
            if len(nxt_toks) >= 2:
                for k in range(2, len(flat) - 1):
                    for offset in (0, 1):
                        if offset + 2 <= len(nxt_toks):
                            if _tok_sim(flat[k][1], nxt_toks[offset]) >= 0.85 and _tok_sim(flat[k + 1][1], nxt_toks[offset + 1]) >= 0.85:
                                m3 = (
                                    k + 2 < len(flat)
                                    and offset + 2 < len(nxt_toks)
                                    and _tok_sim(flat[k + 2][1], nxt_toks[offset + 2]) >= 0.85
                                )
                                has_c = (flat[k][1] not in STOPWORDS or flat[k + 1][1] not in STOPWORDS)
                                if (m3 or (has_c and (len(flat) - k) <= 10)) and (len(flat) - k) <= len(nxt_toks) + 2:
                                    split_w_idx = flat[k][0]
                                    break
                    if split_w_idx is not None:
                        break

        if split_w_idx is None:
            split_w_idx = _find_intra_split(ws, flat)

        if split_w_idx is not None and 0 < split_w_idx < len(ws):
            pending_parts = [ws[:split_w_idx], ws[split_w_idx:]]
            # Allow one extra split on the right half for triple quick stumbles
            right_ws = pending_parts[-1]
            if len(right_ws) >= 5:
                r_flat = [(wi, tk) for wi, w in enumerate(right_ws) for tk in normalize_text(w["word"])]
                sp2 = _find_intra_split(right_ws, r_flat)
                if sp2 is not None and 0 < sp2 < len(right_ws):
                    pending_parts = [pending_parts[0], right_ws[:sp2], right_ws[sp2:]]
            for part_ws in pending_parts:
                su = _make_sub_unit(u["chunk_id"], part_ws, len(refined))
                if su:
                    refined.append(su)
        else:
            u["uid"] = len(refined)
            refined.append(u)
    return refined


def analyze_roughcut(
    chunks: list[dict],
    audio_info: dict,
    script_text: str = "",
) -> dict:
    """Run script alignment + 3-layer take selection on transcribed utterance chunks."""
    db = audio_info["db"]
    speech_lvl = audio_info["speech_level_db"]
    _, script_sents = parse_script(script_text)
    units = _build_units(chunks, db, speech_lvl)

    # Script sentence TF-IDF-weighted matching
    tok_df: dict[str, int] = {}
    for s in script_sents:
        for tk in set(s["tokens"]):
            tok_df[tk] = tok_df.get(tk, 0) + 1

    def tok_weight(tk: str) -> float:
        if tk in STOPWORDS:
            return 0.15
        return 1.0 / (1.0 + 0.35 * math.log1p(tok_df.get(tk, 1)))

    def score_unit_vs_sent(u_toks: list[str], s_toks: list[str]) -> tuple[float, int, float, float]:
        if not u_toks or not s_toks:
            return 0.0, 0, 0.0, 0.0
        sm = SequenceMatcher(None, u_toks, s_toks, autojunk=False)
        mw, mc = 0.0, 0
        u_tw = sum(tok_weight(x) for x in u_toks)
        s_tw = sum(tok_weight(x) for x in s_toks)
        for bl in sm.get_matching_blocks():
            for k in range(bl.size):
                tk = u_toks[bl.a + k]
                mw += tok_weight(tk)
                if tk not in STOPWORDS:
                    mc += 1
        return mw, mc, mw / max(1e-6, u_tw), mw / max(1e-6, s_tw)

    for u in units:
        best = None
        if script_sents:
            for s in script_sents:
                mw, mc, uc, sc = score_unit_vs_sent(u["tokens"], s["tokens"])
                if mc >= 2 or (len(u["tokens"]) <= 5 and uc >= 0.55 and mc >= 1):
                    score = mw * (0.5 + 0.5 * uc)
                    if best is None or score > best["score"]:
                        best = {
                            "sid": s["sid"], "sid_end": s["sid"],
                            "para_idx": s["para_idx"],
                            "mw": round(mw, 3), "mc": mc,
                            "u_cov": round(uc, 3), "s_cov": round(sc, 3),
                            "score": round(score, 3),
                        }
            if best and best["u_cov"] < 0.70 and best["sid"] + 1 < len(script_sents):
                s1, s2 = script_sents[best["sid"]], script_sents[best["sid"] + 1]
                mw2, mc2, uc2, sc2 = score_unit_vs_sent(u["tokens"], s1["tokens"] + s2["tokens"])
                if mw2 > best["mw"] + 0.8:
                    best = {
                        "sid": s1["sid"], "sid_end": s2["sid"],
                        "para_idx": s1["para_idx"],
                        "mw": round(mw2, 3), "mc": mc2,
                        "u_cov": round(uc2, 3), "s_cov": round(sc2, 3),
                        "score": round(mw2 * (0.5 + 0.5 * uc2), 3),
                    }
        u["sm"] = best
        u["keep"] = True
        u["auto_keep"] = True
        u["cut_category"] = ""   # "", "hallucination", "pre_roll", "abandoned_pass", "para_retake", "multi_take", "retake", "stumble", "sliver", "manual"
        u["cut_reason"] = ""
        u["review_note"] = ""

    # 0. Filter Whisper silence & repetition-loop hallucinations
    for u in units:
        if not u["halluc"]:
            toks = u.get("tokens") or []
            if len(toks) >= 8:
                # Detect consecutive 3+ repeats ("december, december, december...") or >=40% single-word dominance
                consec = 1
                max_consec = 1
                counts: dict[str, int] = {}
                for k_t, tk in enumerate(toks):
                    counts[tk] = counts.get(tk, 0) + 1
                    if k_t > 0 and tk == toks[k_t - 1]:
                        consec += 1
                        if consec > max_consec:
                            max_consec = consec
                    else:
                        consec = 1
                top_cnt = max(counts.values()) if counts else 0
                if max_consec >= 3 or (top_cnt >= 4 and top_cnt / len(toks) >= 0.40):
                    u["halluc"] = True
        if u["halluc"]:
            u["keep"] = False
            u["cut_category"] = "hallucination"
            u["cut_reason"] = "Whisper silence/repetition hallucination"

    # 0.5. Local-median script alignment denoiser (prevents stray body/conclusion matches inside intro or ad-libs!)
    if script_sents:
        matched_idxs = [idx for idx, u in enumerate(units) if u["keep"] and u["sm"] and u["sm"]["mc"] >= 2]
        for pos, idx in enumerate(matched_idxs):
            u_c = units[idx]
            sc = u_c["sm"]["sid"]
            # Gather up to 3 matched neighbors on each side
            nbrs = []
            for d in (-3, -2, -1, 1, 2, 3):
                p2 = pos + d
                if 0 <= p2 < len(matched_idxs):
                    sm2 = units[matched_idxs[p2]]["sm"]
                    if sm2:
                        nbrs.append(sm2["sid"])
            if len(nbrs) >= 2:
                nbrs.sort()
                med = nbrs[len(nbrs) // 2]
                # Check if either immediate neighbor agrees with sc (real section jump/pass)
                prev_ok = (pos > 0 and units[matched_idxs[pos - 1]]["sm"] and abs(units[matched_idxs[pos - 1]]["sm"]["sid"] - sc) <= 8)
                next_ok = (pos + 1 < len(matched_idxs) and units[matched_idxs[pos + 1]]["sm"] and abs(units[matched_idxs[pos + 1]]["sm"]["sid"] - sc) <= 8)
                if not prev_ok and not next_ok and abs(sc - med) > 12:
                    u_c["sm"] = None

    # 1. Pre-roll & Abandoned Multi-Pass Intro Sweep (handles 1, 2, or 3+ full opening restarts cleanly!)
    first_real_uid = 0
    if script_sents:
        # Stop scanning for opening restarts once we're genuinely deep into the body
        # (2 consecutive high-confidence matches at sid >= 12)
        body_confirmed_uid = len(units)
        consec_body = 0
        for u in units:
            if u["keep"] and u["sm"] and u["sm"]["sid"] >= 12 and u["sm"]["mc"] >= 3:
                consec_body += 1
                if consec_body >= 2:
                    body_confirmed_uid = u["uid"]
                    break
            elif u["keep"] and u["sm"] and u["sm"]["sid"] <= 5 and u["sm"]["mc"] >= 3:
                consec_body = 0

        # Allow opening restarts up to body_confirmed_uid (capped at first 35% of video)
        scan_lim = min(body_confirmed_uid, max(45, int(len(units) * 0.35)))
        opening_cands = [
            u for u in units[:scan_lim]
            if u["keep"] and u["sm"] and u["sm"]["sid"] <= 2 and u["sm"]["mc"] >= 3
        ]
        if opening_cands:
            min_open_sid = min(u["sm"]["sid"] for u in opening_cands)
            first_real_uid = [u["uid"] for u in opening_cands if u["sm"]["sid"] == min_open_sid][-1]
            for u in units[:first_real_uid]:
                if u["keep"]:
                    u["keep"] = False
                    u["cut_category"] = "abandoned_pass" if first_real_uid >= 12 else "pre_roll"
                    u["cut_reason"] = f"Abandoned opening pass (final intro starts at {units[first_real_uid]['start']:.1f}s)"

    # 2. Strict Paragraph / Multi-Sentence Pass Retake Detection + Out-of-Order Section Swap Detection
    reorder_suggestions = []
    if script_sents:
        matched_uids = [u["uid"] for u in units if u["keep"] and u["sm"] and u["sm"]["mc"] >= 2]
        passes: list[list[int]] = []
        cur_pass: list[int] = []
        for k_m, uid in enumerate(matched_uids):
            sid = units[uid]["sm"]["sid"]
            if not cur_pass:
                cur_pass = [uid]
            else:
                prev_sid = units[cur_pass[-1]]["sm"]["sid"]
                if sid <= prev_sid - 2:
                    nxt_near = (k_m + 1 < len(matched_uids) and abs(units[matched_uids[k_m + 1]]["sm"]["sid"] - sid) <= 8)
                    if nxt_near or units[uid]["sm"]["mc"] >= 4:
                        passes.append(cur_pass)
                        cur_pass = [uid]
                    else:
                        cur_pass.append(uid)
                else:
                    cur_pass.append(uid)
        if cur_pass:
            passes.append(cur_pass)

        pass_infos = [
            {
                "p_idx": p_idx,
                "uids": p_uids,
                "sids": {units[uid]["sm"]["sid"] for uid in p_uids},
            }
            for p_idx, p_uids in enumerate(passes)
        ]

        for b_idx in range(1, len(pass_infos)):
            pb = pass_infos[b_idx]
            if len(pb["sids"]) < 2:
                continue
            for a_idx in range(b_idx):
                pa = pass_infos[a_idx]
                ov_sids = pa["sids"] & pb["sids"]
                if len(ov_sids) < 2:
                    continue
                ov_uids_a = [uid for uid in pa["uids"] if units[uid]["sm"]["sid"] in ov_sids]
                ov_uids_b = [uid for uid in pb["uids"] if units[uid]["sm"]["sid"] in ov_sids]
                if len(ov_uids_a) < 2 or not ov_uids_b:
                    continue

                # Protect intro previews from being cut by a later body paragraph!
                if min(ov_sids) <= 8 and max(pb["sids"]) >= 14 and (units[ov_uids_b[0]]["start"] - units[ov_uids_a[-1]]["end"]) > 90.0:
                    continue

                # Require genuine paragraph re-recording (either immediate <= 95s OR >= 3 strong overlapping sentences)
                dt_passes = units[ov_uids_b[0]]["start"] - units[ov_uids_a[-1]]["end"]
                span_a = units[ov_uids_a[-1]]["end"] - units[ov_uids_a[0]]["start"]
                strong_ov = sum(
                    1 for s in ov_sids
                    if any(units[u]["sm"]["mc"] >= 3 for u in ov_uids_a if units[u]["sm"]["sid"] == s)
                    and any(units[u]["sm"]["mc"] >= 3 for u in ov_uids_b if units[u]["sm"]["sid"] == s)
                )
                mean_scov_b = sum(units[u]["sm"]["s_cov"] for u in ov_uids_b) / max(1, len(ov_uids_b))

                is_immediate_redo = (dt_passes <= 95.0 and span_a <= 110.0 and (strong_ov >= 2 or len(ov_sids) >= 3))
                is_distant_rerecord = (len(ov_sids) >= 3 and strong_ov >= 2 and mean_scov_b >= 0.48 and span_a <= 140.0)
                if not (is_immediate_redo or is_distant_rerecord):
                    continue

                cut_set = set(ov_uids_a)
                sorted_ov = sorted(ov_uids_a)
                for x, y in zip(sorted_ov, sorted_ov[1:]):
                    if y - x <= 4 and all(
                        (not units[k]["sm"] or units[k]["sm"]["sid"] in ov_sids)
                        and (is_immediate_redo or len(units[k]["tokens"]) < 14)
                        for k in range(x + 1, y)
                    ):
                        for k in range(x + 1, y):
                            cut_set.add(k)
                u_hi = sorted_ov[-1]
                if is_immediate_redo and b_idx == a_idx + 1 and 0 < (pb["uids"][0] - u_hi) <= 5:
                    between = range(u_hi + 1, pb["uids"][0])
                    if all(
                        (not units[k]["sm"] or units[k]["sm"]["sid"] in ov_sids)
                        and len(units[k]["tokens"]) < 14
                        for k in between
                    ):
                        for k in between:
                            cut_set.add(k)
                for k in sorted(cut_set):
                    if units[k]["keep"]:
                        units[k]["keep"] = False
                        units[k]["cut_category"] = "para_retake"
                        units[k]["cut_reason"] = f"Paragraph re-recorded later (at {units[ov_uids_b[0]]['start']:.1f}s)"

                # Detect out-of-order re-recording!
                mid_kept = [
                    uid for uid in pa["uids"]
                    if uid > sorted_ov[-1] and units[uid]["keep"] and units[uid]["sm"]["sid"] > max(ov_sids)
                ]
                if len(mid_kept) >= 2:
                    pb_re_uids = [uid for uid in pb["uids"] if units[uid]["sm"]["sid"] <= max(ov_sids) + 1]
                    if pb_re_uids:
                        reorder_suggestions.append({
                            "move_uid_start": min(pb_re_uids),
                            "move_uid_end": max(pb_re_uids),
                            "before_uid": min(mid_kept),
                            "time_start": units[min(pb_re_uids)]["start"],
                            "time_end": units[max(pb_re_uids)]["end"],
                            "before_time": units[min(mid_kept)]["start"],
                            "script_sents": f"S{min(ov_sids) + 1}–S{max(ov_sids) + 1}",
                            "preview": units[min(pb_re_uids)]["text"][:90],
                        })

    # 3. Sentence-level retakes, off-script multi-takes, stumbles, and orphaned slivers
    _DANGLING_TAIL = {
        "and", "or", "but", "so", "like", "to", "of", "the", "a", "an", "in", "on", "for",
        "with", "that", "is", "are", "was", "were", "be", "if", "because", "about", "into",
        "without", "from", "at", "by", "as", "my", "his", "her", "their", "our", "your", "this",
    }
    _RESTART_HEAD = {
        "so", "and", "but", "now", "okay", "ok", "because", "he", "she", "they", "we", "i",
        "it", "this", "that", "the", "in", "for", "if", "when", "while", "even", "all",
    }

    for i, u in enumerate(units):
        if not u["keep"]:
            continue
        nxt = units[i + 1] if i + 1 < len(units) else None
        gap_after = (nxt["start"] - u["end"]) if nxt else 99.0
        raw_txt = u["text"].strip()
        toks = u["tokens"]
        last_tok = toks[-1] if toks else ""
        ends_ellipsis = raw_txt.endswith(("...", "…"))
        ends_dangling = (last_tok in _DANGLING_TAIL) and not raw_txt.endswith((".", "?", "!"))

        if u["cutoff"]:
            u["keep"] = False
            u["cut_category"] = "stumble"
            u["cut_reason"] = "Cut off mid-word"
            continue

        # Isolated ALL-CAPS Whisper artifact (e.g. "BEYOND THAT.", "PRODUCT SHIFT", "ENTERED", "SHARING")
        alpha_only = re.sub(r"[^A-Za-z]", "", raw_txt)
        if alpha_only and alpha_only.isupper() and len(toks) <= 3 and (u["end"] - u["start"]) < 1.6:
            if (not u["sm"] or u["sm"]["s_cov"] < 0.6):
                u["keep"] = False
                u["cut_category"] = "sliver"
                u["cut_reason"] = "Isolated short Whisper artifact"
                continue

        m1 = u["sm"]
        if m1:
            for j in range(i + 1, min(len(units), i + 30)):
                v = units[j]
                if not v["keep"]:
                    continue
                m2 = v["sm"]
                if not m2:
                    continue
                dt = v["start"] - u["end"]
                if dt > 240:
                    break
                same_sent = (m1["sid"] <= m2["sid_end"] and m2["sid"] <= m1["sid_end"])
                if same_sent:
                    # Never mark two halves of a multi-part statement/list ("Number one..." -> "And number two...") as retakes!
                    if _is_sequential_continuation(u["text"], v["text"], dt):
                        continue
                    c1_set = set(_semantic_tokens(u["tokens"]))
                    c2_set = set(_semantic_tokens(v["tokens"]))
                    fuzzy_shared, sem_jacc, _ = _semantic_overlap_stats(u["tokens"], v["tokens"])
                    f_rep = fuzzy_shared / max(1, len(c1_set))
                    unique_u_c = len(c1_set - c2_set)

                    s_toks = script_sents[m1["sid"]]["tokens"]
                    if m1["sid_end"] > m1["sid"]:
                        s_toks = s_toks + script_sents[m1["sid_end"]]["tokens"]
                    if _same_script_clause_progression(u["tokens"], v["tokens"], s_toks):
                        continue
                    sm1 = SequenceMatcher(None, u["tokens"], s_toks, autojunk=False).get_matching_blocks()
                    sm2 = SequenceMatcher(None, v["tokens"], s_toks, autojunk=False).get_matching_blocks()
                    pos1 = [bl.b + k for bl in sm1 for k in range(bl.size) if s_toks[bl.b + k] not in STOPWORDS]
                    pos2 = [bl.b + k for bl in sm2 for k in range(bl.size) if s_toks[bl.b + k] not in STOPWORDS]
                    if pos1 and pos2:
                        p1_s, p1_e = min(pos1), max(pos1) + 1
                        p2_s, p2_e = min(pos2), max(pos2) + 1
                        tok_ov = max(0, min(p1_e, p2_e) - max(p1_s, p2_s))
                        u_span = max(1, p1_e - p1_s)
                        is_real_retake = (
                            (f_rep >= 0.45 and (fuzzy_shared >= 2 or len(c1_set) <= 2) and sem_jacc >= 0.25)
                            or (tok_ov >= 2 and tok_ov / u_span >= 0.55 and fuzzy_shared >= 2 and sem_jacc >= 0.25)
                            or (len(u["tokens"]) <= 6 and p2_s <= p1_s + 1 and fuzzy_shared >= 1 and dt < 25)
                        )
                        if unique_u_c >= 3 and p2_s >= p1_e - 1 and f_rep < 0.45:
                            is_real_retake = False
                        if is_real_retake and (
                            m2["s_cov"] >= m1["s_cov"] * 0.70
                            or (dt < 45 and len(v["tokens"]) >= len(u["tokens"]) * 0.85)
                        ):
                            u["keep"] = False
                            u["cut_category"] = "retake"
                            u["cut_reason"] = f"Retake (better take at {v['start']:.1f}s)"
                            break
            if not u["keep"]:
                continue

        # Spoken repetition & off-script multi-take detector (wider 10-unit / 40s window for 2-4x attempts!)
        for j in range(i + 1, min(len(units), i + 10)):
            v = units[j]
            if not v["keep"]:
                continue
            dt = v["start"] - u["end"]
            if dt > 40.0:
                break
            if m1 and v["sm"] and m1["sid"] != v["sm"]["sid"] and m1["sid_end"] < v["sm"]["sid"]:
                continue
            sm = SequenceMatcher(None, u["tokens"], v["tokens"], autojunk=False)
            matched_t = sum(bl.size for bl in sm.get_matching_blocks())
            cov_u = matched_t / max(1, len(u["tokens"]))
            c1, c2 = set(u["content"]), set(v["content"])
            fuzzy_c = sum(1 for a in c1 if any(_tok_sim(a, b) >= 0.78 for b in c2))
            pref = 0
            for a, b in zip(u["tokens"][:7], v["tokens"][:7]):
                if _tok_sim(a, b) >= 0.8:
                    pref += 1
                else:
                    break
            pref_content = sum(1 for t in u["tokens"][:pref] if t not in STOPWORDS)
            # Protect multi-part statements, enumerations, and rhetorical numerical progressions
            if _is_sequential_continuation(u["text"], v["text"], dt):
                continue
            nums_u = [t for t in u["tokens"] if any(ch.isdigit() for ch in t) or t in _NUMBER_WORDS]
            nums_v = [t for t in v["tokens"] if any(ch.isdigit() for ch in t) or t in _NUMBER_WORDS]
            num_progression = bool(nums_u and nums_v and set(nums_u) != set(nums_v) and not ends_ellipsis and not ends_dangling and raw_txt.endswith((".", "?", "!")))
            is_list = num_progression or (
                len(c1 - c2) >= 2 and len(c2 - c1) >= 2
                and cov_u < 0.58 and pref < 4
                and raw_txt.endswith((",", ".", "?"))
                and not ends_ellipsis and not ends_dangling
                and len(u["tokens"]) >= 6
            )
            if not is_list:
                # 1. Strong overall overlap (or fuzzy content overlap >= 60% on off-script retakes)
                if (cov_u >= 0.52 and (fuzzy_c >= 2 or len(u["tokens"]) <= 5)) or (
                    len(c1) >= 2 and (fuzzy_c / len(c1)) >= 0.65 and dt <= 25.0 and len(v["tokens"]) >= len(u["tokens"]) * 0.6
                ):
                    u["keep"] = False
                    u["cut_category"] = "retake"
                    u["cut_reason"] = f"Repeated phrase (kept take at {v['start']:.1f}s)"
                    break
                # 2. Same opening 3+ words (must include >=2 real content words for 4-word prefix so
                #    common openings like "So I think it's..." / "You're going to have..." never false-cut!)
                if (pref >= 4 and pref_content >= 2 and dt <= 25.0) or (
                    pref >= 3 and pref_content >= 2 and len(v["tokens"]) >= len(u["tokens"]) * 0.75 and dt <= 30.0
                ):
                    u["keep"] = False
                    u["cut_category"] = "retake"
                    u["cut_reason"] = f"Restarted sentence (kept take at {v['start']:.1f}s)"
                    break
                # 3. Incomplete/dangling clause followed by a real pause (>=0.30s) or stumble before a cleaner take
                #    (if gap_after < 0.25s, speaker flowed straight into the second half of a compound sentence!)
                if (ends_ellipsis or (ends_dangling and (gap_after >= 0.30 or (nxt and not nxt["keep"])))) and dt <= 18.0 and (
                    fuzzy_c >= 2 or (pref >= 2 and pref_content >= 1 and len(v["tokens"]) >= len(u["tokens"]))
                ):
                    u["keep"] = False
                    u["cut_category"] = "retake"
                    u["cut_reason"] = f"Aborted take (redone at {v['start']:.1f}s)"
                    break
                # 4. Very short stumbled start immediately before the real take
                if j <= i + 2 and len(u["tokens"]) <= 4 and dt < 2.2:
                    if any(_tok_sim(a, b) >= 0.72 for a in u["content"] for b in v["content"][:6]):
                        u["keep"] = False
                        u["cut_category"] = "stumble"
                        u["cut_reason"] = f"Stumbled start (before {v['start']:.1f}s)"
                        break

        if not u["keep"]:
            continue

        # 3.5. Abandoned trailing slivers ("main thesis of like...", "committed to...", "And this is like...", "I look...")
        nxt_kept = next((units[k] for k in range(i + 1, min(len(units), i + 5)) if units[k]["keep"]), None)
        nxt_head = nxt_kept["tokens"][0] if (nxt_kept and nxt_kept["tokens"]) else ""
        nxt_starts_new = (
            not nxt_kept
            or nxt_head in _RESTART_HEAD
            or (nxt_kept["text"].strip()[:1].isupper() and gap_after >= 0.45)
            or (nxt_kept["start"] - u["end"]) >= 0.85
        )
        if ends_ellipsis and len(toks) <= 10 and (nxt_starts_new or (nxt and not nxt["keep"])):
            u["keep"] = False
            u["cut_category"] = "sliver"
            u["cut_reason"] = "Incomplete trailing thought"
            continue

        if ends_dangling and len(toks) <= 8 and ((nxt and not nxt["keep"]) or (gap_after >= 0.55 and nxt_starts_new)):
            if not m1 or m1["s_cov"] < 0.65:
                u["keep"] = False
                u["cut_category"] = "sliver"
                u["cut_reason"] = "Dangling incomplete fragment"
                continue

        if len(toks) <= 3 and not raw_txt.endswith((".", "?", "!")):
            if (nxt and not nxt["keep"]) or gap_after >= 0.45:
                if not m1 or m1["s_cov"] < 0.7:
                    u["keep"] = False
                    u["cut_category"] = "sliver"
                    u["cut_reason"] = "Short aborted fragment"

    # 4. Tag multi-take clusters (2+ failed takes immediately preceding a kept take -> color-coded review marker!)
    run_cuts: list[dict] = []
    for u in units:
        if not u["keep"]:
            if u["cut_category"] in ("retake", "stumble", "sliver", "multi_take"):
                if run_cuts and (u["start"] - run_cuts[-1]["end"]) > 20.0:
                    run_cuts = []
                run_cuts.append(u)
            elif u["cut_category"] not in ("hallucination",):
                run_cuts = []
        else:
            if len(run_cuts) >= 2 and (u["start"] - run_cuts[-1]["end"]) <= 8.0:
                for cu in run_cuts:
                    if cu["cut_category"] in ("retake", "stumble", "sliver"):
                        cu["cut_category"] = "multi_take"
                u["review_note"] = f"Kept after {len(run_cuts)} failed attempts — check V2"
            run_cuts = []

    # Snapshot auto_keep and drop heavy scratch fields before serializing
    clean_units = []
    for u in units:
        u["auto_keep"] = u["keep"]
        clean_units.append({
            "uid": u["uid"],
            "chunk_id": u["chunk_id"],
            "start": u["start"],
            "end": u["end"],
            "text": u["text"],
            "words": u["words"],
            "sid": u["sm"]["sid"] if u["sm"] else None,
            "para_idx": u["sm"]["para_idx"] if u["sm"] else None,
            "keep": u["keep"],
            "auto_keep": u["auto_keep"],
            "cut_category": u["cut_category"],
            "cut_reason": u["cut_reason"],
            "review_note": u["review_note"],
        })

    return {
        "units": clean_units,
        "script_sentence_count": len(script_sents),
        "has_script": len(script_sents) > 0,
        "reorder_suggestions": reorder_suggestions,
        "energy_thresh_db": audio_info["thresh_db"],
        "noise_floor_db": audio_info["noise_floor_db"],
        "speech_level_db": audio_info["speech_level_db"],
    }


# ---------- 6. Fast Audio-Snapped Timeline Builder ----------

def _snap_speech_start(db: np.ndarray, energy_thresh: float, t_word: float, t_min_bound: float) -> float:
    """Expand a clip IN-point slightly backward ONLY if active speech is already underway before t_word.
    NEVER walks forward past t_word (walking forward clips soft opening consonants like s/f/h/p/t/k).
    """
    n_frames = len(db)
    i_w = max(0, min(n_frames - 1, int(round(t_word * 100))))
    i_lo = max(0, min(i_w, int(round(t_min_bound * 100))))
    k = i_w
    while k > i_lo and k > i_w - 28 and db[k - 1] > energy_thresh:
        k -= 1
    return min(t_word, k / 100.0)


def _snap_speech_end(db: np.ndarray, energy_thresh: float, t_word: float, t_max_bound: float) -> float:
    """Expand a clip OUT-point forward across any remaining spoken tail (including stop-consonant closures
    like the 40-90ms /p/ dip before 'percent' or trailing /t/, /k/, /s/ plosives).
    NEVER walks backward before t_word (which clips final consonants and trailing words).
    """
    n_frames = len(db)
    i_w = max(0, min(n_frames - 1, int(round(t_word * 100))))
    # Leave a tiny 40ms safety buffer before the next unit so we never bleed into an incoming cut/restart
    safe_hi = min(n_frames - 1, max(i_w, int(round((t_max_bound - 0.04) * 100))))
    max_look = min(safe_hi, i_w + 60)  # up to 600ms tail rescue (e.g. 'percent', 'billion', trailing syllable)
    k = i_w

    # 1. Walk forward through contiguous active speech
    while k < max_look and db[k + 1] > energy_thresh:
        k += 1

    # 2. Bridge short stop-consonant closures (<=120ms dip followed immediately by >=40ms of active speech,
    #    including multi-syllable tails like "per-cent" with tiny <=60ms intra-word dips, as long as the
    #    burst finishes with real silence >=80ms before safe_hi or cleanly reaches safe_hi)
    while k < max_look:
        dip = 0
        probe = k
        while probe < max_look and db[probe + 1] <= energy_thresh and dip < 13:
            probe += 1
            dip += 1
        if dip == 0 or dip > 12 or probe >= max_look or db[probe + 1] <= energy_thresh:
            break
        # Walk to the end of this trailing spoken word (bridging tiny <=60ms intra-word syllable dips like per-cent)
        b_end = probe
        while b_end < max_look:
            while b_end < max_look and db[b_end + 1] > energy_thresh:
                b_end += 1
            sub_dip = 0
            sub_p = b_end
            while sub_p < max_look and db[sub_p + 1] <= energy_thresh and sub_dip < 7:
                sub_p += 1
                sub_dip += 1
            if 0 < sub_dip <= 6 and sub_p < max_look and db[sub_p + 1] > energy_thresh:
                b_end = sub_p
            else:
                break
        burst_frames = b_end - probe
        if burst_frames < 4:
            break
        # Verify real silence follows this burst before safe_hi (or burst cleanly ends right at safe_hi)
        sil_after = 0
        s_probe = b_end
        while s_probe < safe_hi and db[s_probe + 1] <= energy_thresh and sil_after < 12:
            s_probe += 1
            sil_after += 1
        if sil_after >= 8 or s_probe >= safe_hi:
            k = b_end
        else:
            break

    return max(t_word, k / 100.0)


def _longest_quiet_span(
    db: Optional[np.ndarray],
    t0: float,
    t1: float,
    energy_thresh: float,
) -> tuple[float, float, float]:
    """Measure the longest genuinely silent span inside [t0, t1] using 10ms energy frames.

    Returns (quiet_dur_sec, quiet_start_sec, quiet_end_sec). Prevents Whisper timestamp drift
    over full-volume talking (-15 dB) from ever being misclassified or cut as "dead space".
    """
    raw_gap = max(0.0, t1 - t0)
    if db is None or len(db) == 0 or raw_gap <= 0.05:
        return raw_gap, t0, t1
    n_db = len(db)
    i0 = max(0, min(n_db - 1, int(round(t0 * 100))))
    i1 = max(i0 + 1, min(n_db, int(round(t1 * 100))))
    seg = db[i0:i1]
    if len(seg) == 0:
        return raw_gap, t0, t1
    # Quiet = below energy_thresh + 1.5 dB; tolerate brief <= 40ms micro-clicks (<= 4 frames)
    quiet_mask = (seg <= (energy_thresh + 1.5))
    best_len = 0
    best_s = 0
    best_e = 0
    cur_s = -1
    loud_run = 0
    for idx, is_q in enumerate(quiet_mask):
        if is_q:
            if cur_s < 0:
                cur_s = idx
            loud_run = 0
        else:
            if cur_s >= 0:
                loud_run += 1
                if loud_run > 4:
                    q_end = idx - loud_run + 1
                    if q_end - cur_s > best_len:
                        best_len = q_end - cur_s
                        best_s, best_e = cur_s, q_end
                    cur_s = -1
                    loud_run = 0
    if cur_s >= 0:
        q_end = len(quiet_mask) - loud_run
        if q_end - cur_s > best_len:
            best_len = q_end - cur_s
            best_s, best_e = cur_s, q_end
    if best_len <= 0:
        return 0.0, t0, t0
    return round(best_len / 100.0, 3), round((i0 + best_s) / 100.0, 3), round((i0 + best_e) / 100.0, 3)


def _quantize_frame(t_sec: float, fps_num: int, fps_den: int) -> int:
    return max(0, int(round(t_sec * fps_num / fps_den)))


def build_timeline(
    units: list[dict],
    db: Optional[np.ndarray],
    energy_thresh: float,
    duration: float,
    fps_num: int = 30,
    fps_den: int = 1,
    pre_pad_ms: int = 85,
    post_pad_ms: int = 90,
    min_silence_ms: int = 720,
    reorder_suggestions: Optional[list[dict]] = None,
    reorder_to_script: bool = False,
    keep_silence_ranges: Optional[list[tuple[float, float]]] = None,
) -> dict:
    """Build frame-accurate non-destructive clip list + Resolve markers from units."""
    pre_pad = max(0.0, pre_pad_ms / 1000.0)
    post_pad = max(0.0, post_pad_ms / 1000.0)
    min_sil = max(0.15, min_silence_ms / 1000.0)
    fps = fps_num / fps_den

    uid_map = {u["uid"]: u for u in units}
    kept_order = [u["uid"] for u in units if u.get("keep")]
    reordered_uids: set[int] = set()

    # Optional: apply detected out-of-order re-recorded section swaps to match written script order
    if reorder_to_script and reorder_suggestions:
        for sug in reorder_suggestions:
            move_ids = [
                uid for uid in kept_order
                if sug["move_uid_start"] <= uid <= sug["move_uid_end"]
            ]
            if not move_ids:
                continue
            target_idx = next(
                (idx for idx, uid in enumerate(kept_order) if uid >= sug["before_uid"] and uid not in move_ids),
                None,
            )
            if target_idx is not None:
                remaining = [uid for uid in kept_order if uid not in move_ids]
                # Recompute target_idx in remaining
                ins_idx = next(
                    (idx for idx, uid in enumerate(remaining) if uid >= sug["before_uid"]),
                    len(remaining),
                )
                kept_order = remaining[:ins_idx] + move_ids + remaining[ins_idx:]
                reordered_uids.update(move_ids)

    # Group contiguous kept units into clips
    clip_groups: list[list[dict]] = []
    for uid in kept_order:
        u = uid_map[uid]
        if not clip_groups:
            clip_groups.append([u])
            continue
        prev_u = clip_groups[-1][-1]
        is_adjacent = (u["uid"] == prev_u["uid"] + 1)
        gap = u["start"] - prev_u["end"]
        same_reorder_flag = (u["uid"] in reordered_uids) == (prev_u["uid"] in reordered_uids)
        kept_gap = bool(
            keep_silence_ranges
            and any(gs <= prev_u["end"] + 0.35 and ge >= u["start"] - 0.35 for gs, ge in keep_silence_ranges)
        )
        # Never slice a gap between adjacent kept units if the audio is actually continuous speech!
        is_truly_silent = True
        if is_adjacent and gap >= min_sil and not kept_gap and db is not None and len(db) > 0:
            q_dur, _, _ = _longest_quiet_span(db, prev_u["end"], u["start"], energy_thresh)
            if q_dur < min_sil:
                is_truly_silent = False
        if is_adjacent and same_reorder_flag and 0.0 <= gap and (gap < min_sil or kept_gap or not is_truly_silent):
            clip_groups[-1].append(u)
        else:
            clip_groups.append([u])

    total_frames_src = _quantize_frame(duration, fps_num, fps_den)
    clips = []
    markers = []
    tl_offset_frames = 0

    for grp in clip_groups:
        first_u, last_u = grp[0], grp[-1]
        prev_bound = uid_map[first_u["uid"] - 1]["end"] if (first_u["uid"] - 1) in uid_map else 0.0
        next_bound = uid_map[last_u["uid"] + 1]["start"] if (last_u["uid"] + 1) in uid_map else duration

        if first_u.get("manual_start") is not None:
            t_in = max(0.0, float(first_u["manual_start"]))
        else:
            s_on = _snap_speech_start(db, energy_thresh, first_u["start"], prev_bound) if (db is not None and len(db) > 0) else first_u["start"]
            t_in = max(prev_bound, s_on - pre_pad)

        if last_u.get("manual_end") is not None:
            t_out = min(duration, float(last_u["manual_end"]))
        else:
            s_off = _snap_speech_end(db, energy_thresh, last_u["end"], next_bound) if (db is not None and len(db) > 0) else last_u["end"]
            t_out = min(next_bound, s_off + post_pad)
        f_in = _quantize_frame(t_in, fps_num, fps_den)
        f_out = min(total_frames_src, _quantize_frame(t_out, fps_num, fps_den))
        if f_out <= f_in:
            continue

        # Merge with previous clip if contiguous in source AND not a reorder boundary
        is_reordered = first_u["uid"] in reordered_uids
        if (
            clips
            and not is_reordered
            and not clips[-1]["reordered"]
            and f_in <= clips[-1]["end_frame"] + 2
            and f_in >= clips[-1]["start_frame"]
        ):
            extra = max(0, f_out - clips[-1]["end_frame"])
            clips[-1]["end_frame"] = max(clips[-1]["end_frame"], f_out)
            clips[-1]["src_end"] = round(clips[-1]["end_frame"] / fps, 3)
            clips[-1]["duration_frames"] = clips[-1]["end_frame"] - clips[-1]["start_frame"]
            clips[-1]["duration"] = round(clips[-1]["duration_frames"] / fps, 3)
            clips[-1]["tl_end"] = round((clips[-1]["tl_offset_frames"] + clips[-1]["duration_frames"]) / fps, 3)
            clips[-1]["unit_ids"].extend(u["uid"] for u in grp)
            tl_offset_frames += extra
            continue

        dur_frames = f_out - f_in
        clip_entry = {
            "index": len(clips),
            "start_frame": f_in,
            "end_frame": f_out,
            "duration_frames": dur_frames,
            "tl_offset_frames": tl_offset_frames,
            "src_start": round(f_in / fps, 3),
            "src_end": round(f_out / fps, 3),
            "duration": round(dur_frames / fps, 3),
            "tl_start": round(tl_offset_frames / fps, 3),
            "tl_end": round((tl_offset_frames + dur_frames) / fps, 3),
            "unit_ids": [u["uid"] for u in grp],
            "reordered": is_reordered,
        }
        clips.append(clip_entry)

        if is_reordered:
            markers.append({
                "clip_index": clip_entry["index"],
                "offset_frames": f_in,
                "tl_time": clip_entry["tl_start"],
                "label": "Reordered to script order",
                "note": first_u["text"][:80],
            })
        elif any(u.get("keep") != u.get("auto_keep") for u in grp):
            markers.append({
                "clip_index": clip_entry["index"],
                "offset_frames": f_in,
                "tl_time": clip_entry["tl_start"],
                "label": "Manual override",
                "note": first_u["text"][:80],
            })

        tl_offset_frames += dur_frames

    kept_seconds = round(tl_offset_frames / fps, 2)
    cut_seconds = round(max(0.0, duration - kept_seconds), 2)
    cut_pct = round(100.0 * cut_seconds / max(0.01, duration), 1)

    return {
        "clips": clips,
        "markers": markers,
        "fps_num": fps_num,
        "fps_den": fps_den,
        "fps": round(fps, 4),
        "total_frames": tl_offset_frames,
        "raw_duration": round(duration, 2),
        "kept_duration": kept_seconds,
        "cut_duration": cut_seconds,
        "cut_pct": cut_pct,
        "clip_count": len(clips),
    }


# ---------- 7. DaVinci Resolve FCPXML v1.9 & Synced SRT Export ----------

def _fcpx_time(frames: int, fps_num: int, fps_den: int) -> str:
    """Format exact rational FCPXML time string (zero drift in DaVinci Resolve)."""
    if frames == 0:
        return "0s"
    if fps_den == 1:
        return f"{frames}/{fps_num}s"
    return f"{frames * fps_den}/{fps_num}s"


def _describe_gap_cut(units: list[dict], t_start: float, t_end: float) -> tuple[str, str]:
    """Return (short_label, detailed_note) for a cut gap [t_start, t_end] on Track 2."""
    overlapping = [
        u for u in units
        if not u.get("keep") and u["end"] > t_start + 0.05 and u["start"] < t_end - 0.05
    ]
    if not overlapping:
        return "Silence", f"Dead air ({t_end - t_start:.1f}s)"
    cat_priority = ["pre_roll", "abandoned_pass", "para_retake", "multi_take", "retake", "stumble", "sliver", "manual", "hallucination"]
    cat_names = {
        "pre_roll": "Pre-roll",
        "abandoned_pass": "Abandoned Pass",
        "para_retake": "Paragraph Retake",
        "multi_take": "Multi-Take Retake",
        "retake": "Retake",
        "stumble": "Stumble",
        "sliver": "Fragment",
        "manual": "Manual Cut",
        "hallucination": "Silence",
    }
    cats = [u.get("cut_category") or "retake" for u in overlapping]
    chosen = next((c for c in cat_priority if c in cats), cats[0])
    label = cat_names.get(chosen, "Cut")
    reasons = [u.get("cut_reason") for u in overlapping if u.get("cut_reason")]
    snippet = " ".join(u["text"] for u in overlapping)[:110]
    note = f"{reasons[0]} — {snippet}" if reasons else snippet
    return label, note


_PIP_WIN_1080P = (820.0, 148.0, 1040.0, 784.0)  # Exact PipCutoutShell cutout in templates.tsx (1920x1080)


def _is_pip_cutout_visual(v: dict) -> bool:
    """True when a visual placement uses the talking-head PiP cutout shell (`pip_*_frame`).

    The clean look has no window: Tevis stays full-size, so his camera must not be shrunk. The file name says
    which look was rendered, so an older render of the same graphic still gets its window.
    """
    if "_frame-clean_" in Path(str(v.get("file_path") or v.get("filename") or "")).name.lower():
        return False
    tpl = str(v.get("template") or "").strip().lower()
    if tpl.startswith("pip_"):
        return True
    fn = Path(str(v.get("file_path") or v.get("filename") or "")).name.lower()
    return "_pip_" in fn or fn.startswith("pip_")


def compute_pip_fcpxml_transform(
    src_video: str,
    width: int = 1920,
    height: int = 1080,
    face_center: Optional[tuple[float, float]] = None,
) -> tuple[float, float, float]:
    """Compute exact FCPXML v1.9 `<adjust-transform>` `(pos_x, pos_y, scale)` centering presenter inside `PIP_WIN`.

    - Uses MediaPipe face detection (`cc_face`) when `face_center` is not supplied (falls back to (0.50, 0.41)).
    - Hard-clamps shift so all 4 video edges remain strictly outside the transparent cutout window (zero black gaps).
    - Converts pixels to FCPXML height-percentage units (`100 = frame height`, `+X = right`, `+Y = up`).
    """
    w = float(max(320, width))
    h = float(max(240, height))

    fcx, fcy = 0.50, 0.41
    if face_center is not None:
        fcx, fcy = float(face_center[0]), float(face_center[1])
    elif src_video and os.path.isfile(src_video):
        try:
            import cc_face as face_tracker

            probe = face_tracker.probe_video_speaker_face(src_video)
            if probe.get("detected"):
                fcx, fcy = float(probe["cx"]), float(probe["cy"])
        except Exception as e:
            log.warning("PiP face centering unavailable, using frame center: %s", e)

    fcx = max(0.20, min(0.80, fcx))
    fcy = max(0.18, min(0.70, fcy))

    # Scale PIP_WIN proportionally to timeline dimensions
    wx = _PIP_WIN_1080P[0] / 1920.0 * w
    wy = _PIP_WIN_1080P[1] / 1080.0 * h
    ww = _PIP_WIN_1080P[2] / 1920.0 * w
    wh = _PIP_WIN_1080P[3] / 1080.0 * h

    win_cx = wx + 0.5 * ww
    win_cy = wy + 0.43 * wh  # Eye-line slightly above geometric center for natural headroom

    scale = 0.94
    hw = 0.5 * w * scale
    hh = 0.5 * h * scale

    dx = win_cx - (0.5 * w + (fcx - 0.5) * w * scale)
    dy = win_cy - (0.5 * h + (fcy - 0.5) * h * scale)

    # Hard edge-safety clamp: video left <= wx, right >= wx+ww, top <= wy, bottom >= wy+wh
    min_dx = (wx + ww) - hw - 0.5 * w
    max_dx = wx + hw - 0.5 * w
    min_dy = (wy + wh) - hh - 0.5 * h
    max_dy = wy + hh - 0.5 * h
    if min_dx <= max_dx:
        dx = max(min_dx, min(max_dx, dx))
    if min_dy <= max_dy:
        dy = max(min_dy, min(max_dy, dy))

    pos_x = round((dx / h) * 100.0, 3)
    pos_y = round((-dy / h) * 100.0, 3)  # FCPXML +Y points UP
    return pos_x, pos_y, scale


def _split_spine_clips_for_pip(
    spine_clips: list[dict],
    pip_intervals: list[tuple[int, int]],
    pip_xform: tuple[float, float, float],
) -> list[dict]:
    """Split V1 spine clips cleanly at PiP cutout start/end boundaries and tag covered sub-clips with `pip_transform`."""
    if not pip_intervals or not spine_clips:
        return spine_clips
    # Merge overlapping PiP intervals
    sorted_iv = sorted((s, e) for s, e in pip_intervals if e > s + 2)
    merged: list[tuple[int, int]] = []
    for s, e in sorted_iv:
        if merged and s <= merged[-1][1] + 2:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    out: list[dict] = []
    for c in spine_clips:
        cs, ce = int(c["start_frame"]), int(c["end_frame"])
        cuts = {cs, ce}
        for ps, pe in merged:
            if cs + 2 < ps < ce - 2:
                cuts.add(ps)
            if cs + 2 < pe < ce - 2:
                cuts.add(pe)
        pts = sorted(cuts)
        for idx in range(len(pts) - 1):
            a, b = pts[idx], pts[idx + 1]
            if b <= a:
                continue
            sub = dict(c)
            sub["start_frame"] = a
            sub["end_frame"] = b
            sub["duration_frames"] = b - a
            if idx > 0:
                sub["index"] = -1  # keep clip markers on first sub-clip only
            mid = 0.5 * (a + b)
            if any(ps - 2 <= mid <= pe + 2 for ps, pe in merged):
                sub["pip_transform"] = pip_xform
            out.append(sub)
    return out


def export_fcpxml(
    video_path: str,
    video_info: dict,
    timeline: dict,
    out_path: str,
    timeline_name: Optional[str] = None,
    mode: str = "rippled",
    units: Optional[list[dict]] = None,
    visuals: Optional[list[dict]] = None,
    prevet_data: Optional[dict] = None,
    music_cfg: Optional[dict] = None,
    ad: Optional[dict] = None,
    placed: Optional[list] = None,
    make_title: Optional[Callable[[list], str]] = None,
    under_title: Optional[list[dict]] = None,
    make_subscribe: Optional[Callable[[dict, list], str]] = None,
) -> str:
    """Export a non-destructive DaVinci Resolve FCPXML v1.9 timeline.

    Modes:
      - 'prevet_multitrack': Pre-Vetted 3-Track timeline (recommended):
                        ALL explicitly rejected dead-space & rejected takes are stripped completely!
                        V1/A1 = approved speech & selected takes (with silent Title Card break)
                        V2/A2 = unreviewed auto-cut safety net + deferred takes
                        V3    = timed visual aids & Auto Title Card (never bridging gaps)
      - 'prevet':     Pre-Vetted Single-Track rippled timeline:
                        ALL rejected dead-space & decided rejected takes are stripped completely!
                        V1/A1 = approved speech & selected takes (with silent Title Card break)
                        V2/A2 = ONLY clusters explicitly sent to V2 (omitted if 0 deferred!)
                        V2/V3 = timed visual aids & Auto Title Card (never bridging gaps)
      - 'rippled':    V1/A1 = closed jump cuts; V2 (lane 1) = timed visual aids (if provided).
      - 'dual_track': Real-time 2-track (or 3-track with visuals) review timeline:
                        V1/A1 = Kept clips at exact raw timecode (with gaps)
                        V2/A2 = Lifted outtakes/silences sitting directly in the gaps
                        V3    = Timed visual aids (slides, Fiscal AI charts, screenshots)

    `ad` = {"path", "seconds", "src_seconds", "after_sec"}: a finished clip that plays on V1/A1 after that second of
    the recording. Ignored in dual_track, which keeps the recording's own timecode.

    `make_subscribe(spot, left_out)` makes the subscribe page for a spot from cc_subscribe.plan, or returns "" for none.
    `make_title(shown)` makes the film reel title over those pictures (cc_title_reel.spans) and returns its file.
    `under_title` is filled with the graphics that had no room left because the title plays there.

    `placed` is filled with where each stretch of speech landed, for the captions and markers:
    {"src", "src_end", "at", "clean"} in seconds. "clean" is its place once the spare clips are deleted.

    Compatible with DaVinci Resolve Free and Studio (17/18/19/20/21).
    """
    abs_video = os.path.abspath(video_path)
    stem = Path(abs_video).stem
    is_dual = (mode == "dual_track")
    is_prevet_mt = (mode == "prevet_multitrack")
    is_prevet = (mode in ("prevet", "prevet_multitrack"))
    # Collect spans to place on V2 (lane 1): deferred takes (both prevet modes) + unreviewed auto-cuts (prevet_multitrack)
    v2_deferred_spans: list[tuple[int, int, str, str]] = []  # (start_f, end_f, label, note)
    fps_num = int(timeline["fps_num"])
    fps_den = int(timeline["fps_den"])
    fps = fps_num / fps_den
    src_frames = _quantize_frame(video_info.get("duration", timeline["raw_duration"]), fps_num, fps_den)
    if is_prevet and prevet_data:
        rejected_take_uids: set[int] = set()
        deferred_uids: set[int] = set()
        for cl in prevet_data.get("take_clusters") or []:
            takes_all = cl.get("takes") or []
            deleted_takes = [t for t in takes_all if t.get("deleted")]
            for dt in deleted_takes:
                rejected_take_uids.update(int(u) for u in (dt.get("unit_ids") or []))
            alt_takes = [t for t in takes_all if (not t.get("checked")) and (not t.get("deleted"))]
            if cl.get("sent_to_v2"):
                if alt_takes:
                    a_s = _quantize_frame(float(alt_takes[0]["start"]), fps_num, fps_den)
                    a_e = min(src_frames, _quantize_frame(float(alt_takes[-1]["end"]), fps_num, fps_den))
                    if a_e > a_s:
                        note = " | ".join(t.get("text", "")[:50] for t in alt_takes)[:120]
                        v2_deferred_spans.append((a_s, a_e, f"Deferred Take: {cl.get('topic','')[:32]}", note))
                        for t in alt_takes:
                            deferred_uids.update(int(u) for u in (t.get("unit_ids") or []))
            else:
                # Explicitly rejected in Take Selector -> strip completely (never clutter Resolve V2!)
                for t in alt_takes:
                    rejected_take_uids.update(int(u) for u in (t.get("unit_ids") or []))

        if is_prevet_mt and units:
            # Put unreviewed auto-cut speech (stumbles/fragments not explicitly rejected) onto V2 safety net
            unrev_cut = [
                u for u in units
                if (not u.get("keep"))
                and u.get("cut_category") not in ("hallucination", "pre_roll")
                and int(u["uid"]) not in rejected_take_uids
                and int(u["uid"]) not in deferred_uids
            ]
            # Group adjacent unreviewed cut units within 0.6s into clean V2 clips
            grp_v2: list[list[dict]] = []
            for cu in unrev_cut:
                if grp_v2 and (float(cu["start"]) - float(grp_v2[-1][-1]["end"])) <= 0.65:
                    grp_v2[-1].append(cu)
                else:
                    grp_v2.append([cu])
            for g in grp_v2:
                gs = _quantize_frame(float(g[0]["start"]), fps_num, fps_den)
                ge = min(src_frames, _quantize_frame(float(g[-1]["end"]), fps_num, fps_den))
                if ge - gs >= max(6, int(round(0.25 * fps))):
                    lbl = (g[0].get("cut_category") or "auto_cut").replace("_", " ").title()
                    note = " ".join(x.get("text", "") for x in g)[:120]
                    v2_deferred_spans.append((gs, ge, f"Auto-Cut ({lbl})", note))

        v2_deferred_spans.sort(key=lambda x: x[0])

    active_visuals = [
        v for v in (visuals or [])
        if v.get("enabled") and v.get("file_path") and os.path.exists(v["file_path"]) and (v.get("end_sec", 0) > v.get("start_sec", 0))
    ]
    sub_visual = next((v for v in active_visuals if v.get("kind") == subscribe.KIND), None)
    active_visuals = [v for v in active_visuals if v.get("kind") != subscribe.KIND]  # it's made below, for the exact cut
    # Detect persistent Title Card so we can bake in a clean silent audio break between intro & body
    tc_visual = next((v for v in active_visuals if v.get("kind") == "title_card"), None)
    tc_gap_sec = 0.0
    tc_split_f: Optional[int] = None
    tc_dur_f = 0
    if tc_visual and not is_dual:
        tc_gap_sec = float(tc_visual.get("gap_sec") if tc_visual.get("gap_sec") is not None else 1.5)
        tc_dur_f = max(int(round(1.5 * fps)), _quantize_frame(float(tc_visual.get("duration_sec") or (tc_visual["end_sec"] - tc_visual["start_sec"])), fps_num, fps_den))
        if tc_visual.get("split_sec") is not None:
            tc_split_f = _quantize_frame(float(tc_visual["split_sec"]), fps_num, fps_den)
        elif tc_visual.get("start_uid") is not None and units:
            su = next((u for u in units if u.get("uid") == int(tc_visual["start_uid"])), None)
            if su:
                tc_split_f = _quantize_frame(float(su["end"]), fps_num, fps_den)
        if tc_split_f is None:
            tc_split_f = _quantize_frame(float(tc_visual["start_sec"]) + min(1.35, float(tc_visual.get("duration_sec") or 3.0) * 0.45), fps_num, fps_den)
    tc_gap_frames = _quantize_frame(tc_gap_sec, fps_num, fps_den) if (tc_visual and tc_gap_sec > 0.05) else 0

    if is_prevet_mt:
        tl_suffix = " (Pre-Vetted Multi-Track)"
    elif is_prevet:
        tl_suffix = " (Pre-Vetted + V2)" if v2_deferred_spans else " (Pre-Vetted Clean)"
    else:
        tl_suffix = " (3-Track Review)" if (is_dual and active_visuals) else (" (2-Track Review)" if is_dual else "")
    tl_name = timeline_name or f"{stem} — Rough Cut{tl_suffix}"

    width = int(video_info.get("width", 1920))
    height = int(video_info.get("height", 1080))
    audio_rate = int(video_info.get("audio_rate", 48000))
    audio_ch = int(video_info.get("audio_channels", 2))
    extra_v2_frames = sum(e - s for s, e, _, _ in v2_deferred_spans)
    tl_frames = src_frames if is_dual else (int(timeline["total_frames"]) + extra_v2_frames + tc_gap_frames)

    file_url = "file://" + urllib.parse.quote(abs_video)
    frame_dur = f"{fps_den}/{fps_num}s"

    fcpxml = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(fcpxml, "resources")

    ET.SubElement(
        resources, "format",
        id="r1",
        name=f"FFVideoFormat{height}p{int(round(fps))}",
        frameDuration=frame_dur,
        width=str(width),
        height=str(height),
    )

    asset_attrs = {
        "id": "r2",
        "name": Path(abs_video).name,
        "start": "0s",
        "duration": _fcpx_time(src_frames, fps_num, fps_den),
        "hasVideo": "1",
        "format": "r1",
    }
    if video_info.get("has_audio", True):
        asset_attrs.update({
            "hasAudio": "1",
            "audioSources": "1",
            "audioChannels": str(audio_ch),
            "audioRate": str(audio_rate),
        })
    asset = ET.SubElement(resources, "asset", **asset_attrs)
    ET.SubElement(asset, "media-rep", kind="original-media", src=file_url)

    # Split video-only (r2v) & audio-only (r2a) aliases for V2/A2 outtakes so DaVinci Resolve
    # strictly locks V1/A1=Kept, V2/A2=Outtakes (lane 1 / -1), V3/A3=Motion (lane 2 / -2), A4=Music (lane -3)!
    src_has_audio = bool(video_info.get("has_audio", True))
    r2v_asset = ET.SubElement(
        resources, "asset",
        id="r2v",
        name=Path(abs_video).name,
        start="0s",
        duration=_fcpx_time(src_frames, fps_num, fps_den),
        hasVideo="1",
        format="r1",
    )
    ET.SubElement(r2v_asset, "media-rep", kind="original-media", src=file_url)
    if src_has_audio:
        r2a_asset = ET.SubElement(
            resources, "asset",
            id="r2a",
            name=Path(abs_video).name,
            start="0s",
            duration=_fcpx_time(src_frames, fps_num, fps_den),
            hasAudio="1",
            audioSources="1",
            audioChannels=str(audio_ch),
            audioRate=str(audio_rate),
        )
        ET.SubElement(r2a_asset, "media-rep", kind="original-media", src=file_url)

    # Register still-image / video-clip <format> and <asset> resources for enabled visual aids.
    # For video clips with audio (motion graphics & animated Title Card), split video-only (V3 lane="2")
    # and audio-only (A3 lane="-2") assets so Resolve NEVER mixes motion SFX onto A2!
    _VIDEO_VIS_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
    img_fmt_ids: dict[tuple, str] = {}
    img_asset_ids: dict[str, tuple[str, bool, Optional[str]]] = {}  # abs_path -> (vid_asset_id, is_video, aud_asset_id)
    res_counter = 3
    for v in active_visuals:
        abs_img = os.path.abspath(v["file_path"])
        if abs_img in img_asset_ids:
            continue
        is_vid = (v.get("media_type") == "video") or abs_img.lower().endswith(_VIDEO_VIS_EXTS)
        iw = int(v.get("width") or width)
        ih = int(v.get("height") or height)
        v_fps_num = int(v.get("fps_num") or fps_num) if is_vid else fps_num
        v_fps_den = int(v.get("fps_den") or fps_den) if is_vid else fps_den
        v_fdur = f"{v_fps_den}/{v_fps_num}s"

        fmt_key = (iw, ih, v_fps_num, v_fps_den, is_vid)
        if (iw, ih) == (width, height) and (not is_vid or (v_fps_num, v_fps_den) == (fps_num, fps_den)):
            fmt_id = "r1"
        elif fmt_key in img_fmt_ids:
            fmt_id = img_fmt_ids[fmt_key]
        else:
            fmt_id = f"r{res_counter}"
            res_counter += 1
            v_fps_val = int(round(v_fps_num / max(1, v_fps_den)))
            ET.SubElement(
                resources, "format",
                id=fmt_id,
                name=(f"FFVideoFormat{ih}p{v_fps_val}" if is_vid else "FFVideoFormatRateUndefined"),
                frameDuration=v_fdur,
                width=str(iw),
                height=str(ih),
            )
            img_fmt_ids[fmt_key] = fmt_id

        aid = f"r{res_counter}"
        res_counter += 1
        aud_aid: Optional[str] = None
        img_url = "file://" + urllib.parse.quote(abs_img)
        if is_vid:
            nat_dur = float(v.get("native_duration_sec") or v.get("duration_sec") or (v["end_sec"] - v["start_sec"]))
            v_frames = max(1, _quantize_frame(nat_dur, v_fps_num, v_fps_den))
            v_dur_str = _fcpx_time(v_frames, v_fps_num, v_fps_den)
            # Video-only asset for V3 (lane="2")
            v_asset = ET.SubElement(
                resources, "asset",
                id=aid,
                name=Path(abs_img).name,
                start="0s",
                duration=v_dur_str,
                hasVideo="1",
                format=fmt_id,
            )
            ET.SubElement(v_asset, "media-rep", kind="original-media", src=img_url)
            # Separate audio-only asset for A3 (lane="-2") when clip has SFX/audio (never for silent title cards)
            if v.get("has_audio") and v.get("kind") != "title_card":
                aud_aid = f"r{res_counter}"
                res_counter += 1
                a_asset = ET.SubElement(
                    resources, "asset",
                    id=aud_aid,
                    name=Path(abs_img).name,
                    start="0s",
                    duration=v_dur_str,
                    hasAudio="1",
                    audioSources="1",
                    audioChannels=str(int(v.get("audio_channels") or 2)),
                    audioRate=str(int(v.get("audio_rate") or 48000)),
                )
                ET.SubElement(a_asset, "media-rep", kind="original-media", src=img_url)
        else:
            v_asset = ET.SubElement(
                resources, "asset",
                id=aid,
                name=Path(abs_img).name,
                start="0s",
                duration="0s",
                hasVideo="1",
                format=fmt_id,
            )
            ET.SubElement(v_asset, "media-rep", kind="original-media", src=img_url)
        img_asset_ids[abs_img] = (aid, is_vid, aud_aid)

    library = ET.SubElement(fcpxml, "library")
    event = ET.SubElement(library, "event", name="ClipCutter Rough Cuts")
    project = ET.SubElement(event, "project", name=tl_name)

    sequence = ET.SubElement(
        project, "sequence",
        format="r1",
        duration=_fcpx_time(tl_frames, fps_num, fps_den),
        tcStart="0s",
        tcFormat="NDF",
        audioLayout="stereo" if audio_ch >= 2 else "mono",
        audioRate=f"{audio_rate // 1000}k" if audio_rate in (44100, 48000, 96000) else "48k",
    )
    spine = ET.SubElement(sequence, "spine")

    # Track spine elements as (element, tl_offset_f, tl_end_f, internal_start_f, is_kept) so we can
    # attach connected V3 visual aids strictly onto kept V1 clips (never bridging over V1 cut gaps,
    # so DaVinci Resolve's Edit -> Delete Gaps always closes 100% of gaps cleanly!).
    spine_index: list[tuple[ET.Element, int, int, int, bool]] = []

    if is_dual:
        kept_spans = []
        for c in sorted(timeline["clips"], key=lambda x: x["start_frame"]):
            s_f, e_f = int(c["start_frame"]), min(src_frames, int(c["end_frame"]))
            if e_f <= s_f:
                continue
            if kept_spans and s_f <= kept_spans[-1][1]:
                kept_spans[-1] = (kept_spans[-1][0], max(kept_spans[-1][1], e_f), kept_spans[-1][2] or c.get("reordered", False))
            else:
                kept_spans.append((s_f, e_f, bool(c.get("reordered", False))))

        def _append_cut_gap(g_start: int, g_end: int):
            g_dur = g_end - g_start
            if g_dur <= 0:
                return
            label, note = _describe_gap_cut(units or [], g_start / fps, g_end / fps)
            gap_el = ET.SubElement(
                spine, "gap",
                name=f"Cut: {label}",
                offset=_fcpx_time(g_start, fps_num, fps_den),
                start="0s",
                duration=_fcpx_time(g_dur, fps_num, fps_den),
            )
            cut_clip = ET.SubElement(
                gap_el, "asset-clip",
                lane="1",
                name=f"{stem} [{label}]",
                ref="r2v",
                offset="0s",
                start=_fcpx_time(g_start, fps_num, fps_den),
                duration=_fcpx_time(g_dur, fps_num, fps_den),
                tcFormat="NDF",
            )
            if src_has_audio:
                ET.SubElement(
                    gap_el, "asset-clip",
                    lane="-1",
                    name=f"{stem} [{label}]",
                    ref="r2a",
                    offset="0s",
                    start=_fcpx_time(g_start, fps_num, fps_den),
                    duration=_fcpx_time(g_dur, fps_num, fps_den),
                    tcFormat="NDF",
                )
            mk_attrs = {
                "start": _fcpx_time(g_start, fps_num, fps_den),
                "duration": frame_dur,
                "value": label,
                "note": note,
            }
            if label in ("Multi-Take Retake", "Abandoned Pass", "Paragraph Retake", "Retake"):
                mk_attrs["completed"] = "0"
            ET.SubElement(cut_clip, "marker", **mk_attrs)
            spine_index.append((gap_el, g_start, g_end, 0, False))

        cursor = 0
        for s_f, e_f, is_reordered in kept_spans:
            if s_f > cursor:
                _append_cut_gap(cursor, s_f)
            clip_el = ET.SubElement(
                spine, "asset-clip",
                name=stem,
                ref="r2",
                offset=_fcpx_time(s_f, fps_num, fps_den),
                start=_fcpx_time(s_f, fps_num, fps_den),
                duration=_fcpx_time(e_f - s_f, fps_num, fps_den),
                tcFormat="NDF",
            )
            # Attach review markers on kept clips that follow a multi-take cluster
            for u in (units or []):
                if u.get("keep") and u.get("review_note"):
                    uf = _quantize_frame(float(u["start"]), fps_num, fps_den)
                    if s_f <= uf < e_f:
                        ET.SubElement(
                            clip_el, "marker",
                            start=_fcpx_time(uf, fps_num, fps_den),
                            duration=frame_dur,
                            value="Check Multi-Take",
                            note=str(u["review_note"])[:120],
                            completed="0",
                        )
            if is_reordered:
                ET.SubElement(
                    clip_el, "marker",
                    start=_fcpx_time(s_f, fps_num, fps_den),
                    duration=frame_dur,
                    value="Re-recorded section (out of script order)",
                    note="In Rippled mode with Match Script Order enabled, this clip moves into script position.",
                )
            spine_index.append((clip_el, s_f, e_f, s_f, True))
            cursor = e_f

        if cursor < src_frames:
            _append_cut_gap(cursor, src_frames)

        # Attach Visual Aids & Motion Graphics onto V2 (lane="1") clipped strictly to kept V1 clips (never bridging outtake gaps!)
        vis_lane = "1"
        kept_spine = [item for item in spine_index if item[4]]
        for v in sorted(active_visuals, key=lambda x: x["start_sec"]):
            vf_s = _quantize_frame(float(v["start_sec"]), fps_num, fps_den)
            vf_e = min(src_frames, _quantize_frame(float(v["end_sec"]), fps_num, fps_den))
            if vf_e <= vf_s:
                continue
            abs_img = os.path.abspath(v["file_path"])
            aid, is_vid, aud_aid = img_asset_ids[abs_img]
            placed_any = False
            for p_el, p_tl_s, p_tl_e, p_int_s, _ in kept_spine:
                ov_s = max(vf_s, p_tl_s)
                ov_e = min(vf_e, p_tl_e)
                if ov_e - ov_s < max(6, int(round(0.25 * fps))):
                    continue
                child_off_f = p_int_s + (ov_s - p_tl_s)
                src_in_f = (ov_s - vf_s) if is_vid else 0
                vis_attrs = {
                    "name": Path(abs_img).stem,
                    "ref": aid,
                    "lane": vis_lane,
                    "offset": _fcpx_time(child_off_f, fps_num, fps_den),
                    "start": _fcpx_time(src_in_f, fps_num, fps_den),
                    "duration": _fcpx_time(ov_e - ov_s, fps_num, fps_den),
                }
                if is_vid:
                    vis_attrs["tcFormat"] = "NDF"
                ET.SubElement(p_el, "asset-clip" if is_vid else "video", **vis_attrs)
                if aud_aid:
                    ET.SubElement(
                        p_el, "asset-clip",
                        name=Path(abs_img).stem,
                        ref=aud_aid,
                        lane="-2",
                        offset=_fcpx_time(child_off_f, fps_num, fps_den),
                        start=_fcpx_time(src_in_f, fps_num, fps_den),
                        duration=_fcpx_time(ov_e - ov_s, fps_num, fps_den),
                        tcFormat="NDF",
                    )
                placed_any = True
            # Fallback if visual fell entirely inside a gap (e.g. manual placement)
            if not placed_any:
                parent = next((item for item in spine_index if item[1] <= vf_s < item[2]), None)
                if parent:
                    p_el, p_tl_s, p_tl_e, p_int_s, p_is_kept = parent
                    child_off_f = p_int_s + (vf_s - p_tl_s)
                    fb_dur = _fcpx_time(min(vf_e, p_tl_e) - vf_s, fps_num, fps_den)
                    # Only lift to V3 (lane="2") if this rare manual fallback landed directly on an outtake gap
                    fb_lane = vis_lane if p_is_kept else "2"
                    vis_attrs = {
                        "name": Path(abs_img).stem,
                        "ref": aid,
                        "lane": fb_lane,
                        "offset": _fcpx_time(child_off_f, fps_num, fps_den),
                        "start": "0s",
                        "duration": fb_dur,
                    }
                    if is_vid:
                        vis_attrs["tcFormat"] = "NDF"
                    ET.SubElement(p_el, "asset-clip" if is_vid else "video", **vis_attrs)
                    if aud_aid:
                        ET.SubElement(
                            p_el, "asset-clip",
                            name=Path(abs_img).stem,
                            ref=aud_aid,
                            lane="-2",
                            offset=_fcpx_time(child_off_f, fps_num, fps_den),
                            start="0s",
                            duration=fb_dur,
                            tcFormat="NDF",
                        )
    else:
        markers_by_clip: dict[int, list[dict]] = {}
        for m in timeline.get("markers", []):
            markers_by_clip.setdefault(m["clip_index"], []).append(m)

        # Build spine: V1 = kept speech (+ silent Title Card Break), V2 (lane="1") = motion graphics/visuals on kept clips (intermingled cleanly with any deferred outtakes inside separate <gap> spans)
        clip_els: list[tuple[dict, ET.Element, int]] = []  # (clip_dict, clip_el, actual_tl_offset_f)
        has_v2_outtakes = bool(v2_deferred_spans or is_prevet_mt)
        vis_lane = "1"
        pending_v2 = list(v2_deferred_spans)
        tl_cursor = 0

        # If an Auto Title Card has a silent intro->body break, split any clip straddling tc_split_f
        spine_clips: list[dict] = []
        for c in timeline["clips"]:
            if (
                tc_visual
                and tc_gap_frames > 0
                and tc_split_f is not None
                and c["start_frame"] + 6 < tc_split_f < c["end_frame"] - 6
            ):
                c1 = dict(c)
                c1["end_frame"] = tc_split_f
                c1["duration_frames"] = tc_split_f - c1["start_frame"]
                c2 = dict(c)
                c2["start_frame"] = tc_split_f
                c2["duration_frames"] = c2["end_frame"] - tc_split_f
                c2["index"] = -1  # markers stay on first half
                spine_clips.append(c1)
                spine_clips.append(c2)
            else:
                spine_clips.append(c)

        # The ad goes between two sentences. Split the clip only when he talks straight on, so no sliver of silence is left.
        ad_after_f = _quantize_frame(float(ad["after_sec"]), fps_num, fps_den) if ad else 0
        for i, c in enumerate(spine_clips if ad else []):
            if c["start_frame"] < ad_after_f < c["end_frame"] and any(
                u.get("keep") and ad_after_f - 2 <= float(u["start"]) * fps_num / fps_den < c["end_frame"] for u in units or []
            ):
                rest = {**c, "start_frame": ad_after_f, "duration_frames": c["end_frame"] - ad_after_f, "index": -1}  # markers stay on the first half
                spine_clips[i:i + 1] = [{**c, "end_frame": ad_after_f, "duration_frames": ad_after_f - c["start_frame"]}, rest]
                break

        # Auto-center V1 presenter inside any PiP cutout window (`pip_*_frame`) via native FCPXML <adjust-transform>
        pip_intervals: list[tuple[int, int]] = []
        for v in active_visuals:
            if tc_visual and v is tc_visual:
                continue
            if _is_pip_cutout_visual(v):
                ps = _quantize_frame(float(v["start_sec"]), fps_num, fps_den)
                pe = _quantize_frame(float(v["end_sec"]), fps_num, fps_den)
                if pe > ps + 4:
                    pip_intervals.append((ps, pe))
        if pip_intervals:
            pip_xform = compute_pip_fcpxml_transform(video_path, width=width, height=height)
            spine_clips = _split_spine_clips_for_pip(spine_clips, pip_intervals, pip_xform)

        before_ad = [i for i, c in enumerate(spine_clips) if ad and c["start_frame"] < ad_after_f]
        ad_insert_after_idx = max(before_ad, key=lambda i: spine_clips[i]["start_frame"]) if before_ad else None

        # Pick the exact intro clip index after which the silent Title Card Break belongs
        tc_insert_after_idx: Optional[int] = None
        if tc_visual and tc_gap_frames > 0 and tc_split_f is not None and spine_clips:
            cands = [idx for idx, c in enumerate(spine_clips) if c["end_frame"] <= tc_split_f + int(0.6 * fps)]
            if cands:
                tc_insert_after_idx = cands[-1]

        spare_f = 0  # length of the spare clips so far

        def _insert_v2_gap(vs: int, ve: int, vlbl: str, vnote: str):
            nonlocal tl_cursor, spare_f
            vdur = ve - vs
            if vdur <= 0:
                return
            gap_el = ET.SubElement(
                spine, "gap",
                name=vlbl,
                offset=_fcpx_time(tl_cursor, fps_num, fps_den),
                start="0s",
                duration=_fcpx_time(vdur, fps_num, fps_den),
            )
            alt_clip = ET.SubElement(
                gap_el, "asset-clip",
                lane="1",
                name=f"{stem} [{vlbl[:24]}]",
                ref="r2v",
                offset="0s",
                start=_fcpx_time(vs, fps_num, fps_den),
                duration=_fcpx_time(vdur, fps_num, fps_den),
                tcFormat="NDF",
            )
            if src_has_audio:
                ET.SubElement(
                    gap_el, "asset-clip",
                    lane="-1",
                    name=f"{stem} [{vlbl[:24]}]",
                    ref="r2a",
                    offset="0s",
                    start=_fcpx_time(vs, fps_num, fps_den),
                    duration=_fcpx_time(vdur, fps_num, fps_den),
                    tcFormat="NDF",
                )
            ET.SubElement(
                alt_clip, "marker",
                start=_fcpx_time(vs, fps_num, fps_den),
                duration=frame_dur,
                value=vlbl,
                note=vnote,
                completed="0",
            )
            tl_cursor += vdur
            spare_f += vdur

        tc_placed_via_break = False
        tc_cover: Optional[tuple[int, int]] = None  # where the film reel title plays
        for c_idx, c in enumerate(spine_clips):
            while pending_v2 and pending_v2[0][1] <= c["start_frame"] + int(0.5 * fps):
                vs, ve, vlbl, vnote = pending_v2.pop(0)
                _insert_v2_gap(vs, ve, vlbl, vnote)

            clip_el = ET.SubElement(
                spine, "asset-clip",
                name=stem,
                ref="r2",
                offset=_fcpx_time(tl_cursor, fps_num, fps_den),
                start=_fcpx_time(c["start_frame"], fps_num, fps_den),
                duration=_fcpx_time(c["duration_frames"], fps_num, fps_den),
                tcFormat="NDF",
            )
            if c.get("pip_transform"):
                px, py, sc = c["pip_transform"]
                ET.SubElement(
                    clip_el, "adjust-transform",
                    position=f"{px:.3f} {py:.3f}",
                    scale=f"{sc:.3f} {sc:.3f}",
                )
            for m in markers_by_clip.get(c["index"], []):
                ET.SubElement(
                    clip_el, "marker",
                    start=_fcpx_time(m["offset_frames"], fps_num, fps_den),
                    duration=frame_dur,
                    value=m["label"],
                    note=m.get("note", ""),
                )
            clip_els.append((c, clip_el, tl_cursor))
            if placed is not None:
                placed.append({"src": c["start_frame"] / fps, "src_end": c["end_frame"] / fps, "at": tl_cursor / fps, "clean": (tl_cursor - spare_f) / fps})
            tl_cursor += c["duration_frames"]

            # Bake in the silent audio break right after the intro transition sentence + anchor Title Card!
            if tc_insert_after_idx is not None and c_idx == tc_insert_after_idx and tc_visual is not None:
                abs_tc = os.path.abspath(tc_visual["file_path"])
                aid_tc, is_vid_tc, aud_aid_tc = img_asset_ids[abs_tc]
                tc_host, tc_host_el, tc_host_at = clip_els[-1]
                want_lead_sec = tc_visual.get("lead_in_sec")
                if want_lead_sec is not None:
                    lead_in_f = min(
                        _quantize_frame(float(want_lead_sec), fps_num, fps_den),
                        max(0, tc_dur_f - int(round(0.35 * fps))),
                        max(0, c["duration_frames"] - 2),
                    )
                else:
                    lead_in_f = min(
                        int(round(1.35 * fps)),
                        max(0, tc_dur_f - tc_gap_frames),
                        max(0, c["duration_frames"] - 2),
                    )
                if make_title and tc_visual.get("reel"):
                    # It covers the end of the hook while the voice goes on, so its middle picture has to show what is under it.
                    # It may start in an earlier clip, but never across a spare clip.
                    run_at = tl_cursor
                    for hc, _hel, h_at in reversed(clip_els):
                        if h_at + hc["duration_frames"] != run_at:
                            break
                        run_at = h_at
                    lead_in_f = min(_quantize_frame(float(want_lead_sec or 0), fps_num, fps_den), tl_cursor - run_at)
                    tc_gap_frames = max(1, tc_dur_f - lead_in_f + _quantize_frame(0.1, fps_num, fps_den))
                    tc_at = tl_cursor - lead_in_f
                    tc_host, tc_host_el, tc_host_at = next(t for t in reversed(clip_els) if t[2] <= tc_at)
                    tc_cover = (tc_at, tl_cursor + tc_gap_frames)
                    abs_tc = os.path.abspath(make_title(title_reel.spans(
                        [(hc["start_frame"], hc["end_frame"], h_at) for hc, _hel, h_at in clip_els], tc_at, fps)))
                    tc_asset = next(a for a in resources.iter("asset") if a.get("id") == aid_tc)
                    tc_asset.set("name", Path(abs_tc).name)
                    tc_asset.find("media-rep").set("src", "file://" + urllib.parse.quote(abs_tc))
                gap_el = ET.SubElement(
                    spine, "gap",
                    name="Title Card Break (No Audio)",
                    offset=_fcpx_time(tl_cursor, fps_num, fps_den),
                    start="0s",
                    duration=_fcpx_time(tc_gap_frames, fps_num, fps_den),
                )
                if lead_in_f > 0:
                    tc_anchor_el = tc_host_el
                    tc_child_off = tc_host["start_frame"] + tl_cursor - lead_in_f - tc_host_at
                else:
                    tc_anchor_el = gap_el
                    tc_child_off = 0
                tc_dur_str = _fcpx_time(tc_dur_f, fps_num, fps_den)
                tc_aud_lane = "-2" if has_v2_outtakes else "-1"
                tc_attrs = {
                    "name": Path(abs_tc).stem,
                    "ref": aid_tc,
                    "lane": vis_lane,
                    "offset": _fcpx_time(tc_child_off, fps_num, fps_den),
                    "start": "0s",
                    "duration": tc_dur_str,
                }
                if is_vid_tc:
                    tc_attrs["tcFormat"] = "NDF"
                ET.SubElement(tc_anchor_el, "asset-clip" if is_vid_tc else "video", **tc_attrs)
                if aud_aid_tc:
                    ET.SubElement(
                        tc_anchor_el, "asset-clip",
                        name=Path(abs_tc).stem,
                        ref=aud_aid_tc,
                        lane=tc_aud_lane,
                        offset=_fcpx_time(tc_child_off, fps_num, fps_den),
                        start="0s",
                        duration=tc_dur_str,
                        tcFormat="NDF",
                    )
                tl_cursor += tc_gap_frames
                tc_placed_via_break = True

            if ad_insert_after_idx is not None and c_idx == ad_insert_after_idx:
                ad_src_f = _quantize_frame(float(ad.get("src_seconds") or 0), fps_num, fps_den)
                ad_dur_f = max(1, _quantize_frame(float(ad["seconds"]), fps_num, fps_den))
                ad_asset = ET.SubElement(
                    resources, "asset", id="r_ad", name=Path(ad["path"]).name, start="0s",
                    duration=_fcpx_time(ad_src_f + ad_dur_f, fps_num, fps_den), hasVideo="1", format="r1",
                    hasAudio="1", audioSources="1", audioChannels="2", audioRate="48000",
                )
                ET.SubElement(ad_asset, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(ad["path"]))
                ET.SubElement(
                    spine, "asset-clip", name=Path(ad["path"]).stem, ref="r_ad",
                    offset=_fcpx_time(tl_cursor, fps_num, fps_den), start=_fcpx_time(ad_src_f, fps_num, fps_den),
                    duration=_fcpx_time(ad_dur_f, fps_num, fps_den), tcFormat="NDF",
                )
                tl_cursor += ad_dur_f

        for vs, ve, vlbl, vnote in pending_v2:
            _insert_v2_gap(vs, ve, vlbl, vnote)

        # Keep exact sequence duration matching the built spine
        sequence.set("duration", _fcpx_time(max(1, tl_cursor), fps_num, fps_den))

        # Build contiguous kept-speech runs across clip_els so visuals can align/extend cleanly
        # to V1 jump cuts without EVER crossing into a V2 outtake <gap> or Title Card break.
        clip_runs: list[tuple[int, int, list[tuple[int, int]]]] = []  # (run_start, run_end, [(cut_tl, clip_idx), ...])
        clip_to_run: dict[int, int] = {}
        for c_idx, (hc, _hel, h_tl_off) in enumerate(clip_els):
            c_end = h_tl_off + hc["duration_frames"]
            if not clip_runs or h_tl_off != clip_runs[-1][1]:
                clip_runs.append((h_tl_off, c_end, [(h_tl_off, c_idx)]))
            else:
                rs, _re, r_cuts = clip_runs[-1]
                r_cuts.append((h_tl_off, c_idx))
                clip_runs[-1] = (rs, c_end, r_cuts)
            clip_to_run[c_idx] = len(clip_runs) - 1

        # Map remaining visual aids onto V2 in post-cut coordinates.
        # Match by MAXIMUM frame overlap across [vf_s, vf_e] so cues starting 1-2 frames before
        # a trimmed clip's start_frame snap cleanly into that clip instead of dropping or flashing 0.03s!
        mapped_vis = []
        for v in sorted(active_visuals, key=lambda x: x["start_sec"]):
            if tc_placed_via_break and v is tc_visual:
                continue
            vf_s = _quantize_frame(float(v["start_sec"]), fps_num, fps_den)
            vf_e = _quantize_frame(float(v["end_sec"]), fps_num, fps_den)
            dur_f = max(int(round(1.5 * fps)), vf_e - vf_s)
            vf_e_eff = max(vf_e, vf_s + dur_f)

            # 1. Best positive overlap between [vf_s, vf_e_eff] and any kept spine clip
            best_host = None
            best_ov = 0
            for trio in clip_els:
                hc = trio[0]
                ov = min(vf_e_eff, hc["end_frame"]) - max(vf_s, hc["start_frame"])
                if ov > best_ov:
                    best_ov = ov
                    best_host = trio

            # 2. Fallback: if anchored inside a tiny cut pause just before a kept clip, snap forward
            if best_host is None:
                fwd = [
                    trio for trio in clip_els
                    if 0 <= (trio[0]["start_frame"] - vf_s) <= int(2.5 * fps)
                ]
                if fwd:
                    best_host = min(fwd, key=lambda t: t[0]["start_frame"] - vf_s)
            # 3. Last-resort fallback: nearest clip with >= 1.0s remaining before its end
            if best_host is None:
                near = [
                    trio for trio in clip_els
                    if abs(trio[0]["end_frame"] - vf_s) <= int(1.5 * fps)
                    and (trio[0]["end_frame"] - max(trio[0]["start_frame"], vf_s)) >= int(1.0 * fps)
                ]
                if near:
                    best_host = min(near, key=lambda t: abs(t[0]["end_frame"] - vf_s))
            if best_host is None:
                continue

            hc, h_el, h_tl_off = best_host
            host_idx = clip_els.index(best_host)
            run_idx = clip_to_run[host_idx]
            _run_start, run_end, _r_cuts = clip_runs[run_idx]
            clamped_src = max(hc["start_frame"], min(hc["end_frame"] - 1, vf_s))
            tl_pos = h_tl_off + (clamped_src - hc["start_frame"])

            abs_v_path = os.path.abspath(v["file_path"])
            _aid_chk, is_vid_v, _aud_chk = img_asset_ids[abs_v_path]
            nat_max_f: Optional[int] = None
            if is_vid_v:
                nat_dur_v = float(v.get("native_duration_sec") or v.get("duration_sec") or (v["end_sec"] - v["start_sec"]))
                nat_max_f = max(1, _quantize_frame(nat_dur_v, fps_num, fps_den))

            # Clamp within the current contiguous kept-speech run (never bridging into a V2 outtake <gap>)
            max_dur = max(1, run_end - tl_pos)
            if nat_max_f is not None:
                max_dur = min(max_dur, nat_max_f)
            init_dur_f = max(1, min(dur_f, max_dur))
            mapped_vis.append({
                "v": v, "hc": hc, "h_el": h_el,
                "host_idx": host_idx,
                "run_idx": run_idx,
                "tl_pos": tl_pos,
                "dur_f": init_dur_f,
                "orig_dur_f": init_dur_f,
                "nat_max_f": nat_max_f,
                "child_off_f": clamped_src,
                "is_pip": _is_pip_cutout_visual(v),
            })

        # Smart V1 Cut-Boundary Snapping (2.0s window for BOTH Start & End):
        # Pass 1 (Start Snap): If a non-PiP graphic starts within 0..2.0s AFTER a V1 cut inside the same
        # contiguous speech run (never snapping back to 00:00), pull its start flush onto the cut so it
        # masks the jump cut automatically instead of popping in a second or two late.
        mapped_vis.sort(key=lambda x: x["tl_pos"])
        cut_snap_window_f = int(round(2.0 * fps))
        for idx_m, item in enumerate(mapped_vis):
            if item.get("is_pip"):
                continue
            run_idx = int(item.get("run_idx", -1))
            if run_idx < 0 or run_idx >= len(clip_runs):
                continue
            _rs, run_end, r_cuts = clip_runs[run_idx]
            cur_pos = item["tl_pos"]
            # Find nearest preceding V1 cut (cut_tl > 0) within 2.0s before cur_pos
            prev_cuts = [(cut_tl, c_idx) for cut_tl, c_idx in r_cuts if cut_tl > 0 and 0 < (cur_pos - cut_tl) <= cut_snap_window_f]
            if not prev_cuts:
                continue
            snap_cut_tl, snap_c_idx = max(prev_cuts, key=lambda x: x[0])
            # Never collide with the previous visual
            if idx_m > 0:
                prev_vis_end = mapped_vis[idx_m - 1]["tl_pos"] + mapped_vis[idx_m - 1]["dur_f"]
                if snap_cut_tl < prev_vis_end + 2:
                    continue
            shift_f = cur_pos - snap_cut_tl
            new_dur_f = item["dur_f"] + shift_f
            max_allowed = run_end - snap_cut_tl
            if item["nat_max_f"] is not None:
                max_allowed = min(max_allowed, item["nat_max_f"])
            new_dur_f = max(1, min(new_dur_f, max_allowed))
            snap_c, snap_el, _snap_off = clip_els[snap_c_idx]
            item["hc"] = snap_c
            item["h_el"] = snap_el
            item["host_idx"] = snap_c_idx
            item["child_off_f"] = snap_c["start_frame"]
            item["tl_pos"] = snap_cut_tl
            item["dur_f"] = new_dur_f

        # Pass 2 (End Snap): If a non-PiP graphic ends within 2.0s of a V1 cut inside the same contiguous run,
        # prefer extending cleanly forward to that cut (using the frozen tail handle) so it exits right on the cut;
        # otherwise trim slightly earlier onto a cut right before its end if it keeps >= 3.0s & >= 70% of duration.
        mapped_vis.sort(key=lambda x: x["tl_pos"])
        min_trim_dur_f = int(round(3.0 * fps))
        for idx_m, item in enumerate(mapped_vis):
            if item.get("is_pip"):
                continue
            run_idx = int(item.get("run_idx", -1))
            if run_idx < 0 or run_idx >= len(clip_runs):
                continue
            _rs, run_end, r_cuts = clip_runs[run_idx]
            cur_pos = item["tl_pos"]
            cur_end = cur_pos + item["dur_f"]
            next_limit = (mapped_vis[idx_m + 1]["tl_pos"] - 2) if idx_m + 1 < len(mapped_vis) else run_end
            hard_max_end = min(run_end, next_limit)
            if item["nat_max_f"] is not None:
                hard_max_end = min(hard_max_end, cur_pos + item["nat_max_f"])

            end_boundaries = [cut_tl for cut_tl, _ in r_cuts if cut_tl > cur_pos] + [run_end]
            # 2a. Prefer extending end forward onto a V1 cut within 0..2.0s after cur_end
            fwd_cuts = [b for b in end_boundaries if 0 < (b - cur_end) <= cut_snap_window_f and b <= hard_max_end]
            if fwd_cuts:
                snap_end = min(fwd_cuts)
                item["dur_f"] = max(1, snap_end - cur_pos)
                continue
            # 2b. Otherwise, trim end slightly back onto a V1 cut within 0..2.0s before cur_end (safely)
            min_keep_f = max(min_trim_dur_f, int(round(0.70 * item["orig_dur_f"])))
            bwd_cuts = [b for b in end_boundaries if 0 < (cur_end - b) <= cut_snap_window_f and (b - cur_pos) >= min_keep_f]
            if bwd_cuts:
                snap_end = max(bwd_cuts)
                item["dur_f"] = max(1, snap_end - cur_pos)

        # Prevent consecutive visuals from overlapping
        mapped_vis.sort(key=lambda x: x["tl_pos"])
        for i in range(len(mapped_vis) - 1):
            gap_f = mapped_vis[i + 1]["tl_pos"] - mapped_vis[i]["tl_pos"]
            if gap_f > 0 and mapped_vis[i]["dur_f"] > gap_f - 2:
                mapped_vis[i]["dur_f"] = max(1, gap_f - 2)

        # Nothing plays over the title: a graphic before it ends sooner, one that would start under it is left out
        if tc_cover:
            for x in list(mapped_vis):
                if x["tl_pos"] >= tc_cover[1] or x["tl_pos"] + x["dur_f"] <= tc_cover[0]:
                    continue
                x["dur_f"] = tc_cover[0] - 2 - x["tl_pos"]
                if x["dur_f"] < int(round(1.5 * fps)):
                    mapped_vis.remove(x)
                    if under_title is not None:
                        under_title.append(x["v"])

        # The subscribe page shows this very video, so it's made for the pictures it covers, and nothing plays over it
        if sub_visual and make_subscribe:
            runs = [(a, b) for a, b, _ in clip_runs]
            spot = subscribe.plan([(c["start_frame"], c["start_frame"] + c["duration_frames"], off) for c, _, off in clip_els],
                                  runs, fps, float(sub_visual["sub_sec"]), float(sub_visual["bell_sec"]))
            host = lambda f: next(t for t in clip_els if t[2] <= f < t[2] + t[0]["duration_frames"])  # noqa: E731
            trial = [dict(x) for x in mapped_vis]
            left_out = [] if spot.get("error") else subscribe.make_room(trial, spot["start"], spot["start"] + spot["frames"], fps, runs)
            page = make_subscribe(spot, [x["v"] for x in left_out])
            if page and not spot.get("error"):
                mapped_vis = trial
                for x in mapped_vis:
                    if x.pop("waits", False):
                        hc, x["h_el"], off = host(x["tl_pos"])
                        x["child_off_f"] = hc["start_frame"] + x["tl_pos"] - off
                ET.SubElement(resources, "format", id="r_sub_format", name="FFVideoFormat1080p30", frameDuration="1/30s", width="1920", height="1080")
                asset = ET.SubElement(resources, "asset", id="r_sub", name=Path(page).name, start="0s",
                                      duration=_fcpx_time(spot["count"], 30, 1), hasVideo="1", format="r_sub_format")
                ET.SubElement(asset, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(os.path.abspath(page)))
                hc, h_el, off = host(spot["start"])
                ET.SubElement(h_el, "asset-clip", name=Path(page).stem, ref="r_sub", lane=vis_lane, tcFormat="NDF", start="0s",
                              offset=_fcpx_time(hc["start_frame"] + spot["start"] - off, fps_num, fps_den),
                              duration=_fcpx_time(spot["frames"], fps_num, fps_den))

        vis_aud_lane = "-2" if has_v2_outtakes else "-1"
        for item in mapped_vis:
            abs_img = os.path.abspath(item["v"]["file_path"])
            aid, is_vid, aud_aid = img_asset_ids[abs_img]
            vis_off_str = _fcpx_time(item["child_off_f"], fps_num, fps_den)
            vis_dur_str = _fcpx_time(item["dur_f"], fps_num, fps_den)
            vis_attrs = {
                "name": Path(abs_img).stem,
                "ref": aid,
                "lane": vis_lane,
                "offset": vis_off_str,
                "start": "0s",
                "duration": vis_dur_str,
            }
            if is_vid:
                vis_attrs["tcFormat"] = "NDF"
            ET.SubElement(item["h_el"], "asset-clip" if is_vid else "video", **vis_attrs)
            if aud_aid:
                ET.SubElement(
                    item["h_el"], "asset-clip",
                    name=Path(abs_img).stem,
                    ref=aud_aid,
                    lane=vis_aud_lane,
                    offset=vis_off_str,
                    start="0s",
                    duration=vis_dur_str,
                    tcFormat="NDF",
                )

        # Optional Background Music Bed on dedicated audio lane (1-click removable!)
        music_lane = "-3" if has_v2_outtakes else "-2"
        m_cfg = music_cfg or {}
        m_mode = (m_cfg.get("mode") or "off").strip().lower()
        m_path = (m_cfg.get("path") or "").strip()
        if m_mode in ("hook_only", "full") and m_path and os.path.isfile(m_path) and clip_els:
            abs_music = os.path.abspath(m_path)
            m_dur_sec = 75.0
            try:
                mp = subprocess.run(
                    ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", abs_music],
                    capture_output=True, text=True, timeout=5,
                )
                if mp.returncode == 0 and mp.stdout.strip():
                    m_dur_sec = max(5.0, float(mp.stdout.strip()))
            except Exception:
                pass
            m_dur_f = _quantize_frame(m_dur_sec, fps_num, fps_den)
            m_aid = f"r{res_counter}"
            res_counter += 1
            m_asset = ET.SubElement(
                resources, "asset",
                id=m_aid,
                name=Path(abs_music).name,
                start="0s",
                duration=_fcpx_time(m_dur_f, fps_num, fps_den),
                hasAudio="1",
                audioSources="1",
                audioChannels="2",
                audioRate="48000",
            )
            ET.SubElement(m_asset, "media-rep", kind="original-media", src="file://" + urllib.parse.quote(abs_music))
            # Determine target music coverage on timeline
            if m_mode == "hook_only":
                hook_cap = _quantize_frame(62.0, fps_num, fps_den)
                if tc_insert_after_idx is not None and tc_insert_after_idx < len(clip_els):
                    tc_c, _, tc_tl_off = clip_els[tc_insert_after_idx]
                    hook_cap = min(hook_cap, tc_tl_off + tc_c["duration_frames"])
                target_f = min(tl_cursor, max(_quantize_frame(15.0, fps_num, fps_den), hook_cap))
            else:
                target_f = tl_cursor

            gain_db = float(m_cfg.get("gain_db", -26.0))
            first_c, first_el, first_tl_off = clip_els[0]
            placed_m = 0
            while placed_m < target_f:
                seg_f = min(m_dur_f, target_f - placed_m)
                if seg_f < int(fps):
                    break
                m_clip = ET.SubElement(
                    first_el, "asset-clip",
                    name=f"Music: {Path(abs_music).stem}",
                    ref=m_aid,
                    lane=music_lane,
                    offset=_fcpx_time(first_c["start_frame"] + placed_m, fps_num, fps_den),
                    start="0s",
                    duration=_fcpx_time(seg_f, fps_num, fps_den),
                    tcFormat="NDF",
                )
                ET.SubElement(m_clip, "adjust-volume", amount=f"{gain_db:.1f}dB")
                placed_m += seg_f

    ET.indent(fcpxml, space="  ")
    xml_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n' + ET.tostring(fcpxml, encoding="utf-8")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(xml_bytes)
    return out_path


def _fmt_srt_time(sec: float) -> str:
    total_ms = int(round(max(0.0, float(sec)) * 1000))
    sec_whole, ms = divmod(total_ms, 1000)
    m_whole, s = divmod(sec_whole, 60)
    h, m = divmod(m_whole, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _placements(timeline: dict, placed: Optional[list]) -> list[dict]:
    """Stretches of speech in timeline order. Splits that play straight through count as one, so no word is cut in half."""
    rows = placed or [{"src": float(c["src_start"]), "src_end": float(c["src_end"]), "at": float(c["tl_start"]), "clean": float(c["tl_start"])}
                      for c in timeline.get("clips") or []]
    out: list[dict] = []
    for r in sorted(rows, key=lambda r: r["at"]):
        p = out[-1] if out else None
        if p and abs(p["src_end"] - r["src"]) < 0.002 and abs(p["at"] + p["src_end"] - p["src"] - r["at"]) < 0.002:
            p["src_end"] = r["src_end"]
        else:
            out.append(dict(r))
    return out


def export_srt(units: list[dict], timeline: dict, out_path: str, max_chars: int = 44, placed: Optional[list] = None, clean: bool = False) -> str:
    """Synced .srt captions. `placed` (from export_fcpxml) makes them match the timeline as it opens in Resolve;
    with `clean` they match it once the spare clips are deleted."""
    rows, at = _placements(timeline, placed), "clean" if clean else "at"
    uid_map = {u["uid"]: u for u in units}
    mapped_words = []
    for uid in dict.fromkeys(uid for c in timeline["clips"] for uid in c["unit_ids"]):
        for w in (uid_map.get(uid) or {}).get("words") or []:
            ws, we, txt = float(w["start"]), float(w["end"]), (w.get("word") or "").strip()
            r = max(rows, key=lambda r: min(we, r["src_end"]) - max(ws, r["src"]), default=None)
            if txt and r and min(we, r["src_end"]) > max(ws, r["src"]):
                mapped_words.append({"word": txt, "start": r[at] + max(0.0, ws - r["src"]), "end": r[at] + min(r["src_end"] - r["src"], max(0.05, we - r["src"]))})
    mapped_words.sort(key=lambda w: w["start"])

    # Group into crisp subtitle cues (<= max_chars or <= 3.5s or sentence end)
    cues = []
    cur: list[dict] = []
    cur_len = 0
    for w in mapped_words:
        wlen = len(w["word"]) + (1 if cur else 0)
        too_long = cur and (cur_len + wlen > max_chars or (w["end"] - cur[0]["start"]) > 3.8 or (w["start"] - cur[-1]["end"]) > 0.9)
        if too_long:
            cues.append(cur)
            cur = []
            cur_len = 0
        cur.append(w)
        cur_len += len(w["word"]) + 1
        if w["word"].endswith((".", "?", "!")) and cur_len >= 18:
            cues.append(cur)
            cur = []
            cur_len = 0
    if cur:
        cues.append(cur)

    lines = []
    for idx, cue in enumerate(cues, start=1):
        t0 = _fmt_srt_time(cue[0]["start"])
        t1 = _fmt_srt_time(max(cue[-1]["end"], cue[0]["start"] + 0.35))
        txt = " ".join(x["word"] for x in cue)
        lines.append(f"{idx}\n{t0} --> {t1}\n{txt}\n")

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out_path


def extract_prevet_data(
    units: list[dict],
    db: Optional[np.ndarray],
    audio_stats: dict,
    duration: float,
    min_silence_ms: int = 720,
    ai_repeat_clusters: Optional[list[dict]] = None,
) -> dict:
    """Build Pre-Vet Studio data from analyzed units + 10ms RMS dB audio envelope.

    Returns:
      - dead_spaces   : pure silent gaps (>= min_silence_ms) between adjacent kept units,
                        each with 48 real normalized waveform bars + spike detection
      - take_clusters : focused 1-by-1 multi-take decision cards (each with 2-5 takes,
                        is_last + is_recommended badges, multi-select checked state,
                        and before/after transcript context)
      - preroll_sec   : auto-trimmed opening pre-roll seconds
      - auto_stumbles : count & seconds of trivial <0.6s noise/hallucination cuts
    """
    min_sil = max(0.35, min_silence_ms / 1000.0)
    thresh_db = float(audio_stats.get("energy_thresh_db", -36.0))
    noise_floor = float(audio_stats.get("noise_floor_db", -58.0))
    speech_lvl = float(audio_stats.get("speech_level_db", -18.0))
    dyn_range = max(14.0, speech_lvl - noise_floor)
    n_db = len(db) if (db is not None and len(db) > 0) else 0

    def _sample_wave(t0: float, t1: float, n_bars: int = 48) -> tuple[list[float], bool, float, float]:
        """Extract n_bars normalized amplitudes [0.03..1.0] + detect interior spikes."""
        w_start = max(0.0, t0 - 0.15)
        w_end = min(duration, t1 + 0.15)
        span = max(0.1, w_end - w_start)
        if n_db == 0:
            return [0.06] * n_bars, False, round((t0 + t1) * 0.5, 2), noise_floor
        bars = []
        peak_db = -90.0
        peak_sec = (t0 + t1) * 0.5
        for k in range(n_bars):
            bs = w_start + (k / n_bars) * span
            be = w_start + ((k + 1) / n_bars) * span
            i0 = max(0, min(n_db - 1, int(bs * 100)))
            i1 = max(i0 + 1, min(n_db, int(math.ceil(be * 100))))
            val_db = float(np.max(db[i0:i1]))
            norm = max(0.03, min(1.0, (val_db - noise_floor) / dyn_range))
            bars.append(round(norm, 3))
            # Check interior bars (skip the 0.15s speech edges at far left/right)
            if 4 <= k <= n_bars - 5 and val_db > peak_db:
                peak_db = val_db
                peak_sec = (bs + be) * 0.5
        # Spike if interior energy clearly rises above silence threshold or >0.34 normalized
        has_spike = bool(peak_db > (thresh_db + 2.5) and ((peak_db - noise_floor) / dyn_range) > 0.34)
        return bars, has_spike, round(peak_sec, 2), round(peak_db, 1)

    # Helper: strict definition of a genuine competing Take (not gibberish / mid-word cutoff)
    def _is_real_take_text(txt: str, dur: float) -> bool:
        s = (txt or "").strip()
        if not s or dur < 2.0:
            return False
        # Reject mid-word cutoffs ("He wrote in an -", "IT'S -") and trailing ellipses ("And this is like...")
        if s.endswith(("-", "–", "—", "...", "…")):
            return False
        toks = normalize_text(s)
        # Must have at least 5 spoken words and >=2 non-stopword content words
        content_w = [t for t in toks if t not in STOPWORDS and len(t) >= 2]
        return len(toks) >= 5 and len(content_w) >= 2

    def _has_comparable_length(dur_a: float, dur_b: float) -> bool:
        """Competing takes must be relatively similar in length (shorter >= 45% of longer)."""
        hi = max(dur_a, dur_b, 0.1)
        lo = min(dur_a, dur_b)
        return (lo / hi) >= 0.45

    def _ordered_word_overlap(txt_a: str, txt_b: str) -> tuple[int, int]:
        """Return (ordered_matching_words, ordered_matching_semantic_words) between two spoken takes."""
        ta = normalize_text(txt_a)
        tb = normalize_text(txt_b)
        if not ta or not tb:
            return 0, 0
        sm = SequenceMatcher(None, ta, tb, autojunk=False)
        tot = 0
        sem = 0
        for bl in sm.get_matching_blocks():
            for k in range(bl.size):
                w = ta[bl.a + k]
                tot += 1
                if w not in STOPWORDS and w not in _FRAME_WORDS and len(w) >= 2:
                    sem += 1
        return tot, sem

    def _shares_take_intent(cand_u_list: list[dict], ref_u_list: list[dict]) -> bool:
        """True if cand is genuinely another take of ref (not a continuation / second half of a statement)."""
        # Verify AI-flagged retake units aren't accidentally mislabeled as opening pre-roll if preceded by kept speech
        if any(
            (u.get("cut_reason") or "").startswith(("AI retake", "AI repeat audit"))
            for u in cand_u_list
        ):
            return True
        cand_txt = " ".join(u["text"] for u in cand_u_list).strip()
        ref_txt = " ".join(u["text"] for u in ref_u_list).strip()
        # Chronological order for continuation check
        c_start = float(cand_u_list[0]["start"])
        r_start = float(ref_u_list[0]["start"])
        if c_start <= r_start:
            gap_s = max(0.0, r_start - float(cand_u_list[-1]["end"]))
            if _is_sequential_continuation(cand_txt, ref_txt, gap_s):
                return False
        else:
            gap_s = max(0.0, c_start - float(ref_u_list[-1]["end"]))
            if _is_sequential_continuation(ref_txt, cand_txt, gap_s):
                return False

        ta = normalize_text(cand_txt)
        tb = normalize_text(ref_txt)
        ord_w, ord_sem = _ordered_word_overlap(cand_txt, ref_txt)
        sem_shared, sem_jacc, sem_cov = _semantic_overlap_stats(ta, tb)

        # 1. Strong ordered semantic overlap (never stopword-only matches!)
        if ord_sem >= 3:
            return True
        if ord_sem >= 2 and (sem_jacc >= 0.28 or sem_cov >= 0.45):
            return True

        # 2. Matching opening clause (first 5 words share >=2 semantic words -> classic restarted sentence)
        open_a = set(_semantic_tokens(ta[:5]))
        open_b = set(_semantic_tokens(tb[:5]))
        if open_a and open_b:
            open_shared = sum(1 for a in open_a if any(_tok_sim(a, b) >= 0.80 for b in open_b))
            if open_shared >= 2:
                return True

        # 3. Same aligned script sentence ONLY when semantic overlap confirms retake (not two clauses!)
        c_sids = {u.get("sid") for u in cand_u_list if u.get("sid") is not None}
        r_sids = {u.get("sid") for u in ref_u_list if u.get("sid") is not None}
        if c_sids and (c_sids & r_sids):
            if sem_shared >= 2 and (sem_jacc >= 0.28 or sem_cov >= 0.45):
                return True

        # 4. High overall semantic overlap (paraphrased retake with reordered words)
        if sem_shared >= 3 and (sem_jacc >= 0.34 or sem_cov >= 0.55):
            return True

        return False

    # 1. Dead Space Gaps (ONLY genuinely silent stretches >= min_sil between consecutive kept units — NEVER loud speech!)
    dead_spaces = []
    for i in range(len(units) - 1):
        a, b = units[i], units[i + 1]
        if a.get("keep") and b.get("keep"):
            gap_s = float(a["end"])
            gap_e = float(b["start"])
            gap_dur = gap_e - gap_s
            if gap_dur >= min_sil:
                q_dur, q_s, q_e = _longest_quiet_span(db, gap_s, gap_e, thresh_db)
                if q_dur < min_sil:
                    # Audio inside this transcript gap is actually talking (Whisper timestamp drift) — skip!
                    continue
                # Tighten display span to the actual silent window so waveforms aren't cluttered with adjacent talking
                ds_s = max(gap_s, q_s)
                ds_e = min(gap_e, q_e)
                ds_dur = max(q_dur, ds_e - ds_s)
                wave, has_spike, spike_sec, peak_db = _sample_wave(ds_s, ds_e, 48)
                dead_spaces.append({
                    "id": f"s{len(dead_spaces) + 1}",
                    "kind": "silence",
                    "unit_ids": [],
                    "start": round(ds_s, 3),
                    "end": round(ds_e, 3),
                    "dur": round(ds_dur, 2),
                    "has_spike": has_spike,
                    "spike_sec": spike_sec,
                    "peak_db": peak_db,
                    "action": "delete",
                    "wave": wave,
                    "label": "Dead space",
                    "before_text": a["text"][-55:],
                    "after_text": b["text"][:55],
                })

    # 2. Multi-Take Clusters (grouped cut attempts + complete winning kept delivery)
    take_clusters = []
    preroll_sec = 0.0
    preroll_uids: list[int] = []
    auto_stumble_count = 0
    auto_stumble_sec = 0.0

    # Find first real kept unit (>=1.2s or >=3 words, skipping any stray 0.3-0.8s artifact!)
    first_kept_idx = next(
        (
            idx for idx, u in enumerate(units)
            if u.get("keep") and (
                (float(u["end"]) - float(u["start"])) >= 1.2
                or len(u["text"].split()) >= 4
            )
        ),
        next((idx for idx, u in enumerate(units) if u.get("keep")), len(units)),
    )
    if first_kept_idx > 0 and first_kept_idx < len(units):
        pre_units = units[:first_kept_idx]
        preroll_uids = [u["uid"] for u in pre_units]
        preroll_sec = round(float(units[first_kept_idx]["start"]), 1)
        # Merge any short immediate continuation of the opening sentence so Final Intro is always a full thought
        open_grp = [units[first_kept_idx]]
        k_o = first_kept_idx + 1
        while (
            k_o < len(units)
            and units[k_o].get("keep")
            and (float(units[k_o]["start"]) - float(open_grp[-1]["end"])) < 0.65
            and (float(open_grp[-1]["end"]) - float(open_grp[0]["start"])) < 3.5
        ):
            open_grp.append(units[k_o])
            k_o += 1

        if preroll_sec >= 2.5:
            pre_preview = " ".join(u["text"] for u in pre_units[:4])[:140]
            open_txt = " ".join(u["text"] for u in open_grp).strip()
            take_clusters.append({
                "id": "k_intro",
                "time_sec": round(float(open_grp[0]["start"]), 2),
                "topic": "Opening Pre-Roll / Intro Start",
                "before_text": "Start of raw recording (0:00)",
                "after_text": units[k_o]["text"][:100] if k_o < len(units) else "",
                "decided": False,
                "sent_to_v2": False,
                "active_tab": 1,
                "is_preroll": True,
                "takes": [
                    {
                        "id": "t1",
                        "label": f"Earlier Intro ({len(pre_units)} clips)",
                        "unit_ids": preroll_uids,
                        "start": round(float(pre_units[0]["start"]), 3),
                        "end": round(float(pre_units[-1]["end"]), 3),
                        "dur": round(max(0.1, float(pre_units[-1]["end"]) - float(pre_units[0]["start"])), 1),
                        "text": pre_preview + ("…" if len(pre_units) > 4 else ""),
                        "is_last": False,
                        "is_recommended": False,
                        "checked": False,
                    },
                    {
                        "id": "t2",
                        "label": "Final Intro",
                        "unit_ids": [u["uid"] for u in open_grp],
                        "start": round(float(open_grp[0]["start"]), 3),
                        "end": round(float(open_grp[-1]["end"]), 3),
                        "dur": round(max(0.1, float(open_grp[-1]["end"]) - float(open_grp[0]["start"])), 1),
                        "text": open_txt[:220],
                        "is_last": True,
                        "is_recommended": True,
                        "checked": True,
                    },
                ],
            })

    # Scan body from first_kept_idx onward for meaningful multi-take clusters
    def _is_tiny_filler(u: dict) -> bool:
        d = float(u["end"]) - float(u["start"])
        w = len(u["text"].split())
        return d < 0.95 and w <= 3

    i = first_kept_idx
    while i < len(units):
        if units[i].get("keep"):
            i += 1
            continue
        # Gather contiguous run of cut units (also bridging across tiny <0.95s isolated kept fillers like "Alright." / "I mean..." sandwiched between cuts!)
        run_start = i
        while i < len(units):
            if not units[i].get("keep"):
                i += 1
            elif (
                _is_tiny_filler(units[i])
                and i + 1 < len(units)
                and not units[i + 1].get("keep")
                and (float(units[i + 1]["start"]) - float(units[i]["end"])) < 2.5
            ):
                i += 1
            else:
                break

        cut_run = [
            u for u in units[run_start:i]
            if not u.get("keep") and u.get("cut_category") != "hallucination"
        ]
        if not cut_run:
            continue

        # Winning kept delivery immediately following the cut run (merging short lead-ins into full sentence)
        win_grp: list[dict] = []
        after_idx = i
        if i < len(units) and units[i].get("keep") and (float(units[i]["start"]) - float(cut_run[-1]["end"])) <= 12.0:
            win_grp = [units[i]]
            k_w = i + 1
            while k_w < len(units) and units[k_w].get("keep"):
                cur_dur = float(win_grp[-1]["end"]) - float(win_grp[0]["start"])
                cur_txt = win_grp[-1]["text"].strip()
                gap_nxt = float(units[k_w]["start"]) - float(win_grp[-1]["end"])
                needs_more = (cur_dur < 1.8) or (len(" ".join(x["text"] for x in win_grp).split()) <= 4) or (not cur_txt.endswith((".", "?", "!")))
                if needs_more and gap_nxt < 0.75 and (float(units[k_w]["end"]) - float(win_grp[0]["start"])) <= 12.0:
                    win_grp.append(units[k_w])
                    k_w += 1
                else:
                    break
            after_idx = k_w

        # Group cut_run into coherent attempt spans (merging adjacent flowing fragments <0.45s apart)
        attempt_groups: list[list[dict]] = []
        for cu in cut_run:
            if (
                attempt_groups
                and (float(cu["start"]) - float(attempt_groups[-1][-1]["end"])) < 0.45
                and not attempt_groups[-1][-1]["text"].strip().endswith((".", "?", "!", "-", "–", "—"))
            ):
                attempt_groups[-1].append(cu)
            else:
                attempt_groups.append([cu])

        # Filter strictly to QUALIFYING competing takes:
        #   - Must be a real spoken delivery (>=5 words, >=2.0s, NOT cut off mid-word / gibberish)
        #   - Must share >=4 words in order (or same script sentence) with the winning take or another take
        #   - Must have comparable duration (shorter >= 45% of longer — never pair a 1-2s stumble with a 10s take!)
        win_txt_ref = " ".join(u["text"] for u in win_grp).strip() if win_grp else ""
        win_dur_ref = max(0.1, float(win_grp[-1]["end"]) - float(win_grp[0]["start"])) if win_grp else 0.0
        win_is_real = bool(win_grp and _is_real_take_text(win_txt_ref, win_dur_ref))

        qualifying_attempts: list[list[dict]] = []
        stumble_units: list[dict] = []

        for grp in attempt_groups:
            g_txt = " ".join(u["text"] for u in grp).strip()
            g_dur = max(0.1, float(grp[-1]["end"]) - float(grp[0]["start"]))
            is_real = _is_real_take_text(g_txt, g_dur)
            matches_win = bool(
                win_is_real
                and _shares_take_intent(grp, win_grp)
                and _has_comparable_length(g_dur, win_dur_ref)
            )
            matches_peer = any(
                other is not grp
                and _is_real_take_text(" ".join(u["text"] for u in other).strip(), max(0.1, float(other[-1]["end"]) - float(other[0]["start"])))
                and _shares_take_intent(grp, other)
                and _has_comparable_length(g_dur, max(0.1, float(other[-1]["end"]) - float(other[0]["start"])))
                for other in attempt_groups
            )
            if is_real and (matches_win or matches_peer):
                qualifying_attempts.append(grp)
            else:
                stumble_units.extend(grp)

        # Track auto-cut stumbles for stats (kept safely on V2 in Multi-Track export, NOT polluting Step 1 Dead Space!)
        if stumble_units:
            st_s = float(stumble_units[0]["start"])
            st_e = float(stumble_units[-1]["end"])
            st_dur = max(0.1, st_e - st_s)
            auto_stumble_count += len(stumble_units)
            auto_stumble_sec += st_dur

        if not qualifying_attempts:
            continue

        # Cap competing failed attempt tabs to 4
        if len(qualifying_attempts) > 4:
            qualifying_attempts = qualifying_attempts[-4:]

        takes = []
        for idx_g, grp in enumerate(qualifying_attempts):
            txt = " ".join(u["text"] for u in grp).strip()
            takes.append({
                "id": f"t{idx_g + 1}",
                "label": f"Take {idx_g + 1}",
                "unit_ids": [u["uid"] for u in grp],
                "start": round(float(grp[0]["start"]), 3),
                "end": round(float(grp[-1]["end"]), 3),
                "dur": round(max(0.1, float(grp[-1]["end"]) - float(grp[0]["start"])), 1),
                "text": txt[:220],
                "is_last": False,
                "is_recommended": False,
                "checked": False,
            })

        if win_is_real and any(_has_comparable_length(t["dur"], win_dur_ref) for t in takes):
            win_dur = round(win_dur_ref, 1)
            takes.append({
                "id": f"t{len(takes) + 1}",
                "label": f"Take {len(takes) + 1}",
                "unit_ids": [u["uid"] for u in win_grp],
                "start": round(float(win_grp[0]["start"]), 3),
                "end": round(float(win_grp[-1]["end"]), 3),
                "dur": win_dur,
                "text": win_txt_ref[:220],
                "is_last": True,
                "is_recommended": True,
                "checked": True,
            })
        else:
            takes[-1]["is_last"] = True
            takes[-1]["is_recommended"] = True
            takes[-1]["checked"] = True

        # Must have >= 2 real takes to qualify for Step 2 Multi-Take Stack!
        if len(takes) < 2:
            continue

        # Context snippets before and after
        prev_kept = next((units[k] for k in range(run_start - 1, -1, -1) if units[k].get("keep")), None)
        next_kept = next((units[k] for k in range(after_idx, len(units)) if units[k].get("keep")), None)

        rec_idx = next((k for k, t in enumerate(takes) if t["is_recommended"]), len(takes) - 1)
        topic_src = takes[rec_idx]["text"].strip()
        topic = topic_src[:58] + ("…" if len(topic_src) > 58 else "")

        take_clusters.append({
            "id": f"k{len(take_clusters) + 1}",
            "time_sec": round(float(takes[rec_idx]["start"]), 2),
            "topic": topic,
            "before_text": prev_kept["text"][-110:] if prev_kept else "",
            "after_text": next_kept["text"][:110] if next_kept else "",
            "decided": False,
            "sent_to_v2": False,
            "active_tab": rec_idx,
            "is_preroll": False,
            "takes": takes,
        })

    # Merge Pass 2 Surviving-Cut Repetition Hunter findings (high-confidence catches + safe Possible Repeat review cards)
    ai_specs = ai_repeat_clusters if ai_repeat_clusters is not None else (audio_stats.get("ai_repeat_clusters") or [])
    if ai_specs:
        uid_map_pv = {int(u["uid"]): u for u in units}
        uid_pos_pv = {int(u["uid"]): idx_u for idx_u, u in enumerate(units)}
        covered_uids: set[int] = set()
        for cl in take_clusters:
            for t in (cl.get("takes") or []):
                for uid in (t.get("unit_ids") or []):
                    covered_uids.add(int(uid))

        for spec in ai_specs:
            e_uids = [int(x) for x in (spec.get("earlier_uids") or []) if int(x) in uid_map_pv]
            k_uids = [int(x) for x in (spec.get("kept_uids") or []) if int(x) in uid_map_pv]
            if not e_uids or not k_uids:
                continue
            if all(uid in covered_uids for uid in e_uids):
                continue
            e_units = [uid_map_pv[u] for u in e_uids]
            k_units = [uid_map_pv[u] for u in k_uids]
            e_txt = " ".join(u["text"] for u in e_units).strip()
            k_txt = " ".join(u["text"] for u in k_units).strip()
            if not e_txt or not k_txt:
                continue
            e_start, e_end = float(e_units[0]["start"]), float(e_units[-1]["end"])
            k_start, k_end = float(k_units[0]["start"]), float(k_units[-1]["end"])
            # The same rule as above: a scrap of a sentence is not a take he can pick.
            if e_end - e_start < 1.0 or k_end - k_start < 1.0 or not _has_comparable_length(e_end - e_start, k_end - k_start):
                if not any(u.get("keep") for u in e_units):
                    auto_stumble_count += len(e_units)
                    auto_stumble_sec += max(0.1, e_end - e_start)
                continue
            conf = str(spec.get("confidence") or "possible").strip().lower()
            is_possible = (conf == "possible")
            reason = str(spec.get("reason") or "Repeated point detected").strip()[:140]
            kind = str(spec.get("kind") or "retake").strip().lower()

            first_pos = min(uid_pos_pv[u] for u in e_uids)
            last_pos = max(uid_pos_pv[u] for u in k_uids)
            prev_kept = next((units[k] for k in range(first_pos - 1, -1, -1) if units[k].get("keep")), None)
            next_kept = next((units[k] for k in range(last_pos + 1, len(units)) if units[k].get("keep")), None)

            topic_src = k_txt
            topic = topic_src[:58] + ("…" if len(topic_src) > 58 else "")
            take_clusters.append({
                "id": f"k_ai_{len(take_clusters) + 1}",
                "time_sec": round(e_start if is_possible else k_start, 2),
                "topic": topic,
                "before_text": prev_kept["text"][-110:] if prev_kept else "",
                "after_text": next_kept["text"][:110] if next_kept else "",
                "decided": False,
                "sent_to_v2": False,
                "active_tab": 0 if is_possible else 1,
                "is_preroll": False,
                "ai_confidence": "possible" if is_possible else "high",
                "ai_kind": kind,
                "ai_reason": reason,
                "takes": [
                    {
                        "id": "t1",
                        "label": "Earlier Repeat" if is_possible else "Take 1",
                        "unit_ids": e_uids,
                        "start": round(e_start, 3),
                        "end": round(e_end, 3),
                        "dur": round(max(0.1, e_end - e_start), 1),
                        "text": e_txt[:240],
                        "is_last": False,
                        "is_recommended": False,
                        "checked": True if is_possible else False,
                    },
                    {
                        "id": "t2",
                        "label": "Later Take" if is_possible else "Take 2",
                        "unit_ids": k_uids,
                        "start": round(k_start, 3),
                        "end": round(k_end, 3),
                        "dur": round(max(0.1, k_end - k_start), 1),
                        "text": k_txt[:240],
                        "is_last": True,
                        "is_recommended": True,
                        "checked": True,
                    },
                ],
            })
            for uid in e_uids:
                covered_uids.add(uid)

        # Keep preroll first, then all body take clusters in chronological order
        prerolls = [c for c in take_clusters if c.get("is_preroll")]
        bodies = [c for c in take_clusters if not c.get("is_preroll")]
        bodies.sort(key=lambda c: float(c.get("time_sec") or 0.0))
        for idx_b, b_cl in enumerate(bodies, start=1):
            b_cl["id"] = f"k{idx_b}"
        take_clusters = prerolls + bodies

    # Keep Step 1 dead_spaces + stumble waveforms sorted chronologically
    dead_spaces.sort(key=lambda x: x["start"])
    for idx_s, ds in enumerate(dead_spaces, start=1):
        ds["id"] = f"s{idx_s}"

    possible_repeat_count = sum(1 for c in take_clusters if c.get("ai_confidence") == "possible")

    return {
        "dead_spaces": dead_spaces,
        "take_clusters": take_clusters,
        "preroll_sec": preroll_sec,
        "auto_stumble_count": auto_stumble_count,
        "auto_stumble_sec": round(auto_stumble_sec, 1),
        "possible_repeat_count": possible_repeat_count,
    }


def _fmt_edl_tc(sec: float, fps: float = 30.0, start_hour: int = 0) -> str:
    """Format SMPTE non-drop-frame timecode HH:MM:SS:FF for DaVinci Resolve Marker EDL."""
    fps_i = max(1, int(round(fps)))
    total_f = max(0, int(round(sec * fps_i))) + start_hour * 3600 * fps_i
    ff = total_f % fps_i
    tot_s = total_f // fps_i
    ss = tot_s % 60
    mm = (tot_s // 60) % 60
    hh = tot_s // 3600
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def export_markers_edl(
    units: list[dict],
    timeline: dict,
    out_path: str,
    mode: str = "dual_track",
    title: str = "CLIPCUTTER_MARKERS",
    placed: Optional[list] = None,
) -> str:
    """Export DaVinci Resolve color-coded Timeline Markers EDL (CMX 3600).

    Color key:
      - ResolveColorRed    : Multi-take cluster (2-4x attempts — review chosen take!)
      - ResolveColorPurple : Abandoned full pass / paragraph retake
      - ResolveColorYellow : Single retake
    Import in Resolve: Right-click timeline -> Timelines -> Import -> Timeline Markers from EDL.
    """
    fps_num = int(timeline.get("fps_num", 30))
    fps_den = int(timeline.get("fps_den", 1))
    fps = fps_num / max(1, fps_den)
    is_dual = (mode == "dual_track")

    rows = _placements(timeline, placed)

    def _raw_to_tl(raw_sec: float) -> Optional[float]:
        if is_dual:
            return raw_sec
        for r in rows:
            if r["src"] - 0.1 <= raw_sec <= r["src_end"] + 0.1:
                return r["at"] + max(0.0, raw_sec - r["src"])
        # A cut line isn't on the main track: mark the next speech after it
        return next((r["at"] for r in rows if r["src"] >= raw_sec), None)

    events: list[tuple[float, str, str, str]] = []  # (tl_sec, color, name, note)

    # 1. Review markers on kept multi-take finals (highest priority — Red!)
    for u in units:
        if u.get("keep") and u.get("review_note"):
            ts = _raw_to_tl(float(u["start"]))
            if ts is not None:
                events.append((ts, "ResolveColorRed", "Check Multi-Take", str(u["review_note"])[:110]))

    # 2. Cluster consecutive cut units by category so we emit 1 clean marker per cut block
    cur_block: list[dict] = []
    def _flush_block():
        if not cur_block:
            return
        cats = [u.get("cut_category") or "" for u in cur_block]
        if "abandoned_pass" in cats or "para_retake" in cats:
            color, name = "ResolveColorPurple", "Abandoned Pass"
        elif "multi_take" in cats or len([c for c in cats if c in ("retake", "stumble", "sliver")]) >= 2:
            color, name = "ResolveColorRed", f"Multi-Take ({len(cur_block)} cuts)"
        elif "retake" in cats:
            color, name = "ResolveColorYellow", "Retake"
        else:
            # Skip isolated 1-word stumbles/slivers/hallucinations to keep markers clean
            cur_block.clear()
            return
        t0 = float(cur_block[0]["start"])
        ts = _raw_to_tl(t0)
        if ts is not None:
            reason = next((u.get("cut_reason") for u in cur_block if u.get("cut_reason")), "")
            snip = " ".join(u["text"] for u in cur_block)[:90]
            note = f"{reason} | {snip}" if reason else snip
            events.append((ts, color, name, note[:120]))
        cur_block.clear()

    for u in units:
        if not u.get("keep"):
            if cur_block and (float(u["start"]) - float(cur_block[-1]["end"])) > 8.0:
                _flush_block()
            cur_block.append(u)
        else:
            _flush_block()
    _flush_block()

    # Sort & deduplicate markers within 1.0s (keeping higher priority Red > Purple > Yellow)
    prio = {"ResolveColorRed": 0, "ResolveColorPurple": 1, "ResolveColorYellow": 2}
    events.sort(key=lambda e: (e[0], prio.get(e[1], 9)))
    deduped = []
    for ev in events:
        if deduped and abs(ev[0] - deduped[-1][0]) < 1.0:
            if prio.get(ev[1], 9) < prio.get(deduped[-1][1], 9):
                deduped[-1] = ev
        else:
            deduped.append(ev)

    # Note: FCPXML v1.9 timelines in Resolve default to tcStart="0s" (00:00:00:00)
    lines = [f"TITLE: {title}", "FCM: NON-DROP FRAME", ""]
    for idx, (ts, color, name, note) in enumerate(deduped, start=1):
        tc_in = _fmt_edl_tc(ts, fps=fps, start_hour=0)
        tc_out = _fmt_edl_tc(ts + 1.0 / fps, fps=fps, start_hour=0)
        safe_note = note.replace("|", "-").replace("\n", " ").strip()
        safe_name = name.replace("|", "-").replace("\n", " ").strip()
        lines.append(f"{idx:03d}  001      V     C        {tc_in} {tc_out} {tc_in} {tc_out}")
        lines.append(f" {safe_note} |C:{color} |M:{safe_name} |D:1")
        lines.append("")

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return out_path
