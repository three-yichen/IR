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

- Repairing task-list merging after the Flask preparation run, and auditing function graph identity plus hybrid file-path handling before freezing the retrieval implementation.
- Django's exact 6,702-path tree and 2,751 parsed Python files are indexed. The earlier Dense run terminated without a manifest; it must be rerun from the updated per-case encoder.

## Pending

- Materialize and gate the remaining 43 final/development cases; apply the frozen reserve order only when a final candidate fails a quality gate.
- System integration and development-set tuning.
- Frozen final S23-A through S23-G experiments.
- Three-layer analysis, reports, reproducibility checks and final local commit.

## Resume

- Work root: `/home/three/ir-work/s23`.
- Git status, running processes and the latest completed gate must be checked before resuming.
- Do not delete historical result directories or the Stage 2.2 protection bundle.
