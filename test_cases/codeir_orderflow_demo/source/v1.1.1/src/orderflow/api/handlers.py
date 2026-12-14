"""Thin request handlers that expose order operations to callers."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ..domain.models import Money, OrderLine
from ..services.order_service import OrderService


@dataclass(frozen=True)
class LineRequest:
    sku: str
    quantity: int
    unit_price: str = "10.00"


class OrderHandler:
    """Converts primitive request data into domain calls."""

    def __init__(self, orders: OrderService) -> None:
        self.orders = orders

    def create(self, customer_id: str, lines: list[LineRequest]):
        domain_lines = [
            OrderLine(
                sku=line.sku,
                quantity=line.quantity,
                unit_price=Money(Decimal(line.unit_price)),
            )
            for line in lines
        ]
        return self.orders.create_order(customer_id, domain_lines)

    def pay(self, order_id: str):
        return self.orders.pay(order_id)

    def dispatch(self, order_id: str, quantities: dict[str, int]):
        return self.orders.dispatch(order_id, quantities)

    def cancel(self, order_id: str, reason: str = ""):
        return self.orders.cancel(order_id, reason)
