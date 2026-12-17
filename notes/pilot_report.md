# Phase 2 pilot report (Checkpoint 2)

Run 2026-12-11, 17:28–21:10 UTC, Droplet `alp-orch-ric1` (RIC1, colocated). Lean design (design doc revision 4).
Raw figures: `data/pilot_report.txt`, from `python -m scripts.pilot_report`. Data: `data/pilot_w3`, `data/pilot_w2`, `data/pilot_w1`, `data/recordings`, `data/pilot.log`.

## Completed

- 75 Mode A runs (W3 30, W2 15, W1 30) and 100 Mode B replays (W3 40, W2 20, W1 40). Nothing was missing or skipped.
- **Spend: $5.93** (estimate $8.69, cap $10.87). The smoke test added $0.35.
- 0 API or harness errors across 2,414 turns (1,222 Mode A, 1,192 replay). No replay gap was flagged; the largest gap was 1.86 s, against a 60 s rule.
- Teardown: the Droplet and firewall were destroyed after the checksums matched. No `alp-w1-*` sandboxes or configs remain. The KB and its cluster are kept for the main run.

## Results by cell (Mode A, colocated, R = 1)

| Workload | Cell | n | Pass | Median turns | Median task time (s) | p95 task time (s) | cv | Median TTFT (ms) | $/task |
|---|---|---|---|---|---|---|---|---|---|
| W3 | M1 cache_on | 10 | 10/10 | 4 | 6.4 | 11.1 | 0.41 | 398 | 0.0005 |
| W3 | M1 cache_off | 10 | 10/10 | 4 | 6.7 | 10.8 | 0.41 | 442 | 0.0005 |
| W3 | M2 cache_on | 10 | 10/10 | 3.5 | 5.5 | 7.3 | 0.31 | 677 | 0.0042 |
| W2 | M1 cache_on | 5 | 5/5 | 3 | 13.3 | 21.2 | 0.38 | 531 | 0.0021 |
| W2 | M1 cache_off | 5 | 5/5 | 5 | 17.2 | 33.4 | 0.50 | 635 | 0.0043 |
| W2 | M2 cache_on | 5 | 5/5 | 2 | 5.8 | 6.1 | 0.16 | 872 | 0.0109 |
| W1 | M1 cache_on | 10 | 4/10 | 43.5 | 304 | 508 | 0.44 | 445 | 0.048 |
| W1 | M1 cache_off | 10 | 6/10 | 38.5 | 256 | 409 | 0.42 | 772 | 0.042 |
| W1 | M2 cache_on | 10 | 6/10 | 28 | 111 | 173 | 0.31 | 818 | 0.148 |

