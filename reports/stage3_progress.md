# Stage 3 Progress

Updated: 2026-12-05 16:38 Asia/Shanghai (paused at user request)

## Current status

- Git branch: `stage2.3`
- Last committed checkpoint: `66ea7db`
- Frozen sampling: unchanged (`results/s23/sample.json`)
- Official development Base/Gold passes: 13 / 15.
- Fully qualified development cases: 2 / 15 at the last persisted snapshot; retrieval smoke is
  still completing for the remaining cases.
- Official final Base/Gold passes: 5 / 30.
- The final-test set is not being treated as complete while development preparation is unfinished.

## Resource audit and cleanup

- Completed the Docker image, container, volume, build-cache, Git-mirror and cache inventory.
- Removed two unused hello-world containers, their sole image, Docker build cache and two
  zero-byte failed-download files. The measured release was 666,230,784 bytes.
- Preserved all SWE-bench case images, Git mirrors, datasets, models, indexes, Dense vectors,
  historical results and formal logs.
- The `lucene-lab` container was intentionally retained because its purpose is not yet established.

## Candidate and image status

- Authoritative metadata rows: 2,294.
- Complete repair candidates: 489.
- Eligible after excluding four historical overlaps: 485.
- Frozen final candidates: 30; ordered reserves: 30; development candidates: 15.
- Local source and metadata are available; no dataset download is required.
- The previous image pull reached development candidate 10 before WSL stopped.
- Completed images must be inventoried after WSL recovery; existing tags are not pulled again.

## Official gate status

Development cases with both Base negative control and Gold positive control passing:

- `astropy__astropy-13453`
- `django__django-16255`
- `matplotlib__matplotlib-25775`
- `pydata__xarray-6992`
- `pylint-dev__pylint-6386`
- `pytest-dev__pytest-5787`
- `scikit-learn__scikit-learn-13779`
- `sphinx-doc__sphinx-8593`
- `sympy__sympy-21379`
- `astropy__astropy-8707`
- `matplotlib__matplotlib-26113`
- `psf__requests-1142`
- `pydata__xarray-6721`

Development failures requiring classification:

- `psf__requests-1766`: Base/Gold P2P includes an SSL certificate failure in
  `test_mixed_case_scheme_acceptable`; preserve as `NEEDS_REVIEW` and do not count as a pass.
- `django__django-11885`: the official image's `/testbed` contains zero-byte source files and an
  incomplete `.git`, so the Gold patch cannot apply. Preserve as infrastructure failure and use the
  frozen reserve order; do not rewrite the official patch.

The following five final candidates have Base/PASS and Gold/PASS evidence:

- `astropy__astropy-14369`
- `django__django-16938`
- `mwaskom__seaborn-3069`
- `pallets__flask-5014`
- `mwaskom__seaborn-3187`

`psf__requests-1724` remains unresolved and is classified as an execution/infrastructure
issue pending a correct official-Harness rerun. It is not counted as a case-quality failure.

## Current gate results and implementation corrections

- Refreshed Dense coverage from the persisted version-scoped caches without rebuilding indexes.
  All 15 development cases now report exact coverage 1.0.
- Retrieval smoke now checks both Gold placement and the evidence actually rendered into the
  final prompt. The first completed case (`astropy__astropy-13453`) places the Gold file at rank
  3 and delivers all 20 selected functions in 2,799 estimated evidence tokens.
- Fixed repeated scanning in file-level aggregation and function-path lookup. Fixed graph
  expansion so a call symbol links to the function definition with the same name.
- The Gold localization gate now distinguishes a verified module-scope hunk from an unresolved
  hunk. A module-only patch cannot pass the function gate, while a patch with callable hits plus
  verified module-scope edits can pass. Re-ran the audit for all prepared development and final
  cases; results are preserved in each gate directory.
- `sphinx__sphinx-8638` is a true case-quality rejection for the function-localization gate:
  its only Gold hunk changes a class-body attribute. This does not imply that the source tree,
  Dense index or official Harness is broken.
- All currently prepared final cases have Gold localization results. `sphinx__sphinx-8638`
  correctly remains `FAIL` because its only Gold hunk changes a class-body attribute, not a
  callable; this is a genuine function-localization gate failure, not a missing index.

## Active work

- All 29 prepared final/development Dense directories now have `progress.json` status `complete`.
  The 30th final candidate, `matplotlib__matplotlib-25122`, remains unprepared because its official
  image is unavailable from the audited mirrors.
- Dense encoding was stopped at the user's request after the active `astropy__astropy-12907` case
  completed. No encoding, retrieval, image-pull, preparation, SWE-bench Harness or Docker container
  process remains active.
- Gold hunk localization has been generated for all 15 development cases and all prepared final
  cases.
- `stage3_case_gates.csv` now requires all source, Dense, function-index, graph, official, Gold
  localization and retrieval-injection gates; an official Harness pass alone is insufficient.

## Resume

1. Encode only those remaining final cases with the resumable encoder; do not repeat completed
   manifests.
2. Run official Base/Gold Harness and retrieval smoke for each final case, then regenerate the gate
   CSV. Use the frozen reserve order only for final-set replacement.
3. Run the pending official Base/Gold gates and retrieval smoke for the other final candidates.
4. Resolve or classify the unavailable `matplotlib__matplotlib-25122` image as infrastructure
   blocked. Do not count materialization alone as PASS.
- Current development result: **13 PASS, 1 NEEDS_REVIEW, 1 BLOCKED**. The original failure
  records remain intact; no result was relabeled as PASS.

No development reserve list exists in the frozen sample. The original 15 development failures
remain recorded; the final reserve list must not be reused to fill development slots because it
would contaminate the development/final split.

No formal A/B/C/D/E repair experiment has been started in this round.
