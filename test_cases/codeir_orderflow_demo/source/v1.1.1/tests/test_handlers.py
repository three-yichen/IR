"""Request handlers translate primitive data without changing business rules."""

from __future__ import annotations

from orderflow.api.handlers import LineRequest, OrderHandler


def test_handler_creates_and_dispatches_order(app):
    handler = OrderHandler(app.orders)
    order = handler.create("cust-api", [LineRequest("MOUSE", 2, "15.00")])
    assert order.order_id.startswith("ord-")
    handler.pay(order.order_id)
    shipment = handler.dispatch(order.order_id, {"MOUSE": 1})
    assert shipment.quantities == {"MOUSE": 1}
