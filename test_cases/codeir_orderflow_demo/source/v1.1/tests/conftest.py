"""Shared deterministic fixtures for the OrderFlow demo."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from orderflow.domain.models import Money, OrderLine
from orderflow.repositories.order_repository import OrderRepository
from orderflow.services.inventory_service import InventoryService
from orderflow.services.order_service import OrderService
from orderflow.services.payment_service import PaymentGateway, PaymentService
from orderflow.services.shipping_service import ShippingService
from orderflow.services.stock import StockLedger


class App:
    def __init__(self, tmp_path: Path) -> None:
        self.ledger = StockLedger()
        self.repository = OrderRepository(tmp_path / "orders.json")
        self.inventory = InventoryService(self.ledger)
        self.payments = PaymentService(PaymentGateway())
        self.shipping = ShippingService(self.repository, self.inventory)
        self.orders = OrderService(
            self.repository, self.inventory, self.payments, shipping=self.shipping,
        )
        self.ledger.add("KEYBOARD", 50)
        self.ledger.add("MOUSE", 40)
        self.ledger.add("MONITOR", 10)

    def line(self, sku: str, quantity: int, price: str = "10.00") -> OrderLine:
        return OrderLine(sku=sku, quantity=quantity, unit_price=Money(Decimal(price)))

    def stock(self, sku: str) -> dict[str, int]:
        return self.ledger.snapshot()[sku]


@pytest.fixture()
def app(tmp_path: Path) -> App:
    return App(tmp_path)
