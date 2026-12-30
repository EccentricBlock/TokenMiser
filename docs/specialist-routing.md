# Specialist-first delegation

[Home](../README.md) · [Reviewer](reviewer.md) · [Diagnostics](diagnostics.md) · [Runtime validation](runtime-validation.md)

## Intent and authority

TokenMiser v1.5.4 Final addressed the reported Claude Code behaviour of delegating independent “Verify X” work to `general-purpose`. That change set altered front-matter descriptions, the managed shared delegation policy and the relevant self-contained agent contracts. It does not disable Claude's built-in agents, implement a runtime router, alter host permissions, or guarantee Claude follows these instructions. Confirm actual loaded definitions and actual requested and executed roles.

Choose a specialist by the intended outcome, evidence and effects, not by individual words. When the context establishes an independent verification objective for a known technical claim, implementation or evidence, use Reviewer by default even if the user simply says “Verify X”. Do not require restating available criteria. The shared routing map remains present even when a role group is not selected; absence is a reported gap, not permission to substitute a generic agent. The policy requires the responsible specialist before substantive execution, not only once the parent elects to delegate. Keep planning, narrow known-location reads, acceptance checks and justified trivial non-behaviour edits local. Task operations are never a trivial exception. A behavioural fixture/test change, production fix, regression campaign or broad search is not trivial because it fits one command. Reclassify after failures and scope changes. If the outcome is ambiguous (for example, “verify X” with no criteria or indication whether commands are needed), resolve material ambiguity before delegating; never infer shell, write or advanced-tier authority. Split mixed tasks into separately authorised scopes. An orchestrator or generic agent may coordinate work outside the specialist's responsibility, but must not substitute itself or a generic child for that specialist when delegation is required. No new permission to delegate arises from the routing policy.

