# CBM installation and configuration

[Home](../README.md) · [Compatibility](cbm-compatibility.md) · [Operations](cbm-operations.md) · [Security](cbm-security.md) · [Validation](cbm-validation.md)

## Readiness notice

v1.1.2 retains the opt-in control-plane implementation, fixture tests and native acceptance runbook. **It is not a native-validated CBM deployment.** No native CBM binary, network download or real systemd user session was available in development. The compatibility record intentionally ships incomplete; never fill it with guessed output or fixture values. The original agent installer is independent, continues to work with `--native-only`, and does not launch this subsystem. No changes to the user's live host were made.

## Deployment choice

| Mode | Binary | Daemon | Configuration |
|---|---|---|---|
| `disabled` | untouched | untouched | no writes |
| `external` | existing verified compatible | never managed/stopped by TokenMiser | local manifest, explicit client entries only after readiness evidence |
| `managed` | reuse verified binary or stage a verified executable | lifecycle controlled by owned units, only after native gate | private host state, optional empty-cache initialisation, explicit client publication |

Existing running processes are external. No implicit adoption or shutdown. A previously installed but unconfigured binary can be reused. Existing caches are not deleted, overwritten or automatically reconfigured; if they differ from the approved policy, coordinate maintenance and reconcile them manually. If the current binary is a different release, explicitly verify that release rather than downgrade to the candidate pin. Hard isolation is not offered. Native non-Git roots, linked worktrees, submodules with `.git` files, network storage, WSL/containers and separate UIDs are outside this implementation's managed registration scope.

## Prerequisites

Ubuntu/Linux non-root target UID, Python 3.9+ (3.13 tested), Git, local private filesystem, systemd user bus for managed automatic startup. Use the actual account HOME and physical paths; symlinked locations are refused. Stop/reconcile other active clients before changing shared configuration. For a service before login, separately approve lingering. Use an immutable previous TokenMiser archive for its own uninstall; no migration.

## Start with the existing installation

```bash
CBM=.agents/skills/tokenmiser/scripts/cbm.py
ROOT=/absolute/path/to/approved/repository
command -v codebase-memory-mcp
python3 -B "$CBM" plan --mode managed --root "$ROOT"
```

Use a trusted local executable. No digest, fixed release catalogue or publisher-proof argument is required. `--binary PATH` selects a non-default executable; optional `--release LABEL` and `--provenance TEXT` record operator assertions, not verified publisher identity. Plan does not invoke the binary, create a daemon or write files. Local paths must be physical, safe, executable and nonempty. A different existing binary is never overwritten automatically. Apply the same approved arguments with `apply` to stage integration; native activation requires the compatibility gate. Default cache, environment and resource settings are unchanged. Repeat `--root` for individual checkouts, or use the collection workflow below. Existing nonempty caches and partial installations remain subject to explicit reconciliation.

## Clean binary installation

Obtain a trusted native build yourself. The installer neither downloads nor authenticates upstream artifacts. The optional extractor copies only the unique `codebase-memory-mcp` executable from a local tar archive, rejecting unsafe entries; it does not verify publisher authenticity or content checksums.

```bash
python3 -B "$CBM" extract --archive "$LOCAL_ARCHIVE" --output "$STAGED_BINARY"
python3 -B "$CBM" plan --mode managed --root "$ROOT" \
  --binary "$HOME/.local/bin/codebase-memory-mcp" --source-binary "$STAGED_BINARY"
# Apply the approved plan; repeat later without --source-binary once the target exists.
```

Binary publication is exclusive and retained on later failure/removal. After staging, use the actual manifest contract and the `apply` output (including its `contract_sha256` and `binary_identity`); the newly published inode differs from the source. The local identity is metadata, not a digest or authenticity proof. A change after staging requires coordinated native revalidation and clean provisioning, not a release downgrade. Existing daemon and index data are not automatically removed.

## Native approval and shared settings

On a disposable Ubuntu host/account, follow the [native runbook](cbm-validation.md) and use `scripts/cbm_preflight.py` to capture actual schemas and CLI results. Fill a copy of [the incomplete record](cbm-compatibility.example.json) using actual, independently reviewed evidence for the exact binary and canonical launch contract. Then explicitly approve the record:

```bash
python3 -B "$CBM" approve /absolute/path/to/reviewed-compatibility.json
python3 -B "$CBM" settings
python3 -B "$CBM" configure
```

