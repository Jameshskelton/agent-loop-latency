#!/usr/bin/env bash
# Checks pilot spend every 60 s; at the cap, stops the pilot tmux session and logs why.
CAP=${1:-10.87}
while tmux has-session -t pilot 2>/dev/null; do
  if ! python -m scripts.spend data/pilot_w3 data/pilot_w2 data/pilot_w1 --cap "$CAP" --quiet > /root/spend_now.txt; then
    tmux kill-session -t pilot; echo "SPEND_CAP_HIT $(cat /root/spend_now.txt) at $(date -u +%FT%TZ)" >> /root/pilot.log; exit 0
  fi
  sleep 60
done
