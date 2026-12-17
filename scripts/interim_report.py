"""Interim look at main-run data (not the Phase 5 analysis). Applies the notes/hypotheses.md measures to
whatever slots are in data/main, and prints n for every figure. Runs with any turn error are excluded and counted.

  python -m scripts.interim_report S1          # slot prefixes to include (default: all)
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "data/main"


def jl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def main() -> None:
    prefixes = sys.argv[1:] or [""]
    dirs = [d for d in sorted(MAIN.iterdir()) if d.is_dir() and any(d.name.startswith(p) for p in prefixes)]
    tasks, turns, batches = [], [], []
    for d in dirs:
        kind = d.name.split("_")[-1]                       # rep1, rep2, remote, rep1A ...
        w = d.name.split("_")[1].upper()
        for r in jl(d / "tasks.jsonl"):
            tasks.append({**r, "_w": w, "_kind": kind})
        for t in jl(d / "turns.jsonl"):
            turns.append({**t, "_w": w, "_kind": kind})
        batches += [{**b, "_w": w, "_kind": kind} for b in jl(d / "batches.jsonl")]
    by_run = defaultdict(list)
    for t in turns:
        by_run[t["run_id"]].append(t)
    bad = {rid for rid, ts in by_run.items() if any(t.get("error") for t in ts)}

    # network_est per batch and model = median of start/end connect medians
    net = {}
    for b in batches:
        for e in (b.get("baseline_start") or []) + (b.get("baseline_end") or []):
            if e["target"] == "inference" and e.get("connect_ms_median") is not None:
                net.setdefault((b["batch_id"], e["model_id"]), []).append(e["connect_ms_median"])
    net = {k: st.median(v) for k, v in net.items()}

    def n_est(t):
        return net.get((t["batch_id"], t["cell"]["model_id"]), 0.0)

    def run_totals(r):
        s = defaultdict(float)
        ts = by_run[r["run_id"]]
        for t in ts:
            for k, v in t["span_totals_ms"].items():
                s[k] += v
        s["_net"] = sum(n_est(t) for t in ts)
        s["_turns"] = len(ts)
        return s

    def A(w, model, cache, kinds):
        return [r for r in tasks if r["mode"] == "A" and r["_w"] == w and r["cell"]["model"] == model
                and r["cell"]["cache"] == cache and r["_kind"] in kinds]

    print(f"slots: {sorted({d.name.split('_')[0] for d in dirs})}; runs with turn errors excluded: {len(bad)}\n")

    # RQ1: share of task time, Mode A colocated cache_on, pooled rep1+rep2. Shares = sum of component / sum of task_total.
    print("RQ1  share of total task time (Mode A, colocated, cache_on; sum over runs)")
    comps = ["network_est", "server_ttft_est", "reasoning", "decode", "stream_tail", "tool_exec", "other"]
    print(f"  {'':8}{'n':>3} " + " ".join(f"{c[:11]:>11}" for c in comps) + f" {'median s':>9}")
    for w in ("W3", "W2", "W1"):
        for m in ("M1", "M2"):
            rs = [r for r in A(w, m, "cache_on", {"rep1", "rep2"}) if r["run_id"] not in bad]
            if not rs:
                continue
            tot = sum(r["task_total_ms"] for r in rs)
            agg = defaultdict(float)
            for r in rs:
                s = run_totals(r)
                agg["network_est"] += s["_net"]
                agg["server_ttft_est"] += s["ttft"] - s["_net"]
                for k in ("reasoning", "decode", "stream_tail", "tool_exec"):
                    agg[k] += s.get(k, 0)
            agg["other"] = tot - sum(agg.values())
            print(f"  {w} {m}  {len(rs):>3} " + " ".join(f"{agg[c] / tot:>11.1%}" for c in comps)
                  + f" {st.median(r['task_total_ms'] for r in rs) / 1000:>9.1f}")

    print("\nH1  W1 cache_off replays: turns where server_ttft_est > generation_ms (rule needs n>=10 per index)")
    for m in ("M1", "M2"):
        by = defaultdict(list)
        for t in turns:
            if t["_w"] == "W1" and t["mode"] == "B" and t["cell"]["model"] == m and t["cell"]["cache"] == "cache_off" \
                    and not t.get("error"):
                s = t["span_totals_ms"]
                by[t["turn"]].append((s["ttft"] - n_est(t)) - (s.get("reasoning", 0) + s.get("decode", 0)))
        print(f"  {m}: " + "  ".join(f"t{k}: median {st.median(v):+.0f} ms (n={len(v)})" for k, v in sorted(by.items())))

    print("\nH2  W1 replays, matched sampled turns (turn>1): ttft cache_on vs cache_off (no fit; indicative only)")
    for m in ("M1", "M2"):
        on = {(t["task_id"], t["turn"]): t for t in turns if t["_w"] == "W1" and t["mode"] == "B"
              and t["cell"]["model"] == m and t["cell"]["cache"] == "cache_on" and not t.get("error")}
        off = [t for t in turns if t["_w"] == "W1" and t["mode"] == "B" and t["cell"]["model"] == m
               and t["cell"]["cache"] == "cache_off" and not t.get("error") and t["turn"] > 1]
        pr = [(on[(t["task_id"], t["turn"])], t) for t in off if (t["task_id"], t["turn"]) in on]
        if pr:
            a = sum(x["span_totals_ms"]["ttft"] - n_est(x) for x, _ in pr)
            b = sum(y["span_totals_ms"]["ttft"] - n_est(y) for _, y in pr)
            print(f"  {m}: n={len(pr)} turns from {len({x['task_id'] for x, _ in pr})} tasks; "
                  f"sum server_ttft_est cut {1 - a / b:.1%}")

    print("\nH3  W1 (tool_exec + turns x network_est) / task_total, Mode A colocated cache_on (threshold 10%)")
    for m in ("M1", "M2"):
        rs = [r for r in A("W1", m, "cache_on", {"rep1", "rep2"}) if r["run_id"] not in bad]
        sh = [(run_totals(r).get("tool_exec", 0) + run_totals(r)["_net"]) / r["task_total_ms"] for r in rs]
        if sh:
            print(f"  {m}: median {st.median(sh):.1%} (range {min(sh):.1%}-{max(sh):.1%}, n={len(sh)})")

    print("\nH4  0.5 x generation_ms / task_total, Mode A colocated cache_on (threshold 25%, needs 2 of 3 workloads)")
    for m in ("M1", "M2"):
        parts = []
        for w in ("W3", "W2", "W1"):
            rs = [r for r in A(w, m, "cache_on", {"rep1", "rep2"}) if r["run_id"] not in bad]
            c = [0.5 * (run_totals(r).get("reasoning", 0) + run_totals(r).get("decode", 0)) / r["task_total_ms"] for r in rs]
            if c:
                parts.append(f"{w} {st.median(c):.1%} (n={len(c)})")
        print(f"  {m}: " + ", ".join(parts))

    print("\nH5  (median task_total remote - colocated) / median turns colocated, same tasks (rep1 block vs remote block)")
    for m in ("M1", "M2"):
        parts = []
        for w in ("W3", "W2", "W1"):
            rem = [r for r in A(w, m, "cache_on", {"remote"}) if r["run_id"] not in bad]
            ids = {r["task_id"] for r in rem}
            col = [r for r in A(w, m, "cache_on", {"rep1"}) if r["run_id"] not in bad and r["task_id"] in ids]
            ids &= {r["task_id"] for r in col}
            rem = [r for r in rem if r["task_id"] in ids]
            if rem and col:
                d = st.median(r["task_total_ms"] for r in rem) - st.median(r["task_total_ms"] for r in col)
                tn = st.median(r["turns"] for r in col)
                parts.append(f"{w} {d / tn:+.0f} ms/turn (n={len(ids)} tasks)")
        print(f"  {m}: " + ", ".join(parts))


if __name__ == "__main__":
    main()
