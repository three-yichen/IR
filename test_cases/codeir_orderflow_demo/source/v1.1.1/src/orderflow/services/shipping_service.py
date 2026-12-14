"""Shipping service supporting partial dispatch and delivery tracking."""

from __future__ import annotations

from uuid import uuid4

from ..domain.enums import InvalidTransition, OrderStatus, ShipmentStatus
from ..domain.models import Order, Shipment
from ..repositories.order_repository import OrderRepository
from .inventory_service import InventoryService


class ShippingService:
    def __init__(self, repository: OrderRepository, inventory: InventoryService) -> None:
        self.repository = repository
        self.inventory = inventory
        self.shipments: list[Shipment] = []

    def ship(self, order_id: str, quantities: dict[str, int] | None = None) -> Shipment:
        order = self.repository.get(order_id)
        if order.status not in {OrderStatus.PAID, OrderStatus.PARTIALLY_SHIPPED}:
            raise InvalidTransition("only paid or partially shipped orders can be dispatched")
        requested = quantities or {line.sku: line.quantity for line in order.lines}
        outstanding = self.outstanding_quantities(order)
        selection: dict[str, int] = {}
        for sku, quantity in requested.items():
            remaining = outstanding.get(sku, 0)
            if quantity <= 0 or quantity > remaining:
                raise InvalidTransition(f"{sku}: cannot dispatch {quantity}; {remaining} outstanding")
            selection[sku] = quantity
        if not selection:
            raise InvalidTransition("a shipment needs at least one unit")
        self.inventory.commit_selection(selection)
        shipment = Shipment(
            shipment_id=f"shp-{uuid4().hex[:10]}",
            order_id=order.order_id,
            quantities=selection,
            status=ShipmentStatus.DISPATCHED.value,
        )
        self.shipments.append(shipment)
        order.status = (
            OrderStatus.SHIPPED
            if not self.outstanding_quantities(order)
            else OrderStatus.PARTIALLY_SHIPPED
        )
        self.repository.save(order)
        return shipment

    def mark_delivered(self, shipment_id: str) -> Shipment:
        shipment = next(item for item in self.shipments if item.shipment_id == shipment_id)
        shipment.status = ShipmentStatus.DELIVERED.value
        shipment.delivered = True
        return shipment

    def shipped_quantities(self, order_id: str) -> dict[str, int]:
        totals: dict[str, int] = {}
        for shipment in self.shipments:
            if shipment.order_id != order_id or shipment.status == ShipmentStatus.RETURNED.value:
                continue
            for sku, quantity in shipment.quantities.items():
                totals[sku] = totals.get(sku, 0) + quantity
        return totals

    def outstanding_quantities(self, order_id_or_order: str | Order) -> dict[str, int]:
        order = (
            self.repository.get(order_id_or_order)
            if isinstance(order_id_or_order, str)
            else order_id_or_order
        )
        shipped = self.shipped_quantities(order.order_id)
        return {
            line.sku: line.quantity - shipped.get(line.sku, 0)
            for line in order.lines
            if line.quantity > shipped.get(line.sku, 0)
        }

    def shipped_quantity(self, order_id: str, sku: str) -> int:
        return self.shipped_quantities(order_id).get(sku, 0)
