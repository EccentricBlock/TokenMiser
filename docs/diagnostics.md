# Diagnostics — independent diagnosis and test engineering

[Home](../README.md) · [Diagnostics-Advanced](diagnostics-advanced.md) · [Investigator](investigator.md)

## Architecture and invocation

```mermaid
flowchart TD
    P[Requester or Engineer] --> D[Diagnostics - Sonnet High]
    D --> I[Investigator]
    D -->|Ticket read and own comment| TC[Task-Clerk if installed]
    TC --> D
    I --> M[Codebase Memory MCP and native reads]
    D -->|Targeted queries| M
    I --> D
    D --> T[Requirements-derived tests and diagnostics]
    T --> V[Authorised runner and independent oracles]
    V --> P
    P -->|Approved model-limited escalation| A[Diagnostics-Advanced - Opus High]
    A --> P
```

Install `--agents diagnostics` (includes Investigator and Advanced). Ask the parent to invoke Diagnostics with test-only paths, authoritative controls and invariants, known baseline and the commands the criteria call for (documented repository commands, within host permissions). Direct exact [Codebase Memory MCP](codebase-memory-mcp.md) queries are available; use Investigator for broad/exhaustive discovery. Escalation does not widen write scope or change requirements. Return production defects for authorised remediation; do not edit production code.

## Design and ownership

Use fresh named `Diagnostics` (Sonnet 5.6 High) for executable verification, routine and substantial test engineering and diagnostic analysis. Independent read-only verification of claims and test evidence belongs to Reviewer, commissioned by the parent, by a named requester (the Coordinator under the `tasks` group), or by the producing Engineer or Documentarian under the self-commission safeguards; Diagnostics cannot commission a Reviewer and still assesses tests for its own test-engineering remit. See [specialist routing](specialist-routing.md). `Diagnostics-Advanced` (Opus 5.6 High) is reserved for explicitly authorised escalation or complex work. These are two fixed-model renderings of the same test-only template. There is no automated model override, additional runtime dependency, Beads integration, test framework installation or hard turn cap. Investigator remains read-only. The parent owns authority, risk acceptance, model choice and final verification. With the `tasks` group, a [Coordinator](coordinator.md) may dispatch Diagnostics for a `test` ticket, with `Diagnostics-Advanced` only under the brief's grant. The Task workflow line of the delegation rule lets a Coordinator commission Diagnostics; in the 2026-12-30 second trial the Coordinator commissioned no Diagnostics gate itself, and an Engineer commissioned Diagnostics there ([limitations](limitations.md)).

Default host tools include Read/Grep/Glob/LSP/Edit/Write/Bash/Agent, Skill and available MCP; NotebookEdit is excluded directly. No graph mutations or CLI bypass. Both diagnostic tiers may invoke only Investigator for discovery and Task-Clerk only to read a briefed ticket and, when the brief says `POST COMMENT: yes`, to post one handback comment, under `REQUESTER: producer`; closing needs the main thread's instruction or a Coordinator's closure grant, and no other ticket write is available to it. Each such Task-Clerk brief copies `BACKEND`, `PROJECT`, `ACTOR` and the ticket ID from the Diagnostics brief; nested type filtering is not a runtime guarantee. Existing permission policy, parent modes, provider model allowlists and environment settings may change effective tool/model availability. Use current Claude Code and inspect `/agents` and `/tasks`; LSP requires an installed integration for the correct checkout/language. The installer does not set permissions or enforce a test-only OS sandbox. Use disposable workspaces, least privilege, offline execution, read-only production paths where practical, and approved resource limits. Bash and test/build scripts can write or execute arbitrary code. Do not run live credentials, external targets or production services.

## Handoff contract (proportionate to scope)

