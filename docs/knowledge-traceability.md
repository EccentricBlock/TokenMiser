# v1.4.0 — acceptance and critique traceability

**Status:** incomplete. Historical matrix assesses RC1, followed by final audit deltas below, building on the supplied-OKF integration candidate. Earlier focused suite: 58 tests passed; RC1 adds 14 tests. The supplied unmodified upstream validator passed all four source examples (78 Markdown files); native-backed CLI fixtures passed. Operator waived commit/dependency locking. Prior line anchors are historical; new native-backed test names below identify current evidence. Partial means a focused test passed for a subset, not that the acceptance scenario passed. Blocked/not implemented/not run are not passing results. See actual logs in `baseline-test-results.txt`, `test-results.txt`, `knowledge-focused-test-results.txt` and external packaged-test-results log. All paths relative to package root.

| ID | Status | Implementation evidence | Test evidence | Actual result / open work |
|---|---|---|---|---|
| K01 | Partial | `scripts/knowledge.py:15–65; scripts/install.py:16` | tests/test_knowledge.py:106; baseline installer suite | Absent status and blocked publish left zero files; baseline installer tests passed. End-to-end disabled install with knowledge-specific side-effect audit remains. |
| K02 | Partial | `scripts/knowledge_registry.py:94–138,219–245` | test_knowledge_registry.py:32,45,72 | Persistent CAS, preview, enable/disable and revocation pass; initialisation recovery and enabled skill installation remain. |
| K03 | Partial | `scripts/knowledge_registry.py:55–62,150–197; scripts/knowledge_health.py:64` | test_knowledge_registry.py:38,76; test_knowledge_bundle.py:140,153 | Approved catalogue, foreign candidate exclusion and scoped metadata pass; internal export tested, native consumer unverified. |
| K04 | Partial | `scripts/knowledge_service.py:29–119` | test_knowledge_registry.py:45,76; test_knowledge.py:190 | Persistent scope recheck and cross-bundle denial pass; multi-harness/fork/worktree and native bypass tests incomplete. |
| K05 | Partial | `scripts/knowledge_native.py:30–90; vendor/okf/validate.py; scripts/knowledge_yaml.py` | `test_knowledge_native.NativeTests.test_native_conformance_with_yaml12_shadow`, `test_vendored_checker_unmodified_on_portable_example` | Native root/index/log, scalar/footnote/verification and generic example checks passed; full managed preservation and metadata breadth remain. |
| K06 | Partial | `scripts/knowledge_native.py:51–90` | `test_knowledge_native.NativeTests.test_unsupported_version_and_unsafe_input`, `test_upstream_errors_and_warnings_separate` | Unsupported versions blocked; native warnings distinguished, invalid log and broken link refused; best-effort read-only generic conversion/reporting incomplete. |
| K07 | Partial | `scripts/knowledge_schema.py:27,148–187; scripts/knowledge_yaml.py:5` | tests/test_knowledge.py:35,43,127 | Duplicate JSON keys, nesting and scalar YAML 1.2 fixtures pass; missing pinned dependency audit and fuller adversarial cases. |
| K08 | Partial | `scripts/knowledge_publish.py:20–87; scripts/knowledge_state.py:13–30` | tests/test_knowledge.py:51,111,172 | Path, symlink, hardlink, overlap and lock fixtures pass; no complete ancestor race, unsupported filesystem or scope integration. |
| K09 | Partial | `scripts/install.py:240–284; templates/investigator.md; templates/reviewer.md` | Baseline permission/role suite; tests/test_knowledge.py:111,190 | Native definitions preserved; actual runtime restrictions and inherited bypass not exercised. |
| K10 | Partial | `scripts/knowledge_bundle.py; scripts/knowledge.py; scripts/knowledge_native.py` | `test_knowledge_native.NativeCliTests.test_real_cli_lifecycle_stage_publish_and_export`; prior stage protection tests | Actual staged prose validation, tamper rejection and explicit native publication passed; normative/claim-history and live Documentarian boundary remain. |
| K11 | Partial | `scripts/knowledge_publish.py:132–243; scripts/knowledge_bundle.py:114–160` | test_knowledge.py:150,165; test_knowledge_bundle.py:43,51; test_knowledge_registry.py:53,64 | Injected registry, directory, file and event recovery pass; each fsync, cross-device and exhaustive receipt fault tests remain. |
| K12 | Partial | `scripts/knowledge_publish.py:91–103; scripts/knowledge_service.py:79–85` | test_knowledge.py:150,172; test_knowledge_registry.py:76 | Bounded locks, CAS and registry-before-bundle lock order implemented; simultaneous multi-bundle/policy stress remains. |
| K13 | Partial | `scripts/knowledge_bundle.py:100–160,175–208` | test_knowledge_bundle.py:32,43,81 | Durable receipt retry, interrupted recovery and proposal dedup tested; terminal retention and full curation accounting incomplete. |
| K14 | Partial | `scripts/knowledge_lifecycle.py:6; scripts/knowledge_bundle.py:100–160` | test_knowledge.py:84,88,98; test_knowledge_bundle.py:32; test_knowledge_registry.py:76 | Durable start/block/resume/rejected finish; child work, all event permutations and backend reconciliation remain. |
| K15 | Partial | `scripts/knowledge.py:36–77` | tests/test_knowledge.py:106; baseline recorder/CBM suites | Managed commands fail closed, v2 independent; missing dependency scenarios and missing Documentarian lifecycle integration not all tested. |
| K16 | Partial | `scripts/knowledge_profile.py:96; scripts/knowledge_bundle.py:140–160; scripts/knowledge_capture.py:87` | test_knowledge_bundle.py:97,115,158 | Explicit invalidation preserves event history; changed config fingerprint/stale source tested; automatic invalidation, environment and expiry matrix incomplete. |
| K17 | Partial | `scripts/knowledge_capture.py; scripts/knowledge_service.py:89–110; scripts/knowledge_evidence.py` | `test_knowledge_native.NativeCliTests.test_real_cli_lifecycle_stage_publish_and_export`; `test_knowledge_bundle.BundleTests.test_reference_only_evidence_reconstruction_and_stale` | Actual CLI parent-bound evidence capture/resolution and stale source passed; multi-root, redaction and historical snapshot cases incomplete. |
| K18 | Partial | `scripts/knowledge_profile.py:24–67; scripts/knowledge_bundle.py:230–251` | test_knowledge.py:47; test_knowledge_bundle.py:108,158 | Claim marker digest, rejection of forged verification and self-attested assurance tested; human identity and durable assurance history remain. |
| K19 | Partial | `scripts/knowledge_profile.py:40–94; scripts/knowledge_bundle.py:74,209` | test_knowledge.py:35,51,190; test_knowledge_bundle.py:91,108,158 | Managed metadata/link/tamper checks; exhaustive injection, secret detection and native role audit remain. |
| K20 | Partial | `scripts/knowledge_health.py:16–61` | test_knowledge_bundle.py:132 | Read-only health detects incomplete work and foreign entries; aliases, supersession, conflict and reconciliation incomplete. |
| K21 | Partial | `scripts/knowledge_evidence.py:50–98,117; scripts/knowledge_capture.py:87` | test_knowledge.py:39,55,200; test_knowledge_bundle.py:115 | Reference-only resolution and stale source tested; all disclosure forms and semantic sufficiency incomplete. |
| K22 | Partial | `scripts/knowledge_evidence.py:21,50; references/investigator-v2/` | test_knowledge.py:35,73; baseline suite | Seven packaged on-demand profiles, parser and legacy fallback; live loading and repair not exercised. |
| K23 | Partial | `scripts/knowledge_evidence.py:32–48; templates/corpus.py` | tests/test_knowledge.py:51,65; baseline corpus suite | Numeric range/EOF and search-only rejection; source change, long/truncated, hidden and unreadable exhaustive handback integration incomplete. |
| K24 | Partial | `scripts/knowledge_schema.py:104–112; scripts/knowledge_evidence.py:50` | tests/test_knowledge.py:47,65,136 | Structural signal constraints and adversarial qualifier scoring; live qualitative preservation unverified. |
| K25 | Partial | `templates/reviewer.md; scripts/knowledge_query.py:6` | tests/test_knowledge.py:190; baseline reviewer suite | Source-only and reviewer prompt retained; no end-to-end primary evidence workflow or exposure log. |
| K26 | Partial | `scripts/knowledge_query.py; scripts/knowledge_service.py:166–195; scripts/knowledge.py` | `test_knowledge_native.NativeCliTests.test_real_cli_lifecycle_stage_publish_and_export`; prior pagination/cycle tests | CLI query and digest-bound scoped manifest passed; multi-bundle atomicity, rebuild and full scan limits incomplete. |
| K27 | Partial | `scripts/install.py:41–45,240–295,689–711` | `test_knowledge_native.NativeCliTests.test_owned_opt_in_skill_and_disabled_retention`; baseline installer suite | Explicit opt-in skill, no default install, owned manifest, disable/removal and KB retention passed; native runtime, complete alias and adversarial ownership matrix remain. |
| K28 | Partial | `scripts/knowledge_health.py; scripts/knowledge_service.py; scripts/knowledge.py` | `test_knowledge_native.NativeCliTests.test_real_cli_lifecycle_stage_publish_and_export`; prior classification tests | Actual export passed unmodified native checker; classification and no-overwrite fixtures passed; logical redaction/purge/reconciliation added; full known-copy and cross-bundle coverage remains open. |
| K29 | Not run (live) | `docs/runtime-validation.md; docs/knowledge-validation.md` | Claude executable not available | No effective model, tool enforcement, native skill loading or live publication evidence. |
| K30 | Not run (empirical) | `evals/knowledge.py:8,32; docs/knowledge-validation.md` | Only tests/test_knowledge.py:136,140 offline | No actual matched models, trial manifest, billing or non-inferiority result. |
| K31 | Partial | `scripts/knowledge.py:38–126; scripts/knowledge_service.py; scripts/knowledge_bundle.py` | `test_knowledge_native.NativeCliTests.test_real_cli_lifecycle_stage_publish_and_export`; prior journal/resume fixtures | Actual CLI restart, start/retry and material publication passed; missed event detection and complete public CLI interruption/resume coverage remain. |
| K32 | Partial | `vendor/okf/PROVENANCE.md; vendor/okf/LICENSE.md; scripts/knowledge_native.py; scripts/install.py` | `test_knowledge_native.NativeTests`, `NativeCliTests.test_owned_opt_in_skill_and_disabled_retention`; `docs/knowledge-upstream-test-results.json` | Supplied v0.3 validator and licence present; native examples pass; explicit restricted skill installed; pin/hash/dependency lock waived by operator, no runtime fetching. Full upstream/managed profile matrix and live skill loading remain. |
| K33 | Partial | `scripts/knowledge_evidence.py:139; scripts/knowledge_capture.py:43` | test_knowledge.py:182; test_knowledge_bundle.py:115,158 | Persistent source identity and collisions checked; stable path alias and logical tombstone added; full redaction variant and semantic overlap remain. |
| K34 | Partial | `scripts/knowledge_schema.py:27,152; scripts/knowledge_evidence.py:21,50,117` | tests/test_knowledge.py:35–74,200 | Structural validation and deterministic renderer pass; no full unsafe-excerpt policy, semantic coverage validation or actual repair flow. |
| K35 | Partial | `scripts/knowledge_bundle.py:114,175–257; evals/knowledge.py:32,50` | test_knowledge_bundle.py:32,43,81; test_knowledge_experiment.py:20,24 | Deterministic durable capture and exact queue dedup; explicit metadata-only queue/curation metrics added; full capture completeness remains. |
| K36 | Partial | `evals/knowledge.py:8,50` | test_knowledge.py:136; test_knowledge_experiment.py:20,24,30 | Missing critical exception and unsupported runtime claim fail despite correct parent result; missing observation/duplicate cost rejected; full corpus remains. |

