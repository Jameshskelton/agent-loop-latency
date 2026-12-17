#!/usr/bin/env bash
# Lean pilot (notes/pilot_plan.md §5; design doc §7 revision 4). Run on the Droplet in tmux:
#   . /root/alp-env.sh && bash scripts/droplet/pilot.sh
# Spend guard: scripts/droplet/spend_guard.sh kills this session at the approved cap.
set -u
COMMON=(--placement colocated --modes A,B --cells M1:cache_on,M1:cache_off,M2:cache_on
        --replay-models M1,M2 --replay-cache cache_on,cache_off)
w3=$(printf "w3-%02d," $(seq 1 10)); w2=$(printf "w2-%02d," $(seq 1 5)); w1=$(printf "w1-%02d," $(seq 1 10))
python -m scripts.run_w3 --tasks "${w3%,}" "${COMMON[@]}" --replay-turns all --server local --out data/pilot_w3
python -m scripts.run_w2 --tasks "${w2%,}" "${COMMON[@]}" --replay-turns all --server local --out data/pilot_w2
python -m scripts.run_w1 --tasks "${w1%,}" "${COMMON[@]}" --replay-turns sampled --out data/pilot_w1
python -m scripts.spend data/pilot_w3 data/pilot_w2 data/pilot_w1
echo PILOT_DONE
