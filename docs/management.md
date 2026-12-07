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

Use explicit `--target /absolute/harness-root` on installer commands and review alias warnings. See [operator setup](operator-setup.md). Trusted mode resolves aliases. Preview where available, obtain explicit approval for native or persistent effects, verify actual exit and state. The skill reads only relevant reference: [agent management](../references/agent-management.md), [CBM installation](../references/cbm-installation.md), [repository management](../references/repository-management.md), [CBM management](../references/cbm-management.md). Trusted mode requires no compatibility certification. The skill cannot fabricate compatibility evidence for hardened mode, bypass ownership conflicts or grant permissions automatically. Chat execution depends on the host LLM's actual tools and approvals; not a separate interactive program. Native integration and chat behaviour need live validation.

## Clean-release replacement

For a different product release, retain its original skill and use its own installer for owned agent uninstall before replacing it. No in-place agent-manifest migration. CBM and knowledge are independent; this release does not change the trusted CBM component version or knowledge schema, so do not detach an existing integration or recreate its store merely to replace the agent installer. For a deliberately authorised legacy CBM transition or removal see [operations](cbm-operations.md). Preserve native binary, cache, graphs and unrelated settings.

## Optional sub-agent recorder

The recorder is **off by default** and independent of agent/CBM installation. Explicit enablement adds owned command hooks to project-local `.claude/settings.local.json`; it never alters global settings or agent prompts. Disable it using the original recorder before replacing the release; disable retains corpus data. See [recorder documentation](recorder.md) for commands, privacy, retention, hook correlation and live validation.

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. This historical candidate had blocked managed operations. Current experimental native-backed operation requires explicit registration, policy admission and per-snapshot validation; historical gaps remain open. Do not interpret offline schema or fixture success as publication authority or live model acceptance.

For v1.4.1, the existing Task Clerk handles delegated lossless reads and extraction as well as authorised administration. See [Task Clerk](task-clerk.md).

## v1.5.0
Engineer selection bundles Engineer-Advanced (explicit parent approval only); both Reviewer tiers may request only Investigator discovery directly. Parent retains independent acceptance. Clean replacement only: uninstall with prior owning installer, disable prior recorder hooks with their owning version if enabled, then install/reconfigure explicitly. No automatic state migration. See [Engineer](engineering.md).
