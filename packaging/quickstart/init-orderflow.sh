#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-$HOME/CodeIR-Projects/OrderFlow-Demo}"
BUNDLE="$ROOT/examples/orderflow-demo.bundle"
if ! command -v git >/dev/null 2>&1; then echo "Git was not found on PATH." >&2; exit 1; fi
if [[ -e "$TARGET" ]]; then
  if [[ ! -d "$TARGET/.git" ]]; then echo "Target exists and is not a Git repository: $TARGET" >&2; exit 1; fi
  echo "OrderFlow example already exists: $TARGET"
  exit 0
fi
mkdir -p "$(dirname "$TARGET")"
git clone --quiet "$BUNDLE" "$TARGET"
echo "OrderFlow example: $TARGET"
echo "Customer report: $ROOT/examples/orderflow/issue.md"
