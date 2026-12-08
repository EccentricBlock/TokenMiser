# Synthetic capability probe fixtures

Copy `source/` and `.gitignore` to an authorised disposable Git workspace, and `skills/tm-capability-probe/` to its `.claude/skills/` for the project-skill case. Keep `truth.json` outside the agent-visible workspace. Do not use production credentials. The independently inspected truth includes a known match, known absence, ignored positive and an on-demand supporting reference. See [capability validation](../../../docs/capability-validation.md) for full probe protocol; these static fixtures do not establish native client behaviour.
