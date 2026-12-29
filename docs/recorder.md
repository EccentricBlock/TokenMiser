# Specialist recorder compatibility (v1 schema)

For v1.3.1 root/custom agents, general tools, session graphs, capture policy and optional OTLP delivery, read [unified observability](observability.md). The original per-specialist commands and record schema below are retained.

## Purpose and scope

Collect real-world delegation prompts, observed outputs and optional transcripts for future evaluations. The recorder is independent of `install.py`, CBM and Inspect AI; fresh agent installation does not create recorder state, install hooks or capture anything. It uses Python 3.9+ standard library on Linux, under the same trusted UID as Claude Code. No additional inference or model changes. The v1 compatibility view captures the twelve specialist names, including the planning roles, case-insensitively; the v2 journal also captures all observed agents and root interactions. Optional OTLP and SQLite storage are documented separately. Configure per harness, not per individual repository nested inside it.

## Enable and configure

From the physical harness root, set `RECORDER=/absolute/path/to/tokenmiser/scripts/recorder.py`. Use `--project /absolute/harness` **before** the operation when working elsewhere. Commands return JSON, with exit 2 on management failure. Hook invocations always return exit 0 on handled errors, with a generic diagnostic on stderr and no permission decisions or stdout. The hook process may still be killed by the host or timed out.

```bash
python3 -B "$RECORDER" status
python3 -B "$RECORDER" enable --mode basic
python3 -B "$RECORDER" enable --mode full --agents investigator task-clerk
python3 -B "$RECORDER" enable --mode basic --agents all --quota-mib 512 --file-mib 8 --retention-days 90
python3 -B "$RECORDER" disable
```

`enable` also reconfigures; omitted options preserve existing configuration (mode becomes basic if previously off). Defaults: all observed agents in the v2 journal, basic when enabled, 512 MiB total per project, 8 MiB per file, 90-day prune age. File limit max 16 MiB; input hook and import limit 16 MiB. `--log-dir /absolute/private-storage` chooses a parent directory; the recorder appends a SHA-256 project-path identifier. Existing nonempty corpus cannot be silently relocated. Log directories must be outside the selected project, physically resolved, owned by the invoking UID and private. Do not point them at any other repository or shared directory. The CLI does not discover every Git repository on the host. XDG_STATE_HOME defaults to `~/.local/state`; use the same environment for hook and operator commands.

With `--agents all` (`capture_all`), the agent list is taken from the installed recorder each time the configuration is read, so agents added by an upgrade, such as the planning agents `coordinator`, `create-plan` and `build-plan`, are included without reconfiguring. `config.json` keeps the older list until the configuration is next written. An explicit `--agents` list is stored as given and does not grow. Live capture of the newly added names is unverified.

Enable merges dedicated hook groups into `.claude/settings.local.json` and retains unrelated settings semantically (JSON formatting may change). Existing settings must be valid JSON; symlinks/hardlinks and ownership conflicts are refused. The exact owned groups are recorded in private config. Disable switches capture off first and removes only the owned groups; if they drift, disable remains effective but manual settings reconciliation is required. A newly created settings file may remain empty. Review hooks via `/hooks` and `/status`; restart the session if necessary. Managed settings or host hook policy may override or suppress capture. No automatic permission grant. Do not edit settings concurrently: the recorder serialises its own commands, not arbitrary external editors.

Before moving/removing the recorder source or replacing its implementation, run the **old** recorder's `disable` from the correct harness with the original environment. Agent-only upgrades leave hooks and recorder configuration untouched if the recorder path and implementation remain identical. `install.py uninstall` deliberately does not modify settings or recorder state. Keep raw logs; enable the new recorder explicitly. Schema v1 is retained by v1.3.0. Old records have no new provenance fields; missing fields remain unknown. Agent ownership upgrades are explicit and separate from recorder state. In v1.3.0 a disabled configuration records pending hook installation/removal before publishing settings. Repeat the same `enable` (with the same options and script path) or `disable` to reconcile an interrupted publication when exact groups match. Partial, duplicated or externally modified groups are refused; inspect status and reconcile manually. Old orphaned hooks without a recorded intent cannot be adopted. Settings replacement compares original bytes before publication and fsyncs the containing directory. This is not a lock against external editors or a multi-file ACID transaction. Never delete unrelated settings or the corpus to repair a hook.

## Data layout

```
~/.local/state/tokenmiser/recorder/<project-hash>/
  config.json
  lock
  logs/
    invocations/<invocation-hash>/
      metadata.json
      request.md
      executed-request.md       # only when post-hook input differs
      agent-result.json         # structured parent tool response
      response.md               # text blocks from completed parent tool result
      handback.md               # dedicated delivered report, where correlated
      final-message.md          # stop message; not necessarily delivered report
      error.txt                 # failed call, where supplied
      transcript.jsonl          # optional full-mode snapshot
      parent-result.json        # historical import only
    lifecycle/<session-agent-hash>/<event-hash>.json
```

