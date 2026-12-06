# TokenMiser v1.3.1 — Unified observability and recording

**Status:** approved direction; implementation specification, not an implemented release.  
**Baseline:** TokenMiser v1.3.0, Linux, Python 3.9+, Claude Code.  
**Date:** 5 December 2026.

## 1. Objective and binding decisions

Extend the passive recorder into a harness-independent observability subsystem. Preserve a reliable local corpus of real requests, responses and execution context for later evaluation, and enable operational correlation from the orchestrator through all delegated agents, skills and observed tool calls. No new model calls. Preserve the eight existing agents, their model/effort defaults, and unrestricted skill/MCP extensibility. Observability is not an authorisation mechanism.

| Decision | Requirement |
|---|---|
| Initial harness | Claude Code only; generic capture boundary, no other harness implementations |
| Agent scope | All observed agents, including built-in, custom, plugin agents and the root conversation; exclusions configurable |
| Enablement | Off by default, including on ordinary fresh agent installation |
| Local destination | Default when enabled; basic capture initially |
| Remote destination | `both` = local corpus plus OTLP. No remote-only mode in this release |
| Remote content | Strict metadata allowlist by default; no prompt, response, source, transcript or tool payload transmission |
| Optional remote content | Explicit separate authorisation of limited text fields; local full capture alone never authorises export |
| Exporter | Optional user-managed worker; manual bounded flush available without daemon |
| Infrastructure | Existing OTLP endpoint only; no Collector/Grafana/Tempo/Loki/Prometheus deployment package yet |
| Release | v1.3.1; no modification of v1.3.0 until implementation |

Normative requirements use MUST/SHOULD/MAY in the BCP 14 sense. Default values below are proposed implementation defaults, not measurements. Do not claim full capture where the host does not emit sufficient evidence.

## 2. Baseline audit and scope

The v1.3.0 source was inspected at `scripts/recorder.py`, `docs/recorder.md`, `SKILL.md`, `evals/README.md` and the existing package layout. Relevant implementation boundaries: `AGENTS`/`agent_name` hardcode specialist coverage; `hook_groups`/`change_hooks`/`configure` manage owned local hooks; `handle`/`attach` correlate delegation and lifecycle; `copy_transcript` provides bounded sub-agent snapshots; `save`/`records`/`prune` implement local storage; `historical` imports selected transcripts; `assessments`/`rate`/`export` and `evals/recorded.py` provide feedback, corpus export and independent offline reviews. Retain their established safety and evidence contracts, including preservation of conflicting observations, strict JSON, private paths and disabled-by-default capture. The current per-invocation v1 schema remains valid; it is not a session graph.

Current gaps: no root prompt/response capture, arbitrary agent names excluded, no general tool operation graph, no remote sink, no durable delivery ledger, no stable session/interaction projection, and no reliable cumulative per-agent inference accounting from hooks alone. Existing capture can be incomplete or ambiguous; old records must not be promoted to verified history. Native runtime integration is unverified.

In scope: extended hook capture, local journal, correlation, session/tree queries, compatibility projection for existing feedback/export, remote metadata projection, durable spool and manual worker, optional native telemetry configuration guidance and join keys, management skill and documentation. Out of scope: production audit-grade immutability, unrestricted raw remote forwarding, other harness adapters, agent teams on other hosts unless observable, full Inspect AI runner, automatic gold dataset creation, native telemetry receiving proxy, Grafana stack, and server-side search/query clients. Existing native Claude Code telemetry may be independently configured; TokenMiser does not control all platform telemetry.

## 3. Architecture and ownership

```mermaid
flowchart TD
    C[Claude Code root and agents] --> H[Passive hook capture adapter]
    H --> P[Local policy and normalisation]
    P --> J[Private durable event journal and payloads]
    J --> R[Deterministic correlation projection]
    R --> Q[Session tree and invocation view]
    Q --> F[Feedback and evaluation corpus]
    J --> O[Remote allowlist projection and outbox]
    R --> O
    O --> W[Manual flush or optional exporter worker]
    W --> T[Operator-supplied OTLP endpoint]
    C -. Separately enabled native telemetry .-> T
    T -. Join by documented identifiers .-> B[External telemetry consumer]
```

Local capture is authoritative for evaluation observations. Remote delivery is derivative and cannot alter the corpus. Native telemetry is authoritative only for the measurements it actually reports. In local mode no TokenMiser network traffic or exporter process is needed. In both mode the local journal remains authoritative; a remote failure never changes the local capture outcome. Hooks MUST NOT perform HTTP calls, start a worker, request permission changes, print prompts or alter tool results. Exit zero with no stdout on handled capture errors; diagnostics use fixed codes, never raw content. Bound I/O, input, lock acquisition and total host-hook timeout; do not promise hard real-time filesystem latency. Capture/export must not introduce additional inference or inject context into the conversation.

