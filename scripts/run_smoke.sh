#!/usr/bin/env bash
set -euo pipefail

python3 -m unittest discover -s tests -v
python3 -m ir_tool.pipeline \
  --queries examples/queries.jsonl \
  --corpus examples/corpus.jsonl \
  --qrels examples/qrels.jsonl \
  --output /tmp/ir-baseline-results.jsonl \
  --top-k 3 \
  --seed 0
cat /tmp/ir-baseline-results.jsonl
