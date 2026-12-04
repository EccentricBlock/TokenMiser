# CBM lifecycle, health and recovery

[Installation](cbm-installation.md) · [Validation](cbm-validation.md)

`tokenmiser-cbm.service` is a oneshot startup controller with `RemainAfterExit=yes`, not daemon supervision. `tokenmiser-cbm-reconcile.service` restores desired watches after verified readiness; `tokenmiser-cbm-health.timer` invokes passive health with initial 60s interval, 10s service timeout. No auto-restart, no `pkill` or guessed PID files. Managed start refuses active/unknown daemon, verifies settings/UI and requires native persistent identity. A durable starting intent is written before the native start call; only a verified successful start replaces it with an identity lease. Lease binds that identity to boot ID; a verified stopped new boot may discard previous boot lease. On the same boot, stale lease requires explicit `clear-lease` after verified stopped state. External mode never starts, stops or configures shared daemon. Real systemd user bus, cgroup, linger/reboot and stop behaviour need native testing. Do not enable units in production until passed.

```bash
python3 -B "$CBM" doctor
python3 -B "$CBM" health
python3 -B "$CBM" projects
systemctl --user status tokenmiser-cbm.service
journalctl --user -u tokenmiser-cbm-health.service -n 30
```

`doctor` reports static installation and passive status separately. Unknown is not healthy; overall `healthy` remains false until a full native health/acceptance contract is implemented. `health` succeeds only for observed persistent identity (liveness indication, not readiness of all projects). Neither performs MCP handshake or auto-start. `probe ROOT` is active and separate. Timer failures are local journald evidence. No telemetry export. Disk admission protects new managed indexing, not a quota or guarantee against external writers. Logs, indexes, WAL and backup data are sensitive. Observe disk space and retention locally; do not truncate active SQLite or remove WAL. Backup offline using operator-approved native procedure; restore/reindex test required. No automated backup/deletion policy.

## Restart and recovery

1. Drain all clients and stop new sessions. Stop timer and reconciliation before service; ensure no pending native job. Run status and inspect native evidence. Stop owned service only with matching lease. Never terminate unrelated daemon or process group. An externally started transient daemon after crash requires operator-coordinated stop and reconciliation.
2. If the daemon is confirmed stopped and lease is stale, run `clear-lease`. If uncertain, do not clear it or start competing process. On failed settings writes, use the owned empty-cache resume procedure in [installation](cbm-installation.md) if applicable; otherwise reconcile manually using verified CLI. Cache data retained.
3. For a file transaction interruption, run `recover`; private journal contains prior/staged bytes. It rolls back only matching staged values and preserves conflicting edits; conflict leaves journal for operator review. If interrupted during binary publication, a verified binary may remain; rerun plan. Native service and settings effects are outside this journal. No crash-atomic daemon lifecycle or settings transaction is claimed.
4. After verified settings, start the service, run reconciliation and check actual native watch status and route. Reconnect clients and verify effective tool permissions.

For boot before login, administrator may explicitly approve `sudo loginctl enable-linger "$USER"`; `loginctl show-user "$USER" -p Linger` verifies current state. Never toggle it automatically. Login-only startup is degraded for unattended boot. Without systemd, approved manual `service-start`/`service-stop` and `reconcile` remain possible, but removal of managed unit files currently requires actual `systemctl --user` state verification; manual recovery/removal on no-bus hosts is a gap.

## Remove

```bash
# Managed only, after draining clients:
systemctl --user disable --now tokenmiser-cbm-health.timer
systemctl --user disable --now tokenmiser-cbm-reconcile.service
systemctl --user disable --now tokenmiser-cbm.service
python3 -B "$CBM" remove
systemctl --user daemon-reload
```

External: `remove` only, never stop its daemon. Removal refuses remaining lease/active or enabled units and modified owned files. Only owned strict JSON entries are removed if unchanged, preserving other keys and later unrelated edits. An equivalent pre-existing client entry is tracked as a non-owned consumer. Detach it before removal to avoid breaking its launcher; TokenMiser never rewrites that entry. Codex/manual client entries must be removed by their owner. Cache settings, binary, graphs, directories and lingering intentionally retained. No global uninstaller. Preserve original immutable version for removal. Manual release change: drain, validated offline backup or approved rebuild plan, remove original integration, verify new binary and repeat native acceptance before new installation; no automatic migration. Do not infer database compatibility.

## Pending operations and local health

`doctor` includes pending settings, pending index count and lifecycle-lease status; it still does not establish full health. The timer and reconciliation unit have `PartOf=tokenmiser-cbm.service` to propagate systemd stop/restart operations; actual ordering, daemon cgroup and boot behaviour require the native VM test.

If startup times out, retain the starting intent, inspect native status and drain clients. Never infer ownership of a daemon merely from a successful command or a cache match. A pending intent without a confirmed identity cannot authorise stop. When native status proves stopped, `clear-lease` permits a deliberate retry.

`projects` exposes unresolved index intents. If a request may have reached the daemon, check actual native job status and graph integrity independently before running:

```bash
python3 -B "$CBM" clear-index-intent "$ROOT" --confirm-no-running-job
python3 -B "$CBM" reconcile
```

The confirmation is an operator attestation, not automatic job cancellation. Clearing it does not validate an index. Managed stop, removal and root revocation refuse unresolved index intents. Do not remove intent files manually. Reconciliation holds the cooperating lock, so new TokenMiser frontend launches fail closed during that operation and must use source fallback; existing native clients are not terminated.
