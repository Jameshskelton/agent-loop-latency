"""Run W2 (retrieval agent: KB search + doc fetch) in Mode A and/or Mode B.

  python3 -m scripts.run_w2 --tasks all --models M1,M2 --cache cache_on --modes A,B \
      --server local --placement local --out data/w2

search goes to the knowledge base retrieve endpoint (kbaas.do-ai.run; KB id from internal/w2/kb.json).
fetch goes to the docs route of the RIC1 HTTP service; --server local starts it on 127.0.0.1
(development only). Success = answer facts AND retrieval used AND a gold doc cited (tasks.grade).
"""
from __future__ import annotations

import argparse
import platform
import random
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import yaml

from harness import baseline
from harness.loop import Cell, _append_jsonl, run_task
from harness.providers import InferenceClient
from harness.recorder import load_recording, replay
from harness.timing import utc_now
from harness.tools.mock_http import MockHTTPClient
from harness.tools.retrieval import KBClient, RetrievalTools
from scripts.run_w1 import harness_fingerprint
import json
from scripts.validate_w2_tasks import load_corpus
from workloads.w2.tasks import TASKS, grade

ROOT = Path(__file__).resolve().parent.parent


def start_local_server(median_ms: float, sigma: float) -> tuple[subprocess.Popen, str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "mock_api_server.server", "--port", str(port),
                             "--median-ms", str(median_ms), "--sigma", str(sigma)], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            if MockHTTPClient(url).request("GET", "/healthz")[0] == 200:
                return proc, url
        except OSError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("mock API server did not start")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="all")
    ap.add_argument("--models", default="M1")
    ap.add_argument("--cache", default="cache_on")
    ap.add_argument("--modes", default="A,B")
    ap.add_argument("--replay-cache", default="cache_on,cache_off")
    ap.add_argument("--cells", help="Mode A cells as slot:cache list, e.g. M1:cache_on,M1:cache_off,M2:cache_on "
                    "(overrides --models x --cache; lean design)")
    ap.add_argument("--replay-models", help="Mode B models (default: --models)")
    ap.add_argument("--replay-turns", choices=["all", "sampled"], default="all",
                    help="sampled: cache_off replays send ~8 sampled turns (lean design, W1)")
    ap.add_argument("--server", default="local", help="'local' or the mock API base URL")
    ap.add_argument("--placement", default="local")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--out", default="data/w2")
    ap.add_argument("--baseline-probes", type=int, default=None)
    ap.add_argument("--effort-override", help="exploration only: reasoning_effort for every model")
    ap.add_argument("--system-prompt", help="exploration only: alternative system prompt file")
    a = ap.parse_args()

    models_cfg = yaml.safe_load((ROOT / "config/models.yaml").read_text())
    run_cfg = yaml.safe_load((ROOT / "config/run.yaml").read_text())
    w2 = run_cfg["W2"]
    rcfg = w2["retrieve"]
    kb_uuid = json.loads((ROOT / "internal/w2/kb.json").read_text())["kb_uuid"]
    corpus = load_corpus()
    max_out = models_cfg["defaults"]["max_completion_tokens"]
    max_chars = w2.get("tool_result_max_chars", models_cfg["defaults"]["tool_result_max_chars"])
    n_probe = a.baseline_probes or run_cfg["baseline_rtt"]["probes"]
    system_prompt = (ROOT / (a.system_prompt or w2["system_prompt"])).read_text()
    if a.cells:
        cells_a = [tuple(x.split(":")) for x in a.cells.split(",")]
        a.cache = ",".join(dict.fromkeys(c for _, c in cells_a))
        a.models = ",".join(dict.fromkeys(m for m, _ in cells_a))
    else:
        cells_a = [(m, c) for m in a.models.split(",") for c in a.cache.split(",")]
    replay_slots = (a.replay_models or a.models).split(",")
    slots = list(dict.fromkeys(a.models.split(",") + replay_slots))   # every model probed in baselines
    modes = a.modes.split(",")
    tasks = TASKS if a.tasks == "all" else [t for t in TASKS if t["task_id"] in a.tasks.split(",")]
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rec_dir = ROOT / "data/recordings"

    def cell(slot, cache):
        m = models_cfg["models"][slot]
        return Cell(slot, m["id"], a.effort_override or m["reasoning_effort"], cache, a.placement)

    proc = None
    if a.server == "local":
        proc, url = start_local_server(run_cfg["W3"]["mock_api"]["median_ms"], run_cfg["W3"]["mock_api"]["sigma"])
    else:
        url = a.server
    client = MockHTTPClient(url)
    kb = KBClient(kb_uuid)
    inf = InferenceClient()
    batch_id = str(uuid.uuid4())
    batch = {"batch_id": batch_id, "workload": "W2", "placement": a.placement, "host": platform.node(),
             "python": platform.python_version(), "platform": platform.platform(),
             "harness_fingerprint": harness_fingerprint(), "docs_server": url if a.server != "local" else "local",
             "retrieval_backend": "kb_retrieve", "alpha": rcfg["alpha"], "k_default": rcfg["k_default"],
             "k_max": rcfg["k_max"], "tool_result_max_chars": max_chars,
             "started_utc": utc_now(), "modes": modes, "cells_a": [f"{m}:{c}" for m, c in cells_a], "replay_models": replay_slots,
             "replay_cache": a.replay_cache.split(","), "replay_turns": a.replay_turns, "order": "interleaved_per_task, shuffled (seed=batch_id)", "tasks": [t["task_id"] for t in tasks],
             "effort_override": a.effort_override, "system_prompt": a.system_prompt or w2["system_prompt"]}
    probe = lambda: [baseline.inference_baseline(inf, models_cfg["models"][s]["id"],
                                                 models_cfg["models"][s]["reasoning_effort"], n_probe)
                     for s in slots] + [baseline.http_tool_baseline(url, n_probe),
                                                         baseline.kb_baseline(kb_uuid, rcfg["alpha"], n_probe)]
    try:
        print("baseline (start)...", flush=True)
        batch["baseline_start"] = probe()
        # Interleaved per task (owner decision at Checkpoint 2): a task's Mode A cells, then its replays,
        # so Mode A and Mode B for a task run close together in time. Cell order is shuffled within each
        # step (design section 7), seeded by the batch id so it can be reproduced.
        recordings = {}
        rng = random.Random(batch_id)
        for t in tasks:
            task_id = t["task_id"]
            if "A" in modes:
                order = [(s, c) for s in slots for c in a.cache.split(",") if (s, c) in cells_a]
                rng.shuffle(order)
                for slot, cache in order:
                    c = cell(slot, cache)
                    tools = RetrievalTools(kb, client, rcfg["alpha"], rcfg["k_default"], rcfg["k_max"])
                    r = run_task(t, c, tools, inf, out, system_prompt, max_out, max_turns=w2["max_turns"],
                                 mode="A", repeat=a.repeat, workload="W2", tool_result_max_chars=max_chars,
                                 recording_dir=rec_dir, batch_id=batch_id)
                    g = grade(t, tools.searched, tools.fetched, r.final_answer, corpus)
                    _append_jsonl(out / "verify.jsonl", {"run_id": r.run_id, "task_id": t["task_id"],
                                                         "cell": c.as_dict(), "batch_id": batch_id, **g})
                    print(f"A {t['task_id']} {slot} {cache}: stop={r.stop_reason} turns={r.turns} "
                          f"calls={r.valid_tool_calls}/{r.invalid_tool_calls} total={r.task_total_ms / 1000:.1f}s "
                          f"pass={g['passed']}" + ("" if g["passed"] else f" missing={g['answer_missing']} retrieved={g['retrieved']} cited_gold={g['cited_gold']}"),
                          flush=True)
                    if slot == "M1" and cache == "cache_on":
                        recordings[t["task_id"]] = r.recording
            if "B" in modes and task_id in recordings:
                rec = load_recording(recordings[task_id])
                rorder = [(s, c) for s in replay_slots for c in a.replay_cache.split(",")]
                rng.shuffle(rorder)
                for slot, cache in rorder:
                    s = replay(rec, cell(slot, cache), inf, out, max_out, repeat=a.repeat, batch_id=batch_id,
                               sample_cache_off=a.replay_turns == "sampled")
                    print(f"B {task_id} {slot} {cache}: turns={s['turns']} errors={len(s['errors'])}", flush=True)
        print("baseline (end)...", flush=True)
        batch["baseline_end"] = probe()
        batch["baseline_drift"] = [{"target": s["target"], "model_id": s.get("model_id"), **baseline.drift(s, e)}
                                   for s, e in zip(batch["baseline_start"], batch["baseline_end"])]
    finally:
        batch["ended_utc"] = utc_now()
        _append_jsonl(out / "batches.jsonl", batch)
        client.close()
        kb.close()
        if proc is not None:
            proc.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
