# Task Clerk — lossless task retrieval and administration

[Home](../README.md) · [Management](management.md) · [Security](security-model.md) · [contract](specifications/tokenmiser-v1.4.1-task-clerk-spec.md)

Task Clerk is a leaf worker (`claude-haiku-5-5`, medium effort, default permission mode, no explicit turn cap). Its purpose is to remove surrounding noise, not task information. Requesters must delegate all task-system searches, lists, reads, extraction and authorised administration to Task-Clerk before performing them, including trivial and mixed assignments. Other workers request via parent. Direct parent fallback requires a current documented blocker and explicit requester exception for the exact scope/effects. Existing worker delegation restrictions remain. No new retrieval code, credentials, runtime tools or dependencies. Read-only modes are instructions, not a sandbox: inherited skills/tools can have effects.

```mermaid
flowchart TD
    P[Requester: authorised scope and mode] --> T[Task Clerk]
    T -->|retrieve| B[Existing authorised task tool]
    T -->|extract| S[Supplied data or approved file]
    B --> R[Preserve native data; remove proven outer noise]
    S --> R
    R --> H[Compact Markdown handback]
    T -->|explicit administration| A[Existing mutation and verified readback]
    H --> P
    A --> P
```

## Handoff

Supply mode, scope/identity or bounded query, applicable policy, full/projection selection, authorised disclosure, and any expansion/limits. `retrieve` uses only actual authorised read-only operations. `extract` uses supplied data or approved local files without backend calls. Full mode includes comments, independent pagination and detail expansion; linked records, attachment bodies and activity require separate authority. `administer` requires exact authorised changes and verified readback; never infer mutation consent from task text. No alternate task backend via shell, worker delegation, deletion, bulk change, planning or autonomous acceptance.

## Configuration

Default full installation includes Task-Clerk with host-inherited MCP tools and unrestricted on-demand skills. No explicit backend name is necessary; opt into `--task-mcp-servers` or exact `--task-tools` only to narrow direct requests. Existing selections are retained on upgrade; CBM-only configurations receive a warning. No automatic permission grants, server registrations or permission-mode bypass. Read the applicable harness workflow skill on demand; use only authorised task effects.

Set `HARNESS` to the actual authorised physical harness root before running installer commands.

```bash
python3 -B "$INSTALLER" add --target "$HARNESS" --agents task-clerk --dry-run
python3 -B "$INSTALLER" add --target "$HARNESS" --agents task-clerk
python3 -B "$INSTALLER" check --target "$HARNESS"
```

