#!/bin/bash
# One-click start on macOS and Linux (一键启动-Mac.command runs this). Options are passed on to scripts/start.py:
# --local (this computer only), --port N, --rebuild.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
  [ -x "$HOME/.local/bin/uv" ] && export PATH="$HOME/.local/bin:$PATH"
fi
if ! command -v uv >/dev/null 2>&1; then
  echo "需要 uv（Python 工具，会自动准备 Python 3.11）。"
  echo "  uv (the Python tool; it fetches Python 3.11 itself) is needed."
  read -r -p "现在用官方脚本安装吗？Install it now with the official script (astral.sh)? [y/N] " answer
  if [[ "$answer" =~ ^[Yy] ]]; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  else
    echo "请先安装 uv：https://docs.astral.sh/uv/  Install uv first: https://docs.astral.sh/uv/"
    exit 1
  fi
fi
# a machine with nvm: its node (on WSL the Windows npm can come first on PATH and cannot build here)
if [ -s "$HOME/.nvm/nvm.sh" ]; then set +u; . "$HOME/.nvm/nvm.sh" >/dev/null; set -u; fi

exec uv run --project backend python scripts/start.py "$@"
