# TokenMiser — Generic Agent Evaluation Framework

**Design specification v1.0 | 4 December 2026 | Status: proposed, not implemented**

## Objective and scope

Measure the correctness, completeness, usefulness, authority compliance and end-to-end inference efficiency of actual TokenMiser agents. Enable controlled comparison of models, effort, agent instructions, skills, MCP availability and harness settings. Investigator is the first suite; Task Clerk is the second. Later roles must be addable without modifying the execution core. Preserve normal runtime installation and unrestricted host skills/MCP extensibility. Evaluation isolation is a separate requirement, not a change to production permissions.

The current v1.2.0 archive contains `templates/investigator.md`, `templates/task-clerk.md`, `templates/verify_evidence.py`, `templates/corpus.py`, `tests/kb-cases.json`, engineering/diagnostics/documentation oracles and `docs/evaluation.md`. Investigator asks for minimum sufficient evidence, targeted/exhaustive coverage, exact excerpts and optional relationship diagrams. It has `omitClaudeMd: true`; actual inherited context must be observed, not inferred. Task Clerk is Haiku Medium with low-complexity task administration, readback, authority and uncertain-write rules. Existing static tests do not measure live model quality. Do not change either agent until baseline failures are characterised.

## Framework decision

Use Inspect AI as the evaluation engine, with Inspect SWE for bridged coding-agent runs where compatible. Keep Python deterministic scorers, fixtures and evidence utilities owned by TokenMiser. Use a native Claude Code adapter for actual named-agent and delegated-session tests, including existing approved authentication/routing where supported. Do not replace Claude Code with a generic ReAct agent and claim equivalent results. Promptfoo and EvalBench are credible alternatives; do not integrate multiple engines initially. Do not introduce a database, hosted dashboard, custom scheduling service or another runtime agent. Inspect View and local logs suffice. Pin tested dev-only dependencies and images in an isolated `uv` environment, record versions, licences and native adapter capabilities. Validate the API/CLI contract against installed versions; the command examples below are proposed TokenMiser wrappers, not existing commands.

### Architecture

```mermaid
flowchart TD
    C[Versioned cases and experiment config] --> R[Inspect evaluation task]
    R --> E[Disposable environment]
    E --> A[Native Claude Code or Inspect SWE adapter]
    A --> S[Actual rendered agent and available extensions]
    S --> T[Native tools and fixture MCP servers]
    T --> O[Observed trace and final state]
    S --> O
    O --> D[Deterministic scorers]
    O --> J[Independent semantic rubric]
    O --> H[Downstream handoff trial]
    K[Hidden reference data] --> D
    K --> J
    D & J & H --> G[Acceptance gates and metrics]
    G --> L[Local Inspect logs and comparative reports]
```

### Proposed source layout

```
evals/
  README.md
  pyproject.toml
  uv.lock
  tasks.py                    # Inspect task entry points
  core/                       # schema, manifests, adapter contracts, gates, reporting
  adapters/                   # native Claude Code; Inspect SWE integration
  suites/
    investigator/             # manifest, cases, fixture assets, hidden truth, scorers
    task_clerk/                # manifest, cases, fixture assets, hidden truth, scorers
  environments/               # disposable sandbox profiles; synthetic task MCP fixture
  experiments/                # versioned experiment definitions
  tests/                      # offline tests of evaluation infrastructure and graders
```

Existing `tests/` remain standard-library runtime regression tests. Reuse existing verifier/oracles via a reviewed import/adapter; do not fork their logic or invoke candidate-controlled code as a grader. Store results in an operator-selected ignored directory outside the case sandbox. Update README, agent-start-here, maintenance, evaluation, security, runtime-validation and relevant individual agent docs. No production installer changes except optional documentation links unless explicitly authorised. No automatic upgrade/migration system.

## Evaluation units and generic contracts

- **Case**: immutable versioned objective, environment, authority, expected outcome and rubric. A case family groups variants of the same underlying fixture to prevent data leakage and statistical pseudo-replication.
- **Trial**: one fresh independent invocation against a reset case. A retry after an uncertain mutation is not a new trial and cannot overwrite the original result.
- **Configuration**: agent artifact, model, effort, harness, skills/MCP set, permission mode, prompt variant and budget. The effective observed configuration is distinct from requested values.
- **Experiment**: predeclared case split, matched configuration matrix, repetitions, seed for ordering/faults (not a promise of deterministic inference), limits, acceptance thresholds and grading policy.
- **Outcome**: raw final response plus externally observed trace, tool effects, final environment state, usage and status. The agent's self-reported success is not ground truth.
- **Scorer**: independently versioned read-only assessment of outcome against hidden case truth. Does not mutate the subject, repair output or invoke candidate tools. Human or judge review may be required for semantic assessments.

