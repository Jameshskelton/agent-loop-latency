"""Phase 2 pilot report for Checkpoint 2 (design section 13, Phase 2).

Reads data/pilot_w3, data/pilot_w2 and data/pilot_w1 and prints:
  per-cell variance, tokens and cost per task, divergence and error rates, W1 turn coverage,
  the sampled-turn fit check, hypothesis indicators (H1-H4) and the projected main-run budget.

Every figure is computed from the pilot records. Lines marked [extrapolated] project pilot
averages onto the main-run design; they are not measurements.

  python -m scripts.pilot_report > data/pilot_report.txt
"""
from __future__ import annotations

import json
import math
import statistics as st
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DIRS = {"W3": "data/pilot_w3", "W2": "data/pilot_w2", "W1": "data/pilot_w1"}
MODELS = yaml.safe_load((ROOT / "config/models.yaml").read_text())["models"]
PRICE = {m["id"]: m["pricing_usd_per_1m"] for m in MODELS.values()}

# Main run (design section 7, lean design): 30 tasks per workload.
MAIN_TASKS = 30
MAIN_A = {("M1", "cache_on", "colocated"): 2, ("M1", "cache_off", "colocated"): 2,
          ("M2", "cache_on", "colocated"): 2, ("M1", "cache_on", "remote"): 1, ("M2", "cache_on", "remote"): 1}
REPLAY_CELLS = [("M1", "cache_on"), ("M1", "cache_off"), ("M2", "cache_on"), ("M2", "cache_off")]


