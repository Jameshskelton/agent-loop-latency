"""Monotonic span recording.

Durations come only from time.monotonic_ns(); wall-clock UTC is used only for the
ts_utc label (design section 7, "Clock"). Spans are appended to a JSONL file and
also kept in memory so the loop can build per-turn rows.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

now_ns = time.monotonic_ns


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass
class Span:
    span: str
    start_ns: int
    end_ns: int
    attrs: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> float:
        return (self.end_ns - self.start_ns) / 1e6


class SpanRecorder:
    """Writes one JSON line per span; context (run_id, task_id, cell, ...) is merged in."""

    def __init__(self, path: Path, context: dict[str, Any]):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.context = dict(context)
        self.spans: list[tuple[int, Span]] = []

    def record(self, turn: int, span: str, start_ns: int, end_ns: int, **attrs: Any) -> Span:
        if end_ns < start_ns:
            raise ValueError(f"span {span} ends before it starts ({start_ns} > {end_ns})")
        s = Span(span, start_ns, end_ns, attrs)
        self.spans.append((turn, s))
        row = {**self.context, "turn": turn, "span": span, "start_ns": start_ns,
               "end_ns": end_ns, "duration_ms": round(s.duration_ms, 3), "attrs": attrs,
               "ts_utc": utc_now()}
        with self.path.open("a") as f:
            f.write(json.dumps(row) + "\n")
        return s

    def turn_totals(self, turn: int) -> dict[str, float]:
        out: dict[str, float] = {}
        for t, s in self.spans:
            if t == turn:
                out[s.span] = out.get(s.span, 0.0) + s.duration_ms
        return out
