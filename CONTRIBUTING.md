# Contributing a check that deserves to run on every release

Start with a real question a maintainer needs answered. A small reproducible host mismatch is more useful than a large list of guessed rules.

1. State the expected behavior in one sentence and link the upstream spec revision or client documentation. Which host/file format, OS and version does it apply to?
2. Add a minimal synthetic fixture that reproduces the mismatch, and a neighboring fixture that should pass. No production configs, customer names, credentials, network calls, or third-party executables.
3. Identify the evidence: a static inference, a directly observed protocol result, or a comparison between observations. Do not label one as another. If a result is unknowable in that mode, return an inconclusive finding rather than guessing.
4. Give the finding a stable identifier, a useful location and one concrete next action. An incompatible change needs a specific old caller that would now fail. A profile addition needs an ambiguous case as well as a happy path.
5. Run the suite from the checkout, and run both demos on the packaged CLI. Report the actual OS/interpreter you tested; a proposed CI matrix isn't executed coverage.

From the repository root, run the standard-library test suite after installing your checkout:

```sh
python -m pip install .
python -m unittest discover -s tests -v
mcp-first-run demo
mcp-first-run demo --breaking   # intentionally returns 1
```

## Small first contributions

* Turn a confusing but non-sensitive installation snippet into a pair of regression fixtures.
* Add a relevant upstream documentation link to a diagnostic explanation.
* Test a repository-owned example with a specific published client version and supply a reproducible setup. Client claims require that evidence.

## Pull requests

Describe the failure before, the output after, and unsupported cases. Keep interface/report changes backwards-compatible where practical; explain any migration. Don't add telemetry or runtime dependencies without discussing the maintenance cost. Never commit generated credentials, real customer logs, or an applicant's personal data. Report security-sensitive findings privately; see [SECURITY.md](SECURITY.md).
