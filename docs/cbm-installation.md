# CBM installation and configuration

[Home](../README.md) · [Compatibility](cbm-compatibility.md) · [Operations](cbm-operations.md) · [Security](cbm-security.md) · [Validation](cbm-validation.md)


## Optional pinned download with the installer

`install.py --install-cbm` downloads CBM. It is off unless you pass it.

```bash
INSTALLER=.agents/skills/tokenmiser/scripts/install.py
HARNESS=/absolute/path/to/harness
python3 -B "$INSTALLER" install --target "$HARNESS" --install-cbm --dry-run   # no download, no writes
python3 -B "$INSTALLER" install --target "$HARNESS" --install-cbm
python3 -B "$INSTALLER" check --target "$HARNESS" --install-cbm               # no download, no writes
```

- **What is fetched.** Upstream [DeusData/codebase-memory-mcp](https://github.com/DeusData/codebase-memory-mcp) (MIT) v0.13.0, the static `linux-amd64-portable` or `linux-arm64-portable` archive (x86_64 or arm64 hosts). The static build was chosen because the other amd64 build of this release needs glibc 2.43. Other systems and architectures are refused before anything is written.
- **Checks.** HTTPS only, including redirects; a 30-second timeout on each socket operation, and a 900-second limit that is checked only between reads, so the total time can exceed it; the archive must have the pinned size and SHA-256 before it is opened; only the `codebase-memory-mcp` member is extracted, and it must have its own pinned SHA-256. The pins are in `scripts/cbm_setup.py`. They show that the file is the one the pins were taken from, not that upstream is trustworthy; the upstream signature bundles are not verified. The archive's `install.sh` is never run. The verified executable is run only for the [web UI setting](#web-ui).
- **Binary.** Installed as `~/.local/bin/codebase-memory-mcp`, mode 0755; directories created for it are not group-writable. A file already there with the pinned content counts as installed; anything else, including a link or another version, is never overwritten, and `.mcp.json` is then left alone too. A world-writable or foreign-owned `~/.local/bin` is refused.
- **`.mcp.json`.** When the target has no entry under the configured registration name (`codebase-memory-mcp` unless `--mcp-server` says otherwise), this one is added and the other content is kept (indentation, line endings and the final newline too; other layout is normalised):

  ```json
  {"type": "stdio", "command": "${HOME}/.local/bin/codebase-memory-mcp", "args": ["--ui=false"],
   "env": {"CBM_CACHE_DIR": ".codebase-memory", "CBM_RUNTIME_DIR": ".codebase-memory/run"}}
  ```

  `.mcp.json` is usually committed and shared, so the entry holds no account path. The two directories are relative to the project, so each checkout has its own cache and daemon. Each person who uses the file needs the binary at that path.
- **An existing entry is never edited.** An identical one is reported as present. One that runs this executable (a path to the pinned content) or names it bare (`codebase-memory-mcp`) is reported as left as it is. For a bare name the installer says it runs this executable only when its own `PATH` leads there and the entry sets no `PATH`; otherwise `PATH` decides. For any other, the installer prints it and the entry it would have added. It shows only the names of `env` and `headers` entries, except the values of `CBM_CACHE_DIR` and `CBM_RUNTIME_DIR`; other fields, such as `args` and `url`, are printed as written. An entry under another name that already runs `codebase-memory-mcp` gets no duplicate. A linked, invalid or unexpected `.mcp.json` is left unchanged and stops the step before any download.
- **Cache directory.** When the entry, new or existing, has `CBM_RUNTIME_DIR` at the target's `.codebase-memory/run`, `install` creates `run/.gitkeep` and `.codebase-memory/.gitignore`, each only if absent. CBM does not create `run/` and does not start without it; `.gitkeep` carries it into fresh clones. The `.gitignore` keeps everything in `.codebase-memory` out of Git except itself and `run/.gitkeep`. Commit both. A `.gitignore` you already have there is left as it is, so check that it excludes the cache. If your other ignore rules exclude `.codebase-memory/`, add an exception, or fresh clones lack `run/`. Anything else you want to commit from that directory needs `git add -f`. A linked `.codebase-memory` is refused.
- **Start-up limits.** CBM 0.13.0 does not start when `CBM_RUNTIME_DIR` names a directory that does not exist (a relative one resolves against the project directory) or that you cannot write to, or when it or a directory above it is world-writable (a root-owned sticky directory such as `/tmp` is accepted, and so are group-writable ones). It also does not start when the runtime path is too long for a Unix socket: with the directories above and a four-digit user ID, the resolved project path can be at most 44 characters. Relative values and symbolic links do not help. CBM itself then says only `secure daemon endpoint could not be created`. For any of these, the installer warns, reports the step as incomplete and `check` exits 1. Use a shorter project path, or set `CBM_RUNTIME_DIR` in the entry to a short directory of mode 0700. For an entry elsewhere that names a missing directory, it gives the `mkdir -p -m 700` command and does not create it. Values with variables other than `${HOME}` are not checked.
- **PATH.** An entry or command that names only `codebase-memory-mcp` needs `~/.local/bin` on the `PATH` of the process that starts it. The installer prints a notice when `~/.local/bin` is not on its own `PATH`.
- **Result and removal.** If the step fails, the TokenMiser files stay installed, the command exits 1 and you can run it again. `uninstall` leaves the binary, the entry and `.codebase-memory`: the binary serves every project of the account and the entry is in a shared file. Remove them by hand.

### Web UI

CBM 0.13.0 serves a graph web UI on `127.0.0.1:9749` by default, without being asked. The setting is stored in each cache directory. `install --install-cbm` turns it off in two ways: the entry it writes has `--ui=false`, and it runs `codebase-memory-mcp config set ui_enabled false` (60-second timeout) on the cache of the entry in effect, new or existing, when that entry runs the pinned executable or names it bare.

The command runs only when all of these hold, after resolving links: the cache is the target's own `.codebase-memory` or the default `~/.cache/codebase-memory-mcp`; `CBM_RUNTIME_DIR`, if set, is the target's `.codebase-memory/run`; and `_config.db` in the cache is absent or a regular file with a single link. Otherwise the installer says why, prints the command for you to run after checking the paths, and leaves the setting alone.

To turn it on again, change `--ui=false` to `--ui=true` in the entry's `args` and restart the client. For an entry without the argument, run the `config set ui_enabled true` command that the installer prints.

Not covered:

- **Fresh clone.** It has no cache, so with the written entry the UI still listens for about a second on the first start, until the argument takes effect. `codebase-memory-mcp cli` and `daemon start` take no such argument: run there before any client session, for example by an indexing script, they serve the UI, `daemon start` until a client session with `--ui=false` or `daemon stop`. Run `install --install-cbm` in the clone first to close both.
- **Existing entry without `--ui=false`.** The UI is off only in caches where `install --install-cbm` ran. A fresh clone serves it until then.
- **Entries the installer does not change:** another executable, a cache or runtime directory other than those above, a CBM directory named with a variable other than `${HOME}`, a linked `_config.db`, `--ui=true` in `args`, or an entry that cannot start. The installer says which applies.

`check` runs nothing, so it does not verify the setting.

### Index before use

The graph has no content until a repository is indexed; `auto_index` is off by default. After restarting the harness session, ask the agent to index an authorised repository with `index_repository`, or run it yourself with the directories of the entry:

```bash
cd "$HARNESS" && CBM_CACHE_DIR=.codebase-memory CBM_RUNTIME_DIR=.codebase-memory/run \
  "$HOME/.local/bin/codebase-memory-mcp" cli index_repository --repo-path /absolute/path/to/repository --mode fast
```

### Keep it apart from `cbm.py`

This download and the [trusted integration](#trusted-host-installation-default-when-enabled) of `cbm.py` are separate. `cbm.py status` covers only the latter and reports `"installed": false` after a successful `--install-cbm`. Do not run `cbm.py install` on top of this entry: it records its own environment and expects a client entry that matches it.

The hardened control plane refuses a binary below a group- or world-writable directory, which `~/.local` is on some hosts with umask 0002. The installer does not change existing directories.

## Trusted-host installation (default when enabled)

This is the default **when explicitly enabled**. Run as the existing non-root Linux user. No `sudo`, disposable account, permission changes, exact-version pin, compatibility record, repository admission or binary copy. Obtain an operator-trusted native binary first, yourself or with the [pinned download](#optional-pinned-download-with-the-installer); `cbm.py` does not download or replace it. Any version can be selected; optional operations depend on its actual native capabilities. Agent installation alone does not enable CBM.

```bash
CBM=.agents/skills/tokenmiser/scripts/cbm.py
python3 -B "$CBM" plan --binary "$HOME/.local/bin/codebase-memory-mcp"
python3 -B "$CBM" install --binary "$HOME/.local/bin/codebase-memory-mcp" --start --systemd
python3 -B "$CBM" status
python3 -B "$CBM" verify --cwd "$PWD"
```

`install` without flags records metadata only. `--start` requests persistent startup. `--systemd` alone enables an optional user startup controller for future user-manager startup. Together they enable and start the owned systemd unit (if it is already active, request native startup directly rather than trusting the oneshot marker). The unit is not daemon supervision. Boot before login requires operator-configured user lingering; TokenMiser never changes it. A native startup failure leaves installed metadata for recovery; `start --native` requests native startup without the systemd bus. Inspect status before retrying a possibly successful command; unsupported daemon operations do not block native stdio integration. `verify` opens an active native MCP session, which can trigger native auto-index/watch behaviour if configured; use only the authorised cwd. Inspect actual native output; neither a green status exit nor a handshake establishes graph freshness or persistence. Use `--mode external` for an existing service whose lifecycle must remain untouched. `--mode disabled` is a no-op; it does not uninstall existing state.

If an inactive, unapproved v1.4.0 CBM component staging exists (including staging shipped in TokenMiser v1.5.0), use:

```bash
python3 -B "$CBM" transition --confirm
```

This explicitly detaches only verified owned legacy files, after checking no recorded activation, pending effects or client ownership and confirming units inactive/disabled. A native CBM daemon used by other clients may remain running; it is not stopped. The old desired roots/collections are saved in `~/.config/tokenmiser/cbm-trusted/legacy-inventory.json`. Use `plan --import-legacy-inventory` to preview and `install --import-legacy-inventory` to import readable roots and collections as advisory records, without indexing them. Omit the flag if old paths are stale or not wanted. No repository, binary, graph, cache, knowledge, unrelated systemd or user-account changes. For approved/active/modified staging use the original owning workflow; this command deliberately does not take it over. It does not remove the disposable preflight account or restore previously changed permissions. See [operations](cbm-operations.md).

New installations capture the effective `XDG_CONFIG_HOME` and `XDG_CACHE_HOME` (HOME defaults if unset), plus explicit `CBM_CACHE_DIR`/`CBM_RUNTIME_DIR` where supplied. Use `--xdg-config-home`, `--xdg-cache-home`, `--cache` and `--runtime` only to deliberately select existing native locations. The same recorded values are emitted in client templates and the startup unit. Other native environment/settings remain operator-managed. Existing 1.5.1 RC metadata is readable without automatic rewriting; if changing environment, coordinate native clients and remove/reconfigure integration metadata first. The unit uses the conventional `~/.config/systemd/user` location; a manager resolving a different fragment or a drop-in is reported as a collision, not silently modified. Native stdio remains usable without that unit.

The remaining sections describe the **optional hardened v1.1–1.4 component workflow**. Prefix each hardened command with `--hardened`; `--mode managed` is its retained legacy spelling. The certification checks below are not required by trusted/external mode.

## Hardened readiness notice

The retained opt-in control plane includes fixture tests and a native acceptance runbook. **It is not a native-validated CBM deployment.** Offline tests do not establish compatibility with the operator’s native binary, systemd session or filesystem. The compatibility record intentionally ships incomplete; never fill it with guessed output or fixture values. The original agent installer is independent, continues to work with `--native-only`, and does not launch this subsystem. No changes to the user's live host were made.

## Hardened deployment choice

| Mode | Binary | Daemon | Configuration |
|---|---|---|---|
| `disabled` | untouched | untouched | no writes |
| `external` | existing verified compatible | never managed/stopped by TokenMiser | local manifest, explicit client entries only after readiness evidence |
| `managed` | reuse verified binary or stage a verified executable | lifecycle controlled by owned units, only after native gate | private host state, optional empty-cache initialisation, explicit client publication |

Existing running processes are external. No implicit adoption or shutdown. A previously installed but unconfigured binary can be reused. Existing caches are not deleted, overwritten or automatically reconfigured; if they differ from the approved policy, coordinate maintenance and reconcile them manually. If the current binary is a different release, explicitly verify that release rather than downgrade to an assumed version. Hard isolation is not offered. Native non-Git roots, linked worktrees, submodules with `.git` files, network storage, WSL/containers and separate UIDs are outside this implementation's managed registration scope.

## Prerequisites

Ubuntu/Linux non-root target UID, Python 3.9+ (3.13 tested), Git, local private filesystem, systemd user bus for managed automatic startup. Use the actual account HOME and physical paths; symlinked locations are refused. Stop/reconcile other active clients before changing shared configuration. For a service before login, separately approve lingering. Use an immutable previous TokenMiser archive for its own uninstall; no migration.

## Start with the existing installation

```bash
CBM=.agents/skills/tokenmiser/scripts/cbm.py
ROOT=/absolute/path/to/approved/repository
command -v codebase-memory-mcp
python3 -B "$CBM" --hardened plan --mode managed --root "$ROOT"
```

Use a trusted local executable. No digest, fixed release catalogue or publisher-proof argument is required. `--binary PATH` selects a non-default executable; optional `--release LABEL` and `--provenance TEXT` record operator assertions, not verified publisher identity. Plan does not invoke the binary, create a daemon or write files. Local paths must be physical, safe, executable and nonempty. A different existing binary is never overwritten automatically. Apply the same approved arguments with `apply` to stage integration; native activation requires the compatibility gate. Default cache, environment and resource settings are unchanged. Repeat `--root` for individual checkouts, or use the collection workflow below. Existing nonempty caches and partial installations remain subject to explicit reconciliation.

## Clean binary installation

Obtain a trusted native build yourself, or use the [pinned download](#optional-pinned-download-with-the-installer) of `install.py`. `cbm.py` neither downloads nor authenticates upstream artifacts. The optional extractor copies only the unique `codebase-memory-mcp` executable from a local tar archive, rejecting unsafe entries; it does not verify publisher authenticity or content checksums.

```bash
python3 -B "$CBM" --hardened extract --archive "$LOCAL_ARCHIVE" --output "$STAGED_BINARY"
python3 -B "$CBM" --hardened plan --mode managed --root "$ROOT" \
  --binary "$HOME/.local/bin/codebase-memory-mcp" --source-binary "$STAGED_BINARY"
# Apply the approved plan; repeat later without --source-binary once the target exists.
```

Binary publication is exclusive and retained on later failure/removal. After staging, use the actual manifest contract and the `apply` output (including its `contract_sha256` and `binary_identity`); the newly published inode differs from the source. The local identity is metadata, not a digest or authenticity proof. A change after staging requires coordinated native revalidation and clean provisioning, not a release downgrade. Existing daemon and index data are not automatically removed.

## Native approval and shared settings

On a disposable Ubuntu host/account, follow the [native runbook](cbm-validation.md) and use `scripts/cbm_preflight.py` to capture actual schemas and CLI results. Fill a copy of [the incomplete record](cbm-compatibility.example.json) using actual, independently reviewed evidence for the exact binary and canonical launch contract. Then explicitly approve the record:

```bash
python3 -B "$CBM" --hardened approve /absolute/path/to/reviewed-compatibility.json
python3 -B "$CBM" --hardened settings
python3 -B "$CBM" --hardened configure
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
python3 -B "$CBM" --hardened doctor
python3 -B "$CBM" --hardened projects
python3 -B "$CBM" --hardened route "$ROOT"
```

Only do this after verifying native systemd lifecycle in a disposable environment. Oneshot is a startup controller, not process supervision. Without user systemd, manually invoke `service-start` and `reconcile` after approval and explicitly record no boot persistence; manual stop requires draining clients. For the external mode, omit lifecycle/configure commands; use `probe ROOT` to bind an existing graph, never index automatically. `client-config` generates examples; `publish` only edits explicitly selected strict JSON after reviewed client evidence. See [harness integration](cbm-harness-integration.md) before enabling agent MCP permissions.

## Partial installations and interrupted operations

A binary alone is not evidence of managed ownership. `plan` reports unowned unit, state and intent collisions; remove or reconcile foreign integration with its owner, not with a force flag. Binary, cache, runtime, systemd unit directory and TokenMiser state must be disjoint from one another and approved checkouts. Cache/runtime directories must already be private if they exist. Up to 128 non-overlapping ordinary Git roots are admitted.

```bash
# Active readback, after compatibility approval and verified client drain:
python3 -B "$CBM" --hardened settings-check
# Only when an owned empty-cache initialisation has an unresolved intent:
python3 -B "$CBM" --hardened configure --resume-owned-settings
# Only after explicit review and verified stopped status; retains partial cache:
python3 -B "$CBM" --hardened abandon-settings-intent --confirm-retain-cache
```

`settings-check` reports a match boolean per known key, not arbitrary native output. Resume requires the original cache inode and launch contract, the original UI configuration bytes, unchanged completed keys, and the recorded prior or desired value of the pending key. If the native write committed before a timeout, matching readback avoids repeating it. A mismatched value refuses continuation. Do not resume while other clients are active. Abandonment is not rollback and leaves native data intact; reconcile before subsequent activation. Startup and removal refuse unresolved settings intent. Existing nonempty caches without an intent cannot be adopted for writes.

## Collections during setup

For a directory containing many separate clones, first run `python3 -B "$CBM" --hardened plan --mode managed --collection omen=/absolute/container` (or `--discover-repos /absolute/container` for an unnamed discovery preview). It reports candidates, does not approve them and does not execute CBM. Review exact checkout paths; apply using `--collection omen=/absolute/container --root /absolute/repo1 --root /absolute/repo2` with the reviewed binary/settings options. At least one explicit checkout is required at apply time. Discovery-only options are refused by apply. Once staged, use `collection-add`, `discover`, `register --dry-run`, and targeted `reconcile` per [project management](cbm-project-management.md). Through chat, request `/tokenmiser configure CBM` and the skill follows the same gates. No automatic native compatibility approval.
