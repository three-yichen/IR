# CodeIR

Adaptive hybrid code retrieval and automated bug repair for Python Git projects.

The extension contains the CodeIR product backend and creates an isolated Python
runtime on first use. It combines BM25, Dense, symbol, path, AST graph and test
signals, prepares budgeted evidence, runs Codex in an isolated clone, executes
tests, attributes failures and presents a native diff for explicit review.

## First run

1. Install `CodeIR-v0.2.0.vsix` and open a Python Git project.
2. Grant workspace trust and open the CodeIR activity-bar view.
3. Select **Install dependencies & connect**.
4. Install and sign in to the Codex CLI separately before starting repair.

No API keys are requested or stored. Dense model weights are downloaded on first
use unless `codeir.dense.model` points to a local path or `off`. The extension
connects only to `127.0.0.1`/localhost by default.

Full documentation, the OrderFlow walkthrough and frozen experiment results are
available at https://github.com/three-yichen/IR.
