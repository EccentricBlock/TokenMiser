# Evaluation and cost efficiency

[Home](../README.md) · [Runtime acceptance](runtime-validation.md) · [Maintenance](maintenance.md)

TokenMiser aims to reduce cost per accepted assignment, not simply per-token price. Use deterministic parsers, compilers, Git, formatters and test runners before spending inference on mechanical work. Haiku handles scoped evidence and documentation; Sonnet handles bounded engineering, diagnostics and review; Opus handles authorised high-risk/model-limited work. Keep small lookups local, isolate large contexts, and avoid routing every task through every agent. Cost savings are not yet measured.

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

The recorder is **off by default** and independent of agent/CBM installation. Explicit enablement adds owned command hooks to project-local `.claude/settings.local.json`; it never alters global settings or agent prompts. Disable it using the original recorder before replacing the release; disable retains corpus data. See [recorder documentation](recorder.md) for commands, privacy, retention, hook correlation and live validation.

## Recorded review in v1.3.0

The [offline recorded review bridge](../evals/README.md) inventories recorder JSONL, flags conflicted/incomplete observations and aggregates explicit independent criterion judgements bound to exact observation and case hashes. It is role-independent; it does not replace Inspect AI, establish ground truth or measure live agent quality. The [full proposed evaluation design](specifications/agent-evaluation-framework-v1.0.md) remains the roadmap for native/bridged execution, isolated MCP fixtures, automated evidence/state scoring and comparative experiments.

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. Managed OKF operations are blocked; do not interpret offline schema or fixture success as publication or live model acceptance.

For lossless extraction acceptance and cost metrics, see [Task Clerk RC validation](task-clerk-validation.md). Do not treat a passing offline oracle as model fidelity.
