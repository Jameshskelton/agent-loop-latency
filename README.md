# Where latency goes in a tool-calling agent loop

A harness that times every part of every turn of a tool-calling agent: orchestration, time to first token, reasoning, decoding, stream close, tool parsing, each tool call. It also includes the data and analysis from a study run on DigitalOcean Serverless Inference in December 2026.

- **Results:** [`results/summary.md`](results/summary.md)
- **How it was measured:** [`results/methodology.md`](results/methodology.md)
- **What the data does and doesn't support:** [`notes/article_inputs.md`](notes/article_inputs.md)

## Layout

| Path | What it holds |
|---|---|
| `harness/` | The agent loop (`loop.py`), streaming client with per-span timing (`providers.py`, `timing.py`), connect-time baselines (`baseline.py`), the JSONL recorder, and tool back-ends (`tools/`) |
| `workloads/w1` | Coding agent: 30 tasks on a fixture repository, with hidden tests |
| `workloads/w2` | Retrieval agent: 30 research questions over a public docs snapshot. The manifest is committed; the page text is not (see below) |
| `workloads/w3` | Ops agent: 30 customer-support scenarios |
| `mock_api_server/` | HTTP server for W3's order API and W2's `fetch`. It injects lognormal latency |
| `config/` | Pinned models, request settings, prices, regions and run settings |
| `scripts/` | Runners, setup, analysis and charts (below). `scripts/droplet/` holds the scheduling scripts used for the main run |
| `notes/` | Pre-registered hypotheses (`hypotheses.md`), run plan and run log |
| `data/main` | Raw per-turn and per-run JSONL from the main run, and the input to the analysis |
| `results/` | `analysis.json` / `analysis.txt`, summary, methodology and charts (SVG, PNG and CSV) |

## Reproduce the analysis from the published data

