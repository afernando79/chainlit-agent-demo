#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"

# Trap Ctrl-C and kill both child processes cleanly
trap 'echo; echo "Stopping..."; kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; wait' INT TERM

echo "==> Starting backend..."
bash "$ROOT/backend/start.sh" &
BACKEND_PID=$!

# Give the backend a moment to bind before the frontend starts
sleep 2

echo "==> Starting frontend..."
bash "$ROOT/frontend/start.sh" &
FRONTEND_PID=$!

echo ""
echo "  Backend:  http://localhost:8000"
echo "  Frontend: http://localhost:8080"
echo ""
echo "Press Ctrl-C to stop both."

wait $BACKEND_PID $FRONTEND_PID
