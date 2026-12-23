```mermaid
flowchart LR
  API[OrderHandler.cancel] --> OS[OrderService.cancel]
  OS --> IC[Order.is_cancellable]
  OS --> IR[InventoryService.release_reservation]
  IR --> SL[StockLedger.release]
  OS --> REP[OrderRepository.save]
  OS --> PAY[PaymentService.refund]

  API2[OrderHandler.dispatch] --> OD[OrderService.dispatch]
  OD --> SS[ShippingService.ship]
  SS --> OQ[ShippingService.outstanding_quantities]
  SS --> ICS[InventoryService.commit_selection]
  ICS --> SLS[StockLedger.ship]
```

修复路径：

```text
OrderService.cancel
  -> ShippingService.outstanding_quantities(order)  # PARTIALLY_SHIPPED
  -> InventoryService.release_reservation(order, {"KEYBOARD": 6})
  -> StockLedger.release("KEYBOARD", 6)
```
