# CBM compatibility and native approval

[Installation](cbm-installation.md) · [Validation](cbm-validation.md)


## Applicability in v1.5.1

This certification record is **only for explicit hardened mode** (`cbm.py --hardened ...`). Trusted and external modes accept any operator-selected executable; unsupported optional features are reported when requested. They do not create, read or require this record. `capabilities` performs active MCP tool-schema discovery; `status` reports native version/daemon output; `verify` makes a representative query. Neither is certification. Do not fabricate hardened approval or infer native/systemd acceptance from fixtures. See [trusted installation](cbm-installation.md).

Any operator-trusted local CBM build may be staged. Upstream [release history](https://github.com/DeusData/codebase-memory-mcp/releases), [configuration](https://github.com/DeusData/codebase-memory-mcp/blob/main/docs/CONFIGURATION.md) and [MCP specification](https://modelcontextprotocol.io/specification/) are references; inspect documentation for your actual build. Earlier v0.11.0 and v0.12.1 candidates were never native-certified. There is no automatic installation, version selection, download or replacement. The opt-in `install.py --install-cbm` fetches a single pinned release ([installation](cbm-installation.md#optional-pinned-download-with-the-installer)); it creates no compatibility record and certifies nothing.

## Compatibility record

TokenMiser v1.2.0 has no CBM binary/artefact digest or release pin gate. Use your operator-trusted local executable and record the actual version observed in a disposable environment. Optional release/provenance strings are assertions, not publisher authentication. Local executable metadata (device, inode, size, timestamps, mode) detects observable changes after staging; this is not a security guarantee against hostile same-UID processes. The managed-file, compatibility-record and canonical-contract hashes remain for ownership/state integrity.

Copy `cbm-compatibility.example.json`. Empty fields intentionally fail validation. Capture actual native evidence on a disposable non-root Linux account with a private cache/runtime and UI disabled; native diagnostics may start processes. Never use mock evidence for approval.

```bash
python3 -B scripts/cbm_preflight.py --binary "$BINARY" \
  --cache "$DISPOSABLE_CACHE" --runtime "$DISPOSABLE_RUNTIME" --root "$SYNTHETIC_GIT_ROOT" \
  --confirm-disposable-account --schemas > "$PRIVATE_REPORT"
```

`approve` validates structure and local binding, not truth of attestations. For the target account use its staged manifest values for `binary_identity`, `release`, `architecture` and `contract_sha256` from apply. Record the actual native build tested and trust decision in provenance/evidence; disposable file metadata is not portable to the target. If the actual interface lacks required lifecycle or watcher semantics, do not approve managed activation. Native status patterns must use observed exit codes and full-match regular expressions; persistent includes a named `identity` capture.

| Field | Source / acceptance |
|---|---|
| release, architecture, binary_identity | staged local contract, not a release pin |
| contract_sha256 | final staged contract hash; binds local launch configuration |
| provenance | operator trust statement and observed version/source evidence |
| evidence | named nonempty references to actual reviewed native checks |
| protocol | version actually negotiated with native stdio |
| schemas | actual tools/list inputSchema objects, exact bootstrap comparison |
| query_tools | reviewed nonempty subset of the 13 existing query candidates; optional explicit agent configuration only |
| status | verified native full-match stopped/persistent exit/output contract |
| settings | managed: exact trimmed stdout for each required config get |
| index_args | reviewed synchronous cache-only arguments, no repo_path/project override or async |
| mapping | native path/project ID, watch field/value and terminal index response values |
| harnesses | `claude`/`vscode`, exact reviewed config path, registration and evidence |

Managed evidence keys: `passive-status`, `status-identity`, `settings-readback`, `ui-disabled`, `canonical-environment`, `watch-after-disconnect`, `cache-only-index`, `admission-canaries`, `schema-effects`, `systemd-lifecycle`. External requires `passive-status`, `canonical-environment`, `ui-disabled`, `schema-effects` plus actual mapping, schemas and status. Native frontend profile restrictions are optional, not imposed by the default agent architecture. See [validation](cbm-validation.md).

## Compatibility matrix (development evidence)

| Surface | Version / evidence | Status |
|---|---|---|
| Native CBM v0.11.0 x86_64/aarch64 | tagged docs, no native execution | candidate only |
| Native CBM v0.12.1 x86_64/aarch64 standard and portable | tagged docs, no native execution | candidate only |
| Alternate installed CBM | explicit operator evidence required | unverified |
| Ubuntu real systemd / reboot / lingering | development PID 1 supervisord, root container | not run |
| Claude Code CLI | strict JSON adapter and inherited MCP default; optional explicit tool selection | native not run |
| Claude Code Remote SSH extension | same remote account, actual extension configuration unknown | native not run |
| Codex CLI | generated TOML example, no merge writer | native not run |
| Native VS Code MCP | strict JSON `servers` adapter, JSONC refused | native not run |
| Custom harness | generated launcher and bounded bootstrap client | synthetic protocol tests only |
| Python | 3.13 runtime | tested in container |

Native acceptance requires actual binaries/harness versions, protocols, schemas, effect evidence and systemd behaviour. No compatibility record is pre-approved. A supported query subset may be smaller than the original thirteen. If hard restrictions are needed, establish them through host/server permissions or opt in to explicit selection; no automatic permission approval. A local build might fail the newer specification's required settings or daemon semantics; that is a blocker, not justification to relax the checks.

## v1.1.0 profile and release review

The upstream maintainer documented server-enforced `--tool-profile=scout` and `--tool-profile=analysis` in [issue #1100](https://github.com/DeusData/codebase-memory-mcp/issues/1100). This is candidate functionality, not proof for the operator's installed binary. `frontend_args` is either empty (full native surface; harness enforcement required) or one of those exact flags. When nonempty, require `evidence["frontend-profile"]` and `frontend_schemas`: actual profile tools/list schemas, all names in the fixed reviewed query candidates, all approved query tools exposed, and each schema exactly matching the full-interface counterpart. `cbm_preflight.py --schemas --tool-profile scout` can collect candidate profile schemas; run without profile separately for the full surface. `probe ROOT` compares both when configured. Actual forbidden direct calls must be tested; listing only query names is insufficient. Profiles are optional and never guessed.

Check the actual installed version; tagged references may not document every required key (such as `ignore_worktrees`). Do not silently downgrade policy. Any version can be staged, but not every version can satisfy managed activation gates. Native interoperability remains unverified.
