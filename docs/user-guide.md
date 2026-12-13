# User guide — TokenMiser

[Home](../README.md) · [Maintenance](maintenance.md) · [Troubleshooting](troubleshooting.md)

TokenMiser adds named specialist agents to your existing harness. It does not replace your primary agent, orchestrator, unit-of-work agents, Beads, model configuration, or runtime. It is intended for a Linux Claude Code host; Windows clients connected through Remote SSH can use the Linux host installer. Native Windows is not supported by the POSIX filesystem operations and lock. Python 3.9+ is required. The installer is standard-library-only; optional managed OKF content operations require local PyYAML and ruamel.yaml. A sufficiently recent Claude Code client/provider must expose the named models and configured tools. The installer neither calls Claude nor verifies its availability; use [live acceptance](runtime-validation.md).

## First installation

Extract the intended versioned TokenMiser ZIP into a staging location and inspect the files. If installing the installer itself as a project skill, copy the extracted `tokenmiser/` directory to `.agents/skills/tokenmiser/` in a shared harness (or `.claude/skills/tokenmiser/` in a physical Claude-only harness). Do not overwrite a directory of the same name without reviewing its contents. The install script may instead live anywhere outside the harness; it uses the script's own template directory and the explicit target (cwd default outside source/provider directories; prefer explicit `--target`), not the installer's location. Ordinary agent installation requires no `pip install`, network or sudo. If opting into managed knowledge, use the interpreter with its required local dependencies.

```bash
cd ~/Work/projects/harness
HARNESS="$(pwd -P)"
INSTALLER="$HARNESS/.agents/skills/tokenmiser/scripts/install.py"
python3 -B "$INSTALLER" --version
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --claude-rule --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --claude-rule
python3 -B "$INSTALLER" check --target "$HARNESS"
```

`--update-agents-md` is opt-in: it appends a marked block to a physical root `AGENTS.md` (creates it if absent). Claude Code does not automatically load every provider's `AGENTS.md`; check `/memory` and real nested agent behaviour. If your harness does not load it, prefer `--claude-rule` (default on a fresh installation). Do not duplicate the managed instructions in both locations; no automatic import or `CLAUDE.md` edits. Restart the session. `/agents` and `/tasks` show configured/active agents; `/mcp` checks server registration. The `/tokenmiser install ...` skill is explicit user invocation and should preview then apply only on authorisation. A folder outside skill discovery must be invoked by script, not slash command.

## Agent selection and installation dependencies

| Group | Definition(s) | Automatically added groups |
| --- | --- | --- |
| investigator | Investigator | None |
| engineer | Engineer, Engineer-Advanced | Investigator, Diagnostics |
| diagnostics | Diagnostics, Diagnostics-Advanced | Investigator |
| reviewer | Reviewer, Reviewer-Advanced | Investigator |
| documentarian | Documentarian | Investigator |
| task-clerk | Task Clerk | None |

`--agents all` or no selection on a fresh harness installs nine definitions. `--agents reviewer documentarian` installs Investigator, both Reviewer tiers and Documentarian. Re-running without selection retains the dependency-closed current set. Selection is the entire desired set, not additive; e.g. `--agents reviewer` after a full install removes owned unchanged Engineer tiers, Diagnostics tiers, Documentarian and Task Clerk. An unavailable agent never waives mandatory review/testing policy. Always preview narrowing. Individual advanced tiers cannot be installed separately; their selection remains parent-controlled at runtime.

## Natural-language management

Use `/tokenmiser` in a loaded Claude Code session; see [management guide](management.md) for examples and the exact command mapping. Single-agent installation is additive. Repository collection discovery is read-only; explicitly approve the discovered paths before registration or indexing. Host CBM provisioning is separately authorised, with trusted native integration by default and strict certification only in opt-in hardened mode. Delegate task retrieval/extraction to the installed Task Clerk; use [Task Clerk](task-clerk.md) for its lossless handback and tool configuration. Fresh installs inherit the host tool pool across all roles with role-specific native exclusions; MCP and Task-Clerk profiles remain independent. All skills remain unrestricted on demand. `--native-only` excludes direct MCP for code/document roles; `--no-task-tools` separately clears exact task backend selection. See [extension policy](extensions.md).

## CLI reference

All harness operations accept `--target PATH` (an existing authorised harness directory; default cwd only outside source/provider directories). An implicit cwd inside the source package or `.agents`/`.claude` is refused; new installs into the source package are also refused even with explicit target. Always pass the harness root when invoking from a skill. Changes through shared aliases warn about physical directories and possible separate Git repositories/submodules. See [operator setup](operator-setup.md). Filesystem root, home itself and a symlink target are refused. The supported linked layout requires physical `.claude` and `.agents` parents, with exact relative or absolute aliases for agents and skills. No arbitrary/chained/broken links or links to managed files. A physical root `AGENTS.md` is required if present for conflict inspection; linked/shared instruction documents must be resolved separately by the operator. The installer does not discover global or plugin definitions; inspect actual loaded names with `/agents`.

