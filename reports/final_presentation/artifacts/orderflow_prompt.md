You are repairing a Python project in an isolated CodeIR workspace.
Make the smallest source change that fixes the reported behavior. Do not modify tests to make them pass. Do not commit, create unrelated examples, fetch the network, or edit files outside the workspace.
Inspect enough context to be correct, then leave a concrete patch in the working tree.

## Bug report
When an order is partially shipped and then cancelled, the system incorrectly restores the entire ordered quantity to inventory. For example, a customer orders 10 units and 4 units have already been shipped. Cancelling the order should release only the remaining 6 unshipped units, but the system restores all 10 units. Locate the relevant code responsible for this incorrect inventory behavior.

## Retrieved evidence
# CodeIR evidence pack
Revision: HEAD (commit)
Commit: 33317b4846f1ac854bf8298dc7083311945a0b7d
Method: D+ · Selective adaptive

Only the following files and functions were retrieved from the selected revision.
## src/orderflow/services/order_service.py :: OrderService.cancel (lines 48-58)
Signature: def cancel(self, order_id
Relations: calls get, calls release_reservation, calls save, calls append, calls is_cancellable, calls InvalidTransition, calls refund, calls OrderEvent
```python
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
```
## src/orderflow/services/order_service.py :: OrderService.create_order (lines 29-36)
Signature: def create_order(self, customer_id
Relations: calls Order, calls reserve_for, calls save, calls append, calls ValueError, calls OrderEvent, calls uuid4
```python
    def create_order(self, customer_id: str, lines: list[OrderLine]) -> Order:
        if not lines:
            raise ValueError("an order needs at least one line")
        order = Order(order_id=f"ord-{uuid4().hex[:10]}", customer_id=customer_id, lines=lines)
        self.inventory.reserve_for(order)
        self.repository.save(order)
        self.events.append(OrderEvent("order.created", order.order_id))
        return order
```
## src/orderflow/services/order_service.py :: OrderService.pay (lines 38-46)
Signature: def pay(self, order_id
Relations: calls get, calls pay, calls save, calls append, calls InvalidTransition, calls OrderEvent
```python
    def pay(self, order_id: str) -> Order:
        order = self.repository.get(order_id)
        if order.status != OrderStatus.PENDING:
            raise InvalidTransition("only pending orders can be paid")
        self.payments.pay(order)
        order.status = OrderStatus.PAID
        self.repository.save(order)
        self.events.append(OrderEvent("order.paid", order.order_id))
        return order
```
## src/orderflow/services/order_service.py :: OrderService.dispatch (lines 60-67)
Signature: def dispatch(self, order_id
Relations: calls ship, calls append, calls InvalidTransition, calls OrderEvent
```python
    def dispatch(self, order_id: str, quantities: dict[str, int] | None = None):
        if self.shipping is None:
            raise InvalidTransition("shipping is not configured")
        shipment = self.shipping.ship(order_id, quantities)
        self.events.append(
            OrderEvent("order.dispatched", order_id, {"quantities": shipment.quantities})
        )
        return shipment
```
## src/orderflow/services/shipping_service.py :: ShippingService.shipped_quantity (lines 77-78)
Signature: def shipped_quantity(self, order_id
Relations: calls get, calls shipped_quantities
```python
    def shipped_quantity(self, order_id: str, sku: str) -> int:
        return self.shipped_quantities(order_id).get(sku, 0)
```
## src/orderflow/services/inventory_service.py :: InventoryService.release_reservation (lines 17-19)
Signature: def release_reservation(self, order
Relations: calls release
```python
    def release_reservation(self, order: Order) -> None:
        for line in order.lines:
            self.ledger.release(line.sku, line.quantity)
```
## src/orderflow/services/inventory_service.py :: InventoryService.reserve_for (lines 13-15)
Signature: def reserve_for(self, order
Relations: calls reserve
```python
    def reserve_for(self, order: Order) -> None:
        for line in order.lines:
            self.ledger.reserve(line.sku, line.quantity)
```
## src/orderflow/services/inventory_service.py :: InventoryService (lines 9-26)
Signature: class InventoryService
Relations: 
```python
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
```
## src/orderflow/services/order_service.py :: OrderService (lines 15-67)
Signature: class OrderService
Relations: 
```python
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
```
## src/orderflow/domain/models.py :: Order (lines 47-66)
Signature: class Order
Relations: 
```python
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
```

## Runtime budget
A soft limit is 480 seconds and the process is stopped at 600 seconds. Reserve time to leave the best available patch in the worktree before either limit.
Prioritize the supplied function evidence. Avoid repeating broad repository scans.
Save the smallest useful source patch within 480 seconds, then do only a focused check.
Do not write a narrative report, create examples or temporary files, or leave unrelated changes.