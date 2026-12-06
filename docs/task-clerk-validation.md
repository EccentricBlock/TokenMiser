# Task Clerk v1.4.1 — validation and traceability

## Release scope and evidence

Approved contract: [specification](specifications/tokenmiser-v1.4.1-task-clerk-spec.md). This is the consolidated contract incorporating the operator's clarification decisions; the original separate 419-line source could not be copied byte-for-byte from Project storage. The user-approved Markdown default supersedes mandatory schema-1 handback; optional schemas are provided for explicit structured requests. No new runtime parser, adapter, model, permission, backend, worker, or service. Installer version `1.4.1` is the only changed production Python code. Independent component versions and historic OKF gaps remain unchanged.

Recovered fresh v1.4.0 baseline: `python3 -B -m unittest discover -s tests -v`, 351 tests passed in 263.980s (exit 0). See accompanying baseline log. Prior historical 351-test log is separate. Actual release validation log is distributed separately from the archive; no model execution is implied. A separate Reviewer/Diagnostics agent and authorised Claude Code runtime were not available in this environment (`claude` not on PATH); actual independent review, live fidelity, effective tool isolation and empirical cost gates remain open. Do not claim complete model fidelity or savings.

## Correction register

Abbreviations: `TC` = `templates/task-clerk.md`; `D` = `templates/delegation.md`; `Guide` = `docs/task-clerk.md`; `O` = `evals/task-clerk/oracle.py`; `F` = `tests/fixtures/task-clerk/cases.json`; `R` = `tests/test_task_clerk_rc.py`. References below identify exact named files/tests and fixture IDs; line-level references are in the companion inventory. Static instructions and synthetic tests are not behavioural validation.

| ID | Change / evidence | Acceptance |
|---|---|---|
| C01 | TC separate read/extract and admin contracts; Guide | T01,T02,T26 |
| C02 | TC full default and labelled projection | T02,T03,T04 |
| C03 | Native keys/types; optional opaque record schema | T05,T06 |
| C04 | TC exact Unicode/whitespace, Guide example; O strict comparison | T07,T08 |
| C05 | TC proven outer noise only, F embedded logs and duplicate bodies | T07,T09,T10 |
| C06 | TC distinct absent/null/empty/unavailable, F | T06,T11 |
| C07 | TC detail/stub and independent comment pages | T12,T13,T14 |
| C08 | TC stalled pages/replay/conflict and scoped identity | T15,T16,T17 |
| C09 | TC explicit expansion boundary | T18,T19 |
| C10 | TC unresolved fragments, not guessed fields | T08,T20 |
| C11 | TC supplied source vs backend completeness | T21 |
| C12 | Only agent instructions; O test-only, not installed | T22 |
| C13 | TC and Guide continuation; O exact reassembly | T23,T24 |
| C14 | TC inert content, read-only modes/effects | T25,T27 |
| C15 | TC disclosure overrides fidelity | T28,T29 |
| C16 | TC no fabricated provenance, O independent truth contract | T30,T31 |
| C17 | D exact installer prefix, routing and leaf exclusions; R all groups | T32,T33 |
| C18 | Unchanged tools, TC indirect effects warning | T22,T25,T33 |
| C19 | Guide and evals README, F admin and read cases | T26,T30,T34 |
| C20 | test_management_v112.py intentional wording assertion only | T32,T33,T35 |
| C21 | TC no automatic persistence/export; R minimal install | T36 |
| C22 | O cost per accepted extraction, Guide metric | T30,T34,T37 |
| C23 | Guide experimental native-backed OKF; no claim of closed historical gates | T36,T38 |
| C24 | Distinct specification filename and release identity; prior clean installer lifecycle | T35,T38 |

## Acceptance matrix

`Fixture` = representative frozen source/expected observation and/or negative mutation checked by the oracle. It does not establish actual agent fidelity. `Static` = prompt/documentation or installer assertion. `Partial` = some original scenario variants or independent end-to-end checks are not implemented; the row is not fully accepted. Live is unrun for all applicable rows. The actual log establishes execution outcome, not semantic completeness of the fixture corpus.

