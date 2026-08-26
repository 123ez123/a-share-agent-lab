#!/usr/bin/env bash
set -euo pipefail
DIR="$(dirname "$0")"
echo ">>> 同时启动前后端（后端端口 8000，前端端口 5173）"
"$DIR/run_backend_macos.sh" &
BACKEND_PID=$!
sleep 3
"$DIR/run_frontend_macos.sh" &
FRONTEND_PID=$!
trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null" EXIT
wait
