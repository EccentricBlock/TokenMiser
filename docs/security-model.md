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
| Task Clerk | Unrestricted on-demand skills, independent MCP selection; inherited Bash for the `taskmaster` command (default backend) and local read-only computation; no file writes or Agent; writes are batch documents or one ticket or one edge, each only as its brief names and grants, and a single `ticket create` has no dry run | Bash is a write path: `taskmaster` mutations run through it, so a broad Bash allow rule lets any Bash-capable agent change tasks. Task mutations can alter durable work state; actual tool effects, scope, permissions and verification must be tested. Fresh task MCP inherits the host; explicit task profiles remain available. |
| Child delegation | Per-agent spawn matrix in [specialist routing](specialist-routing.md#spawn-rights): Investigator and Task-Clerk are leaves; Diagnostics and Reviewer tiers spawn only Investigator and Task-Clerk (Reviewer tiers for task-text retrieval only); Engineer and Documentarian have wider lists; Create-Plan and Build-Plan spawn only Investigator and Task-Clerk; Coordinator spawns the workers; advanced children need explicit authority (for a Coordinator, its brief's grant); producers never commission Reviewer-Advanced | Nested Agent type filtering may not enforce destinations; parent must verify actual calls; leaf agents exclude Agent; the planning agents' limits are instructions only |
| Self-commissioned review | Engineer and Documentarian may commission one fresh Reviewer per candidate, where that Reviewer did not produce the candidate. The brief holds the task text as received, the actual diff including untracked and deleted files, the test or check evidence (or a statement that none exists), no wanted verdict, and the brief and report saved unedited; one request per candidate. The Reviewer checks the diff against the checkout itself. Producers never commission Reviewer-Advanced | Safeguards are instructions, not enforced controls. The producer chooses the candidate, scope and evidence, so the Reviewer sees only what the producer selected. A producer may omit, edit or repeat a request, or act on a verdict the parent has not checked. A Documentarian runs on the Haiku tier (`claude-haiku-5-5`), the smallest model the suite uses. The parent verifies the saved brief and report, and commissions the review itself for risky work (authentication, authorisation, secrets, cryptography, money, deletion or migration of data, public interfaces) or whenever a safeguard is not evidenced; a second review for risky work is ordered by a requester other than the producer. A verdict is not acceptance |
| Coordinator (`tasks` group, Opus 5.6 Medium) | Inherits Edit, Write, Bash and Agent (no shell-profile option); MCP and skills inherited; writes only handoff files in its brief's handoff directory, by instruction; spawns workers only, with the advanced tiers only under the brief's grant; never calls a task system itself; closes a ticket only with the closure grant and passed gates | Edit and Bash are not confined: write limits and gates are instructions, and host permissions decide what is possible. Its gate verdicts rest on the producer's brief and the main thread's check of the evidence. Its Diagnostics and Reviewer commissions follow the Task workflow line of the delegation rule; no live run has exercised them (see [limitations](limitations.md)) |
| Create-Plan (`tasks` group, Opus 5.6 High) | Inherits Edit, Write, Bash and Agent; one intended write, the plan file under `.tokenmiser/plans/`; spawns Investigator and Task-Clerk (retrieval only); cannot ask the owner | Plan text can hold sensitive material and the helper does not scan it for secrets. The single-file limit is an instruction, not a filesystem control |
| Build-Plan (`tasks` group, Opus 5.6 High) | Inherits Edit, Write, Bash and Agent; intended writes are a normalised plan under `.tokenmiser/plans/` and files under `.tokenmiser/import/<slug>/`; spawns Investigator and Task-Clerk; creates projects and tickets only through Task-Clerk, after the owner approves a preview that lists them | A Bash allow rule for the `taskmaster` command would let Build-Plan write tickets without a prompt, so keep write rules unallowed (see [operator setup](operator-setup.md#planning-and-task-workflow-tasks-group)). The preview-before-create order is an instruction |
| Graph | Selected MCP access; administrative effects outside routine assignment authority | Server permissions/project isolation, tool schema, index freshness and server side effects must be independently verified |
| Model | Fixed model/effort in frontmatter | Parent/runtime environment/provider overrides; inspect effective invocation, never assume requested = effective |
| Installer | Current-release manifest, file checks, supported aliases, advisory lock and per-file atomic replace; upgrade verifies predecessors by snapshot, manifest checksum or explicit `--ignore-hashes` (see [upgrade verification and recovery](#upgrade-verification-and-recovery)); an upgrade adds the `tasks` group only when `--agents` names it or `all` | Trust local administrator; malicious concurrent writer, mount manipulation, ACL/xattr changes, process crash and filesystem failures not fully isolated. Manifest-path and override upgrades trust the installation's own checksums |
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

## Planning and task agents

The `tasks` group adds three writing agents and one helper script. These statements describe what the code and templates do. None of them has been exercised in a live run.

**The plan helper (`plan_tool.py`).** It uses the standard library only. It runs no other program, opens no network connection and never evaluates plan text. It reads one plan of at most 4 MiB and one optional map of at most 1 MiB, and each may hold at most 100,000 lines. Each must be a regular file with a single link, not a symbolic link, and the read fails if the file changes while it is read. `check` reports structure, keys, stages and dependencies. `digest` is a SHA-256 over the plan body and every front-matter field except `status`, so changing the backend or project after approval changes the digest. `emit --digest HEX` recomputes that digest from the plan it has read and refuses, writing nothing and exiting 2, unless the two are equal; a malformed `HEX` is refused in the same way. If the front matter does not parse, `emit` reports its findings and exits 1 before any comparison, and still writes nothing. `emit` writes only below its `--out` directory. It creates that directory with mode `0700` if it is missing, and requires the directory and its `tickets/` subdirectory to be owned by the operator and not writable by group or others. It writes each file through a temporary file at mode `0600`, then renames it into place. The temporary name combines the process ID, a counter and eight random bytes; it is created exclusively and does not follow links, and if a name is taken another is tried, up to eight times. It keeps `emit-index.txt`, which records the SHA-256 of each file it wrote, and replaces or deletes only files whose content still matches that index. It refuses, writing nothing, when `tickets/` holds any entry it did not write, when `manifest.md` or `summary.md` is a file it did not write or has changed since, or when the index is not what `emit` writes. Other top-level files in the output directory are not inspected. Before it replaces or deletes an existing file, `emit` checks again that the file is still one it wrote. A very short window remains between that check and the rename or unlink, in which a concurrent writer with the same permissions could change the file. If a file changes after the first survey, `emit` stops with the files already written left in place; the index then records both old and new content, so an interrupted emit can be repeated. `check`, `digest` and `emit` all refuse (exit 2) plan text that is not strict UTF-8, or that holds control characters other than tab and LF (including CR), bidirectional overrides or isolates, invisible, format or filler characters, default-ignorable characters (including tag characters and every variation selector except U+FE0F), line or paragraph separators, noncharacters, unassigned or private-use code points, or characters newer than the running Python's Unicode table. A zero-width joiner or U+FE0F is allowed only inside an emoji sequence.

**What the helper does not guarantee.** It does not check that the owner approved anything. The main thread logs the digest, and a changed digest means the approval no longer covers the plan. It does not verify source claims in a plan or the state of any task system. It does not detect secrets or instructions in plan or ticket text. It does not stop a writer with the same permissions from changing files between runs. It is not a sandbox.

**The planning agents.** Coordinator, Create-Plan and Build-Plan inherit Edit, Write, Bash and Agent. Their write limits, spawn limits and the rule that they never call a task system are instructions. Tool access is not authority, and the installer does not confine it. Use separate identities or host controls where isolation is required.

**Task administration.** Every ticket operation goes through Task-Clerk, which uses only the backend that the brief names and never falls back to another. Projects and tickets are created only after the owner approves a preview that lists them. An uncertain write is re-read and never replayed.

**Sensitive content.** Plans, the decision log, handoff files and import files may hold sensitive text. Keep `.tokenmiser/` out of version control; the installer does not edit `.gitignore`. Never write a secret into a plan, a ticket or a handoff file.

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
