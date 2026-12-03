# Stage 2.2 Progress

## 2026-11-21 14:33 — start

- HEAD: `aea7c7937278b95ac5e3aeb5d600e7784697836d`; worktree clean.
- Existing complete independent A-E pairs: `django__django-13033`, `django__django-10880`.
- Resumable task: complete D/E for `django__django-12851`, then run Sphinx 9698.

## 2026-11-21 14:56 — 12851 D/E complete

- Batch: `results/repair/final_stage2_2_12851_de/`.
- D-selective: first and final PASS; F2P 2/2; P2P 43 with no regression; Codex timeout with valid patch; Token missing.
- E-feedback-retry: first and final PASS; F2P 2/2; P2P 43 with no regression; Codex timeout with valid patch; Token missing.
- Both patches add `RemovedInDjango40Warning` while retaining `IfEqualNode`; both completed on the first attempt. No supplemental retrieval or second-attempt feedback was used.
- Combined with the earlier A/B/C failures, `django__django-12851` now has a complete five-arm independent pair. The D/E advantage cannot be attributed to selective retrieval or feedback retry because neither mechanism was invoked.

## Next action

Run all five arms for the already admitted Sphinx 9698 task, then process the remaining Docker gates without overlapping formal timing runs.

## 2026-11-21 16:40 — progress snapshot

- `django__django-12851`: complete A–E pair. A/B/C failed; D/E passed on the first attempt with `timeout_with_patch`; F2P 2/2 and P2P 43 without regression. Neither D nor E invoked feedback or supplemental retrieval, so their advantage is cross-arm trajectory variance, not retrieval causality.
- `sphinx-doc__sphinx-9698`: complete A–E pair. All five arms passed on the first attempt with F2P 1/1, P2P 45, no regression, and exact Token usage. No supplemental retrieval was invoked.
- `sphinx-doc__sphinx-8264`: A passed. B and C failed both attempts; C performed a fixed supplemental retrieval but neither the initial nor supplemental top 10 contained the Gold file `sphinx/util/typing.py`. D failed both attempts: it selected supplemental retrieval after the first failure, and the only newly added candidate was `sphinx/builders/_epub_base.py`. E is currently in its second attempt after a no-patch timeout and direct feedback retry.
- `sphinx-doc__sphinx-8264` is a concrete retrieval-gap case: the issue traceback names `sphinx.util.typing.stringify`, while the initial and supplemental candidates remain concentrated on builders/application/config. The added evidence was not used to modify the Gold file and did not produce F2P success.
- Runtime as of this snapshot: about 127 minutes since 14:33 Asia/Shanghai. Active formal batch is confined to `.scratch/stage2_2_8264/`; no historical result directory has been overwritten.

## 2026-11-21 18:00 — isolation defect and rerun

- Audit of Codex command events found two Stage 2 legacy arms that read `test_patch.diff` (`sphinx-doc__sphinx-9229` B and `sympy__sympy-23262` B) and two Stage 2.2 arms that did so (`sphinx-doc__sphinx-8264` E and `sphinx-doc__sphinx-7501` C). These arms cannot enter valid-pair success statistics.
- The initial `7501` batch also allowed agents to list sibling arm directories because their worktree lived under the run metadata directory. The batch was stopped after D's first evaluation. All partial files remain under `results/repair/final_stage2_2_7501/` and `.scratch/stage2_2_7501/`; the directory is retained as contaminated evidence.
- Commit `8264` E's first-attempt timeout and successful second attempt remain useful as a failure mechanism, but not as a valid paired result because E read the hidden test patch.
- The runner now creates a unique agent-visible worktree outside run metadata for every attempt, passes it explicitly to `repair.py`, evaluates that exact tree, and records `workspace_isolation` in each arm result. The prompt explicitly forbids parent directories, other arm artifacts, test patches and prior results.
- Relevant unit tests for fixed/second-attempt behavior, budget handling and the new unique workspace boundary pass: `6 passed`.
- A clean rerun started in `.scratch/stage2_2_7501_iso/` with results in `results/repair/final_stage2_2_7501_iso/`. Frozen provenance: code `aea7c7937278b95ac5e3aeb5d600e7784697836d`, code diff SHA256 `d72ce98c9c3189a46c3748793299a0d2c54265195110b0394773d5266065ce79`, config SHA256 `ca8c545e235aca954832f890e78e121d01bc3f830871b1eccc65d89fa0bd6e2e`.

## 2026-11-21 20:01 — progress snapshot

