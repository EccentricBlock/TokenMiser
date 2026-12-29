# Observability (v1.3.1 preview)

[Home](../README.md) · [Recorder compatibility](recorder.md) · [Management reference](../references/observability-management.md) · [Approved design](specifications/observability-v1.3.1.md) · [Acceptance matrix](observability-acceptance.md)

## Behaviour and architecture

Recording is **off by default**. Ordinary agent/CBM installation is independent. Once explicitly enabled, basic local capture includes root interactions, all observed Claude Code agents (including custom, built-in and plugin agents), and general tool operations. No new inference, external service, or Python dependency is needed. Local files are authoritative; OTLP is optional and derivative. It never changes the local observations. Only Linux/Python 3.9+ is targeted; live Claude Code and genuine OTLP receiver interoperability are unverified. This is an offline preview, not a production audit trail.

```mermaid
flowchart TD
    CC[Claude Code project hooks] --> H[recorder.py]
    H --> O[observability.py: validate and apply capture policy]
    O --> J[Private SQLite event journal]
    H --> V[Specialist compatibility records]
    J --> Q[Session graph and corpus export]
    V --> E[Existing feedback and offline evaluation]
    J --> P[OTLP allowlist projection and transactional outbox]
    P --> W[Explicit manual flush or foreground worker]
    W --> T[Existing OTLP HTTP endpoint]
    CC -. independently configured native telemetry .-> T
```

The new schema-v2 event envelope records scoped project/session/interaction/caller/tool IDs, actor kind, original names, observed wall-clock nanoseconds, hook type, status, capture level, selected attributes and policy-filtered payload. Missing identifiers remain absent. It does not reconstruct hidden model input. Exact tool-event replays are deduplicated; different observed payloads remain separate. Lifecycle events without an identity are retained individually. Root and child messages are observed hook messages, not authenticated final display or delivered reports.

`observability.sqlite3` lives in the existing private corpus directory. Standard-library SQLite, DELETE rollback journal, `synchronous=FULL`, transactional append/cursor/outbox, and project lock provide atomic durable commits on a supported local filesystem. The old v1 per-invocation files remain readable and writable for the twelve canonical specialist roles, including the planning roles, when capture permits. They are compatibility observations, not independently authoritative session graphs; they may be incomplete if a later compatibility write fails. No migration of old corpus bytes, no historical root graph invented. New generic agents are accessible through session views/exports, not the v1 `list/rate/export` interface. The outer recorder config stays schema v1 with additive settings for rollback compatibility; the journal and session exports are schema v2.

The event journal uses indexed operation/session lookups and a logical byte counter. Legacy projection still scans retained compatibility records/files; this is a remaining scaling limitation. The local quota considers estimated SQLite pages and cached compatibility bytes; outbox payload bytes have a separate bound but share the database, so physical storage/quota independence is not absolute. SQLite metadata and rollback/temp space can add overhead. Pruning releases pages for reuse, not necessarily physical file size. No automatic deletion. `health` reports lower-bound capture drops, not lossless auditing. A killed process or inaccessible filesystem may prevent accounting. Only same-UID trusted operation is supported, not protection against malicious extensions running as that UID. Files are private 0600, directories 0700; not encrypted. Exclude corpus from Git, CBM, backup and sync unless explicitly approved.

## Enable and configure

Run from the physical project root (or prefix an operation with `--project /absolute/harness`). Keep `XDG_STATE_HOME` and `CLAUDE_CONFIG_DIR` consistent between hooks and operator commands.

```bash
RECORDER=/absolute/path/to/tokenmiser/scripts/recorder.py
python3 -B "$RECORDER" status
python3 -B "$RECORDER" enable --mode basic --agents all
python3 -B "$RECORDER" configure --root-mode full --agent-mode investigator=full --agent-mode task-clerk=full
python3 -B "$RECORDER" health
```

`enable` also reconfigures; `configure` requires an enabled recorder. A fresh configuration uses all agents, root basic, 512 MiB quota, 8 MiB file/envelope limit, 90-day explicit pruning. `--mode metadata|basic|full` sets the default; `--root-mode off|metadata|basic|full` and repeated `--agent-mode NAME=LEVEL` override. Exact observed custom names are case sensitive; the twelve specialist aliases also accept lowercase. `--agents all` includes arbitrary future names, and its agent list is refreshed from the installed recorder each time the configuration is read (see [recorder](recorder.md)); other explicit selections restrict sub-agent scope, not root. An unknown name under content restrictions is metadata-only or excluded. Both caller and delegation target policies constrain captured prompt/result. Overrides persist across reconfiguration. `--mode metadata` does not erase old records. `--tool-arguments off`, `--tool-results off`, `--transcripts off` suppress corresponding full-mode payloads; basic prompt/report content is independent.

