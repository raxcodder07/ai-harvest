#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"

BACKEND_URL="http://127.0.0.1:8000"
FRONTEND_URL="http://127.0.0.1:3000"

# Ensure user-local binaries (uv, node via nvm) are on PATH when launched from GNOME menu
export PATH="$HOME/.local/bin:$HOME/.nvm/versions/node/v20.20.2/bin:$PATH"

cd "$ROOT"

if [ ! -f "$ROOT/.env" ]; then
  if command -v notify-send >/dev/null 2>&1; then
    notify-send "AI HARVEST" "Missing .env file in $ROOT" --icon=ai-harvest
  fi
  exit 1
fi

# Start backend if not already healthy
if ! curl -sf --max-time 1 "$BACKEND_URL/api/v1/health" >/dev/null 2>&1; then
  uv run alembic upgrade head >>"$LOG_DIR/backend.log" 2>&1 || true
  nohup uv run uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 \
    >>"$LOG_DIR/backend.log" 2>&1 </dev/null &
  echo $! >"$LOG_DIR/backend.pid"
fi

# Start frontend if not already responding
if ! curl -sf --max-time 1 "$FRONTEND_URL/" >/dev/null 2>&1; then
  if [ -d "$ROOT/apps/frontend/.next" ]; then
    (
      cd "$ROOT/apps/frontend"
      nohup npm run start >>"$LOG_DIR/frontend.log" 2>&1 </dev/null &
      echo $! >"$LOG_DIR/frontend.pid"
    )
  fi
fi

# Wait briefly for services to come online
for _ in $(seq 1 40); do
  if curl -sf --max-time 1 "$BACKEND_URL/api/v1/health" >/dev/null 2>&1 && \
     curl -sf --max-time 1 "$FRONTEND_URL/" >/dev/null 2>&1; then
    break
  fi
  sleep 0.5
done

# Open in default browser (or Chromium app window if available)
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$FRONTEND_URL" >/dev/null 2>&1 &
elif [ -x /snap/bin/chromium ]; then
  /snap/bin/chromium --app="$FRONTEND_URL" >/dev/null 2>&1 &
fi
