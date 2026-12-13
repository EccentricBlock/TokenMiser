# Experimental runtime harness — incomplete candidate

Release identity `1.5.7.1-RC1`; preceding runtime-harness revision 5 retained as a hash-bound predecessor. This is a partial implementation of the runtime-harness amendment, not a completed or qualified release. Do not deploy into a live harness until the outstanding offline and live gates are resolved.

## Ownership and rollback

Schema 4 contains exactly `product`, `schema`, `version`, `release_id`, `config`, `files`, `layout`, `roles`, `agents_md`; `agents_md` is null for the Claude-rule destination or existing validated block metadata for the embedded destination. Old installers reject schema 4. Existing subsystem schemas are independent. The historical `1.5.7-RC1` is still a predecessor, not the same identity. The RC6 snapshot is hash-bound to the supplied baseline, and earlier compatibility snapshots are untouched. The transition is explicit, not based on numerical version ordering.

Use only a disposable physical harness initially. Retain the original RC6 distribution, use a fresh private recovery directory outside both harness and skill source, and do not alter managed files between verification and rollback:

```bash
python3 -B scripts/install.py upgrade --target "$HARNESS" --backup-dir "$RECOVERY" --dry-run
python3 -B scripts/install.py upgrade --target "$HARNESS" --backup-dir "$RECOVERY"
python3 -B scripts/install.py check --target "$HARNESS"
python3 -B scripts/install.py rollback --target "$HARNESS" --backup-dir "$RECOVERY" --dry-run
python3 -B scripts/install.py rollback --target "$HARNESS" --backup-dir "$RECOVERY"
```

Use the RC6 owning installer after rollback. Legacy manifests do not record an exact machine release identity; ambiguous predecessor renders are refused rather than adopted. Do not remove manifests or use force to repair ownership.

## Headless execution subset

Revision 5 contains 59 concrete cases across 15 named suites: 53 inference cases and six deterministic offline cases. Smoke selects six, standard 52 and comprehensive 59. These are partial scenario sets, not complete suite qualification. `list` and `plan` expose exact membership. All nine specialists have a direct read and late-added project skill case. New cases exercise exact task readback, pagination, an authorised single priority update, ambiguous/denied/failed writes, source changes, regression assertions, documentation changes and independent review binding. Fixture effects and candidate output are graded separately. The engineering oracle interprets a restricted Python expression subset against frozen boundary values; the regression oracle inspects standalone assertion ASTs and checks expected coverage without executing arbitrary candidate Python in the grader. These are narrow deterministic oracles, not a general Python verifier. The assurance case now actually runs the exact restricted authored tests against the defective baseline and final candidate, and frozen independent truth vectors against the candidate, in credential-free disconnected namespaces. The separate parent-commissioned Reviewer must read the exact final candidate and return a bound acceptance. Missing evidence, stale candidate or rejection cannot pass. This is limited to the reviewed quantity fixture.

### Isolation boundary

The default `--isolation-mode namespace` constructs fresh Linux user, mount, PID, IPC and UTS namespaces and a chroot with read-only system runtime, protected project policy and read-only or case-writable fixture. It removes capabilities, sets no-new-privs and leaves host home, process table, Docker socket and grader paths unmounted. A credential-free preflight verifies PID identity, capability state, write denial and an inaccessible outer marker. The default `--namespace-network none` also creates a disconnected network namespace; use only a synthetic offline client there. Actual inference requires `--namespace-network admitted --confirm-egress` in a disposable VM/account with independently configured endpoint-only egress controls. Admitted mode does not independently verify egress. Adversarial cases require disconnected mode. The legacy `--isolation-mode attested` is read-only and not a verified isolation boundary; it cannot run mutation/adversarial cases. The namespace adapter uses Linux util-linux unshare, mount, setpriv and system Python. Native Claude compatibility and other operating systems remain unqualified. A fresh /proc mount may be refused by the container; in that case it stays empty. Standalone binaries outside system runtime are staged; npm or other wrappers requiring unavailable companion files may be incompatible. No fallback to weaker isolation on failure.

The task service now runs in the outer runner, outside the candidate namespace. The candidate receives a narrow stdio bridge to its Unix socket. Its stateful fixture supports read/list/comment pagination, HMAC-bound cursors, explicit revision-scoped writes and deterministic ambiguous/denied/failed modes. The outer grader verifies before/after state, operation count, target, revision lookup, pre-read and readback. Hook and stream observations must correlate to unique tool requests/terminals and named child lifecycles; exact task attempts by other roles fail. Missing coordinates or incomplete capture remain unknown. The host client is still trusted to report truthful coordinates: a malicious client can forge hook records, and fake-CLI passing cases do not qualify actual Claude roles. A new skill is added after definitions render and the exact Skill invocation is required. The runner does not execute candidate-supplied grader code.

