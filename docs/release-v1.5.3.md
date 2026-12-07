# v1.5.3 Final — operator setup and indexing evidence

Final distribution label, controlled host acceptance only. Supersedes [RC1 assessment](release-v1.5.3-rc1.md); its original handover disposition is retained as historical evidence. Baseline RC1 archive SHA-256 `b974b73282bfd4c60ea92e35e5dc0a94af0dda8a857f2425ac108369947fbfb0` verified. Product installer version remains 1.5.3; rendered definitions, manifest schema, CBM component versions, knowledge and recorder remain unchanged. No Omen filesystem, native CBM instance, previous driver or live Claude session available. No host action authorised or performed.

## Corrective review

| Finding | Correction | Test evidence |
|---|---|---|
| Explicit provider targets bypassed RC1 default target safeguard | Refuse install/add/remove in provider directories, retain explicit inspection/owning uninstall | `test_explicit_provider_targets_rejected_and_inspection_available` |
| Read-only check could warn about planned shared writes | Only warn on mutating operation/preview; check remains static | existing installer/shared tests |
| Native failed index replies reduced to stderr | Compact received failures retain native result and error with exit 1; no change to noncompact failure contract | `test_compact_failed_index_retains_native_reply_and_nonzero_exit`, existing compact contract |
| Observer lacked checkout replacement detection | Schema 2 binds discovered rows to directory/marker identity; compare pre/post query; keep schema 1 compatibility | `test_replaced_checkout_in_v2_plan_is_not_queried`, `test_v2_discovery_mismatch_refused_before_calls` |
| Ambiguous JSON could be treated as success | Reject duplicate keys and conflicting structured/JSON text states | `test_contradictory_or_duplicate_native_payload_rejected` |
| Success summary ignored project membership | Record per-name observation, ambiguity and explicit reported root mismatch; require observed names for exit 0, never infer absence on a page | `test_membership_requires_recognised_page_and_no_conflicts` |
| Native project membership pagination/root binding | Follow explicit advancing `next_offset` through schema-checked `projects --offset`, maximum 64 pages; recognise native `root_path` and compatible `repo_path`, refuse conflicting aliases | `test_pagination_native_root_path_and_conflicting_alias`, `test_projects_offset_is_validated_against_native_schema` |
| Outer timeout could lead to more native calls with uncertain frontend state | Stop subsequent calls; record unknown rows and final summary | `test_timeout_does_not_continue_native_calls` |
| Direct temporary output paths not constrained | Reject direct `/tmp` and `/` output; require new explicit scratchpad path outside harness | observer path validation |

## Native interface evidence

Upstream public source (`src/cli/hook_augment.c`, main, inspected 2026-12-07) uses the `projects` array with `name` and `root_path`, and follows `has_more` and advancing `next_offset`; see [upstream source](https://github.com/DeusData/codebase-memory-mcp/blob/main/src/cli/hook_augment.c). The [upstream async documentation](https://github.com/DeusData/codebase-memory-mcp) describes terminal `state` and same-path/name status requests. These are interface references, not proof of the installed binary or a live host test. Unsupported shapes and pagination remain unverified.

## Operator workflow and limitations

Follow [operator setup](operator-setup.md). Do not submit a second index job, revoke a scope or overwrite harness configuration to make a verification pass. Review actual driver mapping and terminal state first. Native status and list sessions may cause configured watch/auto-index effects. Explicit native response shapes vary by version: unsupported shapes remain unknown. Directory identity is not source freshness, Git content identity or atomic isolation. The observer has no authenticated native root binding or coverage oracle. Existing RC1 plans lack frozen checkout identity; regenerate and review when possible. Actual project membership, graph coverage, freshness, harness connectivity and nine live agent definitions remain unverified. The actual host knowledge handover P13 remains unavailable. No new automatic indexing scheduler, retry driver, permission modification or migration. Review actual Git state before applying the package; use the owning installer for any different-version agent manifest.

Validation: companion evidence records actual packaged checks, including any incomplete runs; historical RC1's 458 passing tests are not fresh Final results. No independent model/host assessment. Final label is not production certification.
