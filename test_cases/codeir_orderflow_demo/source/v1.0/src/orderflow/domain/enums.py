"""Enumerations shared by the OrderFlow domain."""

from __future__ import annotations

from enum import Enum


class OrderStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    PARTIALLY_SHIPPED = "partially_shipped"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"
    REFUNDED = "refunded"


class PaymentStatus(str, Enum):
    PENDING = "pending"
    CAPTURED = "captured"
    REFUNDED = "refunded"
    FAILED = "failed"


class ShipmentStatus(str, Enum):
    DISPATCHED = "dispatched"
    DELIVERED = "delivered"
    RETURNED = "returned"


class InsufficientStock(Exception):
    """Raised when an operation would drive a stock bucket below zero."""


class InvalidTransition(Exception):
    """Raised when an order cannot move to the requested state."""
