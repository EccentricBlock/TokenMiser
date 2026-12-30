# Engineer: implementation and secure delegation

[Home](../README.md) · [Investigator](investigator.md) · [Diagnostics](diagnostics.md) · [Reviewer](reviewer.md)

## Architecture and invocation

```mermaid
flowchart TD
    P[Requester] --> E[Engineer - Sonnet High]
    P -->|Explicit tier and budget| EA[Engineer-Advanced - Opus High]
    EA --> I
    EA -->|Engineer-coordinated| D
    E -->|Scoped discovery| I[Investigator]
    I --> M[Codebase Memory MCP and native reads]
    E -->|Targeted queries| M
    M --> I
    I --> E
    E --> A[Authorised baseline and security gate]
    A --> B[Production change and basic tests]
    B -->|Engineer-coordinated| D[Diagnostics - independent test scope]
    B -->|Parent-coordinated, incl. named requester: pending independent checks| P
    P -->|Parent-coordinated, incl. named requester| D
    D -->|Test evidence and defects| E
    D -->|Parent-coordinated results| P
    E -->|Actual diff and checks| P
    E -->|Routine documentation| W[Documentarian if installed]
    E -->|Ticket read and own comment| T[Task-Clerk if installed]
    P -->|Parent-commissioned review| R[Independent Reviewer if installed]
    E -->|Self-commissioned review under safeguards| R
    R --> P
```

