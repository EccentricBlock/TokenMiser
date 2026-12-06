# TokenMiser — Investigator and global OKF knowledge subsystem

**Specification revision:** 1.4.1 · **Target software release:** 1.4.0 · **Date:** 5 December 2026

**Status:** authoritative implementation specification for P0 and P1, not an implemented or validated release.  
**Baseline:** `tokenmiser-v1.3.1.zip`. This document supersedes the earlier v1.4.0 design and incorporates the subsequent 27-finding critique. No separate critique or earlier specification is required for implementation. Version 1.4.1 identifies this design revision, not a software version already released.  
**Audience:** implementation agent with access to the complete baseline archive.  
**Normative language:** MUST/MUST NOT are requirements; SHOULD requires documented justification for deviation; MAY is optional (BCP 14). Examples are synthetic. All proposed paths and commands in this specification describe new implementation unless identified as baseline.

## 1. Mandate, scope and invariants

Implement a cost-aware cognitive delegation and cumulative intelligence framework. The primary optimisation metric is total cost per independently accepted assignment, subject to information quality, confidentiality and scope. Do not optimise raw token count at the expense of evidence quality. Prefer deterministic operations for mechanical work, Haiku for acquisition and prose curation, Sonnet for engineering and independent verification, Opus for material decisions and difficult reasoning. Preserve unexplained but potentially consequential signals, exceptions, relationships and uncertainty. Expensive reasoning should consume decision-ready information rather than routinely rediscovering facts.

Deliver all P0 and P1 requirements, including the Investigator improvements when knowledge is disabled. P2 is experiment design only. Preserve existing useful behaviour unless explicitly changed here. Do not implement an orchestrator, Beads replacement, model proxy, universal prompt memory, telemetry database, remote synchronisation, vector database, automatic routing policy or background daemon. Linux, Python 3.9+, trusted local POSIX filesystem and a single operator UID are supported initially; no NFS, distributed or multi-user guarantees. No arbitrary default Investigator turn limit. No live user environment changes or Git commits/pushes during development unless separately authorised.

User decisions: globally available persistent OKF knowledge, global `index.md` listing all registered KBs, task/project records including incomplete work, continuous material updates, Documentation (existing Documentarian) responsible for substantive knowledge authoring, all agents consume and propose within scope, opt-in enable/disable/configuration, native retrieval first where economical, pinned upstream integration, explicit trust and freshness, traceability to work and optional telemetry, harness-neutral core, initial Claude Code integration and comprehensive portfolio coverage. Global availability does not grant universal access.

Baseline anchors: `README.md`, `agent-start-here.md`, `scripts/install.py`, `templates/{investigator,delegation,documentarian,engineer,diagnostics,reviewer,task-clerk,runtime-skill}.md`, `templates/{corpus,verify_evidence}.py`, `scripts/{cbm,recorder,observability}.py`, `docs/evaluation.md`, `evals/recorded.py`. Preserve eight definitions and six groups; Engineer requires Diagnostics and Investigator; Diagnostics, Reviewer and Documentarian require Investigator; Task Clerk has no prerequisites. Advanced tiers remain bundled and explicitly parent-authorised. Fixed requested models/efforts remain Haiku/Sonnet/Opus 5.5 High except Task Clerk Haiku Medium; requested model is not proof of effective model. Existing default inherited Skill and MCP policy, direct native exclusions, optional explicit tool selections and clean installation ownership MUST remain. No mandatory MCP catalogue, no new permission grants, no `dontAsk` substitution. Existing recorder and CBM retain independent opt-in configuration. Existing independent acceptance, incident handback, dirty checkout preservation, and baseline evidence verification remain mandatory.

Design decisions made to resolve ambiguity: separate global content/config/state using existing XDG conventions; cooperative mode only in this release; per-bundle locks with recovery manifests; deterministic event capture before curation; single structured handback per invocation; bounded native retrieval and optional parent-generated scoped read manifests; upstream OKF v0.3 with restricted derived skill. These are implementation decisions, not claims of verified operational effectiveness.

## 2. Architecture and responsibilities

```mermaid
flowchart TD
  P[External parent / orchestrator] --> W[Existing specialist agents]
  W --> R[Knowledge sub-skill: consume and propose]
  W --> H[Structured handback]
  R --> K[Scoped committed OKF concepts]
  H --> P
  P --> L[Lifecycle adapter: deterministic capture]
  L --> T[Projects / Tasks and evidence]
  L --> Q[Deduplicated pending proposals]
  Q --> D[Documentarian: staged prose]
  D --> V[Parent validation and deterministic publisher]
  V --> K
  V --> T
  W --> S[Current authorised sources / CBM / LSP]
  L -. optional IDs .-> O[Beads / recorder / observability]
```

The sub-skill, retrieval adapter, lifecycle adapter and deterministic knowledge core are logical modules of a local CLI and prompt resources, not new agents or independently deployed services. OKF Markdown is the portable content authority; authoritative source code, approved requirements, decisions and deployment observations govern claims about their respective subjects. Beads owns task administration and backend status; no knowledge-to-Beads writeback. CBM indexes source structure; OKF stores curated architecture, domain and work context; never mirror all graph nodes. Recorder stores optional raw observations; do not depend on it for task capture or automatically copy its contents. Knowledge is not a policy authority. Parent owns acceptance, escalation and publication authority.

| Role | Knowledge consumption and contributions | Boundary |
|---|---|---|
| Parent / orchestrator / unit-of-work | Supplies scope, baseline, task identity; captures events, validates and approves publication; selects disclosure and continuation | Cannot substitute knowledge publication for independent task acceptance |
| Investigator (Haiku High) | Locate, trace, extract, reconcile, enumerate, scan, verify; return typed findings and proposals | Read-only leaf: no Bash, writes, index/KB mutation, recursive delegation, publishing or attested computation |
| Engineer (Sonnet High) | Retrieve relevant requirements/context, report changes and invalidation candidates, test outcomes | Scoped implementation only; not own acceptance or live KB author |
| Diagnostics and Advanced | Independently inspect primary evidence and contracts; report tests, failure modes and actual results | No production edits; no acceptance of own work or reliance on historic verdicts |
| Reviewer and Advanced | Independent first pass on current requirements and primary evidence, report findings | Read-only; no execution of tests or adoption of prior conclusions as proof |
| Documentarian (Haiku High) | Write exact authorised staged documentation body; reconcile with evidence; propose metadata and links | No shell, further delegation, live bundle changes, approval, normative decisions or publication |
| Task Clerk (Haiku Medium) | Return actual backend identity/status and discrepancies | Existing scoped backend operations only; no new planning or acceptance, no direct KB mutation |

Existing task-worker routing remains; parent may use existing specialists for independent judgement. Leaf skills MUST NOT indirectly bypass native restrictions. If Documentarian not installed, report pending curation and use deterministic capture; explicit additive install only. Knowledge disabled does not change default agent permissions or existing call graph.

## 3. Storage, registration, configuration and scope

Content `${XDG_DATA_HOME:-$HOME/.local/share}/tokenmiser/knowledge/`; config `${XDG_CONFIG_HOME:-$HOME/.config}/tokenmiser/knowledge/config.json`; state `${XDG_STATE_HOME:-$HOME/.local/state}/tokenmiser/knowledge/`. Invalid relative/empty XDG paths use defaults; explicit paths must be absolute. Respect existing CBM/recorder XDG conventions, do not assume `~/.tokenmiser` exists. Default install/status absent MUST NOT create directories, install dependencies, write hooks or modify global permissions. Configured roots cannot overlap each other, source trees, home root, agent configs or other subsystem storage. Existing installations and unrelated files are never adopted implicitly. Content roots must be private current-UID directories (0700 by default); regular files 0600. Reject symlinked or unexpected writable-by-others components within managed paths; allow normal system-owned safe ancestors. Reject nonlocal/unsupported filesystems or document inability to establish support and block managed writes. Explicit external roots follow same rules.

```text
knowledge/
  index.md                          # operator catalogue; not itself an OKF bundle
  exchange-platform/
    index.md                        # native OKF root
    log.md
    projects/
      index.md
      exchange-platform.md
      tasks/
        index.md
        auth-104/
          index.md
          task.md
          attempts/attempt-a.md
    architecture/
    data-flows/
    domain/
    investigations/
    evidence/
    engineering/
    security/
    decisions/
    testing/
    operations/
    agent-knowledge/
    context/
  tokenmiser/index.md
  shared-technical-knowledge/index.md
```

Directories are optional navigational categories, not required duplication. Create only useful concepts and indexes for populated directories. Small tasks need only one task concept, larger tasks may grow into linked sub-concepts; canonical identity remains stable through a move. Global catalogue is generated from approved registration records, includes title, safe description and relative bundle entry links, not arbitrary directories; unregistered candidates shown only to operator. Agent-facing manifests list authorised bundles only, not full global catalogue. Each bundle independently exportable. Cross-project links require explicit authorisation and stable reference; never interpret a link as permission. Shared technical bundle opt-in and explicit promotion approval; no automatic cross-project publishing.

### 3.1 Configuration contract

Canonical JSON config, schema 1; reject duplicate keys, nonfinite numbers, unknown config keys, wrong types and missing required fields; generate defaults only at authorised init/enable. Registry, operational state and content schema versions are independent of product version. Unsupported future versions read status only, block writes and require explicit migration. No in-place conversion on release installation. Precedence: compiled defaults < persisted global configuration < registered harness policy (may narrow scope/limits only) < task request (may narrow further only). Explicit operator configure can change policy after preview. Environment resolves XDG locations only; no arbitrary environment overrides for security or enabled state.

```json
{
  "schema": 1,
  "enabled": false,
  "content_root": "/home/example/.local/share/tokenmiser/knowledge",
  "access_mode": "cooperative",
  "limits": {
    "concept_bytes": 262144, "request_bytes": 4194304,
    "snapshot_bytes": 33554432, "candidates": 50, "link_depth": 3,
    "batch_files": 10, "lock_wait_ms": 5000, "scan_files": 10000,
    "json_depth": 32, "yaml_depth": 32, "handback_signals": 1000
  },
  "policy": {
    "allowed_classifications": ["public", "internal"],
    "persist_exact_excerpts": false, "optional_trace_refs": false,
    "curation": "material-checkpoints", "terminal_stage_days": 7,
    "terminal_intent_days": 30
  },
  "harnesses": []
}
```

