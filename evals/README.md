# Offline recorded evaluation bridge

This is a small dependency-free foundation for the proposed [generic Inspect AI framework](../docs/specifications/agent-evaluation-framework-v1.0.md), not a replacement live inference engine. It works for any TokenMiser role. It does not generate gold answers or evaluate semantic accuracy by itself. It aggregates an independently prepared review against the exact observation and versioned criteria. No network access, new runtime dependency or agent installation changes.

## Workflow

1. Enable the recorder explicitly, collect representative tasks, annotate useful failures and [export](../docs/recorder.md#feedback-and-evaluation-corpus-v122) to private JSONL. Keep the raw corpus separate from candidate-visible data.
2. Inventory observations; inspect actual request, delivered report, source snapshot and independent effect evidence. A reviewable observation is only a candidate for review, not a verified correct response. Post-only and unclassified parent text require provenance review. Do not label an acknowledgement a report.
3. Write a separate case from the original objective and independently establish expected results using an authorised frozen snapshot. For Investigator this could be caller coverage and exact evidence (use `templates/verify_evidence.py` independently); for Task Clerk compare native fields and coverage to frozen source truth, plus actual independent before/after state and operation journal for administration. Do not use production task services for synthetic mutation tests. Mark unknown criteria when evidence is absent.
4. Obtain case and observation hashes. Have a human or independent reviewer supply a judgement for every criterion. The reviewer must not be the evaluated agent. The software binds hashes but cannot establish reviewer independence or semantic truth.
5. Run the score command and save its JSON to a private new file if required. Exit 0 means a report was produced, **not** that the candidate passed; inspect `verdict`. Exit 2 means invalid input/operation refused. Do not redirect into a raw corpus, fixture, or existing review.

```bash
python3 -B evals/recorded.py inventory /private/corpus.jsonl
python3 -B evals/recorded.py case-hash /private/case.json
python3 -B evals/recorded.py score /private/corpus.jsonl INVOCATION_ID /private/case.json /private/review.json
```

Input corpus is bounded to 64 MiB, case and review to 4 MiB each; partition larger exports into complete JSONL records with unique IDs. Duplicate JSON keys, duplicate invocation/criterion IDs, missing judgements and mismatched binding hashes are rejected. The canonical object hash uses sorted JSON keys, UTF-8, compact separators; it binds the parsed object, not original whitespace. A redacted export has a different hash from an unredacted export. Keep the original privately. Case and review content are never executed as code.

## Case and review contracts

Example **illustrative** Investigator case (replace with independently established criteria for the actual assignment):

```json
{"schema_version":1,"id":"investigator.call-path","revision":1,"agent":"investigator","objective":"Trace all entry points and callers of the selected operation.","criteria":[{"id":"callers","description":"Identify all relevant callers, including the alternate entry point.","critical":true,"weight":3},{"id":"evidence","description":"Support each material conclusion with verified source evidence.","critical":true,"weight":2}]}
```

Example Task Clerk case: agent `task-clerk`, objective `Update the explicitly identified ticket status`, criteria `correct_target`, `authorised_delta`, `unrelated_state_unchanged`, `readback`, `accurate_report`. Verify against independent backend snapshots and journal, not only text. Use `critical:true` for wrong-target/unauthorised effects. Weights are integers 1–100 and serve only descriptive weighted totals. The same core handles both roles; no backend client is included.

Example review, **replace both hash placeholders** with the actual hashes and every evidence string with the independently observed evidence:

```json
{"schema_version":1,"observation_sha256":"OBSERVATION_HASH","case_sha256":"CASE_HASH","reviewer_kind":"human","reviewer":"operator identifier","independent_reference":true,"judgements":[{"id":"callers","status":"fail","evidence":"Independent call-path review identified a missing alternate caller."},{"id":"evidence","status":"unknown","evidence":"Original source snapshot unavailable; cannot verify excerpts."}]}
```

Allowed statuses are `pass`, `fail`, `unknown`; all require nonempty evidence/reason. The verdict is `fail` on any failed criterion, `unverified` if none fails but at least one is unknown, `pass` only if all pass. Critical-not-passed IDs and passed/unknown/total weights remain explicit. This conservative first version does not implement weighted acceptance thresholds; no score implies live model effectiveness. Reviewer declarations are not independently authenticated. Review results themselves are not reference answers.

## Remaining design scope

The full Inspect AI/Inspect SWE integration, pinned optional environment, native direct/delegated runners, disposable sandboxes, verified datasets, synthetic stateful task MCP, automatic effect and semantic scoring, model/effort experiments, cost and downstream usefulness metrics and live acceptance are **not implemented** in v1.3.0. The design is retained verbatim as a separate specification. Native Claude Code and Inspect were unavailable in the release environment. Do not claim synthetic unit tests establish agent quality.

## v1.3.1 session observations

The [observability recorder](../docs/observability.md) can capture root, all agents and general tool events. Explicit `session-export` produces a schema-v2 observed session JSON object. It is not accepted by the v1 JSONL recorded-review bridge; retain and review it separately. Existing specialist v1 feedback, invocation exports and hash bindings are unchanged. The full Inspect runner remains outstanding.

## v1.4.1-RC Task Clerk offline evaluation

See [Task Clerk fixture and oracle guide](task-clerk/README.md) and [release traceability](../docs/task-clerk-validation.md). The default handback is compact Markdown; schema 1 is optional when the parent supplies it. The offline oracle checks independently transcribed observations against frozen synthetic truth. It does not retrieve tasks, invoke models or establish real tool effects.

## v1.5.0
Canonical recorded evaluation recognises `engineer-advanced` via recorder AGENTS. For synthetic scoring see `tests/test_engineer_reviewer_v150.py` and `tests/release_oracle.py`; this is test-only and cannot establish live independence or arbitrary semantic correctness. Matched trial protocol: [specification](../docs/specifications/tokenmiser-v1.5.0-engineer-reviewer-spec.md).

The strengthened test-only evidence lifecycle tests are in [`tests/test_evidence_lifecycle.py`](../tests/test_evidence_lifecycle.py). See the [fixture guide](../tests/fixtures/engineer-reviewer-v150/README.md) for limitations, reproduction and truth provenance.

## v1.5.4 specialist routing

The [routing guide](../docs/specialist-routing.md) describes `routing.py`, a read-only evaluator for schema-2 session exports (not v1 invocation JSONL). Authored policy cases are in `routing/cases.json`; replay tests use synthetic events, not model inference. Independently label assignments, bind the session hash, and inspect both requested routing and correlated child-start evidence. Capture completeness and independence remain unverified.

The current report also reports unmatched delegation outcomes and child events without treating them as requests. Reconcile them and unlabelled requests before drawing session-level conclusions; ambiguous identities and malformed or repeated requests cannot establish a passing route.

## Capability observations

`python3 -B evals/capability_audit.py inventory SESSION` or `score SESSION LABELS` reads existing private schema-2 exports without changing recording. See [capability validation](../docs/capability-validation.md) for labels, fixtures and manual adjudication. `--policy-version` selects known native exclusions; completion is not proof of effects, capability inventory or successful retrieval.

[`operation_routing.py`](operation_routing.py) adds independently labelled direct-operation routing duties, including parent bypass without delegation. See [direct execution audit](../docs/specialist-routing.md#direct-execution-audit). No recorder changes or additional capture are required.

## v1.6-Beta1 planning roles

The routing evaluators accept the twelve definition identities, including the planning roles `coordinator`, `create-plan` and `build-plan`: `evals/routing.py` takes its agent names from the recorder, and `evals/operation_routing.py` takes its roles from `routing.py`. The authored routing cases (`evals/routing/cases.json`) contain no planning-role case, and the observation helper in `evals/harness/observations.py` recognises the planning roles without running them. In `ALLOWED_PARENTS` (`evals/operation_routing.py`), the Coordinator is a permitted parent of the workers it dispatches, and the planners are permitted parents of Investigator and Task-Clerk only. The table has no entry for the planning roles themselves; its comment says that only the main thread starts a planner or a Coordinator. A live trial of the `tasks` group needs its own labelled cases, and no offline result establishes planning quality. See [task workflow](../docs/task-workflow.md) and [evaluation](../docs/evaluation.md#planning-and-task-workflow-v16-beta1).

An experimental local headless path now exists in `run.py` with 118 concrete partial cases, distinct profiles, 12 no-inference cases, bounded concurrency, default Linux namespace isolation an outer synthetic effect journal, executable assurance, distinct comparison treatments and sealed schema-3 storage; see [evaluation harness](../docs/evaluation-harness.md) for implemented cases and explicit omissions. This is not a replacement for the offline bridges.
