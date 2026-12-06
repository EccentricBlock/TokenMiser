# TokenMiser v1.3.1 — observability preview audit

Implemented the approved [observability design](specifications/observability-v1.3.1.md) as a substantive offline preview. New journal and exporter are standard-library SQLite/HTTP. The local graph is authoritative only for observed hooks; remote spans share derived trace IDs but lack full nested span parentage. Generic session export does not replace the specialist review schema. Mixed full policies conservatively refuse opaque transcripts. No actual Claude client or real collector was available; no production readiness claim. See [acceptance matrix](observability-acceptance.md) and [test results](test-results.txt) for specific gaps. Independent adversarial reviewer execution was not available; self-review and automated tests were used.

---

# TokenMiser v1.3.0 — self-review of v1.2.2

Baseline: exact v1.2.2 archive, SHA-256 `2e87d285a26d7cce990e5d8222b3375f06807623f4471ea351fcba5028e084fe`, compared with v1.2.0. Reviewed recorder settings, configuration, paths, correlation, terminal state, import, quota, pruning, feedback and export; inspected installer ownership and CBM discovery/selection and existing regression coverage. This was a self-review, not a separate independently invoked reviewer. No production configuration modified. No agent prompt, tool policy, CBM binary trust, collection or installer ownership change beyond version bump.

| Finding | Priority | Correction and evidence |
|---|---|---|
| Post-only prompt misrepresented as original | P0 | `recorder.py:handle` records request source; `test_post_only_and_auto_mode`. |
| Rewritten role attributed to original agent | P0 | Flag conflict without capturing wrong-role response; `test_changed_agent_is_not_attributed_to_original`. |
| Terminal conflicts could overwrite status or leave stale exportable results | P0 | Retain first content, exclude conflicts; two terminal/result regression tests. |
| Historical/live overlap could merge unrelated provenance | P0 | Retain first historical record and flag conflict; `test_import_overlap_never_merges_sources`. |
| Distinct identical handbacks collapsed into one; unknown types admitted | P0 | Count distinct tool-use events, exclude explicitly unknown agent types; sticky ambiguity. |
| Completed auto-mode tool text could be an acknowledgement | P0 | Require explicit unclassified inclusion for auto/unknown mode; dedicated handback preferred; no claim of final delivery. |
| Hook settings write interruption could leave an unowned orphan | P0 | Durable disabled pending intent and exact-match retry; simulated post-publication/removal failures. |
| Settings clobber and long lock contention | P1 | Compare-before-replace, directory fsync, bounded hook wait; external editors still not atomic participants. |
| Prune could remove lifecycle evidence still referenced by retained records | P1 | Disable prerequisite and retain linked lifecycle evidence; explicit retention test. |
| Weak stored identity/feedback validation and duplicate-key parsing | P1 | Strict JSON, invocation ID recomputation, feedback hash and schema check; corruption tests. |
| Literal redaction could corrupt structured schema values | P1 | Redact free text only, compile once, keep enums and identifiers stable. |
| No independent recorded review workflow | P1 | `evals/recorded.py` offline role-neutral binding, eligibility and rubric aggregation; five tests. |

Remaining gaps: hook delivery can be rewritten by other hooks, parent-received transcript matching is not implemented, background/resume identity may remain ambiguous, partial quota captures are possible, corpus scans are O(n), fail-open drops are not a durable counter, historical import is bounded and may be partial, raw corpus not tamper-resistant against same UID. No full Inspect implementation, native Claude Code/CBM, isolated task MCP, real semantic graders or live agent evaluation. No full independent security audit or live integration claim. See [recorder](recorder.md), [evaluation bridge](../evals/README.md), [test results](test-results.txt), [changelog](../CHANGELOG.md).

# TokenMiser v1.2.2 — corpus curation

Adds separate append-only operator/agent feedback, explicit candidate classification and private JSONL export with optional literal redaction. Raw observed outputs are not ground truth. No automatic sharing, judging or Inspect dependency. See [recorder](recorder.md).

