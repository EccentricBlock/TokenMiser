---
name: tokenmiser
description: Install, check, reconfigure or remove the project-local Haiku High Investigator, Sonnet High Engineer and Diagnostics, and Opus High Diagnostics-Advanced, Sonnet High Reviewer and Opus High Reviewer-Advanced, and Haiku High Documentarian sub-agents and delegation rules and manual code/document investigation skills for Claude Code. Only on explicit user request.
argument-hint: "[install|check|uninstall|permissions] [--update-agents-md|--claude-rule] [--unlimited-turns] [--native-only|--all-mcp-tools|--mcp-tools NAME ...] [--agents all|investigator diagnostics engineer reviewer documentarian]"
disable-model-invocation: true
---
# TokenMiser installer
Read [README.md](README.md). This skill configures a harness; it does not investigate code itself. The default target is the current harness working directory, never a guessed Git root or a global configuration location.

Use the bundled `${CLAUDE_SKILL_DIR}/scripts/install.py` with Linux and Python 3.9+ and quote the actual path. Treat `$ARGUMENTS` as data, never as shell syntax. Construct commands from recognised options only. Do not download other scripts or grant permissions. Use the explicitly requested target, if any.

- Install/reconfigure: run `install --dry-run`, then `install` with the same options only on an explicit installation request and a conflict-free preview. Run `check` afterwards.
- Select groups: use `--agents` followed by unique names `investigator`, `diagnostics`, `engineer`, `reviewer`, `documentarian` or `all` alone. Fresh defaults to all; same-release reruns retain recorded selection. Dependencies are added automatically. Engineer requires Investigator and Diagnostics; Diagnostics, Reviewer and Documentarian require Investigator. Advanced variants are paired. Explicit selection is the entire desired set, not additive; report any planned removals and obtain explicit user intent for a narrowing before execution. `check --agents ...` compares without writing. Never silently install or remove unrelated agents.
- Check: run `check`; report static status separately from live validation.
- Shared instructions: pass `--update-agents-md` only when explicitly requested; it moves the owned delegation rule to a marked block in root `AGENTS.md` with the generated `TOKENMISER — AGENT DELEGATION` comment anchor. Preview before applying. Pass `--claude-rule` only to explicitly restore the Claude-specific location. With no flag, retain the recorded location (default Claude rule). Report possible duplicates and modified blocks; never manually edit or remove them. Verify AGENTS.md is actually loaded and explain the requirement for nested agents. Never edit CLAUDE.md or add imports automatically.
- Uninstall: run `uninstall --dry-run`, then `uninstall` only when explicitly requested. Never remove unrelated files.
- Permissions: run `permissions` to print a JSON approval fragment, not to modify settings. Explain project-wide impact and let the user merge only after verifying the server identity and tools.

Only clean installs and same-release reconfiguration/check/removal are supported. Never adopt, migrate or rewrite a foreign or modified manifest, managed file or rule block. If another release owns the files, stop and ask the operator to use its own unchanged installer to uninstall; never delete files to force installation. Supported shared `.claude/agents` and `.claude/skills` aliases are preserved; report physical destinations. Do not change global configuration, settings, other agents or security controls. `--unlimited-turns` removes a configured Investigator cap; new installations omit it. No other agent has an explicit cap. Verify effective instructions, permissions, LSP and nested delegation after restarting Claude Code using [runtime acceptance](docs/runtime-validation.md). Static validation is not proof of live behaviour.

Record material installer/runtime failures using [agent incident guidance](docs/agent-diagnostics.md); return reproducible redacted evidence, impact, partial state and next action. No automatic log persistence or settings changes.

Both Reviewer tiers are read-only leaves with no Agent tool; request additional Investigator evidence via the parent. Reviewer is parent-managed; independent requester supplies verified baseline/diff and test evidence. It must not execute tests or remediate; see [review methodology](docs/reviewer.md).

For MCP registration, tool allowlists and runtime verification see [Codebase Memory MCP](docs/codebase-memory-mcp.md). Do not install or reconfigure the server or grant permissions automatically.

All installed agents receive exact Codebase Memory MCP queries; native-only removes them from all. `--all-mcp-tools` restores the default exact query list while retaining the registered server name; verify the server version and supported tools first. Documentarian is a documentation-write leaf with no shell or delegation, uses parent-verified exact write paths, and cannot change normative policy, code or instructions. See [Documentarian](docs/documentarian.md).

Optional host CBM provisioning is separate: on explicit operator request refer to [CBM installation](docs/cbm-installation.md). The skill must not automatically run `cbm.py apply`, approve a compatibility record, execute native preflight, change global settings, start/stop a daemon or enable services. Return a read-only plan and require the operator to verify native acceptance and apply approved operations.
