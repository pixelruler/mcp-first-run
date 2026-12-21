# MCP First Run

![MCP First Run: inspect config, observe runtime, compare contracts](docs/img/first-run.svg)

**Catch a broken MCP installation snippet or tool contract before your users do.** Check the client config you intend to ship, observe which tools a trusted local server advertises, and compare that interface with the last good release. No model, account, hosted dashboard or runtime dependency required.

Both servers in this example start and list their tools successfully. The *release check* fails: the new version requires a language where the old version accepted a request without one.

```text
MCP First Run | demo | FAIL
Evidence: comparison
Fixture runs: baseline=pass, candidate=pass
[error] schema.required.added /tools/find_manual/inputSchema/properties/language: Previously non-required input is now required.
```

That is output from the bundled demo, not a mock-up. The tool exits **1** for this change. It does not call the server's tools.

## Try it in a minute

Open a source checkout you can access, or extract the supplied source archive.
These commands run at its root (the folder containing `pyproject.toml`).
You need **Python 3.11+**. No package-index release is required.

**macOS or Linux:** run the included demo directly, with no installation or network:

```sh
PYTHONPATH=src python3 -m mcp_first_run demo
```

**Windows PowerShell:**

```powershell
$env:PYTHONPATH = "src"
py -3 -m mcp_first_run demo
```

A passing run prints `demo | PASS` and exits **0**. Next, run that same
command with `--breaking` after `demo`. It deliberately exits **1** and names
the newly required `language` input. Both fixture servers still start and list
tools successfully. Run again without `--breaking` to get a green result.

To install the short command, activate a virtual environment and run
`python -m pip install .` **from this checkout**. Pip may fetch the build
backend; the installed tool has no runtime dependencies. Then run
`mcp-first-run demo` (or `python -m mcp_first_run demo` if the console command
is not on PATH).

## Use it on a release

**1 · Check the setup guide.** Give the doctor the configuration file you plan to ship. Pick the host when a JSON shape is shared. It reads the file but doesn't launch its commands.

```sh
mcp-first-run doctor .mcp.json --profile claude-code
mcp-first-run doctor .vscode/mcp.json --profile vscode
```

These paths are examples for your project. Supported profile names: `claude-desktop`, `claude-code`, `cursor`, `vscode`, `codex`, and `auto`. The Codex profile reads TOML. A static pass is not evidence that any actual editor loaded the server.

**2 · Capture the candidate.** Run the included example below. For your own server, replace everything after `--` with a reviewed, already-installed local executable and its arguments. The server runs with your OS user's permissions. Do **not** supply a command from an unreviewed PR.

```sh
mcp-first-run probe --mode legacy --format json --trust-local-command -- python examples/catalog_server.py breaking > candidate.json
```

**3 · Compare it with a known good baseline.** The checkout includes one reviewed result for the example; the command below intentionally fails. In your own repo, capture a baseline from the last accepted release. Do not regenerate both files from the candidate, or you will compare a release with itself.

```sh
mcp-first-run compare examples/catalog.baseline.json candidate.json
```

An intentional contract break can still ship. Document the migration, review its impact, and update the baseline in the same change. An inconclusive check should be investigated, not silently accepted.

## What each result means

| Command | Evidence | Does **not** establish |
| --- | --- | --- |
| `doctor` | The structure of a supplied local config matches the checked rules for a host profile. | The host installed, authenticated or launched anything. |
| `probe` | One local stdio process responded to the selected MCP discovery sequence and, if offered, tool listing. | A tool works when called, remote transport works, or the process is safe. |
| `compare` | Two successful probe results differ on checked portions of the advertised contract. Common examples: tool removal, a new required input, a narrowed type or enum. | Arbitrary JSON Schema equivalence, output semantics, behavioral compatibility or a guarantee for every client. |

Select a wire family deliberately: `--mode legacy` (default) uses the initialize-based protocol; `--mode current` selects discovery for the [2026-07-28 revision](https://modelcontextprotocol.io/specification/2026-07-28). In this release, “current” is **not** “whatever a future server implements.” A fixture can pass today for one revision and say nothing about a different revision, OS or IDE. See the [two-mode example](examples/README.md).

**Output:** `--format text` for a terminal; `--format json` for stored results; `--format markdown` for a PR or job summary. When using `probe`, put the format and trust options **before** `--`. Inspect JSON before sharing: observed tool and property names may be private.

| Exit | How a release job should treat it |
| --- | --- |
| 0 | The selected check passed within its stated scope. |
| 1 | The check failed. Read the finding; fix or review the change. |
| 2 | Usage or input error. Fix the invocation or input, then rerun. |
| 3 | Inconclusive. This is not a green build. |

## Inspect the evidence

* [Run the bookshelf release fixture](examples/README.md) and [learn to read a receipt](docs/evidence.md).
* [Where First Run fits](docs/MARKET.md): Inspector, official conformance and dedicated schema-diff tools solve related but different jobs.
* [Contributing](CONTRIBUTING.md) · [Security and privacy](SECURITY.md) · [Release and field-validation plan](docs/LAUNCH.md) · [MIT license](LICENSE)

Independent project; not an official MCP, Anthropic, OpenAI or editor certification.
