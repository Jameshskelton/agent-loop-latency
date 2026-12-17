#!/usr/bin/env bash
# Make-up runs for 6 openai-gpt-oss-120b Mode A runs that ended on empty_stream (S1, S2, S6 x2, S7, S8). Owner approved 2026-12-17.
# RIC1 only. Same blocks, same repeats; queued on the slot lock so it runs after the slot in progress.
# Output: data/main/MK3_w1_* (counted by the spend guard). DRY=1 prints the commands.
set -u
cd /root/alp 2>/dev/null || cd "$(dirname "$0")/../.."
LOG=${LOG:-/root/main.log}
B=python3
run() { if [ "${DRY:-0}" = 1 ]; then echo "  $*"; else echo "[$(date -u +%FT%TZ)] MK3 ric1: $*" >> "$LOG"; "$@" >> "$LOG" 2>&1 || echo "BATCH_FAILED MK3 ric1 rc=$? : $*" >> "$LOG"; fi; }
if [ "${DRY:-0}" != 1 ]; then
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP MK3 ric1 $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  exec 9>/root/slot.lock; T0=$(date +%s); flock 9; W=$(( $(date +%s) - T0 ))
  [ "$W" -gt 5 ] && echo "SLOT_DELAYED MK3 ric1 waited ${W}s for previous slot" >> "$LOG"
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP MK3 ric1 $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  echo "SLOT_START MK3 ric1 $(date -u +%FT%TZ)" >> "$LOG"
fi
# repeat 1, M1 cache_on: w1-04, w1-18 (S6), w1-29 (S7), w1-02 (S8)
run $B -m scripts.run_w1 --tasks w1-02,w1-04,w1-18,w1-29 --placement colocated --modes A --cells M1:cache_on --repeat 1 --out data/main/MK3_w1_rep1_on
# repeat 1, M1 cache_off: w1-13 (S2)
run $B -m scripts.run_w1 --tasks w1-13 --placement colocated --modes A --cells M1:cache_off --repeat 1 --out data/main/MK3_w1_rep1_off
# repeat 2, M1 cache_on: w1-09 (S1)
run $B -m scripts.run_w1 --tasks w1-09 --placement colocated --modes A --cells M1:cache_on --repeat 2 --out data/main/MK3_w1_rep2
[ "${DRY:-0}" = 1 ] || { $B -m scripts.spend data/main/* --quiet >> "$LOG" 2>&1; echo "SLOT_DONE MK3 ric1 $(date -u +%FT%TZ)" >> "$LOG"; }
