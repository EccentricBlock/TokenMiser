# User guide — TokenMiser

[Home](../README.md) · [Maintenance](maintenance.md) · [Troubleshooting](troubleshooting.md)

TokenMiser adds named specialist agents to your existing harness. It does not replace your primary agent, orchestrator, unit-of-work agents, Beads, model configuration, or runtime. It is intended for a Linux Claude Code host; Windows clients connected through Remote SSH can use the Linux host installer. Native Windows is not supported by the POSIX filesystem operations and lock. Python 3.9+ is required. The installer is standard-library-only; optional managed OKF content operations require local PyYAML and ruamel.yaml. A sufficiently recent Claude Code client/provider must expose the named models and configured tools. The installer neither calls Claude nor verifies its availability; use [live acceptance](runtime-validation.md).

## First installation

Extract the intended versioned TokenMiser ZIP into a staging location and inspect the files. If installing the installer itself as a project skill, copy the extracted `tokenmiser/` directory to `.agents/skills/tokenmiser/` in a shared harness (or `.claude/skills/tokenmiser/` in a physical Claude-only harness). Do not overwrite a directory of the same name without reviewing its contents. The install script may instead live anywhere outside the harness; it uses the script's own template directory and the explicit target (cwd default outside source/provider directories; prefer explicit `--target`), not the installer's location. Ordinary agent installation requires no `pip install`, network or sudo. If opting into managed knowledge, use the interpreter with its required local dependencies.

```bash
cd ~/Work/projects/harness
HARNESS="$(pwd -P)"
INSTALLER="$HARNESS/.agents/skills/tokenmiser/scripts/install.py"
python3 -B "$INSTALLER" --version
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --claude-rule --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents all --claude-rule
python3 -B "$INSTALLER" check --target "$HARNESS"
```

`--update-agents-md` is opt-in: it appends a marked block to a physical root `AGENTS.md` (creates it if absent). Claude Code does not automatically load every provider's `AGENTS.md`; check `/memory` and real nested agent behaviour. If your harness does not load it, prefer `--claude-rule` (default on a fresh installation). Do not duplicate the managed instructions in both locations; no automatic import or `CLAUDE.md` edits. Restart the session. `/agents` and `/tasks` show configured/active agents; `/mcp` checks server registration. The `/tokenmiser install ...` skill is explicit user invocation and should preview then apply only on authorisation. A folder outside skill discovery must be invoked by script, not slash command.

## Agent selection and installation dependencies

| Group | Definition(s) | Automatically added groups |
| --- | --- | --- |
| investigator | Investigator | None |
| engineer | Engineer, Engineer-Advanced | Investigator, Diagnostics |
| diagnostics | Diagnostics, Diagnostics-Advanced | Investigator |
| reviewer | Reviewer, Reviewer-Advanced | Investigator |
| documentarian | Documentarian | Investigator |
| task-clerk | Task Clerk | None |

`--agents all` or no selection on a fresh harness installs nine definitions. `--agents reviewer documentarian` installs Investigator, both Reviewer tiers and Documentarian. Re-running without selection retains the dependency-closed current set. Selection is the entire desired set, not additive; e.g. `--agents reviewer` after a full install removes owned unchanged Engineer tiers, Diagnostics tiers, Documentarian and Task Clerk. An unavailable agent never waives mandatory review/testing policy. Always preview narrowing. Individual advanced tiers cannot be installed separately; their selection remains parent-controlled at runtime.

## Natural-language management

Use `/tokenmiser` in a loaded Claude Code session; see [management guide](management.md) for examples and the exact command mapping. Single-agent installation is additive. Repository collection discovery is read-only; explicitly approve the discovered paths before registration or indexing. Host CBM provisioning is separately authorised, with trusted native integration by default and strict certification only in opt-in hardened mode. Delegate task retrieval/extraction to the installed Task Clerk; use [Task Clerk](task-clerk.md) for its lossless handback and tool configuration. The default inherits all host MCP and skills. Optional `--native-only` switches to explicit mode without CBM, retaining any explicitly configured task tools; `--no-task-tools` clears those.

## CLI reference