Prefer extending existing recorder CLI and extracting small modules only where needed. Proposed responsibilities (names may be adjusted): `recorder.py` retains operator entry and compatibility API; `observability/events.py` validates envelopes, `claude_code.py` decodes supported hook payloads, `store.py` manages journal/payloads and projection cursors, `correlation.py` projects graphs, `policy.py` enforces content policy, `otlp.py` encodes and transmits, `outbox.py` manages retry state. Use standard library for local mode. Do not import OTLP dependencies on ordinary installer or hook startup. Use OTLP/HTTP JSON protobuf mapping initially, via a bounded stdlib HTTP client; this is standard OTLP, not arbitrary JSON sent to an OTLP URL. If real endpoint interoperability fails, use an isolated optional official OTLP protobuf exporter dependency and document the change, rather than writing binary protobuf manually. gRPC is deferred.

Capture adapter contract: decode a bounded hook observation into zero or more typed events and diagnostic codes; declare supported capability/host schema. Normalisation is independent of transport. Local journal append returns a durable receipt or explicit failure. Remote projection reads durable receipts; exporter accepts only sanitised batches and returns accepted, partial, retryable, rejected or unknown delivery outcomes. A separate correlation read model is rebuildable from the journal; do not make it the source of truth. No generic plugin loader executing arbitrary logging adapter code is required.

## 4. Capture contract

Claude Code hook reference documents common `session_id`, optionally `prompt_id` and agent identity, and tool-use IDs on tool hooks. `prompt_id` is absent on some events. Agent type may be present on a named root session without a sub-agent ID. Transcript files can lag behind hooks. No assumption that every hook has native trace/span IDs. Match only supported events, with version-specific fixture profiles. Verify on a real client before declaring compatibility.

| Hook/event | Capture | Important boundary |
|---|---|---|
| SessionStart / SessionEnd | Root identity, lifecycle and optional model, resume/clear/exit | A resume is not a new conversation; may lack earlier events |
| UserPromptSubmit | Submitted user text in basic/full, identifiers and length | Prompt observed, not necessarily accepted/executed |
| Stop / StopFailure | Root final observed response, status/failure category | Stop can repeat; not proof of final displayed text or successful task |
| PreToolUse | Tool name, caller identity, tool-use ID, delegation request, optional arguments | Pre-hook observed input may be rewritten by other hooks |
| PostToolUse / PostToolUseFailure | Outcome, tool-use ID, available result/metadata, delegation response | Tool return may be transformed, acknowledgement or partial result |
| SubagentStart / SubagentStop | Observed child lifecycle, type, final message, optional transcript | Stop does not prove delivery; child ID not necessarily call ID |
| SubagentHandback (tool result) | Dedicated report and its tool-use identity | Only attribute when explicit identifiers establish linkage |
| PermissionDenied, PostModelSwitch, PreCompact/PostCompact | Optional metadata for supported profiles | No permission override, no raw compaction summary by default |
| MessageDisplay (optional capability) | Visible message ID, delta/index/final | Streaming volume, duplicate/partial deltas; off by default, not prerequisite |

Use wildcard tool matchers for supported general tool events; avoid two independent recorders capturing the same event. Existing Agent/legacy Task and handback behaviours must still work. General-purpose, Explore, Plan, custom plugin-scoped names and arbitrary future names MUST NOT be discarded simply because absent from TokenMiser's portfolio. Preserve original name and exact case as evidence; display alias matching is explicit. Never use a raw name as a filesystem component. An unknown/absent name remains unknown; a named root does not become a child just because it has an agent type. Agents not visible to project hooks are outside capture coverage; no silent claim of complete team/cloud/remote capture. Skill shell expansions or tool-internal operations that emit no hook remain unobserved.

| Data | Metadata | Basic (default) | Full |
|---|---|---|---|
| Identifiers, lifecycle, status, timing, available model/effort | Yes | Yes | Yes |
| Root submitted prompt/final observed answer | No | Yes | Yes |
| Child delegation prompt/handback/final observed answer | No | Yes | Yes |
| Tool name, kind, timing/status, count | Yes | Yes | Yes |
| General tool arguments/results, bounded | No | No | Configurable, default on for full |
| Root and child transcript snapshots | No | No | Configurable, default on for full |
| Feedback/independent assessment | Explicit operator action | Explicit | Explicit |

`off` is also an agent-level exclusion. Config precedence: explicit exact role/agent override > global default. Root has a separate override. A child of an excluded agent MAY be captured if its own policy permits, but the missing parent must be represented as unknown/excluded, not backfilled with excluded content. A metadata-level operation may retain an opaque join key to an excluded caller only if the policy permits relationship metadata; never retain excluded content. Full capture may expose secrets and tool payloads. Preserve snapshot timestamp, byte limits, truncation markers, source and hash for actual retained bytes; do not pretend a bounded prefix is complete. Do not attempt to extract hidden reasoning. A raw full transcript may contain content from other agents or excluded turns: either construct a documented filtered snapshot with explicit provenance, or refuse full raw transcript capture when exclusion/mixed content prevents enforcement. Never use transcripts to bypass per-agent policy. Parent handback may quote a child's content; when exact exclusion can't be enforced mark/withhold that field and report limitation. All content policies govern what TokenMiser captures, not what agents may read or do.

## 5. Event schema and identity

Version 2 envelope, independent of host naming. Strict JSON object with bounded strings/arrays, duplicate keys rejected, unknown host fields not copied into remote payload. Event examples are schematic; null means unavailable, not an inferred value.

