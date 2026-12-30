# Manage specialist agents
From the authorised harness root, set `INSTALLER=/absolute/path/to/tokenmiser/scripts/install.py`. Use `python3 -B "$INSTALLER" COMMAND --target /absolute/harness-root` for each harness command. Do not use the skill directory as target. Resolve user-facing agent names to groups; advanced tiers are bundled. Task Clerk has no prerequisites. Do not change the target implicitly.

| Request | CLI arguments |
|---|---|
| List agents | `list` (manifest selection, not live loaded agents) |
| Install Reviewer | `add --agents reviewer --dry-run`, then same without dry-run |
| Install Task Clerk | `add --agents task-clerk --dry-run`, then apply |
| Install the planning and task workflow (Coordinator, Create-Plan, Build-Plan) | `add --agents tasks --dry-run`, then apply; this also installs its six dependency groups |
| Remove the planning and task workflow | `remove --agents tasks --dry-run`, then apply; the other groups stay |
| Install all | `install --agents all --dry-run`, then apply (twelve definitions in seven groups) |
| Remove Documentarian | `remove --agents documentarian --dry-run`, then apply |
| Check | `check` |
| Upgrade | `upgrade --backup-dir /absolute/private/new-directory --dry-run`, then apply on approval |
| Rollback | `rollback --backup-dir /absolute/private/existing-directory --dry-run`, then apply on approval |
| Uninstall all | `uninstall --dry-run`, then apply only if explicitly authorised |

`add` unions the current selection and dependency closure under the workspace lock; fresh add installs just requested groups and prerequisites. `remove` refuses removal of a needed dependency or last group; explicitly specify dependants or use uninstall. `install --agents ...` is full desired-set replacement, not additive. Never use it for a single-agent request. Omitted selection retains current selection or defaults to all on fresh `install`.

Use `--update-agents-md` only on explicit request; omission preserves existing location, default `.claude/rules/tokenmiser-delegation.md`. `--claude-rule` moves the owned block. The anchor is managed automatically. `--unlimited-turns` removes explicit Investigator cap. Preserve symlinks, unrelated policy and settings. Review shared-alias warnings and Git status in each affected repository/submodule. `list` includes expected logical/physical owned paths and hashes, not observed integrity. `--no-knowledge` removes only applicable owned knowledge skill files and preserves the store. See [operator setup](../docs/operator-setup.md). Run `check` after mutation; restart session and verify loaded agents and actual tools. Do not modify other agent definitions. Explicit verified predecessor upgrade is supported; retain prior source for recovery.

All agents inherit host MCP and skills by default, with known native exclusions; optional explicit role-native profiles and independent task selection remain available. Global selectors are experimental opt-in. Use `add --agents task-clerk` for delegated task retrieval, noisy extraction and authorised administration; inspect actual backend and applicable harness workflow, never invent names. Scope mutations to the assignment; read back Linear writes, and do not re-read a confirmed `taskmaster` write. The default backend is `taskmaster` through Bash; a brief names `BACKEND: linear` for the Linear MCP tools. `--inherit-mcp` restores inherited code/document MCP selection; `--task-mcp-servers` replaces independent Task-Clerk names; `--add-task-mcp-servers` adds names without replacing other named selections; `--inherit-task-mcp` restores host-pool inheritance for Task-Clerk, independently of code roles; fresh task selection is host-inherited; optional exact selection is described in [extension policy](../docs/extensions.md). Do not grant permissions automatically or infer authority from availability. `permissions` prints only optional reviewed CBM fragments, never task mutation approvals.

For an explicit request to approve search across the user account, preview `python3 -B "$INSTALLER" global-search --allow-global-search --dry-run` (no target), explain that it preapproves but does not restore omitted tools, then apply only on approval. See [global search](../docs/extensions.md#optional-user-global-search-approval). Do not change other host settings.

## Authority and replacement
Engineer selection bundles Engineer-Advanced (explicit approval only, from the parent or a Coordinator within its brief's grant); both Reviewer tiers may request only Investigator discovery and Task-Clerk retrieval directly. Create-Plan and Build-Plan request only Investigator and Task-Clerk; Coordinator dispatches workers under its brief's grant and the [task workflow](../docs/task-workflow.md). Spawn rights follow what is installed; see [spawn rights](../docs/specialist-routing.md#spawn-rights). Parent retains independent acceptance. Use the [in-place upgrade and recovery guide](../docs/user-guide.md#clean-replacement-and-recovery) for any earlier TokenMiser installation; releases without a snapshot are checked against their own manifest. A directory without a TokenMiser manifest needs `install`, and the older `investigator` product requires original owning-installer removal. Recorder hooks have separate ownership; preserve stable paths or explicitly reconcile them. See [Engineer](../docs/engineering.md).

## Specialist routing

[Specialist-first routing](../docs/specialist-routing.md) uses Reviewer for independent technical verification, Diagnostics for executable checks, Investigator for factual discovery, Engineer for authorised changes, Task Clerk for native task data, Documentarian for routine documentation, and Create-Plan, Build-Plan and Coordinator for the planning and task workflow where the `tasks` group is installed. Keep trivial work local, report missing/denied specialists, and do not substitute generic agents or change permissions. Restart and inspect actual loaded definitions after clean replacement.
