# Example evidence response

This example uses the bundled fixture, not a real exchange. The code snippets are exact contiguous ranges in that fixture.

**Status:** complete for the supplied fixture; runtime deployment unverified.
**Scope:** `repos/demo`, current fixture checkout.

### F1 — Normal signing path validates policy first

E1 — `repos/demo/src/signing.py:3-4` (harness-relative; repository root `repos/demo`, repository-relative `src/signing.py:3-4`):

```python
    policy.validate(request)
    return signer.sign(request)
```

The call to validation precedes signing; its implementation and exception semantics are not established by this excerpt.

### F2 — Alternative functions do not explicitly validate policy

E2 — `repos/demo/src/signing.py:7-8` (repository-relative `src/signing.py:7-8`):

```python
def emergency_sign(request, signer):
    return signer.sign(request)
```

E3 — `repos/demo/src/other.py:1-2` (repository-relative `src/other.py:1-2`):

```python
def sign(request, signer):
    return signer.sign(request)
```

Both functions call a signer without an explicit policy call in their bodies. Upstream or signer enforcement remains unknown; these are potential alternate paths, not proven vulnerabilities.

### F3 — Existing test verifies a policy call, not ordering

E4 — `repos/demo/tests/test_signing.py:5-8` (repository-relative `tests/test_signing.py:5-8`):

```python
def test_policy_called():
    policy, signer = Mock(), Mock()
    sign('example', policy, signer)
    policy.validate.assert_called_once_with('example')
```

The assertion checks invocation, not the ordering or rejection path. No test execution was performed.

```mermaid
flowchart LR
    A[Normal sign] -->|E1| B[Policy validation]
    B -->|E1| C[Signer]
    D[Emergency sign] -->|E2| C
    E[Other sign] -->|E3| C
```

**Gaps:** No deployment configuration or external caller evidence was supplied; signer internals and runtime reachability are unverified. A credential-like fixture value and an untrusted comment were not reproduced.
