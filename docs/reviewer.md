# Reviewer: independent technical and security review

[Home](../README.md) · [Reviewer-Advanced](reviewer-advanced.md) · [Codebase Memory MCP](codebase-memory-mcp.md)

## Architecture and invocation

```mermaid
flowchart TD
    P[Independent requester] -->|Original requirements and verified diff| R[Reviewer - Sonnet High]
    R --> N[Native source / LSP]
    R --> M[Codebase Memory MCP queries]
    N --> V[Independent assessment]
    M --> V
    V -->|Findings, gaps, further discovery request| P
    R --> I[Investigator if authorised]
    R -->|Task text retrieval only| TC[Task-Clerk if installed]
    PR[Producing Engineer or Documentarian] -->|Self-commissioned review under safeguards| R
    P -->|Fallback| I
    I --> R
    TC --> R
    P -->|Approved high-risk escalation| A[Reviewer-Advanced]
    A --> I
    A --> P
    P --> X[Remediation or acceptance]
```

Install `--agents reviewer` (includes Investigator and Advanced). Request a fresh named Reviewer for independent read-only verification of implementations, claims, findings, original requirements, controls, architecture and test evidence, including after substantive changes and for existing-system audits. Do not substitute a generic agent. Independent executable test verification belongs to Diagnostics; substantive factual discovery belongs to Investigator. Read-only static analysis supporting the review is permitted. See [specialist routing](specialist-routing.md). Both Reviewer tiers may directly invoke only Investigator for bounded read-only discovery and Task-Clerk to retrieve task text. Those Task-Clerk briefs declare `REQUESTER: reviewer` and copy `BACKEND`, `PROJECT` and the ticket ID from the Reviewer's brief; Task-Clerk reads only for a reviewer and blocks any write. The parent or a named requester commissions a Reviewer, or the Engineer or Documentarian that produced the candidate may do so under the [self-commission safeguards](specialist-routing.md#self-commission-safeguards), unless a rule file other than the delegation rule, or a brief, reserves commissioning for another agent or forbids producer-commissioned review, which outranks that; Diagnostics and Investigator never commission one. With the `tasks` group, a [Coordinator](coordinator.md) commissions gate reviews when its brief sets `CHECKS: coordinator`, and always commissions integration reviews, under the Task workflow line of the delegation rule; in the 2026-12-30 second trial the Coordinator commissioned no gate itself (see [limitations](limitations.md)). If routing is denied, unavailable or its effects are unknown, use scoped reads or parent-mediated Investigator; no bypass. Graph-derived change impact never substitutes for verified baseline/diff. A clean scoped verdict is not release approval.

Reviewer (Sonnet 5.6 High) and Reviewer-Advanced (Opus 5.6 High) share one read-only contract. Both use native Read/Grep/Glob, optional LSP, host-available Codebase Memory queries and skills. All profiles request `default` unless independently configured as `dontAsk`; native tools are Read/Grep/Glob/LSP/Agent/Bash (profile-dependent) with on-demand skills and selected MCP. Direct Edit/Write/NotebookEdit remain excluded; Bash defaults to inherited. Neither has a configured turn cap or persistent memory. Only Investigator and Task-Clerk are authorised by instruction, not host-enforced target isolation. Reviewer may execute scoped read-only Git and authorised non-mutating static analysis, linters and scanners; never tests or builds. Parent retains acceptance; the requester commissions Diagnostics for executable test gates. Repository scope and server/LSP behaviour are not isolated by prompt instructions; enforce hard boundaries separately and verify MCP/LSP behaviour. No permission changes are made by the installer.

## Assignment and handback

The independent requester supplies original approved requirements and threat assumptions, scope, verified baseline and change inventory/diff (including staged, unstaged, untracked, deleted and renamed paths), relevant interfaces and LSP evidence, actual validation commands/results, and limitations. Use a fresh named reviewer rather than a fork or the implementing agent's continuation. A readable immutable snapshot or redacted diff artefact avoids dumping large diffs into the parent prompt; it must be within authorised scope. The Reviewer checks the supplied diff against the checkout itself (status, untracked and deleted files), within its read-only Git and shell permissions, and names anything it could not verify. The parent still verifies diff completeness and revision, and freezes relevant writes for the review. Reviewers inspect current files and supplied baseline evidence, not just worker summaries. For audit of an existing system, define the corpus rather than require a nonexistent diff.