All operations accept `--target PATH` (an existing authorised harness directory; default cwd only outside source/provider directories). An implicit cwd inside the source package or `.agents`/`.claude` is refused; new installs into the source package are also refused even with explicit target. Always pass the harness root when invoking from a skill. Changes through shared aliases warn about physical directories and possible separate Git repositories/submodules. See [operator setup](operator-setup.md). Filesystem root, home itself and a symlink target are refused. The supported linked layout requires physical `.claude` and `.agents` parents, with exact relative or absolute aliases for agents and skills. No arbitrary/chained/broken links or links to managed files. A physical root `AGENTS.md` is required if present for conflict inspection; linked/shared instruction documents must be resolved separately by the operator. The installer does not discover global or plugin definitions; inspect actual loaded names with `/agents`.

| Operation or option | Meaning |
| --- | --- |
| `list` | Report manifest-owned selection, dependencies, logical/physical owned-file paths and expected hashes; not observed file integrity or live verification |
| `add --agents NAME ...` | Add groups and dependencies without removing others |
| `remove --agents NAME ...` | Remove groups; reject required dependency or last group removal |
| `--inherit-mcp` | Restore default host tool inheritance (all agents) |
| `--task-tools NAME ...` / `--no-task-tools` | Switch to optional explicit mode; set/clear exact Task Clerk MCP names |
| `install` | Create or reconcile same-version owned state; omitted action defaults to install |
| `install --dry-run` | Print exact file actions and resolved selection without writing |
| `check` | Static integrity/desired-state comparison; optional install configuration flags select expected state |
| `uninstall --dry-run` / `uninstall` | Preview/remove unchanged owned files and marked block; leave unrelated files/settings and empty directories |
| `permissions` | Print a JSON permission fragment; does not grant it |
| `--agents NAME ...` | Install/check desired capability groups or `all` alone |
| `--update-agents-md` / `--claude-rule` | Mutually exclusive delegation locations; omission retains installed location |
| `--mcp-server NAME` | Exact existing simple MCP registration name |
| `--mcp-tools NAME ...` | Explicit subset of fixed query tools, no repeats |
| `--native-only` | Select explicit mode without CBM; retains configured task tools |
| `--all-mcp-tools` | Select optional 13 CBM query names; verify server support first |
| `--max-turns N` / `--unlimited-turns` | Set Investigator cap (1–100) or omit it; fresh default no cap |
| `--version` / `--help` | Display release and CLI reference |

Inheritance/subset/native/all options are mutually exclusive. `permissions` accepts server/query overrides, not selection/turn/rule/dry-run flags. `uninstall` accepts target and dry-run only. `check` is already read-only. Exit 0 means successful operation/static exact match; check exit 1 means pending/missing state; exit 2 means invalid input/conflict/error; interrupt exit 130. A dry-run is not a guarantee that later application will succeed if files change. Never use a modified manifest to force a change.

## Managed layout

```text
harness/
├── AGENTS.md                         # optional managed block; existing content retained
├── .agents/agents/                   # if using the exact supported alias
├── .agents/skills/tokenmiser/         # installer source, placed by operator
└── .claude/
    ├── agents/                       # physical or supported alias; nine names on full install
    ├── skills/                       # physical or supported alias
    │   ├── investigate/SKILL.md
    │   └── investigate-codebase/SKILL.md
    ├── rules/tokenmiser-delegation.md # only if not using AGENTS.md
    ├── tokenmiser/
    │   ├── corpus.py
    │   └── verify_evidence.py
    └── tokenmiser-install.json
```

Installer source and existing unit-of-work agents are not managed outputs. No global configuration, `.mcp.json`, settings, hook changes, project index creation, dependencies, or Beads state changes. The manifest binds layout, role closure, inheritance mode, optional selected query tools, cap and file hashes to this release; it is not a cryptographic trust anchor. Retain the unmodified release installer to uninstall it. For another version, uninstall using its exact release first, then clean-install the new one with reviewed desired configuration. There is no in-place migration. Back up unrelated and modified files; the installer deliberately refuses drift rather than adopting it.

## MCP and LSP

Inspect `claude mcp list` and `/mcp`; ensure server is trusted, indexes are correct and server-side authorisation covers only intended projects. See [MCP guide](codebase-memory-mcp.md). All agents inherit host-available MCP tools and invoke skills on demand. Targeted queries avoid delegation overhead; optional explicit selection remains available. See [extension policy](extensions.md). `permissions` prints a fragment for explicit review; merge only authorised entries with existing settings, do not replace deny/ask policies. Approvals are session-wide and not revoked by uninstall. LSP is optional and language-specific, requires a configured active server and correct checkout. Fallback to native source search; no auto-installation.

