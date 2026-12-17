"""Run W1 (coding agent in a Harness Runtime sandbox) in Mode A and/or Mode B.

  python3 -m scripts.run_w1 --tasks w1-01 --models M1 --cache cache_on --modes A,B \
      --replay-cache cache_on,cache_off --placement local --out data/checkpoint1

Mode A: live loop; tools execute in the sandbox; each run is recorded; the hidden test runs afterwards.
Mode B: replays this batch's Mode A recording of each task (from M1 + cache_on, design section 6)
        for every requested model and cache level.

Setup and teardown (sandbox create, repo upload, hidden test, remove) are not timed as spans.
The sandbox session and any Environment Config created for it are removed at the end unless
--keep-sandbox is given. Credentials come from MODEL_ACCESS_KEY and DIGITALOCEAN_TOKEN only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import yaml

from harness import baseline
from harness.loop import Cell, _append_jsonl, run_task
from harness.providers import InferenceClient
from harness.recorder import load_recording, replay
from harness.timing import utc_now
from harness.tools.sandbox import SandboxClient, SandboxTools, run_hidden_test, upload_repo
from workloads.w1.prepare import VERIFY_FILE, build_repo, tar_bytes
from workloads.w1.tasks import build_task

ROOT = Path(__file__).resolve().parent.parent


def doctl(*args: str, check: bool = True) -> str:
    p = subprocess.run(["doctl", "harness-runtime", *args, "--interactive=false"], capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"doctl harness-runtime {args[0]} failed: {p.stderr.strip()[:400]}")
    return p.stdout


def config_ids() -> set[str]:
    out = doctl("config", "list", "--format", "ID", "--no-header", check=False)
    return {l.strip() for l in out.splitlines() if l.strip()}


def create_sandbox(cfg: dict) -> tuple[str, str, list[str]]:
    name = f"alp-w1-{uuid.uuid4().hex[:8]}"
    before = config_ids()
    spec = {"name": name, "harness": "none", "size": cfg["size"], "egress": cfg["egress"]}
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        yaml.safe_dump(spec, f)
        spec_path = f.name
    t0 = time.time()
    doctl("create", "--spec", spec_path)
    Path(spec_path).unlink()
    sid = None
    for line in doctl("list", "--format", "SessionID,Name", "--no-header").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == name:
            sid = parts[0]
    if sid is None:
        raise RuntimeError(f"created session {name} not found in list")
    new_configs = sorted(config_ids() - before)
    print(f"sandbox {name} ready in {time.time() - t0:.1f}s (new environment configs: {len(new_configs)})")
    return name, sid, new_configs


def remove_sandbox(name: str, configs: list[str]) -> None:
    doctl("remove", name, check=False)
    for cid in configs:
        doctl("config", "delete", cid, check=False)
    left = [l for l in doctl("list", "--format", "Name", "--no-header", check=False).splitlines() if l.strip() == name]
    print(f"sandbox {name} removed: {not left}; configs deleted: {len(configs)}")


def harness_fingerprint() -> str:
    h = hashlib.sha256()
    for p in sorted((ROOT / "harness").rglob("*.py")) + sorted((ROOT / "workloads/w1").rglob("*.py")):
        h.update(p.read_bytes())
    return h.hexdigest()[:12]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True, help="comma-separated task ids")
    ap.add_argument("--models", default="M1")
    ap.add_argument("--cache", default="cache_on", help="Mode A cache level(s)")
    ap.add_argument("--modes", default="A,B")
    ap.add_argument("--replay-cache", default="cache_on,cache_off")
    ap.add_argument("--cells", help="Mode A cells as slot:cache list, e.g. M1:cache_on,M1:cache_off,M2:cache_on "
                    "(overrides --models x --cache; lean design)")
    ap.add_argument("--replay-models", help="Mode B models (default: --models)")
    ap.add_argument("--replay-turns", choices=["all", "sampled"], default="all",
                    help="sampled: cache_off replays send ~8 sampled turns (lean design, W1)")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--placement", default="local")
    ap.add_argument("--out", default="data/w1")
    ap.add_argument("--session", help="reuse an existing sandbox session (name); not removed at the end")
    ap.add_argument("--keep-sandbox", action="store_true")
    ap.add_argument("--baseline-probes", type=int, default=None)
    ap.add_argument("--replay-from", help="make-up only: replay existing M1 cache_on recordings, as "
                    "task_id=recording_path,... (used when a task has no Mode A M1 cache_on run in this batch)")
    a = ap.parse_args()

    models_cfg = yaml.safe_load((ROOT / "config/models.yaml").read_text())
    run_cfg = yaml.safe_load((ROOT / "config/run.yaml").read_text())
    w1 = run_cfg["W1"]
    max_out = models_cfg["defaults"]["max_completion_tokens"]
    max_chars = models_cfg["defaults"]["tool_result_max_chars"]
    n_probe = a.baseline_probes or run_cfg["baseline_rtt"]["probes"]
    system_prompt = (ROOT / w1["system_prompt"]).read_text()
    if a.cells:
        cells_a = [tuple(x.split(":")) for x in a.cells.split(",")]
        a.cache = ",".join(dict.fromkeys(c for _, c in cells_a))
        a.models = ",".join(dict.fromkeys(m for m, _ in cells_a))
    else:
        cells_a = [(m, c) for m in a.models.split(",") for c in a.cache.split(",")]
    replay_slots = (a.replay_models or a.models).split(",")
    slots = list(dict.fromkeys(a.models.split(",") + replay_slots))   # every model probed in baselines
    modes = a.modes.split(",")
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    rec_dir = ROOT / "data/recordings"

    def cell(slot, cache):
        m = models_cfg["models"][slot]
        return Cell(slot, m["id"], m["reasoning_effort"], cache, a.placement)

    created = None
    if a.session:
        name = a.session
        sid = next(l.split()[0] for l in doctl("list", "--format", "SessionID,Name", "--no-header").splitlines()
                   if l.split()[1:2] == [name])
        configs: list[str] = []
    else:
        name, sid, configs = create_sandbox(w1["sandbox"])
        created = name
    sbx = SandboxClient(sid)
    inf = InferenceClient()
    batch_id = str(uuid.uuid4())
    batch = {"batch_id": batch_id, "workload": "W1", "placement": a.placement, "host": platform.node(),
             "python": platform.python_version(), "platform": platform.platform(),
             "harness_fingerprint": harness_fingerprint(), "sandbox_size": w1["sandbox"]["size"],
             "started_utc": utc_now(), "modes": modes, "cells_a": [f"{m}:{c}" for m, c in cells_a], "replay_models": replay_slots,
             "replay_cache": a.replay_cache.split(","), "replay_turns": a.replay_turns, "order": "interleaved_per_task, shuffled (seed=batch_id)", "tasks": a.tasks.split(",")}
    try:
        print("baseline (start)...")
        batch["baseline_start"] = [baseline.inference_baseline(inf, models_cfg["models"][s]["id"],
                                                               models_cfg["models"][s]["reasoning_effort"], n_probe)
                                   for s in slots] + [baseline.sandbox_baseline(sbx, n_probe)]
        # Interleaved per task (owner decision at Checkpoint 2): a task's Mode A cells, then its replays,
        # so Mode A and Mode B for a task run close together in time. Cell order is shuffled within each
        # step (design section 7), seeded by the batch id so it can be reproduced.
        recordings = {}
        if a.replay_from:
            batch["replay_from"] = a.replay_from
            for item in a.replay_from.split(","):
                tid, path = item.split("=", 1)
                recordings[tid] = (str(ROOT / path) if not Path(path).is_absolute() else path, None)
        rng = random.Random(batch_id)
        for task_id in a.tasks.split(","):
            task = build_task(task_id)
            if "A" in modes:
                order = [(s, c) for s in slots for c in a.cache.split(",") if (s, c) in cells_a]
                rng.shuffle(order)
                for slot, cache in order:
                    with tempfile.TemporaryDirectory() as d:
                        upload_repo(sbx, tar_bytes(build_repo(Path(d) / "repo", task["ops"])))
                    c = cell(slot, cache)
                    print(f"Mode A {task_id} {slot} {cache} ...", flush=True)
                    r = run_task(task, c, SandboxTools(sbx, w1["sandbox"]["command_timeout_s"]), inf, out,
                                 system_prompt, max_out, max_turns=w1["max_turns"], mode="A",
                                 workload="W1", tool_result_max_chars=max_chars, recording_dir=rec_dir,
                                 batch_id=batch_id, repeat=a.repeat)
                    v = run_hidden_test(sbx, task["verify"], VERIFY_FILE)
                    _append_jsonl(out / "verify.jsonl", {"run_id": r.run_id, "task_id": task_id,
                                                         "cell": c.as_dict(), "batch_id": batch_id, **v})
                    print(f"  stop={r.stop_reason} turns={r.turns} total={r.task_total_ms / 1000:.1f}s "
                          f"valid={r.valid_tool_calls} invalid={r.invalid_tool_calls} hidden_test_pass={v['passed']}")
                    if slot == "M1" and cache == "cache_on":
                        recordings[task_id] = (r.recording, v["passed"])
            if "B" in modes and task_id in recordings:
                path, passed = recordings[task_id]
                rec = load_recording(path)
                rorder = [(s, c) for s in replay_slots for c in a.replay_cache.split(",")]
                rng.shuffle(rorder)
                for slot, cache in rorder:
                    print(f"Mode B {task_id} {slot} {cache} (source passed={passed}) ...", flush=True)
                    s = replay(rec, cell(slot, cache), inf, out, max_out, repeat=a.repeat, batch_id=batch_id,
                               sample_cache_off=a.replay_turns == "sampled")
                    print(f"  turns={s['turns']} errors={len(s['errors'])} max_gap={s['max_gap_s']}s "
                          f"matches_recording={s['matches_recording']}")
        print("baseline (end)...")
        batch["baseline_end"] = [baseline.inference_baseline(inf, models_cfg["models"][s]["id"],
                                                             models_cfg["models"][s]["reasoning_effort"], n_probe)
                                 for s in slots] + [baseline.sandbox_baseline(sbx, n_probe)]
        batch["baseline_drift"] = [{"target": s["target"], "model_id": s.get("model_id"), **baseline.drift(s, e)}
                                   for s, e in zip(batch["baseline_start"], batch["baseline_end"])]
    finally:
        batch["ended_utc"] = utc_now()
        _append_jsonl(out / "batches.jsonl", batch)
        sbx.close()
        if created and not a.keep_sandbox:
            remove_sandbox(created, configs)
        elif created:
            print(f"sandbox kept: {created} (remove with: doctl harness-runtime remove {created})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
