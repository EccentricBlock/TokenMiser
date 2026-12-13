# Experimental runtime harness — incomplete candidate

Display version `1.5.7-RC1`; unique release identity `1.5.7-RC1+runtime-harness`. This is a partial implementation of the runtime-harness amendment, not a completed or qualified release. Do not deploy into a live harness until the outstanding offline and live gates are resolved.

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

The revision-3 reviewed candidate contains 25 cases across 15 named suites: 21 read-only inference cases and four deterministic offline cases. Smoke selects six, standard 22 and comprehensive 25. These are partial scenario sets, not complete suite qualification. `list` and `plan` expose this distinction. The nine roles have at least one direct read case; write/test, nested delegation, independent gates, downstream use and comparative treatments are incomplete. The synthetic task backend implements exact read/list/comment/pagination and an explicitly authorised priority update with revision checks and failure injection in unit tests. Runtime MCP registration remains read-only: a protected independent effect journal and mutation isolation are outstanding. No actual inference case can pass the independent actor/effect gate yet.

Run only in a disposable low-scope environment with independent egress and filesystem controls. The runner's temporary HOME and filtered child environment do not prevent a same-user process reading host data, credentials or the grader. Do not use production credentials or a live harness. Inherited login mode is explicitly refused in isolation; custom auth-target overrides are limited to the documented mode destination. Operator-supplied environment-variable names select secrets; never pass literal credentials. Ensure the intended gateway supports the selected mode and permits this use. No authentication or inference takes place during plan/list; doctor probes only CLI version/help. CLI support remains unqualified. No strong isolation verification, external effect journal or complete secret exfiltration prevention is implemented.

```bash
python3 -B evals/run.py list --profile smoke
python3 -B evals/run.py plan --profile smoke --suite investigation
python3 -B evals/run.py doctor --base-url-env TM_EVAL_BASE_URL --auth-mode oauth --auth-token-env TM_EVAL_OAUTH_TOKEN
python3 -B evals/run.py run --case investigation.control --base-url-env TM_EVAL_BASE_URL --auth-mode oauth --auth-token-env TM_EVAL_OAUTH_TOKEN --confirm-isolation
python3 -B evals/run.py run --case task-clerk.full-read --base-url-env TM_EVAL_BASE_URL --auth-mode auth-token --auth-token-env TM_EVAL_GATEWAY_TOKEN --confirm-isolation
python3 -B evals/run.py report "$RUN_ID" --format json
python3 -B evals/run.py compare "$BASELINE_RUN_ID" "$CANDIDATE_RUN_ID"
python3 -B evals/run.py resume "$RUN_ID" --retry-status blocked --base-url-env TM_EVAL_BASE_URL --auth-mode oauth --auth-token-env TM_EVAL_OAUTH_TOKEN --confirm-isolation
python3 -B evals/run.py clean "$RUN_ID" --dry-run
```

API key mode uses `--auth-mode api-key --auth-token-env TM_EVAL_API_KEY`. Default public endpoint requires explicit `--use-default-endpoint`. HTTP is refused except explicit loopback test admission. Resume requires the same package/CLI/config/endpoint fingerprint. Omitted resume settings inherit the recorded plan; explicit conflicting values are refused. The new evaluation-only database schema is 2: run metadata has a digest and retained artefact references are checked for physical ownership, size and SHA-256 before resume. Schema-1 runs remain readable but unsealed and cannot be resumed by this build. This detects accidental changes relative to the metadata, not same-account rewriting of both store and evidence. No native installer or recorder schema is changed by this database revision. Interrupted attempts require manual orphan inspection and `--confirm-no-running-processes` before retry. Concurrency is bounded 1–8; fresh read-only timeout retries are opt-in (`--max-retries`, 0–3), and budget reservation includes failed attempts. `clean --apply` remains refused while verified orphan cleanup is incomplete. The cost is a host-reported estimate, not a billing ceiling; failed or unknown-cost attempts reserve at least the configured amount and further paid work stops by default. Active concurrent work may already have started. `run`/`resume` return 0 only when all selected offline assertions pass, 1 for failed/blocked/unverified mandatory criteria, 2 for invalid configuration/refusal, 3 for infrastructure failure and 130 for interrupt. Passive commands return 0 on successful output. Reports intentionally withhold payloads. Tool request/terminal coordinates, candidate child bindings and host-reported usage are projected separately; neither missing actor identity nor a requested role proves loaded identity. Zero and unknown usage remain distinct. Comparison matches case/fixture/config and runtime fingerprints (package may differ); same-run, incomplete and retried pairs are not independent matched samples. Comparisons are descriptive, not evidence of correctness or efficiency. `doctor --probe` explicitly refuses because active authentication probing is not implemented. Known credential forms and suspicious fragments are removed or quarantined before persistence; arbitrary encodings and client-owned temporary files remain outside that guarantee. Never share unreviewed evidence.

A credential-free offline smoke subset can be executed independently of Claude:

```bash
python3 -B evals/run.py run --profile comprehensive --suite lifecycle --suite security --suite resilience --suite cbm --concurrency 4
```

For the partial standard/comprehensive profiles, inspect `plan` first and explicitly raise the default 20-case/5 USD limits if appropriate. No profile silently enables production integration.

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

See [reviewed management interfaces](runtime-harness-management.md) for passive scope inventory, explicit profile planning, CBM reconciliation/rollback, reviewed native installer plans, worktree evidence and routing observation. All are optional. Native connection/probe qualification and enforcement remain unavailable.

## Remaining requirements

Incomplete: native capability observation and active probes; complete scope inventory across managed/plugin sources; native daemon and verified index/worktree binding; routing enforcement and verified actor/exception correlation; prompt-efficiency analysis; complete mandatory scenarios and case schema; protected mutation/effect oracle; verified OS isolation and existing-harness mode; complete event/usage schemas, comparison, judge, retention and orphan cleanup; exhaustive regression and all live gates. The original offline bridges remain supported. The reviewed candidate is not a Final or a deployment recommendation.
