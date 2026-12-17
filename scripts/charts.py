"""The six charts of design section 12, from results/analysis.json and data/main. SVG + PNG + a CSV table per chart
(the table is the accessible view of each chart). Titles are computed from the data so they state the finding.

  python -m scripts.charts
"""
from __future__ import annotations

import csv
import json
import statistics as st
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from scripts.analyze import Data, MAIN, jl

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/charts"
A = json.loads((ROOT / "results/analysis.json").read_text())

# reference palette (dataviz skill, validated: adjacent CVD dE >= 11.8, normal-vision >= 20.5 on white)
C = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
MODEL_NAME = {"M1": "gpt-oss-120b (reasoning medium)", "M2": "qwen3.8-max (no reasoning)"}
FOOT = ("DigitalOcean Serverless Inference, main run 2026-12-14 to 12-17, orchestrator in RIC1 (remote: SFO3). "
        "Network time is estimated from TCP+TLS connect baselines, not measured per turn.")

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
                     "figure.facecolor": "white", "axes.facecolor": "white", "legend.frameon": False})


def finalize(fig, ttl, sub, handles=None, ncol=5, foot=FOOT):
    """Place title, subtitle, optional legend row above the plots and the footnote below, measured from the drawn axes."""
    import textwrap
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    inv = fig.transFigure.inverted()
    boxes = [inv.transform_bbox(ax.get_tightbbox(r)) for ax in fig.axes]
    top, bottom = max(b.y1 for b in boxes), min(b.y0 for b in boxes)
    h = fig.get_figheight()
    y = top + 0.08 / h
    if handles:
        leg = fig.legend(*handles, loc="lower left", bbox_to_anchor=(0.01, y), ncol=ncol, fontsize=9, handlelength=2.5)
        fig.canvas.draw()
        y = inv.transform_bbox(leg.get_window_extent(r)).y1 + 0.06 / h
    fig.text(0.01, y, sub, ha="left", va="bottom", fontsize=9.5, color=INK2)
    fig.text(0.01, y + 0.24 / h, textwrap.fill(ttl, 105), ha="left", va="bottom", fontsize=13, fontweight="bold", color=INK)
    fig.text(0.01, bottom - 0.1 / h, textwrap.fill(foot, 190), ha="left", va="top", fontsize=7, color=INK2)


def save(fig, name, rows, header):
    OUT.mkdir(parents=True, exist_ok=True)
    for ext in ("svg", "png"):
        fig.savefig(OUT / f"{name}.{ext}", dpi=200 if ext == "png" else None, bbox_inches="tight", pad_inches=0.15)
    plt.close(fig)
    with open(OUT / f"{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print("wrote", name)


# 1 ---------------------------------------------------------------------------------------------------------------
def chart1():
    comps = [("server_ttft_est", "Server TTFT (queue + prefill)"), ("reasoning", "Reasoning"), ("decode", "Answer decode"),
             ("stream_tail", "Stream tail"), ("tool_exec", "Tool execution")]
    idx = A["rq1_turn_index_shares"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.6), gridspec_kw={"wspace": 0.42})
    rows = []
    for ax, m in zip(axes, ("M1", "M2")):
        cell = idx[f"W1 {m} cache_on"]
        ys = ["1", "10", "30"]
        left = np.zeros(3)
        for i, (k, lab) in enumerate(comps):
            vals = []
            for t in ys:
                x = cell[t]
                v = x["tool_network_est"] + x["tool_exec_rest"] if k == "tool_exec" else x[k]
                vals.append(v)
            vals = np.array(vals)
            ax.barh(range(3), vals, left=left, color=C[i], height=0.62, edgecolor="white", linewidth=2, label=lab)
            for j, v in enumerate(vals):
                if v >= 0.08:
                    ax.text(left[j] + v / 2, j, f"{v:.0%}", ha="center", va="center", fontsize=9, color="white", fontweight="bold")
            left += vals
            for t, v in zip(ys, vals):
                rows.append([m, t, cell[t]["n_runs"], k, round(v, 4)])
        ax.set_yticks(range(3), [f"Turn {t}  (n={cell[t]['n_runs']})" for t in ys])
        ax.invert_yaxis()
        ax.set_xlim(0, 1)
        ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
        ax.set_title(MODEL_NAME[m], loc="left", fontsize=10.5, color=INK)
        ax.grid(axis="y", visible=False)
    r30 = idx["W1 M1 cache_on"]["30"]["reasoning"]
    p1 = idx["W1 M2 cache_on"]["1"]["server_ttft_est"]
    finalize(fig, f"By turn 30, reasoning takes {r30:.0%} of every gpt-oss turn; without reasoning, qwen spends {p1:.0%} of turn 1 waiting for the first token",
             "Coding agent (W1), share of each turn's time by component. Mode A, colocated, prompt caching on; mean over runs that reached the turn.",
             axes[0].get_legend_handles_labels(), 5, FOOT + " Network (<1%), tool parsing and orchestration (<1%) omitted from the bars.")
    save(fig, "1_w1_turn_shares", rows, ["model", "turn", "n_runs", "component", "mean_share_of_turn"])