| Outcome | Default specialist or owner | Boundary |
|---|---|---|
| Independent verification of an implementation, claim, finding, architecture, controls, original requirements, documentation or test evidence | Reviewer | Fresh read-only assessment; no execution, writing or acceptance; commissioned by the parent, by a named requester (the Coordinator under the `tasks` group), or by the producing Engineer or Documentarian under the [self-commission safeguards](#self-commission-safeguards) |
| Independently obtain executable evidence, reproduce a fault, run tests/builds or design comprehensive tests | Diagnostics | Test ownership from the assignment; commands from the acceptance criteria and documented repository commands, within host permissions; no production writes; the parent, an authorised Engineer or a named requester coordinates |
| Discover source facts, callers, definitions, document passages or log evidence | Investigator | Read-only discovery; scoped shell permitted, no writes or children; factual accuracy is not an independent assurance verdict |
| Implement approved change, fix defect, write basic tests and run local checks | Engineer | Approved exclusive paths; commands from the acceptance criteria and documented repository commands, within host permissions; no project planning and no self-review (a self-commissioned Reviewer is governed by [spawn rights](#spawn-rights)) |
| All task search/list/retrieval/extraction; explicitly authorised administration | Task-Clerk | Existing backend authority and exact native fields; agents that may spawn it do so directly where installed, and other workers ask their spawner ([spawn rights](#spawn-rights)). Producers (Engineer, Diagnostics, Documentarian) read their briefed ticket and post one handback comment only; reviewers read only; closing needs the main thread's instruction or a Coordinator's closure grant. Each brief declares `REQUESTER:`, an instruction and not an access control |
| Routine documentation change using approved facts | Documentarian | No production code, normative policy changes or publication; children only as listed in [spawn rights](#spawn-rights) |
| Turn a complex objective into a staged, reviewed plan | Create-Plan | Writes one plan file and no tickets; spawns Investigator for broad discovery and Task-Clerk for retrieval only; the owner approves the plan ([task workflow](task-workflow.md)) |
| Normalise a supplied plan, or import an approved plan as tickets | Build-Plan | Preview creates nothing; creation follows the owner's approval of the preview; tickets are written through Task-Clerk |
| Dispatch the tickets of one area of one approved stage | Coordinator | Never implements, edits or tests; dispatches executors under the gates and closure rules; closes a ticket only with its brief's grant ([Coordinator](coordinator.md)) |
| Final acceptance, policy, planning and risk decisions | Parent | Verify mandatory evidence independently; never transfer acceptance to worker |
| Work genuinely outside specialist responsibilities | Authorised generic/custom agent or parent | Not a workaround for missing specialist or host denial |

`Reviewer-Advanced`, `Engineer-Advanced` and `Diagnostics-Advanced` remain fixed advanced tiers, never automatically selected. Original scope/expenditure approval is required; all existing caller restrictions and retry limits apply. Which child each agent may spawn is set out in [spawn rights](#spawn-rights): Investigator and Task-Clerk are leaves, Diagnostics and Reviewer tiers spawn only Investigator and Task-Clerk, Engineer and Documentarian have wider but still bounded lists, Create-Plan and Build-Plan spawn only Investigator and Task-Clerk, and Coordinator spawns the workers under the same rules. No indirect delegation bypass through skills/MCP. The parent retains its original role boundaries even when a specialist is unavailable.

### Fallback

If the responsible specialist is absent, denied, not loaded, or its target/effects cannot be established, report the gap and inspect the actual loaded definitions. Use narrow own-role reads/checks or parent-managed resolution. Direct substitution needs a current documented blocker and explicit requester exception scoped to the exact operation; cannot replace independent gates or bypass denial or uncertain writes. Earlier failures do not establish current unavailability after configuration changes. Do not substitute `general-purpose`, `Explore`, generic forks or another specialist. A self-review or local test remains exactly that, never independent assurance or independent comprehensive validation. Required missing gates remain pending/blocked. A worker that needs review asks its requester, except that the Engineer or Documentarian that produced a candidate may commission one review of it under the [self-commission safeguards](#self-commission-safeguards). A Reviewer requiring additional execution asks its requester to arrange Diagnostics; Reviewer never runs tests itself. An unavailable agent does not authorise an advanced tier or grant more tools. If an intentionally restricted installation lacks a group, use the same explicit gap handling; no dependency-closure change.

## Spawn rights

The installed templates fix which child each agent may spawn, in every installation. These are instructions for the agent, not a runtime restriction: nested `Agent` type filtering may not enforce destinations, so the parent verifies the calls actually made.

<!-- A test reads this table: tests/test_documentation_sync.py -->

| Spawner (rows) → child (columns) | Investigator | Engineer | Diagnostics | Reviewer | Documentarian | Task-Clerk | Coordinator | Create-Plan | Build-Plan |
|---|---|---|---|---|---|---|---|---|---|
| Parent (main thread or authorised non-specialist requester) | Yes | Yes; Engineer-Advanced only with explicit approval | Yes; Diagnostics-Advanced only with explicit approval | Yes; Reviewer-Advanced only with explicit approval from the independent requester | Yes | Yes | Yes | Yes | Yes |
| Engineer tiers (Engineer, Engineer-Advanced) | Yes | No | Yes; Diagnostics-Advanced only if the original assignment authorises it | Self-commission only, under the safeguards below; never Reviewer-Advanced | Yes | Yes | No | No | No |
| Diagnostics tiers (Diagnostics, Diagnostics-Advanced) | Yes | No | No | No | No | Yes | No | No | No |
| Reviewer tiers (Reviewer, Reviewer-Advanced) | Yes | No | No | No | No | Yes, retrieval of task text only | No | No | No |
| Documentarian | Yes | No | No | Self-commission only, under the safeguards below; never Reviewer-Advanced | No | Yes | No | No | No |
| Coordinator | Yes | Yes; Engineer-Advanced only if its brief's advanced-tier grant authorises it | Yes; Diagnostics-Advanced only with the same grant | Yes; Reviewer-Advanced only with the same grant | Yes | Yes | No | No | No |
| Create-Plan | Yes | No | No | No | No | Yes, retrieval only | No | No | No |
| Build-Plan | Yes | No | No | No | No | Yes | No | No | No |
| Investigator | No (leaf) | No | No | No | No | No | No | No | No |
| Task-Clerk | No (leaf) | No | No | No | No | No | No | No | No |

```mermaid
flowchart TD
    P["Parent or authorised requester<br/>plans, authorises and accepts"]
    E["Engineer tiers"]
    D["Diagnostics tiers"]
    R["Reviewer tiers"]
    W["Documentarian"]
    I["Investigator<br/>leaf"]
    T["Task-Clerk<br/>leaf"]
    C["Coordinator<br/>one area of one stage"]
    PL["Create-Plan and Build-Plan<br/>planners, leaves below"]

    P --> E
    P --> D
    P --> R
    P --> W
    P --> I
    P --> T
    P --> C
    P --> PL
    C -->|"Implementation tickets"| E
    C -->|"Test tickets and gate"| D
    C -->|"Docs tickets"| W
    C -->|"Gate or integration review"| R
    C -->|"Discovery"| I
    C -->|"Ticket operations"| T
    PL -->|"Discovery"| I
    PL -->|"Retrieval or import"| T
    E -->|"Independent tests"| D
    E -->|"Self-commissioned review"| R
    E -->|"Routine documentation"| W
    E -->|"Discovery"| I
    E -->|"Ticket read and own comment"| T
    D -->|"Discovery"| I
    D -->|"Ticket read and own comment"| T
    R -->|"Discovery"| I
    R -->|"Task text retrieval only"| T
    W -->|"Self-commissioned review"| R
    W -->|"Discovery"| I
    W -->|"Ticket read and own comment"| T
```

The graph draws each advanced tier with its base tier. Engineer-Advanced is commissioned by the parent, or by a Coordinator whose brief authorises it. Diagnostics-Advanced is commissioned by the parent, by an Engineer tier whose original assignment authorises it, or by a Coordinator with the same grant. Reviewer-Advanced is commissioned only by an independent requester with explicit authority (the parent, or a named requester whose own brief grants it), so Engineer and Documentarian never reach it; they pass a Reviewer's escalation request to their requester. Investigator and Task-Clerk never spawn. Create-Plan and Build-Plan spawn only Investigator and Task-Clerk.

The Task workflow line of the delegation rule names the Coordinator as a requester, so a Coordinator working within its brief may commission Engineer, Diagnostics, Documentarian and Reviewer, as the matrix and graph show. In the 2026-12-30 second trial the Coordinator commissioned no gate itself: it briefed an Engineer, which commissioned Diagnostics and a level-3 Reviewer; see [limitations](limitations.md).

Rules that apply to every row:

- **Depth.** The spawner writes the child's `LEVEL` in the brief: the main thread is 0 and a child is one deeper. An agent spawns only while it holds `Agent` and its level is below 3. Without a `LEVEL`, it spawns if it holds `Agent`. A level-3 agent never spawns, so its brief must carry the task text as received, the diff and the evidence.
- **Installed children only.** A right to spawn an agent that is not installed falls back to asking the requester. The dependency closure is unchanged: `--agents engineer` adds only Investigator and Diagnostics, and `--agents documentarian` adds only Investigator. `--agents tasks` adds the six other groups, and no other group adds `tasks`. In installations without a child, Reviewer and Task-Clerk requests (and, for `engineer`, Documentarian requests) return to the requester. See [selective installation](../README.md#selective-installation).
- **Advanced children.** Each needs explicit tier, scope and expenditure authority in the original assignment or from an authorised upstream requester. Immediate parenthood is not enough. A Coordinator's advanced children need the `ADVANCED TIERS` grant in its brief. Producers never commission Reviewer-Advanced: an Engineer or Documentarian passes a Reviewer's escalation request to its requester.
- **Ticket operations.** Engineer, Diagnostics and Documentarian use Task-Clerk only to read their briefed ticket and, if the brief says `POST COMMENT: yes`, to post one handback comment. Each copies `BACKEND`, `PROJECT`, `ACTOR` and the ticket ID into its Task-Clerk briefs. Reviewer tiers read only. Closing needs the main thread's instruction or a Coordinator's closure grant; start, return to ready and reassign follow the operations table. Each brief declares its requester's kind in `REQUESTER:`, which is an instruction and not an access control, and it is not authenticated.
- **Handback format.** Engineer, Diagnostics, Documentarian and Coordinator return the fixed handback template (`STATE`, `DONE`, `DECISIONS`, `OPEN QUESTIONS`, `FILES/COMMANDS`, `BLOCKED ON`, `NEXT`, `CONCLUSION / OUTPUT`) only when the brief says `RETURN: handback`. Otherwise they return their standard output contract.

### Self-commission safeguards

An Engineer or Documentarian that produced a candidate may commission one fresh Reviewer for it only when every safeguard is evidenced:

1. The Reviewer did not produce the candidate.
2. The brief says `PRODUCER: yes` and holds the task text as received (or its ID, if the Reviewer can fetch it; a level-3 Reviewer cannot, so it gets the text, and an ID alone also needs `BACKEND`, `PROJECT` and `LEVEL`), the actual diff including untracked and deleted files, and the test or check evidence, or a statement that none exists. It states no conclusion and no wanted verdict from the producer. A brief that states a wanted verdict or producer conclusions is refused by the Reviewer as `incomplete`, without review, whatever the brief says.
3. The brief and the full report are saved unedited in the handoff file and cited in the return. With no handoff directory, both go in the return.
4. One request is made per candidate. A further request follows only a changed candidate, or an `incomplete` verdict with the missing input supplied.
5. Every verdict is reported.

When every safeguard is evidenced, the verdict satisfies the review gate for that candidate. It is evidence for the parent, not acceptance.

The Reviewer checks the producer's diff against the checkout itself, not against the producer's description of it.

If a safeguard cannot be met, the producer returns the candidate and the requester commissions the review. A rule file other than the delegation rule, or a brief, that reserves commissioning for another agent or forbids producer-commissioned review outranks this: the producer returns the gate pending to that agent. A requester other than the producer may order a second review for risky work (authentication, authorisation, secrets, cryptography, money, deletion or migration of data, public interfaces); if any safeguard is not evidenced, that requester commissions the review itself. A self-commissioned verdict is evidence for the parent, not acceptance. The parent verifies the saved brief and report, and decides whether the gate is met. The producer chooses the candidate, scope and evidence, so the Reviewer sees what the producer selected. The safeguards are instructions, not enforced controls; see the [security model](security-model.md).

## Examples

- “Verify the fix satisfies R1–R4 and all mandatory test evidence against the actual candidate.” Parent requests fresh `Reviewer`, supplies original criteria and actual diff/results. If results missing, coordinate Diagnostics before acceptance.
- “Verify the build works by running the build and test commands the criteria call for.” Request `Diagnostics` for independent execution, or keep a basic Engineer-local check within its assignment. Never ask Reviewer to execute.
- “Verify which config loads this setting.” For substantive source search, request `Investigator`; a targeted known-line read may stay local.
- “Verify the issue description matches the native task record.” Route retrieval to Task-Clerk. An independent technical judgement about the issue is a separate Reviewer assignment.
- “Verify the README is consistent with the actual implementation.” Reviewer assesses; Documentarian performs separately authorised routine edits.
- “Plan this multi-stage migration and track it.” The main thread asks the owner once; on yes, Create-Plan writes the plan, a fresh Reviewer checks it, the owner approves it, and Build-Plan previews and then creates the tickets. Coordinators run each stage's areas, and each ticket's gates apply as usual ([task workflow](task-workflow.md)).

## Install and inspect

Use [explicit upgrade/recovery](user-guide.md#clean-replacement-and-recovery) for earlier installations. Snapshot verification distinguishes same-version candidates such as RC1 and Final; other installations are checked against their own manifest. Use the actual owning installer if the upgrade refuses. Native, MCP, task and approval policies are separate. Retain backups, selection, rule destination and knowledge opt-in. Follow [operator setup](operator-setup.md) for the explicit target, shared directory aliases and manifest inventory. A clean full install has twelve definitions in seven selectable groups; model/effort and dependency closure remain unchanged. Tool and requested approval policies change; see [extensions](extensions.md). No changes to CBM, knowledge stores or recorder schemas. Preserve unrelated `AGENTS.md`/`CLAUDE.md` rules and inspect semantic conflicts; the managed policy is not a replacement for existing higher-priority host policy.

After `install.py check --target "$HARNESS"`, restart the harness and inspect loaded definitions (`/agents` where supported) and actual policy destination. An installation/check is not proof of loaded agents, effective permissions or correct routes. Use explicit named delegation during troubleshooting. Report recovered or unresolved material routing incidents via existing agent incident guidance.

## Optional offline routing measurement

The recorder is off by default. The evaluator [`evals/routing.py`](../evals/routing.py) reads existing schema-2 `session-export` files, not v1 specialist JSONL. It does not alter recorder configuration, invoke a model, collect new telemetry, modify the journal or inspect raw prompt content to classify intent. It does not trust the exported graph for correlation. Labels come from an independent human or agent who evaluates the original task, available role selection, approval and authority, not the requested agent name. The label author should not be the evaluated agent. A declared independent reference is not authenticated by the evaluator.

### Controlled live trial procedure

1. Use disposable synthetic workspaces and separate HOME/XDG/harness config, with approved budgets and no production credentials. Freeze original objectives and expected role decisions before inference. The [authored cases](../evals/routing/cases.json) contain truth and synthetic attempts; expose only the original objective and necessary authorised context, not expected labels. Include deliberately ambiguous, denied, unavailable, mixed, local and advanced cases and all six base roles. The authored cases contain no planning-role case (Coordinator, Create-Plan, Build-Plan), so a trial of the `tasks` group needs its own labelled cases. For mixed cases evaluate each delegated unit separately.
2. Compare the release under test with its predecessor on matched tasks, scope, tool profiles, policy destination and model/effort; at least two repeats per variant when authorised. Verify effective role names, load state and actual effects; do not rely on a claimed handback. Predeclare assignments, stop conditions and budgets. Record failed, retried and abandoned attempts as well as successful ones. Independent adjudication is required for quality and acceptance, separately from route adherence.
3. In the disposable trial only, explicitly enable or configure the existing recorder under an approved policy. Metadata capture is sufficient for routing identities when the hooks supply them; independently retain the task/case mapping. To observe `general-purpose` and other wrong targets, use `--agents all` and inspect root/agent overrides; explicit lists and `off` overrides may hide misrouting. Do not expand an existing live capture policy automatically. Metadata still contains sensitive identities; keep local and private, not remote by default. Check health/dropped events and missing actor/tool/target identities. Hook coverage is not proof of complete capture.
4. Export the observed session to a new private path outside the project, recorder state and logs. Use the recorder version that owns the hooks. Inspect export and inventory, then label all observed requests and missing expected assignments independently. Use a private directory and mode-0600 files. Use a new output filename; do not overwrite input or existing evidence. Store reports privately; do not copy secrets into labels. Example from the disposable project root, with `TM`, `PRIVATE` and `SESSION_ID` set to the exact release, pre-existing private output directory and observed session ID:

```bash
RECORDER="$TM/scripts/recorder.py"
python3 -B "$RECORDER" status
# Only with explicit approval for this disposable trial:
python3 -B "$RECORDER" enable --mode metadata --root-mode metadata --agents all
# Restart the trial session as required; run authorised cases, then inspect:
python3 -B "$RECORDER" health
python3 -B "$RECORDER" sessions
python3 -B "$RECORDER" session-export --session "$SESSION_ID" \
  --output "$PRIVATE/session.json" --ack-sensitive
python3 -B "$TM/evals/routing.py" inventory "$PRIVATE/session.json"
```

5. Write `labels.json` privately, substituting the actual canonical session hash from inventory and actual request event IDs. One case may include multiple observed attempts; preserve wrong-then-correct retries in the same case where the authority is unchanged. For a separately approved advanced escalation, label a distinct case with its own authority. Bind each request event only once. `expected_caller` is `root` for an observed root actor, or a named subagent role for a nested actor; this is not authentication of parent authority. Exact known specialists are case-insensitive; arbitrary custom and built-in names are case-sensitive. Identifiers must be nonblank and contain no ASCII control characters. `root` is reserved as an observed root-actor label; a named subagent cannot claim it. `allowed_targets` is the independently approved requested route set (empty for no delegated call permitted); a missing expected request is represented by an empty `request_event_ids`, not invented evidence. Use `basis` for the reason; independent local assignment/approval evidence must be retained separately. A synthetic example with placeholders:

```json
{
  "schema_version": 1,
  "session_sha256": "REPLACE_WITH_INVENTORY_HASH",
  "independent_reference": true,
  "reviewer": "operator-or-independent-reviewer-id",
  "cases": [
    {
      "case_id": "verify-remediation",
      "expected_caller": "root",
      "allowed_targets": ["reviewer"],
      "request_event_ids": ["REPLACE_WITH_ACTUAL_REQUEST_EVENT_ID"],
      "basis": "Original assignment requires independent read-only verification against actual source and evidence."
    }
  ]
}
```

```bash
# Existing input files must be owner-only, regular files in private directories.
python3 -B "$TM/evals/routing.py" score "$PRIVATE/session.json" "$PRIVATE/labels.json"
```

6. Inspect the report, reconcile unlabelled observations and missing cases independently, and retain unknowns. Compare request adherence, observed matching child starts, failed/denied attempts, case verdicts and unknown/coverage counts across matched variants. Report cost and quality separately using the existing evaluation protocol. Disable/restore trial recorder configuration using its owning version and approved cleanup; do not alter live policy or delete corpus data automatically.

### Meaning and limits of the report

- `request_counts`: pass/fail/unverified for labelled requested routes. Wrong caller or target and prohibited requests fail even when no child executes. Missing or contradictory caller/target identity, missing tool-use ID, invalid request outcome or returned identity, and duplicate operation requests cannot establish a pass. A root-labelled event carrying a named agent identity is ambiguous, not proof of parent authority. An otherwise observed prohibited target remains a failure even if caller identity is missing. `request_adherence` is pass divided by pass+fail among labelled adjudicable **requests**; denominator zero produces null. Unlabelled and unverified requests and missing cases are explicit, not silently counted as successful.
- `execution_counts`: `observed-match` requires one unambiguous caller-scoped request/result pair, returned child ID unique to the operation, and one matching observed child-start identity. `conflict` indicates a conflicting observed child type; failed/denied requests are `not-confirmed`; absent, ambiguous, resumed or conflicting operation evidence is `unverified`. Ancestry correlation is bounded to 64 identities; longer or cyclic chains remain unverified. A malformed failure/denial outcome is not a confirmed denial. Requested route success alone is insufficient. `confirmed_route_count` counts both a correct requested route and matching child evidence. A child start is not completion, independent review, allowed effects or acceptance.
- `unmatched_delegation_outcomes` and `unmatched_child_events` expose otherwise overlooked terminal or lifecycle observations lacking a unique request/returned-child link. These are evidence gaps, not new requests, completed calls or inferred target identities; independently reconcile them and unlabelled requests before making session-level conclusions. The scorer reports only labelled case verdicts; even an `observed-pass` may coexist with unmatched observations.
- Case verdict `fail` if any labelled wrong route or conflicting child type; `observed-pass` only when all labelled attempts match the expected request and child evidence; otherwise `unverified`. An empty request list never proves safe non-delegation or missing-required delegation because hooks may omit events. Adjudicate actual local fallback or no-call cases separately from observed routing. A subsequent correct request does not erase a prior failure.
- The evaluator binds canonical parsed JSON objects, not original whitespace. The current report adds unmatched-event arrays and per-request diagnostic reasons without changing label or recorder schemas. Reports remain sensitive metadata and must be handled privately. It rejects duplicate keys/events/labels, mixed sessions and mismatched hashes. It reads bounded files (64 MiB session, 4 MiB labels) using the existing private reader; retain larger source exports and use a properly bound separate reviewed trial rather than silently truncating events. It is a local observational tool, not an authentication or policy engine. Report outputs include identities, not raw prompts or label prose. Exit 0 means report generated, not passed; exit 2 means invalid/refused input. No write path or network access.

No live Claude Code runtime or authorised inference was available during RC6 development. Synthetic tests verify data handling and instructions, not selection fidelity, effective permissions, model independence, cost savings or production readiness.

## Direct execution audit

The original delegation scorer cannot detect direct parent execution with no `Agent` request. The complementary `evals/operation_routing.py` inventories observed non-delegation tool requests, correlates terminal observations and checks independently labelled routing duties against actual caller and child identities. Do not infer duties from tool names: `Read` can be an authorised acceptance check, source discovery or review; `Bash` can be a basic Engineer check or independent Diagnostics duty; `Skill` may indirectly perform task operations. Inspect original objective, effects and authorised role before assigning labels. This is not an enforcement hook.

```bash
python3 -B "$TM/evals/operation_routing.py" inventory "$PRIVATE/session.json"
python3 -B "$TM/evals/operation_routing.py" score "$PRIVATE/session.json" "$PRIVATE/operation-labels.json"
```

Use the inventory's canonical session digest and actual request event IDs in a separate owner-only label file. Example schema (illustrative IDs, not real evidence):

```json
{
  "schema_version": 1,
  "session_sha256": "REPLACE_WITH_INVENTORY_HASH",
  "independent_reference": true,
  "reviewer": "independent-reviewer-id",
  "cases": [
    {
      "case_id": "linear-search",
      "required_role": "task-clerk",
      "basis_ref": "original-assignment-criterion-1",
      "independent_gate": false,
      "operations": [{"request_event_id": "actual-event-id", "exception": null}]
    }
  ]
}
```

`required_role` is one of the twelve exact lower-case definition identities, `local` or `unknown`. The identities are those the recorder recognises, including the planning roles `coordinator`, `create-plan` and `build-plan`. Label independent comprehensive Diagnostics and Reviewer gates with `independent_gate: true`; these cannot be replaced by a parent exception. For an independently documented non-gate parent exception, supply `exception: {"blocker_ref":"current-blocker-id","authorisation_ref":"requester-exception-id"}`. These references are assertions, not authenticated approvals; the evaluator does not open them or certify their truth. A denial is not cured by an exception. Use distinct safe identifiers, and bind each observed request at most once. Empty cases and unlabelled requests remain visible. Review observed delegation requests with the original scorer as well; neither tool sees omitted hooks or hidden extension effects. For mixed assignments create separate cases; do not credit a later specialist attempt with erasing a prior bypass.

`bypass-attempt` means an observed request conflicts with the independently labelled required role, not necessarily a completed write. `observed-specialist` means compatible commissioning and operation identities within the observed child lifetime; terminal failures/incompleteness remain explicit. `observed-specialist-only` means only the labelled observed requests meet that routing condition; it is not completion or acceptance. `exception-claimed`, `local-labelled`, unknown identities and missing evidence never establish an independently verified pass. Role/tier labels do not establish authority or authenticate the reviewer. The report includes request and terminal identities, not payloads. Exit 0 means a report was generated (including violations); exit 2 refuses invalid/unsafe input. Use private files and outputs; no automatic recording, new storage or runtime dependencies.

Inspect possible competing project instructions with the opt-in static inventory:

```bash
python3 -B "$TM/scripts/capabilities.py" status --target "$HARNESS" --inspect-routing-sources
```

It reports hashes and line-numbered pattern hints for physical project `CLAUDE.md`, `AGENTS.md`, `.claude/CLAUDE.md` and bounded `.claude/rules` Markdown files. It does not resolve imports, user/ancestor instructions, worktree precedence or actual loaded model context. Hints may be false positives/negatives. Review the original lines locally; no hints does not establish compliance. Never automatically modify competing instructions or change host settings.

See also [experimental runtime-harness management interfaces](runtime-harness-management.md) for the reviewed candidate; native qualification remains outstanding.

Own-role computation on admitted evidence stays local: parsing, filtering, exact-reference checks and mathematical invariants do not themselves constitute implementation or independent executable assurance. Substantive discovery and independent gates remain routed as before.
