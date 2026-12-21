"""Console entry point. Only 'probe' and the self-contained 'demo' run processes."""

import argparse
import json
import math
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path

from . import __version__
from .compare import compare
from .doctor import PROFILES, doctor
from .probe import probe

META_LIMIT = 8 * 1024 * 1024
EXIT = {"pass": 0, "fail": 1, "invalid": 2, "unknown": 3}
FORMATS = ("text", "json", "markdown")


class InvalidInput(Exception):
    """Only pass fixed messages here; these errors are safe to show in CI."""


def _format_arg(parser, default):
    parser.add_argument("--format", choices=FORMATS, default=default,
                        help="report format (default: text); redirect stdout to save")


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse may interpolate secrets from invalid argv. Do not echo argv.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help (or COMMAND --help) for accepted options.\n")


def _parser():
    p = Parser(prog="mcp-first-run", allow_abbrev=False,
               description="Inspect a local MCP config, observe a trusted server, or compare two observed tool contracts.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    _format_arg(p, "text")
    subs = p.add_subparsers(dest="command", required=True)
    def sub(name, help_text, **kwargs):
        s = subs.add_parser(name, help=help_text, description=help_text, allow_abbrev=False, **kwargs)
        _format_arg(s, argparse.SUPPRESS)
        return s
    d = sub("doctor", "Check a local client configuration without executing it.")
    d.add_argument("path", metavar="PATH")
    d.add_argument("--profile", choices=PROFILES, default="auto")
    q = sub("probe", "Observe metadata from one trusted local stdio executable. Never calls tools.",
            epilog="Example: mcp-first-run probe --trust-local-command -- python my_server.py")
    q.add_argument("--trust-local-command", action="store_true",
                   help="I trust the executable and its dependencies to run as my OS user. This is not a sandbox.")
    q.add_argument("--mode", choices=("legacy", "current"), default="legacy", help="select protocol lifecycle explicitly")
    q.add_argument("--cwd", metavar="DIR", help="working directory for the server")
    q.add_argument("--timeout", type=float, metavar="SECONDS", default=8.0, help="total deadline; >0 to 120 (default 8)")
    q.add_argument("--allow-env", metavar="NAME", action="append", default=[],
                   help="pass an additional environment variable by name (repeatable)")
    q.add_argument("argv", nargs=argparse.REMAINDER, metavar="-- EXE [ARG ...]")
    c = sub("compare", "Compare JSON reports from two successful probes: baseline first, current second.")
    c.add_argument("baseline", metavar="BASELINE")
    c.add_argument("current", metavar="CURRENT")
    demo = sub("demo", "Run two bundled trusted fixture processes and compare their actual tool contracts.")
    demo.add_argument("--breaking", action="store_true", help="make the candidate require a previously optional input")
    return p


def _unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate key")
        result[k] = v
    return result


def _reject_constant(_):
    raise ValueError("non-standard JSON number")


def _float(number):
    value = float(number)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def _manifest(path):
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
        try:
            meta = os.fstat(fd)
            if not stat.S_ISREG(meta.st_mode) or meta.st_size > META_LIMIT:
                raise InvalidInput("Choose a regular UTF-8 JSON manifest file no larger than 8 MiB.")
            with os.fdopen(fd, "rb", closefd=False) as stream:
                data = stream.read(META_LIMIT + 1)
        finally:
            os.close(fd)
        if len(data) > META_LIMIT:
            raise InvalidInput("Manifest is larger than 8 MiB.")
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                         parse_constant=_reject_constant, parse_float=_float)
        if not isinstance(obj, dict):
            raise ValueError()
        return obj
    except (ValueError, RecursionError, OSError, OverflowError):
        raise InvalidInput("Cannot read manifest: expected a regular, valid UTF-8 JSON object with unique keys.") from None