| Operation or option | Meaning |
| --- | --- |
| `list` | Report manifest-owned selection, dependencies, logical/physical owned-file paths and expected hashes; not observed file integrity or live verification |
| `add --agents NAME ...` | Add groups and dependencies without removing others |
| `remove --agents NAME ...` | Remove groups; reject required dependency or last group removal |
| `--inherit-mcp` | Restore host-wide MCP/skill inheritance for code/document roles (fresh default) |
| `--mcp-servers NAME ...` / `--all-mcp-servers` | Named whole-server selectors / experimental global selector |
| `--legacy-inherit-mcp` | Alias for `--inherit-mcp` (host pool with native exclusions) |
| `--inherit-task-mcp` | Independently restore host-wide Task-Clerk MCP/skill inheritance (fresh default) |
| `--permission-mode default` / `dontAsk` | Independent requested approval policy |
| `--task-tools NAME ...` / `--no-task-tools` | Set/clear exact Task-Clerk MCP names independently |
| `install` | Create or reconcile exact current-release owned state; omitted action defaults to install |
| `upgrade` / `--backup-dir PATH` | Verify supported previous ownership and update in place; optionally create private recovery bundle |
| `rollback --backup-dir PATH` | Restore the verified previous managed state from a recovery bundle; supports `--dry-run` |
| `--task-mcp-servers NAME ...` | Replace independent named Task-Clerk server selectors |
| `--add-mcp-servers` / `--remove-mcp-servers NAME ...` | Incremental named code-role selection |
| `--add-task-mcp-servers` / `--remove-task-mcp-servers NAME ...` | Incremental named Task-Clerk selection |
| `--legacy-inherit-task-mcp` / `--all-task-mcp-servers` | Alias for `--inherit-task-mcp` / experimental global selector |
| `install --dry-run` | Print exact file actions and resolved selection without writing |
| `check` | Static integrity/desired-state comparison; optional install configuration flags select expected state |
| `uninstall --dry-run` / `uninstall` | Preview/remove unchanged owned files and marked block; leave unrelated files/settings and empty directories |
| `permissions` | Print a JSON permission fragment; does not grant it |
| `--agents NAME ...` | Install/check desired capability groups or `all` alone |
| `--update-agents-md` / `--claude-rule` | Mutually exclusive delegation locations; omission retains installed location |
| `--mcp-server NAME` | Exact existing simple MCP registration name |
| `--mcp-tools NAME ...` | Explicit subset of fixed query tools, no repeats |
| `--native-only` | Exclude direct MCP for code/document roles; task selection unchanged |
| `--all-mcp-tools` | Select optional 13 CBM query names; verify server support first |
| `--max-turns N` / `--unlimited-turns` | Set Investigator cap (1–100) or omit it; fresh default no cap |
| `--version` / `--help` | Display release and CLI reference |

Inheritance/subset/native/all options are mutually exclusive. `permissions` accepts server/query overrides, not selection/turn/rule/dry-run flags. `uninstall` accepts target and dry-run only. `check` is already read-only. Exit 0 means successful operation/static exact match; check exit 1 means pending/missing state; exit 2 means invalid input/conflict/error; interrupt exit 130. A dry-run is not a guarantee that later application will succeed if files change. Never use a modified manifest to force a change.

## Managed layout

```text
harness/
├── AGENTS.md                         # optional managed block; existing content retained
├── .agents/agents/                   # if using the exact supported alias
├── .agents/skills/tokenmiser/         # installer source, placed by operator
└── .claude/
    ├── agents/                       # physical or supported alias; nine names on full install
    ├── skills/                       # physical or supported alias
    │   ├── investigate/SKILL.md
    │   └── investigate-codebase/SKILL.md
    ├── rules/tokenmiser-delegation.md # only if not using AGENTS.md
    ├── tokenmiser/
    │   ├── corpus.py
    │   └── verify_evidence.py
    └── tokenmiser-install.json
```

