# CBM project inventory, watches and routing

[Operations](cbm-operations.md) · [Security](cbm-security.md)


## Trusted-host project management (default)

```bash
python3 -B "$CBM" discover /absolute/container
python3 -B "$CBM" collection-add omen /absolute/container
python3 -B "$CBM" discover --collection omen
python3 -B "$CBM" register /absolute/repo --dry-run
python3 -B "$CBM" register /absolute/repo
python3 -B "$CBM" projects --cwd /absolute/container
python3 -B "$CBM" index /absolute/container --cwd /absolute/container --name omen-repos --async --confirm-index
python3 -B "$CBM" index-status /absolute/container --cwd /absolute/container --name omen-repos
```

Discovery identifies candidate nested Git roots from `.git` directories/files (including worktree/submodule markers); it is not proof of a valid checkout or native index support; it skips common generated trees and nested directory symlinks, reports errors and does not follow aliases recursively. Explicit selected paths may resolve symlinks, lie outside HOME, be group-writable, or be non-Git containers. No arbitrary 128-root admission limit. Native indexing support for a given root/version is determined by CBM, not TokenMiser. Registration and named collections are optional advisory records; no indexing or mutation is implied. `unregister`/`collection-remove` never delete graphs. `projects` returns the actual native `list_projects` response (may be paginated; not an exhaustive inventory). Use `projects --offset N --result-only` only when the native schema advertises the offset property; the operator observer follows explicit advancing native cursors within its page bound. `index` is an explicit write request in trusted mode only. Optional `--name`/`--async` and `index-status` are checked against current tool schemas; unsupported options fail that operation, not installation. Synchronous indexing defaults to a 1,800-second tool-call deadline, adjustable with `--timeout SECONDS` (1–86,400); handshake and pagination have separate bounded overhead. For large roots use async when supported and keep the native daemon persistent. A one-shot frontend may not keep an async job alive if there is no persistent daemon. For uncertainty/timeouts inspect native status; do not automatically resubmit. `capabilities` and `verify --project PROJECT_ID` show native schema and representative query results; no assertion of graph completeness. External mode permits active queries, not explicit indexing. Native auto-index/watch settings may cause independent effects when opening an MCP session.

The example above explicitly indexes the container as one graph, not one graph per checkout. For nested independent checkouts such as Omen `repos/`, use the [operator setup and per-repository indexing runbook](operator-setup.md): freeze a collision-checked relative-path name mapping, use a bounded asynchronous background driver for new authorised jobs, and observe prior jobs without resubmission. `--result-only` on trusted `index`, `index-status`, `projects` and `verify` removes the tool-schema catalogue but retains the native result and nonzero failure exit. A received native error reply is also retained in compact stdout; transport failures may have stderr only. Do not use hardened reconcile for trusted indexing. Registration is optional; native indexing without registration is supported. Depth-limited `find` is not equivalent to recursive discovery; inspect discovery errors and exclusions.

The remainder documents **hardened-only** admission, observed routing, reconciliation and intent handling. Use `--hardened` for those commands.

Desired inventory is private control-plane state, not a native ACL. Stable random entry IDs, canonical checkout path, device/inode identity of root and physical `.git`, approval timestamp and desired watch policy are recorded. Only non-overlapping ordinary Git checkouts under HOME are supported in this implementation; broad directory roots, symlinks, credential directories, linked worktrees and non-Git roots are refused. Verify ignored secret/generated files with synthetic canaries. Native clients under the trusted UID can bypass the inventory; hard isolation requires separate accounts. Native auto-watch can register unapproved roots independent of inventory. The default trusted-account watching profile makes no strict admission claim.

```bash
python3 -B "$CBM" --hardened register /absolute/path/to/approved/repository
python3 -B "$CBM" --hardened reconcile
python3 -B "$CBM" --hardened projects
python3 -B "$CBM" --hardened route /absolute/path/to/approved/repository
# Explicit refresh only, not every edit:
python3 -B "$CBM" --hardened reconcile --refresh
# Revocation does not delete graph or native watch:
python3 -B "$CBM" --hardened unregister /absolute/path/to/approved/repository
```

Register records desired state only. Reconcile sequentially processes approved roots, rechecks daemon generation, Git root identity and disk threshold (5 GiB and 10% free, fixed initial limits). Opens rooted native MCP session, compares approved schemas, resolves project using actual mapped canonical path and unique native ID; if absent or explicit refresh, synchronous approved cache-only indexing. No async job or uncontrolled retry. A durable intent is written before each synchronous index call, retained on uncertain/nonterminal outcome, and cleared only after the reviewed terminal success response or explicit operator confirmation. A matching terminal index status and watch state are required; a separately reviewed native CLI status probe must show watch after disconnect. This probe is deliberately gated because release-specific CLI coordination may not expose daemon watches. Failed checks mark the project failed; other roots continue. Reconciliation returns nonzero on failed/stale projects. Session deadline 900s plus bounded native checks; no retry policy beyond deliberate operator rerun. Existing graph may be stale: no auto-refresh merely because it exists; use explicit refresh or source fallback.

