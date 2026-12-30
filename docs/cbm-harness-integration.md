# CBM multi-harness integration

[Installation](cbm-installation.md) · [Project routing](cbm-project-management.md) · [Compatibility](cbm-compatibility.md)


## Trusted and external modes (v1.5.1)

Use the native frontend directly; no TokenMiser runtime launcher or fixed cwd. Existing equivalent entries are reused without claiming ownership. Review actual user/project/profile scope to avoid duplicate registrations across files. `client-config` emits all templates; `configure --harness KIND` emits one without writing. Specify the exact file to merge deliberately:

Set `HARNESS` to the actual authorised physical harness root before running installer commands.

```bash
python3 -B "$CBM" client-config
python3 -B "$CBM" configure --harness claude --config /absolute/path/to/claude-config.json
python3 -B "$CBM" configure --harness vscode --config /absolute/path/to/mcp.json
python3 -B "$CBM" configure --harness cursor --config /absolute/path/to/mcp.json
python3 -B "$CBM" configure --harness codex --config /absolute/path/to/config.toml
```

Claude/Cursor use `mcpServers`, VS Code `servers`. JSON merges require strict JSON (not JSONC), preserve other keys semantically, preserve mode, and may normalise formatting. Codex file merge uses Python 3.11+ `tomllib`, preserves existing bytes/comments and appends an owned exact TOML block, checking non-owned TOML semantics during both merge and removal; on Python 3.9–3.10 use the template/manual merge. Custom clients use the generated native command/args/environment entry. New manifests include explicit effective XDG configuration/cache defaults in generated environment settings. Existing equivalent default-location registrations are reused without ownership; native options and scope outside the selected file remain operator-managed. No hooks, permissions, skills or global settings are changed automatically. Same-name or detected same-binary conflicts are reported instead of overwritten. On removal only exact owned entries are detached; subsequent unrelated settings are retained. Manually merged or pre-existing entries remain unowned. Actual client discovery and schema compatibility must be checked in the client; explicit files are not automatically searched across scopes. No automatic host trust grants. Project selectors must use the native schema and actual graph ID, independently verified by the requester. See [security](cbm-security.md).

The following sections describe **hardened-only** configuration and routing; use `--hardened` on those CBM commands.

Default recommendation: configure Claude Code user scope on the Linux host first (including its remote extension only after verifying the extension uses that configuration); then Codex, native VS Code and custom harnesses only when actually used. Keep existing orchestrator/unit-of-work definitions unchanged until separately authorised. Inspect actual loaded roster and propose exact permission changes, never silently edit unrelated agents. All twelve managed definitions already support exact query names; use only the reviewed supported subset and actual registration name, not broad approvals. No automatic global permission or trust changes.

```bash
python3 -B "$CBM" --hardened client-config
```

This emits strict JSON examples for Claude (`mcpServers`), native VS Code (`servers`), a Codex TOML snippet and a custom stdio entry. Output is an example, not proof of any installed schema. The launcher is `python -B <private-host-state>/cbm.py launch`; it validates local identity/compatibility, passive persistent readiness and current observed project mapping, then execs the native CBM binary. No stdout diagnostics. Cwd must exactly equal the approved checkout (not home or a multi-repo harness root); `TOKENMISER_CBM_TASK_ROOT`, if provided, must equal actual cwd. A client that launches global servers from home or a different workspace is unsupported until an explicit per-task host binding is implemented and tested. No model-generated path guessing. Native clients that do not use this launcher are trusted outside this control plane.

After native verification and successful `route ROOT`, strict-JSON publication is opt-in:

```bash
python3 -B "$CBM" --hardened publish --kind claude --config /absolute/path/to/reviewed/claude-config.json
# Or a verified native VS Code MCP profile, not Claude's extension config:
python3 -B "$CBM" --hardened publish --kind vscode --config /absolute/path/to/reviewed/mcp.json
```

The exact config path **and registration name** must be in the compatibility record's harnesses section. Existing identical entries are reused without ownership but tracked as consumers (detach manually before removing the launcher); conflicts or duplicate same-binary registrations are refused. Strict JSON is parsed with duplicate-key rejection; JSONC/comments are refused rather than stripped. Other JSON keys and subsequent user changes are retained semantically; formatting may change. Config file parents must already exist. Inspect all effective user/project/profile scopes for duplicate logical servers; automatic discovery across scopes is not implemented. Use `--name` to preserve an explicitly approved registration; set the same `--mcp-server` in the agent installer. Default `codebase-memory-mcp` matches the existing package. Codex TOML is generated for manual merge (do not replace existing config or comments). Custom harness must spawn argv without shell, preserve cwd, perform MCP handshake, bound results, respect cancellation and close only its frontend. Actual client schemas, Remote SSH host, inherited tool access and trust prompts must be verified separately.

## Enable agent queries after actual enforcement is proven

The agent installer defaults to inherited MCP access; a deliberately narrowed optional configuration can use the following commands after actual tool tests:

```bash
INSTALLER=.agents/skills/tokenmiser/scripts/install.py
python3 -B "$INSTALLER" install --target "$HARNESS" --native-only --update-agents-md --dry-run
# Apply the reviewed command without --dry-run.
# Later, use actual approved tool names (illustrative subset only):
python3 -B "$INSTALLER" install --target "$HARNESS" --mcp-server codebase-memory-mcp \
  --mcp-tools list_projects index_status search_graph --dry-run
python3 -B "$INSTALLER" permissions --target "$HARNESS"
```

Check `/mcp`, `/agents` and actual tool calls in each eligible specialist, including blocked `index_repository`, graph mutation/ADR writes, deletion, unknown tools and shell bypass. The default requests explicit native tools and an experimental inherited MCP selector; verify actual named-server exposure and use host permission policy if hard restrictions are required. If the client cannot enforce the boundary, keep restricted agents native-only. Parent orchestrator and unit-of-work may require their own explicitly reviewed tool configuration. Never approve wildcard MCP permissions. Pass `route ROOT` output as explicit native project binding to the task; use actual schema's `project` parameter when present and verify scope. If binding is unavailable, stale or ambiguous, fall back to source.

### Exact reviewed agent configuration

```bash
python3 -B "$CBM" --hardened agent-config
```

This verifies the approved Claude entry is actually present and daemon readiness is observed. The output `installer_args` recommends `--inherit-mcp`; `optional_explicit_args` contains the exact reviewed CBM server/subset if explicitly requested. Review them, append them to a dry-run `install` command, and use `permissions.allow` only as a proposed fragment. No automatic agent changes or global permission approvals occur. Do not enable restricted agents without native denial tests.

Optional native restricted profiles are described in [compatibility](cbm-compatibility.md). They require actual supported profile schemas and enforcement evidence; they do not make the shared account a project ACL. Operator bootstrap uses the full reviewed native interface separately; ordinary frontend launch uses the reviewed profile.
