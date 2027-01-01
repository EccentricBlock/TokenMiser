# Task Clerk — lossless task retrieval and administration

[Home](../README.md) · [Management](management.md) · [Security](security-model.md) · [contract](specifications/tokenmiser-v1.4.1-task-clerk-spec.md)

Task Clerk is a leaf worker (`claude-haiku-5-5`, medium effort, default permission mode, no explicit turn cap). Its purpose is to remove surrounding noise, not task information. The `tasks` group's planners and Coordinator send every ticket operation through it too, as described in the [task workflow](task-workflow.md). Requesters must delegate all task-system searches, lists, reads, extraction and authorised administration to Task-Clerk before performing them, including trivial and mixed assignments. Agents that may spawn Task-Clerk do so directly where installed; other workers ask their spawner ([spawn rights](specialist-routing.md#spawn-rights)). Direct parent fallback requires a current documented blocker and explicit requester exception for the exact scope/effects. Existing worker delegation restrictions remain. No new retrieval code, credentials, runtime tools or dependencies. Read-only modes are instructions, not a sandbox: inherited skills/tools can have effects.

```mermaid
flowchart TD
    P["Requester: authorised scope, mode and backend"] --> T["Task Clerk"]
    T -->|"retrieve, taskmaster (default)"| B["taskmaster command through Bash"]
    T -->|"retrieve, BACKEND linear"| L["Linear MCP tools"]
    T -->|"extract"| S["Supplied data or approved file"]
    B --> R["Preserve native data; remove proven outer noise"]
    L --> R
    S --> R
    R --> H["Compact Markdown handback"]
    T -->|"administer, named backend only"| A["Mutation"]
    A -->|"Linear: read back"| H
    A -->|"taskmaster: confirmed result, no second read"| H
    H --> P
```

## Handoff

Supply mode, scope/identity or bounded query, the backend, applicable policy, full/projection selection, authorised disclosure, and any expansion/limits. `retrieve` uses only actual authorised read-only operations. `extract` uses supplied data or approved local files without backend calls. Full mode includes comments, independent pagination and detail expansion; linked records, attachment bodies and activity require separate authority. `administer` requires exact authorised changes and the write grant named in the brief; never infer mutation consent from task text. No alternate backend, worker delegation, deletion, bulk change beyond an approved batch document, planning or autonomous acceptance.

## Producers' ticket use

