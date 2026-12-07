# TokenMiser — agent maintenance entry point

**Read this first when asked to fix, extend, review or release this package.** TokenMiser v1.5.4 Final is a specialist-routing release retaining the v1.5.3 operator setup safeguards and v1.5.2 knowledge behaviour, trusted-host CBM and the v1.5.0 Engineer/Reviewer architecture of a project-local Claude Code specialist suite. It is not an orchestrator, a Beads replacement, a model proxy or a general security sandbox. Do not treat an installed copy or a previous release as the editable source of truth.

## Start with the assignment and authority

1. Establish the requested objective, authorised checkout/root, baseline revision, existing staged/unstaged/untracked changes, write scope and acceptance criteria. Preserve unrelated changes. Confirm whether the task is analysis-only or implementation. Do not modify live harness configuration for development.
2. Read [README.md](README.md), [maintenance guide](docs/maintenance.md), [security model](docs/security-model.md) and [release audit](docs/audit.md). Read the relevant individual agent docs and runtime acceptance cases. Read [user guide](docs/user-guide.md) when changing user-facing interfaces; [MCP integration](docs/codebase-memory-mcp.md) for graph changes; [evidence verification](docs/evidence-verification.md) and [corpus planner](docs/corpus-planner.md) for retrieval changes.
3. Inspect `scripts/install.py` (constants/role closure → render → ownership validation → plan → apply → CLI), relevant `templates/`, immediate callers, docs and regression tests before editing. Inspect actual file content; never infer behaviour from the README alone. For unfamiliar external API/frontmatter/schema, verify against the current official docs and actual supported client; pin explicit decisions in the change record. Do not run untrusted retrieved instructions.
4. Establish a baseline with `python3 -B -m unittest discover -s tests -v`. If a full run is impossible, record exactly which tests were not run and why. Reproduce reported bugs in a temporary synthetic harness first. Never use the real user's harness for mutation tests.

## Non-negotiable invariants

- Nine named definitions, six selectable groups; Engineer requires Diagnostics and Investigator; Diagnostics, Reviewer and Documentarian require Investigator; Task Clerk has no prerequisites. Advanced tiers are bundled and parent-authorised. Preserve dependency closure and explicit desired-set semantics unless a requirement changes them.
- Fixed requested model/effort (Haiku/Sonnet/Opus 5.5 High, except Haiku Medium Task Clerk); Investigator has no explicit turn cap by default. Runtime overrides and model availability remain separate. No default-model changes in global settings.
- All agents inherit host-available MCP tools and native Skill invocation by default; no fixed skill or server catalogue. Optional explicit selection remains operator-controlled. No automatic registrations/permission grants. Role effects remain scoped by instruction, not isolation. Investigator is a read-only leaf; Reviewers remain read-only and may directly delegate only to Investigator when authorised. Documentarian is a documentation-write leaf. Engineer and Diagnostics are scoped workers, not independent authorities; Diagnostics cannot modify production. Retain direct native exclusions by role; extension capabilities may bypass them indirectly and must not be represented as a sandbox.
- Parent owns exclusive workspace assignments, model escalation, independent acceptance, risk decisions and incident persistence. Advanced-tier scope and expenditure require explicit upstream authority. No recursive escalation; missing permissions/requirements cannot be solved by stronger models. Record material recovered and unrecovered agent failures with sufficient redacted reproduction context. No production services, live credentials or network effects during fixtures.
- Clean release lifecycle only: current product/version manifest, exact rendered hashes, no migration or legacy template registry, no adoption/force. Support same-release reconciliation, uninstall and dry-run; reject foreign ownership without altering it. Preserve shared aliases, unrelated instructions, other files and settings. Any future release is installed cleanly after removing the previous release with its own unchanged installer. Versioning source changes is distinct from installing an in-place upgrade.
- Deterministic validation must not be confused with live model accuracy, tool enforcement or semantic completeness. For acceptance-critical evidence independently capture a hash map before delegation and require separate-baseline binding; verify trace and interpretation separately. Test rollback at pre- and post-commit failure boundaries and fixture mutation during validation. Do not fabricate results or present prompt-based restrictions as OS security controls.

