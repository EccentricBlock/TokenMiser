# Repositories and collections
Use `python3 -B "$CBM"` and explicitly authorised paths. Trusted mode resolves selected aliases, supports readable containers and worktree discovery, and requires no repository admission. Native indexing capability varies by build. Registration/collections are advisory; no automatic indexing or graph deletion. See [project management](../docs/cbm-project-management.md) and the [batch verification runbook](../docs/operator-setup.md).

| Chat request | Trusted CLI arguments |
|---|---|
| Discover repos | `discover /absolute/container` |
| Add collection | `collection-add omen /absolute/container` |
| List collections | `collections` |
| Discover collection | `discover --collection omen` |
| List registered/native projects | `status` for local inventory; `projects --cwd ROOT` for active native list |
| Add selected roots | `register ROOT ... --dry-run`, then approved apply |
| Index/re-index a root | `index ROOT --cwd ROOT --confirm-index` (optional `--name NAME`, `--async` if supported) |
| Check async status | `index-status ROOT --cwd ROOT` (same name if used) |
| Revoke root | `unregister ROOT` |
| Remove collection | `collection-remove omen` |

Use `--result-only` on trusted index/status/projects/verify calls to omit schemas and retain the native reply. Preserve exact prior names and reject collisions; no automatic retries. Do not infer approval to index every future checkout from collection registration. For bulk indexing, present exact scope and request authority; no automatic retries of uncertain jobs. Opening native sessions may cause native-configured indexing/watches. The optional hardened mode retains approval/routing/reconcile commands under `--hardened`; consult its documented workflow only when selected.
