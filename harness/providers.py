"""OpenAI-compatible streaming client for DigitalOcean Serverless Inference.

Stdlib only (http.client) so the timing path has no hidden middleware. One
persistent HTTPS connection per client (keep-alive), like production agent SDKs.
When a new connection has to be opened, its time is returned separately so the
loop can record it as a `connect` span instead of folding it into TTFT.

The API key is read from the environment at call time and never logged.
"""
from __future__ import annotations

import http.client
import json
import os
import socket
from dataclasses import dataclass, field
from typing import Any

from .timing import now_ns

HEADER_KEEP = ("do-upstream-service-time", "x-request-id", "cf-ray")


class ProviderError(Exception):
    def __init__(self, reason: str, status: int | None = None, body: str = ""):
        super().__init__(f"{reason} status={status} body={body[:300]}")
        self.reason, self.status, self.body = reason, status, body


@dataclass
class StreamResult:
    t_sent: int = 0                 # request bytes handed to the socket
    t_headers: int = 0              # response status line + headers received
    t_first_any: int | None = None  # first reasoning/content/tool-call token
    t_first_answer: int | None = None  # first content or tool-call token
    t_last: int | None = None       # last token
    t_end: int | None = None        # stream closed: [DONE] seen and response drained
    connect_ms: float | None = None  # set only when a new connection was opened
    content: str = ""
    reasoning_chars: int = 0
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    finish_reason: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    ratelimit: dict[str, str] = field(default_factory=dict)
    retried_stale_connection: bool = False

    @property
    def cached_tokens(self) -> int | None:
        u = self.usage
        v = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        return v if v is not None else u.get("cache_read_input_tokens")

    @property
    def reasoning_tokens(self) -> int | None:
        return (self.usage.get("completion_tokens_details") or {}).get("reasoning_tokens")


class InferenceClient:
    def __init__(self, host: str = "inference.do-ai.run", path: str = "/v1/chat/completions",
                 key_env: str = "MODEL_ACCESS_KEY", timeout_s: float = 120.0):
        self.host, self.path, self.key_env, self.timeout_s = host, path, key_env, timeout_s
        self._conn: http.client.HTTPSConnection | None = None

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _ensure_connected(self) -> float | None:
        """Open a connection if none is live; return its setup time in ms, else None."""
        if self._conn is not None and self._conn.sock is not None:
            return None
        self._conn = http.client.HTTPSConnection(self.host, timeout=self.timeout_s)
        t0 = now_ns()
        self._conn.connect()
        return (now_ns() - t0) / 1e6

    def stream_chat(self, body: dict[str, Any]) -> StreamResult:
        key = os.environ.get(self.key_env)
        if not key:
            raise ProviderError("missing_api_key")
        payload = json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                   "Accept": "text/event-stream", "Connection": "keep-alive"}
        res = StreamResult()
        res.connect_ms = self._ensure_connected()
        try:
            self._conn.request("POST", self.path, body=payload, headers=headers)
            res.t_sent = now_ns()
            resp = self._conn.getresponse()
        except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
            # A keep-alive connection the server already closed. Retry once on a fresh
            # connection, and flag it (logged, never silent).
            self.close()
            res.connect_ms = self._ensure_connected()
            res.retried_stale_connection = True
            self._conn.request("POST", self.path, body=payload, headers=headers)
            res.t_sent = now_ns()
            resp = self._conn.getresponse()
        except socket.timeout as e:
            self.close()
            raise ProviderError("timeout_before_response") from e
        res.t_headers = now_ns()
        res.headers = {k: resp.getheader(k) for k in HEADER_KEEP if resp.getheader(k)}
        res.ratelimit = {k: v for k, v in resp.getheaders() if k.lower().startswith("x-ratelimit")}
        if resp.status != 200:
            text = resp.read().decode(errors="replace")
            raise ProviderError("http_error", resp.status, text)

        calls: dict[int, dict[str, Any]] = {}
        try:
            while True:
                raw = resp.readline()
                if not raw:
                    break
                line = raw.decode().strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                chunk = json.loads(data)
                t = now_ns()
                if chunk.get("usage"):
                    res.usage = chunk["usage"]
                for ch in chunk.get("choices", []):
                    d = ch.get("delta") or {}
                    res.finish_reason = ch.get("finish_reason") or res.finish_reason
                    token = False
                    r = d.get("reasoning_content") or d.get("reasoning")
                    if r:
                        res.reasoning_chars += len(r)
                        token = True
                    if d.get("content"):
                        res.content += d["content"]
                        res.t_first_answer = res.t_first_answer or t
                        token = True
                    for tc in d.get("tool_calls") or []:
                        slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        slot["id"] = tc.get("id") or slot["id"]
                        fn = tc.get("function") or {}
                        slot["name"] += fn.get("name") or ""
                        slot["arguments"] += fn.get("arguments") or ""
                        res.t_first_answer = res.t_first_answer or t
                        token = True
                    if token:
                        res.t_first_any = res.t_first_any or t
                        res.t_last = t
            resp.read()  # drain so the connection can be reused
            res.t_end = now_ns()
        except socket.timeout as e:
            self.close()
            raise ProviderError("timeout_mid_stream") from e
        res.tool_calls = [calls[i] for i in sorted(calls)]
        if res.t_first_any is None:
            raise ProviderError("empty_stream", 200, json.dumps(res.usage))
        return res
