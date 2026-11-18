#!/bin/bash
set -u
cd /mnt/f/IR/IR
export FEEDBACK_WORK=/home/three/ir-work/feedback
PY=/home/three/ir-work/venvs/swerank/bin/python
BASE=/mnt/f/IR/IR/.scratch/fb_runs
LOG=/mnt/f/IR/IR/.scratch/fb_runs/_finalize.log
mkdir -p /mnt/f/IR/IR/results/feedback
echo "start $(date +%T)" > $LOG

for i in $(seq 1 60); do
  [ -f "$BASE/sphinx-doc__sphinx-9229/r2b/repair.json" ] && break
  sleep 15
done
echo "sphinx r2b ready $(date +%T)" >> $LOG

for l in r2a r2b; do
  qid=sphinx-doc__sphinx-9229
  $PY -m scripts.feedback.evaluate --qid "$qid" --tree "$BASE/$qid/$l/repo" --label "$l" --out "$BASE/$qid/$l" >> $LOG 2>&1
  echo "sphinx $l eval exit=$?" >> $LOG
done

# sympy r2a already evaluated; re-run r2b only if missing
if [ ! -f "$BASE/sympy__sympy-23262/r2b/result.json" ]; then
  $PY -m scripts.feedback.evaluate --qid sympy__sympy-23262 --tree "$BASE/sympy__sympy-23262/r2b/repo" --label r2b --out "$BASE/sympy__sympy-23262/r2b" >> $LOG 2>&1
fi

$PY -m scripts.feedback.metrics --out /mnt/f/IR/IR/results/feedback/metrics_final.json >> $LOG 2>&1
$PY -m scripts.feedback.report --metrics /mnt/f/IR/IR/results/feedback/metrics_final.json --outdir /mnt/f/IR/IR/results/feedback/tables >> $LOG 2>&1
$PY -m scripts.feedback.make_figures --metrics /mnt/f/IR/IR/results/feedback/metrics_final.json --outdir /mnt/f/IR/IR/results/feedback/figures --case django__django-16560 >> $LOG 2>&1
$PY -m scripts.feedback.collect_artifacts >> $LOG 2>&1
echo "ALL_FINALIZED $(date +%T)" >> $LOG

