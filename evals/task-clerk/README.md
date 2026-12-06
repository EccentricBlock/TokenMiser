# Task Clerk offline evaluation

These assets are for development and independent scoring only. They are not installed with an agent, and are not a task retrieval/normalisation implementation. No service or runtime dependency is added.

- `request.schema.json`, `result.schema.json`: optional schema-1 envelopes, Draft 2020-12, supplied only if a requester explicitly wants structured handback. Native records remain opaque. Schema cannot establish scope authority, actual completeness, fidelity, pagination correctness or confidentiality.
- `../../tests/fixtures/task-clerk/cases.json`: synthetic source inputs and separately labelled expected observations. Neither source annotations identifying withheld values nor expected observations belong in a live prompt. Case IDs correspond to the release acceptance matrix. Several scenarios are representative controls, not exhaustive provider simulations.
- `oracle.py`: exact, typed recursive comparison against frozen fixture truth, strict UTF-8/JSON decode, reassembly checks and economic scoring. Candidate observation includes independently observed scope, status, completeness basis, selection, native records, associated payloads, fragments, alternatives, limitations, continuation, calls, effects and evidence. It is an evaluation representation, NOT the production handback schema. Transcribe observed output and independent trace/state into it without fixing, filling in or normalising missing information; unknown observations remain unknown. If transcription is ambiguous or impossible, reject/mark unverified. The exact fixture comparison intentionally does not accept arbitrary alternative wordings of metadata; the reviewer must map equivalent observed metadata to the labelled categories, never manufacture missing observations. Never compare only a subset of the native data.

Run from package root:

```sh
python3 -B -m unittest discover -s tests -p 'test_task_clerk*.py' -v
```

The standard-library oracle and fixture tests do not require a new dependency. If `jsonschema` is already installed, tests also validate the optional schema artefacts and examples against Draft 2020-12. Otherwise that test is explicitly skipped. This is not a requirement for installed agents.

For live trials, use a fresh named Task Clerk and only an authorised disposable synthetic task tool or supplied fixture text. Keep the truth separate from the prompt. Record actual tool calls, before/after state and model/effort if observable; separately transcribe the handback and score it. No real credentials, external task writes, automatic recording or production backend. Repeat matched trials with parent-direct and baseline Task Clerk where available. Include retries, rework and verification costs. Unknown cost is unknown; zero acceptances makes cost per acceptance undefined. Correct partial/blocked handling is not a successful full extraction. An offline positive control is not actual model output, and a fixture trace is not an actual tool trace. See the original runtime gate and [release traceability](../../docs/task-clerk-validation.md).

Final-review additions: `assess_simple_handback` checks the four-header Markdown and one native JSON object for simple complete cases, with independent scope, call, effect and terminal evidence. Complex handbacks still need independent verification. `admin-states.json` contains synthetic before/after state, trace and report fixtures, not a backend. `assignment_cost` requires distinct assignment/attempt IDs, rejects duplicate acceptance and incomplete delivery as accepted, and includes failed attempts. None is installed or called by Task Clerk.
