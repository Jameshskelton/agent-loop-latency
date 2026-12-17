#!/usr/bin/env bash
# Droplet smoke test (lean design, notes/pilot_plan.md §4). Excluded from the pilot.
# Run on the Droplet:  . /root/alp-env.sh && bash scripts/droplet/smoke.sh
set -u
OUT=data/droplet_smoke
COMMON=(--placement colocated --out "$OUT" --modes A,B --replay-cache cache_on,cache_off --replay-turns sampled
        --models M1,M2 --replay-models M1,M2 --cache cache_on)
python -m scripts.run_w3 --tasks w3-01 "${COMMON[@]}" --server local
python -m scripts.run_w2 --tasks w2-01 "${COMMON[@]}" --server local
python -m scripts.run_w1 --tasks w1-01 "${COMMON[@]}"
echo SMOKE_DONE