# 2 ---------------------------------------------------------------------------------------------------------------
def chart2():
    cur = A["rq2_scaling"]["curves"]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    rows = []
    idxs = [1, 2, 4, 8, 12, 16, 24]
    for ci, m in enumerate(("M1", "M2")):
        for cache, ls in (("cache_on", "-"), ("cache_off", "--")):
            d = cur[f"W1 {m} {cache}"]
            xs = [i for i in idxs if str(i) in d and d[str(i)]["n"] >= 10]
            ys = [d[str(i)]["ttft_ms"] for i in xs]
            ax.plot(xs, ys, ls, color=C[ci], lw=2, marker="o", ms=6, mec="white", mew=2,
                    label=f"{MODEL_NAME[m].split(' (')[0]}, caching {'on' if cache == 'cache_on' else 'off'}")
            ax.text(xs[-1] + 0.4, ys[-1], f"{ys[-1]:,.0f} ms", va="center", fontsize=8.5, color=INK)
            for x in xs:
                rows.append([m, cache, x, d[str(x)]["n"], d[str(x)]["ttft_ms"], d[str(x)]["prompt_tokens"]])
    ax.set_xticks(idxs)
    ax.set_xlabel("Turn index (W1 replays; the same recorded conversations sent to each model)")
    ax.set_ylabel("Median time to first token (ms)")
    ax.set_ylim(0, None)
    ax.set_xlim(0, 27)
    on, off = cur["W1 M1 cache_on"]["24"]["ttft_ms"], cur["W1 M1 cache_off"]["24"]["ttft_ms"]
    ax.legend(loc="lower right", fontsize=9, handlelength=3.5)
    finalize(fig, f"Without caching, gpt-oss's time to first token reaches {off / on:.1f}x the cached value by turn 24; with caching it stays near {on:.0f} ms",
             "Coding agent (W1), Mode B forced-trajectory replays, colocated (RIC1). Caching off sends only sampled turns.",
             foot=FOOT + " n = 30 replays per point (29 at turn 24).")
    save(fig, "2_ttft_vs_turn", rows, ["model", "cache", "turn", "n_replays", "median_ttft_ms", "median_prompt_tokens"])


# 3 ---------------------------------------------------------------------------------------------------------------
def chart3():
    r = A["rq3_counterfactual_k0.5"]
    comps = [("generation", "2x faster decode (reasoning + answer)"), ("server_ttft_est", "2x faster server TTFT"),
             ("tool_exec", "Half the tool latency")]
    wl = {"W1": "Coding (W1)", "W2": "Retrieval (W2)", "W3": "Ops (W3)"}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    rows = []
    for ax, m in zip(axes, ("M1", "M2")):
        x = np.arange(3)
        for i, (k, lab) in enumerate(comps):
            vals = [r[f"{w} {m}"][k]["median_pct_cut"] for w in wl]
            cis = [r[f"{w} {m}"][k]["ci"] for w in wl]
            ax.bar(x + (i - 1) * 0.26, vals, 0.24, color=C[i], label=lab, edgecolor="white", linewidth=2)
            ax.errorbar(x + (i - 1) * 0.26, vals, yerr=[[v - c[0] for v, c in zip(vals, cis)], [c[1] - v for v, c in zip(vals, cis)]],
                        fmt="none", ecolor=INK2, elinewidth=1, capsize=2)
            for xi, v in zip(x + (i - 1) * 0.26, vals):
                ax.text(xi, v + 0.012, f"{v:.0%}", ha="center", fontsize=8, color=INK)
            for w, v, c in zip(wl, vals, cis):
                rows.append([m, w, k, v, c[0], c[1], r[f"{w} {m}"]["n_runs"]])
        ax.set_xticks(x, list(wl.values()))
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
        ax.set_title(MODEL_NAME[m], loc="left", fontsize=10.5, color=INK)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("Median cut in task time")
    g = r["W1 M1"]["generation"]["median_pct_cut"]
    t = r["W1 M1"]["tool_exec"]["median_pct_cut"]
    finalize(fig, f"Faster decoding is the lever: 2x decode would cut gpt-oss coding tasks by {g:.0%}; halving tool time, by {t:.1%}",
             "Counterfactual from measured spans, T' = T - 0.5 x component. Mode A, colocated, caching on; 60 runs (30 tasks) per bar; 95% clustered-bootstrap CIs.",
             axes[0].get_legend_handles_labels(), 3)
    save(fig, "3_sensitivity", rows, ["model", "workload", "component", "median_pct_cut", "ci_lo", "ci_hi", "n_runs"])