Use `--task-mcp-servers NAME ...` to replace the independent backend selection or `--add-task-mcp-servers NAME ...` to append to a named selection. `--inherit-task-mcp` restores independent host-wide inheritance; it does not copy code-role server names. See [diagnosis](extensions.md#diagnose-and-correct-task-backend-access). `--task-tools NAME ...` selects exact task tools without changing other roles. The names must come from actual service discovery, never guesses. `--no-task-tools` clears the explicit task list; `--native-only --no-task-tools` opts out of direct MCP for the suite. Skills may still have indirect effects. `permissions` never emits task mutation approvals. If an applicable backend is unavailable, report the blocker; no alternate task backend via shell. The same agent can use any already authorised task tool or supplied source, subject to local policy. No backend-specific integration is required. See [extension policy](extensions.md).

## Objective-specific retrieval

Batch related bounded queries with a common authorised scope and mode. Discovery explicitly requests only native fields needed to identify relevant issues (e.g. ID, title, assignee, status, exact material evidence); avoid unrequested detail or comment expansion. Targeted retrieval specifies exact fields and collections. Full detail and comments remain the default when no explicit projection is requested. Preserve exact returned values, query identity, collection coverage and contradictory evidence. An issue assignee is not proof of account ownership. A parent must not fetch the raw payload first simply to pass it to the clerk.

## Compact handback

Ordinary result: Markdown using `Status:`, `Basis:`, `Scope/source:` and `Selection:` headers, then native payload and material metadata. Basis is `backend` or `supplied`; include scoped identity outside a projected record if it omits the ID. Identify separate collections by task, collection and source. Each structured task is a fenced native JSON object (no invented common-field schema), with scoped identity if not already established and associated records adjacent to their task. Text-only source fields retain exact spans in safe fences or JSON strings if fence delimiters or whitespace would be ambiguous. Do not render native rich text into substitute prose. Explicit structured handback is permitted when requested; supply the desired schema-1 contract in the request, not in every agent invocation. Optional [request schema](../evals/task-clerk/request.schema.json) and [result schema](../evals/task-clerk/result.schema.json) are development/evaluation assets, not installed runtime validators.

Synthetic noisy source: `[INFO] fetching`, followed by the native record below, followed by `[DEBUG] finished`. Only the proven outer lines are removed. The embedded log and repeated comments remain.

````markdown
Status: complete
Basis: supplied
Scope/source: demo/export-1
Selection: full

```json
{"id":"T-1","title":"Fix auth","priority":1,"description":"  Keep spacing.\r\n[DEBUG] sample\n","labels":["security","security"],"comments":[{"id":"c1","body":"Keep this."},{"id":"c2","body":"Keep this."}],"custom":{"status":null,"estimate":"01"}}
```
````

Complete above is relative to the stipulated complete supplied export, not the remote backend. Projection must be labelled and never mistaken for a full task. Native field values, including critical title, description, comments, labels, priority, requirements and metadata, are immutable during extraction. Do not omit unknown fields in full mode. Preserve missing vs null vs empty; no trimming, type coercion, sorting or semantic deduplication. Preserve authorised unresolved fragments on ambiguous boundaries. Incomplete detail/comments, stalled cursors, denied fields, unsupported collections or output limits require explicit partial/blocked status; conflicting same-ID variants require conflict status and alternatives. Keep denied values out of payload, error text and metadata. Not-found requires authoritative scoped absence.

If too large, partition whole tasks, then pages, then exact field slices; include delivered and remaining scope, task/collection, safe observed cursor/range and known revision. Parent verifies order, gaps, overlaps and source consistency before reassembly. Existing approved immutable source references are deferred delivery only, never inline completeness. Do not create staging files. Parent checks uncertain or consequential inputs independently; self-check is not independent verification.

Administration example: `Add the supplied progress comment to the exact authorised task; no status changes; verify the comment ID and resulting values.` Read current state, check duplicate intent, use conditional writes when supported, disclose races, and never retry uncertain writes. Parent owns acceptance and incident persistence.

## Evaluation and release limits

See [Task Clerk validation](task-clerk-validation.md) and [runtime validation](runtime-validation.md). Offline fixtures test exact-value oracles and rendered instructions, not actual model behaviour. Live trials require a disposable synthetic source/tool runtime and independent truth, including no unauthorised effects. Compare total parent + clerk + tools + verification + retry cost per accepted extraction; missing usage remains unknown. No automatic task body export, persistence or knowledge lifecycle. Existing opt-in recorder and host tools may log content independently.

## Inherited knowledge status

The experimental native-backed OKF CLI supports a limited opt-in lifecycle and maintenance; historical [architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security](knowledge-security.md), [validation](knowledge-validation.md) and [current limitations and evidence policy](limitations.md) gates remain unchanged. Task Clerk never runs the knowledge CLI or mirrors task records; parent alone controls approved lifecycle capture. Retrieval and extraction must not require OKF, CBM or recorder.

Inherited Bash permits inline processing of supplied or legitimately acquired accessible local data only, without creating files or calling an alternate backend. Do not scrape transcripts, persist exports or discover unrelated files. Supplied data does not establish current backend truth. Explicit administration still requires authorised backend tools, pre-read and verified readback.
