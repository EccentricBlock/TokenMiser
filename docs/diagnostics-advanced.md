# Diagnostics-Advanced — Opus escalation

[Home](../README.md) · [Shared Diagnostics methodology](diagnostics.md)

Opus 5.6 High, bundled by `--agents diagnostics` or `engineer`. Explicitly authorised advanced diagnosis/test engineering, not an independently selected default. Opus 5.6 is a Covered Model; confirm retention eligibility before approval ([prerequisites](operator-setup.md#model-and-claude-code-prerequisites)). Same native requests, MCP selection and test-only instruction boundary as Sonnet; direct [Codebase Memory MCP](codebase-memory-mcp.md) queries; no graph mutation or CLI bypass. May delegate scoped discovery to Investigator and task operations to Task-Clerk, by instruction; it cannot spawn Engineer, Diagnostics or Reviewer. No production edits or further escalation; shell/test execution is not a sandbox.

```mermaid
flowchart TD
    P[Requester] -->|Approved bounded escalation and attempt history| A[Diagnostics-Advanced]
    A --> I[Investigator if additional discovery needed]
    A -->|Ticket read and own comment| TC[Task-Clerk if installed]
    I --> M[Codebase Memory MCP / native retrieval]
    A -->|Targeted queries| M
    I --> A
    A --> T[Complex diagnosis and independent tests]
    T --> V[Authorised verification]
    V --> P
    P -->|Unresolved| X[Expert or requirement owner]
```

Use for complex or model-limited test work, with original requirements, verified baseline, existing tests, exact errors, hypotheses, attempt count and next discriminating check. Missing authority, dependencies or undefined invariants require owner action rather than model escalation. Parent verifies actual tests, mutation evidence and diff. Return complete/partial/blocked, subject behaviour, evidence, remaining gaps and incidents; a valid test discovering a defect does not imply product acceptance. See [runtime validation](runtime-validation.md).

Advanced-tier authority must be explicit in the original assignment or granted by the authorised upstream requester before invocation; immediate parenthood alone does not establish expenditure authority. A Coordinator in the `tasks` group may commission this tier only under its brief's `ADVANCED TIERS` grant. Missing authority is a decision request, not a model-limited blocker.

## Optional shared host CBM

Inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).
