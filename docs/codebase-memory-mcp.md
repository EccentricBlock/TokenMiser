# Codebase Memory MCP — shared graph retrieval

[Home](../README.md) · [Investigator](investigator.md) · [Reviewer](reviewer.md)

Codebase Memory MCP (CBM) is an optional external server providing structural, text and relationship discovery for indexed repositories. The agent installer requests inherited MCP selection by default; it does not ship, update, launch, index or grant permissions to the server, and installs it only when you pass `--install-cbm` ([pinned download](cbm-installation.md#optional-pinned-download-with-the-installer)). Use the optional trusted-host native integration (or explicitly select hardened mode) in [CBM installation](cbm-installation.md), or maintain a trusted local version separately using [upstream documentation](https://github.com/DeusData/codebase-memory-mcp). Review upstream installer side effects (hooks, instructions, permissions and background indexing) before running it. Do not assume a shared index is restricted to this harness.

## Architecture and responsibility

```mermaid
flowchart TD
    O[Authorised operator] -->|Registration and index maintenance| S[CBM MCP server]
    S --> G[Persistent indexed graph]
    E[Engineer] --> I[Investigator]
    D[Diagnostics tiers] --> I
    I -->|Direct queries| S
    R[Reviewer tiers] -->|Direct queries| S
    E -->|Direct queries| S
    D -->|Direct queries| S
    DOC[Documentarian] -->|Direct queries| S
    DOC --> P
    DOC --> N
    DOC -->|Spawns for bounded discovery| I
    E --> N
    D --> N
    R --> P[Requester for additional discovery]
    P --> I
    S -->|Bounded candidate results| I
    S -->|Bounded candidate results| R
    I --> N[Native current source verification]
    R --> N
```

All twelve definitions can invoke unrestricted host-available skills; native requests and MCP selection are separate. The planning agents (Coordinator, Create-Plan and Build-Plan) inherit the same host pool, with Bash always inherited, and their graph use is discovery only, like the other roles. Investigator inherits scoped read-only Bash and excludes native writes and Agent; Reviewer tiers inherit scoped read-only Bash and exclude writes but may request Investigator and Task-Clerk (task-text retrieval only); their read-only assignment is instruction-based because extensions may mutate indirectly. Engineer and Diagnostics have direct shell/write tools for authorised work. Documentarian has Edit/Write and Bash for authorised documentation only; its children are limited by instruction to Investigator, Task-Clerk and, for a self-commissioned review only, Reviewer. The graph is a discovery aid, not write authority. The operator, not these agents, manages indexes. A tool name is not proof of side-effect freedom: the server and daemon may update caches or background indexes independently. OS/server authorisation and effective tool exposure must be verified. Do not use an untrusted server.

## Registration and permissions

1. Check installed version using its supported version/help command; inspect `claude mcp list` and `/mcp` in the harness. Confirm the actual registration name, server executable/config, supported tools and project roots. The default name is `codebase-memory-mcp`. If absent, follow upstream registration guidance and review side effects; for a trusted local stdio binary that supports the default entry point, a project registration can be configured using `claude mcp add --scope project --transport stdio codebase-memory-mcp -- /absolute/path/to/codebase-memory-mcp`. Do not add a duplicate; verify with the installed version.
2. Index only authorised repositories using operator-controlled upstream tooling; confirm checkout identity, freshness and coverage. No automatic re-index by the suite.
3. From the harness root, optionally configure an explicit query subset if you deliberately prefer narrower exposure:

Set `HARNESS` to the actual authorised physical harness root before running installer commands.

```bash
INSTALLER=.agents/skills/tokenmiser/scripts/install.py
python3 -B "$INSTALLER" install --target "$HARNESS" --mcp-server codebase-memory \
  --mcp-tools list_projects index_status search_graph trace_path get_code_snippet --dry-run
# Apply the same command without --dry-run once reviewed.
python3 -B "$INSTALLER" permissions --target "$HARNESS"
```

The `permissions` output reflects recorded configuration unless a supported server/tool override is supplied. It is a JSON fragment, not a complete settings file. Only merge required verified entries into the existing project-local permission allowlist if approved; permissions apply session-wide, not solely to these agents. Preserve deny/ask policies. `dontAsk` ordinarily denies unapproved calls; parent modes and higher-priority policy may override. No automatic approval or revocation. If MCP tools are deferred/unavailable, test exact-tool exposure on your client or use `--native-only`; Skill and ToolSearch are available when supported; no automatic host permission approvals. Restart, inspect `/agents`, `/mcp` and live traces.

## Optional explicit query selection

| Tool | Purpose / caution |
| --- | --- |
| `list_projects` | Identify authorised index; do not enumerate unrelated repositories unnecessarily |
| `index_status` | Published graph freshness, not a source snapshot |
| `check_index_coverage` | Coverage gaps; not semantic completeness |
| `search_graph` | Structural and supported semantic queries |
| `search_code` | Indexed file text, not entire filesystem |
| `trace_path` | Call/data-flow/service/deployment candidates; check supported mode and depth |
| `get_code_snippet` | Candidate source; verify exact current lines natively |
| `get_file_outline` | Declaration discovery |
| `get_graph_schema` | Graph labels and relationships |
| `get_architecture` | Architecture candidates |
| `query_graph` | Bounded read-only graph queries per upstream contract |
| `detect_changes` | Change impact candidates; not complete independently verified Git diff |
| `compare_graphs` | Indexed snapshot comparison; verify identities |

In explicit CBM selection, index creation/deletion, `manage_adr`, `ingest_traces` and other names are excluded. Inherited mode can expose these operations; administrative effects remain outside routine worker authority. `trace_call_path` is not in the configured list. Tool availability and schema vary across versions; do not assume all 13 are supported on your installation. Upstream documents indexed Markdown sections, supported document-to-code references and infrastructure relationships; native reads remain authoritative and local text search remains the default for KB questions. No PDF/OCR coverage guarantee is made by this suite.

To select the optional thirteen-name explicit query set (verify the installed server exposes them first):

```bash
python3 -B "$INSTALLER" install --target "$HARNESS" --all-mcp-tools --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --all-mcp-tools
python3 -B "$INSTALLER" permissions --target "$HARNESS"
```

The configured server name and selected agent groups are retained. Supply `--mcp-server NAME` only to deliberately change registration. `--inherit-mcp`, `--all-mcp-tools`, `--native-only` and `--mcp-tools` are mutually exclusive. `--inherit-mcp` restores inherited code/document MCP selection; `--native-only` excludes direct MCP in those roles. Task-Clerk selection is independent. See [extension policy](extensions.md) for experimental global and documented named-server selectors. Neither mode revokes host permissions or sandboxes skills. Effective tool filtering must be verified in the live client.

## Retrieval and acceptance

Use known root/revision, bounded structural query, verify actual coverage and disambiguate duplicate symbols by qualified name and file. Check current source ranges and contrary evidence. For missing/stale index or denied tools, use scoped Read/Grep/Glob and report the incident or limitation; never claim exhaustive coverage from the index. For Reviewer, supply verified actual diff and baseline independently even if `detect_changes` is available. For exhaustive documents, the parent corpus planner and actual trace coverage remain necessary. Record server version, registration, queried project, status/coverage, actual calls, denied calls and index/source mismatches in live acceptance. Where host policy requires restricted effects, verify actual denial of mutation tools and unrelated projects, and compare index/source state with an independently controlled test workspace. Offline tests only validate generated configuration, not server behaviour.

For Documentarian, verify API names, documented architecture and dependencies against current source and approved decisions; never update graph ADRs or infer normative requirements from indexed prose. Direct queries do not change the broad/exhaustive discovery handoff or independent acceptance requirements.

### Snapshot-safe queries

Use explicit authorised project and snapshot identifiers wherever supported. In multi-repository harnesses do not assume the server's implicit default project is the current checkout. Verify cross-project edges before traversing; do not disclose unrelated project names or source. Record index generation and relevant dirty state where available. Use actual installed tool schemas for paging: upstream documents separate ranked/raw result limits and snapshot-bound change cursors. A non-advancing cursor or changed generation invalidates the continuation; restart only with a verified snapshot or return partial evidence. `check_index_coverage` with no recorded gap is not proof of completeness. Upstream `trace_path` excludes tests by default; verify the actual mode and inspect tests natively. Graph-derived test impact is advisory, never a replacement for mandatory validation. Upstream's Smart CI test-selection feature is experimental and language/harness dependent.

References: [upstream tool and pagination documentation](https://github.com/DeusData/codebase-memory-mcp#readme), [Claude Code subagent tool controls](https://code.claude.com/docs/en/sub-agents).

## Managed host integration

See [architecture](cbm-architecture.md), [compatibility](cbm-compatibility.md), [project routing](cbm-project-management.md), [harness integration](cbm-harness-integration.md) and [native acceptance](cbm-validation.md). The host control plane is operator-only, not an agent capability. All twelve definitions request inherited MCP by default, subject to actual selector support. The optional managed CBM controller requires actual native compatibility; independently verify the host permission policy. Project route is supplied by parent; native scope and source verified. Do not administer the daemon, register/refresh indexes, or change host config from an agent assignment.