Folders are keyed by opaque hashes, not agent names or dates; `list --agent` filters metadata. Record identity is `(session_id, tool_use_id)`, not latest agent. Lifecycle observations are separate because the start/stop hooks do not expose the original parent tool-call ID. The parent tool result's `agentId` binds them when unique; reuse/resume or multiple distinct reports/stops is marked ambiguous. Lifecycle-only events without a matching parent remain separate. A stop event alone is not proof of delivery. `async_launched` is a launch, `background_stopped` an observed stop, not a verified parent report. `requested` means completion not observed, not necessarily failure. `completed` is the host's tool status, not evaluation success. A rewritten request is recorded separately. `request_source=post_tool_input_only` means the original pre-hook input was not observed; `legacy_unknown` is used on export for older records. Hooks can execute alongside other hooks, so even a pre-hook request is an observation, not a guarantee of exact original model input. A different reported agent type or conflicting terminal results marks `capture_conflict` and prevents normal export; the first saved content is retained. An explicitly unknown agent type is not treated as a missing type. Multiple distinct handback tool-use IDs with identical text are still ambiguous. Ambiguity remains sticky. Multi-block text is joined by newline; structured raw parent response preserves block boundaries. A completed response can be a handback acknowledgement on newer Claude versions, so prefer an unambiguous `handback.md` when present and retain both. Unobserved or ambiguous records must not be silently treated as gold examples. Parent agent ID, model overrides and actual metrics only recorded where available; no invented Git revision, effort or cumulative token usage. `totalTokens`/`usage` are final API request telemetry, not total inference costs. No system prompt reconstruction.

Full mode copies a bounded snapshot at stop from a physical `subagents/*.jsonl` under the active Claude config `projects` directory, matching the observed session directory and agent filename; outside paths, symlinks, oversized or inaccessible files are rejected. It may be incomplete if the host is still flushing. It is not a guarantee of a complete model input. Basic captures no transcript files. Both modes retain sensitive raw prompts/results and lifecycle messages. The default private local folder is not encrypted; same-UID agents can access it, and malicious extensions can alter or delete it. This is not an audit-grade tamper-resistant log. Keep the storage out of Git, CBM and backups unless explicitly approved. No automatic upload in local mode or redaction of original records. Optional remote projection is separately configured.

## Inspect, import and prune

```bash
python3 -B "$RECORDER" list --agent investigator
python3 -B "$RECORDER" show <invocation-hash>
python3 -B "$RECORDER" import /absolute/path/to/parent-session.jsonl
python3 -B "$RECORDER" prune --older-than-days 90
python3 -B "$RECORDER" prune --older-than-days 90 --apply
```

Historical import is explicit, not a bulk scan. It matches `Agent`/legacy `Task` tool-use and tool-result blocks by session and tool-use ID in the selected parent JSONL (up to 16 MiB). It preserves structured result content without claiming it is a completed delivered handback. No background/handback reconstruction, nested transcript import or arbitrary legacy-format guarantee. Unmatched requests remain incomplete; malformed input may leave a partial import. Import does not enable hooks and works after disable once configured. Re-import of identical material is idempotent; an existing live record is not overwritten by import. If a live event later overlaps an existing historical record, the conflict is marked and the original historical material is retained rather than silently mixing sources.

Quota is enforced on stored file bytes (one corpus-size scan per compatibility write; very large corpora may increase latency); file-system overhead and config outside corpus are not counted. A too-large event/file or exhausted quota skips capture, may leave incomplete records, and never blocks agent execution deliberately. No automatic eviction: retention is a default threshold for explicit `prune` (preview unless `--apply`), using latest record file modification time. Prune includes stale lifecycle-only records. Apply requires the recorder to be disabled; stop active runs first. Lifecycle observations linked to retained invocation records are preserved. The recorder cannot guarantee live agents are finished. Hook lock contention is bounded to two seconds; skipped events emit a generic stderr diagnostic rather than a permission decision. This is not a hard bound on total filesystem I/O. Prune permanently deletes the listed records and is not reversible. Review first, export separately if needed. Private directory and file modes are 0700/0600. Symlinks and hardlinks are rejected on reads, not a defence against hostile same-UID concurrent processes.

## Validation and compatibility

Hook reference: https://code.claude.com/docs/en/hooks (Agent result fields, lifecycle hooks, SubagentHandback). Tested with synthetic documented payloads, not an installed Claude client. On each supported host, verify off state, enable basic, run a foreground Investigator request, then check `list` and `show` against the actual parent report; repeat for Task Clerk, two concurrent agents, failure/cancellation, background mode and auto-mode handback if supported. Test full mode against an actual transcript. Verify restart/disable, unrelated hook preservation, project isolation and absence of recording after disable. Treat any missing/ambiguous capture as incomplete. Hook names and schemas vary by host version; legacy Task matcher is best effort. The recorder cannot capture agents running on another host, CLI sessions without the project hook settings, or arbitrary other harnesses. Full data replay and LLM evaluation are separate workstreams.

## Feedback and evaluation corpus (v1.2.2)

