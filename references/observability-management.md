# Manage opt-in observability

Use only on explicit operator instruction. Read [observability guide](../docs/observability.md) and existing [recorder management](recorder-management.md) for legacy feedback. Run `python3 -B "$RECORDER" --project "$HARNESS"` followed by the command arguments below; set `RECORDER` to the actual bundled script and `HARNESS` to the authorised physical harness root. Never interpolate prompt data into shell fragments or edit the state database manually.

| User request | Command arguments |
|---|---|
| Enable local all-agent recording | `enable --mode basic --agents all` |
| Set root or agent capture | `configure --root-mode full --agent-mode investigator=full` (exact names, explicit levels) |
| Inspect status/health | `status`, `health`, `logging status` |
| List conversations | `sessions` |
| Reconstruct session | `tree --session <exact ID>` |
| Trace interaction | `trace --session <exact ID> --interaction <exact ID>` |
| Export local session | `session-export --session <ID> --output <new private path> --ack-sensitive` |
| Configure OTLP | `logging configure --mode both --endpoint <approved HTTPS URL> --dry-run`; apply same without dry-run only after approval |
| Probe approved endpoint | `logging test` (explicit network operation) |
| Deliver queued telemetry | `logging flush --max-batches 10` |
| Optional foreground exporter | `logging worker` (operator runs/supervises; never start implicitly) |
| Preview discarded telemetry | `logging discard`; `--apply [--include-unprojected]` only with explicit approval |
| Requeue quarantine | `logging requeue [--id <exact batch ID>]`; `--apply --ack-duplicates` only with explicit approval |
| Stop recording and export | Stop worker, then `disable` |
| Prune expired journal sessions | `journal-prune --older-than-days 90`; `--apply` only after preview, disable and explicit approval |

Remote defaults are metadata only. Never automatically upload old logs, authorise raw text, select names/native IDs or credential values. Remote content opt-ins and discard/requeue require separate approval. Local full capture is not remote authorisation. Use no automatic native telemetry settings changes. Do not claim full end-to-end trace, delivery or measured inference costs from hook evidence. Keep observations separate from ground truth; present unresolved/ambiguous links and unavailable native evidence explicitly. No new inference is required by the recorder. Report actual CLI status and validation limits; see the full guide for privacy, lifecycle and preview limitations.
