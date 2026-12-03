# Stage 2.2 Efficiency Analysis

## Scope and accounting

The table below covers the eight complete Track A pairs. Wall time is the full arm wall clock. Repair time is the sum of Codex calls; test time is the sum of Docker evaluation calls. Retrieval time is recorded separately in each version-scope payload.

Token values are never estimated. An arm is included in an exact Token sum only when every Codex attempt has complete usage. `missing` is not converted to zero. Cached input is reported separately from input.

| Arm | Mean wall seconds | Mean successful wall | Mean Codex seconds | Mean test seconds | Exact Token tasks | Missing Token tasks | Exact input | Cached input | Exact output |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A-native | 811.78 | 360.86 | 765.01 | 26.26 | 4/8 | 4/8 | 2,311,373 | 2,118,582 | 34,565 |
| B-rrf-blind-retry | 850.21 | 473.59 | 801.39 | 25.80 | 2/8 | 6/8 | 816,298 | 736,617 | 13,576 |
| C-fixed-second | 802.25 | 596.43 | 750.18 | 26.26 | 3/8 | 5/8 | 1,702,718 | 1,560,333 | 23,655 |
| D-selective | 670.22 | 519.11 | 628.39 | 24.72 | 5/8 | 3/8 | 3,567,741 | 3,272,148 | 65,852 |
| E-feedback-retry | 759.70 | 591.30 | 713.76 | 24.18 | 3/8 | 5/8 | 1,758,356 | 1,597,081 | 21,500 |

These exact input/output totals cover different task subsets. They must not be read as comparable total cost rankings for all eight tasks. The high missing rates show that lower-bound estimates are needed for a complete cost comparison.

## Timeout behavior

| Arm | Calls | Normal exits | Timeouts | Timeout with patch |
|---|---:|---:|---:|---:|
| A | 12 | 4 | 8 | 5 |
| B | 12 | 4 | 8 | 7 |
| C | 12 | 5 | 7 | 6 |
| D | 10 | 6 | 4 | 4 |
| E | 11 | 3 | 8 | 7 |

A timeout dominates the wall time even when Codex has already produced a patch. Of the 35 timeouts across these arms, 29 retained a source patch. The current runner still waits for the original 600-second process limit and then runs tests, so a successful patch can consume a full call budget plus evaluation.

The behavior suggests a separate efficiency study of early stopping after structured completion or a stable patch, but changing that stop rule in the main comparison would alter the treatment. It should be evaluated under a new protocol.

## Retrieval cost and real use

Initial version retrieval took 7.57-12.39 seconds in the eight tasks. Supplemental retrievals took 7.44, 7.56, 7.79 and 10.75 seconds. The retrieval computation is small relative to a multi-minute Codex attempt.

The important cost is not the retrieval seconds alone. The current C/D flow appended supplemental paths after rank 10, while the prompt rendered only ten candidates. Four supplemental calls therefore incurred retrieval and orchestration cost without placing the new paths in the prompt. This is pure overhead in the frozen implementation.

C and E produced the same final result on 8264, while C additionally paid retrieval time and produced an unused context. The small sample does not establish a general efficiency benefit for D, but it does identify a concrete case where selective retrieval should avoid work and fixed retrieval cannot justify its added cost.

## Practical conclusion

The available data cannot rank total Token cost across arms because 23 of 40 arm records have missing usage. Wall-time comparisons are also shaped by timeout rates. No efficiency breakthrough is established.

A corrected comparison must (1) ensure supplemental evidence is actually in the prompt, (2) record which added paths are read or changed, (3) retain exact and lower-bound Token states, and (4) test whether a selective revise decision saves a retrieval call without losing a repair success.

## Corrected-context batch cost

The corrected `django__django-16408` batch took 6,686.43 seconds (111.44 minutes) including shared retrieval and all five arms. Per-arm wall times were A 1,285.81 s, B 1,333.92 s, C 1,350.36 s, D 1,360.46 s and E 1,329.86 s. Every arm made two Codex calls; every call timed out. The added retrieval cost was 10.14 seconds for C and 9.64 seconds for D. All ten attempts have missing usage, so Token totals remain NA and no cross-arm Token ranking is possible.

The runner writes Codex stdout to a file while the process is live; the file's size and modification time can lag. We therefore do not infer a reliable first-valid-patch timestamp from that file. A patch is counted only after the process ends and Git reconciliation writes `patch.diff`; the time after a timeout is not presented as normal completion time.

The result exposes the dominant cost driver: two attempts that run to the 600-second limit consume roughly twenty minutes before P2P verification, even when the first or second patch is already invalid. Early stopping after a test-passing patch must be a separately frozen protocol, not a silent edit to this comparison.

