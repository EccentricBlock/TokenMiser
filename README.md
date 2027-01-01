# TokenMiser v1.6-RC3 (runtime qualification pending)

TokenMiser installs project-local Claude Code specialists for context-efficient discovery, engineering, independent validation, documentation and lossless task administration. Its `tasks` group, included in a default install and left out by an explicit `--agents` list, plans a multi-stage objective, imports the approved plan as tickets and runs it stage by stage. It complements an existing orchestrator, with optional CBM, LSP, managed OKF knowledge, recording and offline evaluation.

**Release status:** incomplete candidate, machine identity `1.6-RC3`. Investigator, both Reviewers and Documentarian inherit Bash by default under host permissions and role authority. Diagnostics and Engineer tiers retain existing Bash access; the planning agents (Coordinator, Create-Plan and Build-Plan) inherit Bash without a shell-profile option; Task-Clerk inherits Bash for its default `taskmaster` backend and authorised local read-only computation. The `tasks` workflow has had two disposable live trials (2026-12-30), which are not runtime qualification; see [runtime validation](docs/runtime-validation.md#2026-12-30-live-trials) and [task workflow](docs/task-workflow.md). Optional guarded retrieval remains conditional. See [shell profiles](docs/readonly-shell.md). Experimental local evaluator, launcher and search adapter are not runtime-qualified. See [evaluation harness](docs/evaluation-harness.md) and [limitations](docs/limitations.md).

## Specialist architecture

```mermaid
flowchart TD
    P["Parent / Orchestrator<br/>Planning, authority and final acceptance"]
    E["Engineer / Engineer-Advanced<br/>Implementation"]
    D["Diagnostics / Diagnostics-Advanced<br/>Independent executable validation"]
    R["Reviewer / Reviewer-Advanced<br/>Independent read-only verification"]
    I["Investigator<br/>Read-only discovery, leaf"]
    W["Documentarian<br/>Approved documentation edits"]
    T["Task-Clerk<br/>Lossless task operations, leaf"]
    C["Coordinator<br/>One area of one plan stage"]
    PL["Create-Plan / Build-Plan<br/>Planning and import, leaves below"]

    P --> E
    P --> D
    P --> R
    P --> I
    P --> W
    P --> T
    P --> C
    P --> PL
    C -->|"Implementation and test tickets"| E
    C -->|"Test tickets and gates"| D
    C -->|"Docs tickets"| W
    C -->|"Gate reviews"| R
    C -->|"Ticket operations"| T
    PL -->|"Discovery"| I
    PL -->|"Retrieval and import"| T
    E -->|"Independent tests"| D
    E -->|"Self-commissioned review"| R
    E -->|"Routine documentation"| W
    E -->|"Discovery"| I
    E -->|"Ticket read and own comment"| T
    D -->|"Discovery"| I
    D -->|"Ticket read and own comment"| T
    R -->|"Discovery"| I
    R -->|"Task text retrieval only"| T
    W -->|"Self-commissioned review"| R
    W -->|"Discovery"| I
    W -->|"Ticket read and own comment"| T
```

Arrows indicate permitted delegation, not runtime enforcement; the [spawn rights](docs/specialist-routing.md#spawn-rights) table is the full matrix. Classify and commission substantive work before execution; task operations always route to Task-Clerk, even embedded in mixed assignments. Parent keeps planning, narrow acceptance checks and decisions. Advanced tiers require explicit scope and expenditure approval from the authorising requester upstream. Investigator and Task-Clerk are leaves. Create-Plan and Build-Plan spawn only Investigator and Task-Clerk; the Coordinator dispatches workers for one area of one stage under the same rules. Engineer and Documentarian may commission one review of their own candidate under safeguards, but never Reviewer-Advanced; they pass a Reviewer's escalation request to their requester. The parent verifies that review and accepts the work. Use one Diagnostics owner per test scope. Missing specialists do not waive mandatory gates.

<!-- A test reads this table: tests/test_documentation_sync.py -->

| Selectable group | Definitions and requested model/effort | Role guide |
|---|---|---|
| `investigator` | Investigator — Haiku 5.5 High | [Investigation](docs/investigator.md) |
| `engineer` | Engineer — Sonnet 5.6 High; Engineer-Advanced — Opus 5.6 High | [Engineering](docs/engineering.md), [advanced](docs/engineer-advanced.md) |
| `diagnostics` | Diagnostics — Sonnet 5.6 High; Diagnostics-Advanced — Opus 5.6 High | [Diagnostics](docs/diagnostics.md), [advanced](docs/diagnostics-advanced.md) |
| `reviewer` | Reviewer — Sonnet 5.6 High; Reviewer-Advanced — Opus 5.6 High | [Review](docs/reviewer.md), [advanced](docs/reviewer-advanced.md) |
| `documentarian` | Documentarian — Haiku 5.5 High | [Documentation](docs/documentarian.md) |
| `task-clerk` | Task-Clerk — Haiku 5.5 Medium | [Task administration](docs/task-clerk.md) |
| `tasks` | Coordinator — Opus 5.6 Medium; Create-Plan — Opus 5.6 High; Build-Plan — Opus 5.6 High | [Task workflow](docs/task-workflow.md), [Coordinator](docs/coordinator.md), [Create-Plan](docs/create-plan.md), [Build-Plan](docs/build-plan.md) |

Sonnet tiers request `claude-sonnet-5-6`, Advanced tiers and the planning agents (Coordinator, Create-Plan and Build-Plan) request `claude-opus-5-6`, and Haiku tiers request `claude-haiku-5-5`. Sonnet 5.6 and Opus 5.6 need Claude Code v2.1.354 or later. Opus 5.6 is a Covered Model: unless your organisation qualifies under zero data retention, it requires 30-day data retention, so the Advanced tiers and the `tasks` group need that eligibility. See [model and Claude Code prerequisites](docs/operator-setup.md#model-and-claude-code-prerequisites).

[Specialist routing](docs/specialist-routing.md) · [Evidence-preserving retrieval](references/retrieval.md). Retrieve narrowly without losing exact IDs, code, relationships or provenance. Use CBM for suitable structural work; reuse references only with authorised access and verified candidate identity.

## Installation

TokenMiser's own files need Linux, Python 3.9+ and an authorised Claude Code harness. A default install does more: it uses Git, the network and SSH access for the `git-workflow` and `taskmaster` submodules, needs Python 3.12+ and `uv` (and `bd` and Dolt, which it can download) for the `taskmaster` command, and writes that command under `~/.local`. `--no-taskmaster --no-git-workflow` installs only TokenMiser's files, without the network. From the physical harness root (shared skill layout):

```bash
HARNESS="$(pwd -P)"
TM="$HARNESS/.agents/skills/tokenmiser"
INSTALLER="$TM/scripts/install.py"

python3 -B "$INSTALLER" --version
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all
python3 -B "$INSTALLER" check --target "$HARNESS"
python3 -B "$TM/scripts/capabilities.py" status --target "$HARNESS"
```

`check` exits 1 while the `git-workflows` skill is missing or differs from what `install` would leave, or while Task-Clerk is selected and the `taskmaster` skill or command is missing (see below); `check --no-taskmaster --no-git-workflow` checks TokenMiser's files only.

**Writes outside the target.** Every install clones the `git-workflow` submodule into the TokenMiser checkout if needed; `--no-git-workflow` skips this. A default install also selects Task-Clerk, so it installs a missing `bd` or Dolt in `~/.local/bin` if you agree or pass `--install-tools`, clones the `taskmaster` submodule into the TokenMiser checkout if needed and runs taskmaster's per-user installer, which writes `~/.local/share/taskmaster/install/` (or under `$XDG_DATA_HOME`), `~/.local/bin/taskmaster` and the `uv` cache, and may download packages; `--no-taskmaster` skips this. `--install-cbm`, off by default, downloads `~/.local/bin/codebase-memory-mcp` and runs it once to turn its web UI off; for an existing entry without its own cache directory that setting is written in `~/.cache/codebase-memory-mcp`. `--dry-run` previews both.

Review the preview before applying. Adjust `TM` to the actual skill path (`.claude/skills/tokenmiser` for a physical Claude-only layout). Fresh defaults: all twelve definitions inherit host-available MCP tools and user skills, with no TokenMiser server or skill identity allowlist. Known role-incompatible native tools are excluded; no host permissions are granted. Permission mode is `default`, no Investigator turn cap, and the Claude-specific delegation rule is used. On Linux/macOS/WSL, inherited Glob/Grep may be absent; see [extension policy](docs/extensions.md) for the operator-controlled search restoration and optional explicit named profiles. Existing selections are preserved during upgrades unless explicitly changed; use `--inherit-mcp --inherit-task-mcp` to adopt broad inheritance. Choose `--update-agents-md` only for a harness loading that file. Restart Claude Code; inspect `/agents` and `/mcp`.

Optional user-global Glob/Grep preapproval: `python3 -B "$INSTALLER" global-search --allow-global-search --dry-run` (apply without `--dry-run`). This does not restore omitted tools; see [extension policy](docs/extensions.md#optional-user-global-search-approval).

Every `install`, whatever `--agents` selects, also copies the `git-workflows` skill (Git, GitHub and GitLab) into the target's `.claude/skills/git-workflows`, from the git submodule `skills/git-workflow`. A missing or empty submodule is cloned first; its URL is SSH, so the clone needs SSH access although the repository is public. TokenMiser runs none of the skill's scripts and installs none of its dependencies. Pass `--no-git-workflow`, or set `TOKENMISER_NO_GIT_WORKFLOW=1`, to leave it alone. See [the git-workflows skill](docs/operator-setup.md#git-workflows-skill).

Task-Clerk writes through the `taskmaster` command by default (v0.1.0-RC1 or later), which must be reachable from Task-Clerk's Bash. `taskmaster` is not publicly distributed: it is the private git submodule `skills/taskmaster`, and release archives do not hold it. When Task-Clerk or `tasks` is selected, `install` clones a missing or empty submodule, copies the `taskmaster` skill into the target's `.claude/skills/taskmaster` and runs taskmaster's own per-user installer for the command, which needs Python 3.12 or later, `uv`, `bd` and Dolt. When `bd` or `dolt` is not on PATH, `install` asks `[Y]/n`, before writing anything, whether to download the pinned [bd 1.5.1](https://github.com/gastownhall/beads/releases/tag/v1.5.1) or [Dolt 2.9.1](https://github.com/dolthub/dolt/releases/tag/v2.9.1) release (Linux x86_64 or arm64). On a yes it verifies the SHA-256, installs it in `~/.local/bin`, turns its usage metrics off for your user and prints how to turn them back on; [not every run is covered](docs/operator-setup.md#usage-metrics-of-bd-and-dolt). Outside an interactive terminal nothing is asked or downloaded unless you pass `--install-tools`. One already on PATH is never replaced, and `uninstall` leaves both. These steps reach outside the target and use the network; preview them with `--dry-run`, or skip them with `--no-taskmaster`. See [what the installer sets up](docs/operator-setup.md#what-the-installer-sets-up). Task-Clerk checks that the skill is available and is blocked without it. Task-Clerk supports only `taskmaster` (the default) and Linear (only when the brief names `BACKEND: linear`). Other trackers that earlier Task-Clerk versions could reach no longer work. TokenMiser installs no permission for `taskmaster`, and the `tasks` group needs it for its default backend. See [Task-Clerk backend setup](docs/operator-setup.md#task-clerk-backend-taskmaster).

### Selective installation

<!-- A test reads this table: tests/test_documentation_sync.py -->

| `--agents` selection | Resolved groups | Definitions |
|---|---|---:|
| `investigator` | Investigator | 1 |
| `diagnostics` | Investigator, Diagnostics | 3 |
| `engineer` | Investigator, Diagnostics, Engineer | 5 |
| `reviewer` | Investigator, Reviewer | 3 |
| `documentarian` | Investigator, Documentarian | 2 |
| `task-clerk` | Task-Clerk | 1 |
| `engineer reviewer` | Investigator, Diagnostics, Engineer, Reviewer | 7 |
| `all` | All | 12 |
| `tasks` | Investigator, Diagnostics, Engineer, Reviewer, Documentarian, Task-Clerk, Tasks | 12 |

`install --agents` replaces the selection; `add` is additive; `remove` is dependency-aware. Omission retains the selection or defaults to all. A role spawns only the children installed alongside it: `engineer` alone does not install Reviewer, Documentarian or Task-Clerk, so those requests return to the requester ([spawn rights](docs/specialist-routing.md#spawn-rights)). `tasks` installs its six dependencies, and no other group installs `tasks`; an upgrade adds it only when `--agents` names it or `all`. A fresh install without `--agents` selects every group, so it includes `tasks`; to leave it out, name the groups explicitly, for example `--agents engineer reviewer documentarian task-clerk`, which installs nine of the twelve agents. [User guide](docs/user-guide.md) · [`/tokenmiser` management](docs/management.md).

## Optional subsystems

Configure separately; agent installation does not activate these subsystems.

### Codebase Memory MCP (CBM)

```bash
python3 -B "$TM/scripts/cbm.py" doctor
python3 -B "$TM/scripts/cbm.py" status
python3 -B "$TM/scripts/cbm.py" client-config
```

These commands cover only `cbm.py`'s own trusted integration. After `install.py --install-cbm`, `doctor` and `status` report `"installed": false` and `client-config` refuses: check that installation with `install.py check --target PATH --install-cbm`, and do not run `cbm.py install` on top of it.

If CBM is not installed, `install.py install --target PATH --install-cbm` downloads the pinned v0.13.0 release (Linux x86_64 or arm64), verifies its SHA-256, installs it to `~/.local/bin` and adds a `.mcp.json` entry when the target has none, with a cache per repository and the web UI off. [Index a repository](docs/cbm-installation.md#index-before-use) before expecting graph results. See [what it does and does not do](docs/cbm-installation.md#optional-pinned-download-with-the-installer).

[CBM setup](docs/cbm-installation.md) · [Integration](docs/codebase-memory-mcp.md). Register the server in Claude Code; index only authorised projects. Use host inheritance (default) or `--all-mcp-tools` with the verified server name for explicit query selection. Neither registers nor starts CBM. Explicit CBM selection does not change Task-Clerk backend selection or skill access.

### Managed knowledge (OKF)

```bash
python3 -B "$TM/scripts/knowledge.py" status --harness "$HARNESS" --json
python3 -B "$INSTALLER" install --target "$HARNESS" --knowledge --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --knowledge
```

Experimental, opt-in, parent-managed. Requires global and harness enablement, consistent registry and local PyYAML/ruamel.yaml. Follow [knowledge setup](docs/knowledge-operations.md) first if not ready. `--no-knowledge` removes owned references, not stored knowledge.

### Recorder and observability

Fresh recorder: opt in to basic local capture.

```bash
RECORDER="$TM/scripts/recorder.py"
python3 -B "$RECORDER" --project "$HARNESS" status
python3 -B "$RECORDER" --project "$HARNESS" enable --mode basic --root-mode basic --agents all
python3 -B "$RECORDER" --project "$HARNESS" logging status
python3 -B "$RECORDER" --project "$HARNESS" health
```

Off by default. Inspect existing overrides and export policy before reconfiguring. Basic captures sensitive prompts/reports; full can include tool data/transcripts. Local storage is unencrypted. OTLP requires explicit approval. [Recorder](docs/recorder.md) · [Observability](docs/observability.md).

## Upgrading and removal

Upgrade an earlier installation in place using the new installer; no agent uninstall required. Running `install` over an older installation upgrades it first and then carries on with the flags you gave, including `--install-cbm` and the `taskmaster` set-up. The upgrade checks the installed files against the checksums in the installation's own manifest, so it detects accidental edits only. An edited or missing managed file is named and nothing changes. Close active sessions and review the [upgrade guide](docs/user-guide.md#in-place-upgrade-preferred). From an extracted owning successor package, set `NEW` to its absolute root and `HARNESS` to the existing harness. Choose a new private recovery directory outside both trees:

```bash
mkdir -p -m 700 "$HOME/.local/state/tokenmiser-upgrades"
BACKUP="$HOME/.local/state/tokenmiser-upgrades/$(date -u +%Y%m%dT%H%M%SZ)"
python3 -B "$NEW/scripts/install.py" install --target "$HARNESS" --backup-dir "$BACKUP" --dry-run
python3 -B "$NEW/scripts/install.py" install --target "$HARNESS" --backup-dir "$BACKUP"
python3 -B "$NEW/scripts/install.py" check --target "$HARNESS"
```

`--backup-dir` is optional unless the installation's AGENTS.md block differs from this release's; without it no backup is made and the upgrade cannot be undone with `rollback`. `check --no-taskmaster --no-git-workflow` checks TokenMiser's files only. `upgrade` performs the same upgrade without the `taskmaster` step, and alone accepts `--ignore-hashes` (which needs `--backup-dir` and overwrites edited managed files) or replaces a newer installation. Other actions refuse an older installation and print the command to run. A bundle restores only with the release that wrote it, and rollback refuses it if a recorded file, such as `AGENTS.md`, was edited afterwards. Block-based installations of 1.0.1 and 1.1.0 have no AGENTS.md anchor and cannot be upgraded in place by this release. Retain previous source until verification passes, and keep recorder paths, CBM and knowledge state intact. Unsupported or modified installations require reconciliation or original owning-installer removal, not adoption. See [lifecycle and recovery](docs/user-guide.md#clean-replacement-and-recovery).

## Documentation and validation

- Operator: [setup runbook](docs/operator-setup.md), [troubleshooting](docs/troubleshooting.md).
- Planning and tasks: [task workflow](docs/task-workflow.md), with [Coordinator](docs/coordinator.md), [Create-Plan](docs/create-plan.md) and [Build-Plan](docs/build-plan.md).
- Maintainer: [agent entry point](agent-start-here.md), [maintenance](docs/maintenance.md), [documentation map](docs/README.md).
- Assurance: [security model](docs/security-model.md), [runtime validation](docs/runtime-validation.md), [capability validation](docs/capability-validation.md), [offline evaluation](evals/README.md), [limitations](docs/limitations.md).
- Release history: [changelog](CHANGELOG.md), [design contracts](docs/specifications/README.md).

Not a router, task backend, proxy or sandbox. Host permissions remain authoritative. Offline tests do not establish live agent compliance, CBM/OTLP interoperability, full knowledge acceptance or token/cost savings.

