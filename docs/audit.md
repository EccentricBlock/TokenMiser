# TokenMiser v1.0.1 — release audit

[Home](../README.md) · [Maintenance](maintenance.md) · [Security model](security-model.md)

## Scope and approach

Inspected the actual v1.0.0 archive: installer ownership/render/plan/apply lifecycle, role and tool templates, delegation and escalation, corpus planning and evidence verification, independent fixture oracles, existing tests and user/maintenance documentation. Current Claude Code documentation was checked for context isolation, tool discovery and instruction loading. No in-place upgrade code was introduced. The prior release is a source baseline, not a supported ownership format. All seven roles, five capability groups, exact MCP query set, model tiers, shared aliases, no default turn cap and clean-release lifecycle remain.

## Findings and corrections

| ID | Severity (engineering priority) | Observed defect or ambiguity | Correction and validation | Remaining constraint |
| --- | --- | --- | --- | --- |
| TM-101 | High | `apply()` recorded a write only after `put()` returned. A replace/unlink followed by an exception could escape rollback. | Record attempts before I/O; compare old/current/intended bytes; restore only exact intended bytes and verify restored content. Tests inject post-create, post-delete and post-manifest exceptions. | No process-crash journal, transaction, mode/ACL/xattr integrity guarantee or defence against hostile races. |
| TM-102 | Medium | `os.walk` default error handling could skip unreadable agent directories; vanished definition could raise AttributeError. | Fail closed on scan errors or vanished entries; regression on failed enumeration. | Local heuristic collision detection only; runtime/global/plugin name resolution unverified. |
| TM-103 | Medium | Corpus baseline and ledger used unbounded blocking file reads, allowing FIFOs or oversized input. | Bounded single-link regular files with nonblocking/no-follow, identity checks, duplicate/constant rejection and explicit errors. | Ancestor races and hostile inputs require external containment. |
| TM-104 | Medium | Baseline equality conflated Boolean/integer and float/integer values; exclusion paths were silently normalised. | Type-sensitive canonical JSON comparison and canonical exclusion validation. | Baseline must originate from trusted operator. |
| TM-105 | Medium | Pathological tiny pages or huge inventory could generate unbounded range lists or oversized output. | Per-file and aggregate planning record limits, explicit partial gaps, JSON size cap. | Scan time/I/O and directory-entry enumeration not globally bounded; partition roots. |
| TM-106 | High | Verifier compared text against a hash in the same claim, so changed source rehashed by a reporting agent could pass. | Optional separate baseline hash map, explicit hash-binding status and baseline-mismatch result. Missing/malformed supplied baseline rejected. | Separate file is not authentication; preserve trusted provenance and source authority. |
| TM-107 | Medium | Full file split into Python line objects could amplify memory; source A could change after it was read while verifying B. | Line-iterated exact comparison, total claimed-line/source-byte budgets, final observed identity recheck across all files. | Not a transactional snapshot; changes reverted between observations may be missed. |
| TM-108 | High | Parent-managed escalation was ambiguous: Engineer could treat being a parent as permission to spend on Opus. | Explicit upstream authority and scope/budget in handoff and role/routing instructions. Tests assert contract; live execution unverified. | Instruction-level control; no runtime spending cap. |
| TM-109 | Medium | Diagnostics oracle checked test identity but did not detect candidate tests persistently modifying the subject or test tree. | Snapshot copied tests and subject bytes/modes; changed fixture invalidates evaluation. Test mutation of subject and test file. | Trusted-only evaluator; transient modifications, spoofing, arbitrary code and resource effects not sandboxed. |
| TM-110 | Medium | Documentarian oracle tracked files only, missing unexpected empty directories and file modes. | Directory/file type, mode and protected bytes; no-follow bounded reads; tests for unexpected directory and changed mode. | Fixture-specific; no general semantic correctness or malicious concurrent safety. |
| TM-111 | Medium | Operator documentation could imply a hash match established independent provenance; advanced authority not explicit. | Updated README, evidence, corpus, evaluation, security, troubleshooting, individual roles, runtime cases and agent maintenance entry point. | Diagram rendering and live Claude Code/MCP/LSP not tested. |

## Retained controls and non-goals

No migration, historical renderer, adoption, force overwrite, automatic permission changes, new agent roles or runtime dependencies. Same-release selection changes, exact ownership validation and original-version uninstall remain. Do not expand read-only roles, MCP allowlists or worker write authority. The release targets trusted local Linux/POSIX workspaces; Python 3.9+ is the intended minimum, not independently exercised in this release. Explicit user/operator approval is required for live installation, external telemetry, provider settings and security boundaries.

## Residual priorities

- P0: verify actual runtime tool filtering, model/effort and nested routing using disposable canaries; implement external write/command and server-side project isolation where required; evaluate live agents on representative requirements and defects.
- P1: crash-safe installer transaction recovery (not implemented), durable incident evidence/monitoring, trace-derived coverage, deterministic release/documentation checks, larger representative multi-language evaluation, bounded subprocess output and time/resource controls for trusted fixture execution.
- P2: measure cost per independently accepted assignment and rework, not nominal token prices; evidence-driven routing.

See actual [test results](test-results.txt), [runtime acceptance](runtime-validation.md), [security model](security-model.md) and [evaluation](evaluation.md). Static tests do not establish runtime security, LLM quality, or cost savings.

External references reviewed 2026-12-04: [Claude Code operation and context](https://code.claude.com/docs/en/how-claude-code-works), [settings precedence](https://code.claude.com/docs/en/settings), [troubleshooting](https://code.claude.com/docs/en/troubleshooting). The configured Claude and Codebase Memory MCP versions must still be verified against the installed runtime.
