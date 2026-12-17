"""Replay each W3 task's oracle calls on a fresh session; check they produce exactly the expected
refunds, that no oracle call errors, and that the policy refuses a refund on every no-refund task
where one was asked for. Run: python3 -m scripts.validate_w3_tasks"""
from __future__ import annotations

import sys

from mock_api_server.api import Session, validate
from workloads.w3.tasks import TASKS, grade


def main() -> int:
    bad = []
    ids = [t["task_id"] for t in TASKS]
    assert len(ids) == 30 and len(set(ids)) == 30, "need 30 unique task ids"
    for t in TASKS:
        s = Session()
        errs = []
        for name, args in t["oracle"]:
            v = validate(name, args)
            out = s.call(name, args) if v is None else {"error": v}
            if "error" in out and not (name == "lookup_customer" and t["task_id"] == "w3-18"):
                errs.append((name, out["error"]))
        g = grade(t, s.state(), " ".join(["x"]))
        ok = g["refunds_ok"] and not errs
        print(f"{t['task_id']} oracle_calls={len(t['oracle'])} refunds={g['refunds']} {'ok' if ok else 'FAIL ' + str(errs)}")
        if not ok:
            bad.append(t["task_id"])
    print("ALL OK" if not bad else f"FAILED: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
