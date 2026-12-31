# CBM acceptance and release evidence

[Compatibility](cbm-compatibility.md) · [Source specification](specifications/cbm-persistent-daemon-v1.1.md) · [Installation](cbm-installation.md)


## Trusted-host release validation (v1.5.1)

Run `python3 -B -m unittest discover -s tests -p test_cbm_trusted.py -v` for the trusted path. The fixtures include RC metadata compatibility, legacy import, systemd fragment/override checks, unit-only detach, mode drift, explicit XDG propagation, error payloads and adjustable index deadline. They use temporary account-like directories, a synthetic executable speaking real stdio JSON-RPC, actual Git fixtures and mocked systemd outcomes. They do not run native CBM or a real user manager. Verify on an authorised disposable native Linux environment or explicitly approved target: selected binary (including different versions), consistent cache/runtime across clients, native status/start/stop, graph preservation, effective client registrations and MCP query, worktree/non-Git support, async completion, final-client disconnect, startup after reboot/login with existing linger configuration, daemon crash/recovery, and unit removal while other native clients remain. Record failures and unsupported capabilities rather than blocking all integration. These live checks are **not run** in this build environment; no native compatibility or production readiness is claimed.

The T01–T50 matrix below belongs to the retained **hardened** workflow, not ordinary installation. Its historical findings and outstanding native gates remain unchanged. Hardened commands require `--hardened` when using the current source CLI.

All native acceptance remains **NOT RUN** in this development environment (root container, supervisord as PID 1, native binary absent, outbound DNS/download unavailable). Mock/synthetic tests are not native interoperability. This is an implementation preview, not production-ready approval. The specification's P0 release gate remains open. Use a disposable Ubuntu systemd VM and non-root account; do not operate on live caches or clients during testing. Use synthetic Git roots, including same-basename clones, nested/ignored/credential canaries, worktree, dirty/untracked/renamed/deleted files and an unapproved root. Do not use production secrets. Record exact tag, commit, architecture, actual local build and operator trust/provenance decision, commands, exit statuses, boot ID, harness versions and sanitised observations. No arbitrary sleeps; use bounded polling and native evidence.

## Native runbook

1. Obtain a trusted local build; record publisher verification if performed, not as an installer gate. Review tagged help/source/config/tools, not mutable main. In disposable account prepare separate 0700 cache/runtime and config JSON `{"ui_enabled":false}` before any native invocation, disable network access if required, inspect actual listening sockets. Use `cbm_preflight.py` for bounded CLI and schemas evidence. Verify passive `daemon status` against stopped state without creating a daemon/cache/watch. Inspect settings list/readback and supported policy keys, effect of config command before/after startup, full persistent identity. If native status cannot prove ownership/persistence, managed approval is blocked.
2. Verify direct native stdio framing, tools/list pagination, schemas and returned data. Test each candidate query, graph write rejection, actual index effects (including source-side `.codebase-memory` artifacts), allowed roots, ignored canaries and auto-watch of both indexed/unindexed unapproved cwd. Explicitly establish cache-only index and post-disconnect watch probe; do not infer from CLI examples. Capture native `list_projects` identity and path, watch and terminal result fields. Verify configuration and native build/cache/runtime conflicts. Record unknown tools as denied.
3. Validate systemd user units on disposable host using `systemd-analyze --user verify`, native start/persistent identity, cgroup placement, final-client exit, deliberate daemon crash vs active oneshot, passive health, coordinated shutdown and restart, stopped service not resurrected by timer. Verify recovery and journal conflicts. Test reboot with approved lingering and before any interactive client, capture boot ID and watches after reconciliation. Test without lingering and no-systemd manual path, record limitations. Never use `pkill` or guessed PID files.
4. Build reviewed compatibility record only from actual evidence; run managed plan/apply/approve/configure, then enable units and reconcile approved roots. Test two actual concurrent native harnesses sharing one daemon and correct project IDs, opposite exit order, actual Claude CLI, remote extension, native VS Code, Codex and custom client. Check each actual version, config scope, cwd, trust/permissions and every eligible agent direct call; blocked mutations and unknown tools. Where hard effect restrictions are required, prove enforcement externally. Observe dirty edits, branches, deleted/moved roots and missing watches. `route` is advisory; verify current source.
5. Test low disk, large indexing, timeouts, async failure (unsupported by current synchronous implementation), interrupted config/file transaction and existing client concurrent edits. Record precise failures, partial states, recovery and preserved graph integrity. Test manual release change with backup/rebuild and removal preserving unmanaged clients/settings. Benchmark separately; no fixed token savings.

## Acceptance matrix

Native column is not-run for every P0 scenario. The offline column identifies exercised or partial implementation tests; it is not a native pass. For complete original expected assertions read the source specification. Add actual native evidence before changing status.

