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
    P -->|Fallback| I
    I --> R
    P -->|Approved high-risk escalation| A[Reviewer-Advanced]
    A --> I
    A --> P
    P --> X[Remediation or acceptance]
```

Install `--agents reviewer` (includes Investigator and Advanced). Request a fresh named Reviewer for independent read-only verification of implementations, claims, findings, original requirements, controls, architecture and test evidence, including after substantive changes and for existing-system audits. Do not substitute a generic agent. Executable verification belongs to Diagnostics; factual discovery belongs to Investigator. See [specialist routing](specialist-routing.md). Both Reviewer tiers may directly invoke only Investigator for bounded read-only discovery. If routing is denied, unavailable or its effects are unknown, use scoped reads or parent-mediated Investigator; no bypass. Graph-derived change impact never substitutes for verified baseline/diff. A clean scoped verdict is not release approval.

Reviewer (Sonnet 5.5 High) and Reviewer-Advanced (Opus 5.5 High) share one read-only contract. Both use native Read/Grep/Glob, optional LSP, host-available Codebase Memory queries and skills. Explicit mode: `dontAsk`, Read/Grep/Glob/LSP/Agent, exact configured MCP query tools, Skill and ToolSearch. Inherited: `default`, excludes Edit/Write/Bash/NotebookEdit. Neither has a configured turn cap or persistent memory. Only Investigator is authorised by instruction, not host-enforced target isolation. The parent owns actual Git/test execution and acceptance. Repository scope and server/LSP behaviour are not isolated by prompt instructions; enforce hard boundaries separately and verify MCP/LSP behaviour. No permission changes are made by the installer.

## Assignment and handback

The independent requester supplies original approved requirements and threat assumptions, scope, verified baseline and change inventory/diff (including staged, unstaged, untracked, deleted and renamed paths), relevant interfaces and LSP evidence, actual validation commands/results, and limitations. Use a fresh named reviewer rather than a fork or the implementing agent's continuation. A readable immutable snapshot or redacted diff artefact avoids dumping large diffs into the parent prompt; it must be within authorised scope. Reviewer cannot execute Git, so a parent must independently verify diff completeness and revision, and freeze relevant writes for the review. Reviewers inspect current files and supplied baseline evidence, not just worker summaries. For audit of an existing system, define the corpus rather than require a nonexistent diff.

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

Direct inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. This historical candidate had blocked managed operations; current experimental native-backed operation requires explicit registration, policy and per-snapshot validation. Existing historical gaps and live/empirical gates remain open; do not interpret offline fixture success as general publication authority or live acceptance.

## v1.5.0 audit modes and coverage
Change audit examines full actual diff and affected callers, tests and config; security audit traces legitimate and denied paths, alternate guards and preconditions; architecture audit compares approved constraints/contracts against actual failure and data flows; best-practice audit distinguishes versioned binding requirements, advisory guidance and heuristics. Existing-system audit uses explicit corpus and controls. Record inspected/partial/unreviewed/blocked/not-applicable units with denominators, evidence and rationale; discovered is not inspected, nor control coverage. Fresh primary-source assessment before historical KB; disclose prior exposure. Findings retain stable ID, severity, confidence and blocking policy separately, conditions, consequence, counterevidence, minimal remediation constraints, affected interfaces and independent tests/re-review. Suspected material risk unresolved means incomplete; confirmed material defect plus gaps means changes-required. No universal absence claim. See normative §7.
