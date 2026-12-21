"""Inspect the shape of one install file. Never launch, discover, or connect.

Reference subset: Claude desktop local stdio, Claude Code project MCP JSON,
Cursor mcp.json, VS Code editor-managed and native Copilot files, Codex TOML.
See docs/doctor.md for scope. A pass is NOT evidence that an app works.
"""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import tomllib
from urllib.parse import urlsplit

PROFILES = ("auto", "claude-desktop", "claude-code", "cursor", "vscode", "codex")
MAX_BYTES = 1024 * 1024
MAX_SERVERS = 256
_KEYS = ("mcpServers", "servers", "mcp_servers")


class _Invalid(Exception):
    """Parser error whose details must never enter diagnostics."""


def _reject(*_):
    raise _Invalid()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _reject()
        result[key] = value
    return result


def _json(text):
    # Python versions differ on deeply nested JSON. Bound it before decoding,
    # including nesting in ignored fields; brackets inside strings do not count.
    depth = 0
    quoted = escaped = False
    for ch in text:
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in "[{":
            depth += 1
            if depth > 96:
                _reject()
        elif ch in "]}":
            depth -= 1
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_reject)


def _read(path):
    # Don't hang on a pipe or terminal; inspect the same descriptor we read.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as src:
        meta = os.fstat(src.fileno())
        if not stat.S_ISREG(meta.st_mode):
            raise OSError("not a regular file")
        if meta.st_size > MAX_BYTES:
            raise OverflowError()
        raw = src.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise OverflowError()
    return raw.decode("utf-8-sig")


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


def _string_list(value):
    return isinstance(value, list) and all(isinstance(v, str) and "\x00" not in v for v in value)


def _loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.rstrip(".").lower() == "localhost"


def _entry(config, name, ordinal, profile, emit):
    def note(code, msg, severity="error", evidence="observed"):
        emit(code, severity, f"Server #{ordinal}: {msg}", evidence)

    if not _text(name):
        note("entry.name", "use a nonempty server name.")
    elif profile == "claude-code" and not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        note("entry.name.claude", "use letters, digits, underscore or hyphen for this profile.")
    if not isinstance(config, dict):
        note("entry.object", "replace this entry with a server definition object.")
        return

    cmd, url = "command" in config, "url" in config
    if cmd == url:
        note("transport.ambiguous" if cmd else "transport.missing",
             "supply exactly one of command (local stdio) or url (remote).")
        return
    kind = config.get("type")
    if "type" in config and (not _text(kind) or kind not in ("stdio", "http", "sse", "ws", "local")):
        note("transport.unsupported", "the specified type is outside the supported core profile.")
        return
    if cmd and kind is not None and kind not in (
        ("stdio", "local") if profile in ("vscode-native", "generic-json") else ("stdio",)
    ):
        note("transport.mismatch", "a command needs the local stdio transport, not a URL transport.")
    if url and kind in ("stdio", "local"):
        note("transport.mismatch", "a URL needs a remote transport, not a command transport.")
    if profile == "vscode-editor" and kind is None:
        note("transport.type", "set the documented editor transport type: stdio, http or sse.")
    if profile == "claude-code" and url and kind is None:
        note("transport.type", "Claude Code defaults to stdio. Set type to http, sse or ws for this URL.")
    elif profile == "generic-json" and url and kind is None:
        note("transport.implicit", "this URL has no type; Claude Code expects an explicit remote type. "
             "Select a client profile to check its rules.", "warning", "predicted")
    if url and profile == "claude-desktop":
        note("desktop.local-only", "this profile covers Desktop's local stdio file only; "
             "configure remote connectors separately.")
    if kind == "ws" and profile not in ("claude-code", "generic-json"):
        note("transport.unsupported", "WebSocket entries are not covered by this client profile.")
    if profile == "codex":
        if kind is not None:
            note("codex.type", "the documented TOML form selects transport by command or url, not type.",
                 "warning", "predicted")
        if "headers" in config:
            note("codex.headers", "use http_headers or env_http_headers for native Codex TOML.",
                 "warning", "predicted")
    if profile == "vscode-native" and any(k in config for k in ("envFile", "dev", "sandboxEnabled")):
        note("vscode.editor-field", "an editor-only field does not transfer to portable Copilot config.",
             "warning", "predicted")

    if "args" in config and not _string_list(config["args"]):
        note("args.list", "pass arguments as an array of strings, not a combined command line.")
    for key in ("env", "headers", "http_headers", "env_http_headers"):
        if key not in config:
            continue
        obj = config[key]
        scalar_env = key == "env" and profile == "vscode-editor"
        valid = isinstance(obj, dict) and all(
            _text(k) and (isinstance(v, str) and "\x00" not in v or
                          scalar_env and (v is None or type(v) in (float, int)))
            for k, v in obj.items()
        )
        if not valid:
            note(f"{key}.map", f"check the {key} mapping and its value types for this profile.")
    if "env_vars" in config and profile == "codex" and not _string_list(config["env_vars"]):
        note("env_vars.list", "env_vars must be an array of environment-variable names.")
    if "bearer_token_env_var" in config and profile == "codex" and not _text(config["bearer_token_env_var"]):
        note("codex.token-env", "provide an environment-variable name for bearer authentication.")
    if ({"args", "env", "cwd"} & config.keys() if url else
        {"headers", "http_headers", "env_http_headers", "bearer_token_env_var"} & config.keys()):
        note("transport.foreign-field", "a field belongs to the other transport; check client behavior.",
             "warning", "predicted")
    if cmd:
        command = config["command"]
        if not _text(command):
            note("command.value", "use a nonempty executable name or path.")
            return
        leaf = command.replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe")
        args = config.get("args", [])
        if leaf in ("npx", "npx.cmd", "uvx", "pipx", "bunx"):
            note("install.launcher", "a package runner is configured. Preinstall prerequisites "
                 "and pin the server version for repeatable installs.", "warning", "predicted")
        if command.startswith(("./", "../", ".\\", "..\\")):
            note("install.relative", "a relative executable depends on the host's working directory.",
                 "warning", "predicted")
        if leaf == "docker" and isinstance(args, list) and any(x in ("--detach", "-d") for x in args):
            note("install.detach", "detaching Docker can close the stdio session; run in the foreground.",
                 "warning", "predicted")
        return

    address = config["url"]
    if not _text(address):
        note("url.value", "provide a nonempty remote endpoint.")
        return
    if "$" + "{" in address:
        note("url.template", "endpoint includes a placeholder; its resolved URL was not validated.",
             "warning", "untested")
        return
    try:
        parts = urlsplit(address)
        host = parts.hostname
        _ = parts.port  # also rejects malformed/out-of-range ports
        schemes = ("ws", "wss") if kind == "ws" else ("http", "https")
        if (parts.scheme not in schemes or not host or
                any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in address) or "\\" in address):
            raise ValueError
        if parts.username is not None or parts.password is not None:
            note("url.userinfo", "remove credentials from the endpoint; use the client's auth settings.")
        if parts.scheme in ("http", "ws") and not _loopback(host):
            note("url.cleartext", "use an encrypted endpoint outside loopback.", "warning", "predicted")
    except ValueError:
        note("url.format", "check the absolute endpoint, scheme, host, and port.")


