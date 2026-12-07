# Knowledge review, applicability and curation

This is an operator workflow for the experimental managed OKF layer in v1.5.2. It is not an automatic agent review or certification procedure. Use a disposable, non-sensitive store for trials, or an explicitly approved existing store for genuine work. All IDs and values below must be taken from actual admitted work; never fabricate review, timestamps, digests or evidence to clear a warning.

## Distinguish four states

| State | What it means |
|---|---|
| Execution finished | An attempt ended; successful execution does not establish acceptance. |
| Acceptance accepted | Parent recorded a bound independent review and all mandatory criteria; remains a cooperative attestation. |
| Knowledge current | Parent reviewed and published current task prose and resolved proposals, then ran curation. This does not accept the task. |
| Applicability | Relevance to current source/dependencies/conditions. Native conformance and historical review do not prove it. |

`doctor` reports `APPLICABILITY_UNKNOWN` for new or historical concepts with no established current applicability. `show` evaluates authorised file/concept dependencies against current state; environment, versions and semantics may still need independent review. No bulk command should convert unknown to applicable. Keep uncertainty explicit. `verify-claim` records claim-specific adjudication, not automatic applicability promotion. Use the existing proposal and invalidation workflows to revise stale content, preserving protected metadata and provenance.

## Record accepted completion with a real review

1. Obtain the actual bundle UUID and scope ID (`bundle list`, `scope list`). Verify the active task and attempt with `show --scope ID --bundle UUID --concept task-TASK_UUID`. Keep the attempt open until independent validation and review are complete. If a prior attempt already ended `not-assessed`, do **not** edit its event or submit a different completion for that closed attempt. Record a new `task.resumed` event with a new attempt/event ID, `payload.prior_attempt` pointing to the previous latest attempt, current approved `baselines` and `continuation`. If changing assignment, close the prior scope explicitly and supply `prior_scope` under the same registered harness. Re-establish evidence against the new attempt's baselines.
2. Capture parent-independent authorised file evidence using `ingest` with the existing request, handback and binding schema. Review actual source and tests; ensure every acceptance evidence reference is present, matches the task project and admitted baseline, and is current. Use actual test results and current file bindings. Record `validation.completed` for each named acceptance criterion with `outcome: pass` only if actually passed, current independent `baseline` and nonempty `evidence_ids`. The latest check for every criterion must pass. A failure, unknown or stale input must remain unresolved.
3. Commission a fresh, authorised Reviewer (or actual independent human) for the agreed scope, with original criteria, current candidate, actual evidence, controls and relevant validation. The Reviewer is read-only and cannot run the knowledge CLI, tests or publish. Parent obtains and saves the actual reviewed artifact separately. Do not feed a producer verdict as primary evidence. The reviewer and producer identities must be distinct; a string or a synthetic fixture does not demonstrate independence.
4. Prepare an `Event` of type `task.completed` for the active attempt, with `payload.execution_outcome: success`, `payload.acceptance: accepted`, `payload.acceptance_evidence` listing the reviewed persistent evidence IDs and an empty `payload.remaining` only when nothing mandatory remains. Set observed time at or after the actual review time and previous task events. If any gate remains unassessed, use the truthful non-accepted outcome instead. Prepare `AcceptanceReview` JSON with all fields below.

| Review field | Source of value |
|---|---|
| `schema` | `1` |
| `scope_id` | Same assignment as the event |
| `event_digest` | `knowledge_schema.digest` of the exact decoded event object |
| `expected_generation` | Current committed bundle generation before recording the completion |
| `reviewer`, `producer_identity` | Actual distinct declared identities |
| `independent` | True only when genuine independent assessment occurred |
| `reviewed_at` | Actual UTC review time, between attempt start and completion observation time |
| `evidence_ids` | Same unique persistent evidence IDs as `payload.acceptance_evidence` |
| `validation_events` | Actual committed validation event IDs for latest checks of all criteria |
| `review_sha256` | SHA-256 of the actual review artifact bytes |

From the distribution root, compute the two identities without altering the files (replace the two paths with actual reviewed files):

```bash
python3 -B -c 'import sys; from pathlib import Path; sys.path.insert(0,"scripts"); from knowledge_schema import decode,digest; print(digest(decode(Path(sys.argv[1]).read_bytes())))' "$EVENT"
sha256sum "$REVIEW_ARTIFACT"
```

`EVENT`, `REVIEW`, `REVIEW_ARTIFACT`, `SCOPE` and `BUNDLE` below are shell variables set by the operator to actual files/IDs. Validate and preview before applying:

```bash
python3 -B scripts/knowledge.py schema --name AcceptanceReview --input "$REVIEW"
python3 -B scripts/knowledge.py event --scope "$SCOPE" --bundle "$BUNDLE" \
  --input "$EVENT" --review "$REVIEW" --review-artifact "$REVIEW_ARTIFACT" --dry-run
python3 -B scripts/knowledge.py event --scope "$SCOPE" --bundle "$BUNDLE" \
  --input "$EVENT" --review "$REVIEW" --review-artifact "$REVIEW_ARTIFACT" --approve-content
```

If generation or evidence changed, reassess and prepare a newly bound review. Do not rewrite the review to assert success over stale evidence. The CLI checks schema, digest, current sources, distinct identities and mandatory check ledger, but cannot authenticate reviewers, establish actual execution or prove the truth of semantic judgement. `tests/test_knowledge_rc.py` contains a runnable synthetic native CLI acceptance case and negative cases for missing checks, identical reviewer/producer and stale source. It does not constitute a live Reviewer invocation.

## Clear a genuine knowledge-pending finding

Acceptance is not the curation mechanism. `task.completed` itself marks knowledge pending. After the latest task event:

1. Run scoped `pending` and `show` for the task. Review unresolved proposals; publish or explicitly reject them with rationale. Deferred/conflicted/staged/validated proposals still prevent curation. Do not suppress unknown state.
2. Create an approved `Proposal` of operation `update` targeting the existing task concept. Bind task/attempt, scope, bundle, actual task `digest` and current bundle `generation`. Stage it with its proposal ID and exact task path in `approved_tree`, leaving machine metadata protected. Documentarian may edit only the returned prose path. The prose must truthfully summarise execution, evidence, review status and remaining items; never imply acceptance that did not occur.
3. Validate and publish the exact stage using its stage ID and receipt. The task prose publication must be at or after the latest task event. Re-read the task concept's current digest and generation. Prepare a `CurationRequest` JSON with `schema: 1`, the actual task UUID as `task_id`, `expected_generation` set to current bundle generation and `expected_digest` set to the current task concept digest.

```bash
python3 -B scripts/knowledge.py curation --scope "$SCOPE" --bundle "$BUNDLE" \
  --input "$CURATION" --dry-run
python3 -B scripts/knowledge.py curation --scope "$SCOPE" --bundle "$BUNDLE" \
  --input "$CURATION" --approve-content
python3 -B scripts/knowledge.py doctor --scope "$SCOPE" --bundle "$BUNDLE"
python3 -B scripts/knowledge.py show --scope "$SCOPE" --bundle "$BUNDLE" --concept "$TASK_CONCEPT"
```

Verify `knowledge: current`, no corresponding `KNOWLEDGE_PENDING` finding, and unchanged acceptance. A later material event can make it pending again. The native setup regression demonstrates curation of a completed `not-assessed` task without changing acceptance. Never run curation just to hide an unreviewed task or unresolved proposal. Other health findings may remain legitimately.

See [operations](knowledge-operations.md), [security](knowledge-security.md) and [validation](knowledge-validation.md).
