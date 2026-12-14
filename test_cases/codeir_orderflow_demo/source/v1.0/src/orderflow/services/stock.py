"""In-memory stock ledger shared by the service layer."""

from __future__ import annotations

from threading import RLock

from ..domain.enums import InsufficientStock
from ..domain.models import StockItem


class StockLedger:
    def __init__(self) -> None:
        self._items: dict[str, StockItem] = {}
        self._lock = RLock()

    def add(self, sku: str, quantity: int) -> StockItem:
        with self._lock:
            item = self._items.setdefault(sku, StockItem(sku=sku, on_hand=0))
            item.on_hand += quantity
            return item

    def get(self, sku: str) -> StockItem:
        return self._items[sku]

    def reserve(self, sku: str, quantity: int) -> None:
        with self._lock:
            item = self._items[sku]
            if item.available < quantity:
                raise InsufficientStock(f"{sku}: requested {quantity}, available {item.available}")
            item.on_hand -= quantity
            item.reserved += quantity

    def release(self, sku: str, quantity: int) -> None:
        """Return held units to the sellable warehouse bucket."""
        with self._lock:
            item = self._items[sku]
            item.on_hand += max(0, quantity)
            item.reserved = max(0, item.reserved - quantity)

    def ship(self, sku: str, quantity: int) -> None:
        """Dispatch reserved units; they leave the warehouse."""
        with self._lock:
            item = self._items[sku]
            if item.reserved < quantity:
                raise InsufficientStock(f"{sku}: cannot ship unreserved units")
            item.reserved -= quantity
            item.committed += quantity

    def return_committed(self, sku: str, quantity: int) -> None:
        """Bring dispatched units back after a return."""
        with self._lock:
            item = self._items[sku]
            quantity = max(0, min(quantity, item.committed))
            item.committed -= quantity
            item.on_hand += quantity

    def snapshot(self) -> dict[str, dict[str, int]]:
        return {
            sku: {
                "on_hand": item.on_hand,
                "reserved": item.reserved,
                "committed": item.committed,
                "available": item.available,
            }
            for sku, item in sorted(self._items.items())
        }
