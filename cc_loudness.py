"""One sound level for everything he uploads.

YouTube, Instagram and TikTok turn loud videos down but leave quiet ones as they are. His recordings come in around -19 LUFS
and went out like that. This raises them to -14, the level YouTube plays at, and holds the peaks down so nothing distorts.
The whole recording is moved by one amount, so loud and soft moments keep their difference. If anything goes wrong the
sound stays as it was, and the finished file is measured either way.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

from cc_config import APP_DIR, load_config

log = logging.getLogger("clipcutter")

TARGET = -14.0    # LUFS
CLOSE = 0.7       # nobody hears less than this, so a file this near is left alone
NOTICE = 1.5      # further off than this and he gets a note
MOST = 12.0       # never turned up by more, that would be hiss
SILENT = -45.0    # nothing is being said
CEILING = 0.84    # -1.5 dB, which leaves room for what the encoder adds
TAG = "level14"   # part of the name of files made with it, so older ones aren't taken for these

_LEVELS = APP_DIR / "sound_levels.json"
_lock = threading.Lock()


def on() -> bool:
    return load_config().get("even_loudness", True) is not False


def _filter(gain: float) -> str:
    return f"volume={gain:.2f}dB,alimiter=limit={CEILING}:attack=5:release=50:level=0:latency=1"


def _measure(path: str, through: str = "") -> Optional[dict[str, float]]:
    """How loud a file is, or would be after a filter. None when it has no sound or can't be read."""
    chain = ",".join(filter(None, [through, "ebur128=peak=true:dualmono=true"]))
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-vn", "-i", path, "-map", "0:a:0", "-af", chain, "-f", "null", "-"],
                           capture_output=True, text=True, errors="replace", timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Couldn't measure the sound of %s: %s", Path(path).name, e)
        return None
    end = r.stderr.rsplit("Summary:", 1)[-1] if r.returncode == 0 else ""
    got = dict(re.findall(r"^\s+(I|Peak):\s+(-?[\d.]+|-inf|nan)", end, re.M))
    try:
        return {"lufs": max(-70.0, float(got["I"])), "peak": max(-70.0, float(got["Peak"]))}
    except (KeyError, ValueError):
        return None


def _known(path: str, what: str, find: Any) -> Any:
    """Long recordings take seconds to measure, so each answer is kept until the file changes."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = f"{what}|{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}"
    with _lock:
        if key in (seen := _read()):
            return seen[key]
    found = find()
    if found is not None:
        with _lock:
            seen = _read()
            seen[key] = found
            part = _LEVELS.with_name(f".{_LEVELS.name}.{uuid.uuid4().hex[:8]}")
            try:
                part.write_text(json.dumps(dict(list(seen.items())[-200:])), encoding="utf-8")
                os.replace(part, _LEVELS)
            except OSError:
                part.unlink(missing_ok=True)
    return found


def _read() -> dict[str, Any]:
    try:
        seen = json.loads(_LEVELS.read_text(encoding="utf-8"))
        return seen if isinstance(seen, dict) else {}
    except (OSError, ValueError):
        return {}


def measure(path: str | Path) -> Optional[dict[str, float]]:
    return _known(str(path), "is", lambda: _measure(str(path)))


def plan(path: str | Path) -> dict[str, Any]:
    """{"gain", "filter"} that brings a file to the level. Gain 0 and no filter when it is there, silent or can't be read."""
    def find() -> Optional[dict[str, Any]]:
        now = _measure(str(path))
        if now is None:
            return None
        gain = min(MOST, TARGET - now["lufs"])
        if now["lufs"] < SILENT or abs(gain) <= CLOSE:
            return {"gain": 0.0, "filter": ""}
        # Holding the peaks down costs a little level, so try it and make up for that once.
        tried = _measure(str(path), _filter(gain))
        if tried and tried["lufs"] > SILENT:
            gain = min(MOST, gain + max(-1.5, min(1.5, TARGET - tried["lufs"])))
        return {"gain": round(gain, 2), "filter": _filter(gain)}
    return _known(str(path), f"plan {TAG}", find) or {"gain": 0.0, "filter": ""}


def audio_args(path: str | Path) -> list[str]:
    """How ffmpeg should write the sound of a copy of this file."""
    way = plan(path)["filter"]
    return ["-af", way, "-c:a", "aac", "-b:a", "256k"] if way else ["-c:a", "copy"]


def _copy(src: Path, out: Path, timeout: int) -> None:
    part = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:8]}.mp4")
    try:
        r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0",
                            "-c:v", "copy", *audio_args(src), "-movflags", "+faststart", str(part)],
                           capture_output=True, text=True, errors="replace", timeout=timeout)
        if r.returncode != 0 or not part.is_file() or part.stat().st_size < 1000:
            raise RuntimeError((r.stderr or "no file was written")[-240:])
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)


def level_in_place(mp4: Path) -> bool:
    """Bring a finished Short to the level. The picture isn't touched. False when it stays as it was."""
    try:
        if not on() or not plan(mp4)["filter"]:
            return False
        _copy(mp4, mp4, 120)
        return True
    except (OSError, subprocess.SubprocessError, RuntimeError) as e:
        log.warning("Sound level left as it was on %s: %s", mp4.name, e)
        return False


def copy_of(src: str | Path) -> str:
    """A copy of a recording at the level, next to it. The recording itself is never changed. The same path when none is needed."""
    src = Path(src)
    try:
        if not plan(src)["filter"]:
            return str(src)
        st = src.stat()
        out = src.with_name(f"{src.stem}_level_{hashlib.md5(f'{src.resolve()}|{st.st_size}|{st.st_mtime_ns}|{TAG}'.encode()).hexdigest()[:8]}.mp4")
        if not out.is_file():
            _copy(src, out, 900)
        return str(out)
    except (OSError, subprocess.SubprocessError, RuntimeError) as e:
        log.warning("Sound level left as it was on %s: %s", src.name, e)
        return str(src)


def check(path: str | Path) -> dict[str, Any]:
    """What a finished file measures, with a note when it isn't at the level. Never stops anything."""
    now = measure(path)
    if now is None:
        return {}
    off, note = now["lufs"] - TARGET, ""
    if on() and now["lufs"] >= SILENT and abs(off) > NOTICE:
        note = f"The sound is {abs(off):.0f} dB {'louder' if off > 0 else 'quieter'} than your other videos."
    return {**now, "note": note}
