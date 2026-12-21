"""End-to-end tests with only tiny local Python subprocesses."""
import asyncio
import json
import os
import sys
import time
import unittest
from unittest.mock import patch

from mcp_first_run.probe import probe


# No external servers, credentials, installs or network requests.
SERVER = r'''
import json, os, sys, time
scenario = sys.argv[1]
def send(obj):
    print(json.dumps({"jsonrpc":"2.0", **obj}), flush=True)
legacy = None
notified = False
for line in sys.stdin:
    req = json.loads(line)
    method, params = req.get("method"), req.get("params",{})
    if "id" not in req:
        assert method == "notifications/initialized" and legacy
        notified = True
        continue
    rid = req["id"]
    if scenario == "early": break
    if scenario == "timeout": time.sleep(10)
    if scenario == "flood":
        print("x"*1100000, flush=True)
        break
    if scenario == "noise":
        print("MY_PRIVATE_ERROR", flush=True)
        break
    if scenario == "wrong-id":
        send({"id":True, "result":{}})
        break
    if scenario == "error":
        print("MY_PRIVATE_ERROR", file=sys.stderr)
        send({"id":rid, "error":{"code":-32603,"message":"MY_PRIVATE_ERROR"}})
        break
    caps = {"tools":{}, "prompts":{}, "resources":{}} if scenario != "empty" else {}
    ident = {"name":"fixture","version":"0.1"}
    if scenario in ("url-userinfo", "url-query", "url-fragment"):
        ident["name"] = "https:" + "/" + "/" + {"url-userinfo":"user:MY_PRIVATE@example.test",
            "url-query":"example.test/?token=MY_PRIVATE","url-fragment":"example.test/#MY_PRIVATE"}[scenario]
    if method == "initialize":
        legacy = True
        assert "_meta" not in params
        version = {"old":"2024-11-05", "unsupported":"1999-01-01"}.get(scenario,params["protocolVersion"])
        result = {"protocolVersion":version,"serverInfo":ident,"capabilities":caps}
        send({"method":"notifications/message","params":{}})
    elif method == "server/discover":
        legacy = False
        if scenario == "reject-current":
            send({"id":rid,"error":{"code":-32022,"message":"MY_PRIVATE_ERROR"}})
            break
        result = {"supportedVersions":["2026-07-28"], "capabilities":caps, "resultType":"complete"}
        if scenario != "no-id":
            result["_meta"] = {"io.modelcontextprotocol/serverInfo":ident}
    else:
        assert legacy is False or notified
        if method == "tools/list":
            page2 = "cursor" in params
            name = "a" if page2 and scenario != "dup" else "b"
            schema = {"type":"object", "properties":{"description":{"type":"string",
                      "description":"MY_PRIVATE_FIELD","default":"MY_PRIVATE_DEFAULT"}},
                      "required":["description"]}
            if scenario == "secret":
                schema["enum"] = [os.environ["MCP_FIXTURE_PASS"]]
            if scenario == "literal":
                schema["properties"]["config"] = {"enum":[{"title":"blue", "description":"first"}]}
            if scenario == "bad-schema":
                schema["required"] = "not-array"
            result = {"tools":[{"name":name,"inputSchema":schema, "description":"MY_PRIVATE_DESCRIPTION"}]}
            if not page2 or scenario == "cycle":
                result["nextCursor"] = "page"
            if scenario == "incomplete":
                result["resultType"] = "input_required"
        elif method == "resources/list":
            result = {"resources":[{"name":"one","uri":"secret-resource-identifier"}]}
        elif method == "prompts/list":
            result = {"prompts":[{"name":"sample"}]}
        else:
            raise AssertionError("Only metadata listing is permitted")
    if not legacy:
        meta = params["_meta"]
        assert meta["io.modelcontextprotocol/protocolVersion"] == "2026-07-28"
        assert meta["io.modelcontextprotocol/clientCapabilities"] == {}
        assert meta["io.modelcontextprotocol/clientInfo"]["name"]
        result.setdefault("resultType","complete")
    send({"id":rid,"result":result})
'''


def run_server(scenario, *, mode="legacy", **opts):
    return probe([sys.executable, "-I", "-c", SERVER, scenario], mode=mode, **opts)