# TokenMiser v1.2.1 — opt-in recorder

Adds independent project-local hook management, private bounded local capture, exact original prompt and structured parent results, lifecycle correlation and optional transcript snapshots. No inference, no automatic upload, no change to agent prompts or CBM behaviour. Hook payload fixtures are not a live Claude Code compatibility test. See [recorder](recorder.md). Previous release audits below are historical.

# TokenMiser v1.1.2 — management and routine task administration

## Release findings and decisions

| Finding | Correction |
|---|---|
| Single-agent requests could replace existing selection | Additive `add` and dependency-aware `remove`, resolved under workspace lock |
| Routine ticket administration consumed expensive model context | Task Clerk, Haiku Medium, no advanced tier, no file writes or shell |
| Task backend capability was undefined | Separate exact reviewed MCP allowlist; no task tools by default; no automatic approvals |
| Installed CBM v0.12.1 failed old digest default | Recognise official standard/portable hashes by architecture, report actual/expected on mismatch |
| Container paths could not be used for multi-repo workflows | Bounded read-only discovery, saved named collections, explicit bulk registration |
| Indexing always reconciled the whole inventory | Target root or collection; preserve unrelated observations for same daemon/boot |
| Management instructions were scattered | Unified explicit `/tokenmiser` skill, progressive references, updated architecture, user and maintenance docs |
| Targeted reconciliation could obscure observation age | Per-project check timestamp; preserve untouched same-generation observations unchanged; discard observations from another generation |
| Explicit release tag could contradict a known binary hash | Refuse mismatched recognised-release labels |
| Task Clerk description contained an unquoted YAML colon | Quote frontmatter description; verify rendered YAML and retain a regression assertion |

No native CBM binary or live task/harness evaluation was performed. Native acceptance remains a blocker. Collection auto-registration/indexing, configurable exclusions, non-Git roots, nested checkouts within existing repos and automated Codex/JSONC configuration remain unsupported. Task tool effect/scope restrictions require operator review and actual harness/backend enforcement. No historical upgrade path or new runtime service/dependency. Original specification preserved. See `test-results.txt` for executed checks.

## Previous release audit (historical)

# TokenMiser v1.1.1 — delegation identification fix

The v1.1.0 case-insensitive regex rejected ordinary policy containing both a delegation verb and an agent name, including the reported independent-review rule. The patch removes this heuristic, adds an explicit HTML anchor to both generated rule locations, preserves exact ownership verification and refuses orphaned markers and verbatim current-release rules. Custom rules may conflict semantically; operator review remains necessary. CBM behaviour is unchanged apart from release identity. Native acceptance remains unverified. No live configuration was modified.

# TokenMiser v1.1.0 — implementation audit

Baseline: actual v1.0.2 release archive; original [CBM specification v1.1](specifications/cbm-persistent-daemon-v1.1.md) retained unchanged. All existing seven specialist definitions, selection/dependency rules and original installer functionality retained. User approved trusted shared UID and clean/partial CBM installation, conservative multi-harness configuration. No native binary execution or operator-host mutation performed. No automatic updates, migration, new agent roles or widened permissions.