| Level | Retained content |
|---|---|
| metadata | IDs, observed status/timing, tool name, requested/observed model where present; no prompt/report/tool payload |
| basic | Metadata plus user/delegation prompts, observed final messages, dedicated handbacks and available parent text, subject to restrictions |
| full | Basic plus general tool input/output and transcript snapshots where the entire capture policy is full |
| off | No new events for that actor |

Mixed basic/full settings still capture ordinary prompts and reports. Opaque full tool payloads and raw transcripts are refused unless the entire policy is full. When any actor's content is excluded or metadata-only, the journal refuses potentially mixed final/handback/parent-result text. Legacy explicit-selection compatibility capture is limited to the old specialist records and projects permitted fields instead of arbitrary raw results. This still cannot guarantee information-flow isolation for content quoted in allowed prompts or other messages. For unrestricted full capture the supported native transcript layout is `<CLAUDE_CONFIG_DIR>/projects/<encoded-project>/<session>.jsonl` or `<encoded-project>/<session>/subagents/agent-<id>.jsonl`; the preview accepts a conservative project-path encoding, and records refusal instead of reading arbitrary paths. Existing supported legacy specialist snapshots are preserved under stricter path verification. Snapshots can lag; they are bounded, not proof of completeness.

## Reconstruct the thread

```bash
python3 -B "$RECORDER" sessions
python3 -B "$RECORDER" tree --session SESSION_ID
python3 -B "$RECORDER" trace --session SESSION_ID --interaction PROMPT_ID
python3 -B "$RECORDER" session-export --session SESSION_ID --output /private/session.json --ack-sensitive
```

Queries return JSON. `sessions` lists observed intervals, interaction/actor counts, incomplete counts and unknown usage; `tree` returns nodes and confidence-labelled edges with event IDs; `trace` expands uniquely linked child operations including missing-prompt events, retaining actual prompt identity. `contains`, `executes`, `observes`, `invokes` edges are evidence-backed, not inferred by latest timestamp. Tool identity is scoped by caller/session; reused child identities, conflicting calls, mismatched names, self/cyclic ancestry or missing IDs are partial/ambiguous/unlinked. The session graph is deterministic for a fixed journal. There is no fabricated historical graph. Background launch acknowledgement is not the final handback; reports are distinct observations. Actual parent-displayed text is not established by these hooks. Native cumulative tokens, per-agent cost, and full parent transcript reconciliation remain unknown. Existing specialist `list/show/rate/export` and `evals/recorded.py` still work for v1 observations. Session export is private versioned JSON, not the existing v1 JSONL evaluator input; it includes sensitive raw allowed payloads and requires review. Export refuses overwrite.

## Optional remote delivery (local + OTLP)

No deployment stack is shipped. Use an operator-approved endpoint. HTTPS is required except explicit loopback HTTP development. URLs cannot contain userinfo, query, fragment or credentials; do not encode secrets in paths. Requests use direct HTTP(S), certificate verification, no ambient proxy forwarding, redirects or insecure TLS switch. Only OTLP/HTTP JSON is implemented (not gRPC/protobuf binary).

```bash
python3 -B "$RECORDER" logging configure --mode both --endpoint https://collector.example/otlp --dry-run
python3 -B "$RECORDER" logging configure --mode both --endpoint https://collector.example/otlp
python3 -B "$RECORDER" logging status
python3 -B "$RECORDER" logging test
python3 -B "$RECORDER" logging flush --max-batches 10
# Optional foreground worker; supervise yourself if required:
python3 -B "$RECORDER" logging worker
```

Use `--allow-http` only for `http://127.0.0.1:4318` or other loopback development receiver. The exporter adds `/v1/logs`, `/v1/traces`, `/v1/metrics` to the supplied base path. Optional `--auth-header-env TOKENMISER_AUTH` reads the full Authorization value from that environment variable in the exporter process, not the command line or config value. `--no-auth` removes the setting. It is not sent to other URLs. Do not put credentials in shell history. `logging test` deliberately sends a synthetic metadata-only probe to the configured endpoint and is an explicit network operation.