def doctor(path: str, *, profile: str = "auto") -> dict:
    """Return a redacted report; no client, endpoint or program is contacted."""
    findings = []
    report = {"schema_version": 1, "command": "doctor", "status": "pass", "evidence": "static",
              "inputs": {"profile": profile if profile in PROFILES else "unknown"}, "findings": findings}

    def emit(code, severity, message, evidence="observed"):
        findings.append(dict(code=code, severity=severity, message=message, evidence=evidence))
        if severity == "error":
            report["status"] = "fail"

    emit("runtime.untested", "info", "No client, server, environment, or credentials were tested.", "untested")
    if profile not in PROFILES:
        emit("profile.unknown", "error", "Choose one of: " + ", ".join(PROFILES) + ".")
        return report
    try:
        source = Path(path)
        text = _read(source)
        fmt = "toml" if source.suffix.lower() == ".toml" or profile == "codex" else "json"
        report["inputs"]["format"] = fmt
        obj = tomllib.loads(text) if fmt == "toml" else _json(text)
    except OverflowError:
        emit("config.size", "error", "Choose a configuration file no larger than 1 MiB.")
        return report
    except (OSError, TypeError):
        emit("config.read", "error", "Choose a readable regular configuration file.")
        return report
    except (ValueError, RecursionError, _Invalid):
        emit("config.syntax", "error", "Check UTF-8 encoding, syntax, duplicate keys, and excessive nesting. "
             "Only strict JSON or TOML is supported.")
        return report
    if not isinstance(obj, dict):
        emit("config.object", "error", "Use a top-level object or table containing server definitions.")
        return report
    roots = [k for k in _KEYS if k in obj]
    if len(roots) != 1:
        emit("config.wrapper", "error", "Supply one server map: mcpServers (portable JSON), "
             "servers (VS Code editor JSON), or mcp_servers (Codex TOML).")
        return report
    root = roots[0]
    resolved = profile
    if profile == "auto":
        if fmt == "toml":
            resolved = "codex"
        elif source.name == "claude_desktop_config.json":
            resolved = "claude-desktop"
        elif source.parent.name == ".cursor":
            resolved = "cursor"
        elif root == "servers" or source.parent.name == ".vscode" or source.name == "mcp-config.json":
            resolved = "vscode"
        else:
            resolved = "generic-json"
    if resolved == "vscode":
        if source.name == "mcp.json" and source.parent.name == ".vscode":
            resolved = "vscode-editor"
        elif source.name in (".mcp.json", "mcp-config.json"):
            resolved = "vscode-native"
        else:
            resolved = "vscode-editor" if root == "servers" else "vscode-native"
    expected = {"codex": "mcp_servers", "vscode-editor": "servers"}.get(resolved, "mcpServers")
    if (root != expected) or ((fmt == "toml") != (resolved == "codex")):
        emit("config.profile", "error", "The wrapper or file format does not match this profile.")
        return report
    if resolved == "generic-json":
        emit("profile.shared", "info", "This JSON layout is shared by several clients. "
             "Select a profile explicitly for client-specific checks.")
    report["inputs"]["resolved_profile"] = resolved
    entries = obj[root]
    if not isinstance(entries, dict) or not entries or len(entries) > MAX_SERVERS:
        emit("servers.map", "error", "Provide a nonempty server map with at most 256 entries.")
        return report
    report["inputs"]["server_count"] = len(entries)
    emit("config.shape", "info", "Recognized the configuration wrapper; inspecting core transport fields.")
    if resolved == "vscode-native" and "inputs" in obj:
        emit("vscode.editor-inputs", "warning", "Portable Copilot configuration does not resolve editor input prompts.",
             "predicted")
    for ordinal, (name, config) in enumerate(entries.items(), start=1):
        _entry(config, name, ordinal, resolved, emit)
    return report
