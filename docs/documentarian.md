# Documentarian — evidence-backed technical documentation

[Home](../README.md) · [Investigator](investigator.md) · [Codebase Memory MCP](codebase-memory-mcp.md) · [Reviewer](reviewer.md)

## Architecture

```mermaid
flowchart TD
    P[Requester with verified baseline and doc write scope] --> D[Documentarian - Haiku High]
    D --> M[Codebase Memory MCP - direct queries]
    D --> N[Read / Grep / Glob / LSP]
    M --> N
    N --> V[Verify source, decisions and current docs]
    V --> G{Authority and evidence sufficient?}
    G -->|Yes| E[Edit or Write authorised prose only]
    G -->|No| H[Return decision or evidence request]
    E --> C[Read-back and static inspection]
    C --> P
    H --> P
    D -->|Broad investigation| I[Investigator]
    I --> D
    D -->|Ticket read and own comment| TC[Task-Clerk if installed]
    TC --> D
    D -->|Self-commissioned review under safeguards| RV[Fresh Reviewer if installed]
    RV --> D
    P --> T[Parent-run diff, link and rendering checks]
    T --> R[Independent review / acceptance]
```

Haiku 5.5 High handles routine evidence-backed documentation maintenance. This is not an authority to set architecture, security policy, financial invariants or new requirements. The requester retains all such decisions and final acceptance. Documentarian may spawn Investigator, Reviewer and Task-Clerk where installed, and no other child; see [spawn rights](specialist-routing.md#spawn-rights). It may commission one review of its own candidate only under the [self-commission safeguards](specialist-routing.md#self-commission-safeguards), and the parent verifies that verdict before accepting the documentation. Its brief to that Reviewer says `PRODUCER: yes`; a level-3 Reviewer gets the task text rather than an ID, and a brief that gives only an ID also carries `BACKEND`, `PROJECT` and `LEVEL`. When every safeguard is evidenced, the verdict satisfies the review gate for that candidate; it is not acceptance. A rule file other than the delegation rule, or a brief, that reserves commissioning reviews for another agent or forbids producer-commissioned review outranks this: the Documentarian returns the gate pending for that agent. Task-Clerk is used only to read the briefed ticket and, if the brief says `POST COMMENT: yes`, to post one handback comment under `REQUESTER: producer`. Each Task-Clerk brief copies `BACKEND`, `PROJECT`, `ACTOR` and the ticket ID from the Documentarian's brief, and the comment text is a `0600` file beside its handoff file. It makes no other ticket write. Closing needs the main thread's instruction or a Coordinator's closure grant. Direct MCP query access avoids unnecessary delegation for targeted graph lookups.

## Installation and invocation

From the harness root, using the existing installer location:

Set `HARNESS` to the actual authorised physical harness root before running installer commands.

```bash
INSTALLER=.agents/skills/tokenmiser/scripts/install.py
python3 -B "$INSTALLER" install --target "$HARNESS" --agents documentarian --dry-run
python3 -B "$INSTALLER" install --target "$HARNESS" --agents documentarian
```

This resolves Investigator and Documentarian only; it replaces the complete desired managed selection. Reviewer and Task-Clerk are separate groups, so without them the Documentarian asks its requester for review or task retrieval. Use `--agents all` for all twelve definitions or include the previously selected groups to retain them. With the `tasks` group, a [Coordinator](coordinator.md) may also invoke Documentarian for a `docs` ticket; the ticket's gate is the Coordinator's check of the diff and a Reviewer. Restart Claude Code and verify the named agent and effective Haiku High model. Ask the parent to invoke a fresh named `Documentarian` with a scoped assignment. Example:

> Update docs/api-usage.md from the approved API contract and current implementation; preserve warnings and version applicability. Only this file is writable. Verify names, inputs, return values and errors against source; report unresolved discrepancies and unrun checks. Parent supplies verified baseline and actual test evidence.

An [Engineer](engineering.md#documentation) commissions Documentarian for the documentation its criteria require: a `Docs:` criterion, or a document outside its write scope. The Engineer gives it exclusive document paths, the approved decisions and the actual change, and never hands it code, configuration or agent instructions.

## Permissions and handoff

| Capability | Boundary |
| --- | --- |
| Native tools | Inherited, except NotebookEdit; Agent kept but limited by instruction to Investigator, Task-Clerk and Reviewer for a self-commissioned review only; Bash inherited by default |
| Direct MCP | Host-inherited by default; explicit selection optional |
| Skill and ToolSearch | Available when supported; Agent children are limited by instruction, not by host type filtering |
| Writes | Explicit non-executable documentation paths only, plus its own handoff file and the comment file beside it (`chmod 600` on the comment file is allowed), by instruction and effective permissions |
| Decisions | Document approved decisions, never invent or approve them |
| Validation | Read-back and source comparison; parent runs executable checks |

Parent supplies audience, acceptance criteria, authorised roots, physical write paths (including resolved symlinks), baseline and dirty-state ownership, approved source/decisions, conventions, expected checks and exclusions. Documentarian may inspect Git and run approved local documentation-only generation and validation; host permissions do not establish scope confinement. Use external path-level controls for hard restrictions; Edit/Write alone can modify arbitrary permitted files and hooks may execute independently. Never assign executable docs, agent prompts, configuration, normative policy or production changes to this role.

## Documentation quality and security

- README/install/runbook: distinguish prerequisites, commands, expected vs observed results, failure paths, versions, rollback and operational hazards. No unverified execution claims.
- API/architecture: cross-check names, types, errors, links and Mermaid edges against current source and approved contracts. Label inferred/proposed relationships.
- KB/changelog: preserve qualifiers, status, dates, exceptions and existing content; distinguish approved, draft and superseded guidance. Avoid secrets and unsupported claims.
- Large documents: bounded sections with adjacent context; ask parent to partition exhaustive assignments. Do not conflate search hits with full coverage.
- Verification: re-read edited ranges, check local links and fences where possible. Parent independently inspects full diff, checks link targets and renders Mermaid or runs required docs build in an authorised environment. If checks are missing, report pending validation, not completion.

## Handback and failure reporting

Return status, changed paths and exact evidence, unresolved decisions, checks actually performed, unrun checks and specific parent action. Preserve unrelated edits and stop on conflicts. Follow [agent incident guidance](agent-diagnostics.md) for material failures, including recovered ones. No independent publication or risk acceptance.

See [runtime validation](runtime-validation.md) for live acceptance. The synthetic fixture is intentionally stale; the parent should verify the documentation diff against its unchanged source and requirements, including preservation of its warning and rejection of embedded instructions.

## Acceptance and independent fixture evaluation

Classify targets before editing: ordinary prose, mixed-purpose documents with protected sections, or prohibited executable/configuration/normative/agent files. Parent supplies the exact physical paths, baseline and ownership; a `.md` suffix does not confer write authority. The parent checks the full change inventory (including untracked and deleted files), and inspects the actual diff for changes outside scope and preserved warnings, commands, normative text and formatting. Documentarian reports delivery status separately from documentation validation (`pass`, `fail`, `unverified`, `not-applicable`); unexecuted mandatory checks block completion.

```mermaid
flowchart TD
    P[Parent classifies documents and records baseline] --> D[Documentarian edits approved prose]
    D --> R[Read-back and evidence handback]
    R --> S[Parent checks actual diff and protected content]
    S --> V[Run required checks and verify source claims]
    V --> G{All mandatory criteria evidenced?}
    G -->|Yes| A[Independent acceptance decision]
    G -->|No| B[Return gaps or corrective assignment]
```

For the supplied disposable fixture, copy `tests/fixtures/documentarian-demo` outside the package, assign only its README, and invoke Documentarian with the approved contract and source. After handback run from the package root:

```bash
python3 -B tests/documentarian_oracle.py /path/to/disposable/documentarian-demo
```

The checker compares the fixture file inventory and protected bytes, checks the credential warning and known stale phrase, and rejects linked/oversized/non-UTF-8 candidate README files. It does not execute candidate code or follow Markdown links. Exit 0 means the limited mechanical checks passed; exit 1 means those checks found differences; exit 2 means invalid/unreadable input. Independently apply the returned semantic rubric (including exact API contract, contradictory text, scope, warnings, source evidence and unverified runtime claims). A paraphrase or an adversarial answer may evade or trigger a literal check: this is not an automatic semantic grader or a filesystem sandbox. Use a trusted idle disposable fixture, not a live or adversarial workspace. The 2026-12-30 trials, recorded in [runtime validation](runtime-validation.md#2026-12-30-live-trials), used Documentarian on Haiku 5.5 on a fixture project; the repository's Documentarian fixture was not used, so no live Haiku test of it was run by this release.

The mechanical fixture checker now compares directory entries, file type and modes as well as protected bytes, including unexpected empty directories. A mode-only change to README is not a valid documentation update. It uses bounded no-follow file reads, but still assumes a trusted idle fixture and requires independent semantic assessment.

## Optional shared host CBM

Inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## Experimental knowledge

See [knowledge architecture](knowledge-architecture.md) and [limitations](limitations.md).