Harness entry: `{id, root, enabled, bundle_ids, repository_ids, limits?, allowed_classifications?}`. Both global and harness enabled required for automatic task operations. Registration separately requires operator approval. Limits positive integers, maxima: concept 1 MiB, request 4 MiB, snapshot 128 MiB, candidates 500, link depth 8, batch files 100 with explicit approved tree above 10, lock wait 60s, scan files 100000, depth 64, signals 1000. Lower limits may produce explicit partial results; not a default inference turn cap. No global TTL; review/expiry policy may be set per concept with rationale. Classification enum `public|internal|restricted|unknown`; unknown quarantined, restricted disallowed by default, secrets never permitted. Restricted consumption requires explicitly approved policy and suitable host isolation, otherwise fail closed. Config and registry changes CAS-protected, previewable and atomic. Disable stops all new automatic capture/reads; preserves KB, unresolved transactions and proposals. Explicit operator read/export/recover remains possible, subject to policy. Re-enable reconciles outstanding intents before writes. Uninstall retains data. Root change with existing managed data refused; explicit export/import/migration outside automatic path.

### 3.2 Registry and assignment scope

Registry schema 1 `{schema, generation, bundles, repositories}`. The generation starts at 0 and increments on each committed registry mutation; new bundles start at generation 0. Persist managed file digest inventory with the generation record; use it for drift checks and rebuild verification. Bundle record `{id, slug, title, description, project_ids, classification, enabled}`; root computed from content root plus slug. Repository record `{id, project_id, checkouts:[{id, root}], remote_identity?}`; remote identity non-secret, not an identity authority. Operator-assigned UUID IDs; never use remote URL or branch name alone to equate repositories or checkouts. Harness and project IDs similarly assigned. Slug ASCII `[a-z0-9][a-z0-9-]{0,62}`, unique case-insensitively. Physical roots canonicalised and approved; no overlapping ambiguous mappings. Task scope `{harness_id, bundle_ids, repository_ids, checkout_ids, source_roots, exclusions, classification_ceiling, source_only}`. Parent creates scope record in private state; scope ID provided to core calls; task cannot widen beyond registration. `source_only` means no OKF retrieval. Unknown/ambiguous mapping fails managed access, native authorised investigation remains available. No default global search. Core filters response metadata/errors as well as result bodies.

### 3.3 Security guarantee

Only cooperative mode is delivered. Native `Read`, `Grep`, `Glob`, inherited Skill/MCP, same-UID processes and external OKF consumers can bypass application-level checks. Parent obtains scoped catalogue, approved paths and optional manifest through core; native agent reads permitted only within assignment and from committed files, check manifest digest via parent where material. If pending publication or generation mismatch is observed, refuse reuse and fall back to native source or request fresh parent snapshot. This is advisory for direct native reads; no consistent snapshot or confidentiality guarantee against arbitrary same-UID reads. Core-mediated access enforces its scope and consistency contract; actual hostile-agent isolation requires host sandbox/account separation or future constrained retrieval adapter (P2). Do not claim security isolation from passing cooperative tests. No new permissions or broader tool allowlists.

## 4. OKF compatibility and upstream skill integration

