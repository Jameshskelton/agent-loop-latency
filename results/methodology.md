# Methodology

How we measured where time goes in a tool-calling agent loop on DigitalOcean. Every number in the article comes from the data described here. Results are in `results/summary.md`.

## Question and design

We ran three kinds of agent against DigitalOcean Serverless Inference and timed every part of every turn. We wanted to know which part dominates end-to-end task time:
- the model producing tokens;
- the server getting to the first token;
- tool execution;
- the network.

We also tested whether prompt caching, a faster decoder and co-locating the agent with its tools would change that.

Five hypotheses, with numeric thresholds and exact tests, were fixed after a pilot and before the main run (2026-12-11T22:11:17Z). The file's SHA-256 is recorded in the run log. The analysis applies those tests unchanged and reports the pre-registered outcome next to a label that also accounts for confidence intervals and robustness checks.

## Setup

| | |
|---|---|
| Inference | DigitalOcean Serverless Inference, OpenAI-compatible chat completions, streaming, base URL `https://inference.do-ai.run/v1`. The serving region can't be chosen. |
| Models | **M1** `openai-gpt-oss-120b`, reasoning effort `medium`. **M2** `qwen3.8-max`, no reasoning (0 reasoning tokens on every turn). |
| Request settings | temperature 0, top_p 1, `max_completion_tokens` 4096 (includes reasoning), streaming with usage. Tool results capped at 8,000 characters (W2: 20,000). |
| Orchestrator | One Droplet per placement: s-2vcpu-4gb-intel, Ubuntu 24.04 (kernel 6.8), Python 3.12.3. **Colocated:** RIC1, the region that hosts the sandboxes, the knowledge base and the mock API. **Remote:** SFO3. |
| Dates | Main run 2026-12-14 14:43 UTC to 2026-12-17 05:48 UTC, in nine slots at 14:00, 20:00 and 03:00 UTC, three days running. Make-up runs: 2026-12-15 17:29, 2026-12-17 05:45 and 2026-12-17 15:12 UTC. |
| Harness | Custom Python harness (this repository). Every span is timed with a monotonic clock on the orchestrator host; wall-clock UTC is used only for timestamps. The harness code on both Droplets matched the analysed copy byte for byte (md5), apart from host-specific make-up scripts. |

**Asymmetry between the models.** M1 can't turn reasoning off: `none` is rejected. At `low` it often reported actions it never took. In the pilot, it claimed a refund in 12 of 13 refund tasks without calling the tool. So it runs at `medium` and reasons on every turn, while M2 doesn't reason. The comparison is between a reasoning configuration and a non-reasoning one, not a pure speed comparison.

## Workloads

Each workload has 30 fixed tasks.

- **W1 coding agent:**
  - Bug fixes and small features in a fixture repository inside a DigitalOcean Managed Agents Harness Runtime sandbox (`mars-2vcpu-4gb`, RIC1, no egress).
  - Tools: `run_command`, `read_file`, `write_file`, `edit_file`, `list_dir`. Up to 50 turns.
  - Success is checked with hidden tests.
  - Median 45.5 turns (M1) and 32.5 turns (M2).
- **W2 retrieval agent:**
  - Research questions over a snapshot of 245 public DigitalOcean docs pages (2026-12-10).
  - `search` calls a DigitalOcean Knowledge Base retrieve endpoint (BGE-M3 embeddings, section chunking at 500 tokens, hybrid alpha 0.5, k up to 10). `fetch` serves a whole page from the RIC1 HTTP service.
  - Up to 20 turns; median 3–4.
- **W3 ops agent:**
  - Customer-support scenarios against a mock order API (`lookup_customer`, `list_orders`, `get_order`, `check_inventory`, `refund`).
  - The mock adds lognormal latency (median 150 ms, sigma 0.5), so tool time is known.
  - Up to 12 turns; median 4.

Pass rates for included runs:

