#!/bin/bash
# Round 1: retrieval with the original issue text, using the existing adaptive search system.
cd /mnt/f/IR/IR
export FEEDBACK_WORK=/home/three/ir-work/feedback
export IR_WORK=/home/three/ir-work/feedback
PY=/home/three/ir-work/venvs/swerank/bin/python
for qid in django__django-14311 django__django-16315 django__django-16560 sphinx-doc__sphinx-9229 sympy__sympy-23262 sympy__sympy-24213; do
  $PY -m scripts.feedback.run_retrieval \
    --qid "$qid" \
    --query-file "/home/three/ir-work/feedback/issues/$qid.md" \
    --method adaptive --top-k 10 --expand-budget 10 --hops 1 --depth 200 \
    --label r1 \
    --out "/mnt/f/IR/IR/.scratch/fb_runs/$qid/r1/retrieval.json" > "/tmp/fb_logs/$qid.r1ret.log" 2>&1
  echo "$qid retrieval exit=$?"
done