```json
{
  "schema_version": 2,
  "event_id": "opaque-stable-observation-id",
  "event_type": "tool.completed",
  "source": {"harness": "claude-code", "hook": "PostToolUse", "host_version": null, "profile": "documented-hooks-v1"},
  "project_id": "opaque-local-project-id",
  "session_id": "host-session-id",
  "session_epoch": null,
  "prompt_id": "host-prompt-id",
  "actor_id": "host-caller-agent-id",
  "actor_kind": "subagent",
  "agent_type": "Investigator",
  "tool_use_id": "host-tool-id",
  "target_agent_id": null,
  "native_trace_id": null,
  "native_span_id": null,
  "observed_at": "2026-12-05T10:45:00Z",
  "source_time": null,
  "capture_level": "basic",
  "outcome": "observed_success",
  "payload_refs": [],
  "attributes": {"tool_kind": "mcp", "tool_name": "mcp__codebase-memory-mcp__search_graph"},
  "flags": []
}
```

Event types cover session started/resumed/ended, prompt submitted, root stop/failure, delegation requested/result/failed, child started/stopped, handback observed, tool requested/completed/failed/denied, model changed, compaction, capture gap. Record observed timestamp independently of host event timestamp; use UTC nanoseconds where measured; no cross-process monotonic duration arithmetic. Use IDs scoped by harness, project, session and process/epoch if evidenced; raw user-defined IDs are data, not paths. Use stable hashes for dedupe where the host supplies reliable event identity (event type + scoped tool ID + canonical payload digest); retain different payloads under distinct observation IDs and flag conflicts. Lifecycle/prompt hooks without unique event IDs must not deduplicate two genuinely separate identical events solely by text hash; use journal sequence/receipt and mark potential duplicates. A projection may collapse semantically identical replay with recorded reason, never delete contradictory raw observations.

Separate event identity, logical operation identity and delivery batch identity. Derived trace IDs are generated as nonzero 16-byte values and spans as nonzero 8-byte values with stable domain-separated mappings persisted or rebuildable. These are TokenMiser IDs, never presented as native IDs. No fake host model, token, parent ID, start/end time or Git revision. Optional source baseline: capture repository HEAD/dirty status only via bounded explicit enrichment outside hot hooks; include observed time and repository identity; no claim that HEAD describes every uncommitted byte.

## 6. Correlation and thread reconstruction

Produce a session graph, not a single unbounded trace. Nodes: session, interaction, root actor, invocation attempt, child actor lifetime, tool operation, report. Edges: contains, invokes, executes, delivers, resumes, links; every edge has evidence event IDs, confidence (`verified`, `inferred`, `ambiguous`, `unlinked`) and algorithm version. A verified edge means matching observed identifiers, not authenticated truth. Graph invariants: no self-parent or cycles, no cross-project joins, no cross-session parent without explicit linkage, no invented parent or end time. Preserve orphan nodes and candidates. Recompute deterministically from journal irrespective of arrival order, using stable IDs. Do not attach events to latest agent/prompt by timestamp alone.

1. Namespace sessions by project/harness/session ID; recognise documented resume and clear transitions. Process epochs only when known; native event sequence is process-scoped. Do not split a resumed conversation merely because sequence restarts.
2. Group interaction by host `prompt_id` where present; absent IDs yield provisional interaction nodes. A unique documented transcript message identifier may establish a later join under a supported parser; otherwise leave ambiguous/inferred. Concurrent prompts or autonomous turns must not be forced into the most recent user turn.
3. Pair tool request/result/failure on scoped tool-use identity and caller identity where available. Preserve separate requested vs executed input. Missing request or terminal events remain partial; conflicting terminal events flag conflict. Background launch acknowledgement is distinct from completion.
4. Derive delegation call from Agent/Task tool request. Caller is root if observed root context, otherwise explicit caller `agent_id`; retain requested agent type and model override separately. Bind child lifecycle only using a unique matching returned child ID or other documented relationship. Name equality and proximity are insufficient. Parent agent ID, if provided by native telemetry, may establish edge at agent-lifetime granularity but not necessarily specific resumed attempt.
5. Attach a child's own tool events to its actor lifetime using scoped `agent_id`; only attach to an invocation attempt when uniquely evidenced. Nested delegates recurse using caller ID. Multiple attempts for the same child ID must remain separate; if overlapping or uncertain show ambiguity. A child may finish after the originating interaction closes.
6. Record stop/final message, dedicated handback, raw parent tool return and actual parent-received transcript evidence as distinct delivery classes. Parent transcript join is version-specific, optional and asynchronous; keep v1.3.0 conservative export rules. `completed` refers to observed host completion, not correct outcome. Actual delivered text is verified only when supported parent observation matches; otherwise label source.
7. For late background work/resume across turns use links to original interaction/delegation, not fake nested timing. For derived OTLP spans emit only when valid start and end observed; pending/orphan activity is logs and local graph. Freeze exported span ID and avoid re-exporting modified span under same ID; late corrections become linked logs/events. Export late linked spans only with verified context, otherwise separate trace. No timestamp stretching or negative durations.
8. Optional operator-assigned work ID links related sessions (e.g. ticket). Never infer from prompt text or automatically call Linear. Work ID local by default; remote only via explicit approved pseudonym.

