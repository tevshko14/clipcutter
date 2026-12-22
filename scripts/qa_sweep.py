#!/usr/bin/env python3
"""Automated ClipCutter QA Sweep (run automatically on every git push via .git/hooks/pre-push).

Verifies that an app change has a new version and change log entry, then:
  1. Python syntax across every *.py module
  2. JavaScript syntax across every <script> block in index.html
  3. TypeScript type-check (tsc --noEmit) across motion_engine/
  4. Full regression test suite (tests/run_isolated.py)
"""

from __future__ import annotations

import os
import py_compile
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def step(msg: str):
    print(f"\n[QA] {msg}")


def main() -> int:
    # An update that changes the app needs a new version and a change log entry
    if subprocess.run([sys.executable, str(ROOT / "scripts" / "check_version.py"), "--pushed"]).returncode != 0:
        return 1

    # 1. Python compile check on all top-level modules
    step("1/4 Checking Python syntax across all modules...")
    py_files = sorted(ROOT.glob("*.py"))
    for pf in py_files:
        py_compile.compile(str(pf), doraise=True)
    print(f"     OK ({len(py_files)} Python files)")

    # 2. JavaScript syntax check on index.html
    step("2/4 Checking JavaScript syntax in index.html...")
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)
    node_bin = None
    nvm_root = Path.home() / ".nvm" / "versions" / "node"
    if nvm_root.is_dir():
        for v in sorted(nvm_root.iterdir(), key=lambda p: p.name, reverse=True):
            if (v / "bin" / "node").is_file():
                node_bin = str(v / "bin" / "node")
                break
    node_bin = node_bin or "node"
    checked = 0
    for s in scripts:
        if not s.strip():
            continue
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
            tf.write(s)
            tmp_js = tf.name
        try:
            r = subprocess.run([node_bin, "--check", tmp_js], capture_output=True, text=True)
            if r.returncode != 0:
                print(f"     FAIL: JS syntax error:\n{r.stderr}")
                return 1
            checked += 1
        finally:
            try:
                os.unlink(tmp_js)
            except OSError:
                pass
    print(f"     OK ({checked} script block(s))")

    # 3. TypeScript check on motion_engine/
    step("3/4 Type-checking Remotion motion_engine (tsc --noEmit)...")
    eng = ROOT / "motion_engine"
    tsc = eng / "node_modules" / ".bin" / "tsc"
    if tsc.exists():
        env = os.environ.copy()
        if node_bin and os.path.isabs(node_bin):
            env["PATH"] = str(Path(node_bin).parent) + ":" + env.get("PATH", "")
        r = subprocess.run([str(tsc), "--noEmit"], cwd=str(eng), env=env, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"     FAIL: TypeScript error:\n{r.stdout}\n{r.stderr}")
            return 1
        print("     OK (motion_engine tsc clean)")
    else:
        print("     SKIP (motion_engine/node_modules not present)")

    # 4. Run full automated QA regression suite (use ClipCutter Python 3.12 venv if present)
    step("4/4 Running automated QA regression suite...")
    py_exec = Path.home() / ".clipcutter" / "venv" / "bin" / "python"
    runner = str(py_exec) if py_exec.is_file() else sys.executable
    # Allow skipping slow live Remotion render only if QA_FAST=1; full suite runs by default!
    r = subprocess.run(
        [runner, str(ROOT / "tests" / "run_isolated.py")],  # never on the live database and files
        cwd=str(ROOT),
    )
    if r.returncode != 0:
        print("     FAIL: QA regression tests failed — push aborted!")
        return 1

    print("\n[QA] ALL PRE-PUSH QA CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
