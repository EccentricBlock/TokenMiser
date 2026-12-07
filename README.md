# TokenMiser v1.5.4 Final — specialist-first delegation

**Optimise cost per independently accepted assignment, not raw token count.**

**Release status:** [v1.5.4 Final](docs/release-v1.5.4.md) supersedes RC1 and is a controlled-evaluation release based on [v1.5.3 Final](docs/release-v1.5.3.md). [Specialist routing](docs/specialist-routing.md) assigns independent verification to Reviewer, executable checks to Diagnostics and source discovery to Investigator. See the [operator setup and indexing runbook](docs/operator-setup.md). The release retains the v1.4.1 Task Clerk release, inheriting v1.4.0 with experimental cooperative-mode OKF integration. Public CLI supports durable work capture, review-bound acceptance, staged publication, privacy correction, recovery and operator maintenance. The operator waived upstream/dependency version locking. This build is not certified against every P0/P1 acceptance contract; live runtime, empirical effectiveness and independent review remain open. Use only disposable or explicitly approved non-sensitive evaluation stores. See [Task Clerk final review](docs/task-clerk-final-review.md), [knowledge final audit](docs/knowledge-final-review.md), [validation](docs/knowledge-validation.md), [operations](docs/knowledge-operations.md) and [traceability](docs/knowledge-traceability.md).

Knowledge setup now reports a permissive process umask and group/other-writable operator-owned source roots as warnings rather than refusing the source admission. Private managed data and its ancestors retain their integrity checks. See [setup and diagnostics](docs/knowledge-operations.md) and [review and curation](docs/knowledge-review-and-curation.md).

Project-local Claude Code agent suite for evidence gathering, secure implementation, independent test engineering, independent review, documentation maintenance and routine task administration. The authorised parent remains responsible for material decisions and final acceptance; routine engineering reasoning is delegated to Sonnet and discovery, documentation and task administration to Haiku. The project-local installer never changes Beads, unit-of-work configuration, global settings or permissions. The optional host CBM control plane is separately authorised, with trusted native integration by default and strict certification only in opt-in hardened mode.

## Architecture

```mermaid
flowchart TD
    P[Requester / orchestrator] --> E[Engineer - Sonnet High]
    P -->|Explicit approval| EA[Engineer-Advanced - Opus High]
    EA --> I
    EA --> D
    EA -->|Explicit delegated authority| DA
    E -->|Explicit delegated authority| DA
    P --> I[Investigator - Haiku High]
    E -->|Discovery| I
    E -->|Independent tests| D[Diagnostics - Sonnet High]
    P --> D
    D --> I
    D -->|Tests and results| E
    E -->|Actual changes and checks| P
    P -->|Independent review| R[Reviewer - Sonnet High]
    P -->|Authorised escalation| DA[Diagnostics-Advanced - Opus High]
    P -->|Authorised escalation| RA[Reviewer-Advanced - Opus High]
    DA --> I
    P --> DOC[Documentarian - Haiku High]
    DOC -->|Documentation diff and evidence| P
    P --> TC[Task Clerk - Haiku Medium]
    TC --> TB[Available task MCP backend]
    TC --> M
    TC -->|Verified ticket result| P
    DOC --> M[Codebase Memory MCP]
    E --> M
    D --> M
    DA --> M
    I --> M
    R --> M
    RA --> M
    I --> N[Current local source and KBs]
    R --> I
    RA --> I
    R --> N
    RA --> N
    DOC --> N
    R -->|Findings or additional evidence request| P
    RA -->|Findings| P
    DA -->|Test evidence| P
    P --> A[Verify actual diff, tests and risk acceptance]
```

Investigator, Documentarian and Task Clerk are leaves. Reviewer tiers may directly request only bounded Investigator discovery, with native/parent fallback if unavailable or denied. Engineer tiers may also commission Diagnostics under the agreed coordination path; parent alone commissions review. The architecture is an intended routing contract, not a runtime sandbox. See the agent pages for boundaries, escalation and evidence.

