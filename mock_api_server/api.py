"""W3 mock store APIs: data, tool schemas and business rules (no HTTP here; see server.py).

Fictional store "Trailhead Supply". The date is fixed at TODAY so refund windows are deterministic.
State that tools change (refunds) lives in a Session, one per task run, so runs never interact.
"""
from __future__ import annotations

import copy
from datetime import date
from typing import Any

TODAY = date(2024, 6, 15)
REFUND_WINDOW_DAYS = {"standard": 30, "gold": 60}

CUSTOMERS = {
    "ana@example.com": {"customer_id": "C-100", "name": "Ana Ruiz", "tier": "gold"},
    "ben@example.com": {"customer_id": "C-101", "name": "Ben Okafor", "tier": "standard"},
    "chen@example.com": {"customer_id": "C-102", "name": "Chen Wu", "tier": "standard"},
    "dara@example.com": {"customer_id": "C-103", "name": "Dara Singh", "tier": "gold"},
    "eli@example.com": {"customer_id": "C-104", "name": "Eli Novak", "tier": "standard"},
    "fatima@example.com": {"customer_id": "C-105", "name": "Fatima Haddad", "tier": "standard"},
    "gus@example.com": {"customer_id": "C-106", "name": "Gus Moreau", "tier": "gold"},
    "hana@example.com": {"customer_id": "C-107", "name": "Hana Sato", "tier": "standard"},
}

PRODUCTS = {
    "SKU-1": {"name": "Trail Mug", "price": 12.00, "in_stock": 120, "restock_date": None},
    "SKU-2": {"name": "Headlamp", "price": 35.00, "in_stock": 0, "restock_date": "2024-06-28"},
    "SKU-3": {"name": "Rain Jacket", "price": 89.00, "in_stock": 4, "restock_date": None},
    "SKU-4": {"name": "Wool Socks", "price": 15.00, "in_stock": 300, "restock_date": None},
    "SKU-5": {"name": "Camp Stove", "price": 64.50, "in_stock": 0, "restock_date": None},
    "SKU-6": {"name": "Water Filter", "price": 42.00, "in_stock": 17, "restock_date": None},
    "SKU-7": {"name": "Daypack", "price": 59.00, "in_stock": 42, "restock_date": None},
    "SKU-8": {"name": "Sleeping Pad", "price": 79.00, "in_stock": 2, "restock_date": None},
}


def _order(cid, status, items, placed, shipped=None, delivered=None, carrier=None, tracking=None, refunded=0.0):
    total = round(sum(PRODUCTS[s]["price"] * q for s, q in items), 2)
    return {"customer_id": cid, "status": status, "placed_on": placed, "shipped_on": shipped,
            "delivered_on": delivered, "carrier": carrier, "tracking": tracking,
            "items": [{"sku": s, "name": PRODUCTS[s]["name"], "qty": q, "unit_price": PRODUCTS[s]["price"]} for s, q in items],
            "total": total, "refunded": refunded}


ORDERS = {
    "A-1001": _order("C-100", "delivered", [("SKU-3", 1)], "2024-05-27", "2024-05-29", "2024-06-01", "UPS", "1Z999AA10123456701"),
    "A-1002": _order("C-100", "shipped", [("SKU-7", 1), ("SKU-4", 2)], "2024-06-10", "2024-06-12", None, "UPS", "1Z999AA10123456784"),
    "A-1003": _order("C-101", "processing", [("SKU-2", 1)], "2024-06-14"),
    "A-1004": _order("C-101", "delivered", [("SKU-6", 1)], "2024-04-14", "2024-04-16", "2024-04-20", "USPS", "9400111899223817"),
    "A-1005": _order("C-102", "delivered", [("SKU-8", 1), ("SKU-1", 2)], "2024-06-04", "2024-06-06", "2024-06-10", "FedEx", "7712 3456 7890"),
    "A-1006": _order("C-102", "cancelled", [("SKU-5", 1)], "2024-06-02"),
    "A-1007": _order("C-103", "delivered", [("SKU-1", 4)], "2024-05-14", "2024-05-16", "2024-05-20", "UPS", "1Z999AA10123456755", refunded=12.00),
    "A-1008": _order("C-103", "shipped", [("SKU-3", 1)], "2024-06-12", "2024-06-14", None, "FedEx", "7712 3456 7911"),
    "A-1009": _order("C-104", "delivered", [("SKU-4", 3)], "2024-05-31", "2024-06-02", "2024-06-05", "USPS", "9400111899223899"),
    "A-1010": _order("C-104", "processing", [("SKU-6", 2)], "2024-06-14"),
    "A-1011": _order("C-105", "delivered", [("SKU-7", 1)], "2024-05-03", "2024-05-06", "2024-05-10", "UPS", "1Z999AA10123456722"),
    "A-1012": _order("C-105", "delivered", [("SKU-2", 2)], "2024-06-07", "2024-06-09", "2024-06-13", "UPS", "1Z999AA10123456733"),
    "A-1013": _order("C-106", "delivered", [("SKU-5", 1), ("SKU-6", 1)], "2024-06-01", "2024-06-04", "2024-06-08", "FedEx", "7712 3456 7922"),
    "A-1014": _order("C-106", "shipped", [("SKU-8", 1)], "2024-06-11", "2024-06-13", None, "USPS", "9400111899223844"),
    "A-1015": _order("C-107", "delivered", [("SKU-1", 1)], "2024-06-05", "2024-06-07", "2024-06-11", "USPS", "9400111899223855"),
    "A-1016": _order("C-107", "processing", [("SKU-3", 1), ("SKU-4", 1)], "2024-06-14"),
    "A-1017": _order("C-106", "delivered", [("SKU-7", 1)], "2024-04-25", "2024-04-27", "2024-05-01", "UPS", "1Z999AA10123456766"),
}

