# TokenMiser v1.5.2-RC1 — knowledge usability release assessment

Baseline: `tokenmiser-v1.5.1-final.zip`, SHA-256 `54d59a980b626e6a27fc56f0f3eef4ba9365680c1fa9932ae845bc3e37d9af12`. Product installer version 1.5.2; this distribution is RC1. No migration of the knowledge schemas or existing data. CBM, recorder and agent definitions are retained.

## Operator handoff disposition

| Finding | Disposition |
|---|---|
| P1 | Aggregate status and per-harness readiness; distinguish metadata/dependencies from actual bundle/scope/live readiness. |
| P2 | Explicit assignment/scope IDs in create response and envelope; inventory and idempotent closure. |
| P3 | Consistent stage ID for validation and publication; separate journal ID for recovery. Earlier callers expecting a journal ID from first publish must use the new journal field or active operator pending result. |
| P4 | Read-only scope inventory and preview supported; no existing scope automatically closed. Operator must confirm whether old broad scope is unused. |
| P5 | Explain `APPLICABILITY_UNKNOWN`, `KNOWLEDGE_PENDING` and dependency limitations. Curation clears knowledge pending; acceptance alone does not. |
| P6 | Document retained terminal before/after journal records, active versus terminal state, and confirmation-bound bundle cleanup. No implicit deletion. |
| P7 | Reproduced baseline under 0002; explicit private fixture modes plus advisory source-path and actual process-mask checks. Actual managed state and ancestor checks remain strict. |
| P8 | Dependencies remain unpinned. Optional venv; document tested and operator-reported toolchains separately. |
| P9 | Distinguish disposable trials from authorised live installation; no actual user XDG changes. |
| P10 | External MCP/submodule issue; document diagnosis, no changes outside this distribution. |
| P11 | Native probe is not live harness connectivity; restart and verify actual client on host. No runtime available here. |
| P12 | Document actual review-bound acceptance and subsequent curation, including resuming a closed unassessed attempt. Synthetic acceptance test retained. |

## Safety and limitations

`INSECURE_UMASK` is advisory for a process mask allowing group or other write; `WRITABLE_SOURCE_PATH` is advisory for current-user-owned source directories. A permissive mask alone does not prevent setup. Actual private managed storage and non-writable ancestors, physical identity, classifications, scope, CAS, native validation and evidence rechecks remain enforced. No chmod or login policy changes. Shared source writers remain a risk; no hard isolation is claimed. No host account, external MCP configuration, Git submodule, old scope or actual KB content modified. No new dependency or pin, automated applicability promotion, automatic acceptance, CBM lifecycle changes or new role permissions. Aggregate status is not a proof of availability of every bundle or live model/client.

See [operations](knowledge-operations.md), [review and curation](knowledge-review-and-curation.md), and [upstream dependencies](knowledge-upstream.md). The exact validation runs, source inventory, remaining checks and results are supplied as companion evidence; historical test totals are not current execution evidence. Native tests are disposable fixtures, not live independent Reviewer or user-host trials. Prior normative acceptance limitations remain open. Install using the previous owning installer to remove its agent/skill files before clean replacement; do not remove the existing knowledge store.
