# Troubleshooting and safe recovery

[Home](../README.md) · [User guide](user-guide.md) · [Incident contract](agent-diagnostics.md)

Before making changes capture the command/cwd, requested target, `--version`, actual error, relevant layout, selection and redacted manifest, plus checkout and current state. Do not include credentials or raw transcript dumps. Stop active agents before lifecycle work. Reproduce in a temporary harness where feasible.

| Symptom | Check and action |
| --- | --- |
| Unsafe directory / alias | `ls -ld .claude .claude/agents .claude/skills .agents .agents/agents .agents/skills`; inspect `readlink` for the two permitted aliases. Physical target dirs must exist. Do not replace links or disable safety checks. |
| Unsafe or oversized configuration | Inspect path, file type, hard-link count, size, physical parent and ownership. Only ordinary single-link config files up to 16 MiB are supported. Linked `AGENTS.md` is refused for conflict inspection. Do not force adoption. |
| Foreign installation / version | Use explicit upgrade for an earlier TokenMiser installation (see [in-place upgrade](user-guide.md#in-place-upgrade-preferred)). An older `investigator` installation must be uninstalled with its own installer first. Otherwise use the original unchanged owning release to preview and uninstall. Preserve custom edits and reconcile manually; foreign ownership is refused. |
| Upgrade: no managed installation | No `.claude/tokenmiser-install.json` manifest is present. Upgrade does not create one; check the target with `list` and `check`, then use `install` only for a fresh harness. |
| Upgrade: files do not match | The refusal lists each file whose bytes or checksum differs. Restore the unchanged bytes from authoritative source, or back up the edits and reconcile with the owner. `--ignore-hashes` with `--backup-dir` is the explicit overwrite path; preview it first, since it prints each file it will replace or delete. |
| Upgrade: no agent selection | The manifest records no agent groups. Add `--agents` naming the groups the installation uses; they must own every listed file. |
| Upgrade: `--backup-dir` required | An AGENTS.md block on the manifest or override path, or `--ignore-hashes`, needs a new private recovery directory. Choose one outside the harness and source. |
| Upgrade: AGENTS.md block markers | The block needs exactly one begin marker, end marker and anchor, each on its own line and in order, with the recorded separator. Reconcile by hand; even `--ignore-hashes` refuses a structural failure. |
| Upgrade: guarded shell active | Deactivate the guarded shell first with `shell-profile` from the installed release (see [shell profiles](readonly-shell.md)). The upgrade refuses while `shell_guard` is configured. |
| Rollback refused | Rollback accepts a bundle only if each file equals its recorded before or after bytes and mode, and the harness identity and layout match. Compare the files with the bundle and reconcile with the owner. Do not edit `recovery.json`. |
| Unowned destination | Locate existing agent/skill/rule and determine ownership. Do not overwrite even identical content. Choose a different clean harness or have the owner remove/rename the conflicting file. |
| Modified managed file | Compare actual content to exact current-release render and saved source. Restore only if explicitly authorised; otherwise back up the change and resolve with owner. To remove an installed cap use `install --unlimited-turns`, not a manual edit. |
| Managed block conflict | Inspect marker count, surrounding Markdown fences/comments and existing delegation instructions. Search for `<!-- TOKENMISER — AGENT DELEGATION -->` and the paired `tokenmiser:begin` / `tokenmiser:end` delimiters. v1.1.1 rejects orphaned markers and verbatim current-release rules (with line numbers), not ordinary mentions of named agents or delegation. Do not add the anchor manually. Review semantic policy overlaps separately. Preserve original bytes; use original installer or operator-approved reconciliation, never strip unrelated content. |
| Managed layout changed | Restore original physical/alias layout or have operator reconcile from backup. Do not edit manifest to pretend ownership. |
| Workspace lock held | Another cooperating installer is running. Identify and allow it to finish; no lock file to delete. Do not run a second process to bypass. |
| Check returns 1 | Missing installed state or requested configuration differs. Inspect preview; use the same explicit target and arguments. |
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

## CBM host provisioning

Use [CBM operations and recovery](cbm-operations.md) for trusted status, native lifecycle, configuration collisions and safe removal. For an executable/path or optional capability failure, inspect native output; no version or permission preflight is required. Never change repository permissions, delete caches or force takeover. Old inactive unapproved staging may be detached with the explicit `transition --confirm`; approved or modified staging needs original owning recovery/removal. Hardened leases, compatibility and intent recovery are still documented for `--hardened` users.

## Chat management and CBM collection issues

Use [management](management.md) for command mapping. For a container use `discover` or an explicit `register`/`index` request; trusted mode accepts non-Git roots and linked worktrees where the native build supports them. Discovery does not index. If a collection name conflicts, explicitly remove the old advisory record. If a Task-Clerk brief naming Linear lacks tools, inspect [MCP configuration and diagnosis](extensions.md#diagnose-and-correct-task-backend-access), explicitly required server selection, effective host permissions and a fresh-session read-only backend invocation. For the default `taskmaster` backend, see [Task-Clerk blocked on taskmaster](#task-clerk-blocked-on-taskmaster). Never grant wildcard tools to make CBM work.

## Task-Clerk blocked on taskmaster

A brief with the default backend returns `Status: blocked` when the `taskmaster` command cannot be used. Read the reason in the result, then check the cause against this list. Do not switch to Linear unless the brief names it.

- **Command not found, or version below v0.1.0-RC1.** Install or update `taskmaster` and confirm its PATH from inside the session that runs Task-Clerk. See [operator setup](operator-setup.md#task-clerk-backend-taskmaster).
- **Denied call, or a permission prompt that could not be answered.** This is an operator decision. Answer the prompt or add an allow rule yourself, with the narrowest pattern that works. Task-Clerk does not retry the call by another route.
- **Shell profile disabled.** Bash is unavailable, so `taskmaster` cannot run. Restoring inherited Bash for Task-Clerk is an operator decision; see [read-only shell](readonly-shell.md).
- **Upgraded installation, unexpected block.** Earlier installations that gave Task-Clerk another task tool now expect `taskmaster` unless the brief says `BACKEND: linear`. Either install `taskmaster` or name the backend the brief needs.
- **Exit 7 or 8, or a timeout on a write.** This is an uncertain write. Do not repeat it. Read the state the operation requires, as described in [Task Clerk](task-clerk.md#task-backends), and report it.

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
- **Build-Plan blocks on status.** The plan's `status` is not `approved`, so no preview or create runs for it. `plan_tool.py` does not check `status`; Build-Plan does. Only the main thread sets `approved`, after the owner approves the plan.
- **Build-Plan blocks on project creation.** The brief does not name the project that the owner's approved preview listed. No approval covers creating it. Show the owner the preview again, and create the project only when the owner approves a preview that lists it.
- **The workflow stops on `backend info`.** `configured_mode` or `mode` reads `server`. The main thread's set-up check stops the workflow before any planner starts, and Build-Plan refuses the same way at preview and create. Server mode refuses graph writes, so the plan is never imported without its parent and dependency links, and no project is created. Check the backend configuration yourself; the workflow does not change it.
- **Task-Clerk returns `blocked` for the tasks workflow.** With the `taskmaster` backend, the usual causes are a missing or old command, a denied prompt, or a disabled Task-Clerk shell profile. See [Task-Clerk blocked on taskmaster](#task-clerk-blocked-on-taskmaster) and [operator setup](operator-setup.md#planning-and-task-workflow-tasks-group). With Linear, the usual cause is no selected Linear MCP registration; see [operator setup](operator-setup.md#linear-backend-for-the-tasks-group).
- **An import write returned exit 7 or 8, or timed out.** The write is uncertain. Nobody replays it. Task-Clerk reads the tickets, matches them by `spec_id` or `Spec-ID:`, and reports which ones exist. Only then does Build-Plan create what is missing, with the owner's authority.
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
