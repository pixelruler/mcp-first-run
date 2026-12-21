"""Installed CLI integration: known local fixtures, no client, accounts, or network."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
SERVER = EXAMPLES / "catalog_server.py"
CLI = [sys.executable, "-m", "mcp_first_run", "--format", "json"]


def cli(*args):
    return subprocess.run([*CLI, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", timeout=20)


class IntegrationTest(unittest.TestCase):
    def probe(self, scenario="stable", era="legacy", timeout=4):
        proc = cli("probe", "--trust-local-command", "--timeout", str(timeout), "--mode", era,
                   "--", sys.executable, SERVER, scenario, "--era", era)
        try:
            result = json.loads(proc.stdout)
        except ValueError:
            self.fail(f"CLI did not return a JSON report ({proc.returncode}): {proc.stderr}")
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["evidence"], "observed")
        self.assertEqual(result["mode"], era)
        self.assertEqual(result["command"], "probe")
        self.assertNotIn("BOOKSHELF_DIAGNOSTIC_CANARY", proc.stdout + proc.stderr)
        return proc, result

    def test_both_eras_collect_two_distinct_pages(self):
        for era, revision in (("legacy", "2025-11-25"), ("current", "2026-07-28")):
            with self.subTest(era=era):
                proc, report = self.probe(era=era)
                self.assertEqual(proc.returncode, 0, report)
                self.assertEqual(report["status"], "pass")
                self.assertEqual(report["protocol_version"], revision)
                self.assertEqual(report["server"]["name"], "bookshelf-fixture")
                self.assertEqual(report["counts"]["tools"], 2)
                self.assertEqual(sorted(t["name"] for t in report["tools"]),
                                 ["find_book", "list_shelves"])
                self.assertNotIn("client_compatibility", report)

    def test_startup_errors_are_useful_and_do_not_claim_a_pass(self):
        for scenario, code in (("bad-version","unsupported_version"), ("exit","early_eof"),
                               ("timeout","timeout"), ("bad-json","invalid_frame"),
                               ("bad-schema","invalid_schema"), ("cursor-loop","invalid_cursor")):
            with self.subTest(scenario=scenario):
                proc, report = self.probe(scenario, timeout=1 if scenario == "timeout" else 4)
                self.assertNotEqual(proc.returncode, 0)
                self.assertEqual(report["status"], "fail")
                self.assertIn(code, [f["code"] for f in report["findings"]], report)

    def test_current_revision_mismatch(self):
        proc, report = self.probe("bad-version", "current")
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(report["findings"][0]["code"], "unsupported_version")

    def test_stderr_is_not_leaked_or_confused_with_rpc(self):
        proc, report = self.probe("stderr")
        self.assertEqual(proc.returncode, 0, report)

    def test_doctor_is_static_and_does_not_run_the_declared_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "dummy-marker"
            config = Path(tmp) / "claude_desktop_config.json"
            config.write_text(json.dumps({"mcpServers":{"local":{"command":sys.executable,
                "args":["-c", "import pathlib,sys;pathlib.Path(sys.argv[1]).touch()", str(marker)]}}}),
                encoding="utf-8")
            proc = cli("doctor", config)
            self.assertFalse(marker.exists())
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["evidence"], "static")

    def test_probe_without_trust_does_not_execute_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "not-created"
            proc = cli("probe", "--", sys.executable, "-c",
                       "import pathlib,sys;pathlib.Path(sys.argv[1]).touch()", marker)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse(marker.exists())

    def test_committed_snapshot_is_an_effective_release_gate(self):
        for scenario, expected in (("stable",True), ("additive",True), ("breaking",False)):
            with self.subTest(scenario=scenario):
                proc = subprocess.run([sys.executable, str(EXAMPLES / "contract_gate.py"),
                                       "--scenario", scenario], capture_output=True, text=True,
                                      encoding="utf-8", timeout=25)
                self.assertEqual(proc.returncode == 0, expected, proc.stdout + proc.stderr)
                if not expected:
                    self.assertIn("schema.required.added", proc.stdout)

    def test_static_action_uses_only_workspace_reports(self):
        action = ROOT / ".github" / "actions" / "contract-diff" / "run.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "workspace"
            folder.mkdir()
            name = "report with spaces;not-a-shell-command.json"
            data = json.loads((EXAMPLES / "catalog.baseline.json").read_text(encoding="utf-8"))
            original = json.dumps(data)
            (folder / "baseline.json").write_text(original, encoding="utf-8")
            (folder / name).write_text(original, encoding="utf-8")
            (root / "outside.json").write_text(original, encoding="utf-8")

            def execute(candidate):
                return subprocess.run([sys.executable, "-I", "-B", str(action)],
                                      env={**os.environ, "GITHUB_WORKSPACE": str(folder),
                                           "MCP_BASELINE": "baseline.json", "MCP_CANDIDATE": candidate},
                                      capture_output=True, text=True, encoding="utf-8", timeout=10)

            self.assertEqual(execute(name).returncode, 0)
            self.assertEqual(execute("../outside.json").returncode, 2)
            self.assertEqual(execute(str(root/"outside.json")).returncode, 2)
            data["tools"][0]["inputSchema"]["required"].append("edition")
            (folder / name).write_text(json.dumps(data), encoding="utf-8")
            result = execute(name)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "fail")


if __name__ == "__main__":
    unittest.main()