Installer source and existing unit-of-work agents are not managed outputs. Harness lifecycle never changes global configuration, `.mcp.json`, settings, hooks, indexes, dependencies or Beads state. Separate explicit `global-search --allow-global-search` can merge user-global search approval; see [extension policy](extensions.md#optional-user-global-search-approval). The manifest binds layout, role closure, inheritance mode, optional selected query tools, cap and file hashes to this release; it is not a cryptographic trust anchor. Retain the unmodified release installer to uninstall it. Use explicit `upgrade` for supported predecessors; other releases require the exact owning installer and clean replacement. Back up unrelated and modified files; the installer deliberately refuses drift rather than adopting it.

## MCP and LSP

Inspect `claude mcp list` and `/mcp`; ensure server is trusted, indexes are correct and server-side authorisation covers only intended projects. See [MCP guide](codebase-memory-mcp.md). All agents can invoke host-available skills on demand; inherited MCP selectors require target-client validation. Targeted queries avoid delegation overhead; optional explicit selection remains available. See [extension policy](extensions.md). `permissions` prints a fragment for explicit review; merge only authorised entries with existing settings, do not replace deny/ask policies. Approvals are session-wide and not revoked by uninstall. LSP is optional and language-specific, requires a configured active server and correct checkout. Fallback to native source search; no auto-installation.

## Routine usage examples

Use the existing main agent with an explicit named delegation and objective. [Specialist routing](specialist-routing.md) distinguishes independent verification from executable checks, factual discovery and routine local validation. Do not substitute generic agents for the responsible specialist. The following prompts are templates, not commands executed by this documentation:

- Investigator: `/investigate Trace all authorisation call paths in repos/demo, targeted coverage, include exact code ranges, counterevidence and trust boundaries.` For exhaustive KB reviews supply exact authorised roots, suffixes, exclusions and stable inventory; see [large-file investigation](investigator.md) and [corpus planner](corpus-planner.md).
- Engineer: `Use Engineer to implement the approved validation change in the specified checkout. Write only the assigned paths. Preserve the security invariant and run the approved tests.` Provide original requirements, exclusive ownership and baseline; Engineer delegates independent testing for substantive changes.
- Diagnostics: `Use Diagnostics to independently test the approved tenant isolation and conservation requirements. Only modify tests/..., run the listed local test commands; report product defects separately.` If unresolved, requester decides whether Diagnostics-Advanced is warranted.
- Reviewer: `Use Reviewer against the original requirement IDs, verified complete diff including untracked files, current source and actual test results; report blocking findings and limitations.` Scoped read-only shell/static analysis, no writes or test execution; only direct bounded Investigator discovery, with parent fallback. Parent supplies further evidence. Use Reviewer-Advanced only for authorised high-risk/model-limited work.
- Documentarian: `Use Documentarian to update docs/usage.md from approved changes; keep normative requirements and executable sections unchanged, provide source references and unrun checks.` Scoped shell for documentation generation/validation; no direct delegation. Parent independently verifies required checks and acceptance.

## Handoff, review and incident handling

A good handoff is self-contained, proportionate and scoped: objective, measurable acceptance criteria, authorised roots/baseline, explicit read/write/command scope, existing changes/ownership, relevant source/LSP evidence, dependencies, business/security rules and invariants, expected outputs and validation. Never assume inherited conversation. Unknown facts are unknown, not guesses. Parent retains independent acceptance and verifies actual diffs/tests; a successful sub-agent result is not approval. Keep assignments independent and avoid overlapping edits. For broad or exhaustive investigations partition into bounded file/line ranges, reconcile findings and verify actual tool trace coverage, not just the model's ledger. For failures, distinguish product/test faults from runtime, delegation, permission, environment, or requirement faults. Record minimal redacted reproduction and raise material recovered or unresolved incidents per [incident guidance](agent-diagnostics.md). Parent authorises persistence; no automatic issue tracking or telemetry.

## Clean replacement and recovery

### In-place upgrade (preferred)

The installer accepts these exact predecessor ownership contracts: v1.5.5, v1.5.6-RC1, v1.5.6 Final, v1.5.7-RC1, v1.5.7 Final, v1.5.8-RC1, v1.5.8-RC2, v1.5.8-RC3, v1.5.8-RC4, v1.5.8-RC5 and v1.5.8-RC6. The bundled hash-verified renderer snapshots distinguish same-version candidates. No previous executable path is taken from the manifest. Every prior managed file, the owned rule/block, layout and role closure must match; missing, modified or foreign files stop the upgrade. The ordinary `install`, `check` and `uninstall` still require current exact ownership. Current-release `upgrade` is idempotent when no changes are requested.

1. Close active sessions and pause cooperating writers. Retain the exact old source and back up unrelated files separately. Extract the new release into a separate trusted location. Set `HARNESS` and `NEW` to their actual absolute paths.
2. Choose a **new** recovery directory outside the harness and source, with an existing private, operator-owned parent. Optional but recommended; a dry-run creates nothing. The bundle contains the original and intended managed bytes/modes, including the complete `AGENTS.md` if changed. Treat it as confidential; do not commit or upload it. No corpus, graphs, registry or hooks are copied.
3. Preview and apply the same configuration. Omit flags to retain the stored selection, dependency closure, rule destination, knowledge opt-in, turn cap, server/query settings and explicit approval policy.

```bash
mkdir -p -m 700 "$HOME/.local/state/tokenmiser-upgrades"
BACKUP="$HOME/.local/state/tokenmiser-upgrades/$(date -u +%Y%m%dT%H%M%SZ)"
python3 -B "$NEW/scripts/install.py" upgrade --target "$HARNESS" --backup-dir "$BACKUP" --dry-run
python3 -B "$NEW/scripts/install.py" upgrade --target "$HARNESS" --backup-dir "$BACKUP"
python3 -B "$NEW/scripts/install.py" check --target "$HARNESS"
python3 -B "$NEW/scripts/install.py" list --target "$HARNESS"
python3 -B "$NEW/scripts/capabilities.py" status --target "$HARNESS"
```

RC6 fresh installations inherit host MCP and skills across all nine roles. Existing selections are retained to avoid silently expanding intentionally narrowed configurations; CBM-only or unconfigured task access is reported. To adopt the new defaults on an existing full installation, add `--inherit-mcp --inherit-task-mcp` to both upgrade preview and application. Omit `--inherit-task-mcp` if Task-Clerk is not selected. No server list is necessary. The named and exact profiles remain available. See [MCP diagnosis](extensions.md#diagnose-and-correct-task-backend-access). Review every migration notice: old implicit approval and previously dormant exact task selections may differ from modern profiles; verify the actual proposed configuration. Existing knowledge opt-in is retained without re-admitting the registry; verify its operational state separately. Newly enabling knowledge still checks prerequisites.

4. Replace the management skill source separately at its intended location after successful validation. Do not copy on top of an active source tree; keep the old package available. Recorder hooks are separately owned and contain script paths. If the physical recorder path and recorder implementation remain identical, the agent upgrade requires no hook changes. If either changes, use the old recorder to disable and the new recorder to re-enable on approval, preserving its capture/retention/export policy and data. Do not delete old source while hooks still reference it. Restart Claude Code and perform the [capability checks](capability-validation.md). Static matching is not runtime acceptance.

### Rollback and interrupted upgrade

Use the new release installer and the same recovery bundle:

```bash
python3 -B "$NEW/scripts/install.py" rollback --target "$HARNESS" --backup-dir "$BACKUP" --dry-run
python3 -B "$NEW/scripts/install.py" rollback --target "$HARNESS" --backup-dir "$BACKUP"
```

The bundle is bound to the original harness identity/layout. Recovery reconstructs the forward ownership transition from the trusted renderers and accepts only exact original or intended file bytes/modes, including partial application. Unrelated edits, foreign ownership, changed aliases or altered managed bytes cause refusal. The old manifest is restored last; use its owning release for subsequent checks. Recovery does not revert the separately replaced management source or subsystems. The bundle is retained for review. No automatic crash recovery, multi-file ACID guarantee, ACL/xattr restoration or repair of arbitrary power-loss damage; the harness must remain idle. If no bundle was requested, caught errors use in-memory rollback, not durable recovery.

### Unsupported release or drift

Use the exact owning installer to check and preview uninstall, back up existing configuration, and reconstruct the desired new configuration deliberately before clean installation. For v1.5.4 and earlier (not in the supported snapshot set), use the actual original release. If ownership or files have drifted, reconcile against the original authoritative bytes before proceeding; do not delete/edit the manifest, adopt unmanaged files or force overwrite. Separate recorder, CBM and knowledge data remain untouched. See [troubleshooting](troubleshooting.md).

## Uninstall and recovery

From the same harness with the same release source:

```bash
python3 -B "$INSTALLER" uninstall --target "$HARNESS" --dry-run
python3 -B "$INSTALLER" uninstall --target "$HARNESS"
```

This does not remove the installer skill itself, existing permissions or indexes. Restart Claude Code and inspect active definitions. For modified managed state, layout drift, interrupted writes or foreign ownership, follow [troubleshooting](troubleshooting.md); do not delete the manifest or use recursive removal. Empty managed parent directories may remain. Supported in-place upgrades are separate from uninstall.

## Optional host CBM integration

Use the separate [CBM installation guide](cbm-installation.md); normal project installation never changes host configuration. Native acceptance is not yet complete. Preserve existing version and cache, no takeover or automatic upgrade.

## Managed delegation anchor (v1.1.1)

The generated delegation section contains the searchable comment `<!-- TOKENMISER — AGENT DELEGATION -->`. The shared `AGENTS.md` block also has the existing `tokenmiser:begin` and `tokenmiser:end` delimiters. Both destinations use the same anchor. Do not add these comments manually; the installer writes them. An orphaned marker/anchor or verbatim current-release rule is refused; ordinary custom delegation and review policies are preserved. Ownership still requires the exact release manifest and rendered bytes. Review semantic policy overlaps separately.

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

See [read-only shell](readonly-shell.md) for v1.5.7.2 profile configuration, policy observations and current qualification limitations.