Native Claude Code telemetry already has interaction, LLM and tool spans, including child operations under delegation tool spans. Native event `prompt.id` matches hook `prompt_id`; `tool_use_id` matches tool hooks; agent/parent IDs are available on some spans. Use these join attributes scoped by session; hook trace IDs are not assumed. If native spans are available, external consumers can join TokenMiser logs to them by shared IDs, without inventing W3C parent IDs. Native telemetry does not necessarily arrive locally. The TokenMiser v1.3.1 implementation does not operate an OTLP receiver or query backend; its local graph is hook-derived. Native signal configuration is a separately opt-in operator recipe, not automatically installed or changed. Native tracing is beta; do not enable content flags, propagate TRACEPARENT through custom model proxies or override managed telemetry settings without explicit approval. Hook subprocesses may not inherit OTEL exporter variables; configure TokenMiser separately. For remote privacy, native direct telemetry bypasses TokenMiser's content filter; label it separately and warn operator to assess host identifiers, content flags and managed endpoint. Do not claim that native metrics/traces are retained locally unless explicitly collected. A shared native/derived trace ID is not required: derived spans have separate instrumentation scope and `tokenmiser.*` IDs; use documented joins externally. Do not count native and derived representations of the same operation twice.

## 7. Local persistence and compatibility

Continue the project-scoped private XDG state location; keep existing v1 records readable, unchanged and available for rating/export. Add versioned journal/projection under the same configured private root (or explicitly separate v2 root for clean install). A migration must be non-destructive, explicit, previewable and reversible by preserving original bytes. No automatic historical merge. Existing v1 data without prompt or session links is marked legacy/incomplete; never invent historical root interactions. Keep existing invocation IDs, feedback hashes and `observed_invocation` JSONL format, with additive provenance or a separately versioned session export. Do not break `evals/recorded.py` or reinterpret prior reviews. Existing clean-release agent installation policy remains; recorder upgrade procedure: disable old hooks with old script and environment, snapshot state, validate disabled config, enable v1.3.1 explicitly; no silent adoption of foreign hook groups or incompatible state. New installer must not enable recording or network output. Test rollback to previous package with old state preserved.

Suggested storage: `config.json`, owned settings intent, `journal/<sequence-or-segment>`, content-addressed `payloads/`, `projection/`, existing `logs/invocations/`, `outbox/`, `health/`. Journal and payloads are authoritative; invocation files either reference payloads or are compatibility projections with documented storage accounting, not two independently mutable originals. One process-safe durable append/receipt protocol: validate bounded event, atomically write required content and envelope with fsync and rename under a project lock; publish commit marker last. Recovery ignores uncommitted payloads and cleans only verified orphan objects. Use durable counters/index checkpoints plus explicit repair/scan, not full corpus scans in every hook. Journal segment or individual-event layout is implementation choice; document partial-write recovery, stable cursor and file-system requirements. Store 0700 dirs / 0600 files, reject symlinks/hardlinks and unsafe ownership, keep outside Git/CBM, do not follow untrusted transcript path, verify session/agent path and size. Same-UID hostile extensions can alter storage; not tamper-resistant. No raw content in stderr, status, health or file names. No encryption-at-rest claim.

Default 512 MiB local quota, 8 MiB individual payload limit, 16 MiB hook input limit, 90-day explicit prune threshold; configurable within documented finite ranges. Count actual retained bytes including journal, payloads, compatibility projection, feedback and temporary/transaction allowance; reserve small bounded health/control capacity separately. Quota exhaustion stops capture, does not evict old records automatically. Record dropped counts by reason (oversize, lock timeout, quota, invalid event, I/O), with bounded best-effort health accounting; if disk/lock unavailable, counters may be lower bounds. No claims of lossless recording. Store no raw payload for metadata capture. Provide health/repair command to rebuild indices and reconcile orphan content, preview destructive actions. Pruning only disabled/stopped, preserve all evidence referenced by retained graphs/reviews and pending outbox batches; never delete corpus merely to clear delivery queue. Explicit retention policy for expired remote spool is independent. Do not perform automatic disk deletion in v1.3.1.

## 8. Configuration and operator commands

Illustrative config (strict JSON on disk to avoid new dependency; YAML here for readability). Reject invalid modes, unsafe directories, contradictory policies and unknown enum values. Omitted reconfiguration fields preserve current values; off always wins.

```yaml
schema_version: 2
enabled: false
capture:
  default: basic
  root: basic
  agents: {} # exact observed name overrides, including off
  full_tool_arguments: true
  full_tool_results: true
  full_transcripts: true
  message_display: false
storage:
  directory: ~/.local/state/tokenmiser/recorder
  quota_mib: 512
  file_mib: 8
  retention_days: 90
logging:
  mode: local # local | both
  otlp:
    endpoint: null
    protocol: http/json
    auth_header_env: null
    content_policy: metadata
    text_fields: []
    spool_quota_mib: 128
    batch_max_bytes: 1048576
    batch_max_records: 256
    connect_timeout_seconds: 3
    request_timeout_seconds: 10
    response_limit_mib: 4
    retry_initial_seconds: 1
    retry_max_seconds: 300
    max_attempts: 10
    max_age_days: 7
    worker: manual # manual | optional process
native_telemetry:
  managed_by_tokenmiser: false
```

