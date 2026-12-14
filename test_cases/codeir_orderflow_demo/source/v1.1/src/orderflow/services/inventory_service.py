"""Inventory service: reserves, releases and ships stock for orders."""

from __future__ import annotations

from ..domain.models import Order
from .stock import StockLedger


class InventoryService:
    def __init__(self, ledger: StockLedger) -> None:
        self.ledger = ledger

    def reserve_for(self, order: Order) -> None:
        for line in order.lines:
            self.ledger.reserve(line.sku, line.quantity)

    def release_reservation(self, order: Order) -> None:
        for line in order.lines:
            self.ledger.release(line.sku, line.quantity)

    def commit_selection(self, quantities: dict[str, int]) -> None:
        for sku, quantity in quantities.items():
            self.ledger.ship(sku, quantity)

    def available(self, sku: str) -> int:
        return self.ledger.get(sku).available
