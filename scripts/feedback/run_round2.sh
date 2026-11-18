#!/bin/bash
# Round 2 for one task that failed round 1 with usable test feedback.
#   A: original issue text, more retrieval effort, no new information
#   B: query rebuilt from the real failure feedback + structural seeds from attempt 1
set -u
mkdir -p /tmp/fb_logs
cd /mnt/f/IR/IR
export FEEDBACK_WORK=/home/three/ir-work/feedback
export IR_WORK=/home/three/ir-work/feedback
PY=/home/three/ir-work/venvs/swerank/bin/python
QID=$1
BASE=/mnt/f/IR/IR/.scratch/fb_runs/$QID
ISSUE=/home/three/ir-work/feedback/issues/$QID.md

# 1. extract feedback from the real round-1 test log
$PY - "$QID" "$BASE" <<'PY'
import json, subprocess, sys
from pathlib import Path
qid, base = sys.argv[1], Path(sys.argv[2])
repair = json.loads((base / 'r1/repair.json').read_text())
changed = ",".join(repair['changed_files'])
subprocess.run([sys.executable, "-m", "scripts.feedback.feedback",
                "--log", str(base / 'r1/tests_r1.log'),
                "--repo", repair.get('repo', ''),
                "--issue-file", f"/home/three/ir-work/feedback/issues/{qid}.md",
                "--rank1-changed", changed,
                "--rank1-paths", ",".join(json.loads((base / 'r1/retrieval.json').read_text())['ranked_paths']),
                "--out", str(base / 'r2_feedback.json')], check=True)
fb = json.loads((base / 'r2_feedback.json').read_text())
(base / 'r2b').mkdir(exist_ok=True)
(base / 'r2b/query.md').write_text(fb['query_b'])
(base / 'r2b/feedback.txt').write_text(fb['feedback_text'])
(base / 'r2_seeds.txt').write_text("\n".join(repair['changed_files']))
print("feedback written", len(fb['query_b']), "chars")
PY

# 2a. group A retrieval: same question, wider effort, no feedback
$PY -m scripts.feedback.run_retrieval --qid "$QID" --query-file "$ISSUE" \
  --method adaptive --top-k 10 --expand-budget 10 --hops 1 --depth 500 --policy all \
  --label r2a --out "$BASE/r2a/retrieval.json" > "/tmp/fb_logs/$QID.r2a_ret.log" 2>&1
echo "$QID r2a retrieval exit=$?"

# 2b. group B retrieval: feedback-driven query + structural seeds from attempt 1
$PY -m scripts.feedback.run_retrieval --qid "$QID" --query-file "$BASE/r2b/query.md" \
  --method adaptive --top-k 10 --expand-budget 10 --hops 1 --depth 500 --policy ranked_conditioned \
  --seeds-file "$BASE/r2_seeds.txt" \
  --label r2b --out "$BASE/r2b/retrieval.json" > "/tmp/fb_logs/$QID.r2b_ret.log" 2>&1
echo "$QID r2b retrieval exit=$?"

# 3. two repairs from the same round-1 state
$PY -m scripts.feedback.repair --qid "$QID" \
  --source-tree "$BASE/repo" --apply-patch "$BASE/r1/patch.diff" \
  --issue-file "$ISSUE" --retrieval "$BASE/r2a/retrieval.json" \
  --label r2a --out "$BASE/r2a" --timeout 600 > "/tmp/fb_logs/$QID.r2a_rep.log" 2>&1
echo "$QID r2a repair exit=$?"
$PY -m scripts.feedback.repair --qid "$QID" \
  --source-tree "$BASE/repo" --apply-patch "$BASE/r1/patch.diff" \
  --issue-file "$ISSUE" --retrieval "$BASE/r2b/retrieval.json" \
  --feedback-file "$BASE/r2b/feedback.txt" \
  --label r2b --out "$BASE/r2b" --timeout 600 > "/tmp/fb_logs/$QID.r2b_rep.log" 2>&1
echo "$QID r2b repair exit=$?"

# 4. evaluate both
$PY -m scripts.feedback.evaluate --qid "$QID" --tree "$BASE/r2a/repo" --label r2a --out "$BASE/r2a" > "/tmp/fb_logs/$QID.r2a_eval.log" 2>&1
echo "$QID r2a eval exit=$?"
$PY -m scripts.feedback.evaluate --qid "$QID" --tree "$BASE/r2b/repo" --label r2b --out "$BASE/r2b" > "/tmp/fb_logs/$QID.r2b_eval.log" 2>&1
echo "$QID r2b eval exit=$?"
echo "$QID ROUND2_DONE"

