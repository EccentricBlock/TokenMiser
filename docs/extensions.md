# Skills and MCP extensibility — v1.2.0

[Home](../README.md) · [Task Clerk](task-clerk.md) · [Security model](security-model.md)

The default suite is a trusted extensible foundation, not a sandbox. No TokenMiser-specific skill identity or MCP server allowlist applies to default installations. Claude Code supplies the available tools, approval policy, settings and server credentials. The installer neither registers arbitrary services nor grants permissions. New host tools may appear without regenerating an agent definition. Native `Skill` invocation is on demand; nothing is preloaded by a `skills:` field. Skills or services can execute commands, delegate, disclose information or mutate durable state, including from agents described as read-only. The operator explicitly accepts this exposure; scope instructions and native exclusions are not enforceable indirect-effect boundaries. See [Claude Code subagent tool controls](https://code.claude.com/docs/en/sub-agents).

| Roles | Requested default direct native exclusions |
|---|---|
| Investigator, Task Clerk | Edit, Write, Bash, Agent, NotebookEdit |
| Reviewer tiers | Edit, Write, Bash, NotebookEdit |
| Documentarian | Bash, Agent, NotebookEdit |
| Engineer and Diagnostics tiers | NotebookEdit |

All use inherited tool availability (`tools` omitted, `disallowedTools` names only above), permission mode `default`, no skill preloads. Other host tools may be inherited as well. Exact availability varies by client/runtime. No direct leaf Agent tool is intended, but skills may fork and MCP may delegate indirectly. Parent scope and independent acceptance remain unchanged.

```mermaid
flowchart TD
    A[Specialist assignment] --> B[Host available tool pool]
    B --> S[On-demand Skill]
    B --> M[MCP discovery and invocation]
    B --> N[Native tools minus direct exclusions]
    S --> V[Actual effects under host policy]
    M --> V
    N --> V
    V --> P[Requester verifies outcomes]
```

## Commands

```bash
python3 -B "$INSTALLER" install --agents all --dry-run
python3 -B "$INSTALLER" install --agents all
python3 -B "$INSTALLER" list
python3 -B "$INSTALLER" install --inherit-mcp
```

Fresh install inherits by default. Same-release reruns preserve recorded mode; `--inherit-mcp` restores inheritance and clears the optional exact task list. `--all-mcp-tools`, `--mcp-tools`, `--native-only`, `--task-tools` or `--no-task-tools` switch to explicit selection; the last two set/clear Task Clerk's list only, but selection mode applies across the suite. Optional explicit mode uses existing exact CBM names, native role-specific tools, Skill and ToolSearch; ToolSearch/Skill effects require live verification. `--native-only` excludes direct CBM, not explicit Task Clerk tools, which are cleared with `--no-task-tools`. These are not hard containment modes. Never assume a tool description is proof of effect. Permissions preview emits only optional exact CBM entries; no task-write approvals or inherited wildcard grants. `--mcp-server` names the optional explicit CBM registration. Default host inheritance does not need it.

For lossless task retrieval/extraction and routine task administration, use `/tokenmiser install Task Clerk`, then request an exact ticket operation through the applicable project-management skill and actual MCP backend. No task API adapter or server-name catalogue is needed. Test with synthetic tickets. Use direct graph retrieval and source verification as before. The optional trusted CBM host controller uses direct native clients with no compatibility or admission gate; the hardened mode retains its prior gates. Neither limits agents' use of other host services. See [runtime validation](runtime-validation.md).

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. This historical candidate had blocked managed operations; current experimental native-backed operation requires explicit registration, policy and per-snapshot validation. Existing historical gaps and live/empirical gates remain open; do not interpret offline fixture success as general publication authority or live acceptance.

Reviewer explicit mode retains `dontAsk`: Read, Grep, Glob, LSP, Agent, exact configured MCP queries, Skill, ToolSearch. Inherited mode remains `default`. The Agent grant is intentional, not target enforcement. Only Investigator is authorised; no other direct or indirect child. Denied/unavailable/unknown routing falls back to permitted reads or parent-managed discovery. Use independently verified host least privilege, read-only backends, filesystem and egress restrictions for hard confinement. No invented selectors or settings changes.
