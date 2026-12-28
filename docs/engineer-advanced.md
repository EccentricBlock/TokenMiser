# Engineer-Advanced — parent-authorised Opus tier

[Home](../README.md) · [Shared Engineer contract](engineering.md) · [Normative specification](specifications/tokenmiser-v1.5.0-engineer-reviewer-spec.md)

Bundled with `--agents engineer`; exact requested `claude-opus-5-6`, high effort, same tools, permission mode and shared body as Engineer. No extra authority or turn cap. Parent explicitly approves tier, objective, physical scope and expenditure for complex/high-risk/model-limited work. Sonnet remains default; no automatic escalation. A direct advanced assignment need not first fail Sonnet. Opus 5.6 is a Covered Model; confirm retention eligibility before approval ([prerequisites](operator-setup.md#model-and-claude-code-prerequisites)).

```mermaid
flowchart TD
 P[Parent approval and bounded unit] --> A[Engineer-Advanced]
 A --> I[Investigator discovery]
 A -->|Engineer-coordinated only| D[Diagnostics]
 A -->|Explicit delegated approval| DA[Diagnostics-Advanced]
 A --> P
 P --> R[Independent Reviewer]
 P --> V[Parent verifies and accepts]
```

On replacement, parent verifies terminal child and returned ownership, binds prior assignment, actual candidate, changes/results, blocker attempts and remaining budget; no reset by changing tier. Missing authority, tools or criteria are owner decisions, not model limitations. Return partial/blocked when needed. Parent coordinates review, acceptance and knowledge; no self-review or task administration. Effective model and tool effects require live verification.
