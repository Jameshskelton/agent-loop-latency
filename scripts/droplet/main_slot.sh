#!/usr/bin/env bash
# One main-run slot (notes/main_run_plan.md). Started by cron inside tmux session "slot<N>":
#   main_slot.sh <slot 1..9> <ric1|sfo3> [RIC1_IP for sfo3]
# DRY=1 prints the commands without running them.
# A STOP file (written by main_guard.sh at the spend cap) prevents any further slot from starting.
# flock serialises slots: if the previous slot overruns, this one waits and the delay is logged.
set -u
S=$1; ROLE=$2; RIC1_IP=${3:-}
cd /root/alp 2>/dev/null || cd "$(dirname "$0")/../.."
LOG=${LOG:-/root/main.log}
B=python3
blk() { $B scripts/droplet/main_blocks.py "$1" "$2"; }
run() { if [ "${DRY:-0}" = 1 ]; then echo "  $*"; else echo "[$(date -u +%FT%TZ)] S$S $ROLE: $*" >> "$LOG"; "$@" >> "$LOG" 2>&1 || echo "BATCH_FAILED S$S $ROLE rc=$? : $*" >> "$LOG"; fi; }

if [ "${DRY:-0}" != 1 ]; then
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP S$S $ROLE $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  exec 9>/root/slot.lock
  T0=$(date +%s); flock 9; W=$(( $(date +%s) - T0 ))
  [ "$W" -gt 5 ] && echo "SLOT_DELAYED S$S $ROLE waited ${W}s for previous slot" >> "$LOG"
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP S$S $ROLE $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  echo "SLOT_START S$S $ROLE $(date -u +%FT%TZ)" >> "$LOG"
fi
CO=(--modes A,B --cells M1:cache_on,M1:cache_off,M2:cache_on --replay-models M1,M2 --replay-cache cache_on,cache_off)
B1=$S; B2=$($B scripts/droplet/main_blocks.py rep2 "$S")
O=data/main/S$S
if [ "$ROLE" = ric1 ]; then
  L=http://127.0.0.1:8088
  run $B -m scripts.run_w3 --tasks "$(blk w3 $B1)" --placement colocated "${CO[@]}" --replay-turns all --repeat 1 --server $L --out ${O}_w3_rep1
  run $B -m scripts.run_w3 --tasks "$(blk w3 $B2)" --placement colocated --modes A --cells M1:cache_on,M1:cache_off,M2:cache_on --repeat 2 --server $L --out ${O}_w3_rep2
  run $B -m scripts.run_w2 --tasks "$(blk w2 $B1)" --placement colocated "${CO[@]}" --replay-turns all --repeat 1 --server $L --out ${O}_w2_rep1
  run $B -m scripts.run_w2 --tasks "$(blk w2 $B2)" --placement colocated --modes A --cells M1:cache_on,M1:cache_off,M2:cache_on --repeat 2 --server $L --out ${O}_w2_rep2
  run $B -m scripts.run_w1 --tasks "$(blk w1 $B1)" --placement colocated "${CO[@]}" --replay-turns sampled --repeat 1 --out ${O}_w1_rep1
  run $B -m scripts.run_w1 --tasks "$(blk w1 $B2)" --placement colocated --modes A --cells M1:cache_on,M1:cache_off,M2:cache_on --repeat 2 --out ${O}_w1_rep2
elif [ "$ROLE" = sfo3 ]; then
  [ -n "$RIC1_IP" ] || { echo "sfo3 needs RIC1_IP" >&2; exit 2; }
  R=http://$RIC1_IP:8088
  RM=(--placement remote --modes A --cells M1:cache_on,M2:cache_on --repeat 1)
  run $B -m scripts.run_w3 --tasks "$(blk w3 $B1)" "${RM[@]}" --server $R --out ${O}_w3_remote
  run $B -m scripts.run_w2 --tasks "$(blk w2 $B1)" "${RM[@]}" --server $R --out ${O}_w2_remote
  run $B -m scripts.run_w1 --tasks "$(blk w1 $B1)" "${RM[@]}" --out ${O}_w1_remote
else
  echo "role must be ric1 or sfo3" >&2; exit 2
fi
[ "${DRY:-0}" = 1 ] || { $B -m scripts.spend data/main/* --quiet >> "$LOG" 2>&1; echo "SLOT_DONE S$S $ROLE $(date -u +%FT%TZ)" >> "$LOG"; }
