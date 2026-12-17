# Where latency goes in a tool-calling agent loop: results summary

**Status: reviewed at Checkpoint 5 (2026-12-17). The owner accepted the proposed labels.**
Generated 2026-12-17 from `results/analysis.json` (`python -m scripts.analyze`, 10,000 clustered-bootstrap resamples) and `python -m scripts.charts`.
Tests are the pre-registered ones in `notes/hypotheses.md` (SHA-256 `05cc7ef5…1990`, unchanged since 2026-12-11).

## Data

- **Main run:** 2026-12-14 to 2026-12-17, 9 time-of-day slots (14:00, 20:00 and 03:00 UTC), plus 3 make-up batches. DigitalOcean Serverless Inference.
  - M1 is `openai-gpt-oss-120b` at reasoning `medium`.
  - M2 is `qwen3.8-max` with no reasoning.
  - The orchestrator ran in RIC1 (colocated) and SFO3 (remote).
- **Mode A (live runs):** 720 runs included, 30 tasks per workload.
  - Every colocated cell has 60 runs (30 tasks × 2 repeats); every remote cell has 30.
  - No task/cell/repeat is counted twice.
  - 11 runs were excluded for turn errors: 6 gpt-oss empty streams and 5 qwen HTTP errors. Each has a completed make-up run in its place.
- **Mode B (replays):** 360 replays included (30 per workload × model × cache). 4 qwen replays from slot 1 were excluded for HTTP 400 errors and replaced by make-ups.
- **Coverage:** 15,353 turns included (11,327 Mode A, 4,026 Mode B), every planned run covered.
- **Drift:** 176 of 720 runs come from batches whose inference baseline drifted more than 20% between start and end. All hypothesis outcomes are unchanged when those runs are excluded (see Robustness).

## Hypotheses

The pre-registered rule decides each outcome on the point estimate. **Label** (accepted at Checkpoint 5) adds one judgment: where the 95% CI crosses the threshold, or a pre-planned robustness check flips the outcome, the label is "inconclusive".

| | Model | Measure (pre-registered) | Result [95% CI] | n | Rule | Label |
|---|---|---|---|---|---|---|
| **H1** prefill > generation after turn 10 (no cache) | gpt-oss | median(server TTFT − generation) at turns 12/16/24 | −4,713 / −3,936 / −6,509 ms | 30/30/29 replays | fails | **Not supported** |
| | qwen | same | +576 / +487 / +592 ms, all CIs > 0 | 30/30/29 | holds | **Supported** |
| **H2** caching cuts cumulative prefill ≥ 25% | gpt-oss | median per-task cut, W1 replays | **40.8%** [34.9, 46.2] | 30 tasks | holds | **Supported** |
| | qwen | same | **25.4%** [22.0, 29.0] | 30 tasks | holds | **Inconclusive** (see note 1) |
| **H3** tools + network ≥ 10% of W1 task time | gpt-oss | median (tool_exec + turns × network_est) / task | **1.7%** [1.5, 2.0] | 60 runs / 30 tasks | fails | **Not supported** |
| | qwen | same | **10.4%** [9.8, 11.4] | 60 / 30 | holds | **Inconclusive** (CI crosses 10%) |
| **H4** 2× decode improves task time < 25% in ≥ 2 of 3 workloads | gpt-oss | median 0.5 × generation / task | W1 45.8%, W2 41.9%, W3 35.5% | 60 runs each | fails (0 of 3) | **Not supported** |
| | qwen | same | W1 29.9%, W2 19.9% [18.1, 22.8], W3 15.3% [14.5, 17.2] | 60 each | holds (2 of 3) | **Supported** |
| **H5** co-location saves ≥ 20 ms per turn in ≥ 2 workloads | gpt-oss | (median remote − median colocated task time) / median turns | W1 +817 [−1,247, +4,746], W2 +380 [−1,308, +2,388], W3 +388 [+94, +585] ms | 60/30 runs each | holds | **Supported**, task-level CIs wide (note 2) |
| | qwen | same | W1 +583 [−232, +1,147], W2 +164 [−42, +540], W3 +146 [+24, +299] ms | 60/30 each | holds | **Supported**, task-level CIs wide (note 2) |