Default remote output is a positive metadata allowlist: enumerated event kind, coarse role/status/level, HMAC-pseudonymous project/session/interaction/operation/actor/target IDs, validated model/effort, timestamps and derived trace correlation. Raw prompts, code, errors, tool data, arbitrary names and native identifiers are excluded. `--native-join` and `--names` are explicit opt-ins; reset with `--no-native-join`/`--no-names`. Native identifiers are sensitive even if syntactically valid. Derived trace/span IDs are not native IDs. Native join is possible only when actual matching host identifiers are explicitly enabled. The log trace ID and derived root/tool/delegation spans use a common pseudonymous trace ID for an observed prompt. Spans are emitted only for unique observed start/end pairs; the remote view groups spans by trace, not a fully nested distributed span tree. Local graph is the richer ancestry view. No synthetic inference spans or model token/cost totals. The exported cumulative counter counts projected observations in the current remote policy epoch, not provider requests.

Explicit limited text opt-in requires `--ack-sensitive-remote --text-field FIELD` for each chosen field (`prompt`, `delegation_prompt`, `final_message`, `parent_tool_text`, `handback`); optional `--redact-file /private/literals.json` supplies up to 1000 literal strings for case-sensitive replacement; max 4096 characters per transmitted text field. This is not comprehensive redaction. No raw tool payload or transcript remote mode. Use `--metadata-only` to restore metadata-only content. Preview and explicitly approve any destination/content change. Redaction literals are retained locally in the private config, not displayed in status.

The durable outbox and cursor share the journal transaction. Config binding and credential fingerprint prevent silently reusing a batch with a different destination/policy/credential. New enablement starts at the current cursor; **old history is not uploaded**. Pending/quarantined batches or unprojected old-policy events block reconfiguration. `logging discard` previews; `logging discard --apply [--include-unprojected]` explicitly deletes only unsent remote batches and optionally advances the remote cursor, never deletes local observations. `logging requeue [--id BATCH_ID]` previews quarantined selection; `--apply --ack-duplicates` retries intentionally (possible duplicate delivery). The operator should inspect local and remote data before requeue. No general historical backfill command in this preview.

Outbox default 128 MiB payload quota (`--spool-mib 2..1024`); max 64 observations per projection batch and 1 MiB log envelope. Full spool stops cursor advancement; no automatic eviction. Worker/flush claim one batch under an exclusive per-project exporter lease, release the recorder lock before network calls, and check config between requests. Default retry cap 10 attempts, seven days; retry 429/502/503/504 and ambiguous transport loss with bounded backoff and Retry-After. Nonretryable/malformed replies are quarantined. A populated partial success is terminal partial, not retried automatically. Endpoint HTTP 200 with valid JSON is acceptance by that receiver, not proof of durable backend storage. Crash after transmission before ack may duplicate; stable IDs permit dedupe where backend supports it. `logging status` shows cursor/latest, queued states, oldest pending, unknown delivery and last successful attempt. The worker is optional foreground polling (two seconds); Ctrl-C stops it, process kill may leave one unknown delivery. Hooks never make network requests or launch the worker. A concurrent disable may allow an already claimed request to finish; stop the worker before disabling for a clean cutoff.

## Native telemetry (separate, not installed)

