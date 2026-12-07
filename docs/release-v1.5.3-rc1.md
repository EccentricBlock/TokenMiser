# v1.5.3 RC1 — Omen setup and indexing handoff

Status: archive-based controlled-evaluation candidate, not a report of completed Omen host indexing. The product version is 1.5.3 (RC1 distribution); the trusted CBM component and its manifest identity remain 1.5.1, hardened component 1.4.0, recorder 1.5.0. Knowledge schemas and implementation are unchanged. Version choice permits clean ownership-aware replacement without changing the meaning of the existing product version.

Baseline: `tokenmiser-v1.5.2-final.zip`, SHA-256 `c891555643e812db9f009bbe2e8f71c79448f01d3476df8522e5be9f23a9869f`. Archive integrity verified before inspection. The Omen host checkout, actual Git status, `docs/tokenmiser-knowledge-enablement.md`, live driver/logs, native CBM and Claude Code are unavailable in the development container. The earlier uploaded knowledge handoff P1–P12 was inspected; P13 of the actual host note was not available. No inference is made about the current host branch or installed manifest version. Do not replace a dirty submodule with archive bytes without review.

## Handoff disposition

| Item | Change or next action |
|---|---|
| Step 1: verify previous batch and Git state | Host blocked. Use the read-only baseline commands and reviewed status plan/observer in [operator setup](operator-setup.md). No index submission or graph deletion. Native status, membership, root identity, freshness and coverage remain distinct. |
| 1: unsafe installer target | Reproduced baseline dry-run targeting the source directory. Guard implicit cwd under source/provider directories, refuse explicit install/add/remove inside actual source, keep explicit recovery inspection/uninstall possible. No upward guess. |
| 2: silent alias writes | Explicit warning for affected shared physical paths on dry-run and apply, explaining possible separate Git repository/submodule effects. Existing alias validation and ownership remain. |
| 3: misleading knowledge error | Name exact checked target and give scoped status guidance, including underlying policy-check exceptions. No change to admission or storage policy. |
| 4: ordering | Uninstalled trusted status/doctor next action and missing client-config guidance; residual legacy units are considered even without manifest. Missing client-config does not create a state directory. |
| 5: output parsing | `--result-only` removes tool catalogue for trusted projects/verify/index/index-status; retains native result, protocol and notes. Schema discovery and error checks still run. |
| 6: timeouts and batching | Document shell versus native deadline, async submission, persistent daemon, one in-flight default, durable intent and bounded polling. Do not resubmit uncertain/failed jobs. Optional observer records one pass only, not a submission driver. |
| 7: naming | Preserve historical relative slash-to-hyphen mapping; refuse exact/case-folded collisions, duplicate/overlapping roots and outside-container paths; compare existing native project identity separately. |
| 8: registration | Explain advisory collection/root metadata versus native graph writes, no trusted reconcile requirement. |
| 9: discovery | Explain recursive traversal, exclusions, worktree markers, errors and why depth-limited find is not equivalent. Candidate inventory, not universal exhaustive proof. |
| 10: submodule noise | Manifest-based logical/physical expected inventory in `list`; exact target, check, old owning uninstall and no-knowledge guidance. Shared native-backed cleanup fixture preserves existing content/store. |
| 11: empty read | Baseline archive `SKILL.md` is 4,712 bytes and readable; cannot diagnose actual host read/tool path. Provide physical path, stat, hash and read checks. |
| 12: knowledge | v1.5.2 already implements aggregate/scoped status, assignment-bound scope IDs, warning-only source permissions/umask, deterministic private-store fixtures. Preserve code and schemas; review actual host note and open scopes without revocation. Correct docs example that used skill cwd as harness; clarify opt-in adds references to selected agents. |
| 13: MCP entry | Inspect actual existing registration, compare with emitted native template; no overwrite or daemon stop. Host connection requires fresh session. |
| 14: live agent loading | Static definitions are not live agents. Verify actual nine names and MCP connection after session restart. No claim of live readiness. |

## Verification boundary

The supplied observer is optional operator example code, not a background scheduler or production policy engine. It makes no explicit native indexing or registration requests, but active native MCP sessions may cause native-configured auto-index/watch effects. It cannot authenticate prior driver output or verify a native root binding, membership, freshness or coverage from a `succeeded` field. Its plan and observations are private local evidence, not an acceptance certificate. The actual old driver and its project mapping must be reviewed before use. Same-path replacement before or after planning and native graph semantics need independent evidence. Existing client config, permissions, graph cache, knowledge store, scope and root inventory must remain intact. Do not change actual harness files or submodule pointers or commit/push without approval.

Use the companion validation logs for actual test commands/results; historical v1.5.2 evidence is not a fresh v1.5.3 result. Runtime/native and independent acceptance gates remain open. Product installer manifests are version-owned: inspect existing state with its original installer and perform clean replacement only after reviewing the actual branch and dirty state. To observe using the new CLI without replacing installed agent files, extract the candidate into an approved scratchpad and invoke its `scripts/cbm.py` and `examples/cbm_index_evidence.py`; confirm matching trusted component state and binary/cache/runtime first.
