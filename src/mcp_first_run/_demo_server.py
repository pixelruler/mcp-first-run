"""Bundled deterministic stdio fixture. No network, tool calls or user files."""

import json
import sys


def main():
    breaking = sys.argv[1:] == ["breaking"]
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        method = request.get("method")
        envelope = {"jsonrpc": "2.0", "id": request["id"]}
        if method == "initialize":
            result = {
                "protocolVersion": request["params"]["protocolVersion"],
                "serverInfo": {"name": "first-run-demo", "version": "2.0" if breaking else "1.0"},
                "capabilities": {"tools": {}},
            }
        elif method == "tools/list":
            result = {"tools": [{
                "name": "find_manual",
                "description": "Find a manual by topic.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "topic": {"type": "string"},
                        "language": {"type": "string"},
                    },
                    "required": ["topic", "language"] if breaking else ["topic"],
                },
            }]}
        else:
            envelope["error"] = {"code": -32601, "message": "Method not found"}
            print(json.dumps(envelope), flush=True)
            continue
        envelope["result"] = result
        print(json.dumps(envelope), flush=True)


if __name__ == "__main__":
    main()
