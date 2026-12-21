"""CLI outcome, report privacy, input boundaries, and shipped demo smoke tests."""

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mcp_first_run import __version__
from mcp_first_run import cli


class CommandLineTests(unittest.TestCase):
    def run_cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            try:
                code = cli.main(list(args))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_version_and_subcommand_usage(self):
        self.assertIn(__version__, self.run_cli("--version")[1])
        self.assertEqual(2, self.run_cli()[0])
        self.assertEqual(0, self.run_cli("probe", "--help")[0])

    def test_parser_never_echoes_unknown_option_value(self):
        code, _, err = self.run_cli("--format", "stray-private-value", "demo")
        self.assertEqual(2, code)
        self.assertNotIn("stray-private-value", err)

    def test_doctor_both_format_positions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.json"
            path.write_text('{"mcpServers":{"anything":{"command":"private-path","env":{"TOKEN":"hidden"}}}}',
                            encoding="utf-8")
            for flags in (("--format","json","doctor",str(path)), ("doctor",str(path),"--format","json")):
                code, out, _ = self.run_cli(*flags)
                self.assertEqual(0, code)
                self.assertEqual("static", json.loads(out)["evidence"])
                self.assertNotIn("private-path", out)
                self.assertNotIn("hidden", out)

    def test_invalid_config_is_a_finding(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "example.json"
            path.write_text("this file is not JSON", encoding="utf-8")
            code, out, _ = self.run_cli("doctor", str(path))
            self.assertEqual(1, code)
            self.assertIn("config.syntax", out)
        self.assertEqual(2, self.run_cli("doctor", str(path))[0])

    def test_probe_refuses_missing_trust_and_ambiguous_argv(self):
        with patch.object(cli, "probe", side_effect=AssertionError("unexpected child")):
            for argv in (["--", "exe"], ["--trust-local-command", "exe"], ["--trust-local-command", "--"]):
                code, out, _ = self.run_cli("probe", "--format", "json", *argv)
                self.assertEqual(2, code)
                self.assertEqual("invalid", json.loads(out)["status"])

    def test_bad_timeout_and_env_are_rejected_without_echoing(self):
        for opts in (("--timeout","nan"), ("--timeout","-2"), ("--timeout","inf"),
                     ("--timeout","121"), ("--allow-env","KEY=secret123")):
            code, out, _ = self.run_cli("probe", "--trust-local-command", *opts, "--", "exe")
            self.assertEqual(2, code)
            self.assertNotIn("secret123", out)

    def test_probe_passes_explicit_argv_and_runtime_options(self):
        report = {"command":"probe","schema_version":1,"status":"pass","findings":[],"evidence":"observed"}
        with patch.object(cli, "probe", return_value=report) as probe:
            code, _, _ = self.run_cli("probe","--trust-local-command","--timeout","0.75",
                                      "--allow-env","EXAMPLE","--mode","current",
                                      "--cwd", "/demo","--","program","--format","json","a b")
        self.assertEqual(code, 0)
        probe.assert_called_once_with(["program","--format","json","a b"], cwd="/demo",
                                      timeout=.75, env_allowlist=("EXAMPLE",), mode="current")

    def test_compare_refuses_malformed_and_oversized_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "raw"
            for raw in (b"{",b"[]",b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}',b"\xff"):
                p.write_bytes(raw)
                code, out, _ = self.run_cli("compare",str(p),str(p),"--format","json")
                self.assertEqual(2,code)
                self.assertEqual("invalid",json.loads(out)["status"])
            with p.open("wb") as fh:
                fh.truncate(cli.META_LIMIT + 1)
            self.assertEqual(2,self.run_cli("compare",str(p),str(p))[0])

    @unittest.skipUnless(hasattr(os,"mkfifo"),"POSIX only")
    def test_manifest_fifo_is_not_a_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "input.json"
            os.mkfifo(p)
            self.assertEqual(2,self.run_cli("compare",str(p),str(p))[0])

    def test_insufficient_evidence_has_distinct_code(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "unknown.json"
            p.write_text("{}", encoding="utf-8")
            code, out, _ = self.run_cli("compare",str(p),str(p),"--format","json")
            self.assertEqual(3,code)
            self.assertEqual("unknown", json.loads(out)["status"])

    def test_demo_stable_and_breaking_use_bundled_fixture(self):
        for extra, expected in (([],0),(["--breaking"],1)):
            code, out, _ = self.run_cli("demo","--format","json", *extra)
            self.assertEqual(expected,code,out)
            report=json.loads(out)
            self.assertEqual({"baseline":"pass","candidate":"pass"},report["runs"])
            self.assertEqual(report["comparison"]["status"], report["status"])
            if expected:
                self.assertTrue(any("language" in f["path"] for f in report["findings"]))

    def test_markdown_does_not_interpret_identifiers(self):
        r = {"command":"compare","status":"fail","evidence":"comparison","findings":[
            {"code":"tool.removed","severity":"error","path":"/tools/\n![](<https://example.invalid>)",
             "message":"unavailable\x1b[2J"}]}
        text = cli.render(r, "markdown")
        self.assertNotIn("\x1b",text)
        self.assertTrue(all(line.startswith("    ") for line in text.splitlines()[2:]))
        self.assertNotIn("\n![]",text)


if __name__ == "__main__":
    unittest.main()
