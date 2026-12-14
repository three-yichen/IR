# Evaluation notes

## Intent

The defect is a business-state bug, not a syntax error. The warehouse ledger uses three
counters: on-hand, reserved and committed. Partial dispatch moves units from reserved to
committed. Cancellation must return only the still-reserved units to the warehouse and
must not touch committed units.

The current Base implementation releases the full ordered quantity through the ledger,
which adds every ordered unit back to on-hand. For an order of ten units with four
dispatched, the six reserved units and four committed units are both restored, so
on-hand rises to fifty instead of forty-six.

## Cross-file nature

- order_service.cancel coordinates the lifecycle transition.
- shipping_service.outstanding_quantities computes what remains.
- inventory_service controls the stock ledger operation.
- stock.StockLedger owns the counters.
- tests/conftest.py wires the services together.

A caller-only fix that flips an order flag will not pass the stock assertions. A
ledger-only change that blindly restores every unit will not pass either.

## Reference patch

reference/gold.patch changes three source files. It adds an explicit outstanding-release
path and routes cancellation through it. It does not modify tests.

## Isolation

All reference files stay outside repository/. The target Git status is clean at the
buggy HEAD, and CodeIR must never index reference/.