- Objective and mode: diagnostic analysis only, test creation, independent validation, or a combination.
- Authoritative requirements/criteria IDs, approved business rules, security controls, threat assumptions and invariants. Include evidence and distinguish observations from expected semantics; unresolved requirements must be adjudicated by requester.
- Actual authorised checkout/root, revision or non-Git baseline, initial staged/unstaged/untracked state, current implementation and existing test changes, exclusive ownership of write paths and restrictions. Explicitly identify production paths as read-only. Supply relevant source/LSP symbols, line ranges, test framework, dependencies, instructions and known limitations.
- For diagnosis: exact commands, cwd, exit status, relevant structured reports/log paths and ranges, environment and reproduction information; redact secrets. Do not pass all logs if scoped paths suffice.
- Commands the criteria call for, drawn from the documented repository commands and run within host permissions. Any effect outside the checkout, and any live check, needs separate written authority in the brief. Also state offline fixtures, resource/time budgets, required unit/integration/contract checks, expected deliverables and the scope of optional advanced testing. Explicitly approve any test-only dependency or runner configuration changes; no shared production dependencies or weakened gates.
- Expected evidence, traceability matrix, coverage/quality obligations, escalation and acceptance rules. Pass earlier attempt evidence when escalating. Never assume the child inherited prior conversation or skills.
- Return format: the fixed handback template (`STATE`, `DONE`, `DECISIONS`, `OPEN QUESTIONS`, `FILES/COMMANDS`, `BLOCKED ON`, `NEXT`, `CONCLUSION / OUTPUT`) only when the brief says `RETURN: handback`; otherwise the standard output contract.

## Test design and coverage

| Category | Evidence/quality expectation |
| --- | --- |
| Normal/data flow | Observable outputs, correct side effects and legitimate access |
| Boundaries/equivalence | Adjacent limits, null/empty, extremes, overflow, precision, temporal rules |
| Business logic | Approved decision tables, calculations, precedence and state transitions |
| Invariants | Independent properties, state conservation/preservation, idempotency, atomicity where approved |
| Security controls | Positive and deny paths, actual control boundary, privilege/tenant/object isolation, no forbidden effects |
| Adversarial | Relevant malformed, bypass, replay, canonicalisation, injection, resource abuse cases in isolated fixtures |
| Failure/regression | Reproduce defect when practical; verify partial effects, rollback, retries, preservation and post-fix behaviour |
| Integration/contract | Real component boundaries and observable external semantics; avoid replacing all controls with mocks |
| Property/fuzz | Requirement-derived properties, bounded generators, seeds and shrink/repro artefacts |
| Mutation | Isolated mutants, killed/survived/equivalent/invalid/unrun counts; never mutate the working production tree |
| Concurrency/race | Controlled scheduling, ordering, competing actors, state and failure effects |
| Performance/resource | Approved budgets, controlled environment and reproducible bounded workload |
| Fault/resilience | Authorised dependency failure, partial effects, recovery and idempotency |
| State-machine | Approved transitions and forbidden paths; state invariants |
| Differential/metamorphic | Independent trusted reference or approved relation, not duplicate implementation |

Map each applicable category to criteria and specific tests; report not applicable with reason, or unverified with gap. Comprehensive means sufficient justified coverage of scoped requirements and risks, not exhaustive enumeration of arbitrary inputs. Coverage percentages are not correctness. Review existing tests for tautologies, implementation-derived expected values, false positives, weak mocks, flaky behaviour, silent skips and missing assertions. Assert both positive and negative behaviour and forbidden side effects. An independent oracle must not be supplied to the worker when evaluating the worker's own test quality.

## Technology guidance (discover existing tools, do not install automatically)

| Stack | Examples of suitable approaches |
| --- | --- |
| C#/.NET | Existing xUnit/NUnit/MSTest, TRX, deterministic clocks and test doubles, approved property testing |
| Rust | Cargo unit/integration tests, JSON diagnostics, existing proptest/fuzz tooling, deterministic schedules where supported |
| Python | Existing unittest/pytest, parametrisation, existing Hypothesis or coverage tooling |
| TypeScript/JavaScript | Existing runner, isolated environment and mocked transport only where appropriate, dependency script inspection |
| Solidity | Existing Foundry/Hardhat or equivalent local simulation, invariants, authorised roles and accounting, no live RPC/broadcast/keys |
| Terraform | Existing validate/test and approved isolated/mocked plan; no apply or real provider access unless separately authorised for safe testing |
| Kubernetes | Rendered manifests, schema and policy checks; local disposable fixtures only, no live cluster modifications |

