#!/usr/bin/env bash
# Make-up runs for slot 1 qwen3.8-max failures (HTTP 400 on reasoning_effort=none, 2026-12-14 ~15:45Z).
# RIC1 only. Same blocks, same repeats; queued on the slot lock so it runs after the slot in progress.
# Output: data/main/MK1_w1_* (counted by the spend guard). DRY=1 prints the commands.
set -u
cd /root/alp 2>/dev/null || cd "$(dirname "$0")/../.."
LOG=${LOG:-/root/main.log}
B=python3
run() { if [ "${DRY:-0}" = 1 ]; then echo "  $*"; else echo "[$(date -u +%FT%TZ)] MK1 ric1: $*" >> "$LOG"; "$@" >> "$LOG" 2>&1 || echo "BATCH_FAILED MK1 ric1 rc=$? : $*" >> "$LOG"; fi; }
if [ "${DRY:-0}" != 1 ]; then
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP MK1 ric1 $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  exec 9>/root/slot.lock; T0=$(date +%s); flock 9; W=$(( $(date +%s) - T0 ))
  [ "$W" -gt 5 ] && echo "SLOT_DELAYED MK1 ric1 waited ${W}s for previous slot" >> "$LOG"
  [ -f /root/STOP ] && { echo "SLOT_SKIPPED_STOP MK1 ric1 $(date -u +%FT%TZ)" >> "$LOG"; exit 0; }
  echo "SLOT_START MK1 ric1 $(date -u +%FT%TZ)" >> "$LOG"
fi
R=data/recordings/W1
# block 1, repeat 1: Mode A M2 for w1-26; Mode B M2 replays of the slot 1 M1 cache_on recordings for w1-11, w1-26
run $B -m scripts.run_w1 --tasks w1-26 --placement colocated --modes A --cells M2:cache_on --repeat 1 --out data/main/MK1_w1_rep1A
run $B -m scripts.run_w1 --tasks w1-11,w1-26 --placement colocated --modes B --cells M2:cache_on --replay-models M2 --replay-cache cache_on,cache_off --replay-turns sampled --repeat 1 \
    --replay-from "w1-11=$R/w1-11/2888fc83-d592-4d88-8832-54a5dc41b23b.jsonl,w1-26=$R/w1-26/ebb05743-a8da-48e7-8036-1b52bd5b06c7.jsonl" --out data/main/MK1_w1_rep1B
# block 5, repeat 2: Mode A M2 for w1-06, w1-09, w1-17
run $B -m scripts.run_w1 --tasks w1-06,w1-09,w1-17 --placement colocated --modes A --cells M2:cache_on --repeat 2 --out data/main/MK1_w1_rep2
[ "${DRY:-0}" = 1 ] || { $B -m scripts.spend data/main/* --quiet >> "$LOG" 2>&1; echo "SLOT_DONE MK1 ric1 $(date -u +%FT%TZ)" >> "$LOG"; }