| Agent | Model / effort | Documentation |
| --- | --- | --- |
| Investigator | Haiku 5.5 High | [Investigator](docs/investigator.md) |
| Engineer | Sonnet 5.5 High | [Engineer](docs/engineering.md) |
| Engineer-Advanced | Opus 5.5 High | [Engineer-Advanced](docs/engineer-advanced.md) |
| Diagnostics | Sonnet 5.5 High | [Diagnostics](docs/diagnostics.md) |
| Diagnostics-Advanced | Opus 5.5 High | [Diagnostics-Advanced](docs/diagnostics-advanced.md) |
| Reviewer | Sonnet 5.5 High | [Reviewer](docs/reviewer.md) |
| Reviewer-Advanced | Opus 5.5 High | [Reviewer-Advanced](docs/reviewer-advanced.md) |
| Documentarian | Haiku 5.5 High | [Documentarian](docs/documentarian.md) |
| Task Clerk | Haiku 5.5 Medium | [Task Clerk](docs/task-clerk.md) |
| Shared graph retrieval | Codebase Memory MCP | [Integration and security](docs/codebase-memory-mcp.md) |

## Agent portfolio

```mermaid
flowchart TD
    P[Existing orchestrator - Opus] --> H
    P --> S
    P --> O
    subgraph H[Haiku - efficient specialist operations]
        I[Investigator - High]
        DOC[Documentarian - High]
        TC[Task Clerk - Medium]
    end
    subgraph S[Sonnet - engineering and verification]
        E[Engineer - High]
        D[Diagnostics - High]
        R[Reviewer - High]
    end
    subgraph O[Opus - authorised advanced reasoning]
        EA[Engineer-Advanced - High]
        DA[Diagnostics-Advanced - High]
        RA[Reviewer-Advanced - High]
    end
    H --> X[Host-available skills and MCP services]
    S --> X
    O --> X
    X --> CBM[Optional Codebase Memory MCP]
    X --> PM[Linear / other task backends]
```

All nine specialists can invoke relevant skills on demand and discover and call host-available MCP tools directly. This is the trusted extensibility default, not a hard role sandbox. The installer does not create MCP registrations or grant permissions. See [extension policy](docs/extensions.md).

## Install

Requires Linux and Python 3.9+ (local POSIX filesystem with advisory `flock`) and a trusted existing harness directory, a current Claude Code client with the requested models/effort available, and an existing MCP registration if using graph tools. LSP is optional and language-specific. Extract this directory into `.agents/skills/tokenmiser` (or another authorised location). The script is standard-library-only. From the harness root:

```bash
HARNESS="$(pwd -P)"
INSTALLER="$HARNESS/.agents/skills/tokenmiser/scripts/install.py"
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --update-agents-md --unlimited-turns --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --update-agents-md --unlimited-turns
python3 -B "$INSTALLER" check --target "$HARNESS"
```

Use `--update-agents-md` only if that is your intended shared policy destination; the default on fresh install is `.claude/rules/tokenmiser-delegation.md`. A subsequent rerun preserves the recorded location. `--claude-rule` moves an owned block back. Verify that Claude and nested workers actually load `AGENTS.md`; use your existing import/configuration if needed. Restart Claude Code after install, inspect `/agents`, `/tasks` and `/mcp`, and follow the [runtime acceptance procedure](docs/runtime-validation.md). Direct script invocation is equivalent to the explicit installer skill `/tokenmiser install` with supported arguments. TokenMiser is a clean release: no import, migration, adoption or in-place version upgrade. If a different release is installed, use its own unchanged installer to uninstall it first; retain backups and inspect the preview. See the [user guide](docs/user-guide.md).

### Select capability groups

```mermaid
flowchart LR
    E[Engineer] --> D[Diagnostics group]
    E --> I[Investigator]
    D --> I
    R[Reviewer group] --> I
    DOC[Documentarian] --> I
    TC[Task Clerk]
    E -.-> EA[Engineer-Advanced bundled]
    D -.-> DA[Diagnostics-Advanced bundled]
    R -.-> RA[Reviewer-Advanced bundled]
```

Solid arrows mean installation prerequisites, not runtime invocation. Advanced tiers are paired. Reviewer can review externally produced changes without Engineer or Diagnostics. Installation does not waive mandatory independent testing or review gates.

| `--agents` selection | Resolved groups | Definitions |
| --- | --- | ---: |
| `investigator` | Investigator | 1 |
| `diagnostics` | Investigator, Diagnostics | 3 |
| `engineer` | Investigator, Diagnostics, Engineer | 5 |
| `reviewer` | Investigator, Reviewer | 3 |
| `documentarian` | Investigator, Documentarian | 2 |
| `task-clerk` | Task Clerk | 1 |
| `engineer reviewer` | Investigator, Diagnostics, Engineer, Reviewer | 7 |
| `all` | All | 9 |

