# Maintenance and release engineering

[Agent entry point](../agent-start-here.md) · [Home](../README.md) · [current limitations and evidence policy](limitations.md)

## Source map

| Location | Responsibility |
| --- | --- |
| `scripts/install.py` | Current-release product/version, dependency closure, rendering, layout checks, manifest validation, plan/apply/rollback, CLI |
| `scripts/taskmaster_setup.py` | The Task-Clerk group's `taskmaster` step: the pinned `bd` and Dolt releases (versions, sizes and SHA-256) offered when not on PATH, the `[Y]/n` question (asked by `install.py` through `offer` before anything is written), submodule clone, skill copy and its ownership record, and taskmaster's own installer; loaded by `install.py` for the actions that run that step. After a download it runs that tool's own command to turn its usage metrics off (`METRICS`). To move a `bd` or Dolt pin, repeat the [metrics observations](operator-setup.md#usage-metrics-of-bd-and-dolt), take the digests from the GitHub asset digests (and beads' `checksums.txt`), hash the extracted executables, check their library requirements and repeat the check recorded in [operator setup](operator-setup.md#bd-and-dolt) |
| `scripts/git_workflow_setup.py` | The `git-workflows` skill step of `install`, `check` and `uninstall`, from the `skills/git-workflow` submodule; runs nothing from it |
| `scripts/skill_setup.py` | Shared by the two steps above: submodule clone, skill copy, ownership record, removal and check |
| `templates/investigator.md` | Read-only source/KB investigation, exact evidence and coverage |
| `templates/engineer.md` | Secure scoped implementation, handoff, tests and acceptance |
| `templates/diagnostics.md` | Shared Sonnet/Opus independent test engineering and escalation contract |
| `templates/reviewer.md` | Shared Sonnet/Opus read-only review contract |
| `templates/documentarian.md` | Evidence-backed documentation, protected sections and delivery vs validation |
| `templates/task-clerk.md` | Haiku Medium lossless task retrieval/extraction and explicitly authorised administration, including single-ticket create and single dependency edges |
| `templates/coordinator.md`, `templates/create-plan.md`, `templates/build-plan.md` | `tasks` group contracts (Opus 5.6): stage and area dispatch, plan writing, and plan normalise/preview/create |
| `templates/plan_tool.py` | Standard-library plan `check`, `digest`, `emit` and `init`; no network, no other program; rendered as `.claude/tokenmiser/plan_tool.py` |
| `skills/tokenmiser-tasks/` | Main-thread workflow skill and its three references; rendered only with the `tasks` group, from the skills directory rather than `templates/` |
| `SKILL.md`, `references/` | Explicit chat management and progressive command references |
| `scripts/cbm.py` | Public CBM dispatch and retained hardened control plane |
| `scripts/cbm_setup.py` | `install.py --install-cbm`: the pinned CBM version, sizes and SHA-256, the download, binary publication, the `.mcp.json` entry, the `.codebase-memory` set-up files and the web UI setting; loaded by `install.py` for that option. Its download, checksum and publication code (`install_release`, with `extract_binary` from `scripts/cbm.py`) also installs `bd` and Dolt for `scripts/taskmaster_setup.py`, which loads it. To move the pin, take the digests from both the GitHub asset digests and `checksums.txt`, hash the extracted executables, and recheck the entry, the web UI setting, the start-up limits and the socket path limit against the new release ([last observations](runtime-validation.md#2026-12-31-cbm-0130-observations---install-cbm)) |
| `scripts/cbm_trusted.py` | Trusted/external native integration, advisory inventory, client merge, startup and staged transition |
| `templates/delegation.md` | Shared role routing (including unavailable-role map), handoff and incident policy |
| `templates/runtime-skill.md` | Both explicit investigation commands |
| `templates/corpus.py`, `templates/verify_evidence.py` | Optional installed parent utilities (no extra agent tools) |
| `scripts/recorder.py` | Optional hook lifecycle, v1 corpus compatibility, feedback and export |
| `scripts/observability.py` | v2 event journal, policy, graph, session export and retention |
| `scripts/observability_otlp.py` | Optional OTLP/HTTP projection, transactional outbox and exporter |
| `evals/recorded.py` | Offline observation inventory and independent rubric aggregation |
| `tests/test_*.py` | Offline active-release regression tests; fixtures and independent oracles. The `tasks` group: `test_plan_tool.py` (helper, with `tests/fixtures/plan-tool/`), `test_tasks_group.py` and `test_tasks_group_independent.py` (selection, rendering, upgrade and rollback over all 127 selections) |
| `docs/` | User guide, individual architectures, security, evaluation, troubleshooting and live acceptance |

`VERSION` and exact rendered hashes identify ownership. Do not mutate distributed releases in place. Normal operations are current-only; `upgrade`, and `install` over an older release, accept earlier installations and verify them only against their own manifest checksums (see [upgrade verification](user-guide.md#in-place-upgrade-preferred)). No earlier release's code or files are shipped. The configuration rules for earlier releases are keyed by the manifest's version string, in `migrate` in `scripts/upgrade.py`.

## Documentation with code

A documentation change ships in the same commit as the source change it describes. The table maps each source area to the documents it affects. Check every row that matches a changed file, and update the tables and sentences that `tests/test_documentation_sync.py` reads (each carries the comment `<!-- A test reads this table: tests/test_documentation_sync.py -->`, or the sentence it quotes).

| Source (relative to the package) | Documents the change affects |
| --- | --- |
| `scripts/install.py` (selection, rendering, ownership, CLI, native tools, models) | `README.md` (selection and model tables), the model and effort statements on each role page, `docs/user-guide.md`, `docs/operator-setup.md`, `docs/extensions.md` (native table), `docs/specialist-routing.md` (spawn matrix), `docs/security-model.md`, `CHANGELOG.md` |
| `scripts/taskmaster_setup.py` | `docs/operator-setup.md` (what the installer sets up), `docs/security-model.md` (taskmaster set-up), `docs/troubleshooting.md`, `docs/task-clerk.md`, `README.md`, `references/agent-management.md`, `CHANGELOG.md` |
| `scripts/git_workflow_setup.py`, `scripts/skill_setup.py` | `docs/operator-setup.md` (the git-workflows skill, and what the installer sets up), `docs/security-model.md`, `docs/troubleshooting.md`, `docs/user-guide.md`, `README.md`, `references/agent-management.md`, `CHANGELOG.md` |
| `scripts/upgrade.py` | `docs/user-guide.md` (upgrade and configuration rules), `README.md` (upgrading), `docs/security-model.md` (upgrade verification), `docs/troubleshooting.md`, `CHANGELOG.md` |
| `templates/investigator.md`, `templates/engineer.md`, `templates/diagnostics.md`, `templates/reviewer.md` | The role page of each tier: `docs/investigator.md`, `docs/engineering.md`, `docs/engineer-advanced.md`, `docs/diagnostics.md`, `docs/diagnostics-advanced.md`, `docs/reviewer.md`, `docs/reviewer-advanced.md`; `README.md` when a name, model or effort changes; `docs/specialist-routing.md` (spawn table) when a spawn right changes |
| `templates/documentarian.md` | `docs/documentarian.md`, `docs/security-model.md` |
| `templates/task-clerk.md` | `docs/task-clerk.md`, `docs/security-model.md`, `docs/extensions.md`, `references/agent-management.md` |
| `templates/coordinator.md`, `templates/create-plan.md`, `templates/build-plan.md` | `docs/coordinator.md`, `docs/create-plan.md`, `docs/build-plan.md`, `docs/task-workflow.md`, `docs/security-model.md`, `docs/limitations.md` |
| `templates/plan_tool.py` | `docs/create-plan.md` (format and limits), `docs/build-plan.md` (batches and encoding), `docs/troubleshooting.md`, `docs/security-model.md`, `docs/limitations.md` |
| `templates/delegation.md` | `docs/specialist-routing.md`, `docs/task-workflow.md` (Task workflow line), `docs/security-model.md`, `docs/user-guide.md` (routine examples) |
| `templates/retrieval.md`, `templates/corpus.py`, `templates/verify_evidence.py`, `templates/runtime-skill.md`, `templates/capability.md` | `references/retrieval.md`, `docs/corpus-planner.md`, `docs/evidence-verification.md`, `docs/investigator.md`, `docs/capability-validation.md`, `docs/user-guide.md` (commands) |
| `skills/tokenmiser-tasks/` | `docs/task-workflow.md`, `docs/create-plan.md`, `docs/build-plan.md`; `SKILL.md` is also checked by the test |
| `skills/tokenmiser-knowledge/`, `schemas/`, `vendor/okf/`, `scripts/knowledge*.py` | `docs/knowledge-architecture.md`, `docs/knowledge-operations.md`, `docs/knowledge-schema.md`, `references/knowledge-management.md` |
| `scripts/recorder.py`, `scripts/observability*.py` | `docs/recorder.md`, `docs/observability.md`, `docs/observability-acceptance.md`, `references/recorder-management.md`, `references/observability-management.md` |
| `scripts/capabilities.py`, `scripts/capability_runtime.py`, `scripts/global_search.py` | `docs/capability-validation.md`, `docs/extensions.md`, `docs/troubleshooting.md` |
| `scripts/readonly_*.py`, `scripts/routing_*.py` | `docs/readonly-shell.md`, `docs/security-model.md`, `docs/limitations.md`, `docs/specialist-routing.md` |
| `scripts/cbm*.py`, `scripts/search_mcp.py`, `scripts/claude_*.py` | `docs/cbm-installation.md`, `docs/cbm-architecture.md`, `docs/cbm-operations.md`, `docs/cbm-security.md`, `docs/cbm-validation.md`, `docs/cbm-project-management.md`, `docs/cbm-compatibility.md`, `docs/codebase-memory-mcp.md`, `docs/evaluation-harness.md`, `references/cbm-management.md`, `references/cbm-installation.md` |
| `evals/run.py`, `evals/harness/` | `docs/evaluation-harness.md`, `docs/runtime-validation.md`, `docs/readonly-shell.md`, `evals/README.md` |
| `evals/harness/delegation_graph.py` (`EDGES`) | `docs/specialist-routing.md` (spawn table and graph), `README.md` (delegation graph), `docs/security-model.md`, and the role page of each agent whose spawn rights it lists |
| `evals/routing.py`, `evals/operation_routing.py`, `evals/recorded.py`, `evals/capability_audit.py`, `evals/cbm_*.py`, `evals/knowledge.py`, `evals/stream_audit.py` | `evals/README.md`, `docs/evaluation.md`, `docs/specialist-routing.md`, `docs/capability-validation.md`, `docs/observability.md` |
| `evals/task-clerk/`, `tests/fixtures/task-clerk/` | `docs/task-clerk-validation.md`, `docs/task-clerk.md` |
| `evals/cbm-pilot/` | `evals/cbm-pilot/README.md`, `docs/cbm-validation.md` |
| `tests/` (test code and fixtures) | This page's test procedure, when a command or a skipped test changes; `docs/runtime-validation.md`, when a fixture's cases change |
| `CHANGELOG.md`, `README.md`, `agent-start-here.md` | Each other: the README counts, and a CHANGELOG entry for every release-visible change |

### Documentation sync test

`tests/test_documentation_sync.py` is a release check. It reads its expected values from the installer and the rendered agent definitions, so a source change that alters them fails until the document is updated. Its mutation cases quote exact wording; a case that reports "no longer holds the text" means its anchor was reworded, so update the test in the same commit rather than restoring old wording silently. Run it with `tests/test_release_documentation.py` (README counts, local links and fences) from `tests/` under `umask 022`:

```bash
(umask 022 && cd tests && python3 -B -m unittest test_documentation_sync test_release_documentation)
```

It proves code facts against the marked tables and the common phrasings only. Free prose about models, spawn rights, counts and versions can still drift, so reviewers check it.

## Installer lifecycle architecture

```mermaid
flowchart TD
    A[Parse explicit action and options] --> B[Validate target and acquire advisory directory lock]
    B --> C[Resolve supported physical layout]
    C --> D[Read exact current-product/version manifest]
    D --> E[Resolve groups and settings, render desired bytes]
    E --> F[Validate ownership, block, collisions and current bytes]
    F --> G[Compute ordered file changes]
    G --> H{Action}
    H -->|Check or preview| I[Report and exit without writing]
    H -->|Install or uninstall| J[Recheck layout and baseline]
    J --> K[Replace or remove each owned file]
    K --> L[Commit manifest last]
    K -->|Error| R[Reverse attempted changes where still safe]
    L --> Z[Verify all planned bytes and layout]
    Z -->|Match| M[Release lock and report]
    Z -->|Mismatch| R
    R --> M
```

`permissions` is read-only and returns a fragment after validating the target, owned configuration and requested subset. `resolve_roles()` returns canonical dependency-closed order. `render()` is deterministic given the release templates, validated configuration and resolved roles; no shell or network calls. `state()` accepts only this product and exact release (another release raises `OtherRelease`, which `install` turns into an upgrade when that release is older), verifies shape, layout and hashes against render; shared block metadata is subsequently validated against exact expected text. `plan()` is read-only; ownership is neither inferred from file name nor adopted from an identical unmanaged file. File reads use bounded regular-file reads with metadata checks. Only exact `.claude/agents` and `.claude/skills` aliases accepted. `apply()` checks baselines and modes, uses temporary files in destination directories, fsyncs file contents, replaces atomically and verifies the entire planned state after application, and records each write/remove intent before calling the filesystem operation. On expected errors or interrupts it walks attempts in reverse: already-original bytes are left alone, exact intended bytes are restored, conflicting bytes are preserved and reported. Restored bytes are rechecked. This covers a write/delete that committed immediately before an exception, not an abrupt process crash. Directory enumeration errors in collision discovery now fail closed. Optional `upgrade --backup-dir` durably records the exact before/after plan, modes and root identity before writes. `rollback` accepts only the recorded old/new states, including after an interrupted application. No automatic recovery, multi-file transaction, arbitrary power-loss repair, ACL/xattr preservation or safety under malicious filesystem races is promised. Root directory `flock` is advisory, nonblocking and Linux-local; other editors and external installers may not cooperate. Keep workspace idle. Do not change these guarantees without updating security model and tests.

## Development

1. Read `agent-start-here.md` and establish authorised checkout and scope. Use a temporary directory for tests, no live configuration changes. Run baseline tests from the extracted package root: `python3 -B -m unittest discover -s tests -v`. Use `-B` to avoid bytecode caches.
2. For prompt/frontmatter changes inspect native tools, model IDs, permissions, delegation rule and relevant worker counterpart. Unrestricted on-demand skill access and inherited MCP selection are intentional; do not change host permissions as a workaround. Keep agent prompts proportional; docs are not preloaded. Verify official current schema and effective client behaviour. Use actual registration names and supported exact queries; verify the experimental global MCP selector or use documented named-server selectors. All advanced role templates are shared to avoid drift.
3. For new agent roles update `ROLES`, `DEPENDENCIES`, `ROLE_FILES`, `FILES`, `render()`, and selection-aware rule prefixes; define exact model/effort/tool set, role boundary and parent escalation. Add every nonempty selection combination to dependency tests, collision/rollback/uninstall tests, named role docs, user CLI and README matrix, synthetic evaluation and live acceptance. Ensure no unconditional instruction points to an uninstalled role; unavailable independent checks must be reported. The `tasks` group is the latest example of this list: `COORDINATOR`, `CREATE_PLAN`, `BUILD_PLAN`, `PLAN_TOOL` and `TASK_SKILL_FILES` in `scripts/install.py`; its `DEPENDENCIES` entry; `NATIVE` tool sets; `PLANNING_ROLES` for the shell rule; the `- Task workflow.` prefix in `delegation_text()`; the planning templates in `RETRIEVAL_TEMPLATES`; the recorder's `AGENTS` (`scripts/recorder.py`) and `SPECIALISTS` (`scripts/observability.py`); and the spawn graphs `EDGES` (`evals/harness/delegation_graph.py`) and `ALLOWED_PARENTS` (`evals/operation_routing.py`). Keep these, the spawn table in [specialist routing](specialist-routing.md#spawn-rights) and the operator and user pages aligned.
4. For installer fixes cover dry-run, normal, repeat, selective and native-only configurations, exact shared aliases, foreign/invalid state, unowned/changed files, links, concurrent changes, partial failure/rollback, `check`, uninstall and shared document preservation. For retrieval changes verify boundary lines, huge lines, encoding, stale hashes, missing files, partial/truncated coverage, contradictory authority and prompt injection. For test oracles test reference plus defective variants and invalid execution; no real assets or live targets.
5. Use authoritative requirement and exact source evidence. Verify source with the optional evidence helper, separate semantic review and trace-derived coverage. Never weaken a test to make a build pass. If a contract legitimately changes, update tests to assert the new behaviour and retain unchanged invariants. Include an independently reviewed diff and actual test evidence. Update documentation and known limitations alongside code. Change predecessor handling only with deliberate configuration mapping, drift/rollback tests and documented compatibility.

## Test procedure

Run these commands from the package root under `umask 022`. In the verified run (Linux, Python 3.14.4), `umask 0007` caused many failures, mostly `group/world writable path refused`. Use a subshell so the session umask is unchanged.

```bash
(umask 022 && python3 -B -m unittest discover -s tests -v)
(umask 022 && python3 -B -m unittest discover -s tests -p 'test_clean_release.py' -v)
(umask 022 && python3 -B -m unittest discover -s tests -p 'test_plan_tool.py' -v)
(umask 022 && python3 -B -m unittest discover -s tests -p 'test_tasks_group*.py' -v)
(umask 022 && python3 -B scripts/install.py --help)
```

Unit tests use temporary fixture harnesses; no Claude client required. The evidence lifecycle tests also require the local Git executable; they initialise only disposable repositories and do not touch user repositories. `tests/diagnostics_oracle.py` executes candidate Python tests in disposable copied fixtures against reference and mutants; `tests/engineer_oracle.py` imports candidate Python. They are **not sandboxes**. Only run inspected tests and code in isolated environments. `tests/documentarian_oracle.py` compares fixed fixture bytes/known wording; it cannot establish general semantic correctness. Run live cases separately using [runtime acceptance](runtime-validation.md), and track quality/cost as in [evaluation](evaluation.md). For YAML parsing use an available trusted parser in development (e.g. PyYAML, optional, not a runtime dependency) on *rendered* definitions in all default/native/subset layouts; verify exact tool list and no unresolved placeholders. A syntactic parse is not Claude runtime validation. Check relative Markdown links and Mermaid diagrams; use trusted renderer in an isolated environment if available; never claim rendering if not executed.

### Lint

Ruff checks Python for likely bugs (its default rules plus bugbear) and for import order. `ruff.toml` holds the settings, the ignored layout and naming rules with their reasons, and the pinned version. It is a check only: do not run `ruff format`. Run it from the package root. `uvx` fetches the pinned version into its own cache, so the first run needs network access, and `--no-cache` keeps a `.ruff_cache` directory out of the tree:

```bash
uvx ruff@0.17.8 check --no-cache .
```

To move to another ruff version, change `required-version` in `ruff.toml` and this command together.

Some imports work only because an earlier import puts a directory on `sys.path`. A `# isort: split` line holds them in that order. Keep those lines, and after any `--fix` that moves imports, check that each changed file still imports on its own: full test discovery can hide a broken order, because other modules have already extended the path.

### Environment

- **Umask.** Use `umask 022` as shown above. Do not run the suite under a group- or world-writable umask such as `0007`.
- **TMPDIR.** Leave `TMPDIR` unset, so the system `/tmp` (sticky bit set) is used, or point it at a directory with mode `0700` whose parent directories are not group- or world-writable (a root-owned sticky directory such as `/tmp` is accepted). In the verified run, `TMPDIR` modes `0770` and `0777` each caused many failures. `mktemp -d` creates a suitable directory. Remove it after the run:

  ```bash
  tmp="$(mktemp -d)"
  (umask 022 && TMPDIR="$tmp" python3 -B -m unittest discover -s tests -v)
  rm -rf -- "$tmp"
  ```

- **`/tmp`.** Keep `/tmp` writable. The socket test in `tests/test_specialist_capability_review.py` creates its socket under `/tmp` because pathname Unix socket paths have a short length limit. A `TMPDIR` path of 117 characters made no difference to the tests that ran; the skipped namespace tests and checkout path length are untested.

### Skipped tests

Some tests need unprivileged Linux user namespaces. Where the host does not allow them (for example, when AppArmor restricts them), these tests are skipped with a reason. A skipped test has not run and must not be reported as passed. Record it as unrun, with its reason. Do not change host security settings to make these tests run.

- `tests/test_guard_v1571.py`: four methods that need a namespace are skipped.
- `tests/test_runtime_harness_audit.py`: the full 12-case offline evaluation is skipped. The other 11 cases still run.
- Three integration classes are skipped in `setUpClass`, so all their tests are skipped: `ComputationIntegration` (`tests/test_computation_v1574.py`), `ArchitectureIntegration` (`tests/test_runtime_harness_completion.py`, which `ComputationIntegration` reuses) and `NamespaceIntegration` (`tests/test_runtime_harness_namespace.py`).

## Release checklist

- All in-scope acceptance criteria mapped to implementation, tests, documentation and remaining gaps. Review actual diff; ensure no unrelated edits, secrets, raw logs, worktrees, bytecode/cache, or generated temporary data. Fixtures are synthetic and intentional; preserve hidden `.gitignore` fixtures. `tests/fixtures/harness/kb/ignored/` is ignored by its own fixture rule, so add files there with `git add -f`.
- Before a version bump, add the outgoing version string to `KNOWN_RELEASES` in `scripts/upgrade.py`. An upgrade from a version that is not listed sets every unrecorded shell profile to `disabled`; a test compares the list with the changelog headings from 1.6 on. If the outgoing release already shipped every change that `UPGRADE_NOTES` announces, add it to `NOTICES_SHIPPED` too (which `KNOWN_RELEASES` includes), so that its upgrades print none of them.
- A note added to `UPGRADE_NOTES` later is also withheld from every version in `NOTICES_SHIPPED`: before adding one, check that each of those releases shipped the change, or narrow the list for that note.
- When a release stops shipping a managed file, add its path to `RETIRED_FILES` in `scripts/install.py`, so that an upgrade may remove it. Do not add files to `KNOWLEDGE_REQUIRED`.
- Change `VERSION` only when authorised, and update release identity consistently (installer `1.6-RC3`, release ID `1.6-RC3`, ownership schema 4; recorder independently `1.5.2`, config schema 1 and session export schema 2). Release candidates can share installer version but have distinct release identities and ownership hashes. Ordinary operations reject previous ownership even when version numbers match. For `upgrade` and `install` over an older release, verify installations of released versions from git history, a manifest that has no agent groups, a manifest of an older shape, the `--ignore-hashes` override with and without the AGENTS.md block, both rule destinations, alias layout, recovery bundles (format 2, with rollback for each verification kind; a bundle restores only with the release that wrote it, so older releases' bundles are not promised to restore), interrupted application and drift refusal. Retain previous archives for unsupported releases and recovery. Explain all migration decisions.
- Documentation sync: `tests/test_documentation_sync.py` and `tests/test_release_documentation.py` pass, and each document named in [Documentation with code](#documentation-with-code) for a changed source file is updated in the same commit.
- Run full regression discovery and record exit status, test identities, count, command and environment in the current release evidence bundle. Historical logs are not current evidence. If interrupted, report that and separately identify checks actually observed. Validate YAML and local link targets where available. Run representative installation and removal against a temporary linked and physical harness. Live runtime checks are separate; document unrun or failed checks.
- Build the archive as `tokenmiser-v<version>.zip`, top-level `tokenmiser/`, with `git archive` from a committed release revision. `git archive` cannot include uncommitted changes and omits untracked files, so first confirm that the revision holds what you mean to ship. Exclude historical templates, installed harness snapshots and original release archives. The private submodule `skills/taskmaster` and `scratchpad/` must never be in an archive. `git archive` holds no file of either submodule, so an archive cannot install the `taskmaster` or `git-workflows` skill: say so with the release (`--no-taskmaster --no-git-workflow`, or a git clone). Without the pathspec exclusions below, `git archive` still writes an empty entry for each submodule:

  ```bash
  TM=/absolute/path/to/tokenmiser
  COMMIT=<committed release revision>
  ARCHIVE=/absolute/path/outside/the/repository/tokenmiser-v<version>.zip
  git -C "$TM" archive --format=zip --prefix=tokenmiser/ -o "$ARCHIVE" "$COMMIT" -- . ':(exclude)skills/taskmaster' ':(exclude)skills/git-workflow' ':(exclude)scratchpad'
  ```

  Verify the built archive's file list. The check exits 0 only when it is readable, no entry lies under `tokenmiser/skills/taskmaster`, `tokenmiser/skills/git-workflow` or `tokenmiser/scratchpad`, and every entry is below `tokenmiser/`. Run it with `-I` because the archive is untrusted data:

  ```bash
  python3 -I -B -c '
  import sys, zipfile
  z = zipfile.ZipFile(sys.argv[1])
  if z.testzip() is not None:
      sys.exit("corrupt archive member")
  names = z.namelist()
  forbidden = ("tokenmiser/skills/taskmaster", "tokenmiser/skills/git-workflow", "tokenmiser/scratchpad")
  bad = [n for n in names if any(n.rstrip("/") == f or n.startswith(f + "/") for f in forbidden)]
  roots = {n.split("/")[0] for n in names}
  print(len(names), "entries; top-level:", sorted(roots))
  if bad or roots != {"tokenmiser"}:
      sys.exit("forbidden or unexpected entries: " + repr(bad))
  ' "$ARCHIVE"
  ```

  Test ZIP integrity, extract into a fresh temporary directory, rerun regression tests from the extracted archive, compare contents with the committed revision, inspect for path traversal or symlinks. Compute SHA-256 of final archive. Publish only with explicit authorisation; return archive and test/limitation summary and proposed commit message. Do not claim checks not run.

## Operational support and future work

Record issues with reproducible redacted evidence and explicit expected behaviour. Review [troubleshooting](troubleshooting.md), [incident guidance](agent-diagnostics.md), [evaluation](evaluation.md). Prioritise actual runtime evidence, permission enforcement, crash recovery and quality/cost measurement over adding speculative prompts. Any future telemetry must minimise sensitive data and require an approved destination; do not silently collect transcripts or mutate Beads. Updates to this source package do not imply automatic updates of installed harnesses.

### Installer and corpus regression focus

Run `python3 -B -m unittest discover -s tests -p test_v101.py -v` for committed-operation failure recovery, collision scan failure, bounded corpus JSON/plan handling, independent baseline binding, cross-file changes and fixture integrity. For acceptance-critical evidence use the separate baseline mode, and keep the operator-captured map outside worker write scope. When changing oracle code, test positive reference behaviour, known defects and attempts that mutate the fixture or test suite; an invalid run is not a killed mutant. Treat test execution as trusted-only, not a sandbox. Update advanced-tier authority and budget in both handoff rules and worker prompts if changing escalation.

## CBM maintenance

Host subsystem files and tests: `scripts/cbm.py`, `cbm_trusted.py`, `cbm_state.py`, `cbm_protocol.py`, `cbm_preflight.py`, `tests/test_cbm.py`, `tests/test_cbm_trusted.py`. See [agent entry point](../agent-start-here.md), [compatibility](cbm-compatibility.md) and [validation](cbm-validation.md). No live host mutations for tests. Hardened native compatibility records require independent evidence; trusted mode does not use them. Keep component version identities distinct (hardened 1.4.0, trusted 1.5.1, recorder 1.5.2); do not silently migrate user data or broaden tool approvals. Explicit transition is limited to unapproved inactive owned staging.

### Hardened CBM regression focus

Review `scripts/cbm.py` state-machine paths `configure`, `start`, `reconcile`, `probe`, `launch`, `publish`, `remove`; `cbm_state.py` journal and `cbm_protocol.py` failed session handling. Reproduce intent interruption, conflicting settings, stale binding, reused-client removal and malformed journals in fixtures. Test read-only planning and exact reviewed query configuration. Keep native compatibility gate and actual acceptance evidence distinct. Update compatibility template when fields change; no migration across installed versions.

The managed delegation markers and duplicate-detection constraints are described in the [user guide](user-guide.md#managed-delegation-anchor-v111). Preserve them and the exact shared-block ownership contract.

## Management and Task Clerk maintenance

Review `tests/test_management_v112.py`, `templates/task-clerk.md` (including its single-ticket and single-dependency paths, which need a brief's named fields and grant), the installer configuration schema and `references/`. `add`/`remove` resolve under the existing lock before planning, never overwrite foreign state. Task tools are separate exact names, only rendered into Task Clerk, no default grant. Tool name syntax validation is not effect classification. Review actual backend tools and runtime permission enforcement. Collection records live in the current-release host manifest; preserve desired/observed separation, approval and physical identity checks. Never introduce automatic indexing on discovery, a fallback between Task Clerk backends (`taskmaster` and Linear) or to any other backend, or automatic migration. Native validation remains separate from trusted installation and mandatory for hardened certification. Keep CLI examples in the references and user guides consistent with argparse and test actual CLI semantics.

For release validation, enumerate every non-empty group selection (127 for seven groups; 63 before the `tasks` group existed), all supported rule destinations and representative native-only, full-CBM and restricted/custom MCP configurations. Parse rendered YAML with a development-only YAML parser (not an installer dependency), verify Task Clerk tool isolation, check relative documentation links and exercise targeted reconciliation with success, failure and changed daemon identity. Check the management skill frontmatter separately. Record actual results.

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

### Recorder and evaluation

Run `python3 -B -m unittest discover -s tests -p "test_recorder*.py" -v` and `python3 -B -m unittest discover -s tests -p test_recorded_eval.py -v`. Validate crash boundaries, sticky conflicts, schema provenance, export redaction and unknown criteria. Read [recorder](recorder.md) and [offline review](../evals/README.md). No live hook/native model acceptance is implied.

Evaluator policy freeze: the current release's tool exclusions in `evals/cbm_utilisation.py` (`FORBIDDEN_V16`, line 99) are computed from the live `NATIVE`, `EXTENSIONS` and `LEGACY_EXTRA` tables imported from `scripts/install.py`, so they follow the live tool table. Earlier policies are frozen literals, and the current spawn table (`SPAWN_V16`) is already a literal. When the next release changes the live tool table, first freeze the 1.6-Beta1 exclusions into literals, as the earlier releases are, so that exports recorded under 1.6-Beta1 keep their scoring.

For observability use the [operator guide](observability.md) and [acceptance matrix](observability-acceptance.md). Keep native client acceptance separate from replay tests.

## Knowledge maintenance
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the experimental subsystem. Existing native and empirical gates remain open. Explicit managed OKF CLI operations use the supplied native checker; several P0/P1 obligations remain blocked. Native syntax or fixture success is not independent acceptance or live model evidence.

## Specialist authority
Engineer selection bundles Engineer-Advanced (explicit approval only, from the parent or a Coordinator within its brief's grant); both Reviewer tiers may request only Investigator discovery and Task-Clerk retrieval directly. Coordinator (with the `tasks` group) commissions workers within its brief's grant, and Create-Plan and Build-Plan request only Investigator and Task-Clerk. Parent retains independent acceptance. Use [explicit upgrade/recovery](user-guide.md#clean-replacement-and-recovery) for earlier installations; use the exact owning installer when the upgrade refuses. Recorder ownership remains separate. See [Engineer](engineering.md).

## Trusted CBM maintenance
Use [current limitations and evidence policy](limitations.md) and the current trusted sections of [installation](cbm-installation.md), [operations](cbm-operations.md) and [validation](cbm-validation.md). Review both dispatch paths, actual native CLI/protocol differences, effective cache/runtime and client scope, unit state, transition file ownership, and recovery after partial native effects. Do not reintroduce permission/approval gates for trusted operations or bypass hardened gates for explicitly selected hardened work. Preserve specialist graph-use restrictions, native caches, knowledge and recorder state.

## Knowledge setup

Use [current limitations and evidence policy](limitations.md), [operations](knowledge-operations.md) and [review and curation](knowledge-review-and-curation.md). The product installer version changes; recorder and CBM component versions and all knowledge schemas remain unchanged. Test explicit source permissions, managed root/ancestor refusals, stable IDs, enabled/disabled harness status, scope revocation, publication retry, terminal versus active journal, and curation separate from acceptance. The user's existing store is not a disposable fixture. Do not delete or regenerate its metadata during release testing.

## Operator setup maintenance

Use the [operator setup runbook](operator-setup.md). Test installer target refusal and explicit target success, alias warnings and manifest inventory, missing CBM guidance, compact output and collision-checked status observation. Preserve trusted CBM component 1.5.1, hardened component 1.4.0 and knowledge schemas. Live harness/index state requires actual host evidence.

## Specialist routing maintenance

Read [specialist routing](specialist-routing.md). Keep role descriptions and the shared policy aligned with self-contained agent bodies and selective installation. Run `python3 -B -m unittest discover -s tests -p test_specialist_routing.py -v`, the installer render matrix and full suite. Preserve recorder capture modes and schemas; do not add hooks or grant permissions to improve routing. The spawn matrix has three sources that must agree: the spawn-rights table and graph in [specialist routing](specialist-routing.md#spawn-rights), the templates' spawn sentences, and the `EDGES` and `ALLOWED_PARENTS` tables named under [development](#development). Resolve any disagreement before release, and do not let the offline scorers stand in for it. The offline scorer must bind labels to the session hash, preserve unknowns, expose unmatched hook observations and count adjudicable requests, and never interpret prompt keywords as gold labels.
