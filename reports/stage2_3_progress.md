# Stage 2.3 Progress

## 2026-12-04 - resumed from checkpoint

- HEAD at resume: `e95151909584ddd54d26c074cd6e573d2543c9c9`; branch `stage2.3`.
- Stage 2.2 protection bundle: `F:/IR/IR-stage2.2-before-stage2.3.bundle`.
- Candidate-pool audit and fixed sampling are complete; the full quality audit is not complete.
- Windows free space is about 52 GB. Large source trees, indexes, gate logs and containers use WSL ext4 under `/home/three/ir-work/s23/`.

## Data audit

- 500 unique retrieval queries and 621 qrels.
- 58,058 corpus file documents.
- 2,294 authoritative SWE-bench metadata rows; 489 have complete repair fields.
- Four historical overlaps are excluded, leaving an eligible repair pool of 485, not an assumed 500.
- Fixed samples: 30 final candidates, 30 ordered reserves and 15 development candidates.
- Seeds: final `20261203`; development `20261205`.
- Final, development and the nine historical cases are disjoint. Ordered reserve duplicates are removed during replenishment.
- Artifacts: `results/s23/data_audit.json`, `results/s23/sample.json`.

## Completed tooling and gate controls

- Added exact-tree preparation, official SWE-bench TestSpec provenance, function indexes, graph artifacts and version-scoped Dense encoding.
- Added fresh-container Base/Gold gates with official SWE-bench 3.0.17 parsers and images. Original logs, scripts, patch hashes, image IDs/digests and cleanup status are retained.
- Fixed an execution defect: stdout and stderr were captured separately and concatenated, which could move xtrace markers and make a non-empty Flask test section appear empty. The gate now streams both descriptors together and records unique-marker diagnostics.
- `django__django-16938` (final sample order 2): Base 23/23 F2P failed, 65/65 P2P passed; Gold 23/23 F2P passed, 65/65 P2P passed; official status PASS/PASS.
- `pallets__flask-5014` (final sample order 5): Base 1/1 F2P failed, 59/59 P2P passed; Gold 1/1 F2P passed, 59/59 P2P passed; official status PASS/PASS.
- Earlier failed attempts are retained under `base-02`, `gold-02`, and analogous directories and are not used as passing evidence.

## Current work

- Batch source materialization now uses `git archive` and rejects incomplete or dirty trees. Astropy `astropy__astropy-14369` was rebuilt from a partial 482-file directory to an exact 1,832-path Git tree.
- The pinned TestSpec loader now selects SWE-bench 3.0.17 explicitly instead of accidentally importing an incompatible installed 5.x package.
- Astropy function index: 16,233 functions; Dense matrix: `[1832, 768]`, path coverage 1.0.
- Astropy official Base/Gold gate: Base 3/3 F2P failed and 732/732 P2P passed; Gold 3/3 F2P and 732/732 P2P passed. Official status PASS/PASS.
- The initial Stage 2.3 retrieval smoke test retained 20 jointly rendered function records under a 3,927 estimated-token ledger. It also exposed a file-level fusion defect that duplicated a path for every function in that file; the fix and regression test are in place.
- Codex structured events are normalized by one module. Missing and incomplete turns stay missing or lower-bound; duplicate completions are not summed. The repair runner now injects a Stage 2.3 rendered prompt verbatim and records an explicit context-delivery error flag.
- Targeted regression suite: 49 passed.

## Pending

- Materialize and gate the remaining 42 final/development cases; apply the frozen reserve order only when a final candidate fails a quality gate.
- System integration and development-set tuning.
- Frozen final S23-A through S23-G experiments.
- Three-layer analysis, reports, reproducibility checks and final local commit.

## 2026-12-06 - algorithm and delivery audit

- Re-audited the Stage 2.3 implementation against the frozen 22-development / 5-final-test split. No final-test case was used for tuning.
- Fixed evidence packing so the best function from each candidate file is considered before lower-ranked snippets. The packer now uses a bounded 600-character snippet while retaining identity, signature, line range, signals and relationships, allowing more primary functions to fit the same budget.
- Fixed failure attribution for historical cases whose evaluator writes `official/tests_<label>.log` instead of `official/tests_official.log`.
- Bounded the S23-G no-context-optimization input to ten unique files; the earlier path could expose hundreds of file summaries.
- Re-evaluated the 13 newly admitted development cases under one fixed retrieval budget. The current lexical coarse-to-fine configuration produced File Recall@5 76.92%, File Recall@10 76.92%, Function Recall@5 61.54%, Gold file delivery 62.82% and Gold function delivery 44.48%.
- Negative ablations were retained: adding failure-path and Dense heads to the coarse file frontier, widening 50 to 400 file candidates, widening 20 to 40 function candidates, and selected-function embedding did not improve localization. The runner therefore uses the simpler version-scoped file Dense signal and the 50/20 candidate boundary.
- Targeted retrieval, renderer, runner and repair-control suite: 41 passed.
- Formal S23-A through S23-E development experiments, method freeze, five independent final cases and final statistics remain outstanding. Engineering completion is not reported as algorithmic improvement.

## Resume

- Work root: `/home/three/ir-work/s23`.
- Git status, running processes and the latest completed gate must be checked before resuming.
- Do not delete historical result directories or the Stage 2.2 protection bundle.
