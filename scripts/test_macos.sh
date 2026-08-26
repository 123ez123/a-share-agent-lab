#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../services/trading-core"
exec .venv/bin/python -m pytest tests/ -q
