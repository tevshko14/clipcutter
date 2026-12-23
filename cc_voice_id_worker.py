"""Voice fingerprints, run inside ~/.clipcutter/chatterbox_venv (it already holds the model; nothing is downloaded).

usage: python cc_voice_id_worker.py jobs.json
jobs.json: [{"path": media, "out": file.npz, "start": 0, "seconds": 0}]; writes e (windows x 256), t (window centres), db (loudness).
"""
import glob
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
HOP, WIN = 0.4, 1.6
WEIGHTS = "~/.cache/huggingface/hub/models--ResembleAI--chatterbox/snapshots/*/ve.safetensors"


def main(jobs_file: str) -> None:
    import numpy as np
    import torch
    from chatterbox.models.voice_encoder import VoiceEncoder
    from chatterbox.models.voice_encoder.melspec import melspectrogram
    from safetensors.torch import load_file

    torch.set_num_threads(4)
    model = VoiceEncoder()
    model.load_state_dict(load_file(sorted(glob.glob(os.path.expanduser(WEIGHTS)))[-1]))
    model.eval()
    width, step = int(WIN * 100), int(HOP * 100)
    for job in json.loads(Path(jobs_file).read_text()):
        cut = ["-ss", str(job["start"])] if job.get("start") else []
        cut += ["-t", str(job["seconds"])] if job.get("seconds") else []
        raw = subprocess.run(["ffmpeg", "-v", "error", *cut, "-i", job["path"], "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True, check=True, timeout=300).stdout
        mel = melspectrogram(np.frombuffer(raw, "float32"), model.hp).T.astype("float32")
        at = list(range(0, len(mel) - width + 1, step))
        loud = 10 * np.log10(mel.sum(axis=1) + 1e-9)
        out = []
        with torch.inference_mode():
            for i in range(0, len(at), 256):
                out.append(model(torch.from_numpy(np.stack([mel[k:k + width] for k in at[i:i + 256]]))).numpy())
        np.savez(job["out"], e=np.concatenate(out) if out else np.zeros((0, 256)), t=np.array(at) / 100 + WIN / 2,
                 db=np.array([np.percentile(loud[k:k + width], 70) for k in at]))


if __name__ == "__main__":
    main(sys.argv[1])
