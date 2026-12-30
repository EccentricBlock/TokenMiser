# Create-Plan — one plan from an objective

[Home](../README.md) · [Task workflow](task-workflow.md) · [Build-Plan](build-plan.md) · [Coordinator](coordinator.md) · [Investigator](investigator.md) · [Task-Clerk](task-clerk.md)

Create-Plan writes one local markdown plan for a complex or multi-stage objective that the main thread supplies. The plan has staged epics and tasks, each written so that a fresh agent can carry it out from the ticket text alone, and every claim is checked against source. It does not review its own plan, create tickets, implement anything, or stage, commit or push.

**Status: two disposable live trials on 2026-12-30; not qualified.** The template is installed with the [`tasks` group](task-workflow.md#what-the-group-installs). In the first trial a plan was written, reviewed, revised once and re-reviewed. See [runtime validation](runtime-validation.md#2026-12-30-live-trials).

## Model and installation

- Requests `claude-opus-5-6` with effort `high`, default permission mode. Opus 5.6 is a Covered Model; see the [model prerequisites](operator-setup.md#model-and-claude-code-prerequisites).
- Inherits the host tool pool minus the known exclusions, so it keeps `Edit`, `Write`, `Bash` and `Agent`. Its shell is not configurable. Its single write is the plan file, by instruction. Its instructions ask for one plain command per Bash call, from the checkout root, with no variables, substitutions, chaining, `; echo $?` or `git -C`.

```bash
python3 -B "$INSTALLER" add --target "$HARNESS" --agents tasks --dry-run
python3 -B "$INSTALLER" add --target "$HARNESS" --agents tasks
```

## Architecture

```mermaid
flowchart TD
    MT["Main thread: owner contact, decisions, review"] -->|"objective, roots, backend, decision IDs"| CP["Create-Plan (level 1)"]
    CP -->|"broad or exhaustive discovery"| I["Investigator (leaf)"]
    CP -->|"retrieve only, existing tickets"| TC["Task-Clerk (leaf)"]
    CP -->|"one plan file"| P[".tokenmiser/plans/slug.md"]
    P -->|"plan_tool.py check"| K{"exit status"}
    K -->|"1: findings, fix and re-check"| CP
    K -->|"2: unsafe input, stop"| MT
    K -->|"0"| R["Return draft-ready"]
    CP -->|"material unknown"| Q["Return needs-input with questions"]
    R --> MT
    Q --> MT
```

Its two children, Investigator and Task-Clerk, are leaves at level 2 and never spawn. Create-Plan spawns only while it holds the `Agent` tool. Without `Agent` it does the narrow reads itself or asks its requester.

## The brief

The main thread gives `Level: 1`, the objective verbatim, the exact paths, names and required skills verbatim, the admitted roots, the `BACKEND` and the decision IDs. An existing plan path means Create-Plan is resuming: it reads the plan, applies the logged answers and continues.

`REVIEW REPORT: <path>` appears only in the one revision that follows a Reviewer verdict of `changes-required`, together with the plan path. The main thread saves the report unedited under `.tokenmiser/handoff/` before it briefs that revision. Create-Plan reads the report, revises the plan at that path in place and never writes another plan file. It fixes each blocking finding, keeps `status: draft`, reruns `check` until it exits 0 and returns `draft-ready`.

## Procedure

1. **Plan only what the objective asks.** A defect noticed on the way goes under Open Questions or is offered as a follow-up, never added as scope. Each section holds what a fresh agent needs and no more.
2. **Verify, do not guess.** Check every claim against source, with exact `path:line`, commands, settings and names. Delegate broad discovery to Investigator, and verify the parts that matter in its excerpts.
3. **Write the plan** in the format below, then run `python3 .claude/tokenmiser/plan_tool.py check <plan>` and fix each finding until it exits 0.
4. **Ask through the return, not the owner.** A material unknown that source cannot settle goes back as `Status: needs-input`, with the draft written as far as it is verified. The draft need not pass `check` yet. The main thread asks the owner, logs the answers and resumes the agent or starts a fresh one with the plan path and the decision IDs.
5. **Otherwise return** `Status: draft-ready`, the plan path and the `check` result. Nothing else: no review and no tickets.

The `check` exit status has three meanings:

| Exit | Meaning | What Create-Plan does |
| --- | --- | --- |
| 0 | The plan is well formed | Returns `draft-ready` |
| 1 | The plan has findings, each with a line number | Fixes them and runs `check` again |
| 2 | The file itself is unsafe: invalid UTF-8, CR line endings, control, bidirectional-override or invisible characters (see [limitations](limitations.md) for the zero-width non-joiner), a symlink, more than one link, or too large | Stops and reports |

## Plan format

Front matter is plain `key: value` text with no quotes. `slug`, `status` and `backend` are required. `project` and `team` may be empty until the main thread fills them in. `decisions` is a list such as `[D-001]` or `[]`. Create-Plan writes `status: draft`; only the main thread sets `reviewed` and `approved`.

```markdown
---
slug: <slug>
status: draft | reviewed | approved
backend: taskmaster | linear
project: <project key or Linear project, or empty>
team: <Linear team key, or empty>
decisions: [D-001]
---
## Context
## Goal
## Constraints
## Decisions
## Risks
## Acceptance Criteria
## Open Questions
## First Steps
## Validation          (end-to-end checks)
## Stages              (numbered; one goal each)

## Epic <key>: <name>
Stage: <positive integer>
Goal: <one paragraph>
Acceptance: <checkbox list>

### Task <key>: <outcome as a title>
Depends on: <task keys, or none>
Area: <slug>
Kind: implement | test | docs | investigate | decision
Priority: P0-P4
#### Context
#### Goal
#### Constraints
#### Decisions
#### Risks
#### Acceptance Criteria
#### Open Questions
#### First Steps
```

The text in parentheses after `Validation` and `Stages` explains the heading and is not part of it. The full grammar and an example task are in the [planning reference](../skills/tokenmiser-tasks/references/planning.md#plan-format).

Rules that `check` enforces or the template requires:

- The plan carries the ten plan-level headings before the first epic, and every task carries its eight headings, in order. A heading with nothing to say reads "none" with the reason. LF line endings only; no level-1 headings and nothing before `## Context`.
- `<slug>` is `[a-z0-9-]`, at most 64 characters, and not used by another plan. `check` enforces `[a-z0-9][a-z0-9-]{0,63}`; it does not look for another plan of the same name. `slug:` is fixed when the plan is first written and never changes; a plan file is `<slug>.md`, and when that name is taken (a copy) the new file is `<slug>-YYYYMMDDHHMMSS.md` in UTC, with the slug part shortened so the name before `.md` stays within 64 characters. The collision rule is an instruction.
- Keys and area slugs follow `[a-z0-9][a-z0-9_-]{0,63}`. Keys are unique across epics and tasks. An area is a part of the system that one agent can own.
- Only tasks have `Depends on`. It names tasks from the same or an earlier stage, with no cycle. `Priority` is optional, defaults to P2, and epics take none.
- `Stages` numbers the stages, and each epic's `Stage` is one of them.
- Limits: a title is at most 200 characters; a task section or an epic's `Goal` at most 256 KiB, except an epic's `Acceptance` and a task's `Acceptance Criteria`, which are at most 65,000 bytes each; a task's description (its sections other than Acceptance Criteria) at most 256 KiB in total; a plan at most 4 MiB, which is the only limit on plan-level sections; 1,000 epics and tasks together.
- `[blocking]` marks only a real blocking question. A task with one depends on a `decision` task that settles it. The plan-level Open Questions may hold no blocking question; such a question comes back as `needs-input` instead.

## What each task section must contain

| Section | Must contain |
| --- | --- |
| Context | The reason the task exists; current behaviour with `path:line`; files and symbols to read or change; data flows; what earlier tasks delivered; commands; skills to load |
| Goal | One observable outcome and its deliverable |
| Constraints | Scope in and out; invariants; security and compatibility rules; exact settings and values; what must stay untouched |
| Decisions | Every relevant `D-nnn` with its wording, and planning choices with their reasons |
| Risks | What could go wrong, how to notice it, how to undo it |
| Acceptance Criteria | At least two checkboxes, each saying how to verify it (command and expected result), with a failure case where one applies. `implement` and `test` tasks add one `Docs:` criterion that names the user and agent documents to update, or says why none is affected |
| Open Questions | Each marked `[blocking]` or `[non-blocking]`, with the question and a recommendation |
| First Steps | Two to five ordered actions; the first can start at once |

Each task is one reviewable outcome for one agent. A change, its tests and its documentation stay together unless different areas own them. Phrases such as "handle properly" or "as needed" are not acceptable. Every ticket repeats its own text, so each section holds only what that task needs.

## What the plan does not prove

- `check` reads only the plan. It validates structure, keys, stages, dependencies and blocking-question links. It does not verify any source claim; that is the agent's job and the reviewer's.
- Plans are not secret-scanned. Create-Plan is told not to write secrets, but nothing in the tool detects them. A plan that contains a secret must be corrected before it is reviewed, imported or committed.
- A plan's approval is the owner's decision recorded by the main thread. Create-Plan cannot approve, review or import its own plan.

## Verification status

| Check | Status |
| --- | --- |
| Rendered front matter (model `claude-opus-5-6`, effort `high`) | Verified offline by rendering the installer output |
| `plan_tool.py check` on well-formed and malformed plans | Covered by offline tests |
| Source verification of a plan's claims by a live agent | Not recorded in the 2026-12-30 trials: unverified |

Related: [Build-Plan](build-plan.md) imports an approved plan, and [the plan review checklist](../skills/tokenmiser-tasks/references/plan-review.md) is what a Reviewer applies before approval.