def _demo(breaking):
    server = str(Path(__file__).resolve().with_name("_demo_server.py"))
    args = [sys.executable, "-I", server]
    baseline = probe(args + ["stable"])
    candidate = probe(args + ["breaking" if breaking else "stable"])
    result = {
        "schema_version": 1, "command": "demo", "evidence": "comparison",
        "scenario": "new-required-input" if breaking else "identical-contracts",
        "runs": {"baseline": baseline["status"], "candidate": candidate["status"]},
    }
    if baseline["status"] != "pass" or candidate["status"] != "pass":
        result.update(status="fail", findings=baseline["findings"] + candidate["findings"])
    else:
        comparison = compare(baseline, candidate)
        result.update(comparison=comparison, status=comparison["status"], findings=comparison["findings"])
    return result


def _run(ns):
    if ns.command == "doctor":
        return doctor(ns.path, profile=ns.profile)
    if ns.command == "probe":
        if not ns.trust_local_command:
            raise InvalidInput("Running a local program requires --trust-local-command. Use doctor for static checks.")
        if len(ns.argv) < 2 or ns.argv[0] != "--" or not ns.argv[1]:
            raise InvalidInput("Pass the executable after a separate -- delimiter.")
        if not 0 < ns.timeout <= 120:
            raise InvalidInput("Timeout must be a finite number greater than 0 and no more than 120 seconds.")
        if len(ns.allow_env) > 32 or any(not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,127}", key)
                                        for key in ns.allow_env):
            raise InvalidInput("Use at most 32 valid environment variable names, not assignments or values.")
        return probe(ns.argv[1:], cwd=ns.cwd, timeout=ns.timeout,
                     env_allowlist=tuple(ns.allow_env), mode=ns.mode)
    if ns.command == "compare":
        return compare(_manifest(ns.baseline), _manifest(ns.current))
    return _demo(ns.breaking)


def _one(value, limit=350):
    # Render report summaries without terminal escapes, bidi controls or new lines.
    text = "".join(" " if unicodedata.category(c).startswith("C") else c for c in str(value))
    return text if len(text) <= limit else text[:limit - 1] + "…"


def render(report, fmt):
    if fmt == "json":
        # JSON necessarily retains server-returned contract metadata for baseline comparison.
        return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)
    status, command, evidence = (_one(report[x]) for x in ("status", "command", "evidence"))
    lines = [f"MCP First Run | {command} | {status.upper()}", f"Evidence: {evidence}"]
    if report.get("inputs", {}).get("resolved_profile"):
        lines.append("Profile: " + _one(report["inputs"]["resolved_profile"]))
    if report.get("protocol_version"):
        lines.append("Negotiated protocol: " + _one(report["protocol_version"]))
    if "tools" in report and status == "pass":
        names = [_one(t.get("name", "?"), 80) for t in report["tools"][:12]]
        lines.append(f"Advertised tools: {len(report['tools'])}" +
                     (" (" + ", ".join(names) + (", …" if len(report["tools"]) > 12 else "") + ")" if names else ""))
    if "runs" in report:
        lines.append(f"Fixture runs: baseline={report['runs']['baseline']}, candidate={report['runs']['candidate']}")
    findings = report.get("findings", [])
    if not findings:
        lines.append("No findings.")
    for f in findings[:100]:
        path = " " + _one(f["path"], 160) if f.get("path") else ""
        lines.append(f"[{_one(f['severity'])}] {_one(f['code'])}{path}: {_one(f['message'])}")
    if len(findings) > 100:
        lines.append(f"… {len(findings) - 100} additional findings; use --format json for the complete report.")
    if fmt == "markdown":
        # Indented plain text prevents server-supplied identifiers becoming links or markup.
        return "### MCP First Run\n\n" + "\n".join("    " + line for line in lines)
    return "\n".join(lines)


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        report = _run(args)
        code = EXIT[report["status"]]
        if any(f["code"] in ("config.read", "profile.unknown") for f in report["findings"]):
            code = 2
    except InvalidInput as exc:
        report = {"schema_version": 1, "command": args.command, "status": "invalid",
                  "evidence": "untested", "findings": [
                      {"code": "input.invalid", "severity": "error", "message": str(exc), "evidence": "untested"}]}
        code = 2
    try:
        print(render(report, args.format))
    except BrokenPipeError:
        # Avoid a second write when the interpreter flushes a closed stdout.
        try:
            sys.stdout.close()
        except BrokenPipeError:
            pass
        return code
    return code