| ID | Scenario | Offline coverage / implementation | Native |
|---|---|---|---|
| T01 | clean/repeated apply | fixture staging/reuse/idempotence; service activation gated | not run |
| T02 | compatible/incompatible binary | local executable reuse/metadata drift tests | not run |
| T03 | download/checksum/architecture | local safe extraction tests; no checksum gate in `cbm.py` (operator decision) and no automatic download; the opt-in `install.py --install-cbm` pin, size, redirect and architecture refusals are tested with local fixtures | not run |
| T04 | paths and malformed configuration | spaces/link/FIFO/archive/JSON tests | not run |
| T05 | concurrent changes | lock/recovery conflict tests; no hostile-race guarantee | not run |
| T06 | lifecycle/transient | mocked lease/start/refusal tests | not run |
| T07 | boot with lingering | unit rendering only | not run |
| T08 | no systemd/linger | manual path documented; removal without bus gap | not run |
| T09 | simultaneous harnesses | no native daemon available | not run |
| T10 | same basename | synthetic explicit ID/path ambiguity tests | not run |
| T11 | client shutdown | synthetic owned frontend close tests | not run |
| T12 | daemon death | passive status/lease mocked; kill not tested | not run |
| T13 | cache/runtime/build mismatch | inherited env/local identity tests | not run |
| T14 | dirty/rename/branch | Git observation and source fallback, no native refresh test | not run |
| T15 | missing/broken project | sequential reconciliation failure handling; native not tested | not run |
| T16 | worktrees/clones | ordinary checkout identity enforced, worktree unsupported | not run |
| T17 | canaries/root | broad and symlink rejection fixtures; native ignore not tested | not run |
| T18 | read-only/malicious tool content | default inheritance and optional explicit selection; actual effect restrictions depend on host | not run |
| T19 | unsupported/timeout | synthetic MCP malformed/wrong-id/deadline tests | not run |
| T20 | resources | synthetic low-disk guard, sequential indexing; actual load absent | not run |
| T21 | manual release/recovery | no migration, operator backup/rebuild runbook | not run |
| T22 | remove/reinstall | external removal/owned JSON preservation tests; managed unit removal live absent | not run |
| T23 | actual harness clients | strict JSON fixtures/TOML template; reviewed registration binding; all live integrations unverified | not run |
| T24 | direct subagent access | existing static agent definitions; live calls outstanding | not run |
| T25 | UI/telemetry | empty cache UI disable fixture; native listeners/network unknown | not run |
| T26 | watch disconnect/restart | guarded native status check, no actual watcher | not run |
| T27 | benchmark P1 | not measured | not run |
| T28 | external ownership | mocked refusal and removal tests | not run |
| T29 | first CLI/GUI | canonical environment/exec launcher; actual launch host unverified | not run |
| T30 | passive doctor | mocked stopped status/no handshake | not run |
| T31 | orphaned oneshot | mock status/boot-aware lease; native recovery unverified | not run |
| T32 | intentional stop | unit rendering/no restart; actual systemd unverified | not run |
| T33 | unapproved cwd auto-watch | trusted policy documented; native admission test required | not run |
| T34 | revocation/replacement | fixture inode replacement/revocation | not run |
| T35 | interrupted installer | journal rollback/conflict and complete-journal validation, startup/settings intent recovery tests; native effects not atomic | not run |
| T36 | inherited runtime | conflict fixture | not run |
| T37 | malformed/notifications/stderr | synthetic protocol fixture tests | not run |
| T38 | async/duplicate jobs | synchronous-only gate; durable intent prevents uncertain resubmission; async unsupported | not run |
| T39 | multi-root/IDs | explicit route and ambiguity tests | not run |
| T40 | unknown/ADR/mutation | exact name/subset and optional restricted-profile schema gate; actual native enforcement absent | not run |
| T41 | concurrent source edit | advisory Git observation; no snapshot claim | not run |
| T42 | first-run UI | synthetic UI disabled; actual network listener not tested | not run |
| T43 | boot missing/large repo | separate reconciliation unit, no real boot | not run |
| T44 | low disk/WAL | guard test, no destructive cleanup; native integrity not tested | not run |
| T45 | opposite exit order | bootstrap closes only frontend; concurrent native sessions unverified | not run |
| T46 | user config changes | semantic key removal fixture and journal conflict | not run |
| T47 | disabled/missing/denied | disabled and local executable/gate tests, retained existing agent suite | not run |
| T48 | actual agent permission inventory | static templates only; live calls outstanding | not run |
| T49 | stale/ignored/language | explicit source fallback; native coverage canaries untested | not run |
| T50 | comparative benchmark P1 | not measured | not run |

## Offline regression commands

```bash
python3 -B -m unittest discover -s tests -p test_cbm.py -v
python3 -B -m unittest discover -s tests -v
```

Release must not claim P0 completion until every applicable native acceptance is passed, unimplemented gaps addressed or explicitly approved deviations, and no unresolved high-risk defects. See [current limitations and evidence policy](limitations.md) and actual the external release evidence.

### Additional v1.1.0 regression scenarios

| Scenario | Offline expected result | Native |
|---|---|---|
| Startup response lost after intent | Pending lease blocks retry/stop, explicit stopped recovery | not run |
| Settings write committed before timeout | Explicit resume observes desired value, does not repeat | not run |
| Native settings conflict on resume | Preserve change, keep intent | not run |
| Interrupted reconciliation or failed probe | No old mapping remains usable | not run |
| Index timeout and second reconcile | No second submission; operator confirmation required | not run |
| Unowned equivalent client | Removal refused until consumer detached | not run |
| Native restricted profile | Reviewed schema subset and effect evidence required | not run |
| Concurrent launch and inventory edit | Cooperating lock refuses launch | not run |

Read `tests/test_cbm.py` and the external release evidence for concrete test identities. Native tests must additionally simulate each uncertain operation on disposable native processes and validate effects, not just fixture assertions.

## v1.1.2 management extensions

Offline `tests/test_management_v112.py` covers local binary recognition without a version pin, read-only collection discovery and deduplication, explicit bulk registration/rollback on invalid input, named collection persistence and external refusal, targeted selection and agent tool scope. Native T01–T50 gates remain unchanged and unrun; test the actual installed executable, systemd lifecycle, collection indexing, watcher behaviour and effective permissions before production deployment. No native claims follow from staging or fixture success.