No account or API key is needed.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt numpy==1.26.4 matplotlib==3.10.3
python -m scripts.analyze      # writes results/analysis.json and analysis.txt (10,000 bootstrap resamples, a few minutes)
python -m scripts.charts       # writes results/charts/*.svg|png|csv
```

`python -m scripts.analyze --boot 1000` gives a quicker, slightly noisier run. Seeds are fixed, so a full run reproduces the published numbers.

## Rerun the experiment

### What you need

- **Python 3.11 or later** (the main run used 3.12.3 on Ubuntu 24.04) and `pip install -r requirements.txt`.
- **A DigitalOcean account** with Serverless Inference access, and these environment variables:

  | Variable | Used for |
  |---|---|
  | `MODEL_ACCESS_KEY` | Serverless Inference model access key (all workloads) |
  | `DIGITALOCEAN_TOKEN` | API token for the W1 sandbox and the W2 knowledge base (W1, W2 and setup) |

  Keys are read from the environment only. The harness never writes them to disk. Keep them in a file outside the repository and `source` it. `*.env` and `internal/` are gitignored.
- **Costs.** The main run's inference cost about $45, and Droplets, the sandbox and the knowledge base cost more on top. `python -m scripts.spend data/<dir>` reports inference spend from the recorded token counts. Prices live in `config/models.yaml`; check them against current pricing first.

### One-time setup

- **W2 corpus.** Re-snapshot the docs pages, then check them against the committed manifest's hashes:
  ```bash
  python -m scripts.snapshot_w2_corpus
  python -m scripts.snapshot_w2_corpus --verify
  ```
  Pages that have changed since 2026-12-10 will fail the hash check, and that changes W2 results.
- **W2 knowledge base.** Create it in RIC1. Resource IDs go to `internal/w2/kb.json`, which is gitignored:
  ```bash
  python -m scripts.setup_w2_kb create [--project <name>]
  python -m scripts.setup_w2_kb status
  ```
  Run `python -m scripts.setup_w2_kb destroy` when you're done. It deletes the KB and the OpenSearch database recorded in the state file. Confirm in the control panel that both are gone.
- **Mock API and docs server** (W2 `fetch`, W3 tools). The study ran it as a systemd unit on the colocated Droplet (`scripts/droplet/alp-mock.service`):
  ```bash
  python -m mock_api_server.server --host 0.0.0.0 --port 8088 --median-ms 150 --sigma 0.5
  ```
  For development, `--server local` on the runners starts it on 127.0.0.1. Expose it only to your own orchestrator hosts, for example with a cloud firewall.
- **W1 sandbox.** `run_w1` creates a Managed Agents Harness Runtime sandbox (`mars-2vcpu-4gb`, RIC1, no egress), uploads the fixture repository, and removes the sandbox at the end. Pass `--keep-sandbox` to keep it.

### Running

The three runners share the same flags:

```bash
# Smoke test: one W3 task, gpt-oss, live run then replays with caching on and off
python -m scripts.run_w3 --tasks w3-01 --models M1 --modes A,B --server local --out data/try_w3
```

| Flag | Meaning |
|---|---|
| `--tasks` | Comma-separated task IDs (`all` for W2 and W3) |
| `--modes A,B` | A is a live run. B replays the batch's gpt-oss caching-on recording to every model in `--replay-models` with `--replay-cache` |
| `--cells M1:cache_on,M1:cache_off,M2:cache_on` | Mode A model × cache cells, run in random order |
| `--replay-turns all\|sampled` | Replay every turn, or turns 1, 2, 4, 8, 12, 16, 24 and the last turn (W1 without caching) |
| `--repeat N` | Repeat index recorded with each run |
| `--placement colocated\|remote` | Label for where the orchestrator runs |
| `--server URL` | Mock API and docs server (W2 and W3) |
| `--out DIR` | Output directory: `batches.jsonl` (environment and baselines), `tasks.jsonl`, `turns.jsonl`, `spans.jsonl` and, for live runs, `verify.jsonl` |

Each batch probes inference and tool connect times at its start and end. `--baseline-probes` overrides the probe count.

`scripts/droplet/main_slot.sh` shows the exact commands each time slot ran, colocated and remote. `main_blocks.py` holds the task blocks, and `main_crontab.sh` the schedule. Those scripts assume the study's Droplet layout. Read them as a record, not as a turnkey deployment. Change the paths and server URLs before using them.

Write the main run's outputs to `data/main/<batch>/` and `python -m scripts.analyze` will pick them up. Exclusion and make-up rules are in `results/methodology.md`.

### Pinned settings

The study's conclusions depend on these values, so change them deliberately and record the change:
- **Models and request settings** (`config/models.yaml`):
  - `openai-gpt-oss-120b`, reasoning `medium`;
  - `qwen3.8-max`, with no `reasoning_effort` sent;
  - temperature 0, `max_completion_tokens` 4096.
- **Caching:** a `prompt_cache_key` per task run for caching on, and a new key per request for caching off.
- **Run settings** (`config/run.yaml`): turn limits of 50 / 20 / 12, the tool-result cap, and the mock latency distribution.
- **Placements** (`config/regions.yaml`): RIC1 colocated, SFO3 remote, both on `s-2vcpu-4gb-intel` Droplets.

## Tests

```bash
python -m unittest tests.test_timing
```

## Notes

- **W2 page text.** The docs page text in `workloads/w2/corpus/docs/` isn't distributed; the snapshot script re-fetches it, and `--verify` reports pages that are missing or have changed. The manifest records each page's source URL, last-modified date and SHA-256.
- **Network estimates.** Network time is estimated from TCP+TLS connect baselines, not measured per turn. From some regions the inference hostname resolves to a region-local edge, so the estimate understates the cost of reaching the model. See `results/methodology.md`.
- **What isn't published.** These are kept out because they contain host addresses or local paths: Droplet archives and logs, Phase 0 verification notes, and pilot and smoke-test data. W2 recordings (`data/recordings/W2`) are also kept out, because they contain fetched docs page text. `data/main` (the analysis input) and the W1 and W3 recordings are published, with the mock and docs server's address masked as `ric1-droplet`.
