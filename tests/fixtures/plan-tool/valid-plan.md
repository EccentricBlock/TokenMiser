---
slug: payments-retry
status: draft
backend: taskmaster
project: payments
team:
decisions: [D-001, D-004]
---
## Context
The payments API charges twice when a client retries a request. Callers retry after a timeout.
## Goal
A retried payment request never creates a second charge.
## Constraints
Keep the public request and response shapes. Log no card data.
## Decisions
D-001: use the existing board.
D-004: reject replays; do not return the first response.
## Risks
A change to the idempotency store can lock out valid retries. Revert the store change to undo it.
## Acceptance Criteria
- [ ] A replayed request returns 409 and one charge exists.
- [ ] The full API test suite passes.
## Open Questions
- [non-blocking] Should keys expire sooner than 24 hours? Recommendation: keep 24 hours.
## First Steps
1. Read `src/api/payments.py`.
2. Start with the `replay-guard` task.
## Validation
Run `pytest tests/api` and replay a request against a local server.
## Stages
1. Stop the double charge.
2. Tell clients about the new status.

## Epic payments-api: Make the payments API idempotent
Stage: 1
Goal: A replayed request creates no second charge.
Acceptance:
- [ ] Replay returns 409: `pytest tests/api/test_payments.py -k replay` passes.
- [ ] No other endpoint changes behaviour.

### Task choose-status: Decide the status code for a replay
Depends on: none
Area: api
Kind: decision
Priority: P1
#### Context
Clients need one documented answer for a replayed request. Options: 409 or the first response.
#### Goal
One status code is chosen and recorded.
#### Constraints
Out of scope: client retry policy.
#### Decisions
D-004 records the owner's answer.
#### Risks
A late change breaks clients. Undo by reverting the handler.
#### Acceptance Criteria
- [ ] The owner's answer is logged as a decision.
- [ ] The chosen code is named in the ticket comment.
#### Open Questions
none: the owner decides this task.
#### First Steps
1. Ask the owner.
2. Log the answer.

### Task replay-guard: Return 409 for a replayed payment request
Depends on: choose-status
Area: api
Kind: implement
Priority: P1
#### Context
`POST /payments` (`src/api/payments.py:40-88`) stores the request before it checks the key, so a retry charges twice. Key storage is `IdempotencyStore` (`src/store/idempotency.py:9`).
#### Goal
A second request with the same key and body creates no charge and returns 409.
#### Constraints
In scope: the handler and its tests. Keys expire after 24 hours, unchanged.
#### Decisions
D-004: "reject replays, do not return the first response". Check the key before writing.
#### Risks
Two concurrent requests can both pass a read-then-write check. Use the store's unique insert. Undo by reverting the handler.
#### Acceptance Criteria
- [ ] Replay returns 409 and one charge exists: `pytest tests/api/test_payments.py -k replay` passes.
- [ ] Two concurrent requests give exactly one 201: `pytest tests/api/test_payments.py -k concurrent` passes.
- [ ] A different body with the same key returns 422: `pytest tests/api/test_payments.py -k mismatch` passes.
- [ ] Docs: `docs/api.md` states the 409 and 422 responses; no agent document mentions this endpoint.
#### Open Questions
[non-blocking] Should the 409 body repeat the first charge ID? Recommendation: no.
#### First Steps
1. Read `src/api/payments.py:40-88` and `src/store/idempotency.py`.
2. Write the replay test and see it fail.
3. Move the key check before the write, using the unique insert.

## Epic client-notes: Tell clients about the new status
Stage: 2
Goal: Client authors know what a 409 on payments means.
Acceptance:
- [ ] The API guide describes the 409 response.

### Task api-guide: Document the 409 response
Depends on: replay-guard
Area: docs
Kind: docs
Priority: P3
#### Context
The API guide lives in `docs/api.md`. The handler change is the `replay-guard` task.
#### Goal
The guide states when a client receives 409 and what to do.
#### Constraints
Only `docs/api.md` changes.
#### Decisions
D-004 fixes the status code.
#### Risks
The guide drifts from the code. Check the handler before editing.
#### Acceptance Criteria
- [ ] `docs/api.md` names the 409 response and the retry advice.
- [ ] Every link in `docs/api.md` still resolves.
#### Open Questions
none: nothing is undecided.
#### First Steps
1. Read the handler.
2. Edit the guide.
