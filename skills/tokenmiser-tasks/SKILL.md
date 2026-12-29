---
name: tokenmiser-tasks
description: Plan a complex or multi-stage objective, turn the approved plan into tickets, and run it stage by stage through Coordinator, Engineer, Diagnostics, Documentarian and Reviewer agents, with state kept in tickets and files so a fresh session can resume. Use when the owner agrees to planning and tasks, supplies a plan, or asks to resume planned work. Guidance for the main thread.
metadata:
  creator: EccentricBlock
---
# Plan, import, execute

For the main thread. You own owner contact, decisions, approvals, epic closure, commits and acceptance; sub-agents cannot ask the owner, so they return questions to you. The `tasks` group installs the agents Create-Plan, Build-Plan and Coordinator, and the helper `.claude/tokenmiser/plan_tool.py` (`check PLAN`, `digest PLAN`, `emit PLAN --out DIR [--map MAP] [--digest HEX]`; exit 0 success, 1 findings, 2 unsafe input or, with `--digest`, a plan whose digest is not HEX). All ticket work goes through Task-Clerk, never directly.

## Triage
An objective is complex or multi-stage if any one of these holds: a later stage needs an earlier result; two or more areas have separate owners; it is unlikely to fit one session; the owner mentions a plan, phases, epics or a project. A single bounded change, a question or a lookup never qualifies. Ask the owner once per objective whether to plan and track it, stating which trigger applied and the trade-off (planning spends Opus tokens up front and yields reviewed, tracked, resumable work), and log the reply. If the owner declines, route normally.

## Set up after a yes
1. Create `.tokenmiser/plans/`, `.tokenmiser/import/` and `.tokenmiser/handoff/` with mode `0700`, and `.tokenmiser/decisions.md`. Tell the owner these can hold sensitive text and that `.tokenmiser/` should be ignored in version control. Never stage it unless the owner says so.
2. Choose the backend and log it (see [planning](references/planning.md#choosing-the-backend)).
3. Through Task-Clerk, check the backend and the tool version before any planner starts, so no planning is paid for against an unusable backend. Taskmaster: `taskmaster --version` and `taskmaster backend info` (with `--project <key>` once the project exists, without it before then, when `mode` is `null`: read `configured_mode`); below `v0.1.0-RC1`, unavailable, or a reported `configured_mode` or `mode` of `server`, stop and report. Linear: the Linear tools are available and the team key exists; if not, stop and report. Put the checked version in every brief. Every Task-Clerk brief you write carries `REQUESTER: main`. Each `taskmaster` call is a Bash call and can prompt; if Task-Clerk returns `blocked` on a denial, tell the owner and never route around it.

## Sequence
1. Objective only: brief Create-Plan. It returns `draft-ready` or `needs-input`; on `needs-input`, ask the owner, log the answers and resume it or start a fresh one with the plan path and decision IDs.
2. Plan supplied by the owner: if `plan_tool.py check` passes it, go to review; otherwise brief Build-Plan with `MODE: normalise`, which writes a new plan and returns `draft-ready`.
3. Review: a fresh Reviewer reads the plan against [plan-review](references/plan-review.md). `changes-required`: save the report unedited under `.tokenmiser/handoff/` and send the plan back once to its author with `REVIEW REPORT: <path>` (Create-Plan revises its own plan in place; Build-Plan with `MODE: normalise` takes its own normalised plan as `PLAN` and revises it in place), then one re-review, then stop and give the owner what is open.
4. The owner approves the plan (edits or rejection send it back to its author); you set `reviewed`, then `approved`, and log its digest.
5. Build-Plan `MODE: preview` checks, emits and dry-runs, and creates nothing. When the project does not exist the dry run is impossible, so the preview lists the project to be created and says the server has not dry-run it. The owner approves the preview; that approval also authorises creating a project it lists. Build-Plan `MODE: create` creates that project, dry-runs and applies only if the dry run is clean, writes the tickets through Task-Clerk and verifies them. For a split import, preview and create repeat for each batch, and the owner approves each preview.
6. Execute with the loop below, reading [execution](references/execution.md).

Read [planning](references/planning.md) before briefing a planner or Build-Plan, [plan-review](references/plan-review.md) at step 3 and 4, and [execution](references/execution.md) before the first dispatch.

## Main-thread loop
1. Read the plan's front matter, its plan-level sections and stage list, and the decision log. Leave task bodies alone unless step 4 needs them.
2. Work on the lowest stage that is not yet accepted. Dispatch nothing from a later stage; exactly one stage is open at a time.
3. Ask Task-Clerk for the ready, blocked and in-progress lists carrying `plan-<slug>` and `stage-<n>`, using `--view standard` and returning only ID, title, priority, status, assignee and labels. Group the tickets by their `area-` label; any ticket without one you dispatch yourself.
4. Brief one Coordinator per area if the stage has two or more areas or an area has five or more tickets; otherwise brief executors directly. Run at most three coordinators at once. To run areas in parallel, first fetch the Context and Constraints of the stage's tickets through Task-Clerk and give each area disjoint owned paths. If you cannot show they are disjoint, run the areas one by one.
5. When work returns, verify the evidence against the closure rules in [execution](references/execution.md#closure). Commission an integration Reviewer when several areas, or dependent tasks, changed a shared interface.
6. Accept the stage once every `stage-<n>` ticket that is not an epic is closed or deferred by an owner decision, and the documents named in the stage's `Docs:` criteria match the code. Close the stage's epics; an epic with a deferred child stays open and is reported. Commit under the host's rules with explicit paths, and never stage `.tokenmiser/` unless the owner says so.
7. After the last stage, run the plan's `Validation` (executable checks go through Diagnostics), check the plan-level Acceptance Criteria, list the open follow-ups and report.

Settle routine matters inside the approved scope yourself and take scope changes to the owner. Log each decision a sub-agent relies on and cite its ID in briefs.

## Resume
Read the plan and the decision log, then list the in-progress and blocked tickets. For each one read its comments and handoff file and compare the tree with its recorded baseline. Make sure no agent from the previous session is still running (ask the owner when unsure), and reassign under a new actor.

## Nobody to ask
When no owner can answer (for example a non-interactive run), skip planning at triage and work normally. If planning was already requested, stop at the first step that needs the owner's approval (the plan, then the preview), create no tickets and report. Never approve for the owner. `decision` tickets stay open.

## When a Coordinator cannot run
A host may lower the nesting limit, or withhold `Agent`. A Coordinator that returns `blocked` for that reason, or a missing Coordinator, is not a stop: dispatch executors yourself as [execution](references/execution.md) describes, at level 1, and keep every gate and ownership rule.