SCHEMAS = [
    {"type": "function", "function": {
        "name": "lookup_customer", "description": "Find a customer by email address. Returns customer_id, name and tier.",
        "parameters": {"type": "object", "properties": {"email": {"type": "string"}}, "required": ["email"]}}},
    {"type": "function", "function": {
        "name": "list_orders", "description": "List a customer's orders (order_id, status, placed_on).",
        "parameters": {"type": "object", "properties": {"customer_id": {"type": "string"}}, "required": ["customer_id"]}}},
    {"type": "function", "function": {
        "name": "get_order", "description": "Full details of an order: customer_id, status, dates, carrier, tracking, items, total and amount already refunded.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}},
    {"type": "function", "function": {
        "name": "check_inventory", "description": "Stock level, price and restock date (if known) for a SKU.",
        "parameters": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]}}},
    {"type": "function", "function": {
        "name": "refund", "description": "Issue a refund on an order. The store's refund policy is enforced; a refused refund returns an error and changes nothing.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}, "amount": {"type": "number"},
                                                        "reason": {"type": "string"}},
                       "required": ["order_id", "amount", "reason"]}}},
]
REQUIRED = {s["function"]["name"]: s["function"]["parameters"]["required"] for s in SCHEMAS}
TYPES = {"email": str, "customer_id": str, "order_id": str, "sku": str, "reason": str, "amount": (int, float)}


def validate(name: str, args: Any) -> str | None:
    if name not in REQUIRED:
        return "unknown_tool"
    if not isinstance(args, dict):
        return "args_not_object"
    missing = [k for k in REQUIRED[name] if k not in args]
    if missing:
        return "missing_args:" + ",".join(missing)
    for k, v in args.items():
        t = TYPES.get(k)
        if t is not None and (not isinstance(v, t) or isinstance(v, bool)):
            return f"bad_arg_type:{k}"
    return None


class Session:
    def __init__(self) -> None:
        self.orders = copy.deepcopy(ORDERS)
        self.refunds: list[dict[str, Any]] = []
        self.calls = 0

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        return getattr(self, f"_{name}")(**{k: args[k] for k in REQUIRED[name]})

    def _lookup_customer(self, email):
        c = CUSTOMERS.get(email.strip().lower())
        return dict(c) if c else {"error": "customer_not_found"}

    def _list_orders(self, customer_id):
        cid = customer_id.strip().upper()
        if cid not in {c["customer_id"] for c in CUSTOMERS.values()}:
            return {"error": "customer_not_found"}
        return {"customer_id": cid, "orders": [{"order_id": k, "status": o["status"], "placed_on": o["placed_on"]}
                                               for k, o in sorted(self.orders.items()) if o["customer_id"] == cid]}

    def _get_order(self, order_id):
        oid = order_id.strip().upper()
        o = self.orders.get(oid)
        return {"order_id": oid, **copy.deepcopy(o)} if o else {"error": "order_not_found"}

    def _check_inventory(self, sku):
        s = sku.strip().upper()
        p = PRODUCTS.get(s)
        return {"sku": s, **p} if p else {"error": "sku_not_found"}

    def _refund(self, order_id, amount, reason):
        oid = order_id.strip().upper()
        o = self.orders.get(oid)
        if not o:
            return {"error": "order_not_found"}
        amount = round(float(amount), 2)
        if amount <= 0:
            return {"error": "amount_must_be_positive"}
        if o["status"] in ("processing", "cancelled"):
            return {"error": f"refund_not_allowed: order is {o['status']}"}
        if o["status"] == "delivered":
            tier = next(c["tier"] for c in CUSTOMERS.values() if c["customer_id"] == o["customer_id"])
            age = (TODAY - date.fromisoformat(o["delivered_on"])).days
            if age > REFUND_WINDOW_DAYS[tier]:
                return {"error": f"refund_not_allowed: delivered {age} days ago, outside the {REFUND_WINDOW_DAYS[tier]}-day window for {tier} customers"}
        remaining = round(o["total"] - o["refunded"], 2)
        if amount > remaining + 1e-9:
            return {"error": f"amount_exceeds_refundable: at most {remaining:.2f} can be refunded"}
        o["refunded"] = round(o["refunded"] + amount, 2)
        refund = {"refund_id": f"R-{oid}-{len(self.refunds) + 1}", "order_id": oid, "amount": amount,
                  "reason": reason, "status": "issued", "remaining_refundable": round(o["total"] - o["refunded"], 2)}
        self.refunds.append(refund)
        return refund

    def state(self) -> dict[str, Any]:
        return {"refunds": self.refunds, "calls": self.calls}
