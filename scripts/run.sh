#!/usr/bin/env bash
# =====================================================================
# scripts/run.sh — start Violinist with one command.
#
#   scripts/run.sh        Normal use. Installs/updates packages if needed,
#                         builds the frontend, starts the server, opens
#                         http://localhost:8000 in your browser.
#   scripts/run.sh dev    Live editing. Python server auto-reloads on save
#                         (port 8000) + Vite dev server with instant
#                         updates (port 5173). Opens http://localhost:5173.
#
# Stop with Ctrl+C.
#
# Needs: uv (Python tool, https://docs.astral.sh/uv/) and Node.js + npm.
# Data lives in ~/Violinist (created on first start).
# =====================================================================

set -euo pipefail

MODE="${1:-normal}"

# Always work from the repo root, wherever the script is called from.
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

API_HOST="127.0.0.1"   # local only: other computers on the network can't connect
API_PORT=8000
DEV_PORT=5173          # must match vite.config.js

# --- Check tools -------------------------------------------------------
for tool in uv npm; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing '$tool'. See README.md → Install." >&2
    exit 1
  fi
done

# --- Python packages ---------------------------------------------------
# --inexact: install what pyproject.toml needs but do NOT remove other
# packages already in .venv (e.g. Jupyter for notebooks/).
echo "→ Python packages"
uv sync --inexact --quiet

# --- Frontend packages -------------------------------------------------
# Re-run npm install only when package.json changed since the last install
# (npm writes node_modules/.package-lock.json on every install).
echo "→ Frontend packages"
if [ ! -f frontend/node_modules/.package-lock.json ] ||
   [ frontend/package.json -nt frontend/node_modules/.package-lock.json ]; then
  (cd frontend && npm install --no-fund --no-audit)
fi

# --- Helpers -------------------------------------------------------------
# Open a URL once the server answers /api/health (gives up after ~15 s).
open_when_ready() {
  local url="$1"
  for _ in $(seq 1 30); do
    if curl -fs "http://$API_HOST:$API_PORT/api/health" >/dev/null 2>&1; then
      command -v open >/dev/null && open "$url"   # macOS 'open' = default browser
      return
    fi
    sleep 0.5
  done
  echo "Server did not answer in time; open $url yourself." >&2
}

# --- Start -------------------------------------------------------------
case "$MODE" in
  normal)
    echo "→ Building frontend"
    (cd frontend && npm run build --silent)
    echo "→ Violinist at http://localhost:$API_PORT  (Ctrl+C to stop)"
    open_when_ready "http://localhost:$API_PORT" &
    exec uv run uvicorn backend.app:app --host "$API_HOST" --port "$API_PORT"
    ;;

  dev)
    echo "→ Dev mode: API on :$API_PORT (auto-reload), app on http://localhost:$DEV_PORT"
    # Start the API in the background; stop it when this script exits.
    uv run uvicorn backend.app:app --host "$API_HOST" --port "$API_PORT" \
      --reload --reload-dir backend &
    API_PID=$!
    trap 'kill "$API_PID" 2>/dev/null || true' EXIT INT TERM
    open_when_ready "http://localhost:$DEV_PORT" &
    (cd frontend && npm run dev)
    ;;

  *)
    echo "Usage: scripts/run.sh [dev]" >&2
    exit 2
    ;;
esac
