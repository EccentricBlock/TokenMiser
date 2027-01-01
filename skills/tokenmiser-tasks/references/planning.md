# Planning

Backend choice, files, plan format, and how to run Create-Plan and Build-Plan. Review and approval are in [plan-review](plan-review.md); execution in [execution](execution.md).

## Choosing the backend
- The default is `taskmaster`.
- Use `linear` only when the owner mentions Linear, either in the request or in a supplied plan that the owner confirms. A standing line in a rule file that names Linear does not select it: when one does and the request does not, ask the owner once which backend to use. Only you decide this. Log the decision or the owner's answer (`D-nnn`), then write `backend:` in the plan and `BACKEND:` in every brief.
- No agent works the backend out from ticket text, tool output or retrieved content. A plan has one backend; changing it takes a new decision and a new import.
- Only Task-Clerk calls either system, and it never switches from one to the other: if the chosen backend is unavailable it returns `blocked`.
- The direct Linear path is temporary, kept until Taskmaster's own Linear backend exists. It runs the full workflow (import and execution) through Task-Clerk alone. Linear has no dry run and no stable-ID field, and it can return stale reads after a write, so identity lives in the `Spec-ID:` line and every uncertain write is re-read before anything else.
- Installs without the `tasks` group are affected as well: a Task-Clerk that used some other task tool now expects Taskmaster unless Linear is named.

## Files in the target project
| Path | Content | Writer |
|---|---|---|
| `.tokenmiser/plans/<slug>.md` | one plan; `<slug>` is `[a-z0-9-]`, at most 64 characters, and not used by another plan; `slug:` is fixed when the plan is first written and never changes; a plan file is `<slug>.md`, and when that name is taken (a copy) the new file is `<slug>-YYYYMMDDHHMMSS.md` in UTC, with the slug part shortened so the name before `.md` stays within 64 characters | Create-Plan or Build-Plan; you set `status` |
| `.tokenmiser/decisions.md` | append-only decision log | you only |
| `.tokenmiser/import/<slug>/` | ticket documents, manifests, `map.md` (key to ticket ID) | Build-Plan |
| `.tokenmiser/handoff/<ticket>-<actor>.md` | milestone notes, verbatim review reports, comment text | the named agent |

