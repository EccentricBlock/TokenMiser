# Manage specialist agents
From the authorised harness root, set `INSTALLER=/absolute/path/to/tokenmiser/scripts/install.py`. Use `python3 -B "$INSTALLER" COMMAND --target /absolute/harness-root` for each command. Do not use the skill directory as target. Resolve user-facing agent names to groups; advanced tiers are bundled. Task Clerk has no prerequisites. Do not change the target implicitly.

| Request | CLI arguments |
|---|---|
| List agents | `list` (manifest selection, not live loaded agents) |
| Install Reviewer | `add --agents reviewer --dry-run`, then same without dry-run |
| Install Task Clerk | `add --agents task-clerk --dry-run`, then apply |
| Install all | `install --agents all --dry-run`, then apply |
| Remove Documentarian | `remove --agents documentarian --dry-run`, then apply |
| Check | `check` |
| Uninstall all | `uninstall --dry-run`, then apply only if explicitly authorised |

`add` unions the current selection and dependency closure under the workspace lock; fresh add installs just requested groups and prerequisites. `remove` refuses removal of a needed dependency or last group; explicitly specify dependants or use uninstall. `install --agents ...` is full desired-set replacement, not additive. Never use it for a single-agent request. Omitted selection retains current selection or defaults to all on fresh `install`.

Use `--update-agents-md` only on explicit request; omission preserves existing location, default `.claude/rules/tokenmiser-delegation.md`. `--claude-rule` moves the owned block. The anchor is managed automatically. `--unlimited-turns` removes explicit Investigator cap. Preserve symlinks, unrelated policy and settings. Review shared-alias warnings and Git status in each affected repository/submodule. `list` includes expected logical/physical owned paths and hashes, not observed integrity. `--no-knowledge` removes only applicable owned knowledge skill files and preserves the store. See [operator setup](../docs/operator-setup.md). Run `check` after mutation; restart session and verify loaded agents and actual tools. Do not modify other agent definitions. No cross-release migration; retain prior installer for removal.

Default all agents inherit host MCP tools and can invoke available skills on demand. Use `add --agents task-clerk` for delegated task retrieval, noisy extraction and authorised administration; inspect actual backend and applicable harness workflow, never invent names. Scope mutations to the assignment and verify readback. `--inherit-mcp` restores the suite-wide default; optional exact selection is described in [extension policy](../docs/extensions.md). Do not grant permissions automatically or infer authority from availability. `permissions` prints only optional reviewed CBM fragments, never task mutation approvals.

## Authority and replacement
Engineer selection bundles Engineer-Advanced (explicit parent approval only); both Reviewer tiers may request only Investigator discovery directly. Parent retains independent acceptance. Clean replacement only: uninstall with prior owning installer, disable prior recorder hooks with their owning version if enabled, then install/reconfigure explicitly. No automatic state migration. See [Engineer](../docs/engineering.md).

## Specialist routing

[Specialist-first routing](../docs/specialist-routing.md) uses Reviewer for independent technical verification, Diagnostics for executable checks, Investigator for factual discovery, Engineer for authorised changes, Task Clerk for native task data and Documentarian for routine documentation. Keep trivial work local, report missing/denied specialists, and do not substitute generic agents or change permissions. Restart and inspect actual loaded definitions after clean replacement.