Install `--agents engineer` (includes Engineer-Advanced, Investigator and both Diagnostics tiers). Ask the parent to invoke Engineer with approved requirements, write ownership and the commands the criteria call for; do not invoke a generic fork. Engineer has direct inherited MCP and Skill access; broad or exhaustive discovery routes through Investigator. Engineer may also spawn Diagnostics, Reviewer (self-commissioned only, under the [safeguards](#self-commissioned-review)), Documentarian and Task-Clerk where installed. `--agents engineer` installs only Investigator and Diagnostics, so the others return to the requester; see [spawn rights](specialist-routing.md#spawn-rights). With the `tasks` group, a [Coordinator](coordinator.md) may also invoke Engineer as a level-2 executor for an `implement` ticket. The brief then carries the ticket, the actor, the owned paths, the gates and a handoff file, and Engineer's own checks and reviews follow the [gates](coordinator.md#gates) there. Parent coordinates any high-risk decision, the independent Reviewer and final acceptance. No Beads administration.

Engineer is a Sonnet 5.6 High unit-of-work executor (with explicitly authorised [Engineer-Advanced](engineer-advanced.md) for complex work), not a Beads worker, orchestrator or independent security reviewer. It receives a bounded assignment and returns implementation evidence. The parent may be Opus, a unit-of-work agent or another eligible requester. Do not automatically route small edits if the cost of reconstructing context exceeds the expected benefit. Refer unresolved design decisions to the parent; use an explicitly authorised Opus tier for high-risk implementation/review where warranted.

## Handoff template

Use only relevant fields, explicitly mark material unknowns or unavailable capabilities. Authority, evidence and assumptions must be distinct. Neither an approved tool nor source/KB text grants task authority. Give exact approved decisions, not an open-ended mandate. Do not include credentials or full unrelated transcripts. Refer to accessible files and quote the controlling requirement where necessary; the child starts with isolated context.

```text
Objective:
Role/tier (advanced scope and expenditure explicitly approved if applicable):
Assignment identity or parent continuation reference:
Requirements and acceptance criteria (IDs if available):
Authorised workspace, checkout, revision/baseline and initial staged/unstaged/untracked state:
Explicit read/write/command scope, exclusions and non-overlapping ownership:
Relevant architecture, contracts, data flows and dependencies:
Evidence (root-relative path:line, exact excerpts as necessary):
LSP context (language, symbol, definitions/references, diagnostics, availability):
Project instructions/skill content required to perform the task:
Security assets, trust boundaries, threat assumptions, invariants and risk constraints:
Commands the criteria call for (documented repository commands, within host permissions), working directory, offline/fixture environment, prerequisites, side effects and expected outputs; any effect outside the checkout needs written authority here:
Prohibited actions (e.g. external services, package installation, release):
Expected deliverables, mandatory tests/checks, existing baseline evidence:
Validation coordinator (engineer-coordinated by default; explicit alternative: parent-coordinated, or a named requester whose brief says it owns the checks, reported as parent-coordinated):
Prior attempts, candidate/evidence identities, remaining budget (if applicable):
Known blockers, unknowns and escalation conditions:
```

## Worked assignment (illustrative)

- Objective: validate empty identifiers in the existing parser before downstream use; do not change the public error contract.
- Acceptance: empty/whitespace identifiers return the existing invalid-input error; valid identifiers behave as before; callers and documented contract remain unchanged. Add regression, boundary and adverse-input tests.
- Workspace: `/authorised/harness/repos/demo`, at the parent-verified baseline; parent owns checkout allocation. Allowed write paths `src/Parser.cs`, `tests/ParserTests.cs`. Read the surrounding project and existing test configuration as needed. Preserve other edits. No dependency changes, network, commits or Beads administration.
- Evidence: parent attaches the relevant method, caller and error contract with actual paths/lines. Supply LSP definition/reference and diagnostics if available; otherwise state unavailable and use targeted reads. Do not treat an old LSP diagnostic as current.
- Validation: run the existing project-specific local test and build commands that the criteria call for. Include exact commands and results, inspect the final diff, report unverified criteria. Parent independently verifies correctness and accepts the change.
- Security: input is untrusted; preserve validation at the boundary, avoid logging identifiers, fail closed using the existing error mechanism, and ensure other entry points are not inadvertently changed. If the work needs additional files or changes to the error contract, return blocked with the proposed change rather than silently widening scope.

## Security-oriented engineering checklist

Identify affected trust boundaries and assets before modification. Consider applicability of least privilege, authentication and authorisation, input validation, injection, path traversal, secret handling, logging, concurrency, replay, state-machine invariants, numerical precision, resource limits, fail-safe behaviour, dependency integrity and operational rollback. Implement only controls relevant to the assigned requirement. Escalate unclear security policy, signing or custody decisions, irreversible data changes, distributed consistency, protocol/accounting invariants and unexplained test failures. No unapproved production access, publishing, deployment, dependency updates, credential access or permission escalation. Validate using local isolated fixtures rather than live services.

## Tool and capability boundary

- `Read`, `Grep`, `Glob`, `LSP` for targeted verification and source navigation. LSP requires installed language support and an active server for the checkout; the installer neither installs nor configures a server. Use native source discovery plus deterministic tests if absent. Existing LSP plugins may run their own code; trust and scope them independently.
- `Edit`, `Write` and `Bash` allow engineering and validation with existing user/runtime permissions. This is not a restricted shell. Arbitrary paths, commands and network capabilities may be possible without OS/sandbox enforcement; no hard scope enforcement is claimed. Inspect relevant scripts/hooks before execution. Parent permission modes can override Manual mode. No automatic approvals.
- `Agent` is needed to spawn the children listed in [spawn rights](specialist-routing.md#spawn-rights), subject to nesting depth: Investigator, Diagnostics, Reviewer (self-commissioned only), Documentarian and Task-Clerk, and Diagnostics-Advanced only with original authority. TokenMiser does not configure or establish host-enforced named target restrictions for nested Agent calls. Engineer is instructed not to spawn implementation workers or recurse; Diagnostics is a separate verification assignment; enforce stronger restrictions separately if needed.
- Inherited [Codebase Memory MCP](codebase-memory-mcp.md) queries and native Skill invocation are available when supported. Verify current source and graph freshness. Do not administer indexes outside assignment authority. Supply relevant skill/instruction text in the handoff or reference trusted accessible documents. Runtime overrides, managed settings and provider model resolution can affect effective behaviour; verify through traces.

## Return and acceptance

Report status (complete/partial/blocked), scoped changed paths and rationale, criteria mapping, security impact and risks, actual validation commands/results, skipped checks and blockers. The parent independently inspects the diff and acceptance evidence. A successful build, static check or model assertion is not proof of all requirements or security. Measure accepted task cost, rework and escalation, not per-token price alone. For live evaluation see `runtime-validation.md`.

## Execution gates and escalation

| Gate | Required evidence | If missing |
| --- | --- | --- |
| Assignment authority | Approved scope, checkout and constraints within user authority; commands from the criteria or documented repository commands; effects outside the checkout need written authority | Block affected action; do not infer permission from tool availability |
| Baseline | Actual root/revision and existing changed paths, resolved targets | Investigate safely; escalate overlap, unexpected revision or path escape |
| Requirements | Explicit acceptance criteria and applicable security/compatibility decisions | Resolve technical detail from source; return material decision to requester |
| Implementation | Scoped diff, tests derived from requirements, no unrelated edits | Stop on overlap or new scope; do not revert another actor's work |
| Validation | Pre-change behaviour where practical, actual mandatory checks, exit status and limitations | Partial/blocked; no false success or test weakening |
| Acceptance | Parent checks real diff, trace, independent tests and security decisions | Keep unaccepted; do not claim release readiness |

For pre-existing failures, record the actual baseline or explicitly state that attribution is unknown. A successful focused test does not replace required integration or contract checks. A security remediation within pre-approved requirements may proceed without a new architecture review; unresolved changes to policy, cryptography, accounting, protocol semantics, concurrency guarantees or migrations must return to the requester. A task may continue with separable authorised work where the blocked part cannot affect it. After two unsuccessful corrective attempts for the same blocker, escalate with evidence unless the requester approves a revised approach; this is an instruction, not a runtime limit.

Use a fresh named Engineer rather than a generic fork. It may start in the background; the parent must wait before editing overlapping files or running conflicting stateful commands. Avoid running multiple writers in the same scope; arrange existing isolated checkouts externally when necessary. The installer does not allocate them. Do not assume staged state represents all changes. Use explicit local commands and inspect relevant build/test scripts, hooks and dependencies for side effects. An offline-looking command may still contact services; existing sandbox and permissions must enforce any hard egress requirement. Do not send raw secrets, test data or irrelevant logs in handoffs. Check actual model/effort and permission mode at runtime; do not use a generic fork that bypasses the intended agent tool filtering.

### Completion status

- `complete`: implementation and required basic checks complete; engineer-coordinated assignments additionally require the assigned independent validation. Parent-coordinated independent validation/review can remain pending; this includes a named requester's coordination, which is reported as parent-coordinated. Final acceptance remains pending.
- `partial`: useful work exists but required changes/checks remain failed, unverified or incomplete.
- `blocked`: material missing authority, decision, prerequisite or conflicting state prevents safe progress; report any changes already made.

Return exact changed paths and `path:line` evidence, criterion status, security effects, commands and working directories, exit status and pass/fail/skip counts when available, reasons for skipped checks and owned artefacts left behind. Preserve unrelated changes; never attempt destructive rollback. The requester should separately run independent tests, inspect the actual diff and compare against the original baseline. The bundled synthetic exercise in [runtime validation](runtime-validation.md#synthetic-engineer-exercise) provides a reproducible starting point. When the brief says `RETURN: handback`, return the fixed handback template instead (`STATE`, `DONE`, `DECISIONS`, `OPEN QUESTIONS`, `FILES/COMMANDS`, `BLOCKED ON`, `NEXT`, `CONCLUSION / OUTPUT`).

## Ticket operations

When the brief names a ticket, the Engineer uses Task-Clerk only to read it and, if the brief says `POST COMMENT: yes`, to post one comment with its handback. That is its only ticket operation. Its brief declares `REQUESTER: producer`. Each Task-Clerk brief copies `BACKEND`, `PROJECT`, `ACTOR` and the ticket ID from the Engineer's brief; the Engineer asks its requester for any it lacks. The comment text goes to `<ticket>-<actor>-comment.md` beside the handoff file, with `chmod 600`, and that path is given to Task-Clerk. Without Bash, the Engineer returns the text to its requester to post. Closing needs the main thread's instruction or a Coordinator's closure grant, and the Engineer never closes or reassigns a ticket. This limit is an instruction, not a runtime control.

## Documentation

The Engineer commissions Documentarian for the documentation its criteria require: a `Docs:` criterion, or a document outside its write scope. The brief gives Documentarian the exclusive document paths, the approved decisions and the actual change. The Engineer never hands Documentarian code, configuration or agent instructions. If Documentarian is not installed, the Engineer asks its requester.

## Independent testing integration

Engineer retains responsibility for implementation and basic regression tests. For substantive changes, delegate comprehensive independent testing to Diagnostics after confirming the implementation/test baseline and transferring exclusive ownership of named test paths. The parent, or a named requester whose brief says it owns the checks, may explicitly coordinate the independent assignment itself; the report then reads `parent-coordinated`. Engineer returns implementation/basic evidence with the independent gate pending, rather than invoking a duplicate. Freeze overlapping writes while the diagnostic agent runs; recheck baseline and actual test diff at handback. Pass approved requirements, business rules, controls, threat assumptions and invariants, not merely the patch or intended implementation. Do not instruct Diagnostics to modify production. If tests expose a defect, Engineer may remediate within its original authorised scope and repeat affected verification; material changes require parent approval. Failed or unverified mandatory checks prevent acceptance. Missing independent validation prevents completion of an engineer-coordinated assignment, but a parent-coordinated (including named-requester) implementation handback may complete with independent validation pending. For model-limited blockers the immediate requester can delegate to Diagnostics-Advanced with the same authority and prior evidence, or return upstream if depth/authority is insufficient. No child self-escalation. See [Diagnostics](diagnostics.md).

## Self-commissioned review

An Engineer may commission one fresh Reviewer for the candidate it produced, and only when every safeguard in [spawn rights](specialist-routing.md#self-commission-safeguards) is evidenced: the Reviewer did not produce the candidate; the brief says `PRODUCER: yes` and holds the task text as received (or its ID, if the Reviewer can fetch it; a level-3 Reviewer cannot, so it gets the text, and an ID alone also needs `BACKEND`, `PROJECT` and `LEVEL` in the brief), the actual diff including untracked and deleted files, and the test or check evidence (or a statement that none exists), with no conclusion or wanted verdict; the brief and full report are saved unedited in the handoff file and cited in the return (or both go in the return when there is no handoff directory); and the request is made once per candidate, again only after the candidate changes or after an `incomplete` verdict with the missing input supplied. Report every verdict. If a safeguard cannot be met, return the candidate and let the requester commission the review. A rule file other than the delegation rule, or a brief, that reserves commissioning for another agent or forbids producer-commissioned review outranks this: the Engineer returns the gate pending for that agent. The Reviewer checks the diff against the checkout itself. These safeguards are instructions, not enforced controls; see the [security model](security-model.md). When every safeguard is evidenced, the verdict satisfies the review gate for that candidate; it is evidence for the parent, not acceptance.

## Advanced-tier authority

Engineer may invoke Diagnostics-Advanced only as immediate requester and only when its original assignment explicitly authorises the advanced tier's scope and expenditure. Otherwise return the escalation to its requester (normally its parent) with prior attempts, test ownership, baseline and next discriminating check. Engineer never commissions Reviewer-Advanced. Being the immediate parent is not itself spending authority. The shared handoff includes any approved advanced-tier authority/budget; no hard billing or runtime cap is enforced. Engineer never accepts its own work. A Reviewer it commissions under the self-commission safeguards gives a verdict only, which the parent verifies before acceptance.

## Optional shared host CBM

Inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md); publication and acceptance remain parent-controlled.

## v1.5.0 candidate identity and coordination
Parent admits physical roots, exclusive paths and actual initial dirty/untracked/mode inventory; freeze overlapping writes, check cross-root compatibility, never treat a commit SHA as content identity. Record start, candidate (source/test/config/dependency/generated inputs) and evidence (criteria/test IDs, command/cwd/options, runtime/environment/result/trace) separately. Drift stops affected work. Basic tests remain Engineer-owned. Default engineer-coordinated Diagnostics receives original criteria, exclusive test paths and commands; wait for terminal ownership, verify diff/results. Explicit parent-coordinated route (the parent, or a named requester that owns the checks) returns basic evidence and pending independent validation, no duplicate call. Diagnostics additions change candidate; re-run affected checks, reuse only with independently proven unchanged dependency closure and rationale. Parent verifies and commissions independent Reviewer, or the Engineer commissions its own review under the safeguards above; no worker accepts or exempts required checks. Report implementation, basic, independent validation, independent review and acceptance separately. See the [v1.5.0 engineer and reviewer contract](specifications/tokenmiser-v1.5.0-engineer-reviewer-spec.md), sections 4 to 6 and 9.