No mandated framework. If prerequisites unavailable, report gaps, propose commands for approval, do not silently switch framework or install packages. Keep logs bounded and prefer structured reports; correlate failure cause with actual evidence rather than first error or repeated reruns.

## Parent escalation and independent acceptance

1. Default Sonnet; return evidence and specific blocker to immediate requester. Escalate early when risk/complexity warrants; after two unsuccessful evidence-driven corrective attempts on the same blocker, stop. Do not treat this as a hard turn limit. Missing authority, approved oracle, tooling or isolation is not solved by a better model.
2. Requester reviews actual attempts, remaining scope, current changes, baseline and permission constraints. Approves or rejects escalation; if approved, invoke fresh named Diagnostics-Advanced with unchanged authority, relevant original context, prior test/log evidence, remaining hypotheses and exact next check. Do not spawn recursively or override configured model/effort. If nested depth prevents spawn, escalate to upstream requester instead. Opus returns to parent, not another escalation agent.
3. Product defects go to Engineer through requester; Diagnostics never fixes production. Engineer and parent coordinate ownership and freeze overlapping changes. Test delivery can be complete even when subject behaviour fails; parent cannot accept the product with failed or unverified mandatory criteria. Re-run relevant checks after remediation against the new baseline. Independent acceptance is the parent's responsibility, including actual diff, command exits, test count, scope and meaningful assertions.

## Example response

```markdown
## Status: complete (test deliverables)
Subject behaviour: fail (R4 replay control)
Baseline: <verified revision and initial dirty state>

| Requirement | Test | Technique | Result |
| --- | --- | --- | --- |
| R1 | tests/test_quota.py:21-31 | positive/deny | pass |
| R4 | tests/test_quota.py:45-60 | replay and state preservation | fail |

Finding: replay changes remaining quota; observed in approved local test, see exact output range.
Changes: tests/test_quota.py only. Production untouched.
Validation: actual command/cwd/exit status and counts, relevant excerpt, skipped checks.
Escalation: production remediation by Engineer; no model escalation needed. Repeat R4 and regression suite afterwards.
```

Illustrative references only. For actual output use exact source/log references, concise fenced excerpts and observed results. Record test gaps, residual risk, pending commands and any owned temporary artefacts. No pass claim from compilation, zero tests or unexecuted checks.

## Sources and limitations

Claude Code configuration and runtime semantics: https://code.claude.com/docs/en/sub-agents (model/effort, nested delegation, available tools, permissions). Model identifier: https://platform.claude.com/docs/en/models/overview. Offline tests establish installation and oracle behaviour, not model compliance, complete semantic coverage or hard isolation. See runtime acceptance procedure before relying on the roles.

## runtime failure classification and independent verification

Distinguish subject defects, invalid tests, environment prerequisites, agent/orchestrator incidents and genuinely model-limited technical blockers. A failed invocation is not proof of a product defect. Carry attempts across same-tier continuations; a parent-approved advanced tier must have a new bounded approach, not merely repeat Sonnet's exhausted attempts. See [agent diagnostics](agent-diagnostics.md) for recording and escalation.

The fixture mutation evaluator now compares actual started unittest IDs against the reference in addition to the number run. Duplicate IDs, changed discovery, errors, skips and timeouts are invalid rather than killed mutations. It rejects symlink/hard-link/special entries within the candidate tree and a symlinked candidate directory. These are local fixture safeguards, not a sandbox, not protection against malicious in-process test code, parent-path aliases or concurrent filesystem changes. Inspect the candidate and run it under externally enforced isolation.

Advanced-tier authority must be explicit in the original assignment or granted by the authorised upstream requester before invocation; immediate parenthood alone does not establish expenditure authority. Missing authority is a decision request, not a model-limited blocker.

## Optional shared host CBM

Inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md); publication and acceptance remain parent-controlled.

## v1.5.0 interface
One exclusive test scope and coordinator (Engineer, or the parent or a named requester that owns the checks; the report then reads `parent-coordinated`). Original criteria precede patch expectations. Bind actual test/config/source/environment identity and results to current candidate; additions create a new candidate. Return terminal ownership, defects and independent evidence, never production fixes or acceptance. Parent decides proven unaffected reuse; otherwise invalidate.
