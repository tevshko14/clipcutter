"""Run the test suite against a throwaway copy of ~/.clipcutter.

    ~/.clipcutter/venv/bin/python tests/run_isolated.py [unittest args]

Several tests write through the real settings, database and thumbnail folders. Running
`unittest discover` directly therefore edits live data. This wrapper points HOME at a temp folder:
large read-only folders are linked, anything tests may write is copied, and API keys are blanked.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
LINKED = ("venv", "chatterbox_venv", "models", "whisper_models", "faster_whisper_models", "bin", "motion_engine", "luts")
COPIED = ("sessions", "clipcutter.db", "clipcutter.db-wal", "thumbnail_studio", "brand_assets", "custom_motion_cache", "motion_audio", "motion_assets", "custom_motion_history.json")
SECRET = re.compile(r"key|token|secret|password|cookie", re.I)


def seed(home: Path) -> None:
    live, app = Path.home() / ".clipcutter", home / ".clipcutter"
    for d in (app / "roughcut", app / "shorts_cache", home / "ClipCutter_Shorts", home / "Downloads", home / "Desktop"):
        d.mkdir(parents=True)
    for name in LINKED:
        if (live / name).exists():
            (app / name).symlink_to(live / name)
    for name in COPIED:
        if (live / name).exists():
            subprocess.run(["cp", "-cRp", str(live / name), str(app)], check=True)  # APFS clone: instant
    for job in (live / "roughcut").glob("*"):
        subprocess.run(["cp", "-cRp", str(job), str(app / "roughcut")], check=True)
    for name in (".nvm", ".local"):
        if (Path.home() / name).exists():
            (home / name).symlink_to(Path.home() / name)
    hf_cache = Path.home() / ".cache" / "huggingface"
    if hf_cache.exists():
        (home / ".cache").mkdir(parents=True, exist_ok=True)
        (home / ".cache" / "huggingface").symlink_to(hf_cache)
    cfg = {}
    if (live / "config.json").is_file():
        cfg = json.loads((live / "config.json").read_text(encoding="utf-8"))
        cfg = {k: "" if isinstance(v, str) and SECRET.search(k) else v for k, v in cfg.items()}
    # Settings hold NeonProject's full path, so a new HOME alone doesn't move it. A project made in the
    # real Production folder ends up on the Planner the next time the app starts.
    neon, stand_in = Path(cfg.get("neon_project_dir") or PROJECT.parent / "NeonProject").expanduser(), home / "NeonProject"
    (stand_in / "Production").mkdir(parents=True)
    for item in neon.glob("*"):
        if item.name != "Production":
            (stand_in / item.name).symlink_to(item)
    if (neon / "Production" / "_Analytics").is_dir():
        subprocess.run(["cp", "-cRp", str(neon / "Production" / "_Analytics"), str(stand_in / "Production")], check=True)
    cfg["neon_project_dir"] = str(stand_in)
    (app / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    # The clipboard is shared with the real desktop, so tests get a pbcopy that does nothing.
    (home / "bin").mkdir()
    (home / "bin" / "pbcopy").write_text("#!/bin/sh\ncat > /dev/null\n", encoding="utf-8")
    (home / "bin" / "pbcopy").chmod(0o755)


def main() -> int:
    home = Path(tempfile.mkdtemp(prefix="clipcutter_tests_"))
    try:
        seed(home)
        env = {k: v for k, v in os.environ.items() if k != "__PYVENV_LAUNCHER__"}
        env.update(HOME=str(home), PATH=f"{home / 'bin'}:{env.get('PATH', '')}", PYTHONDONTWRITEBYTECODE="1", PIP_NO_INDEX="1", CLIPCUTTER_TESTS_ISOLATED="1")
        args = sys.argv[1:] or ["discover", "-s", "tests", "-v"]
        return subprocess.run([sys.executable, "-m", "unittest", *args], cwd=PROJECT, env=env).returncode
    finally:
        shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
