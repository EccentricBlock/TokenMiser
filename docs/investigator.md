# Investigator — evidence-first investigation

[Home](../README.md) · [Codebase Memory MCP](codebase-memory-mcp.md) · [Large-document design](document-investigation.md)

Haiku 5.5 High; read-only leaf, no explicit turn cap on a fresh installation. No dependencies; installed automatically with the other groups. Default inherits host-available tools, including MCP, Skill and LSP when available; direct Agent, shell, editing and NotebookEdit are excluded. The requester may supply LSP evidence. Repository confinement is instruction-based; verify effective tools and server access separately.

## Architecture

```mermaid
flowchart TD
    P[Requester] --> I[Investigator - Haiku High]
    I --> Q{Question type}
    Q -->|Structural code or config| M[Codebase Memory MCP]
    Q -->|Documents or exact lookup| N[Read / Grep / Glob]
    M -->|Candidates and relationships| N
    M -->|Unavailable or stale| N
    N --> V[Verify source and reconcile evidence]
    V --> R[Exact excerpts and coverage ledger]
    R --> P
    P -->|Authorised exhaustive planning| C[Deterministic corpus planner]
    C -->|Scoped partitions| P
```

## Use

Explicit `/investigate Trace the authentication boundary and cite exact source evidence` or ask a parent to delegate. `/investigate-codebase` is a compatibility alias. For KBs: `/investigate Compare approved retention policy with deployed configuration; distinguish source from runtime evidence`. Pass root, revision, exclusions, objective, expected evidence and coverage mode. Use a fresh bounded partition when context pressure rises. Do not use a generic fork.

## Evidence and completion

Report complete/partial/blocked, scope, verified observations versus inference, exact contiguous `path:start-end` fenced excerpts (redactions labelled), contradictions, unresolved ranges and continuation units. Namespace evidence IDs on merge. Verify graph candidates against Read; no semantic absence claims from keyword misses. Do not assume a supplied source hash was independently checked. For large/exhaustive jobs the parent verifies range arithmetic and actual read traces separately. Return material agent/runtime incidents to the requester, including recovered failures. See [incident reporting](agent-diagnostics.md) and [example output](example-output.md).

## Large-file investigation strategy

Targeted is the default: seek sufficient evidence for the stated question, not a complete reading of the corpus. Exhaustive must be explicit, with agreed roots, inclusion/exclusion rules, revision and required ranges. A keyword search, graph hit or model-generated summary is not a full review. Do not silently downgrade exhaustive work to targeted.

```mermaid
flowchart TD
    Start[Objective and authorised corpus] --> Mode{Coverage mode}
    Mode -->|Targeted| Search[Search headings, terms, synonyms and references]
    Mode -->|Exhaustive| Inventory[Enumerate files and assigned core ranges]
    Inventory --> Plan{Inventory and revision established?}
    Plan -->|Yes| Assign[Parent partitions files or ranges]
    Plan -->|No| Gap[Record incomplete inventory or blocked scope]
    Assign --> Page[Read bounded line ranges]
    Search --> Page
    Page --> Result{Actual Read result}
    Result -->|Complete page| Context[Check boundaries, qualifiers and counterevidence]
    Result -->|Truncated or too large| Shrink[Reduce page size or isolate unreadable line]
    Shrink -->|Recoverable| Page
    Shrink -->|Unrecoverable| Gap
    Context --> Checkpoint[Record exact evidence and covered core ranges]
    Checkpoint --> Done{Objective and coverage met?}
    Done -->|More work and budget| Page
    Done -->|Yes| Report[Return findings, excerpts and coverage]
    Done -->|Budget or coverage gap| Gap
    Gap --> Partial[Return partial or blocked result and continuation units]
    Report --> Parent[Parent verifies critical evidence and merges results]
    Partial --> Parent
    Parent --> Verify{All required coverage verified?}
    Verify -->|No and feasible| Assign
    Verify -->|Yes| Final[Final synthesis]
    Verify -->|No and blocked| Limits[Report unresolved limitations]
```

1. **Discover:** start with a narrow file inventory, headings (ATX and Setext), terms, synonyms and references. For code, an available relevant MCP graph can accelerate discovery; for prose prefer native search. Verify current source, not index excerpts. A graph index or search match does not establish completeness.
2. **Page:** start at 100–200 lines using `Read` with 1-based `offset` and explicit `limit`. Adjust to document density, actual tool output and context. A short read is not proof of EOF; probe the next offset if needed and use the line count in the tool response. For a single oversized line, isolate the gap and try the subsequent range rather than repeatedly failing on the same line.
3. **Preserve context:** inspect section boundaries, enclosing configuration keys, table headers, list nesting, fenced examples, footnotes and record boundaries; read nearby lines where needed. Keep boundary overlap separate from assigned core coverage. Resolve conflicting authority via explicit approval, supersession and applicability, not filenames or dates alone.
4. **Checkpoint:** retain a compact working record of inspected ranges, evidence locations, unresolved questions and next offset after each substantial batch. For exhaustive work read every assigned core range, including empty files (confirm by tool response). Distinguish inspected, search-only, excluded and unreadable content.
5. **Stop and reconcile:** return partial findings before foreseeable exhaustion. On platform interruption, the parent accounts for missing work from traces and submits fresh bounded assignments, rather than repeatedly resuming a context full of old tool output. Namespace evidence IDs, verify critical quotes, compare revisions and reconcile conflicts. Report remaining gaps; never fabricate EOF or completeness.

