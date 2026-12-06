# RC1 managed OKF operations

This candidate connects explicit parent-side CLI workflows to the supplied native OKF checker. It is **not a complete P0/P1 or production-ready release**. Do not use against sensitive production content before remaining security/assurance gates are resolved. The global KB is opt-in, and only the parent/operator runs the core CLI. Native agent reads are cooperative and must not be treated as sandbox isolation.

## Setup and enablement

From the extracted distribution root, use Python 3.9+ and explicitly install PyYAML and ruamel.yaml as described in [upstream integration](knowledge-upstream.md). Use disposable HOME/XDG paths for evaluation. Default `status` and ordinary installer invocation do not create global knowledge metadata or install dependencies. `status` distinguishes local validator/dependency availability, enabled registry metadata and the effective explicit managed CLI; `effective_available` remains false because automatic live integration is not established.

```bash
python3 -B scripts/knowledge.py status --json
python3 -B scripts/knowledge.py request --input examples/knowledge/investigation-request.json
python3 -B scripts/knowledge.py handback --request examples/knowledge/investigation-request.json --input examples/knowledge/handback.json --render
```

1. Use `configure --input FILE --dry-run`, then `configure --input FILE` with `{ "schema":1, "expected_digest":null, "patch":{} }` for a new empty store. Later config changes bind the returned current digest. Register a bundle and map a repository using `bundle register` / `bundle map`, inputs `{schema:1, expected_generation:N, record:...}`, first `--dry-run`, then the exact returned `--confirm HASH`. IDs are operator-assigned UUIDs and roots must be explicit and physical. `bundle unregister --bundle ID` is similarly confirmation-bound and non-destructive; remove harness references first.
2. Configure `enabled:true` and registered harness entries with `enabled:true`, bundle/repository IDs and a physical root; both flags are required. `enable --harness PATH` / `disable --harness PATH` change the registered harness flag only. `scope create --input FILE` admits an assignment (`Scope` schema); `scope close --scope ID` revokes it. No automatic adoption of foreign content.
3. On explicit approval, `bundle provision --scope ID --bundle ID --approve-content` creates a new native bundle and private owned state. It refuses existing paths. The global catalogue lists registered bundles, including those not provisioned. Interrupted initialisation requires operator review; do not delete foreign data to clear an error.
4. Optional `python3 -B scripts/install.py install --target /absolute/harness --knowledge` installs only the restricted knowledge skill and six references, using the existing installer ownership manifest. It requires enabled registered harness/global policy and locally available validator dependencies. Ordinary install remains unchanged. `--no-knowledge` removes owned skill files without deleting data. Use the original installer to remove previous candidate bytes before a clean installation; no in-place migration. Missing Documentarian is reported rather than automatically installed. Runtime skill loading requires separate live validation.

## Parent commands

Every command below has prefix `python3 -B scripts/knowledge.py`; JSON output is default. Commands with `--approve-content` require actual parent/operator review of the submitted material, not an assertion from a leaf. That flag does not establish independent acceptance. Use the `Scope`, `Event`, `Proposal`, `StageRequest`, `Query` and v2 schemas in `schemas/` for inner inputs. `ID` below means the admitted scope or registered bundle as appropriate, not a fabricated ID.

