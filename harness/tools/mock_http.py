"""W3 tools: calls to the mock API server over HTTP (keep-alive), one request per tool call.

The server reports the injected delay (X-Injected-Ms) and its own handler time (X-Handler-Ms),
both recorded on the tool_exec span, so tool_exec - injected - handler = network + client overhead.
Plain HTTP between Droplets: a TLS handshake would only add to the first call of a connection.
"""
from __future__ import annotations

import http.client
import json
import time
from typing import Any
from urllib.parse import urlparse

from mock_api_server.api import SCHEMAS, validate


class MockHTTPClient:
    def __init__(self, base_url: str, timeout_s: float = 30):
        u = urlparse(base_url)
        self.host, self.port = u.hostname, u.port or 80
        self._timeout = timeout_s
        self._conn: http.client.HTTPConnection | None = None

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def request(self, method: str, path: str, body: Any = None, headers: dict | None = None):
        """Returns (status, json body, response headers, connect_ms or None, retried_stale)."""
        payload = json.dumps(body).encode() if body is not None else None
        h = {"Content-Type": "application/json", **(headers or {})}
        connect_ms, retried = None, False
        for attempt in (1, 2):
            if self._conn is None:
                t0 = time.monotonic_ns()
                self._conn = http.client.HTTPConnection(self.host, self.port, timeout=self._timeout)
                self._conn.connect()
                connect_ms = (time.monotonic_ns() - t0) / 1e6
            try:
                self._conn.request(method, path, body=payload, headers=h)
                resp = self._conn.getresponse()
                data = resp.read()
                break
            except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError,
                    http.client.CannotSendRequest):
                self.close()
                if attempt == 2:
                    raise
                retried = True
        return resp.status, json.loads(data or b"{}"), dict(resp.getheaders()), connect_ms, retried


class MockHTTPTools:
    tool_type = "external_api_mock_http"
    schemas = SCHEMAS

    def __init__(self, client: MockHTTPClient, session_id: str, latency_key_prefix: str,
                 median_ms_override: float | None = None):
        self.client = client
        self.session_id = session_id
        self.prefix = latency_key_prefix
        self.median_override = median_ms_override
        self.n_calls = 0
        self.last_meta: dict[str, Any] = {}

    def validate(self, name: str, args: Any) -> str | None:
        return validate(name, args)

    def call(self, name: str, args: dict[str, Any]) -> tuple[Any, float]:
        self.n_calls += 1
        headers = {"X-Session-Id": self.session_id, "X-Latency-Key": f"{self.prefix}:{self.n_calls}"}
        if self.median_override is not None:
            headers["X-Latency-Median-Ms"] = str(self.median_override)
        try:
            status, body, h, connect_ms, retried = self.client.request("POST", f"/v1/tools/{name}", args, headers)
        except (OSError, http.client.HTTPException) as e:
            self.last_meta = {"tool_api_error": True, "exception": type(e).__name__}
            return {"error": f"tool service unreachable ({type(e).__name__})"}, 0.0
        injected = float(h.get("X-Injected-Ms") or 0.0)
        self.last_meta = {"http_status": status, "handler_ms": float(h.get("X-Handler-Ms") or 0.0),
                          "connect_ms": connect_ms, "retried_stale_connection": retried,
                          "session_id": self.session_id}
        return body, injected

    def state(self) -> dict[str, Any]:
        return self.client.request("GET", f"/v1/sessions/{self.session_id}/state")[1]
