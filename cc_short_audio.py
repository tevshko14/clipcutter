"""ClipCutter Milestone 1 — Non-Destructive Short Sound Design Engine.

Implements four proven editing-craft audio techniques in a strictly opt-in,
100% reversible way (default `sfx_mode="off"`, `music_mode="off"`):
  1. Pre-Lapped Motion SFX Bridges (#16): Every whoosh/riser starts BEFORE the
     motion graphic enters so its sonic peak lands right on the visual spring apex.
  2. Solo SFX Audition & Anti-Clutter Guardrails (#12): Spacing floors prevent
     whoosh-spam even at Every-Stat density, and a standalone SFX-only WAV stem
     lets the editor audition sound design with VO and music muted.
  3. Music Bed with Track-Level Reverb Tail (#15) & Music Drop Pockets (#13):
     Main music stays 100% dry and crisp; only the final beat sliver before a drop
     or outro feeds a lush stereo damped reverb tail that rings cleanly into silence.
  4. Fast Non-Destructive Audio Re-Mix (~1.5s, `-c:v copy`): Saves the original
     untouched voice audio (`<stem>_clean_voice.m4a`) before any remix so switching
     back to Off restores original audio bit-for-bit.
"""

from __future__ import annotations

import math
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

import cc_loudness as loudness
from cc_config import APP_DIR

SR = 48000
MOTION_AUDIO_DIR = APP_DIR / "motion_audio"
MOTION_SFX_DIR = MOTION_AUDIO_DIR / "sfx"
MOTION_SFX_CUSTOM_DIR = MOTION_SFX_DIR / "custom"
_SFX_LIB_VERSION = "v1"

# Built-in SFX asset catalog with exact measured peak timestamps (`peak_sec`)
# so pre-lapping aligns the sonic peak to the visual apex of motion (#16).
SFX_CATALOG: Dict[str, Dict[str, Any]] = {
    "whoosh_soft": {
        "filename": "whoosh_soft.wav",
        "duration": 0.38,
        "peak_sec": 0.21,
        "label": "Soft Air Whoosh",
    },
    "tick_crisp": {
        "filename": "tick_crisp.wav",
        "duration": 0.085,
        "peak_sec": 0.008,
        "label": "Crisp Tactile Tick",
    },
    "impact_sub": {
        "filename": "impact_sub.wav",
        "duration": 0.70,
        "peak_sec": 0.024,
        "label": "Warm Sub Impact",
    },
    "riser_subtle": {
        "filename": "riser_subtle.wav",
        "duration": 0.90,
        "peak_sec": 0.84,
        "label": "Subtle Tension Riser",
    },
    "chime_warm": {
        "filename": "chime_warm.wav",
        "duration": 0.62,
        "peak_sec": 0.018,
        "label": "Warm Proof Chime",
    },
}

VALID_SFX_MODES = ("off", "subtle", "punchy")
VALID_MUSIC_MODES = ("off", "subtle", "balanced")


# ---------- Lightweight DSP Helpers (Pure NumPy, 48kHz Stereo) ----------

def _one_pole_lp(x: np.ndarray, cutoff_hz: float, sr: int = SR) -> np.ndarray:
    """Smooth one-pole low-pass filter (vectorized block-safe for short SFX)."""
    if len(x) == 0:
        return x
    rc = 1.0 / (2.0 * math.pi * max(20.0, min(sr * 0.45, cutoff_hz)))
    dt = 1.0 / sr
    alpha = dt / (rc + dt)
    y = np.empty_like(x, dtype=np.float64)
    acc = 0.0
    for i in range(len(x)):
        acc += alpha * (float(x[i]) - acc)
        y[i] = acc
    return y


def _one_pole_hp(x: np.ndarray, cutoff_hz: float, sr: int = SR) -> np.ndarray:
    return x - _one_pole_lp(x, cutoff_hz, sr)


def _sweep_lp(x: np.ndarray, cutoffs: np.ndarray, sr: int = SR) -> np.ndarray:
    """Time-varying low-pass filter for organic, cinema-style air whooshes & risers."""
    y = np.empty_like(x, dtype=np.float64)
    acc = 0.0
    dt = 1.0 / sr
    two_pi = 2.0 * math.pi
    for i in range(len(x)):
        fc = float(cutoffs[i])
        rc = 1.0 / (two_pi * max(30.0, min(sr * 0.44, fc)))
        a = dt / (rc + dt)
        acc += a * (float(x[i]) - acc)
        y[i] = acc
    return y


