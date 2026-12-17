"""Per-batch baseline_rtt_ms (design section 3).

Measured at the start and end of every batch, from the orchestrator host:
  - inference endpoint: TCP+TLS connect time, and a minimal request (1-token completion on a tiny
    prompt, warm connection), median of N probes each;
  - each tool host: TCP+TLS connect time, and a no-op request (sandbox: exec `true`), median of N.
For the sandbox, the API reports in-guest time, so no-op RTT minus guest time is also recorded.
A batch whose start and end medians differ by more than 20% is flagged.

Inference baseline_rtt_ms (the network_est used in analysis) is the TCP+TLS connect time, not the
1-token request time, which includes server work (owner decision at Checkpoint 2, 2026-12-11).
The 1-token time is kept as min_request_ms_median ("minimum server turnaround"). Drift for
inference is still judged on the 1-token time: a ~3 ms connect time would flag on sub-ms jitter.
"""
from __future__ import annotations

import socket
import ssl
import statistics
import time
import uuid
from typing import Any, Callable

from .loop import effort_field
from .providers import InferenceClient, ProviderError
from .tools.sandbox import SandboxAPIError, SandboxClient

DRIFT_LIMIT = 0.20


def _connect_ms(host: str) -> float:
    ctx = ssl.create_default_context()
    t0 = time.monotonic_ns()
    with socket.create_connection((host, 443), timeout=10) as raw:
        with ctx.wrap_socket(raw, server_hostname=host):
            pass
    return (time.monotonic_ns() - t0) / 1e6


def _median(xs: list[float]) -> float | None:
    return round(statistics.median(xs), 3) if xs else None


def _probe(fn: Callable[[], float], n: int, gap_s: float) -> tuple[list[float], int]:
    vals, errors = [], 0
    for _ in range(n):
        try:
            vals.append(fn())
        except Exception:      # counted, never silently dropped
            errors += 1
        time.sleep(gap_s)
    return vals, errors


def inference_baseline(client: InferenceClient, model_id: str, reasoning_effort: str, n: int = 20) -> dict[str, Any]:
    conn, conn_err = _probe(lambda: _connect_ms(client.host), n, 0.1)

    def one_token() -> float:
        body = {"model": model_id, "messages": [{"role": "user", "content": "Say OK."}], "stream": True,
                "stream_options": {"include_usage": True}, "temperature": 0,
                "max_completion_tokens": 16 if reasoning_effort != "none" else 1,
                **effort_field(reasoning_effort), "prompt_cache_key": f"rtt-{uuid.uuid4()}"}
        res = client.stream_chat(body)
        return (res.t_first_any - res.t_sent) / 1e6

    try:
        one_token()                     # warm-up on the keep-alive connection, discarded
    except ProviderError:
        pass
    req, req_err = _probe(one_token, n, 0.5)
    return {"target": "inference", "host": client.host, "model_id": model_id, "n": n,
            "connect_ms_median": _median(conn), "min_request_ms_median": _median(req),
            "baseline_rtt_ms": _median(conn), "baseline_rtt_basis": "connect",
            "drift_basis_ms": _median(req), "errors": conn_err + req_err}


def sandbox_baseline(client: SandboxClient, n: int = 20) -> dict[str, Any]:
    conn, conn_err = _probe(lambda: _connect_ms(client.host), n, 0.1)
    guest: list[float] = []

    def noop() -> float:
        t0 = time.monotonic_ns()
        r = client.exec(["true"])
        ms = (time.monotonic_ns() - t0) / 1e6
        if r.get("duration_ms") is not None:
            guest.append(float(r["duration_ms"]))
        return ms

    try:
        client.exec(["true"])           # warm the keep-alive connection (and resume the sandbox if paused)
    except SandboxAPIError:
        pass
    req, req_err = _probe(noop, n, 0.2)
    net = [r - g for r, g in zip(req, guest)] if len(req) == len(guest) else []
    return {"target": "tool:sandbox", "host": client.host, "n": n,
            "connect_ms_median": _median(conn), "noop_request_ms_median": _median(req),
            "noop_guest_ms_median": _median(guest), "noop_minus_guest_ms_median": _median(net),
            "baseline_rtt_ms": _median(req), "errors": conn_err + req_err}


def drift(start: dict[str, Any], end: dict[str, Any]) -> dict[str, Any]:
    a = start.get("drift_basis_ms", start.get("baseline_rtt_ms"))
    b = end.get("drift_basis_ms", end.get("baseline_rtt_ms"))
    if not a or not b:
        return {"drift": None, "flagged": True, "reason": "missing_baseline"}
    d = abs(b - a) / a
    return {"drift": round(d, 3), "flagged": d > DRIFT_LIMIT}


def http_tool_baseline(base_url: str, n: int = 20) -> dict[str, Any]:
    """Plain-HTTP tool host (W3 mock API server): TCP connect, and GET /healthz on a warm connection
    (the server adds no injected latency to /healthz)."""
    from urllib.parse import urlparse
    from .tools.mock_http import MockHTTPClient
    u = urlparse(base_url)
    host, port = u.hostname, u.port or 80

    def tcp() -> float:
        t0 = time.monotonic_ns()
        with socket.create_connection((host, port), timeout=10):
            pass
        return (time.monotonic_ns() - t0) / 1e6

    conn, conn_err = _probe(tcp, n, 0.1)
    c = MockHTTPClient(base_url)

    def health() -> float:
        t0 = time.monotonic_ns()
        status = c.request("GET", "/healthz")[0]
        if status != 200:
            raise RuntimeError(status)
        return (time.monotonic_ns() - t0) / 1e6

    try:
        health()
    except Exception:
        pass
    req, req_err = _probe(health, n, 0.1)
    c.close()
    return {"target": "tool:mock_api", "host": f"{host}:{port}", "n": n, "connect_ms_median": _median(conn),
            "noop_request_ms_median": _median(req), "baseline_rtt_ms": _median(req), "errors": conn_err + req_err}


def kb_baseline(kb_uuid: str, alpha: float, n: int = 20) -> dict[str, Any]:
    """W2 retrieve endpoint (kbaas.do-ai.run): TCP+TLS connect time, and a minimal retrieve
    (fixed query, num_results=1) on a warm connection, the analogue of the 1-token inference probe.
    It is not a pure no-op: it includes query embedding and the OpenSearch lookup.
    The Cloudflare colo from cf-ray (e.g. '-IAD') is recorded: TLS ends at that edge."""
    from .tools.retrieval import KB_HOST, KBClient
    conn, conn_err = _probe(lambda: _connect_ms(KB_HOST), n, 0.1)
    c = KBClient(kb_uuid)
    colos: set[str] = set()

    def minimal() -> float:
        t0 = time.monotonic_ns()
        status, _, h, _, _ = c.retrieve("baseline probe", 1, alpha)
        if status != 200:
            raise RuntimeError(status)
        ray = h.get("cf-ray") or h.get("CF-RAY") or ""
        if "-" in ray:
            colos.add(ray.rsplit("-", 1)[1])
        return (time.monotonic_ns() - t0) / 1e6

    try:
        minimal()
    except Exception:
        pass
    req, req_err = _probe(minimal, n, 0.1)
    c.close()
    return {"target": "tool:kb_retrieve", "host": KB_HOST, "n": n, "connect_ms_median": _median(conn),
            "minimal_request_ms_median": _median(req), "baseline_rtt_ms": _median(req),
            "cf_colos": sorted(colos), "errors": conn_err + req_err}