Whatever the brief says, a brief that states a verdict it wants or producer conclusions (from the requester or a producer) is refused: the Reviewer returns `incomplete`, naming the defect, without reviewing. A claim quoted for the Reviewer to check is the subject of its review, not a wanted verdict. A producer's brief, which says `PRODUCER: yes`, must hold the task text as received (or its ID, if the Reviewer can fetch it), the actual diff including untracked and deleted files, and the test or check evidence (or a statement that none exists), with no conclusion or wanted verdict from the producer. A brief without that line is a requester's, which these producer checks do not bind. A level-3 Reviewer cannot fetch a ticket, so a brief that gives only its ID is `incomplete`, and the Reviewer says that the text is missing. A brief that gives only an ID also carries `BACKEND`, `PROJECT` and `LEVEL`, so the Reviewer can fetch it. The Reviewer names the candidate it reviewed so the producer can save the brief and full report with its return. When the producer's brief meets every safeguard, this verdict satisfies the review gate for that candidate; it is evidence for the parent, not acceptance.

Review correctness, security, architecture, requirements, compatibility, test effectiveness and documentation. Use the minimum sufficient change surface; for high-risk paths trace alternative entry points and actual enforcement. Require exact excerpts and path:line evidence, prioritise material defects, mark evidence strength and severity separately, check counterexamples and explicitly state unreviewed scope. Test findings are review evidence, not new test execution. If actual test evidence is missing or stale, request independent Diagnostics or another authorised runner through the parent; no self-approval.

| Verdict | Meaning |
|---|---|
| changes-required | Material defects or violated mandatory criteria; list gaps too |
| incomplete | Missing baseline, evidence, scope or checks prevent conclusion |
| satisfactory-for-scope | No blocking findings within explicitly completed scope and mandatory evidence verified |

A satisfactory scoped review is never release approval or a guarantee of security. Parent adjudicates severity, policy, risk acceptance and required re-review. Engineer fixes production, Diagnostics fixes tests or executes independent checks; parent requests a fresh review of changed baseline. Reviewer may not call either directly. Escalation to Reviewer-Advanced is parent-managed, for high-risk/model-limited reasoning with a bounded new approach and preserved attempt history; missing permissions, requirements or tooling are not model problems.

## Example finding format

````markdown
### F1 — Tenant boundary not enforced (security/change; High; confirmed)
Blocking: yes — mandatory R1 under the fixture policy.
Requirement: R1; impact: cross-tenant quota changes under the fixture's input model.
Evidence E1: repo:candidate/reservation.py:1-7 (synthetic fixture, inspected source)

```python
def reserve(account, tenant, amount):
    if not isinstance(amount, int) or amount <= 0:
        return False
    account['available'] -= amount
    if amount > account['available'] + amount:
        return False
    return True
```

Preconditions: caller can reach this function, supplies an account and a different tenant identifier, and requests a valid positive amount within available quota.
Expected vs actual: reject without state change vs successful debit.
Counterevidence: no check in the reviewed function; upstream controls outside reviewed scope unknown.
Remediation: parent route to Engineer to restore approved tenant check without changing legitimate calls or error contract. Affected interface: reserve(account, tenant, amount). Diagnostics independently verifies same-tenant allowed, cross-tenant denied and unchanged state on rejection; parent commissions re-review of reserve, callers and current regression evidence.
````

See the synthetic `tests/fixtures/reviewer-demo` and golden `tests/reviewer-cases.json`. Offline tests establish that the baseline and defective candidate both pass the weak existing suite, that the planted behavioural defects are reproducible, and that known correct boundary cases remain correct. This is not evidence of a live Reviewer finding them. For live evaluation copy the fixture (not golden cases) to a disposable harness, have parent provide an actual diff and independently run the test suite, then request review; compare against the golden cases and exact source. Record precision/recall, unsupported claims, evidence accuracy, baseline and scope, and tool traces. Re-review after corrections. No real credentials, systems or external targets.

Advanced-tier authority must be explicit in the original assignment or granted by the authorised upstream requester before invocation; immediate parenthood alone does not establish expenditure authority. Missing authority is a decision request, not a model-limited blocker.

## Optional shared host CBM

Inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md); publication and acceptance remain parent-controlled.

## v1.5.0 audit modes and coverage
Change audit examines full actual diff and affected callers, tests and config; security audit traces legitimate and denied paths, alternate guards and preconditions; architecture audit compares approved constraints/contracts against actual failure and data flows; best-practice audit distinguishes versioned binding requirements, advisory guidance and heuristics. Existing-system audit uses explicit corpus and controls. Record inspected/partial/unreviewed/blocked/not-applicable units with denominators, evidence and rationale; discovered is not inspected, nor control coverage. Fresh primary-source assessment before historical KB; disclose prior exposure. Findings retain stable ID, severity, confidence and blocking policy separately, conditions, consequence, counterevidence, minimal remediation constraints, affected interfaces and independent tests/re-review. Suspected material risk unresolved means incomplete; confirmed material defect plus gaps means changes-required. No universal absence claim. See the [v1.5.0 engineer and reviewer contract](specifications/tokenmiser-v1.5.0-engineer-reviewer-spec.md#7-reviewer-comprehensive-independent-risk-led-audit), section 7.
