"""Payment service with an in-process deterministic gateway."""

from __future__ import annotations

from ..domain.enums import PaymentStatus
from ..domain.models import Order


class PaymentGateway:
    """Deterministic stand-in for an external card processor."""

    def __init__(self) -> None:
        self._captured: dict[str, int] = {}
        self._failures: set[str] = set()

    def fail_next(self, customer_id: str) -> None:
        self._failures.add(customer_id)

    def capture(self, order: Order) -> str:
        if order.customer_id in self._failures:
            self._failures.discard(order.customer_id)
            order.payment_status = PaymentStatus.FAILED
            raise RuntimeError("card declined")
        self._captured[order.order_id] = int(order.total.amount * 100)
        order.payment_status = PaymentStatus.CAPTURED
        return f"auth-{order.order_id}"

    def refund(self, order: Order) -> str:
        amount = self._captured.pop(order.order_id, 0)
        order.payment_status = PaymentStatus.REFUNDED
        return f"refund-{order.order_id}-{amount}"


class PaymentService:
    def __init__(self, gateway: PaymentGateway) -> None:
        self.gateway = gateway

    def pay(self, order: Order) -> str:
        return self.gateway.capture(order)

    def refund(self, order: Order) -> str:
        return self.gateway.refund(order)
