"""Per-model W2 summary: pass rate, turns, and tool calls per turn.

Owner decision 2026-12-10: models may issue parallel tool calls, so turns alone
understate how much retrieval a task needed. Report calls per turn alongside.

  python3 -m scripts.summarize_w2 data/w2_smoke_r2
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path


def load(p: Path):
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def main(d: str, lo: int = 4, hi: int = 12) -> None:
    d = Path(d)
    tasks = [t for t in load(d / "tasks.jsonl") if t.get("mode") == "A"]
    vfile = d / "verify_regraded.jsonl" if (d / "verify_regraded.jsonl").exists() else d / "verify.jsonl"
    verify = {v["run_id"]: v for v in load(vfile)}
    print(f"grades: {vfile.name}")
    calls_by_run = defaultdict(list)  # run_id -> [n tool calls in each turn]
    for t in load(d / "turns.jsonl"):
        if t.get("mode") == "A":
            calls_by_run[t["run_id"]].append(len(t.get("tool_names") or []))

    by_model = defaultdict(list)
    for t in tasks:
        by_model[(t["cell"]["model"], t["cell"]["cache"])].append(t)

    hdr = ("model", "cache", "n", "pass", "turns_med", f"in_{lo}_{hi}", "calls/task", "calls/tool_turn", "max_in_turn", "parallel_turns")
    print("  ".join(f"{h:>15}" for h in hdr))
    for (model, cache), ts in sorted(by_model.items()):
        turns = [t["turns"] for t in ts]
        per_turn = [c for t in ts for c in calls_by_run[t["run_id"]]]
        tool_turns = [c for c in per_turn if c > 0]
        calls = [sum(calls_by_run[t["run_id"]]) for t in ts]
        passed = sum(1 for t in ts if verify.get(t["run_id"], {}).get("passed"))
        row = (model, cache, len(ts), f"{passed}/{len(ts)}", st.median(turns),
               sum(lo <= x <= hi for x in turns),
               f"{st.mean(calls):.2f}",
               f"{st.mean(tool_turns):.2f}" if tool_turns else "-",
               max(tool_turns, default=0),
               f"{sum(c > 1 for c in tool_turns)}/{len(tool_turns)}")
        print("  ".join(f"{str(v):>15}" for v in row))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/w2_smoke_r2")