| Finding | Priority | Source and correction |
|---|---|---|
| TM-1101 stale route after interrupted refresh | P0 | `cbm.py:reconcile/probe` now invalidate old observed mappings before sessions and persist completed roots. |
| TM-1102 uncertain duplicate indexing | P0 | `index_intents`, `put_intent`, `reconcile`: durable pre-submission records; no automatic replay, explicit terminal-state confirmation. Stop, unregister and removal block unresolved submissions. |
| TM-1103 uncertain daemon ownership | P0 | `start`: persist boot-bound starting intent before call; upgrade to confirmed identity only on verified success; refuse uncertain stop. |
| TM-1104 partial configuration loss | P0 | `configure`: new empty-cache intent binds cache inode and contract; persist pending/completed values and check readback before explicit resume. `settings_check` identifies mismatches; never write unowned nonempty cache. |
| TM-1105 unbound registration | P0 | `validate_record`, `publish`, `agent_config`: exact registration/path binding and exact query configuration output; no automatic permission approval. |
| TM-1106 client lifetime | P0 | `publish/remove`: record reused consumers without owning their config; require detach before launcher removal. |
| TM-1107 launch/revocation race | P0 | `main:launch`: same cooperative account lock, final binary digest, rooted identity checks. Existing sessions and arbitrary same-UID callers not controlled. |
| TM-1108 path collision | P1 | `validate_domains`, `inspect_plan`, `stage`: disjoint resources and checkout roots, private existing cache/runtime, detect orphaned state/intent files; max 128 roots. |
| TM-1109 freshness ambiguity | P1 | `git_observation`, `route`: include Git status digest, reject missing evidence as stale, recheck root identity. Does not hash dirty file content. |
| TM-1110 malformed journal | P1 | `cbm_state.py:recover/transaction`: prevalidate every entry, reject duplicate or journal target and invalid modes; preserve conflicts. |
| TM-1111 protocol error handling | P1 | `cbm_protocol.py:Session`: close idempotent, fail poisoned sessions, malformed shape rejection, cleanup partial initialisation. |
| TM-1112 native tool profiles | P1 | Optional verified `scout`/`analysis` args, full/profile schema evidence and probe comparison; no default profile assumed. |
| TM-1113 accidental state creation | P1 | Refuse non-provisioning operations when state absent; passive status includes pending intent counts. |
| TM-1114 stop coordination | P1 | `unit_files`: PartOf relationship for health timer/reconcile; live systemd required. |

## Unresolved specification obligations

- **P0 native compatibility:** no installed CBM binary in this container; no verified runtime/tool/daemon semantics. v0.11.0 retained as candidate pin only; official v0.12.1 reference checked, still no documented `ignore_worktrees` key. No release certified. The mandatory policy cannot be silently relaxed. Operator must establish actual release, settings and watch-after-disconnect semantics or use external/native-only fallback.
- **P0 interoperability/security:** T01–T50 native matrix remains not run. Real Ubuntu systemd boot/lingering, multi-harness and actual per-agent tool denial, cache-only indexing, canaries, daemon identity, resource controls and watcher semantics are release blockers for production support. Trusted account, no hard ACL; no claimed live savings.
- **P0 transaction/lifecycle limitations:** file journal and durable intents do not make native SQLite operations or daemon effects atomic. Existing cache settings changes require manual coordinated reconciliation. No automatic takeover, async jobs, automatic transient retry or general native restore. Stop/start races with noncooperating native clients remain. Operator must verify terminal state before clearing intents.
- **P0 client/inventory limitations:** strict JSON only; Codex TOML and JSONC/manual config templates, no effective scope discovery, no automatic orchestrator/worker changes. Exact cwd required; worktree/non-Git scope and hard project isolation unsupported. Native watch removal/refresh and full health aggregation incomplete. Existing sessions are not revoked by inventory change. Lock spans reconciliation, temporarily denying new managed launches.
- **P1 resource/maintenance:** no automated download, automatic signature verification, measured index/CPU/memory budget, automated backup/restore, crash-atomic workspace installer, telemetry or adaptive routing. Python 3.9 grammar only; runtime testing uses available interpreter. Mermaid rendering not exercised.

See [validation](cbm-validation.md), [compatibility](cbm-compatibility.md), [test results](test-results.txt) and [operations](cbm-operations.md). This is an implementation preview; native P0 gate is open. Full offline test and packaging results are recorded in the actual release test log.

## Previous release audit (historical development context)

### TokenMiser v1.0.2 — CBM implementation audit

This release implements a separately staged CBM control plane against [specification v1.1](specifications/cbm-persistent-daemon-v1.1.md). Authorised assumptions: existing installed but unconfigured binary or fresh/partial state; trusted shared UID; conservative client publication. No live host operations performed. Native v0.11.0 candidate chosen from immutable release notes; executable digests pinned, actual binary absent. **P0 is incomplete**: native execution and actual harness permission/boot/interoperability checks not run; native interface adapter may require changes after evidence.