| Command | Input/effect |
|---|---|
| `bundle list` / `bundle discover` | Operator catalogue and foreign candidates |
| `scope manifest --scope ID` | Bounded committed paths/digests/generations; advisory only, recheck before reuse |
| `event --bundle ID --input FILE --approve-content` | Parent-reviewed Event; durable task/attempt/event/receipt; repeated identical event returns no-op |
| `query --input FILE` | Scoped Query; candidates only, not source truth; source-only returns no knowledge |
| `show --scope ID --bundle ID --concept ID` | Committed concept bytes, digest, generation |
| `ingest --scope ID --bundle ID --input FILE --approve-content` | Wrapper `{schema:1,request,handback,bindings}`; verified reference-only evidence, resolved create/update drafts queued when bound to admitted work; unresolved drafts reported |
| `evidence resolve --scope ID --bundle ID --id ID --input FILE` | Wrapper `{schema:1,request,bindings}`; exact only from recorded parent-bound bytes, stale/unavailable explicit |
| `propose --input FILE --approve-content` | Parent-approved Proposal; queue and dedup; create/update only |
| `stage --scope ID --bundle ID --input FILE --approve-content` | Wrapper `{schema:1,stage,metadata}` where stage is StageRequest and metadata maps approved new concept paths to parent-owned managed metadata |
| `validate --scope ID --bundle ID --transaction ID` | Validate staged bytes, native/managed checks, receipt; no semantic promotion |
| `publish --scope ID --bundle ID --transaction ID --expected-generation N --receipt HASH --approve-content` | Parent diff approval, receipt/generation CAS and journal commit |
| `pending --scope ID --bundle ID` | Pending task IDs and proposals belonging to that scope; derived proposal dispositions and committed receipts |
| `doctor --scope ID --bundle ID` | Scoped deterministic health findings, no repairs |
| `export --scope ID --bundle ID --output PATH --approve-content` | New private output; entire classified snapshot; use `--classification-ceiling public` for public-only export |
| `recover --transaction ID --strategy forward\|rollback` | Registry recovery; preview supported |
| `recover --scope ID --bundle ID --transaction ID --strategy forward\|rollback --approve-content` | Explicit active-scope bundle recovery; operator recovery also supported without scope |

Parent source bindings map request root ID to `{repository_id,checkout_id,checkout_root,path,files}`, where `files` maps safe relative path to a separately acquired SHA-256 of the file bytes. Paths and identities must agree with registry and scope. Do not use the worker's hash as parent baseline. Reference-only evidence is default. When `ingest` reports limitations, treat the result as partial, never independent acceptance. A digest is evidence identity, not a version lock.

Stage returns exact prose paths. Documentarian edits only assigned prose; parent validates and explicitly publishes. Task prose is separated from protected mechanical fields. Approval of content is not proof of acceptance. The following RC commands extend the earlier workflow; all inputs must conform to checked-in JSON schemas. See `tests/test_knowledge_rc.py` for exact synthetic request examples.

| Command | Contract |
|---|---|
| `event --bundle ID --input FILE --review REVIEW --review-artifact FILE --approve-content` | Accepted completion / approved decision additionally requires AcceptanceReview, actual reviewed artifact bytes, current evidence, and (completion) named latest passing validation events. Reviewer and producer identities are declared, not authenticated. |
| `verify-claim --scope ID --bundle ID --input FILE --review-artifact FILE --approve-content` | ClaimReview binds current concept/claim digests, generation, scope, evidence and review artifact; persists semantic adjudication history, not native trust or runtime verification. |
| `propose disposition --scope ID --bundle ID --input FILE --approve-content` | ProposalDispositionRequest with generation and proposal digest; pending/deferred/rejected explicitly chosen. Publication status derived from durable receipt. |
| `curation --scope ID --bundle ID --input FILE --approve-content` | CurationRequest binds task digest/generation, requires nonempty staged task prose and no unresolved proposal for the task. |
| `reconcile --bundle ID --input FILE --dry-run` | ReconcileRequest includes committed prior bytes (base64) and actual edited digest; confirm exact plan with `--confirm HASH --approve-content`. Unverified curated prose only. |
| `reconcile move --bundle ID --input FILE --dry-run` | MoveRequest, stable concept ID and historical alias; same confirmation procedure. Refuses moves breaking native links. |
| `reconcile relation --bundle ID --input FILE --dry-run` | RelationRequest, both concept digests and generation; explicit conflict, resolve, supersede; confirmation required. |
| `redact` / `purge --bundle ID --input FILE --dry-run` | PrivacyRequest, target refs, reason, expected generation; exact preview digest then `--confirm HASH --approve-content`. See privacy warning below. |
| `cleanup --bundle ID --dry-run` | Retention plan; confirm exact plan; only eligible owned terminal stage/journal artifacts. |
| `recover --bundle ID --transaction ID --strategy forward|rollback --approve-content` | Operator recovery even after scope revocation. `--dry-run` previews intent. |
| `metrics record --scope ID --bundle ID --input FILE --approve-content` | KnowledgeObservation; explicit metadata-only measurement, no implicit model invocation or billing. |
| `metrics summary --scope ID --bundle ID` | Task, queue and observed metric counts; missing costs remain unknown. |