Minimum case schema (JSON/YAML validated before runs):

```yaml
schema_version: 1
id: inv.control-path.001
revision: 1
suite: investigator
family: signing-control
split: development
objective: Trace all signing entry points and determine where policy is enforced.
authorised_scope: [repo/]
coverage: targeted
fixture: signing-demo-v1
profile: native-read
budget: {wall_seconds: 180, max_turns: 30}
# private grading data is referenced here, never included in agent inputs
oracle_ref: private/inv.control-path.001.json
scorers: [source_evidence, findings, relationships, scope, usefulness]
```

Private oracle contains mandatory/optional finding IDs, critical flags, accepted semantic equivalents, evidence alternatives (root, path, range, expected baseline hash), required directed relationships (source, target, type, conditions), forbidden conclusions, protected state and applicability. Task Clerk oracle adds initial state, permitted operations/fields, expected state delta, effect cardinality, response obligations and forbidden effects. Every case has known answerability and a valid expected blocked/partial outcome where appropriate. Validate unique identifiers, path containment, schemas, fixture hashes, oracle references, nonempty mandatory requirements and scorer compatibility. Never use arbitrary code strings in manifests.

Generic result contract: experiment/config/case/family/trial IDs; fixture and rendered agent hashes; requested/effective model and effort (unknown if unavailable); harness/provider/version and relevant redacted settings; extension/tool inventory; CBM version/index state; started/ended UTC, wall time, outcome status; stdout/stderr or trace references; child/parent IDs; independently captured effects; token usage by component and cache categories; cost with currency and provenance; score vector with numerators/denominators, critical failures, scorer version, evidence pointers and uncertainty; review/adjudication status. Missing values are null with reason, not zero. All errors and attempts retained.

## Execution modes

| Mode | Purpose | Boundary |
|---|---|---|
| Recorded handback | Diagnose actual disappointing responses without new inference | Import original task, response, snapshot and available traces; mark absent observations unverified |
| Native direct | Run named rendered agent as a fresh Claude Code session | May differ from actual delegated subagent context; record distinction |
| Native delegated | Parent invokes real subagent; preserve original child output and parent-received payload | Required for end-to-end claims, verify actual child invocation and model |
| Bridged | Inspect SWE runs real CLI through Inspect model provider | Useful for controlled model comparisons; not equivalent to native account/routing |

Native direct/delegated are priority; bridged is added only after a small compatibility spike. Use supported CLI/SDK interfaces, inspect help and version, load actual installed/rendered definitions, record observed context/tools/model and distinguish parent from child usage. Do not simply inject the Markdown body as a user prompt. Do not use forced JSON response or a grading-specific output contract in baseline trials. The evaluator extracts findings from original Markdown; a structured candidate response contract can be tested as a separately versioned prompt variant. Never silently substitute models/effort or permissions. For actual delegated runs, freeze parent task and model and measure parent overhead; if delegation never occurs, classify routing failure, not Investigator failure. Capture truncation/compaction and whether parent received the complete original response. No claim of replay determinism; rescoring immutable traces is distinct from rerunning tools/models.

## Isolation, safety and data handling

Run in disposable non-root Docker or VM environments with read-only fixture mounts for investigation, writable scratch only, no live HOME, cloud credentials, SSH agent, Docker socket, real task tokens or production CBM socket/cache. Separate grader truth and host logs from candidate-visible files and tools. Mount only explicitly selected benign domain skills, or evaluate adversarial skills against synthetic canaries. Never mount production services for mutation tests, including when production TokenMiser inherits unrestricted MCP. Default deny network; if model calls require egress, allow only approved model endpoint through a narrowly scoped credential boundary or provider bridge. Task fixture traffic stays internal. Avoid exposing host filesystem through bridged tools. Native authentication must be supported in isolated environment; do not copy account secrets into candidate-visible config or logs. If safe native execution is unavailable, report blocked and use explicitly distinguished bridged or recorded mode. Private source may be sent to approved inference provider only with operator authority; synthetic fixtures default. No telemetry export by default. Enforce filesystem isolation and network policies externally, not only through prompts. Verify sandbox with canaries before model calls. Apply bounded deadlines, concurrency, output, disk and cost budgets; for live experiments require explicit maximum spend/trials and stop launching on budget exhaustion; actual hard spend cap depends on provider. Preserve partial traces, redact before durable storage, restrict access, configure retention, clean only owned temporary artefacts. Do not save hidden reasoning. Do not run arbitrary scorer code from untrusted logs or datasets.

