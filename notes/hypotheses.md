# Pre-registered hypotheses

**Fixed at 2026-12-11T22:11:17Z, after the Phase 2 pilot and before the main run.** The owner approved these values at Checkpoint 2.
Do not edit after the main run starts. The SHA-256 of this file is logged in `notes/run_log.md`.
Evidence for each value: `notes/pilot_report.md`. All tests use main-run data only; pilot data is not pooled in.

Definitions follow design section 3, with two changes approved at the same checkpoint:
- `network_est_ms` is the batch's inference TCP+TLS connect time (median of the start and end baselines).
- Stream-tail time (last token → stream end) is its own span, `stream_tail`.

"Holds" and "fails" are decided per model (M1 gpt-oss-120b at reasoning medium; M2 qwen3.8-max at none) and reported separately.

## H1. Without caching, prefill becomes the largest inference component of a turn after turn N (W1). **N = 10.**
- **Data:** W1, Mode B, colocated, `cache_off` replays (sampled turns).
- **Measure:** per replayed turn, `server_ttft_est − generation_ms`, both from that same request.
- **Holds for a model if** the median of that difference is > 0 at every sampled turn index above 10 (12, 16, 24) with at least 10 task replays at that index. Indices with fewer than 10 are reported but not used.
- Pilot expectation: holds for M2, fails for M1.

## H2. Prompt caching cuts cumulative prefill over a full W1 task by at least X%. **X = 25%.**
- **Data:** W1, Mode B, colocated. `cache_on` replays (every turn) and `cache_off` replays (sampled turns).
- **Measure:** per task, `1 − Σ server_ttft_est(cache_on) / Σ server_ttft_est(cache_off)` over the recording's turns. Unsampled `cache_off` turns are estimated from a per-model linear fit of `cache_off` TTFT on prompt tokens (main-run sampled turns), minus `network_est`.
- **Holds for a model if** the median across tasks is ≥ 25%. The matched sampled-turn comparison (no fit) is reported alongside.
- Pilot expectation: holds for M1, fails for M2.

## H3. Tool execution plus network is at least Y% of end-to-end time (W1). **Y = 10%.**
- **Data:** W1, Mode A, colocated, `cache_on`.
- **Measure:** per run, `(Σ tool_exec + turns × network_est) / task_total`.
- **Holds for a model if** the median across runs is ≥ 10%.
- Pilot expectation: fails for both (tool_exec median 3% M1, 8% M2).

## H4. Doubling decode speed improves median task time by less than Z% in at least two of three workloads. **Z = 25%.**
- **Data:** W1, W2, W3, Mode A, colocated, `cache_on`.
- **Measure:** per run, `0.5 × Σ generation_ms / task_total`; take the median across runs per workload.
- **Holds for a model if** that median is < 25% in at least two workloads.
- Pilot expectation: fails for M1 (30–44%), holds for M2 (19%, 21%, 31%).

## H5. Co-location reduces median task time by at least W ms per turn. **W = 20 ms.** *Allowed to fail.*
- **Data:** all workloads, Mode A, `cache_on`, colocated (RIC1) vs remote (SFO3).
- **Measure:** per workload and model, `(median task_total remote − median task_total colocated) / median turns (colocated)`.
- **Holds for a model if** it is ≥ 20 ms in at least two workloads.
- Not informed by data: the pilot had no remote runs.
