#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME_DIR="${CODEIR_RUNTIME_DIR:-$HOME/.codeir/runtime}"
CORE_ONLY="${CODEIR_CORE_ONLY:-0}"
INIT_ORDERFLOW="${CODEIR_INIT_ORDERFLOW:-0}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --core-only) CORE_ONLY=1 ;;
    --init-orderflow) INIT_ORDERFLOW=1 ;;
    --runtime-dir) RUNTIME_DIR="${2:?missing runtime directory}"; shift ;;
    --example-dir) EXAMPLE_DIR="${2:?missing example directory}"; shift ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

PYTHON=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)'; then
    PYTHON="$candidate"
    break
  fi
done
if [[ -z "$PYTHON" ]]; then
  echo "Python 3.11 or newer was not found on PATH." >&2
  exit 1
fi

ARGS=("$ROOT/backend/codeir/bootstrap.py" --install --backend-dir "$ROOT/backend" --runtime-dir "$RUNTIME_DIR")
if [[ "$CORE_ONLY" == "1" ]]; then ARGS+=(--core-only); fi
"$PYTHON" "${ARGS[@]}"

if [[ "$INIT_ORDERFLOW" == "1" ]]; then
  bash "$ROOT/scripts/init-orderflow.sh" "${EXAMPLE_DIR:-$HOME/CodeIR-Projects/OrderFlow-Demo}"
fi

echo "CodeIR runtime is ready: $RUNTIME_DIR"
echo "Start the backend with: $ROOT/scripts/start-codeir.sh"
