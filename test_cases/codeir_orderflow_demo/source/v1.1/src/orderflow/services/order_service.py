"""Order lifecycle: creation, payment, cancellation and fulfilment state."""

from __future__ import annotations

from uuid import uuid4

from ..domain.enums import InvalidTransition, OrderStatus, PaymentStatus
from ..domain.models import Order, OrderEvent, OrderLine
from ..repositories.order_repository import OrderRepository
from .inventory_service import InventoryService
from .payment_service import PaymentService
from .shipping_service import ShippingService


class OrderService:
    def __init__(
        self,
        repository: OrderRepository,
        inventory: InventoryService,
        payments: PaymentService,
        shipping: ShippingService | None = None,
    ) -> None:
        self.repository = repository
        self.inventory = inventory
        self.payments = payments
        self.shipping = shipping
        self.events: list[OrderEvent] = []

    def create_order(self, customer_id: str, lines: list[OrderLine]) -> Order:
        if not lines:
            raise ValueError("an order needs at least one line")
        order = Order(order_id=f"ord-{uuid4().hex[:10]}", customer_id=customer_id, lines=lines)
        self.inventory.reserve_for(order)
        self.repository.save(order)
        self.events.append(OrderEvent("order.created", order.order_id))
        return order

    def pay(self, order_id: str) -> Order:
        order = self.repository.get(order_id)
        if order.status != OrderStatus.PENDING:
            raise InvalidTransition("only pending orders can be paid")
        self.payments.pay(order)
        order.status = OrderStatus.PAID
        self.repository.save(order)
        self.events.append(OrderEvent("order.paid", order.order_id))
        return order

    def cancel(self, order_id: str, reason: str = "") -> Order:
        order = self.repository.get(order_id)
        if not order.is_cancellable():
            raise InvalidTransition(f"order {order.status.value} cannot be cancelled")
        self.inventory.release_reservation(order)
        order.status = OrderStatus.CANCELLED
        self.repository.save(order)
        if order.payment_status == PaymentStatus.CAPTURED:
            self.payments.refund(order)
        self.events.append(OrderEvent("order.cancelled", order.order_id, {"reason": reason}))
        return order

    def dispatch(self, order_id: str, quantities: dict[str, int] | None = None):
        if self.shipping is None:
            raise InvalidTransition("shipping is not configured")
        shipment = self.shipping.ship(order_id, quantities)
        self.events.append(
            OrderEvent("order.dispatched", order_id, {"quantities": shipment.quantities})
        )
        return shipment
