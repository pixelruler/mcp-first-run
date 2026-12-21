"""A tiny, intentionally limited stdio fixture. No files, network, or tool execution."""
import argparse
import json
import sys
import time

LEGACY = "2025-11-25"
CURRENT = "2026-07-28"
NS = "io.modelcontextprotocol/"
INFO = {"name": "bookshelf-fixture", "version": "1.0.0"}
MODES = (
    "stable", "additive", "breaking", "bad-version", "exit", "timeout",
    "bad-json", "stderr", "bad-schema", "cursor-loop",
)


def books(mode):
    schema = {"type": "object", "properties": {"title": {"type": "string"}},
              "required": ["title"], "additionalProperties": False}
    if mode in ("additive", "breaking"):
        schema["properties"]["edition"] = {"type": "integer"}
    if mode == "breaking":
        schema["required"].append("edition")
    if mode == "bad-schema":
        schema = "not a schema"
    return {"name": "find_book", "description": "Look up a title in the example catalog.",
            "inputSchema": schema}


def reply(request_id, *, result=None, code=None):
    obj = {"jsonrpc": "2.0", "id": request_id}
    if code is None:
        obj["result"] = result
    else:
        obj["error"] = {"code": code, "message": "Fixture rejected the example request"}
    print(json.dumps(obj, separators=(",", ":")), flush=True)


def serve(mode, era):
    if mode == "exit":
        return 4
    if mode == "timeout":
        time.sleep(15)
        return 0
    if mode == "bad-json":
        print("ordinary log on the wrong stream", flush=True)
        return 3
    if mode == "stderr":
        print("BOOKSHELF_DIAGNOSTIC_CANARY (dummy text, not an actual secret)",
              file=sys.stderr, flush=True)
    ready = False
    identity = {NS + "serverInfo": INFO}
    for line in sys.stdin:
        req = json.loads(line)
        method, params = req.get("method"), req.get("params", {})
        rid = req.get("id")
        if rid is None:
            if era == "legacy" and method == "notifications/initialized":
                ready = True
            continue
        if era == "current":
            meta = params.get("_meta", {})
            if (meta.get(NS + "protocolVersion") != CURRENT
                    or not meta.get(NS + "clientInfo", {}).get("name")
                    or not isinstance(meta.get(NS + "clientCapabilities"), dict)):
                reply(rid, code=-32602)
                continue
        if method == "initialize" and era == "legacy":
            reply(rid, result={"protocolVersion": "1900-01-01" if mode == "bad-version" else LEGACY,
                               "serverInfo": INFO, "capabilities": {"tools": {}}})
        elif method == "server/discover" and era == "current":
            reply(rid, result={"resultType": "complete",
                               "supportedVersions": ["1900-01-01" if mode == "bad-version" else CURRENT],
                               "capabilities": {"tools": {}}, "_meta": identity})
        elif method == "tools/list" and (era == "current" or ready):
            result = {"resultType": "complete", "_meta": identity} if era == "current" else {}
            cursor = params.get("cursor")
            if cursor is None:
                result.update(tools=[books(mode)], nextCursor="shelf-02")
            elif cursor == "shelf-02":
                result["tools"] = [{"name": "list_shelves",
                                    "inputSchema": {"type": "object", "additionalProperties": False}}]
                if mode == "cursor-loop":
                    result["nextCursor"] = cursor
            else:
                reply(rid, code=-32602)
                continue
            reply(rid, result=result)
        else:
            # Neither this fixture nor the probe should run a tool.
            reply(rid, code=-32601)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=MODES, nargs="?", default="stable")
    parser.add_argument("--era", choices=("legacy", "current"), default="legacy")
    args = parser.parse_args()
    raise SystemExit(serve(args.scenario, args.era))
