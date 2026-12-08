#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COLLECTOR="/Users/johnking/Desktop/A.I./porfolio review/master_portfolio_manager/portfolio_collector.py"

if [[ "${1:-}" != "--skip-collect" ]]; then
  python3 "$COLLECTOR" --lookback-days 3
fi

cd "$SCRIPT_DIR"
python3 "$SCRIPT_DIR/encrypt_and_build.py"

git add index.html .nojekyll
if git diff --staged --quiet; then
  echo "[portfolio-terminal] No dashboard changes to push."
else
  TS=$(TZ=America/New_York date +"%Y-%m-%d %H:%M ET")
  git commit -m "Sync mobile portfolio terminal ($TS)"
  git push origin main
  echo "[portfolio-terminal] Pushed live update to GitHub Pages."
fi
