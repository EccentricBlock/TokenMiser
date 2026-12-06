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
    P --> I[Investigator if needed]
    I --> P
    P -->|Approved high-risk escalation| A[Reviewer-Advanced]
    A --> P
    P --> X[Remediation or acceptance]
```

Install `--agents reviewer` (includes Investigator and Advanced). Request a fresh named Reviewer after implementation and testing, or for a scoped existing-system audit. Neither Reviewer can invoke a child agent. Parent supplies additional Investigator evidence in a bounded follow-up, not a blanket context dump. Graph-derived change impact never substitutes for verified baseline/diff. A clean scoped verdict is not release approval.

Reviewer (Sonnet 5.5 High) and Reviewer-Advanced (Opus 5.5 High) share one read-only contract. Both use native Read/Grep/Glob, optional LSP, host-available Codebase Memory queries and skills. Neither has Agent; additional Investigator work is requested through the parent. Neither receives Bash, Edit, Write, Skill, ToolSearch, persistent memory or a configured turn cap. The parent owns actual Git/test execution and acceptance. Repository scope and server/LSP behaviour are not isolated by prompt instructions; enforce hard boundaries separately and verify MCP/LSP behaviour. No permission changes are made by the installer.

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
### F1 — Tenant boundary not enforced (High, confirmed in source)
Requirement: R1; impact: cross-tenant quota changes under the fixture's input model.
Evidence E1: candidate/reservation.py:1-7

```python
def reserve(account, tenant, amount):
    if not isinstance(amount, int) or amount <= 0:
        return False
    account['available'] -= amount
    if amount > account['available'] + amount:
        return False
    return True
```

Preconditions: caller passes an account and a different tenant identifier.
Expected vs actual: reject without state change vs successful debit.
Counterevidence: no check in the reviewed function; upstream controls outside reviewed scope unknown.
Remediation: requester route to Engineer to restore approved tenant check; Diagnostics should verify allowed and denied requests and state effects.
````

See the synthetic `tests/fixtures/reviewer-demo` and golden `tests/reviewer-cases.json`. Offline tests establish that the baseline and defective candidate both pass the weak existing suite, that the planted behavioural defects are reproducible, and that known correct boundary cases remain correct. This is not evidence of a live Reviewer finding them. For live evaluation copy the fixture (not golden cases) to a disposable harness, have parent provide an actual diff and independently run the test suite, then request review; compare against the golden cases and exact source. Record precision/recall, unsupported claims, evidence accuracy, baseline and scope, and tool traces. Re-review after corrections. No real credentials, systems or external targets.

Advanced-tier authority must be explicit in the original assignment or granted by the authorised upstream requester before invocation; immediate parenthood alone does not establish expenditure authority. Missing authority is a decision request, not a model-limited blocker.

## Optional shared host CBM

Direct inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. Managed OKF operations are blocked; do not interpret offline schema or fixture success as publication or live model acceptance.