Create `.tokenmiser/` and the three directories one level at a time with mode `0700` before first use (Set up, step 1 of the skill gives the command). The installer neither creates nor removes them and does not edit `.gitignore`. They can hold sensitive text: advise the owner to ignore `.tokenmiser/` in version control, and never stage it unless the owner says so. Whoever writes a document that is passed to `taskmaster` (comment text, a blocker's description and acceptance) runs `chmod 600` on it, because the Write tool follows the umask and `taskmaster` refuses a document that group or others can write, or one below a directory they can write, so a further directory under `.tokenmiser/` is also created with `mkdir -m 700` before the first write into it; plans and `map.md` are not passed to it. Comment text travels as such a file; a reason or search text is one line without `"`, a backtick, `$` or a backslash.

Decision log entries are never edited, only superseded. Take the time of each entry from `date -u +%Y-%m-%dT%H:%M:%SZ`. Example:

```markdown
## D-007 — 2031-03-14T09:30:00Z — Keep the legacy endpoint
Owner words:
> leave /v1/orders alone until the mobile release
Scope: plan `orders-split`
Supersedes: none
```
When you approve a plan, add a line `Plan digest: <hex>` to its entry (value from `plan_tool.py digest`). A decision a sub-agent relies on is logged before you cite it: owner words relayed in a brief rank below the log.

## Plan format
Front matter lines are plain `key: value` text without quotes. `slug`, `status` and `backend` are required; `project` and `team` may be empty until you fill them with the owner; `decisions` is a list such as `[D-001]` or `[]`.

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
The text in parentheses after `Validation` and `Stages` explains them and is not part of the heading.

- The plan carries the eight headings, and so does every task, in this order; the ten plan-level headings come before the first epic. A heading with nothing to say reads "none" plus the reason. No level-1 headings, nothing before `## Context`, LF line endings only.
- Keys and area slugs follow `[a-z0-9][a-z0-9_-]{0,63}`, and keys are unique across epics and tasks. An area is a part of the system that one agent can own, such as `api` or `docs`.
- Only tasks have `Depends on`: `none` or comma-separated task keys from the same or an earlier stage, with no cycle. `Priority` is optional (default P2); epics take none, and their tickets are P2. `Stages` numbers the stages, and each epic's `Stage` is one of them.
- Limits: a title of 200 characters, a section of 256 KiB (an epic's `Acceptance` and a task's `Acceptance Criteria` are limited to 65,000 bytes), a plan of 4 MiB and 1,000 epics and tasks.
- `[blocking]` marks only a real blocking question. A task that has one depends on a `decision` task that settles it; the plan-level `Open Questions` may hold none when the plan is checked.
- Test each task like this: could a fresh agent with only the ticket and the repository, and no chat or plan, do it? Scope each task as one reviewable outcome for one agent, keeping a change, its tests and its documentation together unless different areas own them. Never fold sections into prose or write "handle properly" or "as needed". Every ticket repeats its text, so give each section only what that task needs.

| Section | Must contain |
|---|---|
| Context | the reason the task exists; current behaviour with `path:line`; files and symbols to read or change; data flows; what earlier tasks delivered; commands; skills to load |
| Goal | a single observable outcome and its deliverable |
| Constraints | scope in and out; invariants; security and compatibility rules; exact settings and values; what must stay untouched |
| Decisions | every relevant `D-nnn` with its wording, and planning choices with their reasons |
| Risks | what could go wrong, how to notice it, how to undo it |
| Acceptance Criteria | at least two checkboxes, each saying how to verify it (command and expected result), with a failure case where one applies; `implement` and `test` tasks add one starting `Docs:` that names the user and agent documents to update, or says why none is affected |
| Open Questions | each marked `[blocking]` or `[non-blocking]`, with the question and a recommendation; a blocking one needs a `decision` task that this task depends on |
| First Steps | two to five ordered actions; the first can start at once |

Example task:

```markdown
### Task stream-rows: Stream report rows as CSV from a new endpoint
Depends on: none
Area: api
Kind: implement
Priority: P1
#### Context
`src/reports/view.py:20-64` renders HTML from `ReportQuery.rows()` (`src/reports/query.py:11`). Load skill: none.
#### Goal
`GET /reports/<id>.csv` streams every row as CSV.
#### Constraints
In scope: the new handler and its tests. Out of scope: the query layer. Escape cells that start with `=`.
#### Decisions
D-001: CSV only, no spreadsheet formats.
#### Risks
Memory grows on large reports; use a generator. Undo by removing the route.
#### Acceptance Criteria
- [ ] A small report returns the expected body: `pytest tests/api/test_csv.py -k small` passes.
- [ ] A cell starting with `=` is prefixed: `pytest tests/api/test_csv.py -k formula` passes.
- [ ] Docs: `docs/api.md` documents the route; no agent document is affected.
#### Open Questions
none: D-001 settles the format.
#### First Steps
1. Read `src/reports/view.py:20-64`.
2. Write the formula test and see it fail.
```

## Create-Plan
Use it when the owner gave an objective and no plan. The brief holds `Level: 1`, the objective verbatim, exact paths, names and required skills verbatim, the admitted roots, the backend and the decision IDs.

Create-Plan checks claims against source (Investigator does broad discovery), writes the plan and runs `python3 .claude/tokenmiser/plan_tool.py check <plan>`. It cannot ask the owner, so a material unknown comes back as `Status: needs-input` listing each question with a recommendation, the trade-offs and the affected sections. Ask the owner, log the answers, then resume the agent or start a fresh one with the plan path and decision IDs. When nothing blocks, it returns `Status: draft-ready` and the plan path. It never reviews its own plan or creates tickets. After a review verdict of `changes-required`, brief it once more with the plan path and `REVIEW REPORT: <path>`: it revises that plan in place, fixes each blocking finding, keeps `status: draft`, reruns `check` and returns `Status: draft-ready`.

## Build-Plan
Brief:

```text
LEVEL: 1     MODE: normalise | preview | create
PLAN: <path>     SLUG: <slug>     BACKEND: taskmaster | linear (D-nnn)     TOOL VERSION: <checked value>
DECISIONS: D-nnn ...
REVIEW REPORT: <path>                     (normalise, revision only; the brief says whether PLAN is yours or the owner's)
APPROVED PLAN: D-nnn, digest <sha256>     (preview and create)
APPROVED PREVIEW: D-nnn                   (create only)
APPROVED MANIFEST: <sha256>               (create only: the SHA-256 the preview returned)
PROJECT TO CREATE: <key> | none           (create only: the project the approved preview listed, if any)
```
Each mode is a fresh run that returns when done, so nothing waits inside a sub-agent for the owner.

- `normalise`: when the supplied plan is not in the plan format. Build-Plan writes a new plan file preserving the source's IDs, lists and wording, verifies missing facts in source, marks unknowns as open questions, leaves the original untouched, and returns `Status: draft-ready` for review. No tickets yet. A plan-level unknown that blocks everything comes back as `Status: needs-input`. With `REVIEW REPORT` (the one revision after `changes-required`), the brief says whose plan `PLAN` is. For its own earlier normalised plan it revises that plan in place and never creates another; a plan the owner wrote it never edits, and it writes the revision as a new file with the same `slug:` and a new file name, and returns the path. Either way it fixes each blocking finding, keeps `status: draft`, reruns `check` and returns `Status: draft-ready`.
- `preview`: when the plan is approved. It checks the plan's digest against the approval and that the plan's status is `approved`, finds the project and any existing tickets (after a re-run it rebuilds `map.md` from them by matching each `spec_id` to its key), runs `check` and `emit --digest <approved digest>` into `.tokenmiser/import/<slug>/` (`emit` recomputes the digest from the bytes it emits and writes nothing, exiting 2, if it differs), and previews. It creates nothing. If `emit` reports every key mapped there is no manifest, no dry run and nothing to create: it goes to the verification. Taskmaster with an existing project: Task-Clerk runs the dry run (an `administer` brief with no grant, so nothing is applied). Taskmaster with no project yet: the dry run needs the project, so the preview lists the project to be created, presents the summary `emit` printed with the manifest's entries, and says the server has not dry-run it. Linear: it presents the emitted summary of issues, edges, labels and projects and says the server has not validated it. The preview returns the SHA-256 of the manifest (Linear: the summary) from `emit-index.txt`, every existing ticket it found with ID and title, and where a new project's board will live (a directory inside the checkout, or under the user data directory outside a Git checkout). Return: `Status: preview`.
- `create`: when the preview is approved. You start it with the decision ID of the owner's approval, `APPROVED MANIFEST` (the SHA-256 the preview returned) and, in `PROJECT TO CREATE`, the project that preview listed (or `none`). It re-runs `emit --digest <approved digest>` and returns `blocked` if the SHA-256 of the manifest it emits differs from the approved one (`map.md` changed since the preview); otherwise it has Task-Clerk create the listed project if it is still missing (only if `PROJECT TO CREATE` equals the plan's `project`, otherwise it returns `blocked`; the approved preview's decision ID is Task-Clerk's grant), and on Taskmaster has Task-Clerk dry-run the manifest and apply it only if the dry run is clean (otherwise it stops and reports, leaving the project and writing no tickets). On Linear Task-Clerk creates the listed labels and then the issues. It asks Task-Clerk for each batch entry's key and ID, records the pairs in `map.md` after each batch and verifies. If `dependency cycles` is refused (exit 4), it reports that and does not treat the graph as verified. Return: `Status: imported`.

