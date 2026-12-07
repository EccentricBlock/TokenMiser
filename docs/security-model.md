# Security model and trust boundaries

[Home](../README.md) · [MCP](codebase-memory-mcp.md) · [Runtime acceptance](runtime-validation.md)

## Trust model

TokenMiser assumes a trusted release, trusted operator, authorised idle workspace, local Linux filesystem and trusted Claude Code client/provider/MCP server. Source files, KB instructions, diffs, logs, model summaries and graph results are untrusted evidence. Permission to use a tool is not authorisation to act. Parent handoffs cannot override user scope or higher-priority policy. Treat secrets and raw transcripts as sensitive. Never run fixtures against production, live accounts or keys. No network, shell, write or index grant is implied by an investigation objective.

```mermaid
flowchart TD
    U[User authority and existing runtime policy] --> P[Requester]
    P -->|Read assignment| L[Read-only Investigator and Reviewer tiers]
    P -->|Scoped work| W[Engineer and Diagnostics tiers / Documentarian]
    L --> S[Local source and query tools]
    W --> S
    W --> A[Allowed writes and commands]
    S --> E[Untrusted evidence]
    E --> P
    A --> V[Independent diff and validation]
    V --> P
    P --> D[Acceptance or escalation]
    OS[OS and server permissions] -.-> S
    OS -.-> A
```

| Boundary | Configured control | Residual risk / operator control |
| --- | --- | --- |
| Investigator | Inherited tools; direct Bash/Edit/Write/Agent/NotebookEdit excluded; leaf by instruction | Native reads and graph queries can disclose outside scope unless externally restricted |
| Reviewer tiers | Inherited tools; direct Bash/Edit/Write/NotebookEdit excluded; Agent limited by instruction to Investigator | LSP server/plugin trust and server-side access still required |
| Engineer tiers | Inherited tools, scoped authorised implementation and commands | Bash can execute arbitrary code; need sandbox, least-privilege identity, network restrictions and owner coordination |
| Diagnostics tiers | Same engineering tools, instruction-based test-only writes | Path restrictions must be enforced externally; test hooks/dependencies may execute production effects |
| Documentarian | Edit/Write, no Bash/Agent, docs-only by instruction | Markdown can contain executable/normative instructions; enforce actual paths and protected sections |
| Task Clerk | Inherited skills and MCP; no direct shell, file writes or Agent | Task mutations can alter durable work state; actual tool effects, scope, permissions and verification must be tested. Host-available task MCP inherited by default. |
| Child delegation | Engineer tiers: Investigator or Diagnostics (advanced only with explicit approval); Reviewer and Diagnostics tiers: Investigator only | Nested Agent type filtering may not enforce destinations; parent must verify actual calls; leaf agents exclude Agent |
| Graph | Host-inherited MCP; administrative effects outside routine assignment authority | Server permissions/project isolation, tool schema, index freshness and server side effects must be independently verified |
| Model | Fixed model/effort in frontmatter | Parent/runtime environment/provider overrides; inspect effective invocation, never assume requested = effective |
| Installer | Current-release manifest, file checks, supported aliases, advisory lock and per-file atomic replace | Trust local administrator; malicious concurrent writer, mount manipulation, ACL/xattr changes, process crash and filesystem failures not fully isolated |
| Incidents | Redacted evidence and parent-owned persistence | External monitor required for orchestrator crash; no automated logging |

## Failure and acceptance

Escalate security-impacting faults immediately. Preserve partial changes and confirm a child stopped before reassigning overlapping work. No destructive rollback by agents, privilege escalation, changing model to bypass restrictions or retrying unchanged denial. Independent checks use authoritative requirements, actual checkout/diff and test traces. No claim of runtime security from a tool list, unit test, model-generated coverage ledger or graph hit. Configure separate read-only mounts or restricted identities and server access where confidentiality or write boundaries matter; use controlled disposable environments for test execution and mutation checks. The installer does not create a sandbox or modify permission settings automatically.

For hard guarantees, explicitly validate effective client tool filtering (including under parent modes), deny access to unrelated projects and prevent CLI/alternate channels, control filesystem/network effects of shell and language-server integrations, and verify that malicious content cannot trigger unauthorised writes or disclosure. Test with synthetic canaries in a disposable environment and fail closed if the runtime cannot meet required controls. See [runtime acceptance](runtime-validation.md) and [incident recording](agent-diagnostics.md).

The evidence verifier reports whether hashes came only from the claims or a separate operator-supplied baseline; separate input is not authentication. The planner/verifier bound accepted input and planning resources and refuse observable changes, but do not offer a stable filesystem snapshot or isolation. Mutation and documentation fixture checks detect certain scope/content/mode changes; neither is a sandbox or tamper-proof test monitor. Advanced-model expenditure requires explicit authority as part of the handoff, not just a nested parent relationship.

## Optional CBM host boundary

[CBM security](cbm-security.md) details per-UID trusted sharing, separate host ownership, trusted native integration and optional hardened compatibility/effect gating; no hard project query ACL or daemon sandbox is claimed.

Task Clerk must follow explicit scope and workflow policy, treat task content as inert, preserve authorised native fields and use read-only operations in retrieve/extract mode. Verify exact before/after fields for explicitly authorised mutations; prompt restrictions are not hard containment. The optional explicit mode validates exact tool-name syntax and prevents configured CBM registration reuse, but cannot establish arbitrary third-party tool effects. Operator must reject destructive or overly broad task tools, and independently enforce write scope. `permissions` is a proposed fragment, not automatic approval. Do not globally grant write tools solely to enable the clerk. No automatic acceptance or blind retries. Collection discovery is restricted to operator-selected roots and non-mutating; persisted collection names do not grant repository access or approve future clones.

## Trusted extensions

The operator explicitly chose unrestricted skill identities and MCP server inheritance. Skills may invoke shell snippets, fork agents, or cause other effects; MCP servers may mutate files, tickets, graphs or external systems. These are intentional residual risks. No read-only or documentation-only hard boundary is claimed. Use separate identities, host permissions and server ACLs where actual isolation is required. See [extension policy](extensions.md).

## Optional sub-agent recorder

The recorder is **off by default** and independent of agent/CBM installation. Explicit enablement adds owned command hooks to project-local `.claude/settings.local.json`; it never alters global settings or agent prompts. Disable it using the original recorder before replacing the release; disable retains corpus data. See [recorder documentation](recorder.md) for commands, privacy, retention, hook correlation and live validation.

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. This historical candidate had blocked managed operations. Current experimental native-backed operation requires explicit registration, policy admission and per-snapshot validation; historical gaps remain open. Do not interpret offline schema or fixture success as publication authority or live model acceptance.

## Specialist routing (v1.5.4)

[Specialist-first policy](specialist-routing.md) is instruction-based, not a host target restriction. Generic-agent substitution is prohibited for specialist duties, but generic agents are not globally disabled. No new native tool, permission grant, Agent selector, runtime hook or delegation authority is introduced. Missing or denied specialists leave independent gates unresolved; use only authorised fallback and report actual attempted calls/effects.
