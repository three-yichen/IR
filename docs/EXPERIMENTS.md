# Frozen SWE-bench and case-study results

This document summarizes frozen experimental evidence. It does not replace the
raw audit in [`reports/final_presentation/04_experiment_comparisons.md`](../reports/final_presentation/04_experiment_comparisons.md).

## 1. Experimental design

The main repair matrix contains 22 SWE-bench Python issue tasks crossed with five arms: native Codex without
external retrieval (A), file retrieval (B), file-plus-function retrieval (C),
adaptive retrieval (D), and feedback retry (E). The frozen matrix therefore has
`22 × 5 = 110` arm results.

The final audit corrected one false-negative scoring result and reran four
infrastructure-blocked arms. A separate D+ experiment targeted only the six cases
where original D still failed. A third study compared six arms on the self-built
OrderFlow case.

## 2. Final A–E results

| Arm | Final success | Rate | First-round success | Role |
|---|---:|---:|---:|---|
| A — native Codex | 15/22 | 68.18% | 14/22 | No injected retrieval evidence |
| B — file retrieval | 14/22 | 63.64% | 14/22 | Coarse file evidence |
| C — file + function | 17/22 | 77.27% | 12/22 | Joint file/function ranking |
| D — adaptive retrieval | 16/22 | 72.73% | 14/22 | Failure-aware feedback and selective retrieval |
| E — feedback retry | 16/22 | 72.73% | 13/22 | Feedback retry without adaptive retrieval |
| **Total** | **78/110** | **70.91%** | **67/110** | Frozen final matrix |

Timing observations from the frozen runs:

- A: 21,675.62 seconds total, 985.26 seconds average per case;
- D: 15,990.48 seconds total, 726.84 seconds average per case;
- D had the lowest total time among the five main arms, while C had the highest
  final success count. No arm dominates both success rate and time.

The final 160 invocation records contain 89 `exact` usages and 71 `missing`
usages. Because missing records are not imputed as zero, no exact five-arm Token
or cost total is claimed.

## 3. D+ selective-retest result

D+ was evaluated on the six cases where original D failed: Matplotlib-25775,
xarray-6992, Django-16408, Django-12851, Sphinx-9128 and Sphinx-7501.

| Metric | Result |
|---|---:|
| Final success | **1/6 (16.67%)** |
| First-round success | 0/6 (0.00%) |
| Unique new success | Matplotlib-25775, second round |
| Total time, D | 6,718.20 s |
| Total time, D+ | 7,218.83 s (+500.63 s, +7.45%) |

The value `17/22` is only a conditional scenario that preserves all 16 original D
successes and adds Matplotlib-25775. It is **not** an independent full 22-case D+
experiment and is never presented as an experimental result.

Matplotlib-25775 first timed out without a patch. Rule-based attribution produced
`RETRIEVAL_GAP` with confidence `0.62`, but the D+ control decision was
`REVISE_PATCH` with `should_retrieve=false`. The second round reused the initial
evidence, revised the patch, and passed the SWE-bench F2P/P2P checks. Therefore
the saved run does not show that supplemental retrieval caused this success.

## 4. Self-built OrderFlow case

All six arms passed the same 13 configured tests on the first round.

| Arm | Retrieval | Codex | Tests | Total | Patch bytes |
|---|---:|---:|---:|---:|---:|
| A | 0.00 s | 557.26 s | 2.01 s | 569.71 s | 1,936 |
| B | 0.32 s | 534.49 s | 5.78 s | 638.34 s | 1,857 |
| C | 0.29 s | 450.12 s | 1.76 s | 460.32 s | 1,823 |
| D | 0.25 s | 470.15 s | 1.51 s | 481.05 s | 1,843 |
| E | 0.56 s | 418.58 s | 1.76 s | 429.80 s | 2,039 |
| D+ | **0.19 s** | **396.59 s** | **1.51 s** | **408.29 s** | **1,697** |

This is one deterministic case with 13 passing tests, so it demonstrates the
product workflow and cost accounting on that case; it does not establish an
overall repair-success advantage.

## 5. Retrieval-only evidence

The Stage 1 independent evaluation used 45 queries. On Recall@10, fixed choice
BM25 reached 0.523, Dense reached 0.611, fixed RRF reached 0.842, and route-v2
reached 0.842. A separate 79-snapshot exploratory study produced different values
and is reported separately; the two sets are never pooled as one benchmark.

## 6. What was trained and what was designed

- `Salesforce/SweRankEmbed-Small` is an external pretrained dual encoder. CodeIR
  performs inference only; the repository contains no encoder training,
  fine-tuning, distillation, optimizer state, loss loop or checkpoint produced by
  this project.
- BM25 parameters, symbol/path/test signals, AST graph expansion, route rules,
  weighted RRF, evidence deduplication, failure attribution and D+ decisions are
  hand-designed rules or experimentally selected settings.
- The D+ `0.75` retrieval-gap threshold is a conservative hard-coded decision
  rule. The frozen repository does not contain evidence that it was learned or
  systematically optimized.
- Logarithmic structural weighting is not implemented or validated by this
  project and is only a future research direction.

## 7. Reproduce without rerunning paid repair

The offline regression suite validates the retrieval and repair-control code:

```bash
python -m pytest -q tests/test_codeir_product.py tests/test_repair_control.py \
  tests/test_s23_code_index.py tests/test_s23_hybrid.py tests/test_s23_render.py \
  tests/test_s23_token_usage.py tests/test_git_versions.py
python scripts/verify_orderflow_demo.py
```

The frozen full experiment artifacts remain outside the release package. Rerunning
the 110-arm matrix requires SWE-bench repositories, hidden evaluation harnesses,
Codex credentials and substantial compute, and is not part of installation.