```bash
python3 -B "$INSTALLER" install --target "$HARNESS" --agents reviewer --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents reviewer
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all
```

Fresh installations default to all. Omit `--agents` on a same-release rerun to retain the current selection. An explicit selection replaces the entire desired set: preview removals before applying. Only unchanged owned deselected files may be removed. Restore all with `--agents all`. Use `add --agents NAME` for additive installation or `remove --agents NAME` for dependency-aware removal; see [management guide](docs/management.md). The installer supports `.claude/agents -> ../.agents/agents` and `.claude/skills -> ../.agents/skills`; their targets must already be physical directories in the harness. Other directory aliases are rejected. Shared visibility is not cross-provider compatibility. Planned changes through these aliases produce explicit warnings; inspect physical Git repository/submodule status and the manifest-owned inventory from `list --target PATH`. The [operator setup runbook](docs/operator-setup.md) covers complete setup and per-repository indexing.

## Manage from an LLM chat

Invoke `/tokenmiser` in a Claude Code harness where the extracted skill is discovered. Example requests:

- `/tokenmiser install Task Clerk` or `/tokenmiser install Reviewer`
- `/tokenmiser list agents` or `/tokenmiser remove Documentarian`
- `/tokenmiser configure CBM using my existing installation`
- `/tokenmiser discover repositories under ./repos and show me the candidates`
- `/tokenmiser add collection omen at ./repos`
- `/tokenmiser index ./repos/backend/dex/options` or `/tokenmiser index collection omen`

The skill loads relevant references, previews changes and translates requests into deterministic commands. Native compatibility/permission and operator approval gates still apply. It never treats collection discovery as approval. See [management](docs/management.md), [CBM installation](docs/cbm-installation.md) and [repository collections](docs/cbm-project-management.md).

## Use

Ask your main agent to delegate substantive work using the loaded rules or explicitly request a named agent. Example prompts:

- `/investigate Trace the signing API to key retrieval, cite exact source and map trust boundaries.`
- `Use Engineer to implement the approved validation fix; supply write scope, requirements, baseline and test commands.`
- `Use Diagnostics to independently test tenant isolation, replay protection and state invariants against the approved specification.`
- `Use Documentarian to update docs/usage.md from the approved implementation and verified test output; preserve security requirements and return evidence and outstanding checks.`
- `Use Task-Clerk to retrieve the full authorised task and comments without mutation; preserve original data.`
- Task retrieval/extraction defaults to Task Clerk. Compact Markdown handbacks preserve native task fields; see [contract](docs/task-clerk.md).
- `Use Reviewer to independently assess the actual diff, original requirements and verified test results; return blocking findings and scope gaps.`

Handoffs must be self-contained: objective, acceptance criteria, authorised roots and baseline, scopes, applicable security decisions, source and LSP evidence, commands, deliverables and unknowns. Parent owns escalation, exclusive write coordination and independent acceptance; advanced-tier scope and expenditure must be explicitly authorised upstream. Fresh named agents do not inherit the conversation automatically. Material runtime and orchestration failures must be recorded and raised with reproducible redacted evidence; see [agent diagnostics](docs/agent-diagnostics.md).

## Skills and MCP extensions

Fresh installs inherit the host's available tool pool, excluding direct native tools incompatible with each role. Skills load on demand, not as a preloaded catalogue. MCP access is not restricted by TokenMiser to CBM or a fixed set of servers; Task Clerk uses any existing authorised task tool or supplied source. Actual availability, permissions and trust remain with Claude Code and the connected services. No automatic approval. Direct native exclusions are not an indirect-execution sandbox: skills and MCP may perform writes, shell commands or delegation. Role scope and acceptance authority remain instructions. See [extension policy](docs/extensions.md).

```bash
# Fresh default, or restore inheritance in the same release:
python3 -B "$INSTALLER" install --target "$HARNESS" --inherit-mcp
```

Optional explicit modes (`--mcp-tools`, `--all-mcp-tools`, `--native-only`, `--task-tools`) remain available for operators who deliberately prefer a narrowed tool selection. They switch off MCP inheritance, not skill invocation. `permissions` never proposes global Task Clerk write approvals.