Claude Code has native OTel support: see [monitoring usage](https://code.claude.com/docs/en/monitoring-usage). Follow the installed host's documented environment/config and managed policy for endpoint, signals and tracing. Do not automatically enable content flags or pass tracing context through model proxies. Native direct export bypasses TokenMiser's metadata filter. Native prompt/session/tool identifiers may be joinable with explicitly authorised `--native-join`, but no receiver/query proxy, native usage ingestion or automatic native config editing is implemented. Do not sum native and derived tool observations as distinct inference operations. Do not claim complete per-agent token/cost measurements.

## Retention, recovery and migration

```bash
python3 -B "$RECORDER" disable
python3 -B "$RECORDER" prune --older-than-days 90
python3 -B "$RECORDER" journal-prune --older-than-days 90
# Apply only after inspecting the preview and stopping active sessions/worker:
python3 -B "$RECORDER" prune --older-than-days 90 --apply
python3 -B "$RECORDER" journal-prune --older-than-days 90 --apply
python3 -B "$RECORDER" repair
```

Legacy prune retains lifecycle evidence for retained invocations. Journal prune operates on complete expired sessions and refuses pending/quarantined outbox; sessions with retained v1 invocation/review records or unprojected remote receipts are protected. Deleting old observations is irreversible; SQLite pages may remain allocated for reuse. `repair` refreshes legacy byte accounting and reports health, not corruption repair. Back up the entire private state while recording and workers are stopped. Never edit the database manually to resolve hook ownership or force cursor advancement. Before changing release, disable with the **original** recorder/script environment, snapshot config/corpus, uninstall old agent release with its owning installer, replace skill, install the selected release and explicitly re-enable with the desired capture selection. Older explicit selection is preserved unless changed. Roll back by disabling with the new owning recorder and restoring the pre-upgrade state and original package; do not overwrite newly captured observations without separately preserving them. No automatic historical merge. Existing review hashes retain their v1 semantics.

## Validation and limits

See [acceptance matrix](observability-acceptance.md), the external release evidence, and [approved specification](specifications/observability-v1.3.1.md). Offline replay and loopback mock HTTP tests are not native integration. Before operational use follow the native acceptance gate in the specification, including exact hook payloads, visible handback comparison, nested/concurrent/background agents, disable/restart, real OTLP logs/traces/metrics, collector outage and resource use. No Grafana/Collector deployment, other harness integration or full Inspect AI runner is included.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

## Optional routing evaluation (v1.5.4)

The [specialist routing guide](specialist-routing.md) describes an offline evaluator for existing session exports. It does not change hooks, capture modes, event schemas, export privacy or permissions. Use separately approved metadata capture in a disposable trial, verify overrides do not exclude generic-agent attempts, and supply independent route labels. Unknown/missing observations are not passes.

## Headless runtime reconciliation

Recorder 1.5.2 retains the existing hook inventory and storage schemas. Capture refusals use fixed diagnostic categories and explicitly indicate whether a lower-bound health counter was recorded. A refused out-of-project cwd remains refused. Check the actual registered project and script path; multiple project/local settings sources or worktree inheritance may launch duplicate hooks. Never merge different project stores or suppress root validation to fix duplicate errors.

`PermissionDenied` is a host auto-mode hook, not a general headless denial notification. A captured denial is a terminal observation, not execution; conflicting terminals remain ambiguous. `health` counts retained observed denial events but reports actual denials and unavailable-tool calls as unknown. Default-mode denials and attempts to invoke absent tools can be invisible to hooks.

For an explicitly authorised, private `claude -p --output-format stream-json --verbose` capture, use:

```bash
python3 -B evals/stream_audit.py /private/attempt.stream.jsonl --tree /private/attempt.tree.json
```

The optional schema-2 tree must belong to the same session. This read-only projection reports exact frame/line and operation coordinates for structured denial notifications and the specific observed unavailable-tool error format, and preserves request and tree evidence references. It does not open transcripts, ingest observations into the recorder, prove capture completeness, reconstruct missing actor identities, authenticate evidence or generalise a failed call to permanent tool absence. Nested events and unknown response formats can remain unobservable. Host-reported cumulative cost frames are kept separately; identical values are not added and differing cumulative values are not treated as independent charges. These are not verified billing records. Use private files owned by the operator; review output before sharing.

RC2 additionally records the structured denial category, only verbatim allowlisted non-payload denial messages, and their frame references. Other reason text is redacted or missing, not silently treated as a known category. Each result frame retains `is_error`, recognised subtype, reported outcome and cost separately: even a `success` subtype may have `is_error: true`. The last reported result is a coordinate, not verified total usage, billing or objective acceptance. Tree comparison requires verified actor/session membership and operation-to-observation edges; linked projection evidence is not original hook evidence. A success-like tree terminal alongside a stream failure is contradictory, not recovery. The tree's null actor ID is never proof of root identity.

The RC2 report also retains structured tool-result error flags and candidate Agent/Task request/return coordinates, requested background mode and recognised returned status (`async_launched` or `completed`). A missing request flag is not foreground; an asynchronous launch is not a completed child. Matching returned child IDs are navigation leads for denial analysis, not authenticated ancestry. Monetary JSON numbers are parsed as bounded decimals to avoid binary floating-point rounding and underflow; individual result values are not additive charges.

See [read-only shell](readonly-shell.md) for v1.6-Beta1 profile configuration, policy observations and current qualification limitations.

Guard decisions are observations, not execution or terminal events. RC1, 1.5.7.1, 1.5.7.2, 1.5.7.3, 1.5.7.4, 1.5.7.5 and 1.6-Beta1 policy versions are projected through the existing fixed OTLP allowlist. See [shell profiles](readonly-shell.md#recorder).
