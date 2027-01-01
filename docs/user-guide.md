# User guide — TokenMiser

[Home](../README.md) · [Maintenance](maintenance.md) · [Troubleshooting](troubleshooting.md)

TokenMiser adds named specialist agents to your existing harness. It does not replace your primary agent, orchestrator, unit-of-work agents, Beads, model configuration, or runtime. It is intended for a Linux Claude Code host; Windows clients connected through Remote SSH can use the Linux host installer. Native Windows is not supported by the POSIX filesystem operations and lock. Python 3.9+ is required. The installer is standard-library-only; optional managed OKF content operations require local PyYAML and ruamel.yaml. A sufficiently recent Claude Code client/provider must expose the named models and configured tools. The installer neither calls Claude nor verifies its availability; use [live acceptance](runtime-validation.md).

## First installation

Extract the intended versioned TokenMiser ZIP into a staging location and inspect the files. If installing the installer itself as a project skill, copy the extracted `tokenmiser/` directory to `.agents/skills/tokenmiser/` in a shared harness (or `.claude/skills/tokenmiser/` in a physical Claude-only harness). Do not overwrite a directory of the same name without reviewing its contents. The install script may instead live anywhere outside the harness; it uses the script's own template directory and the explicit target (cwd default outside source/provider directories; prefer explicit `--target`), not the installer's location. No `pip install` or sudo is needed, and TokenMiser's own files need no network. A default install also uses Git, the network and SSH for the `git-workflow` and `taskmaster` submodules, needs Python 3.12+ and `uv` for the `taskmaster` command and writes to `~/.local` (the command and runtime, and `bd` and Dolt if you agree to download them); `--no-taskmaster --no-git-workflow` leaves all of that out. If opting into managed knowledge, use the interpreter with its required local dependencies.

```bash
cd ~/Work/projects/harness
HARNESS="$(pwd -P)"
INSTALLER="$HARNESS/.agents/skills/tokenmiser/scripts/install.py"
python3 -B "$INSTALLER" --version
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --claude-rule --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --claude-rule
python3 -B "$INSTALLER" check --target "$HARNESS"
```

