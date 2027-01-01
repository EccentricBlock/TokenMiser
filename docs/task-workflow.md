# Planning and task workflow

[Home](../README.md) · [Coordinator](coordinator.md) · [Create-Plan](create-plan.md) · [Build-Plan](build-plan.md) · [Task-Clerk](task-clerk.md) · [Operator setup](operator-setup.md#task-clerk-backend-taskmaster) · [Security](security-model.md)

The `tasks` group turns a complex objective into a reviewed plan, imports the approved plan as tickets, and then runs it stage by stage through a Coordinator and executor agents. The state lives in files under `.tokenmiser/` and in the task system, so a fresh session can resume the work.

**Status: two disposable live trials on 2026-12-30; not qualified.** The group is part of TokenMiser v1.6-RC3. The two trials ran on 1.6-Beta1 candidates; no live trial has run on 1.6-RC1, 1.6-RC2 or 1.6-RC3. The agent templates, the main-thread skill and the offline plan helper exist in this release, and offline tests cover the helper, installer selection and rendered instructions. The trials ran a triage question, plan writing and review, an import of six tickets, a blocker ticket with a dependency edge, and one Coordinator-run area that reached stage acceptance. They did not run stage 2 or later, parallel coordinators, Linear, live permission prompts, advanced tiers or a workflow commit. Their defects and limits are recorded in [runtime validation](runtime-validation.md#2026-12-30-live-trials). Offline tests do not establish model compliance, backend effects or routing enforcement. Apart from what that record shows, every behaviour described on this page is the designed behaviour, not a measured one.

## What the group installs

| Path | Content | Model and effort requested |
| --- | --- | --- |
| `.claude/agents/coordinator.md` | Coordinator: dispatches one area of one stage | `claude-opus-5-6`, effort medium |
| `.claude/agents/create-plan.md` | Create-Plan: writes one plan from an objective | `claude-opus-5-6`, effort high |
| `.claude/agents/build-plan.md` | Build-Plan: normalises a supplied plan and imports an approved one | `claude-opus-5-6`, effort high |
| `.claude/tokenmiser/plan_tool.py` | Helper with `check`, `digest`, `emit` and `init` subcommands | none (no model) |
| `.claude/skills/tokenmiser-tasks/` | Main-thread skill with `SKILL.md` and three references | none (main thread) |

The group adds two lines to the delegation rule. The Source precedence line is always present. The Task workflow line is present only when the `tasks` group is selected. Both are instructions, not runtime controls.

`tasks` depends on the six other groups: Investigator, Diagnostics, Engineer, Reviewer, Documentarian and Task-Clerk. Those dependencies are installed with it. No existing group depends on `tasks`. `--agents all` and a fresh default install include it. An upgrade never adds it unless `--agents` names `tasks` or `all`. See the [selection table](../README.md#selective-installation) and the [user guide](user-guide.md#agent-selection-and-installation-dependencies).

The installer prints a notice when the `tasks` group is selected and Task-Clerk's shell profile is `disabled`. The planning workflow reads and writes every ticket through Task-Clerk, so it cannot use the `taskmaster` backend until that profile is `inherited`.

## Workflow

The main thread owns owner contact, decisions, approvals, epic closure and acceptance. Sub-agents cannot ask the owner; they return questions to the main thread.

1. **Triage.** The main thread asks the owner once whether to plan and track an objective that is complex or multi-stage. It logs the reply. A single bounded change, question or lookup never qualifies.
2. **Set up.** After a yes, the main thread creates `.tokenmiser/`, its three directories and the decision log, and checks the checkout's `.git` and each directory above it for anything that would make `taskmaster` refuse board commands or documents (the [set-up command](#set-up-command) does both). It chooses and logs the backend, then checks through Task-Clerk the tool version, that the `taskmaster` skill is available and that one of its reference cards can be read, before any planner starts.
3. **Plan.** Create-Plan writes a plan from an objective. Build-Plan in `normalise` mode converts a supplied plan that is not in the plan format. Both return `draft-ready`, or `needs-input` when a material question needs the owner.
4. **Review.** A fresh Reviewer checks the plan against the plan-review checklist. On `changes-required` the main thread saves the report unedited under `.tokenmiser/handoff/` and briefs the plan's author once more with the plan path and `REVIEW REPORT: <path>`. Create-Plan revises its own plan in place. Build-Plan in `normalise` mode revises its own earlier normalised plan in place and never creates another. The author fixes each blocking finding, keeps `status: draft`, reruns `check` and returns `draft-ready`. A fresh Reviewer then checks the revised plan once more. After that re-review, `satisfactory-for-scope` goes on to owner approval, and anything still open goes to the owner. `incomplete` stops the workflow for the owner.
5. **Approve the plan.** The owner approves the plan. The main thread sets `backend`, `project` and `team`, sets `status: approved`, runs `plan_tool.py check` (it must exit 0), then `plan_tool.py digest`, and logs the digest. Approving the plan creates nothing.
6. **Preview.** Build-Plan in `preview` mode checks the plan, emits the ticket documents and dry-runs them where the backend allows. It creates nothing. A project that does not exist yet is listed for creation, and the preview says the server has not dry-run it. Before the main thread asks for the preview approval, it tells the owner that stage 1 follows a verified import and that each later stage follows the acceptance of the one before, without further approval, unless the owner says to hold.
7. **Approve the preview.** The owner approves the preview. That approval also authorises creating any project the preview lists. The main thread logs that approval with the manifest SHA-256 the preview returned, and passes the same SHA-256 to create as `APPROVED MANIFEST`.
8. **Create.** Build-Plan in `create` mode checks the manifest's SHA-256 against the one the preview returned, creates the listed project if it is still missing, dry-runs the manifest on Taskmaster and applies it only when the dry run is clean. Task-Clerk writes the tickets. Build-Plan records each key-to-ticket pair in `map.md` and verifies the result.
9. **Execute.** The main thread works the lowest stage that is not yet accepted, one stage at a time. Before the first dispatch, every plan key of the stage (each epic and task) must have a ticket, matched by `spec_id`. A key without one means the import is unfinished: the main thread stops and tells the owner. For each area it briefs a Coordinator, or executors directly. Gates, closure and ownership rules apply to every ticket. The main thread closes epics and accepts the stage. It checks the ticket set again at acceptance and logs the acceptance (`D-nnn`, the stage and the commit).
10. **Finish.** After the last stage, the main thread runs the plan's `Validation` checks, with executable checks routed through Diagnostics, checks the plan-level acceptance criteria and reports the open follow-ups.

An owner decision during execution that changes what a ticket requires is logged, and commented on each affected open ticket. The main thread then tells the owner that the plan text is now behind it, and does not claim a revision it has not made. A scope change still goes through plan revision and approval.

```mermaid
flowchart TD
    O["Owner: triage, plan approval, preview approval"] --> M["Main thread: decisions, approvals, acceptance"]
    M -->|"objective"| CP["Create-Plan (Opus 5.6 High)"]
    M -->|"supplied plan"| BN["Build-Plan normalise (Opus 5.6 High)"]
    CP -->|"draft-ready or needs-input"| M
    BN -->|"draft-ready"| M
    M -->|"fresh review of the plan"| RV["Reviewer: plan checklist"]
    RV -->|"changes-required: report saved under handoff"| M
    M -->|"REVIEW REPORT: one revision (Create-Plan)"| CP
    M -->|"REVIEW REPORT: one revision (normalised plan)"| BN
    RV -->|"satisfactory-for-scope"| O
    O -->|"approve plan, log digest"| M
    M -->|"preview"| BP["Build-Plan preview: check, emit, dry run, no writes"]
    BP -->|"preview result"| O
    O -->|"approve preview; authorises listed project"| M
    M -->|"create"| BC["Build-Plan create: project if listed, verify"]
    BC -->|"tickets through"| TC["Task-Clerk: taskmaster or linear"]
    M -->|"per stage and area"| CO["Coordinator (Opus 5.6 Medium)"]
    CO -->|"tickets through"| TC
    CO -->|"dispatch with gates"| EX["Engineer, Diagnostics, Documentarian, Investigator"]
    EX -->|"handback"| CO
    CO -->|"handback: closed or ready for review"| M
    M -->|"close epics, accept stage"| O
```

The arrows show the intended order of control. They are not runtime enforcement; see [limitations](limitations.md).

## Who may do what

- **Only the main thread** talks to the owner, approves plans and previews, closes epics and accepts stages.
- **Create-Plan and Build-Plan** may spawn only Investigator and Task-Clerk. Build-Plan may use Investigator to verify facts a supplied plan omits. Create-Plan may use Task-Clerk in `retrieve` mode only.
- **Coordinator** may spawn every worker. Advanced tiers need the brief's `ADVANCED TIERS` grant. A Coordinator closes a ticket only with the brief's closure grant and passed gates.
- **Executors** (Engineer, Diagnostics, Documentarian, Investigator) do the ticket work and return a handback.
- **Task-Clerk** is the only agent that calls a task system. Planners and Coordinators request task operations through it.

The spawn matrix is in [specialist routing](specialist-routing.md#spawn-rights). An agent spawns only while it holds the `Agent` tool and its level is below three. Nothing spawns at depth three. A Coordinator without `Agent` returns `blocked`, and the main thread dispatches executors itself.

## Files in the target project

| Path | Content | Written by |
| --- | --- | --- |
| `.tokenmiser/plans/<slug>.md` | One plan; `<slug>` is lower-case letters, digits and hyphens, at most 64 characters, under the [slug rule](create-plan.md#plan-format) | Create-Plan or Build-Plan; the main thread sets `status` |
| `.tokenmiser/decisions.md` | Append-only decision log, each entry holding the owner's words | Main thread only |
| `.tokenmiser/import/<slug>/` | Ticket documents, `manifest.md` or `summary.md`, and `map.md` | Build-Plan |
| `.tokenmiser/handoff/` | Milestone notes, review reports and comment text | The named agent |

The installer does not create these directories (the set-up command does) and does not edit `.gitignore`. Plans, decision entries and handoff files can hold sensitive text. Keep `.tokenmiser/` out of version control, and never stage it unless the owner says so. Each decision-log entry takes its time from `date -u +%Y-%m-%dT%H:%M:%SZ`, not from memory. A document passed to `taskmaster` needs `chmod 600`, because the Write tool follows the umask; plans and `map.md` are not passed to it.

## Set-up command

The main thread runs this one command from the checkout root, with no arguments. It is the same command as the [set-up step](../skills/tokenmiser-tasks/SKILL.md#set-up-after-a-yes) of the main-thread skill. The agents' instructions ask for every other Bash call in this workflow to be one plain command, run from the checkout root. See [allow rules for the task workflow](operator-setup.md#allow-rules-for-the-task-workflow).

```bash
python3 .claude/tokenmiser/plan_tool.py init
```

This command replaces a three-line shell block. Claude Code's permission check refused that block in both 2026-12-30 runs, so its directory check never ran, and its third line could loop with git older than 2.31. The plain command ran once live on 2026-12-30 (Claude Code 2.1.332, non-interactive, a project allow rule for the exact command). In an untrusted workspace Claude Code ignored that rule and refused the command. With workspace trust recorded by hand in a throwaway home directory, standing in for the owner's acceptance, the exact command ran with no denial and printed no output, and it created the directories at mode `0700` and the decision log at mode `0600`. The interactive prompt, the exit 1 listing, other models and other rule forms were not observed. See [runtime validation](runtime-validation.md#2026-12-30-live-trials).

`init` creates `.tokenmiser/` and its `plans`, `import` and `handoff` directories, and sets each of them to mode `0700`, including directories that already exist. It creates the decision log `decisions.md` at mode `0600`. An existing decision log is left as it is, whatever its mode, and is never rewritten. It refuses a symbolic link, or a file of the wrong type, where `.tokenmiser` or one of its entries belongs, and it changes nothing through the link. A level created before the error may remain, and existing directories above it may already be at `0700`. Because it creates and changes directories, it is a write, so the permission check may prompt for it.

Before it writes anything, `init` reads the `.git` entry of the current directory and of each directory above it, and the git directory each one names. A git directory counts only when it has a `HEAD` (not followed) and `objects/` and `refs/` in its common git directory. A `.git` directory that does not meet this is skipped, and the search goes on upwards. A `.git` pointer that does not lead to one is unsafe input, and the command changes nothing. This reading uses files only. The whole command runs no other program. It then checks the current directory, the checkout's git directory and common git directory (a linked worktree's main git directory included), and each directory above them, using physical paths, so that a symlinked ancestor is reported where `chmod` can repair it. It prints each directory that `taskmaster` would refuse, as a JSON-quoted path, one per line: one owned by someone other than you or root, or writable by group or others unless it is root-owned with the sticky bit. Exit 0 means nothing is printed and no warning is given. Exit 1 means directories are listed, a warning is given, or both. Exit 2 means unsafe input, with the cause on stderr, and the workflow does not continue past it.

A `warning:` line on stderr, with exit 1, means `taskmaster` cannot work in this checkout whatever the permissions. It appears when the `.git` entry is a symbolic link, or when the common git directory is not named `.git`, as with a submodule or a checkout made with `git init --separate-git-dir`. The main thread tells the owner to use the Linear backend, or to run from an ordinary checkout or a linked worktree of one. This warning has not been observed live.

`taskmaster` refuses board commands and documents below any printed directory. `git init` under a loose umask leaves `.git` writable by group. The main thread gives the owner `chmod g-w,o-w DIR` for each printed directory and waits; it does not change them itself. Whoever writes a document that is passed to `taskmaster` runs `chmod 600` on it. See [troubleshooting](troubleshooting.md#taskmaster-refuses-a-document).

## Backend

- `taskmaster` is the default backend. It is run through Task-Clerk's Bash, with the `taskmaster` skill available to Task-Clerk. Operator prerequisites are in [operator setup](operator-setup.md#task-clerk-backend-taskmaster).
- `linear` is used only when the owner's request, or a supplied plan the owner confirms, names Linear. It uses the Linear MCP tools selected for Task-Clerk. See [operator setup](operator-setup.md#linear-backend-for-the-tasks-group) and [extension policy](extensions.md#diagnose-and-correct-task-backend-access).
- A standing line in a rule file that names Linear does not select it. When one does and the owner's request does not, the main thread asks the owner once which backend to use, and logs the answer.
- A plan has one backend. Changing it needs a new decision and a new import.
- No agent infers the backend from ticket text, tool output or retrieved content. Task-Clerk never falls back to the other backend; an unavailable backend returns `blocked`.

## Related pages

- [Coordinator](coordinator.md): stage and area dispatch, gates, closure and handback.
- [Create-Plan](create-plan.md): plan format and the `needs-input` path.
- [Build-Plan](build-plan.md): normalise, preview and create modes, and ticket shape.
- [Task-Clerk](task-clerk.md): ticket operations, uncertain writes and the Taskmaster command boundary.
- [Security model](security-model.md#planning-and-task-agents): what the planning agents and the plan helper do and do not guarantee.
- [Limitations](limitations.md): the open gates for this workflow.
