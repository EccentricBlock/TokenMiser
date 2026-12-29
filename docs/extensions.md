# Native capabilities, skills and MCP extensions

[Home](../README.md) · [Capability validation](capability-validation.md) · [Security model](security-model.md)

Fresh installs inherit the host tool pool for all twelve definitions, including the planning agents of the `tasks` group. No TokenMiser MCP server or skill identity allowlist is required. Existing, newly registered or dynamically discovered host services and personal/project/plugin skills are usable when the target client actually exposes and permits them. No mandatory skill preload, new service registration or automatic approval. The separately requested user-global search approval is the only new settings operation; ordinary harness lifecycle does not change host settings. All profiles permit unrestricted skill identities on demand. Skills and MCP may indirectly execute, delegate, disclose or mutate; assignment scope and independent acceptance still apply. Known native exclusions are not confinement, and future host tools may appear.

Claude Code documents `disallowedTools` without `tools` as inheritance of the available pool minus exclusions; the positive `mcp__*` selector is not established by the documented named-server syntax. See [subagents](https://code.claude.com/docs/en/sub-agents), [tools reference](https://code.claude.com/docs/en/tools-reference) and [skills](https://code.claude.com/docs/en/skills).

## Native search trade-off

On Linux/macOS/WSL, host inheritance may omit Glob/Grep even if Bash is excluded for a worker. The default prioritises broad extension availability and does not pretend to restore absent tools. The operator can choose one of two supported approaches:

- For CLI sessions, launch `claude --allowedTools Glob,Grep` if you explicitly accept preapproval of those searches for that session. Ordinary permission allow entries do not restore the tools. Other host restrictions still apply. This is not run by TokenMiser.
- Use explicit named-server profiles when native requests must be explicit (including clients that cannot set launch flags). Explicit Glob/Grep without Bash restores the named search tools where supported. With Bash, Engineer/Diagnostics may still require an authorised scoped shell fallback. Named profiles require maintaining selected server identities; they do not restrict skill identities.

<!-- A test reads this table: tests/test_documentation_sync.py -->

| Roles | Expected native capabilities (in addition to Read, Glob, Grep) |
|---|---|
| Investigator | LSP, Bash (profile-dependent) |
| Engineer and Diagnostics tiers | LSP, Bash, Edit, Write, Agent |
| Reviewer tiers | LSP, Agent, Bash (profile-dependent) |
| Documentarian | LSP, Edit, Write, Agent, Bash (profile-dependent) |
| Task-Clerk | Bash (profile-dependent) for the default `taskmaster` command and inline processing of supplied/authorised accessible local data; Linear uses MCP tools instead, only for `BACKEND: linear` |
| Coordinator, Create-Plan, Build-Plan | LSP, Edit, Write, Bash (always inherited; no shell-profile option), Agent. Ticket work only through Task-Clerk |

Explicit profiles request these tools plus Skill, ToolSearch, ListSkills and SearchSkills. Inherited profiles exclude known incompatible native tools without denying MCP or skill identities; the native list is an expectation, not an exhaustive inherited pool. Verify actual LSP and other capabilities. Missing/denied/failed/truncated searches are coverage gaps, not absence. Return partial/blocked or authorised verified fallback. Use authorised read-only shell retrieval when available; never bypass a denial.

## Optional user-global search approval

Use only as an explicit operator decision: the following option preapproves `Glob` and `Grep` across the current user's Claude Code projects, not just the target harness. It does **not** restore omitted tools. Close active clients before applying; never use `sudo`.

```bash
# Inspect without modifying anything (including a missing config directory).
python3 -B "$INSTALLER" global-search
# Preview exact missing permission entries.
python3 -B "$INSTALLER" global-search --allow-global-search --dry-run
# Apply only if the user-global scope is intended.
python3 -B "$INSTALLER" global-search --allow-global-search
```

This separate action accepts no `--target` or harness configuration options. It merges only missing exact `Glob` and `Grep` rules into `permissions.allow` in `~/.claude/settings.json` (or `$CLAUDE_CONFIG_DIR/settings.json` when set). Existing rules, including deny/ask, and other JSON values are retained; a changed file is reformatted. Unsafe paths, symlinks, hard links, unsafe write modes, extended file metadata, invalid or duplicate-key JSON and conflicting writes detected before replacement are refused. A new file is private (0600); existing safe file modes and group ownership are retained or the change is refused. Files with extended attributes or ACLs are deliberately refused rather than silently losing metadata. An idle client is required; the advisory lock only coordinates cooperating operations, not arbitrary concurrent editors. No settings content is printed. Status reports only the selected path, exact search rules, planned/actual additions and static warnings; effective permission and tool availability remain unknown. Managed or scoped restrictions may still prevent searches.

Record the `added` list from the apply report. To undo the separate global approval, manually remove only those newly inserted exact rules from that file, preserving pre-existing rules. Back up existing settings privately before applying if required. Harness upgrade, rollback and uninstall never manage or revert these global rules. No automatic global edits, MCP approvals or skill restrictions are introduced.

On affected Linux/macOS/WSL clients, launch **`claude --allowedTools Glob,Grep`** to restore the missing tools for the session. Adding the same strings to `permissions.allow` alone is explicitly documented not to restore them. To make the startup option convenient in Bash, you may define `alias claude-search='claude --allowedTools Glob,Grep'` in your own shell configuration; TokenMiser does not edit shell profiles. This does not configure the VS Code extension's launcher. For a client that cannot accept the flag, use the documented explicit named profile if required, or report missing search capability. Verify actual positive Glob/Grep and inherited MCP/skill calls in a fresh session.

## Independent configuration

| Option | Effect |
|---|---|
| `--inherit-mcp` | Restore broad host inheritance for code/document roles (fresh default). |
| `--inherit-task-mcp` | Restore broad host inheritance for Task-Clerk independently (fresh default). |
| `--legacy-inherit-mcp` / `--legacy-inherit-task-mcp` | Compatibility aliases for host inheritance. |
| `--mcp-servers NAME ...` | Explicit native requests and named whole-server selectors for code/document roles. |
| `--task-mcp-servers NAME ...` | Independently select named Task-Clerk servers. |
| `--add-mcp-servers` / `--remove-mcp-servers NAME ...` | Incrementally edit an existing named code profile. |
| `--add-task-mcp-servers` / `--remove-task-mcp-servers NAME ...` | Incrementally edit a named or previously unconfigured task profile. |
| `--all-mcp-tools` / `--mcp-tools NAME ...` | Exact supported CBM queries for code/document roles. |
| `--task-tools NAME ...` | Exact task backend tools, independent of code roles. |
| `--native-only` / `--no-task-tools` | Remove direct MCP selectors for code roles / Task-Clerk respectively; combine for suite-wide explicit native profile. |
| `--all-mcp-servers` / `--all-task-mcp-servers` | Independent experimental positive global selectors, not the default. |
| `--permission-mode default` / `dontAsk` | Independent requested approval policy, subject to host/parent precedence. |

Existing profiles are preserved on upgrade, not silently widened. For an existing full install, use `upgrade --inherit-mcp --inherit-task-mcp` (or `install` on the already upgraded harness) to restore broad defaults. For Task-Clerk omitted from the selected groups, omit its flag. `--mcp-servers` takes precedence over `--inherit-mcp` if both are passed, for compatibility with prior commands. Use names only when deliberately narrowing. Incremental operations require a named selection (or formerly unconfigured Task-Clerk for additions); host inheritance already covers host-available registrations and cannot be incrementally narrowed. Remove the last named selector via the explicit no-MCP options. Preserve the old source and private recovery bundle when upgrading.

```bash
# Fresh install: no MCP or skill names required.
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --dry-run
# Opt into broad inheritance when upgrading an existing full installation.
python3 -B "$INSTALLER" upgrade --target "$HARNESS" --inherit-mcp --inherit-task-mcp --backup-dir "$BACKUP" --dry-run
# Alternative explicit profile, using actual registration names
# (the linear names are needed only if briefs say BACKEND: linear):
python3 -B "$INSTALLER" install --target "$HARNESS" --mcp-servers codebase-memory-mcp linear --task-mcp-servers linear --dry-run
```

Apply only after reviewing the preview. `permissions` prints reviewed exact CBM approval suggestions; it never changes settings or grants wildcard/task mutations. Direct native-only selection is not an indirect skill sandbox. Never infer role or mutation authority from host availability.

## Diagnose and correct task backend access

This section covers the Linear MCP backend, used only when a brief says `BACKEND: linear`. The default `taskmaster` backend is a Bash command, not an MCP registration. `--required-task-servers` and the `capabilities.py status` checks do not verify it. Its task warnings concern MCP selection and a disabled Task-Clerk shell profile; neither shows that `taskmaster` is installed or on PATH. Check `taskmaster` as described in [operator setup](operator-setup.md#task-clerk-backend-taskmaster).

Run `claude mcp list` or inspect `/mcp` in the actual client. These are operator-initiated operations that may connect to services. Optional offline project declaration discovery reports only names from the physical `.mcp.json`; it does not read a complete user/plugin/runtime inventory or print credential values. It is not needed for inheritance.

```bash
python3 -B "$TM/scripts/capabilities.py" discover --target "$HARNESS"
python3 -B "$TM/scripts/capabilities.py" status --target "$HARNESS" \
    --registered-mcp-servers codebase-memory-mcp linear \
    --required-task-servers linear --discover-project-mcp
```

Substitute real observed names. Static required backend statuses: `inherited-policy` (no TokenMiser server filter, actual registration and invocation still unknown), `declared-only` (explicit name/tool), `missing` (not selected or absent from supplied inventory), `unknown` (pending file or experimental selection), `task-clerk-not-installed`, `not-assessed`. Exit 0 means owned bytes match and requested static policy checks pass; 1 means absent, pending or missing/unresolved required policy; 2 means invalid or unsafe input/ownership. Omitted inventory never implies an absent service. No effective capability is inferred from a declared or inherited tool. `skill_request` distinguishes inherited and explicit requests, not skill availability.

If an existing installation is CBM-only, restore broad access with `--inherit-task-mcp` or explicitly select the actual backend with `--task-mcp-servers`. Run `check`, inspect the actual definition and restart the session. A host-inherited definition correctly has no `tools:` allowlist or individual `mcp__linear__*` entry. Commission a fresh named foreground Task-Clerk to retrieve an authorised read-only issue; verify actual invocation, identity, native fields, collection coverage and no mutation. Preserve errors and failed attempts; no parent substitution or bypass. Repeat known-positive native search and user skill invocation for all relevant roles. See [capability validation](capability-validation.md).
