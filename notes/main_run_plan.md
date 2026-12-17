# Main run plan (Phase 3), draft 1

Status: **awaiting owner approval** (decisions at the end). Written 2026-12-11 after Checkpoint 2.
Inputs:
- design doc revision 5 (sections 5–7);
- `notes/hypotheses.md` (fixed 2026-12-11T22:11:17Z);
- `notes/pilot_report.md`.

All time and cost figures are extrapolated from pilot averages unless marked otherwise.

## 1. What runs

The lean design (design section 7) at 30 tasks per workload:

| Placement | Mode A cells | R | Runs per workload | Mode B |
|---|---|---|---|---|
| colocated (RIC1) | M1 cache_on, M1 cache_off, M2 cache_on | 2 | 180 | one replay set per task from the repeat-1 M1 cache_on recording: M1/M2 × cache_on/cache_off. W1 cache_off replays use sampled turns; W2/W3 replays send every turn. |
| remote (SFO3) | M1 cache_on, M2 cache_on | 1 | 60 | none (colocated only) |

That's 720 Mode A runs and 360 replays across the three workloads.

## 2. Schedule: 3 days × 3 windows (design section 7)

**Rescheduled 2026-12-14** (owner approved): setup on 12-12 never ran because the laptop slept, so the 9 slots moved. Slot 1 was started by hand at 14:43 UTC on 12-14, 43 min into the 14:00 window (owner: "start slot 1 now"); slots 2–9 run from cron, 12-14 20:00 to 12-17 03:00 UTC, ending around 05:00 UTC on 12-17. Blocks, caps and everything else are unchanged.

The windows are 09:00, 15:00 and 22:00 US Eastern, which is **14:00, 20:00 and 03:00 UTC**.

Each workload's 30 tasks are split into 9 blocks by a seeded shuffle (seed `alp-main-2026-12`), so task difficulty doesn't line up with slot or day. Each slot runs, for every workload:
- **RIC1:** repeat 1 (Mode A + replays, interleaved per task) for block s, then repeat 2 (Mode A only) for block s+4 (mod 9).
- **SFO3, at the same time:** remote R = 1 for block s, the same tasks as RIC1's repeat 1.

So each task's colocated and remote cache_on runs happen in the same window, which gives H5 a matched comparison. Each task's repeat 2 runs in a different window, later than repeat 1 for blocks 1–4 and earlier for blocks 5–9.

| Slot | Start (UTC, 2026) | RIC1 | | SFO3 | Est. RIC1 | Est. SFO3 |
|---|---|---|---|---|---|---|
| S1 | 12-14 14:43 (by hand) | rep1 A+B: block 1 | rep2 A: block 5 | remote: block 1 | ~2.1 h | ~31 min |
| S2 | 12-14 20:00 | rep1 A+B: block 2 | rep2 A: block 6 | remote: block 2 | ~2.1 h | ~31 min |
| S3 | 12-15 03:00 | rep1 A+B: block 3 | rep2 A: block 7 | remote: block 3 | ~2.1 h | ~31 min |
| S4 | 12-15 14:00 | rep1 A+B: block 4 | rep2 A: block 8 | remote: block 4 | ~1.8 h | ~23 min |
| S5 | 12-15 20:00 | rep1 A+B: block 5 | rep2 A: block 9 | remote: block 5 | ~1.8 h | ~23 min |
| S6 | 12-16 03:00 | rep1 A+B: block 6 | rep2 A: block 1 | remote: block 6 | ~2.0 h | ~23 min |
| S7 | 12-16 14:00 | rep1 A+B: block 7 | rep2 A: block 2 | remote: block 7 | ~2.0 h | ~23 min |
| S8 | 12-16 20:00 | rep1 A+B: block 8 | rep2 A: block 3 | remote: block 8 | ~2.0 h | ~23 min |
| S9 | 12-17 03:00 | rep1 A+B: block 9 | rep2 A: block 4 | remote: block 9 | ~1.8 h | ~23 min |

