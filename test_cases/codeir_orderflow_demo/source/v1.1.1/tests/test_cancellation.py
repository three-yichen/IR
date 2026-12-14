"""Cancellation after a partial dispatch must restore only undispatched units."""

from __future__ import annotations

import pytest

from orderflow.domain.enums import InvalidTransition, OrderStatus


def test_cancel_after_partial_dispatch_restores_only_unshipped_units(app):
    order = app.orders.create_order("cust-cancel", [app.line("KEYBOARD", 10)])
    app.orders.pay(order.order_id)
    app.orders.dispatch(order.order_id, {"KEYBOARD": 4})

    app.orders.cancel(order.order_id, "customer cancelled the remaining units")

    cancelled = app.repository.get(order.order_id)
    assert cancelled.status == OrderStatus.CANCELLED
    stock = app.stock("KEYBOARD")
    assert stock["committed"] == 4, "dispatched units stay with the customer"
    assert stock["reserved"] == 0, "no warehouse reservation may survive cancellation"
    assert stock["on_hand"] == 46, "only the six undispatched units return to stock"
    assert stock["available"] == 46


def test_cancel_after_partial_dispatch_twice_is_rejected(app):
    order = app.orders.create_order("cust-twice", [app.line("MOUSE", 6)])
    app.orders.pay(order.order_id)
    app.orders.dispatch(order.order_id, {"MOUSE": 2})
    app.orders.cancel(order.order_id)

    with pytest.raises(InvalidTransition):
        app.orders.cancel(order.order_id)
    assert app.stock("MOUSE")["on_hand"] == 38
