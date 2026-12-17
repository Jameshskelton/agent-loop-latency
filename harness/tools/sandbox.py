"""W1 tools: a coding agent's file and shell tools, executed in a DigitalOcean Harness Runtime sandbox.

Every tool call is one HTTP request to the sandbox exec API
(POST /v2/harness-runtime/sessions/{id}/sandbox/exec) over a persistent keep-alive connection.
Calling the API directly (not doctl) keeps CLI start-up time out of tool_exec (verification V6).

The API reports the command's in-guest duration (`duration_ms`), which is recorded with each
tool_exec span, so tool_exec - guest_duration_ms = API + network overhead for that call.
"""
from __future__ import annotations

import base64
import http.client
import json
import os
import posixpath
import ssl
import time
from typing import Any

API_HOST = "api.digitalocean.com"
REPO_DIR = "/workspace/repo"

SCHEMAS = [
    {"type": "function", "function": {
        "name": "run_command",
        "description": "Run a shell command in the repository root (/workspace/repo) and return its exit code, stdout and stderr. Each call starts a fresh shell in the repository root.",
        "parameters": {"type": "object", "properties": {"cmd": {"type": "string", "description": "Shell command to run"}},
                       "required": ["cmd"]}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "Read a text file. Paths are relative to the repository root.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "Create or overwrite a text file with the given content. Paths are relative to the repository root; missing directories are created.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                       "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "edit_file",
        "description": "Replace one exact occurrence of old_text with new_text in an existing file. old_text must match the file exactly once (including whitespace); include enough surrounding lines to make it unique. Paths are relative to the repository root.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_text": {"type": "string"},
                                                        "new_text": {"type": "string"}},
                       "required": ["path", "old_text", "new_text"]}}},
    {"type": "function", "function": {
        "name": "list_dir",
        "description": "List a directory. Paths are relative to the repository root; use '.' for the root.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
]
_REQUIRED = {s["function"]["name"]: s["function"]["parameters"]["required"] for s in SCHEMAS}

# Runs inside the sandbox (one exec call per edit). Request JSON arrives on stdin.
EDIT_SCRIPT = r"""
import json, sys
path = sys.argv[1]
req = json.load(sys.stdin)
old, new = req["old_text"], req["new_text"]
if not old:
    print("error: old_text is empty"); sys.exit(1)
try:
    with open(path) as f:
        text = f.read()
except FileNotFoundError:
    print(f"error: file not found: {path}"); sys.exit(1)
n = text.count(old)
if n != 1:
    print(f"error: old_text matches {n} times in {path}; it must match exactly once"
          + (" (include more surrounding lines)" if n > 1 else " (check whitespace and indentation)"))
    sys.exit(1)
with open(path, "w") as f:
    f.write(text.replace(old, new, 1))
print(f"edited {path}: replaced {len(old)} chars with {len(new)} chars")
"""


class SandboxAPIError(RuntimeError):
    def __init__(self, status: int | None, body: str):
        super().__init__(f"sandbox exec failed: status={status} body={body[:200]}")
        self.status, self.body = status, body


class SandboxClient:
    """Minimal client for the sandbox exec endpoint, one persistent HTTPS connection."""

    def __init__(self, session_id: str, token_env: str = "DIGITALOCEAN_TOKEN", host: str = API_HOST,
                 timeout_s: float = 300):
        self.session_id = session_id
        self.host = host
        self.path = f"/v2/harness-runtime/sessions/{session_id}/sandbox/exec"
        self._token_env = token_env
        self._timeout = timeout_s
        self._ctx = ssl.create_default_context()
        self._conn: http.client.HTTPSConnection | None = None

    def _connect(self) -> float:
        t0 = time.monotonic_ns()
        self._conn = http.client.HTTPSConnection(self.host, 443, timeout=self._timeout, context=self._ctx)
        self._conn.connect()
        return (time.monotonic_ns() - t0) / 1e6

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def exec(self, argv: list[str], stdin: bytes | None = None, workdir: str | None = None,
             timeout_seconds: int = 60) -> dict[str, Any]:
        body: dict[str, Any] = {"argv": argv, "timeout_seconds": timeout_seconds}
        if workdir:
            body["workdir"] = workdir
        if stdin is not None:
            body["stdin"] = base64.b64encode(stdin).decode()
        payload = json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {os.environ[self._token_env]}",
                   "Content-Type": "application/json", "Accept": "application/json"}
        connect_ms = None
        retried = False
        for attempt in (1, 2):
            if self._conn is None:
                connect_ms = self._connect()
            try:
                self._conn.request("POST", self.path, body=payload, headers=headers)
                resp = self._conn.getresponse()
                data = resp.read()
                break
            except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError,
                    http.client.CannotSendRequest):
                # server closed an idle keep-alive connection: reconnect once, and log that we did
                self.close()
                if attempt == 2:
                    raise
                retried = True
        if resp.status != 200:
            raise SandboxAPIError(resp.status, data.decode(errors="replace"))
        out = json.loads(data)
        out["_connect_ms"] = connect_ms
        out["_retried_stale_connection"] = retried
        out["_truncated_header"] = resp.getheader("x-stdout-truncated") or resp.getheader("x-output-truncated")
        return out


def _safe_rel(path: str) -> str | None:
    """Normalise a repo-relative path; None if it escapes the repository."""
    if not isinstance(path, str) or not path.strip():
        return None
    p = posixpath.normpath(path.strip())
    if p.startswith("/workspace/repo/") or p == "/workspace/repo":
        p = posixpath.relpath(p, REPO_DIR)
    if p.startswith("/") or p == ".." or p.startswith("../"):
        return None
    return p


