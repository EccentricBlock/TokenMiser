# TokenMiser changelog

## 1.6-RC3

Release candidate. Native runtime qualification has not been run: see the [record for this build](docs/runtime-validation.md#16-rc3-record).

1.6-RC2 is the build merged at 4ab4250. Later builds no longer share its version string, so `install` upgrades a 1.6-RC2 installation by itself; edited or missing managed files are still named and refused, and the upgrade prints none of the release notices. As `upgrade` requires, deactivate an active read-only shell guard with the old source first, because `install.py` is one of the files it is bound to. The read-only shell policy version stays 1.6-Beta1.

Relative to 1.6-RC2, this release:

- The `taskmaster` step can install `bd` and Dolt, which 1.6-RC2 did not. When `bd` or `dolt` is not on PATH, `install` asks `[Y]/n` before writing anything; `--install-tools` answers yes, and without an interactive terminal and that flag nothing is downloaded. Nothing is offered when the `taskmaster` source is not available, Python is too old or `uv` is missing with no runtime installed, and the download follows the clone. On a yes each is downloaded from the pinned beads v1.5.1 or Dolt v2.9.1 release (Linux x86_64 or arm64), checked against its size and SHA-256, and only the executable is installed in `~/.local/bin`, before the prerequisite check. A present one is never replaced, `--dry-run` and `check` download nothing, `uninstall` leaves both, and a failed download leaves the rest of the installation in place with the taskmaster warning. These versions are newer than taskmaster's evidence (bd 1.4.0-rc.4, Dolt 2.8.0); see [what was checked](docs/operator-setup.md#bd-and-dolt). The download code is shared with `--install-cbm`.
- Turns usage metrics off for your user in each `bd` or Dolt it has just downloaded, with the tool's own command (`bd metrics off`, `dolt config --global --add metrics.disabled true`), and prints the command that turns them back on. A tool that was already there is not run or changed. A failure is reported and does not fail the installation. The settings do not reach a run with another HOME: taskmaster turns bd's metrics off in its own runs, but its installer's `bd version` and `dolt version` checks may still send a usage event. See [usage metrics](docs/operator-setup.md#usage-metrics-of-bd-and-dolt).
- Reports the `taskmaster` step as incomplete when `taskmaster` is still not on PATH after its installer succeeds.
- `install` and `check` also warn when a directory on the way to taskmaster's configuration directory would be refused, and note a umask that leaves group write on.
- The producer agents, Coordinator and the `tokenmiser-tasks` skill create a directory for a document passed to `taskmaster` owner-only (`mkdir -m 700`), and the skill's references name `--acceptance-file` among the refused documents.
- For `list` and `uninstall` of an older installation, the refusal names the old release's own action, or an `install` with `--no-taskmaster --no-git-workflow`.
- For an existing CBM `.mcp.json` entry that names the command bare, the output says that the client needs `~/.local/bin` on its PATH. A terminating signal during the CBM, `bd` or Dolt download removes the partial files.

## 1.6-RC2

Release candidate. Native runtime qualification has not been run: the record for this release is offline tests only.

Relative to 1.6-RC1, this release:

- Removes `compat/`, the renderer snapshots and the release registry. An upgrade now checks an older installation only against the checksums in its own manifest. It therefore trusts the target's manifest: accidental edits are detected, tampering is not. Edited or missing managed files are still named and refused unless `upgrade --ignore-hashes --backup-dir` is given.
- `install` over an older installation upgrades it, then carries on with the given flags, including `--install-cbm` and the `taskmaster` set-up. `--dry-run` previews both, `--backup-dir` keeps a recovery bundle, and without it the output says no backup is made. `install` does not replace a newer installation. Every other action refuses another release's installation, names its version and prints the command to run.
- Behaviour that changes for old releases:
  - Upgrades of releases that had a snapshot no longer compare bytes with what that release rendered.
  - The manifest does not record the AGENTS.md block's text, so the block is compared with this release's rendering. A matching block needs nothing more. A differing block under the same version is refused unless `upgrade --ignore-hashes --backup-dir` is given. Under another version it cannot be told whether the block was edited, so `--backup-dir` is required and the old block is printed and replaced as a whole.
  - A recovery bundle is no longer re-rendered before rollback, and bundles of format 1 or with snapshot verification are refused.
  - Configuration rules are keyed by the manifest's version string. 1.5.7-RC1 cannot be told apart from 1.5.7 Final, so it no longer prints its two notices about the all-server selector and exact Task-Clerk tools; its resulting configuration is unchanged.
- An upgrade from 1.6-RC1 prints none of the four notices about 5.6 models, the command list, self-review and the task backend, because RC1 already shipped those changes.
- Adds `ruff.toml` (Ruff 0.17.8) and fixes its findings. It ignores the layout and naming rules E701, E702, E731, E741 and E743, and excludes `vendor/` (third-party code) and the submodules `skills/taskmaster` and `skills/git-workflow` (they have their own settings). The fixes, with the other changes here, alter files that an active read-only shell guard is bound to by hash (`readonly_shell.py`, `readonly_policy.py`, `search_mcp.py` and `install.py`). Deactivate the guard with the old source before upgrading, as `upgrade` requires, then qualify and activate it again. The read-only shell policy version stays 1.6-Beta1.
- Sets up the `taskmaster` skill and command when Task-Clerk is selected: it clones the private `skills/taskmaster` submodule if it is missing or empty, copies the skill into the target and runs taskmaster's own per-user installer. The clone needs a git checkout and SSH read access, with any key passphrase already loaded in an SSH agent. The command needs Python 3.12 or later, `uv`, `bd` and Dolt, which TokenMiser does not install. Pass `--no-taskmaster`, or set `TOKENMISER_NO_TASKMASTER=1`, to leave all of it alone. All unmet prerequisites (Python 3.12, `uv`, `bd`, Dolt, untrusted or writable paths) are reported together, with the `chmod` to run, and `check` exits 1 when the skill or command is missing. `add` and `remove` of other groups do not run the step. See [operator setup](docs/operator-setup.md#task-clerk-backend-taskmaster).
- Sets up the `git-workflows` skill on every `install`, whatever the agent groups: it clones the `skills/git-workflow` submodule over SSH if it is missing or empty and copies `SKILL.md`, `LICENSE`, `references/`, `scripts/`, `template/` and `assets/` into the target's `.claude/skills/git-workflows`, with its own ownership record. It runs nothing from the skill and installs no dependency. `uninstall` removes the unchanged copy, `check` exits 1 when it is missing or differs, and `--no-git-workflow`, or `TOKENMISER_NO_GIT_WORKFLOW=1`, leaves it alone. The set-up code now shared with `taskmaster` is in `scripts/skill_setup.py`. See [operator setup](docs/operator-setup.md#git-workflows-skill).
- Names the edited file when `uninstall` refuses a modified managed file.
- Adds the opt-in `--install-cbm` option to `install` and `check`. `install` downloads the pinned codebase-memory-mcp v0.13.0 for Linux on x86_64 or arm64, checks its size and SHA-256, installs it in `~/.local/bin` and adds the `.mcp.json` entry when absent. An existing entry is never edited. See [CBM installation](docs/cbm-installation.md#optional-pinned-download-with-the-installer).
  - The entry keeps CBM's cache and runtime per repository, in `.codebase-memory` and `.codebase-memory/run`. `install` creates `run/.gitkeep` and a `.codebase-memory/.gitignore` when absent.
  - CBM's web UI (`127.0.0.1:9749`, on by default) is turned off: the entry has `--ui=false`, and `install` runs the verified executable to set `ui_enabled` to false. [Not every start is covered](docs/cbm-installation.md#web-ui).
  - The setting is written only in the repository's own cache or the default account cache; otherwise the command is printed.
  - `check` exits 1 while the entry cannot start: a missing, unwritable or world-writable runtime path, or a project path too long for CBM's socket (44 characters with the directories above).
  - `uninstall` leaves the executable, the entry and `.codebase-memory` in place.
  - The graph is empty until a repository is indexed. `cbm.py status` does not record this download and says so.

## 1.6-RC1

Release candidate. Native runtime qualification has not been run: the record for this release is offline tests only, and the 2026-12-30 live trials ran on 1.6-Beta1 candidates.

Relative to the first 1.6-Beta1 state (db637f2), this release includes the review and live-trial fixes and `plan_tool.py init` listed under 1.6-Beta1 below, which RC1 carries forward. Relative to the final 1.6-Beta1 state, RC1 adds:

- Registers both 1.6-Beta1 renderer snapshots, `compat/1.6-Beta1-db637f2.zip` and `compat/1.6-Beta1.zip`, so an installation of either state upgrades byte for byte.
- Offline upgrade tests run the real 1.6-RC1 installer against both 1.6-Beta1 states and against 1.5.7.5 installations, and roll back each upgrade.
- The read-only shell admits an owning harness manifest by the installer's release ID, not by a fixed string.
- Upgrading from either 1.6-Beta1 state prints none of the four notices about 5.6 models, the command list, self-review and the task backend, because Beta1 already shipped those changes. Other sources still get them.
- The release identity is 1.6-RC1. The read-only shell policy version stays 1.6-Beta1, and no policy table has changed.
- TaskMaster is unchanged in behaviour: the submodule pin moves only to take a fix to its tests and release notes.
- Documentation statements, the snapshot lists and the release checklist follow this release.

## 1.6-Beta1

Superseded unreleased beta candidate. Two states share this identity: `1.6-Beta1-db637f2` (the first, at db637f2) and `1.6-Beta1` (the final, at 7873172). The entries below describe the final state. 1.6-RC1 supersedes it.

- Upgrade verifies an installed predecessor in one of three ways: a registered release snapshot (byte for byte, after the snapshot ZIP's SHA-256 is checked), the checksums in the installation's own manifest for any other version, or an explicit `--ignore-hashes` override.
- `--ignore-hashes` requires `--backup-dir`. It overwrites edited or missing managed files, deletes edited managed files that the release no longer renders, and replaces the AGENTS.md block as a whole. Each overwrite is printed and the old bytes are kept in the recovery bundle.
- An AGENTS.md block on the manifest and override paths needs `--backup-dir` and valid markers. Structural failures refuse the upgrade, even with `--ignore-hashes`.
- Manifests that record no agent groups need `--agents`, and the groups given must own every listed file. Missing `server`, `turns` and `tools` settings take restrictive defaults, unrecognised settings are dropped, and unrecorded shell profiles of an unregistered release are disabled. Each change prints a notice.
- Recovery bundles (format 2) record the verification kind and the directories the upgrade created. A bundle restores only with the release that wrote it; older releases' bundles are not promised to restore. Rollback of manifest and override bundles restores only files that match their recorded before or after bytes and modes, and refuses an edited recorded file such as `AGENTS.md`. Rollback removes listed directories only when they are empty; a dry run prints `REMOVE DIRECTORY IF EMPTY:` for each listed directory that exists. The record's hash is unkeyed, so a rewritten record could name any empty directory above a managed path; keep bundles private.
- Upgrade refusals and notices: a registered version that matches none of its snapshots gets its own refusal, and a missing `compat/` snapshot is named in the refusal. Notices print for a manifest or override upgrade without `--backup-dir` (rollback is then impossible), and for an upgrade that selects Task-Clerk for a configuration with no task settings, which then inherits the host's MCP tools without a server allowlist. Block-based installations of 1.0.1 and 1.1.0 have no AGENTS.md anchor and cannot be upgraded in place, even with `--ignore-hashes`.
- Add `scripts/upgrade.py` as a command-line entry point to the upgrade path of `install.py upgrade`.
- Add `compat/1.5.7.3.zip` as the 1.5.7.3 renderer snapshot (the ZIP was absent at HEAD) and add `compat/1.5.7.5.zip` for 1.5.7.5. Remove the 1.5.7.4 snapshot registration, because its ZIP is not in the repository; 1.5.7.4 installations use the manifest path. `compat/` ships in release archives.
- Record read-only policy version `1.6-Beta1` in shell policy, audit scoring and recorder/observability projection. The exclusions match 1.5.7.4 and 1.5.7.5.
- Update user, operator, security, maintenance and documentation statements to the 1.6-Beta1 release identity and the new upgrade behaviour.
- Agent requests use `claude-sonnet-5-6` (Engineer, Diagnostics, Reviewer) and `claude-opus-5-6` (Engineer-Advanced, Diagnostics-Advanced, Reviewer-Advanced, and the planning agents Coordinator, Create-Plan and Build-Plan). `claude-haiku-5-5` and the effort settings of the earlier agents are unchanged. Sonnet 5.6 and Opus 5.6 need Claude Code v2.1.354 or later. Opus 5.6 is a Covered Model: it requires 30-day data retention unless the organisation qualifies under zero data retention, so the Advanced tiers and the `tasks` group need that eligibility. See [prerequisites](docs/operator-setup.md#model-and-claude-code-prerequisites).
- Add the `tasks` agent group: Coordinator (Opus 5.6, effort medium) dispatches one area of one approved stage through Task-Clerk, with gates and closure; Create-Plan (Opus 5.6, effort high) writes one plan from an objective; Build-Plan (Opus 5.6, effort high) normalises a supplied plan and imports an approved one as tickets. The group adds the `tokenmiser-tasks` skill (main-thread workflow with three references) and the helper `.claude/tokenmiser/plan_tool.py` (`check`, `digest`, `emit`, `init`); it refuses (exit 2) control, bidirectional-override, invisible, format, unassigned and private-use characters, and characters newer than the running Python's Unicode table, including a zero-width non-joiner, `check` reports a Taskmaster ticket too large for one batch, and `emit` keeps `emit-index.txt` so that it replaces or deletes only files it wrote. It depends on the six other groups; no other group depends on it. `all` and a fresh default install include it; an upgrade adds it only when `--agents` names it or `all`. The release has 12 agent definitions in 7 groups. See [task workflow](docs/task-workflow.md).
- `plan_tool.py emit --digest HEX` recomputes the plan's digest and writes nothing, exiting 2, unless it equals `HEX`; Build-Plan passes the approved digest at preview and create. Plans and maps are refused above 100,000 lines. Before it replaces or deletes an existing file, `emit` checks again that the file is still one it wrote; a very short window remains between that check and the rename or unlink. Temporary file names are random and created exclusively.
- Planning writes are bounded by the approvals in the workflow: approving a plan creates nothing; a preview is a dry run or a summary and creates nothing; approving a preview authorises creating the project it lists; Taskmaster writes are dry-run first where the backend allows it. These are instructions for the agents, not controls. The helper runs no other program and contacts nothing. `emit` writes only below its `--out` directory; `init` writes only below `.tokenmiser/` in the current directory. See [security model](docs/security-model.md#planning-and-task-agents).
- Task-Clerk gains single ticket creation for one blocker (with a parent) or one follow-up (with neither), with description and acceptance documents passed by path (`--description-file`, `--acceptance-file`), and a single dependency edge in its own brief. A blocker's create carries no dependency. Both are used only as the brief names them and grants them; a single `ticket create` has no dry run. The board lists (ready, blocked and in-progress) take project and label filters, never include epics, and ready work is unassigned only.
- Delegation rule: two lines are new, Source precedence (always present) and Task workflow (present only with the `tasks` group). The Engineering, Diagnostics, Review and Documentation lines now also accept a requester that a rule line names, which is the Coordinator through the Task workflow line. A Coordinator working within its brief may therefore commission Engineer, Diagnostics, Documentarian and Reviewer; Advanced tiers need the grant in its brief. This settles the earlier conflict with the Coordinator template. Live Coordinator commissions are unverified. See [limitations](docs/limitations.md).
- Documentation: the three role pages and the workflow page are new; the routing, security, operator, user, Task-Clerk, role and maintenance pages and the README now cover the `tasks` group and the twelve definitions. Historical changelog entries are unchanged.
- Documentation checks: add `tests/test_documentation_sync.py`, which compares the documents with the installer, the rendered agent definitions and the evaluator: version, models and effort, groups and counts, spawn rights, installed paths, command-line flags and stale model names. Tables it reads carry a marker comment. The source-to-document table in the maintenance guide records which documents a source change affects.
- Task-Clerk uses the `taskmaster` command, run through Bash, when its brief names no backend or says `BACKEND: taskmaster`. It uses the Linear MCP tools only when the brief says `BACKEND: linear`. It never falls back between the two: a named backend that cannot be used returns `blocked`. A Task-Clerk whose shell profile is disabled cannot run `taskmaster`, so a brief with that backend is blocked. Batch writes (`ticket create-many`, `ticket update-many`, `dependency add-many`) run a dry run first. A confirmed `taskmaster` write is not read back again; Linear writes are still read back.
- Upgrade notice: an installation that previously gave Task-Clerk another task tool now expects `taskmaster` unless its briefs name Linear. The upgrade prints this notice. Before relying on Task-Clerk, install `taskmaster` v0.1.0-RC1 or later where Task-Clerk's Bash can reach it, and decide whether any allow rules are needed. TokenMiser installs no `taskmaster` permission; see [operator setup](docs/operator-setup.md#task-clerk-backend-taskmaster).
- Routing helpers recognise task operations only by exact reviewed `mcp__` tool names, so a `taskmaster` command run through Bash is not classified as a task operation. See [limitations](docs/limitations.md).
- Spawn rights: Engineer tiers may also spawn Reviewer, Documentarian and Task-Clerk, each where installed, besides Investigator and Diagnostics. Diagnostics-Advanced remains open to Engineer only with explicit authority in the original assignment.
- Diagnostics tiers may also spawn Task-Clerk. Reviewer tiers may also spawn Task-Clerk, for retrieval of task text only.
- Documentarian gains the Agent tool and may spawn Investigator, Reviewer and Task-Clerk. It is no longer a leaf.
- Investigator and Task-Clerk remain leaves. The main thread may spawn any installed specialist. Advanced reviewers and diagnostics still need explicit authority, and producers never reach Reviewer-Advanced.
- An Engineer or Documentarian may commission one review of a candidate it produced, only under the self-commission safeguards in [spawn rights](docs/specialist-routing.md#spawn-rights): a fresh Reviewer, the task text as received, the actual diff and the test or check evidence (or a statement that none exists), no wanted verdict, the brief and report saved unedited, and one request per candidate. The Reviewer checks the diff against the checkout itself. A second review is ordered by a requester other than the producer. Producers never commission Reviewer-Advanced and pass a Reviewer's escalation request to their requester. These safeguards are instructions, not enforced controls.
- The spawner writes the child's `LEVEL` in the brief. An agent spawns only while it holds `Agent` and its level is below 3. A right to spawn an agent that is not installed falls back to asking the requester.
- Engineer and Diagnostics no longer carry an approved-command list. Commands come from the task's acceptance criteria and the repository's documented build and test commands, within host permissions. Effects outside the checkout still need authority written in the brief, and live checks still need separate authority.
- Engineer, Diagnostics and Documentarian return the fixed handback template only when the brief says `RETURN: handback`.
- Documentation: the routing page (spawn matrix and graph), security model (child delegation and self-commissioned review residual risk), role guides, operator pages and the README graph follow these rights.
- Recorder: with `--agents all` (`capture_all`), the agent list is taken from the installed recorder when the configuration is read, so the planning agents `coordinator`, `create-plan` and `build-plan` are included without reconfiguring. An explicit `--agents` list is unchanged. Live capture is unverified. See [recorder](docs/recorder.md).
- `taskmaster` is not publicly distributed, and TokenMiser neither ships nor installs it. Task-Clerk supports only `taskmaster` (the default) and Linear (only when the brief names `BACKEND: linear`). Other trackers previously reachable through Task-Clerk no longer work. See [operator setup](docs/operator-setup.md#task-clerk-backend-taskmaster).
- Producers (Engineer, Diagnostics and Documentarian) use Task-Clerk only to read their briefed ticket and, if the brief says `POST COMMENT: yes`, to post one comment with their handback. Closing needs the main thread's instruction or a Coordinator's closure grant; start, return to ready and reassign follow the operations table. See [Task Clerk](docs/task-clerk.md#producers-ticket-use).
- Task-Clerk briefs declare the requester's kind in `REQUESTER:` (`main`, `dispatcher`, `planner`, `producer` or `reviewer`). A write without it is blocked, a producer's ticket writes are limited to one comment, and a reviewer reads only. The field is declared by the requester and is an instruction, not an access control.
- A producer's review that meets the self-commission safeguards satisfies the review gate for that candidate. It is evidence for the parent, not acceptance. See [specialist routing](docs/specialist-routing.md#self-commission-safeguards).
- Task-Clerk (`taskmaster`): adds `dependency list`, whose dependencies are the `depends_on` rows. Comment text comes only from a `0600` `--text-file`. `--title`, `--reason` and search text are one line in double quotes; a double quote, backtick, `$` or backslash in one is a screening `blocked`, not a backend refusal (a single quote is allowed). A saved result is read to its end, or the query is narrowed or the result is `partial`. Exits 2, 3, 4, 6 and 9 are `blocked`; exit 5 is `conflict`; a failed `project create` is reported from the `data.orphan_path` of its result. Batch applies run with a 600000 ms timeout. The version check also reads a skill reference card; a missing skill or a denied card read is `blocked`. Every ticket or comment write carries `--actor` (the assignee, else the brief's actor), the `backend` field of output is not the brief's `BACKEND`, and the instructions ask for one plain command per Bash call.
- Task-Clerk (Linear): labels are matched by name ignoring case before any label is created; the document fields map to the issue, and parent and blocker IDs come from the brief.
- Add `plan_tool.py init`, run from the checkout root with no arguments. It creates `.tokenmiser/` with `plans`, `import` and `handoff` at mode `0700` and the decision log `decisions.md` at mode `0600`; an existing log is left as it is, whatever its mode, and is never rewritten. Existing directories are set to mode `0700`. It refuses a symbolic link where `.tokenmiser`, one of its directories or the log belongs, rather than following it as the old shell block did. It then prints each directory that `taskmaster` would refuse, as a JSON-quoted physical path, and exits 0 for nothing to report, 1 for directories listed or a warning, and 2 for unsafe input. When `taskmaster` cannot work in the checkout whatever the permissions (the `.git` entry is a symbolic link, or the common git directory is not named `.git`, as in a submodule or a checkout made with a separate git directory), it also writes one `warning:` line to stderr and exits 1. The advice is the Linear backend, or an ordinary checkout or a linked worktree of one. The warning case has not been observed live. It replaces the three-line set-up shell block, which Claude Code's permission check refused in the 2026-12-30 trials. One later live run of the plain command found that a project allow rule was ignored in an untrusted workspace, and the command was refused there; with workspace trust recorded by hand in a throwaway home directory, the exact command ran once with no denial. The interactive prompt, a live exit 1 listing and other models were not observed.
- Planning: the set-up step runs `init`, which creates `.tokenmiser/` with mode `0700` and checks the checkout's `.git` and every directory above it, with physical paths, for what `taskmaster` refuses (board commands and documents below such a directory). `chmod 600` applies to documents passed to `taskmaster`, not plans or `map.md`. Create checks the manifest SHA-256 the preview returned, and the preview approval is logged with it. The preview lists the matched existing tickets and the board location in neutral terms. A revised owner plan is a new file with the same `slug:`. A `partial` entry is repaired one dependency edge at a time, with a missing parent referred to the owner. A plan whose keys are all mapped creates nothing. One slug rule and one source-ID-to-key rule. `check` runs before `digest`. Linear is selected only by the owner's request or a confirmed supplied plan; a standing rule-file line does not select it, and the owner is asked once.
- Workflow instructions: Create-Plan plans only what the objective asks. Coordinator, Create-Plan, Build-Plan and the main-thread skill ask for one plain Bash command per call, from the checkout root, with no variables, substitutions, chaining, `; echo $?` or `git -C`. Decision-log times come from `date -u`. Before the owner approves a preview, the owner is told that execution follows without further approval unless they hold it. An owner decision during execution that changes a ticket is logged and commented, the plan text is stated as behind, and no unmade revision is claimed.
- Operator setup: a section gives narrow allow rules for the task workflow's reads (the skill's reference cards, the `taskmaster` read subcommands, the plan helper's `check` and `digest`, `date -u`, read-only git and the project's test command), and says that the set-up command `init` writes and is left to prompt. Writes stay unallowed.
- Release checklist: before a version bump, the outgoing release's `compat/` snapshot is built, registered in the upgrade registry and committed, so its installations keep the byte-for-byte upgrade path.
- Coordinator and executors: epics are never dispatched; an executor brief carries `PROJECT` and `POST COMMENT: yes`; a blocker's documents are named `<ticket>-blocker-<n>-description.md` and `<ticket>-blocker-<n>-acceptance.md`, and its edge is a separate brief; a blocker title with a screened character is reworded and retried once. Coordinator and producers run `chmod 600` on each document passed to `taskmaster`. The Engineer commissions Documentarian for documentation its criteria require; Documentarian writes its handoff file and the comment file beside it. Producers copy `BACKEND`, `PROJECT`, `ACTOR` and the ticket ID into Task-Clerk briefs.
- Review: a producer's review brief says `PRODUCER: yes`, which selects the producer checks. Refusing a brief that states a wanted verdict applies whatever the brief says. A level-3 Reviewer gets the task text, not an ID, and an ID-only brief also carries `BACKEND`, `PROJECT` and `LEVEL`. A rule file other than the delegation rule, or a brief, that reserves commissioning for another agent or forbids producer-commissioned review outranks self-commissioning. The offline routing evaluators do not test these safeguards.

## 1.5.7.5

- Require exact Read/Bash request and result evidence, root terminal identity and actual child handback for supplied computation cases; support bounded multi-call evidence and direct-read controls without a production shell classifier.
- Reject unsealed/migrated attempt evidence and confounded computation comparisons; retain existing non-computation cross-package comparison semantics and conservative attempt cost scope.
- Preserve all historical policy tables and renderer snapshots; add hash-bound 1.5.7.4 migration and suppress misleading repeated default-change preview.
- Clarify supplied-only fallback, evidence precision and coverage; promote adversarial controls into the automated suite. Native and empirical qualification remain separate.

## 1.5.7.4

- Inherit ordinary Bash for all nine roles, including Task-Clerk; preserve native write/delegation exclusions and behavioural authority.
- Add computation fixtures, exact hook/stream request binding and host-reported attempt cost summaries.
- Register exact v1.5.7.3 renderer; preserve independent MCP profiles and historical audit classifications.
- Native qualification and empirical savings remain unverified.

## 1.5.7.3

- Use explicit validated role/profile instruction fragments; report exact IDE execution exclusions in static policy.
- Stabilise the project skill hook and reject conflicting hooks or changed/uninstalled managed actor definitions.
- Tighten synthetic Bash probe argument admission; retain historical policy versions.
- Add exact v1.5.7.2 predecessor migration. Native runtime qualification remains outstanding.

## 1.5.7.2

- Restore inherited Bash by default for Investigator, Reviewer tiers and Documentarian; preserve explicit profiles and all host permissions.
- Permit scoped read-only static analysis for Reviewer, documentation-only generation/validation for Documentarian, and simplify Diagnostics search fallback. No change to independent gates or Task-Clerk authority.
- Extend CLI evaluation, policy-aware recorder scoring and exact predecessor migration. Native qualification remains pending.

## 1.5.7.1

- Use the requested unsuffixed release identity, without asserting native qualification.
- Add exact RC1 predecessor migration and rollback; retain historical renderer snapshots.
- Verify guard ownership and policy bytes before admitting native execution; refuse stale binding.
- Preserve RC1 policy events in existing recorder/export formats and validate search bounds at policy admission. Avoid bytecode-cache writes from direct guard/helper processes.
- Verify contained Git worktree identity and support staged, unstaged and historical retrieval without external metadata admission.
- Report passive guard/CLI identity drift and add actual inherited Bash and synthetic notebook execution/cancellation/host-denial evaluation cases.
- See `docs/readonly-shell.md` for activation limitations and explicit inherited Bash.

## 1.5.7.1-RC1

- Add Investigator disabled, pending/guarded read-only and explicit inherited shell profiles without default MCP or skill allowlists. Preserve exact notebook execution exclusions and other specialist authority.
- Add finite namespace-backed retrieval helper, role-local Bash and IDE execution policy, separate project skill injection hook, exact guard-group ownership and revision-5 migration.
- Extend the existing recorder journal with metadata-only policy observations; logging remains optional, independent and off by default.
- Extend the existing CLI evaluator with real helper/guard fixture adapter, guarded search, denial, skill injection, failure and unaffected controls, exact synthetic IDE diagnostics identities and offline cases. Native qualification is not run; mandatory variant and acceptance coverage remains incomplete.

## 1.5.7-RC1+runtime-harness

- Revision 5 (unpublished): add credential-free executable candidate-bound red/green/truth assurance and independent Reviewer return validation; actual ordinary-parent comparison and disposable model/effort/role treatments; nested delegation and Advanced authority checks; protected synthetic graph, real disposable Git worktree and RC6 rollback cases; independent downstream exact-reference consumer; active admitted doctor and selected native MCP probe, validated evaluation observation import and native CBM project inventory; protected operator-authorised narrow routing denial hook; schema-3 attempt seals and indexed evidence with explicit migration, owned workspace ledger and cleanup; concise objective-led capability recovery. Catalogue: 59 cases (53 inference, six offline). Complete mandatory scenario set, native freshness, existing-harness admission, strong resource/egress controls and full acceptance remain incomplete.

- Revision 4 (unpublished): introduce default Linux namespace evaluator, runner-owned task backend and effect journal, exact hook/stream/operation correlation, restricted deterministic mutation oracles, exact source/task answer checks, nine-role late-added skill cases, strict non-secret config and explicitly admitted inherited environment authentication. Expand to 46 cases. Native host contract, complete scenario coverage, assurance and other mandatory acceptance remain incomplete.

- Revision 3 (unpublished): authenticate pagination cursors, bound excerpt scans, preserve actual tool/terminal coordinates and host usage without inferring actor identity; add evaluation schema-2 metadata integrity and atomic evidence publication, verify artefacts before resume, reject invalid comparison cohorts and conflicting credential/endpoint mapping. Tighten CBM environment identity and rollback fingerprint checks; distinguish native process completion from verified update. All native and incomplete acceptance gates remain open.

- Introduce unique installer release identity and schema 4, with RC6 compatibility renderer. This is an incomplete runtime-harness candidate, not a qualified release.
- Add experimental local runner, private SQLite attempt store, named authentication mapping, bounded process capture, optional launcher and bounded search MCP.
- Reviewed candidate: correct duplicate-terminal handling, full fixture drift detection, failed-attempt budget accounting, search byte and line accounting and secret scanning; add bounded concurrent scheduling and read-only timeout retries.
- Add 25 partial cases spanning 15 suites, four credential-free offline oracles, strict task-field equality and stateful synthetic backend unit tests. Add passive capability inventory, CBM scoped reconciliation/rollback, reviewed native installer plans, passive worktree fingerprints and opt-in routing observation. Native enforcement, independent actor/effect qualification and complete suite coverage remain outstanding.

## 1.5.8-RC6

- Make named specialist routing a prerequisite to substantive execution across the suite; all task operations require Task-Clerk even within mixed work. Bound local exceptions and require current blocker plus explicit requester exception for direct substitution; independent gates remain mandatory.
- Batch related task queries and use exact objective-specific native projections without lossy summarisation.
- Add offline operation routing audit alongside existing delegation scorer, with independent case labels, observed actor/operation/child linkage and explicit unknowns.
- Add optional static routing-source inventory and targeted live probes. Preserve host-inherited MCP, unrestricted skills, approval policy, recorder and subsystem state. Support verified RC5 upgrades.

## 1.5.8-RC5

- Explain the exact insecure process umask, ordinary expected modes, affected writers, and immediate/persistent remediation; keep advisory semantics and strict managed-storage checks. Explain individual writable source warnings without changing permissions.
- Add separate opt-in `global-search --allow-global-search` with read-only status, dry-run, bounded validated JSON merge and atomic replacement of user settings. Preserve existing rules and other settings; never widen defaults automatically. Document that only launch flags/explicit tool profiles restore omitted native tools, not ordinary allow rules.
- Add hash-bound RC4 predecessor renderer and verify upgrade/rollback. Preserve inherited MCP, unrestricted skills, existing role grants, recorder 1.5.2 and subsystem schemas. Native runtime validation remains outstanding.

## 1.5.8-RC4

- Default every specialist to documented host-pool MCP and skill inheritance, without server/skill identity allowlists or an experimental positive global wildcard. Keep native role exclusions and assignment authority; do not change host permissions or register services.
- Make `--inherit-mcp` and `--inherit-task-mcp` explicit restoration of independent broad profiles. Preserve existing named/exact/disabled selections during verified upgrades; add the hash-bound RC3 renderer and exact rollback.
- Retain explicit native/named/exact profiles for clients with missing inherited search tools. Warn about Linux/macOS/WSL Glob/Grep and document the operator-controlled launch option, which preapproves search for that session.
- Report inherited policy separately from named declarations, operator registration evidence and actual runtime availability. Do not require a server inventory in broad mode. Extend known native exclusions and version the corresponding offline evaluation policy.
- Recorder remains 1.5.2; no storage schema, CBM lifecycle, OKF or host setting changes. Live verification remains outstanding.

## 1.5.8-RC3

- Stop implicitly assigning code-role CBM selectors to fresh Task-Clerk installations; preserve previous selections on verified upgrade and warn about CBM-only or unconfigured task access.
- Add independent incremental named MCP selection, with explicit conflict and last-server checks. No automatic host grants, registration or skill restrictions.
- Add opt-in project declaration discovery and operator-supplied inventory/required backend comparison across installed roles; distinguish static declaration from runtime readiness.
- Add exact RC2 predecessor snapshot, upgrade/rollback coverage, Task-Clerk failure guidance and fresh-session read-only acceptance procedure. Recorder remains 1.5.2; no storage schema changes.

## 1.5.8-RC2

- Verify and upgrade the exact RC1 renderer without uninstalling or altering recorder, CBM or knowledge data.
- Preserve denial reason categories, safe known messages, hook failure references, and host result error flags separately from cumulative cost observations.
- Validate operation-to-observation and actor/session graph bindings; distinguish contradictory terminals, ambiguous coordinates and unknown actor identity.
- Align local graph and optional OTLP terminal compatibility; retain observed failure versus unknown semantic success without new capture or storage schema.
- Tighten shell search scope and foreground coordination; preserve all existing tool grants and unrestricted user skills.
- Expand regression controls; live retests remain required.

## 1.5.8-RC1

- Address observed headless search and approval failures with scoped single-command alternatives and explicit foreground coordination.
- Preserve exact handback provenance, scope and host usage basis.
- Fix Git-tracked probe fixture and add redacted recorder diagnostics, explicit denial pairing and offline stream reconciliation.
- Support verified in-place upgrade from 1.5.7 Final. Live qualification pending.

## 1.5.7 — Final

- Add explicit in-place agent upgrade from v1.5.5, v1.5.6 RC1/Final and v1.5.7-RC1; validate exact predecessor renderer, ownership, layout and complete managed bytes. Preserve selection, rule destination, configuration and unrelated data.
- Add optional private durable recovery bundle and explicit rollback, including partial application recovery and drift refusal. No subsystem migration or automatic crash recovery.
- Default to documented named MCP selectors; global wildcard is experimental opt-in. Separate Task-Clerk named, exact, legacy and global selection; never append code-role CBM queries to exact task selection.
- Strengthen capability status and scoring: legacy native expectations are not explicit requests; bind all observed operations to a fresh actor per probe; no inferred acceptance.
- Retain unrestricted skills and independent approval mode. Expand upgrade, recovery and tooling regressions.

### RC1 foundations

- Separate role-native tooling, MCP selection, independent task backend access and approval mode; request Glob/Grep without Bash for read-only specialists and optional LSP for Investigator.
- Preserve unrestricted on-demand user skills in every profile; no identity restrictions, mandatory preload or new permissions. Add named-server and legacy compatibility profiles for the experimental global MCP selector.
- Add objective-specific capability/coverage gates, parent fallback and negative-evidence rejection. Distinguish tool availability, execution, effects and independent acceptance.
- Add read-only declaration status, schema-2 capability observation evaluator, version-aware classification, frozen search/skill controls and runtime acceptance matrix.
- Restore cleaned README and specialist architecture. Installer identity 1.5.7; explicit supported upgrade now available in Final. Live capability and wildcard compatibility remain unverified.

## 1.5.6 — Final

- Render a common evidence-preserving retrieval contract with role-specific guidance, parent mapping and candidate-bound handoffs. Preserve task extraction, permissions, roles and independent gates.
- Add read-only CBM recorder evaluation, matched benchmark aggregation and a synthetic pilot with separate held-out truth. No recorder, CBM, OKF or production schema change.
- Harden operation and source-identity correlation, native failures, recovery, task authority, independent evidence references and acceptance deduplication. Bind duplicate-query candidates to labelled snapshot identity.
- Reject reused billing identities, separate measurement bases, validate matched controls and quality evidence, and account for shared index allocations. Add fixture-specific semantic oracles and synthetic reference, byte-table and pagination controls.
- Retain v1.5.5 documentation structure. Actual native/model trials and independent review are not established by offline checks; no savings claim.
- Installer identity is 1.5.6; remove the actual owning prior release before replacement, preserving separate persistent state.

## 1.5.5

- Consolidate entry points and navigation, remove redundant historical release assessments and superseded test logs; retain original design contracts with explicit applicability and open gates.
- Remove residual release-specific and project-specific operator guidance; clarify fresh setup, subsystem identity, recorder targeting and clean replacement; strengthen local documentation and release regression coverage.
- Installer identity becomes 1.5.5. Rendered managed files, agent contracts, schemas and independent subsystem versions are unchanged. An existing installation must be removed by its owning installer before installation of 1.5.5. Audit and validation evidence remain outside the distribution.

## 1.5.4 — Final

- Specialist-first independent verification (Reviewer), executable validation (Diagnostics), source discovery (Investigator); no generic substitution, no runtime router or new authority.
- Offline schema-2 routing evaluator; conservative caller/operation/child correlation, missing observations, bounded ancestry and private-reader diagnostics. RC1 and Final share version but differ in owned hashes: remove RC1 with its owning installer.

## 1.5.3

- Guard source/provider targets, report shared aliases and owned-file inventory; explicit setup and native indexing evidence, `--result-only`, preserve failed replies and stop on uncertain timeout. Observer binds checkout identity and checks bounded native membership pagination; not coverage/freshness proof.

## 1.5.2

- Source permission/umask advisories separated from strict managed storage; registry/scope/status and recovery checks; stage versus journal transaction IDs; curation separate from acceptance.

## 1.5.1

- Trusted native CBM default when enabled; external and opt-in hardened modes; explicit inactive unapproved legacy transition. Retain separate component ownership.

## 1.5.0

- Nine definitions, six groups; Engineer-Advanced, independent Reviewer tiers and candidate-bound gates. No Planner or automatic migration.

## 1.4.1 / 1.4.0

- Task-Clerk lossless task reads/extraction, native fields and comments preserved, optional typed handback; independent fixture oracles.
- Experimental managed OKF, Investigator v2 evidence/handback, scoped task lifecycle, native per-snapshot conformance, proposals/publication/curation/recovery, logical privacy and offline evaluation. Incomplete acceptance; not production certification.

## 1.3.x

- Recorder integrity and feedback/export evaluation bridge; opt-in root/all-agent and tool observability, local journal, session reconstruction, optional metadata-first OTLP outbox; native integration unverified.

## 1.2.x

- Host skills/MCP inheritance by default, optional exact profiles; recorder opt-in, corpus feedback/export. No mandatory CBM binary digest lock.

## 1.1.x / 1.0.x

- Specialist installation/ownership, shared aliases, delegation marker, deterministic retrieval/evidence helpers, independent testing/review, shared CBM hardened integration, collection discovery and management, Task-Clerk administration.

See [current limitations](docs/limitations.md) and [design contracts](docs/specifications/README.md). Original release artefacts remain in their baseline archives; past test results are not current validation.
