# Operator setup and per-repository indexing

[Agent management](../references/agent-management.md) · [CBM installation](cbm-installation.md) · [Knowledge operations](knowledge-operations.md)

This is a fresh-operator checklist, not permission to modify an existing harness. The agent installer, account-level CBM, managed knowledge, native graph inventory and live client loading are separate. Do not reinstall or reindex an already working subsystem to make the checklist appear complete. The examples assume an ordinary non-root Linux user, the skill at `.agents/skills/tokenmiser`, and `repos/` as a container of independent checkouts. Adjust only explicitly authorised paths. No implicit permissions, commit, push, scope revocation, root unregister, graph deletion, service stop or harness configuration changes. These examples are decision branches: execute one command at a time, inspect the exit and output, and do not paste mutating examples as one script.

## Model and Claude Code prerequisites

These are provider and Claude Code requirements, not TokenMiser controls. The installer does not check them, so confirm them before installing or upgrading agents.

- Sonnet 5.6 and Opus 5.6 need Claude Code v2.1.354 or later. This covers the Engineer, Diagnostics and Reviewer tiers and their Advanced variants, and the planning agents Coordinator, Create-Plan and Build-Plan. No separate minimum is stated here for the Haiku 5.5 tiers (Investigator, Documentarian and Task-Clerk).
- Opus 5.6 is a [Covered Model](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention#model-specific-data-retention-requirements). It requires 30-day data retention unless your organisation qualifies to use it under [zero data retention](https://code.claude.com/docs/en/zero-data-retention#model-availability-under-zdr). Engineer-Advanced, Diagnostics-Advanced and Reviewer-Advanced request `claude-opus-5-6` and are installed with the `engineer`, `diagnostics` or `reviewer` groups. Coordinator, Create-Plan and Build-Plan also request `claude-opus-5-6`, without being Advanced tiers, and are installed with the `tasks` group. An installation that selects `tasks`, including a default install, therefore needs this eligibility even if it never uses an Advanced tier. For a zero-data-retention organisation these agents cannot run without that eligibility, so confirm it before authorising an Advanced tier or installing `tasks`.
- Claude Sonnet 5.6 is not listed as a Covered Model on those pages (checked 2026-12-28). Model settings are described in the [Claude Code model configuration](https://code.claude.com/docs/en/model-config) page.

## git-workflows skill

Every `install` sets up the `git-workflows` skill (Git, GitHub and GitLab), whatever `--agents` selects, including an install over an older release and an `add` that creates the installation. `add` and `remove` on an existing installation, `upgrade` and `rollback` leave it alone, so run `install` after an upgrade.

1. **Submodule.** If `skills/git-workflow` in the TokenMiser checkout is missing or empty, the installer runs `git submodule update --init skills/git-workflow` there, which fetches the pinned commit. The URL in `.gitmodules` is SSH, so SSH access is needed to clone, although the repository is public; load a passphrase-protected key into an SSH agent first. The rules for an incomplete checkout, a release archive and the `NOTICE` are those of the [taskmaster submodule](#what-the-installer-sets-up).
2. **Skill.** Copy `SKILL.md`, `LICENSE`, `references/`, `scripts/`, `template/` and `assets/` into the target's `.claude/skills/git-workflows` (through the `.agents/skills` alias where the harness has it). The submodule's `README.md`, `docs/`, `agents/` and `tests/` are not copied. The copied files are recorded in `.claude/tokenmiser-git-workflow.json`, apart from the release manifest.

TokenMiser runs nothing from the skill, including `scripts/install.sh`, and installs no dependency. The skill states what its helpers need (Linux and Python 3.12 or later, plus `gh` or `glab` for forge work).

`--dry-run` previews both steps without cloning or writing. `check` exits 1 when the target has no `git-workflows` skill, or when TokenMiser's copy differs from what `install` would leave. `--no-git-workflow`, or `TOKENMISER_NO_GIT_WORKFLOW=1` (no other value), leaves all of it alone, including a copy installed earlier. If the step cannot run, TokenMiser's own installation still completes with exit status 0 and prints a `WARNING`.

Ownership follows the same rules as the taskmaster skill: a `.claude/skills/git-workflows` that TokenMiser did not write is never overwritten, adopted or removed; a file you edited in TokenMiser's copy stops the update of that copy; and `uninstall` removes only the recorded files that are unchanged, together with the Python bytecode (`__pycache__`) of those scripts. A `git-workflows` skill at user level can shadow the project copy; which one loads is the client's choice.

## Task-Clerk backend (taskmaster)

Task-Clerk writes through the `taskmaster` command by default, run through Bash, unless its brief says `BACKEND: linear`. The installer can [set up the skill and the command](#what-the-installer-sets-up), but TokenMiser does not configure, test or parse `taskmaster`, and it writes no `taskmaster` permission. The rest of this section lists operator actions on the host that runs Claude Code.

`taskmaster` is not publicly distributed. It comes from the private submodule `skills/taskmaster`, or from your own approved source. Task-Clerk supports only `taskmaster` (the default) and Linear (only when the brief names `BACKEND: linear`). Other trackers that earlier Task-Clerk versions could reach no longer work, and Task-Clerk never falls back to them or between the two supported backends.

1. Have `taskmaster` v0.1.0-RC1 or later, and the `taskmaster` skill that Task-Clerk uses, in place: either [let the installer set them up](#what-the-installer-sets-up) or install them from your own approved source. Make the `taskmaster` command resolve on the PATH that Claude Code's Bash tool uses for Task-Clerk, and confirm it from inside the session that runs Task-Clerk. A shell you open yourself may differ.
2. Check the version with the same commands the Task-Clerk template uses. Run them yourself; the installer does not run them.

   ```bash
   taskmaster --version
   taskmaster backend info --format json
   ```

   When Task-Clerk checks the backend, a version below v0.1.0-RC1, an unavailable backend or a missing `taskmaster` skill is reported as `blocked`, and Task-Clerk stops and reports it.
3. Expect prompts. TokenMiser installs no permission for `taskmaster`, so each call goes through Claude Code's permission check and can prompt. A prompt that cannot be answered blocks the brief; Task-Clerk does not retry it by another route. In `dontAsk` mode, Claude Code denies every call that would otherwise prompt, so `taskmaster` calls are blocked unless an allow rule covers them.
4. If you want fewer prompts, add allow rules yourself, as described below. TokenMiser does not write them into any settings file.
5. Check the checkout's `.git` directory and the directories above it. `taskmaster` refuses board commands and documents that group or others can write, or that sit below such a directory. Its message may say only that the input is invalid. A umask such as `0002` or `0007` makes new files and directories group-writable, and `git init` under it leaves `.git` writable by group; either triggers this. The [troubleshooting](troubleshooting.md#taskmaster-refuses-a-document) page gives the find command and the repair.

### What the installer sets up

When the selection includes Task-Clerk (`task-clerk`, `tasks` or a default install), `install` also does the following, after TokenMiser's own files are written. `add` does it only when it newly selects Task-Clerk; adding or removing other groups leaves the skill and command alone.

1. **bd and Dolt.** A `bd` or `dolt` that is not on PATH is downloaded and installed if you agree, or pass `--install-tools`; see [bd and Dolt](#bd-and-dolt). The download follows the submodule step, so that nothing is fetched when `taskmaster` cannot be installed.
2. **Submodule.** If `skills/taskmaster` in the TokenMiser checkout is missing or empty, run `git submodule update --init skills/taskmaster` there. This fetches the pinned commit over SSH from the private repository; it never follows the branch head. A release archive has no `.git` and no submodule, so it cannot clone. SSH cannot prompt during this step, so load a passphrase-protected key into an SSH agent first. Only a missing or empty directory is cloned, and the installer never forces a checkout. Any other incomplete checkout is left as it is: move it aside and run `install` again. Your files stay in the moved copy and local commits stay in the module data under TokenMiser's git directory, but changes staged in the submodule are reset. Stopping the installer during the clone also stops git and SSH. When the checkout is not at the pinned commit, or has local changes, the installer prints a `NOTICE` and uses it as it is.
3. **Skill.** Copy `SKILL.md` and `references/` into the target's `.claude/skills/taskmaster` (through the `.agents/skills` alias where the harness has it). TokenMiser records the copied files in `.claude/tokenmiser-taskmaster.json`, apart from its release manifest.
4. **Command.** Run `python3 -I -B skills/taskmaster/install.py --global`, taskmaster's own per-user installer. It writes `$XDG_DATA_HOME/taskmaster/install/` (default `~/.local/share`), `~/.local/bin/taskmaster` and the `uv` cache, and may download packages. It needs Python 3.12 or later, `uv`, `bd` and Dolt. Put `~/.local/bin` on the PATH that Task-Clerk's Bash uses; if `taskmaster` is still not on PATH after the installer succeeds, `install` reports the step as incomplete. Its closing "Register it with ..." advice does not apply: skip it, because a user-level copy (`--harness claude`) would shadow the project's skill.

**Prerequisites.** Before running that installer, and in `--dry-run`, TokenMiser lists together every unmet check it makes and does not run the installer until the list is empty. These are not all of the installer's own checks: it may still refuse, for example for an old `uv`, a `~/.local/bin/taskmaster` it does not manage or a leftover install directory.

- Python 3.12 or later, and `uv`, `bd` and Dolt on PATH. Each tool's file must be owned by you or root and not be writable by group or others. `uv` is not checked once a runtime is installed.
- For `bd` only, the directories that hold it, and every directory above them, must pass the same rule, because `taskmaster` enforces it when it runs. Any `bd` on PATH that passes is enough.
- `$XDG_DATA_HOME/taskmaster/install/`, `~/.local/bin` and every directory above them must pass the same rule and not be symbolic links. A umask of `0002` often leaves `~/.local` group-writable.

TokenMiser prints the `chmod go-w` command for you to run; it never changes permissions, never replaces a tool that is on PATH, and installs neither Python nor `uv`. It also warns, without stopping, when `taskmaster` would refuse board commands: a writable project or `.git` directory (or one above it), a git directory not named `.git`, or a writable directory on the way to its configuration directory, `$XDG_CONFIG_HOME/taskmaster` (default `~/.config/taskmaster`). Under a umask that leaves group or others write on, it prints a `NOTE` (see [Taskmaster refuses a document](troubleshooting.md#taskmaster-refuses-a-document)).

`--dry-run` previews these steps without downloading, cloning, writing or running anything, and `check`, which never downloads, reports the state of the skill and command. `check` exits 1 when Task-Clerk is selected and there is no `taskmaster` skill (in the target or `~/.claude/skills`) or no `taskmaster` command on PATH; ones you provide yourself count. `--no-taskmaster`, or `TOKENMISER_NO_TASKMASTER=1` (no other value), leaves all of it alone, including a copy installed earlier.

If a step cannot run (no access to the private repository, a missing prerequisite, or a failed installer), TokenMiser's own installation still completes with exit status 0 and prints a `WARNING` that the taskmaster step is incomplete. Fix the reported cause and run `install` again.

Ownership of the skill copy:

- A `.claude/skills/taskmaster` that TokenMiser did not write is never overwritten, adopted or removed. A file you edited in TokenMiser's copy stops the update of that copy, as does a file of yours where a new version needs a file or a directory.
- `uninstall`, or removing Task-Clerk from the selection, removes only the recorded files that are unchanged. It does not remove the command or runtime, which all your projects share; if a runtime is installed, use `python3 -B ~/.local/share/taskmaster/install/install.py --uninstall` for that.
- `uninstall` also leaves `bd` and `dolt` in `~/.local/bin` and names those it finds there. TokenMiser keeps no record of having installed them.
- `upgrade` and `rollback` do not touch the copy or the command. Run `install` after an upgrade.
- A `taskmaster` skill at user level can shadow the project copy; which one loads is the client's choice.

### bd and Dolt

`install` looks for `bd` and `dolt` on PATH. It never replaces one that is there, however old or untrusted; the prerequisite check reports it as above. For those that are missing, on Linux x86_64 or arm64, it asks before it writes anything, naming each tool, its version, its destination and the download size, and saying that they send usage metrics by default and that TokenMiser turns these off for your user once they are installed (see [usage metrics](#usage-metrics-of-bd-and-dolt)). The question ends with `[Y]/n`:

- Enter, `y` or `yes` downloads them. `n`, `no` or end of input (Ctrl-D) skips them: the rest is installed, with the taskmaster `WARNING`. Any other answer asks again. Ctrl-C stops the installer with nothing changed.
- Nothing is asked unless both input and output are a terminal, and then nothing is downloaded. Scripts, CI and agent shells pass `--install-tools`, which answers yes without asking.
- `--dry-run` never asks. In a terminal it says that it would, and previews the rest as after a yes. Elsewhere, without `--install-tools`, it says that the tools would not be downloaded and previews the run without them. `check`, `upgrade` and `uninstall` never ask or download, and `--no-taskmaster` skips the whole step.
- Nothing is offered or downloaded, with or without `--install-tools`, when Python is older than 3.12 with no newer one on PATH, `uv` is missing and no `taskmaster` runtime is installed, or the `skills/taskmaster` source cannot be had. If the clone then fails, nothing is downloaded either.

On a yes it downloads each pinned archive over HTTPS, checks its size and SHA-256, takes only the executable and installs it in `~/.local/bin` with mode `0755`:

| Tool | Release | Installed as |
| --- | --- | --- |
| beads | [v1.5.1](https://github.com/gastownhall/beads/releases/tag/v1.5.1) | `~/.local/bin/bd` (about 170 MB; needs glibc 2.34 or later) |
| Dolt | [v2.9.1](https://github.com/dolthub/dolt/releases/tag/v2.9.1) | `~/.local/bin/dolt` (about 130 MB, statically linked) |

- `~/.local/bin` must be on PATH, for this command and for Task-Clerk's Bash. If it is not, the tools are installed but count as missing, so taskmaster's installer is not run: add the directory to PATH and run `install` again, which downloads nothing.
- A file already at either path is never overwritten. If it is not the pinned executable, the installer says so and leaves it.
- On another system or architecture, the installer says so, downloads nothing and carries on. Install the tools yourself.
- A failed download leaves the rest of the installation in place, with the taskmaster `WARNING`; run `install` again.
- Each tool that `install` has just downloaded has its usage metrics turned off for your user; see [usage metrics](#usage-metrics-of-bd-and-dolt).
- These releases are newer than the builds `taskmaster` has qualification evidence for (bd 1.4.0-rc.4 and Dolt 2.8.0). Its version checks are advisory and do not refuse them. A check on x86_64 on 2026-12-31 installed both through `install` and ran taskmaster's installer; `taskmaster --version`, `backend info`, and in embedded mode `project create`, `ticket create` and `ticket list` succeeded. `backend info` reports `qualified: false`. Dolt server mode, other operations and arm64 were not run, so this is not a qualification.
- To keep your own versions, put them on PATH before installing, or pass `--no-taskmaster`.

### Usage metrics of bd and Dolt

Both tools send usage metrics by default. Straight after it downloads one, TokenMiser runs that tool's own command, as you, from an empty temporary directory, and prints the command that turns the metrics back on:

| Tool | Turned off with | Kept in | Turned back on with |
| --- | --- | --- | --- |
| bd | `bd metrics off` | `~/.config/bd/config.yaml`, also when `XDG_CONFIG_HOME` is set | `bd metrics on` |
| Dolt | `dolt config --global --add metrics.disabled true` | `~/.dolt/config_global.json`, or under `$DOLT_ROOT_PATH` when that is set | `dolt config --global --unset metrics.disabled` |

- Only a download made by that run is affected. A `bd` or `dolt` that was already there, on PATH or as the pinned file in `~/.local/bin`, is not run or changed; turn its metrics off yourself if you want that. A value already in your settings, from an earlier copy of the tool, is replaced with off.
- `--dry-run`, `check`, a `n` answer and a failed download run neither tool.
- If the command fails, or takes more than 60 seconds, the installation carries on and prints a `WARNING` with the command to run. Treat that tool's metrics as on until you have run it.
- `uninstall` leaves both settings.

**Where the settings hold.** Observed on 2027-01-01 with the pinned `linux-amd64` releases in temporary home directories, tracing program starts and connections; each tool sends from a `send-metrics` child process.

| Run | Observed |
| --- | --- |
| bd run with your home directory: `version`, `init`, `create`, `list`, embedded and shared server | No metrics sent |
| Dolt run with your home directory: `version`, `init`, `status`, `sql`, `log`, `commit`, `gc`, `sql-server` | No metrics sent |
| Dolt started by bd (shared server mode: `version`, `config`, `init`, `sql-server`) | No metrics sent; with Dolt's setting on, `version` and `sql-server` each sent |
| bd run by `taskmaster`: `backend info`, `project create`, `ticket create`, `ticket list`, embedded | No metrics sent, but not because of your setting: `taskmaster` gives bd a temporary home and sets `BD_DISABLE_METRICS=1` itself. Those commands did not run `dolt` |
| `taskmaster`'s installer, checking `bd version` and `dolt version` | No metrics sent, but not because of your setting: each check gets an empty temporary home, and the installer sets the tools' opt-out variables itself, which also stops Dolt's release check. TokenMiser runs that installer on each `install` that has its prerequisites |

Any other run with a different home directory, such as a container, a CI job or `sudo`, does not see your settings either. `taskmaster` server mode, bd's proxied-server mode, a server left running for long, remote operations and arm64 were not observed. With metrics off, `dolt version` still asks for the latest Dolt release; that is not a usage metric, and TokenMiser leaves it.

### First project

The `tasks` workflow creates the project itself, after you approve the import preview. To create one yourself, run this from the harness root:

```bash
taskmaster project create KEY --name "NAME" --format json
```

In a Git worktree the board is kept in the repository by default: new files under `.beads/`, and `.beads.gate.lock` beside it, which `git status` shows. Leave both in place. Unless you mean to commit the board, add `/.beads/` and `/.beads.gate.lock` to `.gitignore` or `.git/info/exclude`. `--storage central` keeps the board under `$XDG_DATA_HOME/taskmaster/projects/` instead. The repository and every directory above it must not be writable by group or others.

`taskmaster` runs Beads embedded by default, so no Dolt server is needed (the `dolt` command still has to be installed). Leave `beads.storage_mode` at its default: in server mode `project create` and dependency and parent writes are refused (see the submodule's `references/beads.md`).

### Allow rules for taskmaster (operator action)

Claude Code permission rules are `Bash(pattern)` entries under `permissions.allow` in a settings file for your scope. The [Claude Code permissions documentation](https://code.claude.com/docs/en/permissions) (checked 2026-12-28) states that:

- `*` matches any text, so `Bash(taskmaster ticket list *)` allows that subcommand only.
- Rules are evaluated in this order: deny, then ask, then allow.
- Every part of a compound command must be allowed.
- A Bash rule matches the command text, not the program behind it, so it is not a security boundary.

A narrow example that allows only read subcommands (the subcommands are illustrative; allow the ones your briefs use):

```json
{
  "permissions": {
    "allow": [
      "Bash(taskmaster ticket list *)",
      "Bash(taskmaster ticket get *)",
      "Bash(taskmaster board ready *)"
    ]
  }
}
```

Leave writes (for example `ticket create-many`, `ticket update-many`, `ticket update`, `ticket close`, `comment add`, `dependency add-many`) without an allow rule, so that each write prompts for review. A broad rule such as `Bash(taskmaster *)` lets any agent with Bash write tickets, not only Task-Clerk. Choose patterns as narrow as practical and review them when briefs change.

## Planning and task workflow (tasks group)

Install the `tasks` group only where you intend to run the [planning and task workflow](task-workflow.md). A default install (no `--agents`) selects every group, so it includes `tasks`: the Coordinator, Create-Plan and Build-Plan agents (three Opus 5.6 agents), the `plan_tool.py` helper and the `tokenmiser-tasks` skill, which the model can invoke because it does not set `disable-model-invocation`. To leave the group out, name the groups you want instead of relying on the default, for example `--agents engineer reviewer documentarian task-clerk`; the installer adds Investigator and Diagnostics as dependencies. Preview with `--dry-run` first. To remove the group from an existing installation, use `remove --agents tasks`, which is dependency-aware. The `tasks` group depends on six other groups. The workflow writes every ticket through Task-Clerk, so Task-Clerk's shell profile must be `inherited` for the `taskmaster` backend. The installer prints a notice when it is not.

The planning agents create nothing at plan approval. A project or ticket is created only by Build-Plan in `create` mode, after you approve a preview that lists it.

### Taskmaster for the tasks group

Everything in the [Task-Clerk backend (taskmaster)](#task-clerk-backend-taskmaster) section applies. In addition:

- Before the first planner starts, confirm that `taskmaster --version` reports v0.1.0-RC1 or later, that `taskmaster backend info --format json` works, and that the `taskmaster` skill is available, all from the session that runs Task-Clerk. The workflow records the checked version in every brief.
- The planning workflow stops at its early backend check, before any planner starts, when `configured_mode` or `mode` in `backend info` reads `server`. Build-Plan refuses the same way at preview and create, and it never imports a plan without its parent and dependency links. Check this before you plan, not after.
- The project named in the plan must already exist, or be listed in the preview. A listed project is created only after you approve that preview.
- Planning writes (`ticket create-many`, `ticket create`, `dependency add`, `ticket update`, `comment add`) prompt unless you add an allow rule. Keep the write rules unallowed, as above, and approve each prompt you have reviewed.

### Allow rules for the task workflow

Fewer prompts come from narrow rules that you write yourself. TokenMiser writes none. In one non-interactive run on 2026-12-30 (Claude Code 2.1.332), Claude Code ignored a project allow rule in an untrusted workspace and refused the command. That run tested only the `init` rule, so check each rule below in a trusted workspace before you rely on it. Keep each rule to one exact form, and do not use a bypass mode or a broad wildcard (for example `Bash(*)`, `Bash(taskmaster *)` or a `Read` rule for a whole home directory) to avoid prompts. Candidates for the workflow's reads:

- **The installed `taskmaster` skill.** A `Read` rule for that skill's directory only, so Task-Clerk can open its reference cards. Check the path syntax of `Read` rules in the Claude Code permissions documentation.
- **Taskmaster read subcommands.** Those the briefs use: `--version`, `backend info`, `project list`, `project get`, `ticket list`, `ticket get`, `ticket search`, `board ready`, `board blocked`, `board active`, `dependency list`, `dependency cycles` and `comment list`. Allow each one you use, for example `Bash(taskmaster ticket get *)`, where the `*` stands for that subcommand's arguments only.
- **The plan helper's read-only subcommands.** `check` and `digest` only read a plan. `emit` writes to its `--out` directory, which the workflow sets to `.tokenmiser/import/<slug>/`, so leave it to prompt. `init` creates `.tokenmiser/` and its decision log in the checkout, so it is also a write. In an interactive session, leave its prompt for the operator to approve. TokenMiser recommends no allow rule for it; the note under [allow rules](#allow-rules-for-the-task-workflow) says what a non-interactive run needs.
- **The clock.** The exact format the decision log uses.
- **Read-only git.** Exact forms, such as `git status`. A pattern such as `git diff *` also matches `--output=<file>`, which writes a file, so use exact forms only.
- **The project's test command.** Its exact form, as the project documents it, which Engineer and Diagnostics run.

```json
{
  "permissions": {
    "allow": [
      "Bash(taskmaster --version)",
      "Bash(taskmaster backend info --format json)",
      "Bash(taskmaster ticket get *)",
      "Bash(python3 .claude/tokenmiser/plan_tool.py check *)",
      "Bash(python3 .claude/tokenmiser/plan_tool.py digest *)",
      "Bash(date -u +%Y-%m-%dT%H:%M:%SZ)",
      "Bash(git status)"
    ]
  }
}
```

The host cannot match a command that holds shell variables, substitutions, chaining or pipes. The former three-line set-up block was such a command, and the permission check refused it in the 2026-12-30 runs. The set-up step is now `python3 .claude/tokenmiser/plan_tool.py init`, run from the checkout root (see [set-up command](task-workflow.md#set-up-command)). It is a plain command, but it writes. In a non-interactive run it needs an exact-command allow rule in a trusted workspace, or it is refused. In one run on 2026-12-30 (Claude Code 2.1.332), a project allow rule was ignored in an untrusted workspace and the command was refused; with trust recorded, the command ran with no denial. TokenMiser does not add or recommend that rule, so the operator decides. Interactively, the operator can approve the prompt; that was not observed. Leave writes without a rule, for example `ticket create-many`, `ticket create`, `ticket update`, `comment add`, `dependency add` and `project create`, so that each write prompts for review.

### Linear backend for the tasks group

Use Linear only when the owner names it in the plan's decision. A plan has one backend, and Task-Clerk never falls back between Linear and Taskmaster.

- Linear needs the Linear MCP registration selected for Task-Clerk. A fresh install inherits the host's MCP servers, so a configured Linear registration is already available. If you have narrowed Task-Clerk to named servers, add the actual registration name as described in [task backend access](extensions.md#diagnose-and-correct-task-backend-access). Check it in a fresh session with `/mcp`.
- Creating a Linear project needs a team key. Labels that the preview lists are created at import.
- Linear has no dry run. The preview is a summary that the server has not validated, so approve it on that basis.
- Linear issues have real assignees. Agents never assign a person. They start work by moving an issue to a started state and commenting the actor.
- Linear can return stale reads after a write. Task-Clerk re-reads the state before any retry and never repeats an uncertain write blind.

## Establish the actual baseline

Run from the authorised host, not an unrelated execution container. Set `SCRATCH` to the existing session scratchpad (not a guessed `/tmp` path). Keep command output and private internal metadata there. The following commands are read-only in intent. Use `git --no-optional-locks` to avoid optional index refresh writes; compare the before and after snapshots. The nested repository status may expose pre-existing work; do not stage or clean it.

```bash
HARNESS="$HOME/Work/projects/harness"
TM="$HARNESS/.agents/skills/tokenmiser"
INSTALLER="$TM/scripts/install.py"
CBM="$TM/scripts/cbm.py"
KNOWLEDGE="$TM/scripts/knowledge.py"
# Set SCRATCH to your actual existing session scratchpad before recording evidence.
run() { printf 'Command:'; printf ' %q' "$@"; printf '\n'; "$@"; rc=$?; printf 'Exit: %s\n' "$rc"; return "$rc"; }
run git --no-optional-locks -C "$HARNESS" status --short --branch --untracked-files=all
run git --no-optional-locks -C "$HARNESS/.agents/skills" rev-parse --show-toplevel
run git --no-optional-locks -C "$HARNESS/.agents/skills" status --short --branch --untracked-files=all
run git --no-optional-locks -C "$TM" rev-parse --show-toplevel
run git --no-optional-locks -C "$TM" status --short --branch --untracked-files=all
run python3 -B "$INSTALLER" --version
```

Retain the actual output and exit codes. Read any actual harness-specific handover before changing knowledge behaviour. If a previous indexing driver ran, review its actual logs and results from the session scratchpad. The driver results are claims until compared with current native status; a truncated log, absent result or failed poll is unknown, not success. Confirm the driver is finished (identify the actual process from its recorded PID or process listing, not a guessed PID) before running another driver. Do not kill it or restart CBM to force completion. If still running, report that state and do not overlap indexing.

### Diagnose empty skill reads

```bash
run readlink -f -- "$TM/SKILL.md"
run stat -- "$TM/SKILL.md"
run wc -c -- "$TM/SKILL.md"
run sha256sum -- "$TM/SKILL.md"
run sed -n '1,25p' -- "$TM/SKILL.md"
```

Check actual physical path, byte count, version and exit status. If shell output is nonempty but a tool returns nothing for the same bytes, investigate the tool/output channel; if the file is empty or missing, investigate the checkout and alias. Do not reconstruct it from assumptions. `disable-model-invocation: true` prevents automatic model invocation; it does not make the file empty or prohibit the documented deterministic CLI. Do not use tool availability as proof that the skill loaded.

## Agent installation and aliases

Always pass the absolute harness root with `--target` for install/check/list/uninstall, especially when running from the skill directory. A default cwd within the source package or `.agents`/`.claude` is refused; explicit install/add/remove into source or provider directories are also refused. No upward target guessing. An explicit `check`/`list`/`uninstall` can inspect a mistakenly installed source directory with its owning installer. Elsewhere cwd remains the default, so inspect dry-run `Target:` and do not run from an arbitrary subdirectory.

```bash
run python3 -B "$INSTALLER" list --target "$HARNESS"
run python3 -B "$INSTALLER" check --target "$HARNESS"
# For a fresh install, or same-version desired-set reconfiguration, preview first:
run python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --dry-run
# Only after reviewing preview and authorising the exact write scope:
run python3 -B "$INSTALLER" install --target "$HARNESS" --agents all
run python3 -B "$INSTALLER" check --target "$HARNESS"
```

On a fresh target, `list` can report an empty installed set and `check` exits 1 for missing desired state; exit 2 indicates an invalid target, conflict or other error. An existing installation must pass its owning release’s check before replacement. With this release, `check` also exits 1 while Task-Clerk's `taskmaster` skill or command is missing; `check --no-taskmaster` checks TokenMiser's files only. All seven groups yield twelve definitions. Supported `.claude/agents` and `.claude/skills` aliases may write into `.agents/agents` and `.agents/skills`, including separate Git repositories/submodules. The installer prints warnings for planned changes to shared physical directories, on dry-run and apply. Review their Git status first; warnings are not a second confirmation protocol, and do not imply that the target is inside one specific Git repository. Do not stage generated files automatically. `list` returns logical and physical relative paths plus expected SHA-256 from the verified ownership manifest `.claude/tokenmiser-install.json`; it is not an observed file hash or Git status. A shared `AGENTS.md` block, if selected, is separately identified. Use `check` for owned file integrity; compare before/after Git status to distinguish new output from pre-existing dirty files. `check` does not validate live agent loading.

To remove the restricted knowledge skill only while retaining the current agent selection, preview `install --target "$HARNESS" --no-knowledge --dry-run`, then apply only if authorised. This removes the seven owned knowledge skill/reference files, not the global store. The original owning installer’s `uninstall --target "$HARNESS" --dry-run` previews removal of owned agent files, rules, runtime skills/helpers and its manifest; it preserves unrelated files and supported aliases. Directories may remain. Modified managed files or ownership conflicts require review, not deletion by hand. For an earlier installation follow [in-place upgrade and recovery](user-guide.md#clean-replacement-and-recovery). The upgrade verifies the installed files before it changes anything and refuses drift; if it refuses, use the original owning installer. Reconcile recorder hooks separately if their source path or implementation changes. CBM trusted component version and knowledge storage schemas are unchanged; do not detach CBM or recreate knowledge merely for agent replacement.

**Upgrading an earlier installation.** Run `install --target "$HARNESS"` from the new release's `scripts/` directory: over an older installation it upgrades first, then carries on, including the `taskmaster` set-up and `--install-cbm`. Preview with `--dry-run`, and pass `--backup-dir` to a new private directory to be able to roll back with `install.py rollback --target "$HARNESS" --backup-dir "$BACKUP"`; without it no backup is made. `install.py upgrade` (or `upgrade.py`, which takes the same options) performs the upgrade without setting up `taskmaster`. The installed files are checked against the checksums in the installation's own manifest, which detects accidental edits only; each mismatched file is listed and nothing changes. `upgrade --ignore-hashes`, which needs `--backup-dir`, skips the check and overwrites edited or missing managed files and deletes edited files the release no longer renders; use it only after reviewing its dry-run output. Keep the recovery bundle private. The bundle restores only files that match the recorded before or after bytes. See [in-place upgrade and recovery](user-guide.md#in-place-upgrade-preferred) and [upgrade verification](security-model.md#upgrade-verification-and-recovery).

## Trusted CBM and client readiness

With no CBM binary on the host, the opt-in [pinned download](cbm-installation.md#optional-pinned-download-with-the-installer) (`install --install-cbm`) can provide `~/.local/bin/codebase-memory-mcp` and a per-repository `.mcp.json` entry. That entry is separate from the `cbm.py` integration below: do not run `cbm.py install` on top of it (see [keep it apart](cbm-installation.md#keep-it-apart-from-cbmpy)).

```bash
run python3 -B "$CBM" doctor
run python3 -B "$CBM" status
# Only if no trusted/external integration exists and the operator approves setup:
run python3 -B "$CBM" plan --binary "$HOME/.local/bin/codebase-memory-mcp"
# Inspect legacy state first if reported; do not automatically transition it.
run python3 -B "$CBM" install --binary "$HOME/.local/bin/codebase-memory-mcp" --start --systemd
run python3 -B "$CBM" client-config
run python3 -B "$CBM" verify --cwd "$HARNESS" --result-only
```

`client-config` emits configuration examples, not a write. When missing, `doctor`/`client-config` explain the next step. Native `verify` is an active MCP session and may cause native-configured watches/auto-indexing. It does not establish that the actual harness connection works. A PATH executable and relative `CBM_CACHE_DIR`/`CBM_RUNTIME_DIR` can resolve differently depending on launch cwd/environment; compare the existing `.mcp.json` entry with `client-config`'s absolute executable and stored environment. Do not overwrite conflicting registrations, `.mcp.json`, client settings or submodule pointers without explicit operator approval. Confirm actual cache/runtime identity rather than assuming relative and absolute paths refer to the same data. Do not stop/restart a shared daemon solely for diagnosis.

## Knowledge setup after registry readiness

```bash
run python3 -B "$KNOWLEDGE" status --json
run python3 -B "$KNOWLEDGE" status --harness "$HARNESS" --json
run python3 -B "$KNOWLEDGE" bundle list
run python3 -B "$KNOWLEDGE" scope list
run python3 -B "$KNOWLEDGE" pending
# If the exact harness is registered/enabled and prerequisites are satisfied:
run python3 -B "$INSTALLER" install --target "$HARNESS" --knowledge --dry-run
# Apply only when the preview and scope are approved:
run python3 -B "$INSTALLER" install --target "$HARNESS" --knowledge
run python3 -B "$INSTALLER" check --target "$HARNESS"
```

On a fresh store, first follow the [registry setup](knowledge-operations.md) including configure, bundle registration/mapping, harness enablement, approved scope and provisioning. Do not regenerate an existing store. Since v1.5.2, default status is aggregate with per-harness rows; `--harness` identifies the actual target. `scope_id` equals the assignment ID returned by scope create. `scope list` can inspect stale scopes without re-admitting source. A permissive process umask such as `0002` and writable current-user-owned source roots are warnings (`INSECURE_UMASK`, `WRITABLE_SOURCE_PATH`), not hard stops; private managed storage remains strict. No automatic chmod or scope closure. Review any broad or stale scope before closing it; obtain explicit operator authorisation. Review the actual harness handover where present; never infer missing information from historical notes. Independent acceptance and curation remain distinct.

## Discover, name and verify nested projects

Discovery for this workflow is `cbm.py discover "$HARNESS/repos"`, not a depth-limited `find`. The trusted scanner traverses nested directories recursively without an artificial depth cap, detects `.git` directory/file markers (including worktrees), excludes `.git`, `node_modules`, `.venv`, `target`, `.terraform`, `__pycache__` and nested directory symlinks, and reports traversal errors. It may discover nested checkout boundaries too. A result is the authoritative *candidate list for this CLI workflow*, not an exhaustive enumeration of all repos or proof of valid Git/native support. Reject a partial scan (`errors` nonempty), compare with the operator's expected count, and inspect overlapping roots. A depth-limited search may report fewer roots because of its depth cutoff and marker types, not because a previous expected count is automatically correct.

For existing jobs using the relative-path naming convention, preserve their exact historical names: path relative to the physical `repos/` container, `/` replaced by `-`, with original spelling. For example `backend/common/demo-auth` → `backend-common-demo-auth`. This convention is not injective (`a-b/c` and `a/b-c` collide); reject exact and case-folded collisions before issuing native calls, and check native existing names/root identities separately. Never rename, overwrite, delete or silently select a different existing graph. For a new naming scheme the operator must explicitly resolve conflicts before submitting work. The helper below uses this convention only; do not use its output to infer names for a previous driver that used a different mapping.

`collection-add` and `register` update optional advisory inventory only. A fresh operator may register a collection, discover, review exact roots and preview registration, then index selected roots. Indexing without registration is supported; it does not corrupt native inventory. Do not run hardened `reconcile` after trusted indexing. Trusted `status` shows local advisory roots/collections; `projects` returns the native project list, potentially paginated. These inventories have different meanings. Registration/unregistration is not an ACL and does not delete graphs.

### Verify the previous batch without resubmission

Once the prior driver is known to have stopped and its actual mapping has been reviewed, use the optional [status-evidence example](../examples/cbm_index_evidence.py) from the selected distribution. It does not submit index jobs or register roots, and creates only new scratchpad output files. Active status/list sessions may have native-configured effects; use the same selected binary, cache and runtime as the prior driver.

```bash
# SCRATCH must be the existing session scratchpad, outside the harness.
run python3 -B "$TM/examples/cbm_index_evidence.py" plan \
  --harness "$HARNESS" --container "$HARNESS/repos" \
  --output "$SCRATCH/cbm-observe-plan.json"
# Review the plan against the old log/results, including every authorised root.
# Abort on mapping differences, collisions, incomplete discovery or overlapping checkouts.
run python3 -B "$TM/examples/cbm_index_evidence.py" observe \
  --plan "$SCRATCH/cbm-observe-plan.json" \
  --output "$SCRATCH/cbm-observations.jsonl"
```

Use new filenames for each observation. For large batches use a persistent terminal or supported background mechanism. For example, launch the exact observer command with `> "$SCRATCH/cbm-observer.log" 2>&1 &` (choose a fresh filename and use a private shell umask for the log), retain `OBSERVER_PID=$!`, then `wait "$OBSERVER_PID"` in that shell. Do not launch a second observer to compensate for a timeout. JSONL records are private and flushed independently of terminal output. Plan schema 2 binds the discovered mapping to directory/device/inode and Git-marker identity, including the bounded content hash for a worktree marker file. The observer compares these before and after each status query; it does not prove source revision or detect every in-place change. Older schema 1 plans can still be read but lack the frozen checkout identity; regenerate and review a new plan when possible. The plan digest identifies the observed plan contents, not independent proof of authorisation. A plan whose mapping differs from recorded discovery is refused.

The observer records exact argv, exits, stdout/stderr, timeouts, explicit terminal failures (including retained compact error replies) and unambiguous state. It will not infer success from duplicate JSON keys or conflicting structured and JSON text responses. If the outer subprocess times out, further native calls stop because frontend termination has not been established; unqueried roots remain explicit. A partial log without a final summary is incomplete.

The native project list is checked conservatively: an explicit `projects` array of objects with `name` fields supports positive name observations; a matching row with an absolute `root_path` (or `repo_path` for other supported response variants) supports a reported root comparison. Conflicting aliases are not accepted. Other shapes remain unverified, not errors in the native implementation. Names absent from returned pages are not inferred to be globally absent, and duplicate names are ambiguous. When the native result advertises `has_more: true` and an advancing integer `next_offset`, the observer follows it through `projects --offset N --result-only` (the CLI checks native schema support), up to 64 pages. Nonadvancing or invalid cursors, unsupported offsets, page errors and the page limit leave pagination incomplete. Each page uses a separate native session; the results are not a consistent snapshot. Missing pagination metadata on the initial page is reported as not advertised. Exit 0 requires all statuses to report `succeeded`, all names to be observed on the returned pages, a reported end of advertised pagination (or no pagination advertised), and no reported root conflict; root binding may still be unknown. Exit 1 indicates incomplete or failed observations, exit 2 a setup/plan/evidence failure, and exit 130 interruption. None certifies identity, graph freshness or coverage. Compare the native schema and actual project bindings independently. No automatic retry even for failed roots.

For each root, compare the prior driver log, native terminal status, actual project name and physical source identity; inspect native pagination using supported tool schemas or native tools (do not guess unsupported CLI paging flags). If a project is absent from a partial list, report membership unverified, not missing. If a native tool returns no root binding, report identity unverified. Compare current Git state/source and actual graph coverage with the native version's supported coverage query and representative primary-source reads; success is not completeness/freshness. Report failed, stale, active, unobserved and missing projects separately. Do not delete or automatically retry any of them.

### Future approved asynchronous batches

The trusted CLI already emits JSON. `--result-only` on `index`, `index-status`, `projects` and `verify` omits the schema catalogue while retaining `protocol`, full native `result` and applicable notes. Parse `.result.structuredContent` when present; otherwise inspect `.result.content` (often JSON in a single text item). Nonzero exit remains failure/unknown, never success. When a native failure reply was received, `--result-only` now also retains that reply and an `error` field on stdout, allowing an explicit failed/cancelled status to be recorded; bootstrap/transport/schema failures may still have only stderr. Always check the exit code before interpreting stdout. `capabilities` shows schemas separately.

For **newly authorised work only**, the recipe is a reviewed, bounded background driver in the scratchpad, not an unbounded series of foreground shell calls. A synchronous `index` has a default native tool-call timeout of 1,800 seconds, which is independent of any shorter harness shell timeout; an async request requires persistent CBM and separate terminal polling. Use one in-flight submission at a time unless the native version's concurrency and resource behaviour have been validated and the operator approves a higher limit. Freeze the reviewed collision-free plan; verify names do not refer to unrelated existing graphs. For each authorised root, append and flush an intent record containing root, name, exact argv and time **before** the submission. Submit once:

```bash
# ROOT and NAME come from one explicitly approved plan row.
run python3 -B "$CBM" index "$ROOT" --cwd "$ROOT" \
  --name="$NAME" --async --confirm-index --result-only
run python3 -B "$CBM" index-status "$ROOT" --cwd "$ROOT" \
  --name="$NAME" --result-only
```

Poll status at a bounded interval (e.g. 5–10 seconds) until a documented terminal state or approved deadline; retain each response/exit, then record terminal state. Use a deadline longer than the single status call and record actual elapsed time. If submission times out, disconnects or returns ambiguous output, preserve the intent and poll only; if still uncertain, stop that root and report unknown. Never resubmit on timeout or automatically retry failed/stale roots. No shell interpolation of project names; use subprocess argument arrays, and log argv, exit, stdout/stderr and timestamps to per-run private JSONL. Store plan, driver source, launch PID, logs and terminal results in the existing scratchpad. Start the reviewed driver in the background using the harness's supported background execution or, from the host shell, `nohup python3 -B "$SCRATCH/approved-driver.py" ... > "$SCRATCH/driver.log" 2>&1 &` with actual reviewed arguments (the driver is operator-written; not supplied or launched here). Confirm the real PID/terminal results; do not launch a second driver if the first is still active. The supplied observer is a one-pass status collector, **not** this submission driver. No automatic future-clone indexing policy is introduced.

## Restart and live acceptance

After authorised changes, recheck all affected Git working trees and the manifest. Restart the harness session rather than stopping the shared native daemon. Confirm the selected installed names (twelve for all groups; compare `list` definitions with the actual live agent selector), the restricted knowledge skill when enabled, and the `codebase-memory-mcp` MCP connection in that session. A tool list from `cbm.py verify` or a static file check is insufficient. Perform a representative permitted query in the live harness, verify its project identity and current source, and report actual result/limitations. If `.mcp.json` has a conflicting or broken registration, show the proposed diff and request approval before editing it. Do not alter unrelated MCP entries or submodule configuration automatically.

Completion report: exact source/baseline, commands and exit codes, per-root prior/current state and list membership (unknown is allowed), freshness/coverage limitations, new versus pre-existing Git changes, manifest ownership, enabled/disabled knowledge state, agent/MCP live checks, outstanding decisions and next command. No commit or push unless explicitly asked.

For optional launch-time search recovery and the experimental local evaluator, see [evaluation harness](evaluation-harness.md).
