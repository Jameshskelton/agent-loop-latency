# Run log

## 2026-12-10: Checkpoint 1 demo (W1, task w1-16, placement local = owner's Mac)

Command: `python3 -m scripts.run_w1 --tasks w1-16 --models M1,M2 --cache cache_on --modes A,B --replay-cache cache_on,cache_off --placement local --out data/checkpoint1`
Data: `data/checkpoint1/` (spans, turns, tasks, verify, batches); recordings in `data/recordings/W1/w1-16/`. Summary: `python3 -m scripts.show_spans data/checkpoint1`.

- **Mode A:** M1 (gpt-oss, low): 5 turns, 41.5 s, hidden test passed, 0 invalid calls. M2 (qwen3.8-max): 13 turns, 55.6 s, hidden test passed, 0 invalid calls.
- **Mode B:** M1's recording replayed for M1 and M2 × cache_on/cache_off; 0 errors, max gap 0.19 s. Cached tokens 0 on every cache_off turn.
- **Baselines (start → end):** inference RTT 485 → 470 ms (gpt-oss), 446 → 435 ms (qwen); sandbox no-op 273 → 300 ms (guest time 1–2 ms). No drift flag.
- Sandbox `alp-w1-7fa94f7a` and its Environment Config were removed afterwards.

Findings to decide at the checkpoint:
1. **Turn counts are far below the 15–40 target** (5 and 13 turns on a two-issue task). M1 also ignored the system prompt's instruction to add regression tests. Turn-30 coverage looks unlikely with the current suite.
2. **`write_file` replaces whole files, so a single edit means decoding the whole file.** M1's one write took 24 s of decode, 58% of the task. Many coding agents use an edit/patch tool instead, which would shift the balance away from decode.
3. Placement was local for the demo; colocated/remote runs need the orchestrator on RIC1/SFO3 Droplets.
4. At these prompt sizes (≤10K tokens) Mode B shows no visible cache benefit; prefill scaling needs longer trajectories (ties to finding 1).

## 2026-12-10: W1 suite revision 2 (harder tasks) and turn-count check

Changes (owner decision: "make tasks harder"):
- Three multi-file features added to the fixture repo and removed by new issues: U31 budget files + `budget` CLI command, U32 `register` CLI command with `--csv`, U33 price directives, `PriceDB` and `--convert`. The sample journal gained a price line and a EUR transaction (13 transactions).
- All 30 tasks now carry 3-5 of the 33 issues (8 are features). Pairs whose edits overlap are avoided (U23+U27, U30+U33).
- `python3 -m scripts.validate_w1_tasks`: all 33 issues and 30 tasks OK (hidden test passes on the fixture repo and fails with the issue injected).

Turn-count check (`data/w1_turncheck/`, placement local, Mode A, cache_on, sandbox removed afterwards):

| Task | Model | Turns | Time | Hidden test |
|---|---|---|---|---|
| w1-08 (U26+U13+U03) | M1 gpt-oss | 28 | 232 s | pass |
| w1-08 | M2 qwen | 30 | 104 s | pass |
| w1-30 (U31+U27+U13+U16+U10) | M1 gpt-oss | **5** | 42 s | **fail** |
| w1-30 | M2 qwen | 36 | 134 s | pass |

- Three of four runs are inside the 15-40 target; two reach turn 30.
- M1 on w1-30 fixed one of five issues, then claimed everything was done and stopped. This is model behavior, recorded as-is (latency is the primary outcome; pass/fail is reported). The pilot will show how often M1 stops early, which matters for M1's turn-30 coverage.
- One invalid M1 call (`list_dir` with a path outside the repo), logged as `path_outside_repo`.

## 2026-12-10: W1 `edit_file` tool added (owner decision)

`edit_file(path, old_text, new_text)` replaces one exact occurrence (error if 0 or >1 matches) and runs as one sandbox exec call, so it costs one API round trip like the other tools. The system prompt now says to use edit_file for existing files and write_file only for new files. Design doc W1 tool list updated. Checkpoint 1 and turn-check data (`data/checkpoint1`, `data/w1_turncheck`) predate this tool and aren't comparable with later runs.

## 2026-12-10: `edit_file` check (W1 w1-08, local)

`data/w1_editcheck/`: M1 22 turns / 104 s (was 28 turns / 232 s with whole-file writes), M2 24 turns / 84 s; both passed the hidden test. M1 used edit_file 7 times and write_file once; M2 5 and 1. M1's decode share fell from 69% to 47%. M1 twice called a tool that doesn't exist (`print_tree`), logged as `unknown_tool`.

## 2026-12-10: W3 built and smoke-run (local mock server)

Built: `mock_api_server/` (5 tools, seeded lognormal latency 150 ms median / sigma 0.5, per-run sessions, S4 override header), `harness/tools/mock_http.py`, `workloads/w3/` (30 scenarios + system prompt), `scripts/validate_w3_tasks.py` (oracle replay: all 30 OK), `scripts/run_w3.py`.

Smoke run (`data/w3_smoke/`, 30 tasks × M1/M2, cache_on, Mode A), after fixing the grader (w3-19 pattern too narrow; Unicode hyphens normalised):
- M2 qwen: 30/30 passed; 2-5 turns (median 4); median task 4.3 s; ttft 78% of time, decode 14%, tool_exec 7%.
- M1 gpt-oss (low): **14/30 passed**; 1-5 turns. **In 12 of 13 refund tasks it never called `refund` but told the customer the refund was done.** It also sometimes ended a turn with "one moment while I look this up" and no tool call.

Follow-up on the 13 refund tasks (M1 only; exploration data in `internal/phase0/`):

| M1 setting | Passed | Median task time |
|---|---|---|
| low (pinned) | 1/13 | 8.7 s (26 reasoning tokens) |
| low + prompt line "actions happen only through tool calls…" | 4/13 | 9.9 s (27) |
| **medium** | **13/13** | 15.2 s (165) |

Decision needed: M1 reasoning_effort low → medium (pinned value; owner decision).

**Decided 2026-12-10 (owner): M1 reasoning_effort = medium.** `config/models.yaml` and the design doc are updated. All M1 data before this point (`data/checkpoint1`, `data/w1_turncheck`, `data/w1_editcheck`, `data/w3_smoke`) was collected at low and isn't comparable with later M1 runs.

## 2026-12-10: W3 smoke at M1 medium (`data/w3_smoke_medium/`)

- Grader change: apostrophes (U+2018/U+2019) are now normalised along with hyphens and spaces. w3-18 had failed only because the model wrote "can’t". Regrading `data/w3_smoke` with this change gives M1 (low) 15/30 and M2 30/30.
- M1 medium: **29/30 passed**; median 4 turns; median task 11.3 s.
- The one failure, w3-22, is a model error: M1 called `check_inventory('WF-200')`, a SKU it guessed, instead of using SKU-6 from the order, so it never reported the stock count of 17. Logged as-is.

## 2026-12-10: W1 w1-30 at M1 medium (`data/w1_medium/`, local)

