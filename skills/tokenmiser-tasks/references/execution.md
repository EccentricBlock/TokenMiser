# Execution

The main-thread loop is in [SKILL.md](../SKILL.md). This file holds the briefing and dispatch rules. A Coordinator carries the same rules; apply them yourself whenever you dispatch executors directly.

## Levels
| Level | Who | May spawn |
|---|---|---|
| 0 | main thread | yes |
| 1 | coordinator, planner, or an executor you brief directly | yes |
| 2 | an executor under a coordinator; a checker or helper under a directly briefed executor | yes |
| 3 | a checker or helper under a level-2 executor | no |

Four levels at most. The host withholds `Agent` at level 3 by default, and you must not change host settings. Every brief states `LEVEL`. An agent that lacks `Agent`, or sits at level 3, never tries to spawn and returns its needs to its spawner. A level-2 agent that spawns a level-3 child hands over everything the child needs: the ticket text exactly as Task-Clerk returned it, the diff and the evidence. A level-3 Documentarian cannot commission a review of its own work; the Engineer that spawned it does. When a Coordinator cannot run (no `Agent`, lowered nesting limit), dispatch executors yourself at level 1.

## Task-Clerk operations
A brief names an operation and Task-Clerk maps it to the backend. Give Task-Clerk `REQUESTER` (your kind: `main` for the main thread, `dispatcher` for a Coordinator), the mode (`retrieve` or `administer`), `BACKEND`, level, project, ticket IDs or query, actor, exact changes or document paths, and the decision or grant that allows writes. For a close, cite your own instruction (a decision ID or the owner's words) or the Coordinator's closure grant; Task-Clerk refuses it otherwise. An executor's Task-Clerk calls are reads and one comment. Comment text travels as a `0600` file whose path you give Task-Clerk; a reason or search text is one line without `"`, a backtick, `$` or a backslash.

| Operation | Taskmaster | Linear MCP |
|---|---|---|
| Find the project | `project list`, `backend info` | find the project; a team key is needed to create one |
| Find imported work | `ticket list --label plan-<slug> --view standard --all` (closed tickets included) | list the project's issues with that label; match the `Spec-ID:` line |
| Create | `ticket create-many`, dry run first | one create per issue, in an unstarted state; epic as parent issue, task as sub-issue |
| Create one ticket (a blocker or a follow-up) | `ticket create` with `--description-file`, `--acceptance-file`, and for a blocker `--parent` | one create, in an unstarted state; a blocker is a sub-issue of the epic with no relation, a follow-up has no parent and no relation |
| Add one dependency | `dependency add` (the blocker's edge, in its own brief) | one "blocked by" relation |
| List dependencies | `dependency list` | the issue's "blocked by" relations |
| Stable identity | `spec_id` | first description line `Spec-ID: <slug>/<key>` |
| Dependency | `depends_on` | "blocked by" relation |
| Priority | `P0` to `P4` | P0 Urgent, P1 High, P2 Medium, P3 and P4 Low |
| Ready work | `board ready` with labels and `--unassigned` | issues with the labels, never an epic, in an unstarted state (not backlog), with every blocker completed |
| Blocked work | `board blocked` | issues with an incomplete blocker, never an epic |
| In-progress work | `board active` with labels | issues with the labels, never an epic, in a started state |
| Start | `ticket assign`, `ticket update --status in_progress`, `comment add` | move to a started state; comment naming the actor (assignees are real people; agents never assign) |
| Return to ready | `ticket update --status open`, `ticket unassign` | move to an unstarted state |
| Close | `ticket close --reason` | check that no child or blocker is open (Linear will not refuse), move to a completed state, comment the reason |
| Defer | `ticket defer` | move to the backlog state and comment the decision |
| Preview | `--dry-run` | none: only the generated summary; say so to the owner |
| Uncertain write | exit 7 or 8 | any error or timeout: re-read, allowing for lag, before anything else; never retry blind |

Taskmaster behaviour that shapes dispatch:
- Never use `claim-next`, `heartbeat`, `release` or `reclaim`. Assign the actor and set `in_progress` instead.
- `board ready` omits tickets that still have open dependencies, accepts repeated `--label` filters and refuses `--sort`. Blockers are therefore dependencies, and you choose by priority from the result. Priority comes back as a number: compare numbers, not `P1`.
- A manual `blocked` status survives the close of its blocker, so never use it for blockers.
- `--view brief` omits labels and `spec_id`; ask for `standard` and have Task-Clerk return only the fields you named. A list is complete when it exits 0 without `more_available`; request `--all` for plan-wide lists.
- `close` refuses a ticket with an open blocker or child. Another actor cannot close, unassign, assign or change the status of in-progress work. Pass `--actor` equal to the assignee. The actor records attribution and is not an access control. `assign` passes the name being assigned. Once a ticket has an assignee, every write to it (return to ready and close included) passes that assignee, read from the ticket. To reassign, unassign under the old name, then assign the new one. Actor names are lower-case letters and digits with a per-session suffix (`coorda7f2`, not `coord-1`).
- Dependencies and parents must share one project. Removing a dependency, editing a comment and deleting a ticket are refused. Never give a plan epic the label `template`: closing the last child of such an epic is refused.
- `taskmaster` refuses a document passed with `--file`, `--description-file`, `--acceptance-file` or `--text-file` that group or others can write, and refuses board commands and documents below a directory they can write. The `.tokenmiser/` directories are mode `0700`; whoever writes a document that is passed to `taskmaster` runs `chmod 600` on it, and creates any further directory for it with `mkdir -m 700`, one level at a time, before writing.
- Taskmaster creates labels on first use and refuses `label create`. On Linear the import has already created every `stage-`, `area-`, `kind-` and `follow-up` label the plan could need.
- `ticket search` matches titles and IDs only. Find work by label, then compare `spec_id`.
- A timeout, exit 7 or exit 8 is an unknown write. Never replay it; read the state.

## Coordinator brief
```text
ROLE: Coordinator     LEVEL: 1     ACTOR: coorda7f2
BACKEND: taskmaster | linear (D-nnn)     TOOL VERSION: <checked value>
PROJECT: <key>     PLAN: <path>     SLUG: <slug>     STAGE: <n>     AREA: <name>

CONTEXT: where the work stands; what earlier stages produced that this area needs
GOAL: the stage goal and what this area must deliver
CONSTRAINTS: owned paths, exclusions, security and compatibility rules,
             authority for external effects
DECISIONS: D-nnn — text
RISKS: known risks in this area
ACCEPTANCE CRITERIA: what the main thread will check before accepting
OPEN QUESTIONS: unresolved items, blocking ones marked
FIRST STEPS: two or three actions

TICKETS: a list of IDs, or "every ready ticket with these labels" (one form only)
BASELINE: roots, revision, modified and untracked files
GATES: per kind (see Gates); CHECKS: executor | coordinator (default executor)
CLOSURE GRANT: yes | no
ADVANCED TIERS: none | scope and budget
LIMITS: 5 tickets per run, 1 writer, 2 attempts per blocker
HANDOFF DIR: .tokenmiser/handoff/
RETURN: handback
```
The brief has no command list. Commands come from each ticket's acceptance criteria and the repository's documented build and test commands, within host permissions; any effect outside the checkout needs authority written under `CONSTRAINTS`. A coordinator neither implements, edits source nor runs tests, and reads ticket summaries unless file ownership requires more.

## One ticket
1. The dispatcher takes the ready ticket with the best priority, ties going to the lowest ID. An epic is never dispatched.
2. One Task-Clerk call starts it: assign the executor's actor, set `in_progress`, and comment the level, actor, baseline, owned paths and handoff file.
3. The executor's brief carries the ticket ID, `LEVEL`, `ACTOR`, `BACKEND`, `PROJECT`, baseline, owned paths, `CHECKS`, gates, handoff file, `POST COMMENT: yes` and `RETURN: handback`, plus any constraint or decision the ticket lacks.
4. The executor fetches the whole ticket through Task-Clerk, begins at its First Steps and records short milestone notes in the handoff file.
5. It runs the gates or returns for them, posts its comment through Task-Clerk in the handback format below, and returns that same text.
6. The dispatcher checks the comment against the Task-Clerk result the executor cites and confirms the gates passed, then closes the ticket (see Closure) or has the work remediated.

Actor names carry a per-session suffix; they record attribution and grant nothing. An executor that returns nothing: compare the tree with the baseline and retry once, passing that evidence.

## File ownership
- One writer per checkout at a time, unless the work is shown to be separate.
- To run two writers, the dispatcher reads both tickets' Context and Constraints, lists non-overlapping owned paths, confirms that neither ticket's checks read the other's paths, and puts each ticket's paths in its start comment.
- Between coordinators, the main thread fixes each area's owned paths in the brief. A coordinator that needs a path beyond them returns.
- An executor that has to edit beyond its owned paths stops and returns first.
- While a candidate is under check, nobody edits its files or the inputs of its checks.

## Gates
| Kind | Executor | Gate |
|---|---|---|
| `implement` | Engineer | Diagnostics on the frozen candidate, then a Reviewer |
| `test` | Diagnostics | a Reviewer, commissioned by the dispatcher |
| `docs` | Documentarian | the dispatcher checks the diff, then a Reviewer; a trivial non-behaviour edit may state why it skips review |
| `investigate` | Investigator | the dispatcher checks the cited sources and posts the comment |
| `decision` | the owner, through the main thread | the main thread logs `D-nnn`, comments it and closes the ticket |

With `CHECKS: executor` the Engineer commissions Diagnostics and the Reviewer, and the Documentarian its Reviewer. With `CHECKS: coordinator` the coordinator does both. Exactly one party owns each test scope.

A review counts as the gate only if all five hold:
1. The Reviewer is a fresh agent that took no part in producing the candidate.
2. Its brief carries the ticket text exactly as Task-Clerk returned it (or the ID, when the Reviewer can fetch it; a level-3 Reviewer cannot, and an ID alone also needs `BACKEND`, `PROJECT` and `LEVEL` in the brief), the real diff including untracked and deleted files, and the test evidence. A producer's brief also says `PRODUCER: yes`.
3. The brief contains no conclusion, and no verdict the producer would like.
4. The brief and the complete report are stored unedited in the handoff file and cited in the return.
5. A producer requests one review per candidate, and another only once the candidate has changed or after an `incomplete` verdict whose missing input is now supplied. Every verdict is reported.

For risky work (authentication, authorisation, secrets, cryptography, money, deletion or migration of data, public interfaces) the coordinator or main thread may order a second review. When any safeguard lacks evidence, they commission the review themselves. Integration reviews are always theirs. A rule file other than the delegation rule that has the main thread commission reviews outranks this section: a producer returns the gate pending.

## Closure
Close a ticket only when all of these hold for the candidate as it now stands: each acceptance criterion has evidence, including the `Docs:` criterion (the Reviewer compares the documents it names with the change); any required review ended `satisfactory-for-scope`; no blocking finding is open; and nothing has changed since the evidence was gathered.

A coordinator with a closure grant closes and names the evidence in the reason. Without a grant it works only tickets that are ready now, since a dependent ticket stays blocked until its blocker closes, then returns with the tickets awaiting closure listed: `in_progress` when assigned work remains, `ready_for_review` when none does. The main thread closes those and briefs again. Only the main thread closes epics.

## Kinds that need no executor
An `investigate` ticket goes to Investigator, which cannot touch tickets: the dispatcher fetches the ticket through Task-Clerk, passes the text unedited and posts the result. A coordinator that meets a `decision` ticket returns it under `OPEN QUESTIONS`; the main thread asks the owner, logs `D-nnn`, comments it and closes the ticket.

## Blockers, follow-ups and escalation
Quick fix. An executor may fix a blocker itself only when all of these hold: the fix serves the ticket's goal; it stays inside the owned paths; it changes no interface, dependency, configuration or design beyond what the ticket covers; it works first time; and it is verified. The executor records it under `DECISIONS`.

Dependency ticket. Otherwise the executor returns `STATE: blocked` with the exact blocker, the evidence and a proposed remedy. The dispatcher, not the executor, creates the ticket, so parallel agents cannot create duplicates:
1. Search this plan's open tickets for the same blocker. If one exists, add only the dependency.
2. If none exists, create the ticket under the source's epic with all eight sections, priority P1, and labels `plan-<slug>`, `stage-<n>` (copied from the source), `area-<name>` (the plan area where the work belongs, else the source's) and `kind-<kind>`. For a defect the acceptance is a reproduction that fails before the fix and passes after, plus a regression test. Write the description (the seven sections other than Acceptance Criteria) and the acceptance criteria to two files in the handoff directory, named `<source ticket>-blocker-<n>-description.md` and `<source ticket>-blocker-<n>-acceptance.md` with `n` the next unused number (a follow-up uses `followup` for `blocker`), and brief Task-Clerk to create one ticket with the title, type, priority, labels, `--parent` (the source's epic) and the two file paths (`--description-file`, `--acceptance-file`); it returns the new ticket's ID. The create carries no dependency. A title holds none of `"`, a backtick, `$` or a backslash; a `blocked` that names such text is Task-Clerk's screening, not a backend refusal: reword the title and retry once.
3. Add the dependency "source depends on the new ticket" in a separate brief: Task-Clerk adds one edge, source requires the new ticket's ID (Taskmaster: `dependency add`; Linear: the source gets a "blocked by" relation to it).
4. Return the source to open and unassigned. The dependency removes it from the ready list, and it reappears by itself when the blocker closes.

If the backend refuses the create or the dependency (exit 4, which Task-Clerk returns as `blocked`), escalate it; never retry it or work round it.

The same route handles blockers that only the owner or an outside party can clear: use `kind-decision`. An executor with no coordinator returns to the main thread, which does the same. A blocker can be blocked in turn; a chain of two is escalated. If a returned source still fails for the same reason, comment `REMEDIATION n/2` on it, and escalate after two. The next executor on a source ticket is fresh and receives both tickets' comments. A blocker ticket beyond the coordinator's area or the stage goal is created the same way and reported under `BLOCKED ON`.

Follow-up. A side issue that does not block becomes a separate ticket (created like the blocker ticket in step 2, but with no `--parent` and no dependency edge) labelled `plan-<slug>`, `area-<name>`, `kind-<kind>` and `follow-up`, with no `stage-` label and no parent (an open child would keep its epic from closing), a priority matching its harm (default P3), and a comment saying where it was found. Never widen the current ticket. A follow-up does not keep the stage open.

Escalate to the main thread for: a scope or design change; a new dependency or external effect; a material security or data decision; a need for an advanced tier; two failed attempts; a write that cannot be reconciled; a create or dependency the backend refuses (exit 4); conflicting sources. The main thread takes whatever exceeds the approved scope to the owner.

## Handback
Executors use this for the ticket comment and the return when the brief says `RETURN: handback`; coordinators return it. Every heading appears; write "none" where empty.

```markdown
STATE: <open|in_progress|blocked|ready_for_review>
DONE:
- <completed facts>

DECISIONS:
- <decision + reason>

OPEN QUESTIONS:
- <clarifying questions>

FILES/COMMANDS:
- `<path or command>` — <why it matters>

BLOCKED ON:
- <none or exact blocker>

NEXT:
- <first concrete action for the next agent>

CONCLUSION / OUTPUT:
- <final outcome, artifact, or summary when complete>
```

`open`: nothing started. `in_progress`: returning with work left, for example at the ticket limit or while waiting for a closure. `blocked`: nothing in scope can proceed. `ready_for_review`: everything in scope is done and the requester should accept. Put ticket IDs, closures, gate results and verdict references under `DONE`; changed paths and commands under `FILES/COMMANDS`; decisions the owner must make under `OPEN QUESTIONS`; agent or tooling incidents under `CONCLUSION / OUTPUT`. Cite tickets and `path:line` instead of copying output.
