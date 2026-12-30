# Reviewer-Advanced — Opus escalation

[Home](../README.md) · [Shared Reviewer methodology](reviewer.md) · [Codebase Memory MCP](codebase-memory-mcp.md)

Opus 5.6 High, bundled with `--agents reviewer`. Explicitly authorised high-risk or model-limited review only. Opus 5.6 is a Covered Model; confirm retention eligibility before approval ([prerequisites](operator-setup.md#model-and-claude-code-prerequisites)). Same native requests, MCP selection and direct native exclusions as Reviewer. Agent may request Investigator and Task-Clerk only; no Edit, Write, tests or recursive/indirect delegation. Engineer and Documentarian producers never commission it; they pass a Reviewer's escalation request to their requester. Inherited read-only shell and static analysis have the same authority as Reviewer. Native/parent fallback if denied or unavailable. Repository scope and MCP/LSP behaviour still need independent enforcement and verification.

```mermaid
flowchart TD
    P[Independent requester] -->|Original requirements, actual diff, prior findings| A[Reviewer-Advanced]
    A --> N[Read / Grep / Glob / LSP]
    A --> M[Codebase Memory MCP queries]
    N --> V[Independent high-risk assessment]
    M --> V
    V -->|Findings and additional evidence needs| P
    A --> I[Investigator if authorised]
    A -->|Task text retrieval| TC[Task-Clerk if installed]
    P -->|Fallback| I
    I --> P
    P --> X[Remediation, expert decision or scoped acceptance]
```

Use for custody, cryptography, financial invariants, complex concurrency or cross-system security; supply scope, baseline and verified test evidence, original approved security requirements, prior review/attempts and reason for escalation. Independently assess source, counterevidence and unreviewed scope; do not simply endorse earlier findings. Missing authority or evidence is not model-limited. Return changes-required/incomplete/satisfactory-for-scope with explicit blocking status, evidence and limitations. Parent owns risk acceptance and re-review after change. See [runtime acceptance](runtime-validation.md).

Advanced-tier authority must be explicit in the original assignment or granted by the authorised upstream requester before invocation; immediate parenthood alone does not establish expenditure authority. A Coordinator in the `tasks` group may commission this tier only under its brief's `ADVANCED TIERS` grant, and the producer of the candidate never may. Missing authority is a decision request, not a model-limited blocker.

## Optional shared host CBM

Inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md); publication and acceptance remain parent-controlled.