class ProbeTests(unittest.TestCase):
    def test_discovery_both_modes(self):
        for mode, version in [("legacy","2025-11-25"),("current","2026-07-28")]:
            with self.subTest(mode=mode):
                r = run_server("ok", mode=mode)
                self.assertEqual(r["status"], "pass", r)
                self.assertEqual(r["protocol_version"], version)
                self.assertEqual(r["server"], {"name":"fixture","version":"0.1"})
                self.assertEqual(r["counts"], {"tools":2, "resources":1, "prompts":1})
                self.assertEqual([x["name"] for x in r["tools"]], ["a","b"])
                self.assertIn("description",r["tools"][0]["inputSchema"]["properties"])
                for excluded in ("MY_PRIVATE", "secret-resource-identifier"):
                    self.assertNotIn(excluded,json.dumps(r))

    def test_older_negotiation(self):
        self.assertEqual(run_server("old")["protocol_version"],"2024-11-05")

    def test_current_identity_is_optional(self):
        r = run_server("no-id", mode="current")
        self.assertEqual((r["status"],r["server"]), ("pass",{}))

    def test_servers_without_tools(self):
        r = run_server("empty")
        self.assertEqual((r["status"],r["tools"],r["counts"]),("pass",[],{}))

    def test_known_failures_are_specific_and_private(self):
        cases = {"early":"early_eof","noise":"invalid_frame","error":"rpc_error",
                 "wrong-id":"mismatched_id","flood":"output_limit","unsupported":"unsupported_version",
                 "dup":"duplicate_tool","cycle":"invalid_cursor","bad-schema":"invalid_schema"}
        for scenario, code in cases.items():
            with self.subTest(scenario=scenario):
                r = run_server(scenario)
                self.assertEqual(r["status"],"fail")
                self.assertEqual(r["findings"][-1]["code"],code, r)
                self.assertNotIn("MY_PRIVATE",json.dumps(r))

    def test_sensitive_uri_in_name_is_not_reported(self):
        for case in ("url-userinfo", "url-query", "url-fragment"):
            r = run_server(case)
            self.assertEqual(r["findings"][-1]["code"], "sensitive_metadata")
            self.assertNotIn("MY_PRIVATE", json.dumps(r))

    def test_keys_inside_literal_objects_are_not_schema_annotations(self):
        r = run_server("literal")
        self.assertEqual(r["status"], "pass")
        self.assertEqual(r["tools"][0]["inputSchema"]["properties"]["config"]["enum"],
                         [{"title":"blue", "description":"first"}])

    def test_current_version_error_and_input_required(self):
        for scenario, code in [("reject-current","unsupported_version"),("incomplete","incomplete_result")]:
            self.assertEqual(run_server(scenario,mode="current")["findings"][-1]["code"],code)

    def test_environment_is_opt_in_and_sensitive_values_are_not_reported(self):
        with patch.dict(os.environ, {"MCP_FIXTURE_PASS":"private_value_for_test_only"}):
            r = run_server("secret",env_allowlist=("MCP_FIXTURE_PASS",))
            self.assertEqual(r["findings"][-1]["code"], "sensitive_metadata")
            self.assertNotIn("private_value_for_test_only", json.dumps(r))
            r = run_server("secret")
            self.assertEqual(r["findings"][-1]["code"], "early_eof")
            self.assertNotIn("private_value_for_test_only", json.dumps(r))

    def test_timeout_and_shutdown_are_bounded(self):
        start = time.monotonic()
        r = run_server("timeout",timeout=.25)
        self.assertEqual(r["findings"][-1]["code"], "timeout")
        self.assertLess(time.monotonic()-start,4)

    def test_invalid_launch(self):
        for cmd in ([], "tool", ["npx","demo"], ["sh","-c","echo"], ["https://invalid.test"]):
            self.assertEqual(probe(cmd)["findings"][-1]["code"],"unsafe_command")
        self.assertEqual(probe(["missing-local-mcp-first-run-executable"])["findings"][-1]["code"],"launch_error")
        self.assertEqual(probe(["irrelevant"],mode="invalid")["findings"][-1]["code"],"invalid_mode")
        for timeout in (0, float("nan"), 200):
            self.assertEqual(probe(["irrelevant"],timeout=timeout)["findings"][-1]["code"],"invalid_timeout")
        self.assertEqual(probe(["irrelevant"],env_allowlist=("X=x",))["findings"][-1]["code"],"invalid_environment")

    def test_inside_running_asyncio_loop(self):
        async def callback():
            return run_server("empty")
        self.assertEqual(asyncio.run(callback())["status"],"pass")


@unittest.skipUnless(os.environ.get("MCP_FIRST_RUN_TEST_SDK") == "1",
                     "opt in with MCP_FIRST_RUN_TEST_SDK=1 and an installed official mcp package")
class OfficialSDKTests(unittest.TestCase):
    def test_installed_fastmcp_discovery(self):
        # Never install packages on test runs. Use the installed official 1.x SDK.
        server = """from mcp.server.fastmcp import FastMCP
m = FastMCP('sdk-interop-fixture')
@m.tool()
def greet(name: str) -> str:
    raise AssertionError('Tool must not be called during discovery')
m.run(transport='stdio')
"""
        r = probe([sys.executable, "-I", "-B", "-c", server], mode="legacy", timeout=20)
        self.assertEqual(r["status"], "pass", r)
        self.assertEqual(r["server"]["name"], "sdk-interop-fixture")
        self.assertEqual([t["name"] for t in r["tools"]], ["greet"])
        schema = r["tools"][0]["inputSchema"]
        self.assertEqual(schema["required"], ["name"])
        self.assertEqual(schema["properties"]["name"]["type"], "string")
