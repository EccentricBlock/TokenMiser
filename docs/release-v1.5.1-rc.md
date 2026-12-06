# TokenMiser v1.5.1-RC — release assessment

Baseline: v1.5.0 Final ZIP, SHA-256 `5015540e320d51320604913c8f2d0663466ed69e469bb7ffcd55b14eeb6a3909` (verified). Operator reports an existing native CBM 0.12.1 installation, graph cache, 56 pre-existing projects and blocked legacy managed staging; the user trusts the host account and waives CBM version restrictions. This release implements trusted/external mode alongside the preserved hardened workflow. It is a release candidate for controlled evaluation; no live native runtime, systemd user bus, agent runtime or operator machine was used.

## Scope and decisions

| Requirement | Implementation / evidence |
|---|---|
| P0 trusted mode, native binary reuse, no permission/admission gate | `scripts/cbm_trusted.py`: executable, root, install, env_for; trusted fixture tests for mode/alias/group-write/version changes |
| P0 direct native launcher and non-destructive transition | `entry`, `templates`, `configure`, `transition`, `detach_staging`; fixture tests preserve graph and knowledge canaries, old ownership/lease checks and shared daemon |
| P1 persistence and lifecycle | `enable_startup`, `lifecycle`, `remove`, native status; mocked systemd and actual synthetic subprocess tests; actual native persistent startup/cgroup/reboot remains unverified |
| P1 dynamic capability discovery | `active_query`, bounded Session negotiation; real synthetic JSON-RPC handshake/tools/list and native calls; protocol compatibility varies by version |
| P1 multi-root/collections/project operations | `discover`, `register`, collection helpers, `projects`, `index`, `index-status`; advisory only, no automatic index/reconcile. Native worktree/non-Git support remains native-version-dependent |
| P1 multi-harness integration | direct JSON and TOML merge and custom template; Python 3.11+ for Codex file merge; actual client load and cross-scope discovery not established |
| P1 documentation and regressions | updated active guides and progressive management references; historical specifications unchanged; `tests/test_cbm_trusted.py`, previous hardened tests and full suite |
| P2 hardened opt-in | `cbm.py --hardened`, retained strict compatibility workflow, original test identities and component version 1.4.0 |

No automatic download or binary replacement, native settings rewrite, graph migration, agent tool expansion, knowledge/recorder changes, startup supervision, account creation/removal or permission restoration. The new trusted metadata has its own component version 1.5.1; main installer version is 1.5.1. Recorder stays 1.5.0. Native build/cache/runtime consistency across processes remains a native responsibility. An explicit shared stop may interrupt native indexing/clients; drain them first. No automatic retry after uncertain native effects. JSON formatting may change on owned merges; TOML preserves other bytes. Trusted same-UID state and cooperating writers are assumed; this is not hostile-agent isolation. Existing historical v1.5.0 offline/live acceptance gaps remain open.

## Validation and operator acceptance

See [validation](cbm-validation.md) and the separate release evidence bundle / test logs supplied with the ZIP. Native CBM 0.12.1 on the operator host was not executed or verified here. No live daemon sharing, native schema coverage, actual systemd persistence or cost savings claimed. Before deployment run the trusted installation/status/active query on the authorised host, check native cache and project identities, then verify each harness and startup after login/reboot if needed. For unapproved legacy staging, use the explicit transition only after reviewing exact ownership and inactive unit status. Retain the original v1.5.0 installer for its own agent/recorder removal. See [installation](cbm-installation.md).