| | gpt-oss, cached | gpt-oss, uncached | qwen, cached |
|---|---|---|---|
| W1 | 13/60 | 13/60 | 16/60 |
| W2 | 57/60 | 54/60 | 60/60 |
| W3 | 58/60 | 55/60 | 60/60 |

Latency is the outcome, and it is measured the same way whether a task passes or fails.

## What was measured

Every turn is split into these spans:

| Span | From | To |
|---|---|---|
| `orchestration_pre` | turn start | request sent |
| `ttft` | request sent | first streamed token of any kind |
| `reasoning` | first token | first answer or tool-call token |
| `decode` | first answer or tool-call token | last token |
| `stream_tail` | last token | stream closed |
| `tool_parse` | stream closed | tool call validated |
| `tool_exec` | each tool call sent | its result received |
| `orchestration_post` | result received | next turn starts |

Derived values:
- **`generation`** = `reasoning + decode`. A faster decoder speeds up reasoning tokens too.
- **`network_est`** = the batch's median TCP+TLS connect time to the inference host, from 20 probes at the start and end of each batch. It is counted once per turn.
- **`server_ttft_est`** = `ttft − network_est`. Queueing and prefill can't be separated from the client.
- **`tool_network_est`** = the connect time to each tool's host, counted per call. It's an upper bound, because it assumes a fresh connection for every call.

**The network figures are estimates, not per-turn measurements.** The serving region also matters here. From SFO3, the inference hostname resolves to a different, region-local edge address than from RIC1. Connect time changed by under 2 ms between placements, yet time to first token rose by 72–108 ms. So `network_est` captures only the hop to the nearest edge, and it understates the network and routing cost of reaching the model.

Each batch also recorded a minimal-request baseline per endpoint (a 1-token completion; a no-op tool request). If the start and end values differ by more than 20%, the batch is flagged for drift.

## Two execution modes

- **Mode A (live):** the agent runs normally, and every span is timed.
- **Mode B (forced trajectory):** each W1, W2 and W3 task's gpt-oss cached live run is recorded, then replayed turn by turn to both models, with caching on and off. Each replayed request is the recorded conversation up to that turn. This gives identical prompts across conditions, so TTFT can be compared at the same turn and prompt size.
  - With caching on, every turn is replayed.
  - With caching off, sampled turns are replayed: 1, 2, 4, 8, 12, 16, 24 and the last turn.

Caching is controlled with `prompt_cache_key`: one key per task run with caching on, and a new key per request with caching off. No-cache replays reported 0 cached tokens on every turn.

## Run matrix (lean design)

Within each workload and slot, cell order was randomised.

| Cell | Mode A runs per workload |
|---|---|
| Colocated, M1, caching on | 30 tasks × 2 repeats |
| Colocated, M1, caching off | 30 × 2 |
| Colocated, M2, caching on | 30 × 2 |
| Remote, M1, caching on | 30 × 1 |
| Remote, M2, caching on | 30 × 1 |

That's 720 Mode A runs, plus 360 Mode B replays (one per task × model × cache setting).

Lean-design limits:
- Mode A with caching off was run for M1 only, so M2's caching effect comes from replays.
- Remote runs used caching on only.
- Replays were colocated only.
- The secondary sweeps in the original design were not run.

Tasks were split into nine blocks. Each slot ran one block's first repeat and remote runs, plus another block's second repeat, so each task's two repeats fall in different time windows.

## Exclusions and make-ups

Exclusion rules:
- A Mode A run with any errored turn is excluded.
- A Mode B replay with any errored turn is excluded.
- Every exclusion was re-run in the same cell and repeat, logged as a make-up, and inside budget. No failure was dropped.

| What | Count | Cause | Replaced by |
|---|---|---|---|
| Mode A W1 qwen runs | 5 | 4 runs hit HTTP 400 after the API began rejecting `reasoning_effort: "none"` (12-14 about 15:45Z); 1 hit HTTP 500 "no endpoints available" during a qwen outage (12-16 about 17:10Z) | MK1, MK2 |
| Mode A W1 gpt-oss runs | 6 | an empty response stream ended the run (HTTP 200, no content) | MK3 |
| Mode B W1 qwen replays | 4 | HTTP 400 (same API change) | MK1 |

