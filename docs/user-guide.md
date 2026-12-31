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

`check` exits 1 while Task-Clerk is selected and the `taskmaster` skill or command is missing ([what the installer sets up](operator-setup.md#what-the-installer-sets-up)); `check --no-taskmaster` checks TokenMiser's files only.

`--update-agents-md` is opt-in: it appends a marked block to a physical root `AGENTS.md` (creates it if absent). Claude Code does not automatically load every provider's `AGENTS.md`; check `/memory` and real nested agent behaviour. If your harness does not load it, prefer `--claude-rule` (default on a fresh installation). Do not duplicate the managed instructions in both locations; no automatic import or `CLAUDE.md` edits. Restart the session. `/agents` and `/tasks` show configured/active agents; `/mcp` checks server registration. The `/tokenmiser install ...` skill is explicit user invocation and should preview then apply only on authorisation. A folder outside skill discovery must be invoked by script, not slash command.

## Agent selection and installation dependencies

<!-- A test reads this table: tests/test_documentation_sync.py -->

| Group | Definition(s) | Automatically added groups |
| --- | --- | --- |
| investigator | Investigator | None |
| engineer | Engineer, Engineer-Advanced | Investigator, Diagnostics |
| diagnostics | Diagnostics, Diagnostics-Advanced | Investigator |
| reviewer | Reviewer, Reviewer-Advanced | Investigator |
| documentarian | Documentarian | Investigator |
| task-clerk | Task-Clerk | None |
| tasks | Coordinator, Create-Plan, Build-Plan | Investigator, Diagnostics, Engineer, Reviewer, Documentarian, Task-Clerk |

`--agents all` or no selection on a fresh harness installs twelve definitions in seven groups. `--agents reviewer documentarian` installs Investigator, both Reviewer tiers and Documentarian. Re-running without selection retains the dependency-closed current set. An upgrade never adds the `tasks` group unless `--agents` names `tasks` or `all`. The `tasks` group is the [planning and task workflow](task-workflow.md); its agents need Opus 5.6 and a working task backend. Selection is the entire desired set, not additive; e.g. `--agents reviewer` after a full install removes owned unchanged Engineer tiers, Diagnostics tiers, Documentarian, Task Clerk and the `tasks` agents. An unavailable agent never waives mandatory review/testing policy. Always preview narrowing. Individual advanced tiers cannot be installed separately; their selection remains parent-controlled at runtime. Spawn rights follow what is installed: when a child a role may spawn is not installed, the role asks its requester. An `engineer` installation (Investigator and Diagnostics) therefore sends Reviewer, Documentarian and Task Clerk requests back to the requester. See [spawn rights](specialist-routing.md#spawn-rights).

## Natural-language management

Use `/tokenmiser` in a loaded Claude Code session; see [management guide](management.md) for examples and the exact command mapping. Single-agent installation is additive. Repository collection discovery is read-only; explicitly approve the discovered paths before registration or indexing. Host CBM provisioning is separately authorised, with trusted native integration by default and strict certification only in opt-in hardened mode. Delegate task retrieval/extraction to the installed Task Clerk; use [Task Clerk](task-clerk.md) for its lossless handback and tool configuration. Fresh installs inherit the host tool pool across all roles with role-specific native exclusions; MCP and Task-Clerk profiles remain independent. All skills remain unrestricted on demand. `--native-only` excludes direct MCP for code/document roles; `--no-task-tools` separately clears exact task backend selection. See [extension policy](extensions.md).

## CLI reference

All harness operations accept `--target PATH` (an existing authorised harness directory; default cwd only outside source/provider directories). An implicit cwd inside the source package or `.agents`/`.claude` is refused; new installs into the source package are also refused even with explicit target. Always pass the harness root when invoking from a skill. Changes through shared aliases warn about physical directories and possible separate Git repositories/submodules. See [operator setup](operator-setup.md). Filesystem root, home itself and a symlink target are refused. The supported linked layout requires physical `.claude` and `.agents` parents, with exact relative or absolute aliases for agents and skills. No arbitrary/chained/broken links or links to managed files. A physical root `AGENTS.md` is required if present for conflict inspection; linked/shared instruction documents must be resolved separately by the operator. The installer does not discover global or plugin definitions; inspect actual loaded names with `/agents`.

<!-- A test reads this table: tests/test_documentation_sync.py -->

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
| `upgrade` / `--backup-dir PATH` | Verify the installed predecessor (snapshot or manifest path) and update in place; `--backup-dir` creates a private recovery bundle, required with `--ignore-hashes` and for an AGENTS.md block on paths 2 and 3. See [in-place upgrade](#in-place-upgrade-preferred) |
| `upgrade --ignore-hashes` | Needs `--backup-dir`. Skip checksum verification and overwrite edited or missing managed files, printing each one. See [in-place upgrade](#in-place-upgrade-preferred) |
| `rollback --backup-dir PATH` | Restore the recorded previous managed state from a recovery bundle; supports `--dry-run` |
| `--task-mcp-servers NAME ...` | Replace independent named Task-Clerk server selectors |
| `--add-mcp-servers` / `--remove-mcp-servers NAME ...` | Incremental named code-role selection |
| `--add-task-mcp-servers` / `--remove-task-mcp-servers NAME ...` | Incremental named Task-Clerk selection |
| `--legacy-inherit-task-mcp` / `--all-task-mcp-servers` | Alias for `--inherit-task-mcp` / experimental global selector |
| `install --dry-run` | Print exact file actions and resolved selection without writing |
| `--no-taskmaster` | Leave the `taskmaster` skill and command alone: no submodule clone, skill copy, removal or command install. `TOKENMISER_NO_TASKMASTER=1` (no other value) does the same; see [what the installer sets up](operator-setup.md#what-the-installer-sets-up) |
| `--install-cbm` | `install` or `check` only. Download the pinned CBM release (network), verify it, install it to `~/.local/bin`, add an absent `.mcp.json` entry and the `.codebase-memory` set-up files, and turn CBM's web UI off; `check` and `--dry-run` download and write nothing; `uninstall` leaves all of it. See [pinned download](cbm-installation.md#optional-pinned-download-with-the-installer) |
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

Inheritance/subset/native/all options are mutually exclusive. `permissions` accepts server/query overrides, not selection/turn/rule/dry-run flags. `uninstall` accepts target and dry-run only. `check` is already read-only. Exit 0 means successful operation/static exact match; check exit 1 means pending/missing state; `install --install-cbm` exit 1 means the TokenMiser files were applied but the CBM step is incomplete; exit 2 means invalid input/conflict/error; interrupt exit 130. A dry-run is not a guarantee that later application will succeed if files change. Never use a modified manifest to force a change.

## Managed layout

```text
harness/
├── AGENTS.md                         # optional managed block; existing content retained
├── .agents/agents/                   # if using the exact supported alias
├── .agents/skills/tokenmiser/         # installer source, placed by operator
└── .claude/
    ├── agents/                       # physical or supported alias; twelve names on full install
    ├── skills/                       # physical or supported alias
    │   ├── investigate/SKILL.md
    │   ├── investigate-codebase/SKILL.md
    │   └── tokenmiser-tasks/SKILL.md  # tasks group only, with its references
    ├── rules/tokenmiser-delegation.md # only if not using AGENTS.md
    ├── tokenmiser/
    │   ├── corpus.py
    │   ├── plan_tool.py               # tasks group only
    │   └── verify_evidence.py
    └── tokenmiser-install.json
```

Installer source and existing unit-of-work agents are not managed outputs. Harness lifecycle never changes global configuration, `.mcp.json`, settings, hooks, indexes, dependencies or Beads state, with two exceptions. When Task-Clerk is selected it may clone the `taskmaster` submodule and run taskmaster's own per-user installer, and it keeps a separate record of the skill copy ([what the installer sets up](operator-setup.md#what-the-installer-sets-up)). With the explicit `--install-cbm` option it installs CBM in `~/.local/bin`, adds an absent entry to the target's `.mcp.json`, creates absent files in `.codebase-memory` and sets CBM's `ui_enabled` to false ([pinned download](cbm-installation.md#optional-pinned-download-with-the-installer)). Separate explicit `global-search --allow-global-search` can merge user-global search approval; see [extension policy](extensions.md#optional-user-global-search-approval). The manifest binds layout, role closure, inheritance mode, optional selected query tools, cap and file hashes to this release; it is not a cryptographic trust anchor. Retain the unmodified release installer to uninstall it. Use explicit `upgrade` for earlier installations (see [in-place upgrade](#in-place-upgrade-preferred)); otherwise the exact owning installer and clean replacement are required. Back up unrelated and modified files; the installer deliberately refuses drift rather than adopting it.

## MCP and LSP

Inspect `claude mcp list` and `/mcp`; ensure server is trusted, indexes are correct and server-side authorisation covers only intended projects. See [MCP guide](codebase-memory-mcp.md). All agents can invoke host-available skills on demand; inherited MCP selectors require target-client validation. Targeted queries avoid delegation overhead; optional explicit selection remains available. See [extension policy](extensions.md). `permissions` prints a fragment for explicit review; merge only authorised entries with existing settings, do not replace deny/ask policies. Approvals are session-wide and not revoked by uninstall. LSP is optional and language-specific, requires a configured active server and correct checkout. Fallback to native source search; no auto-installation.

## Routine usage examples

Use the existing main agent with an explicit named delegation and objective. [Specialist routing](specialist-routing.md) distinguishes independent verification from executable checks, factual discovery and routine local validation. Do not substitute generic agents for the responsible specialist. The following prompts are templates, not commands executed by this documentation:

- Investigator: `/investigate Trace all authorisation call paths in repos/demo, targeted coverage, include exact code ranges, counterevidence and trust boundaries.` For exhaustive KB reviews supply exact authorised roots, suffixes, exclusions and stable inventory; see [large-file investigation](investigator.md) and [corpus planner](corpus-planner.md).
- Engineer: `Use Engineer to implement the approved validation change in the specified checkout. Write only the assigned paths. Preserve the security invariant and run the tests the criteria call for.` Provide original requirements, exclusive ownership and baseline; Engineer delegates independent testing for substantive changes.
- Diagnostics: `Use Diagnostics to independently test the approved tenant isolation and conservation requirements. Only modify tests/..., run the test commands the criteria call for; report product defects separately.` If unresolved, requester decides whether Diagnostics-Advanced is warranted.
- Reviewer: `Use Reviewer against the original requirement IDs, verified complete diff including untracked files, current source and actual test results; report blocking findings and limitations.` Scoped read-only shell/static analysis, no writes or test execution; only direct bounded Investigator discovery and Task-Clerk task retrieval, with parent fallback. Parent supplies further evidence. Use Reviewer-Advanced only for authorised high-risk/model-limited work.
- Documentarian: `Use Documentarian to update docs/usage.md from approved changes; keep normative requirements and executable sections unchanged, provide source references and unrun checks.` Scoped shell for documentation generation/validation; delegation only to Investigator, Reviewer (self-commissioned review under the safeguards) and Task-Clerk where installed. Parent independently verifies required checks and acceptance.

## Planning and task workflow

Install the `tasks` group only if you want TokenMiser to plan a multi-stage objective, track it as tickets and run it stage by stage. It adds Coordinator, Create-Plan and Build-Plan, a plan helper and the `tokenmiser-tasks` skill, and it needs a task backend that Task-Clerk can reach. The workflow asks you once before it starts, and it needs your approval of the plan and of the import preview before it creates anything. The workflow has had two disposable live trials on 2026-12-30, which are not qualification; see [runtime validation](runtime-validation.md#2026-12-30-live-trials), [task workflow](task-workflow.md), [operator setup](operator-setup.md#planning-and-task-workflow-tasks-group) and [limitations](limitations.md).

## Handoff, review and incident handling

A good handoff is self-contained, proportionate and scoped: objective, measurable acceptance criteria, authorised roots/baseline, explicit read/write/command scope, existing changes/ownership, relevant source/LSP evidence, dependencies, business/security rules and invariants, expected outputs and validation. Never assume inherited conversation. Unknown facts are unknown, not guesses. Parent retains independent acceptance and verifies actual diffs/tests; a successful sub-agent result is not approval. Keep assignments independent and avoid overlapping edits. For broad or exhaustive investigations partition into bounded file/line ranges, reconcile findings and verify actual tool trace coverage, not just the model's ledger. For failures, distinguish product/test faults from runtime, delegation, permission, environment, or requirement faults. Record minimal redacted reproduction and raise material recovered or unresolved incidents per [incident guidance](agent-diagnostics.md). Parent authorises persistence; no automatic issue tracking or telemetry.

## Clean replacement and recovery

### In-place upgrade (preferred)

`upgrade` replaces the managed files of an installed harness with the files of the release you run. It verifies the installed files before it plans any change, then plans the same change set as `install`. Run the new release's `scripts/install.py upgrade`, or `scripts/upgrade.py`, which accepts the same options and always needs `--target`. Other `install.py` options pass through unchanged. A harness without an ownership manifest (`.claude/tokenmiser-install.json`) is not upgraded: the command stops and points to `install`. An older `investigator` installation is refused and must be uninstalled with its own installer first.

The verification path depends on the recorded version:

| Path | Used when | What must match | Notice printed |
| --- | --- | --- | --- |
| 1. Snapshot | The recorded version has a registered release snapshot, including this release | Every managed file, and the AGENTS.md block if used, must equal the bytes that the snapshot renders. The snapshot ZIP's SHA-256 is checked before its code runs. | None |
| 2. Manifest | Any version without a registered snapshot, whatever its manifest shape | Every listed file must match the SHA-256 recorded in the installation's own manifest | Release verification was not possible. The match shows that a file is unchanged since installation, not that it is genuine. |
| 3. `--ignore-hashes` | Given explicitly, with `--backup-dir` | Nothing is compared. Path, ownership and layout checks still apply. | No checksum comparison was made. |

Registered snapshots cover v1.5.5, v1.5.6-RC1, v1.5.6 Final, v1.5.7-RC1, v1.5.7 Final, the runtime-harness revision 5 predecessor (1.5.7-RC1-runtime-harness-revision5), v1.5.7.1-RC1, v1.5.7.1, v1.5.7.2, v1.5.7.3, v1.5.7.5, v1.5.8-RC1 to v1.5.8-RC6, the two 1.6-Beta1 states (1.6-Beta1-db637f2, the first, and 1.6-Beta1, the final), and v1.6-RC1. Same-version candidates are told apart by their rendered bytes. No 1.5.7.4 snapshot exists, so 1.5.7.4 installations use path 2. The ordinary `install`, `check` and `uninstall` still require exact current ownership.

A failed verification never falls back to a weaker path. It lists each mismatched file, changes nothing and names `--ignore-hashes` as the explicit alternative. An installed version newer than this release is reported as a downgrade. If the two versions cannot be ordered, the notice says so and does not call the change an upgrade or a downgrade. Current-release `upgrade` is idempotent when no changes are requested. A registered version that matches none of its snapshots is refused with a message that says so. A registered snapshot whose ZIP is missing or unreadable is named in the refusal, which asks for the release archive's `compat/` directory or for the explicit `--ignore-hashes` override with `--backup-dir`.

**Notices and recovery.** An upgrade on paths 2 and 3 without `--backup-dir` prints that no recovery bundle exists and that rollback cannot undo it. A snapshot upgrade without `--backup-dir` has the same limit but prints no notice. An upgrade that selects Task-Clerk for a configuration with no recorded task settings prints that Task-Clerk inherits the host's MCP tools without a server allowlist, and names the options that restrict it (`--task-mcp-servers`, `--task-tools` and `--no-task-tools`).

**Agent groups.** A manifest that records no agent groups needs `--agents`, and the groups named must own every listed file. Without `--agents` the recorded groups are kept. As with `install`, `--agents` sets the whole desired set: groups are added only when named, and a narrower set removes owned, unchanged files of the groups it drops. An upgrade therefore adds the `tasks` group, with its agents, helper and skill, only when `--agents` names `tasks` or `all`.

**Knowledge option.** A manifest that records the knowledge option must list every knowledge skill file. Otherwise the upgrade refuses and changes nothing, even with `--ignore-hashes`.

**Configuration on paths 2 and 3.** These paths read the configuration leniently, and each change prints a notice:

- A missing `server`, `turns` or `tools` setting takes `codebase-memory-mcp`, no turn cap and no extra tools.
- Unrecognised settings are dropped.
- For a schema 4 manifest of an unregistered release (other than 1.5.7.4), shell roles that have no recorded shell profile are set to `disabled`. Enable inherited Bash with `install.py shell-profile` only if that is intended.

**AGENTS.md block on paths 2 and 3.** The block text cannot be verified without a snapshot, so these paths require `--backup-dir` and check only its structure: valid metadata, exactly one begin marker, one end marker and one anchor, each on its own line and in that order, with the recorded separator. The whole region is replaced by this release's block, and the old block is printed (with control characters escaped) and kept unchanged in the recovery bundle. Edits between the markers cannot be detected. A structural failure refuses the upgrade, even with `--ignore-hashes`.

Block-based installations of 1.0.1 and 1.1.0 have no anchor. The anchor line was added in 1.1.1, and this check requires exactly one anchor. Neither release's rendered block contains it, so such an installation cannot be upgraded in place by this release, even with `--ignore-hashes` and `--backup-dir`. See [other releases or drift](#other-releases-or-drift).

**`--ignore-hashes`.** This flag needs `--backup-dir` and is valid only with `upgrade`. It skips the checksum comparison, the modified-managed-file check and the check that the predecessor did not change during planning. It overwrites what it cannot verify:

- an edited managed file is replaced by this release's bytes;
- a missing managed file is recreated;
- an edited managed file that this release no longer renders is deleted;
- the AGENTS.md block, if used, is replaced as a whole.

Each overwrite is printed, and the recovery bundle keeps the old bytes. The bundle is the only way to recover local edits. The flag does not bypass: paths outside the managed set or outside the selection that the old manifest records, unowned destination files, symlink, hard-link and layout checks, the workspace lock, an active guarded shell, the AGENTS.md structure check, or the integrity, privacy and ownership checks on the recovery file. Preview it with a dry run first, which prints each overwrite before anything is written.

1. Close active sessions and pause cooperating writers. Retain the exact old source and back up unrelated files separately. Extract the new release into a separate trusted location. Set `HARNESS` and `NEW` to their actual absolute paths. Deactivate any guarded shell first, with `shell-profile` from the release that installed it, because the upgrade refuses while `shell_guard` is configured (see [shell profiles](readonly-shell.md)).
2. Choose a **new** recovery directory outside the harness and source, below an existing private, operator-owned parent. It is optional on paths 1 and 2, but required for `--ignore-hashes` and for an AGENTS.md block on paths 2 and 3. A dry-run creates nothing. The bundle holds the original and intended bytes and modes of each changed managed file, including the complete `AGENTS.md` if changed. Treat it as confidential, because it can contain AGENTS.md text; do not commit or upload it. No corpus, graphs, registry or hooks are copied.
3. Preview and apply the same configuration. Omit flags to retain the stored selection, dependency closure, rule destination, knowledge opt-in, turn cap, server/query settings and explicit approval policy.

```bash
mkdir -p -m 700 "$HOME/.local/state/tokenmiser-upgrades"
BACKUP="$HOME/.local/state/tokenmiser-upgrades/$(date -u +%Y%m%dT%H%M%SZ)"
python3 -B "$NEW/scripts/install.py" upgrade --target "$HARNESS" --backup-dir "$BACKUP" --dry-run
python3 -B "$NEW/scripts/install.py" upgrade --target "$HARNESS" --backup-dir "$BACKUP"
python3 -B "$NEW/scripts/install.py" install --target "$HARNESS"  # sets up taskmaster, which upgrade does not
python3 -B "$NEW/scripts/install.py" check --target "$HARNESS"
python3 -B "$NEW/scripts/install.py" list --target "$HARNESS"
python3 -B "$NEW/scripts/capabilities.py" status --target "$HARNESS"
```

The same upgrade can be run through the upgrade entry point, with identical options: `python3 -B "$NEW/scripts/upgrade.py" --target "$HARNESS" --backup-dir "$BACKUP" --dry-run`. Use `--ignore-hashes` only with explicit approval, after reviewing the dry-run output for each overwrite it lists.

Existing selections and MCP settings are retained, so an upgrade does not silently widen an intentionally narrowed configuration. Fresh installations inherit host MCP and skills across all twelve definitions. To adopt those defaults on an existing full installation, add `--inherit-mcp --inherit-task-mcp` to both upgrade preview and application. Omit `--inherit-task-mcp` if Task-Clerk is not selected. No server list is necessary. The named and exact profiles remain available. See [MCP diagnosis](extensions.md#diagnose-and-correct-task-backend-access). Review every migration notice: old implicit approval and previously dormant exact task selections may differ from modern profiles; verify the actual proposed configuration. Existing knowledge opt-in is retained without re-admitting the registry; verify its operational state separately. Newly enabling knowledge still checks prerequisites.

4. Replace the management skill source separately at its intended location after successful validation. Do not copy on top of an active source tree; keep the old package available. Recorder hooks are separately owned and contain script paths. If the physical recorder path and recorder implementation remain identical, the agent upgrade requires no hook changes. If either changes, use the old recorder to disable and the new recorder to re-enable on approval, preserving its capture/retention/export policy and data. Do not delete old source while hooks still reference it. Restart Claude Code and perform the [capability checks](capability-validation.md). Static matching is not runtime acceptance.

### Rollback and interrupted upgrade

Use the new release installer and the same recovery bundle:

```bash
python3 -B "$NEW/scripts/install.py" rollback --target "$HARNESS" --backup-dir "$BACKUP" --dry-run
python3 -B "$NEW/scripts/install.py" rollback --target "$HARNESS" --backup-dir "$BACKUP"
```

Rollback accepts a bundle only for the harness identity and layout it recorded. In every case each file must equal its recorded original or intended bytes and mode, including after a partial application. Otherwise rollback refuses. Beyond that the two verification kinds differ:

- A snapshot-verified upgrade re-renders the forward transition with the trusted snapshot. The bundle is accepted only if its recorded bytes reproduce that transition exactly.
- A manifest or `--ignore-hashes` upgrade cannot be re-rendered, because the old release is not run. The recovery file's integrity hash is unkeyed, so for these bundles the private directory is the only protection. Keep it private.

Format 2 bundles record their verification kind and the directories the upgrade created (`created_directories`). Rollback removes each listed directory that is empty, deepest first, and prints `REMOVE:` for each one it removes. A dry run prints `REMOVE DIRECTORY IF EMPTY: <directory>/` for each listed directory that exists, and changes nothing; if the bundle lists no directory, it prints none. Only ancestors of recorded files are accepted, and removal never follows a symbolic link. The record's hash is unkeyed, so whoever can rewrite a bundle can list any empty directory above a managed path (for example `.claude/agents`) for removal; keep the bundle private. A bundle restores only with the release that wrote it: rollback refuses one whose destination release differs, so older releases' bundles are not promised to restore with this one. Unrelated edits, foreign ownership, changed aliases, altered managed bytes or an edited recorded file such as `AGENTS.md` cause refusal, with nothing changed. The old manifest is restored last; use its owning release for subsequent checks. Recovery does not revert the separately replaced management source or subsystems. The bundle is retained for review. No automatic crash recovery, multi-file ACID guarantee, ACL/xattr restoration or repair of arbitrary power-loss damage; the harness must remain idle. If no bundle was requested, caught errors use in-memory rollback, not durable recovery.

### Other releases or drift

An earlier release without a snapshot is upgraded through path 2 when its manifest and listed files pass the checks above. Block-based installations of 1.0.1 and 1.1.0 do not pass the AGENTS.md check described above, so this release cannot upgrade them in place. Releases older than 1.5.5 have no snapshot. If path 2 refuses an installation, use the exact owning installer to check and preview uninstall, back up existing configuration, and reconstruct the desired configuration deliberately before a clean installation. If ownership or files have drifted, reconcile against the original authoritative bytes before proceeding. Do not delete or edit the manifest, adopt unmanaged files, or use `--ignore-hashes` to repair drift without an explicit decision made after reviewing the dry-run. Separate recorder, CBM and knowledge data remain untouched. See [troubleshooting](troubleshooting.md).

The upgrade flow is summarised below.

```mermaid
flowchart TD
    A["Read installed ownership manifest"] --> B{"Manifest present?"}
    B -->|No| S["Stop: use install"]
    B -->|Yes| C{"--ignore-hashes given?"}
    C -->|Yes| P3["Path 3: no checksum or snapshot check"]
    C -->|No| D{"Registered snapshot or current release?"}
    D -->|Yes| P1["Path 1: snapshot renders must match byte for byte"]
    D -->|No| P2["Path 2: listed files must match manifest checksums"]
    P1 -->|Mismatch| R["Refuse: list mismatches, change nothing, name the flag"]
    P2 -->|Mismatch| R
    P1 -->|Match| Q["Plan changes and print notices"]
    P2 -->|Match| Q
    P3 --> Q
    Q -->|Dry run| N["Print plan, write nothing"]
    Q -->|Apply| W["Write recovery bundle if requested, then apply"]
```

## Uninstall and recovery

From the same harness with the same release source:

```bash
python3 -B "$INSTALLER" uninstall --target "$HARNESS" --dry-run
python3 -B "$INSTALLER" uninstall --target "$HARNESS"
```

This does not remove the installer skill itself, existing permissions, indexes or the per-user `taskmaster` command; it removes the unchanged files of the `taskmaster` skill copy that TokenMiser installed. Restart Claude Code and inspect active definitions. For modified managed state, layout drift, interrupted writes or foreign ownership, follow [troubleshooting](troubleshooting.md); do not delete the manifest or use recursive removal. Empty managed parent directories may remain. Supported in-place upgrades are separate from uninstall.

## Optional host CBM integration

Use the separate [CBM installation guide](cbm-installation.md); normal project installation never changes host configuration (only the explicit `--install-cbm` option installs the binary, adds a `.mcp.json` entry and changes CBM's web UI setting). Native acceptance is not yet complete. Preserve existing version and cache, no takeover or automatic upgrade.

## Managed delegation anchor (v1.1.1)

The generated delegation section contains the searchable comment `<!-- TOKENMISER — AGENT DELEGATION -->`. The shared `AGENTS.md` block also has the existing `tokenmiser:begin` and `tokenmiser:end` delimiters. Both destinations use the same anchor. Do not add these comments manually; the installer writes them. An orphaned marker/anchor or verbatim current-release rule is refused; ordinary custom delegation and review policies are preserved. Ownership still requires the exact release manifest and rendered bytes. Review semantic policy overlaps separately.

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

See [read-only shell](readonly-shell.md) for v1.6-RC2 profile configuration, policy observations and current qualification limitations.
