# CBM security and trust boundaries

[Architecture](cbm-architecture.md) · [Compatibility](cbm-compatibility.md) · [Project management](cbm-project-management.md)


## Trusted-account boundary (v1.5.1)

The operator trusts the host account, selected native executable and native configuration. Trusted mode is not a sandbox or an authentication boundary: no binary pin, permission tightening, checkout admission or compatibility certificate. Native CBM may expose all indexed projects to clients under the account and may auto-index/watch according to its existing configuration. Direct stdio registration avoids a TokenMiser runtime gate; TokenMiser introduces no listener or permission grants, but native CBM may expose its configured UI/listeners and native tools. Graph mutation remains an operator-only authority; no native settings are changed. Agent-level scope, source freshness/coverage verification, explicit query selectors, prohibition on graph mutation by workers and parent/operator ownership remain unchanged. Do not treat tool names or instructions as enforcement. Use host/server isolation separately when dealing with untrusted agents/accounts.

Retained operational protections concern owned configuration files: exact client-entry and unit ownership, collision refusal, compare-before-write, bounded reads/commands and recoverable file transactions. The same UID and cooperating writers are trusted; these checks are not hostile-race protection. Group-writable repo ancestors and binary symlinks are allowed; leaf configuration special files/hard links and unrelated ownership are refused rather than overwritten. Native version/build/cache consistency across live clients is enforced by the upstream implementation where supported, not by a TokenMiser preflight. Existing native settings, binary and data remain untouched by routine install/remove.

The following sections describe the **optional hardened mode**. Its stricter path, approval, launcher and project gates are not requirements of trusted/external operation.

Deployment is a trusted Linux account, not multi-tenant confidentiality. Inventory and allowed-root indexing constraints do not establish query ACLs over existing shared graphs. Arbitrary native clients and same-UID shell processes can bypass control-plane admission, tool restrictions and lifecycle checks. Use separate Unix accounts and local independent caches for untrusted workloads. Host state must be owner-private, physical paths only. The launcher enforces approved cwd/binding for its own path, not all processes; no native proxy or network transport. Systemd/user configuration cannot be relied on for daemon cgroup memory caps until actual cgroup placement verified.

| Threat | Implemented control / residual risk |
|---|---|
| Supply chain | operator-trusted local executable, metadata change detection, selective archive extraction; no binary checksum or publisher verification gate; native verification required |
| Symlink/traversal/special file | checked physical paths, bounded nonblocking reads, refusal; cooperating writer lock not hostile filesystem sandbox |
| Lost user configuration | compare-before-write, private file transaction journal, semantic owned JSON key removal; formatting may change; native settings/binary/daemon effects not atomic |
| Daemon takeover | no automatic stop/start of external; verified stopped and native identity lease; same-UID races still possible |
| Wrong project | explicit checkout/inode binding and unique native mapping; native graph may be stale/incomplete; no hard query isolation |
| Secret indexing | explicit roots, trusted auto-watch, upstream ignores and canary tests required; no blanket guarantee; reject broad/credential roots |
| Source/graph mutation | selected MCP access; explicit role-native requests by default, operator schema/effect review, native permission tests required; indexing itself writes derived state and may write source artifacts unless verified cache-only |
| Prompt injection | retrieved graph/source treated as data; never execute instructions from tool output |
| Network exposure | UI explicitly disabled before managed configure, verify listeners in disposable host; no telemetry export by TokenMiser; upstream runtime network behaviour must be inspected separately |
| Exhaustion | bounded bootstrap frames/session/output, command deadlines, disk guard, sequential reconciliation; native resource budgets and load not proven |
| Stale/partial status | native passive status independent of oneshot; unknown is not healthy; source fallback and separate actual acceptance |

Unknown tools may be inherited under host policy; the optional explicit configuration excludes unknown CBM query names. The 13 previous candidates are not automatically certified; actual schemas, effect classification, query language mutation refusal and harness enforcement are required. The compatibility record is a private operator attestation, not a cryptographically authenticated proof of test results. The record's launch contract hash and executable metadata guard observable accidental drift. Do not use synthetic records. Verify native compatibility before managed activation. Agent prompts must not administer CBM, approve root changes, alter host settings, index or delete graphs. Operator only. The default agent tool pool is deliberately broadened, without changing host permission settings. Runtime stdout exclusively MCP; reports and errors remain local; avoid full environments and raw source/secret telemetry.

### v1.1.0 controls

Durable startup, settings-initialisation and index intents block uncertain retries. Completed settings and prior/desired pending values must match before an operator-authorised resume; there is no rollback of upstream settings databases. Project observations are invalidated before reconciliation/probe. Launch holds the same cooperative account lock through validation and exec, and rechecks local executable metadata. This is not immunity to a hostile same-UID process or a revocation mechanism for existing sessions. Reused client entries are tracked without ownership and block launcher removal until detached. Compatibility evidence now binds the exact client registration name; `agent-config` emits inherited-mode arguments and optional exact query fragment, never installs them. Optional native restricted profiles are independently gated by actual schemas and direct-call denial evidence.

Collection discovery does not grant access to native graphs; it stops at checkout boundaries and refuses links and broad HOME roots. Approval and index operations remain separate. Explicit selection of a collection reconciles only already approved entries. Same-UID clients can still bypass managed admission; do not claim an ACL.
