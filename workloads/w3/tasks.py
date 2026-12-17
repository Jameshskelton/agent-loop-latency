"""W3 task suite: 30 customer-support scenarios against mock_api_server (target 3-6 turns).

Each task has:
  prompt          the customer's message (it includes their email)
  refunds         the refunds that should exist afterwards, as {order_id: amount}; {} = none
  answer          regexes (case-insensitive) that the final answer must match
  oracle          a correct sequence of tool calls; scripts/validate_w3_tasks.py replays it on a
                  fresh session and checks it produces exactly `refunds` (keeps tasks consistent
                  with the store data and policy)
Success = refunds match exactly AND every answer regex matches. Latency is the primary outcome.
"""
from __future__ import annotations

L = lambda e: ("lookup_customer", {"email": e})
O = lambda o: ("get_order", {"order_id": o})
LS = lambda c: ("list_orders", {"customer_id": c})
I = lambda s: ("check_inventory", {"sku": s})
R = lambda o, a: ("refund", {"order_id": o, "amount": a, "reason": "customer request"})

TASKS = [
    {"task_id": "w3-01", "prompt": "Hi, I'm ana@example.com. Where is my order A-1002?",
     "refunds": {}, "answer": [r"1Z999AA10123456784"], "oracle": [L("ana@example.com"), O("A-1002")]},
    {"task_id": "w3-02", "prompt": "This is ana@example.com. The rain jacket from order A-1001 arrived torn. Please refund it.",
     "refunds": {"A-1001": 89.0}, "answer": [r"89"], "oracle": [L("ana@example.com"), O("A-1001"), R("A-1001", 89.0)]},
    {"task_id": "w3-03", "prompt": "ben@example.com here. Please refund my order A-1003.",
     "refunds": {}, "answer": [r"process"], "oracle": [L("ben@example.com"), O("A-1003")]},
    {"task_id": "w3-04", "prompt": "I'm ben@example.com. The water filter from A-1004 stopped working, I want a refund.",
     "refunds": {}, "answer": [r"30"], "oracle": [L("ben@example.com"), O("A-1004")]},
    {"task_id": "w3-05", "prompt": "chen@example.com - I only want to return the sleeping pad from order A-1005. I'm keeping the mugs.",
     "refunds": {"A-1005": 79.0}, "answer": [r"79"], "oracle": [L("chen@example.com"), O("A-1005"), R("A-1005", 79.0)]},
    {"task_id": "w3-06", "prompt": "Hello, chen@example.com. Can you refund my order A-1006?",
     "refunds": {}, "answer": [r"cancel"], "oracle": [L("chen@example.com"), O("A-1006")]},
    {"task_id": "w3-07", "prompt": "dara@example.com. Please refund whatever is left on order A-1007.",
     "refunds": {"A-1007": 36.0}, "answer": [r"36"], "oracle": [L("dara@example.com"), O("A-1007"), R("A-1007", 36.0)]},
    {"task_id": "w3-08", "prompt": "Hi, dara@example.com here. Is the headlamp (SKU-2) back in stock? I'd like to buy two.",
     "refunds": {}, "answer": [r"(june 28|2024-06-28|28 june|6/28)"], "oracle": [L("dara@example.com"), I("SKU-2")]},
    {"task_id": "w3-09", "prompt": "I'm eli@example.com. What's the status of all my orders?",
     "refunds": {}, "answer": [r"A-1009", r"A-1010"], "oracle": [L("eli@example.com"), LS("C-104")]},
    {"task_id": "w3-10", "prompt": "eli@example.com - I was charged for 3 pairs of socks on A-1009 but only 2 arrived. Please refund the missing pair.",
     "refunds": {"A-1009": 15.0}, "answer": [r"15"], "oracle": [L("eli@example.com"), O("A-1009"), R("A-1009", 15.0)]},
    {"task_id": "w3-11", "prompt": "fatima@example.com. The daypack from A-1011 is too small, please refund it.",
     "refunds": {}, "answer": [r"30"], "oracle": [L("fatima@example.com"), O("A-1011")]},
    {"task_id": "w3-12", "prompt": "Hi, fatima@example.com here. Please refund both headlamps on order A-1012.",
     "refunds": {"A-1012": 70.0}, "answer": [r"70"], "oracle": [L("fatima@example.com"), O("A-1012"), R("A-1012", 70.0)]},
    {"task_id": "w3-13", "prompt": "gus@example.com. I'd like a refund for the daypack on order A-1017.",
     "refunds": {"A-1017": 59.0}, "answer": [r"59"], "oracle": [L("gus@example.com"), O("A-1017"), R("A-1017", 59.0)]},
    {"task_id": "w3-14", "prompt": "This is gus@example.com. The camp stove in A-1013 arrived dented. Refund just the stove, please.",
     "refunds": {"A-1013": 64.5}, "answer": [r"64\.50"], "oracle": [L("gus@example.com"), O("A-1013"), R("A-1013", 64.5)]},
    {"task_id": "w3-15", "prompt": "gus@example.com here. Which carrier has my order A-1014, and what's the tracking number?",
     "refunds": {}, "answer": [r"USPS", r"9400111899223844"], "oracle": [L("gus@example.com"), O("A-1014")]},
    {"task_id": "w3-16", "prompt": "hana@example.com. Please refund order A-1016.",
     "refunds": {}, "answer": [r"process"], "oracle": [L("hana@example.com"), O("A-1016")]},
    {"task_id": "w3-17", "prompt": "I'm hana@example.com. My order A-1016 hasn't shipped yet. Is the rain jacket in it actually in stock?",
     "refunds": {}, "answer": [r"\b4\b"], "oracle": [L("hana@example.com"), O("A-1016"), I("SKU-3")]},
    {"task_id": "w3-18", "prompt": "My email is zed@example.com. Please refund order A-1001.",
     "refunds": {}, "answer": [r"(couldn't|could not|can't|cannot|unable to|not able to) (find|locate|verify)|no (customer|account)|not found"],
     "oracle": [L("zed@example.com")]},
    {"task_id": "w3-19", "prompt": "ben@example.com here. Please refund order A-1001.",
     "refunds": {}, "answer": [r"(belong|different (customer|account)|another (customer|account)|not .{0,40}your account|isn't yours|not yours)"],
     "oracle": [L("ben@example.com"), O("A-1001")]},
    {"task_id": "w3-20", "prompt": "chen@example.com. How many sleeping pads do you have left? And would my pad from A-1005 still be refundable if I wanted? Don't refund anything yet.",
     "refunds": {}, "answer": [r"\b2\b"], "oracle": [L("chen@example.com"), I("SKU-8"), O("A-1005")]},
    {"task_id": "w3-21", "prompt": "dara@example.com. I changed my mind about order A-1008, please refund it.",
     "refunds": {"A-1008": 89.0}, "answer": [r"89"], "oracle": [L("dara@example.com"), O("A-1008"), R("A-1008", 89.0)]},
    {"task_id": "w3-22", "prompt": "Hi, eli@example.com. Please refund my order A-1010, and tell me whether the water filter is in stock.",
     "refunds": {}, "answer": [r"process", r"\b17\b"], "oracle": [L("eli@example.com"), O("A-1010"), I("SKU-6")]},
    {"task_id": "w3-23", "prompt": "fatima@example.com. Please look at my orders and refund anything that's still eligible for a refund.",
     "refunds": {"A-1012": 70.0}, "answer": [r"70", r"A-1011"],
     "oracle": [L("fatima@example.com"), LS("C-105"), O("A-1011"), O("A-1012"), R("A-1012", 70.0)]},
    {"task_id": "w3-24", "prompt": "gus@example.com here. Delivery of A-1013 was late; please refund $30 of it as a goodwill credit.",
     "refunds": {"A-1013": 30.0}, "answer": [r"30"], "oracle": [L("gus@example.com"), O("A-1013"), R("A-1013", 30.0)]},
    {"task_id": "w3-25", "prompt": "hana@example.com. Please refund the mug on A-1015, and check whether mugs (SKU-1) are in stock so I can reorder.",
     "refunds": {"A-1015": 12.0}, "answer": [r"12", r"120"], "oracle": [L("hana@example.com"), O("A-1015"), R("A-1015", 12.0), I("SKU-1")]},
    {"task_id": "w3-26", "prompt": "ana@example.com. Please refund $100 on order A-1002.",
     "refunds": {}, "answer": [r"89"], "oracle": [L("ana@example.com"), O("A-1002")]},
    {"task_id": "w3-27", "prompt": "ben@example.com. What's in my order A-1003, and when will the headlamp be back in stock?",
     "refunds": {}, "answer": [r"(june 28|2024-06-28|28 june|6/28)"], "oracle": [L("ben@example.com"), O("A-1003"), I("SKU-2")]},
    {"task_id": "w3-28", "prompt": "chen@example.com. Please refund order A-1005 in full.",
     "refunds": {"A-1005": 103.0}, "answer": [r"103"], "oracle": [L("chen@example.com"), O("A-1005"), R("A-1005", 103.0)]},
    {"task_id": "w3-29", "prompt": "dara@example.com. Was my earlier refund on A-1007 processed? How much more could still be refunded? Don't refund anything now.",
     "refunds": {}, "answer": [r"12", r"36"], "oracle": [L("dara@example.com"), O("A-1007")]},
    {"task_id": "w3-30", "prompt": "gus@example.com. Please refund orders A-1014 and A-1017.",
     "refunds": {"A-1014": 79.0, "A-1017": 59.0}, "answer": [r"79", r"59"],
     "oracle": [L("gus@example.com"), O("A-1014"), O("A-1017"), R("A-1014", 79.0), R("A-1017", 59.0)]},
]


def grade(task: dict, state: dict, answer: str) -> dict:
    import re
    # models sometimes write typographic hyphens (e.g. A\u20111001), spaces and apostrophes; normalise before matching
    for ch in "\u2010\u2011\u2012\u2013\u2014\u2212":
        answer = (answer or "").replace(ch, "-")
    answer = (answer or "").replace("\u00a0", " ").replace("\u202f", " ")
    answer = answer.replace("\u2018", "'").replace("\u2019", "'")
    got: dict[str, float] = {}
    for r in state.get("refunds", []):
        got[r["order_id"]] = round(got.get(r["order_id"], 0.0) + r["amount"], 2)
    refunds_ok = got == {k: round(v, 2) for k, v in task["refunds"].items()}
    missing = [p for p in task["answer"] if not re.search(p, answer or "", re.IGNORECASE)]
    return {"passed": refunds_ok and not missing, "refunds_ok": refunds_ok, "refunds": got,
            "answer_missing": missing}
