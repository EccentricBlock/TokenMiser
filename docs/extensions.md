# Native capabilities, skills and MCP extensions

[Home](../README.md) · [Capability validation](capability-validation.md) · [Security model](security-model.md)

TokenMiser uses explicit role-specific native requests, independent MCP selection and independent approval mode. All nine specialists can discover and invoke any host-available skill on demand: no skill identity allowlist, denylist, extra approval requirement or mandatory `skills:` preload. Personal, project, plugin and runtime-exposed skills are supported subject to actual discovery and host policy. Trusted extensions may execute commands, delegate, disclose data or mutate state indirectly. Native exclusions are not a sandbox; assignment scope and independent acceptance remain binding. The installer does not register services or grant permissions.

| Roles | Requested native tools (in addition to Read, Glob, Grep) |
|---|---|
| Investigator | LSP |
| Engineer and Diagnostics tiers | LSP, Bash, Edit, Write, Agent |
| Reviewer tiers | LSP, Agent |
| Documentarian | LSP, Edit, Write |
| Task-Clerk | None; local search is optional for its objective |

Every explicit profile also requests Skill, ToolSearch, ListSkills and SearchSkills. Unsupported tools are not assumed available. Actual LSP requires the relevant configured server. On Linux/macOS/WSL, Claude Code may omit Glob/Grep when Bash is present; use authorised shell search only where the role permits and verify coverage. A read-only specialist explicitly requesting Glob/Grep without Bash follows the documented restoration mechanism. Confirm actual availability. See [subagents](https://code.claude.com/docs/en/sub-agents), [tools reference](https://code.claude.com/docs/en/tools-reference) and [skills](https://code.claude.com/docs/en/skills).

## Independent configuration

| Option | Effect |
|---|---|
| `--inherit-mcp` | Explicit native requests plus named MCP selection for code/document roles (default: configured CBM registration). |
| `--mcp-servers NAME ...` | Select actual registered servers using documented whole-server selectors. |
| `--all-mcp-servers` | Explicitly opt into experimental positive global selector; not the default. |
| `--legacy-inherit-mcp` | Compatibility fallback: broad host pool with native exclusions; search and newly exposed tools remain unverified. |
| `--all-mcp-tools` / `--mcp-tools NAME ...` | Exact supported CBM queries for code/document roles. |
| `--native-only` | Remove direct MCP requests for code/document roles, not skills or independent task access. |
| `--inherit-task-mcp` | Reset Task-Clerk to a named selection using the current code server list or CBM registration. |
| `--task-mcp-servers NAME ...` | Independently select named Task-Clerk servers. |
| `--legacy-inherit-task-mcp` / `--all-task-mcp-servers` | Independently select legacy host pool / experimental global selector for Task-Clerk. |
| `--task-tools NAME ...` | Exact task backend names only; no automatic addition of code-role CBM queries. |
| `--no-task-tools` | No direct Task-Clerk MCP selectors. Combine with `--native-only` for no direct MCP requests in any role. |
| `--permission-mode default` / `dontAsk` | Independent requested approval policy, subject to host/parent precedence. |

Fresh Task-Clerk named selection initially follows the code server names (or CBM registration); it is then stored independently. Changing code roles cannot silently change an existing task selection. Name all required registrations using `claude mcp list`; no guessing of task services. Neither named selection nor the native-only profile restricts skill identities or provides an indirect execution sandbox. Host-added tools (e.g. eligible automatic handback) may not be listed in front matter. Effective tools remain unknown until observed. The positive all-server wildcard is not established by the documented whole-server syntax. Legacy broad inheritance remains available but can lose Glob/Grep; the operator may choose `claude --allowedTools "Glob,Grep"` (preapproves them for that session). Do not change host settings or disable deferred discovery automatically.

```bash
# Replace task-backend with the actual registered name.
python3 -B "$INSTALLER" install --target "$HARNESS" --mcp-servers codebase-memory-mcp task-backend --task-mcp-servers task-backend --dry-run
# Apply only after reviewing the exact names and preview.
python3 -B "$TM/scripts/capabilities.py" status --target "$HARNESS"
```

`permissions` prints reviewed exact CBM approval suggestions, never wildcard or task mutation grants. `status` checks owned bytes and declared native requests (not expected native capabilities in legacy mode) only. Missing, denied, failed, truncated or unexecuted search is a coverage gap, not negative evidence. Route to an authorised alternative or parent; return partial/blocked if needed. Verify skills through actual invocation, supporting references, completed work and effective tools, not listing or self-report. See the [capability runbook](capability-validation.md).
