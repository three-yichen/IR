# Stage 2.2 Repair Analysis

## Valid paired sample

Eight Bugs have a complete, trace-audited A-E pair: `django__django-13033`, `django__django-10880`, `sphinx-doc__sphinx-9698`, `django__django-12851`, `sphinx-doc__sphinx-7501`, `sphinx-doc__sphinx-8264`, `django__django-14053` and `sphinx-doc__sphinx-9128`. The original 12851 D run was replaced only for that arm after an outside-workspace metadata read was found; the original result remains archived as invalid evidence.

| Arm | First-attempt success | Final success | Normal Codex exits | Codex timeouts | Timeout with patch |
|---|---:|---:|---:|---:|---:|
| A-native | 4/8 | 4/8 | 4/12 calls | 8/12 calls | 5/12 calls |
| B-rrf-blind-retry | 4/8 | 4/8 | 4/12 | 8/12 | 7/12 |
| C-fixed-second | 4/8 | 5/8 | 5/12 | 7/12 | 6/12 |
| D-selective | 6/8 | 6/8 | 6/10 | 4/10 | 4/10 |
| E-feedback-retry | 5/8 | 6/8 | 3/11 | 8/11 | 7/11 |

The task matrix is kept in `stage2_2_per_bug.csv`. A normal exit is not equivalent to success, and a test-passing patch is not equivalent to normal completion. In particular, several successful patches were produced before the 600-second timeout.

## What the failure cases show

### `django__django-12851`

A, B and C failed after deleting the still-imported `IfEqualNode`; the test module failed during collection and P2P execution was therefore zero. D and E produced a compatible deprecation patch and passed F2P 2/2 and P2P 43 on their first attempt. Both D and E were Codex timeouts with a valid patch, not normal completions.

This is a patch-reasoning failure with correct localization, not a missing-file failure. The initial retrieval contained the Gold file at rank 2 and the A patch modified it. The originally logged A attribution was `RETRIEVAL_GAP` because the online classifier ignored the nonzero `patch_bytes`. Offline replay with the corrected classifier gives `PATCH_ERROR` at confidence 0.70. The historical run record is preserved; the correction is not retroactively written into its decision log.

### `sphinx-doc__sphinx-7501`

A, B, C and E failed. D passed on its first attempt. C performed supplemental retrieval and added the Gold file, but its second patch still failed. D had no Gold in the shared initial retrieval and did not use a second retrieval, so its success came from Codex's own search and sampling, not from evidenced selective retrieval.

### `sphinx-doc__sphinx-8264`

A and B failed. C and E both passed on attempt 2. D selected supplemental retrieval after its first failure, but failed again. The successful C and E sessions both located `sphinx/util/typing.py` through Codex's own command search. C's supplemental retrieval returned a different, unused builder file. C and E reaching the same result means this case cannot be used as evidence that fixed retrieval caused the repair.

### Easier first-attempt cases

All A-E arms passed `13033`, `10880`, `9698` and `14053` on attempt 1. These tasks create a ceiling effect. They show that the environment and runners can execute successfully, but they provide no evidence that one retrieval arm is better than another. `14053` also contains a B timeout with a valid patch and missing usage, illustrating why process completion and repair success must remain separate outcomes.

### `sphinx-doc__sphinx-9128`

All five arms failed. A and E eventually passed F2P 2/2 but introduced the same P2P regression, `test_canonical_duplicated`; B and D reached F2P 0/2 plus that regression; C reached F2P 1/2 plus the regression. A and B both touched `sphinx/domains/python.py`, but their compatibility logic suppressed a warning that must remain visible when two aliases disagree. Several patches therefore polished one expected behavior while breaking another. Correct source localization and real feedback did not compensate for the design error.

C performed supplemental retrieval, adding only `sphinx/ext/autosummary/__init__.py`. It did not change the next prompt because the frozen renderer truncated the merged list to ten. D classified the P2P regression as `PATCH_ERROR` at confidence 0.93 and selected a revise action without supplemental retrieval; that action was directionally correct but the second patch still failed. B's no-feedback retry produced a 3.4 MB patch with local reproduction/build artifacts and also failed.

## Selective decision evidence

On the eight current pairs, D made a supplemental retrieval decision only for 8264. It correctly chose a patch-revision action for 9128. It did not make a retrieval decision on 12851 or 7501 because those D arms succeeded first; no decision existed to evaluate. The 8264 retrieval added one non-Gold builder file and the retry failed. Thus this sample does not demonstrate a successful selective-retrieval decision.

The corrected offline attribution for 12851 A demonstrates the intended behavior only in a counterfactual replay: a substantive patch overlapping a supplied Gold file and a collection failure caused by that patch should be classified as `PATCH_ERROR` and should select a revise action. It is development evidence, not an independent success for D.

## Causal interpretation

The cross-arm matrix has independent Codex samples. D's 6/7 versus C's 5/7 and E's 6/7 is not attributable to selective retrieval: on both difficult cases where D succeeded by attempt 1, D and E had the same initial evidence and no feedback was used. C and E reach the same final success on 8264. The corrected C/D context composition defect further prevents a causal claim for the runnable supplemental paths.

The strongest repair-layer result is negative and mechanistic: correct Gold localization often coexists with wrong patch reasoning; another retry can repair the patch, while more retrieved paths may be irrelevant or not visible. The sample is too small for significance claims and contains asymmetric timeout behavior.

## Corrected-context protocol: django-16408

This separate Track B batch has a complete five-arm pair and all 10 Codex calls timed out. A, B, C, D and E each made two attempts and failed both times with F2P 0/2; each final test run executed 18 P2P tests without a regression. Token usage is missing for all ten calls, so no token total is reported.

C and D both reached the supplemental branch. Their newly retrieved paths were injected into the retry prompt, confirmed by 12 rendered evidence entries and a 20-file context limit. E retried with feedback but no supplemental retrieval. All five final source patches remained ineffective and none modified the Gold compiler file.

This negative sample shows that the prior missing-context defect has been fixed without creating a success claim. Repair did not improve when more ranked evidence was visible; the current sample remains too small to compare C and D. The detailed decision log classified the first failure under `RETRIEVAL_GAP`; that is consistent with the shared initial miss, but the added descriptors still did not support the required compiler change.

