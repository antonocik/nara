#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PORT="${APP_PORT:-12000}"
exec python -m uvicorn app.main:app --host "${APP_HOST:-0.0.0.0}" --port "$PORT"