- `sphinx-doc__sphinx-7501`: the clean isolated batch completed all five arms. A/B/C/E failed; D passed on the first attempt. C's fixed second retrieval added the Gold path `sphinx/domains/std.py` at rank 8 and one additional path, but the second patch still failed. All command and file-change events in the five arms were scanned and none accessed hidden test patches, result metadata or sibling arm directories.
- Complete valid A–E pairs now include `django__django-13033`, `django__django-10880`, `sphinx-doc__sphinx-9698`, `django__django-12851` and `sphinx-doc__sphinx-7501`.
- A first `8264` isolation rerun was stopped because relative result paths made the evaluator fail to open `test_patch.diff` after changing directory. The partial batch at `.scratch/stage2_2_8264_iso/` and `results/repair/final_stage2_2_8264_iso/` is retained as `ENVIRONMENT_ERROR` evidence and is excluded from statistics.
- The replacement batch uses absolute paths under `.scratch/stage2_2_8264_iso2/` and `results/repair/final_stage2_2_8264_iso2/`. Frozen provenance for this attempt: code `aea7c7937278b95ac5e3aeb5d600e7784697836d`, code diff SHA256 `fd35b92157e55392f1c40c1edd0edfa4f189ad170898c0b30724c5cbd26d1603`, config SHA256 `355bc55d3e7709ec5a25be14a8300d5b91b3fc964bd90e2fbd44fe41c960798b`.

## 2026-11-21 21:00 — progress snapshot

- Elapsed wall clock from the recorded start is about 387 minutes; no time-budget exception or background extension has been used.
- In the valid replacement `8264` batch, A and B each exhausted two 600-second attempts and failed. A produced no source patch; B's second blind retry produced only an auxiliary scan script. Both evaluations executed the real F2P/P2P module in Docker and no hidden-input access was found.
- C is in its second attempt. Its fixed supplemental retrieval completed in 7.44 seconds, added `sphinx/builders/_epub_base.py`, and did not add the Gold file `sphinx/util/typing.py`.
- D and E have not yet started in this replacement batch.

## 2026-11-21 21:47 — 8264 replacement batch complete

- The isolated replacement batch completed all five arms. A and B failed after two attempts; C and E both passed on attempt 2; D failed after an unused supplemental path was added on attempt 1.
- C and E reached the same final result. C's second retrieval (7.44 s) added only `sphinx/builders/_epub_base.py`, which does not appear in the second-attempt trace. The successful C patch instead opens `sphinx/util/typing.py` through Codex's own search.
- The final C and E patches pass F2P 1/1 and P2P 9 with no regression. Both remain `timeout_with_patch`, so they are not normal Codex exits. D attempted selective retrieval after failing its first attempt, but its second patch touched only `tmp_probe.py` and failed.
- Event-level scans across all ten attempts found no reads of `test_patch.diff`, `gold.patch`, run metadata, or sibling arm directories.
- Six independent A–E pairs are now available: `13033`, `10880`, `9698`, `12851`, `7501`, and `8264`. The older two pairs and the non-isolated 12851/9698 runs passed a post hoc event audit, but only 7501 and the replacement 8264 used the new enforced workspace boundary.

## 2026-11-21 22:49 — seventh pair complete: django-14053

- Git/tree, version snapshot, Dense/BM25/RRF index, structure graph, Docker base and isolated Gold positive-control gates all passed. The source tree exactly matched Git tree `b7fb8bd4e824e66de1913bfbdc97c901ea6a7f52`; baseline F2P was 0/1 and the isolated Gold control was 1/1 with 31 P2P tests.
- The frozen A–E batch completed in `results/repair/final_stage2_2b_14053/` with provenance code `aea7c7937278b95ac5e3aeb5d600e7784697836d`, diff SHA256 `f4dbf886d49be1ed2bd3b2cc0fca3759564af99faec0088fb193fa03de2efbec`, and config SHA256 `b649ee366ae659563779a947b209664894538ad8b203b3ca0e1050ea2d04cd0d`.
- All five arms passed on attempt 1 with F2P 1/1, P2P 31 and no regression. A, C, D and E exited normally; B timed out after 600.6 seconds but had already produced a test-passing patch and its Token values remain `missing`, not zero.
- Command and file-change event audit found no access to hidden test patches, result metadata, or sibling workspaces. Seven complete independent A–E pairs now pass the registered trace audit.

## 2026-11-21 22:55 — incremental snapshot embeddings and Sphinx 9128 gate

- The existing Dense cache had 443/502 embedded files for the Git-verified `sphinx-9128` view. The missing set included the Gold file `sphinx/domains/python.py`.
- `scripts/repair/encode_missing_snapshot_docs.py` appended exactly the 59 missing document vectors. Existing 58,058 id/row positions were retained; the cache now has 58,117 documents. The complete operation took 14.03 seconds.
- `app.index` now resolves an exact `${repo}:${commit}:${path}` Dense row when the older version-view plan had no inherited document id. The new view reports Dense coverage 1.0 and graph coverage 0.998.
- `sphinx-doc__sphinx-9128` now passes all six task gates and is running as a new, separately frozen five-arm batch. A Git-verified candidate with failing baseline P2P tests was not started.

## 2026-11-22 00:35 — eighth pair complete: Sphinx 9128

