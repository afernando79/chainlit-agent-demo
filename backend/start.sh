#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

export USE_MOCK_DB="${USE_MOCK_DB:-true}"
export DATABASE_URL="${DATABASE_URL:-}"

echo "Starting backend (USE_MOCK_DB=${USE_MOCK_DB}) on http://localhost:8000"
uv run uvicorn main:app --reload --host 0.0.0.0 --port 8000 --reload
