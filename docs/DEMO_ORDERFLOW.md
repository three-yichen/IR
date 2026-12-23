# OrderFlow end-to-end demonstration

OrderFlow is a deterministic Python project created for CodeIR. It contains
realistic order, inventory, shipping and stock-ledger services. The repository
is distributed as a Git bundle so it can be cloned without embedding a second
Git repository in the source repository.

## 1. Initialize the project

From the Quick Start archive:

```powershell
.\scripts\init-orderflow.ps1
```

or:

```bash
./scripts/init-orderflow.sh
```

From a source checkout, clone the included bundle:

```bash
git clone examples/orderflow-demo.bundle OrderFlow-Demo
cd OrderFlow-Demo
```

The bundle contains three real commits:

| Revision | Commit | Meaning |
|---|---|---|
| v1.0 | `a35e1efc1e69c4abf62b79495e8df31753c915c4` | Initial order, inventory and payment workflow |
| v1.1 | `1d34a3300b5087e86d4da0fb5a9973ae4cef6eab` | Partial dispatch and shipment tracking |
| v1.1.1 / HEAD | `33317b4846f1ac854bf8298dc7083311945a0b7d` | Request handlers and buggy partial-shipping cancellation |

To rebuild the history from the retained source snapshots instead:

```bash
python scripts/build_orderflow_demo.py --force
python scripts/verify_orderflow_demo.py
```

The verifier copies the target repository to a temporary directory, applies the
reference patch there, and expects Base `11 passed, 2 failed` and Gold
`13 passed`. The reference answer is stored outside the target repository and is
never included in the index or sent to Codex.

## 2. Customer report

Original English report:

> A customer ordered ten units of the same item from the warehouse. Four units
> were dispatched in an earlier shipment. The customer then cancelled the rest
> of the order. After cancellation, the item appears to have returned more units
> than were still waiting to ship. The four units that already left the warehouse
> should remain unavailable, while the six units that never shipped should become
> available again. Locate the warehouse release path used during cancellation and
> make the stock ledger reflect only the units that are still outstanding.

中文说明：客户订购 10 件商品，其中 4 件已发运，随后取消剩余订单。取消订单时库存被多恢复，已发运的 4 件不应重新入库，尚未发运的 6 件才应恢复可用。需要定位取消过程中释放仓库库存的路径，使库存账本只释放仍处于未发运状态的数量。

## 3. Use the VS Code extension

1. Open the cloned `OrderFlow-Demo` folder and grant workspace trust.
2. Open the **CodeIR** activity-bar view. Confirm the Local runtime card reports Python and Git.
3. In **Workspace**, build the HEAD index. CodeIR indexes the selected Git revision and function bodies.
4. In **Search**, paste the customer report. The formal UI always uses the default adaptive strategy. Inspect the ranked functions and files, including `InventoryService.release_reservation` and `OrderService.cancel`.
5. In **Repair**, paste the same report, keep the default test command and inspect the generated native diff.
6. Explicitly confirm **Apply patch** only after reviewing it. **Safe undo** restores the pre-application bytes and refuses to overwrite files changed after application.

Useful selectors:

```text
Target test:
tests/test_cancellation.py::test_cancel_after_partial_dispatch_restores_only_unshipped_units

Regression tests:
tests/test_partial_shipping.py::test_partial_dispatch_updates_order_and_stock
tests/test_orderflow.py::test_cancel_unshipped_order_restores_reservation
```

The test command can remain:

```text
{python} -m pytest -q
```

## 4. What the demonstration exercises

- revision-keyed indexing: v1.0, v1.1 and v1.1.1 have different implementations;
- adaptive hybrid retrieval over BM25, Dense, symbol, path, graph and test signals;
- function evidence deduplication under a token budget;
- isolated Codex execution and real pytest feedback;
- failure attribution and bounded supplemental retrieval when justified;
- native diff review, conflict checks, patch application and exact rollback.

In the frozen research run, native Codex took 569.71 seconds and D+ took 408.29
seconds; both passed all 13 configured tests. These are observations from that
saved run, not a runtime guarantee for a new machine or model call.