def _pinkish_noise(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n)
    # 3-band weighted LP blend gives warm pink/brown cinema air without hiss
    b1 = _one_pole_lp(white, 220.0)
    b2 = _one_pole_lp(white, 900.0)
    b3 = _one_pole_lp(white, 3200.0)
    pink = 0.50 * b1 + 0.35 * b2 + 0.15 * b3
    peak = float(np.max(np.abs(pink))) or 1.0
    return pink / peak


def _write_stereo_wav(path: Path, left: np.ndarray, right: np.ndarray, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    l = np.clip(left, -0.98, 0.98)
    r = np.clip(right, -0.98, 0.98)
    inter = np.empty(len(l) * 2, dtype=np.int16)
    inter[0::2] = np.round(l * 32767.0).astype(np.int16)
    inter[1::2] = np.round(r * 32767.0).astype(np.int16)
    tmp = path.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(inter.tobytes())
    tmp.replace(path)


def _read_wav_stereo_f32(path: Path) -> Tuple[np.ndarray, np.ndarray]:
    """Read any WAV (or fallback via ffmpeg) into (left, right) 48kHz float64 arrays."""
    try:
        with wave.open(str(path), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            if sr == SR and sw == 2 and ch in (1, 2):
                raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
                if ch == 1:
                    return raw, raw.copy()
                return raw[0::2], raw[1::2]
    except Exception:
        pass
    # Universal FFmpeg decode to 48kHz stereo s16le
    cmd = [
        "ffmpeg", "-v", "error", "-i", str(path),
        "-ac", "2", "-ar", str(SR), "-f", "s16le", "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=30)
    if res.returncode != 0 or not res.stdout:
        return np.zeros(0, dtype=np.float64), np.zeros(0, dtype=np.float64)
    raw = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float64) / 32768.0
    return raw[0::2], raw[1::2]


def _synth_whoosh_soft(path: Path) -> None:
    dur = SFX_CATALOG["whoosh_soft"]["duration"]
    peak_t = SFX_CATALOG["whoosh_soft"]["peak_sec"]
    n = int(round(dur * SR))
    t = np.arange(n, dtype=np.float64) / SR
    # Asymmetric bell peaking smoothly at peak_t (0.21s)
    sigma_l = 0.082
    sigma_r = 0.068
    env = np.where(t <= peak_t, np.exp(-0.5 * ((t - peak_t) / sigma_l) ** 2), np.exp(-0.5 * ((t - peak_t) / sigma_r) ** 2))
    # Smooth fade-in/out to absolute zero at edges
    env *= np.minimum(1.0, t / 0.025) * np.minimum(1.0, (dur - t) / 0.030)
    # Frequency sweep peaking right with the envelope
    cutoffs = 170.0 + 980.0 * (env ** 1.2)
    nl = _sweep_lp(_pinkish_noise(n, 101), cutoffs)
    nr = _sweep_lp(_pinkish_noise(n, 102), cutoffs * 0.96)
    # Subtle warm low-mid body
    body = 0.16 * np.sin(2.0 * math.pi * (110.0 + 45.0 * env) * t) * (env ** 1.5)
    # Gentle stereo movement L -> R across the whoosh
    pan_r = 0.44 + 0.12 * (t / dur)
    pan_l = 1.0 - pan_r
    left = _one_pole_hp((nl + body) * env * pan_l * 1.4, 55.0)
    right = _one_pole_hp((nr + body) * env * pan_r * 1.4, 55.0)
    pk = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    _write_stereo_wav(path, left / pk * 0.85, right / pk * 0.85)


def _synth_tick_crisp(path: Path) -> None:
    dur = SFX_CATALOG["tick_crisp"]["duration"]
    n = int(round(dur * SR))
    t = np.arange(n, dtype=np.float64) / SR
    # Woody tactile UI click (fast attack, zero metallic harshness)
    env_hi = np.minimum(1.0, t / 0.0025) * np.exp(-t / 0.009)
    env_lo = np.minimum(1.0, t / 0.0030) * np.exp(-t / 0.018)
    click = (
        0.55 * np.sin(2.0 * math.pi * 1480.0 * t) * env_hi
        + 0.35 * np.sin(2.0 * math.pi * 270.0 * t) * env_lo
        + 0.25 * _one_pole_lp(_pinkish_noise(n, 203), 2400.0) * env_hi
    )
    click *= np.minimum(1.0, (dur - t) / 0.010)
    pk = float(np.max(np.abs(click))) or 1.0
    sig = click / pk * 0.78
    _write_stereo_wav(path, sig, sig * 0.98)


def _synth_impact_sub(path: Path) -> None:
    dur = SFX_CATALOG["impact_sub"]["duration"]
    n = int(round(dur * SR))
    t = np.arange(n, dtype=np.float64) / SR
    # Pitch-dropping cinema sub thump: 92Hz -> 38Hz
    freq = 38.0 + 54.0 * np.exp(-t / 0.065)
    phase = 2.0 * math.pi * np.cumsum(freq) / SR
    sub_env = np.minimum(1.0, t / 0.014) * np.exp(-t / 0.22)
    sub = np.sin(phase) * sub_env
    # Soft felt attack transient (low-passed noise burst)
    hit_env = np.minimum(1.0, t / 0.008) * np.exp(-t / 0.045)
    felt_l = _one_pole_lp(_pinkish_noise(n, 301), 420.0) * hit_env * 0.45
    felt_r = _one_pole_lp(_pinkish_noise(n, 302), 400.0) * hit_env * 0.45
    fade_out = np.minimum(1.0, (dur - t) / 0.060)
    left = (sub + felt_l) * fade_out
    right = (sub + felt_r) * fade_out
    pk = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    _write_stereo_wav(path, left / pk * 0.88, right / pk * 0.88)


def _synth_riser_subtle(path: Path) -> None:
    dur = SFX_CATALOG["riser_subtle"]["duration"]
    peak_t = SFX_CATALOG["riser_subtle"]["peak_sec"]
    n = int(round(dur * SR))
    t = np.arange(n, dtype=np.float64) / SR
    u = np.clip(t / max(0.05, peak_t), 0.0, 1.0)
    # Smooth exponential swell then clean rapid cutoff after peak_t
    env = np.where(t <= peak_t, (u ** 2.1), np.exp(-(t - peak_t) / 0.016))
    env *= np.minimum(1.0, t / 0.05) * np.minimum(1.0, (dur - t) / 0.012)
    cutoffs = 150.0 + 1450.0 * (u ** 1.8)
    nl = _sweep_lp(_pinkish_noise(n, 401), cutoffs)
    nr = _sweep_lp(_pinkish_noise(n, 402), cutoffs * 1.03)
    # Faint warm fifth harmonic swell underneath
    f0 = 146.83 * (1.0 + 0.12 * u)  # D3 subtle upward lift
    ph = 2.0 * math.pi * np.cumsum(f0) / SR
    hum = 0.14 * np.sin(ph) * (u ** 2.4)
    left = _one_pole_hp((nl + hum) * env, 70.0)
    right = _one_pole_hp((nr + hum) * env, 70.0)
    pk = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    _write_stereo_wav(path, left / pk * 0.80, right / pk * 0.80)


def _synth_chime_warm(path: Path) -> None:
    dur = SFX_CATALOG["chime_warm"]["duration"]
    n = int(round(dur * SR))
    t = np.arange(n, dtype=np.float64) / SR
    # Soft Rhodes/marimba institutional chime (D5 + A5)
    env1 = np.minimum(1.0, t / 0.010) * np.exp(-t / 0.19)
    env2 = np.minimum(1.0, np.maximum(0.0, t - 0.028) / 0.010) * np.exp(-np.maximum(0.0, t - 0.028) / 0.22)
    n1 = (0.78 * np.sin(2.0 * math.pi * 587.33 * t) + 0.14 * np.sin(2.0 * math.pi * 1174.66 * t) * np.exp(-t / 0.06)) * env1
    n2 = (0.68 * np.sin(2.0 * math.pi * 880.00 * t) + 0.10 * np.sin(2.0 * math.pi * 1760.0 * t) * np.exp(-t / 0.05)) * env2
    fade_out = np.minimum(1.0, (dur - t) / 0.045)
    left = (0.62 * n1 + 0.44 * n2) * fade_out
    right = (0.44 * n1 + 0.62 * n2) * fade_out
    pk = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    _write_stereo_wav(path, left / pk * 0.72, right / pk * 0.72)


def ensure_sfx_library() -> Dict[str, Path]:
    """Ensure `~/.clipcutter/motion_audio/sfx/` has all studio SFX WAVs cached.
    Any matching filename dropped in `~/.clipcutter/motion_audio/sfx/custom/` overrides the built-in.
    """
    MOTION_SFX_DIR.mkdir(parents=True, exist_ok=True)
    MOTION_SFX_CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
    ver_file = MOTION_SFX_DIR / ".version"
    needs_regen = (not ver_file.is_file()) or (ver_file.read_text(encoding="utf-8").strip() != _SFX_LIB_VERSION)

    synths = {
        "whoosh_soft": _synth_whoosh_soft,
        "tick_crisp": _synth_tick_crisp,
        "impact_sub": _synth_impact_sub,
        "riser_subtle": _synth_riser_subtle,
        "chime_warm": _synth_chime_warm,
    }
    paths: Dict[str, Path] = {}
    for key, meta in SFX_CATALOG.items():
        fname = meta["filename"]
        custom_p = MOTION_SFX_CUSTOM_DIR / fname
        if custom_p.is_file() and custom_p.stat().st_size > 1000:
            paths[key] = custom_p
            continue
        p = MOTION_SFX_DIR / fname
        if needs_regen or not p.is_file() or p.stat().st_size < 1000:
            synths[key](p)
        paths[key] = p
    if needs_regen:
        try:
            ver_file.write_text(_SFX_LIB_VERSION, encoding="utf-8")
        except OSError:
            pass
    return paths


# ---------- Pre-Lapped SFX Cue Planner (#16 + #12 Anti-Clutter) ----------

def _db_to_gain(db: float) -> float:
    return 10.0 ** (db / 20.0)


def normalize_audio_settings(short_spec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Read Milestone 1 audio design settings with safe non-destructive defaults (`off`)."""
    spec = short_spec if isinstance(short_spec, dict) else {}
    sfx_mode = str(spec.get("sfx_mode") or "off").strip().lower()
    if sfx_mode not in VALID_SFX_MODES:
        sfx_mode = "off"
    music_mode = str(spec.get("music_mode") or "off").strip().lower()
    if music_mode not in VALID_MUSIC_MODES:
        music_mode = "off"
    music_track = str(spec.get("music_track") or "01_Royal_Ambient_Piano.wav").strip()
    music_reverb_tail = bool(spec.get("music_reverb_tail", True))
    return {
        "sfx_mode": sfx_mode,
        "music_mode": music_mode,
        "music_track": music_track,
        "music_reverb_tail": music_reverb_tail,
    }


def plan_short_sfx_cues(
    short_spec: Dict[str, Any],
    total_dur: float,
    *,
    sfx_mode_override: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Plan pre-lapped motion SFX cues aligned to visual spring apexes with strict anti-clutter spacing.

    Returns a list of cue dicts:
      `{sfx, label, start_sec, apex_sec, prelap_ms, gain_db, reason}`
    """
    cfg = normalize_audio_settings(short_spec)
    mode = (sfx_mode_override or cfg["sfx_mode"]).strip().lower()
    if mode not in VALID_SFX_MODES or mode == "off" or total_dur <= 0.5:
        return []

    is_punchy = mode == "punchy"
    # Conservative mix levels so Tevis's voice ALWAYS sits cleanly on top
    gains_db = {
        "whoosh_soft": -12.5 if is_punchy else -17.5,
        "tick_crisp": -15.5 if is_punchy else -19.5,
        "impact_sub": -11.5 if is_punchy else -15.5,
        "riser_subtle": -14.5 if is_punchy else -18.5,
        "chime_warm": -16.0 if is_punchy else -20.5,
    }
    min_heavy_gap = 1.35 if is_punchy else 1.85
    min_tick_gap = 0.65 if is_punchy else 0.90

    cues: List[Dict[str, Any]] = []
    last_heavy_t = -99.0
    last_any_t = -99.0

    def _add(sfx_key: str, apex_t: float, reason: str, db_offset: float = 0.0) -> None:
        meta = SFX_CATALOG[sfx_key]
        peak_sec = float(meta["peak_sec"])
        start_t = max(0.0, apex_t - peak_sec)
        if start_t >= total_dur - 0.08:
            return
        cues.append({
            "sfx": sfx_key,
            "label": meta["label"],
            "start_sec": round(start_t, 3),
            "apex_sec": round(apex_t, 3),
            "prelap_ms": int(round((apex_t - start_t) * 1000)),
            "gain_db": round(gains_db[sfx_key] + db_offset, 1),
            "reason": reason,
        })

    # 1. Opening Hook Hit (Text-Behind-Head or Hook Banner at t=0..0.35s)
    tbh = short_spec.get("text_behind_head")
    banner = short_spec.get("banner")
    if isinstance(tbh, dict) and tbh.get("enabled") and tbh.get("text"):
        _add("impact_sub", 0.14, "Hook: Text-Behind-Head entrance")
        last_heavy_t = 0.14
        last_any_t = 0.14
    elif isinstance(banner, dict) and banner.get("headline"):
        _add("whoosh_soft", 0.22, "Hook: Context Banner entrance")
        last_heavy_t = 0.22
        last_any_t = 0.22

    # 2. Motion Beats — align each SFX peak to card spring apex (~60ms after beat.start)
    raw_beats = [b for b in (short_spec.get("beats") or []) if isinstance(b, dict)]
    raw_beats.sort(key=lambda b: float(b.get("start") or 0.0))

    # Pick at most ONE peak climax beat (explicit is_climax, or strong hero beat in middle/late Short)
    climax_idx: Optional[int] = None
    for i, b in enumerate(raw_beats):
        if b.get("is_climax"):
            climax_idx = i
            break
    if climax_idx is None and len(raw_beats) >= 3:
        best_score = -1.0
        for i, b in enumerate(raw_beats):
            bs = float(b.get("start") or 0.0)
            if bs < max(4.0, total_dur * 0.30) or bs > total_dur - 2.0:
                continue
            tpl = str(b.get("template") or "").lower()
            sc = 2.0 if tpl in ("stat_card", "kinetic_stat", "comparison_card", "milestone_hold", "verdict_card") else 1.0
            if sc > best_score:
                best_score = sc
                climax_idx = i

    for i, b in enumerate(raw_beats):
        bs = float(b.get("start") or 0.0)
        if bs <= 0.20 or bs >= total_dur - 0.35:
            continue
        apex_t = bs + 0.06  # Remotion spring pop apex
        tpl = str(b.get("template") or "").lower()
        props = b.get("props") if isinstance(b.get("props"), dict) else {}
        sent = str(props.get("sentiment") or "").lower()

        # Climax beat: optional pre-climax riser (punchy) + warm sub impact
        if i == climax_idx and (apex_t - last_heavy_t) >= 1.2:
            if is_punchy and apex_t >= 1.2 and (apex_t - last_heavy_t) >= 1.5:
                _add("riser_subtle", apex_t - 0.03, f"Pre-climax riser -> beat {i + 1}")
            _add("impact_sub", apex_t, f"Climax beat {i + 1} ({tpl or 'card'})")
            last_heavy_t = apex_t
            last_any_t = apex_t
            continue

        # Standard major beat with enough breathing room -> pre-lapped soft whoosh (or chime on bullish milestone)
        if (apex_t - last_heavy_t) >= min_heavy_gap:
            if sent == "bullish" and tpl in ("stat_card", "kinetic_stat", "milestone_hold") and (i % 3 == 1):
                _add("chime_warm", apex_t, f"Bullish stat accent (beat {i + 1})")
            else:
                _add("whoosh_soft", apex_t, f"Pre-lapped card bridge (beat {i + 1}: {tpl or 'card'})")
            last_heavy_t = apex_t
            last_any_t = apex_t
        elif (apex_t - last_any_t) >= min_tick_gap:
            # Fast consecutive stat beat (e.g. Every Stat density): subtle tactile tick instead of whoosh-spam!
            _add("tick_crisp", apex_t, f"Fast stat tick (beat {i + 1})", db_offset=-1.5)
            last_any_t = apex_t

    cues.sort(key=lambda c: c["start_sec"])
    return cues


def render_sfx_stem_wav(
    cues: List[Dict[str, Any]],
    total_dur: float,
    out_wav: Path,
) -> Path:
    """Mix all planned pre-lapped SFX cues into a standalone 48kHz stereo WAV stem."""
    n_total = max(SR // 2, int(math.ceil(max(0.5, total_dur) * SR)))
    left = np.zeros(n_total, dtype=np.float64)
    right = np.zeros(n_total, dtype=np.float64)
    if cues:
        lib = ensure_sfx_library()
        cache: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
        for c in cues:
            key = c["sfx"]
            if key not in lib:
                continue
            if key not in cache:
                cache[key] = _read_wav_stereo_f32(lib[key])
            sl, sr_a = cache[key]
            if len(sl) == 0:
                continue
            i0 = max(0, int(round(float(c["start_sec"]) * SR)))
            if i0 >= n_total:
                continue
            n_copy = min(len(sl), n_total - i0)
            g = _db_to_gain(float(c.get("gain_db", -16.0)))
            left[i0 : i0 + n_copy] += sl[:n_copy] * g
            right[i0 : i0 + n_copy] += sr_a[:n_copy] * g

        # Soft peak limiter (preserves natural dynamics, prevents digital clipping)
        pk = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
        if pk > 0.92:
            left = np.tanh(left / pk * 1.1) * 0.92
            right = np.tanh(right / pk * 1.1) * 0.92

    _write_stereo_wav(out_wav, left, right)
    return out_wav


# ---------- Music Bed + Track-Level Tail Reverb (#15 + #13) ----------

def _apply_tail_reverb_sliver(sliver_l: np.ndarray, sliver_r: np.ndarray, tail_len: int) -> Tuple[np.ndarray, np.ndarray]:
    """Generate a lush, low-pass damped stereo room-reverb tail from ONLY the final beat sliver (#15)."""
    n_out = len(sliver_l) + tail_len
    wet_l = np.zeros(n_out, dtype=np.float64)
    wet_r = np.zeros(n_out, dtype=np.float64)

    # Warm early+late multi-tap stereo decay (prime-ish ms offsets avoid metallic comb ringing)
    taps_l = [(29, 0.52), (53, 0.44), (89, 0.36), (137, 0.29), (211, 0.23), (317, 0.17), (449, 0.12), (613, 0.08)]
    taps_r = [(37, 0.50), (61, 0.42), (97, 0.35), (151, 0.28), (229, 0.22), (337, 0.16), (467, 0.11), (641, 0.07)]

    # Smooth fade-in on sliver start so no click enters the reverb bus
    n_s = len(sliver_l)
    fade = np.minimum(1.0, np.arange(n_s, dtype=np.float64) / max(1.0, 0.020 * SR))
    src_l = sliver_l * fade
    src_r = sliver_r * fade

    for d_ms, g in taps_l:
        d = int(round(d_ms * SR / 1000.0))
        end = min(n_out, d + n_s)
        if end > d:
            wet_l[d:end] += src_l[: end - d] * g
            wet_r[d:end] += src_l[: end - d] * (g * 0.45)
    for d_ms, g in taps_r:
        d = int(round(d_ms * SR / 1000.0))
        end = min(n_out, d + n_s)
        if end > d:
            wet_r[d:end] += src_r[: end - d] * g
            wet_l[d:end] += src_r[: end - d] * (g * 0.45)

    # Second diffusion pass (multi-echo tail bloom ~2.2s)
    for stage_ms, decay_g in ((380, 0.56), (790, 0.36), (1240, 0.22), (1710, 0.12)):
        d = int(round(stage_ms * SR / 1000.0))
        if d < n_out:
            wet_l[d:] += wet_r[: n_out - d] * decay_g
            wet_r[d:] += wet_l[: n_out - d] * decay_g

    # Warm analog high-frequency damping (~2.4kHz LP) + smooth decay envelope
    wet_l = _one_pole_lp(wet_l, 2400.0)
    wet_r = _one_pole_lp(wet_r, 2300.0)
    t = np.arange(n_out, dtype=np.float64) / SR
    env = np.exp(-np.maximum(0.0, t - (n_s / SR)) / 0.95)
    fade_end = np.minimum(1.0, (n_out - np.arange(n_out, dtype=np.float64)) / max(1.0, 0.12 * SR))
    wet_l *= env * fade_end * 0.72
    wet_r *= env * fade_end * 0.72
    return wet_l, wet_r


def resolve_music_track_path(music_track: str) -> Optional[Path]:
    """Find a music bed file in `~/.clipcutter/motion_audio/music/`, auto-creating defaults if needed."""
    import cc_motion as mot

    tracks = mot.ensure_motion_audio_library()
    want = (music_track or "").strip()
    if want:
        for t in tracks:
            if t["filename"] == want or t["name"] == want:
                p = Path(t["path"])
                if p.is_file():
                    return p
    if tracks:
        p = Path(tracks[0]["path"])
        if p.is_file():
            return p
    return None


def render_music_stem_wav(
    music_path: Path,
    total_dur: float,
    out_wav: Path,
    *,
    music_mode: str = "subtle",
    reverb_tail: bool = True,
    drop_ranges: Optional[List[Tuple[float, float]]] = None,
) -> Path:
    """Render a 48kHz stereo music bed stem: 100% dry main track + track-level reverb tail on drops/outro (#15, #13)."""
    n_total = max(SR // 2, int(math.ceil(max(0.5, total_dur) * SR)))
    ml, mr = _read_wav_stereo_f32(music_path)
    if len(ml) == 0:
        _write_stereo_wav(out_wav, np.zeros(n_total), np.zeros(n_total))
        return out_wav

    # Seamlessly tile if music track is shorter than Short duration
    if len(ml) < n_total:
        reps = int(math.ceil(n_total / float(len(ml))))
        ml = np.tile(ml, reps)
        mr = np.tile(mr, reps)
    dry_l = ml[:n_total].copy()
    dry_r = mr[:n_total].copy()

    # Keep voice crystal clear (-22dB subtle, -18dB balanced)
    gain = _db_to_gain(-18.0 if music_mode == "balanced" else -22.5)
    dry_l *= gain
    dry_r *= gain

    # Smooth 0.45s fade-in at start
    fi_n = min(n_total, int(round(0.45 * SR)))
    if fi_n > 1:
        ramp = np.linspace(0.0, 1.0, fi_n)
        dry_l[:fi_n] *= ramp
        dry_r[:fi_n] *= ramp

    # Outro drop point: stop dry music ~1.4s before end so the last beat blooms cleanly into reverb (#15)
    out_l = dry_l.copy()
    out_r = dry_r.copy()
    if reverb_tail and total_dur >= 4.0:
        drop_t = max(2.2, total_dur - 1.45)
        drop_i = min(n_total - 1, int(round(drop_t * SR)))
        sliver_n = min(drop_i, int(round(0.48 * SR)))
        sliver_l = dry_l[drop_i - sliver_n : drop_i].copy()
        sliver_r = dry_r[drop_i - sliver_n : drop_i].copy()
        # Crisp 45ms fade-out on the dry track at drop_i (zero click, dry stops dead)
        fo_n = min(drop_i, int(round(0.045 * SR)))
        if fo_n > 1:
            out_l[drop_i - fo_n : drop_i] *= np.linspace(1.0, 0.0, fo_n)
            out_r[drop_i - fo_n : drop_i] *= np.linspace(1.0, 0.0, fo_n)
        out_l[drop_i:] = 0.0
        out_r[drop_i:] = 0.0
        # Add ONLY the wet reverb tail starting from the sliced final beat
        tail_len = max(SR // 2, n_total - drop_i)
        wl, wr = _apply_tail_reverb_sliver(sliver_l, sliver_r, tail_len)
        w_start = drop_i - sliver_n
        w_copy = min(len(wl), n_total - w_start)
        if w_copy > 0:
            out_l[w_start : w_start + w_copy] += wl[:w_copy]
            out_r[w_start : w_start + w_copy] += wr[:w_copy]
    else:
        fo_n = min(n_total, int(round(1.1 * SR)))
        if fo_n > 1:
            ramp = np.linspace(1.0, 0.0, fo_n)
            out_l[n_total - fo_n :] *= ramp
            out_r[n_total - fo_n :] *= ramp

    # Optional mid-Short music drop pockets (#13)
    for ds, de in (drop_ranges or []):
        i0 = max(0, min(n_total, int(round(ds * SR))))
        i1 = max(i0, min(n_total, int(round(de * SR))))
        if i1 - i0 < int(0.4 * SR):
            continue
        sliver_n = min(i0, int(round(0.42 * SR)))
        sliver_l = out_l[i0 - sliver_n : i0].copy()
        sliver_r = out_r[i0 - sliver_n : i0].copy()
        fo_n = min(i0, int(round(0.04 * SR)))
        if fo_n > 1:
            out_l[i0 - fo_n : i0] *= np.linspace(1.0, 0.0, fo_n)
            out_r[i0 - fo_n : i0] *= np.linspace(1.0, 0.0, fo_n)
        out_l[i0:i1] = 0.0
        out_r[i0:i1] = 0.0
        fi_back = min(n_total - i1, int(round(0.35 * SR)))
        if fi_back > 1:
            out_l[i1 : i1 + fi_back] *= np.linspace(0.0, 1.0, fi_back)
            out_r[i1 : i1 + fi_back] *= np.linspace(0.0, 1.0, fi_back)
        if reverb_tail and sliver_n > 100:
            wl, wr = _apply_tail_reverb_sliver(sliver_l, sliver_r, i1 - i0)
            w_start = i0 - sliver_n
            w_copy = min(len(wl), i1 - w_start)
            if w_copy > 0:
                out_l[w_start : w_start + w_copy] += wl[:w_copy]
                out_r[w_start : w_start + w_copy] += wr[:w_copy]

    _write_stereo_wav(out_wav, out_l, out_r)
    return out_wav


# ---------- Clean Voice Backup + Fast Non-Destructive Audio Re-Mix ----------

def clean_voice_backup_path(mp4_path: Path) -> Path:
    return mp4_path.with_name(f"{mp4_path.stem}_clean_voice.m4a")


def ensure_clean_voice_backup(mp4_path: Path) -> Optional[Path]:
    """Snapshot the Short's original untouched audio stream once before any SFX/music remix."""
    backup = clean_voice_backup_path(mp4_path)
    if backup.is_file() and backup.stat().st_size > 2000:
        return backup
    if not mp4_path.is_file():
        return None
    tmp = backup.with_suffix(".tmp.m4a")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(mp4_path), "-vn", "-c:a", "copy", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 1000:
        tmp.unlink(missing_ok=True)
        # Fallback re-encode AAC if stream copy not possible
        cmd2 = ["ffmpeg", "-y", "-v", "error", "-i", str(mp4_path), "-vn", "-c:a", "aac", "-b:a", "256k", "-ar", str(SR), str(tmp)]
        r2 = subprocess.run(cmd2, capture_output=True, text=True, timeout=30)
        if r2.returncode != 0 or not tmp.is_file():
            tmp.unlink(missing_ok=True)
            return None
    tmp.replace(backup)
    return backup


def probe_media_duration(path: Path) -> float:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=15,
        )
        return max(0.0, float((r.stdout or "0").strip()))
    except Exception:
        return 0.0


def build_audio_stems_for_short(
    short_spec: Dict[str, Any],
    total_dur: float,
    work_dir: Path,
) -> Dict[str, Any]:
    """Build optional SFX and/or music stems according to short_spec (returns empty if both are `off`)."""
    cfg = normalize_audio_settings(short_spec)
    sfx_wav: Optional[Path] = None
    music_wav: Optional[Path] = None
    cues: List[Dict[str, Any]] = []

    if cfg["sfx_mode"] != "off":
        cues = plan_short_sfx_cues(short_spec, total_dur)
        if cues:
            sfx_wav = render_sfx_stem_wav(cues, total_dur, work_dir / "short_sfx_stem.wav")

    if cfg["music_mode"] != "off":
        mpath = resolve_music_track_path(cfg["music_track"])
        if mpath:
            music_wav = render_music_stem_wav(
                mpath,
                total_dur,
                work_dir / "short_music_stem.wav",
                music_mode=cfg["music_mode"],
                reverb_tail=cfg["music_reverb_tail"],
            )

    return {
        "settings": cfg,
        "cues": cues,
        "sfx_wav": sfx_wav,
        "music_wav": music_wav,
    }


def remix_short_audio_in_place(mp4_path: Path, short_spec: Dict[str, Any]) -> Dict[str, Any]:
    """Fast (~1.5s) non-destructive audio remix on an already-rendered Short MP4 (`-c:v copy`).
    Setting `sfx_mode='off'` and `music_mode='off'` restores the original `_clean_voice.m4a` bit-for-bit.
    """
    if not mp4_path.is_file():
        raise FileNotFoundError("Render the Short MP4 first before remixing audio.")

    backup = ensure_clean_voice_backup(mp4_path)
    if not backup:
        raise RuntimeError("Could not snapshot original voice audio track.")

    total_dur = probe_media_duration(mp4_path)
    if total_dur <= 0.3:
        raise RuntimeError("Rendered Short duration is invalid.")

    cfg = normalize_audio_settings(short_spec)
    tmp_out = mp4_path.with_name(f"{mp4_path.stem}.remix_tmp.mp4")

    with tempfile.TemporaryDirectory(prefix="cc_short_remix_") as td:
        wdir = Path(td)
        stems = build_audio_stems_for_short(short_spec, total_dur, wdir)
        sfx_wav = stems["sfx_wav"]
        music_wav = stems["music_wav"]

        if not sfx_wav and not music_wav:
            # 100% non-destructive restore of original untouched voice track
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(mp4_path),
                "-i", str(backup),
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", "copy",
                "-movflags", "+faststart",
                "-shortest",
                str(tmp_out),
            ]
        else:
            inputs = ["-i", str(mp4_path), "-i", str(backup)]
            mix_labels = ["[1:a]"]
            idx = 2
            if sfx_wav:
                inputs += ["-i", str(sfx_wav)]
                mix_labels.append(f"[{idx}:a]")
                idx += 1
            if music_wav:
                inputs += ["-i", str(music_wav)]
                mix_labels.append(f"[{idx}:a]")
                idx += 1
            filt = f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,alimiter=limit=0.95:attack=5:release=50[aout]"
            cmd = [
                "ffmpeg", "-y", "-v", "error",
                *inputs,
                "-filter_complex", filt,
                "-map", "0:v:0",
                "-map", "[aout]",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "256k", "-ar", str(SR),
                "-movflags", "+faststart",
                "-shortest",
                str(tmp_out),
            ]

        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not tmp_out.is_file() or tmp_out.stat().st_size < 10_000:
            tmp_out.unlink(missing_ok=True)
            raise RuntimeError(f"Audio remix failed: {(res.stderr or '')[:260]}")

    tmp_out.replace(mp4_path)
    loudness.level_in_place(mp4_path)
    return {
        "ok": True,
        "restored_original": (not stems["sfx_wav"] and not stems["music_wav"]),
        "sfx_mode": cfg["sfx_mode"],
        "music_mode": cfg["music_mode"],
        "music_reverb_tail": cfg["music_reverb_tail"],
        "cue_count": len(stems["cues"]),
        "cues": stems["cues"],
        "duration_sec": round(total_dur, 2),
    }