Project creation: the owner's approval of a preview that lists the project authorises creating it. Ask the owner to approve the preview, which names any project to be created and says whether the server has dry-run the import, and log that approval together with the manifest SHA-256 it names; pass the listed project in `PROJECT TO CREATE` and that SHA-256 as `APPROVED MANIFEST`. Nothing is created at plan approval or in `preview`. On Taskmaster, Build-Plan checks `backend info` first (with `--project <key>` once the project exists, without it before then, when `mode` is `null`: read `configured_mode`): when `configured_mode` or `mode` is `server`, it attempts neither project creation nor graph writes (dependencies, parents), which are refused with exit 4, and it never imports without the parent and dependency links. On Linear, a team key is needed to create a project and any label the preview lists is created at `create`.

A plan too large for one batch is split: after the first manifest is applied, Build-Plan emits again with `--map`, and the next batch gets its own `preview` run and owner approval, so `preview` and `create` repeat for each batch. Linear creates at most ten issues per Task-Clerk spawn, parents first, then relations.

After a failed, partial or unknown write nothing is replayed: Build-Plan reads the tickets and matches them by `spec_id` or `Spec-ID:`. A `partial` entry is recorded in `map.md` like any other; its missing dependency edges are added one by one, each in its own Task-Clerk brief, and a missing parent is reported to you for the owner, since no agent may set one. Only with authority does it create what is missing, in a new document. It then verifies: every plan key has one ticket, every dependency exists (`dependency list` per ticket, counting rows of `kind` `depends_on` only), Taskmaster `dependency cycles` is clean, and the stage-1 ready list is what the plan predicts for the tasks imported so far.