## All 27 critique findings

The specification mapping is retained, but closure is **not** established by the candidate. See the exact K rows above for code, tests, actual partial evidence and gaps.

| Finding | Contract | Acceptance | Candidate closure |
|---|---|---|---|
| 1 lifecycle mechanism | §6 events/adapter, §9 | K13,K14,K31 | Open; see mapped acceptance evidence |
| 2 native vs scoped access | §3.3, §7.4, §8.2 | K04,K08,K09,K26 | Open; see mapped acceptance evidence |
| 3 upstream conflicting instructions | §4, §2 | K10,K29,K32 | Open; see mapped acceptance evidence |
| 4 YAML 1.2 | §4, §5.1 | K05–K07,K32 | Open; see mapped acceptance evidence |
| 5 logical knowledge classes | §5 | K14,K16,K33 | Open; see mapped acceptance evidence |
| 6 claim-level assurance | §5.1–5.2 | K17,K18 | Open; see mapped acceptance evidence |
| 7 freshness vs applicability | §7.4 | K16,K18 | Open; see mapped acceptance evidence |
| 8 canonical identity | §3.2, §5, §6 | K04,K14,K33 | Open; see mapped acceptance evidence |
| 9 fragmentation | §3, §5, §6.1 | K14,K20,K35 | Open; see mapped acceptance evidence |
| 10 task lifecycle | §6 | K13,K14,K31 | Open; see mapped acceptance evidence |
| 11 curation economics | §6.3, §8.1, §12 | K13,K35,K30 | Open; see mapped acceptance evidence |
| 12 competing Investigator responsibilities | §7.1–7.2 | K22,K24,K29 | Open; see mapped acceptance evidence |
| 13 composable profiles | §7.1 | K22,K29 | Open; see mapped acceptance evidence |
| 14 two-dimensional signals | §7.2–7.3 | K24,K34,K36 | Open; see mapped acceptance evidence |
| 15 reference resolution | §5.2, §7.3–7.4 | K17,K21,K33 | Open; see mapped acceptance evidence |
| 16 dual handback duplication | §7.3 | K21,K34 | Open; see mapped acceptance evidence |
| 17 coverage vs reasoning | §7.3 | K23,K24,K34 | Open; see mapped acceptance evidence |
| 18 signal loss | §7.2–7.3, §12 | K24,K30,K36 | Open; see mapped acceptance evidence |
| 19 unnecessary KB-first | §7.1–7.2 | K22,K30 | Open; see mapped acceptance evidence |
| 20 CBM boundary | §2, §7.4 | K15,K22,K23 | Open; see mapped acceptance evidence |
| 21 retrieval result semantics | §7.4, §9 | K26,K34 | Open; see mapped acceptance evidence |
| 22 persistence complexity | §8.2 | K11,K12,K13 | Open; see mapped acceptance evidence |
| 23 persistent injection | §4, §8.3 | K07,K08,K19,K32 | Open; see mapped acceptance evidence |
| 24 deletion and confidentiality | §8.3 | K28,K19 | Open; see mapped acceptance evidence |
| 25 full economic accounting | §12 | K30,K35 | Open; see mapped acceptance evidence |
| 26 isolated acquisition quality | §12 | K30,K36 | Open; see mapped acceptance evidence |
| 27 precise quality gates | §12 | K24,K30,K36 | Open; see mapped acceptance evidence |