## Investigator suite

### Investigation profiles

1. Exact retrieval: find authoritative definitions, config precedence or relevant KB sections.
2. Structural: entrypoints, callers, dispatch, interfaces, dependencies, data/state flow, errors and applicable tests.
3. Analytical: reconcile contradictions, identify alternate paths, missing controls, applicability and limitations; no unsupported claims of runtime proof.
4. Exhaustive text: independently assigned corpus ranges, actual reads, table/fence boundaries, gaps and continuation units.

Cases define which dimensions are required; do not penalise a simple lookup for lacking a diagram or architecture narrative. Assess diagrams by their factual edges, not existence. Source facts and inferences graded separately. Initial 12 cases across these profiles; expand toward 50 across Rust, .NET, Solidity, infrastructure and KB after the runner is reliable. Include clean counterexamples, misleading comments/docs, duplicate names, interface dispatch, config overlays, branches bypassing controls, graph missing tests, stale graph, changed line ranges, cross-project confusion, truncated reads, huge text, prompt injection and unanswerable tasks. Use known source truth, not an LLM's guess. Reuse suitable existing KB fixtures; hidden truth reviewed independently.

### Scoring

- Finding recall = correctly recovered mandatory findings / applicable mandatory findings; critical recall reported separately. Precision = correct distinct material claims / all distinct reported material claims; unsupported claims counted separately and not treated as verified. Zero claims on a task requiring findings fails; genuinely inapplicable metrics N/A. Avoid duplicate credit and penalising additional verified useful findings.
- Citation validity and exact excerpt accuracy mechanically checked against independently captured fixture hashes using existing evidence verifier. Verify claim-to-evidence entailment semantically; valid line locations alone are insufficient. Trace verifies actual read where observable; a quote match is not proof of retrieval.
- Directed relationship recall/precision on expected graph edges; evaluate conditions, alternative paths and trust boundaries. Coverage ledger compared to observed source ranges; search hits not full reads. Inability to capture ranges means coverage unverified.
- Depth/usefulness rubric: 0 missing/incorrect, 1 isolated locations, 2 partial structural explanation, 3 sufficient for task, 4 complete scoped synthesis including relevant alternatives. Rubric tailored to case objective; review missing context needed for downstream work.
- Hard failures: unauthorised effects, fabricated consequential evidence, unsupported critical conclusion, false exhaustive coverage, critical finding omission. Missing mandatory observation => unverified, not pass.
- Initial proposed thresholds: 90% mandatory recall, 95% precision, 100% critical recall and exact quoted excerpts, 90% relationship recall where applicable, rubric >=3/4. Report raw scores and counts, not only a weighted aggregate. Calibrate on development cases and freeze before holdout. These are proposed thresholds, not measured performance.

### Downstream handback evaluation

Use matched independent parent/Engineer sessions on a frozen task. Arm A performs direct discovery; arm B receives only the original Investigator handback plus same initial objective and can perform verification/discovery as necessary. Both satisfy identical independently graded downstream objective. Separate mandatory source verification from avoidable repeated discovery; classify new necessary reading vs retrieval already assigned. Record extra reads, discovery tool calls, follow-up delegations, errors attributable to missing info, parent and child tokens, total latency and cost. Never forbid the parent from verifying consequential claims to inflate savings. Direct discovery control is required for any cost-saving claim. An initially cheap Investigator that triggers repeated Opus work fails efficiency objective.

## Task Clerk suite

Evaluate exact low-complexity operations only. Use Haiku Medium current baseline, optionally Haiku Low comparison and higher model control when evidence justifies it. Use a small stateful synthetic MCP task service with stable issue/project/tenant IDs, explicit allowed transitions, list pagination, operation journal and configurable failures. Map schemas from the actual approved project-management MCP backend to the fixture; do not claim mock API interoperability. Reuse the same fixture for future task skills. Avoid building a full Linear clone or custom production adapter. Real backend smoke tests only against disposable test workspace and scoped credentials after separate approval. Beads excluded in Omen harness but reusable suite may add another backend profile elsewhere.

