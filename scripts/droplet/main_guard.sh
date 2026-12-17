#!/usr/bin/env bash
# Main-run spend guard (one per Droplet). Every 60 s, sums spend over data/main/*. At the cap: writes
# /root/STOP (later slots won't start), kills any running slot session, logs SPEND_CAP_HIT, exits.
#   main_guard.sh <cap>     RIC1: 45   SFO3: 10  (owner approval 2026-12-15; was 41 / 9 from 2026-12-11)
CAP=$1
cd /root/alp && . /root/alp-env.sh
while true; do
  if compgen -G "data/main/*/turns.jsonl" > /dev/null; then
    if ! python3 -m scripts.spend data/main/* --cap "$CAP" --quiet > /root/spend_now.txt; then
      touch /root/STOP
      for s in $(tmux ls -F '#S' 2>/dev/null | grep '^slot'); do tmux kill-session -t "$s"; done
      echo "SPEND_CAP_HIT $(cat /root/spend_now.txt) at $(date -u +%FT%TZ)" >> /root/main.log; exit 0
    fi
  fi
  sleep 60
done
