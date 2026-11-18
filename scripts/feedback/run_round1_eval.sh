#!/bin/bash
mkdir -p /tmp/fb_logs
cd /mnt/f/IR/IR
export FEEDBACK_WORK=/home/three/ir-work/feedback
PY=/home/three/ir-work/venvs/swerank/bin/python
run_one() {
  qid=$1
  $PY -m scripts.feedback.evaluate --qid "$qid" \
    --tree "/mnt/f/IR/IR/.scratch/fb_runs/$qid/r1/repo" \
    --label r1 --out "/mnt/f/IR/IR/.scratch/fb_runs/$qid/r1" \
    > "/tmp/fb_logs/$qid.r1eval.log" 2>&1
  echo "$qid eval exit=$?"
}
# wait until every r1 repair.json exists (repairs run in a separate session)
for i in $(seq 1 120); do
  n=$(ls /mnt/f/IR/IR/.scratch/fb_runs/*/r1/repair.json 2>/dev/null | wc -l)
  if [ "$n" -ge 6 ]; then break; fi
  sleep 15
done
echo "repairs found: $(ls /mnt/f/IR/IR/.scratch/fb_runs/*/r1/repair.json 2>/dev/null | wc -l)"
i=0
for qid in django__django-14311 django__django-16315 django__django-16560 sphinx-doc__sphinx-9229 sympy__sympy-23262 sympy__sympy-24213; do
  run_one "$qid" &
  i=$((i+1))
  if [ $((i % 3)) -eq 0 ]; then wait; fi
done
wait
echo EVALS_DONE

