"""Black-box profile, boundary and report privacy tests (no clients or network)."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mcp_first_run.doctor import MAX_BYTES, PROFILES, doctor


class DoctorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def inspect(self, data, *, name="input.json", profile="auto"):
        target = self.base / name
        target.parent.mkdir(exist_ok=True)
        if isinstance(data, bytes):
            target.write_bytes(data)
        elif isinstance(data, str):
            target.write_text(data, encoding="utf-8")
        else:
            target.write_text(json.dumps(data), encoding="utf-8")
        return doctor(str(target), profile=profile)

    def assertFinding(self, report, code, severity=None, evidence=None):
        for f in report["findings"]:
            if f["code"] == code:
                if severity:
                    self.assertEqual(f["severity"], severity)
                if evidence:
                    self.assertEqual(f["evidence"], evidence)
                return
        self.fail(f"Missing code: {code}")

    def test_desktop_shape_and_generic_shape(self):
        cfg = {"mcpServers": {"server": {"command": "example", "args": ["", "file with spaces"],
                                          "env": {"EXAMPLE": "placeholder"}}}}
        for profile in ("claude-desktop", "claude-code", "cursor", "auto"):
            with self.subTest(profile=profile):
                r = self.inspect(cfg, profile=profile)
                self.assertEqual(r["status"], "pass")
                self.assertEqual(r["evidence"], "static")
                self.assertEqual(r["schema_version"], 1)
                self.assertEqual(r["inputs"]["server_count"], 1)
                self.assertFinding(r, "runtime.untested", "info", "untested")
        self.assertFinding(self.inspect(cfg), "profile.shared")
        r = self.inspect(cfg, name="claude_desktop_config.json")
        self.assertEqual(r["inputs"]["resolved_profile"], "claude-desktop")
        self.assertEqual(self.inspect(cfg, name=".cursor/mcp.json")["inputs"]["resolved_profile"], "cursor")

    def test_same_url_differs_by_client(self):
        data = {"mcpServers": {"example": {"url": "https://example.test/mcp"}}}
        self.assertEqual(self.inspect(data, profile="cursor")["status"], "pass")
        self.assertFinding(self.inspect(data, profile="claude-code"), "transport.type", "error")
        self.assertFinding(self.inspect(data, profile="claude-desktop"), "desktop.local-only", "error")
        self.assertFinding(self.inspect(data), "transport.implicit", "warning", "predicted")
        self.assertEqual(self.inspect({"mcpServers": {"ws": {"type": "ws", "url": "wss://example.test"}}},
                                      profile="claude-code")["status"], "pass")

    def test_vscode_native_and_legacy_rules(self):
        cfg = {"servers": {"a": {"type": "stdio", "command": "app", "env": {"number": 8, "none": None}}}}
        self.assertEqual(self.inspect(cfg, profile="vscode")["status"], "pass")
        self.assertEqual(self.inspect(cfg)["inputs"]["resolved_profile"], "vscode-editor")
        self.assertFinding(self.inspect(cfg, name="mcp-config.json", profile="vscode"), "config.profile")
        self.assertFinding(self.inspect({"mcpServers": {"a": {"command": "app"}}},
                                        name=".vscode/mcp.json"), "config.profile")
        del cfg["servers"]["a"]["type"]
        self.assertFinding(self.inspect(cfg), "transport.type", "error")
        native = {"mcpServers": {"a": {"type": "stdio", "command": "app", "env": {"number": "8"},
                                       "envFile": "x"}}, "inputs": []}
        r = self.inspect(native, name="mcp-config.json")
        self.assertEqual(r["inputs"]["resolved_profile"], "vscode-native")
        self.assertFinding(r, "vscode.editor-inputs", "warning", "predicted")
        self.assertFinding(r, "vscode.editor-field", "warning", "predicted")

    def test_both_codex_transports(self):
        cfg = ('[mcp_servers.local]\ncommand="python"\nargs=["a.py"]\nenv_vars=["TEST"]\n'
               '[mcp_servers.local.env]\nEXAMPLE_KEY="value"\n[mcp_servers.remote]\n'
               'url="https://example.test/mcp"\nbearer_token_env_var="X"\n'
               'http_headers={a="b"}\nenv_http_headers={c="d"}\n')
        for p in ("auto", "codex"):
            r = self.inspect(cfg, name="config.toml", profile=p)
            self.assertEqual(r["status"], "pass")
            self.assertEqual(r["inputs"]["server_count"], 2)
        r = self.inspect('[mcp_servers.remote]\nurl="https://h"\nheaders={a="b"}', name="config.toml")
        self.assertFinding(r, "codex.headers", "warning")
        self.assertFinding(self.inspect(cfg, name="config.toml", profile="cursor"), "config.profile")

    def test_command_and_url_findings(self):
        cases = [
            ({"command": "npx", "args": ["example"]}, "install.launcher", "warning"),
            ({"command": "../bin/example"}, "install.relative", "warning"),
            ({"command": "docker", "args": ["run", "-d", "example"]}, "install.detach", "warning"),
            ({"command": "a", "url": "https://example.test"}, "transport.ambiguous", "error"),
            ({"type": "http"}, "transport.missing", "error"),
            ({"command": ""}, "command.value", "error"),
            ({"command": "a", "args": "one big string"}, "args.list", "error"),
            ({"command": "a", "env": {"one": [2]}}, "env.map", "error"),
            ({"command": "a", "type": ["bad"]}, "transport.unsupported", "error"),
            ({"url": "https://h", "type": "stdio"}, "transport.mismatch", "error"),
            ({"url": "https://hidden:pw@example.test", "type": "http"}, "url.userinfo", "error"),
            ({"url": "https://h:notaport"}, "url.format", "error"),
            ({"url": "ftp://h"}, "url.format", "error"),
            ({"url": "https://a b"}, "url.format", "error"),
            ({"url": "https://["}, "url.format", "error"),
            ({"url": "http://example.test"}, "url.cleartext", "warning"),
            ({"url": "$" + "{env:DEMO_ENDPOINT}"}, "url.template", "warning"),
        ]
        for entry, code, severity in cases:
            with self.subTest(code=code):
                r = self.inspect({"mcpServers": {"example": entry}})
                self.assertFinding(r, code, severity)
                self.assertEqual(r["status"], "fail" if severity == "error" else "pass")
        for host in ("localhost", "127.0.0.1", "[::1]"):
            r = self.inspect({"mcpServers": {"x": {"url": f"http://{host}", "type": "http"}}})
            self.assertNotIn("url.cleartext", {f["code"] for f in r["findings"]})

    def test_reports_never_return_input_text_or_exception(self):
        canary = "DO_NOT_ECHO_123"
        cfg = {"mcpServers": {canary: {"command": canary, "args": [canary], "env": {canary: canary}},
                               "u": {"url": "https://" + canary + "@host.test/" + canary, "headers": {canary: canary}}}}
        for data in (cfg, "{" + canary + "!", {"mcpServers": {canary: canary}}):
            result = self.inspect(data, name=canary+".json")
            self.assertNotIn(canary, json.dumps(result))
        self.assertNotIn(canary, json.dumps(doctor(str(self.base/canary), profile=canary)))

    def test_ignores_runtime_and_does_not_access_referenced_files(self):
        config = {"mcpServers": {"never-run": {"command": "./not-installed", "args": ["not-here"],
                                               "envFile": "unreadable"},
                                  "never-contact": {"url": "https://irrelevant.invalid"}}}
        with (patch("subprocess.Popen", side_effect=AssertionError("ran command")),
              patch("socket.socket", side_effect=AssertionError("opened socket")),
              patch("socket.getaddrinfo", side_effect=AssertionError("DNS")),
              patch("os.system", side_effect=AssertionError("ran shell"))):
            r = self.inspect(config)
        self.assertEqual(r["status"], "pass")
        self.assertFinding(r, "runtime.untested")

    def test_duplicate_keys_and_bad_boundaries(self):
        cases = [
            ('{"mcpServers":{"a":{"command":"a","command":"b"}}}', "config.syntax"),
            ('{"mcpServers":{"a":{"command":"a","unexpected":NaN}}}', "config.syntax"),
            (b"\xff\xfe", "config.syntax"), (b"[" * 5000 + b"]" * 5000, "config.syntax"),
            (b" " * (MAX_BYTES + 1), "config.size"), ("[]", "config.object"),
            ({}, "config.wrapper"), ({"servers": {}, "mcpServers": {}}, "config.wrapper"),
            ({"servers": []}, "servers.map"), ({"servers": {}}, "servers.map"),
            ({"servers": {str(i): {} for i in range(257)}}, "servers.map"),
            ({"mcpServers": {"a": None}}, "entry.object"),
        ]
        for data, code in cases:
            with self.subTest(code=code):
                r = self.inspect(data)
                self.assertEqual(r["status"], "fail")
                self.assertFinding(r, code)
        self.assertFinding(doctor(str(self.base / "nope")), "config.read")
        self.assertFinding(doctor(str(self.base)), "config.read")
        self.assertFinding(doctor("unused", profile="bad"), "profile.unknown")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFO")
    def test_pipe_is_not_opened_for_blocking_io(self):
        pipe = self.base / "fifo.json"
        os.mkfifo(pipe)
        self.assertFinding(doctor(str(pipe)), "config.read")

    def test_profile_and_findings_are_deterministic(self):
        self.assertEqual(len(PROFILES), len(set(PROFILES)))
        cfg = {"mcpServers": {"a": {"command": "./app", "type": "stdio"}}}
        self.assertEqual(self.inspect(cfg), self.inspect(cfg))

if __name__ == "__main__":
    unittest.main()