1. **qwen H2.** The point estimate clears 25% by 0.4 points, and the CI runs from 22% to 29%. Two of the pre-planned checks put it below the threshold:
   - the matched sampled-turn comparison: 19.7% [15.7, 23.3];
   - excluding the 4 late make-up replays and the replays of truncated recordings: 24.99%.

   The pre-registered linear fit of no-cache TTFT on prompt tokens fits qwen badly (R² = 0.005), because a few very slow outlier turns dominate it. A Theil–Sen fit gives 19.4% [15.5, 23.4]. For gpt-oss the result is robust: 34–42% in every variant.
2. **H5.** Whole-task medians are noisy, because a task's length and reasoning vary from run to run. The per-turn breakdown (RQ4) is the cleaner evidence. A remote orchestrator adds a median 72–108 ms to time to first token in all six workload × model rows (all CIs above 0), and 89–262 ms to tool time per turn. That's far above 20 ms. Only W3 clears 20 ms at the task level with its CI.

## Findings by research question

**RQ1: where the time goes** (Mode A, colocated, caching on; mean share of task time, 60 runs per cell; chart 1)

| | Median task | Generation (reasoning + decode) | Server TTFT | Tool exec | Network (est.) |
|---|---|---|---|---|---|
| W1 coding, gpt-oss | 472 s, 45.5 turns | 91% (reasoning 71%) | 5.2% | 1.9% | <0.1% |
| W1 coding, qwen | 101 s, 32.5 turns | 60% | 25% | 10.5% | 0.1% |
| W2 retrieval, gpt-oss | 25.8 s, 4 turns | 83% (reasoning 63%) | 11% | 3.7% | 0.1% |
| W2 retrieval, qwen | 5.4 s, 3 turns | 41% | 38% | 17% | 0.2% |
| W3 ops, gpt-oss | 10.3 s, 4 turns | 71% (reasoning 44%) | 20% | 5.2% | 0.1% |
| W3 ops, qwen | 4.6 s, 4 turns | 33% | 51% | 10% | 0.3% |

- **With reasoning on, generation is most of the task.** gpt-oss spends 71–91% of task time generating, most of it reasoning tokens. Its W1 reasoning share rises from 35% of turn 1 to 67% of turns 10 and 30 (n = 60, 60, 51).
- **Without reasoning, waiting for the first token is the biggest cost in short tasks.** qwen's server TTFT is 38% of W2 and 51% of W3 task time, and 59% of W1's turn 1.
- **Stream tail** (last token to stream closed) is 2–5% everywhere. Orchestration overhead is under 0.1%.
- **The relative-position check** (first, middle and last third of each run) agrees with the turn-index view.

**RQ2: TTFT scaling** (Mode B; chart 2)
- With caching off, gpt-oss's median TTFT grows from 462 ms at turn 1 to 878 ms at turn 24 (about 48 ms per 1,000 prompt tokens). With caching on it stays at 400–515 ms.
- Cache hit rates in the cached replays are 72–99% of prompt tokens from turn 2 onward. The no-cache replays had 0 cached tokens, so the no-cache condition held.
- qwen's TTFT rises in both conditions, from 600 to 749 ms cached and from 693 to 926 ms uncached.

**RQ3: what would a faster provider buy?** (k = 0.5 counterfactual on measured spans; chart 3)
- **gpt-oss:** 2× faster decode would cut median task time by 46% (W1), 42% (W2) and 36% (W3). 2× faster server TTFT would cut 2–10%. Half the tool latency would cut 1–2%.
- **qwen:** 2× decode would cut 30%, 20% and 15%. 2× server TTFT would cut 13%, 19% and 26%, so for short qwen tasks a faster TTFT matters more than faster decoding.
- **Observed generation speed:** gpt-oss 55 tokens/s, qwen 151 tokens/s (median per turn).
- **Caching on gpt-oss:** caching cuts cumulative prefill by 41% (H2) but leaves gpt-oss's median W1 task time about the same: 472 s cached against 474 s uncached. Prefill is only 5–8% of its task time.

