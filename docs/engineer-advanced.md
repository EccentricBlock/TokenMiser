# Engineer-Advanced — explicitly authorised Opus tier

[Home](../README.md) · [Shared Engineer contract](engineering.md) · [Normative specification](specifications/tokenmiser-v1.5.0-engineer-reviewer-spec.md)

Bundled with `--agents engineer`; exact requested `claude-opus-5-6`, high effort, same tools, permission mode and shared body as Engineer. No extra authority or turn cap. The authorising requester (the parent, or a named requester whose own brief grants it) explicitly approves tier, objective, physical scope and expenditure for complex/high-risk/model-limited work. With the `tasks` group, a Coordinator may commission this tier only when its brief's `ADVANCED TIERS` line grants the scope and budget. Sonnet remains default; no automatic escalation. A direct advanced assignment need not first fail Sonnet. Opus 5.6 is a Covered Model; confirm retention eligibility before approval ([prerequisites](operator-setup.md#model-and-claude-code-prerequisites)).

```mermaid
flowchart TD
 P[Parent approval and bounded unit] --> A[Engineer-Advanced]
 A --> I[Investigator discovery]
 A -->|Engineer-coordinated only| D[Diagnostics]
 A -->|Explicit delegated approval| DA[Diagnostics-Advanced]
 A -->|Routine documentation| W[Documentarian if installed]
 A -->|Ticket read and own comment| T[Task-Clerk if installed]
 A -->|Self-commissioned review under safeguards| R[Fresh Reviewer]
 A --> P
 P -->|Parent-commissioned review| R
 P --> V[Parent verifies and accepts]
```

On replacement, parent verifies terminal child and returned ownership, binds prior assignment, actual candidate, changes/results, blocker attempts and remaining budget; no reset by changing tier. Missing authority, tools or criteria are owner decisions, not model limitations. Return partial/blocked when needed. Parent coordinates acceptance and knowledge. Engineer-Advanced does not review its own candidate itself; it may commission a fresh Reviewer only under the [self-commission safeguards](engineering.md#self-commissioned-review), and task operations go to Task-Clerk. It never commissions Reviewer-Advanced and passes a Reviewer's escalation request to its requester. Effective model and tool effects require live verification.
