# Stage 2.3 Research Plan

## Frozen starting point

- Branch: `stage2.3`
- Starting checkpoint: `e95151909584ddd54d26c074cd6e573d2543c9c9`
- Stage 2.2 protection bundle: `F:/IR/IR-stage2.2-before-stage2.3.bundle`
- Historical experiments are immutable inputs. The new final and development sets are disjoint from the nine analyzed history cases.

## Verified data scope

- 500 unique retrieval queries and 621 qrels over all queries.
- 58,058 corpus file documents.
- 2,294 authoritative SWE-bench metadata rows; 489 have complete repair fields.
- 485 eligible cases after excluding four overlapping history cases.
- The actual complete-candidate pool is 485, not an assumed 500.
- Fixed sample: 30 final candidates, 30 ordered reserves, and 15 development candidates.
- Sampling seeds: final `20261203`; development `20261205`.
- Selection used repository, difficulty, Gold Patch file count and test count strata, but no outcome data.

## Execution gates

Each case must independently pass exact Git tree, source completeness, Version Scope, Dense coverage, function index, structure graph, official Docker environment, baseline F2P, Gold positive control, P2P and selector checks. Results use only `PASS`, `FAIL`, `INVALID`, and `NEEDS_REVIEW`.

The official SWE-bench 3.0.17 TestSpec and parser are used with pinned official eval images. Base and Gold controls run in fresh containers from the image's existing `/testbed`; source and compiled-extension directories are not replaced by an empty bind mount. Missing Token observations remain `missing`.

## Experiment sequence

1. Prepare exact source trees, issues, metadata, TestSpecs, function indexes and graphs on WSL ext4.
2. Pass Base/Gold official gates for 45 cases, replacing rejected final candidates in the frozen reserve order.
3. Integrate function evidence, failure attribution, adaptive decisions, Context Ledger and exact Token accounting.
4. Tune only on the 15 development cases and freeze all settings.
5. Run S23-A through S23-G with the frozen protocol; G is a paired ablation on its predeclared subset.
6. Produce retrieval, repair and efficiency analyses with paired effects, 95% confidence intervals, significance tests, exclusions and per-case failure evidence.

The final report will answer each research question, including negative or null results. No parameter will be changed after the final set is opened.
