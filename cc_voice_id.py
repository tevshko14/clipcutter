"""Which lines on a livestream are Tevis, by voice.

His voice comes from the solo videos he already ran through Rough Cut. Checked against the livestream Shorts he cut
himself in December 2026: of 11 minutes he kept, none was heard as his co-host.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

import numpy as np

from cc_config import APP_DIR
from cc_db import with_db
from cc_log import log

PYTHON = APP_DIR / "chatterbox_venv" / "bin" / "python"
WORKER = Path(__file__).resolve().parent / "cc_voice_id_worker.py"
PRINT_FILE = APP_DIR / "voice_refs" / "my_voiceprint.npy"
SAME_VOICE = 0.9      # two solo videos of him score 0.92 to 0.97 against each other
TWO_VOICES = 0.4      # how different two groups of moments sound: 0.33 at most in his solo videos, 0.48 at least with a co-host
HIS_LEAST = 0.76      # when only one person talks: how much like him it has to sound
QUIET_DB = 22          # this far below his talking level, nobody is talking
SWITCH_COST = 3.0      # so one odd moment can't flip the speaker


def fingerprints(jobs: list[dict[str, Any]]) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """[(windows x 256, centre times, is anyone talking)] for each {"path", "start"?, "seconds"?}."""
    if not PYTHON.is_file():
        raise RuntimeError("The voice tool isn't installed on this Mac.")
    env = {k: v for k, v in os.environ.items() if k != "__PYVENV_LAUNCHER__"}
    with tempfile.TemporaryDirectory(prefix="cc_voice_") as tmp:
        todo = [{**j, "path": str(j["path"]), "out": f"{tmp}/{i}.npz"} for i, j in enumerate(jobs)]
        listing = Path(tmp) / "jobs.json"
        listing.write_text(json.dumps(todo))
        res = subprocess.run([str(PYTHON), str(WORKER), str(listing)], capture_output=True, text=True, timeout=900, env=env)
        if res.returncode:
            raise RuntimeError(f"The voice check failed: {(res.stderr or '').strip()[-200:]}")
        out = []
        for j in todo:
            with np.load(j["out"]) as z:
                loud = z["db"]
                out.append((z["e"], z["t"], loud > np.percentile(loud, 90) - QUIET_DB if len(loud) else loud.astype(bool)))
        return out


def my_voice() -> np.ndarray:
    """His voice, from up to six recent solo recordings. One with a guest in it doesn't match the others and is left out."""
    if PRINT_FILE.is_file():
        return np.load(PRINT_FILE)
    with with_db() as conn:
        wavs = [r[0] for r in conn.execute("SELECT wav_path FROM roughcut_jobs WHERE wav_path != '' ORDER BY created_at DESC LIMIT 40")]
    wavs = [w for w in wavs if os.path.isfile(w) and os.path.getsize(w) > 150 * 32000][:6]
    if len(wavs) < 2:
        raise RuntimeError("ClipCutter needs two of your solo videos in Rough Cut to learn your voice.")
    means = []
    for e, _, talking in fingerprints([{"path": w, "start": 60, "seconds": 90} for w in wavs]):
        m = e[talking].mean(axis=0)
        means.append(m / np.linalg.norm(m))
    same = np.stack(means) @ np.stack(means).T >= SAME_VOICE
    group = same[int(same.sum(axis=1).argmax())]
    if group.sum() < 2:
        raise RuntimeError("Your solo videos don't sound alike enough to learn your voice.")
    voice = np.stack(means)[group].mean(axis=0)
    voice /= np.linalg.norm(voice)
    PRINT_FILE.parent.mkdir(parents=True, exist_ok=True)
    np.save(PRINT_FILE, voice)
    return voice


def _split_at(s: np.ndarray) -> float:
    best, at = -1.0, float(np.median(s))
    for t in np.linspace(*np.percentile(s, [3, 97]), 60):
        a, b = s[s < t], s[s >= t]
        if len(a) > 2 and len(b) > 2 and (v := len(a) * len(b) * (a.mean() - b.mean()) ** 2) > best:
            best, at = v, float(t)
    return at


def is_me(e: np.ndarray, voice: np.ndarray, talking: np.ndarray) -> np.ndarray:
    """True for each moment that is him; a silent moment goes with whoever is around it. The voices in this recording are told apart first, then matched to his."""
    everything, e = e, e[talking]
    if len(e) < 10:
        return np.ones(len(everything), bool)
    like = e @ voice
    score = like - _split_at(like)
    for _ in range(3):
        mine, other = e[score >= 0].mean(axis=0), e[score < 0].mean(axis=0)
        way = mine - other
        nxt = (e - (mine + other) / 2) @ way / max(1e-9, way @ way) * 2
        if (nxt >= 0).sum() < 3 or (nxt < 0).sum() < 3:
            break
        score = nxt
    if np.linalg.norm(e[score >= 0].mean(axis=0) - e[score < 0].mean(axis=0)) < TWO_VOICES:
        return np.full(len(everything), bool(like.mean() >= HIS_LEAST))
    c = np.zeros(len(everything))
    c[talking] = np.clip(score, -1.2, 1.2)
    total, back = np.zeros((len(c), 2)), np.zeros((len(c), 2), int)
    total[0] = [-c[0], c[0]]
    for i in range(1, len(c)):
        for k, gain in ((0, -c[i]), (1, c[i])):
            stay, move = total[i - 1][k], total[i - 1][1 - k] - SWITCH_COST
            back[i][k] = k if stay >= move else 1 - k
            total[i][k] = max(stay, move) + gain
    k = int(total[-1][1] > total[-1][0])
    path = [k]
    for i in range(len(c) - 1, 0, -1):
        k = back[i][k]
        path.append(k)
    return np.array(path[::-1], bool)


def who(path: str | Path) -> Optional[tuple[np.ndarray, np.ndarray]]:
    """(moments, is it him) for a recording, or None when his voice can't be checked."""
    try:
        voice = my_voice()
        (e, t, talking), = fingerprints([{"path": path}])
        return (t, is_me(e, voice, talking)) if len(t) else None
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as err:
        log.warning("Voice check skipped for %s: %s", Path(path).name, err)
        return None
