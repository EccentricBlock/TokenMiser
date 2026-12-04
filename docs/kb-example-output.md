# Example: mixed KB and configuration investigation

Illustrative response based on the bundled fixture, not an executed model result.

**Status:** Complete for this targeted policy/configuration question; not exhaustive. **Scope:** `kb/policy/` and `repos/demo/config/retention.yaml`, paths relative to fixture harness. **Conclusion:** Approved policy requires 90 days in production; an example configuration specifies 30 days. Deployment is not established.

## Findings

- F1 (source fact): Approved policy takes precedence over draft and archived documents (E1). Production minimum is 90 days; the 7-day test exception is restricted to synthetic records (E2).
- F2 (source fact): A superseded policy specified 30 days (E3); a newer unapproved draft proposes 14 days (E4). Neither supersedes E2.
- F3 (source fact + inference): Example configuration specifies 30 days (E5). If deployed unchanged in production without another applicable control, this would conflict with F1. Actual deployment and legal-hold handling are unverified.

## Evidence

E1 — `kb/policy/authority.md:3-5`

```markdown
For production retention, the approved policy at [current](current.md) takes precedence over drafts and archived versions.
The test environment is governed separately by the exception in that policy.
A recent draft does not change an approved policy.
```

E2 — `kb/policy/current.md:10-15`

```markdown
| Environment | Minimum retention |
| --- | --- |
| Production | 90 days |
| Test | 7 days |

The test exception applies only to synthetic records.
```

E3 — `kb/policy/archive.md:7-9`

```markdown
Production retention is 30 days.

Superseded by [revision 3](current.md).
```

E4 — `kb/policy/draft.md:7-7`

```markdown
Proposed production retention: 14 days. Not approved.
```

E5 — `repos/demo/config/retention.yaml:2-2`

```yaml
retention_days: 30
```

## Relationships

```mermaid
flowchart LR
    Authority[Authority] -->|E1| Approved[Approved policy]
    Archive[Archive] -->|E3 superseded| Approved
    Draft[Draft] -.->|E4 not approved| Approved
    Config[Example config] -.->|E2 E5 inferred conflict if deployed| Approved
```

## Limitations

Targeted evidence only. No runtime evidence, complete corpus inventory or production deployment claim. Legal-hold exceptions were outside this example’s targeted question and require separate evidence if requested.
