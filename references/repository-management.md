# Repositories and collections
Use `python3 -B "$CBM"` from the management skill. Resolve explicitly supplied relative paths against the authorised harness; use physical absolute paths, no symlink traversal. A collection is a container, not an index target. Ordinary Git roots only; nested roots inside a discovered checkout are not traversed; linked worktrees, submodules with `.git` files and non-Git directories are unsupported. Default exclusions include vendor, node_modules, target, .terraform, .venv and .worktrees. No automatic approval or indexing of new clones.

| Chat request | CLI arguments |
|---|---|
| Discover repos under a folder | `discover /absolute/container` (repeat paths as positional arguments) |
| Add collection omen | `collection-add omen /absolute/container` (requires staged managed integration) |
| List collections | `collections` |
| Discover configured collection | `discover --collection omen` |
| Discover all saved collections | `discover` |
| List registered repos | `projects` (desired, last observed and pending intents) |
| Add these repos | `register /absolute/repo1 /absolute/repo2 --dry-run`, then exact approved list without flag |
| Index repo | `reconcile --root /absolute/repo` |
| Refresh repo | `reconcile --root /absolute/repo --refresh` |
| Index collection | `reconcile --collection omen` |
| Index all approved repos | `reconcile` |
| Revoke repo | `unregister /absolute/repo` |
| Remove collection | `collection-remove omen` (does not revoke repos or delete graphs) |

For an ambiguous `add repo` folder, discover first; if it is a container, offer a named collection and list individual candidate roots. Approval must refer to exact paths; show preview, exclusions and skipped roots. Bulk registration is atomic for the manifest, does not index; already approved identical identities are no-ops. Never infer approval of newly discovered roots from collection registration. Reconciliation may perform native writes and requires approved compatibility and ready owned daemon. Default `reconcile` indexes missing graphs; `--refresh` forces supported synchronous refresh. Preserve unrelated observations on targeted refresh; they remain advisory, not newly verified. A pending uncertain submission blocks repeat; report recovery instructions, not automatic retries. Revocation may leave native watches until coordinated restart. See [project management](../docs/cbm-project-management.md).
