#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

export BACKEND_URL="${BACKEND_URL:-http://localhost:8000}"

echo "Starting frontend (BACKEND_URL=${BACKEND_URL}) on http://localhost:8080"
uv run chainlit run app.py --host 0.0.0.0 --port 8080 -w
