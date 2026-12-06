# v1.4.0 final audit — RC1 defects, corrections and release limitations

## Decision

Version identity is now `1.4.0` at the operator's request. The term final refers to the distribution/version, not certification of all mandatory requirements in revision 1.4.1. The experimental managed knowledge subsystem remains opt-in. This is a code/contract author review with independent synthetic fixture oracles and baseline regression, not execution by a separate Reviewer-agent. The supplied OKF checker and dependency-lock waiver remain unchanged. No live host changes, model calls or Git commits. Destructive fixture tests were expressly authorised and restricted to disposable trees.

## Concrete defects found in RC1 and corrective work

| Finding | Consequence | Correction and evidence |
|---|---|---|
| Unbound scope transfer on resume | Work could be reassigned without a recorded handoff | `scripts/knowledge_service.py:137`, `knowledge_lifecycle.py:61`; `test_resume_requires_closed_scope_and_explicit_handoff` |
| Ambiguous project selection | Work and evidence could be attached to the wrong project | `knowledge_service.py:40,137`, `knowledge_bundle.py:49,161`, explicit project ID and repository/checkout pair; `test_multi_project_requires_explicit_project_and_child_binding`, `test_wrong_repository_checkout_pair` |
| Child attempt not modelled and unresolved child work | Parent acceptance could ignore active delegated work | `knowledge_lifecycle.py:39–95`; `test_child_must_not_be_active_at_parent_acceptance` |
| Regressing execution timestamps; stale backend overwrite | Invalid history and misleading current backend state | `knowledge_lifecycle.py:23–30,90–101`; `test_time_regression_and_late_backend_observation` |
| Checkout exclusion evaluated only at selected root | A nested root could bypass a parent exclusion | `knowledge_state.py:30`, `knowledge_capture.py:12`, `knowledge_bundle.py:55`; `test_nested_exclusion_and_unsafe_unicode`, existing reference-only evidence test |
| Source-only mode could resolve stored evidence | Unintended historic context during first-pass review | `knowledge_capture.py:121`, `knowledge_state.py:92`; source-only reference tests and `test_source_only_scope_can_have_no_knowledge_bundles` |
| No primary-evidence-only scoped view | Prior interpretations could contaminate independent review | `knowledge_bundle.py:53–71`, `knowledge_service.py:128,270,300`; `test_primary_evidence_view_does_not_expose_tasks_or_write` |
| Proposal deduplication ignored logical work; unbound event provenance | Unrelated tasks could collide or misattribute curation | `knowledge_bundle.py:274`, `knowledge_service.py:326`; `test_proposals_bound_to_task_event_and_generation` |
| Pending proposal could not be rebased after unrelated event | Normal checkpoint advanced generation and stranded draft | `knowledge_proposals.py:56`; explicit disposition, unchanged target required, history persisted; same proposal test |
| Staged claims could introduce unapproved evidence and trust fields | Documentation could launder assertion authority | `knowledge_bundle.py:336–419`; `test_new_prose_cannot_mint_trust_or_reserved_metadata`, existing staged-protection tests |
| Acceptance and claim evidence insufficiently project/attempt-bound | Historical or unrelated evidence could satisfy a current review | `knowledge_assurance.py:19,67,104`; native review/claim/purge fixture, repository pair test. Actual test execution is still attested, not independently executed by the core. |
| Agent assurance could overstate applicability or runtime | Format validation confused observation with verification | `knowledge_evidence.py:57`; `test_agent_cannot_promote_runtime_or_applicability` |
| Renderer omitted material qualifiers | Human review could lose tags, uncertainty and negative scope | `knowledge_evidence.py:130`; same renderer regression and existing excerpt fixtures |
| Multi-step operations released bundle lock between checks | Cooperating writers could interleave stage/queue mutations | `knowledge_service.py:128`, `knowledge_publish.py:92,167`; coordinated lock re-entry only, existing bounded lock and concurrent CAS fixtures retained |
| Deletion/move propagation and curation freshness incomplete | Dependent claims or task summary could remain current | `knowledge_bundle.py:141`, `knowledge_maintenance.py:122`; existing move, invalidation and curation tests |
| Interrupted initialisation/provisioning had no resumable marker | Known partial data could strand new store | `knowledge_registry.py:95`, `knowledge_service.py:40,212`; three recovery tests, 13 injected boundaries including registry/config and journal terminal writes |
| Unsafe Unicode/oversized integer and depth handling | Invalid input could bypass structured errors or limits | `knowledge_schema.py:27,158`; `test_nested_exclusion_and_unsafe_unicode` |
| Empty usage interpreted as zero cost; adjudication could count absent acquisition signal | Artificial apparent savings or false quality acceptance | `evals/knowledge.py:8,29`; `test_evaluator_requires_signal_and_cost_observation` and matched offline fixtures |
| CLI status and change reporting inconsistent | Successful availability or idempotency could be misreported | `scripts/knowledge.py:66,156`; existing CLI/status and recovery fixtures |

