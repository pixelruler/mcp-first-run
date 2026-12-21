"""Local PR-gate example. No untrusted command strings, dependency fetches, or secrets."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("stable", "additive", "breaking"), default="stable")
    args = parser.parse_args()
    cli = [sys.executable, "-m", "mcp_first_run"]
    with tempfile.TemporaryDirectory(prefix="bookshelf-gate-") as tmp:
        observed = subprocess.run(
            [*cli, "--format", "json", "probe", "--mode", "legacy",
             "--trust-local-command", "--", sys.executable, str(HERE / "catalog_server.py"),
             args.scenario], capture_output=True, text=True, encoding="utf-8", timeout=20,
        )
        if observed.returncode:
            print("Could not capture the reviewed local fixture.", file=sys.stderr)
            return observed.returncode
        # JSON is carried in a UTF-8 file, not into a shell or an executable.
        candidate = Path(tmp) / "candidate.json"
        candidate.write_text(json.dumps(json.loads(observed.stdout)), encoding="utf-8")
        result = subprocess.run(
            [*cli, "compare", str(HERE / "catalog.baseline.json"), str(candidate)], timeout=20,
        )
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
