# TokenMiser v1.5.6 Final

TokenMiser installs project-local Claude Code specialists for bounded discovery, engineering, independent testing and review, documentation, and lossless task administration. It complements an existing orchestrator; it is not a router, task system, model proxy or security sandbox. This release adds [evidence-preserving retrieval](references/retrieval.md) and offline CBM evaluation, retaining the v1.5.5 documentation layout and specialist permissions. Final is not live-validated; installer ownership is version- and rendered-byte-specific.

## Specialist architecture

| Selectable group | Definitions and requested model/effort | Responsibility |
|---|---|---|
| `investigator` | Investigator — Haiku 5.5 High | [Read-only source discovery](docs/investigator.md) |
| `engineer` | Engineer — Sonnet 5.5 High; Engineer-Advanced — Opus 5.5 High | [Scoped implementation](docs/engineering.md); [advanced tier](docs/engineer-advanced.md) |
| `diagnostics` | Diagnostics — Sonnet 5.5 High; Diagnostics-Advanced — Opus 5.5 High | [Independent executable validation](docs/diagnostics.md); [advanced tier](docs/diagnostics-advanced.md) |
| `reviewer` | Reviewer — Sonnet 5.5 High; Reviewer-Advanced — Opus 5.5 High | [Independent read-only verification](docs/reviewer.md); [advanced tier](docs/reviewer-advanced.md) |
| `documentarian` | Documentarian — Haiku 5.5 High | [Approved documentation edits](docs/documentarian.md) |
| `task-clerk` | Task-Clerk — Haiku 5.5 Medium | [Lossless task retrieval/extraction and authorised administration](docs/task-clerk.md) |

The parent owns assignment scope, advanced-tier approval, independent acceptance and risk decisions. Use Reviewer for independent verification, Diagnostics for executable checks and Investigator for factual discovery; missing specialists do not waive mandatory gates. See [routing](docs/specialist-routing.md) and [security boundaries](docs/security-model.md). All nine definitions inherit host skills and MCP by default; direct native exclusions and instructions are not hard containment.

## Install and manage

Linux, Python 3.9+ and an existing authorised harness are required. The installer is stdlib-only; Claude availability, effective models and tools require separate verification. Extract the package into an authorised directory. For chat management, use the discovered skill directory: `.agents/skills/tokenmiser` with the supported shared alias, or `.claude/skills/tokenmiser` in a physical Claude-only harness. The following example assumes the shared layout; adjust `INSTALLER` to the actual extracted path.

```bash
HARNESS="$(pwd -P)"  # run from the actual harness root
INSTALLER="$HARNESS/.agents/skills/tokenmiser/scripts/install.py"
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all
python3 -B "$INSTALLER" check --target "$HARNESS"
```

Fresh default delegation destination is `.claude/rules/tokenmiser-delegation.md`; choose `--update-agents-md` only when the harness loads the shared rule. Review the dry run before applying. Restart and inspect actual loaded definitions. See [user guide](docs/user-guide.md) for CLI, selection, ownership and clean replacement; [setup runbook](docs/operator-setup.md) for shared aliases, knowledge and indexing. `/tokenmiser` is explicit management in a loaded skill; [command mapping](docs/management.md).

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


Explicit `install --agents` replaces the desired set; `add` is additive and `remove` is dependency-aware. Omission retains an existing selection or defaults to all. Do not overwrite an installed different release; use the unchanged owning installer and, if enabled, owning recorder to remove owned state/hooks first. v1.5.6 refuses v1.5.5 and earlier manifests; use the actual previous owning installer. Retain the original release and follow clean replacement; do not edit the manifest or treat source replacement as an upgrade. See [replacement procedure](docs/user-guide.md#clean-replacement-and-recovery).

## Optional subsystems

| Capability | Start here |
|---|---|
| [Codebase Memory MCP](docs/codebase-memory-mcp.md) | [Install](docs/cbm-installation.md); trusted host default when enabled, external or opt-in hardened integration |
| Managed OKF knowledge (experimental, opt-in) | [Operations](docs/knowledge-operations.md), [architecture](docs/knowledge-architecture.md); managed content requires local PyYAML and ruamel.yaml |
| Recorder and observability (off by default) | [Recorder](docs/recorder.md), [observability](docs/observability.md); local observations and explicitly approved optional OTLP export |
| Offline evaluation | [Evaluation bridge](evals/README.md), [quality and cost](docs/evaluation.md); not live-model certification |

## Documentation

- Operator: [user guide](docs/user-guide.md), [setup](docs/operator-setup.md), [troubleshooting](docs/troubleshooting.md).
- Maintainer: [agent entry point](agent-start-here.md), [maintenance](docs/maintenance.md), [documentation map](docs/README.md).
- Security and acceptance: [security model](docs/security-model.md), [runtime validation](docs/runtime-validation.md), [limitations](docs/limitations.md).
- Original design requirements: [contract register](docs/specifications/README.md), only when assessing the relevant requirement; not routine context.

Native Claude, CBM/systemd and genuine OTLP interoperability, empirical quality/cost and complete experimental knowledge acceptance require separate evidence. See [limitations](docs/limitations.md) and [changelog](CHANGELOG.md). Static checks and cooperative agent instructions are not runtime enforcement.