# 4 ---------------------------------------------------------------------------------------------------------------
def chart4(D: Data):
    rs = [r for r in D.runs if r["w"] == "W3" and r["model"] == "M1" and r["cache"] == "cache_on" and r["placement"] == "colocated"]
    medv = st.median(r["task_total"] for r in rs)
    run = min(rs, key=lambda r: abs(r["task_total"] - medv))
    spans = []
    for d in MAIN.iterdir():
        if d.is_dir() and d.name.endswith(("w3_rep1", "w3_rep2")):
            spans += [s for s in jl(d / "spans.jsonl") if s["run_id"] == run["run_id"]]
    spans.sort(key=lambda s: s["start_ns"])
    t0 = spans[0]["start_ns"]
    kind = {"ttft": (0, "Time to first token"), "reasoning": (1, "Reasoning"), "decode": (2, "Answer decode"),
            "stream_tail": (3, "Stream tail"), "tool_exec": (4, "Tool execution")}
    fig, ax = plt.subplots(figsize=(11, 3.2))
    rows, seen = [], set()
    for s in spans:
        x0, w = (s["start_ns"] - t0) / 1e9, s["duration_ms"] / 1000
        rows.append([s["turn"], s["span"], round(x0, 4), round(w, 4)])
        if s["span"] not in kind:
            continue
        ci, lab = kind[s["span"]]
        ax.barh(s["turn"], w, left=x0, height=0.6, color=C[ci], label=lab if lab not in seen else None)
        seen.add(lab)
        if s["span"] == "tool_exec":
            ax.text(x0 + w + 0.08, s["turn"], (s.get("attrs") or {}).get("tool_name", ""), va="center", fontsize=7.5, color=INK2)
    ax.invert_yaxis()
    ax.set_yticks(range(1, run["turns"] + 1), [f"Turn {i}" for i in range(1, run["turns"] + 1)])
    ax.set_xlabel("Seconds since task start")
    ax.grid(axis="y", visible=False)
    tot = run["tot"]
    finalize(fig, f"In a typical ops task, gpt-oss spends {tot['reasoning'] / run['task_total']:.0%} of {run['task_total'] / 1000:.1f} s reasoning and "
               f"{tot['_tool_exec'] / run['task_total']:.0%} calling tools",
             f"One W3 task ({run['task_id']}, the run closest to the median of 60), Mode A, colocated, caching on. Each bar is one span.",
             ax.get_legend_handles_labels(), 5, FOOT + f" Run {run['run_id'][:8]}; mock order API with lognormal latency (median 150 ms).")
    save(fig, "4_w3_waterfall", rows, ["turn", "span", "start_s", "duration_s"])


