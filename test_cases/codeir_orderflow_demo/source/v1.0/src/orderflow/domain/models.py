"""Domain entities for orders, inventory and fulfilment."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .enums import OrderStatus, PaymentStatus


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str = "USD"

    def __post_init__(self) -> None:
        if self.amount < 0:
            raise ValueError("money cannot be negative")
        if len(self.currency) != 3:
            raise ValueError("currency must use a three-letter code")

    def __mul__(self, quantity: int) -> "Money":
        return Money(self.amount * quantity, self.currency)

    def __add__(self, other: "Money") -> "Money":
        if self.currency != other.currency:
            raise ValueError("currency mismatch")
        return Money(self.amount + other.amount, self.currency)


@dataclass
class OrderLine:
    sku: str
    quantity: int
    unit_price: Money

    def __post_init__(self) -> None:
        if self.quantity <= 0:
            raise ValueError("order line quantity must be positive")

    @property
    def subtotal(self) -> Money:
        return self.unit_price * self.quantity


@dataclass
class Order:
    order_id: str
    customer_id: str
    lines: list[OrderLine]
    status: OrderStatus = OrderStatus.PENDING
    payment_status: PaymentStatus = PaymentStatus.PENDING

    @property
    def total(self) -> Money:
        currency = self.lines[0].unit_price.currency if self.lines else "USD"
        total = Money(Decimal("0"), currency)
        for line in self.lines:
            total = total + line.subtotal
        return total

    def quantity_for(self, sku: str) -> int:
        return sum(line.quantity for line in self.lines if line.sku == sku)

    def is_cancellable(self) -> bool:
        return self.status in {OrderStatus.PENDING, OrderStatus.PAID, OrderStatus.PARTIALLY_SHIPPED}


@dataclass
class StockItem:
    """Warehouse counters for one SKU.

    on_hand: units currently sellable in the warehouse.
    reserved: units held for open orders but still in the warehouse.
    committed: units dispatched with a shipment and no longer in the warehouse.
    """

    sku: str
    on_hand: int
    reserved: int = 0
    committed: int = 0

    @property
    def available(self) -> int:
        return self.on_hand


@dataclass
class Shipment:
    shipment_id: str
    order_id: str
    quantities: dict[str, int]
    status: str = "dispatched"
    delivered: bool = False

    def total_units(self) -> int:
        return sum(self.quantities.values())


@dataclass
class OrderEvent:
    kind: str
    order_id: str
    details: dict = field(default_factory=dict)
