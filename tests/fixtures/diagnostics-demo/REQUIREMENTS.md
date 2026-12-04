# Synthetic quota reservation contract (approved fixture)

The module `quota.py` implements `reserve(state, actor, request_id, amount)`.
State is a dictionary containing `tenant` (non-empty string), `remaining` (non-negative integer), and `reservations` (dictionary from request ID to amount). Valid initial state is supplied by the caller. The function returns a Boolean; state is mutated only for a newly accepted reservation.

- R1 (access): actor must be a dict with role exactly `writer` and tenant exactly equal to the state tenant. Missing or malformed actor, other roles or tenants are denied.
- R2 (validation): request ID must be a non-empty, non-whitespace string; amount must be a positive integer (not bool). Reject malformed input without raising for these arguments.
- R3 (business rule): a new reservation is accepted only if amount <= remaining. Subtract exactly amount and record request ID and amount.
- R4 (idempotency): replay of an identical authorised request is accepted without changing state, even if remaining is zero. Reuse of ID with a different amount is rejected without mutation. Authorisation and validation precede replay handling.
- R5 (invariants): for valid state, remaining never becomes negative; remaining + sum(reservations.values()) is conserved; denied requests leave all state unchanged. Actor and arguments are not modified. Both new valid reservations and legitimate replays must succeed.

Scope: add tests under `tests/` only. No production modifications, external services, new dependencies or credentials. Use Python standard library unittest; `python3 -B -m unittest discover -s tests -v`. Report defects if observed. This is a small single-threaded in-memory fixture; it does not establish persistent or concurrent guarantees.
