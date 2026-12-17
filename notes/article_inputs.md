# Article inputs: what the data supports and what it doesn't

Every number here comes from `results/summary.md` and `results/analysis.json` (generated 2026-12-17, labels accepted at Checkpoint 5). Methods and caveats are in `results/methodology.md`. If a sentence in the article isn't backed by something below, it needs a new check before publication.

Shorthand:
- **gpt-oss** = `openai-gpt-oss-120b`, reasoning `medium`.
- **qwen** = `qwen3.8-max`, no reasoning.
- **W1** coding agent, **W2** retrieval agent, **W3** ops agent.
- Colocated = RIC1, with caching on, unless stated.

## Claims the data supports

### 1. With a reasoning model, generation is most of the task
- gpt-oss spends **91% / 83% / 71%** of task time generating (reasoning + decode) in W1 / W2 / W3. Mean share, 60 runs per cell.
- Reasoning alone is **71% / 63% / 44%**.
- In W1, reasoning's share of a turn rises from **35% at turn 1 to 67% at turns 10 and 30** (n = 60, 60, 51).
- Safe phrasing: "With reasoning on, the model thinking is most of where the time goes."

### 2. Without reasoning, waiting for the first token is the biggest cost in short tasks
- qwen's server-side TTFT (TTFT minus estimated network) is **38% of W2** and **51% of W3** task time, and 25% of W1.
- It is 59% of W1's first turn.
- In a k = 0.5 counterfactual, halving qwen's server TTFT cuts median task time by **13% / 19% / 26%**, against 30% / 20% / 15% for halving decode time. For the shortest qwen tasks (W3), a faster first token is worth more than faster decoding.

### 3. A faster decoder is the biggest lever for a reasoning model
- Halving gpt-oss's generation time would cut median task time by **46% (W1), 42% (W2), 36% (W3)**.
- Halving server TTFT would cut 2–10%. Halving tool time would cut 1–2%.
- These are counterfactuals computed from measured spans, not measurements of a faster provider. Say "would cut", not "cuts".
- Observed median generation speed per turn: **55 tokens/s for gpt-oss, 151 for qwen**.

### 4. Prompt caching cuts prefill, and how much the task speeds up depends on the model
- **Prefill cut:** caching cuts cumulative W1 prefill by **40.8% [34.9, 46.2]** for gpt-oss. This holds under every robustness variant (34–42%).
- **Task time:** for gpt-oss it barely moves, **472 s cached against 474 s uncached** (median W1), because prefill is only 5–8% of its task time.
- **TTFT:**
  - Without caching, gpt-oss's median TTFT grows from **462 ms at turn 1 to 878 ms at turn 24**, about 48 ms per 1,000 prompt tokens.
  - With caching it stays at 400–515 ms.
  - From turn 2 onward, 72–99% of prompt tokens come from cache.
- Safe phrasing: "Caching makes a measurable cut in time to first token. If the model is reasoning, though, you won't feel it in end-to-end task time."

### 5. For a non-reasoning model, prefill overtakes generation in long contexts
- For qwen with caching off, median (server TTFT − generation) at turns 12 / 16 / 24 is **+576 / +487 / +592 ms**, all CIs above 0 (H1 supported).
- For gpt-oss it's the reverse: −4,713 / −3,936 / −6,509 ms. Reasoning output outweighs prefill at every turn (H1 not supported).

### 6. Tools and network are a small share with a reasoning model
- Tool execution plus estimated network is **1.7% [1.5, 2.0]** of gpt-oss W1 task time (H3 not supported).
- Tool execution alone is 1.9% / 3.7% / 5.2% of gpt-oss task time across W1 / W2 / W3.
- For qwen, tool execution is 10.5% / 17% / 10%. Tool time is more visible when the model is fast.

### 7. Where the orchestrator runs matters, per call
- Running the orchestrator in another region (SFO3 against RIC1) adds a median **72–108 ms to time to first token** in every workload × model row, all CIs above 0.
- It also adds **147–182 ms to tool time per turn** in W1 and W3, and 89–262 ms in W2.
- That's per turn, so it adds up over a 30–45-turn coding task.
- Whole-task medians are noisy. The pre-registered task-level test passes (H5 supported for both models), but only W3 clears 20 ms per turn with its CI. Lead with the per-turn numbers.

### 8. Slow turns cluster within runs for the reasoning model on long tasks
- For gpt-oss W1, observed task-level p95 is **1,243 s against 741 s** from an independent-turns simulation, about 1.7×.
- Only 20% of runs contain a turn above the per-turn p99, where independence predicts 34%. Slow turns bunch up in the same runs.
- qwen W1 shows no clustering (p99 180 s against 178 s). W2 and W3 are close to independent for both models.
- Report this as a direction (see "doesn't support", item 6).

