#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if ! python -c "import fastapi, uvicorn, httpx, pypdf, docx, pandas, openpyxl, multipart" 2>/dev/null; then
  echo "Memasang dependensi…"
  python -m pip install -q -r requirements.txt
fi

PORT="${APP_PORT:-12000}"
exec python -m uvicorn app.main:app --host "${APP_HOST:-0.0.0.0}" --port "$PORT"