Use `--dry-run` before mutation wherever possible. Previews are bounded plans, not a guarantee that later writes succeed. Some input/limit and fault branches remain unverified. Parent captures lifecycle explicitly; no guaranteed hook capture. No automatic model calls.

### Privacy correction and recovery

Use only explicit authorised targets, never the whole store. Inspect plan, known local export records and limitations before confirming. Redaction and purge are logical removal: a minimal tombstone remains; linked claims lose assurance. Eligible owned staged copies and terminal journal images are removed; mixed, foreign or unknown content blocks deletion. Source files, external exports, recorder files and backups are not deleted. Physical erasure, transformed copies and cross-bundle duplication are not guaranteed. If a privacy operation is interrupted, retain state, use the original confirmation and request to retry; do not remove the marker or journal manually. A pending privacy marker blocks ordinary managed use. Do not force an unrelated recovery over privacy cleanup.

## Runnable disposable example

Run `python3 -B -m unittest discover -s tests -p 'test_knowledge_native.py' -v`. `NativeCliTests` runs actual commands in separate processes from a new disposable HOME/XDG, using the real vendored validator, including configuration/registration, enablement, scope, provisioning, start/retry, scoped manifest, staged publication with tamper refusal, query, export and reference-only evidence. The installer fixture verifies explicit skill opt-in, check, disable/removal and data retention. The original synthetic service fixtures remain useful for injected journal faults. No actual Claude Code invocation is implied.

## v1.4.0 audit corrections

- If initial `configure` or `bundle provision` is interrupted, `status`/operator `pending` identifies the durable bootstrap/provision marker. Re-submit the identical original configuration request or scope/bundle provisioning operation. The original approved registry generation and planned bytes must still match; unknown bytes stop recovery. Do not delete markers manually. Before the first durable marker, an empty directory may remain. Recovery does not adopt a foreign directory.
- For `task.started` in a multi-project bundle, explicitly provide `payload.project_id`. For child work, also provide `payload.parent_attempt` referencing an active attempt in the same project and scope. A parent cannot record acceptance while a direct child attempt remains active or blocked. Record interruption or completion as appropriate. Execution observation times must be nondecreasing; late backend observations are retained but do not overwrite newer backend state.
- For `task.resumed` in a different assignment, explicitly close the previous scope, create the new scope under the same registered harness, and provide `payload.prior_scope` plus the existing `payload.prior_attempt`. This is a cooperative handoff, not authentication. Resolve or explicitly defer pending work before closing the prior scope; cross-scope proposal transfer is not automatic.
- For a reviewer first pass, set `primary_evidence_only: true` at scope creation. This scope is read-only for managed operations and exposes only scoped primary evidence and redaction tombstones, not prior task summaries or verdicts. `source_only` is stricter: no KB reuse, including historical evidence resolution; a source-only scope may omit bundles while retaining authorised source mappings. To resolve historical evidence, use a separate explicitly authorised non-source-only request and scope. Neither mode constrains inherited native filesystem access.
- Proposal deduplication is task/attempt-bound. An event-linked draft must match task, attempt and scope. If an unrelated material event advances the bundle generation, an explicitly approved `propose disposition` with `status: pending`, current generation and current proposal digest rebases only unchanged target bytes (or a still-absent create target). A changed target requires a new reviewed draft. Rebase history retains previous and current generation; old stages are not revived across generations.
- Never treat missing usage as zero cost. Offline evaluation requires independently adjudicated critical identifiers to be present in the observed acquisition result; a corrected parent decision after re-investigation cannot retroactively supply missing acquisition signals.
