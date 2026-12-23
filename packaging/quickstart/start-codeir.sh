#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND="$ROOT/backend"
RUNTIME_DIR="${CODEIR_RUNTIME_DIR:-$HOME/.codeir/runtime}"
PYTHON="$RUNTIME_DIR/venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  echo "CodeIR runtime was not found. Run scripts/install-codeir.sh first." >&2
  exit 1
fi
export PYTHONPATH="$BACKEND${PYTHONPATH:+:$PYTHONPATH}"
cd "$BACKEND"
exec "$PYTHON" -m codeir.server --host "${CODEIR_HOST:-127.0.0.1}" --port "${CODEIR_PORT:-8765}"