# 5 ---------------------------------------------------------------------------------------------------------------
def chart5(D: Data):
    rng = np.random.default_rng(5)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    rows = []
    notes = {}
    for ax, m in zip(axes, ("M1", "M2")):
        rs = [r for r in D.runs if r["w"] == "W1" and r["model"] == m and r["cache"] == "cache_on" and r["placement"] == "colocated"]
        durs = np.array([p["_dur"] for r in rs for p in r["per_turn"]])
        p99_turn = np.percentile(durs, 99) / 1000
        ks = list(range(1, 51, 1))
        obs, sim, ns = [], [], []
        for k in ks:
            cum = [sum(p["_dur"] for p in r["per_turn"][:k]) for r in rs if r["turns"] >= k]
            if len(cum) < 20:
                break
            obs.append(np.percentile(cum, 99) / 1000)
            s = rng.choice(durs, (4000, k)).sum(axis=1)
            sim.append(np.percentile(s, 99) / 1000)
            ns.append(len(cum))
            rows.append([m, k, len(cum), round(obs[-1], 2), round(sim[-1], 2), round(p99_turn, 2)])
        kk = ks[:len(obs)]
        ax.plot(kk, obs, color=C[0], lw=2, label="Observed p99 of elapsed time")
        ax.plot(kk, sim, "--", color=C[1], lw=2, label="If turns were independent (simulated)")
        ax.axhline(p99_turn, color=INK2, lw=1, ls=":")
        ax.text(kk[0] + 0.5, p99_turn * 1.03, f"single-turn p99 {p99_turn:.0f} s", fontsize=8, color=INK2)
        ax.text(kk[-1] + 0.5, obs[-1], f"{obs[-1]:.0f} s", fontsize=8.5, va="center", color=INK)
        ax.text(kk[-1] + 0.5, sim[-1], f"{sim[-1]:.0f} s", fontsize=8.5, va="center", color=INK)
        ax.set_title(MODEL_NAME[m] + f"  (n falls from {ns[0]} to {ns[-1]} runs)", loc="left", fontsize=10, color=INK)
        ax.set_xlabel("Turns completed")
        ax.set_ylim(0, None)
        notes[m] = (obs[-1], sim[-1], kk[-1])
    axes[0].set_ylabel("Elapsed time, p99 across runs (s)")
    o, s_, k = notes["M1"]
    o2, s2, k2 = notes["M2"]
    finalize(fig, f"Slow gpt-oss turns cluster in the same tasks (p99 after {k} turns is {o / s_:.1f}x the independent prediction); qwen's do not ({o2 / s2:.1f}x)",
             "Coding agent (W1), Mode A, colocated, caching on. p99 over runs that reached each turn; with 20-60 runs, p99 is close to the slowest run.",
             axes[0].get_legend_handles_labels(), 2)
    save(fig, "5_tail_compounding", rows, ["model", "turns_completed", "n_runs", "observed_p99_s", "independent_sim_p99_s", "per_turn_p99_s"])


# 6 ---------------------------------------------------------------------------------------------------------------
def chart6():
    r = A["rq4_placement"]
    labels, model_turn, tool_turn, rows = [], [], [], []
    for w in ("W1", "W2", "W3"):
        for m in ("M1", "M2"):
            x = r[f"{w} {m}"]["per_turn_median_ms"]
            labels.append(f"{w}  {MODEL_NAME[m].split(' (')[0]}")
            model_turn.append(x["ttft"]["diff"])
            tool_turn.append(x["tool_exec"]["diff"])
            rows.append([w, m, x["ttft"]["diff"], x["ttft"].get("diff_ci"), x["tool_exec"]["diff"], x["tool_exec"].get("diff_ci"),
                         x["network_est"]["diff"], x["tool_network_est"]["diff"]])
    fig, ax = plt.subplots(figsize=(9.5, 4.2))
    y = np.arange(len(labels))
    ax.barh(y - 0.18, model_turn, 0.34, color=C[0], label="Model hop: time to first token")
    ax.barh(y + 0.18, tool_turn, 0.34, color=C[1], label="Tool hop: tool execution")
    for yi, a, b in zip(y, model_turn, tool_turn):
        ax.text(a + 4, yi - 0.18, f"+{a:.0f} ms", va="center", fontsize=8.5, color=INK)
        ax.text(b + 4, yi + 0.18, f"+{b:.0f} ms", va="center", fontsize=8.5, color=INK)
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.set_xlabel("Extra median time per turn when the orchestrator runs in SFO3 instead of RIC1 (ms)")
    ax.grid(axis="y", visible=False)
    lo, hi = min(model_turn), max(model_turn)
    tlo, thi = min(tool_turn), max(tool_turn)
    finalize(fig, f"Running the agent away from its model and tools adds a median {lo:.0f}-{hi:.0f} ms to each model call and {tlo:.0f}-{thi:.0f} ms to each turn's tool time",
             "Per-turn medians, remote (SFO3) minus colocated (RIC1). Mode A, caching on; 60 colocated and 30 remote runs per row.",
             ax.get_legend_handles_labels(), 2,
             FOOT + " TCP connect to inference differs by under 2 ms (SFO3 resolves a local endpoint), so the TTFT gap is not visible in the network estimate."
             " Tool time is per turn (a turn can make several calls).")
    save(fig, "6_placement", rows, ["workload", "model", "ttft_diff_ms", "ttft_ci", "tool_exec_diff_ms", "tool_exec_ci",
                                     "network_est_diff_ms", "tool_network_est_diff_ms"])


def main():
    D = Data()
    chart1()
    chart2()
    chart3()
    chart4(D)
    chart5(D)
    chart6()


if __name__ == "__main__":
    main()
