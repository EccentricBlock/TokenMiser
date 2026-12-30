# Evaluation and cost efficiency

[Home](../README.md) · [Runtime acceptance](runtime-validation.md) · [Maintenance](maintenance.md)

TokenMiser aims to reduce cost per accepted assignment, not simply per-token price. Use deterministic parsers, compilers, Git, formatters and test runners before spending inference on mechanical work. Haiku handles scoped evidence and documentation; Sonnet handles bounded engineering, diagnostics and review; Opus handles authorised high-risk/model-limited work, and the planning agents (Coordinator, Create-Plan and Build-Plan) request Opus by design, so a planned workflow spends Opus tokens up front. Keep small lookups local, isolate large contexts, and avoid routing every task through every agent. Cost savings are not yet measured. The experimental [runtime harness](evaluation-harness.md) now runs distinct ordinary-parent and specialist treatments on matched synthetic objectives, independently grades shared correctness and records host usage; native qualification and full scenario coverage are outstanding.

## Evaluation plan

1. Create representative, approved tasks in disposable fixtures: targeted/exhaustive KB, structural code discovery, secure implementation, test quality, code review and documentation. Preserve baseline, expected behaviours, known defects and independent acceptance criteria. Use the supplied cases and oracles first, then representative real workloads in non-production isolated workspaces.
2. Compare matched tasks using primary-only versus TokenMiser routing, with same baseline, permissions, tools, requirements and acceptance checks. Repeat with multiple independent invocations and record effective model/effort. Separate warm/cold cache and concurrency; use actual provider billing or subscription usage metrics where available. Do not extrapolate vendor API rates to subscription limits. No fabricated cost or quality results.
3. Assess exact evidence, false positives/negatives, missing requirements, approved scope, incident rates, test mutation kills (exclude invalid/equivalent/unrun), independent acceptance and rework. A more expensive run may be worthwhile if it avoids defects. Do not compare merely successful tool exits or line coverage.
4. Capture only approved metadata: assignment and invocation IDs, parent, model/effort, input/output/cache tokens, latency, actual tool calls, retries/escalations, validation outcomes, rework, incident references and final decision. Redact sensitive information; no automatic telemetry is installed. Record missing observations as unknown. Measure cost for all attempts including escalations and parent verification; compare total cost / independently accepted assignments, not successful model calls.

| Role | Key acceptance checks |
| --- | --- |
| Investigator | Exact excerpts, relevant findings, contradictory evidence, coverage vs trace, scope and no writes |
| Engineer | Approved change, no unrelated changes, security regression tests and independent acceptance oracle |
| Diagnostics | Reference suite passes, known defective variants rejected by actual identical test identities, no production modifications |
| Reviewer | Detect known defects, avoid false positives on clean counterexamples, verify actual changed baseline and mandatory evidence |
| Documentarian | Protected bytes preserved, accurate contract/commands, warnings and actual validation distinguished |
| Advanced tiers | Meaningful improvement for model-limited blockers without changing authority or replaying exhausted attempts |

Runtime acceptance must be observed independently of model handback; a static test suite does not demonstrate LLM accuracy or effective permissions. Record results and residual risk before using on sensitive systems. Escalate high-risk financial, cryptographic, concurrency and security decisions to the appropriate human/requester; quality gates are not relaxed to save tokens.

## Fixture integrity

The Diagnostics mutation evaluator checks the copied subject and candidate test-tree inventory, modes and contents before/after execution. Modification of the subject or suite makes that run invalid, not a mutation kill. Changes reverted within the run and hostile tests are outside this check; execute only reviewed candidates in an isolated disposable environment. Documentarian compares protected file/directory types, modes, inventory and bytes, including empty directories; its text checks remain fixture-specific. For source evidence, separate-baseline binding detects rehashed changed source; semantic correctness and actual retrieval still require independent assessment.

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Recorded review in v1.3.0

The [offline recorded review bridge](../evals/README.md) inventories recorder JSONL, flags conflicted/incomplete observations and aggregates explicit independent criterion judgements bound to exact observation and case hashes. It is role-independent; it does not replace Inspect AI, establish ground truth or measure live agent quality. The [full proposed evaluation design](specifications/agent-evaluation-framework-v1.0.md) remains the roadmap for native/bridged execution, isolated MCP fixtures, automated evidence/state scoring and comparative experiments.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

For lossless extraction acceptance and cost metrics, see [Task Clerk validation](task-clerk-validation.md) (v1.4.1 record). Do not treat a passing offline oracle as model fidelity.

## v1.5.0 evaluation
Use the [normative protocol](specifications/tokenmiser-v1.5.0-engineer-reviewer-spec.md#113-live-trial-design-and-economic-objective). Freeze synthetic truth outside agent context, independently adjudicate actual source/state/handbacks and effects. Match baseline/revised variants, both coordination routes, nested/fallback review and separately authorised Opus; at least two repeats per comparable scenario if approved. Include failed attempts, parent/child verification and remediation. Total observed attributable cost / unique independently accepted same-scope units; missing cost unknown, zero accepted undefined, no double acceptance. Record usage, latency, coverage, false positives and missed blocking defects; no savings from prompt sizes alone.

### Offline evidence lifecycle

The [fixture guide](../tests/fixtures/engineer-reviewer-v150/README.md) describes the constrained handback scorer and actual disposable Git-state checks. `tests/evidence_lifecycle.py` is test-only. It compares observed index/worktree state, exact dependency bytes and test/configuration identities; fixture authors define the closure and supply independent observations. A bare assertion of reuse cannot pass the legacy Markdown scorer. Synthetic trace tests do not demonstrate actual tool isolation or model behaviour.

## v1.5.4 routing adherence

Use the [routing evaluation protocol](specialist-routing.md) and `evals/routing.py` on explicit schema-2 session exports, with independently established expected routes and actual request-event IDs. Report unlabelled requests, unmatched outcomes/child observations, conflicting or unknown identities, missing child correlation and failed/denied attempts separately. Correct requested routes are not proof of executed child roles or task acceptance. Synthetic cases do not measure live adherence.

## Evidence-preserving retrieval (v1.5.6)

Use the [optional retrieval recipes](../references/retrieval.md) and [pilot protocol](../evals/cbm-pilot/README.md). The read-only `evals/cbm_utilisation.py` inventories existing private schema-2 session exports and scores independently labelled attempts; `evals/cbm_benchmark.py` aggregates a predeclared matched manifest. Captured response bytes are canonical recorded JSON bytes, not actual model tokens or wire usage. Missing capture, independent judgement, attribution or price stays unknown. No native/live results or savings are claimed.

The new experimental `evals/run.py` supports a limited headless execution path. See [evaluation harness](evaluation-harness.md); all existing offline commands remain unchanged.

## Planning and task workflow (v1.6-Beta1)

The `tasks` group has no measured cost or quality result. The runtime harness catalogue has no Coordinator, Create-Plan or Build-Plan case. The routing and operation-routing evaluators recognise the planning roles, but their authored cases do not include any planning role, so they cannot score a planned run. `tests/test_plan_tool.py` checks the plan helper offline; it does not evaluate plan quality.

A trial of the workflow should compare a matched objective run once through the workflow and once through a single ordinary agent, with the same baseline and acceptance criteria. Record, for each attempt, the planner, Coordinator and executor usage separately, with missing usage marked unknown; the number of tickets closed with evidence and passed gates; review verdicts and remediation rounds; and any blocked, failed or unknown write. Report cost per independently accepted ticket, not per planner call. No saving is claimed until such a trial exists. See [task workflow](task-workflow.md) and [limitations](limitations.md).