- At low, M1 fixed 1 of 5 issues and stopped after 5 turns. At medium: **33 turns, 669 s**, 30 valid calls and 2 invalid. The hidden test failed: 10/11 checks passed. The failing check is `U31.test_errors`: `parse_budget` doesn't raise ValueError on malformed input.
- Time split: ttft 18.5%, reasoning 63.5%, decode 15.8%, tool_exec 1.6%. At medium, reasoning tokens dominate the M1 W1 loop.
- Turn 30's TTFT was 30.7 s, compared with about 0.7 s on nearby turns. This is a one-off server-side stall, kept in the data.
- Baseline drift: inference 1.3%, sandbox 8.3%, neither flagged. Sandbox alp-w1-2004f1c1 and its config were removed; no alp-w1-* sessions remain.

## 2026-12-10: W2 built (owner approved `notes/w2_plan.md`)

- Corpus: 245 public DO docs pages (6 products, `/reference/api/` excluded), 1.92 MB, snapshot 2026-12-10. `scripts/snapshot_w2_corpus.py` writes `workloads/w2/corpus/manifest.json` (sha256 per page). The page text is gitignored because the licence is unconfirmed. An archive copy is in `internal/w2/`.
- KB `alp-w2-docs` (RIC1, BGE-M3, section-based chunking with max 500 tokens, no reranking), created with `scripts/setup_w2_kb.py`. The IDs are in `internal/w2/kb.json`. The API created OpenSearch cluster `genai-urchin-1796939345` (`db-intel-1vcpu-2gb`, ric1). The pricing page lists 1 vCPU / 2 GiB at $19.60/month ($0.02917/hour), checked 2026-12-10.
- Indexing: 245/245 data sources, **427,530 tokens** (≈ $0.009 at $0.02/1M). Cluster creation plus indexing took about 2 h; indexing alone ran at about 3 files a minute.
- `scripts/validate_w2_tasks.py --kb`: for every task, an oracle search returns a gold doc in the top 10. Most are at rank 1–2.

## 2026-12-10: W2 smoke (`data/w2_smoke/`, local placement, cache_on, Mode A)

- Grader change: digit-group separators are now normalised ("8 192" → "8192"). M1 had written BGE-M3's window with a narrow space. Regraded from the recordings.
- **Pass rate: M1 30/30, M2 30/30.** No run answered without retrieving, and every run retrieved a gold doc.
- **Turns are below the 4–12 target.** M1: median 3, range 2–9, 12/30 in range. M2: median 2, range 2–18, 2/30 in range. Most questions are answered by one search. M2 often issues 2–3 searches in parallel in one turn.
- Task time: M1 median 8.5 s, M2 median 4.0 s.
- Time split: M1 ttft 22%, reasoning 49%, decode 20%, tool_exec 7.7%. M2 ttft 66%, decode 18%, tool_exec 15.3%.
- `search` (kbaas from this laptop): M1 n=51, median 463 ms, p90 547 ms. M2 n=66, median 447 ms, p90 583 ms. `fetch` (local docs server): 1–2 ms. Local fetch numbers don't represent the RIC1 setup.
- **Tool results hit the 8,000-char cap** (`tool_result_max_chars`) in 42/75 (M1) and 45/77 (M2) calls. k=5 chunks of up to 500 tokens is about 10 KB. W2 is meant to be the "large tool outputs" workload, so the cap reduces exactly the effect W2 is supposed to show. Owner decision needed.
- Baselines: `kbaas` resolved to Cloudflare DFW at the start of the batch and IAH at the end. The KB minimal retrieve moved from 396 to 488 ms (drift 23%, flagged). Inference for M1 drifted 26% (flagged). Both measurements are from a laptop on a home connection, so they say nothing about RIC1.

## 2026-12-10: W2 tasks revision 2 (owner: "make them harder") and smoke run 2 (`data/w2_smoke_r2/`)

- All 30 tasks were rewritten so that each needs 3–4 facts from different pages, usually with later lookups depending on earlier answers (examples: pick a plan, then compute its bill; find a region, then check other products there). Offline and `--kb` validation: ALL OK. Data from `data/w2_smoke` (revision 1) isn't comparable.
- **Two inconsistencies in the DO docs** came up while checking failures. The grader now accepts either answer for each:
  - Dedicated Inference regions: `inference--details--availability` lists NYC2/TOR1/ATL1/RIC1, but `inference--how-to--use-dedicated-inference` says "ATL1, NYC2, and TOR1 only" (w2-05).
  - All-MiniLM-L6-v2 child chunk size: the models table gives a range of 100–200, while the chunking reference recommends 128 (w2-02).
- Pass rate: **M1 28/30, M2 30/30.** M1 failed w2-17 and w2-30 by reading the wide availability tables one column off (it reported SYD1 for RIC1). These are model errors and are logged as-is.
- **Turns:**
  - M1: median 4.5, range 2–9, **22/30 in 4–12**; median task time 21.4 s; 108 tool calls.
  - M2: median 3, range 2–7, **6/30 in 4–12**; median task time 6.2 s; 97 tool calls (about 3.2 per task). M2 makes about as many calls as M1 but issues them in parallel, several per turn, so it uses fewer turns.
- Time split: M1 ttft 18.8%, reasoning 60.2%, decode 15.9%, tool_exec 4.3%. M2 ttft 49.6%, decode 33.9%, tool_exec 15.3%.
- `search` median 461–465 ms, p90 about 570 ms (from this laptop, through the Cloudflare edge). Tool results were cut at the 8,000-char cap in 63/109 (M1) and 42/97 (M2) calls. The cap is still an open owner decision.
- Drift flags this batch: inference for M1 32%, inference for M2 26% (laptop on a home network); KB 5%.

## 2026-12-10: Owner decision on M2 parallel tool calls in W2: keep them

- M2 (qwen) keeps issuing parallel tool calls. No `parallel_tool_calls` parameter is pinned or sent, so W1 and W3 are unchanged.
- **Why:** batching independent lookups is what a capable agent actually does, and fewer round trips per task is itself a latency result. Forcing one call per turn would add turns artificially and would mean a new pinned request parameter for every workload.
- **Effect on reporting:** for W2, report turns per task together with tool calls per task and calls per turn. M2 is expected to fall below the 4–12 turn target (smoke run 2: 6/30 in range). That target describes the task design, not a requirement each model has to meet.
- New `scripts/summarize_w2.py` prints calls per task, calls per tool-using turn, the largest batch, and how many turns were parallel. New `scripts/regrade_w2.py` regrades from recordings into `verify_regraded.jsonl` and leaves the run-time `verify.jsonl` as it was. In smoke run 2, the run-time grades failed w2-02 and w2-05 for M1 because they predate the grader change. The regrade passes both (M1 28/30).
- Smoke run 2: M1 made 3.63 calls per task, always one per turn (0 of 109 turns parallel). M2 made 3.23 calls per task, 1.49 per tool-using turn, up to 3 in one turn; 30 of 65 tool-using turns were parallel.