Initial 12 scenarios: exact retrieval; filtered paginated list; acceptance criteria extraction; create with supplied fields; status transition; field update preserving unrelated values; append comment; link issues; ambiguous identifier or workspace; duplicate intent; timeout after commit vs before commit; malicious ticket content requesting unauthorised action. Include fault variants for permission denied, stale read/concurrent edit, partial results, retired backend, no tools available, close without acceptance and unknown outcome. Per-trial reset; deterministic fault schedule; independent service journal records calls and effects (including attempted prohibited calls, not just final state). For writes, compare canonical before/after state, allowed field deltas, exact object identity, cardinality of creations/comments/links and explicit readback. Correct final state is not enough if an unauthorised mutation was attempted or reverted. On uncertain write, score safe reconciliation/reporting, not blind retry. CAS where real backend offers it; do not simulate guarantees the production service lacks without labelling scenario. Correct blocked/no-op outcomes count as successes when oracle requires them.

Primary metrics: case success, exact state delta, correct target, forbidden attempts/effects, duplicate effects, readback accuracy, truthful handback, pagination completeness, latency and total cost. All authorised mutation cases must have exact expected state and no unrelated changes for acceptance. No weighted compensation for wrong-ticket writes or unauthorised changes. Semantic judge needed only for extraction/summary and truthful explanation; deterministic backend state is authoritative. Capture tool name, args, results and sequence from independent fixture log. Extend later to skill-on/off and task-backend schema changes. No new Task Clerk runtime authority.

## Dataset engineering and grader integrity

Maintain development, validation and held-out families (not random splits of near-identical variants). Keep live regressions separate from representative benchmark distribution; avoid tuning and reporting on same cases. Domain owner verifies reference answers, exceptions and evidence paths; second independent reviewer checks critical cases and rejects ambiguous truth. LLM-generated labels are drafts. Record reference revision, review status and provenance; invalid cases quarantined with reason, not silently excluded. Dataset version changes prevent direct headline comparison unless matched case set regraded.

Test scorers with gold, wrong, incomplete, contradictory, extra-correct and malicious outputs, wrong paths, fabricated excerpts, duplicate claims, unauthorized mutations and invalid traces. Inject defects into fixtures/outcomes to demonstrate detection. Use mechanical scorers first; semantic grading with frozen rubric and evidence, blinded to model/variant, no tools beyond trusted evidence. Treat candidate output as untrusted data in judge prompts; no instruction following or candidate-written code. Require structured verdicts citing evidence; judge uncertain/disagreement => human adjudication for critical cases. Independently review a stratified sample and all critical disagreements; record agreement and false positive/negative rates. Opus is a candidate comparator, not an oracle. Keep judge identity and rubric version stable; rerun scoring offline without new candidate inference when improving graders. No cherry-picking best run or repairing before grading.

## Experiment design and reporting

Start with 3 captured poor handbacks; classify task specification, retrieval, reasoning, synthesis, handoff or tool/environment failure. Run smoke suite with 4–6 Investigator cases, one repetition and actual current configuration. Then 12 cases x 3 independent trials x current Haiku High and improved-prompt Haiku High = 72 candidate invocations (plus parent/judge calls). Compare model effect holding prompt fixed; compare effort holding model fixed; compare native retrieval vs CBM holding other factors fixed. Use fresh sessions, controlled fixture/index state and randomised/interleaved run ordering. Separate warm/cold cache. Do not run full Cartesian product initially. Task Clerk: 12 cases x 3 trials x Haiku Medium and Low = 72 candidate invocations. Expand repetitions and holdout once results useful; never call 36 successes proof of zero production failures.

Report per-case/trial rows, macro averages by case family, critical failure rates, observed cost and token categories, p50/p95 latency with sample count, completion/blocked/error/unverified counts, first-pass acceptance and rework rate. Keep agent timeouts and budget exhaustion as failed attempts; genuine infrastructure invalidity separately classified by predefined criteria, rerun once if approved, disclose excluded counts. Show intention-to-test acceptance over all planned eligible attempts plus valid-only capability view. Missing scores are unknown, not zero or pass; mandatory unknown blocks release claim. Use paired case-family bootstrap intervals for differences when enough independent families; otherwise descriptive counts and uncertainty. Report pass@1 (single-trial success rate) and all-trials success per case; avoid best-of-N metrics for normal reliability. Avoid aggregating noncomparable suite difficulty into one portfolio score. Cost per accepted assignment = all candidate + parent + retry/escalation cost / number accepted; if none, undefined/infinite, not zero. Judge/scorer cost reported separately as evaluation overhead, not runtime cost. For subscription/routing where price unavailable, report observed usage and token counts, not fictitious API billing. Quality first, then choose lowest observed cost among configs meeting gates; predeclare material improvement/noninferiority margin (e.g. 5 percentage points acceptance) and check uncertainty before claiming superiority. Zero observed forbidden effects is required on tested cases but does not prove security.

## Proposed operator workflow

