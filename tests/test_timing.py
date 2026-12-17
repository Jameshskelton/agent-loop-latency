"""Design section 9, Phase 1: a mock tool with a fixed 200 ms sleep must measure 200 +/- 5 ms.

Two separate checks:
  1. Measurement accuracy (all platforms): the recorded span must agree with an
     independent clock (perf_counter) wrapped around the same call to within 0.5 ms.
     This is what proves the harness measures correctly.
  2. Absolute 200 +/- 5 ms (Linux only, where every experiment run happens). macOS
     timer coalescing makes time.sleep(0.2) return after ~204-205 ms on a laptop, which
     is oversleep by the delay source, not a measurement error (Phase 0 finding).
"""
import json
import statistics
import sys
import tempfile
import time
import unittest
from pathlib import Path

from harness.timing import SpanRecorder, now_ns
from harness.tools.mock_apis import MockTools


class TimingTests(unittest.TestCase):
    def test_span_agrees_with_independent_clock(self):
        tools = MockTools(median_ms=200.0, sigma=0.0, seed=1)
        with tempfile.TemporaryDirectory() as d:
            rec = SpanRecorder(Path(d) / "spans.jsonl", {"run_id": "t"})
            errs = []
            for _ in range(10):
                a = time.perf_counter_ns()
                t0 = now_ns()
                tools.call("get_order", {"order_id": "A-1042"})
                t1 = now_ns()
                b = time.perf_counter_ns()
                span = rec.record(1, "tool_exec", t0, t1).duration_ms
                self.assertGreaterEqual(span, 199.9, "a 200 ms sleep can't measure shorter")
                errs.append(abs(span - (b - a) / 1e6))
        self.assertLess(max(errs), 0.5, f"span vs independent clock: max error {max(errs):.3f} ms")
        print(f"\nspan vs perf_counter: max error {max(errs):.3f} ms")

    @unittest.skipUnless(sys.platform.startswith("linux"),
                         "absolute 200±5 ms check runs on Linux (experiment hosts); macOS oversleeps")
    def test_fixed_200ms_tool_measures_within_5ms(self):
        tools = MockTools(median_ms=200.0, sigma=0.0, seed=1)
        with tempfile.TemporaryDirectory() as d:
            rec = SpanRecorder(Path(d) / "spans.jsonl", {"run_id": "t"})
            durations = []
            for i in range(10):
                t0 = now_ns()
                tools.call("get_order", {"order_id": "A-1042"})
                t1 = now_ns()
                durations.append(rec.record(1, "tool_exec", t0, t1).duration_ms)
            rows = [json.loads(l) for l in (Path(d) / "spans.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 10)
        for ms in durations:
            self.assertAlmostEqual(ms, 200.0, delta=5.0, msg=f"measured {ms:.2f} ms")
        print(f"\n200 ms tool: median {statistics.median(durations):.2f} ms, "
              f"min {min(durations):.2f}, max {max(durations):.2f}")

    def test_span_rejects_negative_duration(self):
        with tempfile.TemporaryDirectory() as d:
            rec = SpanRecorder(Path(d) / "s.jsonl", {})
            with self.assertRaises(ValueError):
                rec.record(1, "x", 10, 5)

    def test_injected_latency_is_reproducible_per_seed(self):
        a = [MockTools(seed=7).injected_ms() for _ in range(1)]
        b = [MockTools(seed=7).injected_ms() for _ in range(1)]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