| Area | Implemented | Remaining gap / deviation |
|---|---|---|
| Provision | explicit plan/apply, local archive extraction, digest verification, reuse, same-release state | no auto download, publisher attestation manually verified, partial foreign config requires manual reconciliation |
| Ownership | private manifest/lock, exact product/version, journal CAS, external no lifecycle | binary retained; native settings and daemon effects not crash-atomic; no automated takeover |
| Startup | staged units, passive liveness, boot ID lease, explicit configure/start | native status identity contract unverified, manual activation, no real systemd/boot tests |
| Project management | explicit ordinary Git roots, sequential reconcile, disk guard, unique native ID, route | native schema/watch/status mapping unverified, synchronous only, no async/retry, no linked worktree/non-Git registration, no automatic freshness refresh or watch removal |
| Client adapters | strict JSON merge/semantic key removal; Codex/manual custom templates; native exec launcher | no automatic TOML/JSONC or scope discovery, no live client/agent tests, exact cwd required, no automatic external agent edits |
| Security | exact existing query subset, operator compatibility gate, native-only fallback | no server-side ACL, hard agent enforcement or verified native effects; operator evidence is attestation |
| Health/operations | passive status and separate probe, timer, manual recovery | comprehensive unit/disk/project health aggregation, no-systemd managed removal, backup/restore and native validation outstanding |
| Resource controls | bounded bootstrap/CLI, sequential disk threshold | no measured daemon resource budget or capacity benchmarks |

The specification calls for full native acceptance and transactional lifecycle; do not report compliance solely from implementation or fixture tests. The original agent installer remains independent. See [T01–T50](cbm-validation.md) and [compatibility](cbm-compatibility.md). No automatic upgrades or migrations.

## Prior release audit (historical development context)

### v1.0.1 audit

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

## v1.2.0 recovered release audit

The unfinished staging directory was unavailable after an interrupted generation; reconstructed from the verified v1.1.2 archive. Operator-authorised changes supersede the earlier CBM specification’s binary checksum and default restricted-agent tool catalogue. Source specification preserved unchanged.

| Finding | Correction |
|---|---|
| Task Clerk required manually enumerated MCP names | Default host tool inheritance for all eight agents, no server catalogue |
| Skills unavailable through native invocation | Default inherited Skill and optional explicit Skill/ToolSearch, no preload |
| Fixed CBM version/hash gates prevented use of legitimate installed versions | Remove binary and archive hash gates; trusted local paths and metadata only |
| Task permissions preview suggested session-wide mutation approvals | Only optional CBM query fragment, no task approvals |
| Architecture lacked model-tier portfolio | Main README portfolio and extension diagram |

Residual risks: unrestricted skills/MCP may bypass direct native exclusions; operator trusts the host. Local identity is not publisher authentication, binary integrity proof or a sandbox. Managed CBM compatibility and native T01–T50 tests are not satisfied; the launcher still requires approved exact checkout binding, managed activation still requires actual evidence, existing shared settings remain readback-only and native profiles are optional. No automated version upgrades, download or service changes. See [extension policy](extensions.md), [validation](cbm-validation.md) and [test results](test-results.txt).

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. The v1.4.0 final release exposes experimental native-backed managed operations subject to admission and validation; historical native and empirical gates remain open. Do not interpret offline schema or fixture success as publication or live model acceptance.

## v1.4.1 Task Clerk

See [validation and traceability](task-clerk-validation.md) for the agent-only change and open live/independence gates. Historical knowledge findings are not closed by this release.

Final review: [Task Clerk final review](task-clerk-final-review.md). Historical `docs/test-results.txt` and `docs/baseline-test-results.txt` are not v1.4.1 evidence; use the companion release evidence bundle.

## v1.5.0 author review
Refer to companion release evidence for actual source diff, checks, gaps and decisions. The new Agent grant is not verified host target isolation. Existing historical OKF/CBM gaps remain open; no independent live review or economic claim.