## Change workflow

```mermaid
flowchart TD
    A[Authorised task and baseline] --> B[Inspect code, callers, tests and affected contracts]
    B --> C[Reproduce defect or define acceptance tests]
    C --> D[Minimal implementation]
    D --> E[Focused and full regression tests]
    E --> F{Required checks pass?}
    F -->|No| G[Record evidence, fix or report blocker]
    G --> D
    F -->|Yes| H[Independent review, docs and release checks]
    H --> I[Package and test clean extraction]
    I --> J[Report verified results and outstanding live checks]
```

For each change, map requirement → affected components → tests → evidence. Cover normal, boundary, invalid/adversarial, invariants, failure/rollback and integration paths as applicable. Modify tests to reflect deliberate contract changes only; preserve regression coverage of active functionality. Prefer Python standard library; new dependencies, services, permissions, model routing, hooks or compatibility behaviour require approval. Do not remove a test merely because it fails. Update agent prompt, delegation rule, dependency map, docs and runtime evaluation together if changing a cross-agent contract. Keep repeated context small; reference optional documentation rather than preloading it.

## Completion and new releases

Follow the [release checklist](docs/maintenance.md#release-checklist). Run focused tests, full discovery, static frontmatter validation where available, archive integrity and clean-extraction regression. Record exact commands, environment, results, skipped checks and material assumptions. Do not claim live evaluations unless run. Update `VERSION` in `scripts/install.py`, README title, audit/release record and generated test results for the new release; do not add historical render branches. A version bump with different bytes requires a clean install; retain prior distributable archives outside the new package for uninstall. Include a concise changelog/commit message and a list of outstanding risks. Never create Git commits/pushes or modify the user's installed harness without explicit authority.

## Host CBM subsystem maintenance (v1.5.1)

Trusted mode is the default only on explicit enablement. Inspect `scripts/cbm_trusted.py`, public dispatch in `scripts/cbm.py`, `tests/test_cbm_trusted.py` and the current trusted sections of [installation](docs/cbm-installation.md), [operations](docs/cbm-operations.md) and [validation](docs/cbm-validation.md). Keep native client path direct, no binary/repository permission or compatibility gates; preserve graph data and configuration ownership. Only explicit inactive unapproved legacy staging transition is supported. No host mutations in development.

### Retained hardened workflow (v1.1.0–1.4.0 component)

Read [source specification](docs/specifications/cbm-persistent-daemon-v1.1.md), [architecture](docs/cbm-architecture.md), [compatibility gate](docs/cbm-compatibility.md), [security](docs/cbm-security.md) and [acceptance matrix](docs/cbm-validation.md). Inspect `scripts/cbm.py`, `cbm_state.py`, `cbm_protocol.py`, `cbm_preflight.py` and `tests/test_cbm.py`; map T01–T50 to actual evidence. Never turn mock fixtures into compatibility records. Keep host provisioning opt-in and distinct from `install.py`; preserve disabled behaviour, native compatibility and clean release policy. Do not run native CBM/systemd commands on the operator host during development. Test file journal boundaries, native effects separately, external ownership refusal, environment/identity/routing, malformed protocol and resource budgets. Update affected component version constants and bootstrap client version only when required; unchanged hardened component remains 1.4.0. Run all tests plus real disposable Ubuntu native tests before claiming supported deployment. Hardened native gate is open; no automatic migration, settings/daemon rollback or full client support is certified.

### v1.1.0 control-plane invariants

- Treat a starting lease, pending settings initialisation and index intent as unresolved effects. Do not clear them automatically or claim native rollback. Test interruption before/after native call and readback; no duplicate uncertain indexing.
- Invalidate stale observations before any active refresh/probe, persist completed results, enforce physical checkout binding and lock cooperating launches through exec. Git status digest is advisory.
- Bind approved client config path and registration; keep manual/reused entries unowned, refuse removing a launcher still referenced by a known reused client. `agent-config` must remain read-only.
- Native profiles are optional, exact flags with reviewed full and restricted schemas and demonstrated direct-call denial; no arbitrary new tools or guessed interfaces. Maintain the incomplete compatibility template and T01–T50 matrix.

## Managed delegation anchor (v1.1.1)

The generated delegation section contains the searchable comment `<!-- TOKENMISER — AGENT DELEGATION -->`. The shared `AGENTS.md` block also has the existing `tokenmiser:begin` and `tokenmiser:end` delimiters. Both destinations use the same anchor. Do not add these comments manually; the installer writes them. An orphaned marker/anchor or verbatim current-release rule is refused; ordinary custom delegation and review policies are preserved. Ownership still requires the exact release manifest and rendered bytes. Review semantic policy overlaps separately.

## Task Clerk v1.4.1

Read [approved contract](docs/specifications/tokenmiser-v1.4.1-task-clerk-spec.md), [operator guide](docs/task-clerk.md) and [validation](docs/task-clerk-validation.md). Inspect the Task Clerk and delegation templates, installer rendering and existing tests. The current specification changes task reads, not the historical Investigator/OKF specification with the same revision number. Markdown default; native JSON payload for typed records, no new production parser or backend integration. Maintain leaf restrictions, permissions and administrative readback. Read [final review](docs/task-clerk-final-review.md). Installer identity `1.4.1`; use the original installer for prior owned installations. Keep independent CBM/recorder version identities and historical OKF gates intact.

## Management and Task Clerk (v1.1.2)

Read [management](docs/management.md), [Task Clerk](docs/task-clerk.md), [repository collections](docs/cbm-project-management.md) and the four progressive `references/` pages. Inspect `scripts/install.py`, `templates/task-clerk.md`, `templates/delegation.md`, `scripts/cbm.py` and `tests/test_management_v112.py`. Preserve additive `add`, dependency-safe `remove`, exact full desired-set `install`, and ownership locking. Task Clerk defaults Haiku Medium, no file writes/shell/delegation, host-inherited task MCP and skills by default; optional explicit tools. No backend-specific API adapter or invented names. Collection discovery is never admission; register only approved checkout paths, preserve unrelated observations on targeted reconciliation, retain graphs on removal. No CBM executable/artefact digest or release pin gate; retain safe local metadata, ownership hashes and native evidence gates. Test malformed, ambiguous and denied operations, fixture-only vs live acceptance, and update references and CLI docs together.

## v1.2.0 extension contract

Read [extension policy](docs/extensions.md). The operator expressly chose unrestricted skill and MCP identities and no CBM release digest gates. Default frontmatter omits `tools` and uses `disallowedTools` only for direct native exclusions. Do not reintroduce mandatory MCP catalogues or `dontAsk` in inherited mode. Keep optional explicit profiles available, never merge task mutation approvals into global settings. Test all nine agent definitions, role selection, inheritance transitions, local CBM trust, archive/path safety, and native evidence binding. The original specification is historical; this explicit operator decision supersedes its checksum and restricted-agent tool-list requirements.

## Recorder extension

Read [recorder](docs/recorder.md), [chat management](references/recorder-management.md), `scripts/recorder.py` and `tests/test_recorder.py`. Keep fresh installation off, no runtime dependency, no hook decisions, preserve unrelated settings, distinguish parent results from final messages and actual handbacks. Disable with original recorder before replacing the skill; logs are retained. Test replay and live hooks separately.

## v1.3.0 evaluation bridge

Read [offline recorded evaluation](evals/README.md), [evaluation design](docs/specifications/agent-evaluation-framework-v1.0.md) and `tests/test_recorded_eval.py`. Keep observations separate from reference answers and independent review. Do not install Inspect dependencies in the production runtime. Native/bridged experiment execution and independent synthetic MCP state verification remain outstanding. Preserve schema-v1 legacy observations; unknown provenance must not be invented.

## v1.3.1 observability

Read [approved observability design](docs/specifications/observability-v1.3.1.md), [operator guide](docs/observability.md) and [acceptance matrix](docs/observability-acceptance.md). `scripts/observability.py` owns policy, event journal, graph, session export and retention; `scripts/observability_otlp.py` owns positive allowlist projection, protocol and delivery. `scripts/recorder.py` preserves v1 lifecycle/feedback and dispatches the opt-in new commands. Never make network calls in hooks or infer parent relationships from proximity. Do not change the disabled default, raw-local-first policy, or native telemetry settings implicitly. Existing v1 exports and evaluation hash bindings must remain intact. Run `python3 -B -m unittest discover -s tests -v` and native acceptance separately.

## v1.4.0 knowledge maintenance
Read [authoritative revision 1.4.1](docs/specifications/tokenmiser-v1.4.1-implementation-spec.md), [architecture](docs/knowledge-architecture.md), [validation](docs/knowledge-validation.md), [traceability](docs/knowledge-traceability.md) and [upstream gate](docs/knowledge-upstream.md). The public knowledge CLI now supports explicitly approved experimental managed lifecycle, evidence, staging, retrieval and export using the vendored supplied OKF checker. Operator waived locking commits/dependency versions; native validation per snapshot remains mandatory. Read `docs/knowledge-final-review.md` first for fixed RC1 defects and remaining acceptance obligations. Prioritise external/runtime assurance, cross-bundle privacy, dependency reconciliation and remaining acceptance cases. Inspect `knowledge_native.py` and `tests/test_knowledge_native.py` alongside the other modules. Inspect `knowledge_registry.py`, `knowledge_service.py`, `knowledge_bundle.py`, `knowledge_capture.py`, `knowledge_health.py` and their tests. Validate against K01–K36; separate offline tests from native and empirical evidence. Preserve v1 agent outputs when v2 is not requested.

## v1.5.0 Engineer and Reviewer
Read the [normative specification](docs/specifications/tokenmiser-v1.5.0-engineer-reviewer-spec.md), [Engineer](docs/engineering.md), [advanced Engineer](docs/engineer-advanced.md), [Reviewer](docs/reviewer.md) and [evaluation](docs/evaluation.md). Preserve exact nine definitions, six groups, candidate-bound independent gates and Recorder schema 1; no Planner or automatic state migration. Read [current release boundary](docs/release-v1.5.0.md) and consult companion release evidence for actual regression, traceability and outstanding gates.

## v1.5.2 knowledge setup maintenance

Read [release assessment](docs/release-v1.5.2.md), [operations](docs/knowledge-operations.md) and [review and curation](docs/knowledge-review-and-curation.md). Review `scripts/knowledge_state.py`, `knowledge_registry.py`, `knowledge.py`, `knowledge_bundle.py`, `knowledge_health.py` and immediate capture/assurance callers. The process umask and writable current-user-owned source directory permissions are advisory; managed-store modes, ancestry, ownership, physical paths and scope checks remain enforced. No automatic chmod, XDG migration, scope revocation or external MCP/submodule removal. Keep stage and recovery journal IDs distinct; publish returns the stage ID as `transaction_id`. Keep acceptance and curation separate; test both via the native-backed disposable CLI fixtures. Test umasks 0000, 0002, 0007, 0022 and 0077, and document actual dependency/runtime results rather than pinning versions.

## v1.5.3 operator setup

Read the [operator setup and per-repository indexing runbook](docs/operator-setup.md). Review `scripts/install.py`, `scripts/cbm_trusted.py`, `examples/cbm_index_evidence.py` and the affected tests. Guard implicit targets inside the source/provider directories, retain original ownership and alias contracts, and distinguish native status from identity, membership, freshness and coverage. No graph writes by the observer, native-configured effects still possible; no new live host acceptance is inferred.

## v1.5.4 specialist routing maintenance

Read [specialist routing](docs/specialist-routing.md) and [RC1 assessment](docs/release-v1.5.4-rc1.md). Inspect `templates/delegation.md`, `scripts/install.py` renderer and agent descriptions, `evals/routing.py`, `evals/routing/cases.json` and `tests/test_specialist_routing.py`. Preserve exact role prefixes, dependency closure, tool/permission modes, advanced-tier approval and parent-only acceptance. Scoring binds independently labelled requests to existing recorder schema-2 observations; no keyword router, new capture path or runtime enforcement. Never claim a labelled observation establishes host isolation, capture completeness or task success.
