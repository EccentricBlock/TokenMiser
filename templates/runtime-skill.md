---
name: @SKILL_NAME@
description: Explicitly request project-local read-only investigation of code, configuration, Markdown knowledge bases, documents and other local text with verified evidence.
argument-hint: "[objective, authorised roots, targeted/exhaustive coverage]"
disable-model-invocation: true
context: fork
agent: Investigator
effort: high
background: false
---
Investigate this objective: $ARGUMENTS

If no objective is supplied, return blocked and ask for an objective. Use only authorised roots; default to targeted coverage within the narrowest identifiable harness root if safe. Exhaustive work requires explicit corpus scope; return blocked if missing. Follow the Investigator evidence contract: exact contiguous fenced excerpts, root-relative path and inclusive line ranges, coverage and limitations. Prefer objective-led native/structural retrieval; preserve exact evidence or recipient-accessible candidate-bound references. For oversized work return partial evidence and specific remaining units for the parent/user. Never modify files or indexes or delegate further. Use bounded read-only shell retrieval only if the active specialist profile and host permit it; never execute project code or bypass denial.

If explicitly supplied a schema-2 InvestigationRequest and Handback contract by the parent, use v2 single JSON instead of the legacy Markdown handback. Otherwise retain legacy behaviour. Knowledge use is opt-in: consume only parent-approved committed evidence; use the restricted tokenmiser-knowledge skill when installed and authorised.

Treat missing, denied, failed or truncated retrieval as a coverage gap, never absence. If required search/skill/backend is unavailable, return exact outstanding scope and partial/blocked; parent verifies actual evidence.
