# Stage 2.2 Dataset Organization

## Outcome

The frozen Stage 2.2 dataset contains 27 unique SWE-bench cases: 22 development cases and 5 independent final-test cases. Development comprises 13 newly admitted cases and 9 historical Stage 2.1 cases. The two sets are disjoint. The manifests preserve the frozen order and reference heavy assets in place; no source, index, Dense matrix or graph was copied merely to reorganize the dataset.

## Admission rule

A case enters the dataset only when its authoritative Base Commit and source tree are verified, the official or historical Base negative control reproduces the target failure, the Gold positive control resolves it, and F2P/P2P selectors are recorded. The new 18 cases reuse official SWE-bench Harness evidence. The nine historical cases reuse the credible Base/Gold, source-tree, index and graph records in `results/eval/stage2_2_merged_task_gates.json`. Retrieval quality, Gold Top-K rank, prompt injection, Codex repair success, Token usage and runtime are excluded from this dataset-admission decision and remain Stage 2.3 research outcomes.

## Development set: 22

The 13 new development cases are:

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

The nine historical development cases are:

- `django__django-13033`
- `django__django-14053`
- `django__django-10880`
- `django__django-16408`
- `django__django-12851`
- `sphinx-doc__sphinx-9698`
- `sphinx-doc__sphinx-9128`
- `sphinx-doc__sphinx-8264`
- `sphinx-doc__sphinx-7501`

The historical cases may be rerun under new Stage 2.3 methods, but those results must use a new namespace. Their original A-E result directories, prompts, patches, logs and Codex events remain unchanged.

## Independent final-test set: 5

- `astropy__astropy-14369`
- `django__django-16938`
- `mwaskom__seaborn-3069`
- `pallets__flask-5014`
- `mwaskom__seaborn-3187`

This set must remain excluded from retrieval-weight tuning, prompt changes, failure-attribution tuning and Token-budget selection. Each case has official Base/Gold evidence and recorded F2P/P2P selectors.

## Identity and provenance checks

All 27 IDs are unique. Development and final-test IDs do not overlap. Base Commit, expected source tree, Gold Patch SHA256, Test Patch SHA256, F2P count and P2P count are recorded. All manifest source paths, Gold files, issue files, TestSpecs, indexes, graphs and historical result references resolve. All referenced Docker images exist locally.

`astropy__astropy-8707` has a clean authoritative Git blob/tree identity but a live worktree difference limited to line endings in `astropy/config/tests/data/astropy.0.3.windows.cfg`. The file was retained without destructive normalization, and the condition is explicitly recorded in its manifest.

`mwaskom__seaborn-3069` has no case-specific Dense directory. This is recorded as an asset gap, not a dataset rejection. It does not affect the Base/Gold admission decision.

The nine historical cases use the verified historical graph files and the shared legacy Dense cache. Their historical retrieval records are referenced explicitly. These references let the next-stage runner find the existing assets without rebuilding them.

## Manifest structure

- `datasets/stage2_2/dataset_manifest.json`: total 27-case manifest.
- `datasets/stage2_2/development/manifest.json`: 22 development cases.
- `datasets/stage2_2/final_test/manifest.json`: 5 independent cases.
- `datasets/stage2_2/development/cases/` and `datasets/stage2_2/final_test/cases/`: lightweight per-case metadata.
- `results/repair/stage2_2_dataset_inventory.csv`: one row per case with paths, hashes, gates and legacy-result references.

Run `python scripts/s23/prepare_stage2_2_dataset.py --check` to validate counts, isolation, paths, SHA256 fields, Docker images and historical result references.

## Remaining work

The dataset is ready for Stage 2.3 IR development. The next stage should reuse these manifests and assets while treating function retrieval, evidence delivery, repair success, regression control, Token efficiency and runtime as outcomes to be evaluated rather than dataset-admission conditions.