The 15 new targeted regressions passed in the working tree (see `knowledge-final-audit-test-results.txt`). Existing focused runs during development exposed deliberately tightened source-only, evidence-visibility, project and lock expectations; they are not represented as final passing results. The final clean-extraction test log accompanies the archive.

## Residual risk and incomplete requirements (release gates)

- **P0 assurance:** external/runtime observations and independently authenticated reviewers/actual validation execution are not fully implemented. Current file binding and human review digest do not establish semantic truth. Mandatory runtime acceptance remains unverified. Arbitrary string identities are cooperative attestations, not authentication.
- **P0 lifecycle:** missed-event detection requires the external parent/session observation. Full cross-scope proposal migration and transitive child reconciliation are not implemented. Resolve/defer backlog before closing an old scope; do not infer complete capture from a task record.
- **P0 persistence:** tests cover deterministic injected crash boundaries and previous real child-process termination, not power-loss semantics at every fsync, all cross-filesystem configurations or malicious concurrent same-UID writers. Durable bootstrap recovery is exact-plan forward retry; no automatic foreign-data adoption. No distributed transaction claim.
- **P0/P1 scope and limits:** the primary-evidence view is cooperative. Native Read/Grep/Glob, Skill and MCP access can bypass it; no sandbox, new permissions or hostile-agent isolation. File/byte limits are bounded but the full requested configurable-limit matrix is incomplete. Cross-bundle relation metadata may cause conservative denial. No cross-bundle atomic snapshot.
- **P1 dependency/knowledge:** current same-bundle file/concept rechecks and explicit invalidation do not cover every configuration, runtime environment, external version or cross-bundle dependency; unresolved remains unknown/revalidation required. Generic older-format read-only import/reconciliation and all native metadata cases remain incomplete.
- **P1 privacy:** logical redaction/purge, tombstone and enumerated stage/journal cleanup are not comprehensive discovery of copies across bundles, external exports, backups, recorder or SSDs. Do not use for assured erasure. Same-UID actors may bypass application checks.
- **P0/P1 evaluation:** offline matched-arm aggregation and explicit observations are not a comprehensive independently labelled corpus or measured provider billing. No acquisition-quality, non-inferiority or cost-savings claim. Missing invocation observations remain unknown. K29 live Claude Code and K30 empirical model trials not run; independent Reviewer-agent execution not available.
- **Contract completeness:** not all secondary response schemas, extension behaviours, adverse input combinations, operational expiry and archive/import paths are complete. The full K01–K28/K31–K36 scenario contracts remain partial; K29/K30 not run. The original 27-finding matrix remains traceable but is not certified closed. P2 remains outside scope.

## Priorities before operational adoption

1. Complete assurance for actual runtime/validation artefacts, explicitly reconcile missed and resumed work, and add transitive child/proposal handoff scenarios.
2. Complete dependency, privacy/copy and resource-limit contracts with fail-closed scope handling; extend real process interruption and filesystem durability testing.
3. Have a separate Reviewer perform source-only inspection against the original specification; close every remaining deterministic acceptance obligation, not just individual fixture outcomes.
4. Run K29 in a disposable real Claude Code environment and K30 using predeclared matched arms, held-out independent ground truth and actual usage. Keep knowledge disabled for production until the relevant gates are accepted.