```mermaid
flowchart TD
    A[Approved inventory] --> R[Verify root and daemon identity]
    R --> S[Rooted MCP session and exact schemas]
    S --> P{Unique native project ID?}
    P -->|Missing| D[Disk guard and approved synchronous index]
    D --> V[Verify terminal status and native ID]
    P -->|Existing| V
    V --> W[Check watch and disconnect]
    W --> C[Native passive post-disconnect watch evidence]
    C --> O[Observed state bound to boot and daemon]
    O --> B[Explicit checkout-to-project route]
    B --> F[Current source verification]
```

Observed state is separate from desired, can be stale, and is never authoritative. `route` requires current boot/daemon identity and the current approved physical root. It returns `usable-unverified` or `stale` when the recorded Git observation differs, never verified-for-task. The launcher refuses stale bindings. Git HEAD, dirty/untracked indication and SHA-256 of Git status output are recorded before/after managed reconciliation; equality cannot prove no concurrent edits or coverage. On a changed observation return stale. Verify source and relevant files at task time, especially negative claims, ignored files, language gaps and concurrent edits; do not substitute main graph for worktree. External mode `probe ROOT` invalidates the affected prior binding before reading an existing approved project mapping, no indexing. It may register native session watches as an upstream side effect in the trusted account; requires reviewed native effect evidence. `unregister` immediately revokes managed routing; residual native watch may survive until coordinated restart, and graph is retained. Missing/replaced directory requires fresh approval. No automatic graph deletion, worktree handling, multi-root implicit selection or index format migration.

At the beginning of managed reconciliation, observations for the selected roots are invalidated; each completed root is persisted, so an interruption cannot leave the unprocessed old routes available. An uncertain pending index blocks that root's route, resubmission and revocation. Inspect native terminal state before using `clear-index-intent ROOT --confirm-no-running-job`, then reconcile again. The status-output digest detects changed Git path/status inventories, not subsequent changes to contents of an already dirty file. Missing HEAD/status or changed observation is stale; source verification is always required. The launcher uses a nonblocking account lock through its final checks and exec, which excludes cooperating inventory changes but cannot revoke already-running frontends.

## Named repository collections (v1.1.2)

A collection records a physical container path and its device/inode identity. A repository is a separately approved ordinary Git checkout with its own native index. Discovery walks ordinary folders recursively, does not follow symlinks and stops at the first checkout boundary. It skips common dependency/build/credential directories and `.worktrees`; Git submodules or worktrees using `.git` files are not eligible. Non-Git directories are discovery containers only. Discovery is bounded (50,000 visited directories, 128 candidate and 128 skipped-checkout records); incomplete traversal fails rather than silently approving a partial set. Overlapping scan roots deduplicate candidate paths. No Git operations modify the repository during discovery.

```mermaid
flowchart TD
    A[Named physical container] --> B[Read-only discovery]
    B --> C[Review exact candidate Git roots]
    C --> D[Explicit bulk registration]
    D --> E[Independent approved entries]
    E --> F[Select one root, collection or all]
    F --> G[Native-gated reconciliation]
    G --> H[Separate observed project states]
```

```bash
python3 -B "$CBM" --hardened collection-add omen /home/user/Work/projects/harness/repos
python3 -B "$CBM" --hardened discover --collection omen
python3 -B "$CBM" --hardened collections
# Only explicitly approved physical checkout paths:
python3 -B "$CBM" --hardened register /absolute/repo1 /absolute/repo2 --dry-run
python3 -B "$CBM" --hardened register /absolute/repo1 /absolute/repo2
python3 -B "$CBM" --hardened reconcile --collection omen
python3 -B "$CBM" --hardened reconcile --root /absolute/repo1 --refresh
python3 -B "$CBM" --hardened projects
python3 -B "$CBM" --hardened collection-remove omen
```

`discover PATH [PATH ...]` works without staged host integration. `discover` without paths scans saved collections, or use repeated `--collection NAME`. New clones are found on explicit discovery, not automatically admitted or indexed. Removing a collection leaves approved roots and graphs intact. Individual `unregister` revokes managed admission but does not delete graphs. Replacing a collection directory requires removing and reapproving its identity. Bulk registration is one manifest transaction; exact already-approved identities are idempotent, invalid or overlapping roots block the whole update. Collection membership is computed from approved paths within the saved physical container; `reconcile --collection NAME` does not discover or approve new repositories. Repeated `--root` or `--collection` selectors form a union; no selectors process all approved roots. Targeted reconciliation invalidates selected observations, preserves other approved observations only from the same daemon/boot, and reports only selected results; each completed or failed project has its own `checked_at` timestamp, and preserved entries keep their original timestamp. The global observation timestamp is not proof of freshness for preserved entries. Native effects remain subject to existing gates. External inventory remains read-only. No automatic watching of future clones, configurable exclusions, non-Git indexing or nested-in-checkout indexing is implemented.