def jl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def q(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def usd(t: dict) -> float:
    p = PRICE[t["cell"]["model_id"]]
    prompt, cached, out = t.get("prompt_tokens") or 0, t.get("cached_tokens") or 0, t.get("completion_tokens") or 0
    ci = p["cached_input"] if p["cached_input"] is not None else p["input"]
    return ((prompt - cached) * p["input"] + cached * ci + out * p["output"]) / 1e6


def cellkey(c: dict) -> str:
    return f'{c["model"]}:{c["cache"]}'


def main() -> None:
    out = []
    P = out.append
    tasks, turns, verify, batches = {}, {}, {}, {}
    for w, d in DIRS.items():
        d = ROOT / d
        tasks[w], turns[w], verify[w], batches[w] = (jl(d / f) for f in
                                                     ("tasks.jsonl", "turns.jsonl", "verify.jsonl", "batches.jsonl"))
    passed = {v["run_id"]: v["passed"] for w in verify for v in verify[w]}

    # Network estimate per model from the batch baselines (connect = TCP+TLS; min_request = 1-token completion).
    base = {}
    for w in batches:
        for b in batches[w]:
            for e in b["baseline_start"] + b["baseline_end"]:
                if e["target"] == "inference":
                    base.setdefault((w, e["model_id"]), []).append(e)

    # ---------- 1. Mode A per cell ----------
    P("## 1. Mode A per cell (colocated, R=1)\n")
    P(f'{"wl":3} {"cell":13} {"n":>3} {"pass":>5} {"turns_med":>9} {"t_med_s":>8} {"t_p95_s":>8} {"cv":>5} '
      f'{"ttft_med":>8} {"ttft_p95":>8} {"inval/turn":>10} {"max_turns":>9} {"$/task":>7} {"Mtok_in/task":>12}')
    cost_a = {}
    for w in DIRS:
        rows = [t for t in tasks[w] if t["mode"] == "A"]
        tr = [t for t in turns[w] if t["mode"] == "A"]
        for ck in sorted({cellkey(r["cell"]) for r in rows}):
            r = [x for x in rows if cellkey(x["cell"]) == ck]
            t = [x for x in tr if cellkey(x["cell"]) == ck]
            secs = [x["task_total_ms"] / 1000 for x in r]
            ttft = [x["span_totals_ms"]["ttft"] for x in t if "ttft" in x.get("span_totals_ms", {})]
            nturn = sum(x["turns"] for x in r)
            inval = sum(x["invalid_tool_calls"] for x in r)
            c = sum(usd(x) for x in t) / len(r)
            cost_a[(w, ck)] = c
            mtok = sum(x.get("prompt_tokens") or 0 for x in t) / len(r) / 1e6
            P(f'{w:3} {ck:13} {len(r):>3} {sum(passed.get(x["run_id"], False) for x in r):>2}/{len(r):<2} '
              f'{st.median(x["turns"] for x in r):>9.1f} {st.median(secs):>8.1f} {q(secs, .95):>8.1f} '
              f'{st.stdev(secs) / st.mean(secs):>5.2f} {st.median(ttft):>8.0f} {q(ttft, .95):>8.0f} '
              f'{inval / nturn:>10.3f} {sum(x["stop_reason"] == "max_turns" for x in r):>9} {c:>7.4f} {mtok:>12.3f}')
    P("\ncv = stdev/mean of task time across tasks (between-task spread, not run-to-run noise: R=1).")

    # ---------- 2. Errors ----------
    P("\n## 2. Errors\n")
    for w in DIRS:
        for m in ("A", "B"):
            tr = [t for t in turns[w] if t["mode"] == m]
            api = [t for t in tr if t.get("error")]
            reasons = defaultdict(int)
            for t in api:
                reasons[str(t.get("error_reason"))[:60]] += 1
            P(f"{w} mode {m}: {len(tr)} turns, {len(api)} turn-level API/harness errors {dict(reasons) or ''}")
    for w in DIRS:
        kinds = defaultdict(int)
        for t in tasks[w]:
            for e in t.get("errors") or []:
                s = e if isinstance(e, str) else json.dumps(e)
                parts = s.split(":")
                kinds[":".join(parts[1:]) if s.startswith("turn") else s] += 1
        if kinds:
            top = sorted(kinds.items(), key=lambda kv: -kv[1])[:6]
            P(f"{w} task-level logged errors (model tool-call errors + stop reasons), top: {top}")

    # ---------- 3. Divergence (Mode B) ----------
    P("\n## 3. Mode B replays: divergence and gaps\n")
    P("matches_recording = the replayed turn's response made the same tool calls as the recording. Divergence does")
    P("not affect the replay (the recorded history is sent regardless) but it means the replay's generation_ms")
    P("measures a different output from the one recorded.\n")
    for w in DIRS:
        rows = [t for t in tasks[w] if t["mode"] == "B"]
        for ck in sorted({cellkey(r["cell"]) for r in rows}):
            r = [x for x in rows if cellkey(x["cell"]) == ck]
            nt = sum(x["turns"] for x in r)
            m = sum(x.get("matches_recording") or 0 for x in r)
            gaps = [x["max_gap_s"] for x in r if x.get("max_gap_s") is not None]
            P(f'{w} {ck:13} replays={len(r):>2} turns={nt:>4} match={m / nt:>5.1%} errors={sum(len(x.get("errors") or []) for x in r)} '
              f'max_gap={max(gaps) if gaps else float("nan"):.2f}s gap_flagged={sum(bool(x.get("gap_flagged")) for x in r)}')

    # ---------- 4. W1 coverage ----------
    P("\n## 4. W1 turn coverage (Mode A)\n")
    rows = [t for t in tasks["W1"] if t["mode"] == "A"]
    for ck in sorted({cellkey(r["cell"]) for r in rows}):
        r = [x for x in rows if cellkey(x["cell"]) == ck]
        P(f'{ck:13} n={len(r)}  reach t10: {sum(x["turns"] >= 10 for x in r)}  reach t30: {sum(x["turns"] >= 30 for x in r)}  '
          f'turns: {sorted(x["turns"] for x in r)}')

    # ---------- 5. Cache effect and sampled-turn fit (Mode B, W1) ----------
    P("\n## 5. TTFT vs prompt tokens (Mode B). Linear fit ttft = a + b * prompt_tokens\n")
    fits = {}
    for w in DIRS:
        tb = [t for t in turns[w] if t["mode"] == "B" and not t.get("error")]
        for ck in sorted({cellkey(t["cell"]) for t in tb}):
            t = [x for x in tb if cellkey(x["cell"]) == ck]
            xs = [x["prompt_tokens"] for x in t]
            ys = [x["span_totals_ms"]["ttft"] for x in t]
            if len(t) < 3:
                continue
            mx, my = st.mean(xs), st.mean(ys)
            sxx = sum((x - mx) ** 2 for x in xs)
            b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
            a = my - b * mx
            ss_res = sum((y - a - b * x) ** 2 for x, y in zip(xs, ys))
            ss_tot = sum((y - my) ** 2 for y in ys)
            fits[(w, ck)] = (a, b)
            cached = sum(x.get("cached_tokens") or 0 for x in t) / max(1, sum(xs))
            P(f"{w} {ck:13} n_turns={len(t):>4} a={a:>7.0f} ms  b={b * 1000:>7.2f} ms/1k tok  R2={1 - ss_res / ss_tot:>5.2f}  "
              f"prompt_tok max={max(xs):>6}  cached_share={cached:.1%}")

    P("\nSampled-turn check: does the fit from W1 cache_off replays (sampled turns only) predict M1 Mode A")
    P("cache_off TTFT, which has every turn? Error = predicted - observed, per Mode A turn.")
    a, b = fits.get(("W1", "M1:cache_off"), (None, None))
    if a is not None:
        ta = [t for t in turns["W1"] if t["mode"] == "A" and cellkey(t["cell"]) == "M1:cache_off" and "ttft" in t.get("span_totals_ms", {})]
        err = [a + b * t["prompt_tokens"] - t["span_totals_ms"]["ttft"] for t in ta]
        obs = [t["span_totals_ms"]["ttft"] for t in ta]
        P(f"  n={len(ta)} Mode A turns: median error {st.median(err):.0f} ms, median |error| {st.median(abs(e) for e in err):.0f} ms, "
          f"observed median TTFT {st.median(obs):.0f} ms")
        for lo, hi in ((0, 10000), (10000, 20000), (20000, 40000), (40000, 10 ** 9)):
            e = [x for x, t in zip(err, ta) if lo <= t["prompt_tokens"] < hi]
            o = [t["span_totals_ms"]["ttft"] for t in ta if lo <= t["prompt_tokens"] < hi]
            if e:
                P(f"  prompt {lo:>6}-{hi if hi < 10 ** 9 else 'max':<6}: n={len(e):>3} median error {st.median(e):>6.0f} ms "
                  f"(observed median {st.median(o):.0f} ms)")

    # ---------- 6. Hypothesis indicators ----------
    P("\n## 6. Hypothesis indicators (pilot, colocated)\n")
    conn = {k: st.median(e["connect_ms_median"] for e in v) for k, v in base.items()}
    minreq = {k: st.median(e["min_request_ms_median"] for e in v) for k, v in base.items()}
    for k in sorted(conn):
        P(f"  baseline {k[0]} {k[1]}: connect {conn[k]:.1f} ms, 1-token request {minreq[k]:.0f} ms")
    P("  network_est used below = connect_ms (TCP+TLS). The 1-token request time includes server work, so")
    P("  subtracting it would push server_ttft_est for short prompts near zero (see report notes).\n")

    # H1: per turn in W1 Mode B cache_off, server_ttft_est vs generation_ms; first sampled turn where it stays ahead.
    P("H1 (W1, cache_off replays): share of replay turns where server_ttft_est > generation_ms, by turn index")
    for model in ("M1", "M2"):
        t = [x for x in turns["W1"] if x["mode"] == "B" and cellkey(x["cell"]) == f"{model}:cache_off" and not x.get("error")]
        mid = MODELS[model]["id"] if model in MODELS else t[0]["cell"]["model_id"]
        net = conn.get(("W1", t[0]["cell"]["model_id"]), 0)
        by = defaultdict(list)
        for x in t:
            s = x["span_totals_ms"]
            by[x["turn"]].append((s["ttft"] - net) > (s.get("reasoning", 0) + s.get("decode", 0)))
        line = "  ".join(f"t{k}:{sum(v)}/{len(v)}" for k, v in sorted(by.items()) if len(v) >= 3)
        P(f"  {model}: {line}")

    # H2: cumulative prefill (server_ttft_est) per W1 task, cache_on (every turn) vs cache_off (fit, same prompts).
    P("\nH2 (W1): cumulative server_ttft_est per task, cache_on replay (measured, every turn) vs cache_off")
    P("  (cache_off estimated at the same turns from the cache_off fit in section 5, because cache_off turns are sampled)")
    for model in ("M1", "M2"):
        on = [x for x in turns["W1"] if x["mode"] == "B" and cellkey(x["cell"]) == f"{model}:cache_on" and not x.get("error")]
        a, b = fits[("W1", f"{model}:cache_off")]
        net = conn.get(("W1", on[0]["cell"]["model_id"]), 0)
        per = defaultdict(lambda: [0.0, 0.0])
        for x in on:
            per[x["task_id"]][0] += x["span_totals_ms"]["ttft"] - net
            per[x["task_id"]][1] += a + b * x["prompt_tokens"] - net
        cuts = sorted(1 - v[0] / v[1] for v in per.values())
        P(f"  {model}: cut per task median {st.median(cuts):.1%} (min {cuts[0]:.1%}, max {cuts[-1]:.1%}, n={len(cuts)})")
        # direct check on the sampled turns themselves (no model): matched turn pairs
        off = {(x["task_id"], x["turn"]): x for x in turns["W1"] if x["mode"] == "B" and cellkey(x["cell"]) == f"{model}:cache_off" and not x.get("error")}
        pairs = [(x["span_totals_ms"]["ttft"], off[(x["task_id"], x["turn"])]["span_totals_ms"]["ttft"]) for x in on if (x["task_id"], x["turn"]) in off and x["turn"] > 1]
        P(f"     matched sampled turns (turn>1): n={len(pairs)}, median ttft cache_on {st.median(p[0] for p in pairs):.0f} ms vs cache_off {st.median(p[1] for p in pairs):.0f} ms")

    # H3: tool_exec share of task time (W1 Mode A), plus tool network estimate.
    P("\nH3 (Mode A): share of task_total in tool_exec, per run (median across runs)")
    for w in DIRS:
        for ck in ("M1:cache_on", "M1:cache_off", "M2:cache_on"):
            rs = [r for r in tasks[w] if r["mode"] == "A" and cellkey(r["cell"]) == ck]
            sh = []
            for r in rs:
                te = sum(t["span_totals_ms"].get("tool_exec", 0) for t in turns[w] if t["run_id"] == r["run_id"])
                sh.append(te / r["task_total_ms"])
            if sh:
                P(f"  {w} {ck:13} median {st.median(sh):.1%} (range {min(sh):.1%}-{max(sh):.1%})")

    # H4: counterfactual 2x faster generation (k=0.5 on generation_ms).
    P("\nH4 (Mode A): median % cut in task time if generation_ms (reasoning+decode) were halved")
    for w in DIRS:
        for ck in ("M1:cache_on", "M2:cache_on"):
            rs = [r for r in tasks[w] if r["mode"] == "A" and cellkey(r["cell"]) == ck]
            cut = []
            for r in rs:
                g = sum(t["span_totals_ms"].get("reasoning", 0) + t["span_totals_ms"].get("decode", 0)
                        for t in turns[w] if t["run_id"] == r["run_id"])
                cut.append(0.5 * g / r["task_total_ms"])
            P(f"  {w} {ck:13} median {st.median(cut):.1%} (range {min(cut):.1%}-{max(cut):.1%})")

    # ---------- 7. Precision ----------
    P("\n## 7. p95 precision\n")
    P("  Not estimated. A clustered bootstrap needs the task pool to stand in for the 30 main-run tasks; with")
    P("  5-10 pilot tasks and R=1 the p95 of a resample is almost always the pool maximum, so the interval")
    P("  collapses (an earlier draft printed ±0% for W2). Between-task cv is in section 1.")

    # ---------- 8. Budget ----------
    P("\n## 8. Main-run budget from pilot averages [extrapolated]\n")
    total = 0.0
    for w in DIRS:
        sub = 0.0
        for (model, cache, place), reps in MAIN_A.items():
            c = cost_a[(w, f"{model}:{cache}")]
            sub += c * MAIN_TASKS * reps
        # Mode B: per task cost of each replay cell
        tb = [t for t in turns[w] if t["mode"] == "B"]
        ntask = len({t["task_id"] for t in tb})
        for model, cache in REPLAY_CELLS:
            c = sum(usd(t) for t in tb if cellkey(t["cell"]) == f"{model}:{cache}") / ntask
            sub += c * MAIN_TASKS
        P(f"  {w}: ${sub:.2f}")
        total += sub
    P(f"  TOTAL main run: ${total:.2f}  (remote cells priced at the colocated per-task cost)")

    print("\n".join(out))


if __name__ == "__main__":
    main()
