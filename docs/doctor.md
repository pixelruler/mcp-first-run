# Diagnose an installation snippet without running it

Start with the **config file you intend to ship**, not your entire home directory:
```sh
mcp-first-run doctor path/to/.mcp.json --profile claude-code
mcp-first-run doctor path/to/config.toml --profile codex --format json
```

### One file, two different results

A working config copied from one client can be wrong for another. Save this as
`sample.json` (the domain is illustrative; the doctor won't contact it):

```json
{"mcpServers":{"docs":{"url":"https://example.test/mcp"}}}
```

- `mcp-first-run doctor sample.json --profile cursor`: recognized URL shape.
- `mcp-first-run doctor sample.json --profile claude-code`: **transport.type**.
  Claude Code interprets an omitted type as stdio. Add `"type":"http"` beside
  `url` if that is the actual transport. A corrected static pass still doesn't
  confirm that the endpoint is reachable.
- With `--profile auto`, a generic `mcpServers` wrapper alone cannot identify
  the intended app. You'll get a portability warning, not a client verdict.

### Supported core profiles and sources

| Profile | Input checked | Scope |
| --- | --- | --- |
| [Claude Desktop](https://modelcontextprotocol.io/docs/develop/connect-local-servers) | `claude_desktop_config.json` → `mcpServers` | Local stdio entries; not remote connectors or desktop extensions. |
| [Claude Code](https://code.claude.com/docs/en/mcp) | Project `.mcp.json` → `mcpServers` | stdio, explicitly typed HTTP, SSE, and WebSocket definitions; not a complete validation of global user settings or managed policy. |
| [Cursor](https://cursor.com/docs/context/mcp) | `.cursor/mcp.json` → `mcpServers` | Command or URL entry shape; no extension or account lookup. |
| [VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) | Editor `.vscode/mcp.json` → `servers`; native Copilot `mcp-config.json` or workspace `.mcp.json` → `mcpServers` | Checks both layouts separately. Native Copilot does not resolve editor input prompts. The doctor does not migrate files or certify forwarding. |
| [Codex](https://developers.openai.com/codex/mcp) | `config.toml` → `[mcp_servers.name]` | Local command or remote HTTP definitions and core environment/header field types; not plugin settings. |

### What the output means

- **Observed**: checked file shape or a field value against this subset. Entry
  numbers count from one in file order, so you can find a problem without
  printing server names. Error findings make the check fail.
- **Predicted**: an install concern worth reviewing. For example, a relative
  program path may resolve differently in an editor, and an unpinned package
  runner can drift between installations. Warnings do not fail the check.
- **Untested**: no client, subprocess, DNS lookup, auth flow, tool invocation,
  or variable expansion occurs. A placeholder URL cannot be validated until a
  client resolves it.

Only strict UTF-8 JSON or TOML is parsed. Files must be regular files at most
1 MiB; input must include one nonempty server map of at most 256 entries.
JSON nesting is capped at 96 levels and duplicate keys are rejected. If your
editor uses JSONC, provide a strict JSON copy without comments/trailing commas.
Other product-specific fields outside the checked subset may still need
review; passing is not schema certification. Reports omit paths, server names,
commands, argument contents, endpoint URLs, environment/header names and values.
