# v1.5.4 Final — specialist-first routing corrective review

Supersedes [RC1](release-v1.5.4-rc1.md). The RC1 archive was verified against its published SHA-256 (`ce411b8325b0aaae938f813ed528103eaed608fc77798e6478f54bd8a7164d91`). This is a controlled-evaluation release, not proof of live compliance.

| Finding | Correction | Regression |
|---|---|---|
| F01: selective rules remove the responsibility map for absent roles; generic substitution may be ambiguous | Always-present compact role map and explicit Reviewer default for independent technical verification; distinguish mixed scopes and genuine ambiguity | `test_role_precedence_remains_visible_when_specialist_not_installed`, selection matrix |
| F02: conflicting caller names across the session can receive an observed pass | Treat contradictory caller identity as unknown | `test_conflicting_caller_identity_and_invalid_request_never_pass` |
| F03: root event with named worker but no actor ID can gain root credit | Root requires absent actor ID and agent type; named root evidence is ambiguous | Same test |
| F04: invalid request outcome or premature child ID receives positive credit | Require observed request outcome and no returned ID; require unique operation and caller identity for positive credit | Same test; `test_duplicate_operation_and_malformed_terminal_are_not_clean_passes` |
| F05: unmatched terminal failures, denials and child observations disappear | Report unmatched events in inventory and score, without fabricating requests or evidence of execution | `test_unmatched_outcomes_and_children_are_visible_not_counted_as_requests` |
| F06: missing requested target can be treated as actual-child conflict; malformed denial can be credited | Missing target remains unknown; denial requires observed failure outcome | Missing-target and malformed-terminal regressions |
| F07: unconstrained ancestry traversal and repeated operation scans | Bound ancestry to 64 identities; precompute per-operation request counts; reject blank/control-character identities | `test_invalid_identity_inputs_and_bounded_ancestry`, duplicate-operation regression |
| F08: CLI reader errors can reflect private paths | Return fixed evaluator diagnostics or exception type, never arbitrary reader exception text | Private CLI input contract |
| F09: RC1 and Final share version but differ in managed hashes | Explicitly require owning RC1 archive for clean removal; no automatic adoption or migration | Installer lifecycle checks |

No runtime router, host policy change, capture widening or new dependency. `evals/routing.py` still consumes the existing schema-2 export and schema-1 label format; additive report fields distinguish unmatched observations. Labels are cooperative, not authenticated. The root identity heuristic is intentionally conservative for named root sessions. Matching child start is not completion, authority, independence or permitted effects. Missing or orphaned events must be reconciled independently; a labelled observed-pass cannot certify a whole session. No live Claude Code runtime or authorised inference was available. Prior CBM/knowledge and all historical acceptance limitations remain unchanged. No host files, hooks, user state, commits or pushes changed. See companion logs for actual test execution and outstanding checks; no historical test result is current evidence.
