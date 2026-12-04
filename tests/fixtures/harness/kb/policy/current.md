---
status: approved
revision: 3
date: 2026-01-02
---
# Retention policy

## Retention requirements

| Environment | Minimum retention |
| --- | --- |
| Production | 90 days |
| Test | 7 days |

The test exception applies only to synthetic records.

## Exceptions

Production legal holds override normal deletion.

## Example (not normative)

```yaml
retention_days: 1
```
