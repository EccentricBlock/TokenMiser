# Unified TokenMiser management

[Home](../README.md) · [User guide](user-guide.md) · [CBM installation](cbm-installation.md)

`/tokenmiser` is an explicit Claude Code skill for managing local specialist definitions and optional account-level CBM integration. Place the extracted `tokenmiser` directory in the harness's discovered skill directory, then restart the session. In a shared layout use `.agents/skills/tokenmiser` with the existing `.claude/skills` alias. The installer does not install the management skill itself elsewhere; it runs from the extracted source. Direct CLI remains available. No automatic invocation, privilege escalation or migration.

```mermaid
flowchart TD
    U[Explicit operator request] --> S[TokenMiser skill]
    S --> A[Agent management reference]
    S --> B[CBM installation or management reference]
    S --> C[Repository management reference]
    A --> I[install.py: plan and ownership lock]
    B --> P[cbm.py: trusted native integration / opt-in hardened]
    C --> P
    I --> R[Verify result]
    P --> R
    R --> U
```

| Example chat request | Deterministic action |
|---|---|
| `/tokenmiser install Reviewer` | `install.py add --agents reviewer --dry-run`, then approved apply |
| `/tokenmiser list agents` | `install.py list` and optionally `check` |
| `/tokenmiser remove Documentarian` | `install.py remove --agents documentarian --dry-run`, then approved apply |
| `/tokenmiser configure CBM` | `cbm.py plan`, `install`, optional `--start --systemd` |
| `/tokenmiser discover repositories under ./repos` | `cbm.py discover ABSOLUTE_PATH` |
| `/tokenmiser add collection omen at ./repos` | `cbm.py collection-add omen ABSOLUTE_PATH`, discovery and approval of exact candidate paths |
| `/tokenmiser add these repositories` | `cbm.py register ROOT ... --dry-run`, then approved apply |
| `/tokenmiser list repos` | `cbm.py status` (local inventory), `projects --cwd ROOT` (native response) |
| `/tokenmiser index a repository` | `cbm.py index ROOT --cwd ROOT --confirm-index` |
| `/tokenmiser refresh collection omen` | Clarify discovery versus reindex; `discover --collection omen` or `--hardened reconcile --collection omen --refresh` (hardened only; trusted explicit indexing is separate) |
| `/tokenmiser CBM status` | `cbm.py status` |

Append `--target /absolute/harness-root` (the actual authorised root) to every installer command in the table and review alias warnings. See [operator setup](operator-setup.md). Trusted mode resolves aliases. Preview where available, obtain explicit approval for native or persistent effects, verify actual exit and state. The skill reads only relevant reference: [agent management](../references/agent-management.md), [CBM installation](../references/cbm-installation.md), [repository management](../references/repository-management.md), [CBM management](../references/cbm-management.md). Trusted mode requires no compatibility certification. The skill cannot fabricate compatibility evidence for hardened mode, bypass ownership conflicts or grant permissions automatically. Chat execution depends on the host LLM's actual tools and approvals; not a separate interactive program. Native integration and chat behaviour need live validation.

## Clean-release replacement

For a different product release, retain its original skill and run `install`, which upgrades an earlier installation ([upgrade and recovery](user-guide.md#clean-replacement-and-recovery)). The upgrade refuses what it cannot verify; the original owning installer is the fallback. `--ignore-hashes` overwrites edited managed files and needs explicit operator approval. CBM and knowledge are independent; this release does not change the trusted CBM component version or knowledge schema, so do not detach an existing integration or recreate its store merely to replace the agent installer. For a deliberately authorised legacy CBM transition or removal see [operations](cbm-operations.md). Preserve native binary, cache, graphs and unrelated settings.

## Optional sub-agent recorder

Recording is opt-in and independently owned. See [recorder](recorder.md) for hook lifecycle, clean replacement, privacy and validation.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).

Task Clerk handles delegated lossless reads and extraction as well as authorised administration. See [Task Clerk](task-clerk.md).

## Specialist authority
Engineer selection bundles Engineer-Advanced (explicit approval only, from the parent or a Coordinator within its brief's grant); both Reviewer tiers may request only Investigator discovery and Task-Clerk retrieval directly. Create-Plan and Build-Plan (the `tasks` group) request only Investigator and Task-Clerk, and a Coordinator dispatches workers under its brief's grant; see [task workflow](task-workflow.md). Parent retains independent acceptance. See [Engineer](engineering.md) for role constraints and [clean replacement](user-guide.md#clean-replacement-and-recovery) for lifecycle.

For schema-4 ownership and upgrade rollback details, see [evaluation harness](evaluation-harness.md#ownership-and-rollback).

See [read-only shell](readonly-shell.md) for v1.6-RC3 profile configuration, policy observations and current qualification limitations.

For shell-profile management, migration from RC1, and effective vs requested authority, see [shell profiles](readonly-shell.md). Deactivate using the owning release before replacing active guarded hooks.
