# CBM project inventory, watches and routing

[Operations](cbm-operations.md) · [Security](cbm-security.md)

Desired inventory is private control-plane state, not a native ACL. Stable random entry IDs, canonical checkout path, device/inode identity of root and physical `.git`, approval timestamp and desired watch policy are recorded. Only non-overlapping ordinary Git checkouts under HOME are supported in this implementation; broad directory roots, symlinks, credential directories, linked worktrees and non-Git roots are refused. Verify ignored secret/generated files with synthetic canaries. Native clients under the trusted UID can bypass the inventory; hard isolation requires separate accounts. Native auto-watch can register unapproved roots independent of inventory. The default trusted-account watching profile makes no strict admission claim.

```bash
python3 -B "$CBM" register /absolute/path/to/approved/repository
python3 -B "$CBM" reconcile
python3 -B "$CBM" projects
python3 -B "$CBM" route /absolute/path/to/approved/repository
# Explicit refresh only, not every edit:
python3 -B "$CBM" reconcile --refresh
# Revocation does not delete graph or native watch:
python3 -B "$CBM" unregister /absolute/path/to/approved/repository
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

At the beginning of managed reconciliation, previous observations are invalidated; each completed root is persisted, so an interruption cannot leave the unprocessed old routes available. An uncertain pending index blocks that root's route, resubmission and revocation. Inspect native terminal state before using `clear-index-intent ROOT --confirm-no-running-job`, then reconcile again. The status-output digest detects changed Git path/status inventories, not subsequent changes to contents of an already dirty file. Missing HEAD/status or changed observation is stale; source verification is always required. The launcher uses a nonblocking account lock through its final checks and exec, which excludes cooperating inventory changes but cannot revoke already-running frontends.
