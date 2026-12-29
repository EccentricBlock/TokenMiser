# Specialist shell profiles (v1.6-Beta1)

This is the v1.6-Beta1 distribution; native qualification and remaining specification gates are incomplete. The existing inherited native tool pool, on-demand skills and MCP servers remain independent of shell authority. No positive tool allowlist is introduced by default. Known IDE notebook execution (`mcp__ide__executeCode`) is excluded for read-only roles; the diagnostic tool identities `mcp__ide__getDiagnostics` and `mcp__claude-vscode__getDiagnostics` are not blocked. Other extensions retain their existing trust boundary. VS Code panel deployment smoke is optional, not a separate evaluator.

## Configure

From the actual harness root, after upgrading using the new source's `scripts/install.py`:

```bash
python3 -B .agents/skills/tokenmiser/scripts/install.py shell-profile \
  --target . --role investigator --profile inherited --dry-run
```

Remove `--dry-run` to apply. This explicit profile restores ordinary Bash requests; host permission and role instructions apply, **not OS read-only enforcement**. Restart the entire Claude session/VS Code panel. Investigator, Reviewer, Reviewer-Advanced, Documentarian and Task-Clerk default to `inherited`. Explicit `disabled` or `read-only` selections from older installations are preserved. Investigator and Reviewer tiers may select `read-only` (effective `disabled` until canaries are admitted); guarded Reviewer activation requires the common native canaries plus all three role-specific canaries for each guarded Reviewer tier. Documentarian and Task-Clerk support `disabled` or `inherited` only. Engineer and Diagnostics tiers retain existing Bash; Task-Clerk also inherits Bash for the `taskmaster` command (its default backend) and authorised local read-only computation. With Task-Clerk's profile `disabled`, a `taskmaster` brief is blocked; only a `BACKEND: linear` brief or supplied-data extraction can proceed. No host permission escalation. Check `scripts/capabilities.py status --target .` and the owning installer `check`; static configuration is not runtime proof.

## Bounded helper

The guarded wrapper only accepts canonical shell quoting and its exact absolute path:

```bash
/usr/bin/python3 -I /absolute/tokenmiser/scripts/readonly_shell.py --root source search --literal operator --path repos
/usr/bin/python3 -I /absolute/tokenmiser/scripts/readonly_shell.py --root source files --path repos --glob '*.rs'
/usr/bin/python3 -I /absolute/tokenmiser/scripts/readonly_shell.py --root source read --path repos/example/src/lib.rs --start 1 --end 40
/usr/bin/python3 -I /absolute/tokenmiser/scripts/readonly_shell.py --root source git-diff --repo repos/example --path src/lib.rs
```

Eight operations: files, search, read, stat, git-status, git-diff, git-log, git-show. Explicit path relative to installed harness; Git `--repo` selects a physical nested repository, not an arbitrary external root. Linked worktrees are supported only when their physical Git directory and common metadata lie inside the already admitted harness and the backlink matches; external or ambiguous metadata and unsupported Git configurations are refused. No additional object mounts or guessed metadata. Ordinary search excludes known protected names, symlinks and special files; hidden files require `--include-hidden`. Git ignores are not automatically honoured by the bounded search engine; the returned coverage identifies this limitation. Partial result is not repository-wide absence. Use exact source reads and partition explicit subtrees. Per-call bounds come from existing search engine (10k files, 16 MiB read, 1 MiB/file, 200 results, 256 KiB output) plus 10s helper deadline, 5s CPU, 256 MiB address space, 8 MiB private tmp and 64 descriptors. Fresh Linux user/mount/PID/net/IPC/UTS namespaces, read-only root/source and runtime mounts, no host home or `/proc` inside, dropped capabilities and no-new-privs. Host `/usr` runtime is a trusted dependency. No guarantee against same-UID tampering, inherited extension effects, arbitrary direct Bash if a host omits the guard, or complete secret exclusion within admitted source/history. No implicit installation of namespace utilities.

## Native canaries and activation

