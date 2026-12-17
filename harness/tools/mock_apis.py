"""W3-style mock customer-support tools with controlled injected latency.

Phase 0 smoke test runs these in-process. The main-run W3 serves the same tools
from mock_api_server/ over HTTP (design section 4), so network hops are real there.

Latency: lognormal with a configurable median (default 150 ms) and sigma, from a
seeded RNG so every cell sees the same latency sequence for the same task.
"""
from __future__ import annotations

import math
import random
import time
from typing import Any, Callable

CUSTOMERS = {
    "ana@example.com": {"customer_id": "C-100", "name": "Ana Ruiz", "tier": "gold"},
    "ben@example.com": {"customer_id": "C-101", "name": "Ben Okafor", "tier": "standard"},
    "chen@example.com": {"customer_id": "C-102", "name": "Chen Wu", "tier": "standard"},
}
ORDERS = {
    "A-1042": {"customer_id": "C-100", "status": "shipped", "carrier": "UPS", "sku": "SKU-7", "total": 59.0},
    "A-1043": {"customer_id": "C-101", "status": "processing", "carrier": None, "sku": "SKU-3", "total": 19.5},
    "A-1044": {"customer_id": "C-102", "status": "delivered", "carrier": "FedEx", "sku": "SKU-9", "total": 120.0},
    "A-1045": {"customer_id": "C-100", "status": "cancelled", "carrier": None, "sku": "SKU-3", "total": 19.5},
}
INVENTORY = {"SKU-3": 0, "SKU-7": 42, "SKU-9": 5}

SCHEMAS = [
    {"type": "function", "function": {
        "name": "lookup_customer", "description": "Find a customer by email address.",
        "parameters": {"type": "object", "properties": {"email": {"type": "string"}}, "required": ["email"]}}},
    {"type": "function", "function": {
        "name": "get_order", "description": "Get an order's status, carrier, SKU and total by order ID.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}},
    {"type": "function", "function": {
        "name": "list_orders", "description": "List order IDs for a customer ID.",
        "parameters": {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"]}}},
    {"type": "function", "function": {
        "name": "check_inventory", "description": "Units in stock for a SKU.",
        "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]}}},
    {"type": "function", "function": {
        "name": "refund", "description": "Refund an order. Only delivered or shipped orders can be refunded.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}, "amount": {"type": "number"}},
                       "required": ["order_id", "amount"]}}},
]
REQUIRED = {s["function"]["name"]: s["function"]["parameters"]["required"] for s in SCHEMAS}


def _lookup_customer(email: str) -> dict[str, Any]:
    c = CUSTOMERS.get(email.strip().lower())
    return c or {"error": "customer_not_found"}


def _get_order(order_id: str) -> dict[str, Any]:
    o = ORDERS.get(order_id.strip().upper())
    return {"order_id": order_id.upper(), **o} if o else {"error": "order_not_found"}


def _list_orders(customer_id: str) -> dict[str, Any]:
    return {"order_ids": [k for k, v in ORDERS.items() if v["customer_id"] == customer_id.strip().upper()]}


def _check_inventory(sku: str) -> dict[str, Any]:
    s = sku.strip().upper()
    return {"sku": s, "in_stock": INVENTORY[s]} if s in INVENTORY else {"error": "sku_not_found"}


def _refund(order_id: str, amount: float) -> dict[str, Any]:
    o = ORDERS.get(order_id.strip().upper())
    if not o:
        return {"error": "order_not_found"}
    if o["status"] not in ("shipped", "delivered"):
        return {"error": f"cannot_refund_{o['status']}"}
    if amount > o["total"]:
        return {"error": "amount_exceeds_total"}
    return {"refund_id": f"R-{order_id.upper()}", "amount": amount, "status": "issued"}


IMPLS: dict[str, Callable[..., dict[str, Any]]] = {
    "lookup_customer": _lookup_customer, "get_order": _get_order, "list_orders": _list_orders,
    "check_inventory": _check_inventory, "refund": _refund,
}


class MockTools:
    tool_type = "external_api_mock"
    schemas = SCHEMAS

    def __init__(self, median_ms: float = 150.0, sigma: float = 0.5, seed: int = 0):
        self.median_ms, self.sigma = median_ms, sigma
        self.rng = random.Random(seed)

    def injected_ms(self) -> float:
        return self.median_ms * math.exp(self.rng.gauss(0.0, self.sigma))

    def validate(self, name: str, args: Any) -> str | None:
        """Return an error reason code, or None if the call is valid."""
        if name not in IMPLS:
            return "unknown_tool"
        if not isinstance(args, dict):
            return "args_not_object"
        missing = [k for k in REQUIRED[name] if k not in args]
        return f"missing_args:{','.join(missing)}" if missing else None

    def call(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], float]:
        delay = self.injected_ms()
        time.sleep(delay / 1000.0)
        try:
            return IMPLS[name](**args), delay
        except TypeError as e:
            return {"error": f"bad_arguments: {e}"}, delay