## Priority work inventory

| Work | State and next required work |
|---|---|
| P0-A | Substantial progress: supplied v0.3 source/licence/validator and native fixtures; locking waived. Broader managed conformance and dependency variation remain. |
| P0-B | Partial: durable operator metadata, scope, catalogue, CAS; initialisation recovery and full policy/limits remain. |
| P0-C | Partial: directory-aware journal and registry coordination; exhaustive durability, retention and concurrency remain. |
| P0-D | Partial: managed claims and reference-only evidence; native provenance, assurance history, external/redacted observations remain. |
| P0-E | Partial: durable lifecycle through managed CLI; child correlation, project records and missed-event reconciliation remain. |
| P0-F | Partial: proposal dedup, staged prose, protected receipt and native-backed explicit commit; queue transitions, task prose partition and independent approval remain. |
| P0-G/H | Partial: v2, profiles, portfolio guidance and opt-in restricted sub-skill and owned install; live native/semantic workflow remains. |
| P0-I | Partial: independent scoring and matched offline aggregation; full schemas, corpus and metrics remain. |
| P1-A | Partial: committed retrieval, pagination, explicit invalidation and reference resolution; advisory scoped read manifest; automatic dependency checks remain. |
| P1-B | Partial: health/export; reconcile, retention, redaction, purge, aliases and conflict handling remain. |
| P1-C/D | Partial: offline quality checks and documentation; live reuse, instrumentation and independent review remain. |
| P2 | Deferred; no P2 features implemented. |

