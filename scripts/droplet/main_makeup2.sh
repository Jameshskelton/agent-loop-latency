#!/usr/bin/env bash
# Make-up run for the slot 7 qwen3.8-max failure (HTTP 500 "no endpoints available", provider outage 2026-12-16 ~17:10Z).
# RIC1 only. Same blocks, same repeats; queued on the slot lock so it runs after the slot in progress.
# Output: data/main/MK2_w1_* (counted by the spend guard). DRY=1 prints the commands.
set -u
cd /root/alp 2>/dev/null || cd "$(dirname "$0")/../.."
LOG=${LOG:-/root/main.log}
B=python3
run() { if [ "${DRY:-0}" = 1 ]; then echo "  $*"; else echo "[$(date -u +%FT%TZ)] MK2 ric1: $*" >> "$LOG"; "$@" >> "$LOG" 2>&1 || echo "BATCH_FAILED MK2 ric1 rc=$? : $*" >> "$LOG"; fi; }
if [ "${DRY:-0}" != 1 ]; then
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP MK2 ric1 $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  exec 9>/root/slot.lock; T0=$(date +%s); flock 9; W=$(( $(date +%s) - T0 ))
  [ "$W" -gt 5 ] && echo "SLOT_DELAYED MK2 ric1 waited ${W}s for previous slot" >> "$LOG"
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP MK2 ric1 $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  echo "SLOT_START MK2 ric1 $(date -u +%FT%TZ)" >> "$LOG"
fi
# block 2, repeat 2 (slot 7): Mode A M2 for w1-25
run $B -m scripts.run_w1 --tasks w1-25 --placement colocated --modes A --cells M2:cache_on --repeat 2 --out data/main/MK2_w1_rep2
[ "${DRY:-0}" = 1 ] || { $B -m scripts.spend data/main/* --quiet >> "$LOG" 2>&1; echo "SLOT_DONE MK2 ric1 $(date -u +%FT%TZ)" >> "$LOG"; }
