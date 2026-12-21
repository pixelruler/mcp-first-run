# Why test the first run?

A maintainer changes an argument from optional to required. Their new server still starts and their own integration passes. Yesterday's client still sends the old request. Separately, their installation guide now contains a perfectly valid JSON object for the *wrong host*. Neither mistake needs an LLM to detect. They need different evidence.

## Evidence for the problem

* The [MCP local-server guide](https://modelcontextprotocol.io/docs/develop/connect-local-servers) walks a maintainer through checking config syntax, absolute paths, logs and a manual launch as separate steps. A terminal success does not prove that a particular host launched anything.
* Microsoft's [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) distinguishes the editor's `servers` map from the portable Copilot `mcpServers` map. They are both valid JSON. Testing "is this JSON?" misses the error.
* The [official conformance framework](https://github.com/modelcontextprotocol/conformance) distinguishes spec revisions and test scenarios. An implementation passing an old initialization handshake does not establish compatibility with a newer protocol edition, much less a named editor.

These are documented failure modes, not a survey of how often they occur. We have not established market size or independent demand.

## What already solves parts of this?

| If you need… | Use or consider | How First Run differs |
| --- | --- | --- |
| Interactive exploration or scriptable calls against a server | [Official MCP Inspector](https://github.com/modelcontextprotocol/inspector); it has a web UI, CLI and terminal UI | First Run is a small release check. It does not explore tools by invoking them. |
| Formal checks for client/server behavior across protocol revisions | [Official conformance suite](https://github.com/modelcontextprotocol/conformance) | Our local discovery probe is an observation from one test client, not a conformance suite or a certification. Use both when appropriate. |
| Deep release-to-release surface comparison | [samlader/mcpdiff](https://github.com/samlader/mcpdiff); includes description drift, input/output variance and non-tool surfaces | Choose the specialist if diff depth is the requirement. First Run focuses on a small, explicit subset of changes alongside install-config checks. |
| Contract snapshots, schema validation and CI integration | [mcp-contracts](https://github.com/mcp-contracts/mcp-contracts) | Another real alternative. Our starting point is the configuration snippet a prospective user receives; probing and comparing are optional next steps. |

## The narrow bet

Maintainers distributing an MCP server to several hosts may prefer **one repeatable path from installation snippet to observed interface to release diff**, with offline, observed and inconclusive results clearly distinguished. The idea is not that schema diffs or config validators are new. The bet is that maintaining fewer disconnected checks will change a real release decision. If it doesn't, the simpler answer is to document the existing tools instead.

## Validate before expanding

Ask consenting maintainers to run the same pre-release task with their current process and with First Run: verify the host snippet, catch one intentional input-contract break, then review one harmless change. Record elapsed time, incorrect verdicts and whether they keep the check in an actual release workflow. Make sanitized reproduction files and limitations public only with permission. A repeat run at the next release is a stronger signal than a star or one install.

**Decision rule:** if pilot maintainers catch no actionable issue or a replacement workflow already fits them better, improve or upstream the missing diagnostic rather than building more adapters. A hosted service, claim of universal client support or OS certification would require independent evidence, not just more unit fixtures.