All scenario assessments remain partial or not-run; no complete-scenario certification is claimed. All 27 critique findings retain open obligations. Baseline regression is not a substitute for new acceptance or native/empirical results.

## RC1 incremental code/test traceability

All 34 deterministic/integration scenario rows remain partial at whole-contract granularity; K29 and K30 remain unrun. The preceding table preserves earlier evidence and open requirements; the following supersedes earlier descriptions of blocked functions.

| Acceptance | RC1 code | RC1 automated evidence / remaining boundary |
|---|---|---|
| K10 K13 K14 K18 K31 | `scripts/knowledge_assurance.py:19,66`; `knowledge_bundle.py:148`; `knowledge_proposals.py:8,56`; `knowledge_maintenance.py:122` | `test_knowledge_rc.RCNativeTests.test_review_claim_acceptance_and_privacy_native_cli`, `test_task_prose_preserved_and_curation_independent`, `test_proposal_status_retry_disposition`. Review is cooperative attestation; no actual separate reviewer execution, complete child/scope/missed-event contract or runtime evidence. |
| K11 K12 K13 | `scripts/knowledge_publish.py`; `knowledge_privacy.py:102` | `test_actual_process_interruption_recovery_and_cas`, three privacy interruption tests, foreign cleanup refusal. Not all fsync or cross-device/policy stress tested. |
| K16 K17 K18 K21 K33 | `scripts/knowledge_applicability.py:8`; `knowledge_assurance.py:102`; `knowledge_bundle.py:81,115` | native stale-source refusal, dangling claim evidence, relation dependency cascade. Other dependency types/runtime unverified. |
| K20 K26 K28 K33 | `scripts/knowledge_maintenance.py:11,46,79`; `knowledge_relations.py:8,35`; `knowledge_privacy.py:36,102`; `knowledge_service.py:293,328` | stable move/manual reconciliation, conflict/resolve/supersede, retention, privacy preview/confirmation, protected/unknown copy refusal and native evidence purge. Restricted logical correction, no complete transformed/remote/backup/recorder/cross-bundle copy enumeration. |
| K02 K08 K19 K28 | `scripts/knowledge.py:41–136`; `knowledge_service.py:40,131,287` | preview/no-effects, existing scope/ownership, privacy foreign copy tests. Not all mutation previews, scope leak/secret, and filesystem race cases established. |
| K24 K34 K35 K36 | `scripts/knowledge_evidence.py`; `knowledge_metrics.py:9,26`; `evals/knowledge.py` | metrics preview/idempotency and unknown cost, existing evaluator adversarial and handback fixtures. No actual model cost/recall or complete evaluation corpus. |

