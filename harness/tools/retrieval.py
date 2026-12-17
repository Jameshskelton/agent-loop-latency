"""W2 tools: search(query, k) via the Knowledge Base standalone retrieve endpoint, and fetch(doc_id)
from the corpus snapshot served by the RIC1 HTTP service (mock_api_server, GET /v1/docs/<id>).

Both are ordinary client-side tool calls, so each is timed as a tool_exec span (design §W2, V8).
search is HTTPS with a persistent connection to kbaas.do-ai.run (Cloudflare edge, even inside DO);
fetch is plain HTTP to the RIC1 service, like the W3 mock APIs.
"""
from __future__ import annotations

import http.client
import json
import os
import time
from typing import Any

from .mock_http import MockHTTPClient

KB_HOST = "kbaas.do-ai.run"

SCHEMAS = [
    {"type": "function", "function": {
        "name": "search",
        "description": "Search the DigitalOcean documentation snapshot. Returns the best-matching passages, "
                       "each with the doc_id of the page it comes from.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "What to look for."},
            "k": {"type": "integer", "description": "Number of passages to return (1-10, default 5)."}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "fetch",
        "description": "Fetch the full text of one documentation page by its doc_id (as returned by search).",
        "parameters": {"type": "object", "properties": {
            "doc_id": {"type": "string", "description": "The doc_id from a search result."}},
            "required": ["doc_id"]}}},
]
REQUIRED = {"search": ["query"], "fetch": ["doc_id"]}


def validate(name: str, args: Any) -> str | None:
    if name not in REQUIRED:
        return "unknown_tool"
    if not isinstance(args, dict):
        return "args_not_object"
    for k in REQUIRED[name]:
        if not isinstance(args.get(k), str) or not args[k].strip():
            return f"missing_or_bad_{k}"
    if name == "search" and "k" in args and not isinstance(args["k"], int):
        return "bad_k"
    return None


def item_to_doc_id(item_name: str) -> str:
    base = item_name.rsplit("/", 1)[-1]
    return base[:-3] if base.endswith(".md") else base


class KBClient:
    """Persistent HTTPS connection to the retrieve endpoint; one retry on a stale connection."""

    def __init__(self, kb_uuid: str, token: str | None = None, timeout_s: float = 30):
        self.kb_uuid = kb_uuid
        self.token = token or os.environ["DIGITALOCEAN_TOKEN"]
        self._timeout = timeout_s
        self._conn: http.client.HTTPSConnection | None = None

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def request(self, method: str, path: str, body: Any = None):
        """Returns (status, parsed body or raw text, headers, connect_ms or None, retried_stale)."""
        payload = json.dumps(body).encode() if body is not None else None
        h = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        connect_ms, retried = None, False
        for attempt in (1, 2):
            if self._conn is None:
                t0 = time.monotonic_ns()
                self._conn = http.client.HTTPSConnection(KB_HOST, timeout=self._timeout)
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
        try:
            parsed = json.loads(data or b"{}")
        except json.JSONDecodeError:
            parsed = data[:500].decode(errors="replace")
        return resp.status, parsed, dict(resp.getheaders()), connect_ms, retried

    def retrieve(self, query: str, num_results: int, alpha: float):
        return self.request("POST", f"/v1/{self.kb_uuid}/retrieve",
                            {"query": query, "num_results": num_results, "alpha": alpha})


class RetrievalTools:
    tool_type = "retrieval"
    schemas = SCHEMAS

    def __init__(self, kb: KBClient, docs: MockHTTPClient, alpha: float, k_default: int, k_max: int):
        self.kb, self.docs = kb, docs
        self.alpha, self.k_default, self.k_max = alpha, k_default, k_max
        self.last_meta: dict[str, Any] = {}
        self.searched: list[str] = []      # doc_ids returned by search, in order
        self.fetched: list[str] = []       # doc_ids successfully fetched

    def validate(self, name: str, args: Any) -> str | None:
        return validate(name, args)

    def call(self, name: str, args: dict[str, Any]) -> tuple[Any, float]:
        return (self._search(args) if name == "search" else self._fetch(args)), 0.0

    def _search(self, args):
        k = max(1, min(self.k_max, args.get("k") or self.k_default))
        try:
            status, body, h, connect_ms, retried = self.kb.retrieve(args["query"], k, self.alpha)
        except (OSError, http.client.HTTPException) as e:
            self.last_meta = {"tool_api_error": True, "backend": "kb_retrieve", "exception": type(e).__name__}
            return {"error": f"search service unreachable ({type(e).__name__})"}
        self.last_meta = {"backend": "kb_retrieve", "http_status": status, "connect_ms": connect_ms,
                          "retried_stale_connection": retried, "k": k, "cf_ray": h.get("cf-ray") or h.get("CF-RAY")}
        if status != 200 or not isinstance(body, dict):
            self.last_meta["tool_api_error"] = True
            return {"error": f"search failed (HTTP {status})"}
        results = []
        for r in body.get("results", []):
            did = item_to_doc_id((r.get("metadata") or {}).get("item_name", ""))
            results.append({"doc_id": did, "text": r.get("text_content", "")})
            self.searched.append(did)
        self.last_meta["n_results"] = len(results)
        return {"results": results}

    def _fetch(self, args):
        did = args["doc_id"].strip()
        try:
            status, body, h, connect_ms, retried = self.docs.request("GET", f"/v1/docs/{did}")
        except (OSError, http.client.HTTPException) as e:
            self.last_meta = {"tool_api_error": True, "backend": "docs_http", "exception": type(e).__name__}
            return {"error": f"document service unreachable ({type(e).__name__})"}
        self.last_meta = {"backend": "docs_http", "http_status": status, "connect_ms": connect_ms,
                          "retried_stale_connection": retried, "handler_ms": float(h.get("X-Handler-Ms") or 0.0)}
        if status == 200:
            self.fetched.append(did)
            return f"doc_id: {body['doc_id']}\ntitle: {body['title']}\n\n{body['text']}"
        return body
