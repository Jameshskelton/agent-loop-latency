"""Minimal instrumented agent loop (Mode A, live).

Per turn it records the design's spans (section 3):
  connect (only if a new connection was opened), orchestration_pre, ttft,
  reasoning, decode, stream_tail, tool_parse, tool_exec (one per call), orchestration_post.
Tool calls run sequentially (sweep S1 adds parallel execution later).

Failures are logged with reason codes, never dropped (design section 0).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .providers import InferenceClient, ProviderError
from .timing import SpanRecorder, now_ns, utc_now


@dataclass
class Cell:
    model_slot: str          # "M1" / "M2"
    model_id: str
    reasoning_effort: str
    cache: str               # "cache_on" / "cache_off"
    placement: str           # "colocated" / "remote" / "local" (smoke only)

    def as_dict(self) -> dict[str, str]:
        return {"model": self.model_slot, "model_id": self.model_id,
                "cache": self.cache, "placement": self.placement}


@dataclass
class TaskResult:
    run_id: str
    task_id: str
    turns: int
    task_total_ms: float
    final_answer: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    valid_tool_calls: int = 0
    invalid_tool_calls: int = 0
    errors: list[str] = field(default_factory=list)
    tokens: dict[str, int] = field(default_factory=dict)
    stop_reason: str = ""
    recording: Path | None = None


def _append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(row) + "\n")


def call_hash(name: str, args: Any) -> str:
    """Hash of a tool call (name + canonical JSON args), used to match recordings (design section 6)."""
    canon = json.dumps(args, sort_keys=True, separators=(",", ":")) if args is not None else "null"
    return hashlib.sha256(f"{name}\x00{canon}".encode()).hexdigest()[:16]


def cap_tool_result(content: str, max_chars: int | None) -> tuple[str, bool]:
    if max_chars is None or len(content) <= max_chars:
        return content, False
    return content[:max_chars] + f"\n[output truncated: {len(content)} chars, first {max_chars} shown]", True


def effort_field(reasoning_effort: str) -> dict[str, str]:
    """reasoning_effort as sent. Effort "none" is sent by omitting the field: from 2026-12-14 ~15:45Z the API
    rejects reasoning_effort="none" for qwen3.8-max (HTTP 400), and omitting it gives 0 reasoning tokens
    (owner decision 2026-12-14, notes/run_log.md). Runs before that sent "none" explicitly."""
    return {} if reasoning_effort == "none" else {"reasoning_effort": reasoning_effort}


def build_body(model_id: str, messages, tools_schemas, max_completion_tokens: int, reasoning_effort: str,
               cache_key: str, top_p: float = 1) -> dict[str, Any]:
    """The request body, identical in Mode A and Mode B."""
    return {"model": model_id, "messages": messages, "tools": tools_schemas,
            "stream": True, "stream_options": {"include_usage": True},
            "temperature": 0, "top_p": top_p, "max_completion_tokens": max_completion_tokens,
            **effort_field(reasoning_effort), "prompt_cache_key": cache_key}


def run_task(task: dict[str, Any], cell: Cell, tools, client: InferenceClient, out_dir: Path,
             system_prompt: str, max_completion_tokens: int, max_turns: int = 12,
             mode: str = "A", repeat: int = 1, workload: str = "SMOKE",
             tool_result_max_chars: int | None = None, recording_dir: Path | None = None,
             batch_id: str | None = None) -> TaskResult:
    run_id = str(uuid.uuid4())
    ctx = {"run_id": run_id, "task_id": task["task_id"], "repeat": repeat, "workload": workload,
           "mode": mode, "cell": cell.as_dict()}
    if batch_id:
        ctx["batch_id"] = batch_id
    rec_path = None
    if recording_dir is not None:
        rec_path = recording_dir / workload / task["task_id"] / f"{run_id}.jsonl"
    rec = SpanRecorder(out_dir / "spans.jsonl", ctx)
    run_cache_key = f"run-{run_id}"
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt},
                                      {"role": "user", "content": task["prompt"]}]
    result = TaskResult(run_id, task["task_id"], 0, 0.0, "")
    totals = {"prompt": 0, "cached": 0, "completion": 0, "reasoning": 0}
    if rec_path is not None:
        _append_jsonl(rec_path, {"kind": "header", **ctx, "ts_utc": utc_now(), "system": system_prompt,
                                 "user": task["prompt"], "tools": tools.schemas,
                                 "max_completion_tokens": max_completion_tokens,
                                 "reasoning_effort": cell.reasoning_effort, "model_id": cell.model_id})
    t_task = now_ns()
    t_turn = t_task

    for turn in range(1, max_turns + 1):
        result.turns = turn
        body = build_body(cell.model_id, messages, tools.schemas, max_completion_tokens, cell.reasoning_effort,
                          run_cache_key if cell.cache == "cache_on" else f"req-{uuid.uuid4()}")
        turn_row: dict[str, Any] = {**ctx, "turn": turn, "ts_utc": utc_now(), "divergent": False,
                                    "reasoning_effort_sent": body.get("reasoning_effort"),
                                    "error": False, "error_reason": None, "tool_names": []}
        try:
            res = client.stream_chat(body)
        except ProviderError as e:
            turn_row.update(error=True, error_reason=e.reason, http_status=e.status)
            _append_jsonl(out_dir / "turns.jsonl", turn_row)
            result.errors.append(f"turn{turn}:{e.reason}:{e.status}")
            result.stop_reason = "provider_error"
            break

        if res.connect_ms is not None:
            # The connection was opened inside stream_chat, before t_sent. Its time is
            # reported as a separate span placed just before orchestration_pre ends.
            c_ns = int(res.connect_ms * 1e6)
            rec.record(turn, "connect", res.t_sent - c_ns, res.t_sent, new_connection=True,
                       retried_stale=res.retried_stale_connection)
            pre_end = res.t_sent - c_ns
        else:
            pre_end = res.t_sent
        rec.record(turn, "orchestration_pre", t_turn, max(t_turn, pre_end), message_count=len(messages))
        u = res.usage
        rec.record(turn, "ttft", res.t_sent, res.t_first_any,
                   prompt_tokens=u.get("prompt_tokens"), cached_tokens=res.cached_tokens,
                   endpoint_host=client.host, headers_ms=round((res.t_headers - res.t_sent) / 1e6, 3),
                   do_upstream_service_time_ms=res.headers.get("do-upstream-service-time"),
                   cf_ray=res.headers.get("cf-ray"))
        first_answer = res.t_first_answer or res.t_last
        rec.record(turn, "reasoning", res.t_first_any, first_answer,
                   reasoning_tokens=res.reasoning_tokens, reasoning_chars=res.reasoning_chars)
        rec.record(turn, "decode", first_answer, res.t_last,
                   output_tokens=u.get("completion_tokens"),
                   answer_tokens=(u.get("completion_tokens") or 0) - (res.reasoning_tokens or 0))
        # stream_tail: last token -> stream closed (finish/usage chunks, [DONE], drain). Approved at Checkpoint 2.
        t_end = res.t_end or res.t_last
        rec.record(turn, "stream_tail", res.t_last, t_end)
        totals["prompt"] += u.get("prompt_tokens") or 0
        totals["cached"] += res.cached_tokens or 0
        totals["completion"] += u.get("completion_tokens") or 0
        totals["reasoning"] += res.reasoning_tokens or 0
        turn_row.update(prompt_tokens=u.get("prompt_tokens"), cached_tokens=res.cached_tokens,
                        completion_tokens=u.get("completion_tokens"),
                        reasoning_tokens=res.reasoning_tokens, finish_reason=res.finish_reason,
                        ratelimit=res.ratelimit)

        if not res.tool_calls:
            result.final_answer = res.content
            result.stop_reason = "final_answer"
            if rec_path is not None:
                _append_jsonl(rec_path, {"kind": "final", "turn": turn, "content": res.content,
                                         "finish_reason": res.finish_reason})
            turn_row["span_totals_ms"] = rec.turn_totals(turn)
            _append_jsonl(out_dir / "turns.jsonl", turn_row)
            break

        # tool_parse: stream closed -> every call parsed and validated
        parsed = []
        for tc in res.tool_calls:
            try:
                args = json.loads(tc["arguments"] or "{}")
                reason = tools.validate(tc["name"], args)
            except json.JSONDecodeError:
                args, reason = None, "malformed_json"
            parsed.append((tc, args, reason))
        t_parsed = now_ns()
        rec.record(turn, "tool_parse", t_end, t_parsed,
                   tool_names=[tc["name"] for tc in res.tool_calls],
                   valid=[r is None for _, _, r in parsed])

        assistant_msg = {"role": "assistant", "content": res.content or None,
                         "tool_calls": [{"id": tc["id"] or f"call_{i}", "type": "function",
                                         "function": {"name": tc["name"], "arguments": tc["arguments"]}}
                                        for i, tc in enumerate(res.tool_calls)]}
        messages.append(assistant_msg)
        rec_results = []
        t_last_result = t_parsed
        for i, (tc, args, reason) in enumerate(parsed):
            call_id = tc["id"] or f"call_{i}"
            turn_row["tool_names"].append(tc["name"])
            if reason is not None:
                result.invalid_tool_calls += 1
                result.errors.append(f"turn{turn}:{tc['name']}:{reason}")
                output: dict[str, Any] = {"error": reason}
                injected = 0.0
                t0 = t1 = now_ns()
            else:
                result.valid_tool_calls += 1
                t0 = now_ns()
                output, injected = tools.call(tc["name"], args)
                t1 = now_ns()
            content = output if isinstance(output, str) else json.dumps(output)
            content, truncated = cap_tool_result(content, tool_result_max_chars)
            meta = getattr(tools, "last_meta", {}) if reason is None else {}
            rec.record(turn, "tool_exec", t0, t1, tool_name=tc["name"], tool_type=tools.tool_type,
                       valid=reason is None, injected_latency_ms=round(injected, 3),
                       result_bytes=len(content), tool_result_truncated=truncated, **meta)
            if meta.get("sandbox_api_error"):
                result.errors.append(f"turn{turn}:{tc['name']}:sandbox_api_error")
            rec_results.append({"tool_call_id": call_id, "name": tc["name"], "args": args,
                                "call_hash": call_hash(tc["name"], args), "content": content,
                                "truncated": truncated})
            result.tool_calls.append({"turn": turn, "name": tc["name"], "args": args, "valid": reason is None})
            messages.append({"role": "tool", "tool_call_id": call_id, "content": content})
            t_last_result = t1
        t_turn = now_ns()
        rec.record(turn, "orchestration_post", t_last_result, t_turn)
        if rec_path is not None:
            _append_jsonl(rec_path, {"kind": "turn", "turn": turn, "assistant": assistant_msg,
                                     "tool_results": rec_results})
        turn_row["span_totals_ms"] = rec.turn_totals(turn)
        _append_jsonl(out_dir / "turns.jsonl", turn_row)
    else:
        result.stop_reason = "max_turns"
        result.errors.append("max_turns")

    result.task_total_ms = (now_ns() - t_task) / 1e6
    result.tokens = totals
    _append_jsonl(out_dir / "tasks.jsonl", {
        **ctx, "ts_utc": utc_now(), "task_total_ms": round(result.task_total_ms, 3),
        "turns": result.turns, "tokens": totals, "stop_reason": result.stop_reason,
        "valid_tool_calls": result.valid_tool_calls, "invalid_tool_calls": result.invalid_tool_calls,
        "error_count": len(result.errors), "errors": result.errors,
        "recording": str(rec_path) if rec_path else None})
    result.recording = rec_path
    return result