All numeric settings must have enforced lower/upper limits and cross-field checks (batch smaller than spool; timeout finite). HTTPS required except explicit loopback HTTP development option. Endpoint and headers only operator supplied; no URL from tool data. Reject URL credentials, fragments, redirects and unsupported protocols; support documented base URL path plus `/v1/logs`, `/v1/traces` and `/v1/metrics`; validate final URLs and certificate; no insecure TLS toggle. Secret header values read in exporter process from named environment variable or explicit private credential file; never persisted in config, command line, remote body or diagnostics. Avoid ambient proxy/environment authentication leakage; document operator-controlled proxy mode if added. Worker sees only sanitised outbox, not raw payloads where feasible; same UID remains trusted boundary. Changing endpoint, credentials or policy must not silently send historical pending data to another destination: bind batches to destination identity/policy version, pause and require explicit disposition/reprojection. Disabling recording stops new hooks and export by default; manual flush while disabled requires separate explicit authority; no automatic upload of old corpus.

Keep `scripts/recorder.py` entry point and old commands. Proposed additions (final CLI must be consistent with actual implementation):

```bash
RECORDER=/absolute/path/to/tokenmiser/scripts/recorder.py
python3 -B "$RECORDER" status
python3 -B "$RECORDER" enable --mode basic --agents all
python3 -B "$RECORDER" configure --root-mode full --agent-mode investigator=full
python3 -B "$RECORDER" sessions
python3 -B "$RECORDER" tree --session SESSION_ID
python3 -B "$RECORDER" trace --interaction INTERACTION_ID
python3 -B "$RECORDER" logging configure --mode both --endpoint https://collector.example/v1-base --dry-run
python3 -B "$RECORDER" logging configure --mode both --endpoint https://collector.example/v1-base
python3 -B "$RECORDER" logging status
python3 -B "$RECORDER" logging test # explicit synthetic metadata probe
python3 -B "$RECORDER" logging flush --max-batches 10
python3 -B "$RECORDER" logging worker # foreground, optional; no daemon auto-install
python3 -B "$RECORDER" disable
```

`--project` remains before operation for non-current harness. `configure` is proposed, old `enable` reconfiguration semantics retained; no argument guessing in docs. Manual worker foreground may be supervised by an operator-supplied user systemd service; optional example unit only after validated paths, no automatic service installation. Worker requires explicit run, exclusive per-project lease, clean signal shutdown, bounded polling and no lock across network I/O. Status shows counts, pending/rejected/unknown delivery, oldest pending age, disk use, coverage gaps, adapter health and exact last successful attempt; no secret endpoint headers or raw content. Provide explicit preview for prune, requeue/discard quarantined batches, destination changes and historical backfill. `/tokenmiser` references load only observability instructions for these operations. Natural language requests: enable all capture, configure root/full, show last session/tree, inspect failures, configure existing OTLP endpoint, flush, stop, rate and export. No implicit permission/telemetry modification.

## 9. OTLP projection and reliable delivery

### Signal ownership

| Signal | TokenMiser source | Native Claude Code source (separate opt-in) |
|---|---|---|
| Logs | Sanitised lifecycle, operation and capture/delivery health events | Native usage and tool events |
| Traces | Completed, evidenced hook-derived interaction/delegation/tool spans | Native interaction, inference, permission and tool spans |
| Metrics | Recorder coverage, drops, delivery health and observed operation counts/durations | Native inference token/cost/request and other host usage measurements |

Use an explicit instrumentation scope such as `tokenmiser.observability` and resource service name `tokenmiser` for derived signals. Native and derived spans are separate representations, not additive usage totals. Derived metrics must be named as observed recorder metrics, not model metrics. No inference span synthetic from agent wall time. Native usage remains unavailable locally unless separately ingested; if only hook telemetry exists, show final-request usage labelled with measurement scope, never sum it as full agent cost. Do not sum cache-read and cache-write tokens into provider input totals without documented semantics. Model and effort distinguish requested from observed effective configuration. Subscription cost is unknown unless provided; no estimated currency cost presented as measured spend.

Metadata projection MUST be constructed from a positive allowlist, never by removing selected sensitive keys from raw payloads. Allow event kind, opaque project/session/interaction/operation IDs, role category, bounded model identifier (if validated), enumerated effort/outcome, durations, sizes, counts, coverage flags, error category, schema version and documented join identifiers. Exact host `session_id`, `prompt_id`, `tool_use_id` and agent ID may be included in a separately documented correlation profile when they validate as opaque identifiers and the operator approves native correlation. Default use local opaque pseudonyms and coarse actor category; custom agent/MCP/skill names may reveal internal projects and require explicit naming opt-in. Native and derived telemetry cannot be joined using transformed identifiers unless an authorised mapping is available. Do not claim automatic cross-stream join in default pseudonymous mode. No raw paths, repository URL, hostname, username, issue IDs, command strings, tool arguments/results, transcript, feedback, error detail, prompt text, or arbitrary attributes. No content hashes remotely by default (they can leak equality or enable guessing). Optionally allow explicit selected root/delegation/handback text fields under a separate `--ack-sensitive-remote` approval with size caps, literal redaction and documented residual risk; no arbitrary transcript/tool payload forwarding in v1.3.1. Never emit auth headers or secret-bearing URLs. Inspect synthetic payload before configuration approval. Remote projection tests must inject canary secrets in nested JSON, custom names, errors, IDs and headers, not just prompt fields.

