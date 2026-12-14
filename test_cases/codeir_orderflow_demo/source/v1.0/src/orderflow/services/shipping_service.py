"""Shipping service for dispatching whole orders."""

from __future__ import annotations

from uuid import uuid4

from ..domain.enums import InvalidTransition, OrderStatus
from ..domain.models import Order, Shipment
from ..repositories.order_repository import OrderRepository
from .inventory_service import InventoryService


class ShippingService:
    def __init__(self, repository: OrderRepository, inventory: InventoryService) -> None:
        self.repository = repository
        self.inventory = inventory
        self.shipments: list[Shipment] = []

    def ship(self, order_id: str) -> Shipment:
        order = self.repository.get(order_id)
        if order.status != OrderStatus.PAID:
            raise InvalidTransition("only paid orders can be shipped")
        quantities = {line.sku: line.quantity for line in order.lines}
        self.inventory.commit_selection(quantities)
        shipment = Shipment(
            shipment_id=f"shp-{uuid4().hex[:10]}",
            order_id=order.order_id,
            quantities=quantities,
            status="dispatched",
        )
        self.shipments.append(shipment)
        order.status = OrderStatus.SHIPPED
        self.repository.save(order)
        return shipment

    def shipped_quantities(self, order_id: str) -> dict[str, int]:
        totals: dict[str, int] = {}
        for shipment in self.shipments:
            if shipment.order_id != order_id:
                continue
            for sku, quantity in shipment.quantities.items():
                totals[sku] = totals.get(sku, 0) + quantity
        return totals