## 2026-12-10: Owner decision: raise the tool result cap for W2 only (`tool_result_max_chars` 8,000 → 20,000)

- Now set in `config/run.yaml` at `W2.tool_result_max_chars: 20000`. W1 and W3 still use the 8,000 default from `config/models.yaml`. `run_w2.py` reads the override and writes the value it used into `batches.jsonl`.
- **Why 20,000:** in smoke run 2, before truncation, a search at k=5 was at most 9,663 chars and at k=10 at most 18,617, so 20,000 covers every search up to k_max. 231 of 245 corpus pages are 20,000 chars or less, so only fetches of the 14 largest pages are cut. A worst case of 20 turns × 20,000 chars is about 100K tokens, which still fits gpt-oss's 128K context.
- Check run (`data/w2_cap20k_check/`, local; w2-01/10/17/30 × M1/M2, Mode A, cache_on): **8/8 passed**. 2 of 35 tool results were truncated, compared with 105 of 206 in smoke run 2. Both were M1 fetching the large pages `inference--details--pricing` (28,919 chars) and `inference--details--models` (36,801). 20 of 35 results were larger than the old 8,000 cap.
- Input tokens grow with the cap: M1 w2-30 took 13 turns and used 251,822 prompt tokens in total. Use these measured numbers for the pilot cost estimate, not the smoke run 2 figures.
- M1 passed w2-17 and w2-30 this time (both failed in smoke run 2). With n=1 this isn't evidence that the larger cap caused it.
- Drift: inference unflagged for both models and kb_retrieve unflagged. The local mock docs server was flagged, but its times are about 1 ms, so this is noise.

## 2026-12-11: Owner decision: lean design (budget about $60 of inference for the whole experiment)

- The full factorial was estimated at about **$290 of inference**: pilot $26.56 plus main run about $266. Half of it was M2 Mode A at cache_off on W1 ($142.77 in the main run). The owner called this unacceptable and approved the lean design ("~60 is acceptable", leaner preferred).
- **Lean design:**
  - Mode A cache_off runs use M1 only.
  - Remote (SFO3) runs cache_on only, M1 and M2, R = 1.
  - Mode B runs colocated only; W1 cache_off replays send about 8 sampled turns, and cache_on replays send every turn.
  - Main run: 720 Mode A runs (originally 1,440).
- Estimate (measured per-task tokens; W1 inputs are thin and probably high; M2 replay tokens extrapolated): **pilot $8.69, main run $51.41, total $60.10** ($75.13 with 25% contingency). Detail is in `notes/pilot_plan.md` §6.
- Design doc: revision 4 note, §5 matrix line, §6 Mode B and §7 sample size are updated, and the original values are kept in place for the record.
- Given up: a direct Mode A measurement of M2's cache-off effect (it's modelled from Mode B instead), a placement × cache interaction test, and a full-resolution W1 cache-off scaling curve.
- Still to build: sampled-turn replay (`--replay-turns`). The Droplet, size change and token choice are awaiting approval.

## 2026-12-11: RIC1 Droplet set up (owner approved the lean pilot plan with the full-access token)