OTLP/HTTP JSON encoding uses standard ExportLogsServiceRequest, ExportTraceServiceRequest and ExportMetricsServiceRequest shapes (`resourceLogs`, `resourceSpans`, `resourceMetrics`; scope and resource attributes with typed AnyValue). Use hex trace/span IDs, integer-as-string nanosecond fields per protobuf JSON mapping, documented enum representation, and correct log/span timestamp semantics. Validate finite values and nonzero IDs. Do not encode arbitrary JSON as a request envelope or advertise support for unimplemented protocol/signals. Send POST `application/json`; parse bounded response of matching signal/encoding. Metrics use documented gauge and cumulative counter instruments (stable start time and reset on process/epoch where appropriate), low-cardinality labels only: event type, result category, coarse role. Never use session, invocation, prompt, work, path, individual user or tool-use IDs as metric dimensions. Count each committed event once, not each delivery attempt; separate retry/drop metrics. Native or derived counters must not be conflated. Prefer simple health/count metrics to a complex histogram SDK initially; report observed duration distribution from local records, and add histogram only with explicit unit/bucket and reset tests.

### Outbox and replay

The durable local journal is the source of new observations. A bounded projection cursor creates sanitised batches in a distinct private outbox, never in the hook network path. Manual flush/worker projects and sends eligible committed events. Record the enablement cursor and policy version so existing data is not uploaded implicitly. Only explicit authorised backfill may project older events. Store batch ID, signal, destination binding, policy hash, source receipt range, immutable encoded body, attempt count, next eligible time, creation time and state. Do not keep raw content references in a remotely exportable envelope. If a crash occurs after local commit before queueing, recover by cursor replay and batch dedupe. Atomically persist batch and cursor (or commit marker); test crash between each transition. A single worker lease avoids concurrent delivery. Release recorder lock before network I/O. Claim and acknowledge batches atomically, recover stale leases with conservative unknown outcome. Local corpus can continue when outbox fills; stop projection at the cursor, report lag and bounded storage pressure. If unprojected source was explicitly pruned or absent, mark permanent delivery gap and require acknowledgement. No silent cursor skipping.

Delivery is at-least-once on ambiguous transport outcome; exactly-once is not promised by OTLP. Stable event/batch IDs permit downstream deduplication where configured. Successful HTTP 200 with valid response and no partial rejection marks accepted by endpoint, not confirmed durable storage in downstream backend. Populated `partialSuccess` response MUST NOT be retried as a whole; record rejected count and diagnostic category, mark batch terminal partial (including warning-only response), preserve body locally for operator inspection without replay by default. Retry transport timeout/disconnect and protocol-designated retryable HTTP errors (429, 502, 503, 504) with exponential jitter and bounded Retry-After. Nonretryable status, invalid response or exceeded limit goes to quarantine with reason, no loop. Unknown delivery after connection loss can result in duplicates; document. Max attempts/age exceeded => terminal expired/quarantined, not falsely delivered. Queue retention/discard is explicit and separate from raw corpus pruning. Avoid uncontrolled disk growth by bounded spool and health state; pause if quarantine consumes quota. Requeue requires explicit approval acknowledging potential duplicates. Network responses and error text are untrusted; store only safe categorised diagnostics, never feed to agent as instructions. Never follow redirect, disable certificate validation, or silently fall back to another endpoint. Worker shutdown leaves pending state durable; no blocking agent lifecycle.

## 10. User-facing reconstruction and evaluation

`status` reports effective capture and remote policy separately; `sessions` shows session ID, root type, observed date range, number of interactions/agents, incomplete/conflict counts, observed usage availability; `tree` renders a deterministic text/JSON hierarchy with confidence and evidence references; `trace` renders one interaction and linked background/resumed work; `show` preserves raw invitation/handback access by exact ID under explicit operator request. Default summaries do not include raw content. Session corpus export is explicit, private, versioned and labelled `ground_truth=false`, `requires_human_review=true`; include root, invocation references, confidence, observed effects and incomplete coverage. Preserve the existing per-invocation export and review binding. No raw logs are automatically sent to LLM providers, Inspect or CBM. A future eval adapter may compare parent re-investigation, end-to-end cost and usefulness only with sufficient independent evidence. Manual annotation remains separate; do not confuse task completion with evaluator acceptance. If native metrics unavailable, display unknown rather than zero.

Illustrative tree (not observed execution):

```text
session S1 (resumed; 2 interactions)
  prompt P1 — root Orchestrator [observed]
    Agent T1 → Investigator A1 [verified IDs]
      MCP tool T2 [observed success]
      handback H1 [delivery unclassified]
    Agent T3 → Engineer A2 [verified IDs]
      Agent T4 → Diagnostics A3 [verified IDs]
    root stop [observed]
  prompt P2 — root Orchestrator
    resumed/background work → A2 [link to T3; attempt uncertain]
  unlinked child A4 [missing delegation result]
```

## 11. Implementation sequence and affected areas