The longest slot is about 2.1 h and the shortest gap between windows is 6 h, so slots shouldn't overlap even if W1 tasks 11–30 run 2× longer than the pilot's. If a slot is still running at the next start time, the next slot waits for it, and the delay is logged.

Blocks (task numbers):

| Block | W1 | W2 | W3 |
|---|---|---|---|
| 1 | 01, 07, 11, 26 | 10, 13, 20, 25 | 09, 12, 18, 22 |
| 2 | 13, 19, 21, 25 | 06, 08, 11, 14 | 02, 06, 27, 29 |
| 3 | 03, 10, 14, 24 | 12, 19, 21, 30 | 10, 13, 19, 26 |
| 4 | 05, 15, 22 | 03, 04, 15 | 04, 16, 24 |
| 5 | 06, 09, 17 | 01, 18, 29 | 03, 07, 25 |
| 6 | 04, 16, 18 | 02, 17, 24 | 01, 08, 21 |
| 7 | 20, 27, 29 | 22, 23, 26 | 11, 14, 20 |
| 8 | 02, 23, 28 | 07, 09, 16 | 15, 17, 28 |
| 9 | 08, 12, 30 | 05, 27, 28 | 05, 23, 30 |

Within a slot, the workloads run in the order W3, W2, W1, one batch each per (placement, repeat). Every batch has its own start and end baselines. Cell order within a task is shuffled by the harness.

## 3. Infrastructure

