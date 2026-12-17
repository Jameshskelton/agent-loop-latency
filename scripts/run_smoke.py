"""Phase 0 smoke test: 10 tool-calling tasks per model (design section 5).

Pass rule (fixed before running): a model passes if
  - every task finishes with a final answer (no provider error, no max_turns), and
  - at least 95% of emitted tool calls are valid (parseable JSON, known tool, required args).
Answer correctness (expected tools called, expected facts in the answer) is reported but is
not part of the pass rule: latency, not task success, is the primary outcome.

Usage: python -m scripts.run_smoke M1 M2   (from the repo root, MODEL_ACCESS_KEY set)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from harness.loop import Cell, run_task
from harness.providers import InferenceClient
from harness.tools.mock_apis import MockTools

ROOT = Path(__file__).resolve().parents[1]
MODELS = {"M1": ("openai-gpt-oss-120b", "medium"), "M2": ("qwen3.8-max", "none"),
          "C_glm52": ("glm-5.2", "none"), "C_kimi": ("kimi-k2.6", "none")}  # C_ = former/rejected M2 candidates
SYSTEM = ("You are a customer-support agent for an online store. Use the tools to look up facts; "
          "never guess order, customer or stock details. When you have the answer, reply to the "
          "customer in one or two sentences.")


def check(task, res) -> dict:
    called = [c["name"] for c in res.tool_calls if c["valid"]]
    tools_ok = all(t in called for t in task["expect_tools"])
    ans = res.final_answer.lower()
    facts_ok = all(re.search(p.lower(), ans) for p in task["expect_in_answer"])
    return {"expected_tools_called": tools_ok, "expected_facts_in_answer": facts_ok}


def main(slots: list[str]) -> None:
    tasks = [json.loads(l) for l in (ROOT / "workloads/smoke/tasks.jsonl").read_text().splitlines() if l.strip()]
    out = ROOT / "data/phase0_smoke"
    summary = {}
    for slot in slots:
        model_id, effort = MODELS[slot]
        cell = Cell(slot, model_id, effort, "cache_on", "local")
        client = InferenceClient()
        rows = []
        for i, task in enumerate(tasks):
            res = run_task(task, cell, MockTools(seed=i), client, out, SYSTEM,
                           max_completion_tokens=1024, max_turns=12)
            c = check(task, res)
            rows.append({"task_id": task["task_id"], "turns": res.turns, "stop": res.stop_reason,
                         "valid": res.valid_tool_calls, "invalid": res.invalid_tool_calls,
                         "total_ms": round(res.task_total_ms), **c, "errors": res.errors,
                         "answer": res.final_answer[:160]})
            print(f"{slot} {task['task_id']}: {res.stop_reason:13} turns={res.turns:2} "
                  f"valid={res.valid_tool_calls} invalid={res.invalid_tool_calls} "
                  f"tools_ok={c['expected_tools_called']!s:5} facts_ok={c['expected_facts_in_answer']!s:5} "
                  f"{res.task_total_ms/1000:5.1f}s", flush=True)
        client.close()
        calls = sum(r["valid"] + r["invalid"] for r in rows)
        valid = sum(r["valid"] for r in rows)
        finished = sum(r["stop"] == "final_answer" for r in rows)
        rate = valid / calls if calls else 0.0
        summary[slot] = {"model_id": model_id, "reasoning_effort": effort, "tasks_finished": f"{finished}/10",
                         "tool_calls": calls, "valid_rate": round(rate, 3),
                         "expected_tools_called": sum(r["expected_tools_called"] for r in rows),
                         "expected_facts_in_answer": sum(r["expected_facts_in_answer"] for r in rows),
                         "PASS": finished == len(tasks) and rate >= 0.95, "tasks": rows}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    for slot, s in summary.items():
        print(f"\n{slot} {s['model_id']}: PASS={s['PASS']} finished={s['tasks_finished']} "
              f"valid_rate={s['valid_rate']} ({s['tool_calls']} calls) "
              f"expected_tools={s['expected_tools_called']}/10 facts={s['expected_facts_in_answer']}/10")


if __name__ == "__main__":
    main(sys.argv[1:] or ["M1", "M2"])