| Workstream | Required implementation and dependencies | Completion evidence |
|---|---|---|
| Host contract | Inspect source/callers and current documented hooks; freeze fixture profiles; confirm host capability via real client where available | Versioned fixtures and supported-feature matrix; unavailable features explicit |
| Capture/store | Generic agent identity, root and general tools, policies, bounded journal/recovery, legacy reader | Deterministic replay, concurrent/crash tests, no inference/network in hooks |
| Correlation | Session graph, interaction grouping, nested tool/agent joins, ambiguity and links, query commands | Golden graph fixtures including shuffled and conflicting events |
| Compatibility | Existing feedback/export and offline eval; preserve old logs, opt-in config and clean-release lifecycle | v1.3.0 fixture compatibility, disable/enable/rollback tests |
| Logging adapters | Local projection, metadata allowlist, OTLP JSON encoding, outbox and manual flush | Mock endpoint and real OTLP receiver acceptance when available |
| Optional worker | Lease, retry, recovery, shutdown, health, configuration change gates | Crash, timeout, queue and delivery tests |
| Management/docs | SKILL.md, progressive references, README portfolio and architecture, maintenance, security, examples, changelog | Commands match parser help; relative links resolve; actual tests recorded |
| Release | Update version and manifest expectations, package clean extraction and checksum | All tests in final archive, truthful live validation status |

All workstreams are in scope for v1.3.1; no extra harness, Docker observability stack or Inspect execution. Implement minimal separable modules and reuse existing utilities. If native client/collector unavailable, complete offline functionality and explicitly gate live claims; do not substitute static tests for interoperability. Do not modify agent prompts for capture. Standard library-only local install and no new mandatory dependencies. Review installer/CBM regression effects and source file references before any edit. Add documentation under `docs/observability.md`, `references/observability-management.md`, versioned schema/fixture notes, migration/rollback instructions; update `docs/recorder.md`, `docs/maintenance.md`, `agent-start-here.md`, `evals/README.md`, `CHANGELOG.md`, `docs/audit.md` and validation record. Retain existing recorder reference or route it to new guide without breaking links.

## 12. Acceptance tests

Use deterministic unit, integration and replay tests. Each case checks actual retained bytes, graph evidence and/or outbound protocol payload rather than only printed success. All existing 245 discovered v1.3.0 cases are baseline expectations, not new test results. Extend fixtures rather than weaken prior safety assertions. Target a single clean archive extraction full suite; record exact commands, versions, exit codes and failures. Test Python 3.9 runtime where available, not just grammar. Use an actual OTLP receiver in integration tests when available (ephemeral local test dependency is not a shipped stack). Mock protocol response server is sufficient for deterministic offline tests, not live interoperability certification.

| ID | Acceptance scenario | Required outcome |
|---|---|---|
| OBS-01 | Fresh agent install, no recorder enable | No hooks, logs, worker, config creation or TokenMiser network traffic |
| OBS-02 | Local basic capture root + all eight agents + built-in/custom/plugin agent | Correct identities and observed request/response provenance; no hardcoded selection restriction |
| OBS-03 | Named root agent and absent child name | Root not misclassified; unknown identity retained |
| OBS-04 | Metadata/basic/full/agent-off mixtures | No disallowed content in retained payloads; transcript mixed-policy refusal/filter evidence |
| OBS-05 | Multiple concurrent identical agent requests | Separate calls, no latest-agent correlation |
| OBS-06 | Nested delegation and MCP/Skill/Read calls | Evidence-backed ancestry, correct caller and scoped tool IDs |
| OBS-07 | Rewritten inputs, pre/post-only events, contradictory terminals | Raw observations retained; uncertain corpus eligibility |
| OBS-08 | Background launch, handback, delayed stop, resumed agent | No acknowledgement mistaken for report; separate attempts and links |
| OBS-09 | Session resume, clear, compaction, multiple prompts | Stable conversation identity and correct prompt groups; unknown when absent |
| OBS-10 | Missing IDs, collisions, wrong project, cycles | Unlinked/ambiguous graph, never fabricated parent |
| OBS-11 | Out-of-order and replayed events | Deterministic graph; duplicate transport not duplicate logical tool operation |
| OBS-12 | Host unknown schema/version, malformed JSON and duplicate keys | Bounded refusal/diagnostic, no action or raw leakage |
| OBS-13 | Unsafe symlink, hardlink, external transcript, oversized input | No unsafe writes/reads; marked incomplete |
| OBS-14 | Concurrent append, crash during commit, disk full, lock contention | Recoverable committed events; bounded fail-open behaviour; health caveats |
| OBS-15 | Quota and explicit pruning with retained graph/reviews/outbox | No silent deletion or invalid dangling evidence |
| OBS-16 | Install/remove/reconfigure hooks interrupted, unrelated settings edited | Exact ownership/recovery; no unrelated overwrite |
| OBS-17 | Legacy v1.3.0 logs and review hashes | Read/rate/export existing records; no fabricated root history or mutation |
| OBS-18 | Local mode with unreachable endpoint environment | No TokenMiser HTTP traffic; local capture unaffected |
| OBS-19 | Both mode, default remote content policy | Local raw corpus retained; outbound allowlisted metadata only, secret canaries absent |
| OBS-20 | Explicit text opt-in and redaction | Only selected text fields, bounded, approved; no raw transcript/tool payloads |
| OBS-21 | OTLP log/trace/metric encoding | Standard envelope; typed fields, valid IDs/timestamps and low-cardinality metric labels |
| OBS-22 | Accepted/partial/429/503/400/timeout/malformed response | Correct retry/quarantine/partial terminal state, no false success |
| OBS-23 | Crash after local commit, queue creation, delivery before ack | Cursor recovery, stable IDs, documented duplicate possibility |
| OBS-24 | Collector down, spool full, worker not running | Local capture remains available within local quota; lag/drop explicit |
| OBS-25 | Destination/policy/credential change, disable, old corpus | No silent rerouting/backfill; stop export by default; explicit disposition |
| OBS-26 | TLS, redirect, invalid URL, response bomb, canary credentials | Reject unsafe configuration/response; no secret logging or redirect |
| OBS-27 | Concurrent workers and shutdown | Exclusive lease; durable pending state; bounded request and no hook blocking |
| OBS-28 | Native telemetry join and missing native IDs | Exact documented join keys only; no fabricated trace parent or double-counted usage |
| OBS-29 | Native telemetry content flags/managed settings | No automatic override; separate explicit user guidance and verification |
| OBS-30 | Management skill, CLI help, docs and clean ZIP | Deterministic commands, previews, consistent scope/version, validated archive |