## Codebase Memory MCP

CBM is optional. Direct bounded graph queries aid discovery, not proof of source behaviour. Use an existing host MCP registration or separately provision the shared daemon. No release/digest catalogue is required. See [CBM installation](docs/cbm-installation.md) and [integration](docs/codebase-memory-mcp.md). The trusted host controller is optional and does not require compatibility certification or repository admission; the previous hardened workflow remains an explicit opt-in. Ordinary agent installation does not start or index anything.

## Documentation maintenance and verification

Documentarian updates approved non-executable prose only, with parent-verified physical write paths and protected sections. It does not create requirements or change agent instructions. A delivery report is not acceptance: the parent verifies the full change inventory, actual diff, source claims and required link/build/render checks. Unrun mandatory checks remain unverified. The synthetic [Documentarian evaluation](docs/documentarian.md) includes a mechanical fixture checker and a separate semantic review rubric.

## Large-file investigation strategy

Targeted is the default: seek sufficient evidence for the stated question, not a complete reading of the corpus. Exhaustive must be explicit, with agreed roots, inclusion/exclusion rules, revision and required ranges. A keyword search, graph hit or model-generated summary is not a full review. Do not silently downgrade exhaustive work to targeted.

```mermaid
flowchart TD
    Start[Objective and authorised corpus] --> Mode{Coverage mode}
    Mode -->|Targeted| Search[Search headings, terms, synonyms and references]
    Mode -->|Exhaustive| Inventory[Enumerate files and assigned core ranges]
    Inventory --> Plan{Inventory and revision established?}
    Plan -->|Yes| Assign[Parent partitions files or ranges]
    Plan -->|No| Gap[Record incomplete inventory or blocked scope]
    Assign --> Page[Read bounded line ranges]
    Search --> Page
    Page --> Result{Actual Read result}
    Result -->|Complete page| Context[Check boundaries, qualifiers and counterevidence]
    Result -->|Truncated or too large| Shrink[Reduce page size or isolate unreadable line]
    Shrink -->|Recoverable| Page
    Shrink -->|Unrecoverable| Gap
    Context --> Checkpoint[Record exact evidence and covered core ranges]
    Checkpoint --> Done{Objective and coverage met?}
    Done -->|More work and budget| Page
    Done -->|Yes| Report[Return findings, excerpts and coverage]
    Done -->|Budget or coverage gap| Gap
    Gap --> Partial[Return partial or blocked result and continuation units]
    Report --> Parent[Parent verifies critical evidence and merges results]
    Partial --> Parent
    Parent --> Verify{All required coverage verified?}
    Verify -->|No and feasible| Assign
    Verify -->|Yes| Final[Final synthesis]
    Verify -->|No and blocked| Limits[Report unresolved limitations]
```

1. **Discover:** start with a narrow file inventory, headings (ATX and Setext), terms, synonyms and references. For code, an available relevant MCP graph can accelerate discovery; for prose prefer native search. Verify current source, not index excerpts. A graph index or search match does not establish completeness.
2. **Page:** start at 100–200 lines using `Read` with 1-based `offset` and explicit `limit`. Adjust to document density, actual tool output and context. A short read is not proof of EOF; probe the next offset if needed and use the line count in the tool response. For a single oversized line, isolate the gap and try the subsequent range rather than repeatedly failing on the same line.
3. **Preserve context:** inspect section boundaries, enclosing configuration keys, table headers, list nesting, fenced examples, footnotes and record boundaries; read nearby lines where needed. Keep boundary overlap separate from assigned core coverage. Resolve conflicting authority via explicit approval, supersession and applicability, not filenames or dates alone.
4. **Checkpoint:** retain a compact working record of inspected ranges, evidence locations, unresolved questions and next offset after each substantial batch. For exhaustive work read every assigned core range, including empty files (confirm by tool response). Distinguish inspected, search-only, excluded and unreadable content.
5. **Stop and reconcile:** return partial findings before foreseeable exhaustion. On platform interruption, the parent accounts for missing work from traces and submits fresh bounded assignments, rather than repeatedly resuming a context full of old tool output. Namespace evidence IDs, verify critical quotes, compare revisions and reconcile conflicts. Report remaining gaps; never fabricate EOF or completeness.