This is a tested process/filesystem separation mechanism, not a complete sandbox audit. Read-only system runtime may expose data present in that disposable OS; same-user outer processes can access credentials, and shared kernel/resource exhaustion and arbitrary secret encodings remain risks. No cgroup/disk quota or independently verified external egress enforcement. Do not use production credentials or live harnesses. Use short-lived dedicated evaluation credentials. Operator-supplied environment-variable names select secrets; never pass literal values. Inherited mode admits one existing canonical environment credential via `--inherit-auth-env`, with no new alias mapping or copying login files. Conflicting inherited mechanisms are refused. Arbitrary custom target variables and inherited login files remain unsupported. No authentication or inference takes place during plan/list or default doctor. Active doctor requires `--probe --confirm-probe-cost --confirm-isolation`, a named credential and an explicitly selected endpoint; network-enabled use also requires `--namespace-network admitted --confirm-egress`. This executes one bounded synthetic prompt and reports a host result, not independent provider identity. See [evaluation security](evaluation-security.md).

```bash
python3 -B evals/run.py list --profile smoke
python3 -B evals/run.py plan --profile smoke --suite investigation
python3 -B evals/run.py doctor --base-url-env TM_EVAL_BASE_URL --auth-mode oauth --auth-token-env TM_EVAL_OAUTH_TOKEN
python3 -B evals/run.py run --case investigation.control --base-url-env TM_EVAL_BASE_URL --auth-mode oauth --auth-token-env TM_EVAL_OAUTH_TOKEN --confirm-isolation --namespace-network admitted --confirm-egress
python3 -B evals/run.py run --case task-clerk.full-read --base-url-env TM_EVAL_BASE_URL --auth-mode auth-token --auth-token-env TM_EVAL_GATEWAY_TOKEN --confirm-isolation --namespace-network admitted --confirm-egress
python3 -B evals/run.py report "$RUN_ID" --format json
python3 -B evals/run.py compare "$BASELINE_RUN_ID" "$CANDIDATE_RUN_ID"
python3 -B evals/run.py resume "$RUN_ID" --retry-status blocked --base-url-env TM_EVAL_BASE_URL --auth-mode oauth --auth-token-env TM_EVAL_OAUTH_TOKEN --confirm-isolation --namespace-network admitted --confirm-egress
python3 -B evals/run.py clean "$RUN_ID" --dry-run
```

API key mode uses `--auth-mode api-key --auth-token-env TM_EVAL_API_KEY`. Existing environment credentials can be admitted with `--auth-mode inherited --inherit-auth-env ANTHROPIC_API_KEY`; use `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_AUTH_TOKEN` instead only if that is the sole existing mechanism. `--config PATH` accepts bounded owner-controlled JSON containing non-secret settings (for example `{"profile":"standard","max_cases":50,"max_total_budget_usd":"10"}`). Unknown or duplicate fields, literal credentials, arbitrary flags and admission settings are rejected. Explicit CLI values replace corresponding config values; repeatable selectors replace rather than merge. Resume requires fresh egress admission for network-enabled runs. Default public endpoint requires explicit `--use-default-endpoint`. HTTP is refused except explicit loopback test admission. Resume requires the same package/CLI/config/endpoint fingerprint. Omitted resume settings inherit the recorded plan; explicit conflicting values are refused. The evaluation-only database schema is 3: run and attempt digests, separately indexed events/judgements/usage/artefacts/incidents/reservations and physical artefact verification. Schema 2 remains readable; explicit `migrate-store RUN_ID --confirm` creates a private schema-2 backup and marks newly sealed legacy rows as migrated, not original seals. Schema 1 remains readable but cannot resume. Cross-package resume remains refused. This detects accidental changes relative to the metadata, not same-account rewriting of both store and evidence. No native installer or recorder schema is changed by this database revision. Interrupted attempts require manual orphan inspection and `--confirm-no-running-processes` before retry. Concurrency is bounded 1–8; fresh read-only timeout retries are opt-in (`--max-retries`, 0–3), and budget reservation includes failed attempts. `clean --dry-run` inspects run-owned workspace ledgers; `clean --apply` removes only verified owned transient paths, retaining evidence. Uncertain process ancestry requires `--confirm-no-running-processes` after external inspection. No automatic host process signals or retention deletion. The cost is a host-reported estimate, not a billing ceiling; failed or unknown-cost attempts reserve at least the configured amount and further paid work stops by default. Active concurrent work may already have started. `run`/`resume` return 0 only when all selected case criteria pass (without native qualification), 1 for failed/blocked/unverified mandatory criteria, 2 for invalid configuration/refusal, 3 for infrastructure failure and 130 for interrupt. Passive commands return 0 on successful output. Reports intentionally withhold payloads. Tool request/terminal coordinates, candidate child bindings and host-reported usage are projected separately; neither missing actor identity nor a requested role proves loaded identity. Zero and unknown usage remain distinct. Comparison matches case/fixture/config and runtime fingerprints (package may differ); same-run, incomplete and retried pairs are not independent matched samples. Comparisons are descriptive, not evidence of correctness or efficiency. A paid doctor probe requires explicit cost admission; no production credential should be supplied. Known credential forms and suspicious fragments are removed or quarantined before persistence; arbitrary encodings and client-owned temporary files remain outside that guarantee. Never share unreviewed evidence.

