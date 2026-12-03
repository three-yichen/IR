# Stage 2.2 Retrieval Analysis

## Measurement scope

This report uses the Git-verified version-scope RRF payload saved with each formal task. It does not reuse the 45-query Stage 1 aggregate as a task-level success rate. The present independent sample consists of eight complete A-E pairs; later corrected-protocol work is labelled separately.

For a task, Recall@K is the fraction of Gold files present in the top K. MRR@10 uses the first Gold-file rank. Gold file paths are read only by the offline evaluator.

## Initial RRF results

| Bug | Gold first rank | Recall@1 | Recall@5 | Recall@10 | MRR@10 | Retrieval seconds |
|---|---:|---:|---:|---:|---:|---:|
| `django__django-13033` | 2 | 0 | 1 | 1 | 0.500 | 11.06 |
| `django__django-10880` | 3 | 0 | 1 | 1 | 0.333 | 12.39 |
| `sphinx-doc__sphinx-9698` | 7 | 0 | 0 | 1 | 0.143 | 7.94 |
| `django__django-12851` | 2 | 0 | 1 | 1 | 0.500 | 7.57 |
| `sphinx-doc__sphinx-7501` | absent | 0 | 0 | 0 | 0.000 | 8.28 |
| `sphinx-doc__sphinx-8264` | absent | 0 | 0 | 0 | 0.000 | 8.14 |
| `django__django-14053` | 3 | 0 | 1 | 1 | 0.333 | 9.90 |
| `sphinx-doc__sphinx-9128` | absent | 0 | 0 | 0 | 0.000 | 7.87 |

Across these eight tasks, initial Recall@5 and Recall@10 were both 5/8 (62.5%), while mean MRR@10 was 0.226. This is materially below the frozen Stage 1 aggregate Recall@10 of 84.2% and shows why the aggregate must not be treated as the expected repair-task localization rate.

All applying arms for one Bug share the same initial retrieval payload. Every payload records `scope=version`, `source=git` and `verified=true`. The source identities in the run records match the declared base trees.

## Supplemental retrieval

Four arm-runs reached the failure branch and performed supplemental retrieval:

| Bug | Arm | Added paths | Gold outcome | Supplemental seconds |
|---|---|---:|---|---:|
| `django__django-12851` | C | 7 | Gold already in initial top 10 | 10.75 |
| `sphinx-doc__sphinx-7501` | C | 2 | Gold `sphinx/domains/std.py` added, rank 8 within supplemental result | 7.56 |
| `sphinx-doc__sphinx-8264` | C | 1 | Added `sphinx/builders/_epub_base.py`, not Gold | 7.44 |
| `sphinx-doc__sphinx-8264` | D | 1 | Added the same non-Gold file | 7.44 |
| `sphinx-doc__sphinx-9128` | C | 1 | Added `sphinx/ext/autosummary/__init__.py`, not Gold | 7.79 |

The completed formal runs used one retrieval for the shared initial context. B and E made no supplemental calls. D selected `RETRIEVE_SUPPLEMENTAL_EVIDENCE` on 8264 and a revise action was not reached on 12851 or 7501 because those D arms happened to succeed on attempt 1.

## The main transfer failure

Gold localization did not guarantee repair. `django__django-12851` had its Gold file at initial rank 2. A, B and C all modified that file but removed `IfEqualNode`, causing test collection to fail. D and E retained the compatibility API and succeeded. Because D and E succeeded on their first attempt without feedback, selectiveness or supplemental retrieval cannot explain their advantage.

For `sphinx-doc__sphinx-7501`, initial RRF did not contain the Gold file. C's supplemental retrieval did add it, but the two-attempt run still failed. D succeeded on its first attempt after Codex's own search, when external IR had not supplied the Gold path. This is evidence that a retrospectively correct retrieval addition did not by itself cause success.

For `sphinx-doc__sphinx-8264`, initial and supplemental retrieval both missed the Gold file. C and E both reached a successful second patch by invoking Codex's own `cat sphinx/util/typing.py` search. C's only added path, `sphinx/builders/_epub_base.py`, was not read or changed. Thus C's success is attributable to retry and Codex self-search, not the supplemental retrieval path.

For `sphinx-doc__sphinx-9128`, initial RRF again missed the Gold file. C added one autosummary module, but the next attempt did not render it. Codex nevertheless opened `sphinx/domains/python.py` through its own search. Every arm made relevant source edits yet failed the compatibility requirement. This is a direct localization-success to repair-failure case.

## Protocol defect discovered during the audit

The attempt-2 prompt renders only the first 10 entries of the merged retrieval payload. Supplemental paths are currently appended after the initial ten, so every added path has rank 11 or later and is absent from the attempted prompt. This was verified against the saved `context_files` for the C/D second attempts.

Therefore the Stage 2.2 C/D runs above prove that supplemental retrieval was executed and logged, but they do not prove that its new evidence reached Codex. The existing results remain valid for the frozen implementation labeled here as Track A, while the phrase "second retrieval context" must be qualified. A corrected context-budget protocol needs a separate code version and new/fresh task validation; it cannot be retroactively mixed into these comparisons.

## Corrected-context Track B: django-16408

The corrected runner keeps the first attempt at the original 10 evidence files and raises only a retrieved retry to a maximum of 20. This was verified in the actual `django__django-16408` run: C's attempt-2 prompt contained 12 ranked entries and D's contained 12, while A, B and E remained at 10.

The initial RRF did not include the Gold file `django/db/models/sql/compiler.py`, so initial Recall@10 and MRR@10 were both zero. C's supplemental call added `django/db/models/fields/related_descriptors.py` and `tests/multiple_database/tests.py`; D added `django/db/models/fields/related.py` and `django/db/models/fields/related_descriptors.py`. Neither supplemental result contained the Gold file. Because the added paths were actually rendered in attempt 2, this case avoids the Track A injection defect.

The second-round retrieval query extracted failing test names and symbolic identifiers from the test trace. It returned model field and descriptor code, while the Gold patch changes the SQL compiler's join-construction logic. This is a concrete semantic gap: the query surface is dominated by models and test names, whereas the missing evidence concerns the downstream query builder. A broader `select_related` search improves surface relevance but still misses the causal implementation location.

The mechanism is still a retrieval and evidence-use failure: the issue concerns query construction, while RRF concentrated on tests and related-object descriptors. The additional code evidence changed neither the failing tests nor the final F2P result. Correct transport is therefore necessary but not sufficient for repair value.

