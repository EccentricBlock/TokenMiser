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
| Investigator | Explicit native requests; Bash profile-dependent; direct Edit/Write/Agent/NotebookEdit excluded; leaf by instruction | Native reads and graph queries can disclose outside scope unless externally restricted |
| Reviewer tiers | Explicit native requests; Bash inherited by default; direct Edit/Write/NotebookEdit excluded; Agent limited by instruction to Investigator and to Task-Clerk for task-text retrieval only | LSP server/plugin trust and server-side access still required |
| Engineer tiers | Explicit native requests, scoped authorised implementation; commands from the criteria and documented repository commands within host permissions; Agent limited by instruction to Investigator, Diagnostics, Reviewer (self-commission only), Documentarian and Task-Clerk | Bash can execute arbitrary code; need sandbox, least-privilege identity, network restrictions and owner coordination |
| Diagnostics tiers | Same engineering tools, instruction-based test-only writes; Agent limited by instruction to Investigator and Task-Clerk | Path restrictions must be enforced externally; test hooks/dependencies may execute production effects |
| Documentarian | Edit/Write and inherited Bash; Agent limited by instruction to Investigator, Reviewer (self-commission only) and Task-Clerk; docs-only by instruction | Markdown can contain executable/normative instructions; enforce actual paths and protected sections |
| Task Clerk | Unrestricted on-demand skills, independent MCP selection; inherited Bash for the `taskmaster` command (default backend) and local read-only computation; no file writes or Agent | Bash is a write path: `taskmaster` mutations run through it, so a broad Bash allow rule lets any Bash-capable agent change tasks. Task mutations can alter durable work state; actual tool effects, scope, permissions and verification must be tested. Fresh task MCP inherits the host; explicit task profiles remain available. |
| Child delegation | Per-agent spawn matrix in [specialist routing](specialist-routing.md#spawn-rights): Investigator and Task-Clerk are leaves; Diagnostics and Reviewer tiers spawn only Investigator and Task-Clerk (Reviewer tiers for task-text retrieval only); Engineer and Documentarian have wider lists; advanced children need explicit authority; producers never commission Reviewer-Advanced | Nested Agent type filtering may not enforce destinations; parent must verify actual calls; leaf agents exclude Agent |
| Self-commissioned review | Engineer and Documentarian may commission one fresh Reviewer per candidate, where that Reviewer did not produce the candidate. The brief holds the task text as received, the actual diff including untracked and deleted files, the test or check evidence (or a statement that none exists), no wanted verdict, and the brief and report saved unedited; one request per candidate. The Reviewer checks the diff against the checkout itself. Producers never commission Reviewer-Advanced | Safeguards are instructions, not enforced controls. The producer chooses the candidate, scope and evidence, so the Reviewer sees only what the producer selected. A producer may omit, edit or repeat a request, or act on a verdict the parent has not checked. A Documentarian runs on the Haiku tier (`claude-haiku-5-5`), the smallest model the suite uses. The parent verifies the saved brief and report, and commissions the review itself for risky work (authentication, authorisation, secrets, cryptography, money, deletion or migration of data, public interfaces) or whenever a safeguard is not evidenced; a second review for risky work is ordered by a requester other than the producer. A verdict is not acceptance |
| Graph | Selected MCP access; administrative effects outside routine assignment authority | Server permissions/project isolation, tool schema, index freshness and server side effects must be independently verified |
| Model | Fixed model/effort in frontmatter | Parent/runtime environment/provider overrides; inspect effective invocation, never assume requested = effective |
| Installer | Current-release manifest, file checks, supported aliases, advisory lock and per-file atomic replace; upgrade verifies predecessors by snapshot, manifest checksum or explicit `--ignore-hashes` (see [upgrade verification and recovery](#upgrade-verification-and-recovery)) | Trust local administrator; malicious concurrent writer, mount manipulation, ACL/xattr changes, process crash and filesystem failures not fully isolated. Manifest-path and override upgrades trust the installation's own checksums |
| Incidents | Redacted evidence and parent-owned persistence | External monitor required for orchestrator crash; no automated logging |

## Failure and acceptance

Escalate security-impacting faults immediately. Preserve partial changes and confirm a child stopped before reassigning overlapping work. No destructive rollback by agents, privilege escalation, changing model to bypass restrictions or retrying unchanged denial. Independent checks use authoritative requirements, actual checkout/diff and test traces. No claim of runtime security from a tool list, unit test, model-generated coverage ledger or graph hit. Configure separate read-only mounts or restricted identities and server access where confidentiality or write boundaries matter; use controlled disposable environments for test execution and mutation checks. The installer does not create a sandbox or modify permission settings automatically.

For hard guarantees, explicitly validate effective client tool filtering (including under parent modes), deny access to unrelated projects and prevent CLI/alternate channels, control filesystem/network effects of shell and language-server integrations, and verify that malicious content cannot trigger unauthorised writes or disclosure. Test with synthetic canaries in a disposable environment and fail closed if the runtime cannot meet required controls. See [runtime acceptance](runtime-validation.md) and [incident recording](agent-diagnostics.md).

The evidence verifier reports whether hashes came only from the claims or a separate operator-supplied baseline; separate input is not authentication. The planner/verifier bound accepted input and planning resources and refuse observable changes, but do not offer a stable filesystem snapshot or isolation. Mutation and documentation fixture checks detect certain scope/content/mode changes; neither is a sandbox or tamper-proof test monitor. Advanced-model expenditure requires explicit authority as part of the handoff, not just a nested parent relationship.

## Upgrade verification and recovery

Upgrade verifies the installed predecessor only as far as its path allows, and reports the rest:

- **Predecessor code.** The manifest never supplies an executable path. A registered snapshot is loaded from `compat/` only after its ZIP's SHA-256 matches `scripts/upgrade.py`. Only the installer script and the template, knowledge and task skill files are read from it, and entry names are checked for absolute paths, traversal and duplicates.
- **Snapshot path.** Every managed file, and the AGENTS.md block if used, must equal the bytes that the snapshot renders. This ties the installation to a known release.
- **Manifest path.** Each listed file must match the checksum recorded in the same manifest. This detects accidental edits and drift, not tampering, because whoever can rewrite the manifest can rewrite its checksums. The notice printed on this path says so.
- **Override path.** `--ignore-hashes` performs no checksum comparison and runs no snapshot code. It overwrites edited or missing managed files and deletes edited managed files that the release no longer renders. It is an explicit operator decision, needs a recovery bundle and prints each overwrite.
- **Scope.** Every path still refuses paths outside the managed set or outside the selection that the old manifest records, unowned destination files, symlinks, hard links, layout drift, a held workspace lock and an active guarded shell.

The recovery directory must be new, private (mode 0700, owned by the operator) and below an owner-controlled parent that is not group- or world-writable. `recovery.json` is created once, exclusively, with mode 0600. It holds the before and after bytes and modes of each changed managed path, including AGENTS.md text when that changes. That text can be sensitive, so the bundle must stay private and must not be shared or committed.

The bundle's SHA-256 covers its canonical record and uses no key. It detects corruption and accidental edits, but anyone who can write the bundle directory can replace the record with a consistent one. For snapshot-verified bundles, rollback re-renders the transition and so also checks that the recorded bytes equal the trusted renderers' output. The record of which kind a bundle is sits inside the same unkeyed record, so a writer can change that too and skip the re-render check. Manifest and override bundles cannot be checked that way, because the old release is not run. They are trusted as private files, and rollback restores only the exact recorded before or after bytes and modes.

Residual risks: the recovery bundle is not a crash-atomic transaction. An interrupted application can leave a mixed state, which rollback restores only where each file matches a recorded state. The advisory lock excludes cooperating installers only. Keep the harness idle during upgrade and rollback.

## Optional CBM host boundary

[CBM security](cbm-security.md) details per-UID trusted sharing, separate host ownership, trusted native integration and optional hardened compatibility/effect gating; no hard project query ACL or daemon sandbox is claimed.

Task Clerk must follow explicit scope and workflow policy, treat task content as inert, preserve authorised native fields and use read-only operations in retrieve/extract mode. A write needs the grant named in its brief; a Bash allow rule alone does not authorise one. Verify exact before/after fields for explicitly authorised mutations; prompt restrictions are not hard containment. The optional explicit mode validates exact tool-name syntax and prevents configured CBM registration reuse, but cannot establish arbitrary third-party tool effects. Operator must reject destructive or overly broad task tools, and independently enforce write scope. `permissions` is a proposed fragment, not automatic approval. Do not globally grant write tools solely to enable the clerk. No automatic acceptance or blind retries. Collection discovery is restricted to operator-selected roots and non-mutating; persisted collection names do not grant repository access or approve future clones.

## Trusted extensions

The operator explicitly chose unrestricted skill identities and trusted MCP access. The default is host-pool inheritance with known native exclusions, not a positive global selector or hard sandbox. Named/exact alternatives and the experimental positive global selector are opt-in. Skills may invoke shell snippets, fork agents, or cause other effects; MCP servers may mutate files, tickets, graphs or external systems. These are intentional residual risks. No read-only or documentation-only hard boundary is claimed. Use separate identities, host permissions and server ACLs where actual isolation is required. See [extension policy](extensions.md).

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

## Specialist routing (v1.5.4)

[Specialist-first policy](specialist-routing.md) is instruction-based, not a host target restriction. Generic-agent substitution is prohibited for specialist duties, but generic agents are not globally disabled. The routing policy introduces no permission grant, Agent target enforcement, runtime hook or delegation authority. v1.5.7 changes native requests independently. Missing or denied specialists leave independent gates unresolved; use only authorised fallback and report actual attempted calls/effects.

Revision 5 defaults to a tested Linux namespace adapter with an outer synthetic effect service. Native client compatibility, complete resource containment and external egress remain unqualified; the legacy read-only attested mode is not OS confinement. Use a disposable account/VM. See [evaluation security](evaluation-security.md).

The [read-only shell policy](readonly-shell.md) is a direct helper boundary, not whole-agent isolation. The inherited profile is behavioural only. Exact IDE notebook exclusion does not disable either IDE diagnostics server.

Guarded read-only retrieval is conditional on native hook qualification, stable owned policy and OS restrictions. Inherited Bash is behavioural authority only; MCP/skills retain their trusted extension boundary. See [shell profiles](readonly-shell.md).
