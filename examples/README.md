# Try the lab without connecting a real service

This is a fictional bookshelf over standard input/output. It does not read files, connect to the internet, or implement tool calls. Its catalog has two tools across two pages. Work from the repository root after installing the package; change `python` to your Python executable if needed.

```sh
mcp-first-run probe --mode legacy --trust-local-command -- python examples/catalog_server.py stable
mcp-first-run probe --mode current --trust-local-command -- python examples/catalog_server.py stable --era current
```

The two commands **deliberately select different wire protocols**. A passing result is an observed exchange with this process in this environment, not a claim about an IDE, the behavior of its tools, or other servers. Compare the versioned specifications for [legacy initialization](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) and [current discovery](https://modelcontextprotocol.io/specification/2026-07-28/server/discover).

| Scenario | What should happen |
| --- | --- |
| `stable` | Both pages are listed and the two tool names are visible. |
| `additive` | Adds an optional integer `edition` input; existing arguments still work. |
| `breaking` | Makes `edition` compulsory; the old `{"title":"Dune"}` input no longer fits. |
| `bad-version` | Responds with an unsupported protocol revision. |
| `exit`, `timeout` | Exits immediately, or sleeps without replying. Use `--timeout 1` before `--`. |
| `bad-json` | Prints human-readable text to the JSON-RPC stream. |
| `stderr` | Prints a harmless canary to stderr; no raw log text should appear in the report. |
| `bad-schema`, `cursor-loop` | Returns an invalid schema string, or repeats a pagination cursor. |

## A reproducible release gate

`python examples/contract_gate.py` compares a fresh capture against the checked-in, reviewed legacy snapshot. It should pass. Run `python examples/contract_gate.py --scenario breaking` to see the PR gate fail for the new required input, or use `--scenario additive` for a compatible change. It uses the current Python environment, temporary files and no API credentials, network endpoints, or shell interpolation. The checkout workflow runs it on pull requests. For your own release, commit a **reviewed** baseline from a known-good build and compare your candidate report against that file; do not regenerate both sides from the candidate. Inspect reports before sharing: tool and schema names may be project-specific.

## Reuse just the report comparison in another repository

After your own trusted build produces two v1 reports, use this read-only GitHub action. Select a **full reviewed commit SHA** of the tool, not a branch; replace the owner/repo when installing a fork. Set up Python 3.11+ before this step. No package installation, network service, or MCP server launch is needed by the compare step. Baseline and candidate must be existing files inside the checkout. Compare in an unprivileged job with no secrets.

```yaml
- name: Check the advertised contract
  uses: OWNER/mcp-first-run/.github/actions/contract-diff@REVIEWED_FULL_COMMIT_SHA
  with:
    baseline: contracts/known-good.json
    candidate: contracts/candidate.json
```

## Try one real SDK without involving an external service

Optional integration fixture: [official Python MCP SDK 1.29.0](https://pypi.org/project/mcp/1.29.0/). In a disposable Python 3.11+ virtual environment, from the repository root:

```sh
python -m pip install . "mcp==1.29.0"
mcp-first-run probe --mode legacy --timeout 20 --trust-local-command -- python examples/sdk_bookshelf.py
```

On Linux x86-64 with CPython 3.12.16, the separately installed First Run 0.1.0 wheel negotiated `2025-11-25` with this SDK fixture and listed exactly one tool (`find_book`), zero resources, and zero prompts. Its tool was not executed. This is not a host app test, an SDK-wide certification, or a claim that this SDK release supports the modern lifecycle. The ordinary CI suite does not download this optional SDK.
