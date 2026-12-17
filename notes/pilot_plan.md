# Plan: RIC1 Droplet and Phase 2 pilot, lean design (draft 2, 2026-12-11, awaiting owner approval)

Spec: design doc §6–§7 and Phase 2, as revised on 2026-12-11 for the **lean design**. The owner approved roughly $60 of inference for the whole experiment, and leaner is better. The pilot runs `colocated` only: the orchestrator in RIC1, next to the inference gateway, the W1 sandboxes and the W2 knowledge base. No SFO3 Droplet is needed until the main run.

## 0. The lean design (replaces the full factorial)

The full design (every model × cache × placement cell at 30 tasks × R = 2, plus replays at every turn in every cell) was estimated at about **$290 of inference**. About half of that was qwen (M2) running full tasks with cache off on W1, where every token is billed at $2.00/M with no cache discount. Most of the rest was the same token spend repeated at SFO3, where only network distance differs.

| Area | Full design | Lean design | Why the research question is still answered |
|---|---|---|---|
| Full task runs (Mode A), cache off | M1 and M2 | **M1 only** | Cache scaling (RQ2, H1/H2) comes from replays (Mode B), which still cover M2 at cache off. M1 is cheap at $0.10/M input. |
| Replays (Mode B), cache off | every turn | **W1: about 8 sampled turns per trajectory** (for example 1, 2, 4, 8, 12, 16, 24, last); W2/W3: every turn | 8 points are enough to fit TTFT against turn index. Cache-on replays still send every turn in order, because each turn warms the cache for the next, and they're cheap. |
| Remote (SFO3) | all cells, 30 × R2 | **cache_on only, M1 + M2, 30 × R1** | Network distance adds a per-request cost that doesn't depend on caching. |
| Replays location | n/a | colocated only | Prefill scaling doesn't depend on where the client sits. |

What we give up:
- For M2, the end-to-end effect of cache off on task time is modelled (from replay TTFT plus measured tool and orchestration time), not measured directly. It is measured directly for M1.
- The placement comparison has wider confidence intervals, and we don't test for a placement × cache interaction.
- The scaling curve has about 8 points per long W1 trajectory instead of about 30.

## 1. A conflict with a pinned value: Droplet size

`config/regions.yaml` has `droplet_size: s-1vcpu-1gb` (marked "TBD for the full run"). **RIC1 doesn't offer that size.** `/v2/regions` lists only `-intel`, `s5-`, `g5-` and GPU sizes for RIC1, and no dedicated-CPU (`c-`) sizes.

Proposal: **`s-2vcpu-4gb-intel`** (Basic Intel, 2 vCPU, 4 GB), at **$28/month, $0.04167/hour** (from `/v2/sizes`, 2026-12-10). It's offered in both RIC1 and SFO3, so both placements can use the same hardware later.
- Why 2 vCPUs: the orchestrator and the mock API/docs server share the Droplet. With one vCPU they would compete for CPU, and that would show up as `orchestration_*` and `tool_exec` time.
- Caveat: these are shared-CPU Droplets, and RIC1 has no dedicated-CPU option. Noisy neighbours are possible. The start/end baselines and the `orchestration_*` spans will show whether that's happening.

## 2. Droplet setup