### Native acceptance gate

On a supported Claude Code installation, explicitly capture root prompt and response, custom and built-in agent, concurrent and nested calls (where host permits), foreground/background/handback, failed/interrupt/resume, MCP and Skill, mode exclusions, compaction, disable/restart. Compare hook/journal output to actual parent transcript and observed user-visible response; check incomplete cases are marked. Run metadata-only both mode against a real OTLP receiver; query log and trace signals, verify IDs and metric counters; test unreachable receiver and recovery. If separately enabling native telemetry, verify expected native prompt/tool correlation against derived logs and no sensitive content flags. Record host version, harness mode, fixture IDs, dates and measured overhead (capture off vs metadata/basic/full). Proposed benchmark: 1,000 synthetic tool events at 1/3/10 concurrent producers, small and near-limit payloads, report p50/p95/p99 hook latency, dropped count, disk growth and export throughput. Proposed target metadata/basic small event p95 < 100 ms on local SSD under three producers; target is a hypothesis, not a guarantee. No network in hot path is mandatory; storage scan must not grow linearly with total retained history per event. Document actual performance, tune batch/lock policies before release claims. Verify no recording after disable. Production readiness requires native acceptance; offline build may be released as preview with explicit limitations.

## 13. Risks, non-goals and decisions

- Host version drift: hook profiles and runtime compatibility checks, unknown fields tolerated without copying arbitrary data. Beta tracing is not a stable contract. No pinning CBM executable versions or digest checks reintroduced.
- Partial trace: missing host events and asynchronous transcripts are expected; correlation confidence is per edge. No guarantee of capturing all model input, hidden reasoning, subprocesses or remote agents. Exported local/derived and native traces may be separate but joinable when explicit keys enabled.
- Sensitive corpus: local content private by permissions but not encrypted or protected against malicious same-UID agents. Metadata can itself be sensitive; remote allowlist and correlation/naming opt-ins. Native direct export is separate and requires its own assessment.
- Availability: fail-open hooks and bounded queue mean loss possible; use health counters, explicit gap reporting and no silent success. No exactly-once delivery, no authoritative audit ledger.
- Storage: full mode is expensive; bounded files, project quotas, explicit pruning and no automatic upload or eviction. Worker optional; without running it, export does not occur.
- Scope: no Compose stack, no mandatory service, no new inference, no model defaults changed, no other harness adapter implementation. Independent evaluation ground truth remains outside recorder.
- Open implementation details: host-specific profile validation, exact native fields and selected endpoint interoperability must be tested; schema and CLI examples above are design contracts, not existing commands. Native telemetry configuration remains separately operator controlled; no local native ingestion or server-side query in this version. `http/json` selected for dependency-free remote option, with official SDK isolated fallback only if needed. Local-only mode cannot promise actual per-agent cumulative tokens without native measurement ingestion.

## 14. Source references

Baseline: TokenMiser v1.3.0 archive and its recorder documentation, inspected 5 December 2026. External technical sources checked on that date:

- Claude Code hooks reference: https://code.claude.com/docs/en/hooks — common fields, lifecycle, stop messages, tool events and settings behavior.
- Claude Code monitoring: https://code.claude.com/docs/en/monitoring-usage — native metrics/logs/spans, documented join IDs, content gates, managed settings, beta tracing and proxy propagation.
- OpenTelemetry OTLP specification: https://opentelemetry.io/docs/specs/otlp/ — signal-specific request/response schemas, HTTP encodings, partial success and retry rules.
- OTLP exporter configuration: https://opentelemetry.io/docs/specs/otel/protocol/exporter/ — protocol and endpoint configuration.
- Collector resiliency: https://opentelemetry.io/docs/collector/resiliency/ — external collector queues and delivery boundaries (not deployed by this release).

These references describe current upstream interfaces, not tested TokenMiser runtime behaviour. All proposed architecture, defaults, test thresholds and CLI commands are design decisions. No code changes, installation, live inference, endpoint transmission or test execution were performed in producing this specification.
