#!/bin/bash
# Verify each task's test environment: the FAIL_TO_PASS test must fail at the base commit.
cd /mnt/f/IR/IR
export FEEDBACK_WORK=/home/three/ir-work/feedback
PY=/home/three/ir-work/venvs/swerank/bin/python
mkdir -p /tmp/fb_logs
run_one() {
  qid=$1
  $PY -m scripts.feedback.evaluate --qid "$qid" \
    --tree "/mnt/f/IR/IR/.scratch/fb_runs/$qid/repo" \
    --label baseline --out "/mnt/f/IR/IR/.scratch/fb_runs/$qid/baseline" \
    > "/tmp/fb_logs/$qid.baseline.log" 2>&1
  echo "$qid baseline exit=$?"
}
all=(django__django-14311 django__django-16315 django__django-16560 sphinx-doc__sphinx-9229 sympy__sympy-23262 sympy__sympy-24213)
i=0
for q in "${all[@]}"; do
  run_one "$q" &
  i=$((i+1))
  if [ $((i % 3)) -eq 0 ]; then wait; fi
done
wait
echo done