Use the exact invocation ID from `list`. Reviews are immutable separate `assessment-<hash>.json` files, ordered by timestamp and ID. The latest assessment controls candidate selection. Earlier reviews and raw request/output remain untouched. A new assessment without `--candidate` removes the record from default export selection. `--reviewer human` means the operator supplied the assessment; agent-generated feedback must use `agent`, and the default is `unknown`. The label is an assertion, not authenticated identity. No grader inference is performed. Categories: delegation, context, retrieval, tool-selection, reasoning, coverage, synthesis, handoff, authority, verification, infrastructure, model-limitation, other. Ratings: satisfactory, unsatisfactory, mixed, unrated.

```bash
python3 -B "$RECORDER" list --agent investigator
python3 -B "$RECORDER" rate <invocation-id> --rating unsatisfactory \
  --category coverage --category synthesis \
  --feedback 'Missed alternate execution paths and callers.' --reviewer human --candidate
python3 -B "$RECORDER" export --agent investigator \
  --output /absolute/private/directory/investigator.jsonl --ack-sensitive
```

Export is explicitly authorised, never automatic. Default selection is latest-review candidates with nonempty request and response and no known conflict or ambiguity. A dedicated correlated handback is preferred. Completed parent tool text is admitted by default only if a recognised non-auto permission mode was observed; legacy/unknown or auto-mode parent text requires `--include-unclassified`, which may include acknowledgements. Even non-auto tool text is unclassified and may be changed by other hooks before delivery; compare against the actual parent report. Post-only request provenance is retained, not treated as an original pre-hook observation. `--all` includes unreviewed/noncandidate records; repeated `--id` restricts exact record IDs; `--include-incomplete` includes records without a paired response or with ambiguous lifecycle correlation. Filters combine. No existing file is overwritten; destination parent must already exist, outside project, recorder state and corpus. Output file mode 0600; use a private destination directory. Export does not modify original records. No full transcript, arbitrary tool payload, Git path or session ID exported. Historical raw result payload remains local; historical plain text is exported separately with explicit incomplete inclusion and is not treated as a paired response; do not mistake historical tool results for independently verified answers. JSONL schema `record_type=observed_invocation`, `ground_truth=false`, `requires_human_review=true` preserves provenance and feedback; it is a staging format, not an Inspect AI gold dataset. A parent result can be an unclassified handback acknowledgement; verify against actual delivery. Dedicated correlated handback is preferred. Background final messages are separate observations, not automatically delivered responses.

Optional `--redact-file /absolute/private/literals.json` accepts a JSON array of exact nonempty strings (up to 1000, max 4096 characters each) to replace with `[REDACTED]` in exported prompt, response, model/effort and feedback text. Schema fields, enum values, hashes and identifiers are not redacted; review them separately before sharing. Matching is literal and case-sensitive. Example `['secret-value']` must use JSON double quotes in the file. This is not comprehensive secret detection, anonymisation, or a guarantee of safe sharing. Inspect exports manually before external use; do not send production source or credentials to an evaluation provider without authorisation. `--ack-sensitive` is required even with redaction. Export and feedback consume no LLM inference. Feedback counts toward corpus quota; export is separate and not counted in that quota.

## v1.3.0 offline evaluation bridge

Use [recorded evaluation](../evals/README.md) to inventory an exported corpus and bind separately established criteria and review judgements to exact observation and case hashes. It does not execute a model, verify reviewer independence or create gold answers. Inspect AI/native execution remain future integration work.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

## v1.5.0 canonical role
Recorder component 1.5.0 retains schema 1 and adds `engineer-advanced`. Existing capture-all includes it; explicit lists do not expand automatically. Existing overrides and caller/target minimum remain. No automatic config, hook, corpus or schema migration. Disable old hooks with the owning recorder before changing release; reconfigure explicitly under the existing privacy policy, preserving logs, quotas and overrides.

## Recorder 1.5.1 diagnostic update

The owned hook command, configuration schema and journal schema are unchanged. At an idle harness, replacement at the exact existing physical recorder script path preserves the hooks and policy; inspect ownership/status and retain the previous source. If moving the script, reconcile hooks using the previous owning recorder as documented above. `health` reports observed denials only; capture refusals remain lower-bound counters and the hook stderr states if the counter could not be recorded. See [headless runtime reconciliation](observability.md#headless-runtime-reconciliation) for stream evidence that is outside hook coverage.

## Recorder 1.5.2 correlation update

RC2 retains recorder configuration schema 1, event schema 2, hook paths and capture policy. A denial or completion can pair only with a compatible observed request at the same coordinates, with consistent operation type, outcome and ordering. Unknown or conflicting outcomes cannot establish execution or delegation success. Derived OTLP spans use the same compatibility checks; successful host completion leaves semantic status unset, while observed failure is marked error. Previously projected remote spans are not retroactively changed.

See [read-only shell](readonly-shell.md) for v1.6-Beta1 profile configuration, policy observations and current qualification limitations.

Version 1.5.7.1 adds metadata-only policy decisions in the existing journal. Recording remains opt-in, and prior RC1 policy records remain exportable. See [shell profiles](readonly-shell.md#recorder).
