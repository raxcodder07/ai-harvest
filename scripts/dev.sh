#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -f .env ]; then
  echo "Missing .env — copy .env.example to .env and set AI_HARVEST_MASTER_KEY & AI_HARVEST_JWT_SECRET." >&2
  exit 1
fi

echo "[AI HARVEST] Applying database migrations..."
uv run alembic upgrade head

echo "[AI HARVEST] Starting FastAPI backend on http://127.0.0.1:8000 ..."
uv run uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!

cleanup() {
  echo "[AI HARVEST] Shutting down..."
  kill "$API_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if [ -d "$ROOT/apps/frontend/.next" ]; then
  echo "[AI HARVEST] Starting Next.js production server on http://127.0.0.1:3000 ..."
  cd "$ROOT/apps/frontend" && npm run start
else
  echo "[AI HARVEST] Frontend not built yet. Run: (cd apps/frontend && npm run build)"
  wait "$API_PID"
fi
