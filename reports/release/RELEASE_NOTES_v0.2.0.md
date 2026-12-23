# CodeIR v0.2.0

**Adaptive Hybrid Code Retrieval and Automated Bug Repair**

CodeIR 0.2.0 is the first installable release of the local VS Code workbench. It
binds a query, Git revision, index and evidence to one snapshot; combines BM25,
Dense, symbol, path, AST graph and test signals; runs Codex in an isolated clone;
executes real tests; attributes failures; and presents a native diff before any
user file is changed.

## Download

- `CodeIR-v0.2.0.vsix` — install in VS Code 1.95 or newer.
- `CodeIR-QuickStart.zip` — portable backend source, dependency manifests,
  one-command installers/launchers, documentation and the OrderFlow Git bundle.
- `SHA256SUMS.txt` — SHA-256 checksums for both assets.

The VSIX already contains the product backend. The Quick Start archive is an
alternative portable deployment and demonstration bundle; both can coexist.

## Highlights in this release

- revision-keyed HEAD, WORKTREE and historical-commit indexes;
- adaptive weighted RRF over six retrieval signals;
- file/function joint ranking and budgeted, deduplicated evidence;
- isolated Codex execution, concise test feedback and bounded supplemental retrieval;
- rule-based failure attribution with one formal adaptive workflow in the UI;
- conflict-checked patch application and exact safe rollback;
- an isolated per-user Python runtime created on demand;
- a portable three-commit OrderFlow Git bundle and deterministic verification;
- no developer drive paths, API keys, model weights or credentials in the package.

## Installation

1. Install the VSIX from VS Code’s **Install from VSIX** command.
2. Open a Python Git project, grant workspace trust, and open the CodeIR view.
3. Select **Install dependencies & connect**.
4. Install and sign in to the Codex CLI separately before running repair.

The complete guide is in `docs/INSTALL.md`. Dense dependencies are optional;
CodeIR installs the CPU PyTorch wheel when requested and downloads the public
`Salesforce/SweRankEmbed-Small` weights on first Dense indexing. Set
`codeir.dense.model` to `off` for a lexical/structural runtime without Dense.

## Frozen results included as documentation

- A/B/C/D/E: 15/22, 14/22, 17/22, 16/22, 16/22, total 78/110;
- D+ six-case retest: 1/6 final and 0/6 first round; the unique success is
  Matplotlib-25775 in round two;
- OrderFlow: native Codex 569.71 s and D+ 408.29 s, both passing 13 tests;
- `17/22` for D+ is explicitly marked as a conditional scenario, not an
  independent experiment.

See `docs/EXPERIMENTS.md` and the presentation technical manual for definitions,
evidence boundaries and unavailable Usage accounting.

## Verification

- product and retrieval regression tests pass without invoking Codex;
- the extension TypeScript build and packaged activation path pass;
- the VSIX installs through an isolated VS Code CLI profile and bundles the backend;
- a clean temporary directory and venv initialize, start the backend, clone the
  three-commit OrderFlow repository, index HEAD and retrieve it with D+;
- no paid Codex task is invoked during release validation.

## Known limits

- Codex credentials, availability and billing are controlled by the user.
- A generated patch always requires human review before application.
- The public Dense weights follow their upstream license and are not bundled.
- The 22-case results do not guarantee repair quality for arbitrary repositories.
- Screenshots and a demo video are reserved in `docs/media/` and are not fabricated.

MIT License. Third-party tools, models and datasets retain their own licenses.
