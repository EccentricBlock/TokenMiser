# CBM installation and configuration

[Home](../README.md) · [Compatibility](cbm-compatibility.md) · [Operations](cbm-operations.md) · [Security](cbm-security.md) · [Validation](cbm-validation.md)

## Readiness notice

v1.1.0 delivers the opt-in control-plane implementation, fixture tests and native acceptance runbook. **It is not a native-validated CBM deployment.** No native CBM binary, network download or real systemd user session was available in development. The compatibility record intentionally ships incomplete; never fill it with guessed output or fixture values. The original agent installer is independent, continues to work with `--native-only`, and does not launch this subsystem. No changes to the user's live host were made.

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

From the harness root, define the script and one explicit actual ordinary Git checkout:

```bash
CBM=.agents/skills/tokenmiser/scripts/cbm.py
ROOT=/absolute/path/to/approved/repository
command -v codebase-memory-mcp
```

Do not run the binary to discover its version in the production cache until the effects of the selected release have been checked in a disposable account. Inspect package provenance, path, SHA-256 and official release notes. Plan the managed deployment (does not start a daemon or write files):

```bash
python3 -B "$CBM" plan --mode managed --root "$ROOT"
```

The default candidate is upstream v0.11.0, not a claimed latest or certified release. If your installed binary has a different approved digest, supply the actual tag, independently verified executable digest and publisher evidence reference:

```bash
python3 -B "$CBM" plan --mode managed --root "$ROOT" \
  --binary /absolute/path/to/existing/codebase-memory-mcp \
  --release "$VERIFIED_TAG" --sha256 "$VERIFIED_BINARY_SHA256" \
  --provenance "$REVIEWED_PUBLISHER_EVIDENCE"
```

Use the same arguments with `apply` after reviewing the plan. `apply` stages files, not a working deployment; no service enabled or started. It prints `staged`. It preserves a compatible binary without copying. Incompatible bytes, inherited CBM environment conflicts, foreign manifests, modified owned files, symlinks and unowned unit collisions cause refusal. Existing unmanaged client registrations must be inspected in their actual scopes; no all-client discovery is claimed. Default cache is `~/.cache/codebase-memory-mcp`, runtime parent unset (native default), 4 workers, warn logs, diagnostics disabled. Override with `--cache`, `--runtime`, `--workers`, `--health-interval`. Repeat `--root` for additional explicit non-overlapping checkouts. Plan includes `contract_sha256` for the compatibility record.

## Clean binary installation

Obtain a **pinned official** release archive and its published checksums/attestation using your normal trusted download procedure. Do not use `curl | bash`, mutable `latest`, or the upstream installer write mode. Inspect [compatibility and provenance](cbm-compatibility.md). Store the archive locally under an account-owned private location. The included extractor requires separate expected archive and binary SHA-256 values, scans members, refuses traversal/links/special entries, copies only the unique `codebase-memory-mcp` executable to a new path, verifies its hash and never runs it.

```bash
python3 -B "$CBM" extract --archive "$VERIFIED_ARCHIVE" \
  --archive-sha256 "$VERIFIED_ARCHIVE_SHA256" \
  --binary-sha256 "$VERIFIED_BINARY_SHA256" --output "$STAGED_BINARY"
python3 -B "$CBM" plan --mode managed --root "$ROOT" \
  --binary "$HOME/.local/bin/codebase-memory-mcp" --source-binary "$STAGED_BINARY"
# Add explicit release/digest/provenance options for a non-default candidate.
# Repeat the reviewed command with apply instead of plan.
```

No automatic download or update is implemented. A supplied archive hash is not publisher authentication. Fresh binary publication is exclusive and digest checked, outside the configuration journal; the binary is retained even on later staging failure or removal. It is never automatically deleted, because other consumers may use it.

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
