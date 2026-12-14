"""Partial dispatch keeps fulfilment state consistent with the warehouse."""

from __future__ import annotations

import pytest

from orderflow.domain.enums import InvalidTransition, OrderStatus


def test_partial_dispatch_updates_order_and_stock(app):
    order = app.orders.create_order("cust-partial", [app.line("KEYBOARD", 10)])
    app.orders.pay(order.order_id)
    shipment = app.orders.dispatch(order.order_id, {"KEYBOARD": 4})
    assert shipment.quantities == {"KEYBOARD": 4}
    assert app.repository.get(order.order_id).status == OrderStatus.PARTIALLY_SHIPPED
    assert app.shipping.shipped_quantity(order.order_id, "KEYBOARD") == 4
    stock = app.stock("KEYBOARD")
    assert stock["reserved"] == 6
    assert stock["committed"] == 4
    assert stock["available"] == 40


def test_second_dispatch_completes_outstanding_units(app):
    order = app.orders.create_order("cust-second", [app.line("MOUSE", 5)])
    app.orders.pay(order.order_id)
    app.orders.dispatch(order.order_id, {"MOUSE": 2})
    app.orders.dispatch(order.order_id, {"MOUSE": 3})
    assert app.repository.get(order.order_id).status == OrderStatus.SHIPPED
    assert app.stock("MOUSE")["reserved"] == 0
    assert app.stock("MOUSE")["committed"] == 5


def test_dispatch_more_than_outstanding_is_rejected(app):
    order = app.orders.create_order("cust-over", [app.line("MONITOR", 2)])
    app.orders.pay(order.order_id)
    app.orders.dispatch(order.order_id, {"MONITOR": 1})
    with pytest.raises(InvalidTransition):
        app.orders.dispatch(order.order_id, {"MONITOR": 2})


def test_mark_delivered_tracks_shipment(app):
    order = app.orders.create_order("cust-delivery", [app.line("KEYBOARD", 2)])
    app.orders.pay(order.order_id)
    shipment = app.orders.dispatch(order.order_id, {"KEYBOARD": 2})
    delivered = app.shipping.mark_delivered(shipment.shipment_id)
    assert delivered.delivered is True
    assert delivered.status == "delivered"