## Routine usage examples

Use the existing main agent with an explicit named delegation and objective. [Specialist routing](specialist-routing.md) distinguishes independent verification from executable checks, factual discovery and routine local validation. Do not substitute generic agents for the responsible specialist. The following prompts are templates, not commands executed by this documentation:

- Investigator: `/investigate Trace all authorisation call paths in repos/demo, targeted coverage, include exact code ranges, counterevidence and trust boundaries.` For exhaustive KB reviews supply exact authorised roots, suffixes, exclusions and stable inventory; see [large-file investigation](investigator.md) and [corpus planner](corpus-planner.md).
- Engineer: `Use Engineer to implement the approved validation change in the specified checkout. Write only the assigned paths. Preserve the security invariant and run the approved tests.` Provide original requirements, exclusive ownership and baseline; Engineer delegates independent testing for substantive changes.
- Diagnostics: `Use Diagnostics to independently test the approved tenant isolation and conservation requirements. Only modify tests/..., run the listed local test commands; report product defects separately.` If unresolved, requester decides whether Diagnostics-Advanced is warranted.
- Reviewer: `Use Reviewer against the original requirement IDs, verified complete diff including untracked files, current source and actual test results; report blocking findings and limitations.` No shell or writes; only direct bounded Investigator discovery, with parent fallback. Parent supplies further evidence. Use Reviewer-Advanced only for authorised high-risk/model-limited work.
- Documentarian: `Use Documentarian to update docs/usage.md from approved changes; keep normative requirements and executable sections unchanged, provide source references and unrun checks.` No shell or direct delegation. Parent validates links, executable examples and rendering.

## Handoff, review and incident handling

A good handoff is self-contained, proportionate and scoped: objective, measurable acceptance criteria, authorised roots/baseline, explicit read/write/command scope, existing changes/ownership, relevant source/LSP evidence, dependencies, business/security rules and invariants, expected outputs and validation. Never assume inherited conversation. Unknown facts are unknown, not guesses. Parent retains independent acceptance and verifies actual diffs/tests; a successful sub-agent result is not approval. Keep assignments independent and avoid overlapping edits. For broad or exhaustive investigations partition into bounded file/line ranges, reconcile findings and verify actual tool trace coverage, not just the model's ledger. For failures, distinguish product/test faults from runtime, delegation, permission, environment, or requirement faults. Record minimal redacted reproduction and raise material recovered or unresolved incidents per [incident guidance](agent-diagnostics.md). Parent authorises persistence; no automatic issue tracking or telemetry.

## Clean replacement and recovery

A new installer version is a different ownership identity, even if rendered hashes match. v1.5.6 refuses v1.5.5 and earlier manifests. Use the actual v1.5.5 owning installer for replacement. The owning release must also match the exact rendered hashes: the v1.5.6 RC1 and Final installers are not interchangeable. No direct manifest edits, force, adoption or migration.

**Preflight:** stop active sessions and the recorder exporter. Keep immutable copies of the original source and new archive outside the target. Use the actual owning paths, original interpreter/environment and authorised physical harness. Back up relevant files, aliases, settings, recorder configuration and private state; keep the backup outside the harness. Record pre-existing edits and check ownership before touching source. `list` is an inventory, not integrity verification. Record the verified manifest's `roles`, `config`, `schema` and `layout` before uninstall; `list` does not include all configuration fields. Preserve unrelated files and separate Git repositories.

```bash
# Set OLD, NEW and HARNESS to the actual absolute paths (OLD/NEW are package roots).
python3 -B "$OLD/scripts/install.py" --version
python3 -B "$OLD/scripts/install.py" list --target "$HARNESS"
python3 -B "$OLD/scripts/install.py" check --target "$HARNESS"
python3 -B "$NEW/scripts/install.py" --version
python3 -B "$OLD/scripts/recorder.py" --project "$HARNESS" status
```

If the recorder is enabled or a hook transition is pending, follow the [recorder lifecycle](recorder.md) using its owning source and environment. Stop the worker before disabling, retain private configuration and corpus, and confirm hooks are removed; an `off` status alone is not proof that no stale hooks exist. If ownership is uncertain, stop. The installer never manages recorder hooks.

