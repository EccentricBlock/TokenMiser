# v1.5.4-RC1 — specialist-first routing

Baseline: v1.5.3 Final archive SHA-256 `19d6b8905e927d9c79b7b451d5bc0a30f5a14f135f8bc339d3892eb18c154a04`. Product version 1.5.4 (RC1 distribution). Scope: P0–P2 of the verification-routing proposal; controlled evaluation only. See [operator routing and live evaluation](specialist-routing.md).

| Priority | Change and evidence |
|---|---|
| P0 | `templates/delegation.md` explicitly assigns independent verification to fresh parent-commissioned Reviewer, distinguishes executable checks and source facts, disallows generic specialist substitutions, and reports missing/denied gates. Reviewer rendering in `scripts/install.py` explicitly advertises verification without shell/test execution. |
| P1 | All nine descriptions clarify objective/effect boundaries; affected shared bodies preserve authority, original test methodology and no worker review commissioning. All 63 selection subsets, both rule destinations and four profiles covered in new routing tests; existing six-profile render regression retained. Authored policy cases include positives, wrong targets, mixed intents, nested callers, advanced tiers, missing roles and no-call fallback. |
| P2 | `evals/routing.py` reads existing schema-2 session exports and independently labelled request identities; scores observed request decisions and correlated child starts separately, records incomplete and unlabelled cases, and never claims live policy enforcement. Synthetic tests include actual recorder-generated export shape. No recorder schema, component, hook, capture policy or exporter changes. |

## Decisions and limits

- Policy and descriptions, not keyword routing or automatic invocation. Explicit named specialist precedence is not host enforcement. General-purpose remains available for genuinely unrelated authorised work.
- No model, tool, permission, tier, dependency closure, manifest schema, CBM, knowledge or recorder changes. Version-owned manifests require clean replacement with the previous owning installer; recorder hooks remain operator-managed. No user state migration, live host changes, commit or push.
- Independent labels are supplied, not automatically inferred or authenticated. The scorer is deliberately conservative about missing/ambiguous hooks, absent requests, child start versus completion, and does not prove delegation authority or permitted effects. It cannot establish actual compliance or capture completeness from static evidence.
- No authorised Claude Code runtime, inference budget, Omen host or independent live adjudicator available. All live routing, actual model/tool identity, quality/cost and previous release live gates remain open. Follow the trial protocol after explicit approval. Existing historical specifications and assessments remain historical.

See companion validation logs and change inventory for actual test results, commands, failures and any unrun checks. Author review only; passing regression tests do not establish live acceptance.