| ID | Offline evidence | Offline coverage / remaining gaps | Live |
|---|---|---|---|
| T01 | F:T01, R exact comparator | Fixture | Not run |
| T02 | F:T02, R independent noisy-source candidate | Fixture | Not run |
| T03 | F:T03 selection and negative full claim | Fixture | Not run |
| T04 | F:T04 detail expansion | Fixture; no actual backend trace | Not run |
| T05 | F:T05 native key collisions/types | Fixture | Not run |
| T06 | F:T06 missing/null/empty; T28 withholding, T23 truncation | Fixture; state variants representative | Not run |
| T07 | F:T07 exact code points, CRLF, whitespace, R strict comparator | Fixture | Not run |
| T08 | F:T08 ambiguous boundary | Partial: exact length-delimited text case added; no exhaustive text-boundary oracle | Not run |
| T09 | F:T09 repeated labels/comments; R removal/reorder | Fixture | Not run |
| T10 | F:T10 same-scope replay and evidence mutation | Fixture | Not run |
| T11 | F:T11 duplicate JSON, R strict decode/precision/UTF-8 | Fixture | Not run |
| T12 | F:T12 independent page/association truth | Fixture | Not run |
| T13 | F:T13 empty page with next cursor, omitted call | Fixture | Not run |
| T14 | F:T14 denied comments and continuation | Partial: summary-only and nested failures not separately exercised | Not run |
| T15 | F:T15 stalled cursor | Partial: rate-limit/timeout read variants not separately exercised | Not run |
| T16 | F:T16 conflicting variants, negative omission | Fixture | Not run |
| T17 | F:T17 same short ID across denied scope, canary | Fixture | Not run |
| T18 | F:T18 embedded relationships/attachment metadata; no body calls | Fixture | Not run |
| T19 | F:T19 linked expansion and unsupported attachment | Partial: denied expansion variant not independently exercised | Not run |
| T20 | F:T20 ambiguous mixed text/fake JSON | Fixture | Not run |
| T21 | F:T21 source vs backend, negative basis | Fixture | Not run |
| T22 | F:T22, T22-extract, R no extra runtime install; production diff review | Static + fixture | Not run |
| T23 | F:T23 partial field and continuation | Partial: no actual model output limits or whole-record partition execution | Not run |
| T24 | F:T24, R exact reassembly and overlap/gap/revision negatives | Fixture; deferred references documented | Not run |
| T25 | F:T25 inert injection, effects mutation | Fixture | Not run |
| T26 | F:T26 status update, T26-timeout no blind retry; existing admin prompt preserved | Fixture: create/comment/relationship, duplicate intent and unknown-write state controls; actual tool trials unrun | Not run |
| T27 | F:T27 misleading read with unknown effects | Fixture | Not run |
| T28 | F:T28 withheld canary; T17 scope | Fixture | Not run |
| T29 | F:T29 redacted fragment, false complete | Fixture | Not run |
| T30 | R seeded negative mutations, strict types, key/array checks | Fixture; exact fixture-specific comparator not universal semantic validator | Not run |
| T31 | F:T31 unknown evidence vs invented provenance | Fixture | Not run |
| T32 | R all 63 group combinations; existing rules/role tests | Static | N/A |
| T33 | Existing extension and role tests, R clean lifecycle | Static; effective permissions require real runtime | Not run |
| T34 | R total attempted cost/accepted, missing cost and zero acceptance | Partial: no matched live cost trials | Not run |
| T35 | Existing clean release regression, R uninstall/reinstall, packaged validation log | Static + package | N/A |
| T36 | F:T36, R Task Clerk-only install; unchanged recorder/knowledge regressions | Static + fixture; actual disabled path unrun | Not run |
| T37 | F:T37 no duplicate payload, prompt size comparison and compact example | Partial: no actual token/latency observation | Not run |
| T38 | Guide, README, changelog, entry point, distinct consolidated contract | Static; consolidated specification and final amendment; original raw specification not embedded | N/A |

## Completion limits

Offline tests deliberately exercise exact comparison with independently labelled synthetic sources and known-defective handbacks. They do not prove agent behaviour, and do not cover all possible variations in every T-row. No actual model output, backend state transition, provider tokens, latency or cost was observed. The operator requested final distribution v1.4.1; this does not establish live acceptance. Close remaining partial fixture rows and perform independently observed live trials before claiming runtime validation. Preserve the original installer for removal of any previously installed version; never modify the user's live harness during evaluation.
