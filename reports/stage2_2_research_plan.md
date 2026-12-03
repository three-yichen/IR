# Stage 2.2 Research Plan and Frozen Protocol

## Research question

Why does a retrieval stack with strong aggregate Recall@10 still produce weak evidence that information retrieval improves Codex repair? Stage 2.2 separates retrieval success, evidence use, patch reasoning, test verification and cost. The main hypotheses are:

1. A Gold file in the top 10 is useful only when the failure exposes a missing localization or symbol, and only when Codex acts on it.
2. A wrong patch in an already retrieved file is a patch problem; another retrieval is not expected to solve it.
3. Selective retrieval can avoid unnecessary work when a patch exists and the failure trace points back into changed evidence, even if its success rate does not exceed fixed retrieval.
4. Extra retrieval and an additional repair attempt are separate interventions. Cross-arm comparisons alone cannot identify which caused a later success.

These hypotheses are evaluated on the fixed 15-task candidate order. Development cases from Stage 2 remain diagnostic data and are not reused as unseen confirmation.

## Frozen five-arm protocol

All comparisons within a task use the same verified base commit, source tree, Codex model (`gpt-6-sol`), medium reasoning effort, 600-second Codex call limit, 900-second test limit, 2400-second arm budget and at most two repair attempts.

| Arm | First attempt | Failure handling |
|---|---|---|
| A-native | Issue and repository only; Codex searches itself | Feedback retry without injected external retrieval |
| B-rrf-blind-retry | Shared initial version-scope RRF context | Tracks the task configuration but has no reproducible second-attempt path when the first attempt succeeds |
| C-fixed-second | Shared initial version-scope RRF context | Real failure feedback, then exactly one fixed supplemental retrieval and retry |
| D-selective | Shared initial version-scope RRF context | Real failure feedback, frozen attribution, then one supplemental retrieval only if the policy selects it |
| E-feedback-retry | Shared initial version-scope RRF context | Real failure feedback and retry, with no additional external retrieval |

B and E overlap in their first-attempt evidence. Because B is labeled as a blind retry, it should omit the test-failure report if a second attempt is reached. The original Stage 2 `B-rrf-once` result is therefore not silently merged into the new B/E comparison. If a task succeeds on the first attempt, B and E differ only by random Codex sampling, not by an active retry-policy difference.

Every arm receives a unique worktree outside run metadata. Hidden test patches, Gold patches, result directories and sibling arms are excluded from the agent boundary. All `retrieval.json` artifacts must record `scope=version`, `coverage.view.source=git` and `coverage.view.verified=true`.

## Task admission

Tasks remain in the original frozen order and are admitted only when all gates pass:

1. The materialized source tree matches the authoritative Git tree.
2. The version view is resolved from Git rather than a current-HEAD self-comparison.
3. Dense path coverage is at least 0.95, the structure graph is available, and retrieval is version scoped.
4. The baseline runs the real F2P/P2P selection: F2P must fail, P2P must execute, and no baseline regression may be present.
5. An isolated Gold application must pass F2P and P2P without changing the repair worktree.

Gold content is used only for offline evaluation and the isolated positive control. It never enters a prompt, retrieval corpus or repair worktree.

## Outcomes and audit rules

Each arm must retain the prompt, patch, structured Codex events, test log, retrieval payload, attribution and decision record. A valid test success requires `resolved=true`, all configured F2P passing and no P2P regression. A timeout is never relabeled as a normal completion. A patch found before a timeout is reported separately as `timeout_with_patch`.

Token values are `exact`, `lower_bound` or `missing`. Missing usage remains null/NA. Aggregate Token totals are not reported as exact when any included task has missing data.

The formal comparison is per Bug and per arm. With small counts, the report uses task-level paired effects and mechanism evidence; it does not claim significance from small differences.

## Causal limitation and Track B

The five arms execute independently, so their first-attempt patches and trajectories can differ. A later C success cannot automatically be assigned to supplemental retrieval because E may also succeed through retry.

Track B is kept separate from the independent matrix. It starts from one saved failed patch and test feedback, then replays fixed retrieval, selective revise/retrieve and feedback-only retry in isolated worktrees. This controls the visible failed files and error text more tightly, but it still cannot clone an internal Codex conversation. Results will be labeled controlled branch replay, not a pristine session fork.

The Stage 2.2 audit also found that the existing prompt renderer truncates merged retrieval to 10 entries while supplemental paths were appended after the initial 10. The frozen matrix therefore records retrieval execution but does not expose the added evidence. This is a protocol defect. The old matrix remains as Track A evidence for the frozen implementation. Any corrected 20-entry merge/context budget is a new protocol version and must be evaluated on separate, freshly frozen tasks; it cannot be merged into the already inspected A-E outcomes.

## Reporting layers

Retrieval reports Recall@1, Recall@5, Recall@10, MRR@10, first Gold rank, supplemental additions and whether added files appear in the later failure trace or patch.

Repair reports first-attempt and final test success, normal completion versus timeout, F2P, P2P execution/regressions, collection failures, corrected failure attribution and selected action.

Efficiency reports wall time, retrieval time, Codex and evaluation time, Codex calls, retrieval calls, exact/cached/output Token samples and missingness. It distinguishes lower cost from higher success and checks whether saved work was later lost in a second timeout.