**RQ4: placement** (chart 6)
- **Model hop:** a remote orchestrator adds a median 72–108 ms to time to first token per call.
- **Tool hop:** it adds 147–182 ms to tool time per turn in W1 and W3, and 89–262 ms in W2 (wider CIs).
- **Network estimate gap:** the connect-time network estimate barely moves (+1.4 to +1.9 ms), because SFO3 resolves the inference hostname to a different, region-local edge address than RIC1 does. Most of the extra TTFT happens behind that edge, so the network estimate underestimates the real network and routing cost of the model hop.

**RQ5: tails** (chart 5)
- **gpt-oss, W1:** slow turns cluster within runs. Its observed task-level p95 and p99 are 1.7× an independent-turns simulation (1,243 s against 741 s at p95, 1,381 s against 811 s at p99). Only 20% of runs contain a turn above the per-turn p99, where independence predicts 34%.
- **qwen, W1:** no clustering (observed p99 180 s against simulated 178 s).
- **W2 and W3:** close to independent for both models.
- **Sample size:** p99 from 60 runs is close to the slowest run, so read these as directional.

**Cost per task** (median, colocated, caching on)
- **W1:** gpt-oss $0.062, qwen $0.189.
- **W2:** $0.0027 and $0.0147. **W3:** $0.0005 and $0.0047.
- **Caching discount not measurable for gpt-oss:** its cached-input price isn't published, so cached tokens are charged at the full input rate (an upper bound). That's why gpt-oss's cached runs don't show as cheaper ($0.062 cached against $0.057 uncached in W1).

## Robustness

Each check reran H1–H5 on a subset. Outcomes are unchanged unless noted.

| Check | What it removes | Change |
|---|---|---|
| Inference-drift-flagged batches excluded | 176 runs / 100 replays | none |
| Make-up runs excluded | 11 runs | none |
| qwen slot 1 runs excluded (sent `reasoning_effort: "none"`; later runs omitted the field) | 29 runs | none |
| Tool-drift-flagged batches excluded (H3) | 20 runs | none |
| H5 on repeat 1 only, same slot and tasks as remote | 30 colocated runs per cell | none |
| Late make-up replays and replays of truncated recordings excluded (H1/H2) | 20 replays | **qwen H2: 25.4% → 24.99% (fails)** |
| Theil–Sen fit in place of the linear fit (H2) | n/a | **qwen H2: 19.4% (fails)**; gpt-oss 35.6% |

## Caveats for the methodology

- **The two models differ in more than speed.** M1 reasons on every turn (`medium`) and M2 doesn't. That shapes every model comparison.
- **The network estimate is a TCP+TLS connect time to the nearest edge, not a per-turn measurement.** RQ4 shows it misses most of the remote model-hop cost.
- **Mode A without caching ran for gpt-oss only.** qwen's caching effect comes from replays only.
- **The qwen request changed during the run.** It sent `reasoning_effort: "none"` until about 15:45Z on 12-14 and omitted the field afterwards, after the API began rejecting `"none"`. Both versions produced 0 reasoning tokens, and excluding the slot 1 qwen runs changes nothing.
- **Off-schedule runs:** slot 1 started 43 minutes late, and the make-ups ran outside their original slots, 1–3 days later.
- **Truncated recordings:** four replay recordings come from runs that ended on an empty stream, so those replays are shorter than the task.
- **W1 pass rates are low for some tasks.** Latency is measured the same way whether the hidden tests pass or fail.

## Charts

All in `results/charts/`, as SVG, PNG and a CSV data table:
1. `1_w1_turn_shares`: where W1 turn time goes at turns 1, 10 and 30.
2. `2_ttft_vs_turn`: TTFT by turn index, caching on and off.
3. `3_sensitivity`: 2× decode, 2× server TTFT and half tool time.
4. `4_w3_waterfall`: one median W3 task, span by span.
5. `5_tail_compounding`: observed against independent p99 as turns accumulate.
6. `6_placement`: extra time per turn from a remote orchestrator, model hop and tool hop.

## Other deliverables

- `results/methodology.md`
- `notes/article_inputs.md`, listing the claims the data supports and doesn't support
- the public `README.md`

The secondary sweeps (Phase 4: S1–S4) were not run under the lean design.