- The frozen A–E batch completed in `results/repair/final_stage2_2b_9128/`. Source tree `784b35f5072f229b8e0c47d6894432ee2b78689d`, version retrieval, Dense 1.0, graph coverage 0.998 and the Docker base/Gold gates all passed before execution.
- All five arms completed two attempts and all ultimately failed. A and E reached F2P 2/2 but introduced P2P regression `test_canonical_duplicated`; B and D had F2P 0/2 plus the same regression; C had F2P 1/2 plus the regression.
- A, C, D and E each had one normal Codex exit followed by one 600-second timeout; B had one normal exit and one timeout. The B timeout occurred after writing a 3.4 MB patch that included reproduction/build artifacts.
- C performed one supplemental retrieval (7.79 seconds). Its only added path was `sphinx/ext/autosummary/__init__.py`, which remained after the initial ten and therefore was not rendered in the next prompt. D correctly classified the P2P regression as `PATCH_ERROR` and selected a revise action with no supplemental retrieval.
- The complete pair shows a ceiling-independent failure mechanism: correct localization and real test feedback did not guarantee a correct compatibility-preserving patch.

## 2026-11-22 00:36 — isolation correction for 12851 D

- A command-level trace audit found that the earlier D run listed `.scratch/stage2_2_12851_de` and read shared retrieval metadata. It did not access hidden tests, Gold or a sibling workspace, but outside-repository metadata access is outside the intended agent boundary.
- The original D directory is retained and excluded from strict valid statistics. A replacement D-only run was frozen in `.scratch/stage2_2_12851_dclean/` and `results/repair/final_stage2_2_12851_dclean/`; A/B/C/E are not rerun.

## 2026-11-22 02:49 — corrected supplemental-context protocol and django-16408 pair

- The Stage 2.2 audit found that historical C/D supplemental paths were appended after the initial ten and omitted from the retry prompt. The runner now records an explicit initial limit of 10 and supplemental limit of 20; the retry passes `--context-files 20`, while first attempts remain at 10. A regression test verifies that rank 11 is absent from the initial rendering and present in the supplemental rendering.
- The aggregator now separates the historical matrix (Track A) from corrected-protocol batches (Track B) with `--track A|B`. Track A remains 8 complete pairs; Track B now has one complete pair, `django__django-16408`.
- The task passed all six source/index/docker gates and formal admission. Git tree `7eba8f42c517b79b1654b33a6cb01f5039fefd5a`, Dense coverage 0.994, graph coverage 1.0, baseline F2P 0/2 with 18 P2P and no regression, and isolated Gold F2P 2/2 with 18 P2P.
- Corrected batch: `.scratch/stage2_2c_16408_v2/` and `results/repair/final_stage2_2c_16408_v2/`. All five arms were executed with two attempts and failed: F2P stayed 0/2, P2P 18 had no regression. All ten Codex calls timed out. Codex usage is missing for every attempt, not zero.
- C and D each performed supplemental retrieval and passed rank-11-plus paths into attempt 2. C added `django/db/models/fields/related_descriptors.py` and `tests/multiple_database/tests.py`; D added `django/db/models/fields/related.py` and `django/db/models/fields/related_descriptors.py`. Their retry prompts contain 12 evidence entries. E retried with the same initial ten and feedback only. No arm touched the Gold file `django/db/models/sql/compiler.py`, and all five command/file-change trace audits pass.
- Frozen provenance: code `aea7c7937278b95ac5e3aeb5d600e7784697836d`, diff SHA256 `200666f17939da53917a641804839a93b76c14717026b52c988bf48d2fcf526e`, config SHA256 `188dd95713e2bcf845805f0bfc9cba8a6f0f0fd41038f2138f9540a4f362fac0`. Batch wall time was 6686.43 seconds.
- The corrected-protocol pair is a negative result. It establishes that supplemental retrieval reached the model, but does not show a repair benefit; the shared initial RRF also missed the Gold compiler file. The old 8-pair matrix is not relabeled or merged with this batch.

## 2026-11-22 02:54 — Track B diagnostic: Sphinx 9128

- A separate corrected-context batch for `sphinx-doc__sphinx-9128` started at 02:53 in `.scratch/stage2_2c_9128/` and `results/repair/final_stage2_2c_9128/`. The task already had a six-gate PASS and a complete Track A pair.
- This batch is a diagnostic replay on a task whose A–E arms all failed in Track A. It uses the same source tree `784b35f5072f229b8e0c47d6894432ee2b78689d`, model, attempt and test budgets, and initial RRF payload. It is not an unseen confirmation set and will remain a separate Track B result.
- Initial RRF still had no Gold file in the initial top 10. A's first attempt exited normally, changed the correct `sphinx/domains/python.py`, passed one F2P test and failed the other; the test suite also recorded the known P2P regression. Its exact usage was 350,388 input Tokens, 308,000 cached input Tokens and 3,622 output Tokens.
