#!/usr/bin/env python3
"""Stop an update that changes the app but has no new version and change log entry.

  check_version.py --installed   compare with the app installed in ~/.clipcutter (deploy.sh)
  check_version.py --pushed      compare with origin/main (pre-push check)
"""

from __future__ import annotations

import filecmp
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE = Path.home() / ".clipcutter"
# What deploy.sh installs. ui_dist's page names its built files by content, so it stands for all of them.
SHIPPED = ("*.py", "index.html", "ui_dist/index.html", "motion_engine/src/**/*", "motion_engine/batch_render.mjs",
           "brand_assets/**/*", "wa_bridge/*.mjs", "wa_bridge/package.json")
SHIPPED_IN_GIT = (":(glob)*.py", "index.html", "ui_dist", "motion_engine/src", "motion_engine/batch_render.mjs",
                  "brand_assets", "wa_bridge")


def read_version(source: str) -> tuple:
    """The newest version in a cc_changelog.py, as numbers. () if there is none."""
    m = re.search(r'"version": "(\d+)\.(\d+)\.(\d+)"', source)
    return tuple(int(n) for n in m.groups()) if m else ()


def problem(changed: list[str], new: tuple, old: tuple) -> str:
    if not changed or new > old:
        return ""
    shown = ", ".join(changed[:4]) + (f" and {len(changed) - 4} more" if len(changed) > 4 else "")
    return (f"The app changed ({shown}) but the version is still {'.'.join(map(str, new)) or 'missing'}.\n"
            "Add an entry with a higher version at the top of RELEASES in cc_changelog.py, saying what changed.")


def changed_since_installed(root: Path, live: Path) -> list[str]:
    out = []
    for pattern in SHIPPED:
        for f in sorted(root.glob(pattern)):
            rel = f.relative_to(root)
            if f.is_file() and f.name != ".DS_Store" and not (
                    (live / rel).is_file() and filecmp.cmp(f, live / rel, shallow=False)):
                out.append(str(rel))
    return out


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def main(argv: list[str]) -> int:
    if argv == ["--installed"]:
        new = read_version((ROOT / "cc_changelog.py").read_text(encoding="utf-8"))
        there = LIVE / "cc_changelog.py"
        old = read_version(there.read_text(encoding="utf-8")) if there.is_file() else ()
        changed = changed_since_installed(ROOT, LIVE)
    elif argv == ["--pushed"]:
        # Compare commits, not the working folder: only commits get pushed.
        diff = git("diff", "--name-only", "origin/main", "HEAD", "--", *SHIPPED_IN_GIT)
        if diff.returncode != 0:
            print(f"ERROR: could not compare with origin/main: {diff.stderr.strip()}", file=sys.stderr)
            return 1
        changed = diff.stdout.split("\n")[:-1]
        new = read_version(git("show", "HEAD:cc_changelog.py").stdout)
        old = read_version(git("show", "origin/main:cc_changelog.py").stdout)
    else:
        print(__doc__, file=sys.stderr)
        return 64
    msg = problem(changed, new, old)
    if msg:
        print(f"ERROR: {msg}", file=sys.stderr)
        return 1
    print(f"  ✓ Version {'.'.join(map(str, new))}" + ("" if changed else " (nothing in the app changed)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
