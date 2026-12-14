"""Business behaviour that must remain stable across the partial-shipping work."""

from __future__ import annotations

import pytest

from orderflow.domain.enums import InvalidTransition, OrderStatus, PaymentStatus


def test_create_order_reserves_stock(app):
    order = app.orders.create_order("cust-1", [app.line("KEYBOARD", 3)])
    assert order.status == OrderStatus.PENDING
    assert app.stock("KEYBOARD")["reserved"] == 3
    assert app.stock("KEYBOARD")["available"] == 47
    assert app.repository.get(order.order_id).order_id == order.order_id


def test_pay_order_captures_payment(app):
    order = app.orders.create_order("cust-1", [app.line("MOUSE", 2, "25.00")])
    paid = app.orders.pay(order.order_id)
    assert paid.status == OrderStatus.PAID
    assert paid.payment_status == PaymentStatus.CAPTURED
    assert str(paid.total.amount) == "50.00"


def test_insufficient_stock_is_rejected(app):
    with pytest.raises(Exception):
        app.orders.create_order("cust-2", [app.line("MONITOR", 11)])


def test_full_shipment_then_cancel_is_blocked(app):
    order = app.orders.create_order("cust-3", [app.line("MONITOR", 2)])
    app.orders.pay(order.order_id)
    app.orders.dispatch(order.order_id, {"MONITOR": 2})
    with pytest.raises(InvalidTransition):
        app.orders.cancel(order.order_id)


def test_cancel_unshipped_order_restores_reservation(app):
    order = app.orders.create_order("cust-4", [app.line("KEYBOARD", 5)])
    app.orders.cancel(order.order_id, "customer changed their mind")
    assert app.repository.get(order.order_id).status == OrderStatus.CANCELLED
    assert app.stock("KEYBOARD")["reserved"] == 0
    assert app.stock("KEYBOARD")["available"] == 50


def test_payment_failure_keeps_order_pending(app):
    app.payments.gateway.fail_next("cust-5")
    order = app.orders.create_order("cust-5", [app.line("MOUSE", 1)])
    with pytest.raises(RuntimeError):
        app.orders.pay(order.order_id)
    assert app.repository.get(order.order_id).status == OrderStatus.PENDING
    assert app.stock("MOUSE")["reserved"] == 1