- **cv** is the between-task spread (R = 1, so run-to-run noise can't be separated from it).
- **p95 precision can't be estimated** from 5–10 tasks at R = 1: a bootstrap interval collapses to the pool maximum. I'm not proposing an R change on this evidence.
- **W1 model errors:** gpt-oss made invalid tool calls on 13–21% of turns, most often calling a `search` tool that doesn't exist (67 times). Qwen made none. Three gpt-oss runs hit the 50-turn limit. These are logged as designed, not dropped.
- **W1 turn-30 coverage:** M1 cache_on 8/10, M1 cache_off 6/10, M2 cache_on 5/10 runs reached turn 30. At 30 tasks × R = 2, that projects to about 30–48 runs per cell at turn 30 [extrapolated].

## Divergence (Mode B)

These are the shares of replayed turns that made the same tool calls as the recording:

| Workload | M1 cache_on | M1 cache_off | M2 cache_on | M2 cache_off |
|---|---|---|---|---|
| W3 | 95% | 90% | 66% | 66% |
| W2 | 59% | 47% | 12% | 12% |
| W1 | 49% | 68% | 16% | 24% |

Divergence doesn't affect prefill, because the recorded history is sent either way. It does mean a replay's `generation_ms` measures a different output from the one recorded, so generation is taken from Mode A, as the design already specifies.

## Do the sampled turns fit the curve?

- **M1:** yes. The W1 M1 cache_off fit from sampled replay turns gives 46 ms per 1k prompt tokens, R² 0.59 (80 turns, up to 17.8k tokens). Against all 375 M1 Mode A cache_off turns, it **over-predicts by a median of 100 ms** (observed median 772 ms). The slope matches; the offset is a level shift.
- **Likely cause of the offset:** replays ran 19:40–21:09, after the Mode A runs (17:50–19:05), and in the same batch the qwen baseline drifted 36% (flagged). This is a time-of-day offset between modes, not a sampling problem.
- **M2:** the fit is noisy (R² 0.18). Qwen's TTFT varies far more than its dependence on prompt length.

## Hypothesis indicators and proposed thresholds

All indicators below are from the colocated pilot. Network_est uses connect time (about 3.4 ms); see decision 4 below.

| Hypothesis | What the pilot shows | Proposed value | Pilot predicts |
|---|---|---|---|
| **H1** prefill largest after turn N (W1, cache_off) | M1: server_ttft_est exceeds generation at turn 1 in 7/10 runs, but only 1/10 at turn 12 and 0/10 from turn 16. M1's reasoning grows faster than prefill. M2 (no reasoning): 9/10 at turn 12, 6/10 at turn 24. | **N = 10** | holds for M2, fails for M1 |
| **H2** caching cuts cumulative prefill by ≥ X% (W1) | M1: median 38.5% (range 23–51%, n = 10). M2: median 8.2% (range −50% to +22%). The cache_off side is estimated from the fit, because its turns are sampled. | **X = 25%** | holds for M1, fails for M2 |
| **H3** tool exec + network ≥ Y% of task time (W1) | tool_exec median share: 2.8% (M1 cache_on), 3.1% (M1 cache_off), 7.9% (M2). Colocated inference network is negligible (about 3 ms connect). | **Y = 10%** | fails: inference dominates |
| **H4** 2× decode improves median task time by < Z% in ≥ 2 of 3 workloads | Halving generation_ms cuts M1 by 30% (W3), 39% (W2), 44% (W1), and M2 by 19%, 21%, 31%. | **Z = 25%** | fails for M1; holds for M2 (W3, W2) |
| **H5** co-location saves ≥ W ms per turn | **No remote data in the pilot**, which was colocated only. | **W = 20 ms**: not from data. RIC1 to SFO3 is cross-country, and each turn makes at least one inference round trip. | unknown |

H4's original framing expected faster decode to matter little. The pilot says the opposite for a reasoning model, because generation (reasoning + decode) is the largest component. The article should say this whichever way the main run lands.

## Main-run budget [extrapolated from pilot averages]

| | Pilot-based | Conservative |
|---|---|---|
| W1 (Mode A + B) | $29.08 | $29.08 |
| W2 | $3.24 | $10.67 |
| W3 | $0.86 | $0.86 |
| **Main run** | **$33.18** | **$40.61** |

- **Conservative W2:** the 5 pilot tasks are cheaper than the full suite. On an earlier 30-task W2 run, qwen cost 1.3× the 5-task subset, and with the 20,000-char cap some tasks are very long (w2-30 used 252k prompt tokens). So this column applies 1.5× to W2 Mode A and keeps the earlier full-suite W2 replay estimate of $8.51.
- Remote cells are priced at the colocated per-task cost (same tokens).
- gpt-oss cached tokens are charged at the input rate, an upper bound because the cached rate is unpublished.
- W1 tasks 11–30 aren't in the pilot.
- **Experiment total, projected:** smoke $0.35 + pilot $5.93 + main run $33–41 = **about $39–47**, against the $60 approved. I'd put a spend cap of $50 on the main run.

## Decisions for the owner

1. **Budget:** approve the main run at $33–41 expected, with a spend cap of $50.
2. **Thresholds:** approve N = 10, X = 25%, Y = 10%, Z = 25%, W = 20 ms. These go into `notes/hypotheses.md` with a timestamp before the main run. Alternative for W: a 10-minute SFO3 Droplet probe (about $0.01) to measure RIC1↔SFO3 round-trip time before fixing W.
3. **`tool_parse` includes the stream tail.** The span runs from the last streamed token to "all calls parsed", so it also counts the finish/usage chunks, `[DONE]` and draining the connection. Medians are 62–134 ms per turn, with p95 up to 655 ms (W1 M1). That's real latency, but it isn't parsing.
   - **Proposed:** add a `stream_tail` span (last token → stream end) and keep `tool_parse` for parsing only.
   - This changes the harness, so it needs approval. The pilot data can't be split after the fact.
4. **`network_est` definition.** The harness's `baseline_rtt_ms` for inference is the 1-token request time (about 290 ms gpt-oss, about 340 ms qwen), which includes server work. Subtracting it from TTFT would push server_ttft_est near zero on short prompts.
   - **Proposed:** network_est = TCP+TLS connect time (one TCP plus one TLS 1.3 round trip). The 1-token time would be reported separately as "minimum server turnaround".
   - Colocated, this barely matters (3.4 ms). Remote, it matters.
5. **Mode B runs after Mode A** in every batch, which caused the time-of-day offset in the fit check above.
   - **Proposed:** interleave per task (Mode A cells for a task, then its replays) in the main run.
   - This is also a harness change, and it doesn't change cost.
