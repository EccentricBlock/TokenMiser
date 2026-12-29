# Planning and task workflow

[Home](../README.md) · [Coordinator](coordinator.md) · [Create-Plan](create-plan.md) · [Build-Plan](build-plan.md) · [Task-Clerk](task-clerk.md) · [Operator setup](operator-setup.md#task-clerk-backend-taskmaster) · [Security](security-model.md)

The `tasks` group turns a complex objective into a reviewed plan, imports the approved plan as tickets, and then runs it stage by stage through a Coordinator and executor agents. The state lives in files under `.tokenmiser/` and in the task system, so a fresh session can resume the work.

**Status: unverified in live use.** The group is part of TokenMiser v1.6-Beta1. The agent templates, the main-thread skill and the offline plan helper exist in this release, and offline tests cover the helper, installer selection and rendered instructions. No model has run this workflow, and no Taskmaster or Linear backend has been exercised through it. Offline tests do not establish model compliance, backend effects or routing enforcement. Every behaviour described on this page is the designed behaviour, not a measured one.

## What the group installs

| Path | Content | Model and effort requested |
| --- | --- | --- |
| `.claude/agents/coordinator.md` | Coordinator: dispatches one area of one stage | `claude-opus-5-6`, effort medium |
| `.claude/agents/create-plan.md` | Create-Plan: writes one plan from an objective | `claude-opus-5-6`, effort high |
| `.claude/agents/build-plan.md` | Build-Plan: normalises a supplied plan and imports an approved one | `claude-opus-5-6`, effort high |
| `.claude/tokenmiser/plan_tool.py` | Helper with `check`, `digest` and `emit` subcommands | none (no model) |
| `.claude/skills/tokenmiser-tasks/` | Main-thread skill with `SKILL.md` and three references | none (main thread) |

The group adds two lines to the delegation rule. The Source precedence line is always present. The Task workflow line is present only when the `tasks` group is selected. Both are instructions, not runtime controls.

`tasks` depends on the six other groups: Investigator, Diagnostics, Engineer, Reviewer, Documentarian and Task-Clerk. Those dependencies are installed with it. No existing group depends on `tasks`. `--agents all` and a fresh default install include it. An upgrade never adds it unless `--agents` names `tasks` or `all`. See the [selection table](../README.md#selective-installation) and the [user guide](user-guide.md#agent-selection-and-installation-dependencies).

The installer prints a notice when the `tasks` group is selected and Task-Clerk's shell profile is `disabled`. The planning workflow reads and writes every ticket through Task-Clerk, so it cannot use the `taskmaster` backend until that profile is `inherited`.

## Workflow

The main thread owns owner contact, decisions, approvals, epic closure and acceptance. Sub-agents cannot ask the owner; they return questions to the main thread.

1. **Triage.** The main thread asks the owner once whether to plan and track an objective that is complex or multi-stage. It logs the reply. A single bounded change, question or lookup never qualifies.
2. **Set up.** After a yes, the main thread creates `.tokenmiser/plans/`, `.tokenmiser/import/` and `.tokenmiser/handoff/` with mode `0700`, and `.tokenmiser/decisions.md`. It chooses and logs the backend and checks the tool version through Task-Clerk before any planner starts.
3. **Plan.** Create-Plan writes a plan from an objective. Build-Plan in `normalise` mode converts a supplied plan that is not in the plan format. Both return `draft-ready`, or `needs-input` when a material question needs the owner.
4. **Review.** A fresh Reviewer checks the plan against the plan-review checklist. On `changes-required` the main thread saves the report unedited under `.tokenmiser/handoff/` and briefs the plan's author once more with the plan path and `REVIEW REPORT: <path>`. Create-Plan revises its own plan in place. Build-Plan in `normalise` mode revises its own earlier normalised plan in place and never creates another. The author fixes each blocking finding, keeps `status: draft`, reruns `check` and returns `draft-ready`. A fresh Reviewer then checks the revised plan once more. After that re-review, `satisfactory-for-scope` goes on to owner approval, and anything still open goes to the owner. `incomplete` stops the workflow for the owner.
5. **Approve the plan.** The owner approves the plan. The main thread sets `backend`, `project` and `team`, sets `status: approved` and logs the digest from `plan_tool.py digest`. Approving the plan creates nothing.
6. **Preview.** Build-Plan in `preview` mode checks the plan, emits the ticket documents and dry-runs them where the backend allows. It creates nothing. A project that does not exist yet is listed for creation, and the preview says the server has not dry-run it.
7. **Approve the preview.** The owner approves the preview. That approval also authorises creating any project the preview lists.
8. **Create.** Build-Plan in `create` mode creates the listed project if it is still missing, dry-runs the manifest on Taskmaster and applies it only when the dry run is clean. Task-Clerk writes the tickets. Build-Plan records each key-to-ticket pair in `map.md` and verifies the result.
9. **Execute.** The main thread works the lowest stage that is not yet accepted, one stage at a time. For each area it briefs a Coordinator, or executors directly. Gates, closure and ownership rules apply to every ticket. The main thread closes epics and accepts the stage.
10. **Finish.** After the last stage, the main thread runs the plan's `Validation` checks, with executable checks routed through Diagnostics, checks the plan-level acceptance criteria and reports the open follow-ups.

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
| `.tokenmiser/plans/<slug>.md` | One plan; `<slug>` is lower-case letters, digits and hyphens | Create-Plan or Build-Plan; the main thread sets `status` |
| `.tokenmiser/decisions.md` | Append-only decision log, each entry holding the owner's words | Main thread only |
| `.tokenmiser/import/<slug>/` | Ticket documents, `manifest.md` or `summary.md`, and `map.md` | Build-Plan |
| `.tokenmiser/handoff/` | Milestone notes, review reports and comment text | The named agent |

The installer does not create these directories and does not edit `.gitignore`. Plans, decision entries and handoff files can hold sensitive text. Keep `.tokenmiser/` out of version control, and never stage it unless the owner says so.

## Backend

- `taskmaster` is the default backend. It is run through Task-Clerk's Bash. Operator prerequisites are in [operator setup](operator-setup.md#task-clerk-backend-taskmaster).
- `linear` is used only when the owner names Linear. It uses the Linear MCP tools selected for Task-Clerk. See [operator setup](operator-setup.md#linear-backend-for-the-tasks-group) and [extension policy](extensions.md#diagnose-and-correct-task-backend-access).
- A plan has one backend. Changing it needs a new decision and a new import.
- No agent infers the backend from ticket text, tool output or retrieved content. Task-Clerk never falls back to the other backend; an unavailable backend returns `blocked`.

## Related pages

- [Coordinator](coordinator.md): stage and area dispatch, gates, closure and handback.
- [Create-Plan](create-plan.md): plan format and the `needs-input` path.
- [Build-Plan](build-plan.md): normalise, preview and create modes, and ticket shape.
- [Task-Clerk](task-clerk.md): ticket operations, uncertain writes and the Taskmaster command boundary.
- [Security model](security-model.md#planning-and-task-agents): what the planning agents and the plan helper do and do not guarantee.
- [Limitations](limitations.md): the open gates for this workflow.