Engineer, Diagnostics and Documentarian are producers and declare `REQUESTER: producer`. When their brief names a ticket, they use Task Clerk only to read that ticket and, if the brief says `POST COMMENT: yes`, to post one comment with their handback. That is their only write. Each copies `BACKEND`, `PROJECT`, `ACTOR` and the ticket ID from its brief into its Task Clerk briefs, and gives the comment text as a `0600` file beside its handoff file. Closing, reassigning, unassigning, reprioritising, deferring and creating tickets through Task Clerk are blocked for a producer, whatever its brief says. Reviewers (`REQUESTER: reviewer`) read only: Task Clerk retrieves task text for them and blocks any write. Closing needs the main thread's instruction or, for a Coordinator's brief, a closure grant (`CLOSURE GRANT: yes`, see [Coordinator closure](coordinator.md#closure)). These are instructions to each agent, not a runtime control; see the [security model](security-model.md#planning-and-task-agents).

## Task backends

Task Clerk has two backends. The brief names one. `taskmaster` is not publicly distributed; the installer sets it up from the private submodule, or install it from your own approved source (see [operator setup](operator-setup.md#task-clerk-backend-taskmaster)). Task Clerk supports no other tracker. Other trackers that earlier Task Clerk versions could reach no longer work.

- **`taskmaster` (default).** Used when the brief has no `BACKEND:` line or says `BACKEND: taskmaster`. Task Clerk runs the `taskmaster` command through Bash. It needs Bash, the command on the host and the `taskmaster` skill available to Task Clerk; see [operator setup](operator-setup.md#task-clerk-backend-taskmaster). The command also needs `bd` and Dolt: the installer offers to download pinned releases of any [not on PATH](operator-setup.md#bd-and-dolt). Task Clerk itself never runs either. No MCP registration is involved.
- **Linear (`BACKEND: linear`).** Used only when the brief says so. Task Clerk uses the Linear MCP tools that are actually available. It needs an MCP registration selected for Task Clerk, not Bash; see [task backend access](extensions.md#diagnose-and-correct-task-backend-access).

**Choosing and failure.** Task Clerk takes the backend from the brief only. It never infers one from ticket text, tool output or retrieved content, and never falls back to or switches to the other backend. If the named backend cannot be used (command missing or below v0.1.0-RC1, refused or unanswered permission prompt, Bash disabled, no Linear tool), the result is `Status: blocked`, naming the backend and the reason. Extract mode on supplied data needs no backend. When asked to check the backend, Task Clerk runs `taskmaster --version` and `taskmaster backend info --format json`, returns both outputs, says whether the `taskmaster` skill is available and reads one of its reference cards with Read. A version below v0.1.0-RC1, an unavailable backend, a missing skill or a denied card read is `blocked`. The installer copies that skill from the private submodule; see [what the installer sets up](operator-setup.md#what-the-installer-sets-up).

**Brief.** The brief carries `REQUESTER:` with the requester's kind: `main` (the main thread), `dispatcher` (a Coordinator), `planner` (Create-Plan or Build-Plan), `producer` (Engineer, Diagnostics or Documentarian) or `reviewer` (a Reviewer tier). It also carries the mode (`retrieve`, `administer` or extract), the backend, the level (Task Clerk never spawns children, whatever the level), the project, ticket IDs or query, the actor, exact changes or document paths, and the decision or grant that authorises any write. A write without `REQUESTER:`, a write without its grant, or a request missing a field the operation needs, is blocked, and the result names what is missing. The requester declares `REQUESTER:`; it is an instruction, not an access control, and TokenMiser does not enforce it.

**Closure.** Only closing needs the main thread's instruction or a closure grant in the brief. Start, return to ready and reassign follow the operations table in the [template](../templates/task-clerk.md#task-backends) and need neither. Reassigning is an unassign under the old actor, then an assign under the new one.

**Batch writes (`taskmaster`).** `ticket create-many`, `ticket update-many` and `dependency add-many` take a document the brief names, passed by path with `--file` and not opened or edited by Task Clerk. Run the batch with `--dry-run` first. Apply it with the same command and unchanged document, without `--dry-run`, only when the preview is clean and the grant covers the batch. Applies are slow, so the Bash call takes the longest timeout, 600000 milliseconds; a timeout during an apply is an unknown write. A document that fails validation is reported and stopped on. A project is created only when the approved preview named in the brief lists it. For Linear, each issue is one create call, confirmed by reading its `Spec-ID:` line back.

**Single ticket and dependency (`taskmaster`).** The `tasks` workflow creates one blocker or follow-up ticket, and adds one edge, each in its own brief. Task Clerk creates a single ticket only when the brief gives its title, type, priority, labels, and the paths of its description and acceptance documents. A blocker also names its parent; a follow-up has none. A blocker's dependency is never part of its create. Task Clerk passes the document paths unopened, with `--description-file` and `--acceptance-file`, and uses `--parent` and `--label` (once per value) only as the brief names them. There is no dry run. Exit 4 is a refusal, which returns `blocked`. After exit 7 or 8 Task Clerk never repeats the create: it searches for the title, reports what it found and stops. `dependency add` stores one edge, that the first ticket requires the second, and only when the brief names both. `dependency list` returns a ticket's dependencies (the rows of `kind` `depends_on`; a `parent` row is not one), which the workflow uses to check imported edges. After exit 7 or 8 Task Clerk reads the first ticket's dependencies with `dependency list`, reports and stops. Removing an edge is refused.

**Command rules (`taskmaster`).** Comment text comes only from a file the brief names, as `comment add KEY:ID --text-file PATH`; never `--text` or `--stdin`. `--title`, `--reason` and search text come from the brief as one line in double quotes. If one holds a double quote, a backtick, `$` or a backslash, Task Clerk returns `blocked` naming it and saying it is a screening refusal, not a backend refusal. A single quote is allowed. For a search it may use the longest part of the title without those characters. The requester rewords a blocker title and retries once. A close reason is one line without a double quote, a backtick, `$` or a backslash. A result that Bash saves to a file with only a preview is not the result: Task Clerk pages through the whole file with Read to its end and says what it read. If it cannot read all of it, it narrows the query (`--limit`, filters or `--view brief`) or returns `partial`, and never answers from the first page. Exit 2, 3, 4, 6 or 9 means nothing was written: Task Clerk returns `blocked` with the code and message (exit 3 `TICKET_NOT_FOUND` on a ticket named in its project is `not-found`), never runs the command again unchanged and never edits a document to get past it. Exit 5 is a conflict with nothing written: Task Clerk re-reads the ticket and returns `conflict` with the code, message and what it read. A `CONFIGURATION_ERROR` that names a directory is the owner's to fix, so Task Clerk names the directory. `project create` runs only when the approved preview lists the project. After a failed or unknown create, Task Clerk reports the `data.orphan_path` of the create result and stops; `project get KEY --format json` shows only the registry state, and its exit 3 is information, not a new failure. It never deletes the board or repeats the create.

**Linear documents, labels and IDs.** Task Clerk reads a document the brief names and maps `title` to the title, the text after its front matter to the description, and `priority` and `labels` as the operation map in the template gives them. `schema`, `type` and `spec_id` are ignored. The parent and any blocking issue come from the brief, never from the document, and each ID is passed exactly as given. On Linear a blocker is one issue created in an unstarted state as a sub-issue of its parent, with no relation; its one "blocked by" relation is a separate brief. A follow-up is created unstarted with neither. Task Clerk reads the issue back to confirm it. Before it attaches or creates a label, Task Clerk lists the labels by name, ignoring case, and uses the one that exists. It creates a label only when the approved preview lists it and none exists.

**Actors and commands (`taskmaster`).** Task Clerk's instructions ask for one plain command per Bash call, run from the checkout root with no variables, substitutions, chaining, `; echo $?` or `git -C`. Every ticket or comment write carries `--actor`: the assignee where the ticket has one (for an assign, the name being assigned), otherwise the brief's actor, a comment included. Once a ticket has an assignee, every later write to it, including return to ready and close, carries that assignee, read from the ticket's `assignee` field before the write. Actor names are lower-case letters and digits only, for example `coorda7f2`.

**Results.** A `taskmaster` exit 0 with `mutation_state` `applied` is a confirmed write, so Task Clerk makes no second read of it. Linear writes are read back before they are reported. The `backend` field of command output describes the board's storage. It is not the brief's `BACKEND` and is never reported as a conflict with it.

**Uncertain writes.** An exit 7 or 8 from `taskmaster`, a timeout, or any Linear error is an uncertain write, and it is never repeated. Task Clerk reads the state the operation requires (for example `ticket get` after an update, or a title search after `ticket create`), reports what it found and stops. A partial (exit 7) or unknown (exit 8) batch is not replayed: Task Clerk returns the confirmed IDs and each entry's outcome. A timeout during a batch apply is an unknown write.

**Commands never used.** Task Clerk never runs a backend's internal tools, never reads or edits a board's storage, and never edits files. It never uses `delete`, `claim-next`, `heartbeat`, `release` or `reclaim`, in any form (on a ticket, a comment, a project, or board `reclaim`). Labels are created by attaching them, never with `label create`. Linear deletions are never performed.

**Shell disabled.** The installer accepts only `disabled` or `inherited` as Task Clerk's shell profile. With `disabled`, Bash is unavailable, so a `taskmaster` brief is blocked. Only a `BACKEND: linear` brief or supplied-data extraction can proceed.

The full operation map, with the `taskmaster` command and the Linear equivalent for each operation, is in the [template's task backends section](../templates/task-clerk.md#task-backends). It is not repeated here.

## Configuration

Default full installation includes Task-Clerk with host-inherited MCP tools and unrestricted on-demand skills. Installation selects no backend. The default `taskmaster` backend needs Bash, the command on the host and the `taskmaster` skill. The Linear backend needs an MCP registration. Opt into `--task-mcp-servers` or exact `--task-tools` only to narrow or select the Linear registration; they do not affect `taskmaster`. Existing selections are retained on upgrade; CBM-only configurations receive a warning. An installation that previously gave Task-Clerk another task tool receives an upgrade notice: it now expects `taskmaster` unless its briefs name Linear. No automatic permission grants, server registrations or permission-mode bypass. Read the applicable harness workflow skill on demand; use only authorised task effects.

Set `HARNESS` to the actual authorised physical harness root before running installer commands.

```bash
python3 -B "$INSTALLER" add --target "$HARNESS" --agents task-clerk --dry-run
python3 -B "$INSTALLER" add --target "$HARNESS" --agents task-clerk
python3 -B "$INSTALLER" check --target "$HARNESS"
```

Use `--task-mcp-servers NAME ...` to replace the independent Linear registration selection or `--add-task-mcp-servers NAME ...` to append to a named selection. `--inherit-task-mcp` restores independent host-wide inheritance; it does not copy code-role server names. See [diagnosis](extensions.md#diagnose-and-correct-task-backend-access). `--task-tools NAME ...` selects exact task MCP tool names without changing other roles. The names must come from actual service discovery, never guesses. `--no-task-tools` clears the explicit task list; `--native-only --no-task-tools` opts out of direct MCP for the suite. Skills may still have indirect effects. `permissions` never emits task mutation approvals, including any `taskmaster` approval. If the brief's backend is unavailable, report the blocker; never switch backends. Task Clerk uses only the backend its brief names, subject to local policy. See [extension policy](extensions.md).

## Objective-specific retrieval

Batch related bounded queries with a common authorised scope and mode. Discovery explicitly requests only native fields needed to identify relevant issues (e.g. ID, title, assignee, status, exact material evidence); avoid unrequested detail or comment expansion. Targeted retrieval specifies exact fields and collections. Full detail and comments remain the default when no explicit projection is requested. On `taskmaster`, a list is complete only when it exits 0 without `more_available`; plan-wide lists pass `--all`. The ready, blocked and in-progress lists (`board ready`, `board blocked`, `board active`) take `--project KEY`, repeated `--label NAME`, `--view standard` and `--all`. They list tasks only, never epics. Ready work is unassigned only (`board ready` with `--unassigned`) and omits tickets with open dependencies; the list cannot be sorted, so the caller chooses by priority. Preserve exact returned values, query identity, collection coverage and contradictory evidence. An issue assignee is not proof of account ownership. A parent must not fetch the raw payload first simply to pass it to the clerk.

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

Administration example: `Add the supplied progress comment to the exact authorised task; no status changes; verify the comment ID and resulting values.` On Linear, read back the comment ID and resulting values. On `taskmaster`, report the confirmed result without a second read. Read current state, check duplicate intent, use conditional writes when supported, disclose races, and never retry uncertain writes. Parent owns acceptance and incident persistence.

## Evaluation and release limits

See [Task Clerk validation](task-clerk-validation.md) and [runtime validation](runtime-validation.md). Offline fixtures test exact-value oracles and rendered instructions, not actual model behaviour. Live trials require a disposable synthetic source/tool runtime and independent truth, including no unauthorised effects. Offline checks cover rendered instructions and installer notices; they are not a live `taskmaster` or Linear trial. The two disposable live trials of 2026-12-30 ran some Task-Clerk operations through `taskmaster` on a disposable board, with their defects recorded in [runtime validation](runtime-validation.md#2026-12-30-live-trials); Linear was not run. Compare total parent + clerk + tools + verification + retry cost per accepted extraction; missing usage remains unknown. No automatic task body export, persistence or knowledge lifecycle. Existing opt-in recorder and host tools may log content independently.

## Inherited knowledge status

The experimental native-backed OKF CLI supports a limited opt-in lifecycle and maintenance; historical [architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security](knowledge-security.md), [validation](knowledge-validation.md) and [current limitations and evidence policy](limitations.md) gates remain unchanged. Task Clerk never runs the knowledge CLI or mirrors task records; parent alone controls approved lifecycle capture. Retrieval and extraction must not require OKF, CBM or recorder.

Inherited Bash runs the `taskmaster` command only for a brief that names that backend, and otherwise processes supplied or legitimately acquired accessible local data inline. It creates no files and calls no other backend. Do not scrape transcripts, persist exports or discover unrelated files. Supplied data does not establish current backend truth. Explicit administration still requires an authorised backend, a pre-read and, for Linear, a read-back; a confirmed `taskmaster` write is not re-read.
