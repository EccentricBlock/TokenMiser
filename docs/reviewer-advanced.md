# Reviewer-Advanced — Opus escalation

[Home](../README.md) · [Shared Reviewer methodology](reviewer.md) · [Codebase Memory MCP](codebase-memory-mcp.md)

Opus 5.5 High, bundled with `--agents reviewer`. Parent-authorised high-risk or model-limited review only. Same inherited tools and direct native exclusions as Reviewer. Agent may request Investigator only; no Bash, Edit, Write, tests or recursive/indirect delegation. Native/parent fallback if denied or unavailable. Repository scope and MCP/LSP behaviour still need independent enforcement and verification.

```mermaid
flowchart TD
    P[Independent requester] -->|Original requirements, actual diff, prior findings| A[Reviewer-Advanced]
    A --> N[Read / Grep / Glob / LSP]
    A --> M[Codebase Memory MCP queries]
    N --> V[Independent high-risk assessment]
    M --> V
    V -->|Findings and additional evidence needs| P
    A --> I[Investigator if authorised]
    P -->|Fallback| I
    I --> P
    P --> X[Remediation, expert decision or scoped acceptance]
```

Use for custody, cryptography, financial invariants, complex concurrency or cross-system security; supply scope, baseline and verified test evidence, original approved security requirements, prior review/attempts and reason for escalation. Independently assess source, counterevidence and unreviewed scope; do not simply endorse earlier findings. Missing authority or evidence is not model-limited. Return changes-required/incomplete/satisfactory-for-scope with explicit blocking status, evidence and limitations. Parent owns risk acceptance and re-review after change. See [runtime acceptance](runtime-validation.md).

Advanced-tier authority must be explicit in the original assignment or granted by the authorised upstream requester before invocation; immediate parenthood alone does not establish expenditure authority. Missing authority is a decision request, not a model-limited blocker.

## Optional shared host CBM

Direct inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. This historical candidate had blocked managed operations; current experimental native-backed operation requires explicit registration, policy and per-snapshot validation. Existing historical gaps and live/empirical gates remain open; do not interpret offline fixture success as general publication authority or live acceptance.
