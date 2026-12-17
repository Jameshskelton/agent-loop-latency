"""Mode B: forced trajectory (teacher forcing), design section 6.

Takes one recorded Mode A trajectory and, for every turn index k, sends the exact message
history the agent had at turn k (system + user + all assistant messages and recorded tool
results from turns < k). Tools are not executed. Measures ttft, reasoning and decode, plus
prompt and cached tokens, so prefill scaling and caching can be compared across cells with
identical inputs.

Under cache_on all turns of one replay share one prompt_cache_key and are sent back to back;
the gap between requests is recorded and any gap over 60 s is flagged (design: no gaps > 60 s).
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from .loop import Cell, _append_jsonl, build_body, call_hash
from .providers import InferenceClient, ProviderError
from .timing import SpanRecorder, now_ns, utc_now

MAX_GAP_S = 60.0


def load_recording(path: Path) -> dict[str, Any]:
    header, turns, final = None, [], None
    for line in Path(path).read_text().splitlines():
        r = json.loads(line)
        if r["kind"] == "header":
            header = r
        elif r["kind"] == "turn":
            turns.append(r)
        elif r["kind"] == "final":
            final = r
    if header is None:
        raise ValueError(f"{path}: no header row")
    turns.sort(key=lambda r: r["turn"])
    if [t["turn"] for t in turns] != list(range(1, len(turns) + 1)):
        raise ValueError(f"{path}: turns are not contiguous from 1")
    return {"header": header, "turns": turns, "final": final, "path": str(path)}


def history_at(rec: dict[str, Any], k: int) -> list[dict[str, Any]]:
    """Exact message list the agent sent at turn k (1-based)."""
    h = rec["header"]
    msgs: list[dict[str, Any]] = [{"role": "system", "content": h["system"]}, {"role": "user", "content": h["user"]}]
    for t in rec["turns"][:k - 1]:
        msgs.append(t["assistant"])
        for r in t["tool_results"]:
            msgs.append({"role": "tool", "tool_call_id": r["tool_call_id"], "content": r["content"]})
    return msgs


SAMPLED_TURNS = (1, 2, 4, 8, 12, 16, 24)   # lean design (2026-12-11): cache_off replays of long trajectories


def sample_turns(n_turns: int) -> list[int]:
    """About 8 turn indices spread over a trajectory, always including the last one."""
    return sorted({k for k in SAMPLED_TURNS if k <= n_turns} | {n_turns})


def replay(rec: dict[str, Any], cell: Cell, client: InferenceClient, out_dir: Path,
           max_completion_tokens: int, repeat: int = 1, batch_id: str | None = None,
           sample_cache_off: bool = False) -> dict[str, Any]:
    """Mode B. With sample_cache_off, a cache_off replay sends only sample_turns(n); each cache_off
    turn is independent, so skipping turns changes nothing else. cache_on always sends every turn in
    order, because each turn warms the cache for the next."""
    h = rec["header"]
    n_turns = len(rec["turns"]) + (1 if rec["final"] else 0)
    turns_sent = sample_turns(n_turns) if (sample_cache_off and cell.cache == "cache_off") else list(range(1, n_turns + 1))
    replay_id = str(uuid.uuid4())
    ctx = {"run_id": replay_id, "task_id": h["task_id"], "repeat": repeat, "workload": h["workload"],
           "mode": "B", "cell": cell.as_dict(), "source_run_id": h["run_id"],
           "source_model_id": h["model_id"], "turns_in_recording": n_turns,
           "turns_sampled": len(turns_sent) < n_turns}
    if batch_id:
        ctx["batch_id"] = batch_id
    spans = SpanRecorder(out_dir / "spans.jsonl", ctx)
    cache_key = f"replay-{replay_id}"
    summary = {"replay_id": replay_id, "turns": 0, "errors": [], "max_gap_s": 0.0, "gap_flagged": False,
               "matches_recording": 0}
    t_prev_end = None
    for k in turns_sent:
        messages = history_at(rec, k)
        body = build_body(cell.model_id, messages, h["tools"], max_completion_tokens, cell.reasoning_effort,
                          cache_key if cell.cache == "cache_on" else f"req-{uuid.uuid4()}")
        t_start = now_ns()
        gap_s = None if t_prev_end is None else (t_start - t_prev_end) / 1e9
        row: dict[str, Any] = {**ctx, "turn": k, "ts_utc": utc_now(), "message_count": len(messages),
                               "gap_s": None if gap_s is None else round(gap_s, 3), "error": False,
                               "error_reason": None, "reasoning_effort_sent": body.get("reasoning_effort")}
        if gap_s is not None:
            summary["max_gap_s"] = max(summary["max_gap_s"], gap_s)
            if gap_s > MAX_GAP_S:
                row["gap_flagged"] = True
                summary["gap_flagged"] = True
        try:
            res = client.stream_chat(body)
        except ProviderError as e:
            row.update(error=True, error_reason=e.reason, http_status=e.status)
            _append_jsonl(out_dir / "turns.jsonl", row)
            summary["errors"].append(f"turn{k}:{e.reason}:{e.status}")
            t_prev_end = now_ns()
            continue        # Mode B turns are independent: log the failure and go on
        t_prev_end = res.t_end or res.t_last
        if res.connect_ms is not None:
            c_ns = int(res.connect_ms * 1e6)
            spans.record(k, "connect", res.t_sent - c_ns, res.t_sent, new_connection=True,
                         retried_stale=res.retried_stale_connection)
        u = res.usage
        spans.record(k, "ttft", res.t_sent, res.t_first_any, prompt_tokens=u.get("prompt_tokens"),
                     cached_tokens=res.cached_tokens, endpoint_host=client.host,
                     headers_ms=round((res.t_headers - res.t_sent) / 1e6, 3),
                     do_upstream_service_time_ms=res.headers.get("do-upstream-service-time"))
        first_answer = res.t_first_answer or res.t_last
        spans.record(k, "reasoning", res.t_first_any, first_answer, reasoning_tokens=res.reasoning_tokens,
                     reasoning_chars=res.reasoning_chars)
        spans.record(k, "decode", first_answer, res.t_last, output_tokens=u.get("completion_tokens"),
                     answer_tokens=(u.get("completion_tokens") or 0) - (res.reasoning_tokens or 0))
        spans.record(k, "stream_tail", res.t_last, res.t_end or res.t_last)
        # Does the model, given the recorded history, make the same next move? (informational only)
        if k <= len(rec["turns"]):
            want = [r["call_hash"] for r in rec["turns"][k - 1]["tool_results"]]
            got = []
            for tc in res.tool_calls:
                try:
                    got.append(call_hash(tc["name"], json.loads(tc["arguments"] or "{}")))
                except json.JSONDecodeError:
                    got.append("malformed")
            same = got == want
        else:
            same = not res.tool_calls
        summary["matches_recording"] += int(same)
        row.update(prompt_tokens=u.get("prompt_tokens"), cached_tokens=res.cached_tokens,
                   completion_tokens=u.get("completion_tokens"), reasoning_tokens=res.reasoning_tokens,
                   finish_reason=res.finish_reason, matches_recording=same,
                   span_totals_ms=spans.turn_totals(k))
        _append_jsonl(out_dir / "turns.jsonl", row)
        summary["turns"] += 1
    summary["max_gap_s"] = round(summary["max_gap_s"], 3)
    _append_jsonl(out_dir / "tasks.jsonl", {**ctx, "ts_utc": utc_now(), "turns": summary["turns"],
                                            "turns_in_recording": n_turns, "errors": summary["errors"],
                                            "max_gap_s": summary["max_gap_s"],
                                            "gap_flagged": summary["gap_flagged"],
                                            "matches_recording": summary["matches_recording"]})
    return summary