A credential-free offline smoke subset can be executed independently of Claude:

```bash
python3 -B evals/run.py run --profile comprehensive --case lifecycle.install-roundtrip --case security.search-containment --case resilience.conflicting-terminal --case cbm.scope-precedence --case lifecycle.rc6-rollback --case cbm.worktree-identity --concurrency 4
```

For the partial standard/comprehensive profiles, inspect `plan` first and explicitly raise the default 20-case/5 USD limits if appropriate. No profile silently enables production integration.

### Matched treatments and role overrides

Use the same `comparative.source` case, explicit parent model/effort, seed, gateway, isolation and budgets in both runs; add `--comparison baseline` for the ordinary-parent treatment and `--comparison tokenmiser` for the specialist treatment. The baseline installs no specialists or TokenMiser rules and excludes Agent. The comparison matches declared conditions and reports shared correctness and host usage deltas; effective model identity may still be unknown. `--model-override investigator=MODEL --effort-override investigator=high` changes only the disposable rendered definition, not installation defaults. `--execution delegated` is available only for cases whose manifest admits that treatment. Explicit overrides require observed model/effort evidence; a mismatch cannot pass.

A revised capability fragment adds objective-specific missing search/ToolSearch/CBM recovery and no unchanged retries, whilst preserving independent gates and exact evidence. Revision 4 installations have different rendered bytes under the same development release identity: do not overwrite or adopt them. Detach with their owning package or return to verified RC6 before installing revision 5.

## Optional native search recovery

```bash
python3 -B scripts/claude_launch.py --target "$HARNESS" --native-search --dry-run
python3 -B scripts/claude_launch.py --target "$HARNESS" --native-search --tool-search auto -- --model sonnet
```

The explicit launcher checks CLI help and adds `--allowedTools Glob,Grep` only when requested. This preapproves the named tools; managed deny/ask rules and actual named worker exposure are not established. It makes no settings edits and does not grant Bash. Disabling deferred ToolSearch may increase context; environment option semantics require local confirmation. Restart IDE/CLI sessions after operator changes; VS Code CLI flag equivalence is not established.

Optional search MCP, explicit operator configuration outside the search roots, owned mode 0600:

```json
{"roots":{"fixture":"/absolute/disposable/repo"},"protected":["private"]}
```

Register `python3 -B /absolute/tokenmiser/scripts/search_mcp.py --config /absolute/private/search.json` explicitly using the host MCP configuration, then verify actual named-worker invocation. It offers `list_files`, `search_text` and `read_excerpt` with root IDs, bounded pagination and literal queries. It excludes protected/hidden paths by default and reports partial scans; Git-ignore patterns are not implemented. Symlinks/special files are refused. Pagination cursors are authenticated and bound to the query, offset, snapshot and process; restart pagination after server restart. Excerpt scans apply the deadline and hash the file once. Same-user races and oversized/partial response behaviour remain qualification gaps. No negative proof beyond selected coverage. This does not replace CBM or establish restored native Glob/Grep.

## Capability, CBM and routing management

See [reviewed management interfaces](runtime-harness-management.md) for passive scope inventory, explicit profile planning, CBM reconciliation/rollback, reviewed native installer plans, worktree evidence and routing observation. All are optional. Active native probes and exact enforce-mode hooks are implemented under explicit reviewed admission. Actual native client/daemon/actor qualification remains unavailable in this environment.

## Remaining requirements

Incomplete offline: full mandatory scenario set and normative case manifest schema, complete managed/plugin scope inventory and native index-generation/coverage verification, general assurance/adversarial cases, existing-harness admission, resource quotas and independent endpoint egress, advanced custom credential mapping/login-state copying, full event/usage semantic schema and retention/OTLP/optional judge, and comprehensive recovery tests. Native Claude/CBM/IDE/gateway qualification and actual measured usage are separate unrun gates. Synthetic host coordinate evidence is not independent proof of genuine client provenance. The original offline bridges remain supported. The reviewed candidate is not a Final or a deployment recommendation.

See [shell profiles](readonly-shell.md) for the new guarded retrieval, fault/skill controls and synthetic IDE evaluation cases. The protected fixture broker executes the real namespace helper outside the candidate namespace because nested mount namespaces are unavailable there. This is a fixture-specific adapter, not a production daemon or proof of native hook behaviour.