`check` exits 1 while the `git-workflows` skill is missing or differs ([the git-workflows skill](operator-setup.md#git-workflows-skill)), or while Task-Clerk is selected and the `taskmaster` skill or command is missing ([what the installer sets up](operator-setup.md#what-the-installer-sets-up)); `check --no-taskmaster --no-git-workflow` checks TokenMiser's files only.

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
| `install` | Create or reconcile exact current-release owned state; on an older installation, upgrade it first. Omitted action defaults to install |
| `upgrade` / `--backup-dir PATH` | Check the installed files against their manifest and update in place; `--backup-dir` creates a private recovery bundle, required with `--ignore-hashes` and for an AGENTS.md block that differs from this release's. `install` accepts it when it upgrades. See [in-place upgrade](#in-place-upgrade-preferred) |
| `upgrade --ignore-hashes` | Needs `--backup-dir`. Skip checksum verification and overwrite edited or missing managed files, printing each one. See [in-place upgrade](#in-place-upgrade-preferred) |
| `rollback --backup-dir PATH` | Restore the recorded previous managed state from a recovery bundle; supports `--dry-run` |
| `--task-mcp-servers NAME ...` | Replace independent named Task-Clerk server selectors |
| `--add-mcp-servers` / `--remove-mcp-servers NAME ...` | Incremental named code-role selection |
| `--add-task-mcp-servers` / `--remove-task-mcp-servers NAME ...` | Incremental named Task-Clerk selection |
| `--legacy-inherit-task-mcp` / `--all-task-mcp-servers` | Alias for `--inherit-task-mcp` / experimental global selector |
| `install --dry-run` | Print exact file actions and resolved selection without writing |
| `--no-taskmaster` | Leave the `taskmaster` skill and command alone: no `bd` or Dolt download, submodule clone, skill copy, removal or command install. `TOKENMISER_NO_TASKMASTER=1` (no other value) does the same; see [what the installer sets up](operator-setup.md#what-the-installer-sets-up) |
| `--no-git-workflow` | Leave the `git-workflows` skill alone: no submodule clone, skill copy or removal. `TOKENMISER_NO_GIT_WORKFLOW=1` (no other value) does the same; see [the git-workflows skill](operator-setup.md#git-workflows-skill) |
| `--install-tools` | `install` or `add` only. Download a missing `bd` or Dolt without the `[Y]/n` question. Without it, a terminal is asked first and a non-interactive run downloads nothing. Usage metrics of a downloaded tool are [turned off for your user](operator-setup.md#usage-metrics-of-bd-and-dolt). See [bd and Dolt](operator-setup.md#bd-and-dolt) |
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

Inheritance/subset/native/all options are mutually exclusive. `permissions` accepts server/query overrides, not selection/turn/rule/dry-run flags. `uninstall` accepts target and dry-run only. `check` is already read-only. Exit 0 means successful operation/static exact match; `install` also exits 0 when its `taskmaster` or `git-workflows` step is incomplete, so read the `WARNING` lines; check exit 1 means pending/missing state; `install --install-cbm` exit 1 means the TokenMiser files were applied but the CBM step is incomplete; exit 2 means invalid input/conflict/error; interrupt exit 130. A dry-run is not a guarantee that later application will succeed if files change. Never use a modified manifest to force a change.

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
    │   ├── git-workflows/              # copied from the submodule, with its own record
    │   └── tokenmiser-tasks/SKILL.md  # tasks group only, with its references
    ├── rules/tokenmiser-delegation.md # only if not using AGENTS.md
    ├── tokenmiser/
    │   ├── corpus.py
    │   ├── plan_tool.py               # tasks group only
    │   └── verify_evidence.py
    └── tokenmiser-install.json
```

Installer source and existing unit-of-work agents are not managed outputs. Harness lifecycle never changes global configuration, `.mcp.json`, settings, hooks, indexes, dependencies or Beads state, with these exceptions. `install` may clone the `git-workflow` submodule, and it keeps a separate record of that skill copy ([the git-workflows skill](operator-setup.md#git-workflows-skill)). When Task-Clerk is selected it may, after asking or with `--install-tools`, install a missing `bd` or Dolt in `~/.local/bin` and turn its usage metrics off in your home directory ([bd and Dolt](operator-setup.md#bd-and-dolt)), clone the `taskmaster` submodule and run taskmaster's own per-user installer, and it keeps a separate record of the skill copy ([what the installer sets up](operator-setup.md#what-the-installer-sets-up)). With the explicit `--install-cbm` option it installs CBM in `~/.local/bin`, adds an absent entry to the target's `.mcp.json`, creates absent files in `.codebase-memory` and sets CBM's `ui_enabled` to false ([pinned download](cbm-installation.md#optional-pinned-download-with-the-installer)). Separate explicit `global-search --allow-global-search` can merge user-global search approval; see [extension policy](extensions.md#optional-user-global-search-approval). The manifest binds layout, role closure, inheritance mode, optional selected query tools, cap and file hashes to this release; it is not a cryptographic trust anchor. Retain the unmodified release installer to uninstall it. `install` upgrades an earlier installation itself (see [in-place upgrade](#in-place-upgrade-preferred)); where it refuses, the exact owning installer and clean replacement are required. Back up unrelated and modified files; the installer deliberately refuses drift rather than adopting it.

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

Run the new release's `install` over an older installation: it upgrades the managed files, then applies the flags you gave, including `--install-cbm` and the [`taskmaster` set-up](operator-setup.md#what-the-installer-sets-up). `upgrade` does the same upgrade without setting up `taskmaster`; `scripts/upgrade.py` is the same action and always needs `--target`. Both verify the installed files before planning any change, and `--dry-run` previews the whole run and writes nothing.

| Installed version | `install` | `upgrade` |
| --- | --- | --- |
| Older than this release | Upgrades, then carries on | Upgrades |
| This release | Ordinary `install`, which requires the files this release renders | Upgrades to the same release |
| Newer, or not comparable | Refuses and prints the `upgrade` command | Replaces it and says it is a downgrade, or that the versions cannot be ordered |

`check`, `list`, `permissions`, `add`, `remove`, `shell-profile` and `uninstall` refuse an installation of any other release, name the installed version and print the command to run. A harness without an ownership manifest (`.claude/tokenmiser-install.json`) is not upgraded: `upgrade` stops and points to `install`. An older `investigator` installation is refused and must be uninstalled with its own installer first.

**What is verified.** The installation's own manifest is the only record of what was installed: every managed file it lists must match the SHA-256 recorded there. This detects accidental edits only. Whoever can rewrite a file can rewrite its checksum, so a match does not show that the files are genuine or that any release produced them. No earlier release's code or files are shipped or run.

| Mode | What must match | Printed |
| --- | --- | --- |
| Default | Every listed file must match the SHA-256 in the installation's manifest | A notice that only accidental edits are detected |
| `upgrade --ignore-hashes`, with `--backup-dir` | Nothing is compared. Path, ownership and layout checks still apply. | A warning that no checksum comparison was made |

A failed check lists each edited or missing file, changes nothing and prints the `--ignore-hashes` command as the explicit alternative.

**Notices and recovery.** Without `--backup-dir` the upgrade prints that no backup is made and that rollback cannot undo it. An upgrade that selects Task-Clerk for a configuration with no recorded task settings prints that Task-Clerk inherits the host's MCP tools without a server allowlist, and names the options that restrict it (`--task-mcp-servers`, `--task-tools` and `--no-task-tools`).

**Agent groups.** A manifest that records no agent groups needs `--agents`, and the groups named must own every listed file. Without `--agents` the recorded groups are kept. As with any `install`, `--agents` sets the whole desired set: groups are added only when named, and a narrower set removes owned, unchanged files of the groups it drops. An upgrade therefore adds the `tasks` group, with its agents, helper and skill, only when `--agents` names `tasks` or `all`.

**Knowledge option.** A manifest that records the knowledge option must list every knowledge skill file. Otherwise the upgrade refuses and changes nothing, even with `--ignore-hashes`.

**Configuration.** Recorded settings are kept, and each change prints a notice. The rules depend only on the manifest's version string:

- A missing `server`, `turns` or `tools` setting takes `codebase-memory-mcp`, no turn cap and no extra tools.
- Unrecognised settings are dropped.
- 1.5.5 and 1.5.6: an explicit selection without task settings keeps no Task-Clerk MCP tools.
- 1.5.5 to 1.5.8 and 1.5.7.1: unrecorded Investigator, Reviewer and Documentarian shell profiles become inherited Bash. Up to 1.5.7.3 the same applies to Task-Clerk.
- 1.5.7.4, 1.5.7.5, 1.6-Beta1, 1.6-RC1 and 1.6-RC2 need no shell change. 1.6-Beta1, 1.6-RC1 and 1.6-RC2 also print none of the release notices.
- A version that is not named in this list, with a schema 4 manifest, is unknown: shell roles without a recorded profile are set to `disabled`. Enable inherited Bash with `install.py shell-profile` only if that is intended. An unknown version with an older manifest shape is treated as older than every release named here.

**AGENTS.md block.** The manifest does not record the block's text. An upgrade first checks its structure: valid metadata, exactly one begin marker, one end marker and one anchor, each on its own line and in that order, with the recorded separator. A structural failure refuses the upgrade, even with `--ignore-hashes`. It then compares the block with what the running installer renders for the installed agent groups:

| Block | Upgrade, or `install` over an older release |
| --- | --- |
| Equals this release's rendering | No extra requirement. |
| Differs, and the installed version is this release | Refused, because the block was edited. Restore it, or use `upgrade --ignore-hashes` with `--backup-dir`. |
| Differs, and another release is installed | Requires `--backup-dir`. It cannot be told whether the block was edited or only written by that release. |

A differing block that is replaced or removed is printed first (with control characters escaped) and kept unchanged in the recovery bundle. Review it for local edits.

Block-based installations of 1.0.1 and 1.1.0 have no anchor. The anchor line was added in 1.1.1, and this check requires exactly one anchor. Neither release's rendered block contains it, so such an installation cannot be upgraded in place by this release, even with `--ignore-hashes` and `--backup-dir`. See [other releases or drift](#other-releases-or-drift).

**`--ignore-hashes`.** This flag needs `--backup-dir` and is valid only with `upgrade`. It skips the checksum comparison, the modified-managed-file check, the edited-block refusal and the check that the predecessor did not change during planning. It overwrites what it cannot verify:

- an edited managed file is replaced by this release's bytes;
- a missing managed file is recreated;
- an edited managed file that this release no longer renders is deleted;
- the AGENTS.md block, if used, is replaced as a whole.

Each overwrite is printed, and the recovery bundle keeps the old bytes. The bundle is the only way to recover local edits. The flag does not bypass: paths outside the managed set or outside the selection that the old manifest records, unowned destination files, symlink, hard-link and layout checks, the workspace lock, an active guarded shell, the AGENTS.md structure check, or the integrity, privacy and ownership checks on the recovery file. Preview it with a dry run first, which prints each overwrite before anything is written.

1. Close active sessions and pause cooperating writers. Retain the exact old source and back up unrelated files separately. Extract the new release into a separate trusted location. Set `HARNESS` and `NEW` to their actual absolute paths. Deactivate any guarded shell first, with `shell-profile` from the release that installed it, because the upgrade refuses while `shell_guard` is configured (see [shell profiles](readonly-shell.md)).
2. Choose a **new** recovery directory outside the harness and source, below an existing private, operator-owned parent. It is optional, but required for `--ignore-hashes` and for an AGENTS.md block that differs from this release's. A dry-run creates nothing. The bundle holds the original and intended bytes and modes of each changed managed file, including the complete `AGENTS.md` if changed. Treat it as confidential, because it can contain AGENTS.md text; do not commit or upload it. No corpus, graphs, registry or hooks are copied, and nothing that the `taskmaster` or CBM steps write.
3. Preview and apply the same configuration. Omit flags to retain the stored selection, dependency closure, rule destination, knowledge opt-in, turn cap, server/query settings and explicit approval policy.

```bash
mkdir -p -m 700 "$HOME/.local/state/tokenmiser-upgrades"
BACKUP="$HOME/.local/state/tokenmiser-upgrades/$(date -u +%Y%m%dT%H%M%SZ)"
python3 -B "$NEW/scripts/install.py" install --target "$HARNESS" --backup-dir "$BACKUP" --dry-run
python3 -B "$NEW/scripts/install.py" install --target "$HARNESS" --backup-dir "$BACKUP"
python3 -B "$NEW/scripts/install.py" check --target "$HARNESS"
python3 -B "$NEW/scripts/install.py" list --target "$HARNESS"
python3 -B "$NEW/scripts/capabilities.py" status --target "$HARNESS"
```

`--backup-dir` is accepted by `install` only while it has an older installation to upgrade. To upgrade without the `taskmaster` step, use `upgrade` in place of `install`, or `python3 -B "$NEW/scripts/upgrade.py" --target "$HARNESS" --backup-dir "$BACKUP" --dry-run`. Use `--ignore-hashes` only with explicit approval, after reviewing the dry-run output for each overwrite it lists.

Existing selections and MCP settings are retained, so an upgrade does not silently widen an intentionally narrowed configuration. Fresh installations inherit host MCP and skills across all twelve definitions. To adopt those defaults on an existing full installation, add `--inherit-mcp --inherit-task-mcp` to both preview and application. Omit `--inherit-task-mcp` if Task-Clerk is not selected. No server list is necessary. The named and exact profiles remain available. See [MCP diagnosis](extensions.md#diagnose-and-correct-task-backend-access). Review every migration notice: old implicit approval and previously dormant exact task selections may differ from modern profiles; verify the actual proposed configuration. Existing knowledge opt-in is retained without re-admitting the registry; verify its operational state separately. Newly enabling knowledge still checks prerequisites.

4. Replace the management skill source separately at its intended location after successful validation. Do not copy on top of an active source tree; keep the old package available. Recorder hooks are separately owned and contain script paths. If the physical recorder path and recorder implementation remain identical, the agent upgrade requires no hook changes. If either changes, use the old recorder to disable and the new recorder to re-enable on approval, preserving its capture/retention/export policy and data. Do not delete old source while hooks still reference it. Restart Claude Code and perform the [capability checks](capability-validation.md). Static matching is not runtime acceptance.

### Rollback and interrupted upgrade

Use the new release installer and the same recovery bundle:

```bash
python3 -B "$NEW/scripts/install.py" rollback --target "$HARNESS" --backup-dir "$BACKUP" --dry-run
python3 -B "$NEW/scripts/install.py" rollback --target "$HARNESS" --backup-dir "$BACKUP"
```

Rollback accepts a bundle only for the harness identity and layout it recorded. Each file must equal its recorded original or intended bytes and mode, including after a partial application; otherwise rollback refuses. The old release is not run, so nothing re-creates the recorded bytes, and the recovery file's integrity hash is unkeyed: the private directory is the only protection. Keep it private.

Format 2 bundles record their verification kind (`manifest` or `ignore-hashes`) and the directories the upgrade created (`created_directories`). Rollback removes each listed directory that is empty, deepest first, and prints `REMOVE:` for each one it removes. A dry run prints `REMOVE DIRECTORY IF EMPTY: <directory>/` for each listed directory that exists, and changes nothing; if the bundle lists no directory, it prints none. Only ancestors of recorded files are accepted, and removal never follows a symbolic link. Whoever can rewrite a bundle can list any empty directory above a managed path (for example `.claude/agents`) for removal; keep the bundle private. A bundle restores only with the release that wrote it: rollback refuses one whose destination release differs, so older releases' bundles are not promised to restore with this one. Unrelated edits, foreign ownership, changed aliases, altered managed bytes or an edited recorded file such as `AGENTS.md` cause refusal, with nothing changed. The old manifest is restored last; use its owning release for subsequent checks. Recovery does not revert the separately replaced management source or subsystems. The bundle is retained for review. No automatic crash recovery, multi-file ACID guarantee, ACL/xattr restoration or repair of arbitrary power-loss damage; the harness must remain idle. If no bundle was requested, caught errors use in-memory rollback, not durable recovery.

### Other releases or drift

Any earlier release is upgraded when its manifest and listed files pass the checks above. Block-based installations of 1.0.1 and 1.1.0 do not pass the AGENTS.md check described above, so this release cannot upgrade them in place. If an upgrade refuses an installation, use the exact owning installer to check and preview uninstall, back up existing configuration, and reconstruct the desired configuration deliberately before a clean installation. If ownership or files have drifted, reconcile against the original authoritative bytes before proceeding. Do not delete or edit the manifest, adopt unmanaged files, or use `--ignore-hashes` to repair drift without an explicit decision made after reviewing the dry-run. Separate recorder, CBM and knowledge data remain untouched. See [troubleshooting](troubleshooting.md).

The upgrade flow is summarised below.

```mermaid
flowchart TD
    A["Read installed ownership manifest"] --> B{"Manifest present?"}
    B -->|No| S["upgrade stops: use install"]
    B -->|Yes| V{"install over a newer or unorderable version?"}
    V -->|Yes| U["Refuse: print the upgrade command"]
    V -->|No| C{"--ignore-hashes given?"}
    C -->|Yes| Q["Plan changes and print notices"]
    C -->|No| D{"Listed files match manifest checksums?"}
    D -->|No| R["Refuse: list mismatches, change nothing, name the flag"]
    D -->|Yes| Q
    Q -->|Dry run| N["Print plan, write nothing"]
    Q -->|Apply| W["Write recovery bundle if requested, then apply"]
```

## Uninstall and recovery

From the same harness with the same release source:

```bash
python3 -B "$INSTALLER" uninstall --target "$HARNESS" --dry-run
python3 -B "$INSTALLER" uninstall --target "$HARNESS"
```

This does not remove the installer skill itself, existing permissions, indexes, the per-user `taskmaster` command and runtime under `~/.local`, or `bd` and `dolt` in `~/.local/bin`; it removes the unchanged files of the `taskmaster` skill copy that TokenMiser installed. Restart Claude Code and inspect active definitions. For modified managed state, layout drift, interrupted writes or foreign ownership, follow [troubleshooting](troubleshooting.md); do not delete the manifest or use recursive removal. Empty managed parent directories may remain. Supported in-place upgrades are separate from uninstall.

## Optional host CBM integration

Use the separate [CBM installation guide](cbm-installation.md). A default install writes outside the target (see [First installation](#first-installation)) but changes no Claude Code or CBM configuration; only the explicit `--install-cbm` option installs the CBM binary, adds a `.mcp.json` entry and changes CBM's web UI setting. Native acceptance is not yet complete. Preserve existing version and cache, no takeover or automatic upgrade.

## Managed delegation anchor (v1.1.1)

The generated delegation section contains the searchable comment `<!-- TOKENMISER — AGENT DELEGATION -->`. The shared `AGENTS.md` block also has the existing `tokenmiser:begin` and `tokenmiser:end` delimiters. Both destinations use the same anchor. Do not add these comments manually; the installer writes them. An orphaned marker/anchor or verbatim current-release rule is refused; ordinary custom delegation and review policies are preserved. Ownership still requires the exact release manifest and rendered bytes. Review semantic policy overlaps separately.

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

See [read-only shell](readonly-shell.md) for v1.6-RC3 profile configuration, policy observations and current qualification limitations.