`approve` validates record structure and binding, not truth of operator attestations. `configure` operates only in managed mode and only when the reviewed native status proves stopped. If the cache is new/empty it creates private directories and disables UI before running reviewed `config set` calls, then checks exact readback. If nonempty, it does **not** change shared configuration; it verifies already-matching values. If initialising a new cache fails or is interrupted, `settings-intent.json` records the completed settings and the in-flight key. Use the explicit recovery procedure below. A pre-existing nonempty cache without an owned intent remains readback-only; reconcile it manually. The upstream settings database is not covered by the file transaction journal. No automatic restore of cache settings on removal. This deliberate limitation protects pre-existing shared settings, but does not meet the full native-settings transaction requirement. See [operations](cbm-operations.md).

Desired keys: `auto_index=false`, `auto_watch=true`, `watcher_enabled=true`, `ignore_worktrees=true`, `watch_non_git=false`. Unsupported keys are a compatibility blocker, not silently ignored. Lens remains disabled. Confirm no network listener, actual environment and native cache-only indexing effects. On a prior existing cache, back up consistently, explicitly approve the individual settings and UI changes, and use the actual verified upstream CLI/config mechanisms while clients are drained. Re-run `configure` to check; never edit SQLite directly.

## Activate and publish after native acceptance

```bash
systemctl --user daemon-reload
systemd-analyze --user verify "$HOME/.config/systemd/user/tokenmiser-cbm.service" \
  "$HOME/.config/systemd/user/tokenmiser-cbm-reconcile.service" \
  "$HOME/.config/systemd/user/tokenmiser-cbm-health.service" \
  "$HOME/.config/systemd/user/tokenmiser-cbm-health.timer"
systemctl --user enable --now tokenmiser-cbm.service
systemctl --user enable --now tokenmiser-cbm-reconcile.service
systemctl --user enable --now tokenmiser-cbm-health.timer
python3 -B "$CBM" doctor
python3 -B "$CBM" projects
python3 -B "$CBM" route "$ROOT"
```

Only do this after verifying native systemd lifecycle in a disposable environment. Oneshot is a startup controller, not process supervision. Without user systemd, manually invoke `service-start` and `reconcile` after approval and explicitly record no boot persistence; manual stop requires draining clients. For the external mode, omit lifecycle/configure commands; use `probe ROOT` to bind an existing graph, never index automatically. `client-config` generates examples; `publish` only edits explicitly selected strict JSON after reviewed client evidence. See [harness integration](cbm-harness-integration.md) before enabling agent MCP permissions.

## Partial installations and interrupted operations

A binary alone is not evidence of managed ownership. `plan` reports unowned unit, state and intent collisions; remove or reconcile foreign integration with its owner, not with a force flag. Binary, cache, runtime, systemd unit directory and TokenMiser state must be disjoint from one another and approved checkouts. Cache/runtime directories must already be private if they exist. Up to 128 non-overlapping ordinary Git roots are admitted.

```bash
# Active readback, after compatibility approval and verified client drain:
python3 -B "$CBM" settings-check
# Only when an owned empty-cache initialisation has an unresolved intent:
python3 -B "$CBM" configure --resume-owned-settings
# Only after explicit review and verified stopped status; retains partial cache:
python3 -B "$CBM" abandon-settings-intent --confirm-retain-cache
```

`settings-check` reports a match boolean per known key, not arbitrary native output. Resume requires the original cache inode and launch contract, the original UI configuration bytes, unchanged completed keys, and the recorded prior or desired value of the pending key. If the native write committed before a timeout, matching readback avoids repeating it. A mismatched value refuses continuation. Do not resume while other clients are active. Abandonment is not rollback and leaves native data intact; reconcile before subsequent activation. Startup and removal refuse unresolved settings intent. Existing nonempty caches without an intent cannot be adopted for writes.

## Collections during setup

For a directory containing many separate clones, first run `python3 -B "$CBM" plan --mode managed --collection omen=/absolute/container` (or `--discover-repos /absolute/container` for an unnamed discovery preview). It reports candidates, does not approve them and does not execute CBM. Review exact checkout paths; apply using `--collection omen=/absolute/container --root /absolute/repo1 --root /absolute/repo2` with the reviewed binary/settings options. At least one explicit checkout is required at apply time. Discovery-only options are refused by apply. Once staged, use `collection-add`, `discover`, `register --dry-run`, and targeted `reconcile` per [project management](cbm-project-management.md). Through chat, request `/tokenmiser configure CBM` and the skill follows the same gates. No automatic native compatibility approval.
