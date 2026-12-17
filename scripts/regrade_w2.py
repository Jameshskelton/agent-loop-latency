"""Regrade W2 Mode A runs from their recordings with the current grader.

Keeps the original verify.jsonl (graded at run time) and writes
verify_regraded.jsonl next to it. Searched doc_ids are taken from search
results with a regex, because results may be cut at tool_result_max_chars and
no longer parse as JSON.

  python3 -m scripts.regrade_w2 data/w2_smoke_r2
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from scripts.validate_w2_tasks import load_corpus
from workloads.w2.tasks import TASKS, grade

DOC_ID = re.compile(r'"doc_id":\s*"([^"]+)"')


def from_recording(path: str):
    searched, fetched, answer = [], [], ""
    for line in Path(path).read_text().splitlines():
        rec = json.loads(line)
        if rec["kind"] == "turn":
            for tr in rec["tool_results"]:
                if tr["name"] == "search":
                    searched += DOC_ID.findall(tr.get("content") or "")
                elif tr["name"] == "fetch" and isinstance(tr.get("args"), dict):
                    fetched.append(tr["args"].get("doc_id", ""))
        elif rec["kind"] == "final":
            answer = rec.get("content") or ""
    return searched, fetched, answer


def main(d: str) -> None:
    d = Path(d)
    tasks = {t["task_id"]: t for t in TASKS}
    corpus = load_corpus()
    old = {json.loads(l)["run_id"]: json.loads(l) for l in (d / "verify.jsonl").read_text().splitlines() if l.strip()}
    out = []
    for line in (d / "tasks.jsonl").read_text().splitlines():
        t = json.loads(line)
        if t.get("mode") != "A":
            continue
        g = grade(tasks[t["task_id"]], *from_recording(t["recording"]), corpus)
        was = old.get(t["run_id"], {}).get("passed")
        if was != g["passed"]:
            print(f"{t['task_id']} {t['cell']['model']}: {was} -> {g['passed']} missing={g['answer_missing']}")
        out.append({"run_id": t["run_id"], "task_id": t["task_id"], "cell": t["cell"],
                    "batch_id": t["batch_id"], "regraded": True, **g})
    (d / "verify_regraded.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))
    print(f"wrote {d / 'verify_regraded.jsonl'} ({len(out)} runs)")


if __name__ == "__main__":
    main(sys.argv[1])
