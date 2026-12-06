# TokenMiser v1.4.1 — final review

Reviewed the exact v1.4.1-RC and v1.4.0 final archives, supplied Task Clerk specification and approved clarification decisions. This is author review, not independent Reviewer/Diagnostics judgement. Final distribution naming is explicitly requested, not empirical acceptance. No production Python changes except installer identity; no new permissions, models, dependencies, runtime helpers or backend integrations.

| Finding | Severity | Correction and evidence |
|---|---|---|
| Transcribed-only oracle could miss malformed/duplicated actual handback | High | Test-only `assess_simple_handback` checks raw Markdown, typed unique-key JSON and independent scope/calls/effects/terminal evidence. Complex handback still needs independent review. |
| Unknown write outcome equated with empty effects | High | T26-timeout records unknown, not empty; regression rejects false no-effect evidence. |
| Complete structured result could contain partial coverage, null record, drifting snapshot or continuation | High | Optional result schema rejects contradictory completeness and nonempty not-found. Embedded collection cannot duplicate pages; fragment state/text constraints. |
| List pagination fixture lacked details and per-task comment terminal evidence | High | T12/T13 source fixtures now contain detail and independent per-task collection pages; source-derived tests detect stub and association loss. |
| Administration fixtures limited to update/timeout | High | Five synthetic state/trace cases: create, comment, relationship, duplicate intent, unknown write. Reject unrelated changes, fabricated report, missing/extra calls. |
| Cost denominator could count repeated accepted attempts or incomplete delivery | Medium | Distinct assignment/attempt IDs; duplicate accepted assignments and partial/blocked/conflict acceptance rejected; failed attempts and unknown costs retained. |
| Markdown lacked explicit completeness basis and projected identity | Medium | Four compact headers, explicit scoped identity and association, exact labelled strings, partial withheld collections. |
| Excessive repeated prompt text | Medium | Consolidated prompt retains role, administration, incident, extension and knowledge boundaries. Word count only, no provider token claim. |
| Continuation accepted non-string revision and invalid Unicode | Medium | Require nonblank string revision and valid Unicode; existing gap/overlap/revision checks retained. |
| Extract request schema permitted no admitted source | Medium | Nonempty admitted sources and unique nonempty target source IDs; actual admission remains parent responsibility. |
| Nested routing unclear | Medium | Explicitly route worker requests via parent; preserve leaf/worker exclusions and installer prefix. |
| Historical audit and release identity ambiguous | Low | Correct stale managed-OKF statement, distinguish historical logs, final installer identity and prior-installer removal policy. |

Tests: `tests/test_task_clerk_final.py`, `tests/test_task_clerk_rc.py`, `tests/fixtures/task-clerk/`, optional schemas in `evals/task-clerk/`. See [acceptance matrix](task-clerk-validation.md) and companion validation evidence. Synthetic positive controls are not actual model outputs or actual backend transitions. Partial-result and provider failure variations remain; live fidelity, effective permissions, actual costs/latency and independent review unverified. User-requested final label does not certify production readiness.