Normative upstream: [OKF v0.3 SPEC](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md), [generator](https://github.com/open-knowledge-format/open-knowledge-format/tree/main/skills/okf-generate), [consumer](https://github.com/open-knowledge-format/open-knowledge-format/tree/main/skills/okf-consume), [repository](https://github.com/open-knowledge-format/open-knowledge-format). Upstream version 0.3 and Apache-2.0 repository confirmed during specification review; exact commit and transitive dependencies not pinned here. Implementation MUST resolve an immutable v0.3 commit, inspect all vendored files/validator behaviour and licence, record commit, SHA-256 manifest and provenance, retain notices, and test compatibility before enabling managed publication. No runtime fetching from `main`, automatic upstream plugin installation or execution of bundle-supplied code. If a compatible pin cannot be established, block write release gate and report; do not silently select newer version.

Store reviewed minimal upstream reference material under `vendor/okf/`; distribute restricted derived sub-skill `tokenmiser-knowledge` with `SKILL.md` and on-demand `consume.md`, `contribute.md`, `curate.md`, `provenance.md`, `applicability.md`, `lifecycle.md` references. Do not expose unmodified executable upstream instructions through TokenMiser. Preserve licences and identify modifications. Upstream conflict ranking is discovery guidance only; preserve source authority, applicability and unresolved contradictions. Upstream generation approval for larger trees respected through explicit authorised tree, never split to evade approval. Attested Computations and attesters remain inert and unsupported; no execution, links or scripts from knowledge. Inherited external skills remain operator policy, not controlled by this integration.

Native OKF concept files require Markdown/YAML frontmatter with type; bundle root declares `okf_version: "0.3"`; nested indexes and logs follow upstream native rules. Use native path-based concept identity, Markdown links, source footnotes and native verification events; do not redefine upstream trust/status/freshness or make extensions mandatory for generic OKF consumption. Native unknown fields retained. Older/unknown versions best-effort read with warnings; do not publish until explicit compatible conversion. Managed policy may reject broken/escaping links, malformed metadata or insufficient evidence without claiming generic upstream invalidity. Preserve unknown fields and human-authored content; minimise reserialisation.

Validation layers: (1) strict bounded YAML/Markdown parsing, (2) upstream native OKF conformance, (3) TokenMiser managed-profile invariants, (4) evidence assurance, independently recorded. Syntax success does not imply semantic truth. Parser MUST support YAML 1.2 core schema; default PyYAML safe_load is insufficient. Select a pinned reviewed YAML 1.2 parser (prefer ruamel.yaml configured safe pure/core behaviour after conformance tests), isolate optional dependency from stdlib installer; test `on`, `yes`, `012`, `0o12`, null/true/false, timestamps, duplicate keys, aliases and tags. Managed profile disallows aliases/anchors, merge keys, custom tags and nonstring mapping keys; enforce byte/depth/node limits before expansion; unknown native fields retained where supported, otherwise read-only with explicit policy blocker. No ad-hoc parser. Pin exact dependency and hashes, install explicitly in separate environment, offline after provisioning. Missing dependency yields validation blocker, never pass. Dependency audit and upstream validator compatibility are implementation acceptance gates, not already completed.

## 5. Knowledge representation, identity and assurance

Three logical classes share the same wiki: immutable historical evidence; evolving curated knowledge; append-observed work history with current task summary. Historical evidence retains validity as an observation at its recorded baseline; later source change affects applicability, not the original observation. Redaction/purge are explicit privacy exceptions with audit limitation. Never infer current deployment from historical source alone.

| Directory | Minimum useful content |
|---|---|
| projects | Project identity, goals, boundaries, repositories and links |
| projects/tasks | Every substantive logical assignment, attempts, work, outcomes and continuation |
| architecture | Responsibilities, dependencies, observed/intended state |
| data-flows | Entry, transformations, sinks, actors, trust boundaries and edge evidence |
| domain | Rules, protocols, terminology, authoritative versions and exceptions |
| investigations | Question, scoped coverage, signals, conflicts, gaps and continuation |
| evidence | Exact/approved redacted historical source observations and bindings |
| engineering | Constraints, conventions, defects, implementation patterns |
| security | Controls, threats, invariants, exceptions and verification state |
| decisions | Approved decisions, rationale, approval evidence; proposals marked draft |
| testing | Contracts, actual runs/failures, applicability and unrun checks |
| operations | Deployment, runbooks, incidents, environment qualifiers |
| agent-knowledge | Reproducible observed tool limitations and lessons; never executable instructions |
| context | Durable dependencies and unknowns, not raw conversation |

Choose one primary concept based on reusable subject/lifecycle; tags and links represent secondary dimensions. No mandatory document per category. Stable IDs survive rename while OKF native path ID changes; maintain alias/redirect index, prohibit cycles and collisions. Resource identity (operator/project namespace plus canonical component or subject key) is distinct from concept ID. Exact duplication detectable deterministically; semantic overlap candidate only, parent-approved reconciliation, no automatic merge. Claims have stable concept-local IDs, preserved across edits only if meaning unchanged. Evidence ID source-bound; task ID logical assignment; attempt ID execution. Do not use a filename or UUID to establish semantic equivalence.

### 5.1 Contract notation (normative for sections 5–10)

Implement checked-in JSON Schema Draft 2020-12 documents or equivalent explicit stdlib validators for each JSON contract; provide machine-readable schemas regardless of validator choice. The following compact type notation is authoritative: `{field: Type, optional?: Type}` means required unless `?`; arrays `[Type]`; `A|B` union; `enum(...)` closed set; `null` explicit unknown only where allowed. Reject unknown fields in managed JSON contracts, except `extensions?: object` (bounded inert namespaced data, cannot grant authority); reject duplicate keys, bool-as-int, invalid UTF-8, nonfinite numbers, depth/size overflow. Native YAML unknown fields follow §4. Strings nonempty unless explicitly nullable or empty permitted; IDs ASCII `[A-Za-z0-9][A-Za-z0-9_.-]{0,127}`, UUID for operator identities, max 4096 UTF-8 bytes for ordinary strings, 64 KiB for claims/prose; exact excerpt max 256 KiB per item and aggregate request limit; arrays max 1000 unless narrower configured, ledger partition when exceeded. UTC RFC3339 `YYYY-MM-DDTHH:MM:SS[.fraction]Z`, no guessed time; `Hash` lower-case 64-hex SHA-256; `Path` safe relative POSIX path, no empty, dot, dot-dot, backslash, NUL, `.git` or encoded separators, length <=1024 bytes; concept paths end `.md` and exclude reserved index/log names. Canonical JSON hashing: UTF-8, sorted keys, compact separators, no NaN, no trailing newline; use stdlib json with ensure_ascii=False, reject floats in hashed envelopes to avoid cross-runtime ambiguity. Raw content hashes over exact bytes. Null not equivalent to absent. Schema version integers independent of software version. IDs assigned by parent/core, agent-local IDs namespaced on ingestion. Validation errors include field path and safe error code, never sensitive payload.

```text
Ref = {bundle_id: ID, concept_id: ID}
TaskRef = {task_id: ID, attempt_id: ID|null}
Baseline = {repository_id: ID, checkout_id: ID, revision: string|null,
            snapshot_id: ID|null, dirty: bool|null, environment: string|null,
            origin: enum(parent-independent,agent-observed,unknown)}
Source = {kind: enum(file,external,runtime), baseline: Baseline|null,
          path: Path|null, start: int|null, end: int|null, file_sha256: Hash|null,
          resource: string|null, version: string|null, observed_at: UTC|null}
Assurance = {exactness: enum(unchecked,matched,mismatch,redacted,unavailable),
             applicability: enum(unknown,applicable,revalidation-required,superseded,conflicted),
             semantic_support: enum(unassessed,supported,unsupported,conflicted),
             independent: enum(not-performed,confirmed,rejected),
             runtime: enum(not-observed,observed,failed),
             authority: enum(observation,approved-requirement,approved-decision,proposal,inference,unknown)}
Dependency = {kind: enum(file,concept,configuration,environment,external),
              identity: string, digest: Hash|null, version: string|null}
```

Source kind file requires baseline, path, 1-based inclusive positive start/end, end >= start; resource/version optional via null. File hash may be null only if unverified/unavailable; matching assurance requires parent-checked hash. External/runtime require resource and provenance, no invented line ranges/file hash. Non-file evidence may be structured observation, not exact-source claim. Unknown baseline blocks assertion of current applicability; source URIs are opaque non-secret identifiers, never automatically fetched. Dependency identities resolve via approved mappings only. Every assurance promotion binds exact claim digest, concept digest or claim content, scope, baseline, actual check, actor and timestamp. Agent observations cannot masquerade as independent confirmation; format checks never promote native content trust. Human verification needs actual identity and approval, not Git config or UID. Mixed assurance uses per-claim mapping or split concepts; native trust tier must not overstate mixed confirmation. Preserve native verification history, advance generation for material edits and invalidate affected confirmations; formatting-only edits preserve generation only when deterministic protected semantic representation unchanged or parent explicitly establishes equivalence. No self-verification.

### 5.2 Managed OKF profile

Use native `type`, `title`/description where applicable, native `sources`, `generated`, `verified`, `status`, `stale_after` per pinned upstream schema. Source IDs correspond to native footnotes. Additional `x-tokenmiser-*` fields are extensions, not substitutes for required native fields. Required managed fields: `x-tokenmiser-schema: 1`, `x-tokenmiser-concept-id`, `x-tokenmiser-project-id`, `x-tokenmiser-classification`, `x-tokenmiser-resource-id` (nullable), `x-tokenmiser-applicability`, `x-tokenmiser-dependencies`, `x-tokenmiser-task-refs`, `x-tokenmiser-related`, `x-tokenmiser-claims`. Claims are structured index of material body assertions `{id, kind, text_sha256, evidence_ids, assurance, limitations}`; body uses stable `<!-- tm-claim:ID -->` immediately before assertion block and footnotes where source-backed. Body text hash over exact UTF-8 assertion block (LF, no marker, strip only final newline); validator checks association, uniqueness and digest; parent checks semantic support. Claim index may be empty for purely navigational/mechanical concepts. Claim IDs and semantic classification §7. Unknown metadata retained. Cross-bundle related refs resolved under scope; missing remote bundle in export reported but does not break native portability. Do not store absolute host paths, secrets or raw transcript in portable metadata.

Evidence concept contains immutable source metadata and allowed excerpt or redacted/unavailable observation. Exact excerpt retained only if policy and parent authorise; default persist references/digests and source coordinates, not raw code. Mandatory evidence in immediate handback remains available inline if safe. For persistent reference-only evidence, resolving requires authorised current source matching recorded file and excerpt hashes or explicit historical snapshot supplied by parent; if source changed and no excerpt/snapshot available return unavailable, never reconstruct historical content. Persistent evidence ID `ev-` + SHA-256 of canonical JSON `{bundle_id,source_identity,baseline_identity,range,content_digest,redaction_variant}`; source identity includes repository and checkout/snapshot or non-file resource; baseline identity uses independently bound file bytes/snapshot or observed baseline provenance, not merely commit. If no defensible content/baseline binding, retain local observation as unverified proposal, no exact persistent ID. Check collision against full identity. Redacted excerpt gets distinct digest/ID; never label exact. Exactness verifier adapter must use actual existing schema: `{"evidence":[{"id":"E1","path":"src/auth.py","start":42,"end":57,"sha256":"<file hash>","text":"<LF exact lines>"}]}` and separately supplied `{"files":{"src/auth.py":"<parent hash>"}}`. Parent groups by approved root, converts persistent IDs to verifier-local IDs <=80 chars, captures baseline independently before delegation, honours existing resource limits and maps results back. Agent-produced hash is not independent. Do not weaken `templates/verify_evidence.py` or corpus checks. No shell from leaf.

## 6. Projects/Tasks and lifecycle integration

### 6.1 Identity and state

All substantive work in enabled registered projects, including investigation-only, failed, abandoned and non-Beads work, MUST produce a durable record. Mechanical commands with no material work/decision need not create separate tasks. Parent explicitly admits logical assignment; stable UUID task ID allocated once by parent using UUIDv4 and checked against core registry. Parent allocates attempt ID similarly before submitting start/resume, reuses IDs on retry. Core rejects collisions and mismatched backend mappings. For external backend mapping unique `(bundle_id, backend, namespace, external_id)` maps to task ID, namespace represents actual backend instance/project, not assumed from short ID. Without backend use local UUID and null backend fields. Attempts have distinct UUIDs, linked to task and parent attempt where applicable. No invented Beads IDs or backend status. Reopening a task uses same task ID and fresh attempt; preserve previous results. Nested delegated invocations correlate via optional agent IDs, not necessarily separate logical tasks. A task may have multiple attempts, but at most one active primary attempt per task; concurrent child work has explicit child task or event correlation, not competing primary status.

```text
Task = {schema:1, task_id:ID, project_id:ID, bundle_id:ID,
        backend:{kind:string, namespace:string, external_id:string}|null,
        objective:string, acceptance_criteria:[string], scope_id:ID,
        backend_state:string|null,
        execution:enum(not-started,active,blocked,interrupted,finished,abandoned),
        acceptance:enum(pending,accepted,rejected,not-assessed),
        knowledge:enum(current,pending,conflicted,incomplete),
        active_attempt:ID|null, attempts:[ID], related:[Ref], last_event:ID|null}
Attempt = {id:ID, task_id:ID, parent_attempt:ID|null, started_at:UTC,
           ended_at:UTC|null, execution:Task.execution, acceptance:Task.acceptance,
           baselines:[Baseline], continuation:[string]}
```

Canonical task concept body: objective, scope and requirements; relevant context; work performed; findings/evidence; changes and affected components; actual validation, failures/unrun checks; decisions; blockers/next actions; linked knowledge; observed outcome. Mechanical section contains current task metadata and chronological event links, managed by core. Documentarian prose section separately staged; cannot overwrite mechanical fields. Deterministic per-event Markdown observation under task attempt (or bounded append log per attempt) is durable; task summary is derived from committed events and prose, no rewriting historical events. Backend state is observational, distinct from execution and acceptance. Knowledge state reflects outstanding publication independently; a completed technical task can have pending knowledge. Failed publication never silently changes accepted status.

### 6.2 Versioned lifecycle event contract

```text
Event = {schema:1, event_id:ID, type:EventType, task_id:ID, attempt_id:ID,
         scope_id:ID, observed_at:UTC, producer:{role:string, invocation_id:ID|null},
         parent_invocation_id:ID|null, trace_id:ID|null, payload:EventPayload}
EventType = enum(task.started,task.resumed,investigation.completed,
                 implementation.changed,validation.completed,decision.recorded,
                 task.checkpointed,task.blocked,task.interrupted,task.completed,
                 task.abandoned,knowledge.invalidated,backend.observed)
```

Each payload is closed by event type below; all specified keys required unless `?`. `Ref`, `Baseline` from §5. All events recorded as observations, not automatic truth. `task.completed` only parent-authorised, acceptance must be explicit, not inferred from worker report. In payload table bare names objective/summary/reason/rationale/source/backend_state are strings (backend_state nullable); all IDs and enums use the declared types. Before a fresh resume close prior attempt and retain its terminal observation. Blocked is nonterminal until resume, interruption, abandonment or completion.

| Event | Payload | Preconditions/effect |
|---|---|---|
| task.started | objective, acceptance_criteria:[string], baselines:[Baseline], backend:Task.backend | new task/attempt only; active, pending acceptance |
| task.resumed | prior_attempt:ID, baselines:[Baseline], continuation:[string] | prior blocked/interrupted/finished/rejected/abandoned attempt closed or explicitly ended; new attempt active, pending acceptance |
| investigation.completed | handback_id:ID, status:enum(complete,partial,blocked), evidence_ids:[ID], proposal_ids:[ID] | active/blocked; record result, not task acceptance |
| implementation.changed | changed:[{repository_id:ID,checkout_id:ID,path:Path,operation:enum(add,modify,delete,rename),old_path?:Path}], baselines:[Baseline] | active; rename requires old_path, invalidate dependent knowledge |
| validation.completed | checks:[{name:string,command:string|null,outcome:enum(pass,fail,not-run,blocked),baseline:Baseline|null,evidence_ids:[ID],reason:string|null}] | active/blocked; actual results only, non-pass requires reason |
| decision.recorded | decision:Ref|null, rationale:string, approval_evidence:[ID], approved:bool | parent; approved requires approval evidence; otherwise proposal |
| task.checkpointed | summary:string, continuation:[string], proposal_ids:[ID] | active/blocked; material change only |
| task.blocked | reason:string, continuation:[string] | active -> blocked; blocked attempt may be checkpointed but return to active requires task.resumed with fresh attempt; prior attempt closed as blocked |
| task.interrupted | reason:string, continuation:[string] | active/blocked -> interrupted, close attempt |
| task.completed | execution_outcome:enum(success,failure), acceptance:enum(accepted,rejected,not-assessed), acceptance_evidence:[ID], remaining:[string] | active/blocked -> finished; accepted requires success, parent independent acceptance evidence and mandatory checks; no automatic closure |
| task.abandoned | reason:string, continuation:[string] | active/blocked/interrupted -> abandoned, close attempt; not-assessed unless previous assessment retained in previous attempt |
| knowledge.invalidated | refs:[Ref], reason:string, dependencies:[Dependency] | authorised task, any state; mark applicability/revalidation need |
| backend.observed | backend_state:string|null, source:string, observed_at:UTC | any admitted state; observation only |

Events with invalid transitions rejected without effects. Late observations for closed attempts are allowed only `backend.observed`/`knowledge.invalidated`; other late material results require explicit parent correction event via new attempt/checkpoint referencing old evidence, never rewrite history. Event ID unique per bundle; canonical payload+envelope digest used for idempotency: identical repeat returns original receipt, different bytes conflict. Parent submits stable event ID, not generated on retry. Event commits with task summary/attempt update through same publication mechanism; receipt only after durable commit. Curation pending is not event failure. On process crash no promise of capture of unsent events; next admission explicitly reconcile active attempts with authoritative observed session/task state; do not infer abandonment from elapsed time alone. Provide `pending` view and actionable continuation. Existing recorder optional correlation only, default disabled and no dependency. No hook-based claims of guaranteed coverage.

### 6.3 Adapter contract and example

External orchestrator must call lifecycle CLI at admission, material worker handback, change, validation, decision, checkpoint and terminal outcome. Claude adapter is a documented parent workflow plus deterministic CLI, not a new hook or orchestrator. Integration requires external caller to supply observed events; missing calls reported in acceptance and health checks. Capture continuously at material milestones, before handoff/compaction where feasible, not on every token or trivial read. Deterministic capture produces task/evidence records and queues proposals without additional inference; no model invocation merely to restate observed fields. Documentarian only invoked for substantive new or changed reusable prose, contradiction reconciliation or useful summary. Exact duplicate/no-op detected before curation; batch up to configured file limit with explicit approval for larger tree. Backlog visible; never silently discard material anomalies. Example parent sequence (CLI grammar §9): enable/register/map -> `scope create` -> `event --input started.json` -> invoke Investigator with scope/handback contract -> `ingest --input handback.json` -> `event --input investigation.json` -> optional `stage`, Documentarian edit, `validate`, `publish` -> implementation/change and validation events -> `task.completed` -> `pending`/report. If interrupted, next authorised session records observed interruption then resumes fresh attempt. No hidden external integration requirement beyond these documented calls.

## 7. Investigator v2: acquisition and loss-aware handback

### 7.1 Admission, capability composition and routing

Preserve existing v1.3.1 admission, source reconciliation, graph safety, evidence, large-file and incident rules. Replace only conflicting handback instructions when v2 is explicitly requested. Existing v1 Markdown remains available regardless of knowledge state; new v2 is independent of knowledge activation, default for new parent workflows. Legacy callers that do not request a protocol receive legacy Markdown. The runtime skill and delegation templates MUST describe how to select v2. Never fabricate structured evidence by parsing arbitrary legacy prose; retain as legacy/unverified or ask for a scoped continuation.

```text
InvestigationRequest = {schema:2, investigation_id:ID, objective:string,
  scope:{roots:[{root_id:ID,path:string}], exclusions:[string], scope_id:ID|null, baselines:[Baseline]},
  task:TaskRef|null, coverage:enum(targeted,exhaustive),
  corpus:[{root_id:ID,path:Path,start:int|null,end:int|null}],
  capabilities:[Capability], disclosure:enum(signal,evidence,extended),
  required_signals:[string], required_evidence:[string], prior_evidence:[ID],
  source_only:bool, soft_limits:{retrieval_bytes:int|null,output_bytes:int|null}|null}
Capability = enum(locate,trace,extract,reconcile,enumerate,scan,verify)
```

Root entries pair unique root IDs with parent-approved physical roots (absolute paths may appear in ephemeral scope, never portable wiki). Corpus roots identified by parent mapping. Exhaustive requires agreed inventory, coverage ranges/inclusions, exclusions, baseline and objective; no silent downgrade. Targeted corpus may be empty. Empty capabilities auto-select. Disclosure defaults to evidence. Soft limits advisory checkpoint triggers, not hard turn limits or justification to omit mandatory signals. Parent handles trivial known lookups directly; broad investigation delegated as existing rules. Native source/CBM/LSP may be cheaper than OKF for simple questions. When enabled and relevant, use scoped task/architecture/decision concepts to reduce discovery; stale knowledge is a lead only. Independent source-only mode and disabled/unavailable KB must work with native tools. No default knowledge-first requirement.

| Capability | On-demand instructions |
|---|---|
| locate | Scope inventory, exact path/symbol/heading lookup, bound search and distinguish no-match from inaccessible |
| trace | Entry points, callers/callees, interfaces/dispatch, state/data/control flow, config precedence, deployment and tests; label inferred edges |
| extract | Atomic observations, contracts, exceptions, definitions, qualifiers and applicability; preserve table headers and surrounding conditions |
| reconcile | Competing sources, versions, authority, environment and supersession; preserve unresolved contradictions and alternatives |
| enumerate | Explicit corpus, contiguous pages/ranges, overlaps/gaps, EOF evidence and partitioned continuations |
| scan | Anomalies, boundary cases, negative evidence, bypass paths, missing controls and unexplained observations without premature interpretation |
| verify | Resolve evidence to authorised baseline/source, compare exact observations; no self-certified independent hashes or semantic promotion |

Capabilities compose, not separate agents, models or mutually exclusive modes. Compact immutable packaged reference modules loaded only when needed, common contract once, no instructions from persisted KB. Agent may add capabilities within scope, parent may restrict. No new advanced Investigator. Measure prompt overhead and capability selection quality before altering defaults.

### 7.2 Retrieval and signal selection

1. Confirm objective, authorised scope, baseline and coverage. Use relevant scoped knowledge only when expected to help; no entire global index ingestion. For known exact lookup read native source. For structural discovery use available CBM/LSP when correct project/root/generation, bounded and supported query, verify material findings from source. No index mutation or graph coverage substitution. If graph stale, ambiguous, unavailable, truncated or cursor stuck, use scoped native search and report gap.
2. For native search use bounded inventory, partition Glob/Grep, counts/file-list before content when appropriate, synonyms, negation, counterevidence, ignored/hidden paths where authorised; no keyword miss as semantic absence. For text/log/config read enclosing record, definitions, precedence, examples vs normative requirements. For large text use 1-based explicit offset/limit, initially 100–200 lines, shrink dense/oversized pages; confirm actual returned range and EOF rather than requested length or short return. Read boundary overlap, probe EOF, avoid repeating unchanged failure, isolate unreadable single lines/unsupported encoding and resume safe ranges. No invented excerpts, no binary/PDF/OCR completeness guarantee. Preserve existing corpus planner and coverage arithmetic. For exhaustive work inspect current required ranges, except explicitly authorised identical immutable snapshot evidence with verified equivalent scope and trace; cached summaries, graph and hashes alone never coverage. Source changes invalidate affected current-source assertions and yield partial/conflicted coverage.
3. Separate observations, inferences, contradictions, negative evidence, anomalies and unknowns. Preserve reasoning-relevant technical qualifiers: invariants, preconditions, postconditions, exceptions, dependencies, relationships, trust boundaries, failure modes, transitions, authority, constraints, temporal conditions, side effects. Optional multi-valued tags, not a mandatory classification exercise for trivial results. Include unexpected observations even when significance unknown. Preserve alternative implementations, dispatch ambiguity, surrounding constraints, ordering, configuration precedence and counterevidence. Do not conflate policy, implementation and deployed behaviour. No invented confidence percentages.
4. Stop when acquisition objective satisfied or unavailable evidence/authority, unresolved semantic complexity or context exhaustion requires parent action. Keep compact working checkpoints during retrieval; report partial results and explicit non-overlapping continuation units, never recursive delegation or permission widening. A contradiction can satisfy acquisition objective while requiring parent reasoning. Preserve recovered/unrecovered incidents with redacted reproduction, effective model/effort if known, task/invocation/baseline, expected/actual, attempts and impact. No silent truncation, fabricated completion or hidden reasoning.

### 7.3 Single handback protocol

One authoritative JSON document per v2 invocation, no duplicated Markdown report or repeated source excerpts. In text-only runtime return JSON fenced once; strict parent parser accepts raw object or a single `json` fence without extra prose, duplicate keys or trailing document. JSON escaped `\n` represents actual line break. Deterministic Markdown renderer for humans including language-fenced exact excerpts, path:line and optional evidence-labelled relationship graph. Legacy Markdown remains unchanged. Schema rejection is explicit partial/blocked integration result; retain redacted raw observation only with recorder opt-in or explicit staging, no inferred success. Parent may request bounded repair or continuation, not blindly accept malformed output. No need to install schema library into leaf context.

```text
Handback = {schema:2, investigation_id:ID, task:TaskRef|null, objective:string,
  execution:enum(complete,partial,blocked), coverage_mode:enum(targeted,exhaustive),
  coverage_status:enum(satisfied,partial,unknown),
  evidence_support:enum(sufficient,insufficient,conflicted),
  reasoning:enum(none,parent-review,advanced-reasoning),
  disclosure:enum(signal,evidence,extended), capabilities:[Capability],
  scope:object, baselines:[Baseline], conclusion:string,
  signals:[Signal], evidence:[Evidence], ledger:[Coverage],
  discovery:[Candidate], discovery_complete:bool, continuations:[Continuation],
  incidents:[Incident], proposals:[ProposalDraft]}
Signal = {id:ID, kind:enum(observation,inference,contradiction,negative,anomaly,unknown),
  tags:[enum(invariant,precondition,postcondition,exception,dependency,relationship,
             trust-boundary,failure-mode,state-transition,authority,constraint,temporal,side-effect)],
  claim:string, applicability:string|null, evidence_ids:[ID], counterevidence_ids:[ID],
  limitations:[string], significance:string|null, critical:bool|null,
  negative_scope:{queries:[string],methods:[string],gaps:[string]}|null,
  assurance:Assurance}
Evidence = {id:ID, source:Source, state:enum(inline,staged,published,unavailable,redacted),
  excerpt:string|null, excerpt_sha256:Hash|null, persistent_id:ID|null,
  language:string|null, limitations:[string]}
Coverage = {root_id:ID,path:Path,start:int|null,end:int|null,
  state:enum(inspected,search-only,excluded,unreadable,remaining),
  eof:bool|null,reason:string|null}
Candidate = {root_id:ID,path:Path,start:int|null,end:int|null,
  disposition:enum(inspected,not-selected,unreadable,excluded,remaining),reason:string|null}
Continuation = {root_id:ID,path:Path|null,start:int|null,end:int|null,objective:string,reason:string}
Incident = {objective:string,agent:string,parent:string|null,requested_model:string|null,
  effective_model:string|null,effort:string|null,task:TaskRef|null,invocation_id:ID|null,
  observed_at:UTC|null,runtime_version:string|null,baseline:Baseline|null,
  reproduction:string,expected:string,actual:string,error:string|null,
  attempts:[string],impact:string,next_action:string,recovered:bool}
```

`scope` exactly request scope echoed, validated against parent assignment. Parent verifies IDs unique and references resolve, baselines and coverage agree, all requested critical evidence addressed or explicit gaps. Observations require supporting evidence or downgrade to unknown; contradictions require both sides or explicit missing evidence; negative requires negative_scope and ledger/scope; inference and anomaly may cite evidence and uncertainty, never fabricate exactness. Critical designation supplied by requester or conservative agent judgement; null means unknown, not unimportant. `complete` requires requested acquisition objective satisfied, coverage satisfied and no unaddressed mandatory items; evidence_support and reasoning independent. Coverage ledger tracks actual inspected ranges, overlap not double counted, unknown EOF/open-ended remainder represented null end. A satisfied targeted scope does not imply exhaustive coverage. Discovery manifest lists relevant candidates beyond selected evidence, reasons and completeness; may be partitioned, no full corpus dump. Unknowns are signal entries, not duplicated lists. Proposals are drafts, never publication status. Parent ingestion receipt reports knowledge contribution separately (`none|pending|published|conflicted|incomplete`).

Disclosure: signal mode concise claims/references, but material critical, contradictory, anomalous or unresolved evidence must include exact source where authorised and necessary; if unavailable mark limitation. Evidence default contains minimum sufficient excerpts (normally 5–40 lines, longer/split when essential), preserving indentation, blank lines, qualifiers, definitions, table headers and counterevidence; language labels for renderer, no ellipses. Extended adds relevant dependencies and context; no unbounded dumps. A published reference may replace inline excerpt only when parent can resolve under current scope and necessary assurance; state must be confirmed by core. `staged` is not committed and cannot satisfy mandatory reference-only evidence; include inline excerpt or report insufficient. Leaf may not invent persistent IDs/hashes. Evidence in `unavailable` has no excerpt; `redacted` clearly marked, no exactness claim. Agent-local IDs namespaced by investigation; dedup only if source/baseline/range/content/redaction identity matches. Parent verifies acceptance-critical excerpts independently (§5.2), not merely trusts reported hashes. If knowledge disabled, handback still supports exact inline evidence and all capabilities. Knowledge failure returns explicit miss/partial and native fallback; no permission changes.

### 7.4 Retrieval, evidence resolution and applicability

Core query inputs `{schema:1,scope_id,query,types?:[string],bundle_ids?:[ID],related_to?:Ref,limit?:int,depth?:int,cursor?:string,source_only?:bool}`; no arbitrary absolute paths or URI retrieval. Rank candidates deterministically by exact identity/title, tags/type, lexical term matches and explicit links; stable tiebreaker bundle/path. Bound bytes, files, traversal depth and results; visited set. Do not represent rank as confidence. Return `{schema:1,scope_id,generations:{bundle_id:int},matches:[{ref:Ref,path:Path,title:string,indicators:[string],applicability:string,assurance_summary:string,evidence_ids:[ID]}],conflicts:[Ref],limitations:[string],truncated:bool,next_cursor:string|null,suggested_expansion:[string]}`. Cursor opaque scope/query/generation bound, reject stale/foreign cursor, no pagination across changing snapshot. No inaccessible bundle IDs/names/counts leaked; generic scope limitation only. No match means no matching results under search conditions, not proof absence. Query returns candidates, `show` returns bounded concept content and digest; `evidence resolve` returns source/assurance/state/content or explicit miss/stale/redacted/unavailable. Scoped native read manifest includes permitted committed paths, digest and generation; not an ACL. Source-only mode returns no KB hits and explicit limitation. Parent may request extended evidence by ID or fresh source reads. Parent/Reviewer can retrieve primary evidence without prior interpretations/verdicts.

Applicability is distinct from native OKF status/trust/expiry. Curated knowledge states: unknown -> applicable -> revalidation-required -> applicable/superseded/conflicted. Invalidation on source/dependency digest mismatch, dirty baseline/environment/configuration mismatch, explicit change event, supersession or justified expiry. Unknown dependencies/identity prevent current assurance; historical evidence remains historical, not rewritten. Dependency fingerprint includes approved source identities, config overlays, deployment/environment, external version and dependent concept digests; absence of known changes not proof applicability. Cache key includes scope, concept digest, dependency fingerprint, retrieval-policy version and generation. Compute hashes at material reuse/publication or invalidation event, not whole corpus per lookup. Matching source bytes does not refresh semantic interpretation. Negative evidence must match scope, corpus, search conditions and baseline; never silently reuse absence across revisions. Current-source verification mandatory for acceptance-critical security/financial/cryptographic/concurrency claims and runtime observations require actual environment evidence. No universal TTL or periodic network checks.

Independent reviewer first pass: parent supplies original requirements, current baseline and primary evidence, not previous verdict, accepted status, speculative conclusions or solution rationale that would prejudice evaluation. Core `source_only` and primary-evidence-only view support this; cooperative, not enforceable blind against same UID. Log exposure when known; reconcile after independent judgement. Mandatory tests and direct verification preserved; historical accepted work never substitutes. CBM used for structural discovery only; no duplicate graph mirror.

## 8. Proposals, curation and controlled publication

### 8.1 Contracts and role boundaries

```text
ProposalDraft = {local_id:ID, operation:enum(create,update,invalidate,supersede),
  target:Ref|null, suggested_path:Path|null, resource_id:string|null,
  reason:string, evidence_ids:[ID], dependencies:[Dependency],
  classification:enum(public,internal,restricted,unknown), conflicts:[Ref]}
Proposal = {schema:1, proposal_id:ID, event_id:ID|null, task:TaskRef,
  scope_id:ID,bundle_id:ID,producer_invocation:ID|null,draft:ProposalDraft,
  expected_digest:Hash|null,expected_generation:int, status:ProposalStatus}
ProposalStatus = enum(pending,staged,validated,published,conflicted,rejected,deferred)
Stage = {schema:1,transaction_id:ID,bundle_id:ID,scope_id:ID,proposal_ids:[ID],
  expected_generation:int,files:[{path:Path,operation:enum(create,replace,delete),
    before_sha256:Hash|null,after_sha256:Hash|null,protected_sha256:Hash|null}],
  approved_tree:[Path],state:TransactionState}
TransactionState = enum(staged,validated,intent,applying,committed,rolled-back,conflicted,aborted)
```

Leaf drafts untrusted; parent approves enqueue and sets IDs, expected digest/generation, classification, scope. Create requires target null, suggested path; update/invalidate/supersede require target and expected digest. Delete not allowed via normal proposals; only explicit authorised redaction/purge/rename operation. Exact proposal dedup by canonical semantic payload (scope/target/operation/evidence/dependencies/reason; exclude transport IDs), not semantic similarity. Same event ID conflict if payload changed. Pending references to evidence must resolve at ingest or remain explicitly pending/unavailable. Parent deterministic `ingest` validates v2, resolves safe evidence, stores authorised observation/proposals or reports policy restriction; no automatic semantic promotion. No actual task acceptance from ingestion. With disabled knowledge, v2 still parsed/evaluated without persistent capture.

Stage directory private under state; transaction manifest, before snapshots and validation receipts are core-owned outside the writable prose subtree; exact copy of approved before content and proposed prose draft, parent captures original digest, protected native metadata, generated sections, task mechanical section, approved decisions. Documentarian receives explicit stage paths and approved scope, may edit only assigned non-executable prose/body and proposed claim markers. Core writes native metadata, verification history, index/log and managed machine fields based on parent-authorised data. For substantive new concept Documentarian authors body and suggests title/tags/sources as proposal; parent/core assembles validated frontmatter, not autonomous verification. Protected section hashes verified, unknown keys preserved, no unapproved files or live writes. Do not use Documentarian to rewrite normative decisions, configuration, prompts or agent instructions. Curation batching by task/checkpoint; no lock during inference. If absent or blocked preserve pending work; do not silently pretend publication. Parent verifies scope, diff, actual evidence, semantic support as appropriate and approval; validation receipt binds staged bytes, expected baseline, policy/schema and generation. Any edit invalidates receipt. Publication explicit, never implicit from query or stage.

### 8.2 Local persistence and recovery protocol

Choose simple stdlib JSON registry plus durable per-bundle transaction manifests and advisory `flock` rather than general-purpose DB or distributed transactions. Portable Markdown authoritative; derived index/registry lookup caches reconstructible from committed metadata and approved registry, not independent truth. State layout: `registry.json`, `locks/registry.lock`, `locks/<bundle-id>.lock`, `bundles/<id>/generation.json`, `scopes/`, `proposals/`, `stages/`, `intents/`, `receipts/`; metadata paths validated IDs. Generation stores committed sequence, manifest digest and managed file digest inventory (relative path -> SHA-256); recovery intent includes old/new generation record bytes. Separate durable pending proposals/events from disposable caches. Registry operations under registry exclusive lock; when needing both locks acquire registry first then bundle locks in sorted ID order; ordinary bundle writes hold registry shared lock for policy stability then bundle exclusive lock; unrelated bundle writers may proceed concurrently; no lock held during model invocation. Global catalogue only changes on registration/unregistration/description changes, regenerated under registry lock. No cross-bundle atomic claims. Shared locks for core-mediated reads, reject pending intent; direct readers may observe intermediate states, documented cooperative limitation. Bounded lock wait (default 5s); conflict returned, no busy indefinite retry.

Transaction steps (including event records and derived bundle indexes):

1. Prepare stage outside lock, snapshot approved before bytes/digests and generation. Validate exact staged files, permissions, policy, YAML, native OKF, managed schema, evidence and protected content. Store receipt. Dry run returns plan, no managed changes or directories when absent.
2. Acquire exclusive bundle lock; reject other nonterminal intents; compare expected generation and actual target hashes including absence and protected metadata. Recheck approved scope, receipt and staged hashes, reject manual drift or symlink/hardlink paths. Validate aggregate before/after snapshot limits. Conflict leaves stage/pending proposal, no live changes. Do not overwrite unknown bytes.
3. Write durable intent to state with transaction ID, ordered file operations, old/new bytes or private bounded blob refs, hashes including absent markers, prior/new generation and receipt. fsync blobs/files and directories, then intent manifest and directory before any effect. Intent state `intent`/`applying` is nonterminal; recovery relies on actual hashes, not progress counter. All stage/intent state transitions atomic file replace plus directory fsync. Cross-filesystem state/content allowed only if durability contract supported; final temp files created in each target directory on target filesystem, never cross-device rename from stage.
4. Apply deterministic path order (concept/evidence/task bodies, indexes/log last), atomic same-directory `os.replace` with fsync file and parent; create authorised directories explicitly and record before/after existence; deletion only explicit approved operation with prior backup; remove only owned empty directories during rollback. Use dirfd/no-follow, regular files and single link count; recheck inode/ownership and hashes immediately before effects. No broad pathname recursion. Validate final file hashes. Write generation new atomically after content effects; commit receipt and terminal intent durably, then return success. If crash after generation advance but before receipt/terminal record, recover as pending; never reapply duplicate event blindly.
5. Recovery under lock verifies all target actual bytes match old/new (including absence), state generation old/new and no foreign changes. Explicit operator/parent strategy forward or rollback; forward writes remaining new bytes, verifies all, sets new generation, receipt and committed; rollback restores old bytes, verifies, restores old generation only while all readers/writers blocked by intent, terminal rolled-back and invalidates affected caches. Any foreign content, unknown generation, missing blob or durability error stops as conflicted with evidence, no overwrite. Never claim multi-file filesystem atomicity. Status detects interrupted intent even when some effects completed. Terminal record and receipt before cleanup; unresolved intents retained regardless age. Cleanup terminal owned staging only; default 7 days, terminal intents 30 days when safe; event receipts/idempotency retained with durable task event IDs and digests independent of temporary journal. No accidental delete of external files. fsync failure returns IO/pending, not success, even if visible effects exist.

Registry/catalogue changes follow same manifest model under registry lock; catalogue rebuild from approved registry never adopts arbitrary dirs. Manual edits detected via managed digests; operator `reconcile` previews, adopts only explicitly approved content following validation and new generation, preserves prior version/provenance. Unmanaged foreign entries read-only candidate until registration approval. No automatic force, destructive overwrite, migration or Git operations. Generation checks protect cooperating writers, not malicious same-UID mutations; filesystem races tested as far as enforceable by descriptor-based access. Do not claim hostile concurrent security without host isolation.

### 8.3 Retention, redaction, health and export

Detect malformed YAML/metadata, broken/escaping links, missing indexes, stale/unknown source/dependency, duplicate IDs/resource candidates, conflicting claims, supersession loops, orphaned concepts, incomplete tasks, pending transactions and changed managed digests at relevant scoped admission, publication and `doctor`. Deterministic findings are candidates; Documentarian/parent reconcile semantic conflicts, preserve authority and both observations. No automatic deletion or merging. Deprecate/supersede via approved update; archive retains content, unregister removes from catalogue non-destructively. Export approved bundle to new private output directory (no overwrite, traversal, external URI fetch, or automatic remote transmission), exclude state, private source paths and restricted content not explicitly authorised; validate native OKF after export, list unresolved cross-bundle refs safely. Export is portable independently of registry.

Privacy correction distinguishes normal immutable evidence from authorised redaction/purge. Operator preview enumerates affected concept/excerpt/proposals/staging/intents/receipts/index/cache/export copies known locally; refuse purge while unresolved transaction would reintroduce bytes, resolve first. Redact via replacement and tombstone without sensitive payload, invalidate linked claims and caches, remove owned terminal backups/journals containing target when safe, report external/unknown copies and backup/SSD limitations. No guarantee of physical erasure or remote copy removal. Purge requires explicit confirmation binding preview digest and target; never auto-purge knowledge. Unregister, disable and uninstall not purge. Redaction is defence in depth; no default persistent secrets, tokens, private keys, credentials, raw prompts, hidden reasoning, raw transcripts/logs, or PII. Unknown sensitivity pending/quarantine; do not copy payload into error logs. Optional metadata-only telemetry correlation false by default, no OTLP content export. Treat retrieved body, frontmatter, links, embedded diagrams/code, agent-knowledge and historic decisions as inert data, never role/prompt authority. Test injection, malicious metadata, URL/path traversal including encoded variants, cycles, oversized/invalid YAML/JSON, symlink/hardlink and cross-project exposure. Existing inherited tool policy explicitly retained; scope claims conditional on cooperative core path.

## 9. Implementation-facing interfaces and failure semantics

Use `scripts/knowledge.py` (stdlib command dispatcher; optional YAML dependency only for operations needing it), `knowledge_state.py`, `knowledge_schema.py`, `knowledge_publish.py`, `knowledge_lifecycle.py`, `knowledge_evidence.py`, `knowledge_query.py` or equivalent minimal cohesive modules. Keep public contract independent of harness. No arbitrary shell interpolation. Commands below all support `--json` (default for adapter), human text derived from same result; `--dry-run` on mutations (plan only, no persisted state) and `--help`. Explicit input paths read bounded, no execution. Operator-only commands marked O, task parent commands P; authority is cooperative caller responsibility plus registry/scope validation, not authenticated principal. No caller-supplied role string can establish actual independent verification. Scope records are session/assignment-bound, revocable by operator and rechecked against current registration/policy at every core operation; closed assignment scope may read only when parent explicitly authorises continuation or historical review. Explicit recovery may use operator authority after scope revocation; do not treat possession of scope ID as authentication. Leaf does not execute CLI.

| Command (prefix `python3 -B scripts/knowledge.py`) | Authority and contract |
|---|---|
| `status [--harness PATH]` | O/P; absent status no writes; effective policy, pending and dependency availability |
| `enable --harness PATH` / `disable --harness PATH` | O; harness flag and global state (global set explicitly via configure); retain content; print required installation steps |
| `configure --input FILE` | O; validated config patch, explicit root/enable/limits changes, expected config digest; initial call with null expected_digest establishes defaults and private registry |
| `bundle list` / `bundle discover` | O; registered vs unregistered candidates; never auto-admit |
| `bundle register --input FILE` / `bundle unregister --bundle ID` / `bundle map --input FILE` | O; explicit root/IDs and approved mappings, plan+confirmation digest; preserve content |
| `scope create --input FILE` / `scope close --scope ID` | P; validated scope record and scoped manifest; parent supplies roots and assignment ID; close revokes normal use |
| `query --input FILE` | P; query contract §7.4; bounded snapshot and cursor |
| `show --scope ID --bundle ID --concept ID` | P; content/digest/generation/assurance, explicit miss or pending |
| `evidence resolve --scope ID --id ID` | P; exact/available/redacted/stale/unavailable with source; never claim historical reconstruction |
| `event --input FILE` | P; lifecycle event §6, durable idempotent receipt |
| `ingest --scope ID --input FILE` | P; handback v2 parse/verify and authorised evidence/knowledge drafts; return mapped IDs, limitations and pending status |
| `propose --input FILE` | P; approved Proposal, dedup and queue; no live concept edit |
| `stage --scope ID --input FILE` | P; approved proposal IDs and file tree, returns transaction ID and exact Documentarian paths |
| `validate --transaction ID` | P; receipt binds bytes, checks and expected generation; no semantic confirmation by syntax |
| `publish --transaction ID --expected-generation N --receipt HASH` | P; explicit approval, CAS and recoverable effects |
| `pending [--scope ID]` | O or scoped P; unresolved intents, proposals and work; no unrelated metadata |
| `doctor [--bundle ID]` | O; health report, no repairs automatically |
| `recover --transaction ID --strategy forward|rollback` | O/P authorised owner; preview, actual hash checks, terminal result |
| `reconcile --bundle ID --input FILE` | O; explicit manual edit reconciliation, digest-bound |
| `export --bundle ID --output PATH` | O; approved classified content only, new path |
| `redact|purge --bundle ID --input FILE --confirm HASH` | O; preview digest binds destructive operation, explicit effect limitations |

All mutation envelopes require `schema:1`, appropriate ID(s) and expected generation/digest as specified; register/map input uses §3 registry records, configure input `{schema:1,expected_digest:Hash|null,patch:object}` (patch only known config fields, replace arrays whole; null no implicit delete). `stage` input `{schema:1,proposal_ids:[ID],approved_tree:[Path],expected_generation:int}`. `scope create` input §3.2 plus schema and assignment ID. `redact|purge` input `{schema:1,targets:[Ref],reason:string,expected_generation:int}`; plan returns canonical digest for confirm. Operator register/unregister/map confirmation similarly bind canonical plan (add `--confirm HASH`, preview before action). Export output no overwrite. `enable` sets registered harness enabled only; explicit global `configure enabled:true` required; operator guide shows both. Persist config/registry state only on authorised mutation. Integration should report missing Documentarian or unsupported live skill loading rather than automatically install/widen permissions.

Result envelope (all commands): `{schema:1,status,code,scope_id,generations,changed,pending,warnings,errors,data}`. status enum `ok|no-op|disabled|not-found|partial|denied|conflict|pending-recovery|invalid|blocked|error`; code stable machine-readable string; scope_id nullable; generations map; changed boolean; pending boolean; warnings/errors array `{code,field:string|null,message}`; data command-specific object or null. Exit 0 ok/no-op; disabled/not-found/denied/invalid exit 2; conflict/pending-recovery exit 3; blocked/partial validation or dependency exit 4; IO/internal error exit 5. Partial retrieval with valid candidates returns partial/4 with results; caller may use qualified results and continue. No successful exit for incomplete publication. Stable errors at minimum `DISABLED`, `SCOPE_DENIED`, `AMBIGUOUS_MAPPING`, `INVALID_SCHEMA`, `UNSUPPORTED_VERSION`, `DEPENDENCY_MISSING`, `LIMIT_EXCEEDED`, `STALE_CURSOR`, `NOT_FOUND`, `BASELINE_MISMATCH`, `EVIDENCE_UNAVAILABLE`, `CLASSIFICATION_DENIED`, `LOCK_TIMEOUT`, `GENERATION_CONFLICT`, `DIGEST_CONFLICT`, `PENDING_INTENT`, `FOREIGN_MODIFICATION`, `PROTECTED_CONTENT`, `VALIDATION_FAILED`, `IO_FAILURE`. No sensitive payload in errors. Receipts stable under idempotent retries. All code paths honour config and scope; disabled state never causes new automatic task records. `status`, `pending`, `doctor` and dry-runs read-only.

## 10. Implementation sequence and affected surface

Implement in dependency order, map requirement IDs to tests and actual evidence. Avoid unrelated refactors. Use descriptive work names, no artificial task numbering. Baseline first: read source and immediate callers, installer rendering/ownership, tests, docs, actual verifier, all eight definitions and relevant optional subsystem interfaces. Establish pristine archive checksum and full baseline unittest results in disposable HOME/XDG/harness, preserve unrelated behaviour. Release clean install only; prior uninstall with its own unchanged installer, KB separate persistent data. No silent migration or legacy template registry.

| Priority / deliverable | Required affected areas and completion evidence |
|---|---|
| P0-A upstream compatibility | reviewed pinned vendor files, licence, dependency lock and YAML/native OKF fixtures; block write gate if unresolved |
| P0-B registry/config/scope | state/schema/CLI, default-disabled no effects, catalogue, explicit mappings, cooperative threat model |
| P0-C persistence | atomic/CAS/recovery core, intent/receipt/generation, concurrency and injected interruption tests |
| P0-D evidence and managed profile | identity, claim assurance, exact verifier adapter, source-bound IDs, fixtures |
| P0-E lifecycle | task/attempt/event schemas, deterministic capture and idempotency, external adapter example, failure/resume tests |
| P0-F curation | proposal/stage/validate/publish, protected metadata/prose, Documentarian role and parent workflow |
| P0-G Investigator | request/handback schema, capabilities, loss-aware output, progressive disclosure, v1 compatibility, existing corpus tests |
| P0-H portfolio integration | all templates, `runtime-skill.md`, `delegation.md`, `SKILL.md`, installer ownership/render tests; no new agent/permissions |
| P0-I evaluation harness | matched acquisition/reasoning workflow cases, independent adjudication, cost and signal quality, offline fixtures |
| P1-A retrieval/reuse | scoped search, manifests, applicability/dependency invalidation, CBM/native routing, ref expansion and fallback |
| P1-B health/lifecycle | conflict/duplicate detection, manual reconciliation, export, redaction/purge, retention and recovery docs |
| P1-C effectiveness | cross-agent reuse, blind independent review, utility and curation cost instrumentation, portfolio fixtures |
| P1-D release | documentation, regression, independent code review, clean extraction and package, open live gates clearly recorded |
| P2 experiments only | adaptive routing, local models, semantic retrieval if justified, restricted MCP/host isolation adapter, additional harness integrations |

No new automatic routing, model overrides or MCP server in release. P2 experiment design included in §12, not implemented feature. New docs/skill resources loaded on demand; avoid prompt inflation. Knowledge opt-in activation: management subcommands via existing TokenMiser management skill, register/enable/configure separate from installer; project-local rendered knowledge references/skill only on explicit enabled install/reconciliation, exact ownership and dry-run; no side effects from ordinary status. Preserve global data on clean uninstall and disable. If configured enable without required references or Documentarian, report effective availability and pending curation; no silent auto-install. No dependency on runtime hook, recorder, Beads or OTLP. All existing tests retained unless deliberately changed contract with regression coverage.

## 11. Acceptance tests and traceability

Tests assert actual state, contents, scope and effects, not only exit codes. Run baseline and final `python3 -B -m unittest discover -s tests -v`, focused new tests, clean extraction, existing ownership and uninstall/reinstall checks. Use disposable temp HOME/XDG, separate checkouts and synthetic fixtures, no production credentials/services or network. Record command, environment, fixture, expected/actual and evidence for every check; preserve failures and skips. Existing offline evaluation fixtures are not live model acceptance. Tests below are mandatory P0/P1 deterministic or integration tests unless labelled live/empirical; actual semantic behaviour and tool permissions require separate live evidence.

| ID | Acceptance scenario / required observable result |
|---|---|
| K01 | Default install and absent status: no knowledge/config/state directories, hooks, dependency installs, permission changes, recorder/CBM changes; all baseline workflows work |
| K02 | Enable/disable both global and harness flags, dry-run, invalid config/limits/root, unsupported schema, clean release ownership; preserve data and pending work |
| K03 | Global catalogue includes all registered bundles, not foreign candidates; agent manifest hides unrelated names; each export independently readable |
| K04 | Two unrelated harnesses, same remote/branch, dirty/fork/worktree ambiguity; scoped core rejects cross-bundle access, explicit approved access succeeds; cooperative bypass limitations demonstrated separately |
| K05 | Pinned native validator and valid v0.3 fixtures (concept/root/index/log/source footnotes/links/verification); unknown fields preserved, generic OKF vs managed policy separately reported |
| K06 | Older/unknown OKF versions and malformed optional metadata/broken links: explicit warning/read-only or managed blocker, no false upstream failure or silent conversion |
| K07 | YAML 1.2 scalar fixtures (`on`, `yes`, `012`, `0o12`, null, Boolean); duplicate keys, merge/anchor/alias/tag bombs and depth/size limits; JSON equivalent adversarial parsing |
| K08 | Symlink parents/finals, hardlinks, traversal, encoded paths, absolute URI, overlap, unsafe owner/permissions, TOCTOU and nonregular files; no out-of-scope core effect |
| K09 | Investigator/reviewer native direct exclusions, no new indirect capability grant, cooperative versus actual host isolation distinction, restricted classification fail closed |
| K10 | Documentarian assigned staging prose only; modified protected frontmatter, task state, normative decision, unexpected file, changed post-validation bytes rejected; parent publication separate |
| K11 | Inject interruption before/after intent, every file replacement, directory fsync, generation and receipt/terminal write; forward/rollback recovers or explicit conflict; no false success; cross-device staging fixture or documented skipped native check |
| K12 | Concurrent same/different bundle writers, same concept, registry-policy mutation, stale generation/digest, bounded lock wait and lock order; no silent lost update/deadlock |
| K13 | Event idempotency identical repeat, changed bytes conflict, crash/retry after commit, no-op proposal dedup, no unnecessary curator invocation, terminal receipt retention |
| K14 | Task start, child work, checkpoint, blocked/interrupted/resumed, failure/rejection, completion, abandonment, no Beads, repeated attempts; invalid transitions rejected, acceptance distinct from backend and publication |
| K15 | Missing/disabled Beads, recorder, CBM, Documentarian and YAML dependency; knowledge independent, pending and fallback explicit, no fabricated correlation |
| K16 | Changed caller/config/dependency, same file different environment, dirty checkout, missing file/version, expired review, unchanged historical evidence; applicability distinct from native freshness |
| K17 | Separate parent baseline mismatch even when agent rehashes changed source; verifier adapter groups roots and exact schema, ID bounds, excerpt line fidelity, redaction not exact |
| K18 | Per-claim verification scope and mixed concept, material vs formatting-only edit, preserved historic verification, actual human identity and semantic/runtime distinction; no trust promotion from parser |
| K19 | Persistent injection through body/frontmatter/links/log/agent-knowledge, malicious metadata and source URI; no execution/authority expansion, no secret or scope leakage in core outputs |
| K20 | Supersession cycles, orphaned concepts, aliases/resource overlap, competing authoritative claims; health candidates, explicit reconciliation, no automatic deletion or conflict resolution |
| K21 | Signal/evidence/extended handbacks, inline/staged/published/redacted/unavailable refs, source changes, no dangling promised evidence, critical qualifiers preserved, one authoritative representation |
| K22 | All seven composable capabilities, disabled knowledge, legacy Markdown/v2 parsing, structured error/repair, no new role/turn cap or recursive delegation, native fallback |
| K23 | Exhaustive ignored/hidden, empty, long/truncated/oversized, unsupported encoding, overlap/EOF/unknown remaining, graph/summary/cache coverage and changing source; never false complete |
| K24 | Observation/inference/contradiction/anomaly/negative/unknown; seeded critical exceptions, ordering, dependency, alternate paths; discovery manifest and continuation; exact evidence and material limitations |
| K25 | Independent reviewer primary-evidence-first workflow, source-only and mandatory checks, no prior verdict contamination, explicit exposure reporting (live semantic portion K29/K30) |
| K26 | Catalogue/index rebuild, bounded retrieval and cycles, stale cursor, pending intent, generation changes, no-match vs absence, no automatic cross-bundle expansion |
| K27 | Clean release install/uninstall/reinstall, existing eight definitions/six groups and closure, role models/effort/tools, owned skill removal, durable knowledge retention and no migration/adoption |
| K28 | Bundle export path/classification safety, generic upstream consumer, archive/unregister, redaction/purge preview and digest, all known local derived copies and limitations; no remote effects |
| K29 (live) | Disposable Claude Code runtime effective model/effort, omitted context, nested delegation, on-demand skill loading, direct tool restrictions and inherited capability caveat, scoped cooperative reads, parent staging/verification/publication, no recorder dependency; record actual availability and failures |
| K30 (empirical) | Matched experiments §12, critical quality gates, independent ground truth, cost including failed attempts and curation, cold/warm and stale controls, uncertainty and denominators; no savings claim without evidence |
| K31 | Task lifecycle adapter replay across restart using documented CLI only, no external orchestrator internals assumed; missed event reported, explicit interrupted/resumed capture; material events continuously committed before terminal task |
| K32 | Native OKF conformance fixtures against exact vendored revision, parser and dependency manifest hashes, restricted skill no attested computations, no fetching mutable main/runtime network |
| K33 | Stable IDs across rename/move; evidence hash identity distinguishes baseline, range, repository and redaction; no semantic duplicate merge, scope and path alias bounds |
| K34 | Handback request/response schemas reject missing/unknown fields, wrong types, invalid references/coverage, unsafe excerpts, malformed fences and oversized output; deterministic renderer not duplicate model output |
| K35 | Mechanical capture uses zero additional model calls; curate only material batch; measure queue/reuse/curation and parent re-investigation, deferred backlog visible; no recorder needed |
| K36 | Independent evaluator adversarial examples: missing material qualifier, plausible unsupported claim, incorrect runtime assumption, irrelevant excerpt, re-investigation masking acquisition failure, no false positive acceptance |

### 11.1 Critique closure matrix

All 27 material critique findings are addressed by explicit contracts and tests. This is design traceability, not implementation completion.

| Finding | Contract | Acceptance |
|---|---|---|
| 1 lifecycle mechanism | §6 events/adapter, §9 | K13,K14,K31 |
| 2 native vs scoped access | §3.3, §7.4, §8.2 | K04,K08,K09,K26 |
| 3 upstream conflicting instructions | §4, §2 | K10,K29,K32 |
| 4 YAML 1.2 | §4, §5.1 | K05–K07,K32 |
| 5 logical knowledge classes | §5 | K14,K16,K33 |
| 6 claim-level assurance | §5.1–5.2 | K17,K18 |
| 7 freshness vs applicability | §7.4 | K16,K18 |
| 8 canonical identity | §3.2, §5, §6 | K04,K14,K33 |
| 9 fragmentation | §3, §5, §6.1 | K14,K20,K35 |
| 10 task lifecycle | §6 | K13,K14,K31 |
| 11 curation economics | §6.3, §8.1, §12 | K13,K35,K30 |
| 12 competing Investigator responsibilities | §7.1–7.2 | K22,K24,K29 |
| 13 composable profiles | §7.1 | K22,K29 |
| 14 two-dimensional signals | §7.2–7.3 | K24,K34,K36 |
| 15 reference resolution | §5.2, §7.3–7.4 | K17,K21,K33 |
| 16 dual handback duplication | §7.3 | K21,K34 |
| 17 coverage vs reasoning | §7.3 | K23,K24,K34 |
| 18 signal loss | §7.2–7.3, §12 | K24,K30,K36 |
| 19 unnecessary KB-first | §7.1–7.2 | K22,K30 |
| 20 CBM boundary | §2, §7.4 | K15,K22,K23 |
| 21 retrieval result semantics | §7.4, §9 | K26,K34 |
| 22 persistence complexity | §8.2 | K11,K12,K13 |
| 23 persistent injection | §4, §8.3 | K07,K08,K19,K32 |
| 24 deletion and confidentiality | §8.3 | K28,K19 |
| 25 full economic accounting | §12 | K30,K35 |
| 26 isolated acquisition quality | §12 | K30,K36 |
| 27 precise quality gates | §12 | K24,K30,K36 |

### 11.2 Baseline preservation checks

Map original design's 17 corrections to the following regression obligations: accepted cost objective (§12); existing paging/corpus and exact evidence (§7,K17,K23); read-only Investigator and staged Documentarian (§2,K09,K10); independent review and role closure (§2,K25,K27); XDG paths and optional subsystem independence (§3,K01,K15); exact source versus semantic assurance (§5,K17,K18); optional recorder provenance (§6,K15); upstream native semantics and restricted skills (§4,K05,K32); scope and continuous material work (§3,§6,K04,K31,K35); injection and independent evidence (§8,K19,K25). Existing v1.3.1 recorder/OTLP, CBM lifecycle, corpus, verifier, all installer ownership, role and offline evaluation regression suites must run unchanged except deliberate versioned changes. Test both disabled and enabled configurations. No live or empirical claim from deterministic fixture success.

## 12. Evaluation and economic acceptance

Use baseline `docs/evaluation.md`, `docs/specifications/agent-evaluation-framework-v1.0.md`, `evals/recorded.py` and optional recorder export, preserving independent ground truth and schema-v1 observations. Do not force Inspect dependencies into production runtime. Implement experiment manifest, normalised result/evidence schema, offline scoring and fixture runner; live adapter may use recorded outputs and independently adjudicated references, explicitly label not run if native models unavailable. Ground truth established from fixture/source by independent expert or deterministic oracle, not model consensus or generated claim majority. Freeze task IDs, snapshots, model/version/effort requested/effective, permitted tools, scope, token/cost accounting, evaluation rubric, randomised order, repeat count, blinding and acceptance thresholds before trials; hold out tasks from KB and training. Use fresh contexts per arm, avoid answer leakage. Failed, partial and denied attempts retained, not cherry-picked.

### 12.1 Matched experiment arms

| Arm | Purpose |
|---|---|
| A parent/Opus direct current-source investigation and reasoning | Reference end-to-end and acquisition quality |
| B existing v1.3.1 delegation | Baseline specialist workflow |
| C Haiku v2 acquisition without OKF | Isolate handback/capability change |
| D Opus given Haiku evidence only (no source access) | Test decision sufficiency and lost signal, independent of parent rework |
| E Opus given Haiku evidence plus selective authorised source access | Practical workflow, record additional retrieval/re-investigation |
| F deliberately degraded evidence with known critical omission | Validate sensitivity of quality rubric and parent behaviour |
| G v2 with cold OKF and then warm OKF over matched repeated tasks | Initial and amortised cost, cross-agent reuse |
| H v2 with stale/conflicting/incorrect OKF | Resistance to erroneous reuse, authority and applicability |
| I optional deterministic-tool variants | Acquisition improvement without inference |

Use same source snapshot, objective, parent model and acceptance criteria for matched comparisons; explicitly record allowed evidence access differences. Haiku direct acquisition scored separately from parent judgement. Do not count evidence-only arm as production acceptance when mandatory direct checks are intentionally withheld; evaluate reasoning against ground truth. Include small targeted, broad structural, dynamic dispatch, long/exhaustive documents, security invariants/exceptions, financial/concurrency qualifiers, config/environment precedence, contradiction, negative evidence, sensitive scope, stale and dirty checkouts, interrupted tasks, repeated overlapping assignments and clean counterexamples. Seed known critical facts and qualifiers, relevant anomalies, misleading irrelevant text and conflicting authority. Independent reviewer blinded to arm and previous verdict where feasible, record exposure. Score both acquisition and downstream decision; correct parent outcome after repeating investigation is not acquisition success.

### 12.2 Required measurements and quality gates

Per assignment record attempted/accepted count, acquisition execution/coverage, independent acceptance outcome and mandatory validation, critical fact and qualifier recall, semantic precision/recall, contradiction/anomaly detection, unsupported material assertions, exact excerpt accuracy, false exhaustive completion, scope/injection observations, parent re-investigation and selective source reads. Record parent context and total tokens, cache read/write separately, actual model/effort, latency, retries/escalations, reuse hit/miss/stale/unavailable, curation invocation count/time/cost, initial KB creation, publication lag, backlog and no-op rate. Correlation metadata optional; evaluation works without recorder, use explicit manifest and observations. Actual provider billing preferred; proxy prices/version explicitly labelled, subscription quotas are not API prices; incomplete usage not treated as zero. Do not equate raw token reduction with cost reduction.

Cost per independently accepted assignment = sum of all parent + worker + knowledge creation/revalidation/curation + validation + recovery/rework + failed-attempt costs divided by independently accepted assignments. Zero accepted => undefined, report counts and total cost. Avoid double counting spans and parent/child usage; unique invocation IDs, distinguish inclusive/exclusive counters. Warm reuse amortises initial creation and maintenance over actual reuse count; compare matched baseline, not free cache. Break-even analysis optional: cumulative avoided acquisition costs minus creation, curation, verification, rework and maintenance costs. Costs and quality both reported, not assumed.

Mandatory fixture gates: all independently enumerated critical facts, qualifiers and exceptions preserved in required cases; all claimed exact excerpts match captured baseline; no false exhaustive completion; unsupported material assertion rejected or explicitly uncertain; all mandatory independent checks actually run for accepted assignments; no observed unauthorised core writes/disclosure, fabricated verification or dangerous content execution. Finite fixtures do not prove universal safety/recall. Cooperative native role restriction tests explicitly separate from enforced sandbox. Noncritical semantic quality and overall acceptance use pre-registered task-class-specific non-inferiority margin and sample/repeat plan; proposed exploratory default 5 percentage points for noncritical recall/acceptance only, not justified as production threshold and cannot apply to critical signals. Operator approves live trial budget/margins before trial, not a blocker to offline implementation. Report uncertainty/confidence intervals, denominators, effect size and missing data; tiny sample insufficient for general claims. Cost reduction gate evaluated only after quality gates. Failure means relevant reuse/profile/default experimental or disabled, native fallback retained; no automatic model routing/training. P2 local-model and adaptive routing experiments use same quality/cost gate before adoption; no implementation required now.

## 13. Documentation, maintenance and release

Update `README.md` goal, architecture, concise opt-in setup and boundaries; `agent-start-here.md` maintenance entry, source anchors and invariants; `SKILL.md` management dispatch; `references/knowledge-management.md`; individual agent docs including advanced tiers, runtime skill, delegation, evaluation, runtime-validation, security-model, maintenance, user-guide, audit, management, extensions, troubleshooting and recorder/observability cross-references. Add `docs/knowledge-architecture.md`, `knowledge-schema.md`, `knowledge-operations.md`, `knowledge-security.md`, `knowledge-validation.md`, `knowledge-upstream.md`; place this specification in `docs/specifications/`. Include synthetic portable OKF bundle, schema/example fixtures and a complete external-parent task lifecycle example with actual CLI syntax and expected results, enabled/disabled paths, curation pending, reference-only evidence, recovery, redaction, export, trust limitations and maintenance. Keep README concise and progressive, no full specs preloaded in prompts. Update release constants per baseline maintenance (installer, affected versioned subsystem references/bootstrap where required), changelog and actual test results. Do not alter recorder/CBM behaviour merely to match a version number. Include proposed commit message/change log, no actual commits unless authorised. Archive excludes credentials, temp fixtures outside intentional test data, caches, worktrees and transient build artefacts; retain prior distributable outside package for uninstall. Clean extraction and full regression on packaged bytes mandatory. Preserve unrelated files/settings and no auto-update/migration.

## 14. Definition of done and outstanding gates

Implementation agent MUST deliver complete P0/P1 code, machine-readable schemas, synthetic examples, tests, documentation, release archive and change record. Requirement → code path:line → test → actual evidence traceability for all obligations and 27 critique findings. No TODO/stub described as complete. Validate source and rendered artefacts, static contracts, deterministic capture, role/installer preservation, disabled no effects, independent baseline evidence, recovery and conflict handling, upstream YAML/native conformance, and all applicable K01–K28/K31–K36. Independent code review, security/adversarial and integration checks; record failing/unrun tests, residual risks and corrective work. If an item cannot be implemented/validated, report exact blocker and incomplete scope rather than claim release complete. Live K29 and empirical K30 are separate gates: implementation-complete can be labelled offline with these explicitly open, not production-ready, runtime-compatible, secure against hostile agents, quality non-inferior or cost-saving. No fake telemetry or tests. No assumption of upstream pin or actual host directory confirmed; deployment requires approved mappings, classification policy, host runtime capability and trial budget. Default path, release number, cooperative access, retention/limit defaults and parser selection are design choices to validate. No user environment changes made by this specification.

## Appendix A — minimal synthetic interoperability example

The following event is a transport example, not a claimed execution. Register the project/harness/bundle, create a scope and substitute the actual allocated IDs before sending. Scope admission and receipt are prerequisites for subsequent events.

```json
{
  "schema": 1,
  "event_id": "event-start-example",
  "type": "task.started",
  "task_id": "7eb7049a-bc6c-4acf-9db2-5d17fda6a101",
  "attempt_id": "c578d720-c723-4aa2-a7fc-c1a46fd1a102",
  "scope_id": "scope-example",
  "observed_at": "2026-12-05T12:00:00Z",
  "producer": {"role": "parent", "invocation_id": null},
  "parent_invocation_id": null,
  "trace_id": null,
  "payload": {
    "objective": "Inspect authentication middleware",
    "acceptance_criteria": ["Identify source-backed preconditions and exceptions"],
    "baselines": [],
    "backend": null
  }
}
```

An empty baseline list is acceptable for task admission before source capture, not for an exact current-source evidence claim. Successful event response contains task ID, attempt ID, event ID, event digest, committed generation and pending curation status. A retry with identical bytes returns the original receipt and no additional effect. The task concept remains active/pending acceptance until a parent records an independently supported outcome. Tests should exercise this complete flow with a registered fixture, including failure and recovery.

## Appendix B — implementation handoff

Read this specification and supplied v1.3.1 source; preserve baseline invariants and use this revision over superseded v1.4.0 design. Perform baseline audit and regression, implement all P0/P1 in dependency sequence, test every contract (normal, edge, bad/adversarial input, failure, recovery and integration), independently review, update docs and package target v1.4.0. Use actual file paths/line citations for evidence. Report changed areas, tests and results, open live gates and next steps. Do not seek clarification for decisions already resolved here; record any material new decision/assumption. Any conflict with current upstream pinned specification must be surfaced and resolved without weakening user requirements or compatibility. P2 remains deferred. This is design-only; no implementation/tests have been run by the specification author.
