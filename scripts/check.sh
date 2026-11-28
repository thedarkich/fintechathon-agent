#!/bin/bash
# Everything that must pass before a commit, all offline and free: lint, the tests (the evaluation sets run among
# them, one test per case, with the built-in planner), and the frontend's type check and build.
# The evaluation reports themselves: cd backend && uv run python -m app.evals ../evals/*.jsonl --out ../docs/eval
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== ruff"
(cd backend && uv run ruff check app tests)
echo "== tests and evaluation sets"
(cd backend && uv run pytest -q)
echo "== frontend type check and build"
build_log="${TMPDIR:-/tmp}/bank-agent-build.log"
# on a machine with nvm, its npm (under WSL the Windows npm can come first on PATH and cannot build here)
if [ -s "$HOME/.nvm/nvm.sh" ]; then set +u; . "$HOME/.nvm/nvm.sh" >/dev/null; set -u; fi
(cd frontend && npm run build > "$build_log" 2>&1) || { tail -n 30 "$build_log"; exit 1; }
tail -n 1 "$build_log"
echo "== WeChat AI skill contract (miniprogram/agent: WeChat's limits, mcp.json in step, each interface run offline)"
node miniprogram/scripts/check-skill.js
node miniprogram/scripts/check-visuals.js

echo "== browser tests (the live demo's flows, against the build above)"
if [ ! -d e2e/node_modules ]; then
  echo "skipped: run (cd e2e && npm ci) once; it needs a Chrome (CHROME=... or npx playwright install chromium)"
  exit 0
fi
if [ -z "${CHROME:-}" ]; then  # on the team's machine: the headless Chrome the demo-video tools fetched
  shell=$(ls -d "$HOME"/.cache/hyperframes/chrome/chrome-headless-shell/*/chrome-headless-shell-linux64/chrome-headless-shell 2>/dev/null | head -1 || true)
  if [ -n "$shell" ]; then
    export CHROME=$shell
    [ -f submission/video/work/ffroot/libpath ] && export LD_LIBRARY_PATH="$(cat submission/video/work/ffroot/libpath)"
  fi
fi
e2e_log="${TMPDIR:-/tmp}/bank-agent-e2e.log"
(cd e2e && npm test > "$e2e_log" 2>&1) || { grep -E "^(not ok|ok)|error:|waiting for" "$e2e_log" | head -40; exit 1; }
grep -E "^# (pass|fail)" "$e2e_log" | tr '\n' ' '; echo