| Item | Value |
|---|---|
| Name | `alp-orch-ric1` |
| Region / size / image | ric1 / `s-2vcpu-4gb-intel` / Ubuntu 24.04 LTS |
| Project / tag | (owner's project) / `alp` |
| SSH | an SSH key already on the account (I list the key names and you pick one); no password login |
| Firewall | a new Cloud Firewall, `alp-orch-ric1-fw`: inbound SSH only from your current public IP; outbound open. The mock/docs server listens on 127.0.0.1 only |
| Clock | check `chrony` is synced (spans use a monotonic clock, but `ts_utc` needs to be correct) |

**Secrets.** The Droplet needs `MODEL_ACCESS_KEY` and `DIGITALOCEAN_TOKEN`. I'd copy `~/.config/do-agentloop.env` with scp to the same path on the Droplet (mode 600, outside the repo), and it's destroyed with the Droplet. Nothing is written to logs or the repo. Recommended but optional: a **custom-scoped token** limited to Knowledge Base read/retrieve and Harness Runtime sandboxes. You'd create it in the control panel; I can't create tokens.

**Code.** I rsync the harness (config, harness, scripts, workloads including the gitignored corpus pages, mock_api_server, tests, and `internal/w2/kb.json`), but not `data/`. I add a `requirements.txt` pinned to the versions on the laptop and set up a venv. The harness fingerprint is recorded in every batch.

## 3. Code change before the pilot: replay sampled turns

`harness/recorder.py` `replay()` already builds each turn's request on its own (`history_at(rec, k)`). I'd add a `turns` option so that **cache_off** replays send only a given list of turn indices. Cache_on replays keep sending every turn in order, with the 60 s gap rule. `run_w*.py` gets a `--replay-turns` flag, and the turns actually sent are recorded in the batch. I'd test it locally on an existing W1 recording for M1 only (cents) before using it on the Droplet.

## 4. Checks on the Droplet before the pilot

1. `tests/test_timing.py` passes (the injected 200 ms delay measures 200 ± 5 ms).
2. `inference.do-ai.run` resolves to the private in-region gateway (V4: 10.x.15.254), not Cloudflare.
3. `kbaas.do-ai.run`: note what it resolves to and the `cf-ray` colo from RIC1. If it goes through a distant Cloudflare edge, that's part of the W2 `tool_exec` story and gets written up.
4. Baselines for inference (both models), the sandbox no-op, KB retrieve, and the local docs/mock server.
5. Smoke test: 1 task per workload × M1/M2 × cache_on, Mode A, plus one Mode B set with sampled turns (6 Mode A runs; excluded from the pilot).

## 5. Pilot (lean)

| Mode | Cells | Tasks | Runs |
|---|---|---|---|
| A | M1 cache_on, M1 cache_off, M2 cache_on (colocated, R = 1) | first 10 of W1, first 5 of W2, first 10 of W3 | **75** |
| B | each M1 cache_on recording replayed for M1 and M2 × cache_on (every turn) and cache_off (W1: sampled turns; W2/W3: every turn) | 25 recordings | **100 replays** |

- W1 has max_turns 40. W2 uses the 20,000-char cap; W1 and W3 use 8,000.
- I run it in `tmux` on the Droplet, one workload at a time, and copy `data/pilot_*` back to the laptop after each one.
- Report for Checkpoint 2: per-cell variance, tokens and cost per task, divergence rate, error rates, turn-30 coverage (W1), whether 8 sampled turns fit the curve, and the projected main-run budget, plus proposed N, X, Y, Z and W.

## 6. Cost estimate

Inference uses measured tokens per task at the current pins. M1's cached-input rate isn't published, so M1 cached tokens are charged at the full input rate (an upper bound). Prices are from `config/models.yaml` (pricing page checked 2026-12-10). Sources for the per-task tokens: W1 from `w1_medium` (n=1, w1-30, the longest task) and `w1_turncheck` (n=2), **thin data and probably high**; W2 from `w2_cap20k_check` (n=4); W3 from `w3_smoke_medium` / `w3_smoke` (n=30). M2 replay tokens are **extrapolated**: prompt ≈ 1.18× M1's, completions ≈ 0.2× M1's (ratios from checkpoint1). Per-line detail: `/private/tmp/claude-503/s/234344579323/scratchpad/lean_est.txt`.

| Inference | Expected | +25% contingency |
|---|---|---|
| Pilot (75 Mode A + 100 replays) | **$8.69** | $10.87 |
| Main run, projected (720 Mode A + 30 replay sets per workload) | **$51.41** | $64.26 |
| **Whole experiment** | **$60.10** | $75.13 |

The largest main-run lines are: Mode A colocated cache_on ($18.91), W1 replays ($10.93), Mode A remote ($9.45) and W2 replays ($8.51). The main-run figure is re-estimated from pilot data at Checkpoint 2.

| Other pilot costs | Estimate |
|---|---|
| Droplet, about 2 days (setup, smoke test, pilot) | 48 h × $0.04167 ≈ **$2.00** |
| Harness Runtime sandboxes for W1 (`mars-2vcpu-4gb`, $0.126/h at full allocation, charged on actual CPU use) | about 30 Mode A runs × ≤ 10 min ≈ ≤ 5 h → **≤ $0.65** |
| KB + OpenSearch cluster (already running) | $0.70/day, no change |

**Spend guard:** I stop and report if measured pilot inference reaches $10.87.

## 7. Further savings, if wanted (not in this plan)

- Sample turns for W2 cache_off replays as well (W2 replays are $8.51 of the main run, mostly M2 at cache off).
- Main run R = 1 instead of R = 2 for colocated cache_on, increasing R only where the pilot shows wide CIs. This saves up to about $9.50.

## 8. Teardown

After the pilot data is copied back and checked, destroy `alp-orch-ric1` and its firewall (the secrets go with it). Check that no `alp-w1-*` sandboxes or Environment Configs are left. Keep the KB for the main run.

## Decisions needed

1. Approve the Droplet size change in `regions.yaml`: `s-1vcpu-1gb` → `s-2vcpu-4gb-intel`.
2. Approve creating the RIC1 Droplet and firewall (about $2 for the pilot window).
3. Choose the token for the Droplet: the full-access token from the env file, or a custom-scoped token you create.
4. Approve the pilot inference spend: $8.69 expected, stopping at $10.87.

## Outcome (2026-12-11)

All four decisions were approved and the pilot ran: $5.93, with 0 harness errors. The Droplet and firewall were destroyed. Results and Checkpoint 2 decisions: `notes/pilot_report.md`. The owner approved all of them: the main-run budget ($33–41 expected, spend cap $50), the thresholds, and the three harness changes.
