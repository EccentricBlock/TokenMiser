# TokenMiser changelog since v1.2.0

The entries describe cumulative release changes; they are a proposed commit log, not an assertion that Git commits were created.

## v1.3.0 — recorder integrity and recorded evaluation

Suggested commit: `fix(recorder): harden corpus integrity and add offline evaluation bridge`

- Bind invocation metadata to the session/tool-use identity; reject malformed/duplicate-key JSON and invalid feedback identities.
- Preserve first observations and flag conflicting agent types, requests, terminal results and historical/live overlap rather than silently mixing sources.
- Distinguish post-only requests, known permission mode and caller-context effort; mark repeated handbacks and reused lifecycle identities ambiguous.
- Restrict default parent-text export in auto/unknown modes; add explicit `--include-unclassified` and exclude empty/conflicted pairs by default. Preserve export schema fields during literal redaction.
- Recover exact interrupted hook publication/removal using disabled pending intents; compare settings bytes before publication; fsync directory and bound hook lock waits.
- Require disabled recording for destructive prune; retain lifecycle evidence linked to retained records.
- Add a generic offline corpus inventory and independent rubric review bridge with hash binding, explicit unknown/critical criteria and deterministic outcome aggregation.
- Retain the evaluation framework design, add operator/maintenance documentation and regression tests. No model or production permissions changed. Full Inspect/native execution is not implemented.

## v1.2.2 — feedback and corpus export

Suggested commit: `feat(recorder): add feedback and evaluation corpus export`

- Add separate immutable human/agent assessment records, failure categories and candidate selection.
- Add private selected JSONL export, explicit sensitivity acknowledgement, no overwrite, literal redaction and incomplete filtering.
- Preserve raw observations and identify all exported records as requiring human review, not ground truth.
- Extend management skill, recorder documentation and regression suite.

## v1.2.1 — opt-in invocation recording

Suggested commit: `feat(recorder): add opt-in sub-agent invocation recorder`

- Add project-local Claude Code hooks with disabled-by-default basic/full capture and role selection.
- Record delegated prompts, parent tool results, dedicated handbacks, stop/failure events, available metrics and bounded transcript snapshots.
- Add private project-separated filesystem storage, concurrency locking, quota, retention, historical import, status/list/show/disable and chat management.
- Preserve unrelated hook settings and corpus on disable; add documentation and replay-based regression coverage.

Baseline v1.2.0: eight specialist agents, Haiku Medium Task Clerk, inherited host skills/MCP, no mandatory CBM release digest/version gate, unified management and named repository collections. These remain unchanged in v1.3.0 apart from release identity.