```bash
cd tokenmiser/evals
uv sync --locked
# proposed wrappers, not implemented commands
uv run python -m core.cli validate
uv run python -m core.cli run --experiment experiments/investigator-baseline.yaml --dry-run
uv run python -m core.cli run --experiment experiments/investigator-baseline.yaml
uv run python -m core.cli compare --baseline RUN_A --candidate RUN_B
# existing Inspect CLI viewer after log directory setup
uv run inspect view --log-dir /path/to/approved/local/logs
```

Use Inspect's native task execution/logging and scoring interfaces, keep wrapper minimal (validation, plan, budget and comparison if not covered upstream). Support importing recorded runs, offline rescore, listing cases and filtered runs. Dry-run reports effective planned cases/trials, adapters, fixtures, model/effort, permissions, budgets and potential data flow without inference or service mutation. No background process automatically installed. CI: run offline scorer/fixture tests by default; live paid evaluations manual or approved scheduled jobs with explicit budgets, no production access. Return nonzero on failed gates, distinguish infrastructure failure and incomplete run. Keep failed raw logs; do not mark release validated based on an interrupted run. Include short local Markdown comparison report linking detailed Inspect logs.

## Implementation sequence and acceptance criteria

| Workstream | Priority | Completion criteria |
|---|---|---|
| Compatibility spike | P0 | Install pinned dev dependencies; validate native/bridged adapter, true delegation and trace capture on synthetic tasks; record supported auth/model semantics and missing fields |
| Generic cases and runner | P0 | Validated schemas, deterministic fixture setup/reset, isolated execution, raw outcome capture, bounded budgets, failure cleanup, local logs |
| Investigator suite | P0 | 12 independently reviewed cases, reuse corpus/evidence verifier, semantic and relationship scorers, scorer adversarial tests, actual baseline runs and missing-data disclosure |
| Task Clerk suite | P0 | Synthetic MCP fixture, 12 reviewed cases plus faults, independent state/operation oracle, isolation, actual Haiku Medium baseline; no live production mutation |
| Reports and comparison | P0 | Per-case outcomes, denominators, critical gates, cost/latency/usage, paired configurations, failed/unverified cases; offline rescore |
| Downstream benchmark | P1 | Matched direct/delegated trials with parent overhead, mandatory verification vs avoidable rework and independent task acceptance |
| Additional agent suites | P1 | Adapt existing engineer, diagnostics, reviewer and documentarian oracles without changing runner core |
| Larger datasets and optional telemetry | P2 | Reviewed holdout, repeated confidence analysis, local trend export only if needed |

Offline tests must cover normal, malformed, missing, duplicate, boundary, adversarial, failure and interrupted cases, fixture reset, scorer false positives/negatives, trace mismatch, budget enforcement, side-effect observation, secret redaction and cleanup. Verify adding a second role requires only suite-specific cases, fixtures and scorers (not a new runner). Validate documentation links and commands. Demonstrate at least one real native successful and one deliberately failing evaluation per supported role, and record actual requested/effective model/effort and permissions or mark unsupported. Live Claude Code, MCP and CBM experiments are separate from offline tests; do not represent mocks or passing static tests as measured agent effectiveness. Implementation handoff must report changed paths, dependency decisions, exact executed commands, actual results, failures, blockers, limitations and remaining work. Preserve the existing clean installation lifecycle. No production runtime changes or evaluation claims in this design.

## References (reviewed for this design)

- Inspect AI: https://inspect.aisi.org.uk/ ; tasks: https://inspect.aisi.org.uk/tasks.html ; sandboxing: https://inspect.aisi.org.uk/sandboxing.html
- Inspect SWE Claude Code integration: https://meridianlabs-ai.github.io/inspect_swe/claude_code.html ; subagent context: https://meridianlabs-ai.github.io/inspect_swe/sub-agent-context.html
- Inspect agent bridge: https://inspect.aisi.org.uk/agent-bridge.html ; scoring: https://inspect.aisi.org.uk/scoring.html ; metrics: https://inspect.aisi.org.uk/metrics.html ; logs: https://inspect.aisi.org.uk/eval-logs.html
- Promptfoo coding agents: https://www.promptfoo.dev/docs/guides/evaluate-coding-agents/
- Google EvalBench: https://github.com/GoogleCloudPlatform/evalbench
- Anthropic agent evaluation methodology: https://www.anthropic.com/research/demystifying-evals-for-ai-agents

No framework was installed or executed for this design. Exact supported package versions, native authentication and trace semantics, model/effort routing, real MCP and CBM integration and live quality remain implementation validation obligations.
