"""Inference spend so far, from turns.jsonl token counts and config/models.yaml prices.

M1's cached-input rate isn't published, so cached tokens are charged at the input rate (upper bound).
Exit code 3 if --cap is given and spend >= cap (used by the pilot's spend guard).

  python -m scripts.spend data/pilot_w1 data/pilot_w2 --cap 10.87
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def spend(dirs: list[str]) -> tuple[float, dict]:
    models = yaml.safe_load((ROOT / "config/models.yaml").read_text())["models"]
    price = {m["id"]: m["pricing_usd_per_1m"] for m in models.values()}
    by = {}
    for d in dirs:
        f = Path(d) / "turns.jsonl"
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            t = json.loads(line)
            p = price.get(t["cell"]["model_id"])
            if not p:
                continue
            prompt, cached, out = (t.get("prompt_tokens") or 0), (t.get("cached_tokens") or 0), (t.get("completion_tokens") or 0)
            ci = p["cached_input"] if p["cached_input"] is not None else p["input"]
            usd = ((prompt - cached) * p["input"] + cached * ci + out * p["output"]) / 1e6
            k = f'{t["workload"]} {t["mode"]} {t["cell"]["model"]} {t["cell"]["cache"]}'
            by[k] = by.get(k, 0.0) + usd
    return sum(by.values()), by


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--cap", type=float)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    total, by = spend(a.dirs)
    if not a.quiet:
        for k in sorted(by):
            print(f"{k:28} ${by[k]:.4f}")
    print(f"TOTAL ${total:.4f}" + (f" (cap ${a.cap:.2f})" if a.cap else ""))
    sys.exit(3 if a.cap and total >= a.cap else 0)
