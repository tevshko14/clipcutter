#!/usr/bin/env python3
"""Isolated Sidecar Worker for Resemble AI Chatterbox TTS (runs inside ~/.clipcutter/chatterbox_venv).

Invoked as a subprocess by `cc_voice_patch.py` so Chatterbox's pinned dependencies
(torch 2.6, torchaudio 2.6, numpy < 2, transformers 5.2) stay 100% isolated from
ClipCutter's main venv (torch 2.11, numpy 2.4, mlx, mediapipe).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.pop("__PYVENV_LAUNCHER__", None)


def main():
    ap = argparse.ArgumentParser(description="Chatterbox local voice-patch synthesizer")
    ap.add_argument("--text", required=True, help="Corrected spoken line to synthesize")
    ap.add_argument("--ref-wav", required=True, help="Path to clean 8-12s voice reference WAV")
    ap.add_argument("--out-wav", required=True, help="Destination WAV file path")
    ap.add_argument("--exaggeration", type=float, default=0.42, help="Expressiveness (0.25-0.75)")
    ap.add_argument("--cfg-weight", type=float, default=0.50, help="Voice adherence / pacing (0.3-0.7)")
    ap.add_argument("--device", default="auto", choices=["auto", "mps", "cpu"])
    args = ap.parse_args()

    t0 = time.time()
    import torch  # type: ignore
    import torchaudio as ta  # type: ignore

    device = args.device
    if device == "auto":
        device = "mps" if torch.backends.mps.is_available() else "cpu"

    # Official Apple Silicon MPS patch: remap any CUDA-saved checkpoint tensors cleanly onto target device
    _orig_torch_load = torch.load

    def _mps_safe_load(*l_args, **l_kwargs):
        if "map_location" not in l_kwargs or l_kwargs["map_location"] is None:
            l_kwargs["map_location"] = torch.device(device)
        return _orig_torch_load(*l_args, **l_kwargs)

    torch.load = _mps_safe_load

    # macOS Python 3.12 guard: resemble-perth sets PerthImplicitWatermarker=None when optional weights miss
    try:
        import perth  # type: ignore
        if getattr(perth, "PerthImplicitWatermarker", None) is None:
            perth.PerthImplicitWatermarker = getattr(perth, "DummyWatermarker", None)
    except Exception:
        pass

    from chatterbox.tts import ChatterboxTTS  # type: ignore

    t_load0 = time.time()
    try:
        model = ChatterboxTTS.from_pretrained(device=device)
    except Exception as e_mps:
        if device == "mps":
            device = "cpu"
            model = ChatterboxTTS.from_pretrained(device="cpu")
        else:
            raise e_mps
    load_sec = time.time() - t_load0

    t_gen0 = time.time()
    wav = model.generate(
        args.text.strip(),
        audio_prompt_path=str(Path(args.ref_wav).resolve()),
        exaggeration=float(args.exaggeration),
        cfg_weight=float(args.cfg_weight),
    )
    gen_sec = time.time() - t_gen0

    out_p = Path(args.out_wav).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    wav_cpu = wav.detach().cpu().float()
    if wav_cpu.ndim == 1:
        wav_cpu = wav_cpu.unsqueeze(0)
    ta.save(str(out_p), wav_cpu, model.sr, encoding="PCM_S", bits_per_sample=16)

    dur_sec = float(wav_cpu.shape[-1]) / float(model.sr)
    result = {
        "ok": True,
        "engine": "chatterbox-tts",
        "device": device,
        "sample_rate": int(model.sr),
        "duration_sec": round(dur_sec, 2),
        "load_sec": round(load_sec, 2),
        "gen_sec": round(gen_sec, 2),
        "elapsed_sec": round(time.time() - t0, 2),
        "output_path": str(out_p),
    }
    print("CHATTERBOX_JSON:" + json.dumps(result))


if __name__ == "__main__":
    main()
