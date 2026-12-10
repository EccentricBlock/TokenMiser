# Evaluation security boundary

See [runtime harness](evaluation-harness.md) for the authoritative commands, admission and limitations.

| Boundary | Revision-5 behaviour | Remaining risk |
|---|---|---|
| Process and filesystem | Fresh namespaces, chroot, read-only OS/fixture policy, no capabilities, no-new-privs; credential-free preflight | Shared kernel; reviewed disposable OS required, native CLI compatibility untested, writable fixture disk exhaustion |
| Network | Disconnected by default | Admitted network requires external endpoint-only restrictions; operator attestation is not enforcement |
| Credentials | Explicit source environment name or explicitly selected existing canonical environment credential; no login copying | Client and its authorised children can access credential; outer same-user processes remain trusted |
| Independent truth | Outer backend snapshots and journal, frozen answer/tree and restricted AST oracles, credential-free executable red/green and truth checks | Client-supplied hook coordinates require native provenance; no general-purpose untrusted code grading |
| Evidence | Private bounded sanitised streams/journal, schema-3 attempt seals, verified metadata and structured indexes | Same-owner rewriting and unknown secret encodings not prevented; do not share unreviewed evidence |
| Cleanup | Fresh PID namespace terminates descendants when its init exits, normal owned temporary directory cleanup | Owned workspace ledger supports explicit orphan inspection/cleanup; crash before ledger creation, escaped descendants and aggregate resource quotas remain risks |

No real task retrieval code or production writes. A synthetic client can exercise the effect oracle and return a passing case; this is never proof of native model behaviour. Native Claude, CBM, IDE and gateway gates must be separately qualified.
