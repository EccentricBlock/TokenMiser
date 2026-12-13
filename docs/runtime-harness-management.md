# Reviewed runtime-harness management interfaces

Incomplete candidate, not qualified on native Claude Code/CBM. Use disposable account, reviewed configuration, private plans and backups; do not execute against a production harness. These interfaces do not change default inheritance or add global permissions. Inspect upstream [MCP](https://code.claude.com/docs/en/mcp), [hooks](https://code.claude.com/docs/en/hooks) and [CBM installer](https://github.com/DeusData/codebase-memory-mcp) contracts against the actual local version before use. No native executable was available for this build.

## Capability inventory

```bash
python3 -B scripts/capabilities.py status --target "$HARNESS" --inspect-routing-sources --discover-project-mcp --inspect-mcp-scopes
python3 -B scripts/capabilities.py status --target "$HARNESS" --require-role investigator --require-capability Grep
python3 -B scripts/capabilities.py status --target "$HARNESS" --plan-explicit-profile --inventory-complete --registered-mcp-servers codebase-memory-mcp linear --required-task-servers linear
```

Inventory is bounded and passive. It distinguishes user, project and local declarations, approval and declared precedence; actual discovery, connection, loaded actor and effective policy remain unknown. Alternate config locations, managed policy and plugin inventories may be unresolved. Required live runtime gates remain unknown. `--observation "$RUN_DIRECTORY" --observation-scope evaluation --require-role investigator --require-capability Read` verifies the owned stored evidence, freshness and matching rendered definitions for the evaluated fixture only. A default/native requirement never turns synthetic evidence into live readiness. A selected native stdio probe requires `--probe-mcp --probe-server NAME --probe-binary-sha256 SHA256 --probe-registration-sha256 SHA256 --allow-probe-network --allow-probe-auth --allow-probe-auto-index`. Review executable and complete non-secret arguments independently; the registration digest is SHA-256 of canonical compact sorted JSON with `scope`, `name`, resolved absolute `command` and `args`. Do not hash or publish raw credentials. The result distinguishes native handshake/discovery from effective Claude invocation. Alternate config, ambiguity and unreviewed arguments are refused. Profile generation is a preview only; completeness is operator attestation, not verified inventory. New server registrations require refresh in explicit profiles.

## CBM scope reconciliation

Canonical user registration is recommended. Plan compares exact standard-name stdio registrations, resolved executable identity, arguments and environment. Unresolved identity, foreign aliases, changed configuration, alternate config locations or hardened ownership cause refusal. The project/local removal and stale approval cleanup are explicit. `--dry-run` does not write a plan; omit it to save the private plan file. Use private, fresh paths. Example for duplicate unowned registrations, only after inspecting the preview:

```bash
python3 -B scripts/cbm.py reconcile --target "$HARNESS" --scope user --dry-run --allow-unowned-cbm-entry-removal --clean-stale-approvals
python3 -B scripts/cbm.py reconcile --target "$HARNESS" --scope user --plan "$PRIVATE_PLAN" --allow-unowned-cbm-entry-removal --clean-stale-approvals
python3 -B scripts/cbm.py reconcile --apply --plan "$PRIVATE_PLAN" --backup-dir "$PRIVATE_BACKUP" --allow-unowned-cbm-entry-removal
python3 -B scripts/cbm.py reconcile-rollback --backup-dir "$PRIVATE_BACKUP"
```

Backups contain exact configuration bytes, potentially OAuth credentials and private paths. Never publish them. Rollback refuses drift; recover only using the owning state. No daemon start/stop, index deletion, network probe, Linear removal or approval widening is performed by reconciliation. Restart the relevant Claude session after an approved change. The native connection still needs a separate read-only verification. Legacy hardened reconciliation continues through the explicit hardened entry point.

## Native installer preview and passive worktree binding

```bash
python3 -B scripts/cbm.py native-plan --action install --installer "$REVIEWED_SCRIPT" --installer-sha256 "$REVIEWED_SHA256" --install-dir "$NATIVE_DIR" --confirm-reviewed-installer --plan "$NATIVE_PLAN"
python3 -B scripts/cbm.py native-apply --plan "$NATIVE_PLAN" --confirm --allow-network
python3 -B scripts/cbm.py resolve-project --root "$HARNESS"
```

The existing user-owned install directory must be below HOME. The native script must be explicitly reviewed locally; its digest and option markers are checked, not publisher signature or complete semantics. The apply operation invokes the staged script with `--skip-config` and `--dir`; update requires `--confirm-maintenance`. No automatic download or native rollback. A generic updater collision requires review of existing bytes (`--existing-updater-sha256`); interrupted operations may have partial native effects. Only a synthetic installer has been executed in tests. A successful exit and executable file do not establish daemon health or genuine upstream binary provenance.

Binding fingerprints include physical root, Git directory identities, HEAD, tracked and nonignored untracked file content and modes. Ignored files and submodules are not covered; same-user concurrent file changes can affect observations. A recorded selector remains unverified, and stale/mismatched observations are refused as verified bindings. `--probe --allow-probe-network --allow-probe-auth --allow-probe-auto-index` opens only the explicitly registered native frontend and queries a bounded paged project inventory and exact current root/HEAD. Current filesystem HEAD is not the indexed generation. The resolver reports a candidate selector, not a verified fresh graph. Do not use the output as proof of the current native index or select a similarly named repository.

## Routing observation

```bash
python3 -B scripts/install.py routing-policy --target "$HARNESS" --mode observe --policy "$REVIEWED_POLICY" --dry-run
python3 -B scripts/install.py routing-policy --target "$HARNESS" --mode observe --policy "$REVIEWED_POLICY"
python3 -B scripts/install.py routing-policy --target "$HARNESS" --mode off
```

Policy schema: `{"schema":1,"task_tools":["mcp__linear__get_issue"]}`. The optional independent observer merges owned project-local hooks, records bounded event metadata, and does not enable the recorder, change permissions or retain tool payloads. Unattributed actors remain unknown. Observe mode remains nonblocking. `--mode enforce --authority "$AUTHORITY"` requires schema-2 separately root-owned read-only authority and independently reviewed actual native deny evidence. Exact task tools, assignment/session, explicit actor map, expiry and bounded operator exceptions are mandatory. Missing or conflicting actor data, stale authority and unavailable hooks are unknown/fail-open with an incident, not enforcement success. No blanket tool or skill blocking. This code is synthetic-tested, not native-qualified. See `scripts/routing_enforcement.py:validate/load` for exact field and evidence schema. Ordinary parent sessions without explicit actor coordinates cannot be enforced by this contract. Disable the observer explicitly before uninstalling or replacing its skill source. `--recover` is available for an owned interrupted transaction. Local event files are retained on disable. No automatic retention/pruning.

### Revision-3 safety refinements

Scope equivalence refuses registration PATH/HOME/process-control overrides and unknown environment variables; a caller shell PATH is not proof of an effective worker environment. Rollback checks each backup entry against the original plan hashes and modes before changing any file. The native installer result separates process completion and binary change from verified version/update or daemon health. Upstream `install.sh` currently documents `--skip-config` and `--dir=<path>`; it selects the latest release, not a pinned version (see [upstream script](https://github.com/DeusData/codebase-memory-mcp/blob/main/install.sh)). Local review, digest and explicit network/maintenance admission remain mandatory. No native install or update was performed during this review.