Claude Code documents a 100-file Glob cap (narrow the pattern), Grep's ignore behaviour, and bounded Read. Default Read limits include 25,000 tokens per call and a 256 KB whole-file threshold; a paged request can still fail when too dense. Glob normally includes ignored files unless configured otherwise, whereas Grep skips them unless given the file path directly. Limits and behaviour vary by client version/settings. An exact file list from a trusted source avoids dependence on capped Glob. Never widen the agent's tool permissions to work around retrieval failures. See [tools reference](https://code.claude.com/docs/en/tools-reference).

## Optional deterministic corpus planner (parent/operator only)

For a large or exhaustive KB investigation, run the installed helper from the harness using the parent agent's existing authorised shell access, or run it yourself. Investigator does **not** receive shell access or a new MCP tool.

```bash
python3 -B .claude/tokenmiser/corpus.py --root "$PWD/kb" \
  --suffix .md --suffix .txt --exclude archive \
  --max-lines 200 --max-page-bytes 32768
```

The helper emits JSON to stdout: sorted root-relative paths, file byte/line counts, SHA-256 hashes, disjoint inclusive planning ranges, oversized line gaps and inventory errors. It reads eligible UTF-8 regular files (LF/CRLF), skips `.git` and explicit excluded paths, does not follow symlinks or accept hard-linked files, and does not apply `.gitignore`. Use an explicitly authorised narrow corpus; suffixes and exclusions define the intended inventory. Paths and hashes are metadata, not secret-free by definition. No file contents are emitted and no files are written. Default file size cap is 64 MiB; larger, unreadable or invalid-encoding files are reported as gaps. Page byte limits are planning heuristics, not Claude token limits. A zero-file inventory returns an `empty` status, not successful coverage.

Give each Investigator only the relevant path/range, hash as supplied, objective and constraints. For a large plan, retain the JSON outside the investigation prompt and pass only relevant partitions. The helper is optional and should not be used for trivial lookups. Do not automatically scan the entire harness or secret-bearing directories. Run in a stable workspace; it is not a snapshot or a hostile-filesystem sandbox.

To check range arithmetic, prepare a JSON ledger from actual tool traces and the original plan's hashes, with this shape (illustrative values):

```json
{"files":[{"path":"runbooks/recovery.md","sha256":"<original file SHA-256>","ranges":[[1,200],[201,350]]}]}
```

Save the original planner JSON outside the selected corpus; then repeat the same planner command with `--baseline /path/to/original-plan.json --ledger /path/to/ledger.json`. The baseline is mandatory when checking a ledger and the helper rejects changed inventory, file content or planning parameters. The helper recomputes the inventory and hashes, merges overlapping ranges, reports missing files and uncovered ranges and rejects unknown paths, invalid ranges or changed hashes. Include empty inspected files with `ranges: []`. An oversized line remains a conservative gap even if the ledger includes it; resolve separately from trace evidence. Return codes: 0 = plan with no detected gaps or complete supplied ledger arithmetic, 1 = empty/partial plan or coverage gaps, 2 = invalid input or hash mismatch. `ledger_complete` is **not** proof of actual reading or understanding; verify trace authenticity, stable revisions, semantic coverage and original inventory membership independently. The baseline comparison detects changed corpus membership, including deleted files that were never inspected; it does not detect changes reverted before verification. Do not use a model-generated ledger as sole evidence.

Recent upstream Codebase Memory MCP supports document sections and documentation-to-code links. Use only when the installed server supports it and the authorised documents are actually indexed. Native text retrieval remains the default for prose. No semantic-recall guarantee is made for keyword or graph search. No dedicated document ingestion, RAG, binary parsing or OCR infrastructure has been added.

See [retrieval and coverage design](document-investigation.md), [corpus planner contract](corpus-planner.md) and [live KB evaluation cases](../tests/kb-cases.json).


## Optional shared host CBM

Direct inherited MCP and Skill access remains subject to host availability and permissions. The parent supplies canonical checkout/native project binding; [host project routing](cbm-project-management.md) is advisory, not proof of freshness. Use current source for findings and native fallback if unavailable. Do not administer daemon, mutate graph, index/refresh, approve roots or edit host configuration. See [CBM security](cbm-security.md) and [harness integration](cbm-harness-integration.md).

## Extension access (v1.2.0)

All roles use [host-available skills and MCP](extensions.md) on demand by default. Direct native exclusions and prompt scope do not sandbox extensions. Actual effects, authority and host controls must be verified; retain the role-specific assignment and independent acceptance requirements. Optional explicit selections remain operator choices.

## v1.4.0 knowledge candidate
The [knowledge architecture](knowledge-architecture.md), [operations](knowledge-operations.md), [security boundaries](knowledge-security.md) and [validation](knowledge-validation.md) describe the incomplete candidate. Existing native and empirical gates remain open. This historical candidate had blocked managed operations. Current experimental native-backed operation requires explicit registration, policy admission and per-snapshot validation; historical gaps remain open. Do not interpret offline schema or fixture success as publication authority or live model acceptance.
