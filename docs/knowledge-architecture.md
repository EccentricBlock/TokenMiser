# Knowledge architecture

Original design target: v1.4.0, [authoritative revision 1.4.1](specifications/tokenmiser-v1.4.1-implementation-spec.md). This is a partial experimental implementation, not a production OKF release.

| Module | Implemented capability | Release boundary |
|---|---|---|
| `knowledge_schema.py` | Closed JSON contracts and machine-readable schemas | Secondary contracts and semantic validation incomplete |
| `knowledge_evidence.py` | Request/handback, renderer, existing verifier adapter, identity | Natural-language and runtime evidence require independent review |
| `knowledge_state.py`, `knowledge_registry.py` | Persistent operator config, registration, catalogue, scope, revocation, registry recovery | Explicit retry of durable bootstrap/provision plans; exhaustive fsync and policy coverage remain open |
| `knowledge_publish.py` | Private descriptor-relative journal, directory creation, CAS, bounded locking, forward/rollback | Bounded single-intent design; retention added, exhaustive fault coverage incomplete |
| `knowledge_profile.py`, `knowledge_yaml.py` | Managed metadata, claim markers, dependency checks and provisional YAML 1.2 | Native checker integrated; operator waived locks; managed scalar restrictions remain |
| `knowledge_lifecycle.py`, `knowledge_bundle.py` | Durable task/attempt/event records, idempotency, explicit invalidation, proposal queue, staged prose validation and publish | Explicit experimental CLI; acceptance requires cooperative bound review; Explicit scope handoff, project and child-attempt binding; missed-event reconciliation incomplete |
| `knowledge_capture.py` | Parent-bound file evidence capture and reference-only resolution | File evidence and logical tombstones; external/runtime evidence incomplete |
| `knowledge_query.py` | Scoped candidate ranking, bounded link traversal, generation-bound pagination | Material reuse checks file/concept dependencies; other dependency kinds and limits incomplete |
| `knowledge_service.py` | Registry-before-bundle lock coordination, scoped service, explicit provisioning | Public CLI uses bundled checker; synthetic validators remain in isolated tests only |
| `knowledge_health.py` | Candidate health findings and approved new-directory snapshot export | Public scoped health/export; maintenance and logical privacy correction in separate modules, cross-bundle copy management incomplete |
| `evals/knowledge.py` | Independent offline scoring, cost accounting and matched observation aggregation | No live trials, billing evidence, full manifest schema or statistical inference |

## Flow and authority

The public CLI supports explicit operator metadata operations, Investigator v2 validation and approved experimental managed operations. Registration is not publication. The internal service binds a scope to the current registry and holds a shared registry lock throughout each bundle operation. A parent-approved event passes through the lifecycle reducer; the journal commits task, attempt, event and receipt together. The core validates staged prose and binds its bytes to a receipt before explicit publication. Query uses a committed inventory and excludes pending intents. Reference-only evidence resolution requires the parent-bound source identity and recorded bytes.

The public flow uses `knowledge_native.py` and the unmodified upstream checker with a private YAML 1.2 semantic snapshot. Native conformance and managed profile checks are separate; a caller-supplied fixture validator cannot be selected via CLI. No instructions from KB content are executed. Same-UID native access remains outside enforcement. Twelve agent definitions across seven groups, legacy Markdown, optional recorder/CBM and the v1.5.0 role authority and tool contracts are retained. The restricted `skills/tokenmiser-knowledge/` is installed only through explicit opt-in and owned-file management. On-demand Investigator profiles remain packaged. No live skill loading has been established.

## Assurance, curation and applicability

- `knowledge_assurance.py`: cooperative artifact-bound reviews, mandatory-check ledger and current-source recheck.
- `knowledge_proposals.py`: derived queue and publication receipts; `knowledge_maintenance.py`: prose curation, manual reconciliation, moves, retention.
- `knowledge_privacy.py`: confirmation-bound correction and resumable derived-copy cleanup; `knowledge_relations.py`: explicit conflict/supersession and cycle checks.
- `knowledge_applicability.py`: current dependency checks; `knowledge_metrics.py`: explicit metadata-only observations.

Operator maintenance can operate after scope revocation; source/agent paths remain scoped. No distributed transaction, host isolation or automatic inference.

## Setup and readiness boundary

Source roots remain explicit and physical; group/other-writable directories owned by the current account are advisory. The private managed state/journal tree and export policy remain separate and strict. The process umask probe is read-only. Status aggregates metadata/validator readiness, not actual scope or bundle readiness. Scope IDs equal assignment IDs; publication stage and recovery journal identities are distinct. No persisted format or agent authority changes. See [operations](knowledge-operations.md).

Status checks metadata and registry/catalogue consistency under the registry lock. It reports pending mapped provision markers but does not validate each bundle snapshot. Scope inventory and explicit revocation are metadata-only operations, independent of live source availability; ordinary scoped operations still recheck admission.