All 27 architectural findings remain traceable through the original K mapping; none is declared completely closed without the full contract evidence. Operator waiver is limited to locking upstream/dependency versions and hashes, not native conformance or safety.


## Final audit delta (v1.4.0)

All K01–K28/K31–K36 remain partial at complete-scenario granularity; K29 and K30 remain unrun. Earlier status entries are historical; the corrections below supersede the relevant portions, not the whole scenario. All 27 finding-to-contract mappings above are retained. See `knowledge-final-review.md` for the concrete defects, current source line anchors and test names. The 15 newly added focused tests passed; the clean-extraction log is supplied separately.

| Acceptance / critique contract | New code and observable evidence | Remaining boundary |
|---|---|---|
| K02, K03, K08, K11, K12, K26 (findings 2, 8, 21, 22) | Registry bootstrap and bundle provision exact-plan recovery, pending status, lock coordination, refusal of foreign bytes; three new recovery tests, 13 injected boundaries | Exhaustive filesystem durability, cross-device and multi-bundle concurrency |
| K04, K09, K15, K17, K25, K26 (2, 8, 15, 19, 21, 23) | Nested exclusion, source-only no historical reuse, primary-evidence-only read-only scope, repository/project pairing and bounded result handling | Real native bypass, external dependencies and full limits |
| K13, K14, K31, K35 (1, 8, 9, 10, 11, 22) | Scope handoff, project/child identity, monotonic execution, backend observation chronology, task-bound proposal dedup and unchanged-target rebase | Missed events, transitive children and proposal transfer |
| K10, K18, K19 (3, 6, 23) | Reserved machine metadata and claim evidence protected; attempt/project-bound reviews | Independently authenticated review and runtime evidence |
| K16, K20, K28, K33 (5, 7, 8, 9, 24) | Deletion/move invalidation and project-bound privacy tombstone; prior RC privacy and maintenance fixtures | Cross-bundle copy/dependency reconciliation |
| K07, K21–K24, K34 (4, 12–18, 20) | Strict input/path and assurance checks, material qualifier renderer | Full protocol semantic and adverse corpus matrix |
| K30, K35, K36 (11, 18, 25–27) | Missing usage explicitly unknown; independent adjudication cannot count absent observed signal | Actual trial, complete corpus, metrics and statistical comparison |
| K01, K05, K06, K27, K32 (3, 4, 23) | Native OKF checker retained; release constants and opt-in ownership tested by regression | Full managed acceptance and live loading; locking waived only |

No scenario or critique finding is represented as fully closed. See final packaged regression results for actual counts and outcomes.
