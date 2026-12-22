#!/usr/bin/env bash
# ClipCutter Verified Pre-Flight & Atomic Dual-Target Deploy Script
# Usage: ./deploy.sh [--skip-tests] [--check-only]
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
LIVE_DIR="$HOME/.clipcutter"
MIRROR_DIR="$HOME/.clipcutter/repo"
VENV_PY="$LIVE_DIR/venv/bin/python"
SKIP_TESTS=0
CHECK_ONLY=0

for arg in "$@"; do
  case "$arg" in
    --skip-tests) SKIP_TESTS=1 ;;
    --check-only) CHECK_ONLY=1 ;;
    *) printf 'Unknown option %s\n' "$arg" >&2; exit 64 ;;
  esac
done

echo "============================================================"
echo " ClipCutter Pre-Flight & Deploy Gate"
echo "============================================================"

echo "[1/6] Syntax-checking all Python modules..."
python3 -m py_compile "$REPO_DIR"/*.py
echo "  ✓ All Python files compiled cleanly."

echo "[2/6] Checking index.html JS syntax & frontend JSX component imports..."
node - "$REPO_DIR" <<'NODE'
const fs = require('fs');
const path = require('path');
const repo = process.argv[2];

// 1. Validate index.html script blocks
const html = fs.readFileSync(path.join(repo, 'index.html'), 'utf8');
const scripts = html.match(/<script>([\s\S]*?)<\/script>/g) || [];
scripts.forEach((blk, idx) => {
  try {
    new Function(blk.replace(/^<script>|<\/script>$/g, ''));
  } catch (e) {
    console.error(`ERROR in index.html <script> #${idx + 1}:`, e.message);
    process.exit(1);
  }
});

// 2. Verify every <PascalCase ...> JSX tag in frontend/src is imported or declared in the file
const IGNORE = new Set(['React', 'Fragment', 'Suspense', 'StrictMode', 'Error', 'Object', 'Array', 'Map', 'Set', 'Date', 'Math', 'Number', 'String', 'Boolean', 'Promise', 'JSON', 'URL']);
function walk(dir, out = []) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, ent.name);
    if (ent.isDirectory()) walk(p, out);
    else if (ent.name.endsWith('.jsx') || ent.name.endsWith('.tsx')) out.push(p);
  }
  return out;
}
let errs = 0;
for (const file of walk(path.join(repo, 'frontend', 'src'))) {
  const src = fs.readFileSync(file, 'utf8');
  const declared = new Set(IGNORE);
  // Capture imports: import Foo, { Bar, Baz as Qux } from ...
  for (const m of src.matchAll(/import\s+([\s\S]*?)\s+from\s+['"][^'"]+['"]/g)) {
    const clause = m[1];
    for (const id of clause.matchAll(/\b([A-Z][A-Za-z0-9_]*)\b/g)) declared.add(id[1]);
  }
  // Capture local functions, consts, classes, destructured props
  for (const m of src.matchAll(/(?:function|class|const|let|var)\s+([A-Z][A-Za-z0-9_]*)\b/g)) {
    declared.add(m[1]);
  }
  for (const m of src.matchAll(/(?:[,{:]\s*)([A-Z][A-Za-z0-9_]*)\s*(?:=|,|\}|\))/g)) {
    declared.add(m[1]);
  }
  // Strip string literals & comments lightly before scanning JSX opening tags
  const cleaned = src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
  const missing = new Set();
  for (const m of cleaned.matchAll(/<([A-Z][A-Za-z0-9_]*)(?=[\s/>])/g)) {
    const tag = m[1];
    if (!declared.has(tag)) missing.add(tag);
  }
  if (missing.size > 0) {
    console.error(`MISSING JSX IMPORT/DECL in ${path.relative(repo, file)}: ${[...missing].join(', ')}`);
    errs++;
  }
}
if (errs > 0) process.exit(1);
console.log('  ✓ index.html JS & all frontend JSX component references verified.');
NODE

echo "[3/6] TypeScript check (motion_engine) + Vite production build (frontend)..."
(cd "$REPO_DIR/motion_engine" && npx tsc --noEmit)
(cd "$REPO_DIR/frontend" && npm run build)
echo "  ✓ Remotion TS + Frontend UI built cleanly."
python3 "$REPO_DIR/scripts/check_version.py" --installed

if [[ "$SKIP_TESTS" -eq 0 ]]; then
  echo "[4/6] Running full ClipCutter QA test suite..."
  PY_BIN="$VENV_PY"
  [[ -x "$PY_BIN" ]] || PY_BIN="python3"
  (cd "$REPO_DIR" && "$PY_BIN" tests/run_isolated.py)
  echo "  ✓ All QA regression tests passed!"
else
  echo "[4/6] Skipping test suite (--skip-tests)."
fi

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  echo "Check-only complete — skipping live deploy."
  exit 0
fi

echo "[5/6] Syncing cleanly to $LIVE_DIR and $MIRROR_DIR..."
for DST in "$LIVE_DIR" "$MIRROR_DIR"; do
  mkdir -p "$DST/ui_dist" "$DST/motion_engine/src" "$DST/brand_assets" "$DST/wa_bridge"
  cp "$REPO_DIR"/*.py "$DST/"
  cp "$REPO_DIR/index.html" "$DST/"
  rsync -a --delete "$REPO_DIR/ui_dist/" "$DST/ui_dist/"
  rsync -a "$REPO_DIR/motion_engine/src/" "$DST/motion_engine/src/"
  rsync -a "$REPO_DIR/brand_assets/" "$DST/brand_assets/"
  rsync -a "$REPO_DIR/wa_bridge/" "$DST/wa_bridge/"
  cp "$REPO_DIR/motion_engine/batch_render.mjs" "$DST/motion_engine/batch_render.mjs"
done

# Clear Remotion bundle cache only if any .tsx source is newer than the bundle
BUNDLE_DIR="$LIVE_DIR/motion_engine/.remotion-bundle"
if [[ -d "$BUNDLE_DIR" ]]; then
  if [[ -n "$(find "$LIVE_DIR/motion_engine/src" -name '*.tsx' -newer "$BUNDLE_DIR" 2>/dev/null | head -n 1)" ]]; then
    echo "  ↻ .tsx templates updated — clearing stale Remotion bundle cache."
    rm -rf "$BUNDLE_DIR" "$MIRROR_DIR/motion_engine/.remotion-bundle"
  fi
fi

echo "[6/6] Restarting ClipCutter.app & verifying live health..."
osascript -e 'quit app "ClipCutter"' 2>/dev/null || true
pkill -f "clipcutter.py" 2>/dev/null || true
pkill -f "wa_bridge/bridge.mjs" 2>/dev/null || true
pkill -f "_look[12]_.*_tmp\.mp4" 2>/dev/null || true
sleep 1.2
# Ensure no stale process holds :5557 before relaunching
lsof -ti :5557 | xargs kill -9 2>/dev/null || true
sleep 0.4
open -a /Applications/ClipCutter.app

check_clipcutter_health() {
  curl -fsS --connect-timeout 1 --max-time 5 "http://127.0.0.1:5557$1" 2>/dev/null |
    python3 -c 'import json, sys
try:
    data = json.load(sys.stdin)
    sys.exit(0 if isinstance(data, dict) and data.get("ok") is True else 1)
except (ValueError, OSError):
    sys.exit(1)'
}

for _ in $(seq 1 30); do
  if check_clipcutter_health /api/shorts/status && check_clipcutter_health /api/system/storage; then
    echo "============================================================"
    echo " ✓ ClipCutter deployed, verified & healthy on :5557!"
    echo "============================================================"
    exit 0
  fi
  sleep 0.5
done

echo "ERROR: ClipCutter did not respond on :5557 after 30 health attempts"
exit 1