```bash
# Only after successful original check and approved recorder handling:
python3 -B "$OLD/scripts/install.py" uninstall --target "$HARNESS" --dry-run
# Review the complete removal plan; apply only on approval:
python3 -B "$OLD/scripts/install.py" uninstall --target "$HARNESS"
```

Keep the original source available. If the management skill is installed in a discovered skill directory, replace that source separately after checking for local changes and path/alias ownership. Do not overwrite unrelated content. Reconstruct the intended configuration from the saved manifest, rather than relying on fresh defaults:

| Saved field | New install arguments |
|---|---|
| `roles` | `--agents` followed by saved group names |
| `schema` | 3: `--update-agents-md`; 2: `--claude-rule` |
| `config.server` | `--mcp-server NAME` |
| `config.turns` | `--max-turns N` or `--unlimited-turns` when null |
| `config.inherit_mcp` | true: `--inherit-mcp`; false/absent: explicit profile below |
| `config.tools` (explicit profile) | `--native-only` for empty; `--mcp-tools NAME ...` for nonempty |
| `config.task_tools` | `--task-tools NAME ...` only for saved nonempty exact tools in explicit mode with Task Clerk selected |
| `config.knowledge` | `--knowledge` if true and prerequisites still met; otherwise `--no-knowledge` |

For inherited MCP, saved exact query names are dormant; preserve the intended effective inherited profile, and record any intentional change in dormant settings. Do not combine inherited access with explicit task tools. Review actual tool permissions, not only their names. If configuration cannot be reconstructed or knowledge prerequisites fail, stop and resolve; do not broaden defaults to make install succeed.

Example for a deliberately chosen full selection, inherited MCP, default rule destination, unlimited Investigator and knowledge disabled (not a universal upgrade command):

```bash
python3 -B "$NEW/scripts/install.py" install --target "$HARNESS" --agents all --inherit-mcp --claude-rule --unlimited-turns --no-knowledge --dry-run
# Apply the exact reviewed configuration without --dry-run:
python3 -B "$NEW/scripts/install.py" install --target "$HARNESS" --agents all --inherit-mcp --claude-rule --unlimited-turns --no-knowledge
python3 -B "$NEW/scripts/install.py" check --target "$HARNESS"
python3 -B "$NEW/scripts/install.py" list --target "$HARNESS"
```

If source was copied to a different final skill path, use that final package root for `NEW`, especially before re-enabling recorder hooks. Compare roles, configuration, physical paths and expected hashes against the intended selection; restart and inspect the actual loaded agents and policy. Re-enable recorder only if previously enabled and explicitly approved. Pass its saved `--mode` explicitly (a disabled recorder otherwise defaults to `basic`); preserve and review root/agent capture overrides, tool/transcript policy, storage and export configuration. Resume the exporter separately only on approval. Do not detach CBM, recreate knowledge, delete graphs or migrate subsystem data merely to replace agents.

If any step fails, stop and preserve evidence. Restore the prior installation with its exact source and saved configuration only after removing any newly owned state with its own installer; do not overwrite a partial or conflicting installation. See [troubleshooting](troubleshooting.md). Do not restore backups over new corpus data without separately preserving it.

## Uninstall and recovery

From the same harness with the same release source:

```bash
python3 -B "$INSTALLER" uninstall --target "$HARNESS" --dry-run
python3 -B "$INSTALLER" uninstall --target "$HARNESS"
```

This does not remove the installer skill itself, existing permissions or indexes. Restart Claude Code and inspect active definitions. For modified managed state, layout drift, interrupted writes or foreign ownership, follow [troubleshooting](troubleshooting.md); do not delete the manifest or use recursive removal. Empty managed parent directories may remain. No in-place upgrade support.

## Optional host CBM integration

Use the separate [CBM installation guide](cbm-installation.md); normal project installation never changes host configuration. Native acceptance is not yet complete. Preserve existing version and cache, no takeover or automatic upgrade.

## Managed delegation anchor (v1.1.1)

The generated delegation section contains the searchable comment `<!-- TOKENMISER — AGENT DELEGATION -->`. The shared `AGENTS.md` block also has the existing `tokenmiser:begin` and `tokenmiser:end` delimiters. Both destinations use the same anchor. Do not add these comments manually; the installer writes them. An orphaned marker/anchor or verbatim current-release rule is refused; ordinary custom delegation and review policies are preserved. Ownership still requires the exact release manifest and rendered bytes. Review semantic policy overlaps separately.

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).
