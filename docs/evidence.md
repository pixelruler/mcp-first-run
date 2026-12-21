# Reading a First Run receipt

A receipt is a scoped record, not a compatibility badge. Keep the tool version,
runtime family, platform and the project's exact revision with evidence used to
make a release decision.

| Source | What it can establish | What it cannot establish |
|---|---|---|
| Config doctor | Which structure the supplied local file contains, and a rule against a named profile | Whether a particular app will accept it or whether the executable will install everywhere |
| Stdio probe | What an explicitly trusted process returned for the checked discovery sequence | That any MCP tool actually works when called, that a different transport works, or that it is safe to execute |
| Contract comparison | Stable findings on captured fields across two successful probes | Whether behavior, external dependencies, or a particular client remained compatible |

Review uncertain schema or protocol changes rather than treating an incomplete
receipt as a pass. Keep baseline receipts in the repository only after reviewing
their data for identifiers or other private application details.
