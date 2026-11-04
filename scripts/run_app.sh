#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${IR_PY:-/home/three/ir-work/venvs/swerank/bin/python}"
PORT="${PORT:-8010}"
exec "$PY" -m uvicorn app.server:app --host "${HOST:-127.0.0.1}" --port "$PORT"

