#!/bin/bash
# Run round-1 repairs for all tasks that do not have a repair.json yet, three at a time.
mkdir -p /tmp/fb_logs
cd /mnt/f/IR/IR
export FEEDBACK_WORK=/home/three/ir-work/feedback
PY=/home/three/ir-work/venvs/swerank/bin/python
run_one() {
  qid=$1
  if [ -f "/mnt/f/IR/IR/.scratch/fb_runs/$qid/r1/repair.json" ]; then echo "$qid already done"; return; fi
  $PY -m scripts.feedback.repair \
    --qid "$qid" \
    --source-tree "/mnt/f/IR/IR/.scratch/fb_runs/$qid/repo" \
    --issue-file "/home/three/ir-work/feedback/issues/$qid.md" \
    --retrieval "/mnt/f/IR/IR/.scratch/fb_runs/$qid/r1/retrieval.json" \
    --label r1 --out "/mnt/f/IR/IR/.scratch/fb_runs/$qid/r1" --timeout 600 \
    > "/tmp/fb_logs/$qid.r1repair.log" 2>&1
  echo "$qid repair exit=$?"
}
i=0
for qid in django__django-14311 django__django-16315 django__django-16560 sphinx-doc__sphinx-9229 sympy__sympy-23262 sympy__sympy-24213; do
  run_one "$qid" &
  i=$((i+1))
  if [ $((i % 3)) -eq 0 ]; then wait; fi
done
wait
echo REPAIRS_DONE