class SandboxTools:
    tool_type = "sandbox_exec"
    schemas = SCHEMAS

    def __init__(self, client: SandboxClient, command_timeout_s: int = 120):
        self.client = client
        self.command_timeout_s = command_timeout_s
        self.last_meta: dict[str, Any] = {}

    def validate(self, name: str, args: Any) -> str | None:
        if name not in _REQUIRED:
            return "unknown_tool"
        if not isinstance(args, dict):
            return "args_not_object"
        missing = [k for k in _REQUIRED[name] if k not in args]
        if missing:
            return "missing_args:" + ",".join(missing)
        if "path" in args and _safe_rel(args["path"]) is None:
            return "path_outside_repo"
        if name == "run_command" and not isinstance(args["cmd"], str):
            return "bad_arg_type:cmd"
        if name == "write_file" and not isinstance(args["content"], str):
            return "bad_arg_type:content"
        if name == "edit_file" and not (isinstance(args["old_text"], str) and isinstance(args["new_text"], str)):
            return "bad_arg_type:old_text/new_text"
        return None

    def _exec(self, argv, stdin=None, timeout=60):
        return self.client.exec(argv, stdin=stdin, workdir=REPO_DIR, timeout_seconds=timeout)

    def call(self, name: str, args: dict[str, Any]) -> tuple[Any, float]:
        """Returns (output text, injected latency = 0). Details go to self.last_meta for the span."""
        self.last_meta = {}
        try:
            if name == "run_command":
                r = self._exec(["sh", "-c", args["cmd"]], timeout=self.command_timeout_s)
                text = f"exit_code: {r.get('exit_code')}\n--- stdout ---\n{r.get('stdout', '')}\n--- stderr ---\n{r.get('stderr', '')}"
            elif name == "read_file":
                r = self._exec(["cat", "--", _safe_rel(args["path"])])
                text = r.get("stdout", "") if r.get("exit_code") == 0 else f"error: {r.get('stderr', '').strip()}"
            elif name == "write_file":
                rel = _safe_rel(args["path"])
                r = self._exec(["sh", "-c", 'mkdir -p "$(dirname "$1")" && cat > "$1"', "sh", rel],
                               stdin=args["content"].encode())
                text = (f"wrote {len(args['content'].encode())} bytes to {rel}" if r.get("exit_code") == 0
                        else f"error: {r.get('stderr', '').strip()}")
            elif name == "edit_file":
                rel = _safe_rel(args["path"])
                r = self._exec(["python3", "-c", EDIT_SCRIPT, rel],
                               stdin=json.dumps({"old_text": args["old_text"], "new_text": args["new_text"]}).encode())
                text = (r.get("stdout", "") + r.get("stderr", "")).strip()
            elif name == "list_dir":
                r = self._exec(["ls", "-la", "--", _safe_rel(args["path"])])
                text = r.get("stdout", "") if r.get("exit_code") == 0 else f"error: {r.get('stderr', '').strip()}"
            else:  # validate() prevents this
                raise ValueError(name)
        except SandboxAPIError as e:
            self.last_meta = {"sandbox_api_error": True, "http_status": e.status}
            return f"error: sandbox API error (HTTP {e.status})", 0.0
        except (OSError, http.client.HTTPException) as e:
            self.last_meta = {"sandbox_api_error": True, "exception": type(e).__name__}
            return f"error: sandbox connection error ({type(e).__name__})", 0.0
        self.last_meta = {"exit_code": r.get("exit_code"), "guest_duration_ms": r.get("duration_ms"),
                          "connect_ms": r.get("_connect_ms"),
                          "retried_stale_connection": r.get("_retried_stale_connection"),
                          "api_truncated": r.get("_truncated_header")}
        return text, 0.0


# --- setup helpers (not timed as spans) ---------------------------------------------------

def upload_repo(client: SandboxClient, tar_gz: bytes) -> None:
    """Replace /workspace/repo with the contents of a .tar.gz, via exec stdin."""
    r = client.exec(["sh", "-c", f"rm -rf {REPO_DIR} && mkdir -p {REPO_DIR} && tar -xz -C {REPO_DIR}"],
                    stdin=tar_gz, workdir="/workspace", timeout_seconds=60)
    if r.get("exit_code") != 0:
        raise RuntimeError(f"repo upload failed: {r.get('stderr', '')[:300]}")


def run_hidden_test(client: SandboxClient, verify_code: str, verify_file: str) -> dict[str, Any]:
    """Upload the hidden verification test after the agent stops, run it, then delete it."""
    w = client.exec(["sh", "-c", 'mkdir -p "$(dirname "$1")" && cat > "$1"', "sh", verify_file],
                    stdin=verify_code.encode(), workdir=REPO_DIR)
    if w.get("exit_code") != 0:
        return {"passed": False, "error": "upload_failed", "detail": w.get("stderr", "")[-300:]}
    module = verify_file[:-3].replace("/", ".")
    r = client.exec(["python3", "-m", "unittest", module], workdir=REPO_DIR, timeout_seconds=120)
    client.exec(["rm", "-rf", verify_file.split("/")[0]], workdir=REPO_DIR)
    return {"passed": r.get("exit_code") == 0, "exit_code": r.get("exit_code"),
            "output_tail": (r.get("stderr", "") + r.get("stdout", ""))[-1500:]}
