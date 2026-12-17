"""Phase 5 analysis of the main run (design section 11; tests from notes/hypotheses.md, SHA-256 05cc7ef5...).

Reads data/main (S1-S9 plus make-ups MK1-MK3) and data/droplet_archive is not needed. Writes:
  results/analysis.json   every number, with n, exclusions and 95% clustered-bootstrap CIs
  results/analysis.txt    the same, readable

  python -m scripts.analyze            # 10,000 bootstrap resamples (design section 11)
  python -m scripts.analyze --boot 500 # quick check

Conventions (design section 3, rev. 5):
  network_est      = batch inference TCP+TLS connect median (median of start and end baselines), per model, once per turn
  server_ttft_est  = ttft - network_est
  generation       = reasoning + decode
  tool_network_est = per tool call, the batch's TCP+TLS connect median to that tool's host (an upper bound: it assumes
                     a new connection per call)
  turn duration    = sum of the turn's eight spans; "other" = task_total - sum of all turn durations
Exclusions: a Mode A run with any errored turn is excluded (its make-up run, if any, takes its place). A Mode B replay
(one model x cache replay of one recording) with any errored turn is excluded. Every exclusion is counted with its reason.
The bootstrap resamples task_ids with replacement and keeps all runs/turns of each drawn task.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "data/main"
OUT = ROOT / "results"
SPANS = ["orchestration_pre", "ttft", "reasoning", "decode", "stream_tail", "tool_parse", "tool_exec", "orchestration_post"]
COMPS = ["orchestration", "network_est", "server_ttft_est", "reasoning", "decode", "stream_tail", "tool_parse",
         "tool_network_est", "tool_exec_rest", "other"]
WS = ["W1", "W2", "W3"]
MODELS = {"M1": "openai-gpt-oss-120b", "M2": "qwen3.8-max"}
H_SAMPLED_ABOVE_10 = [12, 16, 24]
TRUNC_MK = {"MK1", "MK2", "MK3"}


def jl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def tool_target(w: str, name: str) -> str:
    if w == "W1":
        return "tool:sandbox"
    if w == "W2":
        return "tool:kb_retrieve" if name == "search" else "tool:mock_api"
    return "tool:mock_api"


# ----------------------------------------------------------------------------------------------------------------- load
class Data:
    def __init__(self) -> None:
        self.excl = Counter()
        self.batches = {}
        tasks, turns = [], defaultdict(list)
        for d in sorted(MAIN.iterdir()):
            if not d.is_dir():
                continue
            slot, w = d.name.split("_")[0], d.name.split("_")[1].upper()
            kind = "_".join(d.name.split("_")[2:])
            for b in jl(d / "batches.jsonl"):
                self.batches[b["batch_id"]] = {**b, "_slot": slot}
            for r in jl(d / "tasks.jsonl"):
                tasks.append({**r, "_slot": slot, "_w": w, "_kind": kind})
            for t in jl(d / "turns.jsonl"):
                turns[(t["run_id"], t["mode"], t["batch_id"], t["cell"]["model"], t["cell"]["cache"], t["task_id"])].append(
                    {**t, "_slot": slot, "_w": w, "_kind": kind})
        self._baselines()
        self._mode_a(tasks, turns)
        self._mode_b(turns)

    def _baselines(self) -> None:
        self.net_inf, self.net_tool, self.drift = {}, {}, {}
        for bid, b in self.batches.items():
            vals = defaultdict(list)
            for e in (b.get("baseline_start") or []) + (b.get("baseline_end") or []):
                key = (e["target"], e.get("model_id"))
                if e.get("connect_ms_median") is not None:
                    vals[key].append(e["connect_ms_median"])
            for (tgt, mid), v in vals.items():
                if tgt == "inference":
                    self.net_inf[(bid, mid)] = st.median(v)
                else:
                    self.net_tool[(bid, tgt)] = st.median(v)
            self.drift[bid] = {(e["target"], e.get("model_id")): (e.get("drift"), bool(e.get("flagged")))
                               for e in (b.get("baseline_drift") or [])}

    def inf_flagged(self, bid: str, model_id: str) -> bool:
        d, f = self.drift.get(bid, {}).get(("inference", model_id), (None, False))
        return f or d is None

    def tool_flagged(self, bid: str, w: str) -> bool:
        tgts = {"W1": ["tool:sandbox"], "W2": ["tool:kb_retrieve", "tool:mock_api"], "W3": ["tool:mock_api"]}[w]
        dd = self.drift.get(bid, {})
        return any(dd.get((t, None), (0, False))[1] for t in tgts)

    def _turn_comps(self, t: dict, w: str) -> dict:
        s = t["span_totals_ms"]
        net = self.net_inf.get((t["batch_id"], t["cell"]["model_id"]), 0.0)
        tn = sum(self.net_tool.get((t["batch_id"], tool_target(w, n)), 0.0) for n in t.get("tool_names") or [])
        te = s.get("tool_exec", 0.0)
        tn = min(tn, te)
        return {"orchestration": s.get("orchestration_pre", 0) + s.get("orchestration_post", 0),
                "network_est": net, "server_ttft_est": s["ttft"] - net, "reasoning": s.get("reasoning", 0),
                "decode": s.get("decode", 0), "stream_tail": s.get("stream_tail", 0), "tool_parse": s.get("tool_parse", 0),
                "tool_network_est": tn, "tool_exec_rest": te - tn,
                "_ttft": s["ttft"], "_tool_exec": te, "_dur": sum(s.get(k, 0) for k in SPANS),
                "_gen": s.get("reasoning", 0) + s.get("decode", 0), "_prompt": t.get("prompt_tokens") or 0,
                "_completion": t.get("completion_tokens") or 0, "_cached": t.get("cached_tokens") or 0}

    def _mode_a(self, tasks, turns) -> None:
        self.runs = []
        by_run = defaultdict(list)
        for k, v in turns.items():
            if k[1] == "A":
                by_run[k[0]] += v
        for r in tasks:
            if r["mode"] != "A":
                continue
            ts = sorted(by_run[r["run_id"]], key=lambda t: t["turn"])
            errs = [t for t in ts if t.get("error")]
            c = r["cell"]
            rec = {"run_id": r["run_id"], "task_id": r["task_id"], "w": r["_w"], "model": c["model"], "model_id": c["model_id"],
                   "cache": c["cache"], "placement": c["placement"], "repeat": r["repeat"], "slot": r["_slot"],
                   "batch_id": r["batch_id"], "task_total": r["task_total_ms"], "turns": len(ts),
                   "stop": r.get("stop_reason"), "tokens": r.get("tokens") or {}}
            if errs or not ts:
                why = "no turns" if not ts else f"turn error: {errs[0].get('error_reason')}"
                self.excl[f"Mode A {rec['w']} {rec['model']} {rec['cache']} {rec['placement']}: {why}"] += 1
                continue
            per = [self._turn_comps(t, rec["w"]) for t in ts]
            tot = {k: sum(p[k] for p in per) for k in per[0]}
            tot["other"] = rec["task_total"] - tot["_dur"]
            rec.update(per_turn=per, tot=tot,
                       net_flag=self.inf_flagged(rec["batch_id"], rec["model_id"]),
                       tool_flag=self.tool_flagged(rec["batch_id"], rec["w"]),
                       effort_none_sent=(rec["model"] == "M2" and rec["slot"] == "S1"))
            self.runs.append(rec)
        # duplicates after exclusion (task, cell, repeat) would mean double counting
        dup = Counter((r["task_id"], r["model"], r["cache"], r["placement"], r["repeat"]) for r in self.runs)
        self.duplicates = {str(k): v for k, v in dup.items() if v > 1}
        self.trunc_sources = {r["run_id"] for r in tasks if r["mode"] == "A" and r["cell"]["model"] == "M1"
                              and r["cell"]["cache"] == "cache_on" and r.get("stop_reason") == "provider_error"}

    def _mode_b(self, turns) -> None:
        self.replays = []
        for (run_id, mode, bid, model, cache, task_id), ts in turns.items():
            if mode != "B":
                continue
            ts = sorted(ts, key=lambda t: t["turn"])
            w = ts[0]["_w"]
            if any(t.get("error") for t in ts):
                self.excl[f"Mode B {w} {model} {cache}: replay with turn error"] += 1
                continue
            src = ts[0].get("source_run_id")
            self.replays.append({"task_id": task_id, "w": w, "model": model, "model_id": MODELS[model], "cache": cache,
                                 "batch_id": bid, "slot": ts[0]["_slot"], "source_run_id": src,
                                 "turns_in_recording": ts[0].get("turns_in_recording"),
                                 "late": ts[0]["_slot"] in TRUNC_MK,
                                 "truncated_source": src in self.trunc_sources,
                                 "net_flag": self.inf_flagged(bid, MODELS[model]),
                                 "t": {t["turn"]: self._turn_comps(t, w) for t in ts}})


# ------------------------------------------------------------------------------------------------------------ bootstrap
class Boot:
    def __init__(self, n: int, seed: int = 20261217) -> None:
        self.n, self.rng = n, np.random.default_rng(seed)

    def ci(self, items: list, task_of, stat) -> list | None:
        """items: any records; task_of(item) -> task_id; stat(list_of_items) -> float. Returns [lo, hi] or None."""
        groups = defaultdict(list)
        for it in items:
            groups[task_of(it)].append(it)
        keys = list(groups)
        if len(keys) < 2:
            return None
        vals = []
        for _ in range(self.n):
            pick = self.rng.integers(0, len(keys), len(keys))
            sample = [it for i in pick for it in groups[keys[i]]]
            try:
                v = stat(sample)
            except (ValueError, ZeroDivisionError, st.StatisticsError):
                continue
            if v is not None and not (isinstance(v, float) and math.isnan(v)):
                vals.append(v)
        if not vals:
            return None
        return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def med(xs):
    xs = list(xs)
    return float(st.median(xs)) if xs else None


def pct(xs, q):
    xs = list(xs)
    return float(np.percentile(xs, q)) if xs else None


def r3(x, d=4):
    return None if x is None else round(float(x), d)


# ------------------------------------------------------------------------------------------------------------- analyses
class Analysis:
    def __init__(self, data: Data, boot: Boot) -> None:
        self.D, self.B = data, boot
        self.out = {}

    def A(self, w=None, model=None, cache="cache_on", placement="colocated", runs=None):
        rs = runs if runs is not None else self.D.runs
        return [r for r in rs if (w is None or r["w"] == w) and (model is None or r["model"] == model)
                and (cache is None or r["cache"] == cache) and (placement is None or r["placement"] == placement)]

    def summary_counts(self):
        c = Counter((r["w"], r["model"], r["cache"], r["placement"]) for r in self.D.runs)
        tasks = defaultdict(set)
        for r in self.D.runs:
            tasks[(r["w"], r["model"], r["cache"], r["placement"])].add(r["task_id"])
        rb = Counter((p["w"], p["model"], p["cache"]) for p in self.D.replays)
        self.out["counts"] = {
            "mode_a_runs_included": {" ".join(k): {"runs": v, "tasks": len(tasks[k])} for k, v in sorted(c.items())},
            "mode_b_replays_included": {" ".join(k): v for k, v in sorted(rb.items())},
            "exclusions": dict(sorted(self.D.excl.items())),
            "duplicate_task_cell_repeat_after_exclusion": self.D.duplicates,
            "mode_a_turns_included": sum(r["turns"] for r in self.D.runs),
            "mode_b_turns_included": sum(len(p["t"]) for p in self.D.replays),
            "stop_reasons": dict(Counter(f"{r['w']} {r['stop']}" for r in self.D.runs)),
            "drift_flagged_runs": {"inference": sum(r["net_flag"] for r in self.D.runs),
                                   "tool": sum(r["tool_flag"] for r in self.D.runs), "of": len(self.D.runs)},
        }

    # RQ1 ---------------------------------------------------------------------------------------------------------
    def rq1(self):
        res = {}
        for w in WS:
            for m, cache in (("M1", "cache_on"), ("M2", "cache_on"), ("M1", "cache_off")):
                rs = self.A(w, m, cache)
                if not rs:
                    continue
                shares = {c: [r["tot"][c] / r["task_total"] for r in rs] for c in COMPS}
                cell = {"n_runs": len(rs), "n_tasks": len({r["task_id"] for r in rs}),
                        "median_task_total_s": r3(med(r["task_total"] for r in rs) / 1000, 2),
                        "median_turns": med(r["turns"] for r in rs), "components": {}}
                for c in COMPS:
                    cell["components"][c] = {
                        "mean_share": r3(st.mean(shares[c])), "median_share": r3(med(shares[c])),
                        "mean_share_ci": [r3(x) for x in (self.B.ci(rs, lambda r: r["task_id"],
                                          lambda s, c=c: st.mean(r["tot"][c] / r["task_total"] for r in s)) or [None, None])]}
                cell["generation_mean_share"] = r3(st.mean((r["tot"]["reasoning"] + r["tot"]["decode"]) / r["task_total"] for r in rs))
                res[f"{w} {m} {cache}"] = cell
        self.out["rq1_task_shares"] = res

        # per turn index (shares of turn duration), W1 at 1/10/30, W2/W3 every index
        idx = {}
        for w in WS:
            for m, cache in (("M1", "cache_on"), ("M2", "cache_on"), ("M1", "cache_off")):
                rs = self.A(w, m, cache)
                maxt = max((r["turns"] for r in rs), default=0)
                want = [1, 10, 30] if w == "W1" else list(range(1, maxt + 1))
                rows = {}
                for k in want:
                    pts = [r["per_turn"][k - 1] for r in rs if r["turns"] >= k]
                    if not pts:
                        continue
                    rows[str(k)] = {"n_runs": len(pts), "median_turn_ms": r3(med(p["_dur"] for p in pts), 1),
                                    **{c: r3(st.mean(p[c] / p["_dur"] for p in pts if p["_dur"] > 0))
                                       for c in COMPS if c != "other"}}
                idx[f"{w} {m} {cache}"] = rows
        self.out["rq1_turn_index_shares"] = idx

        thirds = {}
        for m, cache in (("M1", "cache_on"), ("M2", "cache_on"), ("M1", "cache_off")):
            rs = [r for r in self.A("W1", m, cache) if r["turns"] >= 3]
            row = {}
            for name, sl in (("first", 0), ("middle", 1), ("last", 2)):
                vals = defaultdict(list)
                for r in rs:
                    n = r["turns"]
                    part = r["per_turn"][sl * n // 3:(sl + 1) * n // 3]
                    dur = sum(p["_dur"] for p in part)
                    for c in COMPS:
                        if c != "other" and dur > 0:
                            vals[c].append(sum(p[c] for p in part) / dur)
                row[name] = {c: r3(st.mean(v)) for c, v in vals.items()}
            thirds[f"W1 {m} {cache}"] = {"n_runs": len(rs), **row}
        self.out["rq1_w1_thirds"] = thirds

    # RQ2 / H1 / H2 -------------------------------------------------------------------------------------------------
    def fit_off(self, replays, robust=False):
        """Per model OLS of cache_off TTFT (incl. network) on prompt tokens, over the sampled W1 turns (pre-registered).
        robust=True: Theil-Sen (median of pairwise slopes), a sensitivity check only."""
        fits = {}
        for m in MODELS:
            pts = [(p["t"][k]["_prompt"], p["t"][k]["_ttft"]) for p in replays
                   if p["w"] == "W1" and p["model"] == m and p["cache"] == "cache_off" for k in p["t"]]
            if len(pts) < 3:
                continue
            x, y = np.array([a for a, _ in pts], float), np.array([b for _, b in pts], float)
            if robust:
                i, j = np.triu_indices(len(x), 1)
                ok = x[j] != x[i]
                b1 = float(np.median((y[j] - y[i])[ok] / (x[j] - x[i])[ok]))
                b0 = float(np.median(y - b1 * x))
            else:
                b1, b0 = np.polyfit(x, y, 1)
            yhat = b0 + b1 * x
            r2 = 1 - ((y - yhat) ** 2).sum() / ((y - y.mean()) ** 2).sum()
            fits[m] = {"intercept_ms": float(b0), "slope_ms_per_token": float(b1), "r2": float(r2), "n_turns": len(pts)}
        return fits

    def rq2(self, replays=None, tag="rq2"):
        reps = replays if replays is not None else self.D.replays
        curves = {}
        for m in MODELS:
            for cache in ("cache_on", "cache_off"):
                ps = [p for p in reps if p["w"] == "W1" and p["model"] == m and p["cache"] == cache]
                by = defaultdict(list)
                for p in ps:
                    for k, t in p["t"].items():
                        by[k].append((p["task_id"], t))
                rows = {}
                for k in sorted(by):
                    v = by[k]
                    if cache == "cache_on" and k not in (1, 2, 4, 8, 12, 16, 24, 30, 40, 50) and len(v) < 10:
                        pass
                    rows[str(k)] = {"n": len(v), "ttft_ms": r3(med(t["_ttft"] for _, t in v), 1),
                                    "server_ttft_est_ms": r3(med(t["server_ttft_est"] for _, t in v), 1),
                                    "generation_ms": r3(med(t["_gen"] for _, t in v), 1),
                                    "ttft_answer_ms": r3(med(t["_ttft"] + t["reasoning"] for _, t in v), 1),
                                    "prompt_tokens": r3(med(t["_prompt"] for _, t in v), 0),
                                    "cached_share": r3(med(t["_cached"] / t["_prompt"] for _, t in v if t["_prompt"]))}
                curves[f"W1 {m} {cache}"] = rows
        fits = self.fit_off(reps)
        # cache_on fit for comparison
        for m in MODELS:
            pts = [(p["t"][k]["_prompt"], p["t"][k]["_ttft"]) for p in reps
                   if p["w"] == "W1" and p["model"] == m and p["cache"] == "cache_on" for k in p["t"]]
            if len(pts) >= 3:
                x, y = np.array([a for a, _ in pts], float), np.array([b for _, b in pts], float)
                b1, b0 = np.polyfit(x, y, 1)
                fits[m + "_cache_on"] = {"intercept_ms": float(b0), "slope_ms_per_token": float(b1), "n_turns": len(pts)}
        return {"curves": curves, "fits": fits}

    def h1(self, replays=None):
        reps = replays if replays is not None else self.D.replays
        res = {}
        for m in MODELS:
            ps = [p for p in reps if p["w"] == "W1" and p["model"] == m and p["cache"] == "cache_off"]
            by = defaultdict(list)
            for p in ps:
                for k, t in p["t"].items():
                    by[k].append(p)
            rows, used = {}, []
            for k in sorted(by):
                items = [(p["task_id"], p["t"][k]["server_ttft_est"] - p["t"][k]["_gen"]) for p in by[k]]
                d = med(v for _, v in items)
                ci = self.B.ci(items, lambda i: i[0], lambda s: st.median(v for _, v in s)) if k in H_SAMPLED_ABOVE_10 else None
                rows[str(k)] = {"n": len(items), "median_diff_ms": r3(d, 1), "ci": [r3(x, 1) for x in ci] if ci else None,
                                "used_for_test": k in H_SAMPLED_ABOVE_10 and len(items) >= 10}
                if rows[str(k)]["used_for_test"]:
                    used.append(d > 0)
            outcome = None if not used else ("holds" if all(used) else "fails")
            if len(used) < len(H_SAMPLED_ABOVE_10) and outcome == "holds":
                outcome = "holds (not every index had n>=10)"
            res[m] = {"by_turn": rows, "outcome": outcome}
        return res

    def h2(self, replays=None, robust=False):
        reps = replays if replays is not None else self.D.replays
        fits = self.fit_off(reps, robust=robust)
        res = {}
        for m in MODELS:
            on = {p["task_id"]: p for p in reps if p["w"] == "W1" and p["model"] == m and p["cache"] == "cache_on"}
            off = {p["task_id"]: p for p in reps if p["w"] == "W1" and p["model"] == m and p["cache"] == "cache_off"}
            f = fits.get(m)
            per, matched = [], []
            for tid in sorted(set(on) & set(off)):
                po, pf = on[tid], off[tid]
                net_off = self.D.net_inf.get((pf["batch_id"], MODELS[m]), 0.0)
                s_on = s_off = 0.0
                for k, t in po["t"].items():
                    s_on += t["server_ttft_est"]
                    if k in pf["t"]:
                        s_off += pf["t"][k]["server_ttft_est"]
                    else:
                        s_off += f["intercept_ms"] + f["slope_ms_per_token"] * t["_prompt"] - net_off
                per.append((tid, 1 - s_on / s_off))
                ks = [k for k in pf["t"] if k in po["t"] and k > 1]
                if ks:
                    a = sum(po["t"][k]["server_ttft_est"] for k in ks)
                    b = sum(pf["t"][k]["server_ttft_est"] for k in ks)
                    matched.append((tid, 1 - a / b))
            mm = med(v for _, v in per)
            ci = self.B.ci(per, lambda i: i[0], lambda s: st.median(v for _, v in s))
            mt = med(v for _, v in matched)
            cim = self.B.ci(matched, lambda i: i[0], lambda s: st.median(v for _, v in s))
            res[m] = {"n_tasks": len(per), "median_cut": r3(mm), "ci": [r3(x) for x in ci] if ci else None,
                      "outcome": None if mm is None else ("holds" if mm >= 0.25 else "fails"),
                      "matched_sampled_turns": {"n_tasks": len(matched), "median_cut": r3(mt),
                                                "ci": [r3(x) for x in cim] if cim else None},
                      "fit": f}
        return res

    # H3 / H4 / H5 / RQ3 / RQ4 -------------------------------------------------------------------------------------------
    def h3(self, runs=None):
        res = {}
        for m in MODELS:
            rs = self.A("W1", m, "cache_on", runs=runs)
            f = lambda r: (r["tot"]["_tool_exec"] + r["tot"]["network_est"]) / r["task_total"]
            v = [f(r) for r in rs]
            mm = med(v)
            ci = self.B.ci(rs, lambda r: r["task_id"], lambda s: st.median(f(r) for r in s))
            res[m] = {"n_runs": len(rs), "n_tasks": len({r["task_id"] for r in rs}), "median": r3(mm),
                      "ci": [r3(x) for x in ci] if ci else None, "range": [r3(min(v)), r3(max(v))] if v else None,
                      "tool_exec_only_median": r3(med(r["tot"]["_tool_exec"] / r["task_total"] for r in rs)),
                      "network_est_only_median": r3(med(r["tot"]["network_est"] / r["task_total"] for r in rs)),
                      "outcome": None if mm is None else ("holds" if mm >= 0.10 else "fails")}
        return res

    def h4(self, runs=None):
        res = {}
        for m in MODELS:
            per = {}
            below = 0
            for w in WS:
                rs = self.A(w, m, "cache_on", runs=runs)
                f = lambda r: 0.5 * r["tot"]["_gen"] / r["task_total"]
                mm = med(f(r) for r in rs)
                ci = self.B.ci(rs, lambda r: r["task_id"], lambda s: st.median(f(r) for r in s))
                per[w] = {"n_runs": len(rs), "n_tasks": len({r["task_id"] for r in rs}), "median": r3(mm),
                          "ci": [r3(x) for x in ci] if ci else None, "below_25": mm is not None and mm < 0.25}
                below += per[w]["below_25"]
            res[m] = {"by_workload": per, "workloads_below_25": below, "outcome": "holds" if below >= 2 else "fails"}
        return res

    def h5(self, runs=None, matched_rep1=False):
        res = {}
        for m in MODELS:
            per, n_ok = {}, 0
            for w in WS:
                col = self.A(w, m, "cache_on", "colocated", runs=runs)
                rem = self.A(w, m, "cache_on", "remote", runs=runs)
                if matched_rep1:
                    col = [r for r in col if r["repeat"] == 1]
                    ids = {r["task_id"] for r in col} & {r["task_id"] for r in rem}
                    col = [r for r in col if r["task_id"] in ids]
                    rem = [r for r in rem if r["task_id"] in ids]
                if not col or not rem:
                    continue

                def stat(s):
                    c = [r for r in s if r["placement"] == "colocated"]
                    rr = [r for r in s if r["placement"] == "remote"]
                    return (st.median(r["task_total"] for r in rr) - st.median(r["task_total"] for r in c)) / st.median(r["turns"] for r in c)
                v = stat(col + rem)
                ci = self.B.ci(col + rem, lambda r: r["task_id"], stat)
                per[w] = {"n_colocated_runs": len(col), "n_remote_runs": len(rem), "ms_per_turn": r3(v, 1),
                          "ci": [r3(x, 1) for x in ci] if ci else None,
                          "median_task_total_s": {"colocated": r3(med(r["task_total"] for r in col) / 1000, 2),
                                                  "remote": r3(med(r["task_total"] for r in rem) / 1000, 2)},
                          "median_turns_colocated": med(r["turns"] for r in col)}
                n_ok += v >= 20
            res[m] = {"by_workload": per, "workloads_at_least_20ms": n_ok, "outcome": "holds" if n_ok >= 2 else "fails"}
        return res

    def rq3(self):
        res = {}
        comps = {"generation": lambda r: r["tot"]["_gen"], "server_ttft_est": lambda r: r["tot"]["server_ttft_est"],
                 "ttft_total_incl_network": lambda r: r["tot"]["_ttft"], "tool_exec": lambda r: r["tot"]["_tool_exec"]}
        for w in WS:
            for m in MODELS:
                rs = self.A(w, m, "cache_on")
                row = {"n_runs": len(rs)}
                for name, g in comps.items():
                    f = lambda r, g=g: 0.5 * g(r) / r["task_total"]
                    ci = self.B.ci(rs, lambda r: r["task_id"], lambda s, f=f: st.median(f(r) for r in s))
                    row[name] = {"median_pct_cut": r3(med(f(r) for r in rs)), "ci": [r3(x) for x in ci] if ci else None}
                res[f"{w} {m}"] = row
        # cross-check: observed generation speed per model (completion tokens per second of generation, turns with gen>0)
        speed = {}
        for m in MODELS:
            v = [p["_completion"] / (p["_gen"] / 1000) for r in self.A(None, m, "cache_on") for p in r["per_turn"] if p["_gen"] > 50]
            speed[m] = {"median_tokens_per_s": r3(med(v), 1), "n_turns": len(v)}
        res["observed_generation_speed"] = speed
        self.out["rq3_counterfactual_k0.5"] = res

    def rq4(self):
        res = {}
        keys = ["_ttft", "network_est", "server_ttft_est", "_gen", "stream_tail", "_tool_exec", "tool_network_est",
                "tool_exec_rest", "orchestration"]
        for w in WS:
            for m in MODELS:
                col, rem = self.A(w, m, "cache_on", "colocated"), self.A(w, m, "cache_on", "remote")
                if not col or not rem:
                    continue
                row = {"n_colocated_runs": len(col), "n_remote_runs": len(rem), "per_turn_median_ms": {}, "per_task_median_ms": {}}
                for k in keys:
                    a = med(p[k] for r in col for p in r["per_turn"])
                    b = med(p[k] for r in rem for p in r["per_turn"])
                    row["per_turn_median_ms"][k.strip("_")] = {"colocated": r3(a, 1), "remote": r3(b, 1), "diff": r3(b - a, 1)}
                    a2 = med(r["tot"][k] for r in col)
                    b2 = med(r["tot"][k] for r in rem)
                    row["per_task_median_ms"][k.strip("_")] = {"colocated": r3(a2, 0), "remote": r3(b2, 0), "diff": r3(b2 - a2, 0)}

                def dturn(s, k):
                    c = [p[k] for r in s if r["placement"] == "colocated" for p in r["per_turn"]]
                    rr = [p[k] for r in s if r["placement"] == "remote" for p in r["per_turn"]]
                    return st.median(rr) - st.median(c)
                for k in ("_ttft", "_tool_exec"):
                    ci = self.B.ci(col + rem, lambda r: r["task_id"], lambda s, k=k: dturn(s, k))
                    row["per_turn_median_ms"][k.strip("_")]["diff_ci"] = [r3(x, 1) for x in ci] if ci else None
                ci = self.B.ci(col + rem, lambda r: r["task_id"],
                               lambda s: st.median(r["task_total"] for r in s if r["placement"] == "remote")
                               - st.median(r["task_total"] for r in s if r["placement"] == "colocated"))
                row["task_total_median_diff_ms"] = {
                    "diff": r3(med(r["task_total"] for r in rem) - med(r["task_total"] for r in col), 0),
                    "ci": [r3(x, 0) for x in ci] if ci else None}
                res[f"{w} {m}"] = row
        self.out["rq4_placement"] = res

    def rq5(self):
        res = {}
        rng = np.random.default_rng(7)
        for w in WS:
            for m, cache in (("M1", "cache_on"), ("M2", "cache_on"), ("M1", "cache_off")):
                rs = self.A(w, m, cache)
                if len(rs) < 10:
                    continue
                durs = np.array([p["_dur"] for r in rs for p in r["per_turn"]])
                row = {"n_runs": len(rs), "n_turns": int(len(durs))}
                for q in (95, 99):
                    thr = float(np.percentile(durs, q))
                    obs = st.mean(any(p["_dur"] > thr for p in r["per_turn"]) for r in rs)
                    exp = st.mean(1 - (q / 100) ** r["turns"] for r in rs)
                    row[f"p{q}"] = {"per_turn_ms": r3(thr, 0), "share_runs_with_slow_turn_observed": r3(obs),
                                    "independence_expected": r3(exp)}
                sums = np.array([sum(p["_dur"] for p in r["per_turn"]) for r in rs])
                nt = [r["turns"] for r in rs]
                sim = np.array([[rng.choice(durs, n).sum() for n in nt] for _ in range(2000)])
                for q in (50, 95, 99):
                    row[f"task_p{q}_ms"] = {"observed": r3(float(np.percentile(sums, q)), 0),
                                            "simulated_independent": r3(float(np.median(np.percentile(sim, q, axis=1))), 0),
                                            "sim_90pct_range": [r3(float(np.percentile(np.percentile(sim, q, axis=1), 5)), 0),
                                                                r3(float(np.percentile(np.percentile(sim, q, axis=1), 95)), 0)]}
                # within-run clustering of slow turns: correlation of a turn being slow (> p95) with the previous turn
                pairs = [(rs_[i]["_dur"], rs_[i + 1]["_dur"]) for r in rs for rs_ in [r["per_turn"]] for i in range(len(rs_) - 1)]
                thr95 = float(np.percentile(durs, 95))
                slow_after_slow = [b > thr95 for a, b in pairs if a > thr95]
                row["p_slow_given_prev_slow"] = r3(st.mean(slow_after_slow)) if slow_after_slow else None
                row["n_prev_slow"] = len(slow_after_slow)
                res[f"{w} {m} {cache}"] = row
        self.out["rq5_tails"] = res

    def cost(self):
        import yaml
        models = yaml.safe_load((ROOT / "config/models.yaml").read_text())["models"]
        price = {mm["id"]: mm["pricing_usd_per_1m"] for mm in models.values()}
        res = {}
        for w in WS:
            for m, cache, pl in (("M1", "cache_on", "colocated"), ("M1", "cache_off", "colocated"), ("M2", "cache_on", "colocated")):
                rs = self.A(w, m, cache, pl)
                p = price[MODELS[m]]
                ci_rate = p["cached_input"] if p["cached_input"] is not None else p["input"]
                c = [((r["tot"]["_prompt"] - r["tot"]["_cached"]) * p["input"] + r["tot"]["_cached"] * ci_rate
                      + r["tot"]["_completion"] * p["output"]) / 1e6 for r in rs]
                cached = [r["tot"]["_cached"] / r["tot"]["_prompt"] for r in rs if r["tot"]["_prompt"]]
                res[f"{w} {m} {cache}"] = {"n_runs": len(rs), "median_cost_usd": r3(med(c), 4), "mean_cost_usd": r3(st.mean(c), 4),
                                           "median_cached_token_share": r3(med(cached)),
                                           "cached_rate_published": p["cached_input"] is not None}
        self.out["cost_per_task"] = res

    # sensitivity -------------------------------------------------------------------------------------------------
    def sensitivity(self):
        D = self.D
        sets = {
            "excl_inference_drift_flagged_batches": [r for r in D.runs if not r["net_flag"]],
            "excl_makeup_runs": [r for r in D.runs if r["slot"] not in TRUNC_MK],
            "excl_M2_slot1_effort_none_sent": [r for r in D.runs if not r["effort_none_sent"]],
        }
        res = {}
        for name, rs in sets.items():
            res[name] = {"n_runs": len(rs), "H3": {m: v["median"] for m, v in self.h3(rs).items()},
                         "H3_outcome": {m: v["outcome"] for m, v in self.h3(rs).items()},
                         "H4": {m: {w: x["median"] for w, x in v["by_workload"].items()} for m, v in self.h4(rs).items()},
                         "H4_outcome": {m: v["outcome"] for m, v in self.h4(rs).items()},
                         "H5": {m: {w: x["ms_per_turn"] for w, x in v["by_workload"].items()} for m, v in self.h5(rs).items()},
                         "H5_outcome": {m: v["outcome"] for m, v in self.h5(rs).items()}}
        res["excl_tool_drift_flagged_batches_H3"] = {m: {"median": v["median"], "outcome": v["outcome"], "n_runs": v["n_runs"]}
                                                     for m, v in self.h3([r for r in D.runs if not r["tool_flag"]]).items()}
        h5m = self.h5(matched_rep1=True)
        res["H5_matched_rep1_same_slot"] = {m: {"by_workload": {w: x["ms_per_turn"] for w, x in v["by_workload"].items()},
                                                "outcome": v["outcome"]} for m, v in h5m.items()}
        rsets = {
            "excl_late_makeup_replays_and_truncated_recordings": [p for p in D.replays if not p["late"] and not p["truncated_source"]],
            "excl_inference_drift_flagged_replay_batches": [p for p in D.replays if not p["net_flag"]],
        }
        for name, ps in rsets.items():
            h1, h2 = self.h1(ps), self.h2(ps)
            res[name] = {"n_replays": len(ps),
                         "H1": {m: {"outcome": v["outcome"], **{k: x["median_diff_ms"] for k, x in v["by_turn"].items()
                                                                if int(k) in H_SAMPLED_ABOVE_10}} for m, v in h1.items()},
                         "H2": {m: {"median_cut": v["median_cut"], "outcome": v["outcome"], "n_tasks": v["n_tasks"]} for m, v in h2.items()}}
        h2r = self.h2(robust=True)
        res["H2_theil_sen_fit"] = {m: {"median_cut": v["median_cut"], "ci": v["ci"], "outcome": v["outcome"],
                                       "fit": v["fit"]} for m, v in h2r.items()}
        self.out["sensitivity"] = res

    def run(self):
        self.summary_counts()
        self.rq1()
        self.out["rq2_scaling"] = self.rq2()
        self.out["H1"] = self.h1()
        self.out["H2"] = self.h2()
        self.out["H3"] = self.h3()
        self.out["H4"] = self.h4()
        self.out["H5"] = self.h5()
        self.rq3()
        self.rq4()
        self.rq5()
        self.cost()
        self.sensitivity()
        return self.out


def text_report(o: dict) -> str:
    L = []
    p = L.append
    c = o["counts"]
    p("PHASE 5 ANALYSIS (main run; tests from notes/hypotheses.md)")
    p(f"bootstrap: {o['meta']['bootstrap_resamples']} clustered resamples by task_id; 95% CIs\n")
    p("Included Mode A runs (runs/tasks):")
    for k, v in c["mode_a_runs_included"].items():
        p(f"  {k:32} {v['runs']:>4} / {v['tasks']}")
    p(f"Included Mode B replays: {c['mode_b_replays_included']}")
    p("Exclusions:")
    for k, v in c["exclusions"].items():
        p(f"  {v:>4}  {k}")
    p(f"Duplicate task/cell/repeat after exclusion: {c['duplicate_task_cell_repeat_after_exclusion'] or 'none'}")
    p(f"Drift-flagged runs: {c['drift_flagged_runs']}\n")

    def ci(x, f="{:.1%}"):
        return "n/a" if not x else "[" + ", ".join(f.format(v) for v in x) + "]"
    p("H1  W1 cache_off replays: median(server_ttft_est - generation) at sampled turns; test uses 12/16/24 with n>=10")
    for m, v in o["H1"].items():
        p(f"  {m}: {v['outcome']}")
        for k, x in v["by_turn"].items():
            p(f"     t{k:>2} n={x['n']:>2} {x['median_diff_ms']:>+9.1f} ms {ci(x['ci'], '{:+.0f}') if x['ci'] else ''}{'  *test' if x['used_for_test'] else ''}")
    p("H2  W1 replays, median per-task cut in cumulative server_ttft_est (threshold 25%)")
    for m, v in o["H2"].items():
        mt = v["matched_sampled_turns"]
        p(f"  {m}: {v['outcome']}  median {v['median_cut']:.1%} {ci(v['ci'])} n={v['n_tasks']} tasks;"
          f" matched sampled turns {mt['median_cut']:.1%} {ci(mt['ci'])} n={mt['n_tasks']};"
          f" fit slope {v['fit']['slope_ms_per_token'] * 1000:.1f} ms/1k tok, R2 {v['fit']['r2']:.2f}")
    p("H3  W1 (tool_exec + turns x network_est)/task_total, Mode A colocated cache_on (threshold 10%)")
    for m, v in o["H3"].items():
        p(f"  {m}: {v['outcome']}  median {v['median']:.1%} {ci(v['ci'])} n={v['n_runs']} runs/{v['n_tasks']} tasks"
          f" (tool_exec {v['tool_exec_only_median']:.1%}, network {v['network_est_only_median']:.2%})")
    p("H4  0.5 x generation / task_total, Mode A colocated cache_on (threshold <25% in >=2 workloads)")
    for m, v in o["H4"].items():
        p(f"  {m}: {v['outcome']}  " + "; ".join(f"{w} {x['median']:.1%} {ci(x['ci'])} n={x['n_runs']}" for w, x in v["by_workload"].items()))
    p("H5  (median remote - median colocated task_total) / median colocated turns (threshold >=20 ms in >=2 workloads)")
    for m, v in o["H5"].items():
        p(f"  {m}: {v['outcome']}  " + "; ".join(f"{w} {x['ms_per_turn']:+.0f} ms/turn {ci(x['ci'], '{:+.0f}')} (n {x['n_colocated_runs']}/{x['n_remote_runs']})"
                                                  for w, x in v["by_workload"].items()))
    p("\nRQ1  mean share of task_total (Mode A colocated)")
    p(f"  {'cell':22}{'n':>4}{'med s':>7} " + " ".join(f"{k[:9]:>9}" for k in COMPS))
    for k, v in o["rq1_task_shares"].items():
        p(f"  {k:22}{v['n_runs']:>4}{v['median_task_total_s']:>7.1f} " + " ".join(f"{v['components'][x]['mean_share']:>9.1%}" for x in COMPS))
    p("\nRQ1  W1 share of turn time at turn 1/10/30 (runs reaching the index)")
    for k, v in o["rq1_turn_index_shares"].items():
        if k.startswith("W1"):
            for t, x in v.items():
                p(f"  {k:20} t{t:>2} n={x['n_runs']:>3} " + " ".join(f"{c[:8]}={x[c]:.0%}" for c in COMPS if c != "other" and x.get(c) is not None))
    p("\nRQ3  median % cut in task time from k=0.5 on each component (Mode A colocated cache_on)")
    for k, v in o["rq3_counterfactual_k0.5"].items():
        if k == "observed_generation_speed":
            p(f"  observed generation speed: {v}")
            continue
        p(f"  {k:8} n={v['n_runs']:>3} " + "  ".join(f"{n} {x['median_pct_cut']:.1%} {ci(x['ci'])}" for n, x in v.items() if n != "n_runs"))
    p("\nRQ4  remote - colocated, per-turn medians (ms) and task_total")
    for k, v in o["rq4_placement"].items():
        pt = v["per_turn_median_ms"]
        p(f"  {k:7} ttft {pt['ttft']['diff']:+.0f} {ci(pt['ttft'].get('diff_ci'), '{:+.0f}')}  tool_exec {pt['tool_exec']['diff']:+.0f} "
          f"{ci(pt['tool_exec'].get('diff_ci'), '{:+.0f}')}  network_est {pt['network_est']['diff']:+.1f}  tool_net {pt['tool_network_est']['diff']:+.1f}"
          f"  task {v['task_total_median_diff_ms']['diff']:+.0f} {ci(v['task_total_median_diff_ms']['ci'], '{:+.0f}')}")
    p("\nRQ5  tails")
    for k, v in o["rq5_tails"].items():
        p(f"  {k:20} n={v['n_runs']} p99 turn {v['p99']['per_turn_ms']} ms: runs with slow turn {v['p99']['share_runs_with_slow_turn_observed']:.0%}"
          f" vs indep {v['p99']['independence_expected']:.0%}; task p95 obs {v['task_p95_ms']['observed']} vs sim {v['task_p95_ms']['simulated_independent']};"
          f" task p99 obs {v['task_p99_ms']['observed']} vs sim {v['task_p99_ms']['simulated_independent']}; P(slow|prev slow) {v['p_slow_given_prev_slow']}")
    p("\nCost per task (median USD)")
    for k, v in o["cost_per_task"].items():
        p(f"  {k:20} n={v['n_runs']:>3} ${v['median_cost_usd']:.4f}  cached share {v['median_cached_token_share']}")
    p("\nSensitivity")
    p(json.dumps(o["sensitivity"], indent=1))
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--boot", type=int, default=10000)
    a = ap.parse_args()
    D = Data()
    out = Analysis(D, Boot(a.boot)).run()
    out["meta"] = {"bootstrap_resamples": a.boot, "hypotheses_sha256": "05cc7ef540a88a8adc4a0ab32397cdabcff4fc709de25c370733ba5bd21f1990",
                   "data_dirs": sorted(d.name for d in MAIN.iterdir() if d.is_dir())}
    OUT.mkdir(exist_ok=True)
    (OUT / "analysis.json").write_text(json.dumps(out, indent=1))
    (OUT / "analysis.txt").write_text(text_report(out))
    print(text_report(out))


if __name__ == "__main__":
    main()
