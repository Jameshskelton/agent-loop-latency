"""Main-run task blocks (notes/main_run_plan.md section 2). Single source of truth for the schedule.

Each workload's 30 tasks are shuffled with seed alp-main-2026-12 and cut into 9 blocks (4,4,4,3,3,3,3,3,3).
Slot s (1..9): RIC1 runs repeat 1 (A+B) for block s and repeat 2 (A) for block ((s+3) % 9) + 1;
SFO3 runs remote (A, R=1) for block s.

  python scripts/droplet/main_blocks.py <workload w1|w2|w3> <block 1..9>   -> comma-separated task ids
  python scripts/droplet/main_blocks.py rep2 <slot>                        -> block for repeat 2
  python scripts/droplet/main_blocks.py table                              -> all blocks
"""
import random
import sys

SEED = "alp-main-2026-12"
SIZES = [4, 4, 4, 3, 3, 3, 3, 3, 3]


def blocks(w: str) -> list[list[str]]:
    ids = [f"{w}-{i:02d}" for i in range(1, 31)]
    random.Random(f"{SEED}:{w}").shuffle(ids)
    out, i = [], 0
    for n in SIZES:
        out.append(sorted(ids[i:i + n]))
        i += n
    return out


def rep2_block(slot: int) -> int:
    return (slot - 1 + 4) % 9 + 1


if __name__ == "__main__":
    if sys.argv[1] == "table":
        for b in range(9):
            print(b + 1, *(",".join(blocks(w)[b]) for w in ("w1", "w2", "w3")))
    elif sys.argv[1] == "rep2":
        print(rep2_block(int(sys.argv[2])))
    else:
        print(",".join(blocks(sys.argv[1])[int(sys.argv[2]) - 1]))
