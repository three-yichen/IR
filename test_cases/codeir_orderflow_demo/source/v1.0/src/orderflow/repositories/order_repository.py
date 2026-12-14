"""Persistence adapter for orders.

The repository exposes a small interface so services can be tested without a
database. A JSON-backed implementation is included for demos.
"""

from __future__ import annotations

import json
from pathlib import Path
from threading import RLock

from ..domain.models import Order


class OrderRepository:
    def __init__(self, path: Path | None = None) -> None:
        self._orders: dict[str, Order] = {}
        self._path = path
        self._lock = RLock()

    def save(self, order: Order) -> None:
        with self._lock:
            self._orders[order.order_id] = order
            self._flush()

    def get(self, order_id: str) -> Order:
        with self._lock:
            if order_id not in self._orders:
                raise KeyError(f"unknown order: {order_id}")
            return self._orders[order_id]

    def list(self) -> list[Order]:
        return sorted(self._orders.values(), key=lambda item: item.order_id)

    def _flush(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = [
            {
                "order_id": order.order_id,
                "customer_id": order.customer_id,
                "status": order.status.value,
                "payment_status": order.payment_status.value,
                "lines": [
                    {
                        "sku": line.sku,
                        "quantity": line.quantity,
                        "unit_price": str(line.unit_price.amount),
                    }
                    for line in order.lines
                ],
            }
            for order in self._orders.values()
        ]
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
