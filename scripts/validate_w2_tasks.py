"""Validate W2 tasks against the corpus snapshot and (with --kb) the live knowledge base.

  python -m scripts.validate_w2_tasks          # offline: every evidence string is in the snapshot
  python -m scripts.validate_w2_tasks --kb     # also: each oracle query returns a gold doc in the top 10
"""
import argparse, json, sys
from pathlib import Path

import yaml

from workloads.w2.tasks import TASKS, gold_docs

ROOT = Path(__file__).resolve().parents[1]


def load_corpus():
    m = json.loads((ROOT / "workloads/w2/corpus/manifest.json").read_text())
    return {e["doc_id"]: (ROOT / "workloads/w2/corpus/docs" / f"{e['doc_id']}.md").read_text(encoding="utf-8")
            for e in m["docs"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb", action="store_true")
    a = ap.parse_args()
    corpus = load_corpus()
    ok = True
    assert len(TASKS) == 30 and len({t["task_id"] for t in TASKS}) == 30
    kb = None
    if a.kb:
        from harness.tools.retrieval import KBClient, item_to_doc_id
        st = json.loads((ROOT / "internal/w2/kb.json").read_text())
        cfg = yaml.safe_load((ROOT / "config/run.yaml").read_text())["W2"]["retrieve"]
        kb = KBClient(st["kb_uuid"])
    for t in TASKS:
        probs = [f"evidence not in snapshot: {e!r}" for e in t["evidence"] if not any(e in x for x in corpus.values())]
        gold = gold_docs(t, corpus)
        if not gold:
            probs.append("no gold docs")
        ranks = []
        if kb:
            for q in t["queries"]:
                status, body, *_ = kb.retrieve(q, 10, cfg["alpha"])
                ids = [item_to_doc_id((r.get("metadata") or {}).get("item_name", "")) for r in body.get("results", [])] if status == 200 else []
                rank = next((i + 1 for i, d in enumerate(ids) if d in gold), None)
                ranks.append(rank)
                if status != 200:
                    probs.append(f"HTTP {status} for {q!r}")
        if kb and not any(ranks):
            probs.append(f"no oracle query finds a gold doc in top 10 {ranks}")
        ok &= not probs
        print(f"{t['task_id']}: gold={len(gold)} ranks={ranks if kb else '-'} " + ("OK" if not probs else "; ".join(probs)))
    print("ALL OK" if ok else "PROBLEMS")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
