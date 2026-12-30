# Build-Plan — normalise a plan and import it as tickets

[Home](../README.md) · [Task workflow](task-workflow.md) · [Create-Plan](create-plan.md) · [Task-Clerk](task-clerk.md) · [Operator setup](operator-setup.md#task-clerk-backend-taskmaster) · [Security](security-model.md)

Build-Plan turns a plan into tracked work. It accepts any plan the owner supplies or one that Create-Plan wrote. A supplied plan that is not in the plan format is normalised into it. An approved plan is previewed, and then, after the owner approves the preview, created as a project, epics and tasks through Task-Clerk, with no duplicates. Build-Plan never writes a plan from an objective, reviews a plan, executes tickets, implements, or stages, commits or pushes.

**Status: two disposable live trials on 2026-12-30; not qualified.** The template is installed with the [`tasks` group](task-workflow.md#what-the-group-installs). In the first trial an import preview and an import created six tickets on a disposable board, and a re-run created no duplicates. See [runtime validation](runtime-validation.md#2026-12-30-live-trials).

## Model and installation

- Requests `claude-opus-5-6` with effort `high`, default permission mode. Opus 5.6 is a Covered Model; see the [model prerequisites](operator-setup.md#model-and-claude-code-prerequisites).
- Inherits the host tool pool minus the known exclusions, so it keeps `Edit`, `Write`, `Bash` and `Agent`. Its shell is not configurable. Its writes are limited to the normalised plan and `.tokenmiser/import/<slug>/`, by instruction. Its instructions ask for one plain command per Bash call, from the checkout root, with no variables, substitutions, chaining, `; echo $?` or `git -C`.

```bash
python3 -B "$INSTALLER" add --target "$HARNESS" --agents tasks --dry-run
python3 -B "$INSTALLER" add --target "$HARNESS" --agents tasks
```

## Architecture

```mermaid
flowchart TD
    MT["Main thread: owner approvals, decision log"] -->|"brief with mode, plan, digest, decision IDs"| BP["Build-Plan (level 1)"]
    BP -->|"verify facts a supplied plan omits"| I["Investigator (leaf)"]
    BP -->|"find, create, verify through named operations"| TC["Task-Clerk (leaf)"]
    BP -->|"check, digest, emit"| PT["plan_tool.py"]
    PT -->|"manifest or summary, ticket documents, emit-index.txt"| IMP[".tokenmiser/import/slug/"]
    TC -->|"taskmaster or linear"| SYS["Task system"]
    BP -->|"draft-ready, preview or imported"| MT
```

Build-Plan may spawn only Investigator and Task-Clerk, each where installed. Both are leaves. Without `Agent`, it never tries to spawn.

## Backends

- The brief's `BACKEND` names the backend. `taskmaster` is the default. `linear` is used only when the owner's request, or a supplied plan the owner confirms, names Linear; a standing rule-file line does not select it.
- One backend per plan. A change needs a new decision and a new import.
- Only Task-Clerk calls a task system. It never falls back from one backend to the other. If the chosen backend is unavailable, Task-Clerk returns `blocked`, and Build-Plan returns that to the main thread.

### Operations

| Operation | Taskmaster | Linear |
| --- | --- | --- |
| Find the project | `project list` and `backend info` | Find the project; a team key is needed to create one |
| Find imported work | `ticket list` with the `plan-<slug>` label, `standard` view, all pages (closed tickets included) | List the project's issues with that label and match the `Spec-ID:` line |
| Create | `ticket create-many`, dry run first | One create per issue in an unstarted state; epic as parent issue, task as sub-issue |
| Stable identity | `spec_id` | First description line `Spec-ID: <slug>/<key>` |
| Dependency | `depends_on` | "Blocked by" relation |
| Add one dependency | `dependency add` | One "blocked by" relation, in its own brief |
| List dependencies | `dependency list` | The `depends_on` rows of the issue; a `parent` row is not a dependency |
| Ready work (stage-1 check) | `board ready` with the labels and `--unassigned` | Issues with the labels, never an epic, in an unstarted state (not backlog), with every blocker completed |
| Priority | `P0` to `P4` | P0 Urgent, P1 High, P2 Medium, P3 and P4 Low |
| Preview | `--dry-run` | None: only the generated summary, which Build-Plan says is not server-validated |
| Uncertain write | Exit 7 or 8 | Any error or timeout: re-read, allowing for lag, before anything else |

Start, return-to-ready, close, defer and blocked work are execution operations, and Build-Plan never runs them. Ready work is only read, through Task-Clerk in `retrieve` mode, for the stage-1 check when an import is verified.

### What an operator needs to know about Taskmaster

- Install `taskmaster` v0.1.0-RC1 or later from your own approved source, and make it reachable from Task-Clerk's Bash. Check it with `taskmaster --version` and `taskmaster backend info --format json`. The main thread records the version in `TOOL VERSION`, and a version below v0.1.0-RC1 returns `Status: blocked`.
- Before it creates or writes anything, Build-Plan has Task-Clerk run `taskmaster backend info --format json`, with `--project <key>` once the project exists and without it before then. Without `--project`, `mode` is `null`, so read `configured_mode`. A `configured_mode` or `mode` of `server` returns `Status: blocked` naming the mode, at preview as well as at create. Server mode refuses graph writes (dependencies and parents) and project creation with exit 4, and the main thread's set-up check stops the workflow before any planner starts. Build-Plan never imports without the parent and dependency links.
- Dependencies and parents must be in one project. One project per plan keeps the preview meaningful, because an imported dependency cannot be removed.
- Never label a plan epic `template`: closing the last child of such an epic is refused.
- Labels are created on first use. Taskmaster has no label-creation step.
- Priority reads back as a number. Compare numbers, not `P1`.
- `taskmaster` refuses board commands and documents that group or others can write, and those below a directory they can write. Mode `0700` on the `.tokenmiser/` directories does not help if a directory above them is writable. `emit` writes its files as `0600` in `0700` directories, which `taskmaster` accepts, and Build-Plan passes no other document to it: the normalised plan and `map.md` need no `chmod 600`. To find and repair a refusal, see [troubleshooting](troubleshooting.md#taskmaster-refuses-a-document).
- Applies are slow. Task-Clerk gives the Bash call the longest timeout, 600000 milliseconds, and a timeout during an apply is an unknown write.
- Build-Plan never uses `claim-next`, `heartbeat`, `release` or `reclaim`.

### What an operator needs to know about Linear

- Use `BACKEND: linear` only when the owner's request, or a supplied plan the owner confirms, names Linear. Linear needs the Linear MCP registration selected for Task-Clerk; see [operator setup](operator-setup.md#linear-backend-for-the-tasks-group).
- Linear has no dry run and no stable-ID field. The preview is a generated summary, and Build-Plan says so.
- Creating a project needs a team key. Labels the preview lists are created at `create`.
- Linear can return stale reads after a write, so every uncertain write is re-read, allowing for lag, before anything else.

## The brief

```text
LEVEL: 1     MODE: normalise | preview | create
PLAN: <path>     SLUG: <slug>     BACKEND: taskmaster | linear (D-nnn)     TOOL VERSION: <checked value>
DECISIONS: D-nnn ...
REVIEW REPORT: <path>                     (normalise, revision only; the brief says whether PLAN is yours or the owner's)
APPROVED PLAN: D-nnn, digest <sha256>     (preview and create)
APPROVED PREVIEW: D-nnn                   (create only)
APPROVED MANIFEST: <sha256>               (create only: the SHA-256 the preview returned)
PROJECT TO CREATE: <key> | none           (create only: the project the approved preview listed, if any)
```

For `normalise`, `PLAN` is the supplied plan, which Build-Plan reads and never edits, unless the brief has `REVIEW REPORT` (see below). A project is created only in `create`, and only when `PROJECT TO CREATE` names it and equals the plan's `project`: the owner's approval of a preview that lists the project is the authority. `preview` never creates anything.

## Mode normalise

Used when the supplied plan is not in the plan format. Build-Plan writes a new plan file with `status: draft`, preserving the source's IDs, lists and wording. It verifies missing facts in source, with Investigator for broad discovery. Each unknown becomes an open question with a recommendation. The original is left untouched. Build-Plan runs `plan_tool.py check` until it exits 0, creates no tickets and returns `Status: draft-ready` with the new path. A plan-level unknown that blocks everything returns `Status: needs-input` with each question, its recommendation, the trade-offs and the affected sections.

The new plan follows the slug rule of [Create-Plan](create-plan.md#plan-format): `slug:` is fixed when the plan is first written and never changes; a plan file is `<slug>.md`, and when that name is taken (a copy) the new file is `<slug>-YYYYMMDDHHMMSS.md` in UTC, with the slug part shortened so the name before `.md` stays within 64 characters. Keys are lower-case: write each source ID lower-cased, with other characters turned into `-` and leading `-` or `_` removed, within 64 characters. If two IDs then collide, add a numeric suffix (still within 64). Keep the original ID in the task's Context. `check` validates the slug and key format but does not test for a collision; these are instructions.

With `REVIEW REPORT` this is the one revision after a `changes-required` verdict, and the brief says whose plan `PLAN` is. For Build-Plan's own earlier normalised plan, it revises that plan in place and never creates another. For a plan the owner wrote (one that passed `check`), it never edits the original: it writes the revision as a new file with the same `slug:` and a new file name by the slug rule, and returns that path for review. Either way it fixes each blocking finding, keeps `status: draft`, reruns `check` until it exits 0 and returns `Status: draft-ready`. The main thread saves the report unedited under `.tokenmiser/handoff/` before it briefs the revision.

## Mode preview

1. Run `plan_tool.py digest` on the plan and compare the result with the approved digest in the brief. A difference returns `Status: blocked`, and so does a plan whose `status` is not `approved`. `plan_tool.py` does not check `status`; Build-Plan does.
2. Have Task-Clerk find the project and check the backend, as the Taskmaster notes above describe. For a missing project, the preview only notes it: the project goes into the preview as something to be created.
3. If the project exists, have Task-Clerk find the plan's existing tickets, and plan to create only what is missing. A missing project has none. After a re-run, rebuild `map.md` from those tickets: match each ticket's `spec_id` (Linear: the `Spec-ID:` line), which reads `<slug>/<key>`, to its key, and write `<key> <ticket-id>`, one per line, with the ID exactly as Task-Clerk returned it. Keep each matched ticket's ID and title for the preview.
4. Run `plan_tool.py check`, then `plan_tool.py emit <plan> --out .tokenmiser/import/<slug> --digest <approved digest>`, adding `--map .tokenmiser/import/<slug>/map.md` once tickets exist. `--digest` makes `emit` recompute the digest of the plan it has just read and parsed, and write nothing, exiting 2, if it differs from the approved digest. `emit` writes `manifest.md` (Taskmaster) or `summary.md` (Linear), plus `tickets/<key>.md` for each epic and task. It prints the keys it emitted and the keys left over. Exit 1 lists findings; exit 2 means unsafe input or a digest mismatch. Build-Plan then returns `blocked` with them. If `emit` prints no emitted and no remaining keys (every key is mapped), it writes no manifest: there is no dry run and nothing to apply, so the preview reports that there is nothing to create.
5. Show the preview. On Taskmaster with an existing project, Task-Clerk dry-runs `manifest.md` in an `administer` brief with no grant, so nothing is applied. On Taskmaster with a missing project, there is no dry run: the preview lists the project to be created, the keys and entry counts from `emit`, and the manifest's entries, and says the server has not dry-run it. On Linear, the preview shows `summary.md` and says the server has not validated it. The result is `Status: preview`, with the digest, counts, everything to be created (project, labels), keys left over, and the dry-run result or summary path. It also gives the SHA-256 of `manifest.md` (Linear: `summary.md`), taken from its line in `.tokenmiser/import/<slug>/emit-index.txt`; every existing ticket found at step 3, with its ID and title, because a reused slug can adopt another plan's tickets; and where a new Taskmaster project's board will be (a directory inside the checkout, or under the user data directory outside a Git checkout).

The owner's approval of this preview is what authorises creating a project it lists. The main thread logs that approval with the manifest SHA-256 it names, and passes that SHA-256 to create as `APPROVED MANIFEST`.

## Mode create

1. Run `plan_tool.py digest` and check it against the approved digest. A difference, or a plan `status` that is not `approved`, returns `Status: blocked`.
2. Have Task-Clerk find the project and check the backend, as in preview step 2. Then have it find the plan's existing tickets, create only what is missing (preview step 3), and rebuild `map.md` from them.
3. Run `plan_tool.py emit` again with the same `--out`, `--digest <approved digest>`, and `--map` once tickets exist. Its output depends only on the plan and `map.md`, so it reproduces what was previewed. Compare the SHA-256 of the new `manifest.md` (Linear: `summary.md`) with the `APPROVED MANIFEST`. If they differ, `map.md` changed since the preview, so the owner approved something else: stop with `Status: blocked`. If `emit` prints no emitted and no remaining keys, there is no manifest and nothing to apply: go to step 8 and report that nothing was created.
4. `PROJECT TO CREATE` must equal the plan's `project`. If it differs, stop with `Status: blocked`: the approval covered another project. If it names a project that is still missing, Task-Clerk creates it, and the mode check of step 2 runs again; if that project now exists, nothing is created. Brief the creation with the `APPROVED PREVIEW` decision ID as Task-Clerk's grant. If the project is missing and the brief names none, Build-Plan stops with `Status: blocked`: no approval covers creating it.
5. On Linear, Task-Clerk creates the labels the preview listed, then the tickets, at most ten issues per Task-Clerk spawn, parents first, then relations. Each issue is briefed with its document, and with its parent's and blockers' issue IDs from `map.md`.
6. On Taskmaster, Task-Clerk dry-runs `manifest.md`, even for a project it has just created, and applies it only when the dry run is clean. Otherwise Build-Plan stops and reports the dry run. The project stays in place and no tickets are written.
7. After each batch, Build-Plan asks Task-Clerk to return each batch entry's key, ID and outcome, and records the key-to-ID pairs in `map.md`, one `<key> <ticket-id>` per line, with each ID exactly as Task-Clerk returned it. A `partial` entry is recorded too, so that it is never created twice.
8. Verify through Task-Clerk in `retrieve` mode: each emitted key has exactly one ticket; every dependency exists (`dependency list` for each imported ticket with a `Depends on`, counting only rows of `kind` `depends_on`: a `parent` row is not a dependency); Taskmaster's `dependency cycles` reports none; and the stage-1 ready list (`board ready` with the labels `plan-<slug>` and `stage-1` and `--unassigned`) equals the plan's imported tasks whose `Depends on` is `none`, not the keys still to import. If `dependency cycles` is refused (exit 4), report that and do not treat the graph as verified. `plan_tool.py check` already refuses a dependency cycle in the plan itself.

The result is `Status: imported`, with the counts, the path of `map.md`, the keys still to import and any discrepancy.

## Batches and failed writes

`emit` caps a batch at 100 entries, 100 steps (creations and links together), 1,000 front-matter entries and 10 MiB. A plan larger than one batch is split. After the first manifest is applied, Build-Plan emits again with `--map`, and the next batch gets its own preview and approval. For a Taskmaster plan with no other finding, `check` reports a ticket that cannot fit one batch even alone (a task costs two steps plus one per dependency, so one with 99 or more dependencies), and `emit` refuses it with exit 1.

`emit --map` refuses, with exit 2, a line that is not `<key> <ticket-id>`, a key that is not in the plan, a key or ticket ID that appears twice, or a ticket ID with a project prefix other than the plan's `project`.

`emit` keeps `emit-index.txt` in its output directory, with the SHA-256 of each file it wrote. It replaces or deletes only files whose content still matches that index. It refuses, and writes nothing, when `tickets/` holds an entry it did not write, when `manifest.md` or `summary.md` is a file it did not write or has changed since, when the index is not what `emit` writes, or when the output directory or `tickets/` is not owned by you or is writable by group or others. Other top-level files are not inspected and are left alone.

After a failed, partial or unknown write, Build-Plan stops creating and never replays the write. It reads the tickets and matches them by `spec_id` or `Spec-ID:`. A `partial` entry already has its ticket, perhaps without all its links. Build-Plan has Task-Clerk read that ticket and add each missing dependency edge in its own brief, because `emit` cannot generate them. A missing parent is reported to the main thread for the owner, since no agent may set one. With authority, Build-Plan creates only the missing tickets, in a new document that uses the real IDs. It then verifies as in step 8 of create.

## Plan format and ticket shape

The plan format is the same as Create-Plan's: see [Create-Plan](create-plan.md#plan-format). Build-Plan copies sections unchanged into tickets.

| Plan item | Ticket |
| --- | --- |
| Epic | Type `epic` (Linear: parent issue); labels `plan-<slug>`, `stage-<n>`; the goal is the description and `Acceptance` the acceptance criteria |
| Task | Type `task` under its epic; labels `plan-<slug>`, `stage-<n>`, `area-<name>`, `kind-<kind>` |
| Title | The text after `Task <key>:` or `Epic <key>:` |
| Stable identity | `spec_id: <slug>/<key>` (Linear: first description line `Spec-ID: <slug>/<key>`) |
| Priority | From the task; default P2 |
| Acceptance Criteria | The acceptance field (Linear: a description section) |
| The other seven sections | The description, with the same headings in the same order |
| Depends on | Dependency edges |

`plan_tool.py` reads plan text as strict UTF-8 and refuses (exit 2) control characters other than tab and LF (so CR too), bidirectional overrides and isolates, invisible, format and filler characters, default-ignorable characters including tag characters, line and paragraph separators, noncharacters, unassigned (Cn) and private-use (Co) code points, and every variation selector except U+FE0F. It also refuses a plan or map of more than 100,000 lines, and any character that the Unicode table of the running Python leaves unassigned, so characters newer than that table are refused too (see [limitations](limitations.md)). A zero-width joiner or an emoji presentation selector (U+FE0F) is allowed only inside an emoji sequence. A zero-width non-joiner is always refused.

Never put a secret in a plan or a ticket. On Linear the import creates every `stage-`, `area-`, `kind-` and `follow-up` label the plan could need. Creating a project or a Linear label needs approval, and the owner's approval of the preview that lists it provides that.

## Verification status

| Check | Status |
| --- | --- |
| `plan_tool.py` `check`, `digest` and `emit` on fixtures | Covered by offline tests |
| Rendered front matter (model `claude-opus-5-6`, effort `high`) | Verified offline by rendering the installer output |
| Taskmaster batch apply and preview on a disposable board | Observed in the first 2026-12-30 trial (six tickets; duplicate-free re-run). Uncertain-write handling: unverified |
| Linear import through the MCP tools | Unverified: no backend trial |

Related: [Task-Clerk](task-clerk.md#task-backends), [operator setup](operator-setup.md#task-clerk-backend-taskmaster), [security model](security-model.md#planning-and-task-agents).
