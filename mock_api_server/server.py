"""W3 mock API server with controlled injected latency (design section 4, sweep S4).

  python3 -m mock_api_server.server --port 8088 [--median-ms 150 --sigma 0.5]

Endpoints (HTTP/1.1, keep-alive):
  POST /v1/tools/<name>            JSON args -> JSON result. Headers:
       X-Session-Id   (required)   one per task run; state (refunds) is per session
       X-Latency-Key  (optional)   e.g. "<task_id>:<call_index>"; seeds the injected delay so every
                                   cell sees the same latency for the same call. Random if absent.
       X-Latency-Median-Ms (opt.)  overrides the median for this request (sweep S4)
     Response headers: X-Injected-Ms (sleep added), X-Handler-Ms (handler time without the sleep)
  GET  /v1/sessions/<id>/state     refunds issued in that session (grading)
  DELETE /v1/sessions/<id>         drop a session
  GET  /healthz                    no-op, no injected latency (baseline_rtt_ms probe)
  GET  /v1/docs/<doc_id>           W2 fetch: one document from the corpus snapshot, no injected latency.
                                   404 {"error": "unknown_doc_id"} if absent. X-Handler-Ms as above.

Latency: lognormal, delay = median * exp(sigma * z), z ~ N(0, 1) from the seeded RNG.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .api import REQUIRED, Session, validate

_SESSIONS: dict[str, Session] = {}
_LOCK = threading.Lock()
MAX_SESSIONS = 5000
CORPUS = Path(__file__).resolve().parents[1] / "workloads/w2/corpus"
_DOCS: dict[str, dict] | None = None


def docs() -> dict[str, dict]:
    """doc_id -> {doc_id, title, url, text}; loaded once from the snapshot (empty if absent)."""
    global _DOCS
    if _DOCS is None:
        out = {}
        mf = CORPUS / "manifest.json"
        if mf.exists():
            for e in json.loads(mf.read_text())["docs"]:
                f = CORPUS / "docs" / f"{e['doc_id']}.md"
                if f.exists():
                    out[e["doc_id"]] = {"doc_id": e["doc_id"], "title": e["title"], "url": e["url"],
                                        "text": f.read_text(encoding="utf-8")}
        _DOCS = out
    return _DOCS


def injected_ms(key: str | None, median_ms: float, sigma: float) -> float:
    if median_ms <= 0:
        return 0.0
    rng = random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:16], 16)) if key else random.Random()
    return median_ms * math.exp(sigma * rng.gauss(0.0, 1.0))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "mock-api/1"
    median_ms = 150.0
    sigma = 0.5

    def log_message(self, fmt, *args):     # quiet by default
        pass

    def _send(self, status: int, body: dict, extra: dict | None = None) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _session(self, sid: str, create: bool) -> Session | None:
        with _LOCK:
            s = _SESSIONS.get(sid)
            if s is None and create:
                if len(_SESSIONS) >= MAX_SESSIONS:
                    _SESSIONS.pop(next(iter(_SESSIONS)))
                s = _SESSIONS[sid] = Session()
            return s

    def do_GET(self):
        if self.path == "/healthz":
            return self._send(200, {"ok": True})
        m = re.fullmatch(r"/v1/docs/([\w.-]+)", self.path)
        if m:
            t0 = time.monotonic_ns()
            d = docs().get(m.group(1))
            hdr = {"X-Handler-Ms": f"{(time.monotonic_ns() - t0) / 1e6:.3f}"}
            return self._send(200, d, hdr) if d else self._send(404, {"error": "unknown_doc_id"}, hdr)
        m = re.fullmatch(r"/v1/sessions/([\w.-]+)/state", self.path)
        if m:
            s = self._session(m.group(1), create=False)
            return self._send(200, s.state() if s else {"refunds": [], "calls": 0})
        self._send(404, {"error": "not_found"})

    def do_DELETE(self):
        m = re.fullmatch(r"/v1/sessions/([\w.-]+)", self.path)
        if m:
            with _LOCK:
                _SESSIONS.pop(m.group(1), None)
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not_found"})

    def do_POST(self):
        t0 = time.monotonic_ns()
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        m = re.fullmatch(r"/v1/tools/(\w+)", self.path)
        sid = self.headers.get("X-Session-Id")
        if not m or m.group(1) not in REQUIRED:
            return self._send(404, {"error": "unknown_tool"})
        if not sid or not re.fullmatch(r"[\w.-]+", sid):
            return self._send(400, {"error": "missing_session_id"})
        try:
            args = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "malformed_json"})
        reason = validate(m.group(1), args)
        if reason:
            result, status = {"error": reason}, 400
        else:
            result, status = self._session(sid, create=True).call(m.group(1), args), 200
        median = float(self.headers.get("X-Latency-Median-Ms") or self.median_ms)
        delay = injected_ms(self.headers.get("X-Latency-Key"), median, self.sigma)
        handler_ms = (time.monotonic_ns() - t0) / 1e6
        time.sleep(delay / 1000.0)
        self._send(status, result, {"X-Injected-Ms": f"{delay:.3f}", "X-Handler-Ms": f"{handler_ms:.3f}"})


def make_server(host: str, port: int, median_ms: float = 150.0, sigma: float = 0.5) -> ThreadingHTTPServer:
    Handler.median_ms, Handler.sigma = median_ms, sigma
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8088)
    ap.add_argument("--median-ms", type=float, default=150.0)
    ap.add_argument("--sigma", type=float, default=0.5)
    a = ap.parse_args()
    srv = make_server(a.host, a.port, a.median_ms, a.sigma)
    docs()                                   # load the W2 corpus before serving
    print(f"mock API server on {a.host}:{srv.server_address[1]} median={a.median_ms}ms sigma={a.sigma}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