| Resource | Spec | Lifetime | Cost |
|---|---|---|---|
| `alp-orch-ric1` | RIC1, `s-2vcpu-4gb-intel`, Ubuntu 24.04, tag `alp` | 12-14 ~14:30 → 12-17 ~06:00 UTC (~64 h) | ~$2.75 |
| `alp-orch-sfo3` | SFO3, `s-2vcpu-4gb-intel` (same size, so orchestrator CPU isn't a confound) | same | ~$2.75 |
| Firewalls | `alp-orch-ric1-fw`: SSH from your IP; TCP 8088 from the SFO3 Droplet's IP only. `alp-orch-sfo3-fw`: SSH from your IP. | same | free |
| W1 sandboxes | `mars-2vcpu-4gb`, one per W1 batch, removed at batch end | ~19 h in total | ~$2.40 |
| KB `alp-w2-docs` + cluster | already running | destroyed after the main run | ~$0.65/day (already being paid) |

**Tools stay in RIC1 for remote runs** (design section 5: only the orchestrator moves):
- The W1 sandbox and the W2 KB are already RIC1 services.
- The W3 mock API and the W2 docs route run as one persistent service on the RIC1 Droplet: `mock_api_server`, median 150 ms, sigma 0.5 from `run.yaml`, listening on `0.0.0.0:8088`.
  - Colocated batches reach it at `http://127.0.0.1:8088`.
  - Remote batches reach it at `http://<RIC1 public IP>:8088`.
  - The firewall admits only the SFO3 Droplet.
- It's plain HTTP, like in the pilot (mock data, no secrets). This means the W3/W2-fetch tool hop has no TLS handshake, while the sandbox and KB hops do. I'll note this in the methodology.
- The pilot started a fresh server per batch on loopback. The persistent server runs the same code and settings, and the W3 latency key still gives each task the same delays in every cell and placement.

**Secrets:** the same env file on both Droplets (mode 600, outside the repo), destroyed with the Droplets.

## 4. Running unattended

- **Cron on each Droplet** starts `scripts/droplet/main_slot.sh <slot>` at the window times. Each slot runs its batches in tmux and appends to `/root/main.log`. Output goes to `data/main/<slot>_<workload>_<rep1|rep2|remote>/`, and recordings go to `data/recordings`.
- **Spend guard:** a cumulative cap per Droplet, summed over every main-run directory on it.
  - RIC1 cap **$45** (was $41), against an expected $26.5–34 at planning time and about $42 re-projected after slot 3.
  - SFO3 cap **$10** (was $9), against an expected ~$6.6 at planning time and about $8.8 re-projected after slot 3.
  - Together that's $55: $50 approved 2026-12-11, raised to $55 by the owner on 2026-12-15 (see section 8).
  - At its cap, a guard kills the running slot, writes a `STOP` file that later slots check before starting, and logs `SPEND_CAP_HIT`.
- **Failures:** a crashed batch is logged, and the rest of the slot and later slots carry on. Failed blocks are listed for a make-up run in a later free window, using the same block, logged as a make-up, and inside the cap. Nothing is dropped.
- **Monitoring:** a background check here reports when each slot ends, crashes, or hits a cap. After each day I copy the day's data to the laptop and verify checksums, so a Droplet loss costs at most one day.

## 5. Before slot 1 (12-12, about 12:00–13:30 UTC)

1. Create both Droplets and firewalls, rsync the harness, set up venvs, and copy the env file (same steps as the pilot, `notes/pilot_plan.md` section 2).
2. On both Droplets, run the checks from pilot plan section 4: timing tests, DNS (RIC1 inference should resolve to the private gateway; record what SFO3 resolves to), clock sync, and baselines.
3. Measure the SFO3 → RIC1 round trip (ping and TCP connect to 8088). This is context for H5. The threshold is already fixed.
4. Run a remote smoke check: W3 w3-01 from SFO3, M1 cache_on, against the RIC1 mock service (about $0.01). Confirm `tool_exec` includes the cross-country hop.
5. Install the crontabs, then do a dry run that prints every command and output directory for all 9 slots without running them.

## 6. Cost

| Item | Expected | Cap |
|---|---|---|
| Inference, main run | $33.18–40.61 (`notes/pilot_report.md`); ~$51 re-projected after slot 3 | $55 (was $50) |
| Droplets (2 × ~66 h) | ~$5.50 | n/a |
| W1 sandboxes | ~$2.40 | n/a |
| Smoke checks | <$0.05 | n/a |
| **Main run total** | **~$41–49** | n/a |

Inference so far: smoke $0.35, pilot $5.93, Checkpoint 2 check $0.04. Projected experiment inference: about $39–47, against the ~$60 approved. The KB cluster keeps costing ~$0.65/day until it's destroyed after the main run.

## 7. After slot 9

1. Copy all data back and verify checksums.
2. Destroy both Droplets and firewalls.
3. Check that no `alp-w1-*` sandboxes or configs remain.
4. Destroy the KB and its cluster (`python -m scripts.setup_w2_kb destroy`), unless Phase 4 sweeps need W2. They don't: the sweeps are W1 and W3 only.
5. Log everything in `run_log.md`, then go on to Phase 5 analysis.

Phase 4 (secondary sweeps) isn't in this plan or this budget.

## Decisions for the owner

1. Approve creating `alp-orch-ric1` and `alp-orch-sfo3` (`s-2vcpu-4gb-intel`) with their firewalls, kept up 12-12 to 12-15 (~$5.50), and copying the env file to both.
2. Approve the RIC1 firewall rule that exposes the mock/docs service on TCP 8088 to the SFO3 Droplet's IP only.
3. Approve the schedule: start 2026-12-12 14:00 UTC, 9 slots, ending around 05:30 UTC on 12-15.
4. Approve the main-run inference spend: $33–41 expected, with caps of $41 (RIC1) and $9 (SFO3).

## 8. Changes during the run

- 2026-12-14: qwen3.8-max began rejecting `reasoning_effort: "none"` (HTTP 400) at about 15:45Z. From slot 2 onward, M2 requests omit the field (owner decision). 8 W1 M2 runs from slot 1 are re-run as make-up MK1 at 12-15 14:01Z, after slot 4. Details are in `run_log.md`.
- 2026-12-15: spend caps raised to $45 (RIC1) and $10 (SFO3), $55 in total (owner: "Raise to $45 / $10"). After slot 3, the projection put RIC1 at about $42, over its old $41 cap, and SFO3 at about $8.8 of $9. Both guards were restarted with the new caps at 15:28Z, while slot 4 and MK1 were running on RIC1.
