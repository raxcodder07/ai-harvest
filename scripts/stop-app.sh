#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT/logs"

for name in frontend backend; do
  pid_file="$LOG_DIR/${name}.pid"
  if [ -f "$pid_file" ]; then
    pid="$(cat "$pid_file")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
    rm -f "$pid_file"
  fi
done

if command -v notify-send >/dev/null 2>&1; then
  notify-send "AI HARVEST" "Background services stopped." --icon=ai-harvest
fi
