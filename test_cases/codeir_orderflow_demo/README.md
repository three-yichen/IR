# CodeIR OrderFlow demonstration case

This directory contains a self-contained Python Git project that demonstrates
version-aware retrieval, repair, testing and patch review in CodeIR.

## Open this folder in VS Code

Open exactly:

    F:\IR\IR\test_cases\codeir_orderflow_demo\repository

Do not open the parent case directory. The parent contains reference materials that
must stay outside the CodeIR index and outside the Codex context.

## What to try

1. Open the CodeIR activity bar and connect the workspace.
2. Build or reuse the index for committed HEAD.
3. Copy the Bug description from ../issue.md into Search and run strategy D+.
4. Start a repair with the default D+ strategy and the test command below.
5. Review the native diff, apply it, then undo it with the rollback action.

Test command:

    python -m pytest -q

Target tests:

    tests/test_cancellation.py::test_cancel_after_partial_dispatch_restores_only_unshipped_units

Regression tests:

    tests/test_partial_shipping.py::test_partial_dispatch_updates_order_and_stock
    tests/test_orderflow.py::test_cancel_unshipped_order_restores_reservation

## Repository layout

    src/orderflow/domain         entities, money and enums
    src/orderflow/services       order, inventory, payment and shipping logic
    src/orderflow/repositories   order persistence adapter
    src/orderflow/api            request handlers
    tests                        deterministic pytest suite

The repository has three meaningful commits. HEAD is the buggy v1.1.1 revision.
The initial v1.0 revision predates partial dispatch, so the same functions have
different implementations across revisions. That makes it useful for checking that
CodeIR keeps historical and current evidence separate.

## Rebuild the Git history

The target repository is a real standalone Git checkout. Its three versions are also
kept under source/ so the checkout can be regenerated deterministically:

    python scripts/build_orderflow_demo.py --force
    python scripts/verify_orderflow_demo.py

The builder recreates the same three commits and leaves the working tree clean. The
reference answer is never copied into repository/.