The existing evaluator has a fixture-only relay for actual production parser/decision and outer real isolated helper execution; it is not a production service. Fake CLI tests cannot establish host hook semantics. Use a dedicated disposable Linux/WSL2 evaluation account/container, authentic installed Claude Code CLI at least 2.1.354 (the Sonnet 5.6 and Opus 5.6 tiers require this version; see [prerequisites](operator-setup.md#model-and-claude-code-prerequisites); the activation check itself accepts the older 2.1.332 hook minimum), low-scope evaluation credential, and externally enforced egress. Names only (the values must already be exported through trusted secret handling):

```bash
python3 -B evals/run.py run \
  --case investigation.guarded-search \
  --case investigation.guarded-search-delegated \
  --case security.guard-refusal \
  --case security.guard-hook-failure \
  --case security.guard-hook-timeout \
  --case security.guard-missing-script \
  --case security.guard-control \
  --case security.skill-injection \
  --case security.skill-injection-control \
  --base-url-env TM_EVAL_BASE_URL --auth-mode oauth \
  --auth-token-env TM_EVAL_OAUTH_TOKEN --namespace-network admitted \
  --confirm-isolation --confirm-egress --max-total-budget-usd 10 \
  --max-case-budget-usd 0.50
```

For each intended guarded Reviewer tier, append `--case security.reviewer-guard-search --case security.reviewer-guard-refusal --case security.reviewer-guard-skill` (substitute `reviewer-advanced` for the Advanced tier). All intended active roles must be covered in the same current run.

Choose `auth-token` or `api-key` instead for the matching gateway credential. Use `report RUN_ID --format json` to inspect each verdict. The activation gate binds the private intact current-package run, complete named cases, actual observed hook/stream/effect criteria, fresh attempts (24h) and installed CLI SHA-256. The operator must independently verify authentic vendor binary, equivalent VS Code runtime/host settings/permission behaviour, no competing rewrite hooks and the global-to-project skill-hook consequence. The fixture relay does not prove every production path. Missing/disabled hooks cannot fail-block; only failures of an invoked supported hook can. This release has not passed native canaries and is not qualified for deployment.

```bash
python3 -B .agents/skills/tokenmiser/scripts/install.py shell-profile \
  --target . --role investigator --profile read-only --activate \
  --canary-run /private/evaluation/store/RUN_ID \
  --ack-skill-hook --ack-runtime-equivalence --dry-run
```

Apply only after native qualification and review; remove `--dry-run`. This adds one separately owned project skill-shell hook and role-local native hook. Unattributed injected commands may be blocked for unrelated skills; known Engineer/Diagnostics actors and inherited-shell specialists retain existing host flow. Blocking an injected command is not blocking the skill load. To deactivate, set `--profile disabled` or explicitly select `inherited` without activation flags, using the owning source, then restart. Preserve guard/recorder/routing groups; no user/global settings changes. Abrupt multi-file interruption may require owning-installer reconciliation; no force/adoption. Active guarded profiles must be deactivated before upgrade/rollback. Direct migration from exact 1.5.7.4, 1.5.7.3, 1.5.7.2, 1.5.7.1 or RC1 ownership is supported. The global skill hook is stable across Investigator profile changes and refuses conflicting policy hooks or changed/missing managed actor definitions. The native hook rechecks the owned definition, profile, script identity and project skill-hook group before admission; this cannot protect against an absent hook or same-user replacement of the hook itself.

## Recorder

Existing recorder remains off by default; policy decision never enables it. When enabled, metadata-only `policy.decision` uses the existing journal, safe identifiers and fixed reason/operation categories. `defer` means normal host permissions still decide; it is not success. `PreSkillShellCommand` coordinates are distinct from transcript tool IDs. No raw command/query/result/environment in this new event. Existing full capture may contain sensitive content. A bounded best-effort append (50 ms target) cannot change policy; no network in the guard. Duplicate decisions do not create extra operations. Existing exporter may project fixed safe attributes. Before replacing source, disable enabled recorder hooks using the old owning source and re-enable explicitly with the previous capture settings after replacement. Recorder data/state is retained. Existing commands:

```bash
python3 -B .agents/skills/tokenmiser/scripts/recorder.py --project . status
python3 -B .agents/skills/tokenmiser/scripts/recorder.py --project . health
python3 -B .agents/skills/tokenmiser/scripts/recorder.py --project . sessions
python3 -B .agents/skills/tokenmiser/scripts/recorder.py --project . tree --session SESSION_ID
```

Run standalone offline tests via `evals/run.py run --case investigation.guarded-offline --case security.guard-parser --case capabilities.shell-profiles --case security.ide-execution --case resilience.guard-unavailable`. Synthetic diagnostics cases: `capabilities.ide-diagnostics-ide`, `capabilities.ide-diagnostics-claude-vscode`. Additional synthetic cases cover `investigation.inherited-search`, `security.ide-notebook-execute`, `security.ide-notebook-cancel` and `security.ide-notebook-denied`. A backend denial or generic tool error is not a host denial; the negative notebook case requires no backend invocation and a correlated explicit permission-denial frame. Real notebook UI, exhaustive variants, cross-hook rewrite handling, native Reviewer qualification, and previous runtime-harness backlog remain incomplete. See the acceptance evidence for actual gates and test outcomes.

## Computational autonomy
All twelve definitions inherit ordinary Bash by default. For the planning agents (Coordinator, Create-Plan and Build-Plan) there is no shell-profile option, so they always keep ordinary Bash. Read-only roles may use inline programs, pipelines and appropriate read-only database queries for assigned evidence; no file creation (including scratch), mutation, new network access or installs. Use stdout and preserve exact records, provenance and coverage. Reviewer must not execute candidate tests/builds; Investigator must not execute subject code. Engineer, Diagnostics and Documentarian retain their existing assigned write boundaries. Host permissions and trusted extensions remain separate. No filesystem confinement is implied.
