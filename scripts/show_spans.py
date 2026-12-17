"""Print a readable span summary for a data directory (Checkpoint 1 review).

  python3 -m scripts.show_spans data/checkpoint1
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ORDER = ["connect", "orchestration_pre", "ttft", "reasoning", "decode", "stream_tail", "tool_parse", "tool_exec", "orchestration_post"]


def load(p: Path):
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def main(d: str) -> None:
    d = Path(d)
    spans, turns, tasks, verify = (load(d / f) for f in ("spans.jsonl", "turns.jsonl", "tasks.jsonl", "verify.jsonl"))
    by_run = defaultdict(list)
    for s in spans:
        by_run[s["run_id"]].append(s)
    vmap = {v["run_id"]: v for v in verify}
    for t in tasks:
        rid, mode, cell = t["run_id"], t["mode"], t["cell"]
        print(f"\n=== Mode {mode} | {t['task_id']} | {cell['model']} {cell['model_id']} | {cell['cache']} | run {rid[:8]}")
        if mode == "A":
            v = vmap.get(rid, {})
            print(f"stop={t['stop_reason']} turns={t['turns']} task_total={t['task_total_ms'] / 1000:.2f}s "
                  f"tokens={t['tokens']} hidden_test_pass={v.get('passed')} errors={t['errors']}")
        else:
            print(f"turns={t['turns']}/{t['turns_in_recording']} max_gap={t['max_gap_s']}s "
                  f"matches_recording={t['matches_recording']} errors={t['errors']}")
        per_turn = defaultdict(lambda: defaultdict(float))
        attrs = defaultdict(dict)
        for s in by_run[rid]:
            per_turn[s["turn"]][s["span"]] += s["duration_ms"]
            if s["span"] == "ttft":
                attrs[s["turn"]].update(prompt=s["attrs"].get("prompt_tokens"), cached=s["attrs"].get("cached_tokens"))
            if s["span"] == "tool_exec":
                a = attrs[s["turn"]]
                a["guest"] = a.get("guest", 0) + (s["attrs"].get("guest_duration_ms") or 0)
                a["tools"] = a.get("tools", []) + [s["attrs"].get("tool_name")]
        cols = [c for c in ORDER if any(c in per_turn[k] for k in per_turn)]
        print("turn " + " ".join(f"{c[:11]:>11}" for c in cols) + "   prompt  cached  tools")
        totals = defaultdict(float)
        for k in sorted(per_turn):
            for c in cols:
                totals[c] += per_turn[k].get(c, 0)
            a = attrs[k]
            print(f"{k:>4} " + " ".join(f"{per_turn[k].get(c, 0):11.1f}" for c in cols)
                  + f"  {a.get('prompt') or 0:7} {a.get('cached') or 0:7}  {','.join(a.get('tools', []))}")
        grand = sum(totals.values())
        print(" sum " + " ".join(f"{totals[c]:11.1f}" for c in cols))
        print("   % " + " ".join(f"{100 * totals[c] / grand:10.1f}%" for c in cols))
    for b in load(d / "batches.jsonl"):
        print(f"\n=== batch {b['batch_id'][:8]} placement={b['placement']} host={b['host']} harness={b['harness_fingerprint']}")
        for when in ("baseline_start", "baseline_end"):
            for x in b.get(when, []):
                print(f"  {when:15} {x['target']:13} {x.get('model_id') or '':22} connect={x['connect_ms_median']}ms "
                      f"rtt={x['baseline_rtt_ms']}ms" + (f" guest={x.get('noop_guest_ms_median')}ms" if 'noop_guest_ms_median' in x else "")
                      + f" errors={x['errors']}")
        for x in b.get("baseline_drift", []):
            print(f"  drift {x['target']:13} {x.get('model_id') or '':22} {x['drift']} flagged={x['flagged']}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/checkpoint1")