Claude Code documents a 100-file Glob cap (narrow the pattern), Grep's ignore behaviour, and bounded Read. Default Read limits include 25,000 tokens per call and a 256 KB whole-file threshold; a paged request can still fail when too dense. Glob normally includes ignored files unless configured otherwise, whereas Grep skips them unless given the file path directly. Limits and behaviour vary by client version/settings. An exact file list from a trusted source avoids dependence on capped Glob. Never widen the agent's tool permissions to work around retrieval failures. See [tools reference](https://code.claude.com/docs/en/tools-reference).


See [Investigator](docs/investigator.md) for the full strategy, corpus planner commands, coverage ledgers and examples. The optional planner is parent/operator-only; it checks inventory and coverage arithmetic, not actual reading or interpretation. Use the separate [exact evidence verifier](docs/evidence-verification.md) with `--baseline` to bind acceptance-critical excerpts to a separately captured hash map. Without that flag it checks only claim-supplied hash consistency. Partition large plans and claims at the documented resource limits.

## Lifecycle and validation

- `install --dry-run` previews; `install` reconciles unchanged owned configuration; `check` returns 0 for exact match, 1 for missing/pending changes, 2 for invalid/conflict. `uninstall --dry-run` then `uninstall` removes unchanged owned files and any owned shared block, not settings or unrelated files.
- Fresh Investigator has no explicit cap; `--unlimited-turns` removes a recorded limit through the installer (manual changes are refused), while `--max-turns N` sets 1–100. Others have no explicit cap. Runtime/usage/context limits still apply.
- Manifest ownership is local bookkeeping, not a signature. `product: TokenMiser` and exact current version are required; file hashes must match rendered current-release configuration. No force, migration or foreign ownership adoption. Retain an untouched copy of the installed release for removal. Use an idle trusted workspace; a nonblocking advisory lock on the harness directory excludes cooperating TokenMiser invocations, not unrelated writers. Writes are atomic per file, not crash-atomic as a group. Recover interrupted operations manually using a verified backup and the [maintenance guide](docs/maintenance.md).
- Static tests: `python3 -B -m unittest discover -s tests -v` from the extracted skill directory. See the companion release evidence, [historical test results](docs/test-results.txt), [release audit](docs/audit.md) and [runtime acceptance](docs/runtime-validation.md). Live agent accuracy, effective permissions, cost savings and model selection require target-environment validation.

## User and maintainer documentation

| Entry point | Purpose |
| --- | --- |
| [User guide](docs/user-guide.md) | Complete installation, options, delegation and workflow examples |
| [Maintenance guide](docs/maintenance.md) | Source map, architecture, test and release procedures |
| [Agent start here](agent-start-here.md) | Required starting point for an agent performing bug fixes, enhancements or new releases |
| [Security model](docs/security-model.md) | Trust boundaries, authority, failure and runtime controls |
| [Evidence verification](docs/evidence-verification.md) | Independent exact excerpt and snapshot checking |
| [Troubleshooting](docs/troubleshooting.md) | Operational diagnosis and safe recovery |
| [Evaluation and efficiency](docs/evaluation.md) | Live quality gates and cost per accepted assignment |

## Further documentation

[Handoff and secure engineering](docs/engineering.md) · [Document investigation](docs/document-investigation.md) · [Corpus planner](docs/corpus-planner.md) · [Code evidence example](docs/example-output.md) · [KB evidence example](docs/kb-example-output.md) · [Agent diagnostics](docs/agent-diagnostics.md).

References: [Claude Code subagents](https://code.claude.com/docs/en/sub-agents), [skills](https://code.claude.com/docs/en/skills), [MCP](https://code.claude.com/docs/en/mcp), [Codebase Memory MCP upstream](https://github.com/DeusData/codebase-memory-mcp).

## v1.0.1 release highlights

Rollback covers writes/deletions that commit immediately before an exception; collision enumeration errors fail closed. Corpus JSON and plan sizes are bounded, baseline comparison is type-sensitive, and exact-evidence checks support a separate trusted hash map with cross-file identity rechecks. Mutation and documentation fixture checks detect additional integrity failures. No migration logic, new runtime dependencies or agent permissions have been added. See the [release audit](docs/audit.md) and [maintenance guide](docs/maintenance.md).

## Optional shared Codebase Memory MCP (CBM) host provisioning

Explicitly enable trusted mode for a trusted non-root Linux account. Reuse any operator-selected executable, native cache and graphs; no permission changes, binary pin, repository admission or native compatibility gate. Direct native MCP clients need no TokenMiser launcher. Optional systemd user startup is a controller, not supervision. Native CBM/systemd and live client acceptance remain unverified.

```bash
CBM=.agents/skills/tokenmiser/scripts/cbm.py
python3 -B "$CBM" plan --binary "$HOME/.local/bin/codebase-memory-mcp"
python3 -B "$CBM" install --binary "$HOME/.local/bin/codebase-memory-mcp" --start --systemd
python3 -B "$CBM" status
python3 -B "$CBM" client-config
```

Use `transition --confirm` only for explicitly authorised inactive unapproved legacy staging; existing native data and daemon are retained. Use `--mode external` to leave native lifecycle entirely outside TokenMiser. For strict certification, `--hardened` retains the prior control plane (`--mode managed` for hardened staging). Read [installation](docs/cbm-installation.md), [architecture](docs/cbm-architecture.md), [compatibility](docs/cbm-compatibility.md), [harness integration](docs/cbm-harness-integration.md), [project management](docs/cbm-project-management.md), [operations](docs/cbm-operations.md), [security](docs/cbm-security.md) and [validation](docs/cbm-validation.md). Agent-level graph discovery and verification rules remain unchanged.

## Managed delegation anchor (v1.1.1)

The generated delegation section contains the searchable comment `<!-- TOKENMISER — AGENT DELEGATION -->`. The shared `AGENTS.md` block also has the existing `tokenmiser:begin` and `tokenmiser:end` delimiters. Both destinations use the same anchor. Do not add these comments manually; the installer writes them. An orphaned marker/anchor or verbatim current-release rule is refused; ordinary custom delegation and review policies are preserved. Ownership still requires the exact release manifest and rendered bytes. Review semantic policy overlaps separately.

## Optional sub-agent recorder

The recorder is **off by default** and independent of agent/CBM installation. Explicit enablement adds owned command hooks to project-local `.claude/settings.local.json`; it never alters global settings or agent prompts. Disable it using the original recorder before replacing the release; disable retains corpus data. See [recorder documentation](docs/recorder.md) for commands, privacy, retention, hook correlation and live validation.

### Corpus feedback and export (v1.2.2)

Use `/tokenmiser` to rate captured invocations and export explicitly selected evaluation candidates to private JSONL. Feedback is separate from original captures, and export never marks observations as ground truth. See [recorder feedback and export](docs/recorder.md#feedback-and-evaluation-corpus-v122).

## v1.3.0 — recorder integrity and offline evaluation

Recording is still opt-in. Earlier releases hardened event provenance, conflict handling, interrupted hook changes, pruning and export; v1.5.0 adds canonical Engineer-Advanced recognition without changing capture policy. The [offline evaluation bridge](evals/README.md) binds independently supplied review criteria and judgements to exported observations for any of the nine installed definitions. It is not the complete Inspect AI evaluation framework; no live model, MCP or CBM quality measurements are claimed. See [CHANGELOG.md](CHANGELOG.md), [audit](docs/audit.md) and [recorder](docs/recorder.md).

## v1.3.1 — unified observability (offline preview)

Capture the root conversation, all observed specialist/custom/built-in agents, nested delegation and general tools; recording remains **off by default**. The local journal and evidence graph are authoritative observations, and the optional OTLP/HTTP JSON exporter keeps the local corpus with metadata-only remote defaults. See [observability configuration and operation](docs/observability.md), [management commands](references/observability-management.md), [acceptance coverage and gaps](docs/observability-acceptance.md) and [the approved design](docs/specifications/observability-v1.3.1.md).

```bash
python3 -B scripts/recorder.py enable --mode basic --agents all
python3 -B scripts/recorder.py sessions
python3 -B scripts/recorder.py tree --session SESSION_ID
```

Use `logging configure --mode both --endpoint <approved-endpoint> --dry-run` to preview remote settings. No automatic remote delivery, native telemetry changes, daemon installation or historic upload. Agent definitions, model defaults, skill/MCP policy and CBM behaviour remain unchanged. Live Claude Code and a genuine OTLP receiver acceptance remain mandatory.
