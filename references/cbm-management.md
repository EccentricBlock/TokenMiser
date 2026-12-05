# CBM status and maintenance
Use `python3 -B "$CBM"`. Read [operations](../docs/cbm-operations.md) for exact prerequisites and recovery commands; [security](../docs/cbm-security.md) defines trust boundaries.

- Status: `doctor` (passive status, unknown is not healthy); `projects` for desired/observed state; `collections` for discovery scopes; `settings` for intended policy. `settings-check` needs reviewed native compatibility and is not a general read-only substitute for doctor.
- Configuration: `client-config` generates examples; `agent-config` recommends inherited MCP and provides optional explicit arguments after compatibility approval. Publication via `publish` only with explicitly reviewed client, path, name and authority. Do not modify unrelated settings or auto-approve permissions.
- Recovery: show unresolved leases/settings/index intents and file journal; use `recover`, `clear-index-intent`, `clear-lease`, `configure --resume-owned-settings` or `abandon-settings-intent` only with documented evidence and explicit operator authority. No automatic retries of uncertain native effects.
- Shutdown/removal: coordinate clients and verified daemon ownership, disable owned units, preserve graphs/binary. External ownership cannot be mutated. Do not remove unowned state or bypass version checks. Read [installation](../docs/cbm-installation.md) for clean-release replacement.
- Return observed status, exact blockers, and redacted incident evidence. Source fallback is valid when CBM unavailable; never claim native acceptance from mocked tests.
