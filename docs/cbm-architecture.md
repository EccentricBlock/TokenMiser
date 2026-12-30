# CBM architecture

[Home](../README.md) · [Installation](cbm-installation.md) · [Security](cbm-security.md)


## Trusted-host architecture (default when enabled)

```mermaid
flowchart TD
    O[Authorised operator] --> T[Trusted CBM CLI and optional startup unit]
    T --> M[Local advisory inventory and ownership manifest]
    T --> D[Native daemon lifecycle when requested]
    A[Claude / Codex / VS Code / Cursor / custom] --> F[Native stdio frontend]
    F --> D
    D --> G[Existing graph cache and native watches]
    W[TokenMiser specialist] --> A
    W --> N[Current source verification and fallback]
```

Trusted state lives separately at `~/.config/tokenmiser/cbm-trusted`. The native executable is not copied, pinned or placed behind a launcher. Every harness uses the actual native binary and its normal cwd. New manifests record effective XDG config/cache paths and explicitly selected cache/runtime paths, shared in generated configs and the startup unit; keep all clients on the same effective native environment and build. TokenMiser does not overwrite native settings or manage automatic watches. Local registered roots/collections are advisory, not an ACL. The startup controller is an optional systemd user oneshot with `RemainAfterExit=yes`; it has no `ExecStop` or health timer and does not supervise daemon death. Systemd can still stop processes in its cgroup; no non-interruption guarantee. Startup and runtime effects are not certified by offline fixtures.

The following architecture describes only the **retained hardened mode**. Its launcher, approval, leases and routing do not apply to trusted/external mode.

An optional host control plane is separate from the project-local agent installer. The managed launch path is a Python exec launcher, not an MCP proxy: it checks approved configuration, current checkout binding and passive native daemon state, then replaces itself with the native executable preserving stdio/cwd. The bootstrap session is used only for operator registration and verification. Each participating hardened harness uses its own native frontend; a shared UID and compatible binary/cache/runtime are prerequisites for sharing the upstream daemon. Actual native sharing remains unverified.

```mermaid
flowchart TD
    O[Operator] --> C[CBM control plane]
    C --> M[Private manifest, approval record, journal and intents]
    C --> S[Managed systemd startup controller]
    C --> R[Approved inventory and observed routing]
    S --> D[Native CBM daemon]
    C --> B[Bounded operational MCP bootstrap]
    B --> D
    A[Claude, Codex, VS Code, custom harness] --> L[Verified native exec launcher]
    L --> F[Independent native stdio frontend]
    F --> D
    D --> G[Local project graphs and watches]
    H[Twelve TokenMiser agents] --> A
    H --> N[Current source fallback and evidence]
```

```mermaid
sequenceDiagram
    participant O as Operator
    participant C as Control plane
    participant F as Files/journal
    participant D as Native daemon
    O->>C: plan (no writes)
    O->>C: apply (stage only)
    C->>F: compare-before-write and journal
    O->>C: approve reviewed compatibility
    O->>C: configure and explicit service start
    C->>F: record startup intent after stopped check
    C->>D: start native daemon
    C->>D: verify persistent identity
    C->>F: boot-bound lifecycle lease
    O->>C: reconcile approved roots
    C->>F: invalidate old observations and record index intent
    C->>D: bounded native MCP session
    C->>F: observed project mapping
    O->>C: publish reviewed client entry
```

`cbm.py` implements control-plane operations; `cbm_state.py` provides private bounded reads, advisory lock and recovery; `cbm_protocol.py` handles bounded stdio bootstrap; `cbm_preflight.py` collects candidate observations in a disposable account. Host state resides under `~/.config/tokenmiser/cbm/`, units under `~/.config/systemd/user/`. The project installer now records the MCP inheritance option; host ownership is independent. Host settings/indexes and workspace agent definitions have independent lifecycles. Remove only owned integration, not shared binary or cache. A staged state is never healthy; native and actual harness acceptance gates remain separate.

```mermaid
flowchart TD
    A[Verify approved checkout and daemon] --> B[Invalidate old routes]
    B --> C[Resolve native project]
    C --> D{Index needed?}
    D -->|No| W[Verify watch and mapping]
    D -->|Yes| E[Persist submission intent]
    E --> F[Execute bounded synchronous index]
    F --> G{Terminal success?}
    G -->|No or unknown| H[Keep intent, refuse replay]
    G -->|Yes| I[Clear intent]
    I --> W
    W --> P[Persist root observation]
    H --> Q[Operator verifies terminal state]
    Q --> R[Explicit clear and reconcile]
```

Host state adds `index-intents.json` and `settings-intent.json` when needed, plus a `starting` lifecycle lease until native ownership is confirmed. These intents prevent unsafe retries; they do not make native SQLite effects atomic. The approved native frontend profile, if any, does not change the operator bootstrap interface.
