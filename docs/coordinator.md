# Coordinator — stage and area dispatch

[Home](../README.md) · [Task workflow](task-workflow.md) · [Task-Clerk](task-clerk.md) · [Engineer](engineering.md) · [Reviewer](reviewer.md) · [Security](security-model.md)

Coordinator runs one bounded area of one stage of an approved plan, for the main thread. It dispatches ready tickets to executors, enforces file ownership and gates, uses Task-Clerk for every ticket operation, and returns a fixed handback. It never plans, implements, edits source, runs tests or builds, stages, commits or pushes, and it never talks to the owner.

**Status: two disposable live trials on 2026-12-30; not qualified.** The template is installed with the [`tasks` group](task-workflow.md#what-the-group-installs). In the second trial one Coordinator-run area of a supplied plan went through a blocker ticket with a dependency edge to stage acceptance. The Coordinator briefed the Engineer, which commissioned Diagnostics and a level-3 Reviewer; the Coordinator commissioned no gate itself, and the main thread commissioned further reviews directly. See [runtime validation](runtime-validation.md#2026-12-30-live-trials).

## Model and installation

- Requests `claude-opus-5-6` with effort `medium`, default permission mode. Opus 5.6 is a Covered Model, so the [model prerequisites](operator-setup.md#model-and-claude-code-prerequisites) apply.
- Inherits the host tool pool minus the known exclusions, so it keeps `Edit`, `Write`, `Bash` and `Agent`. Its shell is not configurable, and its write limits are instructions, not OS controls. Its instructions ask for one plain command per Bash call, from the checkout root, with no variables, substitutions, chaining, `; echo $?` or `git -C`, because the host's allow rules match plain commands only.
- Install with the `tasks` group, which also installs its six dependencies:

```bash
python3 -B "$INSTALLER" add --target "$HARNESS" --agents tasks --dry-run
python3 -B "$INSTALLER" add --target "$HARNESS" --agents tasks
python3 -B "$INSTALLER" check --target "$HARNESS"
```

## Architecture

```mermaid
flowchart TD
    MT["Main thread (level 0): owns scope, owner contact, acceptance"] -->|"brief, LEVEL 1"| C["Coordinator (level 1)"]
    C -->|"ticket operations"| TC["Task-Clerk (leaf)"]
    C -->|"implement tickets"| E["Engineer (level 2)"]
    C -->|"test tickets"| D["Diagnostics (level 2)"]
    C -->|"docs tickets"| W["Documentarian (level 2)"]
    C -->|"investigate tickets and discovery"| I["Investigator (leaf)"]
    C -->|"gate reviews"| R["Reviewer (read-only)"]
    E -->|"level 3 checks"| D3["Diagnostics (level 3, no Agent)"]
    E -->|"gate review"| R3["Reviewer (level 3, no Agent)"]
    W -->|"gate review"| R3
    C -->|"handback"| MT
```

Arrows show permitted commissioning. Depth is recorded in the brief: a level-2 executor may spawn a level-3 checker, and a level-3 agent never spawns.

## Levels

| Level | Who | May spawn |
| --- | --- | --- |
| 0 | main thread | yes |
| 1 | the Coordinator, a planner, or an executor briefed directly | yes |
| 2 | an executor the Coordinator briefs; a checker or helper under a directly briefed executor | yes |
| 3 | a checker or helper under a level-2 executor | no |

The host withholds `Agent` at level 3. The Coordinator spawns only while it holds `Agent`. Without it, the Coordinator returns `STATE: blocked` naming the missing tool, so the main thread can dispatch directly. A level-2 agent that spawns a level-3 child hands over the ticket text exactly as Task-Clerk returned it, the diff and the evidence.

Children, each where installed: Engineer, Diagnostics, Documentarian, Reviewer, Investigator and Task-Clerk. Engineer-Advanced, Diagnostics-Advanced and Reviewer-Advanced only when the brief's `ADVANCED TIERS` line authorises them, within its scope and budget. A child that is not installed returns to the main thread.

## The brief

The main thread writes the brief. It names the role, level, actor, backend, plan, slug, stage and area, followed by:

- **Context, goal, constraints, decisions, risks, acceptance criteria, open questions and first steps**: the stage's state, what this area must deliver, owned paths and exclusions, the `D-nnn` decisions in force, and what the main thread will check.
- **Tickets**: a list of IDs, or every ready ticket with the labels `plan-<slug>`, `stage-<n>` and `area-<name>`. One form only.
- **Baseline**: roots, revision, and modified and untracked files.
- **Gates and checks**: per ticket kind, and whether `CHECKS` is `executor` (the default) or `coordinator`.
- **Closure grant**: `yes` or `no`.
- **Advanced tiers**: `none`, or a scope and budget.
- **Limits**: the template's example is 5 tickets per run, 1 writer and 2 attempts per blocker.
- **Handoff directory** and `RETURN: handback`.

The brief has no command list. Commands come from each ticket's acceptance criteria and the repository's documented build and test commands, within host permissions. Any effect outside the checkout needs authority written in `CONSTRAINTS`. A missing field or unresolved conflict goes under `OPEN QUESTIONS`; the Coordinator does not guess. It reads ticket summaries, not bodies, unless file ownership needs more.

## Task-Clerk and the backend

The Coordinator never calls a task system. It gives Task-Clerk `REQUESTER: dispatcher`, the mode (`retrieve` or `administer`), `BACKEND`, level, project, ticket IDs or query, actor, exact changes, and the decision or grant that allows a write. It asks for only the fields it needs. Comment text goes in a `0600` file in the handoff directory whose path it gives Task-Clerk, and a close reason is one line without a double quote, a backtick, `$` or a backslash. Each file it will pass to `taskmaster` (comment text, a blocker's description and acceptance) gets `chmod 600` as soon as it is written, because `taskmaster` refuses a document that group or others can write. Behaviour that shapes its decisions, as the template describes it:

- Ready work omits tickets with open dependencies. The ready list cannot be sorted, so the Coordinator chooses by priority. Priority is a number, 0 highest. Ready work is unassigned only, and the ready, blocked and in-progress lists never include epics.
- It asks for the `standard` view when labels or the plan key matter, and for all pages on plan-wide lists. A list is complete only when it exits 0 without `more_available`.
- It never uses `claim-next`, `heartbeat`, `release` or `reclaim`. It starts work by assigning the executor's actor and setting `in_progress`. It never uses a manual `blocked` status for blockers.
- Once a ticket has an assignee, every later write names that assignee as actor. Actor names carry a per-session suffix, for example `coorda7f2`. They record attribution and grant nothing.
- A write with an uncertain result is never repeated blind. Task-Clerk re-reads the state first.
- On Linear, assignees are real people. A ticket is started by moving it to a started state and commenting the actor. Nobody assigns on Linear.

## Dispatching a ticket

1. Take the ready ticket with the best priority, ties going to the lowest ID, from the brief's `TICKETS`. An epic is never dispatched. A `decision` ticket is never dispatched; it goes under `OPEN QUESTIONS`.
2. Start it with one Task-Clerk call: assign the executor's actor, set `in_progress`, and comment the level, actor, baseline, owned paths and handoff file.
3. Brief the executor with the ticket ID, `LEVEL: 2`, actor, backend, `PROJECT`, baseline, owned paths, `CHECKS`, gates, its handoff file `<HANDOFF DIR>/<ticket>-<actor>.md`, `POST COMMENT: yes` and `RETURN: handback`. Engineer takes `implement`, Diagnostics `test`, Documentarian `docs`, and Investigator `investigate`.
4. The executor fetches the whole ticket through Task-Clerk, begins at its First Steps and records short milestone notes in its handoff file.
5. It runs the gates or returns for them, posts its comment through Task-Clerk in the handback format, and returns the same text.
6. The Coordinator checks the comment against the Task-Clerk result the executor cites, confirms the gates passed, then closes the ticket or has the work remediated. An executor that returns nothing: the Coordinator compares the tree with the baseline and retries once, passing that evidence.

An `investigate` ticket goes to Investigator, which cannot touch tickets. The Coordinator fetches the ticket through Task-Clerk, passes the text unedited, checks the sources Investigator cites and posts the comment.

## File ownership

- One writer per checkout at a time, unless the work is shown to be separate. To run two, the Coordinator reads both tickets' Context and Constraints, lists non-overlapping owned paths, confirms that neither ticket's checks read the other's paths, and records each ticket's paths in its start comment. Otherwise tickets run one after another.
- Owned paths between areas come from the main thread in the brief. A path beyond them means the Coordinator returns.
- An executor that must edit beyond its owned paths stops and returns first.
- While a candidate is under check, nobody edits its files or the inputs of its checks.

## Gates

| Kind | Executor | Gate |
| --- | --- | --- |
| `implement` | Engineer | Diagnostics on the frozen candidate, then Reviewer |
| `test` | Diagnostics | Reviewer, commissioned by the Coordinator |
| `docs` | Documentarian | Check the diff, then Reviewer; a trivial non-behaviour edit may state why it skips review |
| `investigate` | Investigator | The Coordinator checks the cited sources and posts the comment |
| `decision` | owner, through the main thread | The main thread logs `D-nnn`, comments it and closes the ticket |

With `CHECKS: executor` the Engineer commissions Diagnostics and Reviewer, and Documentarian commissions its Reviewer. With `CHECKS: coordinator` the Coordinator does both. Exactly one party owns each test scope.

A review counts as a gate only when all five conditions hold:

1. The Reviewer is a fresh agent that took no part in producing the candidate.
2. Its brief carries the ticket text exactly as Task-Clerk returned it, or the ID if the Reviewer can fetch it (a level-3 Reviewer cannot, so it gets the text, and an ID alone also needs `BACKEND`, `PROJECT` and `LEVEL` in the brief); the real diff including untracked and deleted files; and the test evidence. A producer's brief says `PRODUCER: yes`.
3. The brief contains no conclusion and no verdict the producer would like.
4. The brief and the complete report are stored unedited in the handoff file and cited in the return.
5. The producer requests one review per candidate, and another only after the candidate changes or after an `incomplete` verdict whose missing input is now supplied. Every verdict is reported.

For risky work (authentication, authorisation, secrets, cryptography, money, deletion or migration of data, public interfaces) a second review may be ordered. When any safeguard lacks evidence, the Coordinator commissions the review itself. Integration reviews are always the Coordinator's. A rule file other than the delegation rule that has the main thread commission reviews outranks this section: the Coordinator returns the gate pending.

The delegation rule's Task workflow line names the Coordinator as a requester, so the Coordinator may commission Diagnostics and Reviewer for these gates within its brief. In the 2026-12-30 second trial the Coordinator commissioned no gate itself: it briefed the Engineer, which commissioned Diagnostics and a level-3 Reviewer, and the main thread commissioned further reviews directly; see [limitations](limitations.md).

## Closure

A ticket closes only when all of these hold for the candidate as it now stands:

- Each acceptance criterion has evidence, including the `Docs:` criterion, which the Reviewer checks against the documents it names.
- Any required review ended `satisfactory-for-scope`.
- No blocking finding is open.
- Nothing has changed since the evidence was gathered.

With `CLOSURE GRANT: yes` the Coordinator closes the ticket and names the evidence in the reason. Without a grant it works only tickets that are ready now, then returns with the tickets awaiting closure listed. It returns `STATE: in_progress` when assigned work remains, or `ready_for_review` when none does, and the main thread closes those tickets and briefs it again. A Coordinator never closes an epic; the main thread does.

## Blockers, follow-ups and escalation

**Quick fix.** An executor may fix its own blocker only when all of these hold: the fix serves the ticket's goal; it stays inside the owned paths; it changes no interface, dependency, configuration or design beyond what the ticket covers; it works first time; and it is verified. The executor records it under `DECISIONS`.

**Dependency ticket.** Otherwise the executor returns `STATE: blocked` with the exact blocker, the evidence and a proposed remedy. The Coordinator, not the executor, creates the ticket, so parallel agents cannot create duplicates:

1. Search the plan's open tickets for the same blocker. If one exists, add only the dependency.
2. If none exists, create the ticket under the source's epic with all eight sections, priority P1, and the labels `plan-<slug>`, `stage-<n>` (copied from the source), `area-<name>` and `kind-<kind>`. For a defect, the acceptance is a reproduction that fails before the fix and passes after, plus a regression test. The Coordinator writes the description and acceptance criteria to two files in the handoff directory, named `<source ticket>-blocker-<n>-description.md` and `<source ticket>-blocker-<n>-acceptance.md`, with `n` the next unused number (a follow-up uses `followup` in place of `blocker`). It briefs Task-Clerk to create the ticket with `--parent`, `--description-file` and `--acceptance-file`. The create carries no dependency. The title holds none of `"`, a backtick, `$` or a backslash (a single quote is allowed); a `blocked` that names such text is Task-Clerk's screening, not a backend refusal, so the Coordinator rewords the title and retries once.
3. It briefs Task-Clerk, in a separate brief, to add one edge: the source requires the new ticket.
4. The source returns to open and unassigned. The dependency removes it from the ready list, and it reappears when the blocker closes.

Blockers that only the owner or an outside party can clear use `kind-decision`. A chain of two blockers is escalated. A source that fails for the same reason gets the comment `REMEDIATION n/2`, and is escalated after two. The next executor on a source ticket is fresh and receives both tickets' comments.

**Follow-up.** A side issue that does not block becomes a separate ticket labelled `plan-<slug>`, `area-<name>`, `kind-<kind>` and `follow-up`. It has no `stage-` label and no parent, because an open child would keep its epic from closing. Its priority matches its harm, default P3. The current ticket is never widened, and a follow-up does not keep the stage open.

**Escalate to the main thread** for a scope or design change, a new dependency or external effect, a material security or data decision, a need for an advanced tier, two failed attempts, a write that cannot be reconciled, or conflicting sources.

## Handback

Every executor returns the same handback for its ticket comment, and so does the Coordinator. Every heading appears; "none" is written where a section is empty.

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

- `open`: nothing started.
- `in_progress`: work left, for example at the ticket limit or while waiting for a closure.
- `blocked`: nothing in scope can proceed.
- `ready_for_review`: everything in scope is done and the requester should accept.

Ticket IDs, closures, gate results and verdict references go under `DONE`. Changed paths and commands go under `FILES/COMMANDS`. Decisions the owner must make go under `OPEN QUESTIONS`. Agent or tooling incidents go under `CONCLUSION / OUTPUT`.

## Agent and runtime incidents

The Coordinator records and raises material agent, delegation, tooling or workflow failures, including recovered ones, and includes recovered material incidents in its handback. It reports missing, malformed, cancelled or terminated child results on their behalf, confirms that a child has stopped before reassigning overlapping work, and does not retry unchanged failures. Persistence belongs to the main thread. If no approved destination exists, the record is returned and marked unconfirmed.

## Verification status

| Check | Status |
| --- | --- |
| Rendered front matter (model `claude-opus-5-6`, effort `medium`, inherited pool minus exclusions) | Verified offline by rendering the installer output |
| Installer selection and file placement | Covered by offline tests |
| Dispatch, gates, closure and handback in a live run | Partly observed in the 2026-12-30 second trial: one area dispatched through a blocker ticket and reached stage acceptance. The Coordinator commissioned no gate itself; the Engineer and the main thread did. Handback content is not separately recorded |
| Task-Clerk ticket operations on a disposable board | Observed through `taskmaster` in the 2026-12-30 trials; Linear not run |
| Routing of Coordinator commissions | Unverified as a Coordinator commission: the delegation rule and this template allow Diagnostics and Reviewer commissions, but in the 2026-12-30 second trial the Coordinator commissioned no gate itself |

Related: [Create-Plan](create-plan.md), [Build-Plan](build-plan.md), [specialist routing](specialist-routing.md#spawn-rights).
