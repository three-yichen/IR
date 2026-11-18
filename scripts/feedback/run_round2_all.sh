#!/bin/bash
cd /mnt/f/IR/IR
mkdir -p /tmp/fb_logs
bash scripts/feedback/run_round2.sh sphinx-doc__sphinx-9229 > /tmp/fb_logs/r2_sphinx.log 2>&1 &
bash scripts/feedback/run_round2.sh sympy__sympy-23262 > /tmp/fb_logs/r2_sympy.log 2>&1 &
wait
echo ROUND2_ALL_DONE

