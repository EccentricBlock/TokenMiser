# Document and large-text investigation

## Design objective

Use the existing Haiku High leaf agent for local technical evidence, not a separate RAG application. Preserve source verification and authorised retrieval scope; skills and MCP are inherited by default. The parent owns orchestration and final reasoning. The agent prompt contains the operational method; this document is maintenance and evaluation guidance and is not automatically loaded into every investigation.

## Retrieval routes

| Objective | Initial strategy | Verification |
|---|---|---|
| Known fact/path | Targeted Read/Grep | Exact source lines |
| Code relationships | Scoped graph queries if supported | Current definitions, callers, implementation/config |
| Document questions | Scoped heading/text search, synonyms and cross-references | Section, qualifiers, revision, exceptions |
| Exhaustive document review | Enumerate, then bounded sequential reads | Coverage ledger and EOF for each assigned file |
| Mixed policy/code | Document and code routes | Independent evidence and explicit conditional comparisons |

MCP is an optional candidate-discovery accelerator. Upstream support for document sections is not proof of complete document discovery, index freshness or semantic recall. For unsupported/ignored/unindexed content, use native search and report gaps. Local links cannot expand the authorised scope; external links are references only.

## Large-document method

Use bounded `Read` with actual returned absolute line numbers. A starting page of 100–200 lines is a heuristic, not a byte/token guarantee. Shrink when dense content fails; expand only if safe. Confirm EOF or continue; a next-offset probe can yield the line count. A short page alone is not proof of EOF. Treat tool errors and truncated output as gaps, not negative evidence. For Markdown inspect surrounding heading, prose, tables, nested lists, footnotes, fenced code and references; for structured text inspect record/enclosing key boundaries. A single line can exceed a per-call limit: report the limitation and let the parent decide on a separately authorised read-only preprocessing approach. Isolate the failing range and try subsequent lines where possible. Do not add Bash or write tools.

Targeted work may use bounded heading and keyword searches, expanding synonyms and testing contrary evidence. Exhaustive work may not use keyword matches as a substitute for required full-range reading. Glob caps and Grep ignore settings require inventory partitioning and known-path reads. The inability to discover hidden or ignored files must be reported. An agent may not know exact remaining context, and platform turn limits can interrupt it before it reports; the parent must independently account for incomplete returns.

## Parent-side deterministic planning

For explicit large-corpus or exhaustive work, the optional [corpus planner](corpus-planner.md) gives the parent an independently enumerated UTF-8 inventory, byte-aware core ranges and source hashes. It is not invoked by Investigator. The parent can compare a trace-derived ledger to the plan, but still owns trace authentication, revision checks, semantic completeness and final synthesis. For a targeted lookup, skip the full inventory where unnecessary.

## Coverage handoff

Use a compact report such as:

| Assigned unit | Actual coverage | State |
|---|---|---|
| `kb/a.md` | 1–420 (EOF confirmed) | Reviewed |
| `kb/b.md` | 1–200, 196–400 | Reviewed 1–400, 401–EOF remains |
| `kb/c.md` | Search matches only | Not reviewed exhaustively |
| `kb/d.md` | Read error on line 2 | Gap; line 2 unresolved |

Illustrative only. Parent partitions units by directory/file/line range and passes objective, authorised roots, exclusions, revision and coverage mode to each Investigator. Boundary overlap is for context and must not double-count covered ranges. Merge with namespace-qualified evidence identifiers (e.g. `worker-a:E1`) and reconcile conflicting findings; re-read critical excerpts if content changed. Unbounded corpus inventory or unknown EOF must remain unknown; no fabricated percentages.

## Evidence and authority

Document facts include exact `path:start-end` excerpts, plus heading where useful. Use `markdown` fences for Markdown source, with a fence longer than source delimiters. Preserve table headings and applicable qualifiers. Cite each conflicting claim, explicit approval or supersession, and scope; newer does not mean authoritative. Do not confuse a code example with operational guidance or a declared control with deployed enforcement. Where redaction is necessary mark the excerpt non-exact; tool results and transcripts may still retain content. Do not claim log privacy or prompt-level isolation.

## Quality and cost evaluation

Use [runtime validation](runtime-validation.md) and the machine-readable `tests/kb-cases.json`. Offline fixtures are deterministic; runtime evaluation requires live model/tool traces. Compare direct Opus, Haiku native and Haiku+MCP at matched quality and scope; count parent verification, summaries, repeated calls, thinking, cache and retries. Avoid optimising token consumption by silently omitting material findings. No guaranteed savings or exhaustive semantic recall.

## Upstream references (reviewed 2026-12-03)

- https://code.claude.com/docs/en/tools-reference — Read pagination, Glob/Grep behaviour and limits.
- https://code.claude.com/docs/en/sub-agents — tool restrictions and nested delegation.
- https://code.claude.com/docs/en/how-claude-code-works — context isolation and large-tool-output risks.
- https://github.com/DeusData/codebase-memory-mcp — indexed code/document capabilities; verify installed version.