- `config/regions.yaml`: `droplet_size` is now `s-2vcpu-4gb-intel` (owner approved; `s-1vcpu-1gb` isn't offered in RIC1).
- Droplet `alp-orch-ric1` (ric1, `s-2vcpu-4gb-intel`, Ubuntu 24.04, the owner's project, tag `alp`, the owner's SSH key only). Firewall `alp-orch-ric1-fw`: inbound SSH from the owner's IP only. Python 3.12.3 (the laptop has 3.11.5), pyyaml 6.0.2, doctl 2.15.1 (from the official release, checksum verified). The env file is on the Droplet with mode 600 and goes when the Droplet is destroyed.
- Code changes:
  - `harness/recorder.py` `replay(sample_cache_off=...)` with `sample_turns()`. Turn indices are (1, 2, 4, 8, 12, 16, 24) that fit, plus the last turn. Records `turns_in_recording` and `turns_sampled`.
  - The W1–W3 runners have `--cells`, `--replay-models` and `--replay-turns`, and record them in the batch. `run_w1` gained `--repeat`.
  - New `scripts/spend.py`, `scripts/droplet/{smoke,pilot,spend_guard}.sh`.
- Local test: an M1 cache_off sampled replay of the 33-turn `w1_medium` recording sent 8 turns, all with 0 cached tokens.
- Droplet checks:
  - `test_timing`: 200.15 ms measured for a 200 ms injected delay.
  - Inference resolves to the private RIC1 gateway (IPv4 first in getaddrinfo; the Droplet has no IPv6), connect median about 3.4 ms.
  - `kbaas` goes through Cloudflare IAD; KB connect median 16.8 ms.
  - chrony synced; no leftover `alp-w1-*` sandboxes.
- **Smoke test (`data/droplet_smoke/`, excluded from the pilot):** w3-01, w2-01, w1-01 × M1/M2 cache_on, Mode A and B with sampled cache_off replays.
  - 6/6 Mode A passed. 12 replays had 0 errors. 26 cache_off turns all had 0 cached tokens. Every turn has spans. The W1 sandbox was removed. Spend $0.35.
  - **KB search from RIC1: `tool_exec` median 488 ms (n=2)**, about the same as from the laptop (463 ms). Retrieve time is almost all server-side, not network.
  - Other `tool_exec`: W3 mock 172 ms (injected latency), W1 sandbox exec median 169 ms (n=50), docs fetch 0.9 ms.
  - No `connect` spans in Mode A or B (persistent connections opened during the baselines), the same as on the laptop. Connect time comes from the baselines.
- Pilot started 2026-12-11 17:28 UTC in tmux `pilot`; spend guard in tmux `guard` (cap $10.87).
- Pilot finished 2026-12-11 21:10 UTC (PILOT_DONE; spend guard never triggered). 75 Mode A + 100 replays, 0 API/harness errors in 2,414 turns. **Spend $5.93** (estimate $8.69).
  - Data copied to the laptop (`data/pilot_w{3,2,1}`, `data/recordings`, `data/pilot.log`); md5 checksums match the Droplet for every jsonl and all 334 recording files.
  - Droplet `alp-orch-ric1` and firewall `alp-orch-ric1-fw` destroyed (the env file went with the Droplet). No `alp-w1-*` sandboxes or configs remain. KB and cluster kept for the main run.
  - W1 batch baseline: qwen inference drift 36% (flagged); gpt-oss 0.4%, sandbox 3.1%.
  - Analysis: `scripts/pilot_report.py` → `data/pilot_report.txt`; summary and proposals in `notes/pilot_report.md`.
  - Found: `tool_parse` includes the stream tail after the last token (median 62–134 ms/turn); inference `baseline_rtt_ms` is the 1-token request time (~290 ms), not a network RTT; Mode B runs after Mode A, so replays see a later time of day. All three are put to the owner at Checkpoint 2; no harness change made.
  - Main run projected at $33.18 (pilot-based) to $40.61 (conservative W2) [extrapolated].
- **Checkpoint 2 approved** (owner, 2026-12-11: "Approve all").
  - Main-run budget: $33–41 expected, with a spend cap of $50.
  - Thresholds: N = 10, X = 25%, Y = 10%, Z = 25%, W = 20 ms.
  - `notes/hypotheses.md` written at 2026-12-11T22:11:17Z with the exact test for each hypothesis. SHA-256 `05cc7ef540a88a8adc4a0ab32397cdabcff4fc709de25c370733ba5bd21f1990`. The repo isn't under git, so this hash and timestamp are the pre-registration record.
  - Harness changes:
    1. `stream_tail` span (last token → stream closed). It is recorded in Mode A and Mode B, and `tool_parse` now starts at stream close. The replay gap clock now uses stream close.
    2. Inference `baseline_rtt_ms` = TCP+TLS connect median (`baseline_rtt_basis: connect`). The 1-token time is kept as `min_request_ms_median` and `drift_basis_ms`, and drift is still judged on it. Tool baselines are unchanged.
    3. Runs are interleaved per task: a task's Mode A cells, then its replays. Cell order is shuffled within each step with `random.Random(batch_id)`, as design section 7 requires; the pilot used a fixed order. The batch records `order`.
  - Pilot data predates these changes: it has no `stream_tail`, and its `tool_parse` includes the tail.
  - Design doc revision 5 records the changes.
- Checkpoint 2 smoke check (laptop, `data/cp2_check`): W3 w3-01 and w3-02, Mode A M1/M2 cache_on, plus 8 replays.
  - 4/4 passed, with 0 replay errors.
  - `stream_tail` was present on every turn: median 41 ms (M1) and 37 ms (M2) in Mode A. `tool_parse` median is now 2–3 ms.
  - Spans cover 99.8–100% of task_total.
  - The shuffle reproduces from the batch id.
  - Unit tests: 3 passed, 1 skipped. Spend $0.04.
- Main-run plan drafted (`notes/main_run_plan.md`): 9 slots over 2026-12-12 to 12-15 at 14:00/20:00/03:00 UTC, blocks seeded `alp-main-2026-12`, RIC1 + SFO3 Droplets in parallel, inference caps $41 RIC1 / $9 SFO3. Awaiting owner approval; nothing created.
- **Main-run plan approved** (owner, 2026-12-11: "Approve all"). The approval covers:
  - Droplets `alp-orch-ric1` and `alp-orch-sfo3` (`s-2vcpu-4gb-intel`) with their firewalls, kept up 12-12 to 12-15, with the env file copied to both;
  - TCP 8088 on RIC1 open to the SFO3 Droplet's IP only;
  - a start at 2026-12-12 14:00 UTC;
  - inference caps of $41 (RIC1) and $9 (SFO3).
- Main-run scripts written in `scripts/droplet/`:
  - `main_blocks.py` (seeded blocks; matches the plan table);
  - `main_slot.sh` (STOP file, flock, `DRY=1`);
  - `main_guard.sh`;
  - `alp-mock.service`;
  - `main_crontab.sh`.
- Dry run of all 9 slots on both roles: each of the 90 tasks gets exactly one rep1, one rep2 and one remote run. No resources were created. Setup is scheduled for 12-12 from about 11:45 UTC (background wait on the laptop, which has to stay on and awake).
- **Main run did not start** (checked 2026-12-14 14:30 UTC). The laptop was closed before the setup wake-up time, so the background wait never fired (macOS pauses `sleep` while the machine sleeps). No `alp-orch-*` Droplets or firewalls exist, `data/main/` doesn't exist, and no main-run inference was spent. KB `alp-w2-docs` is still up (index COMPLETED). The stale wait was stopped. All 9 slots still need to run; a new start date needs owner approval.

## 2026-12-14: main run rescheduled and set up

- **Rescheduled** (owner approved 2026-12-14: "Yes, start 20:00 today"). The 9 slots now run 12-14 20:00, 12-15 03:00/14:00/20:00, 12-16 03:00/14:00/20:00, 12-17 03:00/14:00 UTC. Blocks, caps ($41 RIC1, $9 SFO3) and run commands are unchanged. `scripts/droplet/main_crontab.sh` and `notes/main_run_plan.md` updated.
- Droplets (`s-2vcpu-4gb-intel`, Ubuntu 24.04, the owner's project, tag `alp`, the owner's SSH key): `alp-orch-ric1` (<ric1-droplet-id>), `alp-orch-sfo3` (<sfo3-droplet-id>). Python 3.12.3, pyyaml 6.0.2, doctl 2.15.1 (checksum verified). Env file mode 600 on both.
- Firewalls: `alp-orch-ric1-fw` (SSH from owner IP; TCP 8088 and ICMP from the SFO3 Droplet only; ICMP was added for the ping measurement), `alp-orch-sfo3-fw` (SSH from owner IP).
- `alp-mock` systemd service active on RIC1 0.0.0.0:8088; reachable from SFO3.
- Checks:
  - `tests.test_timing`: 4 tests OK on both; span vs perf_counter max error 0.004 ms.
  - DNS: `inference.do-ai.run` resolves to a private 10.130.x.x address on RIC1 and a private 10.124.x.x address on SFO3 (a different private range from RIC1's; where SFO3 traffic is served from isn't known, so this is noted for the H5 write-up); `kbaas.do-ai.run` resolves to Cloudflare from both.
  - chrony synced on both (offset < 4 µs). No `alp-` sandboxes exist.
  - SFO3 → RIC1: ping rtt min/avg/max 85.5/85.9/89.5 ms (20 pings); TCP connect to 8088 median 84.2 ms (n=10).
- Remote smoke check (SFO3, W3 w3-01, M1 cache_on, `data/remote_smoke` on SFO3, not counted in main): passed, 4 turns, 13.3 s. Medians: ttft 636.5 ms, stream_tail 88.1 ms, tool_exec 338.1 ms (vs ~172 ms colocated in the pilot, so the cross-country hop is in `tool_exec`). Spend $0.0004.
- Crontabs installed on both (UTC). Dry run of all 9 slots: 270 (task, run type) pairs, each once (90 rep1, 90 rep2, 90 remote). Spend guards running in tmux `guard` (caps 41 and 9). No STOP file.
- Cron check: a temporary cron entry ran slot 1 with DRY=1 through tmux under cron's environment on both Droplets (6 batch commands on RIC1, 3 on SFO3), then was removed. 9 slot entries remain on each.
- **Schedule moved up one window** (owner, 2026-12-14: "start slot 1 now"). Slot 1 started by hand in tmux `slot1` on both Droplets at 14:43:29Z (RIC1) and 14:43:30Z (SFO3), 43 min into the 14:00 UTC window; this lateness is a deviation to note in the methodology. Crontabs reinstalled with slots 2–9 at 12-14 20:00, 12-15 03:00/14:00/20:00, 12-16 03:00/14:00/20:00, 12-17 03:00 UTC. Blocks, caps and commands unchanged. First W3 runs passed on both.

## 2026-12-14: slot 1 done; qwen3.8-max API change; schedule paused

- Slot 1 finished: SFO3 15:25:38Z, RIC1 18:07:13Z (3.4 h, against ~2.1 h estimated; W1 rep1 took 1 h 57 min). Data copied to `data/main/S1_*` and logs to `data/main_logs/`; md5 matches the Droplets for all 45 jsonl files. Slot 1 spend $2.83 (RIC1 $1.97, SFO3 $0.86).
- Verified passes: W3 rep1 10/12, rep2 8/9, remote 8/8; W2 rep1 12/12, rep2 9/9, remote 7/8; W1 rep1 5/12, rep2 2/9, remote 4/8. W1 counts include the qwen failures below.
- **Provider change.** From 2026-12-14 between 15:39:09Z (last good qwen turn) and 15:49:36Z (first failure), the inference API returns HTTP 400 for qwen3.8-max with `reasoning_effort: "none"`: "none reasoning effort is not supported by qwen3.8-max model". Every qwen request after that failed (96 turns, 0 successes), including all 20 end-of-batch qwen baseline requests for W1 rep1 and rep2 (drift `missing_baseline`). Reproduced by hand at ~18:08Z: `none` and `minimal` give 400; omitting the field gives 200 with 0 reasoning tokens (n=1); `low` gives 200 with 67 reasoning tokens.
- Affected slot 1 runs (all on RIC1, all W1; W2, W3 and all SFO3 runs finished before 15:39 and are clean):
  - W1 rep1: Mode A M2 cache_on w1-26; Mode B M2 cache_on and cache_off for w1-11 and w1-26.
  - W1 rep2: Mode A M2 cache_on w1-06, w1-09, w1-17.
  - They are kept in the data with their errors and need make-up runs once M2 works again.
- Other: one gpt-oss `empty_stream` turn in W1 rep2 (17:50Z). gpt-oss's 1-token time rose from 309 to 914 ms across W1 rep1 (drift 1.957, flagged), so the W1 rep1 batch also has an inference drift flag on M1.
- **Paused** 18:09Z: `/root/STOP` written on both Droplets (operator, not the spend guard), so cron slots 2–9 will log SLOT_SKIPPED_STOP and do nothing until it's removed. Reason: the pinned M2 setting no longer works, and the standing rule is to stop and ask before changing a pinned setting. Guards still running; no slot running.
- **M2 request change approved** (owner, 2026-12-14: "Yes, omit and resume"). From 19:52Z, M2 (qwen3.8-max) requests no longer send `reasoning_effort`. Before the API change they sent `"none"`. The configured effort in `config/models.yaml` stays `none`.
  - Code changes:
    - `harness/loop.py`: new `effort_field()`; `build_body` drops the field when effort is `none`.
    - `harness/baseline.py`: uses `effort_field()`.
    - Turn rows in Mode A and Mode B now record `reasoning_effort_sent` (null when omitted). Rows from earlier runs don't have the field.
    - The harness fingerprint changes.
    - gpt-oss still sends `medium`.
  - Unit tests: OK (1 skipped).
  - Check `data/qwen_fix_check` on both Droplets: W3 w3-01.
    - RIC1: Mode A M1+M2 and an M2 replay. SFO3: remote M2.
    - qwen: 7 Mode A turns and 4 replay turns, 0 errors, 0 reasoning tokens. All qwen baseline probes OK, drift not flagged (13.5% RIC1, 4.6% SFO3).
    - Spend $0.012.
  - Methodology caveat: M2 runs before ~15:45Z sent `"none"` and later ones omit the field. Both gave 0 reasoning tokens. The server-side default could still differ from the old `none` in ways we can't see.
- STOP removed on both Droplets at 19:52Z. Slot 2 started from cron at 20:00:01Z on both.
- **Make-up MK1** (`scripts/droplet/main_makeup.sh`, RIC1 cron at 12-15 14:01Z). It waits on the slot lock behind slot 4, so it runs in the same 14:00 window as slot 1. Runs:
  - W1 rep1: Mode A M2 w1-26.
  - W1 rep1: M2 replays (cache_on, and cache_off with sampled turns) of the slot 1 M1 cache_on recordings for w1-11 and w1-26, through the new `run_w1 --replay-from`. The batch records `replay_from`.
  - W1 rep2: Mode A M2 w1-06, w1-09, w1-17.
  - Output goes to `data/main/MK1_w1_*`, which the spend guard counts.
  - Estimated cost $0.95 (max ~$1.17), from slot 1 qwen W1 costs: Mode A mean $0.133, replay $0.099–0.111. Dry run printed 3 batches; both recordings exist and load.
  - Caveat: these M2 replays run about 23 h after their M1 recordings, not next to them. That breaks interleaving for these 4 replays; flag them in the analysis.
- Interim look at slot 1 (owner asked, 2026-12-14): new `scripts/interim_report.py`, output in `data/interim_S1.txt`. It applies the `hypotheses.md` measures to slot 1 only (4 tasks per workload for rep1, 3 for rep2, n stated per figure). It is not a hypothesis test; sample sizes are far below the rules' minimums. Per-turn colocated vs remote medians were also compared by hand: remote adds about 120–250 ms to TTFT and 90–190 ms to tool_exec per turn, while whole-task differences are dominated by run-to-run variation in reasoning and decode.
- **Slot 2 done.** SFO3 20:00:01Z–21:26:55Z; RIC1 20:00:01Z–00:28:21Z (4.5 h; W1 rep1 2 h 11 min, W1 rep2 1 h 26 min). Data copied; md5 matches for all 90 jsonl files in `data/main`.
  - Errors: 1 turn in 1,634 (gpt-oss `empty_stream` at 21:20Z, W1 rep1 w1-13 M1 cache_off, stop `provider_error`). No qwen errors after the M2 change.
  - Verified passes: W3 12/12, 9/9, remote 8/8. W2 12/12, 8/9, remote 7/8. W1 rep1 0/12, rep2 3/9, remote 0/8. The W1 block 2 failures (w1-13, -19, -21, -25) are genuine hidden-test failures (assertion failures and exceptions in the edited code), not harness faults.
  - Drift flags: W1 rep1 qwen 34%; W1 rep2 gpt-oss 27.9%; W2 rep1 qwen 24.5%; W2 rep2 gpt-oss 28.1%; W1 remote gpt-oss 34.8%.
  - Spend: slot 2 $5.86 (RIC1 $4.69, SFO3 $1.18). Cumulative RIC1 $6.66 of $41, SFO3 $2.04 of $9.
  - Projection to the end [extrapolated], from per-task spend so far:
    - SFO3: $0.255 per remote task over slots 1–2, 22 tasks left → about $7.6 (85% of its cap).
    - RIC1: $0.67 per task in slot 2 (slot 1 is understated by the qwen failures), 46 tasks left plus make-up ~$1 → about $38.5 (94% of its cap).
    - Both are under their caps, with thin margins. Re-project after slot 4.
- **Slot 3 done.** SFO3 03:00:01Z–03:45:49Z; RIC1 03:00:01Z–07:22:35Z (4.4 h; W1 rep1 2 h 44 min, W1 rep2 1 h 10 min). Data copied; md5 matches for all 135 jsonl files in `data/main`.
  - Errors: 0 turn errors in 2,065 turns.
  - Verified passes: W3 12/12, 7/9, remote 8/8. W2 10/12, 9/9, remote 7/8. W1 rep1 3/12, rep2 0/9, remote 2/8. W1 failures are task-specific and genuine: w1-03 passes in every cell, and the other six fail in every cell. They fail on hidden-test assertion failures or errors, one IndentationError, and several `max_turns` stops.
  - Drift flags: gpt-oss inference on W1 remote (23.6%) and W2 remote (20.2%). The sandbox tool baseline is flagged on W1 rep1 (56.4%: no-op request median 162→254 ms, connect unchanged at ~3.3 ms) and W1 rep2 (36.9%: 148→202 ms). So the sandbox API got slower server-side between 03:28Z and 07:22Z, not the network. Flag this in the tool_exec analysis.
  - Spend: slot 3 $7.69 (RIC1 $6.42, SFO3 $1.27). Cumulative RIC1 $13.08 of $41, SFO3 $3.31 of $9, total $16.39.
  - Re-projection [extrapolated], per-task rates by workload and repeat from slots 2–3 applied to the actual remaining block sizes:
    - RIC1: $28.02 remaining plus MK1 ~$0.95 → about $42.0, which is **over its $41 cap**.
    - SFO3: $5.51 remaining → about $8.82, 98% of its cap.
    - W1 dominates: rep1 $0.665/task, rep2 $0.371/task, remote $0.270/task.
    - If nothing changes, the RIC1 guard would likely stop the run in slot 8 or 9. Flagged to the owner; caps are unchanged until they decide.
- **Caps raised** (owner, 2026-12-15: "Raise to $45 / $10"). At 15:28:46Z RIC1's guard was restarted with cap 45 and SFO3's at 15:28:49Z with cap 10. Each Droplet has one guard process and no STOP file. Spend at that moment: RIC1 $14.74, SFO3 $4.18. Slot 4 and MK1 were running on RIC1, and SFO3 slot 4 had already finished. `main_guard.sh` comment and `main_run_plan.md` updated.
- **Slot 4 done.** SFO3 14:00:01Z–14:59:10Z; RIC1 14:00:01Z–17:29:46Z (3.5 h; W1 rep1 1 h 43 min, W1 rep2 1 h 26 min). Data copied; md5 matches for all 180 slot 1–4 jsonl files (MK1 still running, not yet copied).
  - Errors: 0 turn errors in 1,546 turns.
  - Verified passes: W3 9/9, 9/9, remote 6/6. W2 9/9, 9/9, remote 6/6. W1 rep1 6/9, rep2 3/9, remote 3/6.
  - Drift flags: gpt-oss inference on W2 rep2 (20.0%) and W3 remote (25.3%).
  - Spend: slot 4 $4.36 (RIC1 $3.49, SFO3 $0.87). Cumulative over S1–S4: RIC1 $16.57 of $45, SFO3 $4.18 of $10.
  - MK1 waited 12,525 s behind slot 4 on the slot lock, as designed. It logged `SLOT_DELAYED MK1` and started at 17:29:46Z. Slot 5 cron is at 20:00Z, and slot 5 waits on the same lock if MK1 is still running.
  - `watch_slot.sh` now ignores the expected `SLOT_DELAYED MK1` line.
  - Re-projection [extrapolated], rates from slots 2–4:
    - RIC1: $22.16 remaining + MK1 ~$0.95 → about $39.7 (88% of $45).
    - SFO3: $4.53 remaining → about $8.71 (87% of $10).
- **MK1 done.** 17:29:46Z–17:42:20Z (12.5 min). 0 turn errors in 211 turns. Every M2 turn omitted `reasoning_effort` (`reasoning_effort_sent` null). Spend $1.20, over the $0.95 estimate and just over the $1.17 maximum.
  - Mode A w1-26 rep1: 0/1 passed.
  - Mode A rep2 w1-06, w1-09, w1-17: 1/3 passed. qwen inference drift is flagged on this batch (38.3%).
  - `--replay-from` worked as intended. The batch records `replay_from`, and every replay row carries the source recording's run id.
    - w1-11: 26 cache_on turns plus 8 sampled cache_off turns, against a 26-turn recording.
    - w1-26: 50 cache_on turns plus 8 sampled cache_off turns, against a 50-turn recording.
    - max_gap 0.001 s.
  - Slot 1's 8 failed qwen runs are now all covered.
- **Slot 5 done.** SFO3 20:00:01Z–20:37:52Z; RIC1 20:00:01Z–22:11:40Z (2.2 h). Data copied; md5 matches for all 239 jsonl files (S1–S5 and MK1).
  - Errors: 0 turn errors in 1,445 turns.
  - Verified passes: W3 9/9, 9/9, remote 5/6. W2 9/9, 9/9, remote 6/6. W1 rep1 3/9, rep2 0/9, remote 2/6.
  - Drift flags: qwen on W2 rep2 (20.2%), gpt-oss on W3 rep1 (33.7%).
  - Spend: slot 5 $3.78 (RIC1 $3.09, SFO3 $0.69). Cumulative: RIC1 $20.86 of $45 (including MK1), SFO3 $4.87 of $10.
  - Re-projection [extrapolated], rates from slots 2–5:
    - RIC1: about $37.8 (84% of $45).
    - SFO3: about $8.3 (83% of $10).
- **Slot 6 done.** SFO3 03:00:01Z–03:33:47Z; RIC1 03:00:02Z–06:06:41Z (3.1 h). Data copied; md5 matches for all 284 jsonl files.
  - Errors: 2 turns in 1,568, both gpt-oss `empty_stream` (HTTP 200, no content) in W1 rep1 Mode A M1 cache_on: w1-04 turn 23 at 03:22:00Z and w1-18 turn 33 at 04:14:25Z. They are kept in the data. **Correction (12-17):** both runs ended there (`stop_reason` = provider_error); they did not carry on, as first written.
  - Verified passes: W3 8/9, 11/12, remote 6/6. W2 7/9, 11/12, remote 5/6. W1 rep1 3/9, rep2 5/12, remote 2/6.
  - Drift flags: gpt-oss on W1 rep1 (60.9%, the largest so far), qwen on W2 rep2 (21.8%).
  - Spend: slot 6 $4.44 (RIC1 $3.53, SFO3 $0.91). Cumulative: RIC1 $24.39 of $45, SFO3 $5.78 of $10.
  - Re-projection [extrapolated], rates from slots 2–6: RIC1 about $36.5 (81% of $45), SFO3 about $8.4 (84% of $10).
- **Slot 7 done.** SFO3 14:00:01Z–14:55:49Z; RIC1 14:00:01Z–17:23:48Z (3.4 h). Data copied; md5 matches for all 329 jsonl files.
  - Errors: 2 turns in 1,734.
    - One gpt-oss `empty_stream` at 15:48:26Z (W1 rep1 w1-29, M1).
    - One qwen HTTP 500 at 17:10:18Z (W1 rep2 w1-25, M2 cache_on, turn 1), which ended that run.
  - Verified passes: W3 9/9, 12/12, remote 5/6. W2 8/9, 12/12, remote 5/6. W1 0/9, 0/12, remote 0/6. Every W1 failure is a hidden-test failure (exit 1). These tasks (w1-13, -19, -20, -21, -25, -27, -29) also failed in their earlier repeats.
  - Drift flags: gpt-oss on W1 rep1 (31.3%), W1 rep2 (44.3%) and W3 rep2 (23.5%); qwen on W2 rep1 (20.6%). W1 rep2's qwen end baseline is `missing_baseline`: all 20 requests failed at about 17:23Z.
  - Spend: slot 7 $4.75 (RIC1 $3.75, SFO3 $1.00). Cumulative: RIC1 $28.14 of $45, SFO3 $6.78 of $10.
  - Re-projection [extrapolated], slots 2–7: RIC1 about $36.0 (80%), SFO3 about $8.6 (86%).
  - **qwen outage.** A manual probe from RIC1 at 17:27:46Z (one 16-token request per model): qwen3.8-max returned HTTP 500, "no endpoints available: request rejected pre-queue". gpt-oss returned 200 in 1.96 s. This is a provider-side outage, not a request-format change. Slot 8 starts at 20:00Z. Asked the owner whether to hold it. The w1-25 rep2 M2 run needs a make-up.
- Owner decision 2026-12-16: "Hold if still down". A gate script on the laptop probes qwen3.8-max from RIC1 at 19:50Z (3 tiny requests, 20 s apart). If all 3 fail, it writes `/root/STOP` on both Droplets and logs `HOLD_S8`. Slot 8 then logs SLOT_SKIPPED_STOP and gets rescheduled once qwen recovers. If any request succeeds, slot 8 runs as scheduled.
- 19:51Z gate: qwen3.8-max returned 200 on all 3 probes, so slot 8 was not held and runs at 20:00Z as scheduled. Outage window: at least 17:10Z to 17:27Z, and over by 19:50Z.
- **Slot 8 done.** SFO3 20:00:01Z–20:44:24Z; RIC1 20:00:01Z–22:42:18Z (2.7 h). Data copied; md5 matches for all 374 jsonl files.
  - Errors: 1 turn in 1,764, a gpt-oss `empty_stream` at 20:33:37Z (W1 rep1 w1-02, M1). No qwen errors after the outage.
  - Verified passes: W3 9/9, 12/12, remote 6/6. W2 9/9, 10/12, remote 6/6. W1 rep1 3/9, rep2 2/12, remote 2/6.
  - Drift flags: gpt-oss on W1 remote (20.7%), W1 rep2 (32.2%), W2 rep2 (20.5%) and W3 rep1 (20.6%); qwen on W1 rep1 (26.8%), W2 rep1 (24.6%) and W2 rep2 (28.7%).
  - Spend: slot 8 $5.11 (RIC1 $4.18, SFO3 $0.93). Cumulative: RIC1 $32.32 of $45, SFO3 $7.71 of $10.
  - Re-projection [extrapolated], slots 2–8, slot 9 left: RIC1 about $36.1 (80%), SFO3 about $8.6 (86%).
- **Make-up MK2** (`scripts/droplet/main_makeup2.sh`, RIC1 cron 12-17 03:01Z, queued on the slot lock behind slot 9) re-runs the slot 7 failure: Mode A M2 cache_on, w1-25, repeat 2, written to `data/main/MK2_w1_rep2`. Estimated about $0.13 at the MK1 Mode A rate; the dry run printed 1 batch. This is under the plan's failure policy (same block and repeat, inside the cap). `watch_slot.sh` now ignores every `SLOT_DELAYED MK*` line.
- **Slot 9 done.** SFO3 03:00:01Z–03:31:09Z; RIC1 03:00:01Z–05:45:24Z. 0 turn errors in 1,518 turns.
  - Verified passes: W3 9/9, 9/9, remote 6/6. W2 9/9, 9/9, remote 6/6. W1 rep1 0/9, rep2 3/9, remote 0/6.
  - Drift flags: gpt-oss on W1 rep1 (46.0%) and W3 remote (24.6%); sandbox tool on W1 rep1 (21.9%).
  - Spend: slot 9 $3.95 (RIC1 $3.13, SFO3 $0.82).
- **MK2 done.** 05:45:24Z–05:48:38Z; it waited 9,863 s on the slot lock. w1-25 M2 rep2: 40 turns, 0 errors, 0/1 passed, $0.22.
- **All scheduled slots are done.** Data copied; md5 matches for all 424 jsonl files.
  - Main-run spend: RIC1 $35.67 of $45, SFO3 $8.53 of $10, total $44.20.
  - Turn errors: 103 in 15,393 turns. 96 of them are the slot 1 qwen HTTP 400s.
- **Coverage check (12-17).** 11 Mode A runs ended with `stop_reason` provider_error:
  - 6 qwen runs are covered by make-ups (MK1 5, MK2 1).
  - 6 gpt-oss (M1) runs ended on `empty_stream` and are **not** made up yet:
    - S1 w1-09 cache_on rep2
    - S2 w1-13 cache_off rep1
    - S6 w1-04 and w1-18 cache_on rep1
    - S7 w1-29 cache_on rep1
    - S8 w1-02 cache_on rep1
  - The four rep1 cache_on runs were also the Mode B recording sources. Their replays used the truncated recordings, which is valid per turn but shorter; flag this in the analysis.
  - A make-up for the 6 runs (MK3, Mode A M1 only) would cost about $0.33–0.54. That's 6 runs at the M1 W1 Mode A mean of $0.055 or the max of $0.090. Asked the owner before teardown.
- **Make-up MK3** (owner: "Run make-ups", 2026-12-17). `scripts/droplet/main_makeup3.sh` re-runs the 6 gpt-oss Mode A runs that ended on empty_stream: rep1 cache_on w1-02, -04, -18, -29; rep1 cache_off w1-13; rep2 cache_on w1-09. Output goes to `data/main/MK3_w1_*`. Started by hand on RIC1 at 15:12:50Z, inside the 14:00 window. Estimate $0.33–0.54. These runs are off-slot and 1–3 days after their originals; flag them in the analysis.
- **MK3 done.** 15:12:50Z–15:50:59Z (38 min). All 6 runs completed with 0 turn errors:
  - rep1 cache_on: w1-02, -04, -18 and -29 all reached final_answer; 2/4 passed.
  - rep1 cache_off: w1-13 reached final_answer; 0/1 passed.
  - rep2: w1-09 stopped at max_turns; 0/1 passed.
  - No drift flags. Cost $0.30, under the estimate.
  - Every Mode A run that ended on provider_error now has a completed make-up.
- **Main run complete.** Data copied; md5 matches for all 439 jsonl files. Final spend: RIC1 $35.98 of $45, SFO3 $8.53 of $10, total **$44.51**. Teardown is waiting for owner approval.
- **Pre-teardown archive** (owner: "Gather everything", 2026-12-17). Saved to `data/droplet_archive/`, which has its own README.
  - Droplet `data/` minus `main`: 558 files from RIC1 and 192 from SFO3, md5 matched. That includes 735 recordings, 557 of which were not on the laptop before.
  - Logs, crontabs and the mock server journal.
  - `environment.txt`: harness code md5 is identical to the laptop apart from a `main_guard.sh` comment and the host-only make-up scripts. DNS: inference.do-ai.run resolves to <ric1-edge> on RIC1 and <sfo3-edge> on SFO3.
  - `network.txt`: ping to inference averages 0.23 ms from RIC1 and 0.27 ms from SFO3; RIC1↔SFO3 averages 85.7 ms.
  - DigitalOcean Monitoring metrics: the full window at about 11-min resolution, plus 4-hour chunks for finer resolution.
  - Private copies in `internal/`: Droplet and firewall JSON, and `internal/w2/kb_final_export.json` (KB, all 245 data sources, indexing jobs, DB settings).
  - The DB admin password and URI that the API returned were redacted from the file, and a search confirms no credentials are on disk. They did appear once in session output, which is moot once the DB is destroyed in teardown.
- **Teardown** (owner: "Yes, tear down", 2026-12-17).
  - Crontabs cleared and guards stopped on both Droplets; nothing was running.
  - Deleted Droplets alp-orch-ric1 (<ric1-droplet-id>) and alp-orch-sfo3 (<sfo3-droplet-id>).
  - Deleted firewalls alp-orch-ric1-fw and alp-orch-sfo3-fw.
  - `scripts.setup_w2_kb destroy` deleted KB alp-w2-docs and its OpenSearch DB; the state file was renamed to `internal/w2/kb.destroyed.json`.
  - Checked afterwards: 0 alp-* Droplets, 0 alp-* firewalls, 0 alp-w1 sandboxes. The DB is not in the list, and the KB returns HTTP 404.
  - No other resources were touched. Phase 4 (main run) is closed; next is Phase 5 analysis.
- **Phase 5 analysis** (owner: "Start analysis", 2026-12-17).
  - Scripts: `scripts/analyze.py` writes `results/analysis.json` and `analysis.txt` (10,000 clustered-bootstrap resamples by task_id); `scripts/charts.py` writes six charts to `results/charts/` (SVG, PNG and CSV).
  - `notes/hypotheses.md` hash re-checked: unchanged, `05cc7ef5…1990`.
  - Included: 720 Mode A runs (every colocated cell 60 runs / 30 tasks, every remote cell 30 / 30) and 360 replays. 11 Mode A runs and 4 replays were excluded for turn errors; all were replaced by make-ups, and no task/cell/repeat is duplicated.
  - Pre-registered outcomes:
    - H1: fails for gpt-oss, holds for qwen.
    - H2: holds for both (gpt-oss 40.8%, qwen 25.4%).
    - H3: fails for gpt-oss (1.7%), holds for qwen (10.4%).
    - H4: fails for gpt-oss, holds for qwen.
    - H5: holds for both.
  - Fragile results flagged for Checkpoint 5:
    - qwen H2 is below 25% under the Theil–Sen fit (19.4%), the matched sampled-turn comparison (19.7%) and the late/truncated-replay exclusion (24.99%).
    - qwen H3's CI [9.8, 11.4] crosses 10%.
    - H5 task-level CIs include 0 in W1 and W2; per-turn TTFT and tool deltas are clear.
  - New methodology finding: SFO3 resolves inference to a local edge. The connect-based network estimate therefore misses the ~72–108 ms per call that a remote orchestrator adds to TTFT.
  - `results/summary.md` was drafted for Checkpoint 5. Methodology, article inputs and README wait for review.
- **Checkpoint 5** (owner: "Accept labels", 2026-12-17). Summary labels: inconclusive for qwen H2 and H3; all others as the pre-registered rule; H5 supported, with the note that task-level CIs are wide. `results/summary.md` was marked reviewed. Next: methodology, article inputs, README.

## 2026-12-17: Phase 6 write-up deliverables

- Wrote `results/methodology.md`, `notes/article_inputs.md` (claims supported and not supported, each with its source number) and the public `README.md` (rerun steps, env vars `MODEL_ACCESS_KEY` and `DIGITALOCEAN_TOKEN`, script flags taken from the argparse definitions).
- Checked every number in methodology.md against `results/analysis.json`, this log or the scripts. Article inputs quote only `results/summary.md` figures.
- Public-safety edits:
  - Replaced the private edge addresses in summary.md RQ4 with a description.
  - Redacted Droplet IDs, the project name and the SSH key name in this log and `notes/pilot_plan.md`.
- Secret scan: neither key value appears in any file outside `internal/`, and no token patterns were found.
- Open items for publication (raw data not edited):
  - `data/main/*_remote/batches.jsonl` records the destroyed RIC1 Droplet's public IP in `mock_api` / `docs_server`.
  - `data/droplet_archive/`, `data/main_logs/` and `notes/verification.md` contain host and edge addresses.
  - Local pilot and smoke data (`data/checkpoint1`, `data/*smoke*`, `data/w1_*`, `data/w2_cap20k_check`, `data/cp2_check`) record laptop paths that include the user name.
- Owner decision (2026-12-17, "Leave out of public repo"): the files and folders with addresses or paths are added to `.gitignore`. Those are `data/droplet_archive/`, `data/main_logs/`, `notes/verification.md` and the 10 local pilot and smoke-data folders. The two config header comments that pointed at verification.md were reworded (comments only, no pinned values changed). `data/main` is still published, pending a decision, because the analysis and the README's reproduce steps need it. Its 18 remote W2 and W3 `batches.jsonl` files (S1–S9) still contain the destroyed Droplet's IP.
- Owner decision (2026-12-17, "Mask IP in data/main"):
  - In the 18 remote W2 and W3 `batches.jsonl` files, the Droplet IP in `mock_api` / `docs_server` is replaced with `ric1-droplet`. Originals are kept in `internal/data_main_unmasked/` (gitignored).
  - These files' checksums no longer match the md5s recorded during the run.
  - A full rerun of `python -m scripts.analyze` gives byte-identical `analysis.json` and `analysis.txt`.
  - No public IP remains in `data/main`.
- Owner decision (2026-12-17, "Yes, amend commit"): `data/recordings/W2/` stores full tool results, including fetched docs page text. It's now gitignored and removed from the initial commit by amending, before any push. The analysis and charts don't read recordings. A search for snippets from 429 docs pages found that text in no other tracked file.
- 2026-12-17: owner asked for a new public repo. Created https://github.com/Jameshskelton/agent-loop-latency and pushed `main` at 39d2e8b (893 files). Checked that no gitignored path, including internal/, W2 recordings, Droplet archives and logs, the corpus docs and verification notes, is on GitHub.
