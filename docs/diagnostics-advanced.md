# Diagnostics-Advanced — Opus escalation

[Home](../README.md) · [Shared Diagnostics methodology](diagnostics.md)

Opus 5.5 High, bundled by `--agents diagnostics` or `engineer`. Parent-authorised advanced diagnosis/test engineering, not an independently selected default. Same Read/Grep/Glob/LSP/Edit/Write/Bash/Agent allowlist and test-only instruction boundary as Sonnet; direct exact [Codebase Memory MCP](codebase-memory-mcp.md) queries; no graph mutation or CLI bypass. May delegate scoped discovery only to Investigator by instruction. No production edits or further escalation; shell/test execution is not a sandbox.

```mermaid
flowchart TD
    P[Requester] -->|Approved bounded escalation and attempt history| A[Diagnostics-Advanced]
    A --> I[Investigator if additional discovery needed]
    I --> M[Codebase Memory MCP / native retrieval]
    A -->|Targeted queries| M
    I --> A
    A --> T[Complex diagnosis and independent tests]
    T --> V[Authorised verification]
    V --> P
    P -->|Unresolved| X[Expert or requirement owner]
```

Use for complex or model-limited test work, with original requirements, verified baseline, existing tests, exact errors, hypotheses, attempt count and next discriminating check. Missing authority, dependencies or undefined invariants require owner action rather than model escalation. Parent verifies actual tests, mutation evidence and diff. Return complete/partial/blocked, subject behaviour, evidence, remaining gaps and incidents; a valid test discovering a defect does not imply product acceptance. See [runtime validation](runtime-validation.md).

Advanced-tier authority must be explicit in the original assignment or granted by the authorised upstream requester before invocation; immediate parenthood alone does not establish expenditure authority. Missing authority is a decision request, not a model-limited blocker.

## Optional shared host CBM

Direct exact configured queries remain available only where actual client permissions are verified. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).
