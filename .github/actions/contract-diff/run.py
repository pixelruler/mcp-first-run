"""No dependency installation. Resolve two data files, then use the pinned action's code."""
import os
from pathlib import Path
import sys

ACTION_ROOT = Path(__file__).resolve().parents[3]


def report_path(root, value):
    p = Path(value)
    if not value or p.is_absolute():
        raise ValueError
    p = (root / p).resolve(strict=True)
    if not p.is_relative_to(root) or not p.is_file():
        raise ValueError
    return str(p)


def run():
    if sys.version_info < (3, 11):
        print("Set up Python 3.11 or later before running this action.", file=sys.stderr)
        return 2
    try:
        root = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
        paths = [report_path(root, os.environ[k]) for k in ("MCP_BASELINE", "MCP_CANDIDATE")]
    except (KeyError, OSError, ValueError, RuntimeError):
        print("Both report inputs must be files inside the checked-out workspace.", file=sys.stderr)
        return 2
    sys.path.insert(0, str(ACTION_ROOT / "src"))
    from mcp_first_run.cli import main
    return main(["--format", "json", "compare", *paths])


if __name__ == "__main__":
    raise SystemExit(run())
