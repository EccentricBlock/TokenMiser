# CBM compatibility and native release gate

[Installation](cbm-installation.md) · [Validation](cbm-validation.md)

## Candidate release and provenance

Default candidate: [official v0.11.0 release](https://github.com/DeusData/codebase-memory-mcp/releases/tag/v0.11.0), [commit 8972ea69c6ad94b1ef1d4ffbf0a92d78d2db1798](https://github.com/DeusData/codebase-memory-mcp/commit/8972ea69c6ad94b1ef1d4ffbf0a92d78d2db1798). GitHub reports the release immutable and the commit verified. The official release notes publish the following **executable**, not archive, SHA-256 hashes:

| Architecture | SHA-256 |
|---|---|
| Linux x86_64 | `a831cdcafaed7b1f7c23ce996a72a035f2188d7e20e9a18f39ec4b2d4e3302a6` |
| Linux aarch64 | `7812062c19030de15ae21ec2d30746447bb2c27bc72f3bf21924ba0e2dacd7e0` |

Reference: [tagged configuration](https://github.com/DeusData/codebase-memory-mcp/blob/v0.11.0/docs/CONFIGURATION.md), [tagged README](https://github.com/DeusData/codebase-memory-mcp/blob/v0.11.0/README.md), [tagged tools summary](https://github.com/DeusData/codebase-memory-mcp/blob/v0.11.0/docs/llms.txt), [MCP specification](https://modelcontextprotocol.io/specification/). Source reviewed online, not compiled or executed. Main branch differs from the tag, including newer worktree/watch controls. The tag documentation does not establish every required setting or post-disconnect watch contract. No binary release has been certified for managed use by TokenMiser. Alternate installed releases may be explicitly approved with exact digest/provenance; no automatic replacement. Check archive hashes from official `checksums.txt`; verify available GitHub build attestations or Sigstore evidence against the upstream publisher using the release's instructions. A matching digest is integrity evidence, not independent authenticity.

## Compatibility record

Copy `cbm-compatibility.example.json`. Nulls/empty fields intentionally fail validation. Do not use synthetic test records outside tests. Capture real evidence on a disposable Linux non-root account, pinned binary and isolated cache/runtime, with no existing clients. `scripts/cbm_preflight.py` captures bounded help/version/status/config outputs and optionally actual MCP tool input schemas. It is an active native diagnostic, **not** a passive doctor; the commands themselves may create processes. The operator must validate UI-disabled configuration and isolate the account before invoking it. Do not approve solely from this output.

```bash
python3 -B scripts/cbm_preflight.py --help
# From disposable account with manually prepared private cache/runtime and UI disabled:
python3 -B scripts/cbm_preflight.py --binary "$BINARY" --sha256 "$VERIFIED_BINARY_SHA256" \
  --cache "$DISPOSABLE_CACHE" --runtime "$DISPOSABLE_RUNTIME" --root "$SYNTHETIC_GIT_ROOT" \
  --confirm-disposable-account --schemas > "$PRIVATE_REPORT"
```

Prepare the report using `umask 077`; retain local only. Verify actual version/help before operating. Use [validation](cbm-validation.md) to prove effects, not merely names. `approve` stores a private hash-bound record; it does not certify the operator's assertions. A native status contract that cannot distinguish persistent from transient mode and yield an observed stable daemon generation/identity is unsupported. Do not fabricate PID semantics. `status.stopped` and `status.persistent` require actual exit codes and full-match regular expressions; persistent must include named `identity` capture from verified native status. Only trusted operator authors patterns; untrusted inputs are not accepted as evidence. Patterns should be short, anchored by fullmatch, simple and non-pathological.

Required fields:

| Field | Source / acceptance |
|---|---|
| release, architecture, sha256 | exact approved binary |
| contract_sha256 | printed by plan; binds UID/cache/runtime/binary/env/policy |
| provenance | actual publisher verification method and reference |
| evidence | named nonempty references to reviewed native checks |
| protocol | version actually negotiated with native stdio |
| schemas | actual tools/list inputSchema objects, exact comparison during bootstrap |
| query_tools | reviewed nonempty subset of the 13 existing names; unknown and mutation tools denied |
| status | verified native full-match stopped/persistent exit/output contract |
| settings | managed: exact trimmed stdout for each desired config get; verify corresponds to requested value |
| index_args | reviewed synchronous cache-only arguments; no repo_path/project override, no async submission |
| mapping | actual `list_projects.projects` row path/name field paths (`project_path`, `project_id`), `index_status` field path and value (`watch_field`, `watch_value`), terminal index response values (`indexed_status`) |
| harnesses | keyed `claude` or `vscode` for JSON publication; exact config path (`config`), exact server name (`registration`) plus reviewed `evidence` reference including version, host, permissions and scope |

Managed evidence keys: `passive-status`, `status-identity`, `settings-readback`, `ui-disabled`, `canonical-environment`, `watch-after-disconnect`, `cache-only-index`, `admission-canaries`, `schema-effects`, `systemd-lifecycle`. External requires `passive-status`, `canonical-environment`, `ui-disabled`, `schema-effects`, still requires actual project mapping, schemas and status contract. Record references must be supported by evidence; structural presence is not proof. If a field mapping or required effect cannot be represented by the reviewed native interface, do not approve; maintain an explicit release-specific adapter in a later TokenMiser release. No auto-migration.

## Compatibility matrix (development evidence)

| Surface | Version / evidence | Status |
|---|---|---|
| Native CBM v0.11.0 x86_64/aarch64 | published hashes and tagged docs, no artifact fetched | candidate only |
| Alternate installed CBM | explicit operator evidence required | unverified |
| Ubuntu real systemd / reboot / lingering | development PID 1 supervisord, root container | not run |
| Claude Code CLI | strict JSON adapter and existing project agent tool allowlist | native not run |
| Claude Code Remote SSH extension | same remote account, actual extension configuration unknown | native not run |
| Codex CLI | generated TOML example, no merge writer | native not run |
| Native VS Code MCP | strict JSON `servers` adapter, JSONC refused | native not run |
| Custom harness | generated launcher and bounded bootstrap client | synthetic protocol tests only |
| Python | 3.13 runtime | tested in container |

Native acceptance requires actual binaries/harness versions, protocols, schemas, effect evidence and systemd behaviour. No compatibility record is pre-approved. A supported query subset may be smaller than the original thirteen. Keep restricted agents native-only until actual permissions can be enforced; do not use wildcard approval. The pinned candidate might fail the newer specification's required settings or daemon semantics; that is a blocker, not justification to relax the checks.

## v1.1.0 profile and release review

The upstream maintainer documented server-enforced `--tool-profile=scout` and `--tool-profile=analysis` in [issue #1100](https://github.com/DeusData/codebase-memory-mcp/issues/1100). This is candidate functionality, not proof for the operator's installed binary. `frontend_args` is either empty (full native surface; harness enforcement required) or one of those exact flags. When nonempty, require `evidence["frontend-profile"]` and `frontend_schemas`: actual profile tools/list schemas, all names in the fixed reviewed query candidates, all approved query tools exposed, and each schema exactly matching the full-interface counterpart. `cbm_preflight.py --schemas --tool-profile scout` can collect candidate profile schemas; run without profile separately for the full surface. `probe ROOT` compares both when configured. Actual forbidden direct calls must be tested; listing only query names is insufficient. Profiles are optional and never guessed.

The official [v0.12.1 release](https://github.com/DeusData/codebase-memory-mcp/releases/tag/v0.12.1) is a newer candidate than the retained v0.11.0 pin. Its [tagged configuration reference](https://github.com/DeusData/codebase-memory-mcp/blob/v0.12.1/docs/CONFIGURATION.md) documents `watch_non_git` and resource settings, but does not establish `ignore_worktrees`; nor does documentation alone establish the required persistent watch-after-disconnect and status identity semantics. Do not downgrade the installed binary or relax a mandatory policy silently. Supply the actual installed release and verified binary digest/provenance. A release that cannot establish the required policy or ownership semantics remains unsupported for managed activation. Native approval still requires real evidence.
