# Customer report: inventory jumps after cancelling a partly shipped order

A customer ordered ten units of the same item from the warehouse. Four units were
dispatched in an earlier shipment. The customer then cancelled the rest of the order.

After cancellation, the warehouse stock count no longer matches what the team expects:
the item appears to have returned more units than were still waiting to ship. The four
units that already left the warehouse should remain unavailable, while the six units
that never shipped should become available again.

The order itself reaches the cancelled state and cannot be cancelled again. Normal
orders, orders cancelled before dispatch, fully dispatched orders, and partial dispatch
tracking otherwise behave as expected.

Please locate the warehouse release path used during cancellation and make the stock
ledger reflect only the units that were still outstanding. Keep the existing public
behaviour and the current cancellation state rules.