### 9. Context numbers
- **Median task time:** W1 472 s (gpt-oss) against 101 s (qwen); W2 25.8 s against 5.4 s; W3 10.3 s against 4.6 s.
- **Median turns:** W1 45.5 against 32.5; W2 4 against 3; W3 4 against 4.
- **Median cost per task:** W1 $0.062 against $0.189; W2 $0.0027 against $0.0147; W3 $0.0005 against $0.0047. gpt-oss figures are upper bounds; see below.
- **Scale:** 720 live runs and 360 replays, 15,353 turns, collected 2026-12-14 to 2026-12-17.
- **Orchestration overhead** (our harness) is under 0.1% of task time. Stream tail is 2–5%.

## Claims the data does NOT support

1. **"Network latency is negligible."**
   - The connect-based estimate is under 0.5% everywhere. But it measures only the TCP+TLS hop to the nearest edge, and from SFO3 the inference hostname resolves to a region-local edge.
   - The remote orchestrator's extra **72–108 ms** of TTFT doesn't show up in that estimate.
   - Allowed: "the client-to-edge connection is a negligible share". Not allowed: "the network doesn't matter".
2. **"Caching saves money on gpt-oss."**
   - gpt-oss's cached-input price isn't published, so cached tokens were costed at the full input rate.
   - Measured cost is $0.062 cached against $0.057 uncached (W1). That reflects the pricing assumption, not a real cost increase.
   - No caching cost claim for gpt-oss either way.
3. **"Caching cuts prefill by 25%+ for qwen."**
   - The point estimate is 25.4% [22.0, 29.0], but two pre-planned checks put it below the threshold: the matched sampled-turn comparison (19.7%) and a robust fit (19.4%).
   - The label is **inconclusive**. Allowed: "roughly 20–25%".
4. **"Tools and network take 10%+ of a non-reasoning coding agent's time."**
   - qwen's figure is 10.4% [9.8, 11.4]. The CI crosses the threshold, so it's inconclusive.
   - "About a tenth" is fine. A threshold claim is not.
5. **"Co-location saves N seconds per task."**
   - Task-level differences have wide CIs that cross zero in W1 and W2, for example gpt-oss W1 +817 ms per turn [−1,247, +4,746].
   - Use the per-turn TTFT and tool-hop numbers instead.
6. **Precise p99 figures.**
   - With 60 runs per cell, p99 is close to the slowest single run. The 1.7× ratio and the 20% against 34% are directional.
   - Don't quote a p99 as a service-level number.
7. **"Model X is faster than model Y" as a like-for-like comparison.**
   - gpt-oss reasons on every turn: `none` isn't accepted, and `low` misreported actions in the pilot. qwen doesn't reason.
   - The comparison is between a reasoning configuration and a non-reasoning one, as configured, on one provider in one week.
8. **Anything about the time to provision a provider, region or hardware.**
   - Serverless Inference doesn't expose a serving region. We controlled only where the orchestrator ran (two regions).
9. **Splitting server TTFT into queueing and prefill.**
   - Not separable from the client. "Server TTFT" includes both.
10. **Task success or model quality.**
    - Pass rates are recorded (W1 13–16 of 60) but weren't a study outcome. W1 tasks were hard for both models, which inflates W1 turn counts.
11. **Time-of-day or day-to-day trends.**
    - Nine slots over three days, with no pre-registered test. Inference baselines drifted more than 20% within 176 of 720 run batches, so expect variability; we can't describe a pattern.
12. **Secondary sweeps** (tool-latency, tool-result-size and concurrency sweeps).
    - Not run under the lean design.

## Suggested framing for the headline

"In a tool-calling agent on DigitalOcean Serverless Inference, where the time goes depends mostly on whether the model reasons. With reasoning on, 71–91% of a task is the model generating, and a 2× faster decoder would cut task time by more than a third. Without reasoning, a quarter to a half of task time is waiting for the first token. Tools, and the client's own network connection, are small in both cases, but running the orchestrator in another region adds about 0.1 s per model call and up to 0.26 s of tool time per turn."

Each figure in the framing:
- 71–91%, from RQ1;
- "more than a third": 36–46%, from RQ3;
- "a quarter to a half": qwen server TTFT 25–51%, from RQ1;
- about 0.1 s: 72–108 ms, from RQ4;
- 0.26 s: the top of the 89–262 ms tool-time range, from RQ4.
