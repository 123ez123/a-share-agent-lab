#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../services/trading-core"
exec .venv/bin/python -m uvicorn ashare_agent.api.server:app --host 127.0.0.1 --port 8000 --reload
