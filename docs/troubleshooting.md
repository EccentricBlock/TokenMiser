# Troubleshooting and safe recovery

[Home](../README.md) · [User guide](user-guide.md) · [Incident contract](agent-diagnostics.md)

Before making changes capture the command/cwd, requested target, `--version`, actual error, relevant layout, selection and redacted manifest, plus checkout and current state. Do not include credentials or raw transcript dumps. Stop active agents before lifecycle work. Reproduce in a temporary harness where feasible.

| Symptom | Check and action |
| --- | --- |
| Unsafe directory / alias | `ls -ld .claude .claude/agents .claude/skills .agents .agents/agents .agents/skills`; inspect `readlink` for the two permitted aliases. Physical target dirs must exist. Do not replace links or disable safety checks. |
| Unsafe or oversized configuration | Inspect path, file type, hard-link count, size, physical parent and ownership. Only ordinary single-link config files up to 16 MiB are supported. Linked `AGENTS.md` is refused for conflict inspection. Do not force adoption. |
| Foreign installation / version | An action other than `install` or `upgrade` refuses an installation of another release, names the installed version and prints the command to run. `install` upgrades an older one itself (see [in-place upgrade](user-guide.md#in-place-upgrade-preferred)); for a newer one, use its own installer or downgrade deliberately with `upgrade`. An older `investigator` installation must be uninstalled with its own installer first. Preserve custom edits and reconcile manually; foreign ownership is refused. |
| `Manifest does not match current release configuration` | The installation was rendered by another build of the same version number, for example before a template changed. `install` and `check` refuse it. Run `upgrade` (preview with `--dry-run`), which checks the files against the installation's own manifest, then `install` for the skill steps. |
| Upgrade: no managed installation | No `.claude/tokenmiser-install.json` manifest is present. Upgrade does not create one; check the target with `list` and `check`, then use `install` only for a fresh harness. |
| Upgrade: files do not match | The refusal lists each file that is missing or differs from the manifest's checksum, and prints the override command. Restore the unchanged bytes from authoritative source, or back up the edits and reconcile with the owner. `--ignore-hashes` with `--backup-dir` is the explicit overwrite path, on `upgrade` only; preview it first, since it prints each file it will replace or delete. |
| Upgrade: no agent selection | The manifest records no agent groups. Add `--agents` naming the groups the installation uses; they must own every listed file. |
| Upgrade: `--backup-dir` required | An AGENTS.md block that differs from this release's, under another installed release, or `--ignore-hashes`, needs a new private recovery directory. It cannot be told whether such a block was edited; review the printed block. Choose one outside the harness and source. `install` accepts `--backup-dir` only when it has an older installation to upgrade. |
| Upgrade: AGENTS.md block was edited | The installed release is this one and the block differs from its rendering. Restore the block, or move the local text outside the markers. `upgrade --ignore-hashes` with `--backup-dir` replaces it and keeps the old bytes in the bundle. |
| Upgrade: killed part-way (`SIGTERM`, `SIGKILL`) | New bytes are on disk with the old manifest, so a rerun reports the files modified. Recover with `upgrade --ignore-hashes --backup-dir` to a new directory, repeating the killed run's other options. If it reports `Unowned destination file`, the killed run may have created that file: confirm that, move it aside and rerun. If the killed run had `--backup-dir`, `rollback` with that directory restores the previous installation instead. Preview with `--dry-run`. |
| Upgrade: AGENTS.md block markers | The block needs exactly one begin marker, end marker and anchor, each on its own line and in order, with the recorded separator. Reconcile by hand; even `--ignore-hashes` refuses a structural failure. Block-based installs of 1.0.1 and 1.1.0 have no anchor, so they fail this check (see [user guide](user-guide.md#in-place-upgrade-preferred)). |
| Upgrade notice: no recovery bundle | An upgrade without `--backup-dir` makes no backup, so it cannot be undone with rollback. Preview with `--dry-run` and pass `--backup-dir` to keep one. |
| Upgrade notice: Task-Clerk inherits MCP tools | The upgrade selected Task-Clerk for a configuration that records no task settings, so Task-Clerk inherits the host's MCP tools without a server allowlist. To restrict it, pass `--task-mcp-servers NAME`, `--task-tools TOOL` or `--no-task-tools`, then run `check`. |
| Upgrade: guarded shell active | Deactivate the guarded shell first with `shell-profile` from the installed release (see [shell profiles](readonly-shell.md)). The upgrade refuses while `shell_guard` is configured. |
| Rollback refused | Rollback accepts a bundle only if each file equals its recorded before or after bytes and mode, and the harness identity and layout match. A recorded file edited after the upgrade, `AGENTS.md` for example, makes it refuse, and nothing is changed. A bundle restores only with the release that wrote it. Compare the files with the bundle and reconcile with the owner. Do not edit `recovery.json`. |
| Unowned destination | Locate existing agent/skill/rule and determine ownership. Do not overwrite even identical content. Choose a different clean harness or have the owner remove/rename the conflicting file. |
| Modified managed file | Compare actual content to exact current-release render and saved source. Restore only if explicitly authorised; otherwise back up the change and resolve with owner. To remove an installed cap use `install --unlimited-turns`, not a manual edit. |
| Managed block conflict | Inspect marker count, surrounding Markdown fences/comments and existing delegation instructions. Search for `<!-- TOKENMISER — AGENT DELEGATION -->` and the paired `tokenmiser:begin` / `tokenmiser:end` delimiters. v1.1.1 rejects orphaned markers and verbatim current-release rules (with line numbers), not ordinary mentions of named agents or delegation. Do not add the anchor manually. Review semantic policy overlaps separately. Preserve original bytes; use original installer or operator-approved reconciliation, never strip unrelated content. |
| Managed layout changed | Restore original physical/alias layout or have operator reconcile from backup. Do not edit manifest to pretend ownership. |
| Workspace lock held | Another cooperating installer is running. Identify and allow it to finish; no lock file to delete. Do not run a second process to bypass. |
| Check returns 1 | Missing installed state, requested configuration differs, a `taskmaster` or `git-workflows` skill or the `taskmaster` command is missing or stale, or, with `--install-cbm`, CBM is not ready. Inspect preview; use the same explicit target and arguments. |
| Exit status of `install` | 0 even when the `taskmaster` or `git-workflows` step is incomplete: read the `WARNING` lines. 1: the CBM step of `--install-cbm` is incomplete. 2: invalid input, conflict or error. 130: interrupted. |
| Agent missing or wrong model | Restart session; inspect `/agents`, `/tasks`, `/doctor`, actual provider/client/model overrides and nested Agent restrictions. Do not assume file presence = active agent. |
| AGENTS.md ignored | Verify effective instruction loading with `/memory` and actual nested invocation. Use `--claude-rule` or reviewed existing loader; avoid duplicate rules. |
| MCP missing/denied | `claude mcp list`, `/mcp`, confirm exact registration and query names, verify permissions and index. Use native-only or approved subset; do not widen access. |
| Stale graph / missing LSP | Verify checkout, index generation and language integration. Use source reads, return limitations; index management by operator only. |
| Agent cannot delegate / depth limit | Parent records actual invocation/refusal and coordinates direct permitted call. Do not raise depth automatically or bypass permissions. |
| Repeated failed test or malformed handback | Capture exact errors, baseline, attempts, partial changes and scope. Route by cause; only model-limited work warrants higher model. |

## Interrupted installation or rollback failure

The lock excludes cooperating installers, not hostile writers. Files are replaced atomically individually; power loss/SIGKILL, storage errors or interruption between writes may leave a mixed installation. Do not rerun blindly, delete the manifest, or `rm -rf .claude`. Stop all workers; preserve an authorised copy of the actual files and manifest, paths, modes and symlinks. Compare the actual state with the last known valid backup, current release's rendered manifest and recorded preview. Record exactly what changed, was removed or remains unknown. Have an operator restore the known-good state or remove only verified owned leftovers after reviewing each diff. If an unmodified manifest exists and only owned files are missing, same-release `install` can repair them; if ownership is absent or content differs the installer refuses. After reconciliation run dry-run, apply with explicit intent, `check` and restart/live acceptance. Report whether recovery and incident persistence are actually verified.

## Evidence and planning failures

- `baseline-mismatch`: compare the original independently captured hash map with the claim, not a fresh hash supplied by the worker. Confirm the approved revision; do not replace the baseline to make a result pass.
- `stale` or changed-source error: stop acceptance, establish a stable checkout and obtain fresh evidence under the authorised baseline.
- Planning range/record/JSON limit: narrow the corpus or increase bounded page size; preserve partial gaps, then reconcile independently. Never submit a FIFO, symlink or oversized ledger.
- Advanced-tier authority absent: return a decision request with prior attempts and next check; do not spend Opus tokens by assuming that being a parent grants approval.

## CBM download (`--install-cbm`)

- **`secure daemon endpoint could not be created`.** The `CBM_RUNTIME_DIR` directory is missing or world-writable, or its path is too long for a Unix socket. `install.py check --install-cbm` names a missing directory and a long path; see [start-up limits](cbm-installation.md#optional-pinned-download-with-the-installer).
- **The graph is empty.** Nothing is indexed automatically: [index a repository](cbm-installation.md#index-before-use).
- **Leftover temporary files.** A run killed by SIGKILL, or a power loss, cannot clean up (SIGTERM, SIGHUP, SIGQUIT and Ctrl-C do). It can leave `~/.local/bin/.tokenmiser-cbm-*` (a copy of the executable) and a `tokenmiser-cbm-*` directory in `$TMPDIR` or `/tmp` (the downloaded archive). Nothing reads them. Delete them once no installer is running, after checking that they are yours, then run `install --install-cbm` again.

## CBM host provisioning

Use [CBM operations and recovery](cbm-operations.md) for trusted status, native lifecycle, configuration collisions and safe removal. For an executable/path or optional capability failure, inspect native output; no version or permission preflight is required. Never change repository permissions, delete caches or force takeover. Old inactive unapproved staging may be detached with the explicit `transition --confirm`; approved or modified staging needs original owning recovery/removal. Hardened leases, compatibility and intent recovery are still documented for `--hardened` users.

## Chat management and CBM collection issues

Use [management](management.md) for command mapping. For a container use `discover` or an explicit `register`/`index` request; trusted mode accepts non-Git roots and linked worktrees where the native build supports them. Discovery does not index. If a collection name conflicts, explicitly remove the old advisory record. If a Task-Clerk brief naming Linear lacks tools, inspect [MCP configuration and diagnosis](extensions.md#diagnose-and-correct-task-backend-access), explicitly required server selection, effective host permissions and a fresh-session read-only backend invocation. For the default `taskmaster` backend, see [Task-Clerk blocked on taskmaster](#task-clerk-blocked-on-taskmaster). Never grant wildcard tools to make CBM work.

## bd and Dolt download

The taskmaster step of `install` [downloads a missing `bd` or `dolt`](operator-setup.md#bd-and-dolt) if you agree or pass `--install-tools`.

- **`not downloaded: this is not an interactive terminal`.** Nothing could be asked, for example in CI, a pipe or an agent's shell. Pass `--install-tools`, or install the tools yourself.
- **`not downloaded: you answered no`.** Run `install` again and answer `y`.
- **`not downloaded: the taskmaster source is not available`.** Fix the clone first; see the line above it.
- **`not downloaded: uv, which taskmaster needs to build its runtime, was not found`.** Install `uv`, put it on PATH and run `install` again.

- **`ERROR: ... was not installed`.** The line gives the cause, such as no network or a checksum that differs from the pin. That tool was not installed and the rest of the installation is in place. Fix the cause and run `install` again. The download needs about 250 MB free in `$TMPDIR` or `/tmp`.
- **Installed, but not found on PATH.** Add `~/.local/bin` to PATH, also for the Bash that Task-Clerk uses, and run `install` again.
- **`is not the pinned ...; it was not overwritten`.** Another file is at `~/.local/bin/bd` or `dolt` and is not found on PATH. Put the directory on PATH to use it, or move it away and run `install` again.
- **`usage metrics of ... were not turned off`.** The installation is complete; the line gives the cause, such as a settings file in your home that cannot be read or written. Fix it and run the command the line prints, or see [usage metrics](operator-setup.md#usage-metrics-of-bd-and-dolt).
- **`bd` fails to start.** bd 1.5.1 needs glibc 2.34 or later. Install a `bd` that runs on the host and put it on PATH ahead of this one.
- **Leftover temporary files.** A run killed by SIGKILL, or a power loss, can leave `~/.local/bin/.tokenmiser-bd-*` or `.tokenmiser-dolt-*` and a `tokenmiser-bd-*` or `tokenmiser-dolt-*` directory in `$TMPDIR` or `/tmp`. Nothing reads them. Delete them once no installer is running, after checking that they are yours.

## Task-Clerk blocked on taskmaster

A brief with the default backend returns `Status: blocked` when the `taskmaster` command cannot be used. Read the reason in the result, then check the cause against this list. Do not switch to Linear unless the brief names it.

- **`install` says the installer succeeded, but `taskmaster` is not on PATH.** Add `~/.local/bin` to PATH, also for the Bash that Task-Clerk uses, and run `install` again.
- **Command not found, or version below v0.1.0-RC1.** Install or update `taskmaster` and confirm its PATH from inside the session that runs Task-Clerk. See [operator setup](operator-setup.md#task-clerk-backend-taskmaster).
- **The `taskmaster` skill is not available, or its reference card cannot be read.** Task-Clerk checks for both with the version check and returns `blocked` without them. Run `install` again and read the `Taskmaster:` lines: they name a failed clone, a `.claude/skills/taskmaster` that TokenMiser does not own and will not overwrite, or a missing prerequisite ([what the installer sets up](operator-setup.md#what-the-installer-sets-up)). Restart the session afterwards.
- **`install` reports that `skills/taskmaster` is not a complete checkout, or that the clone failed.** TokenMiser does not repair an incomplete checkout. Move `skills/taskmaster` aside (keep it if it holds work; staged changes are reset) and run `install` again. If git then reports that the submodule data is broken, also move the directory the message names, under TokenMiser's git directory, aside; it holds any local commits made in the submodule.
- **`install` prints a `WARNING` that the git-workflows step is incomplete.** Read the `Git workflow:` lines. For a failed clone, get SSH access to the repository in `.gitmodules` (the URL is SSH even though the repository is public). For an incomplete `skills/git-workflow` checkout, move it aside and run `install` again. A `.claude/skills/git-workflows` that TokenMiser did not write, or a file you edited in its copy, is left as it is: move it away and run `install` again, or pass `--no-git-workflow` ([the git-workflows skill](operator-setup.md#git-workflows-skill)).
- **taskmaster's installer refuses: "Release ... is already installed from different source".** The shared per-user runtime was built from other source under the same version number, so it will not be overwritten, and the installer changes nothing. Check that `skills/taskmaster` in the TokenMiser checkout is at the pinned commit with no local changes (`install` prints a `NOTICE` otherwise). If the source you have now is the one you want, remove the old runtime with `python3 -B ~/.local/share/taskmaster/install/install.py --uninstall` (use `$XDG_DATA_HOME` if you set it) and run TokenMiser's `install` again. All your projects share that runtime; its application state is kept. To keep the installed runtime instead, pass `--no-taskmaster`.
- **taskmaster's installer refuses: "... is not the Taskmaster-managed launcher (unmanaged conflict)".** Something else already sits at `~/.local/bin/taskmaster`, such as an earlier manual install, and the installer changes nothing. TokenMiser does not predict this. Move or remove it yourself (`mv ~/.local/bin/taskmaster ~/.local/bin/taskmaster.old`) and run `install` again, or keep it and pass `--no-taskmaster`.
- **A document is refused, or the input is reported as invalid.** Usually a writable directory or a document that group or others can write. See [Taskmaster refuses a document](#taskmaster-refuses-a-document).
- **Exit 2, 3, 4, 6 or 9, exit 5, or a `CONFIGURATION_ERROR` that names a directory.** Exits 2, 3, 4, 6 and 9 wrote nothing: Task-Clerk returns `blocked` with the code and message (exit 3 on a named ticket is `not-found`) and does not run the command again unchanged. Exit 5 is a `conflict` with nothing written; Task-Clerk re-reads the ticket and reports what it read. The owner fixes a named directory.
- **A title, reason or search is refused by screening.** A double quote, backtick, `$` or backslash in one makes Task-Clerk return `blocked` as its own screening refusal, not a backend refusal. The requester rewords a blocker title and retries once; a single quote is allowed.
- **Denied call, or a permission prompt that could not be answered.** This is an operator decision. Answer the prompt or add an allow rule yourself, with the narrowest pattern that works. Task-Clerk does not retry the call by another route.
- **Shell profile disabled.** Bash is unavailable, so `taskmaster` cannot run. Restoring inherited Bash for Task-Clerk is an operator decision; see [read-only shell](readonly-shell.md).
- **Upgraded installation, unexpected block.** Earlier installations that gave Task-Clerk another task tool now expect `taskmaster` unless the brief says `BACKEND: linear`. Either install `taskmaster` or name the backend the brief needs.
- **Exit 7 or 8, or a timeout on a write.** This is an uncertain write. Do not repeat it. Read the state the operation requires, as described in [Task Clerk](task-clerk.md#task-backends), and report it.

## Taskmaster refuses a document

`taskmaster` refuses board commands, and documents passed with `--file`, `--description-file`, `--acceptance-file` or `--text-file`, when group or others can write them, or when they sit below a directory that is owned by someone other than you or root, or that group or others can write. For a document the refusal may be only `INVALID_INPUT` with `"details": []`, which names no path. Common causes:

- A document written under a permissive umask such as `0002` (the default for many Linux user accounts) or `0007`, which makes new files group-writable. Run `chmod 600` on the document and rerun the step. The Write tool follows the umask.
- A handoff directory created under such a umask, by the Write tool or a plain `mkdir` (mode `0775`). Agents create these directories owner-only (mode `0700`), one level at a time; for an existing one the owner runs `chmod go-w DIR`.
- A writable configuration directory, `$XDG_CONFIG_HOME/taskmaster` (default `~/.config/taskmaster`), or a writable directory above it, such as a `0775` `~/.config`. Every board command then fails; `install` and `check` warn about it. A `config.toml` there must not be group-writable either.
- A writable directory above `.tokenmiser/` or above the checkout, or a `.git` directory left writable by group by `git init` under a loose umask. Mode `0700` on `.tokenmiser/` does not help while a directory above it is writable.

To find the directories, run this from the checkout root. It is the [set-up command](task-workflow.md#set-up-command):

```bash
python3 .claude/tokenmiser/plan_tool.py init
```

The command also creates `.tokenmiser/`, its three directories and its decision log if they are missing, so it writes as well as reports, and it sets each directory to mode `0700`. Its exit status says what to do next. Exit 0 means nothing is printed and no warning is given. Exit 1 means each printed line is a JSON-quoted physical path of a directory that `taskmaster` refuses below, a `warning:` line is on stderr, or both. Exit 2 means unsafe input, with the cause on stderr: a symbolic link or a file of the wrong type where `.tokenmiser/` or one of its entries belongs, or a `.git` pointer that cannot be read or does not lead to a git directory. Nothing is changed through a symbolic link, but a level created earlier in the run may remain. A bad `.git` pointer changes nothing, because it is read first. Fix the named item, then rerun the command.

A `warning:` line means `taskmaster` cannot work in this checkout, whatever the permissions. It appears, with exit 1, when the `.git` entry is a symbolic link or the common git directory is not named `.git`. A submodule, and a checkout made with `git init --separate-git-dir`, both have a git directory of another name. Tell the owner to use the Linear backend, or to run from an ordinary checkout or a linked worktree of one. This warning has not been observed live.

It checks the current directory, the checkout's git directory and common git directory (a linked worktree's main git directory included) and each directory above them, with physical paths, and prints each one that `taskmaster` refuses below. A root-owned directory with the sticky bit set, such as `/tmp`, is not printed. The repair is the owner's. A directory owned by someone other than you or root must have its ownership changed by the owner; for a writable one, the owner runs `chmod g-w,o-w DIR`. Agents do not change directory permissions. Moving the document elsewhere or editing it to get past the refusal is not a repair. After the repair, rerun the refused step.

## Planning and task workflow (tasks group)

Read the cause in the agent's return first. Each item below names the usual cause and the operator's next step; none of them authorises an agent to change configuration, approvals or backends.

- **A Coordinator returns `STATE: blocked` naming the missing tool.** It has no `Agent` tool, so it cannot spawn. The main thread dispatches the executors itself at level 1, with the same gates. Check the installation with `check`, then the host's agent settings.
- **`plan_tool.py check` exits 1.** The plan has findings, each with a line number. Create-Plan or Build-Plan fixes them and runs `check` again. Common causes: a task depending on a later stage, a dependency cycle, a `[blocking]` question without a decision task, a heading out of order, or, on a Taskmaster plan, a ticket with too many dependencies to fit one batch even alone.
- **`plan_tool.py check` or `emit` exits 2.** The input is unsafe: invalid UTF-8, CR line endings, control, bidirectional-override or invisible characters, unassigned or private-use characters, a symlink, a file over 4 MiB, a file of more than 100,000 lines, or a file with more than one link. Invisible characters include a zero-width space and, always, a zero-width non-joiner (see [limitations](limitations.md)). The error names the Unicode version of the running Python; a character newer than that version counts as unassigned. Save the plan again as plain UTF-8 with LF line endings and visible text. Do not point the tool at a symbolic link. `emit --digest` also exits 2 when the plan's digest differs from the value given, and writes nothing; see the digest item under Build-Plan below.
- **`emit` refuses an output directory.** The directory or its `tickets/` subdirectory must be owned by you and not writable by group or others. Fix the ownership or mode of your own directory (for example `chmod 0700`) and rerun. Choose a new `--out` directory rather than sharing one.
- **`emit` refuses an entry in `tickets/`.** Only files named like its own ticket documents are replaced or removed, and only while their content still matches `emit-index.txt`. Any other entry stops the run with nothing written. Review it, move it yourself if it is not needed, and rerun. The tool never deletes a file it did not write.
- **`emit` refuses `manifest.md` or `summary.md`.** A file of that name that `emit` did not write, or one changed since it wrote it, stops the run with nothing written. Move it yourself and rerun. Other top-level files in the output directory are not inspected and are left alone.
- **`emit --map` exits 2.** The map has a line that is not `<key> <ticket-id>`, a key that is not in the plan, a key or ticket ID that appears twice, or a ticket ID with another project's prefix. Rebuild `map.md` from the tickets, as Build-Plan describes, and rerun.
- **Build-Plan blocks on the digest.** The plan changed after the owner approved it, so the approval no longer covers the plan. The plan returns to `draft` and needs review and approval again. Do not update the approved digest in the brief to match.
- **Build-Plan blocks on the manifest SHA-256.** At create, the manifest's SHA-256 differs from the one the preview returned, so `map.md` changed after the owner approved the preview. The owner approved something else. Show the owner a new preview; do not update `APPROVED MANIFEST` to match.
- **Build-Plan reports nothing to create.** Every key is already mapped, so `emit` writes no manifest and there is no dry run. Build-Plan checks the existing tickets and reports that nothing was created.
- **A stage will not dispatch because a plan key has no ticket.** The import is unfinished. The main thread stops and tells the owner before the first dispatch of the stage. Missing dependency edges of a `partial` entry are added one per Task-Clerk brief, and a missing parent goes to the owner, because no agent may set one.
- **Build-Plan blocks on status.** The plan's `status` is not `approved`, so no preview or create runs for it. `plan_tool.py` does not check `status`; Build-Plan does. Only the main thread sets `approved`, after the owner approves the plan.
- **Build-Plan blocks on project creation.** The brief does not name the project that the owner's approved preview listed. No approval covers creating it. Show the owner the preview again, and create the project only when the owner approves a preview that lists it.
- **The workflow stops on `backend info`.** `configured_mode` or `mode` reads `server`. The main thread's set-up check stops the workflow before any planner starts, and Build-Plan refuses the same way at preview and create. Server mode refuses graph writes, so the plan is never imported without its parent and dependency links, and no project is created. Check the backend configuration yourself; the workflow does not change it.
- **Task-Clerk returns `blocked` for the tasks workflow.** With the `taskmaster` backend, the usual causes are a missing or old command, a denied prompt, or a disabled Task-Clerk shell profile. See [Task-Clerk blocked on taskmaster](#task-clerk-blocked-on-taskmaster) and [operator setup](operator-setup.md#planning-and-task-workflow-tasks-group). With Linear, the usual cause is no selected Linear MCP registration; see [operator setup](operator-setup.md#linear-backend-for-the-tasks-group).
- **An import write returned exit 7 or 8, or timed out.** The write is uncertain. Nobody replays it. Task-Clerk reads the tickets, matches them by `spec_id` or `Spec-ID:`, and reports which ones exist. Only then does Build-Plan create what is missing, with the owner's authority. A batch apply runs with a 600000 ms timeout, and a timeout during an apply is unknown.
- **`project create` failed or its result is unknown.** Task-Clerk reports the `data.orphan_path` of the create result and stops. `project get KEY --format json` shows only the registry state, and its exit 3 is information, not a new failure. Task-Clerk never deletes the board or repeats the create. The next step is the owner's.
- **A ticket could not be closed.** A close is refused while a child or blocker is open on Taskmaster, and Linear does not refuse it, so the Coordinator checks first. Close only with the closure grant, passed gates and evidence for each acceptance criterion; see [Coordinator](coordinator.md#closure).

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

If Task Clerk cannot retrieve complete data, return partial/blocked with source limits rather than silently summarising or fetching from an unauthorised backend. Extract-only mode can still operate on admitted sources. See [Task Clerk](task-clerk.md).

## v1.5.0
Engineer selection bundles Engineer-Advanced (explicit approval only, from the parent or a Coordinator within its brief's grant); both Reviewer tiers may request only Investigator discovery and Task-Clerk retrieval directly. Parent retains independent acceptance. For earlier installations use [upgrade and rollback](user-guide.md#clean-replacement-and-recovery); if the upgrade refuses, use the actual owning installer. Recorder hooks remain separately owned. See [Engineer](engineering.md).

## Missing native tools, MCP or skills

Run `python3 -B scripts/capabilities.py status --target "$HARNESS"` from the skill checkout. This is static only. Inspect actual client/tool traces and [capability validation](capability-validation.md). Missing search cannot establish absence. Check actual server selectors, permission precedence, skill discovery and nesting; use named-server compatibility or a reviewed legacy profile instead of automatically granting permissions.