After exclusion, every cell is complete, as listed in the run matrix, with no task/cell/repeat counted twice. In total, 15,353 turns are included.

## Changes during the run

- **qwen effort setting.** After the API change above, qwen requests stopped sending `reasoning_effort`. The owner approved this on 2026-12-14, and all later qwen runs and replays used it. Both versions produced 0 reasoning tokens. Excluding the 29 slot 1 qwen runs that sent `"none"` changes no outcome.
- **Spend caps** were raised from $50 to $55 on 2026-12-15, with owner approval. Final main-run inference spend was $44.51.
- **Off-schedule runs.** Slot 1 started by hand 43 minutes into its window. The make-ups ran outside their original slots, 1–3 days later; the four make-up qwen replays ran about 23 hours after their recordings, not next to them.
- **Truncated recordings.** Four W1 recordings come from runs that ended on an empty stream, so their replays cover fewer turns than the task.

## Statistics

- **The independent unit is the task.** Confidence intervals are 95% clustered-bootstrap intervals with 10,000 resamples. Each resample draws `task_id`s with replacement and keeps all runs and turns of each drawn task.
- **Comparisons between cells** report the difference in medians with its bootstrap CI.
- **No p-values.**
- **n is reported next to every figure.** At W1 turn indices 1, 10 and 30, shares are computed only over runs that reached that turn (n = 60, 60 and 51 for M1; 60, 60 and 38 for M2). A relative-position check (first, middle and last third of each run) uses every run.
- **Counterfactuals** (RQ3) are computed from measured spans: `T' = T − 0.5 × component`.
- **Tail independence** (RQ5) compares observed task-level percentiles with a simulation that sums per-turn durations drawn independently from the pooled distribution, matching each run's turn count. With 60 runs per cell, a p99 is close to the slowest run.

**H2's fit.** The pre-registered test estimates unsampled no-cache turns from a per-model linear fit of TTFT on prompt tokens. For M2 that fit is poor (R² = 0.005), so a Theil–Sen fit and the matched sampled-turn comparison are reported alongside it.

## Robustness checks

Each check reruns H1–H5 on a subset:
- excluding batches whose inference baseline drifted (176 runs, 100 replays);
- excluding batches whose tool baseline drifted (H3);
- excluding make-up runs;
- excluding qwen's slot 1 runs;
- H5 on same-slot, same-task pairs only;
- H1 and H2 without the late make-up replays and the truncated-recording replays;
- H2 with a Theil–Sen fit.

Only qwen H2 changes outcome, under two of them. That's why it is labelled inconclusive.

## Pricing and cost

- **Prices** come from DigitalOcean's published per-token pricing (checked 2026-12-10):
  - gpt-oss-120b: $0.10 per million input tokens and $0.70 per million output tokens. A cached-input price isn't published.
  - qwen3.8-max: $2.00 input, $0.20 cached input and $6.00 output, per million tokens.
- **gpt-oss's cached tokens** are charged at the input rate, so its costs are upper bounds and its caching discount can't be measured.

## Limitations

- **One provider, one inference region**, chosen by the provider, and two placements.
- **Two models with different reasoning behaviour.**
- **Network time is estimated from connect baselines**, and it understates the remote model-hop cost.
- **Queueing and prefill are combined** in `server_ttft_est`. The API returns no server-side timing headers.
- **Three days, nine windows.** Inference drift above 20% within a batch was common (176 of 720 runs), though no outcome depends on it.
- **W1 tasks were hard for both models** (13–16 of 60 passes). Their turn counts reflect agents that often ran to the turn limit or gave up.

## Reproducing

See `README.md`. The analysis is deterministic given `data/main`. The bootstrap seed is fixed (`20261217`), and the RQ5 and chart simulations use seeds 7 and 5.
