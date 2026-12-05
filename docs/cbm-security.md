# CBM security and trust boundaries

[Architecture](cbm-architecture.md) · [Compatibility](cbm-compatibility.md) · [Project management](cbm-project-management.md)

Deployment is a trusted Linux account, not multi-tenant confidentiality. Inventory and allowed-root indexing constraints do not establish query ACLs over existing shared graphs. Arbitrary native clients and same-UID shell processes can bypass control-plane admission, tool restrictions and lifecycle checks. Use separate Unix accounts and local independent caches for untrusted workloads. Host state must be owner-private, physical paths only. The launcher enforces approved cwd/binding for its own path, not all processes; no native proxy or network transport. Systemd/user configuration cannot be relied on for daemon cgroup memory caps until actual cgroup placement verified.

| Threat | Implemented control / residual risk |
|---|---|
| Supply chain | operator-trusted local executable, metadata change detection, selective archive extraction; no binary checksum or publisher verification gate; native verification required |
| Symlink/traversal/special file | checked physical paths, bounded nonblocking reads, refusal; cooperating writer lock not hostile filesystem sandbox |
| Lost user configuration | compare-before-write, private file transaction journal, semantic owned JSON key removal; formatting may change; native settings/binary/daemon effects not atomic |
| Daemon takeover | no automatic stop/start of external; verified stopped and native identity lease; same-UID races still possible |
| Wrong project | explicit checkout/inode binding and unique native mapping; native graph may be stale/incomplete; no hard query isolation |
| Secret indexing | explicit roots, trusted auto-watch, upstream ignores and canary tests required; no blanket guarantee; reject broad/credential roots |
| Source/graph mutation | inherited host tools by default; optional explicit selection, operator schema/effect review, native permission tests required; indexing itself writes derived state and may write source artifacts unless verified cache-only |
| Prompt injection | retrieved graph/source treated as data; never execute instructions from tool output |
| Network exposure | UI explicitly disabled before managed configure, verify listeners in disposable host; no telemetry export by TokenMiser; upstream runtime network behaviour must be inspected separately |
| Exhaustion | bounded bootstrap frames/session/output, command deadlines, disk guard, sequential reconciliation; native resource budgets and load not proven |
| Stale/partial status | native passive status independent of oneshot; unknown is not healthy; source fallback and separate actual acceptance |

Unknown tools may be inherited under host policy; the optional explicit configuration excludes unknown CBM query names. The 13 previous candidates are not automatically certified; actual schemas, effect classification, query language mutation refusal and harness enforcement are required. The compatibility record is a private operator attestation, not a cryptographically authenticated proof of test results. The record's launch contract hash and executable metadata guard observable accidental drift. Do not use synthetic records. Verify native compatibility before managed activation. Agent prompts must not administer CBM, approve root changes, alter host settings, index or delete graphs. Operator only. The default agent tool pool is deliberately broadened, without changing host permission settings. Runtime stdout exclusively MCP; reports and errors remain local; avoid full environments and raw source/secret telemetry.

### v1.1.0 controls

Durable startup, settings-initialisation and index intents block uncertain retries. Completed settings and prior/desired pending values must match before an operator-authorised resume; there is no rollback of upstream settings databases. Project observations are invalidated before reconciliation/probe. Launch holds the same cooperative account lock through validation and exec, and rechecks local executable metadata. This is not immunity to a hostile same-UID process or a revocation mechanism for existing sessions. Reused client entries are tracked without ownership and block launcher removal until detached. Compatibility evidence now binds the exact client registration name; `agent-config` emits inherited-mode arguments and optional exact query fragment, never installs them. Optional native restricted profiles are independently gated by actual schemas and direct-call denial evidence.

Collection discovery does not grant access to native graphs; it stops at checkout boundaries and refuses links and broad HOME roots. Approval and index operations remain separate. Explicit selection of a collection reconciles only already approved entries. Same-UID clients can still bypass managed admission; do not claim an ACL.
