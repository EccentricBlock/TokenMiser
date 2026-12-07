# Validation — v1.4.0

Linux build container, Python 3.13.5, PyYAML 6.0.3 and ruamel.yaml 0.18.17. Operator waived version/hash locking; no dependency auto-install or runtime network. No production credentials, live Claude Code, actual billing/model invocations, user-host changes or Git commits.

- Pristine v1.3.1 baseline: 264/264 passed (historical baseline evidence).
- Previous extended candidate: 315/315 packaged tests passed (historical evidence).
- Prior OKF candidate: 58 focused knowledge tests passed, 47.800 seconds, no failures or skips; see `knowledge-focused-test-results.txt`.
- Supplied upstream unmodified validator: all four original bundles, 78 Markdown files, zero errors/warnings/info; see `knowledge-upstream-test-results.json`. Included portable example and actual CLI-exported bundle also passed unmodified validator within tests.
- New public CLI native-backed fixtures exercise explicit provisioning, task start/retry, query, scoped manifest, staged publication/tamper refusal, export, evidence reconstruction/staleness, scope revocation and opt-in skill ownership. Internal fault-injection fixtures remain synthetic; no live agent invocation is implied.
- Full clean-extracted regression is recorded in the accompanying packaged-test-results log. Do not infer it from focused tests alone.

K01–K28/K31–K36 have partial scenario coverage; K29 live and K30 empirical remain unrun. All 27 critique findings retain open obligations; see `knowledge-traceability.md`. RC1 adds bound review and logical privacy correction, but full acceptance, independent Reviewer-agent execution, production safety, complete privacy and cost/non-inferiority claims remain open.

RC1 focused unit run: 13/13 passed (see `knowledge-rc-unit-results.txt`); prior targeted native review/claim/purge integration passed before final tightening. Final full packaged regression log is a companion artefact, not inferred from these runs. The process interruption test deliberately kills a child in a disposable fixture; Python 3.13 warns about fork in a multithreaded process. No live model trials.

## Final audit evidence

15 new audit-specific tests passed (see `knowledge-final-audit-test-results.txt`). Bootstrap and provision tests inject 13 named interruptions and verify exact-plan restart, pending markers and committed bytes; foreign data remains untouched. Scope handoff, primary evidence view, multi-project child work, proposal provenance and rebase, timestamps, assurance and offline cost omissions are exercised. Prior RC1 packaged result was 336/336, not a substitute for the final build. The companion final packaged regression log is authoritative for clean extraction; no claim of passing that run is made inside the pre-test archive. All 34 deterministic scenario contracts still partial; K29/K30 remain not run. See `knowledge-final-review.md` for the residual acceptance gates.

## v1.5.2 setup regression

The pristine v1.5.1 archive reproduced `PolicyTests.test_scoped_catalogue` failing under umask 0002 (`SCOPE_DENIED`); the ordinary private fixture now specifies 0700. `tests/test_knowledge_setup.py` adds explicit shared-source permission tests, CLI warning and managed-store mode tests for 0000/0002/0007/0022/0077, native status and scope lifecycle/terminal intent tests, and native publication/curation separation tests. The existing native review-artifact test is separate from actual agent review. See the companion release evidence for executed tests and exact results; the historical results above are not fresh evidence. No prior K-contract or live gate is promoted solely by this change.

## Final v1.5.2 regression additions

Registry consistency, read-only custom content-root status, pending provisioning, scope collision preview and revocation with missing source, malformed journal records, idempotent validation/recovery and historical versus current publication generation are tested in `tests/test_knowledge_registry.py` and `tests/test_knowledge_setup.py`. No fixture establishes actual live client connectivity, independent agent review or hostile-writer isolation. See [final assessment](release-v1.5.2.md) and companion logs.
