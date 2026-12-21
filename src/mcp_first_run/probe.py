"""Bounded, discovery-only probe of an explicitly trusted local MCP stdio server.

Exercises explicitly selected initialize-based or 2026-07-28 discovery; not HTTP.
A process runs as the caller: withholding most environment variables is not a
sandbox. Never pass untrusted code or automatically constructed launch commands.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import signal
import unicodedata
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

HANDSHAKES = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
CURRENT = "2026-07-28"
PREFIX = "io.modelcontextprotocol/"
CLIENT = {"name": "mcp-first-run", "version": "0.1.0"}
MAX_LINE = 1024 * 1024
MAX_TOTAL = 4 * MAX_LINE
MAX_MESSAGES = 512
MAX_PAGES = 32
MAX_ITEMS = 2000
_LAUNCHERS = {
    "sh", "bash", "zsh", "fish", "dash", "ksh", "cmd", "pwsh", "powershell",
    "npx", "npm", "pnpm", "yarn", "bun", "bunx", "uv", "uvx", "pip", "pip3",
    "pipx", "curl", "wget", "ssh", "docker", "podman", "env",
}
_ENV = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}\Z")
_SECRET = re.compile(r"(?i)(?:bearer\s+\S+|(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|eyJ)[A-Za-z0-9._-]{10,}|AKIA[A-Z0-9]{16})")
_OMIT = {"description", "title", "examples", "default", "$comment", "example"}
_CORE_CAPS = ("tools", "resources", "prompts", "logging", "completions", "tasks", "experimental")
_SAFE_FLAGS = {"listChanged", "subscribe"}


class Problem(Exception):
    """Stable diagnostic; never interpolate server output or launch arguments."""
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _sensitive(value, secrets):
    # Look for credential-like text, actual opted-in values, and URL components
    # that commonly carry userinfo or tokens. This is not a general DLP filter.
    return (bool(_SECRET.search(value)) or any(s in value for s in secrets)
            or ("://" in value and ("@" in value or "?" in value or bool(value.partition("#")[2]))))


def _labels(value, secrets=()):
    if not isinstance(value, str) or not value or len(value) > 256:
        raise Problem("invalid_metadata", "Expected a nonempty bounded name or version.")
    if any(unicodedata.category(c).startswith("C") for c in value):
        raise Problem("invalid_metadata", "Control characters in names are not supported.")
    if _sensitive(value, secrets):
        raise Problem("sensitive_metadata", "A metadata field contains a possible credential; value omitted.")
    return value


def _schema(value, secrets, depth=0, property_map=False, literal=False):
    """Remove free-text annotations, vendor metadata and known credential values.

    Preserve structural constraints, including required/properties, enum and
    literal bounds; a server's published contract is still potentially private.
    """
    if depth > 48:
        raise Problem("schema_depth", "A tool input schema exceeds the supported nesting depth.")
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not property_map and not literal and (k in _OMIT or k.startswith("x-") or k == "_meta"):
                continue
            _labels(k, secrets)
            out[k] = _schema(v, secrets, depth + 1, not property_map and k in {
                "properties", "patternProperties", "$defs", "definitions",
                "dependentSchemas", "dependentRequired",
            }, literal or (not property_map and k in {"enum", "const"}))
        return out
    if isinstance(value, list):
        return [_schema(v, secrets, depth + 1, literal=literal) for v in value]
    if isinstance(value, str):
        if len(value) > 4096 or _sensitive(value, secrets):
            raise Problem("sensitive_metadata", "A schema literal is too large or looks sensitive; value omitted.")
    if isinstance(value, float) and not math.isfinite(value):
        raise Problem("invalid_json", "A schema number is not finite.")
    return value


def _launch(argv, timeout, allowlist):
    if (not isinstance(argv, list) or not 1 <= len(argv) <= 128 or
        not all(isinstance(x, str) and "\0" not in x and len(x) <= 16384 for x in argv)
        or not argv[0] or argv[0].startswith(("-", "\\\\", "//"))
        or any("://" in x for x in argv)):
        raise Problem("unsafe_command", "Supply an explicit local executable and arguments, not a URL.")
    exe = Path(argv[0]).name.lower()
    if exe.endswith((".cmd", ".bat")) or exe.removesuffix(".exe") in _LAUNCHERS:
        raise Problem("unsafe_command", "Use the installed server executable, not a shell, installer, or remote launcher.")
    if not isinstance(timeout, (float, int)) or isinstance(timeout, bool) or not 0 < timeout <= 120:
        raise Problem("invalid_timeout", "Set a positive timeout of at most 120 seconds.")
    if not isinstance(allowlist, (tuple, list)) or len(allowlist) > 32 or not all(
        isinstance(k, str) and _ENV.fullmatch(k) for k in allowlist):
        raise Problem("invalid_environment", "Provide at most 32 environment variable names, not assignments.")
    needed = ("PATH", "SystemRoot", "WINDIR") + tuple(allowlist)
    env = {k: os.environ[k] for k in needed if k in os.environ}
    secrets = tuple(env[k] for k in allowlist if k in env and len(env[k]) >= 4)
    return env, secrets


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate field")
        result[k] = v
    return result


def _invalid(_):
    raise ValueError("non-finite number")


class Session:
    def __init__(self, proc, mode):
        self.proc = proc
        self.mode = mode
        self.n = 0
        self.total = 0
        self.messages = 0

    async def send(self, obj):
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **obj}, separators=(",", ":")).encode() + b"\n")
        await self.proc.stdin.drain()

    async def request(self, method, params):
        self.n += 1
        if self.mode == "current":
            params = {**params, "_meta": {
                PREFIX + "protocolVersion": CURRENT,
                PREFIX + "clientInfo": CLIENT, PREFIX + "clientCapabilities": {},
            }}
        await self.send({"id": self.n, "method": method, "params": params})
        while True:
            try:
                line = await self.proc.stdout.readline()
            except ValueError:
                raise Problem("output_limit", "A server message exceeds the 1 MiB frame limit.") from None
            if not line:
                raise Problem("early_eof", "The server closed stdout before replying. Check its local startup command.")
            self.total += len(line)
            self.messages += 1
            if self.total > MAX_TOTAL or self.messages > MAX_MESSAGES:
                raise Problem("output_limit", "The server exceeded the bounded discovery output budget.")
            try:
                if not line.endswith(b"\n"):
                    raise ValueError("unterminated")
                msg = json.loads(line.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid)
                if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
                    raise ValueError("not JSON-RPC")
            except (ValueError, RecursionError):
                raise Problem("invalid_frame", "Stdout must contain only newline-delimited UTF-8 JSON-RPC; send logs to stderr.") from None
            if "method" in msg:
                if (not isinstance(msg["method"], str) or not msg["method"] or
                    "result" in msg or "error" in msg or
                    ("params" in msg and not isinstance(msg["params"], dict))):
                    raise Problem("invalid_rpc", "Invalid server request or notification.")
                if "id" not in msg:
                    continue
                if self.mode == "current":
                    raise Problem("server_request", "Current stdio servers must not send JSON-RPC requests.")
                rid = msg["id"]
                if type(rid) not in (str, int) or len(str(rid)) > 256:
                    raise Problem("invalid_rpc", "Server request ID is invalid.")
                if msg["method"] == "ping":
                    await self.send({"id": rid, "result": {}})
                else:
                    await self.send({"id": rid, "error": {"code": -32601, "message": "Not supported"}})
                continue
            if type(msg.get("id")) is not int or msg["id"] != self.n:
                raise Problem("mismatched_id", "A JSON-RPC reply did not match the outstanding request ID.")
            if ("result" in msg) == ("error" in msg):
                raise Problem("invalid_rpc", "A reply must contain exactly one of result or error.")
            if "error" in msg:
                err = msg["error"]
                if not isinstance(err, dict) or type(err.get("code")) is not int or not isinstance(err.get("message"), str):
                    raise Problem("invalid_rpc", "Malformed JSON-RPC error; raw error withheld.")
                if self.mode == "current" and err["code"] == -32022:
                    raise Problem("unsupported_version", "The server rejected the requested 2026-07-28 protocol revision.")
                raise Problem("rpc_error", f"The server returned an error for {method}; raw error withheld.")
            if not isinstance(msg["result"], dict):
                raise Problem("invalid_result", f"Expected an object result for {method}.")
            result = msg["result"]
            if self.mode == "current" and result.get("resultType", "complete") != "complete":
                raise Problem("incomplete_result", f"{method} did not return a complete result; no interaction attempted.")
            return result


async def _walk(session, report, secrets):
    if session.mode == "current":
        hello = await session.request("server/discover", {})
        versions = hello.get("supportedVersions")
        if not isinstance(versions, list) or CURRENT not in versions or not all(isinstance(v, str) for v in versions):
            raise Problem("unsupported_version", "server/discover did not advertise the requested 2026-07-28 revision.")
        meta = hello.get("_meta", {})
        if not isinstance(meta, dict):
            raise Problem("invalid_discover", "The optional server metadata is not an object.")
        info = meta.get(PREFIX + "serverInfo")
        version = CURRENT
    else:
        hello = await session.request("initialize", {
            "protocolVersion": HANDSHAKES[0], "capabilities": {}, "clientInfo": CLIENT,
        })
        version = hello.get("protocolVersion")
        if version not in HANDSHAKES:
            raise Problem("unsupported_version", "The server did not select a supported initialize-based MCP revision.")
        info = hello.get("serverInfo")
        if not isinstance(info, dict):
            raise Problem("invalid_initialize", "initialize must return a serverInfo object.")
    report["protocol_version"] = version
    if info is not None:
        if not isinstance(info, dict):
            raise Problem("invalid_metadata", "The supplied server identity must be an object.")
        report["server"] = {key: _labels(info.get(key), secrets) for key in ("name", "version")}
    caps = hello.get("capabilities")
    if not isinstance(caps, dict):
        raise Problem("invalid_capability", "Discovery must return a capabilities object.")
    for cap in _CORE_CAPS:
        if cap in caps:
            if not isinstance(caps[cap], dict):
                raise Problem("invalid_capability", "An advertised core capability is not an object.")
            if any(not isinstance(caps[cap][k], bool) for k in _SAFE_FLAGS.intersection(caps[cap])):
                raise Problem("invalid_capability", "A core capability flag is not boolean.")
            report["capabilities"][cap] = {k: caps[cap][k] for k in sorted(_SAFE_FLAGS.intersection(caps[cap]))}
    if session.mode == "legacy":
        await session.send({"method": "notifications/initialized"})
    for kind in ("tools", "resources", "prompts"):
        if kind not in caps:
            continue
        count, cursor, visited, names = 0, None, set(), set()
        for _ in range(MAX_PAGES):
            page = await session.request(f"{kind}/list", {"cursor": cursor} if cursor is not None else {})
            items = page.get(kind)
            if not isinstance(items, list):
                raise Problem("invalid_list", f"{kind}/list must return an array named {kind}.")
            count += len(items)
            if count > MAX_ITEMS:
                raise Problem("item_limit", f"{kind}/list exceeded the item budget; inventory is incomplete.")
            for item in items:
                if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
                    raise Problem("invalid_item", f"A {kind}/list item is missing a valid name.")
                if kind == "resources" and (not isinstance(item.get("uri"), str) or not item["uri"]):
                    raise Problem("invalid_item", "A listed resource is missing its URI.")
                if kind != "tools":
                    continue  # Count only. Never retain resource URIs or prompt arguments.
                name = _labels(item["name"], secrets)
                if name in names:
                    raise Problem("duplicate_tool", "A tool name appeared more than once; inventory is ambiguous.")
                names.add(name)
                schema = item.get("inputSchema")
                if not isinstance(schema, dict) or schema.get("type") != "object":
                    raise Problem("invalid_schema", "A listed tool lacks an object inputSchema.")
                if "properties" in schema and not isinstance(schema["properties"], dict):
                    raise Problem("invalid_schema", "Tool schema properties must be an object.")
                if "required" in schema and (not isinstance(schema["required"], list) or not all(
                    isinstance(x, str) for x in schema["required"])):
                    raise Problem("invalid_schema", "Tool schema required must be an array of strings.")
                report["tools"].append({"name": name, "inputSchema": _schema(schema, secrets)})
            if "nextCursor" not in page:
                break
            cursor = page["nextCursor"]
            if not isinstance(cursor, str) or len(cursor) > 2048 or cursor in visited:
                raise Problem("invalid_cursor", f"{kind}/list returned an invalid or repeated cursor.")
            visited.add(cursor)
        else:
            raise Problem("page_limit", f"{kind}/list exceeded the page limit; inventory is incomplete.")
        report["counts"][kind] = count
    report["tools"].sort(key=lambda x: x["name"])


async def _stop(proc):
    # MCP lifecycle: EOF, then terminate, then kill. Keep cleanup bounded and
    # clean up group children on POSIX even when the leader has already exited.
    proc.stdin.close()
    try:
        await asyncio.wait_for(proc.wait(), .25)
    except TimeoutError:
        pass
    def stop_group(hard):
        try:
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGKILL if hard else signal.SIGTERM)
            elif proc.returncode is None:
                (proc.kill if hard else proc.terminate)()
        except ProcessLookupError:
            pass
    stop_group(False)
    if proc.returncode is None:
        try:
            await asyncio.wait_for(proc.wait(), .20)
        except TimeoutError:
            pass
    stop_group(True)
    # Drain a paused StreamReader after termination to allow pipe EOF and avoid
    # unbounded wait when the child's final frame exceeded its read-ahead limit.
    async def drain():
        while await proc.stdout.read(64 * 1024):
            pass
    try:
        await asyncio.wait_for(drain(), .25)
        await asyncio.wait_for(proc.wait(), .25)
    except TimeoutError:
        pass


async def _run(argv, cwd, timeout, allowlist, report, mode):
    if mode not in ("current", "legacy"):
        raise Problem("invalid_mode", "Select legacy or current discovery mode.")
    env, secrets = _launch(argv, timeout, allowlist)
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=cwd, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=MAX_LINE, start_new_session=(os.name == "posix"),
    )
    try:
        await asyncio.wait_for(_walk(Session(proc, mode), report, secrets), timeout)
    finally:
        await _stop(proc)


def probe(argv: list[str], *, cwd: str | None = None, timeout: float = 8,
          env_allowlist: tuple[str, ...] = (), mode: str = "legacy") -> dict:
    """Inspect one trusted local server. Returns observed discovery, never calls tools."""
    report = {"schema_version": 1, "command": "probe", "mode": mode if mode in ("legacy", "current") else None, "status": "fail",
              "evidence": "observed", "protocol_version": None, "server": {},
              "capabilities": {}, "tools": [], "counts": {}, "findings": []}
    try:
        def run():
            return asyncio.run(_run(argv, cwd, timeout, env_allowlist, report, mode))
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            run()
        else:
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(run).result()
    except Problem as exc:
        code, message = exc.code, str(exc)
    except TimeoutError:
        code, message = "timeout", "The server did not finish discovery before the session deadline."
    except (BrokenPipeError, ConnectionResetError):
        code, message = "closed_pipe", "The server closed a pipe before discovery finished."
    except (OSError, ValueError, TypeError):
        code, message = "launch_error", "Could not launch that local executable. Check the path and working directory."
    else:
        report["status"] = "pass"
        return report
    report["findings"].append({"code": code, "severity": "error", "message": message, "evidence": "observed"})
    return report
